"""Crusade fights, buys and refill (plan B2 Wave 14 B3): 152_2029 challenge,
152_2031 fight, 152_2017 buy a fight time, 152_2045 refill."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, crusade, crusadefight, fightreport, item, notify
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
R = "2026-12-07"            # the reference round: Mon 07-12 00:00 to Mon 14-12 00:00
BOT = crusade.BOT_TEAM_BASE  # bot team on road r has team id BOT + r (4-6)


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


NOW = at(13, 12)            # Sun 13-12-2026 12:00, state 4 (fight)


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


def team_units(cfg, k=0) -> list[int]:
    """7 valid ints of team k (0-2): an angel, five heroes, one empty slot."""
    return [ANGELS[k]] + _heroes(cfg)[k * 5:k * 5 + 5] + [0]


@pytest.fixture(scope="module")
def bot_rows(reg, cfg, tmp_path_factory):
    """One real bot's snapshot unit rows (goddess first, with fight bytes)."""
    c = connect(tmp_path_factory.mktemp("tpl") / "player.db")
    p = create_player(c, "tpl", "tpl", guide_id=0)
    c.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    entry = _heroes(cfg)[0]
    grant_hero(c, p, entry, _q40(cfg, entry), star=1, level=75)
    c.commit()
    b = bots.bot(reg, cfg, c, p, 1801)
    rows = crusade._unit_rows(b.units)
    c.close()
    return rows


def _enemy(rows, power=30000):
    """A hand-written bot guild: 6 members x 3 teams of `power`, real units."""
    ms = []
    for m in range(1, crusade.BOT_MEMBERS + 1):
        ms.append({"rank": 1800 + m, "name": f"bot{m}", "level": 75, "avatar": 1,
                   "avatar_type": 2,
                   "teams": [{"team_id": BOT + t, "road": t, "power": power, "units": rows}
                             for t in crusade.ROADS]})
    return {"id": crusade.ENEMY_GUILD_ID, "name": "bot1", "level": 30, "crystal_level": 10,
            "members": ms}


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player with 16 quality-40 heroes and three angels, in a
    level-30 guild, with 20000 diamonds."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3, diamond = 20000 WHERE id = ?",
                 (p,))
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
    return Clock(NOW)


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return crusadefight.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (152, 2017): "CrusadeBuyFightTimesReq",
    (152, 2029): "CrusadeChallengeReq",
    (152, 2031): "CrusadeFightReq",
    (152, 2045): "CrusadeTeamFullHpReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _guid(reg, low):
    return reg.message_class("ClientUint64")(H32=1, L32=low)


def _row(conn, pid):
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (pid,)).fetchone()


def _team(conn, pid, tid=1):
    return conn.execute("SELECT * FROM crusade_teams WHERE player_id = ? AND team_id = ?",
                        (pid, tid)).fetchone()


def _battle(conn, pid):
    return json.loads(_row(conn, pid)["battle"])


def _diamond(conn, pid):
    return conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0]


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


def _keys(session):
    return [(s, c) for s, c, _m in session.outbox]


def _push(session, key):
    return [m for s, c, m in session.outbox if (s, c) == key]


def _setup(conn, cfg, pid, rows, teams=1, battle=None, joined=1, rnd=R, **cols):
    """A crusade row matched in round `rnd` with a hand-written bot guild,
    `teams` teams dispatched (team k on road k)."""
    for k in range(teams):
        crusade.new_team(conn, cfg, pid, k + 1, team_units(cfg, k))
        crusade.team_state(conn, pid, k + 1, road=k + 1)
    conn.execute("INSERT OR IGNORE INTO crusade (player_id) VALUES (?)", (pid,))
    values = {"round": rnd, "matched": 1, "joined": joined, "number": 1, "seed": 7,
              "enemy": json.dumps(_enemy(rows)),
              "battle": json.dumps(battle if battle is not None
                                   else crusade.new_battle(cfg, 10)), **cols}
    conn.execute("UPDATE crusade SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()


def _dead_crystal(cfg, rows=None):
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["hp"] = 0
    battle["crystal"]["score"] = 1000
    return battle


def _break_roads(cfg, battle, rows, roads, but=0):
    """Beat every defender team of `roads` (but the last `but` of the first
    road) and wake their goddesses, in order."""
    enemy = _enemy(rows)
    for r in roads:
        teams_on = crusade.road_teams(enemy, r)
        if r == roads[0] and but:
            teams_on = teams_on[:-but]
        for rank, tid in teams_on:
            crusade.point_kill(cfg, battle, enemy, r, rank, tid)
        if crusade.point_broken(battle, enemy, r):
            crusade.activate_angel(battle, r)
    return battle


def _fight(reg, hs, session, cfg, target, road=0, rank=0, dtid=0, team=1, units=None):
    fields = {"target": target, "road": road, "attacker_team_id": team,
              "units": units if units is not None else team_units(cfg, team - 1)}
    if target == crusade.TARGET_POINT:
        fields.update(defender=_guid(reg, bots.BOT_OBJ_BASE + rank), defender_team_id=dtid)
    return _call(reg, hs, session, (152, 2031), **fields)


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.crusadefight"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handler_keys(hs):
    assert set(hs) == {(152, 2017), (152, 2029), (152, 2031), (152, 2045)}


# -- 152_2029 ------------------------------------------------------------------


def test_challenge_lists_the_defender_full_hp(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    res = _call(reg, hs, session, (152, 2029), target=1, road=1,
                defender=_guid(reg, bots.BOT_OBJ_BASE + 1803), defender_team_id=BOT + 1)
    assert session.reply_status == 0
    assert len(res.units) == len(bot_rows) and len(res.unit_stats) == len(bot_rows)
    assert res.units[0].id.H32 == 2 and res.units[0].position == 0
    assert [u.position for u in res.units] == [int(r["position"]) for r in bot_rows]
    assert all((s.hp, s.max_hp, s.died) == (100, 100, False) for s in res.unit_stats)
    res.SerializeToString()
    assert session.outbox == []


def test_challenge_before_the_crystal_falls_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    res = _call(reg, hs, session, (152, 2029), target=1, road=1,
                defender=_guid(reg, bots.BOT_OBJ_BASE + 1801), defender_team_id=BOT + 1)
    assert session.reply_status == 338101 and len(res.units) == 0


def test_challenge_bad_requests_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    cases = [dict(target=0, road=1), dict(target=1, road=4),
             dict(target=1, road=1, defender=_guid(reg, bots.BOT_OBJ_BASE + 1),
                  defender_team_id=BOT + 1),
             dict(target=1, road=1, defender=_guid(reg, bots.BOT_OBJ_BASE + 1801),
                  defender_team_id=BOT + 2)]       # bot team BOT + 2 stands on road 2
    for fields in cases:
        _call(reg, hs, session, (152, 2029), **fields)
        assert session.reply_status == 338101, fields


def test_defender_from_another_district_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    other = reg.message_class("ClientUint64")(H32=crusade.DISTRICT + 1,
                                              L32=bots.BOT_OBJ_BASE + 1801)
    res = _call(reg, hs, session, (152, 2029), target=1, road=1, defender=other,
                defender_team_id=BOT + 1)
    assert session.reply_status == 338101 and len(res.units) == 0
    _call(reg, hs, session, (152, 2031), target=1, road=1, attacker_team_id=1,
          units=team_units(cfg, 0), defender=other, defender_team_id=BOT + 1)
    assert session.reply_status == 338101
    assert _team(conn, pid)["point_times"] == 2
    assert _battle(conn, pid)["points"]["1"]["beaten"] == []


def test_challenge_beaten_338086(reg, hs, session, conn, cfg, pid, bot_rows):
    battle = _break_roads(cfg, _dead_crystal(cfg), bot_rows, [1], but=1)
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    _call(reg, hs, session, (152, 2029), target=1, road=1,
          defender=_guid(reg, bots.BOT_OBJ_BASE + 1801), defender_team_id=BOT + 1)
    assert session.reply_status == 338086
    _call(reg, hs, session, (152, 2029), target=1, road=1,
          defender=_guid(reg, bots.BOT_OBJ_BASE + 1806), defender_team_id=BOT + 1)
    assert session.reply_status == 0


# -- 152_2031: gates -------------------------------------------------------------


def test_fight_outside_the_fight_phase_stage_code(reg, hs, session, conn, cfg, pid, bot_rows,
                                                 clock):
    _setup(conn, cfg, pid, bot_rows)
    clock.t = at(12, 10)                      # Sat 10:00, Ready
    res = _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338082 and not res.HasField("point_info")
    assert _team(conn, pid)["crystal_times"] == 2


def test_fight_not_joined_338085(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows, joined=0)
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338085


def test_fight_gate_in_the_header_without_load(reg, hs, session, conn, cfg, pid):
    conn.execute("UPDATE guilds SET level = 29")
    conn.commit()
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338065
    assert _row(conn, pid) is None


def test_fight_units_not_the_team_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    other = team_units(cfg, 1)
    _fight(reg, hs, session, cfg, 0, units=other)
    assert session.reply_status == 338101
    _fight(reg, hs, session, cfg, 0, units=team_units(cfg, 0)[:6])
    assert session.reply_status == 338101
    _fight(reg, hs, session, cfg, 0, team=2)                  # no team 2
    assert session.reply_status == 338101
    crusade.team_state(conn, pid, 1, road=0)                  # idle
    conn.commit()
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338101
    assert _team(conn, pid)["crystal_times"] == 2


def test_fight_positions_may_differ(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    units = team_units(cfg, 0)
    moved = [units[0], 0] + units[1:6]
    _fight(reg, hs, session, cfg, 0, units=moved)
    assert session.reply_status == 0


# -- 152_2031: the crystal ----------------------------------------------------------


def test_crystal_hit_pays_exploit_and_score_and_stores_a_report(reg, settings, hs, session, conn,
                                                                cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    top = crusade.building_hp(cfg, 0, 10, 0)
    res = _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 0
    assert res.fight_result == 1 and getattr(res, "break") is False
    assert 0 < res.damage < top
    assert res.point == 1000 * res.damage // top and res.point > 0
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(74, 0, 53)]
    assert res.crystal_info.hp == top - res.damage and res.crystal_info.max_hp == top
    assert res.point_info.point_idx == 1 and res.point_info.total_teams == 6
    battle = _battle(conn, pid)
    assert battle["crystal"] == {"hp": top - res.damage, "score": res.point}
    assert battle["fights"] == 1
    row = _row(conn, pid)
    assert (row["exploit"], row["kills"], row["last_fight"]) == (53, 0, NOW)
    assert conn.execute("SELECT crusade_point FROM players WHERE id = ?",
                        (pid,)).fetchone()[0] == 53
    assert _team(conn, pid)["crystal_times"] == 1
    assert _keys(session) == [(5, 2008), (152, 2042)]
    gp, = _push(session, (152, 2042))
    assert gp.point == res.point and gp.guild.L32 == conn.execute(
        "SELECT guild_id FROM players WHERE id = ?", (pid,)).fetchone()[0]
    # the report replays through 211_2251
    rep = fightreport.handlers(reg, settings, conn, cfg)[(211, 2251)](
        session, reg.message_class("FightReporterReq")(reporter_id=res.reporter_id))
    assert rep.status == 0 and rep.fight_type == 28 and len(rep.teams) == 2
    assert rep.teams[1].team.units[0].unit.max_hp == top
    assert not conn.in_transaction


def test_crystal_break_mails_101000_and_pushes_2036(reg, hs, session, conn, cfg, pid, bot_rows):
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["hp"] = 1
    battle["crystal"]["score"] = 400
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    res = _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 0
    assert getattr(res, "break") is True and res.damage == 1 and res.point == 600
    assert _battle(conn, pid)["crystal"] == {"hp": 0, "score": 1000}
    m, = conn.execute("SELECT * FROM mails WHERE player_id = ?", (pid,)).fetchall()
    assert m["entry"] == 101000
    assert _keys(session) == [(5, 2008), (152, 2036), (152, 2042), (5, 2008)]
    br, = _push(session, (152, 2036))
    assert (br.guild_id.L32, br.target, br.road) == (crusade.ENEMY_GUILD_ID, 0, 0)


def test_crystal_dead_338087(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338087


def test_crystal_times_spent_338076(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    for _ in range(2):
        _fight(reg, hs, session, cfg, 0)
        assert session.reply_status == 0
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338076
    assert _battle(conn, pid)["fights"] == 2


def test_two_fights_store_reports_with_different_urandom(reg, hs, session, conn, cfg, pid,
                                                         bot_rows):
    """fight_rng is seeded per fight (battle["fights"]), so two reports differ."""
    _setup(conn, cfg, pid, bot_rows)
    rids = []
    for _ in range(2):
        res = _fight(reg, hs, session, cfg, 0)
        assert session.reply_status == 0
        rids.append(int(res.reporter_id))
    urandoms = []
    for rid in rids:
        body = conn.execute("SELECT body FROM fight_reports WHERE id = ?", (rid,)).fetchone()[0]
        rep = reg.message_class("FightReporterRes")()
        rep.ParseFromString(body)
        assert len(rep.urandom) == 64
        urandoms.append(list(rep.urandom))
    assert urandoms[0] != urandoms[1]


def test_break_with_an_overflow_mail_queues_mail_arrived_once(reg, hs, session, conn, cfg, pid,
                                                              bot_rows, monkeypatch):
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["hp"] = 1
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    real = item.grant_prizes

    def with_mail(*a, **k):
        out = real(*a, **k)
        out["mails"].append(999)              # as if an overflow mail went out too
        return out

    monkeypatch.setattr(item, "grant_prizes", with_mail)
    res = _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 0 and getattr(res, "break") is True
    mails = [m for m in _push(session, (5, 2008)) if m.ident == notify.IDENT_MAIL]
    assert len(mails) == 1


# -- 152_2031: points ------------------------------------------------------------------


def test_point_win_beats_the_defender_and_pushes_2040(reg, hs, session, conn, cfg, pid,
                                                      bot_rows, monkeypatch):
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 1)
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    res = _fight(reg, hs, session, cfg, 1, road=1, rank=1802, dtid=BOT + 1)
    assert session.reply_status == 0
    assert res.fight_result == 1 and getattr(res, "break") is False and res.damage == 0
    assert res.point == 250 + 666
    assert [(p.category, p.amount) for p in res.prizes] == []    # floor(1 x 0.0008) = 0
    assert res.point_info.point_idx == 1 and res.point_info.rest_teams == 5
    assert [t.defence_fail for t in res.point_info.teams].count(True) == 1
    assert _battle(conn, pid)["points"]["1"]["beaten"] == [[1802, BOT + 1]]
    row = _row(conn, pid)
    assert (row["kills"], row["exploit"]) == (1, 0)
    assert _team(conn, pid)["point_times"] == 1 and _team(conn, pid)["dead"] == 0
    assert _keys(session) == [(152, 2040), (152, 2042)]
    die, = _push(session, (152, 2040))
    assert (die.guild_id.L32, die.guid.L32, die.team_id, die.road) == (
        crusade.ENEMY_GUILD_ID, bots.BOT_OBJ_BASE + 1802, BOT + 1, 1)
    gp, = _push(session, (152, 2042))
    assert gp.point == 1000 + 916


def test_point_win_on_road_1_while_owning_teams_1_to_3(reg, hs, session, conn, cfg, pid,
                                                      bot_rows, monkeypatch):
    """Run 29: the player owns teams 1, 2 and 3 (team k on road k) and wins a
    point fight against the bot team on road 1; the fight resolves against bot
    team BOT + 1, and the player's own team id 1 is no defender."""
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 1)
    _setup(conn, cfg, pid, bot_rows, teams=3, battle=_dead_crystal(cfg))
    assert [int(t["team_id"]) for t in crusade.teams(conn, pid)] == [1, 2, 3]
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=1)
    assert session.reply_status == 338101                    # 1 is the player's own team
    assert _battle(conn, pid)["points"]["1"]["beaten"] == []
    session.outbox.clear()
    res = _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    assert session.reply_status == 0 and res.fight_result == 1
    assert _battle(conn, pid)["points"]["1"]["beaten"] == [[1801, BOT + 1]]
    die, = _push(session, (152, 2040))
    assert (die.guild_id.L32, die.guid.L32, die.team_id, die.road) == (
        crusade.ENEMY_GUILD_ID, bots.BOT_OBJ_BASE + 1801, BOT + 1, 1)
    assert [(t["team_id"], t["road"], t["dead"]) for t in
            conn.execute("SELECT * FROM crusade_teams WHERE player_id = ? ORDER BY team_id",
                         (pid,))] == [(1, 1, 0), (2, 2, 0), (3, 3, 0)]
    assert _team(conn, pid)["point_times"] == 1


def test_point_win_pays_exploit_by_defender_power(reg, hs, session, conn, cfg, pid, bot_rows,
                                                  monkeypatch):
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 1000)
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    res = _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    assert [(p.category, p.amount) for p in res.prizes] == []    # floor(1000 x 0.0008) = 0
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 2500)
    session.outbox.clear()
    res = _fight(reg, hs, session, cfg, 1, road=1, rank=1802, dtid=BOT + 1)
    assert session.reply_status == 0 and res.fight_result == 1
    # floor(2500 x 0.0008) = 2
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(74, 0, 2)]
    assert _row(conn, pid)["exploit"] == 2
    assert _keys(session) == [(5, 2008), (152, 2040), (152, 2042)]


def test_point_loss_marks_the_team_dead(reg, hs, session, conn, cfg, pid, bot_rows, monkeypatch):
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 10 ** 9)
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    res = _fight(reg, hs, session, cfg, 1, road=2, rank=1801, dtid=BOT + 2)
    assert session.reply_status == 0
    assert res.fight_result == 0 and res.point == 0 and len(res.prizes) == 0
    assert res.HasField("point_info") and res.point_info.rest_teams == 6
    t = _team(conn, pid)
    assert (t["dead"], t["point_times"]) == (1, 1)
    assert _battle(conn, pid)["points"]["2"]["beaten"] == []
    assert _row(conn, pid)["kills"] == 0
    assert session.outbox == []
    rep = conn.execute("SELECT result, score FROM fight_reports WHERE id = ?",
                       (int(res.reporter_id),)).fetchone()
    assert tuple(rep) == (0, 0)


def test_dead_team_338076(reg, hs, session, conn, cfg, pid, bot_rows, monkeypatch):
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 10 ** 9)
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    assert session.reply_status == 338076
    assert _team(conn, pid)["point_times"] == 1
    crusade.team_state(conn, pid, 1, dead=0, point_times=0)
    conn.commit()
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    assert session.reply_status == 338076


def test_point_codes(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    assert session.reply_status == 338101                    # the crystal stands
    battle = _break_roads(cfg, _dead_crystal(cfg), bot_rows, [1, 2], but=1)
    crusade.save_battle(conn, pid, battle)
    conn.commit()
    _fight(reg, hs, session, cfg, 1, road=2, rank=1801, dtid=BOT + 2)
    assert session.reply_status == 338106                    # road 2 broken
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 1)
    assert session.reply_status == 338086                    # beaten
    _fight(reg, hs, session, cfg, 1, road=1, rank=1801, dtid=BOT + 3)
    assert session.reply_status == 338101                    # bot team BOT + 3 stands on road 3
    _fight(reg, hs, session, cfg, 1, road=0, rank=1801, dtid=BOT + 1)
    assert session.reply_status == 338101
    _fight(reg, hs, session, cfg, 3, road=1)
    assert session.reply_status == 338101


def test_sixth_kill_breaks_the_road_activates_its_goddess(reg, hs, session, conn, cfg, pid,
                                                          bot_rows, monkeypatch):
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 1)
    battle = _break_roads(cfg, _dead_crystal(cfg), bot_rows, [1], but=1)
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    res = _fight(reg, hs, session, cfg, 1, road=1, rank=1806, dtid=BOT + 1)
    assert session.reply_status == 0
    assert getattr(res, "break") is True and res.point == 5500 - 5 * 916
    b = _battle(conn, pid)
    assert b["points"]["1"]["score"] == 5500 and b["angels"]["1"]["order"] == 1
    m, = conn.execute("SELECT * FROM mails WHERE player_id = ?", (pid,)).fetchall()
    assert m["entry"] == 101010
    assert _keys(session) == [(152, 2040), (152, 2036), (152, 2042), (5, 2008)]
    br, = _push(session, (152, 2036))
    assert (br.target, br.road) == (1, 1)
    assert res.point_info.rest_teams == 0
    assert _row(conn, pid)["kills"] == 1


# -- 152_2031: goddesses -----------------------------------------------------------------


def test_angel_before_its_point_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    _fight(reg, hs, session, cfg, 2, road=1)
    assert session.reply_status == 338101
    assert json.loads(_team(conn, pid)["angel_times"]) == [1, 1, 1]


def test_angel_second_order_has_3_5x_hp(reg, hs, session, conn, cfg, pid, bot_rows):
    battle = _break_roads(cfg, _dead_crystal(cfg), bot_rows, [1, 2])
    assert battle["angels"]["2"]["order"] == 2
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    base = int(crusade.npc_row(cfg, 11000100, 10)["arg2"])
    res = _fight(reg, hs, session, cfg, 2, road=2)
    assert session.reply_status == 0
    assert res.angel_info.max_hp == base * 7 // 2 and res.angel_info.order == 2
    assert res.angel_info.hp == base * 7 // 2 - res.damage
    assert res.point_info.point_idx == 2
    assert [(p.category, p.amount) for p in res.prizes] == [(74, 67000 * 7 // 2 * 8 // 10000)]
    assert json.loads(_team(conn, pid)["angel_times"]) == [1, 0, 1]
    assert _battle(conn, pid)["angels"]["2"]["hp"] == base * 7 // 2 - res.damage
    # one time only
    _fight(reg, hs, session, cfg, 2, road=2)
    assert session.reply_status == 338076


def test_angel_broken_338105(reg, hs, session, conn, cfg, pid, bot_rows):
    battle = _break_roads(cfg, _dead_crystal(cfg), bot_rows, [1])
    battle["angels"]["1"]["hp"] = 0
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    _fight(reg, hs, session, cfg, 2, road=1)
    assert session.reply_status == 338105


def test_angel_break_mails_101040_and_pushes_2036(reg, hs, session, conn, cfg, pid, bot_rows):
    battle = _break_roads(cfg, _dead_crystal(cfg), bot_rows, [1])
    battle["angels"]["1"]["hp"] = 5
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    res = _fight(reg, hs, session, cfg, 2, road=1)
    assert session.reply_status == 0 and getattr(res, "break") is True and res.damage == 5
    assert res.point == 500
    m, = conn.execute("SELECT * FROM mails WHERE player_id = ?", (pid,)).fetchall()
    assert m["entry"] == 101040
    br, = _push(session, (152, 2036))
    assert (br.target, br.road) == (2, 1)


def test_fight_res_sets_break_damage_point_and_point_info(reg, hs, session, conn, cfg, pid,
                                                          bot_rows, monkeypatch):
    monkeypatch.setattr(crusade, "member_power", lambda e, rank, tid: 10 ** 9)
    _setup(conn, cfg, pid, bot_rows, battle=_dead_crystal(cfg))
    res = _fight(reg, hs, session, cfg, 1, road=3, rank=1801, dtid=BOT + 3)
    for f in ("fight_result", "reporter_id", "break", "damage", "point", "point_info"):
        assert res.HasField(f), f
    assert getattr(res, "break") is False and res.damage == 0 and res.point == 0
    assert res.reporter_id == float(int(res.reporter_id)) and res.reporter_id > 0
    assert res.point_info.point_idx == 3 and res.point_info.max_teams == 30
    res.SerializeToString()


# -- 152_2017 ------------------------------------------------------------------------------


def test_buy_charges_300_then_500(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    _call(reg, hs, session, (152, 2017), team_id=1, target=0, road=0)
    assert session.reply_status == 0 and _diamond(conn, pid) == 19700
    t = _team(conn, pid)
    assert (json.loads(t["buys"]), t["crystal_times"]) == ([1, 0, 0, 0, 0], 3)
    _call(reg, hs, session, (152, 2017), team_id=1, target=0, road=0)
    assert _diamond(conn, pid) == 19200
    assert json.loads(_team(conn, pid)["buys"]) == [2, 0, 0, 0, 0]
    _call(reg, hs, session, (152, 2017), team_id=1, target=1, road=2)
    _call(reg, hs, session, (152, 2017), team_id=1, target=2, road=3)
    t = _team(conn, pid)
    assert json.loads(t["buys"]) == [2, 1, 0, 0, 1]
    assert (t["point_times"], json.loads(t["angel_times"])) == (3, [1, 1, 2])
    assert _diamond(conn, pid) == 19200 - 300 - 300
    assert _keys(session) == [(5, 2008)] * 4
    assert list(session.outbox[-1][2].data) == [float(18600)]


def test_buy_bad_requests_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    for fields in (dict(team_id=2, target=0, road=0), dict(team_id=1, target=1, road=0),
                   dict(team_id=1, target=2, road=4), dict(team_id=1, target=3, road=1),
                   dict(team_id=1, target=0, road=1)):
        _call(reg, hs, session, (152, 2017), **fields)
        assert session.reply_status == 338101, fields
    assert _diamond(conn, pid) == 20000


def test_buy_short_327938(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    conn.execute("UPDATE players SET diamond = 299 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (152, 2017), team_id=1, target=0, road=0)
    assert session.reply_status == 327938 and _diamond(conn, pid) == 299
    assert json.loads(_team(conn, pid)["buys"]) == [0, 0, 0, 0, 0]


def test_buy_past_the_last_tier_338076(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    crusade.team_state(conn, pid, 1, buys=[7 + 999, 0, 0, 0, 0])
    conn.commit()
    _call(reg, hs, session, (152, 2017), team_id=1, target=0, road=0)
    assert session.reply_status == 338076 and _diamond(conn, pid) == 20000


def test_buy_outside_the_fight_phase(reg, hs, session, conn, cfg, pid, bot_rows, clock):
    _setup(conn, cfg, pid, bot_rows)
    clock.t = at(13, 23, 30)                  # End
    _call(reg, hs, session, (152, 2017), team_id=1, target=0, road=0)
    assert session.reply_status == 338084 and _diamond(conn, pid) == 20000


# -- 152_2045 ------------------------------------------------------------------------------


def test_full_hp_charges_1000_and_revives(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    crusade.team_state(conn, pid, 1, dead=1)
    conn.commit()
    _call(reg, hs, session, (152, 2045), team_id=1)
    assert session.reply_status == 0
    assert _diamond(conn, pid) == 19000 and _team(conn, pid)["dead"] == 0
    assert _keys(session) == [(5, 2008)]


def test_full_hp_alive_team_338101(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    _call(reg, hs, session, (152, 2045), team_id=1)
    assert session.reply_status == 338101
    _call(reg, hs, session, (152, 2045), team_id=3)
    assert session.reply_status == 338101
    assert _diamond(conn, pid) == 20000


def test_full_hp_short_327938(reg, hs, session, conn, cfg, pid, bot_rows):
    _setup(conn, cfg, pid, bot_rows)
    crusade.team_state(conn, pid, 1, dead=1)
    conn.execute("UPDATE players SET diamond = 999 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (152, 2045), team_id=1)
    assert session.reply_status == 327938 and _team(conn, pid)["dead"] == 1


# -- transactions (standing rule 9) -----------------------------------------------------------


def test_failed_fight_after_report_rolls_back(reg, hs, session, conn, cfg, pid, bot_rows,
                                              monkeypatch):
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["hp"] = 1               # this fight would break and mail
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    before = {t: _dump(conn, t) for t in ("crusade", "crusade_teams", "fight_reports", "mails",
                                          "players")}

    def boom(*a, **k):
        raise RuntimeError("grant down")

    monkeypatch.setattr(item, "grant_prizes", boom)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="grant down"):
        _fight(reg, hs, session, cfg, 0)
    assert {t: _dump(conn, t) for t in before} == before
    assert session.outbox == [("sentinel",)]


def test_failed_break_mail_rolls_back(reg, hs, session, conn, cfg, pid, bot_rows, monkeypatch):
    battle = crusade.new_battle(cfg, 10)
    battle["crystal"]["hp"] = 1
    _setup(conn, cfg, pid, bot_rows, battle=battle)
    before = {t: _dump(conn, t) for t in ("crusade", "crusade_teams", "fight_reports", "mails",
                                          "players")}

    def boom(*a, **k):
        raise RuntimeError("mail down")

    monkeypatch.setattr(crusade, "break_mail", boom)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="mail down"):
        _fight(reg, hs, session, cfg, 0)
    assert {t: _dump(conn, t) for t in before} == before
    assert session.outbox == [("sentinel",)]


def test_failed_buy_rolls_back(reg, settings, session, conn, cfg, pid, bot_rows, clock):
    _setup(conn, cfg, pid, bot_rows)
    before = (_dump(conn, "crusade_teams"), _diamond(conn, pid))
    bad = crusadefight.handlers(reg, settings, FailingConn(conn, "UPDATE crusade_teams"), cfg,
                                clock=clock)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="forced"):
        _call(reg, bad, session, (152, 2017), team_id=1, target=0, road=0)
    assert (_dump(conn, "crusade_teams"), _diamond(conn, pid)) == before
    assert session.outbox == [("sentinel",)]


def test_failed_full_hp_rolls_back(reg, settings, session, conn, cfg, pid, bot_rows, clock):
    _setup(conn, cfg, pid, bot_rows)
    crusade.team_state(conn, pid, 1, dead=1)
    conn.commit()
    before = (_dump(conn, "crusade_teams"), _diamond(conn, pid))
    bad = crusadefight.handlers(reg, settings, FailingConn(conn, "UPDATE crusade_teams"), cfg,
                                clock=clock)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="forced"):
        _call(reg, bad, session, (152, 2045), team_id=1)
    assert (_dump(conn, "crusade_teams"), _diamond(conn, pid)) == before
    assert session.outbox == [("sentinel",)]


def test_refusal_after_load_commits_the_round_roll(reg, hs, session, conn, cfg, pid, bot_rows,
                                                   clock):
    """A refusal keeps load's writes (the _run refusal-commit rule)."""
    _setup(conn, cfg, pid, bot_rows, rnd="2026-11-30", joined=0, matched=1)
    clock.t = at(13, 12)
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 338085
    assert _row(conn, pid)["round"] == R and not conn.in_transaction


# -- Wave 17 B6a: bot events applied by the fight's load (O-W17-8) --------------------------


def _with_own(cfg, battle=None):
    battle = battle if battle is not None else crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    return battle


def test_fight_pushes_the_bot_events_its_load_applied(reg, hs, session, conn, cfg, pid,
                                                      bot_rows):
    _setup(conn, cfg, pid, bot_rows, battle=_with_own(cfg))
    events = crusade.bot_schedule(cfg, _row(conn, pid))
    assert any(t <= NOW for t, _r, _k in events)
    _fight(reg, hs, session, cfg, 0)
    assert session.reply_status == 0
    own = _battle(conn, pid)["own"]
    assert own["applied"] == sum(1 for t, _r, _k in events if t <= NOW)
    if crusade.guild_point(own):
        bot_score, = [m for m in _push(session, (152, 2042))
                      if m.guild.L32 == crusade.ENEMY_GUILD_ID]
        assert bot_score.point == crusade.guild_point(own)


def test_failed_attack_rolls_back_bot_state(reg, hs, session, conn, cfg, pid, bot_rows,
                                            monkeypatch):
    _setup(conn, cfg, pid, bot_rows, battle=_with_own(cfg))
    assert any(t <= NOW for t, _r, _k in crusade.bot_schedule(cfg, _row(conn, pid)))
    before = {t: _dump(conn, t) for t in ("crusade", "crusade_teams", "fight_reports", "mails",
                                          "players")}

    def boom(*a, **k):
        raise RuntimeError("grant down")

    monkeypatch.setattr(item, "grant_prizes", boom)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="grant down"):
        _fight(reg, hs, session, cfg, 0)
    assert {t: _dump(conn, t) for t in before} == before        # own camp untouched
    assert _battle(conn, pid)["own"]["applied"] == 0
    assert session.outbox == [("sentinel",)]                    # no bot push survives
