"""The peak cross-server PvP core (巅峰跨服赛, function 90080; plan B2 Wave 11 A3).

No handlers live here: magicgroup (B1), magicko (B2), magicmorale (B3) and
the 5_2039 poll (B5) call these helpers. It owns the weekly calendar, the
per-player `magic` row, the edition snapshot in `magic_editions`, the bout
model and the settlement mails.

Run 26a (docs/dev-loop.md §7, 03-12-2026), rows (b)-(d):
(b) PASS: My Schedule rows "14:30, 14:40, 14:50, 15:00, 15:10 (seconds of
    the day read as HH:MM, settled 3)".
(c) PASS: "The packet float shows drop 902100's three groups from
    prizeEntries[1].refer"; `153_2005` carries "21 ints" = "angel then
    heroes 1-6 per team"; "screen_index is global (the bottom half adds
    8/4/2/1)".
(d) "O-W11-6 as planned, no fallback. player1/2 as uint64 compares equal to
    the player's id (buttons shown); 153_2023 {owner, final true} decodes
    with the bot's id. The state-6 final report {4, 0} draws."

Calendar (O-W11-1, settled 1-3). Weekly, the event on Saturday; edition E is
named by the ISO date of its Saturday. MAGIC_SCHEDULE's eight local times
(05:00 sign-up start, 14:00 group prep, 14:30 group, 18:00 knock-out prep,
20:00 knock-out, 21:00 final prep, 21:30 final, 22:00 end of display) give
[Sun E-6 05:00, Sat E 14:00) state 0, then 1, 2, 3, 4, 5, 6 on Saturday and
99 from Sat E 22:00 until the next Sunday 05:00. After 6 the client expects 0
(CrossServerPVPUICtrl.lua:482-489), so state 99 belongs to the next edition.
Times on the wire are seconds of the local day (MMTools.lua:228-247).

Entrants (O-W11-2). Always MAGIC_MIN_PLAYER_NUM 128: the joined player
(entrant 0, rank 0) plus bots whose lead ranks are spread over the ladder
(lead_ranks); each bot fields the three bots of tournament.bot_team_ranks.
Formation (the first load at or after 14:00) snapshots every entrant once
into magic_editions.entrants (name, level, avatar, power per team and the
three teams' unit rows), so no view or report re-reads bots.bot. The fight
bytes of a unit (base64 ClientFightUnit) are kept only for the 32 bot
qualifiers, whose units a knock-out report replays; the others are dropped
to keep the row small. Groups: the entrants shuffled by
random.Random(f"{arena_seed}:{edition}") into 8 groups of 16; a 15-round
round-robin (circle method), round k at 14:30 + k x MAGIC_GROUP_INTERVAL.

Bot strength (O-W18-14, run 32 row 13). Stock bots are built at the player's
level from random stock heroes, so their team power scatters far more than
bots.scale's 0.8-1.05 over ranks 1000-1997 (level 72: per team 6,354-13,870,
rank 1000's total above rank 1997's in run 32) and does not follow the
player's real strength; a level-72 account in the middle of that field came
59th of 128. Default: when the player joined, fit_bots cuts each bot's team k
to at most cap = max(the player's team k x bots.scale(rank), FIT_FLOOR 0.8 x
the median natural bot team power of this edition's field). O-W21-4: a
weaker bot is raised toward the cap, to min(cap, FIT_RAISE_MAX 2.0 x its
natural power; the owner's choice), so the field follows the player both
ways (FIT_RAISE_MAX 1.0 is the O-W18-14 cut-only field). An even or strong
account meets bots of its own strength (26 stronger, scale > 1 above rank
~1200); the floor keeps a weak account from being carried. Measured at
level 72 (real stock bots, 100 seeds, 11-12-2026), by the player's team
power as a share of the field median: 1 % 0, 50 % 0, 80 % 8, 100 % 69,
150 % 69 qualify (cut-only 1.0: 150 % 100, the rest the same; the bout is
decided by power alone, and a raised bot stays at or below the cap, below
the player wherever scale < 1). The knock-out reads the player's live line-up but
never above the team power frozen in entrants[0] at form, so a line-up
stripped for the formation and refilled after it gains nothing. The report
header shows that stored (capped) power, the one the match was decided on
(O-W19-10). Alternative:
scale every bot's total to the player's total x scale(rank), keeping the
bot's own team shape (80 of 100 for an even account, 28 of 100 for a
32k/41k/50k account, so it was not taken).

Bouts (O-W11-3). A match is three bouts, team k against team k. Side A (the
lower group slot, the lower bracket position) wins a bout iff P_A' >= P_B';
the winner keeps max(1, min(n, (2n(P_w'-P_l') + P_w') // (2 P_w'))) of its n
heroes, the loser kills n - alive. Bout score (MAGIC_GROUP_SCORE "5,0,1,1"):
winner 5 + alive, loser 0 + kills. A team with no owned unit (n = 0) loses
its bout and kills nothing. Ladders order by score desc, total power desc,
entrant index; the global top 32 qualify.

Settlement (O-W11-7, O-W11-9). Group mail 101500 ("<group rank>",
MAGIC_GROUP_RANK_PRIZE bracket) once at the first load >= 18:00; playoff
mail 101600 ("<rank>") / 101610 / 101620 with MAGIC_PLAYOFF_RANK_PRIZE once
at the first load >= 21:30, and the top-4 store discount until the next
edition's 22:00. Only a joined player is mailed. An older edition is caught
up in its own times before the row moves to the new one; prev_edition and
prev_join are kept only when the old edition is Season.prev.

Knock-out (O-W11-4, O-W11-5). The 32 qualifiers are shuffled with the
edition seed into positions 0-31; round k pairs (2i, 2i+1) of the previous
round's winners at 20:00 + k x MAGIC_ELIMINATION_INTERVAL, the final at
21:30. Rounds resolve lazily at the first load at or after their time, with
the player's line-up and morale read at that moment, and are never
re-resolved. Morale: bonus(d) is marginal over MAGIC_MORALE_PROP for the side
with more morale; bots hold 0. A lost round k gives final_rank = the round's
field size (32, 16, 8, 4); the final 2 or 1. Own knock-out matches save three
reports each; bot-vs-bot matches store the outcome only (reports 0).

Views. Every view and report reads the stored edition (the entrant snapshot,
own_matches and ko), never bots.bot. ClientMagicTeam lists are exactly 21
entries (three teams of angel + six hero slots, empty slots all zero; the
clash panel indexes defender_team with no nil check). An angel's entry is
its angel_info.entry (cfg.angel_by_star, settled 11). Dead, rest_hp,
kill_num and damage follow the bout: the winner keeps its `alive` strongest
heroes; each side deals the other's consumed power (the loser's power; the
winner's, capped at the loser's) split by ability share, remainder to the
strongest; kills go one each to heroes in ability order. table_id of a
group record is its round number 1-15. Red packets (O-W11-6): every bot
qualifier carries PACKETS_PER_INSPIRE x BOT_INSPIRES in catalog 1, the bot
finalists as many in catalog 2, the player 5 x inspires; one grab per owner
per catalog ("<catalog>:<owner>" in magic.grabbed).

Auto-inspire (O-W20-10, h13048 "Auto Inspire will raise Morale to max
before each round (Stops automatically when Diamonds run out)"). While
magic.auto_inspire is 1, the first load in states 3-5 of a player still in
buys inspires at inspire_price until morale reaches the cap or the next
price exceeds the diamonds, before the due rounds resolve; morale is kept
for the edition, so later rounds find nothing to buy. load reports the
inspires bought as "inspired".

Auto sign-up (vip_info 20280, h13066 rule 2 "players active within 3 days
... are signed up automatically using the previous day's lineup"). The
client sends nothing for it, so the server does it: a load in state 0 of a
player not yet in, who was in the previous edition (prev_join), whose VIP
has 20280 = 1 (VIP 16; the rules text's "VIP 6" is not the table's) and
whose stored line-up still passes check_lineup, signs up with that line-up.
"Active" is the load itself: the login and the 5_2039 poll load such a
player during sign-up (wants_load), the peak screens load anyone.

Imports (standing rule 14): only db, drops, mail, bots, fightreport and
tournament of the server modules. No login, arena, toparena, memory or tour*
handler module.
"""

from __future__ import annotations

import base64
import json
import logging
import random
import sqlite3
import statistics
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from fractions import Fraction
from types import SimpleNamespace

from server import db
from server.config import Config
from server.modules import bots, drops, fightreport, mail, tournament
from server.net.registry import Registry
from server.net.server import Session, fill_required

log = logging.getLogger("loa.magic")

FUNCTION = 90080                # 巅峰跨服赛 (functions.db, level 60)
# settled 1 (CrossServerPVPUICtrl.lua:412-415, 447-449)
(STATE_SIGNUP, STATE_GROUP_PREP, STATE_GROUP, STATE_KO_PREP, STATE_KO,
 STATE_FINAL_PREP, STATE_FINAL, STATE_OFF) = 0, 1, 2, 3, 4, 5, 6, 99

EVENT_WEEKDAY = 5               # O-W11-1: Saturday (Monday = 0)
FIGHT_TYPE = 32                 # FightType.CROSS_PVP (type/FightType.lua:47)
CATALOG_KO, CATALOG_FINAL = 1, 2    # CrossServerPVPUICtrl.lua:304-311
BOT_INSPIRES = 1                # O-W11-6: a bot carrier holds one inspire's packets
LEAD_LO = bots.LADDER // 2      # O-W17-8: the peak bots spread from rank 1000, not 1
FIT_FLOOR = 0.8                 # O-W18-14: no bot team is cut below 0.8 x the field median
FIT_RAISE_MAX = 2.0  # O-W21-4: a weaker bot rises toward the cap, at most 2.0 x
# its natural power (the owner's choice, 11-12-2026; the plan's default was 1.3, the top
# of TOUNAMENT_ARENA_ABILITY); 1.0 = the O-W18-14 cut-only field
GROUP_FAST_INTERVAL = 5         # h13066: 5 minutes a round past 20 rounds
FAST_ROUNDS = 20                # h13066
MAIL_GROUP, MAIL_KO, MAIL_SECOND, MAIL_CHAMPION = 101500, 101600, 101610, 101620
# MAGIC_PLAYOFF_INSPIRE field 4 (packets per inspire); packets_rest has no
# cfg, so the stock value is copied here and pinned by a test.
PACKETS_PER_INSPIRE = 5
MAGIC_SEASON_PUSH = (153, 2026)     # MagicSeasonRes (FunctionType.lua:1005-1008)
AUTO_SIGNUP_VIP_ENTRY = 20280   # vip_info 跨服巅峰赛自动报名: 1 from VIP 16
DISTRICT = tournament.DISTRICT

# language.db codes (verified read-only 03-12-2026); no Magic*Res has a
# status field, so the handlers send them in the header.
STATUS_OK = 0
STATUS_INTERNAL = 327681        # 系统内部错误
STATUS_NO_DIAMOND = 327938      # 钻石不足
STATUS_NO_HERO = 327941         # 英雄不存在
STATUS_NOT_ENOUGH_ITEMS = 327942    # 没有足够道具
STATUS_VIP_LOW = 327951         # VIP等级不足
STATUS_LEVEL_LOW = 327957       # 未满足此玩法的等级
STATUS_OWN_PACKET = 327986      # 不可以打开自己发的红包
STATUS_NO_ANGEL = 328457        # 女神不存在
STATUS_EXPIRED = 331022         # 战报已过期
STATUS_NO_SIGNUP = 338126       # 跨服巅峰赛不可以报名
STATUS_BAD_LINEUP = 338127      # 无效的报名阵容
STATUS_KO_CLOSED = 338128       # 淘汰赛未开启
STATUS_NOT_JOINED = 338129      # 未加入比赛
STATUS_PACKET_TAKEN = 338130    # 跨服巅峰赛红包已经领取过
STATUS_NO_PACKET = 338131       # 跨服巅峰赛没有红包可以领取
STATUS_NO_FIGHT = 338132        # 跨服巅峰赛没有战斗
STATUS_MORALE_FULL = 338133     # 玩家士气已达上限
STATUS_NOT_IN_KO = 338134       # 未进入淘汰赛
STATUS_OFF_SEASON = 338136      # 当前处于休赛期
MAX_ZEROS = 3                   # CSPVPMineDefence.lua:246-261

# variables.db (settled 2, 4, 5, 8), read fail-loud
SCHEDULE_KEY = "MAGIC_SCHEDULE"
GROUP_INTERVAL_KEY = "MAGIC_GROUP_INTERVAL"
KO_INTERVAL_KEY = "MAGIC_ELIMINATION_INTERVAL"
GROUP_NUM_KEY = "MAGIC_GROUP_NUM"
ENTRANTS_KEY = "MAGIC_MIN_PLAYER_NUM"
PLAYOFF_KEY = "MAGIC_PLAYOFF_PLAYER_NUM"
GROUP_SCORE_KEY = "MAGIC_GROUP_SCORE"
GROUP_PRIZE_KEY = "MAGIC_GROUP_RANK_PRIZE"
PLAYOFF_PRIZE_KEY = "MAGIC_PLAYOFF_RANK_PRIZE"
INSPIRE_KEY = "MAGIC_PLAYOFF_INSPIRE"
INSPIRE_COST_KEY = "MAGIC_PLAYOFF_INSPIRE_COST"
MORALE_PROP_KEY = "MAGIC_MORALE_PROP"
STORE_DISCOUNT_KEY = "MAGIC_STORE_DISCOUNT"
DISCOUNT_TIMES_KEY = "MAGIC_DISCOUNT_LIMIT_TIMES"
AUTO_INSPIRE_VIP_KEY = "AUTO_INSPIRE_VIP"

STATES = (STATE_SIGNUP, STATE_GROUP_PREP, STATE_GROUP, STATE_KO_PREP, STATE_KO,
          STATE_FINAL_PREP, STATE_FINAL)

_default_rng = random.SystemRandom()


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _ints(cfg: Config, key: str) -> list[int]:
    return [int(x) for x in _var(cfg, key).split(",")]


def _int(cfg: Config, key: str) -> int:
    return int(float(_var(cfg, key)))


def _tiers(cfg: Config, key: str) -> list[tuple[int, int]]:
    """(value, bound) pairs of a "value|bound,..." variable."""
    out = []
    for part in _var(cfg, key).split(","):
        value, bound = part.split("|")
        out.append((int(value), int(bound)))
    return out


def _at(day: date, t: time) -> int:
    return int(datetime.combine(day, t).timestamp())


# -- calendar (O-W11-1) -------------------------------------------------------------


@dataclass(frozen=True)
class Season:
    state: int
    state_end: int          # the next boundary
    edition: str            # ISO Saturday of the current or upcoming edition
    prev: str               # the edition before
    times: tuple            # 8 unix times: Sun E-6 sign-up start, then Sat E 14:00 .. 22:00


def _schedule(cfg: Config) -> list[time]:
    raw = _var(cfg, SCHEDULE_KEY)
    try:
        out = [datetime.strptime(x.strip(), "%H:%M").time() for x in raw.split(",")]
    except ValueError as exc:
        raise ValueError(f"variables.{SCHEDULE_KEY} = {raw!r} is not 'HH:MM,...'") from exc
    if len(out) != 8:
        raise ValueError(f"variables.{SCHEDULE_KEY} = {raw!r} has {len(out)} times, not 8")
    return out


def _times(cfg: Config, saturday: date) -> tuple:
    sched = _schedule(cfg)
    return (_at(saturday - timedelta(days=6), sched[0]),
            *(_at(saturday, t) for t in sched[1:]))


def season(cfg: Config, now: float) -> Season:
    """The edition `now` belongs to and its state (O-W11-1)."""
    now = int(now)
    today = datetime.fromtimestamp(now).date()
    sat = today + timedelta(days=(EVENT_WEEKDAY - today.weekday()) % 7)
    times = _times(cfg, sat)
    if now >= times[7]:
        sat += timedelta(days=7)
        times = _times(cfg, sat)
    if now < times[0]:
        state, end = STATE_OFF, times[0]
    else:
        k = next(i for i in range(1, 8) if now < times[i])
        state, end = STATES[k - 1], times[k]
    return Season(state=state, state_end=end, edition=sat.isoformat(),
                  prev=(sat - timedelta(days=7)).isoformat(), times=times)


def season_of(cfg: Config, edition: str) -> Season:
    """The edition named by its Saturday's ISO date, read at its sign-up start."""
    sat = date.fromisoformat(edition)
    return season(cfg, _times(cfg, sat)[0])


def seconds_of_day(ts: float) -> int:
    """Local hh*3600 + mm*60 + ss (settled 3)."""
    dt = datetime.fromtimestamp(int(ts))
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def group_round_times(cfg: Config, s: Season) -> list[int]:
    """The unix times of the group rounds (GROUP_NUM - 1 of them)."""
    rounds = _int(cfg, GROUP_NUM_KEY) - 1
    step = _int(cfg, GROUP_INTERVAL_KEY) if rounds <= FAST_ROUNDS else GROUP_FAST_INTERVAL
    out = [s.times[2] + k * step * 60 for k in range(rounds)]
    if out[-1] >= s.times[3]:
        raise ValueError(f"group round {rounds} at {out[-1]} is past the group end {s.times[3]}")
    return out


def ko_round_times(cfg: Config, s: Season) -> tuple[list[int], int]:
    """([round 0..3 times], the final's time): MAGIC_ELIMINATION_INTERVAL from
    the knock-out start; the final at the schedule's final time."""
    n, rounds = _int(cfg, PLAYOFF_KEY), 0
    while n > 2:
        n, rounds = n // 2, rounds + 1
    step = _int(cfg, KO_INTERVAL_KEY)
    out = [s.times[4] + k * step * 60 for k in range(rounds)]
    if out[-1] >= s.times[5]:
        raise ValueError(f"knock-out round {rounds - 1} at {out[-1]} is past {s.times[5]}")
    return out, s.times[6]


# -- entrants and groups (O-W11-2) -----------------------------------------------------


def lead_ranks(n: int) -> list[int]:
    """The lead ranks of n bot entrants (O-W17-8):
    LEAD_LO + k x (LADDER - TEAMS - LEAD_LO) // (n - 1), so 1000..1997."""
    if n <= 1:
        return [LEAD_LO] * n
    return [LEAD_LO + k * (bots.LADDER - tournament.TEAMS - LEAD_LO) // (n - 1)
            for k in range(n)]


def round_robin(n: int) -> list[list[tuple[int, int]]]:
    """n - 1 rounds of n / 2 pairs (a < b), circle method: everyone meets once."""
    arr, out = list(range(n)), []
    for _ in range(n - 1):
        out.append([tuple(sorted((arr[i], arr[n - 1 - i]))) for i in range(n // 2)])
        arr = [arr[0], arr[-1], *arr[1:-1]]
    return out


def edition_rng(arena_seed: int, edition: str) -> random.Random:
    return random.Random(f"{int(arena_seed)}:{edition}")


def make_groups(arena_seed: int, edition: str, n: int, size: int) -> list[list[int]]:
    """The n entrant indexes shuffled by the edition seed into groups of `size`."""
    if n % size:
        raise ValueError(f"{n} entrants do not split into groups of {size}")
    order = list(range(n))
    edition_rng(arena_seed, edition).shuffle(order)
    return [order[g * size:(g + 1) * size] for g in range(n // size)]


def _hero_count(team: list) -> int:
    return sum(1 for u in team if int(u["type"]) == bots.UNIT_TYPE_HERO)


def _unit_rows(units) -> list[dict]:
    """Snapshot rows of fight units: the angel first, then the heroes by position."""
    ordered = sorted(units, key=lambda u: (int(u.type) != bots.UNIT_TYPE_ANGEL, int(u.position)))
    return [{"entry": int(u.refer), "star": int(u.star), "level": int(u.level),
             "quality": int(u.quality), "type": int(u.type), "power": int(u.ability),
             "position": int(u.position), "model": int(u.model),
             "fight": base64.b64encode(u.SerializeToString()).decode()}
            for u in ordered]


def _teams(lineup_json: str) -> list[dict]:
    ints = json.loads(lineup_json) if lineup_json else [0] * (tournament.TEAMS * 7)
    return tournament.teams_from_units(ints)


def _entrant(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
             rank: int, cache: dict, teams: list | None = None) -> dict:
    """One entrant's snapshot: rank 0 is the player with `teams` (owned units
    only, so an unowned unit leaves its slot empty), else the bot opponent
    of that lead rank (its three bots built once through `cache`)."""
    if int(rank) == 0:
        p = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
        units = [tournament.own_units(registry, cfg, conn, pid, t) for t in teams]
        head = {"name": str(p["nickname"]), "level": int(p["level"]),
                "avatar": int(p["avatar"]), "avatar_type": int(p["avatar_type"])}
    else:
        team_bots = tournament.bot_teams(registry, cfg, conn, pid, int(rank), cache)
        units = [b.units for b in team_bots]
        lead = team_bots[0]
        head = {"name": lead.nickname, "level": int(lead.level), "avatar": int(lead.avatar),
                "avatar_type": int(lead.avatar_type)}
    # O-W20-11: the unit rows sum exactly to the team power
    return {"rank": int(rank), **head, "power": [int(bots.power(u)) for u in units],
            "teams": [_rows_to(_unit_rows(u), int(bots.power(u))) for u in units]}


def owner_of(entrant: dict, pid: int) -> int:
    """The uint32 owner id of an entrant (settled 9)."""
    r = int(entrant["rank"])
    return int(pid) if r == 0 else bots.BOT_OBJ_BASE + r


def _scaled_rows(registry: Registry, team: list, f: float) -> list[dict]:
    """A team's unit rows with power and fight stats x f (bots.routed)."""
    out = []
    for row, u in zip(team, _parse_units(registry, team)):
        scaled = bots.routed(SimpleNamespace(units=(u,)), f)[0]
        scaled.ability = round(int(row["power"]) * f)
        out.append({**row, "power": int(scaled.ability),
                    "fight": base64.b64encode(scaled.SerializeToString()).decode()})
    return out


def fit_bots(registry: Registry, cfg: Config, entrants: list) -> list:
    """O-W18-14: entrant 0 is the player; a bot's team k keeps its own power
    unless it exceeds the cap max(the player's team k x bots.scale(rank),
    FIT_FLOOR x the median bot team power of this field), where it is cut
    to the cap (unit rows and fight stats cut alike). O-W21-4: a team below
    the cap is raised to min(cap, round(natural x FIT_RAISE_MAX)) the same
    way; a team of power 0 is kept. Measured qualify rates at level 72: 1 %
    0, 50 % 0, 80 % 8, 100 % 69, 150 % 69 of 100 seeds. Returns new entrants."""
    me = entrants[0]
    out = [me]
    floor = round(FIT_FLOOR * statistics.median(
        int(p) for e in entrants[1:] for p in e["power"])) if len(entrants) > 1 else 0
    for e in entrants[1:]:
        s = bots.scale(cfg, int(e["rank"]))
        power, teams = [], []
        for k, team in enumerate(e["teams"]):
            natural = int(e["power"][k])
            cap = max(round(int(me["power"][k]) * s), floor)
            if natural <= cap:
                target = min(cap, round(natural * FIT_RAISE_MAX)) if natural else 0
                if target > natural:
                    power.append(target)
                    teams.append(_rows_to(_scaled_rows(registry, team, target / natural), target))
                else:
                    power.append(natural)
                    teams.append(team)
            else:
                power.append(cap)
                teams.append(_rows_to(_scaled_rows(registry, team, cap / natural), cap))
        out.append({**e, "power": power, "teams": teams})
    return out


# -- the bout model (O-W11-3) ----------------------------------------------------------


def bout(p_a, p_b, n_a: int, n_b: int) -> dict:
    """One bout: {a_won, alive (the winner's), a_score, b_score}. Powers may be
    Fractions (morale). A side with no hero loses; a tie goes to A."""
    if n_a == 0:
        a_won = False
    elif n_b == 0:
        a_won = True
    else:
        a_won = p_a >= p_b
    p_w, p_l, n = (p_a, p_b, n_a) if a_won else (p_b, p_a, n_b)
    if n == 0 or p_w <= 0:
        alive = 0 if n == 0 else 1
    else:
        alive = max(1, min(n, int((2 * n * (p_w - p_l) + p_w) // (2 * p_w))))
    win, lose, _per_alive, _per_kill = _GROUP_SCORE
    w_score, l_score = win + alive, lose + (n - alive)
    return {"a_won": a_won, "alive": alive,
            "a_score": w_score if a_won else l_score,
            "b_score": l_score if a_won else w_score}


# MAGIC_GROUP_SCORE "5,0,1,1" (win, loss, per alive, per kill), checked
# against variables.db by score_rule(); bout() is pure so it reads this copy.
_GROUP_SCORE = (5, 0, 1, 1)


def score_rule(cfg: Config) -> tuple:
    """MAGIC_GROUP_SCORE; raises when the stock value differs from the copy
    bout() uses (the per-alive and per-kill weights are 1 in the formula)."""
    got = tuple(_ints(cfg, GROUP_SCORE_KEY))
    if got != _GROUP_SCORE:
        raise ValueError(f"variables.{GROUP_SCORE_KEY} = {got}, bout() assumes {_GROUP_SCORE}")
    return got


def match(powers_a, powers_b, counts_a, counts_b, bonus_a=0, bonus_b=0) -> dict:
    """Three bouts, team k against team k; P' = P x (1 + bonus). Won at >= 2
    bouts; the score is the sum of the side's bout scores."""
    out = []
    for k in range(tournament.TEAMS):
        pa = Fraction(int(powers_a[k])) * (1 + Fraction(bonus_a))
        pb = Fraction(int(powers_b[k])) * (1 + Fraction(bonus_b))
        b = bout(pa, pb, int(counts_a[k]), int(counts_b[k]))
        b.update(p_a=int(powers_a[k]), p_b=int(powers_b[k]),
                 n_a=int(counts_a[k]), n_b=int(counts_b[k]))
        out.append(b)
    a_wins = sum(1 for b in out if b["a_won"])
    return {"a_won": a_wins >= 2, "a_wins": a_wins, "b_wins": len(out) - a_wins,
            "a_score": sum(b["a_score"] for b in out),
            "b_score": sum(b["b_score"] for b in out), "bouts": out}


def _counts(entrant: dict) -> list[int]:
    return [_hero_count(t) for t in entrant["teams"]]


def group_matches(entrants: list, groups: list) -> list[list[tuple]]:
    """Per round (0-based), every group's pairs: (group, a, b, match), a the
    entrant at the lower group slot."""
    rr = round_robin(len(groups[0]))
    out = []
    for pairs in rr:
        rnd = []
        for g, members in enumerate(groups):
            for sa, sb in pairs:
                a, b = members[sa], members[sb]
                ea, eb = entrants[a], entrants[b]
                rnd.append((g, a, b, match(ea["power"], eb["power"], _counts(ea), _counts(eb))))
        out.append(rnd)
    return out


def group_scores(entrants: list, groups: list, rounds: int, matches=None) -> list[int]:
    """Each entrant's group score after the first `rounds` rounds."""
    matches = matches if matches is not None else group_matches(entrants, groups)
    scores = [0] * len(entrants)
    for rnd in matches[:rounds]:
        for _g, a, b, m in rnd:
            scores[a] += m["a_score"]
            scores[b] += m["b_score"]
    return scores


def ladder(entrants: list, scores: list, members) -> list[int]:
    """`members` ordered by score desc, total power desc, entrant index."""
    return sorted(members, key=lambda i: (-scores[i], -sum(entrants[i]["power"]), i))


def group_rank(entrants: list, groups: list, scores: list, idx: int) -> int:
    """The 1-based rank of entrant `idx` in its group."""
    members = next(g for g in groups if idx in g)
    return ladder(entrants, scores, members).index(idx) + 1


def global_order(entrants: list, scores: list) -> list[int]:
    return ladder(entrants, scores, range(len(entrants)))


def qualifiers(entrants: list, groups: list, playoff: int = 32) -> list[int]:
    """The global top `playoff` after the whole group stage (O-W11-3)."""
    scores = group_scores(entrants, groups, len(groups[0]) - 1)
    return global_order(entrants, scores)[:playoff]


# -- formation ---------------------------------------------------------------------


def _fight_units(team: list) -> list:
    return [base64.b64decode(u["fight"]) for u in team]


def _parse_units(registry: Registry, team: list) -> list:
    cls = registry.message_class("ClientFightUnit")
    return [cls.FromString(b) for b in _fight_units(team)]


def _team_base(registry: Registry, entrant: dict, pid: int, power: int, units):
    base = registry.message_class("ClientFightTeamBase")(
        id=int(pid) if int(entrant["rank"]) == 0 else 0, level=int(entrant["level"]),
        name=str(entrant["name"]), avatar=int(entrant["avatar"]),
        avatar_type=int(entrant["avatar_type"]), fightAbility=int(power),
    )
    for u in units:
        base.units.add().CopyFrom(u)
    return base


def save_bouts(registry: Registry, conn: sqlite3.Connection, pid: int, me: dict, opp: dict,
               my_teams: list, opp_teams: list, bouts_: list, self_a: bool, when: int,
               rng: random.Random) -> list[int]:
    """Three reports of fight type 32, the player always the attacker: own
    units, then the opponent's units routed so the replay ends the same way
    (tournament.relay's pattern). An empty own team is saved with no units.
    Never commits."""
    out = []
    for k, b in enumerate(bouts_):
        won = b["a_won"] if self_a else not b["a_won"]
        score = b["a_score"] if self_a else b["b_score"]
        mine = _parse_units(registry, my_teams[k])
        theirs = bots.routed(SimpleNamespace(units=tuple(_parse_units(registry, opp_teams[k]))),
                             bots.ROUT_WIN if won else bots.ROUT_LOSS)
        att = _team_base(registry, me, pid, int(me["power"][k]), mine)
        dfd = _team_base(registry, opp, pid, int(opp["power"][k]), theirs)
        out.append(fightreport.save(registry, conn, pid, FIGHT_TYPE, att, [dfd],
                                    1 if won else 0, int(score), rng, int(when)))
    return out


def _rows_to(team: list, target: int) -> list[dict]:
    """A team's unit rows with "power" scaled up or down so they sum to
    `target` exactly (remainder to the largest fractions, then row order;
    O-W20-11); rows that already sum to `target`, or sum to 0, are returned
    as they are. Fight bytes are kept."""
    total = sum(int(u["power"]) for u in team)
    if total == int(target) or total == 0:
        return team
    shares = [int(u["power"]) * int(target) // total for u in team]
    rest = int(target) - sum(shares)
    order = sorted(range(len(team)),
                   key=lambda i: (-(int(team[i]["power"]) * int(target) % total), i))
    for i in order[:rest]:
        shares[i] += 1
    return [{**u, "power": s} for u, s in zip(team, shares)]


def _strip(entrant: dict) -> dict:
    return {**entrant, "teams": [[{k: v for k, v in u.items() if k != "fight"} for u in t]
                                 for t in entrant["teams"]]}


def form(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
         row: sqlite3.Row, s: Season, rng: random.Random | None = None) -> sqlite3.Row:
    """Build and store edition `s.edition` for the player (never commits):
    the entrant snapshot, the groups, the bracket, and for a joined player
    the 15 group matches with their 45 reports."""
    t0 = _time.perf_counter()
    rng = rng or _default_rng
    pid = int(pid)
    score_rule(cfg)
    joined = bool(int(row["joined"]))
    total, size = _int(cfg, ENTRANTS_KEY), _int(cfg, GROUP_NUM_KEY)
    playoff = _int(cfg, PLAYOFF_KEY)
    seed = int(conn.execute("SELECT arena_seed FROM players WHERE id = ?",
                            (pid,)).fetchone()["arena_seed"])
    cache: dict = {}
    entrants = []
    if joined:
        entrants.append(_entrant(registry, cfg, conn, pid, 0, cache,
                                 teams=_teams(row["signed"] or row["lineup"])))
    for r in lead_ranks(total - len(entrants)):
        entrants.append(_entrant(registry, cfg, conn, pid, r, cache))
    if joined:
        entrants = fit_bots(registry, cfg, entrants)
    groups = make_groups(seed, s.edition, len(entrants), size)
    matches = group_matches(entrants, groups)
    scores = group_scores(entrants, groups, len(matches), matches)
    quals = global_order(entrants, scores)[:playoff]
    bracket = list(quals)
    edition_rng(seed, s.edition + ":ko").shuffle(bracket)

    own, my_rank = [], 0
    if joined:
        times = group_round_times(cfg, s)
        me = entrants[0]
        for r, rnd in enumerate(matches):
            g, a, b, m = next(x for x in rnd if 0 in (x[1], x[2]))
            self_a = a == 0
            opp_idx = b if self_a else a
            opp = entrants[opp_idx]
            rids = save_bouts(registry, conn, pid, me, opp, me["teams"], opp["teams"],
                              m["bouts"], self_a, times[r], rng)
            own.append({"round": r + 1, "opp": opp_idx, "self_a": self_a,
                        "won": m["a_won"] if self_a else not m["a_won"],
                        "bouts": m["bouts"], "reports": rids})
        my_rank = group_rank(entrants, groups, scores, 0)
    keep = {i for i in quals if int(entrants[i]["rank"]) != 0}
    stored = [e if i in keep else _strip(e) for i, e in enumerate(entrants)]
    conn.execute(
        "INSERT INTO magic_editions (player_id, edition, entrants, groups, own_matches, ko,"
        " group_rank, final_rank) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
        (pid, s.edition, json.dumps(stored), json.dumps(groups), json.dumps(own),
         json.dumps({"bracket": bracket, "rounds": [], "matches": [], "own": []}), my_rank),
    )
    log.info("magic %s for player %d formed: %d entrants, joined %s, group rank %d, %.0f ms",
             tournament._dmy(s.edition), pid, len(entrants), joined, my_rank,
             (_time.perf_counter() - t0) * 1000)
    return _ed(conn, pid, s.edition)


# -- prizes (O-W11-7, O-W11-9) ---------------------------------------------------------


def _bracket_drop(cfg: Config, key: str, rank: int) -> int:
    for drop, bound in _tiers(cfg, key):
        if int(rank) <= bound:
            return drop
    raise ValueError(f"variables.{key} has no bracket for rank {rank}")


def group_prize_drop(cfg: Config, rank: int) -> int:
    """The first bound >= rank (CSPVPGroupMatch.lua:262-286)."""
    return _bracket_drop(cfg, GROUP_PRIZE_KEY, rank)


def playoff_prize_drop(cfg: Config, rank: int) -> int:
    return _bracket_drop(cfg, PLAYOFF_PRIZE_KEY, rank)


def discount_for(cfg: Config, final_rank: int) -> tuple[int, int] | None:
    """(buys, percent) for the champion, runner-up and semifinal losers (O-W11-9)."""
    slot = {1: 0, 2: 1, 4: 2}.get(int(final_rank))
    if slot is None:
        return None
    return _ints(cfg, DISCOUNT_TIMES_KEY)[slot], _ints(cfg, STORE_DISCOUNT_KEY)[slot]


def settle_group(conn: sqlite3.Connection, cfg: Config, pid: int, rank: int, now: float,
                 rng: random.Random | None = None) -> int:
    """Mail 101500 "<group rank>" with the bracket's drop; never commits."""
    prizes = drops.as_triples(drops.roll(cfg, group_prize_drop(cfg, rank), rng))
    mail.deliver(conn, cfg, int(pid), MAIL_GROUP, prizes, int(now), body=str(int(rank)),
                 commit=False)
    return 1


def settle_playoff(conn: sqlite3.Connection, cfg: Config, pid: int, final_rank: int,
                   now: float, rng: random.Random | None = None) -> int:
    """The playoff mail by final rank (0: none); never commits."""
    rank = int(final_rank)
    if rank <= 0:
        return 0
    entry = {1: MAIL_CHAMPION, 2: MAIL_SECOND}.get(rank, MAIL_KO)
    prizes = drops.as_triples(drops.roll(cfg, playoff_prize_drop(cfg, rank), rng))
    mail.deliver(conn, cfg, int(pid), entry, prizes, int(now),
                 body="" if entry != MAIL_KO else str(rank), commit=False)
    return 1


# -- rows (load) -----------------------------------------------------------------------


def _row(conn: sqlite3.Connection, pid: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM magic WHERE player_id = ?", (int(pid),)).fetchone()


def _ed(conn: sqlite3.Connection, pid: int, edition: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM magic_editions WHERE player_id = ? AND edition = ?",
                        (int(pid), str(edition))).fetchone()


def edition_row(conn: sqlite3.Connection, pid: int, edition: str) -> sqlite3.Row | None:
    """The player's stored row of `edition` (e.g. row["prev_edition"]), or None."""
    return _ed(conn, pid, edition)


def _auto_inspire(conn: sqlite3.Connection, cfg: Config, pid: int) -> int:
    """O-W20-10: buy inspires at inspire_price until morale reaches the cap
    or the next price exceeds the diamonds. Returns the inspires bought;
    never commits."""
    row = _row(conn, pid)
    cap, step = morale_max(cfg), morale_step(cfg)
    morale, n = int(row["morale"]), 0
    diamond = int(conn.execute("SELECT diamond FROM players WHERE id = ?",
                               (int(pid),)).fetchone()[0])
    while morale < cap:
        price = inspire_price(cfg, morale)
        if diamond < price:
            break
        db.spend(conn, pid, diamond=price, commit=False)
        diamond -= price
        morale = min(cap, morale + step)
        n += 1
    if n:
        conn.execute("UPDATE magic SET morale = ?, inspires = inspires + ? WHERE player_id = ?",
                     (morale, n, int(pid)))
        log.info("magic auto-inspire for player %d: %d inspires, morale %d, %d diamonds left",
                 int(pid), n, morale, diamond)
    return n


def _auto_sign_up(conn: sqlite3.Connection, cfg: Config, pid: int, s: Season) -> bool:
    """Auto sign-up (module docstring). Never commits."""
    row = _row(conn, pid)
    if int(row["joined"]) or not int(row["prev_join"]) or not row["lineup"]:
        return False
    vip = int(conn.execute("SELECT vip FROM players WHERE id = ?", (int(pid),)).fetchone()[0])
    if cfg.vip_value(AUTO_SIGNUP_VIP_ENTRY, vip) != "1":
        return False
    lineup = json.loads(row["lineup"])
    status, why = check_lineup(conn, pid, lineup)
    if status:
        log.info("magic auto sign-up for player %d skipped: line-up refused %d (%s)",
                 int(pid), status, why)
        return False
    conn.execute("UPDATE magic SET joined = 1 WHERE player_id = ?", (int(pid),))
    log.info("magic player %d signed up automatically for %s (VIP %d): %s", int(pid),
             tournament._dmy(s.edition), vip, lineup)
    return True


def wants_load(cfg: Config, row: sqlite3.Row, now: float) -> bool:
    """Whether the login and the 5_2039 poll load this magic row: a joined
    player, and during sign-up a player of the previous edition (auto
    sign-up)."""
    if int(row["joined"]):
        return True
    return bool(int(row["prev_join"])) and season(cfg, now).state == STATE_SIGNUP


def _advance(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, s: Season,
             when: int, now: int, catch_up: bool, acc: dict | None = None) -> int:
    """Edition `s` up to `when`: freeze and form at 14:00, the group mail at
    18:00, auto-inspire (O-W20-10, counted in acc["inspired"]), the bracket,
    the playoff mail and discount at 21:30. A caught-up edition is settled
    only for a joined player. Returns mails sent."""
    row = _row(conn, pid)
    joined = bool(int(row["joined"]))
    if catch_up and not joined:
        return 0
    sent = 0
    ed = _ed(conn, pid, s.edition)
    if when >= s.times[1]:
        if joined and not row["signed"]:
            conn.execute("UPDATE magic SET signed = lineup WHERE player_id = ?", (pid,))
            row = _row(conn, pid)
        if ed is None:
            ed = form(registry, conn, cfg, pid, row, s)
    if ed is None:
        return 0
    if (not catch_up and int(row["auto_inspire"]) == 1
            and season(cfg, now).state in (STATE_KO_PREP, STATE_KO, STATE_FINAL_PREP)
            and still_in(ed, pid, now)):
        n = _auto_inspire(conn, cfg, pid)
        if acc is not None:
            acc["inspired"] = acc.get("inspired", 0) + n
        row = _row(conn, pid)
    if when >= s.times[4]:
        ed = resolve_ko(registry, conn, cfg, pid, row, ed, when)
    if joined and when >= s.times[3] and not int(row["group_mailed"]):
        sent += settle_group(conn, cfg, pid, int(ed["group_rank"]), now)
        conn.execute("UPDATE magic SET group_mailed = 1 WHERE player_id = ?", (pid,))
    if joined and when >= s.times[6] and not int(row["ko_mailed"]):
        rank = int(ed["final_rank"])
        sent += settle_playoff(conn, cfg, pid, rank, now)
        offer = discount_for(cfg, rank)
        if offer is not None:
            until = _at(date.fromisoformat(s.edition) + timedelta(days=7), _schedule(cfg)[7])
            conn.execute("UPDATE magic SET discount_left = ?, discount_pct = ?,"
                         " discount_until = ? WHERE player_id = ?", (*offer, until, pid))
        conn.execute("UPDATE magic SET ko_mailed = 1 WHERE player_id = ?", (pid,))
    return sent


def load(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, now: float,
         commit: bool = True) -> tuple[sqlite3.Row, sqlite3.Row | None, dict]:
    """The player's row for `now`, made, caught up and settled. Returns (row,
    the current edition's row or None before formation, {"mails": n,
    "inspired": inspires bought by auto-inspire}).
    commit=True commits once and rolls back on any failure; commit=False
    leaves both to the caller's transaction."""
    pid, now = int(pid), int(now)
    s = season(cfg, now)
    mails, acc = 0, {"inspired": 0}
    try:
        conn.execute("INSERT OR IGNORE INTO magic (player_id, edition) VALUES (?, ?)",
                     (pid, s.edition))
        row = _row(conn, pid)
        old = str(row["edition"])
        if old > s.edition:                         # the clock moved back: leave the row
            if commit:
                conn.commit()
            return row, _ed(conn, pid, s.edition), {"mails": 0, "inspired": 0}
        if old < s.edition:
            if old:
                o = season_of(cfg, old)
                mails += _advance(registry, conn, cfg, pid, o, o.times[7], now, catch_up=True)
                row = _row(conn, pid)
            keep = old == s.prev
            conn.execute(
                "UPDATE magic SET edition = ?, prev_edition = ?, prev_join = ?, joined = 0,"
                " morale = 0, inspires = 0, grabbed = '[]', signed = '', group_mailed = 0,"
                " ko_mailed = 0 WHERE player_id = ?",
                (s.edition, old if keep else "", int(row["joined"]) if keep else 0, pid),
            )
            log.info("magic for player %d: edition %s (prev %s, joined %d)", pid,
                     tournament._dmy(s.edition), tournament._dmy(old) if keep and old else "-",
                     int(row["joined"]) if keep else 0)
        if s.state == STATE_SIGNUP:
            _auto_sign_up(conn, cfg, pid, s)
        mails += _advance(registry, conn, cfg, pid, s, now, now, catch_up=False, acc=acc)
        row = _row(conn, pid)
        if int(row["discount_until"]) and now >= int(row["discount_until"]):
            conn.execute("UPDATE magic SET discount_left = 0, discount_pct = 100,"
                         " discount_until = 0 WHERE player_id = ?", (pid,))
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return _row(conn, pid), _ed(conn, pid, s.edition), {"mails": mails,
                                                        "inspired": acc["inspired"]}


# -- morale (O-W11-5) ------------------------------------------------------------------


def _inspire(cfg: Config) -> list[int]:
    """MAGIC_PLAYOFF_INSPIRE: cap, step, packet drop, packets per inspire, ..."""
    return _ints(cfg, INSPIRE_KEY)


def morale_max(cfg: Config) -> int:
    return _inspire(cfg)[0]


def morale_step(cfg: Config) -> int:
    return _inspire(cfg)[1]


def packet_drop(cfg: Config) -> int:
    return _inspire(cfg)[2]


def morale_bonus(cfg: Config, d: int) -> Fraction:
    """The power bonus of a morale lead d, marginal over MAGIC_MORALE_PROP."""
    tiers = json.loads(_var(cfg, MORALE_PROP_KEY))
    total, prev, d = Fraction(0), 0, int(d)
    for bound, rate in tiers:
        if d <= prev:
            break
        total += (min(d, int(bound)) - prev) * Fraction(str(rate))
        prev = int(bound)
    return total


def inspire_price(cfg: Config, morale: int) -> int:
    """The first MAGIC_PLAYOFF_INSPIRE_COST tier whose bound > morale; 0 at the cap."""
    morale = int(morale)
    if morale >= morale_max(cfg):
        return 0
    for price, bound in _tiers(cfg, INSPIRE_COST_KEY):
        if bound > morale:
            return price
    raise ValueError(f"variables.{INSPIRE_COST_KEY} has no tier above morale {morale}")


def _bonuses(cfg: Config, ma: int, mb: int) -> tuple[Fraction, Fraction]:
    bonus = morale_bonus(cfg, abs(int(ma) - int(mb)))
    return (bonus, Fraction(0)) if ma > mb else (Fraction(0), bonus if mb > ma else Fraction(0))


# -- the knock-out (O-W11-4) ---------------------------------------------------------


def _self_index(entrants: list) -> int | None:
    return 0 if entrants and int(entrants[0]["rank"]) == 0 else None


def resolve_ko(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
               row: sqlite3.Row, ed: sqlite3.Row, now: float, commit: bool = False,
               rng: random.Random | None = None) -> sqlite3.Row:
    """Resolve the due knock-out rounds and the final of edition `ed` with the
    player's line-up and morale in `row` now; a resolved round is never
    re-resolved. Saves the player's reports, stores winners and final_rank.
    commit=True commits once and rolls back on any failure; commit=False
    leaves both to the caller's transaction."""
    try:
        out = _resolve_ko(registry, conn, cfg, pid, row, ed, now, rng)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    return out


def _resolve_ko(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
                row: sqlite3.Row, ed: sqlite3.Row, now: float,
                rng: random.Random | None) -> sqlite3.Row:
    pid, now = int(pid), int(now)
    rng = rng or _default_rng
    s = season_of(cfg, str(ed["edition"]))
    rounds_t, final_t = ko_round_times(cfg, s)
    ko = json.loads(ed["ko"])
    if not ko.get("bracket"):
        return ed
    ko.setdefault("rounds", [])
    ko.setdefault("matches", [])
    ko.setdefault("own", [])
    entrants = json.loads(ed["entrants"])
    final_rank = int(ed["final_rank"])
    live: dict = {}

    def side(idx: int):
        """(entrant, teams, power, morale) of an entrant at resolution time."""
        e = entrants[idx]
        if int(e["rank"]) != 0:
            return e, e["teams"], e["power"], 0
        if "me" not in live:
            now_me = _entrant(registry, cfg, conn, pid, 0, {},
                              teams=_teams(row["lineup"] or row["signed"]))
            # O-W18-14: never above the power the bots were fitted to at form;
            # a capped team's unit rows are cut to sum to that power (run 35)
            power = [min(int(p), int(f)) for p, f in zip(now_me["power"], e["power"])]
            teams = [_rows_to(t, f) if int(p) > f else t
                     for t, p, f in zip(now_me["teams"], now_me["power"], power)]
            live["me"] = {**now_me, "power": power, "teams": teams}
        me = live["me"]
        return me, me["teams"], me["power"], int(row["morale"])

    def play(a: int, b: int, when: int) -> dict:
        ea, ta, pa, ma = side(a)
        eb, tb, pb, mb = side(b)
        ba, bb = _bonuses(cfg, ma, mb)
        m = match(pa, pb, [_hero_count(t) for t in ta], [_hero_count(t) for t in tb], ba, bb)
        rec = {"a": a, "b": b, "a_won": m["a_won"], "a_wins": m["a_wins"],
               "b_wins": m["b_wins"], "bouts": m["bouts"], "morale": [ma, mb], "time": when}
        me = _self_index(entrants)
        if me in (a, b):
            self_a = a == me
            mine, opp = (ea, eb) if self_a else (eb, ea)
            rec["reports"] = save_bouts(registry, conn, pid, mine, opp, mine["teams"],
                                        opp["teams"], m["bouts"], self_a, when, rng)
            rec["units"] = _strip(mine)["teams"]
            rec["power"] = list(mine["power"])
        return rec

    changed = False
    while len(ko["rounds"]) < len(rounds_t) and now >= rounds_t[len(ko["rounds"])]:
        k = len(ko["rounds"])
        field = ko["bracket"] if k == 0 else ko["rounds"][k - 1]
        recs = [play(field[i], field[i + 1], rounds_t[k]) for i in range(0, len(field), 2)]
        for i, r in enumerate(recs):
            if 0 in (r["a"], r["b"]) and _self_index(entrants) == 0:
                ko["own"].append([k, i])
                if (r["a"] == 0) != r["a_won"]:
                    final_rank = len(field)
        ko["rounds"].append([r["a"] if r["a_won"] else r["b"] for r in recs])
        ko["matches"].append(recs)
        changed = True
    if (len(ko["rounds"]) == len(rounds_t) and "final" not in ko and now >= final_t):
        a, b = ko["rounds"][-1]
        r = play(a, b, final_t)
        ko["final"] = r
        if 0 in (a, b) and _self_index(entrants) == 0:
            ko["own"].append([len(rounds_t), 0])
            final_rank = 1 if (r["a"] == 0) == r["a_won"] else 2
        changed = True
    if not changed:
        return ed
    conn.execute("UPDATE magic_editions SET ko = ?, final_rank = ? WHERE player_id = ?"
                 " AND edition = ?", (json.dumps(ko), final_rank, pid, str(ed["edition"])))
    log.info("magic %s for player %d: %d knock-out rounds, final %s, final rank %d",
             tournament._dmy(str(ed["edition"])), pid, len(ko["rounds"]),
             "played" if "final" in ko else "due", final_rank)
    return _ed(conn, pid, str(ed["edition"]))


def qualified(ed: sqlite3.Row, pid: int) -> bool:
    """The player `pid` is one of edition `ed`'s 32 qualifiers."""
    if int(ed["player_id"]) != int(pid):
        return False
    entrants = json.loads(ed["entrants"])
    return _self_index(entrants) == 0 and 0 in json.loads(ed["ko"]).get("bracket", [])


def still_in(ed: sqlite3.Row, pid: int, now: float) -> bool:
    """Qualified and not knocked out by `now` (a lost round or the final)."""
    if not qualified(ed, pid):
        return False
    ko = json.loads(ed["ko"])
    for k, recs in enumerate(ko.get("matches", [])):
        for r in recs:
            if 0 in (r["a"], r["b"]) and int(r["time"]) <= int(now):
                if (r["a"] == 0) != r["a_won"]:
                    return False
    f = ko.get("final")
    if f and 0 in (f["a"], f["b"]) and int(f["time"]) <= int(now):
        return (f["a"] == 0) == f["a_won"]
    return True


def packet_carriers(ed: sqlite3.Row, catalog: int) -> set[int]:
    """The bot owners carrying packets in a catalog (O-W11-6): 1 = the bot
    qualifiers, 2 = the bot finalists (once known). Never the player."""
    entrants = json.loads(ed["entrants"])
    ko = json.loads(ed["ko"])
    if int(catalog) == CATALOG_KO:
        field = ko.get("bracket", [])
    elif int(catalog) == CATALOG_FINAL:
        rounds = ko.get("rounds", [])
        field = rounds[-1] if rounds and len(rounds[-1]) == 2 else []
    else:
        return set()
    return {bots.BOT_OBJ_BASE + int(entrants[i]["rank"]) for i in field
            if int(entrants[i]["rank"]) != 0}


def _packets_total(row: sqlite3.Row | None, ed: sqlite3.Row, owner: int, catalog: int,
                   pid: int) -> int:
    if int(owner) == int(pid):
        return PACKETS_PER_INSPIRE * int(row["inspires"]) if row is not None else 0
    if int(owner) in packet_carriers(ed, catalog):
        return PACKETS_PER_INSPIRE * BOT_INSPIRES
    return 0


def _grabbed(row: sqlite3.Row | None) -> list:
    return json.loads(row["grabbed"]) if row is not None and row["grabbed"] else []


def packets_rest(row: sqlite3.Row, ed: sqlite3.Row, owner: int, catalog: int) -> int:
    """The packets `owner` still carries in `catalog` for this player: 5 per
    bot carrier less 1 once grabbed, 5 x inspires for the player, else 0."""
    pid = int(row["player_id"])
    total = _packets_total(row, ed, owner, catalog, pid)
    if int(owner) == pid or total == 0:
        return total
    return total - (1 if f"{int(catalog)}:{int(owner)}" in _grabbed(row) else 0)


# -- views ---------------------------------------------------------------------------


def _blank_unit(registry: Registry):
    msg = registry.message_class("ClientMagicTeam")(
        entry=0, quality=0, star=0, level=0, ability=0, dead=False, rest_hp=0, position=0,
        type=0, model=0, kill_num=0, damage=0.0)
    fill_required(msg)
    return msg


def magic_team(registry: Registry, cfg: Config, units: list, bout_results, side: str) -> list:
    """21 ClientMagicTeam of three snapshot teams (angel, then hero slots;
    empty slots all zero). `bout_results` None: an unplayed match."""
    M = registry.message_class("ClientMagicTeam")
    out = []
    for k in range(tournament.TEAMS):
        team = units[k] if k < len(units) else []
        b = bout_results[k] if bout_results else None
        heroes = sorted((u for u in team if int(u["type"]) == bots.UNIT_TYPE_HERO),
                        key=lambda u: (-int(u["power"]), int(u["position"])))
        rank_of = {id(u): i for i, u in enumerate(heroes)}
        dead_heroes, lost, kills, dealt, rest_hp = set(), False, 0, 0, 100
        if b is not None:
            a_side = side == "a"
            won = b["a_won"] == a_side
            my_p, their_p = (b["p_a"], b["p_b"]) if a_side else (b["p_b"], b["p_a"])
            my_n, their_n = (b["n_a"], b["n_b"]) if a_side else (b["n_b"], b["n_a"])
            if won:
                alive = int(b["alive"])
                dead_heroes = {id(u) for u in heroes[alive:]}
                kills, dealt = their_n, their_p
                rest_hp = max(1, round(100 * (my_p - their_p) / my_p)) if my_p > their_p else 1
            else:
                lost = True
                dead_heroes = {id(u) for u in heroes}
                kills, dealt = their_n - int(b["alive"]), min(their_p, my_p)
        total = sum(int(u["power"]) for u in heroes)
        damage = {id(u): (dealt * int(u["power"]) // total if total else 0) for u in heroes}
        if heroes and total:
            damage[id(heroes[0])] += dealt - sum(damage.values())
        n = len(heroes)
        kill_of = {id(u): (kills // n + (1 if i < kills % n else 0)) if n else 0
                   for i, u in enumerate(heroes)}
        seven = []
        for u in team:
            entry = int(u["entry"])
            if int(u["type"]) == bots.UNIT_TYPE_ANGEL:
                info = cfg.angel_by_star(entry, int(u["star"]))
                if info is None:
                    raise KeyError(f"angel_info has no row for angel {entry} star {u['star']}")
                entry, dead = int(info["entry"]), lost
            else:
                dead = id(u) in dead_heroes
            played = b is not None
            msg = M(entry=entry, quality=int(u["quality"]), star=int(u["star"]),
                    level=int(u["level"]), ability=int(u["power"]), dead=dead,
                    rest_hp=0 if dead else (rest_hp if played else 100),
                    position=int(u["position"]), type=int(u["type"]), model=int(u["model"]),
                    kill_num=kill_of.get(id(u), 0), damage=float(damage.get(id(u), 0)))
            fill_required(msg)
            seven.append(msg)
        seven = seven[:7] + [_blank_unit(registry) for _ in range(7 - min(7, len(seven)))]
        out.extend(seven)
    return out


def _my_view(m: dict) -> dict:
    """An own group match from the player's side."""
    a = m["self_a"]
    bouts_ = m["bouts"]
    mine = [b["a_score"] if a else b["b_score"] for b in bouts_]
    theirs = [b["b_score"] if a else b["a_score"] for b in bouts_]
    won = [b["a_won"] == a for b in bouts_]
    return {"won": won, "mine": mine, "theirs": theirs, "wins": sum(won),
            "losses": len(won) - sum(won)}


def group_table(registry: Registry, cfg: Config, pid: int, ed: sqlite3.Row, now: float):
    """ClientGroupTable of the player's group: only rounds with time <= now
    count; group_next_index 0 after the last round. Empty when not joined."""
    M = registry.message_class
    msg = M("ClientGroupTable")()
    entrants, groups = json.loads(ed["entrants"]), json.loads(ed["groups"])
    if _self_index(entrants) is None:
        fill_required(msg)
        return msg
    times = group_round_times(cfg, season_of(cfg, str(ed["edition"])))
    played = sum(1 for t in times if t <= int(now))
    scores = group_scores(entrants, groups, played)
    members = next(g for g in groups if 0 in g)
    lad = ladder(entrants, scores, members)
    for pos, i in enumerate(lad):
        e = entrants[i]
        msg.grouptableladderrecord.add(
            rank=pos + 1, owner=owner_of(e, pid), avatar=int(e["avatar"]),
            avatar_type=int(e["avatar_type"]), name=str(e["name"]), level=int(e["level"]),
            score=scores[i], district_name="")
    for m in json.loads(ed["own_matches"]):
        r, opp = int(m["round"]), entrants[int(m["opp"])]
        rec = msg.records.add(
            table_id=r, match_index=r, owner=owner_of(opp, pid), avatar=int(opp["avatar"]),
            name=str(opp["name"]), level=int(opp["level"]),
            fight_time=seconds_of_day(times[r - 1]), fight_result=0, win_times=0,
            lose_times=0, score=0, avatar_type=int(opp["avatar_type"]), district_name="")
        if times[r - 1] <= int(now):
            v = _my_view(m)
            rec.fight_result = 1 if m["won"] else 2
            rec.win_times, rec.lose_times, rec.score = v["wins"], v["losses"], sum(v["mine"])
    msg.group_score = scores[0]
    msg.group_rank = lad.index(0) + 1
    msg.group_global_rank = global_order(entrants, scores).index(0) + 1
    msg.group_next_index = played + 1 if played < len(times) else 0
    msg.group_next_time = seconds_of_day(times[played]) if played < len(times) else 0
    fill_required(msg)
    return msg


def group_report(registry: Registry, cfg: Config, pid: int, ed: sqlite3.Row, table_id: int,
                 now: float):
    """MagicGroupReportRes of the player's group round `table_id` (1-15), from
    the snapshot; a round not yet fought has final_result 0 and no reports.
    Raises ValueError for any other table_id."""
    own = json.loads(ed["own_matches"])
    if not 1 <= int(table_id) <= len(own):
        raise ValueError(f"no group round {table_id}")
    entrants = json.loads(ed["entrants"])
    m = own[int(table_id) - 1]
    me, opp = entrants[0], entrants[int(m["opp"])]
    times = group_round_times(cfg, season_of(cfg, str(ed["edition"])))
    when = times[int(m["round"]) - 1]
    played = when <= int(now)
    mine_side, their_side = ("a", "b") if m["self_a"] else ("b", "a")
    bouts_ = m["bouts"] if played else None
    res = registry.message_class("MagicGroupReportRes")(
        attacker_id=int(pid), attacker_name=str(me["name"]), attacker_win_times=0,
        defender_id=owner_of(opp, pid), defender_name=str(opp["name"]), defender_win_times=0,
        final_result=0, match_index=int(m["round"]), fight_time=seconds_of_day(when), score=0)
    res.attacker_team.extend(magic_team(registry, cfg, me["teams"], bouts_, mine_side))
    res.defender_team.extend(magic_team(registry, cfg, opp["teams"], bouts_, their_side))
    if played:
        v = _my_view(m)
        res.final_result = 1 if m["won"] else 2
        res.attacker_win_times, res.defender_win_times = v["wins"], v["losses"]
        res.fight_results.extend(v["won"])
        res.score = sum(v["mine"])
        res.reports.extend(float(r) for r in m["reports"])
        res.attacker_score.extend(v["mine"])
        res.defender_score.extend(v["theirs"])
    fill_required(res)
    return res


def _rank_in_bracket(ko: dict, idx: int) -> int:
    f = ko.get("final")
    if f is not None and idx in (f["a"], f["b"]):
        return 1 if (f["a"] == idx) == f["a_won"] else 2
    wins = sum(1 for r in ko.get("rounds", []) if idx in r)
    return len(ko["bracket"]) >> wins


def elimination(registry: Registry, cfg: Config, pid: int, row: sqlite3.Row | None,
                ed: sqlite3.Row):
    """ClientElimination of edition `ed`: positions 0-15 top, 16-31 bottom.
    `row` None reads a past edition (no morale, no grabbable packet)."""
    M = registry.message_class
    msg = M("ClientElimination")()
    entrants, ko = json.loads(ed["entrants"]), json.loads(ed["ko"])
    bracket = ko.get("bracket", [])
    half = len(bracket) // 2
    grabbed = _grabbed(row)
    for pos, idx in enumerate(bracket):
        e = entrants[idx]
        owner = owner_of(e, pid)
        total = _packets_total(row, ed, owner, CATALOG_KO, pid)
        rest = packets_rest(row, ed, owner, CATALOG_KO) if row is not None else total
        get = (row is not None and owner != int(pid) and total > 0
               and f"{CATALOG_KO}:{owner}" not in grabbed)
        table = msg.top_table if pos < half else msg.bottom_table
        table.add(position=pos, owner=owner, avatar=int(e["avatar"]), name=str(e["name"]),
                  level=int(e["level"]), rank=_rank_in_bracket(ko, idx), red_packets=total,
                  red_packets_rest=rest, get_red_packet=get,
                  avatar_type=int(e["avatar_type"]), district=DISTRICT, district_name="")
    rounds_t, final_t = ko_round_times(cfg, season_of(cfg, str(ed["edition"])))
    n = len(ko.get("rounds", []))
    msg.next_match_index = 5 if "final" in ko else n
    msg.next_match_time = seconds_of_day(rounds_t[n] if n < len(rounds_t) else final_t)
    morale = int(row["morale"]) if row is not None else 0
    msg.morale, msg.morale_diamond, msg.morale_max = (
        morale, inspire_price(cfg, morale), morale_max(cfg))
    fill_required(msg)
    return msg


def final_info(registry: Registry, cfg: Config, pid: int, row: sqlite3.Row | None,
               ed: sqlite3.Row):
    """ClientEliminationFinalInfo: player1 the top half's finalist, player2 the
    bottom's; champion 0 none, 1 or 2. Zeros before the finalists are known."""
    msg = registry.message_class("ClientEliminationFinalInfo")()
    entrants, ko = json.loads(ed["entrants"]), json.loads(ed["ko"])
    _, final_t = ko_round_times(cfg, season_of(cfg, str(ed["edition"])))
    rounds = ko.get("rounds", [])
    finalists = rounds[-1] if rounds and len(rounds[-1]) == 2 else None
    grabbed = _grabbed(row)
    for n, idx in ((1, finalists[0] if finalists else None),
                   (2, finalists[1] if finalists else None)):
        if idx is None:
            vals = {"": 0, "_avatar": 0, "_name": "", "_level": 0, "_entry": 0,
                    "_red_packets": 0, "_red_packets_rest": 0, "_avatar_type": 0,
                    "_district": DISTRICT, "_district_name": ""}
            get = False
        else:
            e = entrants[idx]
            owner = owner_of(e, pid)
            total = _packets_total(row, ed, owner, CATALOG_FINAL, pid)
            rest = packets_rest(row, ed, owner, CATALOG_FINAL) if row is not None else total
            vals = {"": owner, "_avatar": int(e["avatar"]), "_name": str(e["name"]),
                    "_level": int(e["level"]), "_entry": 0, "_red_packets": total,
                    "_red_packets_rest": rest, "_avatar_type": int(e["avatar_type"]),
                    "_district": DISTRICT, "_district_name": ""}
            get = (row is not None and owner != int(pid) and total > 0
                   and f"{CATALOG_FINAL}:{owner}" not in grabbed)
        for suffix, v in vals.items():
            setattr(msg, f"player{n}{suffix}", v)
        setattr(msg, f"get_player{n}_red_packet", get)
    f = ko.get("final")
    msg.champion = 0 if f is None else (1 if f["a_won"] else 2)
    msg.fight_time = seconds_of_day(final_t)
    morale = int(row["morale"]) if row is not None else 0
    msg.morale, msg.morale_diamond, msg.morale_max = (
        morale, inspire_price(cfg, morale), morale_max(cfg))
    fill_required(msg)
    return msg


class NoFight(ValueError):
    """A knock-out pair the client asked for that has no fight to show (an
    unknown round or screen, or the unplayed final); 153_2019 answers 338132."""


def _ko_match(ko: dict, match_index: int, screen_index: int) -> tuple[int, int, dict | None]:
    """(a, b, the stored match or None) of a knock-out pair; screen_index is
    global across the halves. Raises NoFight for an unknown pair or an
    unplayed final."""
    k, s = int(match_index), int(screen_index)
    rounds = ko.get("rounds", [])
    if not 0 <= k <= 4:
        raise NoFight(f"no knock-out round {k}")
    if k == 4:
        if s != 0 or "final" not in ko:
            raise NoFight("the final is not played")
        f = ko["final"]
        return f["a"], f["b"], f
    if k > len(rounds):
        raise NoFight(f"knock-out round {k} has no known pairs")
    field = ko["bracket"] if k == 0 else rounds[k - 1]
    if not 0 <= s < len(field) // 2:
        raise NoFight(f"knock-out round {k} has no screen {s}")
    matches = ko.get("matches", [])
    return field[2 * s], field[2 * s + 1], matches[k][s] if k < len(matches) else None


def ko_report(registry: Registry, cfg: Config, pid: int, row: sqlite3.Row | None,
              ed: sqlite3.Row, match_index: int, screen_index: int):
    """MagicEliminationReportRes of a knock-out pair or the final ({4, 0}).
    An unplayed round has final_result 0 with both teams and morale; an
    unplayed final raises ValueError (the client cannot draw it)."""
    entrants, ko = json.loads(ed["entrants"]), json.loads(ed["ko"])
    a, b, rec = _ko_match(ko, match_index, screen_index)
    rounds_t, final_t = ko_round_times(cfg, season_of(cfg, str(ed["edition"])))
    when = final_t if int(match_index) == 4 else rounds_t[int(match_index)]
    ea, eb = entrants[a], entrants[b]
    ta, tb = ea["teams"], eb["teams"]
    if rec is not None:
        ma, mb = rec["morale"]
        if "units" in rec:
            if a == 0:
                ta = rec["units"]
            else:
                tb = rec["units"]
    else:
        own = int(row["morale"]) if row is not None else 0
        ma = own if int(ea["rank"]) == 0 else 0
        mb = own if int(eb["rank"]) == 0 else 0
    res = registry.message_class("MagicEliminationReportRes")(
        attacker_id=owner_of(ea, pid), attacker_name=str(ea["name"]), attacker_morale=ma,
        attacker_win_times=0, defender_id=owner_of(eb, pid), defender_name=str(eb["name"]),
        defender_morale=mb, defender_win_times=0, final_result=0,
        match_index=int(match_index), fight_time=seconds_of_day(when))
    bouts_ = rec["bouts"] if rec is not None else None
    res.attacker_team.extend(magic_team(registry, cfg, ta, bouts_, "a"))
    res.defender_team.extend(magic_team(registry, cfg, tb, bouts_, "b"))
    if rec is not None:
        res.final_result = 1 if rec["a_won"] else 2
        res.attacker_win_times, res.defender_win_times = rec["a_wins"], rec["b_wins"]
        res.fight_results.extend(bool(x["a_won"]) for x in rec["bouts"])
        res.reports.extend(float(r) for r in rec.get("reports", [0] * len(rec["bouts"])))
    fill_required(res)
    return res


def prev_views(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
               prev_ed: str):
    """(elimination_table, final_info) of a stored past edition, read without
    forming or resolving; None when no row exists."""
    ed = _ed(conn, pid, prev_ed) if prev_ed else None
    if ed is None:
        return None
    return elimination(registry, cfg, pid, None, ed), final_info(registry, cfg, pid, None, ed)


# -- line-ups (O-W11-8) --------------------------------------------------------------


def _unit_set(ints: list[int]) -> set[tuple[int, int]]:
    size = tournament.HERO_SLOTS + 1
    return {(2 if i % size == 0 else 1, int(e)) for i, e in enumerate(ints) if int(e)}


def check_lineup(conn: sqlite3.Connection, pid: int, ints, signed=None) -> tuple[int, str]:
    """(status, why) of a 21-int line-up; (0, '') when valid. `signed` (the
    frozen 21 ints) limits a knock-out change to the signed units."""
    try:
        ints = [int(x) for x in ints]
    except (TypeError, ValueError):
        return STATUS_BAD_LINEUP, "not integers"
    need = tournament.TEAMS * (tournament.HERO_SLOTS + 1)
    if len(ints) != need:
        return STATUS_BAD_LINEUP, f"{len(ints)} ints, not {need}"
    zeros = sum(1 for x in ints if x == 0)
    if zeros > MAX_ZEROS:
        return STATUS_BAD_LINEUP, f"{zeros} empty slots, at most {MAX_ZEROS}"
    status, why = tournament.check_teams(conn, pid, tournament.teams_from_units(ints))
    if status == tournament.STATUS_BAD_LINEUP:
        return STATUS_BAD_LINEUP, why
    if status:
        return status, why
    if signed is not None:
        extra = _unit_set(ints) - _unit_set([int(x) for x in signed])
        if extra:
            return STATUS_BAD_LINEUP, f"units {sorted(e for _k, e in extra)} were not signed up"
    return STATUS_OK, ""


# -- the state push (O-W11-11) -------------------------------------------------------


def state_push(registry: Registry, cfg: Config, session: Session, now: float) -> bool:
    """Queue 153_2026 iff the session holds a reference state (set by
    153_2001 or a previous push) and the state changed; update it."""
    if "magic_state" not in session.data:
        return False
    state = season(cfg, now).state
    if int(session.data["magic_state"]) == state:
        return False
    msg = registry.message_class("MagicSeasonRes")(magic_state=state)
    fill_required(msg)
    session.queue(*MAGIC_SEASON_PUSH, msg)
    session.data["magic_state"] = state
    return True
