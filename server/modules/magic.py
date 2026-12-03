"""The peak cross-server PvP core (巅峰跨服赛, function 90080; plan B2 Wave 11 A3).

No handlers live here: magicgroup (B1), magicko (B2), magicmorale (B3) and
the 5_2039 poll (B5) call these helpers. It owns the weekly calendar, the
per-player `magic` row, the edition snapshot in `magic_editions`, the bout
model and the settlement mails.

TODO(run 26a): quote run 26a's outcomes for rows (b)-(d) here (times as
seconds of the day, the clash panel's 21-entry teams, the uint64 "self"
compare and the final red packet). The emulator probe was still running when
A3 was built; the core is the same whatever it shows.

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
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from fractions import Fraction
from types import SimpleNamespace

from server.config import Config
from server.modules import bots, drops, fightreport, mail, tournament
from server.net.registry import Registry

log = logging.getLogger("loa.magic")

FUNCTION = 90080                # 巅峰跨服赛 (functions.db, level 60)
# settled 1 (CrossServerPVPUICtrl.lua:412-415, 447-449)
(STATE_SIGNUP, STATE_GROUP_PREP, STATE_GROUP, STATE_KO_PREP, STATE_KO,
 STATE_FINAL_PREP, STATE_FINAL, STATE_OFF) = 0, 1, 2, 3, 4, 5, 6, 99

EVENT_WEEKDAY = 5               # O-W11-1: Saturday (Monday = 0)
FIGHT_TYPE = 32                 # FightType.CROSS_PVP (type/FightType.lua:47)
CATALOG_KO, CATALOG_FINAL = 1, 2    # CrossServerPVPUICtrl.lua:304-311
BOT_INSPIRES = 1                # O-W11-6: a bot carrier holds one inspire's packets
GROUP_FAST_INTERVAL = 5         # h13066: 5 minutes a round past 20 rounds
FAST_ROUNDS = 20                # h13066
MAIL_GROUP, MAIL_KO, MAIL_SECOND, MAIL_CHAMPION = 101500, 101600, 101610, 101620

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
    """The lead ranks of n bot entrants: 1 + k x (LADDER - TEAMS) // (n - 1)."""
    if n <= 1:
        return [1] * n
    return [1 + k * (bots.LADDER - tournament.TEAMS) // (n - 1) for k in range(n)]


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
    return {"rank": int(rank), **head, "power": [int(bots.power(u)) for u in units],
            "teams": [_unit_rows(u) for u in units]}


def owner_of(entrant: dict, pid: int) -> int:
    """The uint32 owner id of an entrant (settled 9)."""
    r = int(entrant["rank"])
    return int(pid) if r == 0 else bots.BOT_OBJ_BASE + r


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
        att = _team_base(registry, me, pid, bots.power(mine), mine)
        dfd = _team_base(registry, opp, pid, int(opp["power"][k]), theirs)
        out.append(fightreport.save(registry, conn, pid, FIGHT_TYPE, att, [dfd],
                                    1 if won else 0, int(score), rng, int(when)))
    return out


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


def _advance(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int, s: Season,
             when: int, now: int, catch_up: bool) -> int:
    """Edition `s` up to `when`: freeze and form at 14:00, the group mail at
    18:00, the bracket, the playoff mail and discount at 21:30. A caught-up
    edition is settled only for a joined player. Returns mails sent."""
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
    the current edition's row or None before formation, {"mails": n}).
    commit=True commits once and rolls back on any failure; commit=False
    leaves both to the caller's transaction."""
    pid, now = int(pid), int(now)
    s = season(cfg, now)
    mails = 0
    try:
        conn.execute("INSERT OR IGNORE INTO magic (player_id, edition) VALUES (?, ?)",
                     (pid, s.edition))
        row = _row(conn, pid)
        old = str(row["edition"])
        if old != s.edition:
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
        mails += _advance(registry, conn, cfg, pid, s, now, now, catch_up=False)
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
    return _row(conn, pid), _ed(conn, pid, s.edition), {"mails": mails}
