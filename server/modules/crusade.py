"""The crusade core (公会争霸 GVG, function 60030; plan B2 Wave 14 A3).

No handlers live here: crusadeworld (B1), crusadeteam (B2), crusadefight
(B3), crusadetrain (B4), crusaderank (B5) and the login settlement (C1) call
these helpers. It owns the weekly calendar, the per-player `crusade` row (the
round, the bot-guild snapshot, the battle state, the counters, the goddess
training) and `crusade_teams`, the match roll, the round mails.

Run 29a (docs/dev-loop.md §7): A1 is recorded separately; A3 was built on the
plan's defaults without its outcomes (Wave 14 A3 brief, 07-12-2026). Quote the
run 29a outcomes here once that write-up is committed.

Calendar (O-W14-1, settled 1). CRUSADE_SCHEDULE "3:5,6:3,6:5,7:11,7:23,7:24"
is six weekday:hour pairs (weekday 1 = Monday, 7 = Sunday; hour 0-24): the
starts of Regist, Match, Ready, Fight and End, then the end of End. A round
runs from Monday 00:00 to the next Monday 00:00 and is named by the ISO date
of its Monday; Rest is Monday 00:00 to the Regist start. The six pairs must
tile the round exactly (End ending at the next Monday 00:00), else ValueError.
Bounds are built with datetime/timedelta from the Monday (as sparda._at) and
go on the wire as absolute unix seconds.

Rounds (O-W14-16, O-W14-2/3). load() makes the row, settles the stored round
(the result and rank mails, O-W14-11/12, once Monday 00:00 has passed), rolls
a new round (the finished joined round is snapshotted into `last` first; then
every team returns to road 0, alive, with the variables' fight times), then
rolls the match: the first load at or after the Match start sets `matched`
and, when a team is dispatched, `joined`, `number` + 1, the seed and the bot
guild snapshot. roll_match is the only caller of bots.bot (through
tournament.bot_teams); views and fights read the snapshot.

The bot guild (O-W14-3). BOT_MEMBERS = 6 arena bots at consecutive ranks
R0 + 1 .. R0 + 6, R0 = clamp(R - 3, 0, LADDER - 6) around the player's arena
rank R (LADDER + 1 when unranked). Member k fields the three bots of
tournament.bot_teams(rank), team t on road t, each unit stored with its
position and base64 ClientFightUnit (the 15-line equivalent of
sparda._unit_rows, which is private; not refactored here). The crystal level
(O-W14-5) is the highest crusade_npc_level_info level of npc 11000000 whose
power <= the camp's power per member, 0 when none is.

Imports (standing rule 14): only db, item, mail, bots, hero, gve
(estimate_damage), shop (refresh_cost) and tournament of the server modules;
no sparda*, login, arena, toparena, memory, magic*, tour* or crusade* handler
module.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import sqlite3
import time as _time
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from fractions import Fraction

from server import db
from server.config import Config
from server.modules import bots, item, mail, tournament
from server.net.registry import Registry

log = logging.getLogger("loa.crusade")

FUNCTION = 60030                # 公会争霸 (functions.db; FunctionType.lua:33)
BUILDING = 23000                # guild_building_info 公会争霸, unlock_level read fail-loud

# CrossGVGDefine.lua:13-24
REST, REGIST, MATCH, READY, FIGHT, END = 0, 1, 2, 3, 4, 5
STATES = (REST, REGIST, MATCH, READY, FIGHT, END)
# GVGDataHelp.lua:36-60
TARGET_CRYSTAL, TARGET_POINT, TARGET_ANGEL = 0, 1, 2
ROADS = (1, 2, 3)

# variables.db (settled 1, 5-9), read fail-loud
SCHEDULE_KEY = "CRUSADE_SCHEDULE"
CRYSTAL_NPC_GROUP_KEY = "CRUSADE_CRYSTAL_NPC_GROUP"
ANGEL_NPC_GROUP_KEY = "CRUSADE_ANGEL_NPC_GROUP"
SECOND_ANGEL_BUFF_KEY = "CRUSADE_SECOND_ANGEL_BUFF"
THIRD_ANGEL_BUFF_KEY = "CRUSADE_THIRD_ANGEL_BUFF"
CRYSTAL_FIGHT_TIMES_KEY = "CRUSADE_CRYSTAL_FIGHT_TIMES"
POINT_FIGHT_TIMES_KEY = "CRUSADE_POINT_FIGHT_TIMES"
ANGEL_FIGHT_TIMES_KEY = "CRUSADE_ANGEL_FIGHT_TIMES"
BUY_FIGHT_TIMES_COST_KEY = "CRUSADE_BUY_FIGHT_TIMES_COST"
HP_FULL_PRICE_KEY = "CRUSADE_HP_FULL_PRICE"
POINT_KILL_ARG_KEY = "CRUSADE_POINT_KILL_ARG"
CRYSTAL_SCORE_KEY = "CRUSADE_CRYSTAL_SCORE"
POINT_KILL_SCORE_KEY = "CRUSADE_POINT_KILL_SCORE"
POINT_ABILITY_SCORE_KEY = "CRUSADE_POINT_ABILITY_SCORE"
ANGEL_SCORE_KEY = "CRUSADE_ANGEL_SCORE"
RESULT_AWARD_KEY = "CRUSADE_RESULT_AWARD"
RANK_AWARD_KEY = "CRUSADE_RANK_AWARD"
FIGHT_TREASURE_KEY = "CRUSADE_FIGHT_TREASURE"
FIGHT_TREASURE_DROP_KEY = "CRUSADE_FIGHT_TREASURE_DROP"
CRYSTAL_DONATE_KEY = "CRUSADE_CRYSTAL_DONATE"
ANGEL_DONATE_KEY = "CRUSADE_ANGEL_DONATE"
ANGEL_SUPER_DONATE_KEY = "CRUSADE_ANGEL_SUPER_DONATE"
UNIT_LEVEL_DELTA_KEY = "CRUSADE_UNIT_LEVEL_DELTA"
UNIT_QUALITY_LIMIT_KEY = "CRUSADE_UNIT_QUALITY_LIMIT"

SIGNUP_LEVEL = 65               # O-W14-20 (h06005, Language_cn.lua:2813)
MAX_TEAMS = 3                   # gvg000043 最多可创建3只队伍
POINT_MAX_TEAMS = 30            # O-W14-4
BOT_MEMBERS = 6                 # O-W14-3
ENEMY_GUILD_ID = 1_000_000_100  # O-W14-3 (district 1)
BREAK_GOLD = {TARGET_CRYSTAL: 100000, TARGET_POINT: 50000, TARGET_ANGEL: 80000}  # O-W14-10
HISTORY_KEEP = 5                # O-W14-19
FIGHT_TYPE = 28                 # FightType.CROSS_GVG (type/FightType.lua:43)
TEAM_SIZE = tournament.HERO_SLOTS + 1   # [goddess, hero x 6]
DISTRICT = tournament.DISTRICT  # ClientUint64.H32 of a player or guild id
CRYSTAL_NPC = 11000000          # crusade_npc_level_info.npc of the crystal (settled 4-6)
ANGEL_NPC = 11000100            # the goddesses' rows (11000100-300 are identical, settled 6)
MAX_LEVEL = 100                 # crusade_npc_level_info levels 0-100 (settled 6)
DAY_HOUR = 5                    # the donation day, db.day_key(5)

# mail_info (settled 10)
MAIL_BREAK = {(0, 0): 101000, (1, 1): 101010, (1, 2): 101020, (1, 3): 101030,
              (2, 1): 101040, (2, 2): 101050, (2, 3): 101060}
MAIL_WIN = 101070
MAIL_RANK = 101080
MAIL_LOSS = 101090
CATEGORY_GOLD = item.CATEGORY_GOLD
CATEGORY_ITEM = item.CATEGORY_ITEM
CATEGORY_POINT = item.CATEGORY_CRUSADE_POINT     # 74 战功

# language.db codes (settled 13, verified read-only 07-12-2026). No Wave 14
# Res has a status field: the handlers send them in the header.
STATUS_OK = 0
STATUS_INTERNAL = 327681        # 系统内部错误
STATUS_NO_GOLD = 327937         # 金币不足
STATUS_NO_DIAMOND = 327938      # 钻石不足
STATUS_NO_HERO = 327941         # 英雄不存在
STATUS_NO_ANGEL = 328457        # 女神不存在
STATUS_PLAYER_LEVEL = 327957    # 未满足此玩法的等级
STATUS_NO_GUILD = 333569        # 你还没有加入一个公会
STATUS_GUILD_LEVEL = 338065     # 公会等级不足
STATUS_QUALITY = 338061         # 单位品质不够
STATUS_UNIT_LEVEL = 338062      # 单位等级不够
STATUS_SIGNUP_LEVEL = 338063    # 玩家等级不够
STATUS_NO_TIMES = 338076        # 挑战次数不足
STATUS_NOT_JOINED = 338085      # 您的公会没有参与本轮公会争霸
STATUS_BEATEN = 338086          # 对手已经被击败
STATUS_CRYSTAL_DEAD = 338087    # 守护魔像已被攻破
STATUS_LEVEL_FULL = 338089      # 等级已满，无需捐献
STATUS_POINT_FULL = 338095      # 据点队伍达到上限
STATUS_BAD = 338101             # 不满足公会战参与条件
STATUS_DONATED = 338102         # 您已捐献过，请明天再来
STATUS_ANGEL_BROKEN = 338105    # 守护女神已被击败
STATUS_POINT_BROKEN = 338106    # 据点已被击破
STATUS_NO_RIGHT = 338115        # 您没有权限
# 338079-338084 请求失败，赛季未开始 / 当前阶段为报名阶段 / 匹配阶段 / 准备阶段 /
# 战斗阶段 / 结算阶段: a write the current state does not allow.
STAGE_STATUS = {REST: 338079, REGIST: 338080, MATCH: 338081, READY: 338082,
                FIGHT: 338083, END: 338084}

_WEEK_MIN = 7 * 1440


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _int(cfg: Config, key: str) -> int:
    return int(float(_var(cfg, key)))


def _ints(cfg: Config, key: str, sep: str = ",") -> list[int]:
    return [int(float(x)) for x in _var(cfg, key).split(sep)]


def _scaled(value, factor) -> int:
    """floor(value x factor), exact in the factor's decimal form."""
    return math.floor(Fraction(int(value)) * Fraction(str(factor)))


def _dmy(iso: str) -> str:
    y, m, d = str(iso).split("-")
    return f"{d}-{m}-{y}"


# -- calendar (O-W14-1, settled 1) ----------------------------------------------------


@dataclass(frozen=True)
class Cycle:
    state: int
    start: int              # unix bounds of the current state
    end: int
    round: str              # ISO date of the round's Monday
    states: dict            # {state: (start, end)} of the six states of this round


def schedule(cfg: Config) -> list[int]:
    """The six boundaries in minutes from Monday 00:00: the Regist, Match,
    Ready, Fight and End starts and the End end. Raises ValueError on a
    malformed CRUSADE_SCHEDULE or one that does not tile the round."""
    raw = _var(cfg, SCHEDULE_KEY)
    pairs = raw.split(",")
    if len(pairs) != 6:
        raise ValueError(f"{SCHEDULE_KEY} {raw!r}: {len(pairs)} pairs, want 6")
    out = []
    for pair in pairs:
        parts = pair.split(":")
        if len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
            raise ValueError(f"{SCHEDULE_KEY} {raw!r}: bad pair {pair!r}")
        weekday, hour = int(parts[0]), int(parts[1])
        if not 1 <= weekday <= 7 or not 0 <= hour <= 24:
            raise ValueError(f"{SCHEDULE_KEY} {raw!r}: weekday {weekday} hour {hour}")
        out.append((weekday - 1) * 1440 + hour * 60)
    if any(b <= a for a, b in zip(out, out[1:])) or out[0] <= 0:
        raise ValueError(f"{SCHEDULE_KEY} {raw!r}: the states are not in order")
    if out[-1] != _WEEK_MIN:
        raise ValueError(f"{SCHEDULE_KEY} {raw!r}: End ends at minute {out[-1]} of the"
                         f" week, leaving a gap before the next Monday 00:00")
    return out


def _monday(now: int) -> datetime:
    dt = datetime.fromtimestamp(int(now))
    return datetime.combine(dt.date() - timedelta(days=dt.weekday()), time())


def _at(monday: datetime, minutes: int) -> int:
    return int((monday + timedelta(days=minutes // 1440, hours=minutes % 1440 // 60,
                                   minutes=minutes % 60)).timestamp())


def cycle(cfg: Config, now: float) -> Cycle:
    """The round `now` belongs to and its state (O-W14-1)."""
    now = int(now)
    bounds = schedule(cfg)
    monday = _monday(now)
    edges = [_at(monday, 0)] + [_at(monday, m) for m in bounds]
    states = {st: (edges[k], edges[k + 1]) for k, st in enumerate(STATES)}
    for st, (a, b) in states.items():
        if a <= now < b:
            return Cycle(state=st, start=a, end=b, round=monday.date().isoformat(),
                         states=states)
    raise ValueError(f"{SCHEDULE_KEY} does not cover {datetime.fromtimestamp(now)}")


def round_cycle(cfg: Config, round_name: str) -> Cycle:
    """The Cycle of round `round_name` taken at its Monday 00:00 (state Rest)."""
    monday = datetime.fromisoformat(str(round_name))
    return cycle(cfg, int(monday.timestamp()))


def stage_status(state: int) -> int:
    """The refusal of a write the current state does not allow (settled 13)."""
    return STAGE_STATUS[int(state)]


# -- gate --------------------------------------------------------------------------------


def building_level(cfg: Config) -> int:
    """guild_building_info 23000's unlock_level (fail loud)."""
    for r in cfg.guild_buildings():
        if int(r["entry"]) == BUILDING:
            return int(r["unlock_level"])
    raise KeyError(f"guild_building_info has no row {BUILDING}")


def gate(conn: sqlite3.Connection, cfg: Config, pid: int) -> tuple[int, str]:
    """(status, why): player below function 60030's level 327957, no guild
    333569, guild below building 23000's level 338065; else (0, '')."""
    p = conn.execute("SELECT level, guild_id FROM players WHERE id = ?", (int(pid),)).fetchone()
    if p is None:
        raise KeyError(f"player {pid} not found")
    need = int(cfg.function_unlock(FUNCTION))
    if int(p["level"]) < need:
        return STATUS_PLAYER_LEVEL, f"player {pid} is level {p['level']}, needs {need}"
    gid = int(p["guild_id"] or 0)
    g = conn.execute("SELECT level FROM guilds WHERE id = ?", (gid,)).fetchone() if gid else None
    if g is None:
        return STATUS_NO_GUILD, f"player {pid} is in no guild"
    need = building_level(cfg)
    if int(g["level"]) < need:
        return STATUS_GUILD_LEVEL, f"guild {gid} is level {g['level']}, needs {need}"
    return STATUS_OK, ""


def own_guild(conn: sqlite3.Connection, pid: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT g.* FROM guilds g JOIN players p ON p.guild_id = g.id WHERE p.id = ?",
        (int(pid),)).fetchone()


# -- the level table (settled 6, O-W14-5) ------------------------------------------------


def npc_row(cfg: Config, npc: int, level: int) -> dict:
    """The crusade_npc_level_info row of (npc, level) (fail loud)."""
    row = cfg.conn("crusade_npc_level_info").execute(
        "SELECT * FROM crusade_npc_level_info WHERE npc = ? AND level = ?",
        (int(npc), int(level))).fetchone()
    if row is None:
        raise KeyError(f"crusade_npc_level_info has no row of npc {npc} level {level}")
    return dict(row)


def crystal_level(cfg: Config, power_per_member: int) -> int:
    """O-W14-5: the highest level of npc 11000000 whose power <= the camp's
    power per member; 0 when no row's power is (pre-flight 07-12-2026)."""
    rows = cfg.conn("crusade_npc_level_info").execute(
        "SELECT level, power FROM crusade_npc_level_info WHERE npc = ?", (CRYSTAL_NPC,)
    ).fetchall()
    if not rows:
        raise KeyError(f"crusade_npc_level_info has no rows of npc {CRYSTAL_NPC}")
    fit = [int(r["level"]) for r in rows if int(r["power"]) <= int(power_per_member)]
    return max(fit) if fit else 0


# -- teams (O-W14-16, O-W14-20) ---------------------------------------------------------


def teams(conn: sqlite3.Connection, pid: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM crusade_teams WHERE player_id = ? ORDER BY team_id",
                        (int(pid),)).fetchall()


def units_of(team_row) -> list[int]:
    return [int(x) for x in json.loads(team_row["units"])]


def live(team_row) -> bool:
    """A team with units (a dissolved row keeps its slot with all zeros)."""
    return any(units_of(team_row))


def check_team(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
               ints, other_teams) -> tuple[int, str]:
    """(status, why) of one team's 7 ints [goddess, hero x 6] against the
    player's `other_teams` (lists of ints) (O-W14-20): not 7 ints, no goddess,
    fewer than 5 heroes, a unit twice in the team or in another team 338101;
    an unowned hero 327941 or goddess 328457; a hero below
    CRUSADE_UNIT_QUALITY_LIMIT 338061; a unit more than CRUSADE_UNIT_LEVEL_DELTA
    levels below the player 338062."""
    units = [int(x) for x in ints]
    if len(units) != TEAM_SIZE:
        return STATUS_BAD, f"{len(units)} units, want {TEAM_SIZE}"
    goddess, heroes = units[0], [e for e in units[1:] if e]
    if not goddess:
        return STATUS_BAD, "no goddess"
    if len(heroes) < 5:
        return STATUS_BAD, f"{len(heroes)} heroes, want 5"
    if len(heroes) != len(set(heroes)):
        return STATUS_BAD, f"a hero twice in {units}"
    taken = {int(x) for other in other_teams for x in other if int(x)}
    shared = taken & set([goddess] + heroes)
    if shared:
        return STATUS_BAD, f"units {sorted(shared)} are in another team"
    owned = {int(r["entry"]): r for r in db.heroes_of(conn, pid)}
    angels = {int(r["angel_entry"]): r for r in db.angels_of(conn, pid)}
    missing = [e for e in heroes if e not in owned]
    if missing:
        return STATUS_NO_HERO, f"heroes {missing} not owned"
    if goddess not in angels:
        return STATUS_NO_ANGEL, f"goddess {goddess} not owned"
    quality = _int(cfg, UNIT_QUALITY_LIMIT_KEY)
    low = [e for e in heroes if int(owned[e]["quality"]) < quality]
    if low:
        return STATUS_QUALITY, f"heroes {low} below quality {quality}"
    p = conn.execute("SELECT level FROM players WHERE id = ?", (int(pid),)).fetchone()
    floor_level = int(p["level"]) - _int(cfg, UNIT_LEVEL_DELTA_KEY)
    under = [e for e in heroes if int(owned[e]["level"]) < floor_level]
    if int(angels[goddess]["level"]) < floor_level:
        under.append(goddess)
    if under:
        return STATUS_UNIT_LEVEL, f"units {under} below level {floor_level}"
    return STATUS_OK, ""


def lineup(units) -> dict:
    units = [int(x) for x in units]
    return {"heros": units[1:], "angel": units[0] if units else 0}


def team_power(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
               ints) -> int:
    """bots.power of the fielded team from owned rows (as sparda.own_power)."""
    return int(bots.power(tournament.own_units(registry, cfg, conn, pid, lineup(ints))))


def new_team_id(conn: sqlite3.Connection, pid: int) -> int | None:
    """The smallest free team id 1-3 (no row, or a dissolved all-zero row);
    None when all three hold a team. Never 0 (0 = new team on the wire)."""
    rows = {int(r["team_id"]): r for r in teams(conn, pid)}
    for k in range(1, MAX_TEAMS + 1):
        if k not in rows or not live(rows[k]):
            return k
    return None


def _fresh_times(cfg: Config) -> tuple[int, int, str]:
    angel = _int(cfg, ANGEL_FIGHT_TIMES_KEY)
    return (_int(cfg, CRYSTAL_FIGHT_TIMES_KEY), _int(cfg, POINT_FIGHT_TIMES_KEY),
            json.dumps([angel] * len(ROADS)))


def new_team(conn: sqlite3.Connection, cfg: Config, pid: int, team_id: int, units) -> None:
    """Insert team `team_id` (or rewrite a dissolved row) with the variables'
    fight times, no buys, road 0, alive (pre-flight 07-12-2026). The only way
    a team is created or filled into an empty slot. Never commits."""
    if not 1 <= int(team_id) <= MAX_TEAMS:
        raise ValueError(f"team id {team_id} outside 1-{MAX_TEAMS}")
    crystal, point, angel = _fresh_times(cfg)
    conn.execute(
        "INSERT INTO crusade_teams (player_id, team_id, units, road, dead, crystal_times,"
        " point_times, angel_times, buys) VALUES (?, ?, ?, 0, 0, ?, ?, ?, '[0,0,0,0,0]')"
        " ON CONFLICT(player_id, team_id) DO UPDATE SET units = excluded.units, road = 0,"
        " dead = 0, crystal_times = excluded.crystal_times,"
        " point_times = excluded.point_times, angel_times = excluded.angel_times,"
        " buys = excluded.buys",
        (int(pid), int(team_id), json.dumps([int(x) for x in units]), crystal, point, angel))


def dispatched(conn: sqlite3.Connection, pid: int) -> list[sqlite3.Row]:
    """The player's live teams with road > 0."""
    return [t for t in teams(conn, pid) if int(t["road"]) > 0 and live(t)]


# -- rows ----------------------------------------------------------------------------------


def row_of(conn: sqlite3.Connection, pid: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (int(pid),)).fetchone()


def enemy_of(row) -> dict:
    return json.loads(row["enemy"] or "{}")


def battle_of(row) -> dict:
    return json.loads(row["battle"] or "{}")


# -- scores (O-W14-8) --------------------------------------------------------------------


def angel_scores(cfg: Config) -> list[int]:
    out = _ints(cfg, ANGEL_SCORE_KEY, "|")
    if len(out) != len(ROADS):
        raise ValueError(f"variables.{ANGEL_SCORE_KEY} has {len(out)} values, want 3")
    return out


def point_score_max(cfg: Config) -> int:
    return _int(cfg, POINT_KILL_SCORE_KEY) + _int(cfg, POINT_ABILITY_SCORE_KEY)


def score_max(cfg: Config, target: int, road: int = 0, order: int = 0) -> int:
    """The *_score_max of 152_2014: 1000 for the crystal, 5500 a road, the
    goddess's ANGEL_SCORE[order - 1] (road - 1 while not yet activated)."""
    if int(target) == TARGET_CRYSTAL:
        return _int(cfg, CRYSTAL_SCORE_KEY)
    if int(target) == TARGET_POINT:
        return point_score_max(cfg)
    k = int(order) if int(order) else int(road)
    return angel_scores(cfg)[k - 1]


def guild_point(battle: dict) -> int:
    """公会积分 = the crystal's, the three points' and the three goddesses' scores."""
    if not battle:
        return 0
    return (int(battle["crystal"]["score"])
            + sum(int(battle["points"][str(r)]["score"]) for r in ROADS)
            + sum(int(battle["angels"][str(r)]["score"]) for r in ROADS))


def scores(cfg: Config, battle: dict) -> dict:
    """{"crystal": [score, max], "roads": 3 x [score, max], "angels": 3 x
    [score, max]} of a battle state ({} = nothing scored)."""
    def angel(r):
        a = battle["angels"][str(r)] if battle else {"score": 0, "order": 0}
        return [int(a["score"]), score_max(cfg, TARGET_ANGEL, r, int(a["order"]))]
    return {
        "crystal": [int(battle["crystal"]["score"]) if battle else 0,
                    score_max(cfg, TARGET_CRYSTAL)],
        "roads": [[int(battle["points"][str(r)]["score"]) if battle else 0,
                   score_max(cfg, TARGET_POINT, r)] for r in ROADS],
        "angels": [angel(r) for r in ROADS],
    }


# -- the round roll (O-W14-16) ---------------------------------------------------------------


def roll_round(conn: sqlite3.Connection, cfg: Config, pid: int, row: sqlite3.Row,
               c: Cycle) -> None:
    """Start round `c`: snapshot the finished round into `last` when it was
    joined ({} otherwise, pre-flight 07-12-2026), clear the round's state and
    reset every team to road 0, alive, the variables' fight times, no buys.
    Never commits."""
    pid = int(pid)
    last = {}
    if int(row["joined"]):
        battle = battle_of(row)
        last = {"round": str(row["round"]), "joined": 1, "number": int(row["number"]),
                "enemy": str(enemy_of(row).get("name", "")),
                "guild_point": guild_point(battle), "exploit": int(row["exploit"]),
                "kills": int(row["kills"]), "last_fight": int(row["last_fight"]),
                "scores": scores(cfg, battle)}
    conn.execute(
        "UPDATE crusade SET round = ?, matched = 0, joined = 0, enemy = '{}', battle = '{}',"
        " exploit = 0, kills = 0, last_fight = 0, settled = 0, last = ? WHERE player_id = ?",
        (c.round, json.dumps(last), pid))
    crystal, point, angel = _fresh_times(cfg)
    conn.execute(
        "UPDATE crusade_teams SET road = 0, dead = 0, crystal_times = ?, point_times = ?,"
        " angel_times = ?, buys = '[0,0,0,0,0]' WHERE player_id = ?",
        (crystal, point, angel, pid))
    log.info("crusade round %s for player %d rolled (last joined %d)", _dmy(c.round), pid,
             int(row["joined"]))


# -- the match roll (O-W14-2, O-W14-3, O-W14-5) ---------------------------------------------


def _unit_rows(units) -> list[dict]:
    """Snapshot rows of fight units, the goddess first, then the heroes by
    position: the equivalent of the private sparda._unit_rows (not refactored,
    plan B2 Wave 14 Architecture)."""
    ordered = sorted(units, key=lambda u: (int(u.type) != bots.UNIT_TYPE_ANGEL, int(u.position)))
    return [{"entry": int(u.refer), "star": int(u.star), "level": int(u.level),
             "quality": int(u.quality), "type": int(u.type), "power": int(u.ability),
             "position": int(u.position), "model": int(u.model),
             "fight": base64.b64encode(u.SerializeToString()).decode()}
            for u in ordered]


def _member(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, rank: int,
            cache: dict) -> dict:
    team_bots = tournament.bot_teams(registry, cfg, conn, pid, int(rank), cache)
    lead = team_bots[0]
    return {"rank": int(rank), "name": lead.nickname, "level": int(lead.level),
            "avatar": int(lead.avatar), "avatar_type": int(lead.avatar_type),
            "teams": [{"team_id": k + 1, "road": ROADS[k], "power": int(bots.power(b.units)),
                       "units": _unit_rows(b.units)} for k, b in enumerate(team_bots)]}


def enemy_ranks(conn: sqlite3.Connection, pid: int) -> list[int]:
    """The six bot member ranks around the player's arena rank (O-W14-3)."""
    arena = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (int(pid),)).fetchone()
    rank = int(arena["rank"]) if arena is not None else bots.LADDER + 1
    r0 = max(0, min(rank - BOT_MEMBERS // 2, bots.LADDER - BOT_MEMBERS))
    return [r0 + m for m in range(1, BOT_MEMBERS + 1)]


def roll_match(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
               row: sqlite3.Row, c: Cycle, cache: dict) -> None:
    """Once per round, at the first load in Match or later: matched = 1
    whether or not the player joined (pre-flight 07-12-2026); joined = a
    dispatched team. When joined: number + 1, the seed, the bot guild
    snapshot, its crystal level and the battle state. Never commits."""
    pid = int(pid)
    if int(row["matched"]) or c.state < MATCH:
        return
    joined = bool(dispatched(conn, pid))
    if not joined:
        conn.execute("UPDATE crusade SET matched = 1, joined = 0 WHERE player_id = ?", (pid,))
        log.info("crusade %s for player %d matched: not joined", _dmy(c.round), pid)
        return
    t0 = _time.perf_counter()
    seed = int(conn.execute("SELECT arena_seed FROM players WHERE id = ?",
                            (pid,)).fetchone()["arena_seed"])
    ranks = enemy_ranks(conn, pid)
    members = [_member(registry, cfg, conn, pid, r, cache) for r in ranks]
    g = own_guild(conn, pid)
    total = sum(int(t["power"]) for m in members for t in m["teams"])
    level = crystal_level(cfg, total // BOT_MEMBERS)
    enemy = {"id": ENEMY_GUILD_ID, "name": members[0]["name"],
             "level": int(g["level"]) if g is not None else 0,
             "crystal_level": level, "members": members}
    own_level = crystal_level(cfg, sum(team_power(registry, cfg, conn, pid, units_of(t))
                                       for t in dispatched(conn, pid)))
    battle = new_battle(cfg, level, own_level)
    conn.execute(
        "UPDATE crusade SET matched = 1, joined = 1, number = number + 1, seed = ?, enemy = ?,"
        " battle = ? WHERE player_id = ?", (seed, json.dumps(enemy), json.dumps(battle), pid))
    log.info("crusade %s for player %d matched: bot ranks %d-%d, crystal level %d, %.0f ms",
             _dmy(c.round), pid, ranks[0], ranks[-1], level, (_time.perf_counter() - t0) * 1000)


def new_battle(cfg: Config, level: int, own_level: int = 0) -> dict:
    """The battle state at the match roll: the crystal at full HP, nothing
    beaten, the goddesses not activated (`hp` None = full at its order).
    `level` is the bot camp's building level (O-W14-5), `own_level` the own
    crystal's at the roll."""
    return {"level": int(level), "own_level": int(own_level),
            "crystal": {"hp": building_hp(cfg, TARGET_CRYSTAL, level, 0), "score": 0},
            "points": {str(r): {"beaten": [], "score": 0} for r in ROADS},
            "angels": {str(r): {"hp": None, "order": 0, "score": 0} for r in ROADS},
            "fights": 0}


def _buff(cfg: Config, order: int) -> Fraction:
    """The HP / power multiple of the goddess activated `order`-th (settled 6):
    x1 for the first (and before activation), CRUSADE_SECOND_ANGEL_BUFF and
    CRUSADE_THIRD_ANGEL_BUFF after."""
    if int(order) == 2:
        return Fraction(_var(cfg, SECOND_ANGEL_BUFF_KEY))
    if int(order) == 3:
        return Fraction(_var(cfg, THIRD_ANGEL_BUFF_KEY))
    return Fraction(1)


def building_hp(cfg: Config, target: int, level: int, order: int = 0) -> int:
    """max_hp of the crystal or a goddess at `level` (O-W14-7): the level row's
    arg2, a goddess's x the buff of its activation order."""
    if int(target) == TARGET_CRYSTAL:
        return int(npc_row(cfg, CRYSTAL_NPC, level)["arg2"])
    return math.floor(int(npc_row(cfg, ANGEL_NPC, level)["arg2"]) * _buff(cfg, order))


def npc_power(cfg: Config, level: int, order: int = 0) -> int:
    """The crystal row's power at `level`, x the goddess buff of `order` (O-W14-7)."""
    return math.floor(int(npc_row(cfg, CRYSTAL_NPC, level)["power"]) * _buff(cfg, order))


# -- settlement (O-W14-11, O-W14-12, O-W14-19) --------------------------------------------------


def rank_band(cfg: Config, rank: int) -> int:
    """战功 of CRUSADE_RANK_AWARD "amount|up to rank" for `rank`; 0 past the last."""
    for tier in _var(cfg, RANK_AWARD_KEY).split(","):
        amount, upto = tier.split("|")
        if int(rank) <= int(upto):
            return int(amount)
    return 0


def settle(conn: sqlite3.Connection, cfg: Config, pid: int, row: sqlite3.Row, now: float,
           commit: bool = True) -> int:
    """When the stored round was joined, is not settled and its End has
    ended: mail 101070 (guild_point > 0) or 101090 (a tie is a loss), then
    101080 "<rank>" when ranked (战功 > 0, O-W14-12: the list is the player
    alone), push the round into `history` (HISTORY_KEEP) and set settled.
    Returns the mails sent."""
    pid, now = int(pid), int(now)
    if row is None or not int(row["joined"]) or int(row["settled"]) or not str(row["round"]):
        return 0
    if now < round_cycle(cfg, str(row["round"])).states[END][1]:
        return 0
    sent = 0
    try:
        battle = battle_of(row)
        point = guild_point(battle)
        win = point > 0
        award = _ints(cfg, RESULT_AWARD_KEY)
        if len(award) != 4:
            raise ValueError(f"variables.{RESULT_AWARD_KEY} has {len(award)} values, want 4")
        exploit_award, gold = (award[0], award[1]) if win else (award[2], award[3])
        mail.deliver(conn, cfg, pid, MAIL_WIN if win else MAIL_LOSS,
                     [(CATEGORY_POINT, 0, exploit_award), (CATEGORY_GOLD, 0, gold)], now,
                     commit=False)
        sent += 1
        if int(row["exploit"]) > 0:
            rank = 1
            band = rank_band(cfg, rank)
            if band:
                mail.deliver(conn, cfg, pid, MAIL_RANK, [(CATEGORY_POINT, 0, band)], now,
                             body=str(rank), commit=False)
                sent += 1
        history = json.loads(row["history"] or "[]")
        history.append({"number": int(row["number"]), "name": str(enemy_of(row).get("name", "")),
                        "win": bool(win), "time": int(row["last_fight"])})
        conn.execute("UPDATE crusade SET history = ?, settled = 1 WHERE player_id = ?",
                     (json.dumps(history[-HISTORY_KEEP:]), pid))
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    log.info("crusade %s for player %d settled: guild point %d, %s, %d mails",
             _dmy(str(row["round"])), pid, point, "win" if win else "loss", sent)
    return sent


# -- load ---------------------------------------------------------------------------------------


def load(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, now: float,
         commit: bool = True) -> tuple[sqlite3.Row, Cycle, dict]:
    """The player's row for `now`: made, the stored round settled before a
    new one rolls, the round rolled, then the match. A stored round newer
    than `now`'s (the clock moved back) is left alone. Returns (row, cycle,
    {"mails": n}). commit=True commits once and rolls back on any failure;
    commit=False leaves both to the caller."""
    pid, now = int(pid), int(now)
    c = cycle(cfg, now)
    mails = 0
    try:
        conn.execute("INSERT OR IGNORE INTO crusade (player_id) VALUES (?)", (pid,))
        row = row_of(conn, pid)
        if str(row["round"]) > c.round:
            if commit:
                conn.commit()
            return row, c, {"mails": 0}
        mails = settle(conn, cfg, pid, row, now, commit=False)
        row = row_of(conn, pid)
        if str(row["round"]) != c.round:
            roll_round(conn, cfg, pid, row, c)
            row = row_of(conn, pid)
        roll_match(registry, conn, cfg, pid, row, c, {})
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return row_of(conn, pid), c, {"mails": mails}
