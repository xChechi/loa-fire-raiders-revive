"""The island war core (海岛争霸, function 20080; plan B2 Wave 12 A3).

No handlers live here: spardaworld (B1), spardamine (B2), spardadefence (B3),
spardafight (B4) and the login settlement (C1) call these helpers. It owns
the weekly calendar, the per-player `sparda` row (the season's bot-guild
snapshot, the defence line-up, the daily robbing counters, the robbing
session, the banked merit), the own mines in `sparda_mines`, the
deterministic bot mines, the output rule and the settlement mail.

Run 27a (docs/dev-loop.md §7), rows (a)-(c):
# run 27a outcomes: pending, filled by A3b

Calendar (O-W12-1, settled 1). The four sparda_schedule rows (TEXT, weekday
1 = Monday) cover the week: state 2 from Monday 09:00 to the next Monday
05:00, then 3 (05:00-05:15), 4 (05:15-05:30) and 1 (05:30-09:00). A season
runs from a state-2 start to the next one, is named by the ISO date of its
Monday and goes on the wire as `match` YYYYMMDD. Times on the wire are
absolute unix seconds.

Snapshot (O-W12-2/3). At the season's first load, roll() stores 7 bot guilds
of 6 arena bots each: R0 = clamp(R - 21, 0, LADDER - 42) around the player's
arena rank R (2001 when unranked), guild k's members are ranks R0 + 6(k - 1)
+ 1..6, each fielding the three bots of tournament.bot_team_ranks. Every unit
row keeps its position and its base64 ClientFightUnit, and the row keeps
players.arena_seed as `seed`. bots.bot is called only in roll(); views and
fights read the snapshot.

Bot mines (O-W12-4). Every member keeps one mine on each of its guild's four
islands, back to back, for the whole season. The (slot, member, level)
stream random.Random(f"{seed}:{season}:{slot}:{member}:{level}") draws cycle
0's quality, its start offset in [0, lasttime) before the season start, then
each next cycle's quality. Id BOT_MINE_BASE + slot x 100000 + member x 10000
+ (level - 1) x 1000 + c.

Output (O-W12-5). expect = floor(basic x fix_factor(power)), fix_factor the
first sparda_efficiency_fix row whose ability >= power. An own mine pays its
whole output by mail 100280 ("<island name>") at the first load at or after
its end; its merit is banked in sparda.exploit.

Counters (O-W12-7, owner ruling 03-12-2026): rob_amount = max(vip_info 20100,
ROB_FLOOR_FREE), total_buy = max(vip_info 20110, ROB_FLOOR_BUY); they roll at
05:00 (db.day_key(5)). The n-th buy costs refresh_cost(SPARDA_SEIZE_TIMES_
PRIZE, n - 1) (settled 5).

Imports (standing rule 14): only db, mail, bots, tournament and shop of the
server modules. No login, arena, toparena, memory, magic* or tour* handler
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

from server import db
from server.config import Config
from server.modules import bots, mail, shop, tournament
from server.net.registry import Registry

log = logging.getLogger("loa.sparda")

FUNCTION = 20080                # 海岛争霸 (functions.db)
# settled 1 (sparda_schedule.state; FunctionType.lua:915-941)
STATE_REORG, STATE_OPEN, STATE_SETTLE, STATE_SETTLE2 = 1, 2, 3, 4

# variables.db (settled 5), read fail-loud
LEVEL_KEY = "SPARDA_LEVEL_LIMIT"
ATTACK_TIME_KEY = "SPARDA_ATTACK_TIME_LIMIT"
FIGHT_TIMES_INIT_KEY = "SPARDA_FIGHT_TIMES_INIT"
PILLAGE_ADD_KEY = "SPARDA_PILLAGE_DURATION_ADD"
FIGHT_TIMES_ADD_KEY = "SPARDA_FIGHT_TIMES_ADD"
MAX_POINTS_KEY = "SPARDA_PLAYER_MAX_POINTS"
SEIZE_MAX_KEY = "SPARDA_SEIZE_MAX_TIMES"
SEIZE_PRICE_KEY = "SPARDA_SEIZE_TIMES_PRIZE"
UNIT_MIN_LEVEL_KEY = "SPARDA_UNIT_MIN_LEVEL"
RENT_LIMIT_KEY = "SPARDA_MERCENARIES_RENT_LIMIT"
DEFENDER_ENERGY_KEY = "SPARDA_DEFENDER_ENERGY"
DEFENDER_ANGEL_ENERGY_KEY = "SPARDA_DEFENDER_ANGEL_ENERGY"
DEFENDER_HP_SCALE_KEY = "SPARDA_DEFENDER_HP_SCALE"

VIP_FREE_ROBS, VIP_BUY_ROBS = 20100, 20110      # settled 6 (vip_info)
# O-W12-7, OWNER RULING 03-12-2026 ("sloji bezplatni opiti da"): a floor of 4
# free robs and 3 buys a day below VIP 5; higher stock VIP values win.
ROB_FLOOR_FREE = 4
ROB_FLOOR_BUY = 3

BOT_GUILDS = 7                  # O-W12-2
BOT_MEMBERS = 6                 # O-W12-2 (one IslandsPanel page)
BOT_GUILD_BASE = 1_000_000_000  # O-W12-2
BOT_MINE_BASE = 1_000_000_000   # O-W12-4
OWN_BASE = 13000                # O-W12-2: 主基地1; slot k at 13000 + 10k
BASE_STEP = 10
ANGEL_ENERGY_SHOWN = 1          # O-W12-8 (IslandsChallengeSelectedBox.lua:247-253)
MAIL_MINE = 100280              # settled 8: 资源点开采奖励
PAGE = 6                        # IslandsPanel.lua:18-26
DAY_HOUR = 5                    # the counters roll at 05:00 (db.day_key(5))
TEAM_SIZE = tournament.HERO_SLOTS + 1
ISLAND_MINE = 2                 # sparda_island_info.type of a mine island (settled 2)

# language.db codes (verified read-only 03-12-2026); no Sparda*Res has a
# status field, so the handlers send them in the header (standing rule 2).
STATUS_OK = 0
STATUS_INTERNAL = 327681        # 系统内部错误
STATUS_NO_DIAMOND = 327938      # 钻石不足
STATUS_NO_HERO = 327941         # 英雄不存在
STATUS_NO_ANGEL = 328457        # 女神不存在
STATUS_NO_GUILD = 333569        # 你还没有加入一个公会
STATUS_NO_RECORD = 333840       # 您当前无防守记录
STATUS_REORG = 333846           # 公会战重整中
STATUS_POINTS_FULL = 333850     # 占领的矿点数达到上限
STATUS_SETTLING = 333852        # 公会战赛季结算中
STATUS_NO_FREE_POINT = 338010   # 没有多余的资源点可供开采
STATUS_GUILD_LEVEL = 338065     # 公会等级不足
STATUS_OWN_MINE = 334081        # 矿已被自己占领
STATUS_NO_GUILD_INFO = 334088   # 没有找到公会信息
STATUS_BUY_LIMIT = 334101       # 当天购买抢夺次数已达到上限
STATUS_TIME_UP = 334110         # 掠夺时间已耗尽，挑战失败
STATUS_NO_DEFENCE = 334111      # 没有防守阵容
STATUS_MINE_ENDED = 334112      # 矿点生产结束
STATUS_BAD_LINEUP = 334113      # 阵容不合法
STATUS_ROBBED = 334114          # 您已掠夺过该资源点，请换个目标吧
STATUS_NO_ROBS = 334116         # 您的掠夺次数不足
STATUS_OWN_GUILD = 334117       # 不可掠夺己方公会矿点
STATUS_BEING_ROBBED = 334118    # 矿点正在被掠夺
STATUS_NO_FIGHTS = 334119       # 战斗次数已用完，请放弃此次掠夺

_WEEK_MIN = 7 * 1440
_MEMO: dict = {}


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _int(cfg: Config, key: str) -> int:
    return int(float(_var(cfg, key)))


def _dmy(iso: str) -> str:
    y, m, d = str(iso).split("-")
    return f"{d}-{m}-{y}"


def _memo(cfg: Config, name: str, build):
    key = (str(cfg.split_dir), name)
    if key not in _MEMO:
        _MEMO[key] = build()
    return _MEMO[key]


# -- calendar (O-W12-1, settled 1) --------------------------------------------------


@dataclass(frozen=True)
class Season:
    state: int
    state_end: int          # unix, the next boundary
    name: str               # ISO date of the Monday whose 09:00 started the season
    start: int              # unix, that Monday 09:00
    end: int                # unix, the next Monday 09:00
    match: int              # YYYYMMDD of `name`


def _schedule_rows(cfg: Config) -> list[dict]:
    """The sparda_schedule rows, every TEXT column cast."""
    return _memo(cfg, "schedule", lambda: [
        Config._cast_text_row(r)
        for r in cfg.conn("sparda_schedule").execute("SELECT * FROM sparda_schedule")])


def _week_offsets(cfg: Config) -> list[tuple[int, int, int]]:
    """(state, start, length) in minutes from Monday 00:00; raises when a
    state of 1-4 is missing or the rows leave a gap in the week."""
    rows = _schedule_rows(cfg)
    by_state = {int(r["state"]): r for r in rows}
    for st in (STATE_REORG, STATE_OPEN, STATE_SETTLE, STATE_SETTLE2):
        if st not in by_state:
            raise ValueError(f"sparda_schedule has no row for state {st}")
    out = []
    for st, r in sorted(by_state.items()):
        start = ((int(r["start_weekday"]) - 1) % 7) * 1440 + int(r["start_hour"]) * 60 \
            + int(r["start_minute"])
        end = ((int(r["end_weekday"]) - 1) % 7) * 1440 + int(r["end_hour"]) * 60 \
            + int(r["end_minute"])
        out.append((st, start, (end - start) % _WEEK_MIN or _WEEK_MIN))
    out.sort(key=lambda x: x[1])
    for (st, start, length), (_nst, nstart, _nl) in zip(out, out[1:] + out[:1]):
        if (start + length) % _WEEK_MIN != nstart:
            raise ValueError(f"sparda_schedule state {st} ends at minute "
                             f"{(start + length) % _WEEK_MIN} of the week, not {nstart}")
    if sum(x[2] for x in out) != _WEEK_MIN:
        raise ValueError("sparda_schedule rows do not cover the week once")
    return out


def _at(monday: datetime, minutes: int) -> datetime:
    return monday + timedelta(days=minutes // 1440, hours=minutes % 1440 // 60,
                              minutes=minutes % 60)


def season(cfg: Config, now: float) -> Season:
    """The season `now` belongs to and its state (O-W12-1)."""
    now = int(now)
    offsets = _week_offsets(cfg)
    dt = datetime.fromtimestamp(now)
    monday = datetime.combine(dt.date() - timedelta(days=dt.weekday()), time())
    state = state_end = None
    open_start = None
    for week in (monday - timedelta(days=7), monday):
        for st, start, length in offsets:
            a = _at(week, start)
            b = _at(week, start + length)
            if a.timestamp() <= now < b.timestamp():
                state, state_end = st, int(b.timestamp())
            if st == STATE_OPEN and a.timestamp() <= now:
                open_start = a
    if state is None or open_start is None:
        raise ValueError(f"sparda_schedule does not cover {datetime.fromtimestamp(now)}")
    return Season(state=state, state_end=state_end, name=open_start.date().isoformat(),
                  start=int(open_start.timestamp()),
                  end=int((open_start + timedelta(days=7)).timestamp()),
                  match=int(open_start.strftime("%Y%m%d")))


# -- gate -------------------------------------------------------------------------


def gate(conn: sqlite3.Connection, cfg: Config, pid: int) -> tuple[int, str]:
    """(status, why): no guild 333569, guild level below SPARDA_LEVEL_LIMIT 338065."""
    p = conn.execute("SELECT guild_id FROM players WHERE id = ?", (int(pid),)).fetchone()
    gid = int(p["guild_id"]) if p is not None else 0
    g = conn.execute("SELECT level FROM guilds WHERE id = ?", (gid,)).fetchone() if gid else None
    if g is None:
        return STATUS_NO_GUILD, f"player {pid} is in no guild"
    need = _int(cfg, LEVEL_KEY)
    if int(g["level"]) < need:
        return STATUS_GUILD_LEVEL, f"guild {gid} is level {g['level']}, needs {need}"
    return STATUS_OK, ""


def write_gate(s: Season) -> int:
    """The refusal of a write in state 1 (333846) or 3/4 (333852); 0 when open."""
    if s.state == STATE_REORG:
        return STATUS_REORG
    if s.state in (STATE_SETTLE, STATE_SETTLE2):
        return STATUS_SETTLING
    return STATUS_OK


# -- the map and the mine tables (settled 2-4) ------------------------------------


def islands(cfg: Config) -> dict[int, dict]:
    """The sparda_island_info rows by entry, every TEXT column cast."""
    def build():
        rows = cfg.conn("sparda_island_info").execute("SELECT * FROM sparda_island_info")
        return {int(r["entry"]): Config._cast_text_row(r) for r in rows}
    return _memo(cfg, "islands", build)


def mine_islands(cfg: Config, base: int) -> dict[int, int]:
    """{level: entry} of the four mine islands of `base`."""
    return {int(r["level"]): e for e, r in sorted(islands(cfg).items())
            if int(r["type"]) == ISLAND_MINE and int(r["belong"]) == int(base)}


def _efficiencies(cfg: Config) -> list[dict]:
    return _memo(cfg, "efficiency", lambda: [
        dict(r) for r in cfg.conn("sparda_efficiency").execute(
            "SELECT * FROM sparda_efficiency ORDER BY entry")])


def efficiency(cfg: Config, entry: int) -> dict:
    for r in _efficiencies(cfg):
        if int(r["entry"]) == int(entry):
            return r
    raise KeyError(f"sparda_efficiency has no row {entry}")


def efficiency_for(cfg: Config, level: int, lasttime: int) -> dict:
    for r in _efficiencies(cfg):
        if int(r["level"]) == int(level) and int(r["lasttime"]) == int(lasttime):
            return r
    raise KeyError(f"sparda_efficiency has no row of level {level}, lasttime {lasttime}")


def _efficiency_of_quality(cfg: Config, level: int, quality: int) -> dict:
    for r in _efficiencies(cfg):
        if int(r["level"]) == int(level) and int(r["quality"]) == int(quality):
            return r
    raise KeyError(f"sparda_efficiency has no row of level {level}, quality {quality}")


def fix_factor(cfg: Config, power: int) -> float:
    """The first sparda_efficiency_fix row (by ability) with ability >= power (settled 4)."""
    rows = _memo(cfg, "fix", lambda: [
        (int(r["ability"]), float(r["fix_factor"])) for r in cfg.conn(
            "sparda_efficiency_fix").execute(
            "SELECT * FROM sparda_efficiency_fix ORDER BY ability")])
    for ability, factor in rows:
        if ability >= int(power):
            return factor
    raise ValueError(f"sparda_efficiency_fix has no row at or above power {power}")


def _scaled(value, factor: float) -> int:
    """floor(value x factor), exact in the factor's decimal form."""
    return math.floor(Fraction(int(value)) * Fraction(str(factor)))


# -- rows and the season snapshot (O-W12-2/3) ------------------------------------


def _row(conn: sqlite3.Connection, pid: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (int(pid),)).fetchone()


def _own_guild(conn: sqlite3.Connection, pid: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT g.* FROM guilds g JOIN players p ON p.guild_id = g.id WHERE p.id = ?",
        (int(pid),)).fetchone()


def bases(conn: sqlite3.Connection, pid: int, row: sqlite3.Row) -> list[tuple[int, int]]:
    """[(guild_id, base)]: the own guild at OWN_BASE, then slot k at OWN_BASE + 10k."""
    g = _own_guild(conn, pid)
    own = int(g["id"]) if g is not None else 0
    return [(own, OWN_BASE)] + [(BOT_GUILD_BASE + k, OWN_BASE + BASE_STEP * k)
                                for k in range(1, BOT_GUILDS + 1)]


def _unit_rows(units) -> list[dict]:
    """Snapshot rows of fight units: the angel first, then the heroes by position."""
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
            "power": [int(bots.power(b.units)) for b in team_bots],
            "teams": [_unit_rows(b.units) for b in team_bots]}


def roll(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
         row: sqlite3.Row, s: Season, cache: dict) -> None:
    """Store season `s`'s bot-guild snapshot and seed, and clear the robbed
    list and the session (never commits). The only caller of bots.bot."""
    t0 = _time.perf_counter()
    pid = int(pid)
    seed = int(conn.execute("SELECT arena_seed FROM players WHERE id = ?",
                            (pid,)).fetchone()["arena_seed"])
    arena = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (pid,)).fetchone()
    rank = int(arena["rank"]) if arena is not None else bots.LADDER + 1
    size = BOT_GUILDS * BOT_MEMBERS
    r0 = max(0, min(rank - size // 2, bots.LADDER - size))
    g = _own_guild(conn, pid)
    level = int(g["level"]) if g is not None else 0
    guilds = []
    for slot in range(1, BOT_GUILDS + 1):
        first = r0 + BOT_MEMBERS * (slot - 1)
        members = [_member(registry, cfg, conn, pid, first + m, cache)
                   for m in range(1, BOT_MEMBERS + 1)]
        guilds.append({"slot": slot, "id": BOT_GUILD_BASE + slot, "name": members[0]["name"],
                       "level": level, "members": members})
    conn.execute("UPDATE sparda SET season = ?, seed = ?, guilds = ?, robbed = '[]',"
                 " session = '{}' WHERE player_id = ?", (s.name, seed, json.dumps(guilds), pid))
    log.info("sparda %s for player %d rolled: arena rank %d, bot ranks %d-%d, %.0f ms",
             _dmy(s.name), pid, rank, r0 + 1, r0 + size, (_time.perf_counter() - t0) * 1000)


def member_of(row: sqlite3.Row, slot: int, member: int) -> dict:
    """The snapshot member `member` (1-6) of bot guild `slot` (1-7)."""
    for g in json.loads(row["guilds"]):
        if int(g["slot"]) == int(slot):
            if not 1 <= int(member) <= len(g["members"]):
                break
            return g["members"][int(member) - 1]
    raise KeyError(f"sparda snapshot has no member {member} in guild slot {slot}")


# -- bot mines (O-W12-4) ----------------------------------------------------------


def _cycles(cfg: Config, row: sqlite3.Row, s: Season, slot: int, member: int, level: int):
    """(c, efficiency row, start, end) of the member's mines on `level`, back to
    back from before the season start until the first start at or past its end."""
    rng = random.Random(f"{int(row['seed'])}:{s.name}:{slot}:{member}:{level}")
    eff = _efficiency_of_quality(cfg, level, rng.randint(1, 3))
    start = s.start - rng.randrange(int(eff["lasttime"]) * 3600)
    c = 0
    while start < s.end:
        end = start + int(eff["lasttime"]) * 3600
        yield c, eff, start, end
        start, c = end, c + 1
        eff = _efficiency_of_quality(cfg, level, rng.randint(1, 3))


def _bot_mine_dict(cfg: Config, row: sqlite3.Row, slot: int, member: int, level: int, c: int,
                   eff: dict, start: int, end: int, now: int) -> dict:
    power = sum(int(p) for p in member_of(row, slot, member)["power"])
    f = fix_factor(cfg, power)
    base = OWN_BASE + BASE_STEP * slot
    return {
        "id": BOT_MINE_BASE + slot * 100000 + member * 10000 + (level - 1) * 1000 + c,
        "slot": slot, "member": member, "level": level,
        "island": mine_islands(cfg, base)[level], "base": base, "c": c,
        "entry": int(eff["entry"]), "start": int(start), "end": int(end),
        "ended": int(end) <= int(now),
        "total_output": _scaled(eff["basic_output"], f),
        "total_exploit": _scaled(eff["basic_exploit"], f),
        "fix_factor": f, "ability": power,
        "resource_type": int(eff["resource_type"]),
        "resource_refer": int(eff["resource_refer"]),
        "lasttime": int(eff["lasttime"]),
    }


def bot_mine(cfg: Config, row: sqlite3.Row, s: Season, slot: int, member: int, level: int,
             now: float) -> dict | None:
    """The member's mine on `level` running at `now`, or None."""
    now = int(now)
    slot, member, level = int(slot), int(member), int(level)
    for c, eff, start, end in _cycles(cfg, row, s, slot, member, level):
        if start > now:
            return None
        if now < end:
            return _bot_mine_dict(cfg, row, slot, member, level, c, eff, start, end, now)
    return None


def bot_mine_by_id(cfg: Config, row: sqlite3.Row, s: Season, mine_id: int,
                   now: float) -> dict | None:
    """The bot mine `mine_id` names, rebuilt by its own cycle whatever `now`
    is (`ended` tells whether it is over). None for an id that does not decode
    or is out of range."""
    x = int(mine_id) - BOT_MINE_BASE
    if x < 0:
        return None
    slot, rest = divmod(x, 100000)
    member, rest = divmod(rest, 10000)
    level, c = rest // 1000 + 1, rest % 1000
    if not (1 <= slot <= BOT_GUILDS and 1 <= member <= BOT_MEMBERS and 1 <= level <= 4):
        return None
    for k, eff, start, end in _cycles(cfg, row, s, slot, member, level):
        if k == c:
            return _bot_mine_dict(cfg, row, slot, member, level, c, eff, start, end, int(now))
    return None


# -- own mines (O-W12-5) ------------------------------------------------------------


def own_mines(conn: sqlite3.Connection, pid: int) -> list[sqlite3.Row]:
    """The player's open mines (settled = 0)."""
    return conn.execute("SELECT * FROM sparda_mines WHERE player_id = ? AND settled = 0"
                        " ORDER BY id", (int(pid),)).fetchall()


def open_mine(conn: sqlite3.Connection, cfg: Config, pid: int, island: int, entry: int,
              power: int, now: float, commit: bool = True) -> int:
    """Insert a mine of efficiency `entry` on `island` at the defence power
    `power`; returns its id. The partial unique index refuses a second open
    mine on the island."""
    eff = efficiency(cfg, entry)
    isl = islands(cfg).get(int(island))
    if isl is None or int(isl["type"]) != ISLAND_MINE or int(isl["level"]) != int(eff["level"]):
        raise ValueError(f"island {island} is not a level-{eff['level']} mine island")
    f = fix_factor(cfg, power)
    now = int(now)
    cur = conn.execute(
        "INSERT INTO sparda_mines (player_id, island, entry, start_time, end_time,"
        " total_output, total_exploit, ability, fix_factor) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (int(pid), int(island), int(entry), now, now + int(eff["lasttime"]) * 3600,
         _scaled(eff["basic_output"], f), _scaled(eff["basic_exploit"], f), int(power), f))
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def settle(conn: sqlite3.Connection, cfg: Config, pid: int, now: float,
           commit: bool = True) -> int:
    """Mail 100280 for every open mine with end_time <= now, bank its merit
    and mark it settled. Returns the mails sent."""
    pid, now = int(pid), int(now)
    sent = 0
    try:
        conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
        due = conn.execute("SELECT * FROM sparda_mines WHERE player_id = ? AND settled = 0"
                           " AND end_time <= ? ORDER BY id", (pid, now)).fetchall()
        for m in due:
            eff = efficiency(cfg, int(m["entry"]))
            name = str(islands(cfg)[int(m["island"])]["name"])
            mail.deliver(conn, cfg, pid, MAIL_MINE,
                         [(int(eff["resource_type"]), int(eff["resource_refer"]),
                           int(m["total_output"]))], now, body=name, commit=False)
            conn.execute("UPDATE sparda_mines SET settled = 1 WHERE id = ?", (int(m["id"]),))
            conn.execute("UPDATE sparda SET exploit = exploit + ? WHERE player_id = ?",
                         (int(m["total_exploit"]), pid))
            sent += 1
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return sent


# -- counters (O-W12-7, settled 5-6) ----------------------------------------------


def _vip_int(cfg: Config, entry: int, vip: int) -> int:
    raw = cfg.vip_value(entry, int(vip))
    if raw in (None, ""):
        raise KeyError(f"vip_info has no value for entry {entry} at vip {vip}")
    return int(float(raw))


def buy_price(cfg: Config, n: int) -> int:
    """The price of the day's n-th bought attempt (cumulative price|count tiers)."""
    price = shop.refresh_cost(_var(cfg, SEIZE_PRICE_KEY), int(n) - 1) if int(n) >= 1 else 0
    if price <= 0:
        raise ValueError(f"variables.{SEIZE_PRICE_KEY} has no price for buy {n}")
    return price


def counters(cfg: Config, row: sqlite3.Row, vip: int, now: float) -> dict:
    """The day's robbing counters at `now` (rolled at 05:00, not written)."""
    today = db.day_key(DAY_HOUR, now)
    same = str(row["day"]) == today
    used = int(row["robs_used"]) if same else 0
    bought = int(row["robs_bought"]) if same else 0
    rob_amount = max(_vip_int(cfg, VIP_FREE_ROBS, vip), ROB_FLOOR_FREE)
    total_buy = max(_vip_int(cfg, VIP_BUY_ROBS, vip), ROB_FLOOR_BUY)
    return {"day": today, "rob_amount": rob_amount, "total_buy": total_buy,
            "robs_used": used, "rob_times": max(0, rob_amount + bought - used),
            "buy_times": bought, "next_cost": buy_price(cfg, bought + 1)}


# -- defence ---------------------------------------------------------------------


def defence_power(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
                  ints) -> int:
    """The sum of the three teams' bots.power over owned units."""
    return sum(int(bots.power(tournament.own_units(registry, cfg, conn, pid, t)))
               for t in tournament.teams_from_units(ints))


def check_defence(conn: sqlite3.Connection, cfg: Config, pid: int, ints) -> tuple[int, str]:
    """(status, why) of a 150_2013 line-up: 21 ints, nothing twice, every unit
    owned and at SPARDA_UNIT_MIN_LEVEL or above. Empty teams are allowed."""
    try:
        ints = [int(x) for x in ints]
    except (TypeError, ValueError):
        return STATUS_BAD_LINEUP, "units are not integers"
    if len(ints) != tournament.TEAMS * TEAM_SIZE:
        return STATUS_BAD_LINEUP, f"{len(ints)} units, not {tournament.TEAMS * TEAM_SIZE}"
    teams = tournament.teams_from_units(ints)
    hero_list = [e for t in teams for e in t["heros"] if e]
    angel_list = [t["angel"] for t in teams if t["angel"]]
    for kind, entries in (("hero", hero_list), ("angel", angel_list)):
        if len(set(entries)) != len(entries):
            return STATUS_BAD_LINEUP, f"a {kind} is fielded twice"
    min_level = _int(cfg, UNIT_MIN_LEVEL_KEY)
    heroes = {int(r["entry"]): r for r in db.heroes_of(conn, pid)}
    angels = {int(r["angel_entry"]): r for r in db.angels_of(conn, pid)}
    for kind, entries, owned, code in (("hero", hero_list, heroes, STATUS_NO_HERO),
                                       ("angel", angel_list, angels, STATUS_NO_ANGEL)):
        for e in entries:
            if e not in owned:
                return code, f"{kind} {e} not owned"
            if int(owned[e]["level"]) < min_level:
                return STATUS_BAD_LINEUP, f"{kind} {e} below level {min_level}"
    return STATUS_OK, ""


# -- load ----------------------------------------------------------------------------


def load(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, now: float,
         commit: bool = True) -> tuple[sqlite3.Row, Season, dict]:
    """The player's row for `now`: made, the season and the day rolled, an
    expired session without a pending fight cleared, due mines settled.
    Returns (row, season, {"mails": n}). commit=True commits once and rolls
    back on any failure; commit=False leaves both to the caller."""
    pid, now = int(pid), int(now)
    s = season(cfg, now)
    mails = 0
    try:
        conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
        row = _row(conn, pid)
        if str(row["season"]) > s.name:             # the clock moved back: leave the row
            if commit:
                conn.commit()
            return row, s, {"mails": 0}
        if str(row["season"]) < s.name:
            roll(registry, conn, cfg, pid, row, s, {})
            row = _row(conn, pid)
        today = db.day_key(DAY_HOUR, now)
        if str(row["day"]) != today:
            conn.execute("UPDATE sparda SET day = ?, robs_used = 0, robs_bought = 0"
                         " WHERE player_id = ?", (today, pid))
        session = json.loads(row["session"] or "{}")
        if session and now >= int(session.get("cd", 0)) and not session.get("pending"):
            conn.execute("UPDATE sparda SET session = '{}' WHERE player_id = ?", (pid,))
        mails = settle(conn, cfg, pid, now, commit=False)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return _row(conn, pid), s, {"mails": mails}
