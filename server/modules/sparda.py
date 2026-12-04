"""The island war core (海岛争霸, function 20080; plan B2 Wave 12 A3).

No handlers live here: spardaworld (B1), spardamine (B2), spardadefence (B3),
spardafight (B4) and the login settlement (C1) call these helpers. It owns
the weekly calendar, the per-player `sparda` row (the season's bot-guild
snapshot, the defence line-up, the daily robbing counters, the robbing
session, the banked merit), the own mines in `sparda_mines`, the
deterministic bot mines, the output rule and the settlement mail.

Run 27a (docs/dev-loop.md §7), rows (a)-(c):
outcomes in docs/dev-loop.md Run 27a: (a) and (b) pass, (e) pass, (f) 333840 floats, (g) both halls draw.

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
its end, and its merit as category 60 in the same mail (O-W13-1).

Merit (Wave 13 A4a, O-W13-1/4). Every island-war merit 功勋 is category 60,
the nobility exp: a mine's rides in its mail 100280, a rob's in the rob's
prizes (spardafight, counted by credit). The Wave 12 bank sparda.exploit is
paid once by settle as one category-60 grant and set to 0. merit_today counts
mining plus robbing on merit_day (db.day_key(5)): a mine on its end day (S4),
a rob on its day. settle rolls the day lazily; a closed day is kept in
boss["merits"] (M1) and, when it had merit, ranked by day_table against the
42 snapshot bot members (bot_day_merit) and the 8 guilds, and mailed in 100300
"<merit>|<rank>" and 100310 "<guild name>|<merit>|<guild rank>" with the
sparda_rank band (PRIZE_FIX 1).

Counters (O-W12-7, owner ruling 03-12-2026): rob_amount = max(vip_info 20100,
ROB_FLOOR_FREE), total_buy = max(vip_info 20110, ROB_FLOOR_BUY); they roll at
05:00 (db.day_key(5)). The n-th buy costs refresh_cost(SPARDA_SEIZE_TIMES_
PRIZE, n - 1) (settled 5).

Views (A3b) read only the snapshot and the rows. Ids go out as ClientUint64
{H32 = DISTRICT, L32}: a bot player BOT_OBJ_BASE + rank, a bot guild
BOT_GUILD_BASE + slot (settled 7). A bot mine can be robbed while it runs and
is not in sparda.robbed; a robbed one shows rob_num 1 and its loot taken from
rest_output/rest_exploit. Own mines are never robbed (O-R-3), so their rest
equals their total. Defenders show full HP; a hero's energy is
SPARDA_DEFENDER_ENERGY[army], the angel's ANGEL_ENERGY_SHOWN of 1.

Robbing session (O-W12-8), pure on the row; B4 writes it: start_session
copies the loot and the member's slot/rank, decide() gives a tie to the
attacker, apply_result() (the fight was spent by 150_2021) on a win
advances the army (+SPARDA_PILLAGE_DURATION_ADD s, +SPARDA_FIGHT_TIMES_ADD fights), on a loss
marks the fielded units dead. defender_team() parses the snapshot's fight
bytes and never calls bots.bot.

Boss 魔王入侵 (Wave 13 A4b, settled 6-8, O-W13-5..8). A window runs from a boss
day's 00:00 + the attack minute to 00:00 + the end minute (Wed/Sat 22:00 to the
next day 22:00). sparda.boss holds one window's state; open_boss starts it at
the first touch (joined iff the day before had merit in boss["merits"], the
last BOSS_MERIT_DAYS closed days kept by record_day_merit), and settle_boss
mails the reached, unclaimed tiers once in 100250 BOSS_PENDING_GRACE after
the end. The handlers live in spardaboss (B2).

Imports (standing rule 14): only db, mail, bots, guild, tournament, shop and
item (Wave 13 A4a: the bank payout) of the server modules. No login, arena, toparena, memory, magic* or tour* handler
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
from server.modules import bots, guild, item, mail, shop, tournament
from server.net.registry import Registry
from server.net.server import fill_required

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
DISTRICT = tournament.DISTRICT  # ClientUint64.H32 of every id (settled 7)
ROLE_MEMBER = 3                 # O-W12-2: a bot guild's members after the leader (role 1)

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
STATUS_IN_FIGHT = 334083        # 矿点战斗中 (a 150_2021 while a decided fight awaits 150_2023)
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

# A decided fight (`pending`) still applies after `cd` for this long; past it
# load() drops the session, so an abandoned fight cannot block other mines with
# 334118. A manual fight lasts 30-90 s. (pre-flight 03-12-2026, O-W12-8)
PENDING_GRACE = 300

# Daily merit and its ranks (Wave 13 A4a; settled 5, O-W13-4)
MAIL_RANK_PLAYER = 100300       # 个人每日排行奖励 "<merit>|<rank>"
MAIL_RANK_GUILD = 100310        # 公会每日功勋排行奖励 "<guild name>|<merit>|<guild rank>"
RANK_PLAYER, RANK_GUILD = 0, 1  # sparda_rank.rank_type
PRIZE_FIX = 1                   # O-W13-4: prize_fix goes out as 1.0, the server pays x1
CATEGORY_GUILD_MONEY = item.CATEGORY_GUILD_MONEY    # 59, sparda_rank.guild_money
CATEGORY_MERIT = item.CATEGORY_GUILD_EXPLOIT        # 60, the nobility exp (O-W13-1)

# The boss 魔王入侵 (Wave 13 A4b; settled 6-8), variables read fail-loud
BOSS_WEEKDAYS_KEY = "SPARDA_BOSS_COMING_WEEKDAYS"     # "3,6": ISO weekdays (x06019)
BOSS_TIME_KEY = "SPARDA_BOSS_COMING_TIME"             # "1260,1320,2760": show, attack, end
BOSS_TIMES_KEY = "SPARDA_BOSS_COMING_MAX_TIMES"       # 3 fights a window (O-W13-7)
# O-W13-7: a decided boss fight still applies this long past the window end
# (a 180-s fight plus the result screen); past it settle_boss drops it.
BOSS_PENDING_GRACE = 600
MAIL_BOSS = 100250              # settled 8: 魔王入侵奖励 "<guild name>|<damage>"
BOSS_RANK_LAST = BOT_GUILDS + 1  # O-W13-6: the guild rank of a window not joined
BOSS_MERIT_DAYS = 4             # M1 (pre-flight 04-12-2026): closed days kept in "merits"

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


_PARSED: list = [None, None]     # [guilds text, its parsed list]: the last snapshot parsed


def guilds_of(row: sqlite3.Row) -> list:
    """The parsed snapshot of `row`, parsed once per distinct text (a world
    view reads 168 bot mines). Callers must not mutate it."""
    text = str(row["guilds"])
    if _PARSED[0] != text:
        _PARSED[1] = json.loads(text)
        _PARSED[0] = text
    return _PARSED[1]


def member_of(row: sqlite3.Row, slot: int, member: int) -> dict:
    """The snapshot member `member` (1-6) of bot guild `slot` (1-7)."""
    for g in guilds_of(row):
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
    """In one transaction (Wave 13 A4a, O-W13-1/4): pay the Wave 12 bank
    sparda.exploit once as category 60 and set it to 0; then, in end_time
    order, roll the merit day to each due mine's end day (S4), mail its
    100280 with the output and the merit (category 60), mark it settled and
    count its merit on that day; roll the day to today; last, settle_boss
    (mail 100250 of a closed boss window). Returns the mails sent.

    A bank payout that lands in a mid-session load pushes only mail_arrived
    (the caller's, for the mails), not 5_2008: the new nobility shows at the
    next login (S8)."""
    pid, now = int(pid), int(now)
    sent = 0
    try:
        conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
        bank = int(_row(conn, pid)["exploit"])
        if bank > 0:
            out = item.grant_prizes(conn, cfg, pid, [(CATEGORY_MERIT, 0, bank)], commit=False)
            conn.execute("UPDATE sparda SET exploit = 0 WHERE player_id = ?", (pid,))
            log.info("sparda bank of player %d paid: %d merit, nobility %s", pid, bank,
                     out["nobility"])
        due = conn.execute("SELECT * FROM sparda_mines WHERE player_id = ? AND settled = 0"
                           " AND end_time <= ? ORDER BY end_time, id", (pid, now)).fetchall()
        for m in due:
            sent += _roll_day(conn, cfg, pid, db.day_key(DAY_HOUR, int(m["end_time"])), now)
            eff = efficiency(cfg, int(m["entry"]))
            name = str(islands(cfg)[int(m["island"])]["name"])
            mail.deliver(conn, cfg, pid, MAIL_MINE,
                         [(int(eff["resource_type"]), int(eff["resource_refer"]),
                           int(m["total_output"])),
                          (CATEGORY_MERIT, 0, int(m["total_exploit"]))],
                         now, body=name, commit=False)
            conn.execute("UPDATE sparda_mines SET settled = 1 WHERE id = ?", (int(m["id"]),))
            credit(conn, pid, int(m["total_exploit"]))
            sent += 1
        sent += _roll_day(conn, cfg, pid, db.day_key(DAY_HOUR, now), now)
        sent += settle_boss(conn, cfg, pid, _row(conn, pid), now)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return sent


# -- daily merit and its ranks (Wave 13 A4a; settled 5, O-W13-4) ---------------------


def credit(conn: sqlite3.Connection, pid: int, amount: int) -> None:
    """merit_today += amount on the current merit day (the caller ran load,
    so the day is rolled; O-W13-4). Never commits."""
    conn.execute("UPDATE sparda SET merit_today = merit_today + ? WHERE player_id = ?",
                 (int(amount), int(pid)))


def _day_end(day: str) -> int:
    """Unix time of the 05:00 that ends merit day `day`."""
    nxt = datetime.fromisoformat(str(day)).date() + timedelta(days=1)
    return int(datetime.combine(nxt, time(DAY_HOUR)).timestamp())


def _roll_day(conn: sqlite3.Connection, cfg: Config, pid: int, target: str, now: int) -> int:
    """Roll merit_day forward to `target` (O-W13-4, S4, M1); returns the
    mails sent. An empty merit_day takes `target`; an earlier one is closed:
    ranked and mailed (100300, 100310) when it had merit, recorded in
    boss["merits"], rank_day/rank_merit set only when it had merit. A day at
    or past `target` stays. Without a season or a snapshot the mails are
    skipped with a WARNING and the day still rolls (S2; runs at login)."""
    row = _row(conn, pid)
    day, merit = str(row["merit_day"]), int(row["merit_today"])
    if day == "":
        conn.execute("UPDATE sparda SET merit_day = ? WHERE player_id = ?", (target, pid))
        return 0
    if day >= target:
        return 0
    sent = 0
    if merit > 0:
        if not str(row["season"]) or not guilds_of(row):
            log.warning("sparda merit day %s of player %d (%d merit) not ranked: no season"
                        " snapshot", _dmy(day), pid, merit)
        else:
            t = day_table(conn, cfg, pid, row, day, merit, _day_end(day))
            g = _own_guild(conn, pid)
            name = str(g["name"]) if g is not None else ""
            mail.deliver(conn, cfg, pid, MAIL_RANK_PLAYER,
                         rank_reward(cfg, RANK_PLAYER, t["self_rank"]), now,
                         body=f"{merit}|{t['self_rank']}", commit=False)
            mail.deliver(conn, cfg, pid, MAIL_RANK_GUILD,
                         rank_reward(cfg, RANK_GUILD, t["guild_rank"]), now,
                         body=f"{name}|{merit}|{t['guild_rank']}", commit=False)
            sent = 2
        conn.execute("UPDATE sparda SET rank_day = ?, rank_merit = ? WHERE player_id = ?",
                     (day, merit, pid))
    save_boss(conn, pid, record_day_merit(boss_of(row), day, merit))
    conn.execute("UPDATE sparda SET merit_day = ?, merit_today = 0 WHERE player_id = ?",
                 (target, pid))
    log.info("sparda merit day %s of player %d closed: %d merit, %d rank mails", _dmy(day),
             pid, merit, sent)
    return sent


def season_of(cfg: Config, name: str) -> Season:
    """The Season whose state-2 start (Monday 09:00) is on ISO date `name`;
    raises when `name` starts no season."""
    monday = datetime.combine(datetime.fromisoformat(str(name)).date(), time())
    start = next(start for st, start, _length in _week_offsets(cfg) if st == STATE_OPEN)
    s = season(cfg, _at(monday, start).timestamp())
    if s.name != str(name):
        raise ValueError(f"no sparda season starts on {_dmy(name)}")
    return s


def bot_day_merit(cfg: Config, row: sqlite3.Row, s: Season, slot: int, member: int,
                  day: str, upto: float) -> int:
    """A snapshot bot member's merit on merit day `day` (O-W13-4): the
    total_exploit of its mines (season `s`'s cycles, O-W12-4) whose end falls
    in that day (db.day_key(5)) and at or before `upto`. Public so tests can
    patch it."""
    slot, member, upto, day = int(slot), int(member), int(upto), str(day)
    f = fix_factor(cfg, sum(int(p) for p in member_of(row, slot, member)["power"]))
    total = 0
    for level in sorted(mine_islands(cfg, OWN_BASE + BASE_STEP * slot)):
        for _c, eff, _start, end in _cycles(cfg, row, s, slot, member, level):
            key = db.day_key(DAY_HOUR, end)
            if end > upto or key > day:
                break
            if key == day:
                total += _scaled(eff["basic_exploit"], f)
    return total


def day_table(conn: sqlite3.Connection, cfg: Config, pid: int, row: sqlite3.Row, day: str,
              own_merit: int, upto: float) -> dict:
    """The ranks of merit day `day` up to `upto` (O-W13-4), from the snapshot
    only (never bots.bot): {"players": [dict(rank, id, name, level, avatar,
    avatar_type, guild_id, guild_name, exploit)], "guilds": [dict(rank, id,
    name, exploit)], "self_rank", "guild_rank"}. Players: the player and the
    bot members with merit > 0, by merit (ties: the player, then bot rank);
    self_rank 0 without merit. Guilds: always all 8, the player's guild
    holding the player's own merit (ties: own guild, then slot; N5)."""
    s = season_of(cfg, str(row["season"]))
    own_merit = int(own_merit)
    g = _own_guild(conn, pid)
    gid, gname = (int(g["id"]), str(g["name"])) if g is not None else (0, "")
    players = []
    if own_merit > 0:
        players.append(((-own_merit, 0, 0), {**player_owner(conn, pid), "guild_id": gid,
                                             "guild_name": gname, "exploit": own_merit}))
    guilds = [((-own_merit, 0, 0), {"id": gid, "name": gname, "exploit": own_merit})]
    for bg in guilds_of(row):
        slot, total = int(bg["slot"]), 0
        for k, member in enumerate(bg["members"], 1):
            merit = int(bot_day_merit(cfg, row, s, slot, k, day, upto))
            total += merit
            if merit > 0:
                players.append(((-merit, 1, int(member["rank"])), {
                    **bot_owner(member), "guild_id": BOT_GUILD_BASE + slot,
                    "guild_name": str(bg["name"]), "exploit": merit}))
        guilds.append(((-total, 1, slot), {"id": BOT_GUILD_BASE + slot,
                                           "name": str(bg["name"]), "exploit": total}))
    players.sort(key=lambda x: x[0])
    guilds.sort(key=lambda x: x[0])
    return {
        "players": [{"rank": n, **d} for n, (_k, d) in enumerate(players, 1)],
        "guilds": [{"rank": n, **d} for n, (_k, d) in enumerate(guilds, 1)],
        "self_rank": next((n for n, (k, _d) in enumerate(players, 1) if k[1] == 0), 0),
        "guild_rank": next(n for n, (k, _d) in enumerate(guilds, 1) if k[1] == 0),
    }


def rank_reward(cfg: Config, rank_type: int, rank: int) -> list[tuple[int, int, int]]:
    """[(59, 0, guild_money), (60, 0, exploit)] x PRIZE_FIX of the sparda_rank
    band (TEXT, cast) of `rank_type` holding `rank` (settled 5); raises when
    no band holds it."""
    rows = _memo(cfg, "rank_rows", lambda: [
        Config._cast_text_row(r) for r in cfg.conn("sparda_rank").execute(
            "SELECT * FROM sparda_rank")])
    for r in rows:
        if int(r["rank_type"]) == int(rank_type) and \
                int(r["high_rank"]) <= int(rank) <= int(r["low_rank"]):
            return [(CATEGORY_GUILD_MONEY, 0, int(r["guild_money"]) * PRIZE_FIX),
                    (CATEGORY_MERIT, 0, int(r["exploit"]) * PRIZE_FIX)]
    raise ValueError(f"sparda_rank has no rank_type {rank_type} band for rank {rank}")


# -- the boss 魔王入侵 (Wave 13 A4b; settled 6-8, O-W13-5..8) -------------------------


@dataclass(frozen=True)
class BossWindow:
    name: str               # ISO date of the boss day (Wednesday or Saturday)
    start: int              # unix, that day 00:00 + the attack minute
    end: int                # unix, that day 00:00 + the end minute


def _boss_calendar(cfg: Config) -> tuple[set[int], int, int]:
    """(ISO weekdays, attack minute, end minute); raises on a malformed value."""
    days = {int(x) for x in _var(cfg, BOSS_WEEKDAYS_KEY).split(",")}
    times = [int(x) for x in _var(cfg, BOSS_TIME_KEY).split(",")]
    if len(times) != 3 or not days <= set(range(1, 8)) or not times[1] < times[2]:
        raise ValueError(f"variables.{BOSS_WEEKDAYS_KEY}/{BOSS_TIME_KEY} are malformed")
    return days, times[1], times[2]


def _boss_window_of(cfg: Config, day) -> BossWindow | None:
    days, attack, end = _boss_calendar(cfg)
    if day.isoweekday() not in days:
        return None
    midnight = datetime.combine(day, time())
    return BossWindow(name=day.isoformat(), start=int(_at(midnight, attack).timestamp()),
                      end=int(_at(midnight, end).timestamp()))


def boss_window(cfg: Config, now: float) -> BossWindow | None:
    """The boss window open at `now` (start <= now < end), or None (O-W13-5).
    Built on datetime/timedelta like _at, not epoch plus minutes (N2)."""
    now = int(now)
    _days, _attack, end = _boss_calendar(cfg)
    today = datetime.fromtimestamp(now).date()
    for back in range(end // 1440 + 1):
        w = _boss_window_of(cfg, today - timedelta(days=back))
        if w is not None and w.start <= now < w.end:
            return w
    return None


def boss_window_named(cfg: Config, name: str) -> BossWindow:
    """The window of boss day `name`; raises when that day is no boss day."""
    w = _boss_window_of(cfg, datetime.fromisoformat(str(name)).date())
    if w is None:
        raise ValueError(f"{_dmy(name)} is not a boss day ({BOSS_WEEKDAYS_KEY})")
    return w


def boss_row(cfg: Config, guild_rank: int) -> dict:
    """The sparda_boss_coming_info row (TEXT, cast) whose rank range holds
    `guild_rank` (settled 7); raises outside every range."""
    rows = _memo(cfg, "boss_rows", lambda: [
        Config._cast_text_row(r) for r in cfg.conn("sparda_boss_coming_info").execute(
            "SELECT * FROM sparda_boss_coming_info")])
    for r in rows:
        if int(r["high_mine_ranking"]) <= int(guild_rank) <= int(r["low_mine_ranking"]):
            return r
    raise ValueError(f"sparda_boss_coming_info has no row for guild rank {guild_rank}")


def tier_rows(cfg: Config) -> list[dict]:
    """The damage tiers of sparda_boss_coming_prize_info (TEXT, cast), by
    damage; bit k of the window's `prize` is row k (settled 8)."""
    return _memo(cfg, "boss_tiers", lambda: sorted(
        (Config._cast_text_row(r) for r in cfg.conn("sparda_boss_coming_prize_info").execute(
            "SELECT * FROM sparda_boss_coming_prize_info")),
        key=lambda r: int(r["damage"])))


def tier_prizes(cfg: Config, guild_rank: int, indices) -> list[tuple[int, int, int]]:
    """The prizes of tiers `indices` at `guild_rank` (O-W13-8), summed per
    (category, refer) in first-seen order. A tier pays what
    GuildBattleBossAwardItem.lua:122-145 draws: the boss row's award_item0 x
    bonus_times as an item, and bonus_times x award_item1 energy."""
    row, tiers = boss_row(cfg, guild_rank), tier_rows(cfg)
    total: dict[tuple[int, int], int] = {}
    for k in indices:
        if not 0 <= int(k) < len(tiers):
            raise ValueError(f"boss tier {k} is outside 0-{len(tiers) - 1}")
        times = int(tiers[int(k)]["bonus_times"])
        for key, amount in (((item.CATEGORY_ITEM, int(row["award_item0"])), times),
                            ((item.CATEGORY_ENERGY, 0), times * int(row["award_item1"]))):
            total[key] = total.get(key, 0) + amount
    return [(c, r, a) for (c, r), a in total.items()]


def boss_of(row: sqlite3.Row) -> dict:
    """The stored boss state of `row` (sparda.boss JSON)."""
    return json.loads(row["boss"] or "{}")


def save_boss(conn: sqlite3.Connection, pid: int, st: dict) -> None:
    """Write the boss state without committing (N7)."""
    conn.execute("UPDATE sparda SET boss = ? WHERE player_id = ?", (json.dumps(st), int(pid)))


def record_day_merit(boss_state: dict, day: str, merit: int) -> dict:
    """Store `merit` as closed day `day` in boss_state["merits"], keeping the
    last BOSS_MERIT_DAYS days (M1). A4a's day roll calls it. Returns the state."""
    merits = dict(boss_state.get("merits", {}))
    merits[str(day)] = int(merit)
    boss_state["merits"] = {d: merits[d] for d in sorted(merits)[-BOSS_MERIT_DAYS:]}
    return boss_state


def open_boss(conn: sqlite3.Connection, cfg: Config, pid: int, row: sqlite3.Row,
              w: BossWindow, now: float) -> dict:
    """The state of window `w`. At the window's first touch the previous
    window is settled (settle_boss) and a new state is written (no commit):
    joined iff the day before the window had merit (O-W13-6, M1), guild_rank
    that day's guild rank by day_table (frozen for the window), else 8."""
    st = boss_of(row)
    if st.get("window") == w.name:
        return st
    settle_boss(conn, cfg, pid, row, now)
    merits = boss_of(_row(conn, pid)).get("merits", {})
    boss_day = datetime.fromisoformat(w.name).date()
    day = (boss_day - timedelta(days=1)).isoformat()
    merit = int(merits.get(day, 0))
    joined = merit > 0
    guild_rank = BOSS_RANK_LAST
    if joined:
        upto = int(datetime.combine(boss_day, time(DAY_HOUR)).timestamp())
        guild_rank = int(day_table(conn, cfg, pid, row, day, merit, upto)["guild_rank"])
    new = {"window": w.name, "joined": joined, "guild_rank": guild_rank, "fights": 0,
           "damage": 0, "prize": 0, "heroes": [], "angels": [], "pending": {}, "mailed": 0,
           "merits": merits}
    save_boss(conn, pid, new)
    log.info("sparda boss window %s for player %d opened: %s, guild rank %d",
             _dmy(w.name), int(pid), "joined" if joined else f"no merit on {_dmy(day)}",
             guild_rank)
    return new


def settle_boss(conn: sqlite3.Connection, cfg: Config, pid: int, row: sqlite3.Row,
                now: float) -> int:
    """Once the stored window ended BOSS_PENDING_GRACE ago and is not mailed:
    drop `pending`, mail 100250 "<guild name>|<damage>" with the tiers reached
    and not claimed (no mail when none), set mailed = 1 (O-W13-8). Never
    commits. Returns the mails sent."""
    st = boss_of(row)
    if not st.get("window") or int(st.get("mailed", 0)):
        return 0
    if int(now) < boss_window_named(cfg, st["window"]).end + BOSS_PENDING_GRACE:
        return 0
    damage, claimed = int(st.get("damage", 0)), int(st.get("prize", 0))
    due = [k for k, t in enumerate(tier_rows(cfg))
           if damage >= int(t["damage"]) and not claimed >> k & 1]
    sent = 0
    if due:
        g = _own_guild(conn, pid)
        name = str(g["name"]) if g is not None else ""
        mail.deliver(conn, cfg, pid, MAIL_BOSS,
                     tier_prizes(cfg, int(st["guild_rank"]), due), int(now),
                     body=f"{name}|{damage}", commit=False)
        sent = 1
    if st.get("pending"):
        log.info("sparda boss window %s for player %d: pending fight dropped unapplied",
                 _dmy(st["window"]), int(pid))
    st["pending"], st["mailed"] = {}, 1
    save_boss(conn, pid, st)
    log.info("sparda boss window %s for player %d settled: damage %d, tiers mailed %s",
             _dmy(st["window"]), int(pid), damage, due)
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
    """The player's row for `now`: made, settled (before the season roll, so
    a day closed in the old season is ranked against the old snapshot, Risk
    5), the season and the day rolled, an expired session without a pending
    fight cleared (with one, PENDING_GRACE after cd).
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
        mails = settle(conn, cfg, pid, now, commit=False)
        row = _row(conn, pid)
        if str(row["season"]) < s.name:
            roll(registry, conn, cfg, pid, row, s, {})
            row = _row(conn, pid)
        today = db.day_key(DAY_HOUR, now)
        if str(row["day"]) != today:
            conn.execute("UPDATE sparda SET day = ?, robs_used = 0, robs_bought = 0"
                         " WHERE player_id = ?", (today, pid))
        session = json.loads(row["session"] or "{}")
        cd = int(session.get("cd", 0))
        if session and (now >= cd + PENDING_GRACE
                        or now >= cd and not session.get("pending")):
            # past the grace an abandoned pending is dropped unapplied (its fight was spent)
            conn.execute("UPDATE sparda SET session = '{}' WHERE player_id = ?", (pid,))
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return _row(conn, pid), s, {"mails": mails}


# -- views (A3b) ---------------------------------------------------------------------


def _uint64(registry: Registry, low: int):
    return registry.message_class("ClientUint64")(H32=DISTRICT, L32=int(low))


def bot_owner(member: dict) -> dict:
    """The owner dict of a snapshot member (id = BOT_OBJ_BASE + rank)."""
    return {"id": bots.BOT_OBJ_BASE + int(member["rank"]), "name": str(member["name"]),
            "avatar": int(member["avatar"]), "avatar_type": int(member["avatar_type"]),
            "level": int(member["level"])}


def player_owner(conn: sqlite3.Connection, pid: int) -> dict:
    """The owner dict of the player."""
    p = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
    return {"id": int(p["id"]), "name": str(p["nickname"]), "avatar": int(p["avatar"]),
            "avatar_type": int(p["avatar_type"]), "level": int(p["level"])}


def own_mine_dict(row: sqlite3.Row) -> dict:
    """A sparda_mines row under the bot-mine dict keys."""
    return {"id": int(row["id"]), "island": int(row["island"]), "entry": int(row["entry"]),
            "start": int(row["start_time"]), "end": int(row["end_time"]),
            "total_output": int(row["total_output"]),
            "total_exploit": int(row["total_exploit"]),
            "fix_factor": float(row["fix_factor"]), "ability": int(row["ability"])}


def land_infos(registry: Registry, conn: sqlite3.Connection, pid: int, row: sqlite3.Row,
               s: Season) -> list:
    """The 8 LandInfo of the room, in base order (O-W12-2)."""
    g = _own_guild(conn, pid)
    names = {BOT_GUILD_BASE + int(x["slot"]): (str(x["name"]), int(x["level"]))
             for x in guilds_of(row)}
    out = []
    for gid, base in bases(conn, pid, row):
        name, level = (str(g["name"]), int(g["level"])) if base == OWN_BASE else names[gid]
        msg = registry.message_class("LandInfo")(match=s.match, name=name, level=level,
                                                 island=base)
        msg.guild_id.CopyFrom(_uint64(registry, gid))
        fill_required(msg)
        out.append(msg)
    return out


def mine_info(registry: Registry, cfg: Config, mine: dict, owner: dict, guild_id: int,
              robbed, now: float):
    """MineInfo of a bot mine (it has a "slot") or an own mine (own_mine_dict)."""
    eff = efficiency(cfg, mine["entry"])
    is_bot = "slot" in mine
    taken = is_bot and int(mine["id"]) in {int(x) for x in robbed}
    rest_output, rest_exploit = int(mine["total_output"]), int(mine["total_exploit"])
    if taken:
        prizes, exploit = loot(cfg, mine)
        rest_output -= prizes[0][2]
        rest_exploit -= exploit
    msg = registry.message_class("MineInfo")(
        id=int(mine["id"]), nickname=str(owner["name"]), avatar=int(owner["avatar"]),
        island=int(mine["island"]), entry=int(mine["entry"]), island_level=int(eff["level"]),
        level=int(owner["level"]), start_time=int(mine["start"]), end_time=int(mine["end"]),
        total_output=int(mine["total_output"]), rest_output=rest_output,
        total_exploit=int(mine["total_exploit"]), rest_exploit=rest_exploit,
        rob_num=1 if taken else 0, hold_num=0,
        can_rob=bool(is_bot and not taken and int(mine["end"]) > int(now)),
        mine_name=str(eff["name"]), action=int(eff["action"]), quality=int(eff["quality"]),
        extra_exploit_factor=0.0, fix_factor=float(mine["fix_factor"]),
        ability=int(mine["ability"]), extra_tech_level=0, real_ability=int(mine["ability"]),
    )
    msg.owner.CopyFrom(_uint64(registry, owner["id"]))
    msg.Guild.CopyFrom(_uint64(registry, guild_id))
    fill_required(msg)
    return msg


def spardaplayer(registry: Registry, owner: dict, guild_id: int):
    """ClientSpardaPlayer of an owner dict (bot_owner / player_owner)."""
    msg = registry.message_class("ClientSpardaPlayer")(
        name=str(owner["name"]), avatar=int(owner["avatar"]),
        avatar_type=int(owner["avatar_type"]), level=int(owner["level"]))
    msg.id.CopyFrom(_uint64(registry, owner["id"]))
    msg.guild_id.CopyFrom(_uint64(registry, guild_id))
    fill_required(msg)
    return msg


def sparda_teams(registry: Registry, cfg: Config, teams: list, powers) -> list:
    """ClientSpardaTeam per non-empty team of snapshot unit rows; army 0-2,
    the angel's entry is its angel_entry, ability the team power."""
    M = registry.message_class
    out = []
    for army, rows in enumerate(teams):
        if not rows:
            continue
        msg = M("ClientSpardaTeam")(army=army, ability=int(powers[army]))
        for u in rows:
            if int(u["type"]) == bots.UNIT_TYPE_ANGEL:
                msg.angel.CopyFrom(M("ClientSpardaAngel")(
                    entry=int(u["entry"]), level=int(u["level"]), star=int(u["star"])))
            else:
                msg.heros.add(entry=int(u["entry"]), level=int(u["level"]), star=int(u["star"]),
                              quality=int(u["quality"]), position=int(u["position"]),
                              model=int(u.get("model", 0)))
        fill_required(msg)
        out.append(msg)
    return out


def own_sparda_teams(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
                     ints) -> list:
    """The player's own defence line-up (21 ints) as ClientSpardaTeam."""
    units = [tournament.own_units(registry, cfg, conn, pid, t)
             for t in tournament.teams_from_units(ints)]
    return sparda_teams(registry, cfg, [_unit_rows(u) for u in units],
                        [int(bots.power(u)) for u in units])


def _parse(registry: Registry, rows: list) -> list:
    cls = registry.message_class("ClientFightUnit")
    return [cls.FromString(base64.b64decode(u["fight"])) for u in rows]


def live_units(registry: Registry, cfg: Config, team: list, army: int) -> list:
    """ClientFightLiveUnit of a defender team at full HP (O-W12-8): heroes at
    SPARDA_DEFENDER_ENERGY[army] of the same, the angel at 1 of 1."""
    energy = [int(x) for x in _var(cfg, DEFENDER_ENERGY_KEY).split(",")][int(army)]
    out = []
    for u in _parse(registry, team):
        e = ANGEL_ENERGY_SHOWN if int(u.type) == bots.UNIT_TYPE_ANGEL else energy
        hp = int(u.unit.max_hp)
        msg = registry.message_class("ClientFightLiveUnit")(
            type=int(u.type), refer=int(u.refer), hp=hp, energy=e, max_hp=hp, max_energy=e)
        fill_required(msg)
        out.append(msg)
    return out


def _guild_member(registry: Registry, conn: sqlite3.Connection, pid: int, now: float):
    """The player as a ClientGuildMember, the fields guild._member fills."""
    p = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
    arena = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (int(pid),)).fetchone()
    counters = guild.daily(conn, int(pid), now)
    msg = registry.message_class("ClientGuildMember")(
        player_id=int(pid), name=str(p["nickname"]), avatar=int(p["avatar"]),
        avatar_type=int(p["avatar_type"]), role=guild.ROLE_PRESIDENT, last_login_time=0,
        level=int(p["level"]), rank=int(arena["rank"]) if arena is not None else 0,
        activity_val=counters["activity"], level_activity_val=counters["energy_activity"],
        arena_activity_val=counters["activity"] - counters["energy_activity"],
        active_reward=counters["active_rewards"])
    fill_required(msg)
    return msg


def guild_base(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
               row: sqlite3.Row, guild_id: int, now: float):
    """ClientGuildBase of the own guild (O-W12-12) or a bot guild (O-W12-2),
    with no buildings and no picnics; None for an unknown id."""
    msg = registry.message_class("ClientGuildBase")()
    g = _own_guild(conn, pid)
    if g is not None and int(g["id"]) == int(guild_id):
        p = conn.execute("SELECT nickname FROM players WHERE id = ?", (int(pid),)).fetchone()
        msg.guild_id, msg.level, msg.exp = int(g["id"]), int(g["level"]), int(g["exp"])
        msg.guild_name, msg.guild_announcement = str(g["name"]), str(g["announcement"])
        msg.president_name = str(p["nickname"])
        msg.member_number, msg.rank = 1, 1
        msg.member_max = int(cfg.guild_level(int(g["level"]))["max_member"])
        msg.is_review, msg.review_lv = int(g["is_review"]), int(g["review_lv"])
        msg.tdy_total_actives = guild.daily(conn, int(pid), now)["guild_activity"]
        msg.member.add().CopyFrom(_guild_member(registry, conn, pid, now))
        fill_required(msg)
        return msg
    bot = next((x for x in guilds_of(row) if BOT_GUILD_BASE + int(x["slot"]) == int(guild_id)),
               None)
    if bot is None:
        return None
    msg.guild_id, msg.level, msg.exp = int(guild_id), int(bot["level"]), 0
    msg.guild_name = msg.president_name = str(bot["name"])
    msg.member_number = len(bot["members"])
    msg.member_max = int(cfg.guild_level(int(bot["level"]))["max_member"])
    msg.rank = int(bot["slot"]) + 1
    for k, m in enumerate(bot["members"]):
        msg.member.add(player_id=bots.BOT_OBJ_BASE + int(m["rank"]), name=str(m["name"]),
                       avatar=int(m["avatar"]), avatar_type=int(m["avatar_type"]),
                       role=guild.ROLE_PRESIDENT if k == 0 else ROLE_MEMBER,
                       level=int(m["level"]), rank=int(m["rank"]),
                       ability=sum(int(x) for x in m["power"]))
    for m in msg.member:
        fill_required(m)
    fill_required(msg)
    return msg


# -- the robbing session and the decision (O-W12-8) -----------------------------------


def session_of(row: sqlite3.Row) -> dict:
    return json.loads(row["session"] or "{}")


def loot(cfg: Config, mine: dict) -> tuple[list, int]:
    """([(resource_type, resource_refer, floor(total_output x seize_scale))],
    floor(total_exploit x seize_scale))."""
    eff = efficiency(cfg, mine["entry"])
    scale = float(eff["seize_scale"])
    return ([(int(eff["resource_type"]), int(eff["resource_refer"]),
              _scaled(mine["total_output"], scale))], _scaled(mine["total_exploit"], scale))


def start_session(row: sqlite3.Row, mine: dict, now: float, cfg: Config) -> dict:
    """A new session on bot mine `mine` (a bot_mine dict), with its loot and
    the member's slot and rank, so 150_2021/2023 never need the mine again."""
    prizes, exploit = loot(cfg, mine)
    return {"mine": int(mine["id"]), "cd": int(now) + _int(cfg, ATTACK_TIME_KEY),
            "fights": _int(cfg, FIGHT_TIMES_INIT_KEY), "army": 0, "dead_heroes": [],
            "dead_angels": [], "pending": {}, "slot": int(mine["slot"]),
            "member": int(mine["member"]),
            "rank": int(member_of(row, mine["slot"], mine["member"])["rank"]),
            "prizes": [list(p) for p in prizes], "exploit": exploit}


def decide(attacker_power: int, defender_power: int) -> bool:
    """The attacker wins iff its power >= the defender team's (a tie is the attacker's)."""
    return int(attacker_power) >= int(defender_power)


def apply_result(session: dict, win: bool, fielded, cfg: Config) -> dict:
    """A copy of `session` after one fight of the 7-int line-up `fielded`
    ([angel, hero x 6]); `pending` is cleared. The fight itself was already
    spent by 150_2021 (O-W12-8), so `fights` only gains the win bonus."""
    out = {**session, "dead_heroes": list(session.get("dead_heroes", [])),
           "dead_angels": list(session.get("dead_angels", [])), "pending": {},
           "fights": int(session["fights"])}
    if win:
        out["army"] = int(session["army"]) + 1
        out["cd"] = int(session["cd"]) + _int(cfg, PILLAGE_ADD_KEY)
        out["fights"] += _int(cfg, FIGHT_TIMES_ADD_KEY)
    else:
        units = [int(x) for x in fielded]
        out["dead_heroes"] += [e for e in units[1:] if e and e not in out["dead_heroes"]]
        if units[0] and units[0] not in out["dead_angels"]:
            out["dead_angels"].append(units[0])
    return out


def rob_done(session: dict, teams: list) -> bool:
    """True once `army` is past the last non-empty defender team."""
    last = max((k for k, t in enumerate(teams) if t), default=-1)
    return int(session["army"]) > last


def own_power(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, units,
              dead: dict) -> tuple[int, list]:
    """(power, fight units) of the fielded 7 ints ([angel, hero x 6]) from
    owned rows, without this session's dead (dead_heroes / dead_angels)."""
    units = [int(x) for x in units]
    dead_heroes = {int(x) for x in dead.get("dead_heroes", [])}
    dead_angels = {int(x) for x in dead.get("dead_angels", [])}
    lineup = {"heros": [0 if e in dead_heroes else e for e in units[1:]],
              "angel": 0 if units[0] in dead_angels else units[0]}
    fight = tournament.own_units(registry, cfg, conn, pid, lineup)
    return int(bots.power(fight)), fight


def defender_team(registry: Registry, row: sqlite3.Row, slot: int, member: int,
                  army: int) -> list:
    """The ClientFightUnits of team `army` (0-2) of a snapshot member, parsed
    from the stored fight bytes (never bots.bot)."""
    return _parse(registry, member_of(row, slot, member)["teams"][int(army)])
