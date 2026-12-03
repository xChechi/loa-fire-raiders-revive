"""The peak PvP core (plan B2 Wave 11 A3): calendar, rows, entrants, groups,
settlement, bouts, the bracket, views and reports."""

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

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
    r127 = magic.lead_ranks(127)
    assert r127[0] == 1 and r127[1] == 16 and r127[-1] == 1998
    r128 = magic.lead_ranks(128)
    assert len(r128) == 128 and r128[0] == 1 and r128[1] == 16 and r128[127] == 1998
    for ranks in (r127, r128):
        assert len(set(ranks)) == len(ranks)
        assert all(b - a >= 15 for a, b in zip(ranks, ranks[1:]))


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
    assert ed is None and info == {"mails": 0}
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
    assert magic.load(reg, conn, cfg, pid, at(5, 17, 59))[2] == {"mails": 0}
    assert magic.load(reg, conn, cfg, pid, at(5, 18))[2] == {"mails": 1}
    got = _mails(conn, pid, magic.MAIL_GROUP)
    assert len(got) == 1 and got[0]["body"] == "3"
    assert json.loads(got[0]["attachments"]) == [[79, 0, 360]]
    assert magic.load(reg, conn, cfg, pid, at(5, 18, 30))[2] == {"mails": 0}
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
        assert magic.load(reg, conn, cfg, pid, when)[2] == {"mails": 0}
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
    assert info == {"mails": 2}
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
