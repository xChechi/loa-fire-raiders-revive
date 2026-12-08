"""Crusade entry, map, points, timetable and building info (plan B2 Wave 14
B1): 152_2001, 152_2003, 152_2005, 152_2007, 152_2025, 152_2027, and
settle_at_login for C1."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, crusade, crusadeworld
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
R = "2026-12-07"            # the reference round: Mon 07-12 00:00 to Mon 14-12 00:00


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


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
    """A level-75 player with 16 quality-40 heroes and three angels, in no guild."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    for entry in _heroes(cfg):
        grant_hero(conn, p, entry, _q40(cfg, entry), star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=75, star=1, commit=False)
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(at(10, 10))        # Thursday of the reference round, state 1 Regist


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return crusadeworld.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (152, 2001): "CrusadeSeasonStateReq",
    (152, 2003): "CrusadeMainReq",
    (152, 2005): "CrusadeQueryPointReq",
    (152, 2007): "CrusadeQuerySchedulerReq",
    (152, 2025): "CrusadeQueryCrystalReq",
    (152, 2027): "CrusadeQueryAngelReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def u64(reg, low, high=1):
    return reg.message_class("ClientUint64")(H32=high, L32=low)


def guild30(conn, pid, level=30):
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, ?, 0)",
                       (pid, f"g{pid}", level)).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def level(conn, pid, n):
    conn.execute("UPDATE players SET level = ? WHERE id = ?", (n, pid))
    conn.commit()


def team_units(cfg, k=0) -> list[int]:
    heroes = _heroes(cfg)
    return [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]


def dispatch(conn, cfg, pid, team_id, road, k=None):
    crusade.new_team(conn, cfg, pid, team_id, team_units(cfg, team_id - 1 if k is None else k))
    conn.execute("UPDATE crusade_teams SET road = ? WHERE player_id = ? AND team_id = ?",
                 (road, pid, team_id))
    conn.commit()


def _row(conn, pid):
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (pid,)).fetchone()


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _enemy(power=30000):
    """A hand-written bot guild snapshot: 6 members x 3 teams of `power`."""
    ms = []
    for m in range(1, crusade.BOT_MEMBERS + 1):
        ms.append({"rank": 1800 + m, "name": f"bot{m}", "level": 75, "avatar": 1,
                   "avatar_type": 2,
                   "teams": [{"team_id": crusade.BOT_TEAM_BASE + t, "road": t, "power": power,
                              "units": []}
                             for t in crusade.ROADS]})
    return {"id": crusade.ENEMY_GUILD_ID, "name": "bot1", "level": 30, "crystal_level": 10,
            "members": ms}


def _joined_row(conn, cfg, pid, rnd=R, battle=None, **cols):
    """A crusade row already matched and joined in round `rnd` (no bots.bot)."""
    conn.execute("INSERT OR IGNORE INTO crusade (player_id) VALUES (?)", (pid,))
    values = {"round": rnd, "matched": 1, "joined": 1, "number": 1, "seed": 7,
              "enemy": json.dumps(_enemy()),
              "battle": json.dumps(battle if battle is not None
                                   else crusade.new_battle(cfg, 10)), **cols}
    conn.execute("UPDATE crusade SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


def _assert_full_camp(camp):
    """Trap 1: every building, with max_hp > 0, and every stat set."""
    for name in ("crystal", "angel_1", "angel_2", "angel_3"):
        m = getattr(camp, name)
        assert camp.HasField(name) and m.max_hp > 0 and m.HasField("hp")
    for r in (1, 2, 3):
        p = getattr(camp, f"point_{r}")
        assert camp.HasField(f"point_{r}") and p.point_idx == r and p.max_teams == 30
        assert p.HasField("total_teams") and p.HasField("rest_teams")
        assert camp.HasField(f"point_{r}_stat") and camp.HasField(f"angel_{r}_stat")
    for f in ("guild_id", "guild_name", "join_team_num", "guild_point", "crystal_dead"):
        assert camp.HasField(f)
    assert camp.IsInitialized()


# -- imports ---------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.crusadeworld", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_six_ids(hs):
    assert set(hs) == {(152, 2001), (152, 2003), (152, 2005), (152, 2007), (152, 2025),
                       (152, 2027)}


# -- 152_2001: the gate ------------------------------------------------------------


def test_season_state_level_59_327957_in_header(reg, hs, session, conn, pid):
    guild30(conn, pid)
    level(conn, pid, 59)
    res = _call(reg, hs, session, (152, 2001))
    assert session.reply_status == 327957
    assert res.IsInitialized() and session.outbox == [] and _row(conn, pid) is None


def test_season_state_without_guild_333569(reg, hs, session, conn, pid):
    _call(reg, hs, session, (152, 2001))
    assert session.reply_status == 333569 and _row(conn, pid) is None


def test_season_state_guild_29_338065(reg, hs, session, conn, pid):
    guild30(conn, pid, level=29)
    _call(reg, hs, session, (152, 2001))
    assert session.reply_status == 338065 and _row(conn, pid) is None


@pytest.mark.parametrize("key", [(152, 2003), (152, 2007)])
def test_main_and_scheduler_refuse_only_the_gate(reg, hs, session, conn, pid, key):
    _call(reg, hs, session, key)
    assert session.reply_status == 333569 and _row(conn, pid) is None


def test_season_state_answers_the_state_and_bounds(reg, hs, session, conn, pid):
    guild30(conn, pid)
    res = _call(reg, hs, session, (152, 2001))
    assert session.reply_status == 0
    assert (res.state_info.state, res.state_info.start_time, res.state_info.end_time) == (
        1, at(9, 5), at(12, 3))
    row = _row(conn, pid)
    assert row["round"] == R
    conn.rollback()                 # load was committed
    assert _row(conn, pid)["round"] == R


# -- 152_2003: the map ---------------------------------------------------------------


def test_main_in_rest_has_two_full_camps(reg, hs, session, conn, pid, clock):
    gid = guild30(conn, pid)
    clock.t = at(8, 10)             # Tuesday: Rest
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.state_info.state == 0
    _assert_full_camp(res.my_camp)
    _assert_full_camp(res.defender_camp)
    assert (res.my_camp.guild_id.H32, res.my_camp.guild_id.L32) == (1, gid)
    assert res.my_camp.guild_name == f"g{pid}"
    assert (res.defender_camp.guild_id.H32, res.defender_camp.guild_id.L32) == (1, 0)
    assert res.defender_camp.guild_name == ""
    assert res.defender_camp.crystal.level == 0
    assert res.defender_camp.crystal.hp == res.defender_camp.crystal.max_hp
    assert res.player_join_flag is False and res.guild_join_flag is False
    assert res.is_founder is True and res.player_vaild is True
    assert list(res.teams) == []


def test_main_in_regist_counts_dispatched_teams(reg, hs, session, conn, pid, cfg):
    guild30(conn, pid)
    _call(reg, hs, session, (152, 2003))
    dispatch(conn, cfg, pid, 1, 1)
    dispatch(conn, cfg, pid, 2, 1)
    dispatch(conn, cfg, pid, 3, 0)                  # created, idle
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.my_camp.join_team_num == 2
    assert (res.my_camp.point_1.total_teams, res.my_camp.point_1.rest_teams) == (2, 2)
    assert res.my_camp.point_2.total_teams == 0 and res.my_camp.point_3.total_teams == 0
    assert [t.teamId for t in res.teams] == [1, 2, 3]
    for t in res.teams:
        assert len(t.angel_fight_times) == 3 and len(t.buy_fight_times) == 5
        assert t.units[0].position == 0 and t.units[0].id.H32 == 2
    assert [t.road for t in res.teams] == [1, 1, 0]
    assert res.player_join_flag is False            # signed up at the match roll (O-W14-2)


def test_main_after_match_shows_the_bot_guild(reg, hs, session, conn, pid, cfg, clock):
    guild30(conn, pid)
    _call(reg, hs, session, (152, 2003))            # Regist: the row of this round
    dispatch(conn, cfg, pid, 1, 1)
    clock.t = at(12, 6)                             # Sat 06:00: Ready, the match rolls
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and res.IsInitialized()
    enemy = json.loads(_row(conn, pid)["enemy"])
    d = res.defender_camp
    _assert_full_camp(d)
    _assert_full_camp(res.my_camp)
    assert (d.guild_id.H32, d.guild_id.L32) == (1, 1_000_000_100)
    assert d.guild_name == enemy["name"] == enemy["members"][0]["name"] != ""
    assert d.crystal.level == enemy["crystal_level"]
    assert d.crystal.max_hp == crusade.building_hp(cfg, 0, enemy["crystal_level"], 0)
    for r in (1, 2, 3):
        p = getattr(d, f"point_{r}")
        assert (p.total_teams, p.rest_teams, len(p.teams)) == (6, 6, 6)
    assert d.join_team_num == 18
    assert res.player_join_flag is True and res.guild_join_flag is True
    assert res.player_vaild is True
    assert res.state_info.state == 3


def test_main_not_joined_flags_false_and_player_vaild_false_in_ready(reg, hs, session, conn,
                                                                     pid, clock):
    guild30(conn, pid)
    clock.t = at(12, 6)                             # Ready, nothing dispatched
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.player_join_flag is False and res.guild_join_flag is False
    assert res.player_vaild is False
    assert (res.defender_camp.guild_id.L32, res.defender_camp.guild_name) == (0, "")
    clock.t = at(12, 4)                             # (a fresh player) Match: still valid
    conn.execute("DELETE FROM crusade")
    conn.commit()
    res = _call(reg, hs, session, (152, 2003))
    assert res.player_vaild is True


def test_main_player_level_64_not_valid(reg, hs, session, conn, pid):
    guild30(conn, pid)
    level(conn, pid, 64)
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and res.player_vaild is False


def test_main_not_founder(reg, hs, session, conn, pid):
    gid = guild30(conn, pid)
    other = create_player(conn, "other", "other", guide_id=0)
    conn.execute("UPDATE guilds SET owner = ? WHERE id = ?", (other, gid))
    conn.commit()
    res = _call(reg, hs, session, (152, 2003))
    assert res.is_founder is False


def test_main_and_point_list_a_dissolved_team_with_empty_units(reg, hs, session, conn, pid,
                                                                cfg):
    gid = guild30(conn, pid)
    _call(reg, hs, session, (152, 2003))
    dispatch(conn, cfg, pid, 1, 1)
    dispatch(conn, cfg, pid, 2, 0)
    crusade.team_state(conn, pid, 2, units=[0] * 7, road=0, dead=0)   # dissolved (2019)
    conn.commit()
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(t.teamId, len(t.units)) for t in res.teams] == [(1, 6), (2, 0)]
    res = _call(reg, hs, session, (152, 2005), point_idx=1, guild_id=u64(reg, gid))
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(t.teamId, len(t.units)) for t in res.my_teams] == [(1, 6), (2, 0)]


# -- 152_2005: points -----------------------------------------------------------------


def test_point_own_and_enemy(reg, hs, session, conn, pid, cfg, clock):
    gid = guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    dispatch(conn, cfg, pid, 1, 2)
    dispatch(conn, cfg, pid, 2, 1)
    clock.t = at(13, 12)                            # Fight
    res = _call(reg, hs, session, (152, 2005), point_idx=2, guild_id=u64(reg, gid))
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.point_info.point_idx == 2 and res.point_info.max_teams == 30
    assert [t.teamId for t in res.point_info.teams] == [1]
    assert (res.point_info.total_teams, res.point_info.rest_teams) == (1, 1)
    assert [t.teamId for t in res.my_teams] == [1, 2]
    assert [(p.guid.L32, p.team_num) for p in res.players] == [(pid, 1)]

    res = _call(reg, hs, session, (152, 2005), point_idx=1,
                guild_id=u64(reg, crusade.ENEMY_GUILD_ID))
    assert session.reply_status == 0 and res.IsInitialized()
    pi = res.point_info
    assert (pi.point_idx, pi.total_teams, pi.rest_teams, len(pi.teams)) == (1, 6, 6, 6)
    assert all(t.defence_fail is False for t in pi.teams)
    assert [t.guid.L32 for t in pi.teams] == [bots.BOT_OBJ_BASE + 1800 + m for m in range(1, 7)]
    assert pi.prizes[0].amount == 50000 * 2
    assert [t.teamId for t in res.my_teams] == [1, 2]   # setMyTeams replaces the list
    assert [p.name for p in res.players] == [f"bot{m}" for m in range(1, 7)]
    assert all(p.team_num == 1 for p in res.players)


def test_point_enemy_beaten_defender_is_marked(reg, hs, session, conn, pid, cfg, clock):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["3"]["beaten"] = [[1801, crusade.BOT_TEAM_BASE + 3]]
    _joined_row(conn, cfg, pid, battle=battle)
    dispatch(conn, cfg, pid, 1, 3)
    clock.t = at(13, 12)
    res = _call(reg, hs, session, (152, 2005), point_idx=3,
                guild_id=u64(reg, crusade.ENEMY_GUILD_ID))
    assert res.point_info.rest_teams == 5
    assert [t.defence_fail for t in res.point_info.teams] == [True] + [False] * 5


@pytest.mark.parametrize("idx", [0, 4])
def test_point_bad_index_338101(reg, hs, session, conn, pid, idx):
    gid = guild30(conn, pid)
    res = _call(reg, hs, session, (152, 2005), point_idx=idx, guild_id=u64(reg, gid))
    assert session.reply_status == 338101 and res.IsInitialized()
    assert _row(conn, pid)["round"] == R            # load's writes kept on a refusal


def test_point_unknown_guild_338101(reg, hs, session, conn, pid):
    guild30(conn, pid)
    _call(reg, hs, session, (152, 2005), point_idx=1, guild_id=u64(reg, 424242))
    assert session.reply_status == 338101
    # the enemy id before a match is no camp of the round
    _call(reg, hs, session, (152, 2005), point_idx=1,
          guild_id=u64(reg, crusade.ENEMY_GUILD_ID))
    assert session.reply_status == 338101


def test_point_in_rest_338079(reg, hs, session, conn, pid, clock):
    gid = guild30(conn, pid)
    clock.t = at(8, 10)
    _call(reg, hs, session, (152, 2005), point_idx=1, guild_id=u64(reg, gid))
    assert session.reply_status == 338079


def test_point_and_crystal_of_the_unmatched_enemy_answer_level_0(reg, hs, session, conn,
                                                                    pid, cfg):
    guild30(conn, pid)
    dispatch(conn, cfg, pid, 1, 1)
    res = _call(reg, hs, session, (152, 2005), point_idx=1, guild_id=u64(reg, 0))
    assert session.reply_status == 0 and res.IsInitialized()
    pi = res.point_info
    assert (pi.point_idx, pi.max_teams, pi.total_teams, pi.rest_teams) == (1, 30, 0, 0)
    assert list(pi.teams) == [] and list(res.players) == []
    res = _call(reg, hs, session, (152, 2025), guild_id=u64(reg, 0))
    assert session.reply_status == 0 and res.IsInitialized()
    top = crusade.building_hp(cfg, 0, 0, 0)
    assert (res.crystal.level, res.crystal.hp, res.crystal.max_hp) == (0, top, top)
    assert res.crystal.can_attack is False
    res = _call(reg, hs, session, (152, 2027), road=2, guild_id=u64(reg, 0))
    assert session.reply_status == 0
    assert res.angel.level == 0 and res.angel.hp == res.angel.max_hp > 0


# -- 152_2007: the timetable -----------------------------------------------------------


def test_scheduler_six_states_and_history(reg, hs, session, conn, pid, cfg, clock):
    gid = guild30(conn, pid)
    res = _call(reg, hs, session, (152, 2007))
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.now_state == 1
    got = [(s.state, s.start_time, s.end_time) for s in (
        res.close_state, res.join_state, res.match_state, res.ready_state, res.fight_state,
        res.account_state)]
    assert got == [(0, at(7, 0), at(9, 5)), (1, at(9, 5), at(12, 3)), (2, at(12, 3), at(12, 5)),
                   (3, at(12, 5), at(13, 11)), (4, at(13, 11), at(13, 23)),
                   (5, at(13, 23), at(14, 0))]
    assert (res.number, list(res.historys), res.defence_guild_name) == (0, [], "")
    assert res.my_guild_name == f"g{pid}" and res.fight_result is False

    # a joined round with 916 points, settled at Monday 00:00
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916
    _joined_row(conn, cfg, pid, battle=battle, exploit=31, last_fight=at(13, 12))
    dispatch(conn, cfg, pid, 1, 1)
    clock.t = at(13, 23, 30)                        # End: the result shows
    res = _call(reg, hs, session, (152, 2007))
    assert (res.now_state, res.guild_point, res.defence_guild_point) == (5, 916, 0)
    assert (res.get_exploit, res.number, res.fight_result) == (31, 1, True)
    assert res.defence_guild_name == "bot1" and res.join_team_num == 1
    clock.t = at(14, 10)                            # next Monday: settled, a new round
    res = _call(reg, hs, session, (152, 2007))
    assert session.reply_status == 0 and res.now_state == 0
    assert res.number == 1
    assert [(h.number, h.fight_member_name, h.fight_result, h.fight_time)
            for h in res.historys] == [(1, "bot1", True, at(13, 12))]
    assert res.defence_guild_name == "" and res.join_team_num == 0
    assert len(session.outbox) == 1                 # mail_arrived after the settle
    assert len(_mails(conn, pid, crusade.MAIL_WIN)) == 1
    assert gid


# -- 152_2025 / 152_2027: building info ---------------------------------------------------


def test_crystal_and_angel_info_have_max_hp(reg, hs, session, conn, pid, cfg, clock):
    gid = guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    dispatch(conn, cfg, pid, 1, 1)
    clock.t = at(13, 12)
    res = _call(reg, hs, session, (152, 2025), guild_id=u64(reg, crusade.ENEMY_GUILD_ID))
    assert session.reply_status == 0 and res.IsInitialized()
    top = crusade.building_hp(cfg, 0, 10, 0)
    assert (res.crystal.level, res.crystal.max_hp, res.crystal.hp) == (10, top, top)
    assert res.crystal.can_attack is True
    assert [(p.category, p.amount) for p in res.crystal.prizes] == [(1, 100000)]
    res = _call(reg, hs, session, (152, 2025), guild_id=u64(reg, gid))
    assert session.reply_status == 0 and res.crystal.max_hp > 0
    assert res.crystal.can_attack is False
    for road in (1, 2, 3):
        res = _call(reg, hs, session, (152, 2027), road=road,
                    guild_id=u64(reg, crusade.ENEMY_GUILD_ID))
        assert session.reply_status == 0 and res.IsInitialized()
        assert res.angel.max_hp == res.angel.hp > 0 and res.angel.level == 10
        assert res.angel.order == 0 and res.angel.can_attack is False
        res = _call(reg, hs, session, (152, 2027), road=road, guild_id=u64(reg, gid))
        assert session.reply_status == 0 and res.angel.max_hp > 0


def test_building_info_bad_guild_or_road_338101(reg, hs, session, conn, pid):
    gid = guild30(conn, pid)
    _call(reg, hs, session, (152, 2025), guild_id=u64(reg, 777))
    assert session.reply_status == 338101
    _call(reg, hs, session, (152, 2027), road=4, guild_id=u64(reg, gid))
    assert session.reply_status == 338101
    _call(reg, hs, session, (152, 2027), road=1, guild_id=u64(reg, gid, high=2))
    assert session.reply_status == 338101


# -- settle_at_login (C1) ---------------------------------------------------------------


def test_settle_at_login_without_row_is_a_no_op(reg, conn, cfg, pid):
    assert crusadeworld.settle_at_login(reg, conn, cfg, pid, at(14, 10)) == 0
    assert _row(conn, pid) is None and _mails(conn, pid) == []


def test_settle_at_login_mails_the_round_once(reg, conn, cfg, pid, monkeypatch):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916
    _joined_row(conn, cfg, pid, battle=battle, exploit=31)
    monkeypatch.setattr(crusade, "roll_round", lambda *a, **k: pytest.fail("rolled at login"))
    monkeypatch.setattr(crusade, "roll_match", lambda *a, **k: pytest.fail("matched at login"))
    assert crusadeworld.settle_at_login(reg, conn, cfg, pid, at(13, 23, 30)) == 0   # too early
    assert crusadeworld.settle_at_login(reg, conn, cfg, pid, at(14, 10)) == 2
    assert crusadeworld.settle_at_login(reg, conn, cfg, pid, at(14, 11)) == 0
    assert len(_mails(conn, pid, crusade.MAIL_WIN)) == 1
    assert len(_mails(conn, pid, crusade.MAIL_RANK)) == 1
    assert _row(conn, pid)["round"] == R and _row(conn, pid)["settled"] == 1
    conn.rollback()                 # committed: a rollback keeps the mails
    assert len(_mails(conn, pid, crusade.MAIL_WIN)) == 1


# -- transactions (standing rule 9) --------------------------------------------------------


def _boom(*a, **k):
    raise RuntimeError("forced view failure")


def test_failed_main_after_match_roll_rolls_back(reg, hs, session, conn, pid, cfg, clock,
                                                 monkeypatch):
    guild30(conn, pid)
    _call(reg, hs, session, (152, 2003))            # Regist: the row of this round
    dispatch(conn, cfg, pid, 1, 1)
    before = tuple(_row(conn, pid))
    rolled = []
    real = crusade.roll_match

    def tracking(*a, **k):
        rolled.append(1)
        return real(*a, **k)

    monkeypatch.setattr(crusade, "roll_match", tracking)
    monkeypatch.setattr(crusade, "camp_info", _boom)
    session.outbox.clear()
    clock.t = at(12, 6)
    with pytest.raises(RuntimeError, match="forced view failure"):
        _call(reg, hs, session, (152, 2003))
    assert rolled == [1]
    assert tuple(_row(conn, pid)) == before
    assert (_row(conn, pid)["matched"], _row(conn, pid)["enemy"]) == (0, "{}")
    assert session.outbox == []


def test_failed_main_after_settle_rolls_back_mails_and_push(reg, hs, session, conn, pid, cfg,
                                                            clock, monkeypatch):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916
    before = tuple(_joined_row(conn, cfg, pid, battle=battle, exploit=31))
    monkeypatch.setattr(crusade, "camp_info", _boom)
    session.outbox.append((9, 9, None))             # a push queued before this request
    clock.t = at(14, 10)
    with pytest.raises(RuntimeError, match="forced view failure"):
        _call(reg, hs, session, (152, 2003))
    assert tuple(_row(conn, pid)) == before
    assert _mails(conn, pid) == []
    assert session.outbox == [(9, 9, None)]         # the mail_arrived push trimmed


def test_load_mails_queue_mail_arrived(reg, hs, session, conn, pid, cfg, clock):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916
    _joined_row(conn, cfg, pid, battle=battle, exploit=31)
    clock.t = at(14, 10)
    res = _call(reg, hs, session, (152, 2001))
    assert session.reply_status == 0 and res.state_info.state == 0
    assert len(session.outbox) == 1 and len(_mails(conn, pid)) == 2


# -- Wave 17 B6a: the bot guild attacks (O-W17-8) ----------------------------------------------

FIGHT_END = at(13, 23)


def _own_row(conn, cfg, pid, power=10**9, battle=None, **cols):
    """A joined row whose battle carries the own camp (the match roll's)."""
    battle = battle if battle is not None else crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    enemy = _enemy(power=power)
    return _joined_row(conn, cfg, pid, battle=battle, enemy=json.dumps(enemy), **cols)


def _own(conn, pid):
    return json.loads(_row(conn, pid)["battle"])["own"]


def _pushes(session):
    return [(a, b) for a, b, _m in session.outbox]


def test_defence_guild_point_from_bots(reg, hs, session, conn, pid, cfg, clock):
    gid = guild30(conn, pid)
    dispatch(conn, cfg, pid, 1, 1)
    _own_row(conn, cfg, pid)
    clock.t = FIGHT_END                             # End: every event is due
    _call(reg, hs, session, (152, 2001))
    own = _own(conn, pid)
    bot_point = crusade.guild_point(own)
    assert own["applied"] == 18 and bot_point > 0
    # applied during 152_2001: pushed after the reply, one kill, the breaks, the score
    keys = _pushes(session)
    assert keys.count((152, 2040)) == 1 and keys[-1] == (152, 2042)
    kill, = [m for a, b, m in session.outbox if (a, b) == (152, 2040)]
    assert (kill.guild_id.L32, kill.guid.L32, kill.team_id, kill.road) == (gid, pid, 1, 1)
    breaks = [(m.target, m.road) for a, b, m in session.outbox if (a, b) == (152, 2036)]
    assert breaks[0] == (crusade.TARGET_CRYSTAL, 0) and (crusade.TARGET_POINT, 1) in breaks
    assert all(m.guild_id.L32 == gid for a, b, m in session.outbox if (a, b) == (152, 2036))
    score = session.outbox[-1][2]
    assert (score.guild.L32, score.point) == (crusade.ENEMY_GUILD_ID, bot_point)
    # the map draws the same state and pushes nothing (run 32a caveat)
    session.outbox.clear()
    res = _call(reg, hs, session, (152, 2003))
    assert session.outbox == []
    assert res.defender_camp.guild_point == bot_point
    assert res.my_camp.team_be_kill_num == 1 and res.my_camp.crystal_dead is True
    assert (res.my_camp.point_1.total_teams, res.my_camp.point_1.rest_teams) == (1, 0)
    assert res.my_camp.crystal.hp == 0
    res = _call(reg, hs, session, (152, 2007))
    assert (res.guild_point, res.defence_guild_point, res.fight_result) == (0, bot_point, False)
    assert session.outbox == []                     # nothing new applied


def test_main_applies_bot_events_without_pushes(reg, hs, session, conn, pid, cfg, clock):
    guild30(conn, pid)
    dispatch(conn, cfg, pid, 1, 1)
    _own_row(conn, cfg, pid)
    clock.t = FIGHT_END
    res = _call(reg, hs, session, (152, 2003))
    assert session.reply_status == 0 and session.outbox == []
    assert _own(conn, pid)["applied"] == 18
    assert (res.my_camp.point_1.total_teams, res.my_camp.point_1.rest_teams) == (1, 0)
    assert res.defender_camp.guild_point == crusade.guild_point(_own(conn, pid))


def test_login_settle_applies_bot_events_first(reg, conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916
    _own_row(conn, cfg, pid, battle=battle, exploit=31)
    assert crusadeworld.settle_at_login(reg, conn, cfg, pid, at(14, 10)) >= 1
    own = _own(conn, pid)
    assert own["applied"] == 18 and crusade.guild_point(own) > 916
    assert _mails(conn, pid)[0]["entry"] == crusade.MAIL_LOSS
    assert _row(conn, pid)["settled"] == 1 and not conn.in_transaction
    # a battle matched before Wave 17 (no own camp) still settles as before
    battle.pop("own")
    _joined_row(conn, cfg, pid, battle=battle, exploit=31, settled=0)
    crusadeworld.settle_at_login(reg, conn, cfg, pid, at(14, 10))
    assert _mails(conn, pid, crusade.MAIL_WIN)


def test_failed_login_settle_rolls_back_bot_events(reg, conn, cfg, pid, monkeypatch):
    guild30(conn, pid)
    _own_row(conn, cfg, pid)
    before = tuple(_row(conn, pid))
    monkeypatch.setattr(crusade.mail, "deliver", _boom)
    with pytest.raises(RuntimeError):
        crusadeworld.settle_at_login(reg, conn, cfg, pid, at(14, 10))
    assert tuple(_row(conn, pid)) == before and not conn.in_transaction


BOT_KEYS = {(152, 2040), (152, 2036), (152, 2042)}


def _bot_keys(session):
    return [k for k in _pushes(session) if k in BOT_KEYS]


# (handler, guild side of the request, the own road whose point the reply draws)
NEVER_BOTH = [
    ((152, 2001), None, None), ((152, 2003), None, "all"),
    ((152, 2005), "own", 1), ((152, 2005), "enemy", None),
    ((152, 2007), None, None),
    ((152, 2025), "own", None), ((152, 2025), "enemy", None),
    ((152, 2027), "own", None), ((152, 2027), "enemy", None),
]


@pytest.mark.parametrize("key, side, drawn", NEVER_BOTH)
def test_bot_event_never_in_both_reply_and_push(reg, hs, session, conn, pid, cfg, clock, key,
                                                side, drawn):
    """B6a review 1 and follow-up: 152_2040 is a delta on the client
    (GVGDataHelp:onTeamDie: rest_teams - 1 and team_be_kill_num + 1), so a
    kill the reply draws is never pushed too. 152_2003 draws the whole camp
    and pushes nothing; 152_2005 on the own guild draws only that point, so
    only that road's kills are held back and every other kill reaches the
    camp-level counter. 152_2036 / 2042 are idempotent and always pushed
    (except by 152_2003)."""
    gid = guild30(conn, pid)
    dispatch(conn, cfg, pid, 1, 1)
    dispatch(conn, cfg, pid, 2, 2)
    _own_row(conn, cfg, pid)
    clock.t = FIGHT_END
    fields = {}
    if side is not None:
        fields["guild_id"] = u64(reg, gid if side == "own" else crusade.ENEMY_GUILD_ID)
    if key in ((152, 2005), (152, 2027)):
        fields["point_idx" if key == (152, 2005) else "road"] = 1
    res = _call(reg, hs, session, key, **fields)
    own = _own(conn, pid)
    assert session.reply_status == 0 and own["applied"] == 18
    kills = {1: len(own["points"]["1"]["dead"]), 2: len(own["points"]["2"]["dead"])}
    assert kills == {1: 1, 2: 1}
    pushed = [m.road for a, b, m in session.outbox if (a, b) == (152, 2040)]
    keys = _bot_keys(session)
    if drawn == "all":
        assert keys == []
        assert res.my_camp.team_be_kill_num == 2
        return
    held = [r for r in (1, 2) if r == drawn]
    assert sorted(pushed) == [r for r in (1, 2) if r not in held]   # each kill: once
    # the camp-level counter the client keeps: one + per pushed kill; a held
    # kill is shown only by the queried point's rest_teams (accepted undercount)
    assert len(pushed) == sum(kills.values()) - len(held)
    assert (152, 2036) in keys and keys[-1] == (152, 2042)
    assert session.outbox[-1][2].point == crusade.guild_point(own)
    if key == (152, 2005) and side == "own":
        assert (res.point_info.total_teams, res.point_info.rest_teams) == (1, 0)
    elif key == (152, 2005):            # the enemy point: no own team in the reply
        assert res.point_info.total_teams == crusade.BOT_MEMBERS
