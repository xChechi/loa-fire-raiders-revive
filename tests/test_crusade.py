"""The crusade core (plan B2 Wave 14 A3): calendar, gate, teams, the round
and match rolls, the round mails (A3a); battle state, decisions, damage,
scores and the views (A3b)."""

import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import crusade, mail
from server.net.registry import Registry
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
R = "2026-12-07"            # the reference round: Mon 07-12 00:00 to Mon 14-12 00:00


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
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
    """The lowest hero_quality of `entry` at or above 40, None if none."""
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
    """7 valid ints of team k (0-2): an angel, five heroes, one empty slot."""
    heroes = _heroes(cfg)
    return [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]


def _row(conn, pid):
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (pid,)).fetchone()


def _teams(conn, pid):
    return conn.execute("SELECT * FROM crusade_teams WHERE player_id = ? ORDER BY team_id",
                        (pid,)).fetchall()


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


def _enemy(power=30000, members=crusade.BOT_MEMBERS):
    """A hand-written bot guild snapshot: 6 members x 3 teams of `power`."""
    ms = []
    for m in range(1, members + 1):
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


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", [
    "server.modules.crusade", "server.modules.gve", "server.modules.tournament",
    "server.modules.guild", "server.modules.player", "server.modules.shop", "server.__main__",
    "server.modules.crusadefight", "server.modules.crusadeworld", "server.modules.crusadeteam",
    "server.modules.crusadetrain", "server.modules.crusaderank",
])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- calendar (O-W14-1, settled 1) ---------------------------------------------


@pytest.mark.parametrize("when, state", [
    (at(7, 0), crusade.REST), (at(9, 4, 59), crusade.REST), (at(9, 5), crusade.REGIST),
    (at(12, 2, 59), crusade.REGIST), (at(12, 3), crusade.MATCH), (at(12, 5), crusade.READY),
    (at(13, 10, 59), crusade.READY), (at(13, 11), crusade.FIGHT), (at(13, 22, 59), crusade.FIGHT),
    (at(13, 23), crusade.END), (at(13, 23, 59), crusade.END),
])
def test_states_through_the_round(cfg, when, state):
    c = crusade.cycle(cfg, when)
    assert (c.state, c.round) == (state, R)
    assert c.start <= when < c.end


def test_states_through_the_round_next_monday_is_rest_of_the_next_round(cfg):
    c = crusade.cycle(cfg, at(14, 0))
    assert (c.state, c.round) == (crusade.REST, "2026-12-14")
    assert (c.start, c.end) == (at(14, 0), at(16, 5))


def test_state_bounds_are_absolute(cfg):
    c = crusade.cycle(cfg, at(10, 10))
    assert (c.state, c.start, c.end) == (crusade.REGIST, at(9, 5), at(12, 3))
    assert c.states == {
        crusade.REST: (at(7, 0), at(9, 5)), crusade.REGIST: (at(9, 5), at(12, 3)),
        crusade.MATCH: (at(12, 3), at(12, 5)), crusade.READY: (at(12, 5), at(13, 11)),
        crusade.FIGHT: (at(13, 11), at(13, 23)), crusade.END: (at(13, 23), at(14, 0)),
    }


class _Vars:
    """A Config stand-in that overrides variables and passes the rest through."""

    def __init__(self, cfg, **over):
        self._cfg, self._over = cfg, over

    def variable(self, key):
        return self._over.get(key, self._cfg.variable(key))

    def __getattr__(self, name):
        return getattr(self._cfg, name)


@pytest.mark.parametrize("raw", [
    "3:5,6:3,6:5,7:11,7:23",            # five pairs
    "3:5,6:3,6:5,7:11,7:23,7:22",       # out of order
    "3:5,6:3,6:5,7:11,7:23,7:20",       # End ends before it starts
    "3:5,6:3,6:5,7:11,7:22,7:23",       # a gap before Monday 00:00
    "8:5,6:3,6:5,7:11,7:23,7:24",       # weekday 8
    "3:25,6:3,6:5,7:11,7:23,7:24",      # hour 25
    "3:x,6:3,6:5,7:11,7:23,7:24",
])
def test_bad_schedule_raises(cfg, raw):
    with pytest.raises(ValueError):
        crusade.cycle(_Vars(cfg, CRUSADE_SCHEDULE=raw), at(10, 10))


def test_missing_schedule_raises_keyerror(cfg):
    with pytest.raises(KeyError):
        crusade.cycle(_Vars(cfg, CRUSADE_SCHEDULE=""), at(10, 10))


def test_stage_status_codes():
    assert [crusade.stage_status(s) for s in crusade.STATES] == [
        338079, 338080, 338081, 338082, 338083, 338084]


# -- gate ------------------------------------------------------------------------


def test_gate_level_59_327957(conn, cfg, pid):
    guild30(conn, pid)
    level(conn, pid, 59)
    assert crusade.gate(conn, cfg, pid)[0] == 327957
    level(conn, pid, 60)
    assert crusade.gate(conn, cfg, pid) == (0, "")


def test_gate_no_guild_333569(conn, cfg, pid):
    assert crusade.gate(conn, cfg, pid)[0] == 333569


def test_gate_guild_29_338065(conn, cfg, pid):
    guild30(conn, pid, level=29)
    assert crusade.gate(conn, cfg, pid)[0] == 338065


# -- teams (O-W14-20) -------------------------------------------------------------


def test_check_team_codes(reg, conn, cfg, pid):
    good = team_units(cfg, 0)
    assert crusade.check_team(reg, cfg, conn, pid, good, []) == (0, "")
    assert crusade.check_team(reg, cfg, conn, pid, good[:6], [])[0] == 338101
    assert crusade.check_team(reg, cfg, conn, pid, [0] + good[1:], [])[0] == 338101
    assert crusade.check_team(reg, cfg, conn, pid, good[:5] + [0, 0], [])[0] == 338101
    twice = good[:6] + [good[1]]
    assert crusade.check_team(reg, cfg, conn, pid, twice, [])[0] == 338101
    other = team_units(cfg, 1)
    other[2] = good[1]
    assert crusade.check_team(reg, cfg, conn, pid, good, [other])[0] == 338101
    same_angel = team_units(cfg, 1)
    same_angel[0] = good[0]
    assert crusade.check_team(reg, cfg, conn, pid, good, [same_angel])[0] == 338101
    # unowned hero / goddess
    unowned_hero = next(int(r["entry"]) for r in cfg.stock_heroes()
                        if int(r["entry"]) not in _heroes(cfg))
    assert crusade.check_team(reg, cfg, conn, pid, good[:6] + [unowned_hero], [])[0] == 327941
    assert crusade.check_team(reg, cfg, conn, pid, [800000] + good[1:], [])[0] == 328457
    # quality 39
    conn.execute("UPDATE heroes SET quality = 39 WHERE player_id = ? AND entry = ?",
                 (pid, good[3]))
    assert crusade.check_team(reg, cfg, conn, pid, good, [])[0] == 338061
    conn.execute("UPDATE heroes SET quality = 40 WHERE player_id = ? AND entry = ?",
                 (pid, good[3]))
    # a unit 101 levels below the player (delta 100)
    conn.execute("UPDATE heroes SET level = 1 WHERE player_id = ? AND entry = ?",
                 (pid, good[2]))
    level(conn, pid, 101)
    assert crusade.check_team(reg, cfg, conn, pid, good, []) == (0, "")
    level(conn, pid, 102)
    assert crusade.check_team(reg, cfg, conn, pid, good, [])[0] == 338062
    conn.execute("UPDATE heroes SET level = 75 WHERE player_id = ? AND entry = ?",
                 (pid, good[2]))
    conn.execute("UPDATE angels SET level = 1 WHERE player_id = ? AND angel_entry = ?",
                 (pid, good[0]))
    assert crusade.check_team(reg, cfg, conn, pid, good, [])[0] == 338062


def test_new_team_id_never_0(conn, cfg, pid):
    assert crusade.new_team_id(conn, pid) == 1
    for k in range(3):
        tid = crusade.new_team_id(conn, pid)
        assert tid == k + 1
        crusade.new_team(conn, cfg, pid, tid, team_units(cfg, k))
    assert crusade.new_team_id(conn, pid) is None
    conn.execute("UPDATE crusade_teams SET units = '[0,0,0,0,0,0,0]' WHERE player_id = ?"
                 " AND team_id = 2", (pid,))
    assert crusade.new_team_id(conn, pid) == 2
    with pytest.raises(ValueError):
        crusade.new_team(conn, cfg, pid, 0, team_units(cfg, 0))


def test_new_team_starts_with_the_variables_times(conn, cfg, pid):
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
    t, = _teams(conn, pid)
    assert (t["team_id"], json.loads(t["units"]), t["road"], t["dead"], t["crystal_times"],
            t["point_times"], json.loads(t["angel_times"]), json.loads(t["buys"])) == (
        1, team_units(cfg, 0), 0, 0, 2, 2, [1, 1, 1], [0, 0, 0, 0, 0])
    # a dissolved row is rewritten in place, with fresh times
    conn.execute("UPDATE crusade_teams SET units = '[0,0,0,0,0,0,0]', road = 2, dead = 1,"
                 " crystal_times = 0, point_times = 0, angel_times = '[0,0,0]',"
                 " buys = '[1,1,1,1,1]' WHERE player_id = ?", (pid,))
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 1))
    t, = _teams(conn, pid)
    assert (json.loads(t["units"]), t["road"], t["dead"], t["crystal_times"], t["point_times"],
            json.loads(t["angel_times"]), json.loads(t["buys"])) == (
        team_units(cfg, 1), 0, 0, 2, 2, [1, 1, 1], [0, 0, 0, 0, 0])


def test_new_team_never_commits(conn, cfg, pid):
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
    assert conn.in_transaction
    conn.rollback()
    assert _teams(conn, pid) == []


# -- rounds (O-W14-16) and the match roll (O-W14-2, 3, 5) --------------------------


def test_roll_round_resets_roads_times_and_buys(reg, conn, cfg, pid):
    guild30(conn, pid)
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
    crusade.new_team(conn, cfg, pid, 2, team_units(cfg, 1))
    _joined_row(conn, cfg, pid, exploit=40, kills=2, last_fight=at(13, 12), settled=1)
    conn.execute("UPDATE crusade_teams SET road = 1, dead = 1, crystal_times = 0,"
                 " point_times = 0, angel_times = '[0,0,0]', buys = '[1,2,0,0,1]'"
                 " WHERE player_id = ?", (pid,))
    conn.commit()
    row, c, out = crusade.load(reg, conn, cfg, pid, at(15, 10))
    assert (row["round"], c.state) == ("2026-12-14", crusade.REST)
    assert (row["matched"], row["joined"], row["enemy"], row["battle"], row["exploit"],
            row["kills"], row["last_fight"], row["settled"], row["number"]) == (
        0, 0, "{}", "{}", 0, 0, 0, 0, 1)
    for t in _teams(conn, pid):
        assert (t["road"], t["dead"], t["crystal_times"], t["point_times"],
                json.loads(t["angel_times"]), json.loads(t["buys"])) == (
            0, 0, 2, 2, [1, 1, 1], [0, 0, 0, 0, 0])
    assert json.loads(_teams(conn, pid)[1]["units"]) == team_units(cfg, 1)


def test_roll_round_snapshots_last(reg, conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 1000
    battle["points"]["1"]["score"] = 916
    _joined_row(conn, cfg, pid, battle=battle, exploit=167, kills=1,
                last_fight=at(13, 12), settled=1, number=3)
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(14, 10))
    last = json.loads(row["last"])
    assert last == {
        "round": R, "joined": 1, "number": 3, "enemy": "bot1", "guild_point": 1916,
        "exploit": 167, "kills": 1, "last_fight": at(13, 12),
        "scores": {"crystal": [1000, 1000],
                   "roads": [[916, 5500], [0, 5500], [0, 5500]],
                   "angels": [[0, 500], [0, 1000], [0, 2000]]},
        # Wave 17 B6a: the bots' side (none on a battle matched before it)
        "bot_point": 0, "bot_last_fight": 0, "bots": [],
        "bot_scores": {"crystal": [0, 1000],
                       "roads": [[0, 5500], [0, 5500], [0, 5500]],
                       "angels": [[0, 500], [0, 1000], [0, 2000]]}}
    # a round not joined leaves `last` empty
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(21, 10))
    assert row["round"] == "2026-12-21" and json.loads(row["last"]) == {}


def test_roll_match_not_joined_without_a_dispatched_team(reg, conn, cfg, pid, monkeypatch):
    guild30(conn, pid)
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))     # idle, road 0
    conn.commit()
    monkeypatch.setattr(crusade.tournament, "bot_teams",
                        lambda *a, **k: pytest.fail("no snapshot without a dispatched team"))
    row, c, _out = crusade.load(reg, conn, cfg, pid, at(12, 4))
    assert c.state == crusade.MATCH
    assert (row["matched"], row["joined"], row["number"], row["enemy"], row["battle"]) == (
        1, 0, 0, "{}", "{}")


def test_roll_match_builds_6_members_of_3_teams_around_the_arena_rank(reg, conn, cfg, pid):
    gid = guild30(conn, pid)
    conn.execute("INSERT INTO arena (player_id, rank, best_rank) VALUES (?, 1805, 1805)", (pid,))
    crusade.load(reg, conn, cfg, pid, at(10, 10))               # Regist: no match yet
    assert _row(conn, pid)["matched"] == 0
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))     # B2: create, dispatch
    conn.execute("UPDATE crusade_teams SET road = 1 WHERE player_id = ?", (pid,))
    conn.commit()
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(12, 6))
    assert (row["matched"], row["joined"], row["number"], row["seed"]) == (1, 1, 1, 3)
    enemy = json.loads(row["enemy"])
    assert enemy["id"] == 1_000_000_100 == crusade.ENEMY_GUILD_ID
    assert [m["rank"] for m in enemy["members"]] == [1803, 1804, 1805, 1806, 1807, 1808]
    assert enemy["name"] == enemy["members"][0]["name"]
    assert enemy["level"] == 30
    for m in enemy["members"]:
        assert [(t["team_id"], t["road"]) for t in m["teams"]] == [(4, 1), (5, 2), (6, 3)]
        for t in m["teams"]:
            assert t["power"] > 0 and t["units"]
            assert t["units"][0]["type"] == 2 and t["units"][0]["position"] == 0
            assert all(u["fight"] for u in t["units"])
    total = sum(t["power"] for m in enemy["members"] for t in m["teams"])
    assert enemy["crystal_level"] == crusade.crystal_level(cfg, total // 6)
    battle = json.loads(row["battle"])
    lvl = enemy["crystal_level"]
    assert battle["crystal"] == {"hp": crusade.building_hp(cfg, 0, lvl, 0), "score": 0}
    assert battle["points"] == {str(r): {"beaten": [], "score": 0} for r in (1, 2, 3)}
    assert battle["angels"] == {str(r): {"hp": None, "order": 0, "score": 0} for r in (1, 2, 3)}
    assert gid


def test_bot_team_ids_never_equal_a_player_team_id(reg, conn, cfg, pid):
    """Run 29 finding 1: the client (GVGDataHelp.lua:1001-1016) takes a
    defender whose teamId equals one of the player's own team ids for the
    player's own team and raises at :1436, so a player owning teams 1-3 got
    no defender drawn on any point."""
    guild30(conn, pid)
    crusade.load(reg, conn, cfg, pid, at(10, 10))
    for k in range(crusade.MAX_TEAMS):
        crusade.new_team(conn, cfg, pid, k + 1, team_units(cfg, k))
    conn.execute("UPDATE crusade_teams SET road = team_id WHERE player_id = ?", (pid,))
    conn.commit()
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(12, 6))
    own = {int(t["team_id"]) for t in crusade.teams(conn, pid)}
    assert own == {1, 2, 3}
    enemy_camp = crusade.camp(reg, cfg, conn, pid, row, crusade.SIDE_ENEMY)
    for road in crusade.ROADS:
        msg = crusade.point_info(reg, cfg, conn, pid, row, enemy_camp, road)
        ids = [t.teamId for t in msg.teams]
        assert len(ids) == crusade.BOT_MEMBERS
        assert not set(ids) & own, (road, ids)


def test_roll_match_unranked_takes_the_bottom(conn, pid):
    assert crusade.enemy_ranks(conn, pid) == [1995, 1996, 1997, 1998, 1999, 2000]


def test_roll_match_once_per_round_with_seed_0_and_not_joined(reg, conn, cfg, pid,
                                                              monkeypatch):
    guild30(conn, pid)
    conn.execute("UPDATE players SET arena_seed = 0 WHERE id = ?", (pid,))
    conn.commit()
    crusade.load(reg, conn, cfg, pid, at(12, 4))
    row = _row(conn, pid)
    assert (row["matched"], row["joined"], row["seed"]) == (1, 0, 0)
    # a team dispatched after the roll does not roll the match again this round
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
    conn.execute("UPDATE crusade_teams SET road = 1 WHERE player_id = ?", (pid,))
    conn.commit()
    calls = []
    monkeypatch.setattr(crusade.tournament, "bot_teams",
                        lambda *a, **k: calls.append(a) or pytest.fail("rolled twice"))
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(12, 6))
    assert (row["matched"], row["joined"], row["number"]) == (1, 0, 0)
    assert calls == []


def test_crystal_level_from_power_per_member(cfg):
    rows = [dict(r) for r in cfg.conn("crusade_npc_level_info").execute(
        "SELECT level, power FROM crusade_npc_level_info WHERE npc = 11000000")]
    want = max(r["level"] for r in rows if r["power"] <= 117000)
    assert crusade.crystal_level(cfg, 117000) == want
    assert crusade.crystal_level(cfg, 67000) == 10
    assert crusade.crystal_level(cfg, 66999) == 9
    assert crusade.crystal_level(cfg, 5999) == 0         # below level 0's 6000
    assert crusade.crystal_level(cfg, 0) == 0


# -- settlement (O-W14-11, 12, 19) --------------------------------------------------


def _attachments(m):
    return [tuple(x) for x in json.loads(m["attachments"])]


def test_settle_win_mails_101070_and_rank_101080_once(conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916
    row = _joined_row(conn, cfg, pid, battle=battle, exploit=31, last_fight=at(13, 12))
    assert crusade.settle(conn, cfg, pid, row, at(14, 0)) == 2
    win, = _mails(conn, pid, 101070)
    assert _attachments(win) == [(74, 0, 1200), (1, 0, 300000)]
    rank, = _mails(conn, pid, 101080)
    assert rank["body"] == "1" and _attachments(rank) == [(74, 0, 1875)]
    assert _mails(conn, pid, 101090) == []
    row = _row(conn, pid)
    assert row["settled"] == 1
    assert json.loads(row["history"]) == [
        {"number": 1, "name": "bot1", "win": True, "time": at(13, 12)}]
    assert crusade.settle(conn, cfg, pid, row, at(14, 1)) == 0
    assert len(_mails(conn, pid)) == 2


def test_settle_zero_points_mails_101090(conn, cfg, pid):
    guild30(conn, pid)
    row = _joined_row(conn, cfg, pid)
    assert crusade.settle(conn, cfg, pid, row, at(14, 10)) == 1
    loss, = _mails(conn, pid, 101090)
    assert _attachments(loss) == [(74, 0, 600), (1, 0, 150000)]
    assert _mails(conn, pid, 101080) == []
    assert json.loads(_row(conn, pid)["history"])[0]["win"] is False


def test_settle_not_joined_mails_nothing(conn, cfg, pid):
    guild30(conn, pid)
    row = _joined_row(conn, cfg, pid, joined=0)
    assert crusade.settle(conn, cfg, pid, row, at(14, 10)) == 0
    assert _mails(conn, pid) == [] and _row(conn, pid)["settled"] == 0


def test_settle_waits_for_monday_0000(conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 100
    row = _joined_row(conn, cfg, pid, battle=battle, exploit=10)
    assert crusade.settle(conn, cfg, pid, row, at(13, 23, 30)) == 0
    assert crusade.settle(conn, cfg, pid, row, at(13, 23, 59)) == 0
    assert _mails(conn, pid) == []
    assert crusade.settle(conn, cfg, pid, row, at(14, 0)) == 2


def test_load_settles_before_rolling_a_new_round(reg, conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 300
    _joined_row(conn, cfg, pid, battle=battle, exploit=55, last_fight=at(13, 12))
    row, c, out = crusade.load(reg, conn, cfg, pid, at(14, 10))
    assert out == {"mails": 2, "bot": []}
    assert c.round == "2026-12-14" and row["round"] == "2026-12-14"
    assert row["settled"] == 0 and row["joined"] == 0      # the new round
    assert json.loads(row["history"])[0]["win"] is True    # the old one, settled first
    assert json.loads(row["last"])["guild_point"] == 300
    assert [m["entry"] for m in _mails(conn, pid)] == [101070, 101080]
    _row2, _c2, out2 = crusade.load(reg, conn, cfg, pid, at(14, 11))
    assert out2 == {"mails": 0, "bot": []}


def test_load_leaves_a_newer_round_alone(reg, conn, cfg, pid):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, rnd="2026-12-14")
    before = _dump(conn, "crusade")
    row, c, out = crusade.load(reg, conn, cfg, pid, at(10, 10))
    assert (row["round"], c.round, out) == ("2026-12-14", R, {"mails": 0, "bot": []})
    assert _dump(conn, "crusade") == before


def test_history_keeps_5(reg, conn, cfg, pid):
    guild30(conn, pid)
    history = [{"number": n, "name": f"b{n}", "win": True, "time": n} for n in range(1, 6)]
    _joined_row(conn, cfg, pid, number=6, history=json.dumps(history))
    crusade.load(reg, conn, cfg, pid, at(14, 10))
    kept = json.loads(_row(conn, pid)["history"])
    assert [h["number"] for h in kept] == [2, 3, 4, 5, 6]


def test_failed_settle_mail_rolls_back(reg, conn, cfg, pid, monkeypatch):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 300
    _joined_row(conn, cfg, pid, battle=battle, exploit=55)
    before = (_dump(conn, "crusade"), _dump(conn, "crusade_teams"), _dump(conn, "mails"))
    real = mail.deliver
    calls = []

    def deliver(*a, **k):
        calls.append(a[3])
        if len(calls) == 2:
            raise RuntimeError("mail store down")
        return real(*a, **k)

    monkeypatch.setattr(crusade.mail, "deliver", deliver)
    with pytest.raises(RuntimeError):
        crusade.load(reg, conn, cfg, pid, at(14, 10))
    assert calls == [101070, 101080]
    assert not conn.in_transaction
    assert (_dump(conn, "crusade"), _dump(conn, "crusade_teams"), _dump(conn, "mails")) == before
    with pytest.raises(RuntimeError):
        calls.clear()
        crusade.settle(conn, cfg, pid, _row(conn, pid), at(14, 10))
    assert (_dump(conn, "crusade"), _dump(conn, "mails")) == before[0::2]


# -- A3b: battle state, decisions, damage, scores ------------------------------------


def _bot_rows(reg, cfg, conn, pid, rank=1801):
    """Snapshot unit rows of one real bot (for views that parse units)."""
    b = crusade.bots.bot(reg, cfg, conn, pid, rank)
    return crusade._unit_rows(b.units), int(crusade.bots.power(b.units))


def test_point_kill_scores_and_breaks(cfg):
    enemy = _enemy(power=30000)
    battle = crusade.new_battle(cfg, 10)
    out = []
    for m in enemy["members"]:
        out.append(crusade.point_kill(cfg, battle, enemy, 1, m["rank"], crusade.BOT_TEAM_BASE + 1))
    assert [o["score"] for o in out[:5]] == [250 + 666] * 5
    assert out[5]["score"] == 5500 - 5 * 916
    assert [o["broken"] for o in out] == [False] * 5 + [True]
    assert battle["points"]["1"]["score"] == 5500
    assert all(o["exploit"] == 24 for o in out)            # floor(30000 x 0.0008)
    assert crusade.point_broken(battle, enemy, 1)
    assert not crusade.point_broken(battle, enemy, 2)
    with pytest.raises(ValueError):
        crusade.point_kill(cfg, battle, enemy, 1, 1801, crusade.BOT_TEAM_BASE + 1)
    with pytest.raises(KeyError):
        # bot team BOT_TEAM_BASE + 2 stands on road 2
        crusade.point_kill(cfg, battle, enemy, 1, 1801, crusade.BOT_TEAM_BASE + 2)


def test_point_kill_reads_member_power(cfg, monkeypatch):
    enemy = _enemy()
    monkeypatch.setattr(crusade, "member_power",
                        lambda e, rank, tid: 50000 if rank == 1801 else 10000)
    battle = crusade.new_battle(cfg, 10)
    first = crusade.point_kill(cfg, battle, enemy, 2, 1801, crusade.BOT_TEAM_BASE + 2)
    assert first["score"] == 250 + 4000 * 50000 // 100000
    assert first["exploit"] == 40


def test_point_decision_tie_goes_to_attacker():
    assert crusade.wins(30000, 30000)
    assert crusade.wins(30001, 30000)
    assert not crusade.wins(29999, 30000)


class _Fixed:
    """An rng whose uniform() returns its fixed value."""

    def __init__(self, u=1.0):
        self.u = u

    def uniform(self, a, b):
        return self.u


def test_crystal_hit_damage_clamped_and_scored(cfg):
    battle = crusade.new_battle(cfg, 10)
    top = crusade.building_hp(cfg, 0, 10, 0)
    assert top == 5950000 and battle["crystal"]["hp"] == top
    power = crusade.npc_power(cfg, 10, 0)                    # 67000
    assert power == 67000
    hit = crusade.building_hit(cfg, battle, 0, 0, power * 33 // 100, _Fixed())
    assert hit["damage"] == pytest.approx(top * 0.33, rel=0.001)
    assert hit["score"] == 1000 * hit["damage"] // top
    assert hit["exploit"] == 53                              # floor(67000 x 0.0008)
    assert not hit["broken"]
    assert battle["crystal"] == {"hp": top - hit["damage"], "score": hit["score"]}
    # the floor: a tiny attacker still deals 5 %
    tiny = crusade.building_hit(cfg, battle, 0, 0, 1, _Fixed())
    assert tiny["damage"] == math.ceil(top * 0.05)
    # the breaking hit is capped by the hp left and tops the score up to 1000
    last = None
    while not crusade.crystal_dead(battle):
        last = crusade.building_hit(cfg, battle, 0, 0, power, _Fixed())
    assert last["broken"] and battle["crystal"]["hp"] == 0
    assert battle["crystal"]["score"] == 1000
    with pytest.raises(ValueError):
        crusade.building_hit(cfg, battle, 0, 0, power, _Fixed())


def test_angel_order_buffs_hp(cfg):
    base = int(crusade.npc_row(cfg, 11000100, 10)["arg2"])
    assert [crusade.building_hp(cfg, 2, 10, o) for o in (0, 1, 2, 3)] == [
        base, base, base * 7 // 2, base * 10]
    assert crusade.npc_power(cfg, 10, 2) == 67000 * 7 // 2
    battle = crusade.new_battle(cfg, 10)
    with pytest.raises(ValueError):                          # not activated yet
        crusade.building_hit(cfg, battle, 2, 1, 1, _Fixed())
    assert [crusade.activate_angel(battle, r) for r in (3, 1, 2)] == [1, 2, 3]
    assert crusade.activate_angel(battle, 3) == 1            # already awake: unchanged
    assert crusade.angel_hp(cfg, battle, 1) == (base * 7 // 2, base * 7 // 2)
    assert crusade.angel_hp(cfg, battle, 2) == (base * 10, base * 10)
    hit = crusade.building_hit(cfg, battle, 2, 1, crusade.npc_power(cfg, 10, 2), _Fixed())
    assert hit["broken"] and hit["damage"] == base * 7 // 2     # power ratio 1, U = 1.0
    assert battle["angels"]["1"]["score"] == 1000             # ANGEL_SCORE[order 2 - 1]
    assert crusade.score_max(cfg, 2, 3, 0) == 2000            # road - 1 before activation
    assert crusade.score_max(cfg, 2, 3, 1) == 500


def test_same_seed_same_damage(cfg):
    import random

    def run(seed):
        battle = crusade.new_battle(cfg, 10)
        rng = random.Random(f"{seed}:{R}:0")
        return crusade.building_hit(cfg, battle, 0, 0, 20000, rng)["damage"]

    assert run(7) == run(7)
    assert len({run(s) for s in range(8)}) > 1


def test_buy_price_tiers_and_cap(cfg):
    assert [crusade.buy_price(cfg, k) for k in range(9)] == [
        300, 500, 1000, 2000, 2000, 5000, 5000, 10000, 10000]
    assert crusade.buy_price(cfg, 7 + 999) == 0
    assert crusade.full_hp_cost(cfg, 100) == 1000


def test_break_mail_101010_gold_by_dispatched_teams_and_chests(conn, cfg, pid):
    guild30(conn, pid)
    row = _joined_row(conn, cfg, pid)
    for k in range(2):
        crusade.new_team(conn, cfg, pid, k + 1, team_units(cfg, k))
        crusade.team_state(conn, pid, k + 1, road=k + 1)
    crusade.new_team(conn, cfg, pid, 3, team_units(cfg, 2))       # idle: not counted
    mid = crusade.break_mail(conn, cfg, pid, row, 1, 1, at(13, 12))
    assert conn.in_transaction                                      # commit=False
    m, = _mails(conn, pid)
    assert (m["id"], m["entry"]) == (mid, 101010)
    (gold, chest), = [_attachments(m)]
    assert gold == (1, 0, 100000)
    assert chest[:2] == (20, 1121000) and 1 <= chest[2] <= 3
    again = crusade.break_mail(conn, cfg, pid, row, 1, 1, at(13, 13))
    assert _attachments(_mails(conn, pid)[1]) == _attachments(m)    # same seed, same draw
    assert again != mid
    crusade.break_mail(conn, cfg, pid, row, 0, 2, at(13, 14))       # the crystal: road 0
    crusade.break_mail(conn, cfg, pid, row, 2, 3, at(13, 15))
    assert [x["entry"] for x in _mails(conn, pid)] == [101010, 101010, 101000, 101060]
    assert _attachments(_mails(conn, pid)[2])[0] == (1, 0, 200000)
    assert _attachments(_mails(conn, pid)[3])[0] == (1, 0, 160000)


def test_treasure_count_follows_the_drop(cfg):
    class R:
        def __init__(self, v):
            self.v = v

        def random(self):
            return self.v

    assert [crusade.treasure_count(cfg, R(v)) for v in (0.0, 0.59, 0.6, 0.89, 0.9, 0.999)] == [
        1, 1, 2, 2, 3, 3]


# -- A3b: write helpers ---------------------------------------------------------------


def test_spend_time_and_team_state(conn, cfg, pid):
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
    crusade.spend_time(conn, pid, 1, crusade.TARGET_CRYSTAL)
    crusade.spend_time(conn, pid, 1, crusade.TARGET_POINT)
    crusade.spend_time(conn, pid, 1, crusade.TARGET_ANGEL, 2)
    t, = _teams(conn, pid)
    assert (t["crystal_times"], t["point_times"], json.loads(t["angel_times"])) == (1, 1, [1, 0, 1])
    with pytest.raises(ValueError):
        crusade.spend_time(conn, pid, 1, crusade.TARGET_ANGEL, 2)
    crusade.spend_time(conn, pid, 1, crusade.TARGET_CRYSTAL)
    with pytest.raises(ValueError):
        crusade.spend_time(conn, pid, 1, crusade.TARGET_CRYSTAL)
    with pytest.raises(KeyError):
        crusade.spend_time(conn, pid, 2, crusade.TARGET_CRYSTAL)
    crusade.team_state(conn, pid, 1, dead=1, buys=[1, 0, 0, 0, 0], road=3)
    t, = _teams(conn, pid)
    assert (t["dead"], t["buys"], t["road"]) == (1, "[1, 0, 0, 0, 0]", 3)
    with pytest.raises(ValueError):
        crusade.team_state(conn, pid, 1, player_id=2)
    with pytest.raises(KeyError):
        crusade.team_state(conn, pid, 3, dead=0)
    assert conn.in_transaction
    conn.rollback()
    assert _teams(conn, pid) == []


def test_save_battle_and_row_state_never_commit(conn, cfg, pid):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    before = _dump(conn, "crusade")
    battle = crusade.new_battle(cfg, 3)
    crusade.save_battle(conn, pid, battle)
    crusade.row_state(conn, pid, exploit=31, kills=1, last_fight=at(13, 12), angel_level=2,
                      angel_xp=700, donate_day="2026-12-13")
    row = _row(conn, pid)
    assert json.loads(row["battle"]) == battle
    assert (row["exploit"], row["kills"], row["angel_level"], row["donate_day"]) == (
        31, 1, 2, "2026-12-13")
    with pytest.raises(ValueError):
        crusade.row_state(conn, pid, joined=0)
    conn.rollback()
    assert _dump(conn, "crusade") == before


# -- A3b: report teams --------------------------------------------------------------


def test_report_teams_build_and_save(reg, conn, cfg, pid):
    from server.modules import fightreport

    attacker, power = crusade.attacker_team(reg, cfg, conn, pid, team_units(cfg, 0))
    assert power > 0 and attacker.fightAbility == power and attacker.id == pid
    assert sorted(int(u.position) for u in attacker.units) == [0, 1, 2, 3, 4, 5]
    assert [int(u.type) for u in attacker.units].count(2) == 1
    npc = crusade.npc_report_team(reg, cfg, 0, 0, 1234, 10, 0)
    (u,) = npc.units
    assert (u.type, u.refer, u.position, u.unit.max_hp) == (3, 1994001, 5, 1234)
    assert npc.fightAbility == 67000
    angel = crusade.npc_report_team(reg, cfg, 2, 3, 99, 10, 2)
    assert angel.units[0].refer == 1994004 and angel.fightAbility == 67000 * 7 // 2
    rows, bot_power = _bot_rows(reg, cfg, conn, pid)
    enemy = _enemy()
    enemy["members"][0]["teams"][0]["units"] = rows
    units = crusade.defender_units(reg, enemy, 1801, crusade.BOT_TEAM_BASE + 1)
    assert [int(x.position) for x in units] == [int(r["position"]) for r in rows]
    won = crusade.point_report_team(reg, units, True, enemy["members"][0])
    lost = crusade.point_report_team(reg, units, False, enemy["members"][0])
    assert won.id == crusade.bots.BOT_OBJ_BASE + 1801 and won.name == "bot1"
    assert won.fightAbility == bot_power
    hero_won = [x for x in won.units if x.type == 1][0]
    hero_lost = [x for x in lost.units if x.type == 1][0]
    assert hero_won.unit.max_hp < hero_lost.unit.max_hp
    rid = fightreport.save(reg, conn, pid, crusade.FIGHT_TYPE, attacker, [won], 1, 916,
                           __import__("random").Random(1), at(13, 12))
    body = conn.execute("SELECT body FROM fight_reports WHERE id = ?", (rid,)).fetchone()[0]
    res = reg.message_class("FightReporterRes").FromString(body)
    assert res.fight_type == 28 and len(res.teams) == 2


# -- A3b: views ------------------------------------------------------------------------


def test_team_info_sets_every_list_length(reg, conn, cfg, pid):
    crusade.new_team(conn, cfg, pid, 2, team_units(cfg, 1))
    t, = _teams(conn, pid)
    msg = crusade.team_info(reg, cfg, conn, pid, t)
    assert msg.teamId == 2 and msg.teamId >= 1
    assert (msg.guid.H32, msg.guid.L32, msg.name, msg.level) == (1, pid, "stefan", 75)
    assert list(msg.angel_fight_times) == [1, 1, 1]
    assert list(msg.buy_fight_times) == [0, 0, 0, 0, 0]
    assert (msg.crystal_fight_times, msg.point_fight_times, msg.road) == (2, 2, 0)
    assert (msg.loss_of_hp, msg.full_hp_cost, msg.defence_fail, msg.defence_name) == (
        0, 0, False, "")
    assert msg.units[0].id.H32 == 2 and msg.units[0].id.L32 == ANGELS[1]
    assert msg.units[0].position == 0
    assert [u.position for u in msg.units] == [0, 1, 2, 3, 4, 5]
    assert [u.id.L32 for u in msg.units[1:]] == team_units(cfg, 1)[1:6]
    assert all(u.HasField(f) for u in msg.units
               for f in ("id", "position", "fightAbility", "level", "star", "quality"))
    assert [s.position for s in msg.unit_stats] == [0, 1, 2, 3, 4, 5]
    assert all((s.hp, s.max_hp, s.died) == (100, 100, False) for s in msg.unit_stats)
    for f in ("road", "crystal_fight_times", "point_fight_times", "loss_of_hp",
              "full_hp_cost", "defence_fail", "defence_name"):
        assert msg.HasField(f), f
    msg.SerializeToString()
    # a dead team: every unit died, loss 100, refill 1000
    crusade.team_state(conn, pid, 2, dead=1)
    msg = crusade.team_info(reg, cfg, conn, pid, _teams(conn, pid)[0])
    assert all((s.hp, s.died) == (0, True) for s in msg.unit_stats)
    assert (msg.loss_of_hp, msg.full_hp_cost) == (100, 1000)
    # a dissolved team: its id with empty units
    crusade.team_state(conn, pid, 2, units=[0] * 7, dead=0)
    msg = crusade.team_info(reg, cfg, conn, pid, _teams(conn, pid)[0])
    assert msg.teamId == 2 and list(msg.units) == [] and len(msg.buy_fight_times) == 5


def test_bot_team_info_lists_and_beaten(reg, conn, cfg, pid):
    rows, _p = _bot_rows(reg, cfg, conn, pid)
    enemy = _enemy()
    enemy["members"][2]["teams"][1]["units"] = rows
    msg = crusade.bot_team_info(reg, enemy, 1803, crusade.BOT_TEAM_BASE + 2, False)
    assert (msg.teamId, msg.guid.L32, msg.name, msg.road) == (
        crusade.BOT_TEAM_BASE + 2, crusade.bots.BOT_OBJ_BASE + 1803, "bot3", 2)
    assert list(msg.angel_fight_times) == [0, 0, 0] and len(msg.buy_fight_times) == 5
    assert msg.units[0].id.H32 == 2 and msg.units[0].position == 0
    assert len(msg.unit_stats) == len(msg.units) and not msg.defence_fail
    hit = crusade.bot_team_info(reg, enemy, 1803, crusade.BOT_TEAM_BASE + 2, True)
    assert hit.defence_fail and all(s.died for s in hit.unit_stats)


def _camp_ok(msg):
    """Trap 1 on one CrusadeClientCampInfo."""
    for name in ("crystal", "angel_1", "angel_2", "angel_3"):
        b = getattr(msg, name)
        assert msg.HasField(name), name
        assert b.HasField("hp") and b.max_hp > 0, name
        assert b.HasField("order") and b.HasField("level"), name
    for r in (1, 2, 3):
        p = getattr(msg, f"point_{r}")
        assert msg.HasField(f"point_{r}")
        assert p.point_idx == r and p.max_teams == 30
        assert p.HasField("total_teams") and p.HasField("rest_teams")
    for f in ("guild_id", "guild_name", "join_team_num", "guild_point", "crystal_dead",
              "angel_1_stat", "angel_2_stat", "angel_3_stat",
              "point_1_stat", "point_2_stat", "point_3_stat"):
        assert msg.HasField(f), f
    msg.SerializeToString()


def test_camp_info_full_in_every_state(reg, conn, cfg, pid):
    guild30(conn, pid)
    stamps = [at(8, 10), at(10, 10), at(12, 4), at(12, 10), at(13, 12), at(13, 23, 30)]
    for when in stamps:
        row, c, _out = crusade.load(reg, conn, cfg, pid, when)
        if c.state == crusade.REGIST and not crusade.teams(conn, pid):
            crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
            crusade.team_state(conn, pid, 1, road=1)
            conn.commit()
        for side in (crusade.SIDE_OWN, crusade.SIDE_ENEMY):
            msg = crusade.camp_info(reg, cfg, conn, pid, row, c, side)
            _camp_ok(msg)
        if c.state >= crusade.MATCH:
            enemy = crusade.camp_info(reg, cfg, conn, pid, row, c, crusade.SIDE_ENEMY)
            assert enemy.guild_id.L32 == crusade.ENEMY_GUILD_ID
            assert [enemy.point_1.total_teams, enemy.point_1.rest_teams] == [6, 6]
            assert len(enemy.point_1.teams) == 6
    own = crusade.camp_info(reg, cfg, conn, pid, row, c, crusade.SIDE_OWN)
    assert own.join_team_num == 1 and own.point_1.total_teams == 1
    assert own.point_1.teams[0].teamId == 1


def test_unmatched_enemy_camp_is_level_0_full_hp(reg, conn, cfg, pid):
    guild30(conn, pid)
    row, c, _out = crusade.load(reg, conn, cfg, pid, at(10, 10))
    msg = crusade.camp_info(reg, cfg, conn, pid, row, c, crusade.SIDE_ENEMY)
    _camp_ok(msg)
    assert (msg.guild_id.H32, msg.guild_id.L32, msg.guild_name) == (1, 0, "")
    assert (msg.crystal.level, msg.crystal.hp, msg.crystal.max_hp) == (0, 560000, 560000)
    for r in (1, 2, 3):
        a = getattr(msg, f"angel_{r}")
        assert (a.level, a.hp, a.max_hp, a.can_attack) == (0, 3000000, 3000000, False)
        p = getattr(msg, f"point_{r}")
        assert (p.total_teams, p.rest_teams, len(p.teams)) == (0, 0, 0)
    assert not msg.crystal.can_attack
    k = crusade.camp(reg, cfg, conn, pid, row, crusade.SIDE_ENEMY)
    single = crusade.monster_info(reg, cfg, k, 0)
    assert (single.level, single.hp, single.max_hp) == (0, 560000, 560000)
    p = crusade.point_info(reg, cfg, conn, pid, row, k, 2)
    assert (p.point_idx, p.max_teams, p.total_teams, p.rest_teams) == (2, 30, 0, 0)
    # own camp: the trained goddesses, the own guild
    own = crusade.camp_info(reg, cfg, conn, pid, row, c, crusade.SIDE_OWN)
    assert own.guild_id.L32 == conn.execute(
        "SELECT guild_id FROM players WHERE id = ?", (pid,)).fetchone()[0]
    assert own.guild_name == f"g{pid}" and own.angel_1.level == 0


def test_defender_cards_carry_the_merit_prize_and_the_finisher(reg, conn, cfg, pid):
    """Run 29 finding 3: GVGFightMemberRender.lua:103-114 draws prizes[1]
    after 胜利可获 (gvg000022), :149 defence_name after 终结者 (gvg000049),
    shown once the team is beaten; :199 puts the player's nickname there
    after a live win."""
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["hp"] = 0
    row = _joined_row(conn, cfg, pid, battle=battle)
    enemy = crusade.enemy_of(row)
    crusade.point_kill(cfg, battle, enemy, 1, 1802, crusade.BOT_TEAM_BASE + 1)
    crusade.save_battle(conn, pid, battle)
    row = _row(conn, pid)
    k = crusade.camp(reg, cfg, conn, pid, row, crusade.SIDE_ENEMY)
    msg = crusade.point_info(reg, cfg, conn, pid, row, k, 1)
    assert len(msg.teams) == 6
    merit = crusade.kill_exploit(cfg, 30000)
    assert merit == 24
    for t in msg.teams:
        assert [(p.category, p.refer, p.amount) for p in t.prizes] == [(74, 0, merit)]
    names = [(t.guid.L32 - crusade.bots.BOT_OBJ_BASE, t.defence_fail, t.defence_name)
             for t in msg.teams]
    assert names[1] == (1802, True, "stefan")
    assert all(n == "" for r, fail, n in names if r != 1802)


def test_camp_stats_follow_the_pushes(reg, conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    row = _joined_row(conn, cfg, pid, battle=battle)
    c = crusade.cycle(cfg, at(13, 12))

    def view():
        return crusade.camp_info(reg, cfg, conn, pid, _row(conn, pid), c, crusade.SIDE_ENEMY)

    msg = view()
    assert not msg.crystal_dead
    assert [msg.point_1_stat, msg.point_2_stat, msg.point_3_stat] == [0, 0, 0]
    assert [msg.angel_1_stat, msg.angel_2_stat, msg.angel_3_stat] == [0, 0, 0]
    assert msg.crystal.can_attack and not msg.angel_1.can_attack
    battle["crystal"]["hp"] = 0
    crusade.save_battle(conn, pid, battle)
    msg = view()
    assert msg.crystal_dead and msg.crystal.hp == 0 and not msg.crystal.can_attack
    assert [msg.point_1_stat, msg.point_2_stat, msg.point_3_stat] == [1, 1, 1]
    enemy = crusade.enemy_of(row)
    for m in enemy["members"]:
        crusade.point_kill(cfg, battle, enemy, 1, m["rank"], crusade.BOT_TEAM_BASE + 1)
    crusade.activate_angel(battle, 1)
    crusade.save_battle(conn, pid, battle)
    msg = view()
    assert [msg.point_1_stat, msg.point_2_stat, msg.point_3_stat] == [2, 1, 1]
    assert [msg.angel_1_stat, msg.angel_2_stat, msg.angel_3_stat] == [1, 0, 0]
    assert (msg.point_1.total_teams, msg.point_1.rest_teams) == (6, 0)
    assert all(t.defence_fail for t in msg.point_1.teams)
    assert msg.team_be_kill_num == 6
    assert msg.angel_1.order == 1 and msg.angel_1.can_attack
    battle["angels"]["1"]["hp"] = 0
    crusade.save_battle(conn, pid, battle)
    msg = view()
    assert [msg.angel_1_stat, msg.angel_2_stat, msg.angel_3_stat] == [2, 0, 0]
    assert msg.angel_1.hp == 0 and msg.angel_1.max_hp > 0
    own = crusade.camp_info(reg, cfg, conn, pid, _row(conn, pid), c, crusade.SIDE_OWN)
    assert not own.crystal_dead
    assert [own.point_1_stat, own.angel_1_stat, own.angel_2_stat] == [0, 0, 0]
    assert own.guild_point == 5500 and msg.guild_point == 0


def test_state_and_player_info(reg, conn, cfg, pid):
    c = crusade.cycle(cfg, at(10, 10))
    s = crusade.state_info(reg, c)
    assert (s.state, s.start_time, s.end_time) == (1, at(9, 5), at(12, 3))
    p = crusade.player_info(reg, crusade.player_owner(conn, pid), 2)
    assert (p.guid.H32, p.guid.L32, p.name, p.level, p.team_num) == (1, pid, "stefan", 75, 2)
    b = crusade.player_info(reg, crusade.bot_owner(_enemy()["members"][0]), 1)
    assert (b.guid.L32, b.name, b.team_num) == (crusade.bots.BOT_OBJ_BASE + 1801, "bot1", 1)
    b.SerializeToString()


def test_fight_rng_counts_fights_and_changes_stream(conn, cfg, pid):
    guild30(conn, pid)
    row = _joined_row(conn, cfg, pid)
    battle = crusade.battle_of(row)
    assert battle["fights"] == 0
    first = crusade.fight_rng(row, battle).random()
    second = crusade.fight_rng(row, battle).random()
    assert battle["fights"] == 2
    assert first != second
    import random
    assert first == random.Random(f"7:{R}:1").random()
    assert second == random.Random(f"7:{R}:2").random()


# -- Wave 17 B6a: the bot guild attacks (O-W17-8, O-W17-14) ---------------------------------

FIGHT_START, FIGHT_END = at(13, 11), at(13, 23)     # Sun 13-12 11:00-23:00 (CRUSADE_SCHEDULE)


def _own_row(conn, cfg, pid, power=10**9, defence=None, battle=None, **cols):
    """A joined row of round R whose battle carries the own camp (as the
    match roll writes it); `defence` pre-frozen when given; every bot team
    of `power`."""
    battle = battle if battle is not None else crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, battle.get("own_level", 0))
    if defence is not None:
        battle["own"]["defence"] = defence
    return _joined_row(conn, cfg, pid, battle=battle,
                       enemy=json.dumps(_enemy(power=power)), **cols)


def _own(conn, pid):
    return json.loads(_row(conn, pid)["battle"])["own"]


def _dispatch1(conn, cfg, pid):
    crusade.new_team(conn, cfg, pid, 1, team_units(cfg, 0))
    conn.execute("UPDATE crusade_teams SET road = 1 WHERE player_id = ?", (pid,))
    conn.commit()


NO_DEFENCE = {"1": [], "2": [], "3": []}


def test_bot_events_deterministic_for_seed(conn, cfg, pid):
    row = _own_row(conn, cfg, pid, defence={"1": [[1, 5000]], "2": [], "3": []})
    events = crusade.bot_schedule(cfg, row)
    assert crusade.BOT_ATTACKS_PER_MEMBER == 3                      # O-W17-14
    assert len(events) == crusade.BOT_MEMBERS * crusade.BOT_ATTACKS_PER_MEMBER
    assert events == sorted(events) == crusade.bot_schedule(cfg, row)
    assert all(FIGHT_START <= t < FIGHT_END for t, _r, _k in events)
    assert {(r, k) for _t, r, k in events} == {(1800 + m, k) for m in range(1, 7)
                                               for k in range(3)}
    one = crusade.advance_bots(cfg, row, FIGHT_END)
    assert one == crusade.advance_bots(cfg, row, FIGHT_END)
    assert [(e["time"], e["rank"], e["k"]) for e in one["events"]] == events
    other = _own_row(conn, cfg, pid, seed=8)                        # another stored seed
    assert crusade.bot_schedule(cfg, other) != events


def test_advance_bots_idempotent(reg, conn, cfg, pid):
    guild30(conn, pid)
    row = _own_row(conn, cfg, pid, defence={"1": [[1, 5000]], "2": [], "3": []})
    first = crusade.apply_bots(reg, conn, cfg, pid, row, FIGHT_END)
    conn.commit()
    assert len(first) == 18 and _own(conn, pid)["applied"] == 18
    after = _row(conn, pid)["battle"]
    assert crusade.apply_bots(reg, conn, cfg, pid, _row(conn, pid), FIGHT_END + 3600) == []
    assert _row(conn, pid)["battle"] == after
    # half the events now, the rest later: the same state
    _own_row(conn, cfg, pid, defence={"1": [[1, 5000]], "2": [], "3": []})
    mid = crusade.bot_schedule(cfg, _row(conn, pid))[8][0]
    part = crusade.apply_bots(reg, conn, cfg, pid, _row(conn, pid), mid)
    rest = crusade.apply_bots(reg, conn, cfg, pid, _row(conn, pid), FIGHT_END)
    assert len(part) >= 9 and part + rest == first
    assert _row(conn, pid)["battle"] == after


def test_no_bot_event_outside_fight(reg, conn, cfg, pid):
    guild30(conn, pid)
    _own_row(conn, cfg, pid)
    for now in (at(12, 10), FIGHT_START - 1):                      # Ready
        _row1, _c, out = crusade.load(reg, conn, cfg, pid, now)
        assert out["bot"] == []
        assert _own(conn, pid)["applied"] == 0 and _own(conn, pid)["defence"] is None
    # an unjoined round and a battle matched before Wave 17 never get any
    _own_row(conn, cfg, pid, defence=NO_DEFENCE, joined=0)
    assert crusade.apply_bots(reg, conn, cfg, pid, _row(conn, pid), FIGHT_END) == []
    _joined_row(conn, cfg, pid)
    assert crusade.apply_bots(reg, conn, cfg, pid, _row(conn, pid), FIGHT_END) == []
    assert "own" not in json.loads(_row(conn, pid)["battle"])


def test_roll_match_writes_the_own_camp(reg, conn, cfg, pid):
    guild30(conn, pid)
    crusade.load(reg, conn, cfg, pid, at(10, 10))
    _dispatch1(conn, cfg, pid)
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(12, 6))
    battle = json.loads(row["battle"])
    power = crusade.team_power(reg, cfg, conn, pid, team_units(cfg, 0))
    assert battle["own"] == {**crusade.new_own(cfg, battle["own_level"]),
                             "defence": {"1": [[1, power]], "2": [], "3": []},
                             "angel_level": int(row["angel_level"])}   # review 4
    assert battle["own"]["crystal"]["hp"] == crusade.building_hp(cfg, 0, battle["own_level"])


def test_offline_catch_up_at_load(reg, conn, cfg, pid):
    guild30(conn, pid)
    _dispatch1(conn, cfg, pid)
    _own_row(conn, cfg, pid)
    events = crusade.bot_schedule(cfg, _row(conn, pid))
    now = events[5][0]
    _row1, _c, out = crusade.load(reg, conn, cfg, pid, now)
    assert len(out["bot"]) == sum(1 for t, _r, _k in events if t <= now) >= 6
    applied = _own(conn, pid)["applied"]
    power = crusade.team_power(reg, cfg, conn, pid, team_units(cfg, 0))
    assert _own(conn, pid)["defence"] == {"1": [[1, power]], "2": [], "3": []}  # frozen
    _row2, _c, out = crusade.load(reg, conn, cfg, pid, at(13, 22, 59))
    assert applied + len(out["bot"]) == 18 == _own(conn, pid)["applied"]


def test_bot_kill_never_marks_player_attack_team_dead(reg, conn, cfg, pid):
    guild30(conn, pid)
    _dispatch1(conn, cfg, pid)
    before = [tuple(t) for t in _teams(conn, pid)]
    _own_row(conn, cfg, pid)                       # bots of power 10**9 win every fight
    row, c, out = crusade.load(reg, conn, cfg, pid, FIGHT_END)
    own = _own(conn, pid)
    assert own["points"]["1"]["dead"] == [1] and own["points"]["1"]["broken"] is True
    assert [tuple(t) for t in _teams(conn, pid)] == before          # dead 0, times kept
    kill, = [e for e in out["bot"] if e["kill"] is not None]
    assert (kill["target"], kill["road"], kill["kill"]) == (crusade.TARGET_POINT, 1, 1)
    power = crusade.team_power(reg, cfg, conn, pid, team_units(cfg, 0))
    assert kill["exploit"] == crusade.kill_exploit(cfg, power)
    assert own["members"][str(kill["rank"])]["kills"] == 1
    # roads 2 and 3 had nobody: taken without a fight, their goddesses woke
    assert own["points"]["2"]["broken"] and own["points"]["3"]["broken"]
    assert sorted(int(a["order"]) for a in own["angels"].values()) == [1, 2, 3]
    assert own["crystal"]["hp"] == 0 and own["crystal"]["score"] == 1000
    # the own camp draws it: crystal down, point 1 0/1, one kill; the bots' score
    msg = crusade.camp_info(reg, cfg, conn, pid, row, c, crusade.SIDE_OWN)
    assert msg.crystal.hp == 0 and msg.crystal_dead is True
    assert (msg.point_1.total_teams, msg.point_1.rest_teams) == (1, 0)
    assert msg.team_be_kill_num == 1 and msg.point_1_stat == 2 and msg.angel_1_stat >= 1
    assert msg.guild_point == 0                                     # the player scored nothing
    enemy = crusade.camp_info(reg, cfg, conn, pid, row, c, crusade.SIDE_ENEMY)
    assert enemy.guild_point == crusade.guild_point(own) > 0


def test_bot_tie_wins_a_point_fight_and_a_stronger_defender_holds(conn, cfg, pid):
    battle = crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    battle["own"]["crystal"].update(hp=0, score=1000)
    battle["own"]["defence"] = {"1": [[1, 100]], "2": [[2, 101]], "3": [[3, 101]]}
    row = _joined_row(conn, cfg, pid, battle=battle, enemy=json.dumps(_enemy(power=100)))
    out = crusade.advance_bots(cfg, row, FIGHT_END)
    own = out["battle"]["own"]
    assert own["points"]["1"]["dead"] == [1] and own["points"]["1"]["broken"]
    assert own["points"]["2"]["dead"] == [] and own["points"]["3"]["dead"] == []
    lost = [e for e in out["events"] if not e["win"]]
    assert lost and all(e["score"] == 0 and e["exploit"] == 0 for e in lost)


def test_tie_loses_101090(conn, cfg, pid):
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 1000
    battle["own"] = crusade.new_own(cfg, 0)
    battle["own"]["crystal"]["score"] = 1000                        # 1000 : 1000
    row = _joined_row(conn, cfg, pid, battle=battle)
    assert crusade.settle(conn, cfg, pid, row, at(14, 0)) == 1
    assert [m["entry"] for m in _mails(conn, pid)] == [101090]
    battle["own"]["crystal"]["score"] = 999                         # 1000 : 999
    row = _joined_row(conn, cfg, pid, battle=battle, settled=0)
    assert crusade.settle(conn, cfg, pid, row, at(14, 0)) == 1
    assert [m["entry"] for m in _mails(conn, pid)] == [101090, 101070]


def test_bot_events_applied_before_settle(reg, conn, cfg, pid):
    """A round whose fight ended while the player was away settles with every
    bot event applied."""
    guild30(conn, pid)
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["score"] = 300
    _own_row(conn, cfg, pid, battle=battle, defence=NO_DEFENCE, exploit=55,
             last_fight=at(13, 12))
    want = crusade.advance_bots(cfg, _row(conn, pid), FIGHT_END)["battle"]["own"]
    assert crusade.guild_point(want) > 300
    row, _c, out = crusade.load(reg, conn, cfg, pid, at(14, 10))
    assert out["mails"] >= 1 and out["bot"] == []         # a rolled round's events: no push
    assert _mails(conn, pid)[0]["entry"] == 101090
    last = json.loads(row["last"])
    assert last["bot_point"] == crusade.guild_point(want)
    assert last["bot_scores"] == crusade.scores(cfg, want)
    assert last["bot_last_fight"] == want["last"] > 0
    assert json.loads(row["history"])[-1]["win"] is False


def test_ranking_by_exploit_then_kills_player_first_on_a_tie():
    bots_ = [{"rank": 1801, "name": "a", "exploit": 50, "kills": 1},
             {"rank": 1802, "name": "b", "exploit": 90, "kills": 0},
             {"rank": 1803, "name": "c", "exploit": 50, "kills": 2},
             {"rank": 1804, "name": "d", "exploit": 0, "kills": 0}]
    rows = crusade.ranking(50, 1, bots_)
    assert [r["rank"] for r in rows] == [1802, 1803, 0, 1801]
    assert crusade.player_rank(rows) == 3
    assert crusade.player_rank(crusade.ranking(0, 0, bots_)) == 0


# -- Wave 17 B6a review 3 + 4: the defence and the goddess level are recorded -------------------


def test_goddess_training_in_fight_leaves_bot_damage_unchanged(reg, conn, cfg, pid):
    """Review 3: the own goddesses' HP comes from the angel_level frozen with
    the defence, so training the goddess during the Fight changes no damage."""
    guild30(conn, pid)

    def fresh():
        battle = crusade.new_battle(cfg, 10)
        row = _own_row(conn, cfg, pid, power=5000, battle=battle, defence=NO_DEFENCE,
                       angel_level=0)
        b = json.loads(row["battle"])
        b["own"]["crystal"].update(hp=0, score=1000)
        for r in ("1", "2", "3"):
            b["own"]["points"][r].update(broken=True, score=5500)
            b["own"]["angels"][r]["order"] = int(r)
        return _joined_row(conn, cfg, pid, battle=b, enemy=json.dumps(_enemy(power=5000)),
                           angel_level=0)

    row = fresh()
    crusade.apply_bots(reg, conn, cfg, pid, row, FIGHT_END)
    untrained = _own(conn, pid)
    assert untrained["applied"] == 18
    row = fresh()
    mid = crusade.bot_schedule(cfg, row)[8][0]
    crusade.apply_bots(reg, conn, cfg, pid, row, mid)
    crusade.row_state(conn, pid, angel_level=50)                    # trained in the Fight
    crusade.apply_bots(reg, conn, cfg, pid, _row(conn, pid), FIGHT_END)
    assert _own(conn, pid) == untrained
    assert crusade.building_hp(cfg, crusade.TARGET_ANGEL, 50) != crusade.building_hp(
        cfg, crusade.TARGET_ANGEL, 0)


def test_absent_fight_then_dissolved_teams_bots_fought_the_dispatched(reg, conn, cfg, pid):
    """Review 4: the defence recorded at the match roll (and refreshed until
    the Fight start) is what the bots fight, even when the teams are gone by
    the time the events are applied (the player was away all Fight)."""
    guild30(conn, pid)
    crusade.load(reg, conn, cfg, pid, at(10, 10))
    _dispatch1(conn, cfg, pid)
    crusade.load(reg, conn, cfg, pid, at(12, 6))                    # the match roll
    conn.execute("UPDATE crusade SET enemy = ? WHERE player_id = ?",
                 (json.dumps(_enemy(power=10**9)), pid))
    crusade.team_state(conn, pid, 1, units=[0] * crusade.TEAM_SIZE, road=0)   # gone
    conn.commit()
    row, _c, _out = crusade.load(reg, conn, cfg, pid, at(14, 10))   # next round's Rest
    last = json.loads(row["last"])
    assert sum(b["kills"] for b in last["bots"]) == 1               # team 1 was fought
