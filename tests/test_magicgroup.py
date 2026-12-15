"""Peak PvP entry, sign-up and group stage (plan B2 Wave 11 B1): 153_2001,
153_2003, 153_2005, 153_2011, 153_2013, and roll_season for login."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, magic, magicgroup, notify
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

E = "2026-12-05"            # the reference edition (Saturday)
NEXT = "2026-12-12"
ANGELS = (500000, 600000, 700000)


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute (explicit month)."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


class FailingConn:
    """A connection whose execute raises on SQL starting with `prefix`."""

    def __init__(self, conn, prefix: str) -> None:
        self._conn, self._prefix = conn, prefix

    def execute(self, sql, *args):
        if sql.lstrip().startswith(self._prefix):
            raise RuntimeError(f"forced: {self._prefix}")
        return self._conn.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._conn, name)


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


@pytest.fixture
def conn(settings):
    c = connect(settings.db_path)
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


@pytest.fixture
def clock():
    return Clock(at(4, 12))         # Friday: sign-up of edition 05-12


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return magicgroup.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (153, 2001): "MagicStateReq",
    (153, 2003): "MagicEnterReq",
    (153, 2005): "MagicJoinReq",
    (153, 2011): "MagicGroupReq",
    (153, 2013): "MagicGroupReportReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


def _row(conn, pid):
    return conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()


def _set(conn, pid, **cols):
    conn.execute("UPDATE magic SET " + ", ".join(f"{k} = ?" for k in cols)
                 + " WHERE player_id = ?", (*cols.values(), pid))
    conn.commit()


def _join(reg, cfg, conn, pid, when=None):
    """Create the row (load at `when`) and sign up with the five-hero line-up."""
    magic.load(reg, conn, cfg, pid, when or at(4, 12))
    _set(conn, pid, joined=1, lineup=json.dumps(_lineup(cfg)))


def _count(conn, table):
    return sum(1 for _ in conn.execute(f"SELECT * FROM {table}"))


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


# -- the fixed-power helper (plan "Fixtures", as tests/test_magic.py) -----------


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
    """Replace magic._entrant: every team has the template's units; a bot of
    rank r has power bot_power(r) per team (default 100000 - r), the player
    self_power(teams) (default 1,000,000: it wins everything)."""
    self_power = self_power or (lambda teams: 1_000_000)
    bot_power = bot_power or (lambda r: 100_000 - r)

    def fake(registry, cfg, conn, pid, rank, cache, teams=None):
        p = self_power(teams) if rank == 0 else bot_power(rank)
        return {"rank": rank, "name": "self" if rank == 0 else f"bot {rank}", "level": 75,
                "avatar": 1, "avatar_type": 2, "power": [p] * 3,
                "teams": [json.loads(json.dumps(template)) for _ in range(3)]}

    monkeypatch.setattr(magic, "_entrant", fake)


# -- imports --------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.magicgroup", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_five_ids(hs):
    assert set(hs) == {(153, 2001), (153, 2003), (153, 2005), (153, 2011), (153, 2013)}


# -- 153_2001 -------------------------------------------------------------------


def test_state_answers_at_any_level_and_writes_nothing(reg, hs, session, conn, pid, clock):
    conn.execute("UPDATE players SET level = 10 WHERE id = ?", (pid,))
    conn.commit()
    before = {t: _count(conn, t) for t in ("magic", "magic_editions", "mails", "fight_reports")}
    for when, state in ((at(4, 12), 0), (at(5, 14, 45), 2), (at(5, 23), 99)):
        clock.t = when
        res = _call(reg, hs, session, (153, 2001))
        assert res.match_state == state and session.reply_status == 0
    assert {t: _count(conn, t) for t in before} == before
    assert session.outbox == []


def test_state_sets_the_session_reference(reg, hs, session, clock):
    assert "magic_state" not in session.data
    _call(reg, hs, session, (153, 2001))
    assert session.data["magic_state"] == 0
    clock.t = at(5, 14)
    _call(reg, hs, session, (153, 2001))
    assert session.data["magic_state"] == 1


# -- 153_2003 -------------------------------------------------------------------


def test_enter_below_60_refused_327957_in_header(reg, hs, session, conn, pid):
    conn.execute("UPDATE players SET level = 59 WHERE id = ?", (pid,))
    conn.commit()
    res = _call(reg, hs, session, (153, 2003))
    assert session.reply_status == 327957
    assert res.ListFields() == []
    assert _count(conn, "magic") == 0                  # refused before the load


def test_enter_off_season_answers_99(reg, hs, session, clock):
    clock.t = at(5, 23)
    res = _call(reg, hs, session, (153, 2003))
    assert session.reply_status == 0
    assert res.match_state == 99 and res.is_join is False


def test_enter_signup_without_row_has_21_zeros_and_prev_join_false(reg, hs, session, conn,
                                                                   pid):
    res = _call(reg, hs, session, (153, 2003))
    assert session.reply_status == 0
    assert res.match_state == 0
    assert list(res.lineup) == [0] * 21
    assert res.is_join is False and res.prev_join is False and res.is_elimination is False
    assert res.HasField("prev_join") and res.HasField("is_join")
    assert not res.HasField("group_table")
    assert not res.HasField("elimination_table")
    assert not res.HasField("elimination_final_info")
    assert _row(conn, pid)["edition"] == E                    # load made the row


def test_enter_signup_after_join_echoes_the_line_up(reg, hs, session, cfg):
    _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    res = _call(reg, hs, session, (153, 2003))
    assert res.is_join is True and list(res.lineup) == _lineup(cfg)


def test_enter_in_group_stage_carries_the_group_table(reg, hs, session, conn, pid, cfg,
                                                      clock, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 14, 45)
    res = _call(reg, hs, session, (153, 2003))
    assert res.match_state == 2 and res.is_join is True
    assert len(res.group_table.records) == 15
    assert (res.group_table.group_next_index, res.group_table.group_next_time) == (3, 53400)
    assert not res.HasField("elimination_table")
    assert res.is_elimination is True          # the dominant player is among the 32


def test_enter_in_ko_and_final_states(reg, hs, session, conn, pid, cfg, clock, monkeypatch,
                                      template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 18, 5)                      # state 3
    res = _call(reg, hs, session, (153, 2003))
    assert res.match_state == 3
    assert len(res.elimination_table.top_table) == len(res.elimination_table.bottom_table) == 16
    assert not res.HasField("elimination_final_info")
    clock.t = at(5, 21, 45)                     # state 6, the final played
    res = _call(reg, hs, session, (153, 2003))
    assert res.match_state == 6
    assert res.elimination_table.next_match_index == 5
    fi = res.elimination_final_info
    assert fi.champion in (1, 2)
    assert pid == (fi.player1 if fi.champion == 1 else fi.player2)   # the dominant player


def test_enter_not_joined_in_ko_sees_the_bracket_but_no_group_table(reg, hs, session, clock,
                                                                    monkeypatch, template):
    fixed(monkeypatch, template)
    clock.t = at(5, 18, 5)
    res = _call(reg, hs, session, (153, 2003))
    assert res.is_join is False and res.is_elimination is False
    assert not res.HasField("group_table")
    assert len(res.elimination_table.top_table) == 16


def test_enter_in_signup_carries_the_previous_final_for_review(reg, hs, session, conn, pid,
                                                              cfg, clock, monkeypatch,
                                                              template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    clock.t = at(6, 12)                         # edition 12-12 sign-up, prev 05-12
    res = _call(reg, hs, session, (153, 2003))
    assert res.match_state == 0 and res.is_join is False and res.prev_join is True
    assert res.elimination_table.next_match_index == 5
    assert len(res.elimination_table.top_table) == 16
    cells = list(res.elimination_table.top_table) + list(res.elimination_table.bottom_table)
    assert not any(c.get_red_packet for c in cells)
    fi = res.elimination_final_info
    assert fi.champion in (1, 2)
    assert pid == (fi.player1 if fi.champion == 1 else fi.player2)
    assert list(res.lineup) == _lineup(cfg)                  # the line-up is kept


def test_enter_in_signup_without_prev_join_has_no_review(reg, hs, session, conn, pid, cfg,
                                                         clock, monkeypatch, template):
    fixed(monkeypatch, template)
    magic.load(reg, conn, cfg, pid, at(5, 14))      # watched, never joined
    clock.t = at(6, 12)
    res = _call(reg, hs, session, (153, 2003))
    assert res.prev_join is False
    assert not res.HasField("elimination_table")
    assert not res.HasField("elimination_final_info")


# -- 153_2005 -------------------------------------------------------------------


def test_join_in_signup_sets_joined(reg, hs, session, conn, pid, cfg):
    res = _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    assert session.reply_status == 0 and res.ListFields() == []
    row = _row(conn, pid)
    assert row["joined"] == 1 and json.loads(row["lineup"]) == _lineup(cfg)


def test_editor_save_then_change_in_signup(reg, hs, session, conn, pid, cfg):
    """Run 26a outcome 1: the editor's save is itself the sign-up, and a later
    save in state 0 only changes the line-up."""
    _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    swapped = _lineup(cfg)
    swapped[1], swapped[8] = swapped[8], swapped[1]
    _call(reg, hs, session, (153, 2005), lineup=swapped)
    assert session.reply_status == 0
    row = _row(conn, pid)
    assert row["joined"] == 1 and json.loads(row["lineup"]) == swapped


def test_join_with_four_zeros_refused_338127(reg, hs, session, conn, pid, cfg):
    four = _lineup(cfg)
    four[2] = 0
    _call(reg, hs, session, (153, 2005), lineup=four)
    assert session.reply_status == 338127
    assert _row(conn, pid)["joined"] == 0 and _row(conn, pid)["lineup"] == ""


def test_join_with_20_ints_refused_338127(reg, hs, session, cfg):
    _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg)[:20])
    assert session.reply_status == 338127


def test_join_unowned_hero_refused_327941(reg, hs, session, conn, pid, cfg):
    bad = _lineup(cfg)
    bad[1] = 999999
    _call(reg, hs, session, (153, 2005), lineup=bad)
    assert session.reply_status == 327941
    assert _row(conn, pid)["joined"] == 0


def test_join_below_60_refused_327957(reg, hs, session, conn, pid, cfg):
    conn.execute("UPDATE players SET level = 59 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    assert session.reply_status == 327957 and _row(conn, pid) is None


def test_join_in_group_stage_refused_338126(reg, hs, session, conn, pid, cfg, clock,
                                            monkeypatch, template):
    fixed(monkeypatch, template)
    for when in (at(5, 14, 10), at(5, 15), at(5, 21, 45), at(5, 23)):    # states 1, 2, 6, 99
        clock.t = when
        _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
        assert session.reply_status == 338126, datetime.fromtimestamp(when)
    assert _row(conn, pid)["joined"] == 0


def test_ko_change_outside_the_signed_set_refused_338127(reg, hs, session, conn, pid, cfg,
                                                         clock, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 18, 5)                                  # state 3, qualified
    outside = _lineup(cfg)
    outside[1] = _hero_entries(cfg)[15]                     # owned, not signed
    _call(reg, hs, session, (153, 2005), lineup=outside)
    assert session.reply_status == 338127
    assert json.loads(_row(conn, pid)["lineup"]) == _lineup(cfg)
    swapped = _lineup(cfg)
    swapped[1], swapped[8] = swapped[8], swapped[1]
    _call(reg, hs, session, (153, 2005), lineup=swapped)
    assert session.reply_status == 0
    row = _row(conn, pid)
    assert json.loads(row["lineup"]) == swapped and row["joined"] == 1
    assert json.loads(row["signed"]) == _lineup(cfg)        # the frozen set is kept


def test_ko_change_by_non_qualifier_refused_338134(reg, hs, session, conn, pid, cfg, clock,
                                                   monkeypatch, template):
    fixed(monkeypatch, template, self_power=lambda teams: 1)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 18, 5)
    _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    assert session.reply_status == 338134


def test_ko_change_by_a_watcher_refused_338134(reg, hs, session, conn, pid, cfg, clock,
                                               monkeypatch, template):
    fixed(monkeypatch, template)
    clock.t = at(5, 20, 5)                                  # state 4, never joined
    _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    assert session.reply_status == 338134
    assert _row(conn, pid)["lineup"] == ""


# -- 153_2011 -------------------------------------------------------------------


def test_group_table_at_1445_two_rounds_fought(reg, hs, session, conn, pid, cfg, clock,
                                               monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 14, 45)
    res = _call(reg, hs, session, (153, 2011))
    gt = res.group_table
    assert session.reply_status == 0
    assert len(gt.records) == 15 and len(gt.grouptableladderrecord) == 16
    assert [r.fight_result for r in gt.records[:3]] == [1, 1, 0]
    # P 1,000,000 against p = 100000 - r raised by O-W21-4 to 2.0 x, at most 198,000,
    # 5 heroes: alive = (10(P - p) + P) // 2P = 4, so 5 + 4 = 9 a bout, 27 a match,
    # 54 after two rounds
    assert [r.score for r in gt.records[:3]] == [27, 27, 0]
    assert [r.fight_time for r in gt.records[:3]] == [52200, 52800, 53400]
    assert (gt.group_score, gt.group_rank, gt.group_global_rank) == (54, 1, 1)
    assert (gt.group_next_index, gt.group_next_time) == (3, 53400)


def test_group_table_not_joined_is_empty(reg, hs, session, clock, monkeypatch, template):
    fixed(monkeypatch, template)
    clock.t = at(5, 15)
    res = _call(reg, hs, session, (153, 2011))
    assert session.reply_status == 0
    assert res.HasField("group_table")
    assert len(res.group_table.records) == 0 and len(res.group_table.grouptableladderrecord) == 0


def test_group_table_off_season_and_signup_refused_338136(reg, hs, session, cfg, conn, pid,
                                                          clock, monkeypatch, template):
    fixed(monkeypatch, template)                # 23:00 catches up (forms) edition 05-12
    _join(reg, cfg, conn, pid)
    for when in (at(4, 12), at(5, 23)):
        clock.t = when
        res = _call(reg, hs, session, (153, 2011))
        assert session.reply_status == 338136 and res.ListFields() == []


# -- 153_2013 -------------------------------------------------------------------


def test_group_report_of_round_1_has_21_per_side_and_three_reports(reg, hs, session, conn,
                                                                   pid, cfg, clock,
                                                                   monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 17)
    res = _call(reg, hs, session, (153, 2013), table_id=1)
    assert session.reply_status == 0
    assert len(res.attacker_team) == len(res.defender_team) == 21
    assert res.final_result == 1 and res.match_index == 1 and res.fight_time == 52200
    assert len(res.reports) == 3 and all(r > 0 for r in res.reports)
    ids = {int(r) for r in res.reports}
    stored = {int(r["id"]) for r in conn.execute(
        "SELECT id FROM fight_reports WHERE player_id = ?", (pid,))}
    assert ids <= stored
    # O-W21-4: the bot rises to 2.0 x, at most 198,000, so 4 alive (9 a bout) and the
    # bot kills 1 a bout
    assert list(res.attacker_score) == [9, 9, 9] and res.score == 27
    assert list(res.defender_score) == [1, 1, 1]
    assert (res.attacker_win_times, res.defender_win_times) == (3, 0)
    assert res.attacker_id == pid


def test_group_report_future_round_has_final_result_0(reg, hs, session, conn, pid, cfg, clock,
                                                      monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 14, 45)
    res = _call(reg, hs, session, (153, 2013), table_id=15)
    assert session.reply_status == 0
    assert res.final_result == 0 and len(res.reports) == 0
    assert len(res.attacker_team) == len(res.defender_team) == 21
    assert res.fight_time == 52200 + 14 * 600                  # 16:50 = 60600


def test_group_report_not_joined_refused_338129(reg, hs, session, clock, monkeypatch,
                                                template):
    fixed(monkeypatch, template)
    clock.t = at(5, 15)
    res = _call(reg, hs, session, (153, 2013), table_id=1)
    assert session.reply_status == 338129 and res.ListFields() == []


def test_group_report_unknown_table_refused_338132(reg, hs, session, conn, pid, cfg, clock,
                                                  monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 17)
    for bad in (0, 16):
        res = _call(reg, hs, session, (153, 2013), table_id=bad)
        assert session.reply_status == 338132 and res.ListFields() == []


def test_group_report_in_signup_refused_338132(reg, hs, session, conn, pid, cfg):
    _join(reg, cfg, conn, pid)                               # joined, not formed yet
    _call(reg, hs, session, (153, 2013), table_id=1)
    assert session.reply_status == 338132


# -- mails during a handler's load --------------------------------------------------


def test_enter_at_1805_mails_the_group_prize_and_pushes_mail_arrived(reg, hs, session, conn,
                                                                    pid, cfg, clock,
                                                                    monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 18, 5)
    _call(reg, hs, session, (153, 2003))
    assert len(_mails(conn, pid, magic.MAIL_GROUP)) == 1
    arrived = [m for svc, cmd, m in session.outbox
               if (svc, cmd) == (5, 2008) and m.ident == notify.IDENT_MAIL]
    assert len(arrived) == 1
    session.outbox.clear()
    _call(reg, hs, session, (153, 2011))
    assert len(_mails(conn, pid)) == 1 and session.outbox == []


# -- transactions (standing rule 9) -------------------------------------------------


def test_failed_join_rolls_back(reg, settings, conn, cfg, pid, session, monkeypatch, template):
    """Joined for 05-12, back on Wednesday 09-12: the load catches up (forms,
    both mails, mail_arrived), then the line-up UPDATE raises."""
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    before = dict(_row(conn, pid))
    hs = magicgroup.handlers(reg, settings, FailingConn(conn, "UPDATE magic SET lineup"), cfg,
                             clock=Clock(at(9, 12)))
    session.outbox.append(("sentinel",))
    with pytest.raises(RuntimeError, match="forced"):
        _call(reg, hs, session, (153, 2005), lineup=_lineup(cfg))
    assert dict(_row(conn, pid)) == before
    assert _count(conn, "magic_editions") == 0 and _count(conn, "fight_reports") == 0
    assert _mails(conn, pid) == []
    assert session.outbox == [("sentinel",)]


def test_failed_enter_after_formation_rolls_back(reg, hs, session, conn, pid, cfg, clock,
                                                 monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    before = dict(_row(conn, pid))

    def boom(*a, **k):
        raise RuntimeError("view down")

    monkeypatch.setattr(magic, "group_table", boom)
    clock.t = at(5, 18, 5)                  # forms, mails the group prize, then the view raises
    with pytest.raises(RuntimeError, match="view down"):
        _call(reg, hs, session, (153, 2003))
    assert dict(_row(conn, pid)) == before
    assert _count(conn, "magic_editions") == 0 and _count(conn, "fight_reports") == 0
    assert _mails(conn, pid) == []
    assert session.outbox == []


# -- roll_season (C1's correction to B1) ----------------------------------------------


def test_roll_season_without_row_is_a_no_op(reg, conn, cfg, pid, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("loaded")

    monkeypatch.setattr(magic, "load", boom)
    assert magicgroup.roll_season(reg, conn, cfg, pid, at(5, 18, 5)) == 0
    assert _row(conn, pid) is None


def test_roll_season_skips_a_row_that_never_joined(reg, conn, cfg, pid, monkeypatch):
    magic.load(reg, conn, cfg, pid, at(4, 12))              # a watcher's row

    def boom(*a, **k):
        raise AssertionError("loaded")

    monkeypatch.setattr(magic, "load", boom)
    assert magicgroup.roll_season(reg, conn, cfg, pid, at(5, 18, 5)) == 0


def test_roll_season_mails_the_group_prize_once(reg, conn, cfg, pid, monkeypatch, template):
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    assert magicgroup.roll_season(reg, conn, cfg, pid, at(5, 18, 5)) == 1
    got = _mails(conn, pid, magic.MAIL_GROUP)
    # the dominant player is first in its group: 101500 "1" with drop 900100 = 400 coins
    assert len(got) == 1 and got[0]["body"] == "1"
    assert json.loads(got[0]["attachments"]) == [[79, 0, 400]]
    conn.rollback()                                          # committed: nothing to undo
    assert len(_mails(conn, pid, magic.MAIL_GROUP)) == 1
    assert magicgroup.roll_season(reg, conn, cfg, pid, at(5, 18, 30)) == 0
    assert len(_mails(conn, pid)) == 1


def test_load_pushes_diamond_after_an_auto_inspire(reg, hs, session, conn, pid, cfg, clock,
                                                   monkeypatch, template):
    # O-W20-10: the handler's load bought the morale; the client hears the new balance.
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 14))
    conn.execute("UPDATE players SET diamond = 31000 WHERE id = ?", (pid,))
    _set(conn, pid, auto_inspire=1)
    clock.t = at(5, 18, 5)
    _call(reg, hs, session, (153, 2003))
    assert session.reply_status == 0
    assert _row(conn, pid)["morale"] == 100
    diamonds = [m for svc, cmd, m in session.outbox
                if (svc, cmd) == (5, 2008) and m.ident == notify.IDENT_PLAYER]
    assert [list(m.data) for m in diamonds] == [[1000.0]]


def test_roll_season_at_login_auto_signs_up_a_vip16_previous_entrant(reg, conn, cfg, pid,
                                                                    monkeypatch, template):
    """vip_info 20280 (h13066 rule 2): the login during sign-up loads a player
    of the previous edition, so the auto sign-up runs without a peak screen."""
    fixed(monkeypatch, template)
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 22, 30))           # rolled to NEXT in state 99
    conn.execute("UPDATE players SET vip = 16 WHERE id = ?", (pid,))
    conn.commit()
    assert (_row(conn, pid)["edition"], _row(conn, pid)["joined"]) == (NEXT, 0)
    assert magicgroup.roll_season(reg, conn, cfg, pid, at(6, 10)) == 0
    assert _row(conn, pid)["joined"] == 1
