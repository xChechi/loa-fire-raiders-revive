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

Battle (A3b, O-W14-6..10). `battle` holds the bot camp's building level,
the own crystal's level at the roll, the crystal's hp and score, per road
the beaten [rank, team_id] and the score, per goddess its hp (None = full at
its order), activation order and score, and `fights`, the caller's fight
counter for the stored-seed rng: fight_rng(row, battle) adds 1 and returns
random.Random(f"{seed}:{round}:{n}"). A point fight is decided by power, a tie to the
attacker (Wave 5 amendment); the crystal and the goddesses take
gve.estimate_damage of their HP.

Bots attack (plan B2 Wave 17 B6a, O-W17-8 "it should just work normally",
O-W17-14). `battle["own"]`, written at the match roll, is the own camp under
the bot guild's attacks: crystal and goddess HP and score, per road the
player's teams killed in defence (a record apart from crusade_teams.dead, so
a bot kill never costs a refill), each member's 战功 and kills, the defence powers and goddess
level (recorded at the match roll, refreshed by record_defence until the
Fight start, then fixed) and the count of applied events. Each member attacks
BOT_ATTACKS_PER_MEMBER times, attack k with team k on road k + 1, at a time
drawn uniformly inside the Fight window from
random.Random(f"{seed}:{number}:{rank}:{k}") (the stored seed). load applies
every due event lazily (before settle, and again after a roll), as the
island war settles. A battle matched before Wave 17 has no `own` and is left
alone. The round is won on guild point > the bots' (a tie loses, O-W14-11).

Report and write helpers. gve._attacker/_defender are closures inside
gve.handlers (server/modules/gve.py:617-654) and cannot be imported, so
attacker_team and npc_report_team copy them (pre-flight 07-12-2026);
crusadefight and crusadetrain write the crusade tables only through
new_team, spend_time, team_state, save_battle and row_state.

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
import random
import sqlite3
import time as _time
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from fractions import Fraction
from types import SimpleNamespace

from server import db
from server.config import Config
from server.modules import bots, gve, hero, item, mail, shop, tournament
from server.net.registry import Registry
from server.net.server import fill_required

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
BOT_ATTACKS_PER_MEMBER = 3  # O-W17-14
# A bot team on road r has team id BOT_TEAM_BASE + r (4-6): the client takes a
# defender whose teamId equals one of the player's (1-MAX_TEAMS) for its own
# and raises (GVGDataHelp.lua:1001-1016, 1436; run 29 finding 1).
BOT_TEAM_BASE = MAX_TEAMS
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
        own = own_of(battle)
        last = {"round": str(row["round"]), "joined": 1, "number": int(row["number"]),
                "enemy": str(enemy_of(row).get("name", "")),
                "guild_point": guild_point(battle), "exploit": int(row["exploit"]),
                "kills": int(row["kills"]), "last_fight": int(row["last_fight"]),
                "scores": scores(cfg, battle),
                "bot_point": guild_point(own), "bot_scores": scores(cfg, own),
                "bot_last_fight": int(own.get("last", 0)) if own else 0,
                "bots": bot_ranking_rows(enemy_of(row), own)}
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
            "teams": [{"team_id": BOT_TEAM_BASE + ROADS[k], "road": ROADS[k], "power": int(bots.power(b.units)),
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
    battle["own"] = new_own(cfg, own_level)
    battle["own"].update(defence=defence_of(registry, cfg, conn, pid),
                         angel_level=int(row["angel_level"]))    # B6a review 4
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
    ended: mail 101070 (guild_point > the bots' guild point) or 101090 (a tie
    is a loss, O-W14-11), then 101080 "<rank>" when ranked (战功 > 0) at the
    player's place in the merged 战功 list (the player and the bot members,
    ranking()), push the round into `history` (HISTORY_KEEP) and set settled.
    The caller applies the round's bot events first. Returns the mails sent."""
    pid, now = int(pid), int(now)
    if row is None or not int(row["joined"]) or int(row["settled"]) or not str(row["round"]):
        return 0
    if now < round_cycle(cfg, str(row["round"])).states[END][1]:
        return 0
    sent = 0
    try:
        battle = battle_of(row)
        point = guild_point(battle)
        win = point > guild_point(own_of(battle))
        award = _ints(cfg, RESULT_AWARD_KEY)
        if len(award) != 4:
            raise ValueError(f"variables.{RESULT_AWARD_KEY} has {len(award)} values, want 4")
        exploit_award, gold = (award[0], award[1]) if win else (award[2], award[3])
        mail.deliver(conn, cfg, pid, MAIL_WIN if win else MAIL_LOSS,
                     [(CATEGORY_POINT, 0, exploit_award), (CATEGORY_GOLD, 0, gold)], now,
                     commit=False)
        sent += 1
        if int(row["exploit"]) > 0:
            rank = player_rank(ranking(int(row["exploit"]), int(row["kills"]),
                                       bot_ranking_rows(enemy_of(row), own_of(battle))))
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


# -- bot attacks (plan B2 Wave 17 B6a, O-W17-8, O-W17-14) ----------------------------------------


def new_own(cfg: Config, own_level: int) -> dict:
    """The own camp under the bots' attacks at the match roll: the crystal at
    full HP of `own_level`, no road scored, the goddesses not activated, no
    member 战功, the defence powers not yet frozen (None), nothing applied."""
    return {"crystal": {"hp": building_hp(cfg, TARGET_CRYSTAL, own_level, 0), "score": 0},
            "points": {str(r): {"dead": [], "score": 0, "broken": False} for r in ROADS},
            "angels": {str(r): {"hp": None, "order": 0, "score": 0} for r in ROADS},
            "members": {}, "defence": None, "applied": 0, "last": 0}


def own_of(battle: dict) -> dict:
    """battle["own"], {} for an unmatched battle or one matched before Wave 17."""
    return (battle.get("own") or {}) if battle else {}


def bot_schedule(cfg: Config, row) -> list[tuple[int, int, int]]:
    """(time, rank, k) of every bot attack of the stored round, in apply
    order: member `rank` attacks with its team k (0-2) at a time drawn
    uniformly inside the round's Fight window from
    random.Random(f"{seed}:{number}:{rank}:{k}") (O-W17-14)."""
    start, end = round_cycle(cfg, str(row["round"])).states[FIGHT]
    out = []
    for m in enemy_of(row).get("members", []):
        rank = int(m["rank"])
        for k in range(BOT_ATTACKS_PER_MEMBER):
            rng = random.Random(f"{int(row['seed'])}:{int(row['number'])}:{rank}:{k}")
            out.append((start + int(rng.random() * (end - start)), rank, k))
    out.sort()
    return out


def _bot_point(cfg: Config, own: dict, road: int, power: int) -> dict:
    """One bot attack on the own point `road`: the first of the player's
    dispatched teams there still alive in defence, decided by power against
    its frozen power (wins, a tie to the attacker); score and 战功 as
    point_kill. A road without a living defender is taken without a fight."""
    p = own["points"][str(road)]
    teams_on = [(int(t), int(pw)) for t, pw in own["defence"].get(str(road), [])]
    alive = [(t, pw) for t, pw in teams_on if t not in p["dead"]]
    out = {"target": TARGET_POINT, "road": road, "win": True, "score": 0, "exploit": 0,
           "kill": None, "broken": False}
    if not alive:
        out["score"] = point_score_max(cfg) - int(p["score"])
    else:
        tid, dpower = alive[0]
        if not wins(power, dpower):
            out["win"] = False
            return out
        total = sum(pw for _t, pw in teams_on)
        score = _int(cfg, POINT_KILL_SCORE_KEY) // len(teams_on)
        if total > 0:
            score += _int(cfg, POINT_ABILITY_SCORE_KEY) * dpower // total
        p["dead"].append(tid)
        if len(p["dead"]) >= len(teams_on):
            score = point_score_max(cfg) - int(p["score"])
        out.update(score=score, exploit=kill_exploit(cfg, dpower), kill=tid)
    if not alive or len(p["dead"]) >= len(teams_on):
        out["broken"] = p["broken"] = True
        activate_angel(own, road)
    p["score"] = int(p["score"]) + out["score"]
    return out


def _bot_attack(cfg: Config, battle: dict, own: dict, row, rank: int, k: int, road: int,
                power: int) -> dict:
    """Bot member `rank`'s attack k with `power`, the player's preconditions
    (crusadefight._check_fight): the crystal while it stands; then its road's
    point, else that road's activated goddess, then the other roads in order.
    Buildings take building_hit at the own crystal level and the goddess
    level frozen with the defence (O-W14-5; B6a review 3). Mutates `own`."""
    rng = random.Random(f"{int(row['seed'])}:{int(row['number'])}:{rank}:{k}:hit")

    def hit(target: int, r: int, level: int) -> dict:
        view = {"level": level, "crystal": own["crystal"], "angels": own["angels"]}
        out = building_hit(cfg, view, target, r, power, rng)
        return {"target": target, "road": r, "win": True, "score": out["score"],
                "exploit": out["exploit"], "kill": None, "broken": out["broken"]}

    if int(own["crystal"]["hp"]) > 0:
        return hit(TARGET_CRYSTAL, 0, int(battle["own_level"]))
    angel_level = int(own.get("angel_level", row["angel_level"]))
    for r in [road] + [x for x in ROADS if x != road]:
        if not own["points"][str(r)]["broken"]:
            return _bot_point(cfg, own, r, power)
        view = {"level": angel_level, "angels": own["angels"]}
        if angel_hp(cfg, view, r)[0] > 0:
            return hit(TARGET_ANGEL, r, angel_level)
    return {"target": None, "road": 0, "win": False, "score": 0, "exploit": 0, "kill": None,
            "broken": False}


def advance_bots(cfg: Config, row, now: float) -> dict:
    """Apply the stored round's bot events due by `now` (time <= now) that
    are not applied yet, in bot_schedule order; pure: reads the row (its
    battle's `own` must hold the frozen `defence`), returns {"battle": the
    new battle, "events": [outcome per applied event]}. Idempotent through
    own["applied"]. Nothing for an unjoined, settled or pre-Wave-17 round."""
    battle = battle_of(row)
    own = own_of(battle)
    if not own or not int(row["joined"]) or int(row["settled"]):
        return {"battle": battle, "events": []}
    due = [e for e in bot_schedule(cfg, row)[int(own["applied"]):] if e[0] <= int(now)]
    if due and own.get("defence") is None:
        raise ValueError("crusade bot events due before the defence powers were frozen")
    enemy = enemy_of(row)
    events = []
    for when, rank, k in due:
        team = member_of(enemy, rank)["teams"][k]
        power = member_power(enemy, rank, int(team["team_id"]))
        out = _bot_attack(cfg, battle, own, row, rank, k, int(team["road"]), power)
        stats = own["members"].setdefault(str(rank), {"exploit": 0, "kills": 0})
        stats["exploit"] = int(stats["exploit"]) + int(out["exploit"])
        stats["kills"] = int(stats["kills"]) + (1 if out["kill"] is not None else 0)
        own["applied"] = int(own["applied"]) + 1
        own["last"] = int(when)
        events.append({"time": int(when), "rank": rank, "k": k, **out})
    return {"battle": battle, "events": events}


def defence_of(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int) -> dict:
    """{road: [[team_id, team_power]]} of the player's dispatched teams, by
    team id: the defenders' power, frozen once in the Fight phase (teams can
    neither be edited nor dispatched then)."""
    out = {str(r): [] for r in ROADS}
    for t in dispatched(conn, pid):
        out[str(int(t["road"]))].append(
            [int(t["team_id"]), team_power(registry, cfg, conn, pid, units_of(t))])
    return out


def record_defence(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
                   now: float) -> bool:
    """Before the stored round's Fight start, rewrite own["defence"] and
    own["angel_level"] from the player's dispatched teams and trained goddess
    (B6a review 4): the match roll records them, and every crusadeteam and
    crusadetrain request refreshes them until the Fight starts, after which
    they are fixed. Returns whether it wrote. Never commits."""
    row = row_of(conn, pid)
    if row is None or not int(row["joined"]) or int(row["settled"]):
        return False
    battle = battle_of(row)
    own = own_of(battle)
    if not own or int(now) >= round_cycle(cfg, str(row["round"])).states[FIGHT][0]:
        return False
    own["defence"] = defence_of(registry, cfg, conn, pid)
    own["angel_level"] = int(row["angel_level"])
    save_battle(conn, pid, battle)
    return True


def apply_bots(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, row,
               now: float) -> list[dict]:
    """Apply the stored round's due bot events (advance_bots) and store the
    battle. The defence and the goddess level are those recorded by the match
    roll and record_defence; only an own camp with none recorded freezes them
    here, at the first call in or after the Fight phase (a fallback). Returns
    the applied outcomes. Never commits."""
    if row is None or not int(row["joined"]) or int(row["settled"]):
        return []
    battle = battle_of(row)
    own = own_of(battle)
    if not own:
        return []
    frozen = False
    if own.get("defence") is None:
        if int(now) < round_cycle(cfg, str(row["round"])).states[FIGHT][0]:
            return []
        own["defence"] = defence_of(registry, cfg, conn, pid)
        frozen = True
    if "angel_level" not in own:
        if int(now) < round_cycle(cfg, str(row["round"])).states[FIGHT][0]:
            return []
        own["angel_level"] = int(row["angel_level"])
        frozen = True
    view = dict(row)
    view["battle"] = json.dumps(battle)
    out = advance_bots(cfg, view, now)
    if frozen or out["events"]:
        save_battle(conn, pid, out["battle"])
    for e in out["events"]:
        log.info("crusade %s player %d: bot %d attack %d on target %s road %d: %s, score %d,"
                 " 战功 %d%s%s", _dmy(str(row["round"])), int(pid), e["rank"], e["k"],
                 e["target"], e["road"], "win" if e["win"] else "loss", e["score"],
                 e["exploit"], f", kills team {e['kill']}" if e["kill"] is not None else "",
                 ", broken" if e["broken"] else "")
    return out["events"]


def queue_bot_pushes(registry: Registry, conn: sqlite3.Connection, pid: int, session,
                     row, events: list[dict], held_road: int | None = None) -> None:
    """The pushes of bot events applied during a request (run 32a row (i),
    outcome rule 8), queued so they leave after the reply: 152_2040 per own
    defence team killed, 152_2036 per own building broken, one 152_2042 with
    the bot guild's point. The client applies 152_2040 as a delta
    (rest_teams - 1, team_be_kill_num + 1; GVGDataHelp.lua:227-241), so a
    kill the reply draws is held back: 152_2003 (the whole camp) never calls
    this, and `held_road` skips the 152_2040 of that road's kills (152_2005 on
    the own point: its reply carries that point's rest_teams; the
    camp-level kill count then misses them until the next 152_2003, accepted).
    152_2036 and 152_2042 are idempotent and always queued."""
    if not events:
        return
    g = own_guild(conn, pid)
    if g is None:
        return
    M = registry.message_class
    for e in events:
        if e["kill"] is not None and int(e["road"]) != held_road:
            push = M("CrusadeBreakPointTeamNotify")(team_id=int(e["kill"]), road=int(e["road"]))
            push.guild_id.CopyFrom(uint64(registry, int(g["id"])))
            push.guid.CopyFrom(uint64(registry, int(pid)))
            fill_required(push)
            session.queue(152, 2040, push)
        if e["broken"]:
            push = M("CrusadeBreakNotify")(target=int(e["target"]), road=int(e["road"]))
            push.guild_id.CopyFrom(uint64(registry, int(g["id"])))
            fill_required(push)
            session.queue(152, 2036, push)
    if any(int(e["score"]) > 0 for e in events):
        push = M("CrusadeGuildPointChangedNotify")(
            point=guild_point(own_of(battle_of(row))))
        push.guild.CopyFrom(uint64(registry, ENEMY_GUILD_ID))
        fill_required(push)
        session.queue(152, 2042, push)


def bot_ranking_rows(enemy: dict, own: dict) -> list[dict]:
    """[{"rank", "name", "exploit", "kills"}] of the bot members with 战功 > 0."""
    stats = own.get("members", {}) if own else {}
    out = []
    for m in enemy.get("members", []):
        s = stats.get(str(int(m["rank"])), {})
        if int(s.get("exploit", 0)) > 0:
            out.append({"rank": int(m["rank"]), "name": str(m["name"]),
                        "exploit": int(s["exploit"]), "kills": int(s.get("kills", 0))})
    return out


def ranking(exploit: int, kills: int, bot_rows: list[dict]) -> list[dict]:
    """The merged 战功 list (O-W17-8): the player (when 战功 > 0, "player"
    True) and the bot members with 战功 > 0, by 战功 then kills, both
    descending; on a full tie the player first, then the bots by rank."""
    rows = [dict(b, player=False) for b in bot_rows if int(b["exploit"]) > 0]
    if int(exploit) > 0:
        rows.append({"rank": 0, "name": "", "exploit": int(exploit), "kills": int(kills),
                     "player": True})
    rows.sort(key=lambda e: (-e["exploit"], -e["kills"], not e["player"], e["rank"]))
    return rows


def player_rank(rows: list[dict]) -> int:
    """The player's 1-based place in a ranking() list, 0 when not in it."""
    for n, e in enumerate(rows, 1):
        if e["player"]:
            return n
    return 0


# -- load ---------------------------------------------------------------------------------------


def load(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, now: float,
         commit: bool = True) -> tuple[sqlite3.Row, Cycle, dict]:
    """The player's row for `now`: made, the stored round's due bot events
    applied and the round settled before a new one rolls, the round rolled,
    then the match, then the current round's due bot events. A stored round
    newer than `now`'s (the clock moved back) is left alone. Returns (row,
    cycle, {"mails": n, "bot": events}), `events` the outcomes applied to the
    round the row holds on return (apply_bots). commit=True commits once and
    rolls back on any failure; commit=False leaves both to the caller."""
    pid, now = int(pid), int(now)
    c = cycle(cfg, now)
    mails = 0
    try:
        conn.execute("INSERT OR IGNORE INTO crusade (player_id) VALUES (?)", (pid,))
        row = row_of(conn, pid)
        if str(row["round"]) > c.round:
            if commit:
                conn.commit()
            return row, c, {"mails": 0, "bot": []}
        events = apply_bots(registry, conn, cfg, pid, row, now)
        if events:
            row = row_of(conn, pid)
        mails = settle(conn, cfg, pid, row, now, commit=False)
        row = row_of(conn, pid)
        if str(row["round"]) != c.round:
            roll_round(conn, cfg, pid, row, c)
            row = row_of(conn, pid)
            events = []
        roll_match(registry, conn, cfg, pid, row, c, {})
        events = events + apply_bots(registry, conn, cfg, pid, row_of(conn, pid), now)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return row_of(conn, pid), c, {"mails": mails, "bot": events}


# -- the snapshot (A3b) -------------------------------------------------------------------------


def member_of(enemy: dict, rank: int) -> dict:
    """The snapshot member of arena rank `rank`."""
    for m in enemy.get("members", []):
        if int(m["rank"]) == int(rank):
            return m
    raise KeyError(f"crusade snapshot has no member of rank {rank}")


def team_of(enemy: dict, rank: int, team_id: int) -> dict:
    for t in member_of(enemy, rank)["teams"]:
        if int(t["team_id"]) == int(team_id):
            return t
    raise KeyError(f"crusade snapshot member {rank} has no team {team_id}")


def member_power(enemy: dict, rank: int, team_id: int) -> int:
    """The stored power of a snapshot team (O-W14-6). Public: tests patch it."""
    return int(team_of(enemy, rank, team_id)["power"])


def defender_units(registry: Registry, enemy: dict, rank: int, team_id: int) -> list:
    """The ClientFightUnits of a snapshot team, parsed from the stored fight
    bytes (as sparda.defender_team; never bots.bot). Public: tests patch it."""
    cls = registry.message_class("ClientFightUnit")
    return [cls.FromString(base64.b64decode(u["fight"]))
            for u in team_of(enemy, rank, team_id)["units"]]


def road_teams(enemy: dict, road: int) -> list[tuple[int, int]]:
    """[(rank, team_id)] of the defender teams on `road`, members in order."""
    return [(int(m["rank"]), int(t["team_id"])) for m in enemy.get("members", [])
            for t in m["teams"] if int(t["road"]) == int(road)]


def beaten(battle: dict, road: int) -> set[tuple[int, int]]:
    if not battle:
        return set()
    return {(int(a), int(b)) for a, b in battle["points"][str(int(road))]["beaten"]}


def point_broken(battle: dict, enemy: dict, road: int) -> bool:
    teams_on = road_teams(enemy, road)
    return bool(teams_on) and set(teams_on) <= beaten(battle, road)


def crystal_dead(battle: dict) -> bool:
    return bool(battle) and int(battle["crystal"]["hp"]) <= 0


def angel_hp(cfg: Config, battle: dict, road: int) -> tuple[int, int]:
    """(hp, max_hp) of the bot goddess of `road` at its activation order."""
    a = battle["angels"][str(int(road))]
    top = building_hp(cfg, TARGET_ANGEL, int(battle["level"]), int(a["order"]))
    return (top if a["hp"] is None else int(a["hp"])), top


# -- decisions, damage and scores (O-W14-6..9) -------------------------------------------------


def wins(attacker_power: int, defender_power: int) -> bool:
    """The Wave 5 amendment's decided-by-power rule: a tie goes to the attacker."""
    return int(attacker_power) >= int(defender_power)


def kill_exploit(cfg: Config, power: int) -> int:
    """战功 of one fight: floor(opponent power x CRUSADE_POINT_KILL_ARG) (O-W14-9)."""
    return _scaled(power, _var(cfg, POINT_KILL_ARG_KEY))


def point_kill(cfg: Config, battle: dict, enemy: dict, road: int, rank: int,
               team_id: int) -> dict:
    """Beat defender team (rank, team_id) of `road` (O-W14-6/8/9): its score
    floor(KILL_SCORE / teams on the road) + floor(ABILITY_SCORE x its power /
    the road's total power), the breaking kill topping the road up to 5500.
    Mutates `battle`; returns {"score", "exploit", "broken"}."""
    road, key = int(road), (int(rank), int(team_id))
    teams_on = road_teams(enemy, road)
    if key not in teams_on:
        raise KeyError(f"no defender team {key} on road {road}")
    if key in beaten(battle, road):
        raise ValueError(f"defender team {key} on road {road} is already beaten")
    powers = {k: member_power(enemy, *k) for k in teams_on}
    total = sum(powers.values())
    p = battle["points"][str(road)]
    score = _int(cfg, POINT_KILL_SCORE_KEY) // len(teams_on)
    if total > 0:
        score += _int(cfg, POINT_ABILITY_SCORE_KEY) * powers[key] // total
    p["beaten"].append(list(key))
    broken = set(teams_on) <= beaten(battle, road)
    if broken:
        score = point_score_max(cfg) - int(p["score"])
    p["score"] = int(p["score"]) + score
    return {"score": score, "exploit": kill_exploit(cfg, powers[key]), "broken": broken}


def building_hit(cfg: Config, battle: dict, target: int, road: int, attacker_power: int,
                 rng: random.Random) -> dict:
    """One fight on the crystal or an activated goddess (O-W14-7/8/9): damage
    min(hp left, gve.estimate_damage(max_hp, power, npc power, rng)), score
    floor(cap x damage / max_hp), the breaking hit topping it up to the cap.
    Mutates `battle`; returns {"damage", "score", "exploit", "broken"}."""
    level = int(battle["level"])
    if int(target) == TARGET_CRYSTAL:
        node, order = battle["crystal"], 0
        left, top = int(node["hp"]), building_hp(cfg, TARGET_CRYSTAL, level, 0)
    elif int(target) == TARGET_ANGEL:
        node = battle["angels"][str(int(road))]
        order = int(node["order"])
        if not order:
            raise ValueError(f"goddess {road} is not activated")
        left, top = angel_hp(cfg, battle, road)
    else:
        raise ValueError(f"target {target} is not a building")
    if left <= 0:
        raise ValueError(f"target {target} road {road} is already broken")
    cap = score_max(cfg, target, road, order)
    power = npc_power(cfg, level, order)
    damage = min(left, gve.estimate_damage(top, attacker_power, power, rng))
    left -= damage
    broken = left <= 0
    score = cap - int(node["score"]) if broken else cap * damage // top
    node["hp"] = left
    node["score"] = int(node["score"]) + score
    return {"damage": damage, "score": score, "exploit": kill_exploit(cfg, power),
            "broken": broken}


def fight_rng(row, battle: dict) -> random.Random:
    """The rng of the next fight (O-W14-7, standing rule 15): battle["fights"]
    += 1 (the caller stores the battle), seeded from the stored crusade.seed
    and round, never players.arena_seed."""
    n = int(battle.get("fights", 0)) + 1
    battle["fights"] = n
    return random.Random(f"{int(row['seed'])}:{row['round']}:{n}")


def activate_angel(battle: dict, road: int) -> int:
    """The goddess behind a broken point wakes as the next of 1-3 (the
    `order` the map draws, GVGMapBuild.lua:110-123), at full HP of that
    order. Returns its order."""
    a = battle["angels"][str(int(road))]
    if not int(a["order"]):
        a["order"] = 1 + sum(1 for x in battle["angels"].values() if int(x["order"]))
        a["hp"] = None
    return int(a["order"])


def buy_price(cfg: Config, bought: int) -> int:
    """Diamonds of the next fight time after `bought` buys (O-W14-13); 0 past
    the last tier (CRUSADE_BUY_FIGHT_TIMES_COST through shop.refresh_cost).
    crusadefight imports no shop, so the price comes from here."""
    return shop.refresh_cost(_var(cfg, BUY_FIGHT_TIMES_COST_KEY), int(bought))


def full_hp_cost(cfg: Config, loss_of_hp: int) -> int:
    """Diamonds of a refill: loss_of_hp x CRUSADE_HP_FULL_PRICE (O-W14-14)."""
    return int(loss_of_hp) * _int(cfg, HP_FULL_PRICE_KEY)


# -- the break mail (O-W14-10) ------------------------------------------------------------------


def break_gold(conn: sqlite3.Connection, pid: int, target: int) -> int:
    """BREAK_GOLD[target] x the player's dispatched teams (与报名队伍数有关)."""
    return BREAK_GOLD[int(target)] * len(dispatched(conn, pid))


def treasure_count(cfg: Config, rng: random.Random) -> int:
    """One draw of CRUSADE_FIGHT_TREASURE_DROP "count|probability" pairs."""
    pairs = [(int(c), Fraction(p)) for c, p in
             (x.split("|") for x in _var(cfg, FIGHT_TREASURE_DROP_KEY).split(","))]
    draw, acc = Fraction(repr(rng.random())), Fraction(0)   # the decimal the rng shows
    for count, p in pairs:
        acc += p
        if draw < acc:
            return count
    return pairs[-1][0]


def break_mail(conn: sqlite3.Connection, cfg: Config, pid: int, row: sqlite3.Row, target: int,
               road: int, now: float, commit: bool = False) -> int:
    """Mail 101000 / 101010-101030 / 101040-101060 with the break gold and
    n x CRUSADE_FIGHT_TREASURE, n drawn with
    random.Random(f"{seed}:{round}:{target}:{road}"). Returns the mail id."""
    road = 0 if int(target) == TARGET_CRYSTAL else int(road)
    entry = MAIL_BREAK[(int(target), road)]
    rng = random.Random(f"{int(row['seed'])}:{row['round']}:{int(target)}:{road}")
    chest = _int(cfg, FIGHT_TREASURE_KEY)
    n = treasure_count(cfg, rng)
    return mail.deliver(conn, cfg, pid, entry,
                        [(CATEGORY_GOLD, 0, break_gold(conn, pid, target)),
                         (CATEGORY_ITEM, chest, n)], int(now), commit=commit)


# -- report and write helpers (B3, B4) ----------------------------------------------------------

AVATAR_TYPE_PLAYER = 0          # as gve.AVATAR_TYPE_PLAYER (team.py:257)
AVATAR_TYPE_HERO = 2            # as gve.AVATAR_TYPE_HERO (ClientPlayer.lua:265-277)


def attacker_team(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
                  units) -> tuple:
    """(ClientFightTeamBase, power) of the fielded 7 ints from owned rows:
    heroes by team.build_fight_unit at slot + 1, the goddess by
    fightreport.angel_unit (both through tournament.own_units); a copy of
    gve's _attacker closure, except that its power includes the goddess
    (bots.power over own_units, as team_power), on purpose: the point fights
    are decided by power against the defender's stored power, which counts
    its goddess too (O-W14-6)."""
    p = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
    fight = tournament.own_units(registry, cfg, conn, pid, lineup(units))
    power = int(bots.power(fight))
    base = registry.message_class("ClientFightTeamBase")(
        id=int(pid), source=0, level=int(p["level"]), fightAbility=power, name=p["nickname"],
        avatar=int(p["avatar"]), origin="", district=0, avatar_type=AVATAR_TYPE_PLAYER)
    for u in fight:
        base.units.add().CopyFrom(u)
    return base, power


def npc_group(cfg: Config, target: int, road: int) -> tuple[int, int, int]:
    """(group, npc entry, position) of CRUSADE_CRYSTAL_NPC_GROUP or the
    road's CRUSADE_ANGEL_NPC_GROUP entry (npc slot k at position k + 1, as
    gve.stage_npcs)."""
    if int(target) == TARGET_CRYSTAL:
        group = _int(cfg, CRYSTAL_NPC_GROUP_KEY)
    else:
        groups = _ints(cfg, ANGEL_NPC_GROUP_KEY)
        if not 1 <= int(road) <= len(groups):
            raise ValueError(f"road {road} has no goddess npc group")
        group = groups[int(road) - 1]
    row = cfg.conn("npc_group_info").execute(
        "SELECT * FROM npc_group_info WHERE entry = ?", (group,)).fetchone()
    if row is None:
        raise KeyError(f"npc_group_info has no row {group}")
    for k in range(tournament.HERO_SLOTS):
        entry = int(row[f"npc{k}"] or 0)
        if entry:
            return group, entry, k + 1
    raise KeyError(f"npc_group_info {group} has no npc")


def npc_report_team(registry: Registry, cfg: Config, target: int, road: int, hp_left: int,
                    level: int, order: int):
    """The crystal's or a goddess's ClientFightTeamBase for a report: its npc
    (hero.build_npc_fight_unit) with the HP left as max_hp; a copy of gve's
    _defender closure."""
    group, entry, position = npc_group(cfg, target, road)
    npc = cfg.npc(entry)
    if npc is None:
        raise KeyError(f"npc_info {entry} is missing")
    u = hero.build_npc_fight_unit(registry, cfg, entry, position)
    u.unit.max_hp = int(hp_left)
    base = registry.message_class("ClientFightTeamBase")(
        id=group, source=0, level=int(npc["level"] or 1),
        fightAbility=npc_power(cfg, level, order), name=str(npc["name"]),
        avatar=int(npc["head_icon_id"] or 0), origin="", district=0,
        avatar_type=AVATAR_TYPE_HERO)
    base.units.add().CopyFrom(u)
    return base


def point_report_team(registry: Registry, defender_units: list, win: bool,
                      member: dict | None = None):
    """A defender team's ClientFightTeamBase for a report: its units routed
    by ROUT_WIN (the attacker won) or ROUT_LOSS, as spardafight.py:272.
    `member` (the snapshot member) fills the header when given."""
    routed = bots.routed(SimpleNamespace(units=defender_units),
                         bots.ROUT_WIN if win else bots.ROUT_LOSS)
    m = member or {}
    base = registry.message_class("ClientFightTeamBase")(
        id=bots.BOT_OBJ_BASE + int(m.get("rank", 0)), source=0, level=int(m.get("level", 1)),
        fightAbility=int(bots.power(defender_units)), name=str(m.get("name", "")),
        avatar=int(m.get("avatar", 0)), origin="", district=0,
        avatar_type=int(m.get("avatar_type", AVATAR_TYPE_HERO)))
    for u in routed:
        base.units.add().CopyFrom(u)
    return base


def save_battle(conn: sqlite3.Connection, pid: int, battle: dict) -> None:
    """Store the battle state. Never commits."""
    conn.execute("UPDATE crusade SET battle = ? WHERE player_id = ?",
                 (json.dumps(battle), int(pid)))


ROW_FIELDS = frozenset({"exploit", "kills", "last_fight", "angel_level", "angel_xp",
                        "donate_day"})


def row_state(conn: sqlite3.Connection, pid: int, **fields) -> None:
    """Set crusade-row counters (exploit, kills, last_fight, angel_level,
    angel_xp, donate_day) to absolute values. Never commits."""
    bad = set(fields) - ROW_FIELDS
    if bad or not fields:
        raise ValueError(f"crusade row fields {sorted(bad) or 'none'}")
    conn.execute("UPDATE crusade SET " + ", ".join(f"{k} = ?" for k in fields)
                 + " WHERE player_id = ?", (*fields.values(), int(pid)))


TEAM_FIELDS = frozenset({"units", "road", "dead", "crystal_times", "point_times",
                         "angel_times", "buys"})


def team_row(conn: sqlite3.Connection, pid: int, team_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM crusade_teams WHERE player_id = ? AND team_id = ?",
                        (int(pid), int(team_id))).fetchone()


def team_state(conn: sqlite3.Connection, pid: int, team_id: int, **fields) -> None:
    """Set team columns; lists (units, angel_times, buys) are stored as JSON.
    Raises KeyError for an unknown team. Never commits."""
    bad = set(fields) - TEAM_FIELDS
    if bad or not fields:
        raise ValueError(f"crusade_teams fields {sorted(bad) or 'none'}")
    if team_row(conn, pid, team_id) is None:
        raise KeyError(f"player {pid} has no crusade team {team_id}")
    values = [json.dumps([int(x) for x in v]) if isinstance(v, (list, tuple)) else int(v)
              for v in fields.values()]
    conn.execute("UPDATE crusade_teams SET " + ", ".join(f"{k} = ?" for k in fields)
                 + " WHERE player_id = ? AND team_id = ?", (*values, int(pid), int(team_id)))


def spend_time(conn: sqlite3.Connection, pid: int, team_id: int, kind: int,
               road: int = 0) -> None:
    """Take one fight time of `kind` (TARGET_CRYSTAL, TARGET_POINT, or
    TARGET_ANGEL of `road`). Raises ValueError, writing nothing, when none
    is left. Never commits."""
    t = team_row(conn, pid, team_id)
    if t is None:
        raise KeyError(f"player {pid} has no crusade team {team_id}")
    if int(kind) == TARGET_CRYSTAL:
        left = int(t["crystal_times"])
        if left <= 0:
            raise ValueError(f"team {team_id} has no crystal fight time")
        team_state(conn, pid, team_id, crystal_times=left - 1)
    elif int(kind) == TARGET_POINT:
        left = int(t["point_times"])
        if left <= 0:
            raise ValueError(f"team {team_id} has no point fight time")
        team_state(conn, pid, team_id, point_times=left - 1)
    elif int(kind) == TARGET_ANGEL:
        times = json.loads(t["angel_times"])
        if not 1 <= int(road) <= len(ROADS) or int(times[int(road) - 1]) <= 0:
            raise ValueError(f"team {team_id} has no goddess {road} fight time")
        times[int(road) - 1] = int(times[int(road) - 1]) - 1
        team_state(conn, pid, team_id, angel_times=times)
    else:
        raise ValueError(f"fight time kind {kind}")


# -- views (protobuf builders; they read only the rows and the snapshot) ------------------------

SIDE_OWN, SIDE_ENEMY = 0, 1
UNIT_HERO, UNIT_GODDESS = 1, 2  # ClientSimpleUnit.id.H32 (GVGDataHelp.lua:439, 445)
HP_SHOWN = 100                  # unit_stats hp / max_hp are percents (GVGDataHelp.lua:558-573)
ENERGY_SHOWN = 100


def _m(registry: Registry, name: str):
    return registry.message_class(name)


def uint64(registry: Registry, low: int, high: int = DISTRICT):
    return _m(registry, "ClientUint64")(H32=int(high), L32=int(low))


def state_info(registry: Registry, c: Cycle):
    msg = _m(registry, "CrusadeClientStateInfo")(state=c.state, start_time=c.start,
                                                 end_time=c.end)
    fill_required(msg)
    return msg


def _prize(target, category: int, refer: int, amount: int):
    e = target.add(category=int(category), refer=int(refer), amount=int(amount))
    fill_required(e)
    return e


def _unit_stat(target, position: int, died: bool):
    return target.add(position=int(position), hp=0 if died else HP_SHOWN, energy=0,
                      max_hp=HP_SHOWN, max_energy=ENERGY_SHOWN, died=bool(died))


def _simple_unit(target, registry: Registry, kind: int, entry: int, level: int, star: int,
                 quality: int, ability: int, position: int, model: int):
    u = target.add(level=int(level), star=int(star), quality=int(quality),
                   fightAbility=max(0, int(ability)), position=int(position), model=int(model))
    u.id.CopyFrom(uint64(registry, entry, kind))
    return u


def _team_lists(msg, crystal: int, point: int, angel_times, buys, road: int, loss: int,
                cost: int, defence_fail: bool, defence_name: str) -> None:
    """Trap 2: every list length and optional number a CrusadeTeamInfo needs."""
    angel_times, buys = [int(x) for x in angel_times], [int(x) for x in buys]
    if len(angel_times) != len(ROADS) or len(buys) != 5:
        raise ValueError(f"angel times {angel_times} / buys {buys}: want 3 / 5 entries")
    msg.crystal_fight_times, msg.point_fight_times = int(crystal), int(point)
    msg.angel_fight_times.extend(angel_times)
    msg.buy_fight_times.extend(buys)
    msg.road, msg.loss_of_hp, msg.full_hp_cost = int(road), int(loss), int(cost)
    msg.defence_fail, msg.defence_name, msg.exploit = bool(defence_fail), str(defence_name), 0


def team_info(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
              team_row, target=None):
    """CrusadeTeamInfo of one of the player's teams (traps 2-3): its owned
    units, the goddess first at position 0, heroes at slot + 1; one
    unit_stats entry per unit (all died, hp 0, when `dead`); loss_of_hp 100
    and full_hp_cost = 100 x CRUSADE_HP_FULL_PRICE when dead. `target` is a
    message to fill (a repeated field's add()), else a new one is built."""
    p = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
    msg = target if target is not None else _m(registry, "CrusadeTeamInfo")()
    msg.teamId = int(team_row["team_id"])
    msg.guid.CopyFrom(uint64(registry, pid))
    msg.name, msg.avatar = str(p["nickname"]), int(p["avatar"])
    msg.avatar_type, msg.level = int(p["avatar_type"]), int(p["level"])
    dead = bool(int(team_row["dead"]))
    fight = tournament.own_units(registry, cfg, conn, pid, lineup(units_of(team_row)))
    ordered = sorted(fight, key=lambda u: (int(u.type) != bots.UNIT_TYPE_ANGEL, int(u.position)))
    for u in ordered:
        kind = UNIT_GODDESS if int(u.type) == bots.UNIT_TYPE_ANGEL else UNIT_HERO
        _simple_unit(msg.units, registry, kind, int(u.refer), int(u.level), int(u.star),
                     int(u.quality), int(u.ability), int(u.position), int(u.model))
        _unit_stat(msg.unit_stats, int(u.position), dead)
    loss = HP_SHOWN if dead else 0
    _team_lists(msg, team_row["crystal_times"], team_row["point_times"],
                json.loads(team_row["angel_times"]), json.loads(team_row["buys"]),
                team_row["road"], loss, full_hp_cost(cfg, loss), False, "")
    fill_required(msg)
    return msg


def bot_team_info(registry: Registry, enemy: dict, rank: int, team_id: int, is_beaten: bool,
                  target=None, merit: int = 0, finisher: str = ""):
    """CrusadeTeamInfo of a snapshot defender team (trap 2): its stored units
    at full HP, or all died with defence_fail when beaten; fight times 0.
    `merit` > 0 adds the 战功 prize its defeat pays (GVGFightMemberRender.lua
    :103-114 "胜利可获"); `finisher` is defence_name, the 终结者 (:149) drawn
    once beaten."""
    m, t = member_of(enemy, rank), team_of(enemy, rank, team_id)
    msg = target if target is not None else _m(registry, "CrusadeTeamInfo")()
    msg.teamId = int(team_id)
    msg.guid.CopyFrom(uint64(registry, bots.BOT_OBJ_BASE + int(rank)))
    msg.name, msg.avatar = str(m["name"]), int(m["avatar"])
    msg.avatar_type, msg.level = int(m["avatar_type"]), int(m["level"])
    for u in t["units"]:
        kind = UNIT_GODDESS if int(u["type"]) == bots.UNIT_TYPE_ANGEL else UNIT_HERO
        _simple_unit(msg.units, registry, kind, u["entry"], u["level"], u["star"],
                     u["quality"], u["power"], u["position"], u["model"])
        _unit_stat(msg.unit_stats, int(u["position"]), is_beaten)
    _team_lists(msg, 0, 0, [0] * len(ROADS), [0] * 5, t["road"], 0, 0, is_beaten, finisher)
    if int(merit) > 0:
        _prize(msg.prizes, CATEGORY_POINT, 0, merit)
    fill_required(msg)
    return msg


def player_owner(conn: sqlite3.Connection, pid: int) -> dict:
    p = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
    return {"id": int(p["id"]), "name": str(p["nickname"]), "avatar": int(p["avatar"]),
            "avatar_type": int(p["avatar_type"]), "level": int(p["level"])}


def bot_owner(member: dict) -> dict:
    return {"id": bots.BOT_OBJ_BASE + int(member["rank"]), "name": str(member["name"]),
            "avatar": int(member["avatar"]), "avatar_type": int(member["avatar_type"]),
            "level": int(member["level"])}


def player_info(registry: Registry, owner: dict, team_num: int, target=None):
    """CrusadePlayerInfo of an owner dict (player_owner / bot_owner)."""
    msg = target if target is not None else _m(registry, "CrusadePlayerInfo")()
    msg.guid.CopyFrom(uint64(registry, owner["id"]))
    msg.name, msg.avatar = str(owner["name"]), int(owner["avatar"])
    msg.avatar_type, msg.level = int(owner["avatar_type"]), int(owner["level"])
    msg.team_num = int(team_num)
    fill_required(msg)
    return msg


def matched_enemy(row) -> dict:
    """The round's bot guild once matched and joined, else {} (unmatched)."""
    if row is None or not int(row["joined"]):
        return {}
    return enemy_of(row)


def camp(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, row,
         side: int) -> dict:
    """The facts a camp's views draw from (O-W14-3/5): guild id and name,
    building levels, the snapshot and battle (enemy side), the own dispatched
    team count (the break gold). The own crystal takes the level of the
    player's dispatched power, frozen at the match roll; the own goddesses
    the trained angel_level. The own side's `battle` is the bots' damage
    (battle["own"], with `level` the goddess level), `kills` its defence
    teams killed; the enemy side's guild point is the bots' score. The enemy
    before a match is the unmatched camp {1, 0}: name "", level 0, full HP,
    no teams."""
    sent = dispatched(conn, pid)
    base = {"side": int(side), "dispatched": len(sent), "kills": 0}
    if int(side) == SIDE_OWN:
        g = own_guild(conn, pid)
        battle = battle_of(row) if row is not None and int(row["joined"]) else {}
        if battle:
            level = int(battle["own_level"])
        else:
            level = crystal_level(cfg, sum(team_power(registry, cfg, conn, pid, units_of(t))
                                           for t in sent))
        angel_level = int(row["angel_level"]) if row is not None else 0
        own = own_of(battle)
        # the goddess HP at the level the bots fight (frozen, review 3)
        view = ({"level": int(own.get("angel_level", angel_level)), "crystal": own["crystal"],
                 "angels": own["angels"], "points": own["points"]} if own else {})
        return {**base, "guild_id": int(g["id"]) if g is not None else 0,
                "guild_name": str(g["name"]) if g is not None else "",
                "crystal_level": level, "angel_level": angel_level,
                "enemy": {}, "battle": view, "guild_point": guild_point(battle),
                "kills": sum(len(p["dead"]) for p in own["points"].values()) if own else 0}
    enemy = matched_enemy(row)
    if not enemy:
        return {**base, "guild_id": 0, "guild_name": "", "crystal_level": 0,
                "angel_level": 0, "enemy": {}, "battle": {}, "guild_point": 0}
    level = int(enemy["crystal_level"])
    battle = battle_of(row)
    return {**base, "guild_id": int(enemy["id"]), "guild_name": str(enemy["name"]),
            "crystal_level": level, "angel_level": level, "enemy": enemy,
            "battle": battle, "guild_point": guild_point(own_of(battle))}


def monster_info(registry: Registry, cfg: Config, camp: dict, target: int, road: int = 0,
                 msg=None):
    """CrusadeMonsterInfo of the camp's crystal or goddess `road` (trap 1:
    max_hp > 0 always): level, max_hp, hp, can_attack (enemy side, alive,
    a goddess activated), prizes (the break gold line, O-W14-10), points (the
    score cap), order; exp and buff 0."""
    battle = camp["battle"]
    msg = msg if msg is not None else _m(registry, "CrusadeMonsterInfo")()
    order = 0
    if int(target) == TARGET_CRYSTAL:
        level = int(camp["crystal_level"])
        top = building_hp(cfg, TARGET_CRYSTAL, level, 0)
        hp = int(battle["crystal"]["hp"]) if battle else top
        can = bool(battle) and hp > 0
    else:
        level = int(camp["angel_level"])
        if battle:
            order = int(battle["angels"][str(int(road))]["order"])
            hp, top = angel_hp(cfg, battle, road)
            can = order > 0 and hp > 0
        else:
            top = hp = building_hp(cfg, TARGET_ANGEL, level, 0)
            can = False
    msg.level, msg.max_hp, msg.hp = level, top, max(0, hp)
    msg.buff, msg.exp, msg.order = 0, 0, order
    msg.can_attack = can and int(camp["side"]) == SIDE_ENEMY
    msg.points = score_max(cfg, target, road, order)
    _prize(msg.prizes, CATEGORY_GOLD, 0, BREAK_GOLD[int(target)] * int(camp["dispatched"]))
    fill_required(msg)
    return msg


def point_info(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, row,
               camp: dict, road: int, msg=None):
    """CrusadePointInfo of the camp's point `road`: own side the player's
    teams on it (rest = alive in defence: not killed by a bot, O-W17-8; a
    team beaten in its own attack still defends, the two records are apart);
    enemy side the road's defender teams (rest = not
    beaten); the unmatched camp none. max_teams POINT_MAX_TEAMS."""
    road = int(road)
    msg = msg if msg is not None else _m(registry, "CrusadePointInfo")()
    msg.point_idx, msg.max_teams = road, POINT_MAX_TEAMS
    if int(camp["side"]) == SIDE_OWN:
        mine = [t for t in dispatched(conn, pid) if int(t["road"]) == road]
        killed = ({int(x) for x in camp["battle"]["points"][str(road)]["dead"]}
                  if camp["battle"] else set())
        for t in mine:
            team_info(registry, cfg, conn, pid, t, target=msg.teams.add())
        msg.total_teams = len(mine)
        msg.rest_teams = sum(1 for t in mine if int(t["team_id"]) not in killed)
    elif camp["enemy"]:
        done = beaten(camp["battle"], road)
        keys = road_teams(camp["enemy"], road)
        me = player_owner(conn, pid)["name"]    # bots never attack: the player beat it
        for rank, tid in keys:
            hit = (rank, tid) in done
            bot_team_info(registry, camp["enemy"], rank, tid, hit, target=msg.teams.add(),
                          merit=kill_exploit(cfg, member_power(camp["enemy"], rank, tid)),
                          finisher=me if hit else "")
        msg.total_teams = len(keys)
        msg.rest_teams = len(keys) - len(done & set(keys))
    else:
        msg.total_teams = msg.rest_teams = 0
    msg.points = score_max(cfg, TARGET_POINT, road)
    _prize(msg.prizes, CATEGORY_GOLD, 0, BREAK_GOLD[TARGET_POINT] * int(camp["dispatched"]))
    fill_required(msg)
    return msg


def camp_stats(camp: dict) -> dict:
    """{"crystal_dead", "point": {road: stat}, "angel": {road: stat}} in the
    pushes' encoding (GVGDataHelp.lua:124-174, 244-284; pre-flight
    07-12-2026): an enemy point 0 while the crystal lives, 1 once it is dead,
    2 when the road is broken; an enemy goddess 0, 1 when its point is
    broken, 2 at hp 0; the own camp likewise from the bots' damage (all 0
    without it)."""
    battle, enemy = camp["battle"], camp["enemy"]
    out = {"crystal_dead": False, "point": {r: 0 for r in ROADS},
           "angel": {r: 0 for r in ROADS}}
    if not battle:
        return out
    own = int(camp["side"]) == SIDE_OWN
    dead = crystal_dead(battle)
    out["crystal_dead"] = dead
    for r in ROADS:
        broken = (bool(battle["points"][str(r)]["broken"]) if own
                  else point_broken(battle, enemy, r))
        out["point"][r] = 2 if broken else (1 if dead else 0)
        a = battle["angels"][str(r)]
        if a["hp"] is not None and int(a["hp"]) <= 0:
            out["angel"][r] = 2
        elif broken:
            out["angel"][r] = 1
    return out


def camp_info(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, row,
              c: Cycle, side: int, msg=None):
    """CrusadeClientCampInfo of one side, every building in every state
    (trap 1): the crystal, three goddesses, three points, guild id and name,
    join_team_num, team_be_kill_num, guild_point, crystal_dead and the six
    stats. `c` is the caller's cycle (the views are the same in every state;
    the state only decides what the client draws)."""
    k = camp(registry, cfg, conn, pid, row, side)
    msg = msg if msg is not None else _m(registry, "CrusadeClientCampInfo")()
    monster_info(registry, cfg, k, TARGET_CRYSTAL, 0, msg=msg.crystal)
    for r in ROADS:
        monster_info(registry, cfg, k, TARGET_ANGEL, r, msg=getattr(msg, f"angel_{r}"))
        point_info(registry, cfg, conn, pid, row, k, r, msg=getattr(msg, f"point_{r}"))
    msg.guild_id.CopyFrom(uint64(registry, k["guild_id"]))
    msg.guild_name = k["guild_name"]
    if int(side) == SIDE_OWN:
        msg.join_team_num, msg.team_be_kill_num = k["dispatched"], k["kills"]
    else:
        msg.join_team_num = sum(len(road_teams(k["enemy"], r)) for r in ROADS)
        msg.team_be_kill_num = sum(len(beaten(k["battle"], r)) for r in ROADS)
    msg.guild_point = int(k["guild_point"])        # the enemy's: the bots' score (O-W17-8)
    stats = camp_stats(k)
    msg.crystal_dead = stats["crystal_dead"]
    for r in ROADS:
        setattr(msg, f"point_{r}_stat", stats["point"][r])
        setattr(msg, f"angel_{r}_stat", stats["angel"][r])
    fill_required(msg)
    return msg
