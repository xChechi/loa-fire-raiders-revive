"""The crusade core (plan B2 Wave 14 A3): calendar, gate, teams, the round
and match rolls, the round mails (A3a); battle state, decisions, damage,
scores and the views (A3b)."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server import db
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
                   "teams": [{"team_id": t, "road": t, "power": power, "units": []}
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
        assert [(t["team_id"], t["road"]) for t in m["teams"]] == [(1, 1), (2, 2), (3, 3)]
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
    assert out == {"mails": 2}
    assert c.round == "2026-12-14" and row["round"] == "2026-12-14"
    assert row["settled"] == 0 and row["joined"] == 0      # the new round
    assert json.loads(row["history"])[0]["win"] is True    # the old one, settled first
    assert json.loads(row["last"])["guild_point"] == 300
    assert [m["entry"] for m in _mails(conn, pid)] == [101070, 101080]
    _row2, _c2, out2 = crusade.load(reg, conn, cfg, pid, at(14, 11))
    assert out2 == {"mails": 0}


def test_load_leaves_a_newer_round_alone(reg, conn, cfg, pid):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, rnd="2026-12-14")
    before = _dump(conn, "crusade")
    row, c, out = crusade.load(reg, conn, cfg, pid, at(10, 10))
    assert (row["round"], c.round, out) == ("2026-12-14", R, {"mails": 0})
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
