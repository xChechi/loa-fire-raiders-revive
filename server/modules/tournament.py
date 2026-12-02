"""The cross-server tournament core (跨服争霸, function 80000; plan B2 Wave 9 A3).

No handlers live here: tourpoint (B1), tourmaster (B2) and tourboard (B3) call
these helpers. It holds the weekly season clock, the per-player state row, the
point and master ladders with their two season mails, the ids, and the
attempts view.

Season (O-W9-1, local time, every week; states from crossServerArena/
CrossServerDefine.lua:7-20): score match 3 from Monday at the start of
TOUNAMENT_POINT_TIME_RANGE to Thursday at its end; score over 4 until Friday
at the start of TOUNAMENT_MASTER_TIME_RANGE; master 5 until Sunday at its end;
off-season 1 until the next Monday's start. A season is named by the ISO date
of its Monday and the off-season belongs to the season that ends. The client
closes the window on state 2 and opens an empty one on 0 (CrossServerUI.lua:
77-93, 584-589), so neither is ever answered. Times are absolute unix seconds
(MMTools.lua:1100-1121).

State row (`tournament`, one per player): `load` makes it, catches up an older
season's qualification and settlement in that season's own times, resets the
season columns, rolls the daily counters at 05:00 (db.day_key(5)) and runs the
current season's score-end decision and master settlement once each.

Point ladder (O-W9-5): bot r holds floor(BOT_TOP_POINTS_PER_DAY x D x (LADDER
+ 1 - r) / LADDER) points, D = the score match's open time elapsed this season
in days of open hours. `point_rank` is the one source of the player's point
rank: run 24a found that 151_2032.self_rank overwrites the score panel's rank
(docs/dev-loop.md §7 run 24a, outcome 3), so 151_2003 and both boards read it
from here.

Master ladder (O-W9-6): a final point rank inside TOUNAMENT_MASTER_RANK_LIMIT
qualifies (mail 100390, once). Hour coins: one TOUNAMENT_MASTER_HOUR_AWARD
bracket value per HOUR_AWARD_TICK inside the master range, Friday to Sunday
(s00041, Language_cn.lua:4074), credited only by `accrue`. The settlement at
the master end (s00042, :4075) mails 100370 with the rank's
TOUNAMENT_MASTER_ACCOUNT_AWARD drop (every group of the drop, settled 6) and
the body "<rank>|<leftover coins>" (mail_info 100370: 第|名 ... 剩余时点奖励|),
the leftover credited directly (系统已经发放到您身上).

Ids (settled 3): every tournament id is a ClientUint64 {L32, H32}; a bot's L32
is bots.BOT_OBJ_BASE + rank, the player's own is its id, H32 is DISTRICT (the
district QuerySrvInfoRes gave the client, login.py:89).

Teams and the relay (settled 4 and 10, O-W9-3, O-W9-7). A bot opponent of
rank r fields the bots at r, r + 1, r + 2 (r - k past the ladder's bottom).
A line-up is three {"heros": [6 slots], "angel": entry}; each team needs a
hero and an angel and nothing is fielded twice (toparena.py:295-315's rules).
The client's Req carries six hero slots per team with entry 0 in the empty
ones, and levels and fightAbility from its own stale line-up file (run 24a
outcome 1: 1000 per hero, 0 per angel), so only the entries are read and the
units are built from the player's owned rows. The relay sets the player's
current team against the bot's current team by power (bots.power): the
player wins iff its remaining power >= the bot's, the winner keeps max(1,
winner - loser), the loser's team leaves, and it ends when one side has no
team left. Each round is one stored report of fight type 22 (the client
forces CROSS_SERVER_AUTO on the 211_2251 replay, CrossServerFightPanel.lua:
198-212) with the bot team routed so the replay ends the same way. `stats`
is [own, enemy] per round (CrossServerFightRender.lua:255-262): the round
winner's units at hp max(1, round(100 x remaining / team power)) of max_hp
100, the loser's at 0 and died. attacker_team_idx / defender_team_idx are
0-based; no Lua reads them in a live fight (the panel counts its own indexes,
CrossServerFightPanel.lua:143-147).

Codes the handlers refuse with (language.db, opened 02-12-2026; no
Tounament*Res has a status field, so they go in the header through
session.reply_status): 327681 系统内部错误, 327938 钻石不足, 327941 英雄不存在,
327957 未满足此玩法的等级, 328051 跨服争霸比赛未开启, 328457 女神不存在,
331015 达到购买上限, 335093 目标对手不存在, 338024 挑战次数不足, 338030
阵容不合法, 338032 条件未达到,无法购买, 338035 个人跨服积分赛星数宝箱已领取,
338048 玩家未入围大师赛, 338054 请求失败，当前阶段为休赛期, 338056
请求失败，当前阶段为积分赛, 338057 请求失败，积分赛已结束, 338058
请求失败，当前阶段为大师赛, 338059 请求失败，赛季已结束.

Imports (standing rule 14): no login, arena, toparena or tour* module. The
time-zone offset is login's two lines, repeated here.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from google.protobuf import json_format

from server import db
from server.config import Config
from server.modules import angel, bots, drops, fightreport, hero, item, mail, team
from server.modules.shop import refresh_cost
from server.net.registry import Registry
from server.net.server import fill_required

log = logging.getLogger("loa.tournament")

FUNCTION = 80000                # 跨服争霸 (functions.db; FunctionType.lua:174)
# CrossServerDefine.lua:7-20
STATE_SCORE, STATE_SCORE_OVER, STATE_MASTER, STATE_OFF = 3, 4, 5, 1
# Run 24a row (b) "State 5: ladder, clock, opponent, challenge, defence,
# reports (gates B2, B3)": **PASS** (docs/dev-loop.md §7 run 24a, outcome 2:
# "B2 is built (MASTER_PHASE = True)").
MASTER_PHASE = True

DISTRICT = 1                    # settled 3, O-W9-8
TEAMS = 3
HERO_SLOTS = 6
FIGHT_TYPE = 22                 # FightType.CROSS_SERVER_AUTO (type/FightType.lua:37)

DAY_HOUR = 5                    # daily counters roll at 05:00 (db.day_key(5))
DAILY_FIGHTS = 10               # O-W9-2
POINT_STARS = (1, 1, 2, 2, 3, 3)                                # O-W9-3
STAR_BANDS = {3: (1, 666), 2: (667, 1333), 1: (1334, 1998)}     # O-W9-3
POINTS_PER_STAR = 10            # O-W9-4
COINS_PER_STAR = 50             # O-W9-4
BOT_TOP_POINTS_PER_DAY = 300    # O-W9-5
MAX_RANK_FROM = time(21, 0)     # settled 9 (s00027, Language_cn.lua:4060), O-W9-5
MASTER_FACTORS = (0.95, 0.9, 0.8, 0.7)  # O-W9-6 (O-W5-2's rule)
REFRESH_FLOOR = 0.7             # O-W9-6
HOUR_AWARD_TICK = 600           # O-W9-6, settled 8 (s00041)
REPORT_LIMIT = 20               # O-W9-10
MAIL_QUALIFIED = 100390         # 大师赛入围通知 (mail_info, no slot)
MAIL_SETTLED = 100370           # 大师赛奖励通知 (mail_info, body "rank|leftover")

# O-W9-1 weekdays (Monday = 0): the score match Monday to Thursday, the master
# match Friday to Sunday.
SCORE_FIRST_DAY, SCORE_LAST_DAY = 0, 3
MASTER_FIRST_DAY, MASTER_LAST_DAY = 4, 6

POINT_RANGE = "TOUNAMENT_POINT_TIME_RANGE"
MASTER_RANGE = "TOUNAMENT_MASTER_TIME_RANGE"
RANK_LIMIT = "TOUNAMENT_MASTER_RANK_LIMIT"
SCORE_BUY = "TOUNAMENT_SCORE_BUY_CHALLENGE"
MASTER_BUY = "TOUNAMENT_MASTER_BUY_CHALLENGE"
POINT_REFRESH = "TOUNAMENT_POINT_REFRESH"
MASTER_REFRESH = "TOUNAMENT_MASTER_REFRESH"
HOUR_AWARD = "TOUNAMENT_MASTER_HOUR_AWARD"
ACCOUNT_AWARD = "TOUNAMENT_MASTER_ACCOUNT_AWARD"

STATUS_OK = 0
STATUS_INTERNAL = 327681        # 系统内部错误
STATUS_NO_DIAMOND = 327938      # 钻石不足
STATUS_NO_HERO = 327941         # 英雄不存在
STATUS_LEVEL_LOW = 327957       # 未满足此玩法的等级
STATUS_CLOSED = 328051          # 跨服争霸比赛未开启
STATUS_NO_ANGEL = 328457        # 女神不存在
STATUS_BUY_CAP = 331015         # 达到购买上限
STATUS_NO_TARGET = 335093       # 目标对手不存在
STATUS_NO_COUNT = 338024        # 挑战次数不足
STATUS_BAD_LINEUP = 338030      # 阵容不合法
STATUS_NOT_REACHED = 338032     # 条件未达到,无法购买
STATUS_BOX_CLAIMED = 338035     # 个人跨服积分赛星数宝箱已领取
STATUS_NOT_QUALIFIED = 338048   # 玩家未入围大师赛
STATUS_OFF_SEASON = 338054      # 请求失败，当前阶段为休赛期
STATUS_IN_SCORE = 338056        # 请求失败，当前阶段为积分赛
STATUS_SCORE_OVER = 338057      # 请求失败，积分赛已结束
STATUS_IN_MASTER = 338058       # 请求失败，当前阶段为大师赛
STATUS_SEASON_OVER = 338059     # 请求失败，赛季已结束

_default_rng = random.SystemRandom()


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _range(cfg: Config, key: str) -> tuple[time, time]:
    """The (open, close) local times of a "HH:MM,HH:MM" range variable."""
    raw = _var(cfg, key)
    try:
        start, end = (datetime.strptime(x.strip(), "%H:%M").time() for x in raw.split(","))
    except ValueError as exc:
        raise ValueError(f"variables.{key} = {raw!r} is not 'HH:MM,HH:MM'") from exc
    return start, end


def _tiers(cfg: Config, key: str) -> list[tuple[int, int]]:
    """(value, count) pairs of a "value|count,..." variable."""
    out = []
    for part in _var(cfg, key).split(","):
        value, count = part.split("|")
        out.append((int(value), int(count)))
    return out


def _at(day: date, t: time) -> int:
    return int(datetime.combine(day, t).timestamp())


def _dmy(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}-{m}-{y}"


# -- season (O-W9-1) ------------------------------------------------------------


@dataclass(frozen=True)
class Season:
    state: int
    state_end: int          # the end of the current state (season_state_end_time)
    season_id: str          # ISO date of the season's Monday
    start: int              # Monday, score open
    score_end: int          # Thursday, score close
    master_start: int       # Friday, master open
    master_end: int         # Sunday, master close
    next_start: int         # the next Monday, score open


def season(cfg: Config, now: float) -> Season:
    """The season `now` falls in and its state (O-W9-1)."""
    now = int(now)
    p_open, p_close = _range(cfg, POINT_RANGE)
    m_open, m_close = _range(cfg, MASTER_RANGE)
    today = datetime.fromtimestamp(now).date()
    monday = today - timedelta(days=today.weekday() - SCORE_FIRST_DAY)
    if now < _at(monday, p_open):
        monday -= timedelta(days=7)
    start = _at(monday, p_open)
    score_end = _at(monday + timedelta(days=SCORE_LAST_DAY), p_close)
    master_start = _at(monday + timedelta(days=MASTER_FIRST_DAY), m_open)
    master_end = _at(monday + timedelta(days=MASTER_LAST_DAY), m_close)
    next_start = _at(monday + timedelta(days=7), p_open)
    if now < score_end:
        state, end = STATE_SCORE, score_end
    elif not MASTER_PHASE:
        state, end = STATE_OFF, next_start
    elif now < master_start:
        state, end = STATE_SCORE_OVER, master_start
    elif now < master_end:
        state, end = STATE_MASTER, master_end
    else:
        state, end = STATE_OFF, next_start
    return Season(state=state, state_end=end, season_id=monday.isoformat(), start=start,
                  score_end=score_end, master_start=master_start, master_end=master_end,
                  next_start=next_start)


def season_of(cfg: Config, season_id: str) -> Season:
    """The season named by its Monday's ISO date, read at its start."""
    monday = date.fromisoformat(season_id)
    return season(cfg, _at(monday, _range(cfg, POINT_RANGE)[0]))


def fight_open(cfg: Config, s: Season, now: float) -> bool:
    """State 3 or 5 and the local time inside that phase's daily range."""
    if s.state == STATE_SCORE:
        key = POINT_RANGE
    elif s.state == STATE_MASTER and MASTER_PHASE:
        key = MASTER_RANGE
    else:
        return False
    t_open, t_close = _range(cfg, key)
    day = datetime.fromtimestamp(int(now)).date()
    return _at(day, t_open) <= int(now) < _at(day, t_close)


def tz_offset() -> int:
    """The offset login sends (login.py:31-33), settled 2."""
    offset = datetime.now().astimezone().utcoffset()
    return 0 if offset is None else int(offset.total_seconds())


# -- point ladder (O-W9-5) --------------------------------------------------------


def _score_open(cfg: Config, s: Season, now: float) -> tuple[int, int]:
    """(open seconds elapsed in the score match up to now, seconds per open day)."""
    p_open, p_close = _range(cfg, POINT_RANGE)
    first = datetime.fromtimestamp(s.start).date()
    last = datetime.fromtimestamp(s.score_end).date()
    hi_cap = min(int(now), s.score_end)
    total, day = 0, first
    while day <= last:
        lo, hi = max(_at(day, p_open), s.start), min(_at(day, p_close), hi_cap)
        if hi > lo:
            total += hi - lo
        day += timedelta(days=1)
    return total, _at(first, p_close) - _at(first, p_open)


def bot_points(cfg: Config, rank: int, s: Season, now: float) -> int:
    """The points bot `rank` holds at `now` (O-W9-5)."""
    elapsed, day_s = _score_open(cfg, s, now)
    return (BOT_TOP_POINTS_PER_DAY * elapsed * (bots.LADDER + 1 - int(rank))
            // (bots.LADDER * day_s))


def point_rank(cfg: Config, points: int, s: Season, now: float) -> int:
    """The player's point rank: 0 without points, else 1 + the bots holding
    more. The one source for 151_2003.rank and both boards (run 24a)."""
    points = int(points)
    if points <= 0:
        return 0
    # bot_points falls as the rank grows: find the first rank holding <= points.
    lo, hi = 1, bots.LADDER + 1
    while lo < hi:
        mid = (lo + hi) // 2
        if bot_points(cfg, mid, s, now) > points:
            lo = mid + 1
        else:
            hi = mid
    return lo


def update_max_point_rank(
    conn: sqlite3.Connection, cfg: Config, pid: int, points: int, s: Season,
    now: float, commit: bool = False,
) -> int:
    """Store the best non-zero point rank seen from Monday 21:00 (settled 9)
    and return the stored best."""
    row = conn.execute(
        "SELECT max_point_rank FROM tournament WHERE player_id = ?", (int(pid),)
    ).fetchone()
    if row is None:
        raise KeyError(f"tournament has no row for player {pid}")
    best = int(row["max_point_rank"])
    monday = date.fromisoformat(s.season_id)
    if int(now) < _at(monday, MAX_RANK_FROM):
        return best
    rank = point_rank(cfg, points, s, min(int(now), s.score_end))
    if rank and (best == 0 or rank < best):
        best = rank
        conn.execute("UPDATE tournament SET max_point_rank = ? WHERE player_id = ?",
                     (best, int(pid)))
        if commit:
            conn.commit()
    return best


# -- master ladder (O-W9-6) -------------------------------------------------------


def master_enemy_ranks(rank: int) -> list[int]:
    """The default four: floor(rank x f), distinct and above the player."""
    out: list[int] = []
    for f in MASTER_FACTORS:
        e = max(1, int(int(rank) * f))
        if e < int(rank) and e not in out:
            out.append(e)
    return out


def master_refresh_ranks(rank: int, rng: random.Random) -> list[int]:
    """Up to four distinct ranks in [max(1, floor(0.7 x rank)), rank - 1],
    highest first like the default four."""
    pool = list(range(max(1, int(int(rank) * REFRESH_FLOOR)), int(rank)))
    return sorted(rng.sample(pool, min(len(MASTER_FACTORS), len(pool))), reverse=True)


def hour_ticks(cfg: Config, since: float, now: float, s: Season) -> int:
    """HOUR_AWARD_TICK ticks in (since, now] inside the master range, Friday
    to Sunday of season `s`; a tick falls at open + k x tick, k >= 1."""
    m_open, m_close = _range(cfg, MASTER_RANGE)
    day = datetime.fromtimestamp(s.master_start).date()
    last = datetime.fromtimestamp(s.master_end).date()
    total = 0
    while day <= last:
        start = _at(day, m_open)
        lo = max(int(since), start, s.master_start)
        hi = min(int(now), _at(day, m_close), s.master_end)
        if hi > lo:
            total += (hi - start) // HOUR_AWARD_TICK - (lo - start) // HOUR_AWARD_TICK
        day += timedelta(days=1)
    return total


def hour_value(cfg: Config, rank: int) -> int:
    """Coins per tick at `rank` ("value|last rank,...", settled 8); 0 unranked."""
    rank = int(rank)
    if rank <= 0:
        return 0
    for value, last in _tiers(cfg, HOUR_AWARD):
        if rank <= last:
            return value
    return 0


def accrue(
    conn: sqlite3.Connection, cfg: Config, row: sqlite3.Row, now: float, s: Season,
    commit: bool = False,
) -> int:
    """The single owner of hour-coin crediting: the ticks since coins_at at
    the rank held now, credited as category 73; moves coins_at to now and
    returns the amount."""
    pid, now = int(row["player_id"]), int(now)
    amount = hour_ticks(cfg, int(row["coins_at"]), now, s) * hour_value(cfg, int(row["master_rank"]))
    if amount > 0:
        item.grant_prizes(conn, cfg, pid, [(item.CATEGORY_CROSS_RISE_MONEY, 0, amount)],
                          commit=False)
    if now > int(row["coins_at"]):
        conn.execute("UPDATE tournament SET coins_at = ? WHERE player_id = ?", (now, pid))
    if commit:
        conn.commit()
    return amount


def _row(conn: sqlite3.Connection, pid: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM tournament WHERE player_id = ?", (int(pid),)).fetchone()


def decide(
    conn: sqlite3.Connection, cfg: Config, pid: int, s: Season, now: float,
    commit: bool = False,
) -> int:
    """The score-end qualification of season `s`, once: the final point rank
    (at the score end) inside the limit takes that master rank and mail
    100390. Returns the mails sent."""
    row = _row(conn, pid)
    points = int(row["point"])
    update_max_point_rank(conn, cfg, pid, points, s, s.score_end)
    rank = point_rank(cfg, points, s, s.score_end)
    limit = int(float(_var(cfg, RANK_LIMIT)))
    sent = 0
    if MASTER_PHASE and 0 < rank <= limit:
        conn.execute(
            "UPDATE tournament SET master_rank = ?, master_offer = '', coins_at = ?"
            " WHERE player_id = ?", (rank, s.master_start, int(pid)),
        )
        mail.deliver(conn, cfg, int(pid), MAIL_QUALIFIED, [], int(now), commit=False)
        sent = 1
    conn.execute("UPDATE tournament SET decided = 1 WHERE player_id = ?", (int(pid),))
    log.info("tournament %s for player %d: %d points, final rank %d, master rank %d",
             _dmy(s.season_id), int(pid), points, rank, rank if sent else 0)
    if commit:
        conn.commit()
    return sent


def settle(
    conn: sqlite3.Connection, cfg: Config, pid: int, s: Season, now: float,
    rng: random.Random | None = None, commit: bool = False,
) -> int:
    """The master-end settlement of season `s`, once: the leftover hour coins
    (accrue up to the master end), mail 100370 with the rank's drop and the
    body "<rank>|<leftover>". Returns the mails sent."""
    row = _row(conn, pid)
    rank = int(row["master_rank"])
    left = accrue(conn, cfg, row, s.master_end, s)
    drop = next((d for d, last in _tiers(cfg, ACCOUNT_AWARD) if rank <= last), None)
    if drop is None:
        raise ValueError(f"{ACCOUNT_AWARD} has no bracket for master rank {rank}")
    prizes = drops.as_triples(drops.roll(cfg, drop, rng))
    mail.deliver(conn, cfg, int(pid), MAIL_SETTLED, prizes, int(now),
                 body=f"{rank}|{left}", commit=False)
    conn.execute("UPDATE tournament SET settled = 1 WHERE player_id = ?", (int(pid),))
    log.info("tournament %s for player %d settled: master rank %d, drop %d, leftover %d",
             _dmy(s.season_id), int(pid), rank, drop, left)
    if commit:
        conn.commit()
    return 1


def _finish(conn: sqlite3.Connection, cfg: Config, pid: int, s: Season, now: int) -> int:
    """Season `s`'s decision and settlement, each once and only when due."""
    sent = 0
    row = _row(conn, pid)
    if not int(row["decided"]) and now >= s.score_end:
        sent += decide(conn, cfg, pid, s, now)
        row = _row(conn, pid)
    if (MASTER_PHASE and int(row["master_rank"]) and not int(row["settled"])
            and now >= s.master_end):
        sent += settle(conn, cfg, pid, s, now)
    return sent


def load(
    conn: sqlite3.Connection, cfg: Config, pid: int, now: float, commit: bool = True,
) -> tuple[sqlite3.Row, dict]:
    """The player's state row for `now`, made, caught up and rolled.
    Returns (row, {"mails": n}). commit=True commits once and rolls back on
    any failure; commit=False leaves both to the caller's transaction."""
    pid, now = int(pid), int(now)
    s = season(cfg, now)
    today = db.day_key(DAY_HOUR, now)
    mails = 0
    try:
        conn.execute(
            "INSERT OR IGNORE INTO tournament (player_id, season, day, coins_at)"
            " VALUES (?, ?, ?, ?)", (pid, s.season_id, today, now),
        )
        row = _row(conn, pid)
        if str(row["season"]) != s.season_id:
            if row["season"]:
                mails += _finish(conn, cfg, pid, season_of(cfg, str(row["season"])), now)
            conn.execute(
                "UPDATE tournament SET season = ?, point = 0, star = 0, treasures = '000',"
                " enemies = '', max_point_rank = 0, decided = 0, master_rank = 0,"
                " master_offer = '', coins_at = ?, settled = 0 WHERE player_id = ?",
                (s.season_id, now, pid),
            )
            log.info("tournament for player %d: new season %s", pid, _dmy(s.season_id))
        if str(row["day"]) != today:
            conn.execute(
                "UPDATE tournament SET day = ?, fight_used = 0, buy_count = 0,"
                " refresh_count = 0, master_refresh_count = 0 WHERE player_id = ?",
                (today, pid),
            )
        mails += _finish(conn, cfg, pid, s, now)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return _row(conn, pid), {"mails": mails}


# -- ids (settled 3) -----------------------------------------------------------------


def client_id(registry: Registry, rank_or_pid: int, *, bot: bool):
    """The ClientUint64 of a bot rank (bot=True) or of the player's own id."""
    l32 = bots.BOT_OBJ_BASE + int(rank_or_pid) if bot else int(rank_or_pid)
    return registry.message_class("ClientUint64")(H32=DISTRICT, L32=l32)


def parse_id(cid, pid: int | None = None) -> tuple[str, int] | None:
    """("bot", rank) or ("self", pid) of a ClientUint64; None for another
    district, an L32 that is neither, or (with `pid`) another player's id."""
    if int(cid.H32) != DISTRICT:
        return None
    l32 = int(cid.L32)
    if bots.BOT_OBJ_BASE < l32 <= bots.BOT_OBJ_BASE + bots.LADDER:
        return "bot", l32 - bots.BOT_OBJ_BASE
    if 0 < l32 < bots.BOT_OBJ_BASE and (pid is None or l32 == int(pid)):
        return "self", l32
    return None


# -- attempts view (O-W9-2) --------------------------------------------------------


def attempts(cfg: Config, row: sqlite3.Row, s: Season) -> dict:
    """The attempt and price fields every handler reads. The score lists in
    states 3/4, the master lists in 5/1 (the phase's panel; CrossServerUI.lua:
    389-406, EnemyInfoPanel.lua:224-241)."""
    score = s.state in (STATE_SCORE, STATE_SCORE_OVER)
    buy_key = SCORE_BUY if score else MASTER_BUY
    refresh_key, refreshed = ((POINT_REFRESH, int(row["refresh_count"])) if score
                              else (MASTER_REFRESH, int(row["master_refresh_count"])))
    tiers = _tiers(cfg, buy_key)
    if tiers and tiers[-1][1] == 999:
        tiers = tiers[:-1]
    bought = int(row["buy_count"])
    max_fight = DAILY_FIGHTS + bought
    return {
        "max_fight_times": max_fight,
        "can_fight_times": max(0, max_fight - int(row["fight_used"])),
        "max_buy_times": sum(count for _value, count in tiers),
        "buy_times": bought,
        "buy_price": refresh_cost(_var(cfg, buy_key), bought),
        "refresh_price": refresh_cost(_var(cfg, refresh_key), refreshed),
    }


# -- bot teams (O-W9-3) ---------------------------------------------------------------


def bot_team_ranks(rank: int) -> list[int]:
    """The bots.bot ranks behind the three teams of the bot opponent at `rank`."""
    rank = int(rank)
    return [rank + k if rank + k <= bots.LADDER else rank - k for k in range(TEAMS)]


def bot_teams(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
              rank: int, cache: dict) -> list:
    """The three Bots of rank `rank`'s opponent; `cache` (rank -> Bot) is made
    once per request so each bot is built once (risk 6)."""
    out = []
    for r in bot_team_ranks(rank):
        if r not in cache:
            cache[r] = bots.bot(registry, cfg, conn, pid, r)
        out.append(cache[r])
    return out


def _simple_hero(registry: Registry, u):
    msg = registry.message_class("ClientSimpleHero")(
        entry=int(u.refer), level=int(u.level), star=int(u.star), quality=int(u.quality),
        fightAbility=int(u.ability), position=int(u.position), model=int(u.model),
    )
    fill_required(msg)
    return msg


def simple_team(registry: Registry, b):
    """TounamentPlayerTeam of a bot: its type-1 units as heroes, its type-2
    unit as the angel."""
    msg = registry.message_class("TounamentPlayerTeam")()
    for u in b.units:
        if int(u.type) == bots.UNIT_TYPE_HERO:
            msg.heroes.add().CopyFrom(_simple_hero(registry, u))
        elif int(u.type) == bots.UNIT_TYPE_ANGEL:
            msg.angel.angelEntry, msg.angel.level = int(u.refer), int(u.level)
            msg.angel.star, msg.angel.fightAbility = int(u.star), int(u.ability)
    msg.angel.SetInParent()
    fill_required(msg)
    return msg


# -- the player's teams (settled 10) ----------------------------------------------------


def own_units(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
              lineup: dict) -> list:
    """The fielded ClientFightUnits of one team, from owned rows only: heroes
    at slot + 1, the angel at 0 (toparena.py:324-336)."""
    heroes = {int(r["entry"]): r for r in db.heroes_of(conn, pid)}
    angels = {int(r["angel_entry"]): r for r in db.angels_of(conn, pid)}
    out = []
    for slot, e in enumerate(lineup["heros"]):
        if int(e) and int(e) in heroes:
            row = heroes[int(e)]
            out.append(team.build_fight_unit(
                registry, cfg, row, slot + 1, hero.runes_of(conn, row), conn=conn))
    if int(lineup["angel"]) in angels:
        out.append(fightreport.angel_unit(registry, cfg, angels[int(lineup["angel"])]))
    return out


def own_simple_team(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
                    lineup: dict):
    """TounamentPlayerTeam of one of the player's own teams (owned rows; an
    empty or unowned angel is sent as entry 0, never left out)."""
    msg = registry.message_class("TounamentPlayerTeam")()
    for u in own_units(registry, cfg, conn, pid, lineup):
        if int(u.type) != fightreport.UNIT_TYPE_ANGEL:
            msg.heroes.add().CopyFrom(_simple_hero(registry, u))
    msg.angel.angelEntry = msg.angel.level = msg.angel.star = msg.angel.fightAbility = 0
    for row in db.angels_of(conn, pid):
        if int(row["angel_entry"]) == int(lineup["angel"]):
            ca = angel.build_client_angel(registry, cfg, row)
            msg.angel.angelEntry, msg.angel.level = int(ca.angel_entry), int(ca.level)
            msg.angel.star, msg.angel.fightAbility = int(ca.star), int(ca.ability)
    fill_required(msg)
    return msg


def teams_from_req(attacker_teams) -> list[dict]:
    """[{"heros": [6], "angel": e}] from TounamentFightReq.attacker_teams. Only
    entries are read (run 24a: the levels and abilities are stale). A hero at
    a position outside 1-6 or on a taken slot is appended past the six, so
    check_teams refuses the line-up instead of losing the hero."""
    out = []
    for t in attacker_teams:
        slots, extra = [0] * HERO_SLOTS, []
        for h in t.heroes:
            e, pos = int(h.entry), int(h.position)
            if not e:
                continue
            if 1 <= pos <= HERO_SLOTS and not slots[pos - 1]:
                slots[pos - 1] = e
            else:
                extra.append(e)
        out.append({"heros": slots + extra,
                    "angel": int(t.angel.angelEntry) if t.HasField("angel") else 0})
    return out


def teams_from_units(units) -> list[dict]:
    """[{"heros": [6], "angel": e}] x 3 from 151_2021's 21 units: per team the
    angel, then heroes 1-6 (CrossServerDefendPanel.lua:164-181, run 24a)."""
    units = [int(u) for u in units]
    size = HERO_SLOTS + 1
    if len(units) != TEAMS * size:
        raise ValueError(f"{len(units)} defence units, not {TEAMS * size}")
    return [{"heros": units[k * size + 1:(k + 1) * size], "angel": units[k * size]}
            for k in range(TEAMS)]


def check_teams(conn: sqlite3.Connection, pid: int, teams) -> tuple[int, str]:
    """(status, why) of a three-team line-up; (0, '') when valid (settled 10)."""
    if len(teams) != TEAMS:
        return STATUS_BAD_LINEUP, f"{len(teams)} teams, not {TEAMS}"
    heroes = {int(r["entry"]) for r in db.heroes_of(conn, pid)}
    angels = {int(r["angel_entry"]) for r in db.angels_of(conn, pid)}
    seen: set[tuple[int, int]] = set()
    for k, lu in enumerate(teams):
        entries = [int(e) for e in lu["heros"] if int(e)]
        if len(lu["heros"]) > HERO_SLOTS or not entries or not int(lu["angel"]):
            return STATUS_BAD_LINEUP, f"team {k + 1} needs 1-{HERO_SLOTS} heroes and an angel"
        for kind, e in [(1, e) for e in entries] + [(2, int(lu["angel"]))]:
            if (kind, e) in seen:
                return STATUS_BAD_LINEUP, f"{e} fielded twice"
            seen.add((kind, e))
        missing = [e for e in entries if e not in heroes]
        if missing:
            return STATUS_NO_HERO, f"heroes {missing} not owned"
        if int(lu["angel"]) not in angels:
            return STATUS_NO_ANGEL, f"angel {lu['angel']} not owned"
    return STATUS_OK, ""


# -- opponents (O-W9-3, O-W9-6) ------------------------------------------------------


def point_enemies(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
                  rng: random.Random) -> list[dict]:
    """Six score opponents [{"rank", "star", "win": 0}], stars POINT_STARS,
    each lead rank drawn without repetition from its star's band."""
    drawn = {star: rng.sample(range(lo, hi + 1), POINT_STARS.count(star))
             for star, (lo, hi) in STAR_BANDS.items()}
    return [{"rank": drawn[star].pop(0), "star": star, "win": 0} for star in POINT_STARS]


def _strongest(registry: Registry, lead):
    best = max((u for u in lead.units if int(u.type) == bots.UNIT_TYPE_HERO),
               key=lambda u: int(u.ability))
    return _simple_hero(registry, best)


def enemy_info(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
               enemy: dict, cache: dict):
    """TounamentEnemyInfo of a stored score opponent {"rank", "star", "win"}."""
    team_bots = bot_teams(registry, cfg, conn, pid, int(enemy["rank"]), cache)
    lead = team_bots[0]
    msg = registry.message_class("TounamentEnemyInfo")(
        name=lead.nickname, level=lead.level, star=int(enemy["star"]),
        ability=sum(b.power for b in team_bots), win=bool(enemy["win"]), district_name="",
    )
    msg.id.CopyFrom(client_id(registry, int(enemy["rank"]), bot=True))
    msg.hero.CopyFrom(_strongest(registry, lead))
    fill_required(msg)
    return msg


def master_enemy_info(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
                      rank: int, cache: dict):
    """TounamentMasterEnemyInfo of the bot holding master rank `rank`."""
    team_bots = bot_teams(registry, cfg, conn, pid, int(rank), cache)
    lead = team_bots[0]
    msg = registry.message_class("TounamentMasterEnemyInfo")(
        name=lead.nickname, level=lead.level, rank=int(rank),
        ability=sum(b.power for b in team_bots), district_name="",
    )
    msg.id.CopyFrom(client_id(registry, int(rank), bot=True))
    msg.hero.CopyFrom(_strongest(registry, lead))
    fill_required(msg)
    return msg


# -- the relay fight (O-W9-7) --------------------------------------------------------


@dataclass
class Relay:
    final_result: int       # 1 iff the bot's third team fell
    results: list           # ClientFightResultOfTurn per round
    rounds: str             # JSON for tournament_records.rounds


def _stats(registry: Registry, units, hp: int):
    msg = registry.message_class("ClientFightTeamStats")()
    for u in units:
        msg.stats.add(entry=int(u.refer), type=int(u.type), position=int(u.position),
                      hp=int(hp), max_hp=100, died=hp == 0)
    return msg


def relay(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
          player_row: sqlite3.Row, teams: list[dict], bots_: list, rng: random.Random,
          now: float) -> Relay:
    """Three player teams against three bot teams, one at a time (O-W9-7).
    Stores one report per round through fightreport.save; never commits."""
    M = registry.message_class
    own = [own_units(registry, cfg, conn, pid, t) for t in teams]
    own_power = [bots.power(units) for units in own]
    bot_power = [int(b.power) for b in bots_]
    lead = bots_[0]
    i = j = 0
    p_rem, b_rem = own_power[0], bot_power[0]
    results, rounds = [], []
    while i < len(own) and j < len(bots_):
        won = 1 if p_rem >= b_rem else 0
        att = M("ClientFightTeamBase")(
            id=int(player_row["id"]), level=int(player_row["level"]),
            name=str(player_row["nickname"]), avatar=int(player_row["avatar"]),
            avatar_type=int(player_row["avatar_type"]), fightAbility=int(p_rem),
        )
        for u in own[i]:
            att.units.add().CopyFrom(u)
        dfd = M("ClientFightTeamBase")(
            id=0, level=lead.level, name=lead.nickname, avatar=lead.avatar,
            avatar_type=lead.avatar_type, fightAbility=int(b_rem),
        )
        for u in bots.routed(bots_[j], bots.ROUT_WIN if won else bots.ROUT_LOSS):
            dfd.units.add().CopyFrom(u)
        score = 3 if won else 0
        rid = fightreport.save(registry, conn, pid, FIGHT_TYPE, att, [dfd], won, score,
                               rng, int(now))
        res = M("ClientFightResultOfTurn")(
            reporter_id=float(rid), attacker_team_idx=i, defender_team_idx=j,
            fight_result=won, score=score,
        )
        if won:
            after = max(1, p_rem - b_rem)
            hp = max(1, round(100 * after / max(1, own_power[i])))
            res.stats.add().CopyFrom(_stats(registry, own[i], hp))
            res.stats.add().CopyFrom(_stats(registry, bots_[j].units, 0))
        else:
            after = max(1, b_rem - p_rem)
            hp = max(1, round(100 * after / max(1, bot_power[j])))
            res.stats.add().CopyFrom(_stats(registry, own[i], 0))
            res.stats.add().CopyFrom(_stats(registry, bots_[j].units, hp))
        fill_required(res)
        results.append(res)
        rounds.append({"reporter": rid, "attacker_index": i, "defender_index": j,
                       "fight_result": won})
        if won:
            p_rem, j = after, j + 1
            b_rem = bot_power[j] if j < len(bots_) else 0
        else:
            b_rem, i = after, i + 1
            p_rem = own_power[i] if i < len(own) else 0
    return Relay(final_result=1 if j >= len(bots_) else 0, results=results,
                 rounds=json.dumps(rounds))


# -- record teams and board rows -----------------------------------------------------


def teams_to_json(simple_teams) -> str:
    """tournament_records.attacker_teams / defender_teams: every field kept."""
    return json.dumps([json_format.MessageToDict(t, preserving_proto_field_name=True)
                       for t in simple_teams])


def teams_from_json(registry: Registry, s: str) -> list:
    """The TounamentPlayerTeams teams_to_json stored."""
    cls = registry.message_class("TounamentPlayerTeam")
    return [json_format.ParseDict(d, cls()) for d in json.loads(s)]


def board_row(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
              rank: int, cache: dict, points: int | None = None):
    """One rank-board row of the bot opponent at `rank`: a
    TounamentPointRankRes.Player with `points`, or with points None a
    TounamentMasterRankRes.Player with change 0. One `cache` per request."""
    team_bots = bot_teams(registry, cfg, conn, pid, int(rank), cache)
    lead = team_bots[0]
    name = "TounamentMasterRankRes.Player" if points is None else "TounamentPointRankRes.Player"
    msg = registry.message_class(name)(
        name=lead.nickname, level=lead.level, avatar=lead.avatar,
        avatar_type=lead.avatar_type, ability=sum(b.power for b in team_bots),
        district_name="",
    )
    if points is None:
        msg.change = 0
    else:
        msg.points = int(points)
    msg.id.CopyFrom(client_id(registry, int(rank), bot=True))
    fill_required(msg)
    return msg
