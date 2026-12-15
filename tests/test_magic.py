"""The peak PvP core (plan B2 Wave 11 A3): calendar, rows, entrants, groups,
settlement, bouts, the bracket, views and reports."""

import json
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, magic, mail
from server.net.registry import Registry

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

E = "2026-12-05"            # the reference edition (Saturday)
NEXT = "2026-12-12"
ANGELS = (500000, 600000, 700000)


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute (explicit month)."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "player.db")
    yield c
    c.close()


def _hero_entries(cfg, n=16):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player with 16 heroes (15 in the line-up) and three angels."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    for entry in _hero_entries(cfg):
        quality = int(cfg.hero_qualities(entry)[0]["quality"])
        grant_hero(conn, p, entry, quality, star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=1, star=1, commit=False)
    conn.commit()
    return p


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


def _row(conn, pid):
    return conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()


def _ed(conn, pid, edition=E):
    return conn.execute("SELECT * FROM magic_editions WHERE player_id = ? AND edition = ?",
                        (pid, edition)).fetchone()


def _set(conn, pid, **cols):
    conn.execute("UPDATE magic SET " + ", ".join(f"{k} = ?" for k in cols)
                 + " WHERE player_id = ?", (*cols.values(), pid))
    conn.commit()


def _join(reg, cfg, conn, pid, when=None, edition=E, **cols):
    """Create the row (load at `when`) and sign up with the five-hero line-up."""
    magic.load(reg, conn, cfg, pid, when or at(4, 12))
    _set(conn, pid, joined=1, lineup=json.dumps(_lineup(cfg)), **cols)


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _count(conn, table):
    return sum(1 for _ in conn.execute(f"SELECT * FROM {table}"))


# -- the fixed-power test helper (plan "Fixtures") ----------------------------------


@pytest.fixture(scope="module")
def template(reg, cfg, tmp_path_factory):
    """One real bot's unit rows (with their fight bytes), built once."""
    c = connect(tmp_path_factory.mktemp("tpl") / "player.db")
    p = create_player(c, "tpl", "tpl", guide_id=0)
    c.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    entry = _hero_entries(cfg)[0]
    grant_hero(c, p, entry, int(cfg.hero_qualities(entry)[0]["quality"]), star=1, level=75)
    rows = magic._unit_rows(bots.bot(reg, cfg, c, p, 1).units)
    c.close()
    return rows


def fixed(monkeypatch, template, self_power=None, bot_power=None):
    """Replace magic._entrant: every team has the template's five heroes, a
    bot of rank r has power bot_power(r) per team (default 100000 - r) and
    the player self_power(teams) (default 1,000,000: it wins everything).
    Returns the list of ranks built."""
    calls = []
    self_power = self_power or (lambda teams: 1_000_000)
    bot_power = bot_power or (lambda r: 100_000 - r)

    def fake(registry, cfg, conn, pid, rank, cache, teams=None):
        calls.append(rank)
        p = self_power(teams) if rank == 0 else bot_power(rank)
        return {"rank": rank, "name": "self" if rank == 0 else f"bot {rank}", "level": 75,
                "avatar": 1, "avatar_type": 2, "power": [p] * 3,
                "teams": [json.loads(json.dumps(template)) for _ in range(3)]}

    monkeypatch.setattr(magic, "_entrant", fake)
    return calls


# -- imports --------------------------------------------------------------------


@pytest.mark.parametrize("module", [
    "server.modules.magic", "server.modules.tournament", "server.modules.player",
    "server.modules.shop", "server.__main__",
])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- calendar (O-W11-1) ------------------------------------------------------------


def test_states_through_the_week(cfg):
    cases = [
        (at(4, 12), 0, E, "2026-11-28"),
        (at(5, 13, 59), 0, E, "2026-11-28"),
        (at(5, 14), 1, E, "2026-11-28"),
        (at(5, 14, 29), 1, E, "2026-11-28"),
        (at(5, 14, 30), 2, E, "2026-11-28"),
        (at(5, 18), 3, E, "2026-11-28"),
        (at(5, 20), 4, E, "2026-11-28"),
        (at(5, 21), 5, E, "2026-11-28"),
        (at(5, 21, 30), 6, E, "2026-11-28"),
        (at(5, 21, 59), 6, E, "2026-11-28"),
        (at(5, 22), 99, NEXT, E),
        (at(5, 23), 99, NEXT, E),
        (at(6, 4, 59), 99, NEXT, E),
        (at(6, 5), 0, NEXT, E),
    ]
    for now, state, edition, prev in cases:
        s = magic.season(cfg, now)
        assert (s.state, s.edition, s.prev) == (state, edition, prev), datetime.fromtimestamp(now)
    s = magic.season(cfg, at(4, 12))
    assert s.times[0] == at(29, 5, month=11)        # Sunday 29-11-2026 05:00
    assert s.times[1:] == (at(5, 14), at(5, 14, 30), at(5, 18), at(5, 20), at(5, 21),
                           at(5, 21, 30), at(5, 22))


def test_state_end_is_the_next_boundary(cfg):
    assert magic.season(cfg, at(5, 15)).state_end == at(5, 18)
    assert magic.season(cfg, at(5, 23)).state_end == at(6, 5)
    assert magic.season(cfg, at(4, 12)).state_end == at(5, 14)


def test_missing_schedule_raises(cfg, monkeypatch):
    real = cfg.variable
    monkeypatch.setattr(cfg, "variable",
                        lambda k: None if k == "MAGIC_SCHEDULE" else real(k))
    with pytest.raises(KeyError, match="MAGIC_SCHEDULE"):
        magic.season(cfg, at(4, 12))


def test_seconds_of_day():
    assert magic.seconds_of_day(at(5, 14, 30)) == 52200
    assert magic.seconds_of_day(at(5, 16, 50)) == 60600
    assert magic.seconds_of_day(at(5, 20)) == 72000
    assert magic.seconds_of_day(at(5, 21, 30)) == 77400


def test_group_rounds_every_10_minutes(cfg):
    got = magic.group_round_times(cfg, magic.season(cfg, at(4, 12)))
    assert len(got) == 15
    assert got[0] == at(5, 14, 30) and got[14] == at(5, 16, 50)
    assert all(b - a == 600 for a, b in zip(got, got[1:]))


def test_ko_rounds_every_15_minutes(cfg):
    rounds, final = magic.ko_round_times(cfg, magic.season(cfg, at(4, 12)))
    assert rounds == [at(5, 20), at(5, 20, 15), at(5, 20, 30), at(5, 20, 45)]
    assert final == at(5, 21, 30)


# -- entrants and groups (O-W11-2) ---------------------------------------------------


def test_lead_ranks():
    # O-W17-8: the bots spread from rank 1000 (LADDER // 2) to 1997.
    r127 = magic.lead_ranks(127)
    assert r127[0] == 1000 and r127[1] == 1007 and r127[-1] == 1997
    r128 = magic.lead_ranks(128)
    assert len(r128) == 128 and r128[0] == 1000 and r128[1] == 1007 and r128[127] == 1997
    for ranks in (r127, r128):
        assert len(set(ranks)) == len(ranks)
        assert all(b - a >= 7 for a, b in zip(ranks, ranks[1:]))


def test_round_robin_meets_everyone_once():
    rounds = magic.round_robin(16)
    assert len(rounds) == 15
    pairs = set()
    for r in rounds:
        assert len(r) == 8
        flat = [i for p in r for i in p]
        assert sorted(flat) == list(range(16))
        for a, b in r:
            assert a < b
            pairs.add((a, b))
    assert len(pairs) == 120


def test_groups_are_seeded_by_edition():
    g1 = magic.make_groups(3, E, 128, 16)
    assert len(g1) == 8 and all(len(g) == 16 for g in g1)
    assert sorted(i for g in g1 for i in g) == list(range(128))
    assert magic.make_groups(3, E, 128, 16) == g1
    assert magic.make_groups(3, NEXT, 128, 16) != g1


# -- the bout model (O-W11-3) ------------------------------------------------------


def test_bout_alive_and_scores():
    b = magic.bout(100000, 60000, 5, 5)
    assert (b["a_won"], b["alive"], b["a_score"], b["b_score"]) == (True, 2, 7, 3)
    b = magic.bout(100000, 99000, 5, 5)
    assert (b["a_won"], b["alive"], b["a_score"], b["b_score"]) == (True, 1, 6, 4)
    b = magic.bout(90000, 30000, 5, 5)
    assert (b["a_won"], b["alive"], b["a_score"], b["b_score"]) == (True, 3, 8, 2)
    # the winner is B: its alive count and A's kills
    b = magic.bout(60000, 100000, 5, 5)
    assert (b["a_won"], b["alive"], b["a_score"], b["b_score"]) == (False, 2, 3, 7)


def test_bout_tie_goes_to_side_a():
    b = magic.bout(50000, 50000, 5, 5)
    assert b["a_won"] is True and b["alive"] == 1     # (10*0 + 50000) // 100000 = 0 -> 1


def test_bout_empty_team_loses_without_raising():
    b = magic.bout(0, 40000, 0, 5)
    assert b["a_won"] is False
    # winner alive = min(5, (2*5*40000 + 40000) // 80000) = 5; the empty side kills 0
    assert (b["alive"], b["a_score"], b["b_score"]) == (5, 0, 10)
    b = magic.bout(0, 0, 0, 0)                          # no division by zero
    assert b["a_won"] is False and b["a_score"] == 0


def test_match_two_one_scores():
    m = magic.match([100000, 100000, 90000], [60000, 99000, 95000], [5] * 3, [5] * 3)
    assert [b["a_won"] for b in m["bouts"]] == [True, True, False]
    assert [(b["a_score"], b["b_score"]) for b in m["bouts"]] == [(7, 3), (6, 4), (4, 6)]
    assert (m["a_won"], m["a_wins"], m["b_wins"], m["a_score"], m["b_score"]) == (
        True, 2, 1, 17, 13)


def test_ladder_orders_by_score_then_power():
    entrants = [{"power": [10, 10, 10]}, {"power": [20, 20, 20]}, {"power": [5, 5, 5]},
                {"power": [20, 20, 20]}]
    scores = [30, 30, 40, 30]
    assert magic.ladder(entrants, scores, [0, 1, 2, 3]) == [2, 1, 3, 0]


def test_qualifiers_are_the_global_top_32(cfg, monkeypatch, template, conn, pid, reg):
    fixed(monkeypatch, template)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    ed = _ed(conn, pid)
    entrants, groups = json.loads(ed["entrants"]), json.loads(ed["groups"])
    scores = magic.group_scores(entrants, groups, 15)
    order = magic.ladder(entrants, scores, range(len(entrants)))
    quals = magic.qualifiers(entrants, groups)
    assert quals == order[:32]
    assert sorted(json.loads(ed["ko"])["bracket"]) == sorted(quals)


# -- rows (load) -------------------------------------------------------------------


def test_load_creates_the_row(reg, cfg, conn, pid):
    row, ed, info = magic.load(reg, conn, cfg, pid, at(4, 12))
    assert row["edition"] == E and row["joined"] == 0 and row["lineup"] == ""
    assert ed is None and info == {"mails": 0, "inspired": 0}
    assert _count(conn, "magic") == 1


def test_new_edition_moves_prev_and_resets(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid, morale=30, inspires=3, grabbed='["1:2000000001"]')
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 22, 30))
    assert row["edition"] == NEXT
    assert (row["prev_edition"], row["prev_join"]) == (E, 1)
    assert (row["joined"], row["morale"], row["inspires"], row["grabbed"], row["signed"]) == (
        0, 0, 0, "[]", "")
    assert (row["group_mailed"], row["ko_mailed"]) == (0, 0)
    assert json.loads(row["lineup"]) == _lineup(cfg)
    assert ed is None


def test_missed_edition_clears_prev_join(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid, when=at(20, 12, month=11))     # edition 21-11-2026
    assert _row(conn, pid)["edition"] == "2026-11-21"
    row, _, _ = magic.load(reg, conn, cfg, pid, at(4, 12))     # edition 05-12, prev 28-11
    assert (row["edition"], row["prev_edition"], row["prev_join"]) == (E, "", 0)


# -- auto sign-up (vip_info 20280, h13066 rule 2) -------------------------------------


def _vip(conn, pid, level):
    conn.execute("UPDATE players SET vip = ? WHERE id = ?", (level, pid))
    conn.commit()


def test_auto_sign_up_at_vip16_with_the_previous_line_up(reg, cfg, conn, pid, monkeypatch,
                                                          template):
    """h13066: active players at the VIP of vip_info 20280 (16) are signed up
    with the previous line-up; the client sends nothing for it."""
    assert cfg.vip_value(magic.AUTO_SIGNUP_VIP_ENTRY, 15) == "0"
    assert cfg.vip_value(magic.AUTO_SIGNUP_VIP_ENTRY, 16) == "1"
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _vip(conn, pid, 16)
    row, _, _ = magic.load(reg, conn, cfg, pid, at(6, 10))     # Sunday: NEXT, state 0
    assert (row["edition"], row["prev_join"], row["joined"]) == (NEXT, 1, 1)
    assert json.loads(row["lineup"]) == _lineup(cfg)


def test_no_auto_sign_up_below_vip16(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _vip(conn, pid, 15)
    row, _, _ = magic.load(reg, conn, cfg, pid, at(6, 10))
    assert (row["edition"], row["joined"]) == (NEXT, 0)


def test_no_auto_sign_up_without_the_previous_edition(reg, cfg, conn, pid, monkeypatch,
                                                      template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid, when=at(20, 12, month=11))     # edition 21-11, then a gap
    _vip(conn, pid, 16)
    row, _, _ = magic.load(reg, conn, cfg, pid, at(4, 12))
    assert (row["edition"], row["prev_join"], row["joined"]) == (E, 0, 0)


def test_no_auto_sign_up_with_a_line_up_no_longer_owned(reg, cfg, conn, pid, monkeypatch,
                                                        template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _vip(conn, pid, 16)
    conn.execute("DELETE FROM heroes WHERE player_id = ?", (pid,))
    conn.commit()
    row, _, _ = magic.load(reg, conn, cfg, pid, at(6, 10))
    assert (row["edition"], row["joined"]) == (NEXT, 0)


def test_auto_sign_up_waits_for_the_sign_up_state(reg, cfg, conn, pid, monkeypatch, template):
    """The roll at Saturday 22:30 (state 99) does not sign up; the first load
    on Sunday (state 0) does, and a load after 14:00 Saturday never does."""
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _vip(conn, pid, 16)
    row, _, _ = magic.load(reg, conn, cfg, pid, at(5, 22, 30))
    assert (row["edition"], row["joined"]) == (NEXT, 0)
    assert magic.wants_load(cfg, row, at(5, 23)) is False
    assert magic.wants_load(cfg, row, at(6, 10)) is True
    row, _, _ = magic.load(reg, conn, cfg, pid, at(6, 10))
    assert row["joined"] == 1
    assert magic.wants_load(cfg, row, at(6, 10)) is True


def test_no_auto_sign_up_after_the_sign_up_closed(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _vip(conn, pid, 16)
    row, _, _ = magic.load(reg, conn, cfg, pid, at(12, 15))    # NEXT's Saturday, state 2
    assert (row["edition"], row["joined"]) == (NEXT, 0)


def test_form_at_14_freezes_signed_and_builds_each_bot_once(reg, cfg, conn, pid, monkeypatch,
                                                           capsys):
    _join(reg, cfg, conn, pid)
    real, calls = bots.bot, []

    def counting(*a, **k):
        calls.append(a[-1])
        return real(*a, **k)

    monkeypatch.setattr(bots, "bot", counting)
    t0 = time.perf_counter()
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    ms = (time.perf_counter() - t0) * 1000
    with capsys.disabled():
        print(f"\n[risk 2] formation with 127 real bots and 45 reports: {ms:.0f} ms")
    assert json.loads(row["signed"]) == _lineup(cfg)
    assert len(calls) == 3 * 127 and len(set(calls)) == 3 * 127
    entrants = json.loads(ed["entrants"])
    assert len(entrants) == 128 and entrants[0]["rank"] == 0
    assert [e["rank"] for e in entrants[1:]] == magic.lead_ranks(127)
    assert len(json.loads(ed["own_matches"])) == 15
    assert _count(conn, "fight_reports") == 45
    assert {r["fight_type"] for r in conn.execute("SELECT fight_type FROM fight_reports")} == {32}
    # a second load forms nothing more
    calls.clear()
    magic.load(reg, conn, cfg, pid, at(5, 14, 5))
    assert calls == [] and _count(conn, "fight_reports") == 45


def test_reports_read_the_entrant_snapshot_after_an_arena_refresh(reg, cfg, conn, pid,
                                                                  monkeypatch):
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    before = ed["entrants"]
    conn.execute("UPDATE players SET arena_seed = 99, level = 80 WHERE id = ?", (pid,))
    conn.commit()

    def boom(*a, **k):
        raise AssertionError("bots.bot called after formation")

    monkeypatch.setattr(bots, "bot", boom)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    assert ed["entrants"] == before
    bot = json.loads(before)[1]
    assert bot["level"] == 75 and bot["name"].endswith(f" {bot['rank']}")
    # The report of every round reads the snapshot: the same before and after.
    reports = [magic.group_report(reg, cfg, pid, ed, r, at(5, 18, 5)) for r in range(1, 16)]
    snap = json.loads(before)
    for r, rep in zip(json.loads(ed["own_matches"]), reports):
        opp = snap[r["opp"]]
        assert rep.defender_name == opp["name"]
        assert rep.defender_id == bots.BOT_OBJ_BASE + opp["rank"]
        assert [t.level for t in rep.defender_team if t.entry] == [75] * 18
        assert sum(t.ability for t in rep.defender_team) == sum(
            u["power"] for team in opp["teams"] for u in team)


def test_form_with_an_unowned_signed_hero_does_not_raise(reg, cfg, conn, pid):
    _join(reg, cfg, conn, pid)
    lineup = _lineup(cfg)
    gone = [e for e in lineup if e and e not in ANGELS]
    conn.execute(f"DELETE FROM heroes WHERE entry IN ({','.join('?' * len(gone))})", gone)
    conn.execute("DELETE FROM angels WHERE player_id = ?", (pid,))
    conn.commit()
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    me = json.loads(ed["entrants"])[0]
    assert me["teams"] == [[], [], []] and me["power"] == [0, 0, 0]
    own = json.loads(ed["own_matches"])
    assert len(own) == 15
    for m in own:
        assert m["won"] is False
        for b in m["bouts"]:
            mine_won = b["a_won"] if m["self_a"] else not b["a_won"]
            assert mine_won is False
    assert _count(conn, "fight_reports") == 45
    rep = magic.group_report(reg, cfg, pid, ed, 1, at(5, 14, 30))
    assert len(rep.attacker_team) == 21 and len(rep.defender_team) == 21
    assert all(t.entry == 0 and t.type == 0 for t in rep.attacker_team)
    assert rep.final_result == 2 and list(rep.fight_results) == [False] * 3


def test_non_joined_player_gets_an_edition_with_128_bots(reg, cfg, conn, pid, monkeypatch,
                                                         template):
    calls = fixed(monkeypatch, template)
    magic.load(reg, conn, cfg, pid, at(4, 12))
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14, 10))
    assert row["joined"] == 0 and row["signed"] == ""
    entrants = json.loads(ed["entrants"])
    assert [e["rank"] for e in entrants] == magic.lead_ranks(128) == calls
    assert json.loads(ed["own_matches"]) == [] and ed["group_rank"] == 0
    assert _count(conn, "fight_reports") == 0


# -- prizes (O-W11-7, O-W11-9) -------------------------------------------------------


def test_group_prize_drop_by_bracket(cfg):
    assert [magic.group_prize_drop(cfg, r) for r in (1, 2, 3, 4, 5, 8, 12, 13, 16)] == [
        900100, 900200, 900300, 900300, 900400, 900400, 900500, 900600, 900600]
    assert [magic.playoff_prize_drop(cfg, r) for r in (1, 2, 4, 8, 16, 32)] == [
        901100, 901200, 901300, 901400, 901500, 901600]


def test_group_mail_101500_once_at_18(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    conn.execute("UPDATE magic_editions SET group_rank = 3 WHERE player_id = ?", (pid,))
    conn.commit()
    assert magic.load(reg, conn, cfg, pid, at(5, 17, 59))[2] == {"mails": 0, "inspired": 0}
    assert magic.load(reg, conn, cfg, pid, at(5, 18))[2] == {"mails": 1, "inspired": 0}
    got = _mails(conn, pid, magic.MAIL_GROUP)
    assert len(got) == 1 and got[0]["body"] == "3"
    assert json.loads(got[0]["attachments"]) == [[79, 0, 360]]
    assert magic.load(reg, conn, cfg, pid, at(5, 18, 30))[2] == {"mails": 0, "inspired": 0}
    assert len(_mails(conn, pid)) == 1


def test_playoff_mail_by_rank(reg, cfg, conn, pid):
    cases = [(32, magic.MAIL_KO, "32", 400), (4, magic.MAIL_KO, "4", 700),
             (2, magic.MAIL_SECOND, "", 1000), (1, magic.MAIL_CHAMPION, "", 1500)]
    for rank, entry, body, amount in cases:
        assert magic.settle_playoff(conn, cfg, pid, rank, at(5, 21, 30)) == 1
        got = _mails(conn, pid)[-1]
        assert (got["entry"], got["body"]) == (entry, body)
        assert json.loads(got["attachments"]) == [[79, 0, amount]]
    assert magic.settle_playoff(conn, cfg, pid, 0, at(5, 21, 30)) == 0
    assert len(_mails(conn, pid)) == 4


def test_non_joined_player_gets_no_mail(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    for when in (at(4, 12), at(5, 14), at(5, 18, 5), at(5, 21, 45), at(6, 12)):
        assert magic.load(reg, conn, cfg, pid, when)[2] == {"mails": 0, "inspired": 0}
    assert _mails(conn, pid) == []


def test_discount_for_champion_runner_up_and_semifinal(cfg):
    assert magic.discount_for(cfg, 1) == (3, 20)
    assert magic.discount_for(cfg, 2) == (2, 20)
    assert magic.discount_for(cfg, 4) == (1, 20)
    assert magic.discount_for(cfg, 8) is None
    assert magic.discount_for(cfg, 0) is None


def test_catch_up_settles_an_old_edition_before_the_reset(reg, cfg, conn, pid, monkeypatch,
                                                         template):
    fixed(monkeypatch, template)                    # the player wins everything
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14, 5))
    # The bracket of a dominant player ends at 1; set here so the mail step
    # reads it whether or not the bracket is resolved by this load.
    conn.execute("UPDATE magic_editions SET final_rank = 1 WHERE player_id = ?", (pid,))
    conn.commit()
    row, ed, info = magic.load(reg, conn, cfg, pid, at(9, 12))    # edition 12-12, prev 05-12
    assert info == {"mails": 2, "inspired": 0}
    assert [(m["entry"], m["body"]) for m in _mails(conn, pid)] == [
        (magic.MAIL_GROUP, "1"), (magic.MAIL_CHAMPION, "")]
    assert (row["edition"], row["prev_edition"], row["prev_join"]) == (NEXT, E, 1)
    assert (row["discount_left"], row["discount_pct"]) == (3, 20)
    assert row["discount_until"] == at(12, 22)
    assert ed is None
    assert _ed(conn, pid)["group_rank"] == 1


def test_discount_expires_at_until(reg, cfg, conn, pid):
    magic.load(reg, conn, cfg, pid, at(4, 12))
    _set(conn, pid, discount_left=2, discount_pct=20, discount_until=at(5, 22))
    row = magic.load(reg, conn, cfg, pid, at(5, 21, 59))[0]
    assert row["discount_left"] == 2
    row = magic.load(reg, conn, cfg, pid, at(5, 22))[0]
    assert (row["discount_left"], row["discount_pct"], row["discount_until"]) == (0, 100, 0)


def test_failed_mail_rolls_back(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    before = dict(_row(conn, pid))

    def boom(*a, **k):
        raise RuntimeError("mail down")

    monkeypatch.setattr(mail, "deliver", boom)
    with pytest.raises(RuntimeError):
        magic.load(reg, conn, cfg, pid, at(5, 18, 5))     # forms, then the group mail fails
    assert dict(_row(conn, pid)) == before
    assert _count(conn, "magic_editions") == 0
    assert _count(conn, "fight_reports") == 0
    assert _mails(conn, pid) == []


# == A3b: morale, the bracket, views and reports =====================================

STRONG = 1_000_000


def _strong_if_full(teams):
    """The player's power: strong with two heroes in team 1, else 1."""
    return STRONG if teams and int(teams[0]["heros"][1]) else 1


def _weaken(cfg, conn, pid):
    """Keep one hero per team (a subset of the signed set)."""
    lu = _lineup(cfg)
    for k in range(3):
        for j in range(2, 7):
            lu[k * 7 + j] = 0
    _set(conn, pid, lineup=json.dumps(lu))


def _ko(ed):
    return json.loads(ed["ko"])


def test_morale_bonus_is_marginal(cfg):
    from fractions import Fraction as F
    assert magic.morale_bonus(cfg, 0) == 0
    assert magic.morale_bonus(cfg, 10) == F(1, 20)
    assert magic.morale_bonus(cfg, 30) == F(3, 20)
    assert magic.morale_bonus(cfg, 50) == F(23, 100)
    assert magic.morale_bonus(cfg, 100) == F(7, 20)


def test_inspire_price_by_tier(cfg):
    assert [magic.inspire_price(cfg, m) for m in (0, 10, 20, 90, 100)] == [
        2000, 2000, 2500, 4000, 0]
    assert sum(magic.inspire_price(cfg, 10 * k) for k in range(10)) == 30000
    assert magic.morale_max(cfg) == 100 and magic.morale_step(cfg) == 10


def test_packets_per_inspire_is_the_stock_value(cfg):
    assert magic.PACKETS_PER_INSPIRE == int(cfg.variable("MAGIC_PLAYOFF_INSPIRE").split(",")[3])


def test_ko_morale_turns_the_match(cfg):
    for morale, wins, power in ((0, 0, 100000), (30, 0, 115000), (50, 3, 123000),
                                (100, 3, 135000)):
        bonus = magic.morale_bonus(cfg, morale)
        assert 100000 * (1 + bonus) == power
        m = magic.match([100000] * 3, [120000] * 3, [5] * 3, [5] * 3, bonus_a=bonus)
        assert m["a_wins"] == wins, morale


def test_bracket_pairs_and_ranks(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    magic.load(reg, conn, cfg, pid, at(4, 12))
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    ko = _ko(ed)
    entrants = json.loads(ed["entrants"])
    br = ko["bracket"]
    assert len(br) == 32 and len(ko["rounds"]) == 1
    # round 0 pairs (2i, 2i+1); bot power 100000 - rank, so the lower rank wins
    for i, m in enumerate(ko["matches"][0]):
        assert (m["a"], m["b"]) == (br[2 * i], br[2 * i + 1])
        lower = min(m["a"], m["b"], key=lambda x: entrants[x]["rank"])
        assert ko["rounds"][0][i] == lower
    el = magic.elimination(reg, cfg, pid, row, ed)
    ranks = {r.position: r.rank for r in list(el.top_table) + list(el.bottom_table)}
    winners = {br.index(w) for w in ko["rounds"][0]}
    assert {p for p, r in ranks.items() if r == 16} == winners
    assert {p for p, r in ranks.items() if r == 32} == set(range(32)) - winners
    assert (el.next_match_index, el.next_match_time) == (1, 72900)
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 21, 30))
    ko = _ko(ed)
    assert [len(r) for r in ko["rounds"]] == [16, 8, 4, 2] and "final" in ko
    el = magic.elimination(reg, cfg, pid, row, ed)
    ranks = sorted(r.rank for r in list(el.top_table) + list(el.bottom_table))
    assert ranks == [1, 2, 4, 4] + [8] * 4 + [16] * 8 + [32] * 16
    assert el.next_match_index == 5
    champ = min(br, key=lambda x: entrants[x]["rank"])
    assert ko["final"]["a_won"] == (ko["final"]["a"] == champ)


def test_resolve_ko_uses_the_line_up_at_resolution_time(reg, cfg, conn, pid, monkeypatch,
                                                        template):
    fixed(monkeypatch, template, self_power=_strong_if_full)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    assert magic.still_in(ed, pid, at(5, 20)) and ed["final_rank"] == 0
    _weaken(cfg, conn, pid)                           # after round 0, before round 1
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20, 15))
    ko = _ko(ed)
    k, s = ko["own"][-1]
    mine = ko["matches"][k][s]
    assert k == 1 and mine["power"] == [1, 1, 1]
    assert ko["matches"][0][ko["own"][0][1]]["power"] == [STRONG] * 3
    assert ed["final_rank"] == 16
    assert not magic.still_in(ed, pid, at(5, 20, 15))


def test_resolve_ko_never_re_resolves_a_round(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template, self_power=_strong_if_full)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    before, reports = ed["ko"], _count(conn, "fight_reports")
    _weaken(cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20, 10))
    assert ed["ko"] == before and _count(conn, "fight_reports") == reports


def test_own_ko_match_saves_three_reports_of_type_32(reg, cfg, conn, pid, monkeypatch,
                                                     template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    assert _count(conn, "fight_reports") == 45
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    ko = _ko(ed)
    assert ko["own"] == [[0, ko["bracket"].index(0) // 2]]
    rids = ko["matches"][0][ko["own"][0][1]]["reports"]
    assert len(rids) == 3 and _count(conn, "fight_reports") == 48
    types = {r["fight_type"] for r in conn.execute(
        f"SELECT fight_type FROM fight_reports WHERE id IN ({','.join('?' * 3)})", rids)}
    assert types == {32}


def test_failed_resolution_rolls_back(reg, cfg, conn, pid, monkeypatch, template):
    from server.modules import fightreport
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    before, row_before = _ed(conn, pid)["ko"], dict(_row(conn, pid))

    def boom(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(fightreport, "save", boom)
    with pytest.raises(RuntimeError):
        magic.load(reg, conn, cfg, pid, at(5, 20, 5))
    assert _ed(conn, pid)["ko"] == before and dict(_row(conn, pid)) == row_before
    assert _count(conn, "fight_reports") == 45 and _mails(conn, pid) == []


def test_failed_resolve_ko_with_commit_rolls_back(reg, cfg, conn, pid, monkeypatch, template):
    from server.modules import fightreport
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    assert _count(conn, "fight_reports") == 45
    real, calls = fightreport.save, []

    def second_fails(*a, **k):                         # the first report lands, then boom
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("disk full")
        return real(*a, **k)

    monkeypatch.setattr(fightreport, "save", second_fails)
    with pytest.raises(RuntimeError):
        magic.resolve_ko(reg, conn, cfg, pid, _row(conn, pid), ed, at(5, 20), commit=True)
    assert len(calls) == 2
    assert _count(conn, "fight_reports") == 45 and _ed(conn, pid)["ko"] == ed["ko"]


def test_a_newer_stored_edition_is_left_alone(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid, when=at(11, 12))                 # edition 12-12-2026
    before = dict(_row(conn, pid))
    assert before["edition"] == NEXT
    row, ed, info = magic.load(reg, conn, cfg, pid, at(4, 12))  # the clock moved back to 05-12
    assert dict(row) == before and ed is None and info == {"mails": 0, "inspired": 0}
    assert _count(conn, "magic_editions") == 0 and _mails(conn, pid) == []


def test_edition_row_returns_the_previous_edition(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    row, _, _ = magic.load(reg, conn, cfg, pid, at(6, 12))      # edition 12-12, prev 05-12
    prev = magic.edition_row(conn, pid, row["prev_edition"])
    assert prev is not None and (prev["player_id"], prev["edition"]) == (pid, E)
    assert dict(prev) == dict(_ed(conn, pid, E))
    assert magic.edition_row(conn, pid, NEXT) is None


def test_magic_team_has_21_entries_and_angel_info_entry(reg, cfg, template):
    units = [template] * 3
    team = magic.magic_team(reg, cfg, units, None, "a")
    assert len(team) == 21
    angel = next(u for u in template if u["type"] == 2)
    info = cfg.angel_by_star(angel["entry"], angel["star"])["entry"]
    for k in range(3):
        seven = team[k * 7:(k + 1) * 7]
        assert seven[0].type == 2 and seven[0].entry == int(info)
        assert [t.type for t in seven[1:6]] == [1] * 5
        assert (seven[6].entry, seven[6].type, seven[6].ability) == (0, 0, 0)
        assert not any(t.dead for t in seven)
    b = magic.bout(100000, 60000, 5, 5)                  # A wins, alive 2
    b.update(p_a=100000, p_b=60000, n_a=5, n_b=5)
    win = magic.magic_team(reg, cfg, units, [b] * 3, "a")
    lose = magic.magic_team(reg, cfg, units, [b] * 3, "b")
    for k in range(3):
        w, lo = win[k * 7 + 1:k * 7 + 6], lose[k * 7 + 1:k * 7 + 6]
        assert sum(t.dead for t in w) == 3 and all(t.dead for t in lo)
        assert sum(t.kill_num for t in w) == 5 and sum(t.kill_num for t in lo) == 3
        assert sum(t.damage for t in w) == 60000 and sum(t.damage for t in lo) == 60000
        assert not win[k * 7].dead and lose[k * 7].dead       # the angels


def test_group_table_hides_future_rounds(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    gt = magic.group_table(reg, cfg, pid, ed, at(5, 14, 45))
    assert len(gt.records) == 15 and len(gt.grouptableladderrecord) == 16
    assert [r.fight_result for r in gt.records[:3]] == [1, 1, 0]
    assert all(r.fight_result == 0 and r.score == 0 for r in gt.records[2:])
    # a dominant win. O-W21-4: the bots rise to 2.0 x (100000 - r), at most 198,000,
    # so alive = (10 x (P - p) + P) // 2P = 4 per bout -> 9, so 27 a match
    assert (gt.records[0].win_times, gt.records[0].lose_times, gt.records[0].score) == (3, 0, 27)
    assert gt.records[0].fight_time == 52200
    assert (gt.group_score, gt.group_rank, gt.group_global_rank) == (54, 1, 1)
    assert (gt.group_next_index, gt.group_next_time) == (3, 53400)
    done = magic.group_table(reg, cfg, pid, ed, at(5, 17))
    assert (done.group_next_index, done.group_next_time) == (0, 0)
    assert [r.rank for r in done.grouptableladderrecord] == list(range(1, 17))
    assert done.group_rank == ed["group_rank"] == 1


def test_group_table_not_joined_is_empty(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    gt = magic.group_table(reg, cfg, pid, ed, at(5, 15))
    assert len(gt.records) == 0 and len(gt.grouptableladderrecord) == 0


def test_elimination_positions_and_halves(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    el = magic.elimination(reg, cfg, pid, row, ed)
    assert [r.position for r in el.top_table] == list(range(16))
    assert [r.position for r in el.bottom_table] == list(range(16, 32))
    cells = list(el.top_table) + list(el.bottom_table)
    assert all(r.rank == 32 and r.district == 1 for r in cells)
    assert (el.next_match_index, el.next_match_time) == (0, 72000)
    assert (el.morale, el.morale_diamond, el.morale_max) == (0, 2000, 100)
    assert all((r.red_packets, r.red_packets_rest, r.get_red_packet) == (5, 5, True)
               for r in cells)


def test_ko_report_screen_index_is_global(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    entrants, br = json.loads(ed["entrants"]), _ko(ed)["bracket"]
    rep = magic.ko_report(reg, cfg, pid, row, ed, 0, 8)
    assert rep.attacker_id == bots.BOT_OBJ_BASE + entrants[br[16]]["rank"]
    assert rep.defender_id == bots.BOT_OBJ_BASE + entrants[br[17]]["rank"]
    assert rep.final_result == 0 and len(rep.reports) == 0
    assert (rep.attacker_morale, rep.defender_morale) == (0, 0)
    assert len(rep.attacker_team) == len(rep.defender_team) == 21
    assert rep.fight_time == 72000
    with pytest.raises(ValueError):
        magic.ko_report(reg, cfg, pid, row, ed, 0, 16)
    with pytest.raises(ValueError):
        magic.ko_report(reg, cfg, pid, row, ed, 1, 0)        # round 1's pairs not known yet
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20, 1))
    rep = magic.ko_report(reg, cfg, pid, row, ed, 0, 8)
    assert rep.final_result in (1, 2) and list(rep.reports) == [0, 0, 0]
    assert len(rep.fight_results) == 3


def test_final_report_unplayed_is_not_built(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 21))
    assert len(_ko(ed)["rounds"]) == 4
    with pytest.raises(ValueError):
        magic.ko_report(reg, cfg, pid, row, ed, 4, 0)
    fi = magic.final_info(reg, cfg, pid, row, ed)
    assert fi.champion == 0 and fi.player1 and fi.player2 and fi.fight_time == 77400
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 21, 30))
    rep = magic.ko_report(reg, cfg, pid, row, ed, 4, 0)
    assert rep.final_result in (1, 2) and rep.match_index == 4
    assert magic.final_info(reg, cfg, pid, row, ed).champion in (1, 2)


def test_ko_match_refusals_raise_nofight():
    assert issubclass(magic.NoFight, ValueError)
    ko = {"bracket": list(range(32)), "rounds": [list(range(0, 32, 2))], "matches": [[{}] * 16]}
    for k, s in ((5, 0),            # no such round
                 (0, 16), (1, 8),   # screens past the round's pairs
                 (2, 0),            # round 2's pairs not known yet
                 (4, 0), (4, 1)):   # the unplayed final
        with pytest.raises(magic.NoFight):
            magic._ko_match(ko, k, s)
    assert magic._ko_match(ko, 0, 8)[:2] == (16, 17)


def test_check_lineup_full_rule_and_codes(cfg, conn, pid):
    ok = _lineup(cfg)
    assert magic.check_lineup(conn, pid, ok) == (0, "")
    four = list(ok)
    four[2] = 0                                          # 3 empty slots + 1 = 4 zeros
    assert magic.check_lineup(conn, pid, four)[0] == 338127
    assert magic.check_lineup(conn, pid, ok[:20])[0] == 338127
    reuse = list(ok)
    reuse[8] = ok[1]
    assert magic.check_lineup(conn, pid, reuse)[0] == 338127
    unowned = list(ok)
    unowned[1] = 999999
    assert magic.check_lineup(conn, pid, unowned)[0] == 327941
    no_angel = list(ok)
    no_angel[0] = 799999
    assert magic.check_lineup(conn, pid, no_angel)[0] == 328457
    # knock-out: only units of the signed set
    extra = _hero_entries(cfg)[15]
    outside = list(ok)
    outside[1] = extra
    assert magic.check_lineup(conn, pid, outside)[0] == 0
    assert magic.check_lineup(conn, pid, outside, signed=ok)[0] == 338127
    swapped = list(ok)
    swapped[1], swapped[8] = ok[8], ok[1]
    assert magic.check_lineup(conn, pid, swapped, signed=ok) == (0, "")


def test_state_push_only_on_change(reg, cfg):
    from server.net.server import Session
    s = Session(writer=None, peer="t", bound_port=0)
    assert magic.state_push(reg, cfg, s, at(5, 14)) is False and s.outbox == []
    s.data["magic_state"] = 0
    assert magic.state_push(reg, cfg, s, at(5, 13)) is False and s.outbox == []
    assert magic.state_push(reg, cfg, s, at(5, 14)) is True
    assert [(sv, cmd, m.magic_state) for sv, cmd, m in s.outbox] == [(153, 2026, 1)]
    assert s.data["magic_state"] == 1
    assert magic.state_push(reg, cfg, s, at(5, 14, 1)) is False and len(s.outbox) == 1


def test_qualified_flags_the_32_only(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    assert magic.qualified(ed, pid) and not magic.qualified(ed, pid + 1)


@pytest.mark.parametrize("share, lo, hi", [
    # O-W21-4: re-measured over the same 100 seeds with FIT_RAISE_MAX 2.0 (the
    # owner's choice) and pinned at the measured value +- 5. 1.0 measures 69, 0, 0,
    # 69, 100: only the strong row moves, as 352 of its 381 bot teams are raised
    # and the 26 bots of scale > 1 end up stronger than the account
    (None, 64, 74),     # the account's own teams, at the field median (7,728-7,839 vs 7,782): 69
    (0.01, 0, 5),       # near empty: 0
    (0.5, 0, 5),        # weak: 0
    (1.0, 64, 74),      # mid-strength: 69
    (1.5, 64, 74),      # strong: 69 (100 with the cut-only field)
])
def test_qualify_rate_follows_strength(reg, cfg, conn, pid, share, lo, hi):
    # O-W17-8, O-W18-14 (run 32 row 13): the real-account model. A level-72
    # player whose three teams are built from its own heroes (or scaled to
    # `share` x the median bot team), against the 127 real stock bots built
    # for it; the group draw varies over 100 edition seeds. Unfitted the
    # account sits in the middle of the scattered stock field and qualifies
    # in 2 of 100.
    conn.execute("UPDATE players SET level = 72 WHERE id = ?", (pid,))
    conn.execute("UPDATE heroes SET level = 72 WHERE player_id = ?", (pid,))
    conn.commit()
    cache = {}
    me = magic._entrant(reg, cfg, conn, pid, 0, cache, teams=magic._teams(json.dumps(_lineup(cfg))))
    field = [magic._entrant(reg, cfg, conn, pid, r, cache) for r in magic.lead_ranks(127)]
    if share is not None:
        median = statistics.median(p for e in field for p in e["power"])
        me = {**me, "power": [round(share * median)] * 3}
    fitted = magic.fit_bots(reg, cfg, [me] + field)
    n = 100
    got = sum(0 in magic.qualifiers(fitted, magic.make_groups(seed, E, 128, 16))
              for seed in range(n))
    assert lo <= got <= hi, f"{got}/{n} qualify"


def test_run32_account_power_reaches_knockout(reg, cfg, conn, pid, monkeypatch, template):
    # Run 32 row 13: the account's teams are about 41k each; the stock bots'
    # teams totalled 104,124 at rank 1000 and 138,441 at rank 1997, so per
    # team 34,708-46,147 and not ordered by rank. Unfitted the account came
    # 59th; fitted (O-W18-14) it qualified. O-W21-4: every bot team now sits
    # at min(41,444 x scale, 2.0 x natural), which is the cap for this whole
    # field (2.0 x 34,708 > 41,444 x 1.05), so the bots of scale > 1 (ranks
    # below ~1200) are all stronger than the account; in this draw it misses
    # the knock-out, and no bot team is above 41,444 x scale.
    mine = 41_444
    lo, hi = 104_124 // 3, 138_441 // 3
    fixed(monkeypatch, template, self_power=lambda teams: mine,
          bot_power=lambda r: lo + (r * 7919) % (hi - lo + 1))
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    assert not magic.qualified(ed, pid)
    for e in json.loads(ed["entrants"])[1:]:
        cap = round(mine * bots.scale(cfg, e["rank"]))
        assert e["power"] == [cap] * 3


def test_not_joined_edition_keeps_stock_bots(reg, cfg, conn, pid, monkeypatch, template):
    # O-W18-14 fits only when the player joined: far above any cap, kept.
    fixed(monkeypatch, template, bot_power=lambda r: 10**9 + r)
    magic.load(reg, conn, cfg, pid, at(4, 12))
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    entrants = json.loads(ed["entrants"])
    assert [e["power"] for e in entrants] == [[10**9 + r] * 3 for r in magic.lead_ranks(128)]


def test_knockout_uses_power_frozen_at_form(reg, cfg, conn, pid, monkeypatch, template):
    # O-W18-14: a line-up refilled after the formation gains nothing in the
    # knock-out; the bots were fitted to the power stored in entrants[0].
    power = {"now": 200_000}
    fixed(monkeypatch, template, self_power=lambda teams: power["now"])
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    assert json.loads(ed["entrants"])[0]["power"] == [200_000] * 3
    power["now"] = 10**9
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    ko = _ko(ed)
    k, i = ko["own"][0]
    rec = ko["matches"][k][i]
    assert rec["power"] == [200_000] * 3
    assert all(200_000 in (b["p_a"], b["p_b"]) for b in rec["bouts"])


def _header_powers(reg, conn, rids):
    """The attacker header fightAbility of each stored report."""
    cls = reg.message_class("FightReporterRes")
    out = []
    for rid in rids:
        body = conn.execute("SELECT body FROM fight_reports WHERE id = ?", (rid,)).fetchone()
        out.append(int(cls.FromString(bytes(body["body"])).teams[0].team.fightAbility))
    return out


def test_knockout_report_header_shows_the_frozen_power(reg, cfg, conn, pid, monkeypatch,
                                                        template):
    # O-W19-10: the report header shows the capped power the match was decided
    # on, not the refilled live line-up.
    power = {"now": 200_000}
    fixed(monkeypatch, template, self_power=lambda teams: power["now"])
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    power["now"] = 10**9
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    ko = _ko(ed)
    rids = [r for k, i in ko["own"] for r in ko["matches"][k][i]["reports"]]
    assert rids
    assert _header_powers(reg, conn, rids) == [200_000] * len(rids)


def test_group_report_header_equals_the_entrant_power(reg, cfg, conn, pid, monkeypatch,
                                                       template):
    fixed(monkeypatch, template, self_power=lambda teams: 123_456)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    me = json.loads(ed["entrants"])[0]
    for m in json.loads(ed["own_matches"]):
        assert _header_powers(reg, conn, m["reports"]) == list(me["power"])


def _own_ko(reg, cfg, conn, pid, ed):
    """(the player's first knock-out record, the match view's per-team sums of
    the player's unit abilities)."""
    ko = _ko(ed)
    k, i = ko["own"][0]
    rec = ko["matches"][k][i]
    row = conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()
    rep = magic.ko_report(reg, cfg, pid, row, ed, k, i)
    side = rep.attacker_team if rec["a"] == 0 else rep.defender_team
    return rec, [sum(int(u.ability) for u in side[7 * t:7 * t + 7]) for t in range(3)]


def _powered(template, each):
    return [{**u, "power": each} for u in json.loads(json.dumps(template))]


def test_knockout_unit_rows_sum_to_the_decided_power(reg, cfg, conn, pid, monkeypatch,
                                                     template):
    # Run 35 row 9: a line-up refilled after the formation is decided on the
    # frozen power; its stored unit rows (the match view) sum to that power.
    tpl = _powered(template, 100_003)
    assert sum(u["power"] for u in tpl) > 200_000
    power = {"now": 200_000}
    fixed(monkeypatch, tpl, self_power=lambda teams: power["now"])
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    power["now"] = 10**9
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    rec, view = _own_ko(reg, cfg, conn, pid, ed)
    assert rec["power"] == [200_000] * 3
    assert [sum(u["power"] for u in t) for t in rec["units"]] == [200_000] * 3
    assert view == [200_000] * 3
    for t in rec["units"]:
        assert max(u["power"] for u in t) - min(u["power"] for u in t) <= 1
    assert _header_powers(reg, conn, rec["reports"]) == [200_000] * 3


def test_knockout_unit_rows_untouched_when_not_capped(reg, cfg, conn, pid, monkeypatch,
                                                      template):
    # Live power at or below the frozen one: the unit rows stay as they are.
    tpl = _powered(template, 30_001)
    fixed(monkeypatch, tpl, self_power=lambda teams: 200_000)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
    rec, view = _own_ko(reg, cfg, conn, pid, ed)
    assert rec["power"] == [200_000] * 3
    assert rec["units"] == magic._strip({"teams": [tpl] * 3})["teams"]
    assert view == [sum(u["power"] for u in tpl)] * 3


def test_fit_bots_cuts_strong_and_raises_weak_bots(reg, cfg, template):
    # O-W21-4 (was test_fit_bots_never_raises_a_bot, O-W18-14): a bot above the
    # cap is cut to it; a bot below it rises to min(cap, 2.0 x natural)
    team = json.loads(json.dumps(template))
    me = {"rank": 0, "power": [100, 100, 100], "teams": [team] * 3}
    weak = {"rank": 1000, "power": [50, 50, 50], "teams": [team] * 3}
    strong = {"rank": 1000, "power": [500, 50, 500], "teams": [team] * 3}
    out = magic.fit_bots(reg, cfg, [me, weak, strong])
    cap = round(100 * bots.scale(cfg, 1000))
    assert out[0] is me and out[1]["power"] == [min(cap, 100)] * 3
    assert out[2]["power"] == [cap, min(cap, 100), cap]
    assert sum(u["power"] for u in out[2]["teams"][1]) == min(cap, 100)
    f = cap / 500
    # O-W20-11: the cut rows sum to the cap (largest remainder); the fight
    # bytes keep the stats cut by f
    assert sum(u["power"] for u in out[2]["teams"][0]) == cap
    units = magic._parse_units(reg, out[2]["teams"][0])
    assert [int(u.ability) for u in units] == [round(u["power"] * f) for u in team]
    # the floor: 0.8 x the field median (50) = 40, above a 10-power player's cap
    low = magic.fit_bots(reg, cfg, [{**me, "power": [10, 10, 10]}, weak, strong])
    assert low[1]["power"] == [40, 40, 40] and low[2]["power"] == [40, 40, 40]


def test_fit_bots_raises_a_weak_bot_toward_the_player_times_scale(reg, cfg, template):
    # O-W21-4: 2.0 x 90 = 180 is above the cap 100 x scale(1000), so the bot
    # stops at the cap, the player's team k x scale(rank)
    team = json.loads(json.dumps(template))
    me = {"rank": 0, "power": [100, 100, 100], "teams": [team] * 3}
    weak = {"rank": 1000, "power": [90, 90, 90], "teams": [team] * 3}
    cap = round(100 * bots.scale(cfg, 1000))
    assert 90 < cap < 180
    out = magic.fit_bots(reg, cfg, [me, weak])
    assert out[1]["power"] == [cap] * 3
    assert [sum(u["power"] for u in t) for t in out[1]["teams"]] == [cap] * 3


def test_fit_bots_raise_stops_at_fit_raise_max_times_natural(reg, cfg, template):
    # O-W21-4: a bot far below the cap rises only to round(2.0 x natural)
    team = json.loads(json.dumps(template))
    me = {"rank": 0, "power": [1000, 1000, 1000], "teams": [team] * 3}
    weak = {"rank": 1000, "power": [100, 200, 333], "teams": [team] * 3}
    assert magic.FIT_RAISE_MAX == 2.0
    out = magic.fit_bots(reg, cfg, [me, weak])
    assert out[1]["power"] == [200, 400, 666]
    assert [sum(u["power"] for u in t) for t in out[1]["teams"]] == [200, 400, 666]


def test_fit_raise_max_1_restores_the_cut_only_field(reg, cfg, template, monkeypatch):
    # O-W21-4 alternative: FIT_RAISE_MAX = 1.0 is the O-W18-14 cut-only field
    monkeypatch.setattr(magic, "FIT_RAISE_MAX", 1.0)
    team = json.loads(json.dumps(template))
    me = {"rank": 0, "power": [100, 100, 100], "teams": [team] * 3}
    weak = {"rank": 1000, "power": [50, 50, 50], "teams": [team] * 3}
    strong = {"rank": 1000, "power": [500, 50, 500], "teams": [team] * 3}
    out = magic.fit_bots(reg, cfg, [me, weak, strong])
    cap = round(100 * bots.scale(cfg, 1000))
    assert out[0] is me and out[1]["power"] == [50, 50, 50]
    assert out[1]["teams"] == [team] * 3
    assert out[2]["power"] == [cap, 50, cap]
    assert out[2]["teams"][1] == team
    low = magic.fit_bots(reg, cfg, [{**me, "power": [10, 10, 10]}, weak, strong])
    assert low[1]["power"] == [40, 40, 40] and low[2]["power"] == [40, 40, 40]


def test_raised_bot_rows_and_fight_stats_sum_to_the_target(reg, cfg, template):
    # O-W21-4 keeps O-W20-11 for a raised bot: its unit rows sum exactly to
    # the raised power and its fight units carry the stats x target / natural
    natural, target = 40_000, 80_000
    team = magic._rows_to(json.loads(json.dumps(template)), natural)
    assert sum(u["power"] for u in team) == natural
    me = {"rank": 0, "power": [100_000] * 3, "teams": [team] * 3}
    weak = {"rank": 1000, "power": [natural] * 3, "teams": [team] * 3}
    out = magic.fit_bots(reg, cfg, [me, weak])
    assert out[1]["power"] == [target] * 3
    f = target / natural
    want = [bots.routed(SimpleNamespace(units=(u,)), f)[0]
            for u in magic._parse_units(reg, team)]
    for t in out[1]["teams"]:
        assert sum(u["power"] for u in t) == target
        units = magic._parse_units(reg, t)
        assert [int(u.ability) for u in units] == [round(u["power"] * f) for u in team]
        assert abs(sum(int(u.ability) for u in units) - target) <= len(team)
        assert [u.unit for u in units] == [w.unit for w in want]


def test_not_qualified_when_weak(reg, cfg, conn, pid, monkeypatch, template):
    # Power 0 loses every bout to the floored bots (O-W18-14), whatever the draw.
    fixed(monkeypatch, template, self_power=lambda teams: 0)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20, 30))
    assert not magic.qualified(ed, pid) and not magic.still_in(ed, pid, at(5, 20, 30))
    assert ed["final_rank"] == 0


def test_still_in_ends_at_the_first_lost_round(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template, self_power=_strong_if_full)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    assert magic.still_in(ed, pid, at(5, 18, 5))
    magic.load(reg, conn, cfg, pid, at(5, 20))
    _weaken(cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20, 15))
    assert magic.still_in(ed, pid, at(5, 20, 14))       # round 1 not yet fought then
    assert not magic.still_in(ed, pid, at(5, 20, 15))


def test_packet_carriers_are_the_bot_qualifiers_and_finalists(reg, cfg, conn, pid,
                                                              monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    entrants, br = json.loads(ed["entrants"]), _ko(ed)["bracket"]
    c1 = magic.packet_carriers(ed, magic.CATALOG_KO)
    assert pid not in c1 and len(c1) == 31
    assert c1 == {bots.BOT_OBJ_BASE + entrants[i]["rank"] for i in br if i != 0}
    assert magic.packet_carriers(ed, magic.CATALOG_FINAL) == set()
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 21))
    finalists = _ko(ed)["rounds"][3]
    assert 0 in finalists                                # the dominant player
    c2 = magic.packet_carriers(ed, magic.CATALOG_FINAL)
    assert c2 == {bots.BOT_OBJ_BASE + entrants[i]["rank"] for i in finalists if i != 0}
    assert len(c2) == 1 and pid not in c2


def test_packets_rest_drops_by_one_after_a_grab(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid, inspires=2)
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    carrier = sorted(magic.packet_carriers(ed, 1))[0]
    assert magic.packets_rest(row, ed, carrier, 1) == 5
    assert magic.packets_rest(row, ed, carrier, 2) == 0          # not a finalist
    assert magic.packets_rest(row, ed, pid, 1) == 10             # 5 x inspires
    assert magic.packets_rest(row, ed, 7, 1) == 0                # not a carrier
    _set(conn, pid, grabbed=json.dumps([f"1:{carrier}"]))
    row = _row(conn, pid)
    assert magic.packets_rest(row, ed, carrier, 1) == 4
    el = magic.elimination(reg, cfg, pid, row, ed)
    cells = list(el.top_table) + list(el.bottom_table)
    cell = next(r for r in cells if r.owner == carrier)
    assert (cell.red_packets, cell.red_packets_rest, cell.get_red_packet) == (5, 4, False)
    me = next(r for r in cells if r.owner == pid)
    assert (me.red_packets, me.red_packets_rest, me.get_red_packet) == (10, 10, False)


def test_prev_views_read_the_stored_edition(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    row, _, _ = magic.load(reg, conn, cfg, pid, at(6, 12))      # catch-up, then edition 12-12
    assert (row["prev_edition"], row["prev_join"]) == (E, 1)

    def boom(*a, **k):
        raise AssertionError("built an entrant")

    monkeypatch.setattr(magic, "_entrant", boom)
    monkeypatch.setattr(bots, "bot", boom)
    el, fi = magic.prev_views(reg, conn, cfg, pid, row["prev_edition"])
    assert len(el.top_table) == len(el.bottom_table) == 16 and el.next_match_index == 5
    assert fi.champion in (1, 2)
    assert pid == (fi.player1 if fi.champion == 1 else fi.player2)   # the player won
    cells = list(el.top_table) + list(el.bottom_table)
    assert not any(r.get_red_packet for r in cells)
    assert magic.prev_views(reg, conn, cfg, pid, "2026-11-28") is None


def test_table_id_is_the_group_round_number(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 14))
    gt = magic.group_table(reg, cfg, pid, ed, at(5, 17))
    assert [r.table_id for r in gt.records] == list(range(1, 16))
    assert [r.match_index for r in gt.records] == list(range(1, 16))
    rep = magic.group_report(reg, cfg, pid, ed, 3, at(5, 17))
    assert rep.match_index == 3 and rep.fight_time == 52200 + 2 * 600
    assert rep.final_result == 1 and len(rep.reports) == 3
    # O-W21-4: the bot rises to 2.0 x, at most 198,000, so 4 alive -> 9 a bout
    assert list(rep.attacker_score) == [9, 9, 9] and rep.score == 27
    future = magic.group_report(reg, cfg, pid, ed, 15, at(5, 15))
    assert future.final_result == 0 and len(future.reports) == 0
    for bad in (0, 16):
        with pytest.raises(ValueError):
            magic.group_report(reg, cfg, pid, ed, bad, at(5, 17))


# -- auto-inspire (O-W20-10) ------------------------------------------------------


def _diamond(conn, pid):
    return int(conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])


def _auto(conn, pid, diamond):
    conn.execute("UPDATE players SET diamond = ? WHERE id = ?", (diamond, pid))
    _set(conn, pid, auto_inspire=1)


def _own_round_0(ed):
    ko = _ko(ed)
    k, i = ko["own"][0]
    assert k == 0
    rec = ko["matches"][k][i]
    return rec["morale"][0 if rec["a"] == 0 else 1]


def test_auto_inspire_fills_morale_to_the_cap_before_round_1_resolves(reg, cfg, conn, pid,
                                                                        monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _auto(conn, pid, 30_000)
    row, ed, info = magic.load(reg, conn, cfg, pid, at(5, 20))
    assert info["inspired"] == 10
    assert _diamond(conn, pid) == 0
    assert (row["morale"], row["inspires"]) == (100, 10)
    assert _own_round_0(ed) == 100
    row, _, info = magic.load(reg, conn, cfg, pid, at(5, 20, 15))   # full: nothing to buy
    assert info["inspired"] == 0 and row["morale"] == 100


def test_auto_inspire_stops_when_diamonds_run_out(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _auto(conn, pid, 10_000)
    row, _, info = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    assert info["inspired"] == 4                         # 2000 + 2000 + 2500 + 2500
    assert _diamond(conn, pid) == 1000
    assert (row["morale"], row["inspires"]) == (40, 4)


@pytest.mark.parametrize("case", ["group stage", "not qualified", "knocked out", "final over"])
def test_auto_inspire_only_while_still_in_and_in_states_3_to_5(reg, cfg, conn, pid, monkeypatch,
                                                                 template, case):
    power = {"not qualified": lambda teams: 0, "knocked out": _strong_if_full}.get(case)
    fixed(monkeypatch, template, self_power=power)
    _join(reg, cfg, conn, pid)
    if case == "group stage":
        _auto(conn, pid, 30_000)
        row, _, info = magic.load(reg, conn, cfg, pid, at(5, 15))
    elif case == "not qualified":
        _auto(conn, pid, 30_000)
        row, _, info = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    elif case == "knocked out":
        magic.load(reg, conn, cfg, pid, at(5, 18, 5))
        _weaken(cfg, conn, pid)
        _, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 20))
        assert not magic.still_in(ed, pid, at(5, 20, 5))
        _auto(conn, pid, 30_000)
        row, _, info = magic.load(reg, conn, cfg, pid, at(5, 20, 5))
    else:
        _auto(conn, pid, 30_000)
        row, _, info = magic.load(reg, conn, cfg, pid, at(5, 21, 40))
    assert info["inspired"] == 0
    assert _diamond(conn, pid) == 30_000
    assert (row["morale"], row["inspires"]) == (0, 0)


def test_auto_inspire_adds_packets_and_vip_xp(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _auto(conn, pid, 30_000)
    xp = int(conn.execute("SELECT vip_xp FROM players WHERE id = ?", (pid,)).fetchone()[0])
    row, ed, _ = magic.load(reg, conn, cfg, pid, at(5, 18, 5))
    assert magic.packets_rest(row, ed, pid, magic.CATALOG_KO) == 50       # 5 x 10 inspires
    assert int(conn.execute("SELECT vip_xp FROM players WHERE id = ?",
                            (pid,)).fetchone()[0]) == xp + 30_000


def test_auto_inspire_off_spends_nothing(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    conn.execute("UPDATE players SET diamond = 30000 WHERE id = ?", (pid,))
    conn.commit()
    row, ed, info = magic.load(reg, conn, cfg, pid, at(5, 20))
    assert info["inspired"] == 0 and _diamond(conn, pid) == 30_000
    assert (row["morale"], row["inspires"]) == (0, 0)
    assert _own_round_0(ed) == 0


def test_failed_auto_inspire_rolls_back_the_load(reg, cfg, conn, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    _auto(conn, pid, 30_000)
    before, row_before = _ed(conn, pid)["ko"], dict(_row(conn, pid))
    conn.execute("CREATE TRIGGER boom BEFORE UPDATE OF morale ON magic"
                 " BEGIN SELECT RAISE(ABORT, 'boom'); END")
    conn.commit()
    with pytest.raises(Exception, match="boom"):
        magic.load(reg, conn, cfg, pid, at(5, 20))
    assert _diamond(conn, pid) == 30_000
    assert dict(_row(conn, pid)) == row_before and _ed(conn, pid)["ko"] == before
    assert _count(conn, "fight_reports") == 45 and _mails(conn, pid) == []


# -- peak unit sums (O-W20-11) ----------------------------------------------------


def test_formed_unit_rows_sum_to_the_team_power(reg, cfg, conn, pid):
    cache = {}
    me = magic._entrant(reg, cfg, conn, pid, 0, cache,
                        teams=magic._teams(json.dumps(_lineup(cfg))))
    bot = magic._entrant(reg, cfg, conn, pid, 1000, cache)
    for e in (me, bot):
        assert [sum(u["power"] for u in t) for t in e["teams"]] == e["power"]


def test_fitted_bot_rows_sum_to_the_capped_power(reg, cfg, template):
    team = json.loads(json.dumps(template))
    natural = sum(u["power"] for u in team)
    s = bots.scale(cfg, 1000)
    for share in (0.85, 0.87, 0.9, 0.93, 0.97):
        me = {"rank": 0, "power": [round(natural * share / s)] * 3, "teams": [team] * 3}
        bot = {"rank": 1000, "power": [natural] * 3, "teams": [team] * 3}
        out = magic.fit_bots(reg, cfg, [me, bot])
        cap = round(me["power"][0] * s)
        assert cap < natural and out[1]["power"] == [cap] * 3
        assert [sum(u["power"] for u in t) for t in out[1]["teams"]] == [cap] * 3, share
