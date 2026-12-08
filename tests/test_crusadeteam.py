"""Crusade teams and sign-up (plan B2 Wave 14 B2): 152_2019, 152_2021,
152_2023 and the push 152_2044."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import crusade, crusadeteam
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
R = "2026-12-07"            # the reference round: Mon 07-12 00:00 to Mon 14-12 00:00
PREV = "2026-11-30"


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


REST, REGIST, MATCH, READY, FIGHT = at(8, 10), at(10, 10), at(12, 4), at(12, 10), at(13, 12)


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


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


def _q40(cfg, entry) -> int | None:
    for r in cfg.hero_qualities(entry):
        if int(r["quality"]) >= 40:
            return int(r["quality"])
    return None


def _heroes(cfg, n=16):
    out = []
    for r in cfg.stock_heroes():
        if _q40(cfg, int(r["entry"])) is not None:
            out.append(int(r["entry"]))
        if len(out) == n:
            break
    return out


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player with 16 quality-40 heroes and three angels, in a
    level-30 guild."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    for entry in _heroes(cfg):
        grant_hero(conn, p, entry, _q40(cfg, entry), star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=75, star=1, commit=False)
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, 30, 0)",
                       (p, f"g{p}")).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, p))
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(REGIST)


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return crusadeteam.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _gid(conn, pid):
    return int(conn.execute("SELECT guild_id FROM players WHERE id = ?", (pid,)).fetchone()[0])


def team_units(cfg, k=0) -> list[int]:
    """7 valid ints of team k (0-2): an angel, five heroes, one empty slot."""
    heroes = _heroes(cfg)
    return [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]


def _set(reg, hs, session, teams):
    session.reply_status = 0
    req = reg.message_class("CrusadeSetTeamReq")()
    for tid, units in teams:
        t = req.teams.add()
        t.id = tid
        t.units.extend(units)
    return hs[(152, 2019)](session, req)


def _dispatch(reg, hs, session, pid, ids, road, owner=None):
    session.reply_status = 0
    req = reg.message_class("CrusadeDispatchTeamReq")(team_ids=ids, point_idx=road)
    req.owner.H32, req.owner.L32 = 1, pid if owner is None else owner
    return hs[(152, 2021)](session, req)


def _query(reg, hs, session, low, high=1):
    session.reply_status = 0
    req = reg.message_class("CrusadeQueryTeamsReq")()
    req.guid.H32, req.guid.L32 = high, low
    return hs[(152, 2023)](session, req)


def _row(conn, pid):
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (pid,)).fetchone()


def _teams(conn, pid):
    return conn.execute("SELECT * FROM crusade_teams WHERE player_id = ? ORDER BY team_id",
                        (pid,)).fetchall()


def _mails(conn, pid):
    return conn.execute("SELECT * FROM mails WHERE player_id = ?", (pid,)).fetchall()


def _ids(session):
    return [(svc, cmd) for svc, cmd, _ in session.outbox]


def _enemy(power=30000):
    """A hand-written bot guild snapshot: 6 members x 3 teams (no bots.bot)."""
    ms = [{"rank": 1800 + m, "name": f"bot{m}", "level": 75, "avatar": 1, "avatar_type": 2,
           "teams": [{"team_id": crusade.BOT_TEAM_BASE + t, "road": t, "power": power,
                      "units": []}
                     for t in crusade.ROADS]}
          for m in range(1, crusade.BOT_MEMBERS + 1)]
    return {"id": crusade.ENEMY_GUILD_ID, "name": "bot1", "level": 30, "crystal_level": 10,
            "members": ms}


def _joined_row(conn, cfg, pid, rnd=R, battle=None, **cols):
    """A crusade row already matched and joined in round `rnd`."""
    conn.execute("INSERT OR IGNORE INTO crusade (player_id) VALUES (?)", (pid,))
    values = {"round": rnd, "matched": 1, "joined": 1, "number": 1, "seed": 7,
              "enemy": json.dumps(_enemy()),
              "battle": json.dumps(battle if battle is not None
                                   else crusade.new_battle(cfg, 10)), **cols}
    conn.execute("UPDATE crusade SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


def _scored_prev_round(conn, cfg, pid):
    """A joined, scored, unsettled row of the previous round: the next load
    mails 101070/101080 and rolls the round."""
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 100
    return _joined_row(conn, cfg, pid, rnd=PREV, battle=battle, exploit=50)


def _three(reg, hs, session, cfg):
    _set(reg, hs, session, [(0, team_units(cfg, k)) for k in range(3)])
    assert session.reply_status == 0


# -- imports ----------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.crusadeteam", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_three_ids(hs):
    assert set(hs) == {(152, 2019), (152, 2021), (152, 2023)}


def test_gate_refuses_in_the_header_without_load(reg, hs, session, conn, pid):
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    res = _set(reg, hs, session, [(0, [0] * 7)])
    assert session.reply_status == 333569 and list(res.teams) == []
    assert _row(conn, pid) is None and session.outbox == []


# -- 152_2019 ------------------------------------------------------------------------


def test_set_team_new_gets_id_1_and_echoes(reg, hs, session, conn, cfg, pid):
    res = _set(reg, hs, session, [(0, team_units(cfg, 0))])
    assert session.reply_status == 0 and session.outbox == []
    (t,) = res.teams
    assert t.teamId == 1 and t.road == 0
    assert [u.id.L32 for u in t.units] == team_units(cfg, 0)[:6]
    assert (t.crystal_fight_times, t.point_fight_times) == (2, 2)
    assert list(t.angel_fight_times) == [1, 1, 1] and list(t.buy_fight_times) == [0] * 5
    (row,) = _teams(conn, pid)
    assert (row["team_id"], json.loads(row["units"]), row["crystal_times"],
            row["point_times"], json.loads(row["angel_times"])) == (
        1, team_units(cfg, 0), 2, 2, [1, 1, 1])


def test_set_team_three_then_fourth_338101(reg, hs, session, conn, cfg, pid):
    _three(reg, hs, session, cfg)
    assert [r["team_id"] for r in _teams(conn, pid)] == [1, 2, 3]
    before = [tuple(r) for r in _teams(conn, pid)]
    res = _set(reg, hs, session, [(0, team_units(cfg, 0))])
    assert session.reply_status == 338101 and list(res.teams) == []
    assert [tuple(r) for r in _teams(conn, pid)] == before


def test_set_team_dissolve_echoes_empty_units(reg, hs, session, conn, cfg, pid):
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [2], 1)
    res = _set(reg, hs, session, [(2, [0] * 7)])
    assert session.reply_status == 0
    (t,) = res.teams
    assert t.teamId == 2 and list(t.units) == [] and t.road == 0
    assert len(t.angel_fight_times) == 3 and len(t.buy_fight_times) == 5
    row = _teams(conn, pid)[1]
    assert (json.loads(row["units"]), row["road"], row["dead"]) == ([0] * 7, 0, 0)
    q = _query(reg, hs, session, pid)
    assert [(x.teamId, len(x.units)) for x in q.teams] == [(1, 6), (2, 0), (3, 6)]


def test_dissolving_a_dispatched_team_pushes_2044(reg, hs, session, conn, cfg, pid):
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [1, 2], 1)
    session.outbox.clear()
    _set(reg, hs, session, [(2, [0] * 7)])
    assert session.reply_status == 0 and _ids(session) == [(152, 2044)]
    push = session.outbox[0][2]
    assert (push.guild_id.H32, push.guild_id.L32) == (1, _gid(conn, pid))
    assert (push.point_1, push.point_2, push.point_3) == (1, 0, 0)
    session.outbox.clear()
    _set(reg, hs, session, [(3, [0] * 7)])                  # never dispatched: no push
    assert session.reply_status == 0 and session.outbox == []


def test_set_team_reuses_a_dissolved_id(reg, hs, session, conn, cfg, pid):
    _three(reg, hs, session, cfg)
    _set(reg, hs, session, [(2, [0] * 7)])
    crusade.team_state(conn, pid, 2, crystal_times=0)
    conn.commit()
    res = _set(reg, hs, session, [(2, team_units(cfg, 1))])
    assert session.reply_status == 0 and [t.teamId for t in res.teams] == [2]
    row = _teams(conn, pid)[1]
    assert json.loads(row["units"]) == team_units(cfg, 1)
    assert row["crystal_times"] == 2            # refilled through crusade.new_team


def test_one_key_add_after_dissolve(reg, hs, session, conn, cfg, pid):
    _set(reg, hs, session, [(0, team_units(cfg, 0)), (0, team_units(cfg, 1))])
    _set(reg, hs, session, [(1, [0] * 7)])
    # the client sends the dissolved ids first, then 0 (GVGDataHelp.lua:1384-1402)
    res = _set(reg, hs, session, [(1, team_units(cfg, 0)), (0, team_units(cfg, 2))])
    assert session.reply_status == 0
    assert [t.teamId for t in res.teams] == [1, 3]
    assert [json.loads(r["units"]) for r in _teams(conn, pid)] == [
        team_units(cfg, k) for k in range(3)]


def test_set_team_edit_moves_positions_in_regist(reg, hs, session, conn, cfg, pid):
    _set(reg, hs, session, [(0, team_units(cfg, 0))])
    _dispatch(reg, hs, session, pid, [1], 2)
    u = team_units(cfg, 0)
    moved = [u[0], 0, u[1], u[2], u[3], u[4], u[5]]
    res = _set(reg, hs, session, [(1, moved)])
    assert session.reply_status == 0 and res.teams[0].road == 2
    assert json.loads(_teams(conn, pid)[0]["units"]) == moved


@pytest.mark.parametrize("case, status", [
    ("six_ints", 338101), ("no_goddess", 338101), ("four_heroes", 338101),
    ("in_another_team", 338101), ("repeated_id", 338101), ("id_4", 338101),
    ("quality_39", 338061), ("level_gap", 338062), ("unowned_hero", 327941),
    ("unowned_goddess", 328457),
])
def test_set_team_bad_lineup_codes(reg, hs, session, conn, cfg, pid, case, status):
    _set(reg, hs, session, [(0, team_units(cfg, 0))])
    good = team_units(cfg, 1)
    teams = [(0, good)]
    if case == "six_ints":
        teams = [(0, good[:6])]
    elif case == "no_goddess":
        teams = [(0, [0] + good[1:])]
    elif case == "four_heroes":
        teams = [(0, good[:5] + [0, 0])]
    elif case == "in_another_team":
        teams = [(0, good[:5] + [team_units(cfg, 0)[1], 0])]
    elif case == "repeated_id":
        teams = [(2, good), (2, team_units(cfg, 2))]
    elif case == "id_4":
        teams = [(4, good)]
    elif case == "quality_39":
        conn.execute("UPDATE heroes SET quality = 39 WHERE player_id = ? AND entry = ?",
                     (pid, good[1]))
        conn.commit()
    elif case == "level_gap":
        conn.execute("UPDATE players SET level = 180 WHERE id = ?", (pid,))
        conn.commit()
    elif case == "unowned_hero":
        teams = [(0, good[:5] + [999999, 0])]
    elif case == "unowned_goddess":
        teams = [(0, [999] + good[1:])]
    before = [tuple(r) for r in _teams(conn, pid)]
    res = _set(reg, hs, session, teams)
    assert session.reply_status == status and list(res.teams) == []
    assert [tuple(r) for r in _teams(conn, pid)] == before


def test_set_team_validates_every_entry_before_writing(reg, hs, session, conn, cfg, pid):
    bad = team_units(cfg, 1)[:5] + [999999, 0]
    _set(reg, hs, session, [(0, team_units(cfg, 0)), (0, bad)])
    assert session.reply_status == 327941 and _teams(conn, pid) == []


def test_set_team_level_64_338063(reg, hs, session, conn, cfg, pid):
    conn.execute("UPDATE players SET level = 64 WHERE id = ?", (pid,))
    conn.commit()
    _set(reg, hs, session, [(0, team_units(cfg, 0))])
    assert session.reply_status == 338063 and _teams(conn, pid) == []
    assert _row(conn, pid)["round"] == R        # load's writes are kept


def test_set_team_in_ready_same_units_allowed_new_units_338082(reg, hs, session, conn,
                                                               cfg, pid, clock):
    _set(reg, hs, session, [(0, team_units(cfg, 0)), (0, team_units(cfg, 1))])
    _joined_row(conn, cfg, pid)
    clock.t = READY
    u = team_units(cfg, 0)
    swapped = [u[0], u[2], u[1], u[3], u[4], u[5], 0]
    res = _set(reg, hs, session, [(1, swapped)])
    assert session.reply_status == 0 and res.teams[0].teamId == 1
    assert json.loads(_teams(conn, pid)[0]["units"]) == swapped
    spare = _heroes(cfg)[15]
    for teams in ([(1, swapped[:5] + [spare, 0])],          # a new hero
                  [(1, [ANGELS[2]] + swapped[1:])],         # another goddess
                  [(0, team_units(cfg, 2))],                # a new team
                  [(2, [0] * 7)]):                          # a dissolve
        before = [tuple(r) for r in _teams(conn, pid)]
        res = _set(reg, hs, session, teams)
        assert session.reply_status == 338082 and list(res.teams) == []
        assert [tuple(r) for r in _teams(conn, pid)] == before


def test_set_team_in_fight_338083(reg, hs, session, conn, cfg, pid, clock):
    _joined_row(conn, cfg, pid)
    clock.t = FIGHT
    _set(reg, hs, session, [(0, team_units(cfg, 0))])
    assert session.reply_status == 338083 and _teams(conn, pid) == []


def test_set_team_in_rest_338079(reg, hs, session, conn, cfg, pid, clock):
    clock.t = REST
    _set(reg, hs, session, [(0, team_units(cfg, 0))])
    assert session.reply_status == 338079 and _teams(conn, pid) == []


# -- 152_2021 ------------------------------------------------------------------------


def test_dispatch_sets_road_and_pushes_2044(reg, hs, session, conn, cfg, pid):
    _three(reg, hs, session, cfg)
    res = _dispatch(reg, hs, session, pid, [1, 2], 1)
    assert session.reply_status == 0 and res.IsInitialized()
    assert [r["road"] for r in _teams(conn, pid)] == [1, 1, 0]
    assert _ids(session) == [(152, 2044)]
    push = session.outbox[0][2]
    assert (push.guild_id.H32, push.guild_id.L32) == (1, _gid(conn, pid))
    assert (push.point_1, push.point_2, push.point_3) == (2, 0, 0)
    session.outbox.clear()
    _dispatch(reg, hs, session, pid, [2], 2)                # 换线
    push = session.outbox[-1][2]
    assert (push.point_1, push.point_2, push.point_3) == (1, 1, 0)
    assert [r["road"] for r in _teams(conn, pid)] == [1, 2, 0]


def test_dispatch_other_owner_338115(reg, hs, session, conn, cfg, pid):
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [1], 1, owner=pid + 1)
    assert session.reply_status == 338115 and session.outbox == []
    assert [r["road"] for r in _teams(conn, pid)] == [0, 0, 0]


@pytest.mark.parametrize("ids, road", [([1], 0), ([1], 4), ([], 1), ([7], 1), ([2], 1)])
def test_dispatch_bad_request_338101(reg, hs, session, conn, cfg, pid, ids, road):
    _set(reg, hs, session, [(0, team_units(cfg, 0)), (0, team_units(cfg, 1))])
    _set(reg, hs, session, [(2, [0] * 7)])                  # team 2 is an empty slot
    _dispatch(reg, hs, session, pid, ids, road)
    assert session.reply_status == 338101 and session.outbox == []
    assert [r["road"] for r in _teams(conn, pid)] == [0, 0]


def test_dispatch_in_match_338081(reg, hs, session, conn, cfg, pid, clock):
    _three(reg, hs, session, cfg)
    clock.t = MATCH
    _dispatch(reg, hs, session, pid, [1], 1)
    assert session.reply_status == 338081 and session.outbox == []
    assert _row(conn, pid)["matched"] == 1                  # load's roll is kept


def test_dispatch_in_ready_not_joined_338085(reg, hs, session, conn, cfg, pid, clock):
    _three(reg, hs, session, cfg)
    clock.t = READY                 # the match roll finds no dispatched team
    _dispatch(reg, hs, session, pid, [1], 1)
    assert session.reply_status == 338085 and session.outbox == []
    assert _row(conn, pid)["joined"] == 0


def test_dispatch_in_ready_joined_moves(reg, hs, session, conn, cfg, pid, clock):
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [1], 1)
    _joined_row(conn, cfg, pid)
    clock.t = READY
    session.outbox.clear()
    _dispatch(reg, hs, session, pid, [1], 3)
    assert session.reply_status == 0 and _ids(session) == [(152, 2044)]
    assert _teams(conn, pid)[0]["road"] == 3


def test_dispatch_past_30_338095(reg, hs, session, conn, cfg, pid, monkeypatch):
    _three(reg, hs, session, cfg)
    monkeypatch.setattr(crusade, "POINT_MAX_TEAMS", 1)
    _dispatch(reg, hs, session, pid, [1], 1)
    assert session.reply_status == 0
    session.outbox.clear()
    _dispatch(reg, hs, session, pid, [2], 1)
    assert session.reply_status == 338095 and session.outbox == []
    _dispatch(reg, hs, session, pid, [1], 1)                # already there: still 1
    assert session.reply_status == 0
    assert [r["road"] for r in _teams(conn, pid)] == [1, 0, 0]


# -- 152_2023 ------------------------------------------------------------------------


def test_query_own_teams_list_lengths(reg, hs, session, conn, cfg, pid):
    res = _query(reg, hs, session, pid)
    assert session.reply_status == 0 and list(res.teams) == []
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [3], 2)
    res = _query(reg, hs, session, pid)
    assert [t.teamId for t in res.teams] == [1, 2, 3]
    assert [t.road for t in res.teams] == [0, 0, 2]
    for t in res.teams:
        assert t.teamId >= 1 and (t.guid.H32, t.guid.L32) == (1, pid)
        assert len(t.angel_fight_times) == 3 and len(t.buy_fight_times) == 5
        assert t.units[0].id.H32 == 2 and t.units[0].position == 0
        assert len(t.unit_stats) == len(t.units) == 6
        for f in ("road", "crystal_fight_times", "point_fight_times", "loss_of_hp",
                  "full_hp_cost", "defence_fail", "defence_name"):
            assert t.HasField(f), f
    res.SerializeToString()


def test_query_bot_member_teams(reg, hs, session, conn, cfg, pid, clock):
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["2"]["beaten"] = [[1803, crusade.BOT_TEAM_BASE + 2]]
    _joined_row(conn, cfg, pid, battle=battle)
    clock.t = READY
    res = _query(reg, hs, session, crusade.bots.BOT_OBJ_BASE + 1803)
    assert session.reply_status == 0
    assert [(t.teamId, t.road, t.name) for t in res.teams] == [
        (crusade.BOT_TEAM_BASE + r, r, "bot3") for r in crusade.ROADS]
    assert [t.defence_fail for t in res.teams] == [False, True, False]
    assert all(t.guid.L32 == crusade.bots.BOT_OBJ_BASE + 1803 for t in res.teams)
    assert all(len(t.buy_fight_times) == 5 for t in res.teams)


def test_query_bot_member_in_fight_338083(reg, hs, session, conn, cfg, pid, clock):
    _joined_row(conn, cfg, pid)
    clock.t = FIGHT
    res = _query(reg, hs, session, crusade.bots.BOT_OBJ_BASE + 1801)
    assert session.reply_status == 338083 and list(res.teams) == []
    res = _query(reg, hs, session, pid)                     # own guid: never refused
    assert session.reply_status == 0


@pytest.mark.parametrize("low, high", [(12345, 1), (2_000_001_801, 2), (2_000_000_001, 1)])
def test_query_unknown_guid_empty(reg, hs, session, conn, cfg, pid, clock, low, high):
    _joined_row(conn, cfg, pid)
    clock.t = READY
    res = _query(reg, hs, session, low, high)
    assert session.reply_status == 0 and list(res.teams) == []


def test_query_bot_guid_before_the_match_is_empty(reg, hs, session, conn, cfg, pid):
    res = _query(reg, hs, session, crusade.bots.BOT_OBJ_BASE + 1801)
    assert session.reply_status == 0 and list(res.teams) == []


# -- transactions (standing rule 9) -----------------------------------------------------


def test_failed_set_team_rolls_back(reg, hs, session, conn, cfg, pid, monkeypatch):
    _scored_prev_round(conn, cfg, pid)
    calls = []
    real = crusade.new_team

    def second_raises(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("forced insert failure")
        return real(*a, **k)

    monkeypatch.setattr(crusade, "new_team", second_raises)
    with pytest.raises(RuntimeError, match="forced insert failure"):
        _set(reg, hs, session, [(0, team_units(cfg, 0)), (0, team_units(cfg, 1))])
    assert calls == [1, 1]
    assert _teams(conn, pid) == []
    row = _row(conn, pid)
    assert (row["round"], row["settled"]) == (PREV, 0)
    assert _mails(conn, pid) == [] and session.outbox == []


def test_failed_dispatch_rolls_back(reg, hs, session, conn, cfg, pid, monkeypatch):
    for k in range(2):
        crusade.new_team(conn, cfg, pid, k + 1, team_units(cfg, k))
    _scored_prev_round(conn, cfg, pid)
    calls = []
    real = crusade.team_state

    def second_raises(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("forced road failure")
        return real(*a, **k)

    monkeypatch.setattr(crusade, "team_state", second_raises)
    with pytest.raises(RuntimeError, match="forced road failure"):
        _dispatch(reg, hs, session, pid, [1, 2], 1)
    assert calls == [1, 1]
    assert [r["road"] for r in _teams(conn, pid)] == [0, 0]
    row = _row(conn, pid)
    assert (row["round"], row["settled"]) == (PREV, 0)
    assert _mails(conn, pid) == [] and session.outbox == []


def test_load_mails_are_announced_on_success(reg, hs, session, conn, cfg, pid):
    _scored_prev_round(conn, cfg, pid)
    _set(reg, hs, session, [(0, team_units(cfg, 0))])
    assert session.reply_status == 0 and _ids(session) == [(5, 2008)]
    assert len(_mails(conn, pid)) == 2 and _row(conn, pid)["round"] == R


# -- Wave 17 B6a: defence deaths are a record apart (O-W17-8) ---------------------------------


def test_dispatch_after_bot_events_sees_dead_defence_teams(reg, hs, session, conn, cfg, pid,
                                                           clock):
    """A team killed in defence by a bot stays dead to that point's defence
    (rest_teams 0, no re-dispatch in the fight phase) but is free to attack:
    crusade_teams.dead stays 0 and its fight times are untouched."""
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [1], 1)
    before = [tuple(t) for t in _teams(conn, pid)]
    battle = crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    _joined_row(conn, cfg, pid, battle=battle)
    conn.execute("UPDATE crusade SET enemy = ? WHERE player_id = ?",
                 (json.dumps(_enemy(power=10**9)), pid))
    conn.commit()
    clock.t = at(13, 23)                            # End: every bot event is due
    session.outbox.clear()
    _dispatch(reg, hs, session, pid, [1], 1)
    assert session.reply_status == crusade.stage_status(crusade.END)
    own = json.loads(_row(conn, pid)["battle"])["own"]
    assert own["applied"] == 18 and own["points"]["1"]["dead"] == [1]
    assert [tuple(t) for t in _teams(conn, pid)] == before      # dead 0, road 1, times kept
    row = _row(conn, pid)
    k = crusade.camp(reg, cfg, conn, pid, row, crusade.SIDE_OWN)
    p = crusade.point_info(reg, cfg, conn, pid, row, k, 1)
    assert (p.total_teams, p.rest_teams) == (1, 0)
    # the attack side reads only crusade_teams: team 1 may still attack
    t = crusade.team_row(conn, pid, 1)
    assert int(t["dead"]) == 0 and int(t["road"]) == 1 and int(t["crystal_times"]) > 0


# -- Wave 17 B6a review 2: bot events applied here are pushed ---------------------------------

BOT_KEYS = {(152, 2040), (152, 2036), (152, 2042)}


def _bot_row(conn, cfg, pid):
    """The row joined in round R with the own camp, bots of power 10**9."""
    battle = crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    _joined_row(conn, cfg, pid, battle=battle)
    conn.execute("UPDATE crusade SET enemy = ? WHERE player_id = ?",
                 (json.dumps(_enemy(power=10**9)), pid))
    conn.commit()


@pytest.mark.parametrize("call", ["query", "dispatch", "set"])
def test_team_handlers_push_the_bot_events_their_load_applied(reg, hs, session, conn, cfg,
                                                               pid, clock, call):
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [1], 1)
    _bot_row(conn, cfg, pid)
    clock.t = at(13, 23)                            # End: every bot event is due
    session.outbox.clear()
    if call == "query":
        _query(reg, hs, session, pid)
        assert session.reply_status == 0
    elif call == "dispatch":
        _dispatch(reg, hs, session, pid, [2], 2)
        assert session.reply_status == crusade.stage_status(crusade.END)
    else:
        _set(reg, hs, session, [(1, team_units(cfg, 0))])
        assert session.reply_status == crusade.stage_status(crusade.END)
    keys = [k for k in _ids(session) if k in BOT_KEYS]
    assert keys.count((152, 2040)) == 1 and keys[-1] == (152, 2042)
    session.outbox.clear()
    _query(reg, hs, session, pid)                   # nothing new: nothing pushed
    assert [k for k in _ids(session) if k in BOT_KEYS] == []


# -- Wave 17 B6a review 4: the recorded defence follows the dispatch until the Fight ----------


def test_dispatch_before_the_fight_refreshes_the_recorded_defence(reg, hs, session, conn,
                                                                   cfg, pid, clock):
    _three(reg, hs, session, cfg)
    _dispatch(reg, hs, session, pid, [1], 1)
    clock.t = MATCH
    _query(reg, hs, session, pid)                   # the match roll records the defence
    own = json.loads(_row(conn, pid)["battle"])["own"]
    p1 = crusade.team_power(reg, cfg, conn, pid, team_units(cfg, 0))
    assert own["defence"] == {"1": [[1, p1]], "2": [], "3": []}
    assert own["angel_level"] == int(_row(conn, pid)["angel_level"])
    clock.t = READY
    _dispatch(reg, hs, session, pid, [2], 3)
    assert session.reply_status == 0
    own = json.loads(_row(conn, pid)["battle"])["own"]
    p2 = crusade.team_power(reg, cfg, conn, pid, team_units(cfg, 1))
    assert own["defence"] == {"1": [[1, p1]], "2": [], "3": [[2, p2]]}
    # from the Fight start it is fixed: a refused dispatch changes nothing
    clock.t = FIGHT
    before = json.loads(_row(conn, pid)["battle"])["own"]["defence"]
    _dispatch(reg, hs, session, pid, [3], 2)
    assert session.reply_status == crusade.stage_status(crusade.FIGHT)
    assert json.loads(_row(conn, pid)["battle"])["own"]["defence"] == before
