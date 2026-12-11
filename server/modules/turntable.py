"""The two wheels (plan B2 Wave 20 B1): the lucky wheel 幸运轮 (function 90090,
5_2819 QueryTurntableReq, 5_2821 TurntableGetBoxAwardReq) and the permanent
wheel 魂匣转盘 (function 90360, 5_2947 / 5_2949, the same messages).

The client (paths under .stock/assets/scripts/app/game/):
- FunctionType.lua:450-464 opens the window only on QueryTurntableRes.query 1;
  the window's own listener ignores query 1 and, for any other query, redraws
  and spins to position[1] when `position` is not empty
  (LuckyTurntableUI.lua:89-96, 288-299). The reward panel lists the
  table_awards entry of every rolled position, so ten spins show ten prizes.
- "Spin" sends {query 2}, "Spin x10" {query 3} (luckTurntable/
  LuckyTurntablePanel.lua:116-180, 131-133). The client checks only tickets
  (the diamond branch is commented out) and opens the ticket buy panel when
  short; every 300 s it sends {query 4} (LuckyTurntableUI.lua:191-195).
- left = deadline - now; below TURNTABLE[_2]_SHOW_TIME hours the buttons go
  grey with h14004 "event ended" (:159-197, 260-286), at 0 the window closes.
- box_state 0 locked, 1 claimed, 2 claimable (:386-400); a tap on a state-2
  box sends 5_2821 {idx}. TurntableGetBoxAwardRes.idx 0 means "failed" and
  the client floats h14028 itself, so a failed claim answers idx 0 with no
  header status (plan "settled 4").
- Own rank = the `info` row whose id is the player's (LuckyRankingPanel.lua:
  61-76); show_prize is the headline reward. The rank-award list labels a
  RankAward "a-b" only when ranks were skipped before it
  (RewardsInfoPanel.lua:52-75), so ranks 1, 2, 3 and 10 draw "1", "2", "3"
  and "4-10" (run 36a P3 (d): ten consecutive ranks drew ten rows).

O-W20-3: a weekly cycle per wheel from Monday 05:00 (vip.week_start_epoch) to
the next Monday 05:00 (`deadline`); spins stop SHOW_TIME hours before it.
Each spin adds ONCE_GET_SCORE. Tickets only (TURNTABLE[_2]_TICKET).
O-W20-4: the pools, boxes and rank awards below (values per unit: 1120 12.5,
1130 87.5, 1210 175, 1220 910, 1600 14, 2500 550); EV 419.5 of 500 and
2,505.4 of 3,000. Rank awards only at a final score >= RANK_MIN_SCORE.
O-W20-5: nine bots per wheel plus the player; bot r holds
floor(BOT_TOP x 0.8^(r-1) x f / 50) x 50, f the elapsed share of the spin
window; a tie ranks the bot first. A cycle is settled at the first access
after its deadline (`settle`): one rank mail (body = the rank) and one box
mail with every reached unclaimed box, then a fresh row.

Transactions (rule 9): every handler settles first and does its writes in one
transaction; a refusal rolls it all back, pushes are queued after the commit.
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING, NamedTuple

from server import db
from server.config import Config
from server.modules import bots, item, mail, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required

if TYPE_CHECKING:
    from server.settings import Settings

log = logging.getLogger("loa.turntable")

STATUS_BAD_REQUEST = 327687   # language.db 无效的请求
STATUS_NO_ITEM = 327942       # language.db 没有足够道具
STATUS_CLOSED = 327974        # language.db 活动尚未开启或已结束

QUERY_OPEN, QUERY_ONE, QUERY_TEN, QUERY_REFRESH = 1, 2, 3, 4  # LuckyTurntablePanel.lua:131-133, LuckyTurntableUI.lua:193


class Wheel(NamedTuple):
    key: str                  # the variables prefix
    cmds: tuple[int, int]     # (query, box) request ids, service 5
    mail_rank: int
    mail_box: int


WHEELS = {
    1: Wheel(key="TURNTABLE", cmds=(2819, 2821), mail_rank=101700, mail_box=101800),
    2: Wheel(key="TURNTABLE_2", cmds=(2947, 2949), mail_rank=101710, mail_box=101810),
}

RANK_BOTS = 9                              # O-W20-5
BOT_TOP = {1: 6000, 2: 2000}               # O-W20-5: bot 1's full-cycle score
BOT_DECAY = 0.8                            # O-W20-5: bot r = BOT_TOP x 0.8^(r-1)
RANK_MIN_SCORE = {1: 500, 2: 250}          # O-W20-4: no rank award below it
SLOTS = {1: (33, 34), 2: (47, 48)}         # GameToolsBtnPanel.lua:943-957, 1056-1069

# O-W20-4: ((category, refer, amount), weight) per position 1..10; weights total 200.
POOLS = {
    1: (
        ((20, 1120, 16), 40), ((20, 1130, 3), 40), ((20, 1210, 2), 30), ((20, 1600, 20), 30),
        ((20, 2500, 1), 20), ((20, 1220, 1), 16), ((20, 1130, 8), 12), ((20, 1210, 4), 8),
        ((20, 2500, 2), 3), ((20, 1220, 4), 1),
    ),
    2: (
        ((20, 1130, 22), 40), ((20, 1210, 11), 40), ((20, 2500, 4), 30), ((20, 1600, 140), 30),
        ((20, 1220, 2), 20), ((20, 2500, 6), 16), ((20, 1220, 4), 12), ((20, 1130, 64), 8),
        ((20, 2500, 16), 3), ((20, 1220, 20), 1),
    ),
}

# O-W20-4: (need_score, prize) per box idx 1..5.
BOXES = {
    1: ((500, (20, 1130, 2)), (1500, (20, 1210, 3)), (3000, (20, 1220, 1)),
        (5000, (20, 2500, 2)), (8000, (20, 1220, 3))),
    2: ((250, (20, 2500, 1)), (750, (20, 2500, 2)), (1500, (20, 1220, 2)),
        (2500, (20, 2500, 4)), (4000, (20, 1220, 5))),
}

# O-W20-4: the award of ranks up to each key (10 covers 4-10). Sent as one
# RankAward per key, so the client draws "1", "2", "3", "4-10".
RANK_AWARDS = {
    1: {1: (20, 1220, 6), 2: (20, 1220, 4), 3: (20, 1220, 2), 10: (20, 1130, 2)},
    2: {1: (20, 2500, 6), 2: (20, 2500, 4), 3: (20, 2500, 2), 10: (20, 2500, 1)},
}


class Cycle(NamedTuple):
    start: int
    spin_end: int
    deadline: int
    key: str


def _var(cfg: Config, key: str) -> int:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables has no {key}")
    return int(float(raw))


def _show_hours(cfg: Config, wheel: int) -> int:
    return _var(cfg, f"{WHEELS[wheel].key}_SHOW_TIME")


def cycle(now: float, show_hours: int) -> Cycle:
    """O-W20-3: the week of `now`; spins stop show_hours before the deadline."""
    start = vip.week_start_epoch(now)
    deadline = vip.next_week_epoch(now)
    return Cycle(start, deadline - int(show_hours) * 3600, deadline,
                 date.fromtimestamp(start).isoformat())


def _bots_at(wheel: int, f: float) -> list[int]:
    return [math.floor(BOT_TOP[wheel] * BOT_DECAY ** (r - 1) * f / 50) * 50
            for r in range(1, RANK_BOTS + 1)]


def bot_scores(cfg: Config, wheel: int, now: float) -> list[int]:
    """O-W20-5: the nine bots' scores at `now`, bot 1 first."""
    c = cycle(now, _show_hours(cfg, wheel))
    f = min(1.0, max(0.0, (now - c.start) / (c.spin_end - c.start)))
    return _bots_at(wheel, f)


def _rank_of(scores: list[int], score: int) -> int:
    """The player's rank among the bots; a tie ranks the bot first."""
    return 1 + sum(1 for s in scores if s >= score)


def ranking(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
            wheel: int, score: int, now: float) -> list[tuple[int, str, int, int]]:
    """Ten (id, nickname, score, rank) rows, best first: the nine bots
    (bots.BOT_OBJ_BASE + r, named as the arena's bot r) and the player."""
    scores = bot_scores(cfg, wheel, now)
    player = conn.execute("SELECT nickname FROM players WHERE id = ?", (int(pid),)).fetchone()
    rows = [(s, 0, r, bots.BOT_OBJ_BASE + r,
             bots.bot(registry, cfg, conn, pid, rank=r).nickname)
            for r, s in enumerate(scores, start=1)]
    rows.append((int(score), 1, 0, int(pid), str(player["nickname"])))
    rows.sort(key=lambda t: (-t[0], t[1], t[2]))
    return [(obj, name, s, rank) for rank, (s, _p, _r, obj, name) in enumerate(rows, start=1)]


def rank_award(wheel: int, rank: int) -> tuple[int, int, int]:
    return RANK_AWARDS[wheel][min(k for k in RANK_AWARDS[wheel] if k >= rank)]


def _reached(wheel: int, score: int, claimed: int) -> list[int]:
    """The 1-based idx of every box reached and not yet claimed."""
    return [i for i, (need, _p) in enumerate(BOXES[wheel], start=1)
            if need <= score and not claimed & (1 << (i - 1))]


def _row(conn: sqlite3.Connection, pid: int, wheel: int):
    return conn.execute(
        "SELECT * FROM turntables WHERE player_id = ? AND wheel = ?", (int(pid), wheel)
    ).fetchone()


def settle(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
           now: float, commit: bool = True) -> int:
    """Close every wheel cycle older than `now`'s (O-W20-5): mail the rank
    award (final rank with the bots at their full scores, only at score >=
    RANK_MIN_SCORE) and one mail with every reached unclaimed box, then start
    the row anew. Creates a missing row. Returns the number of mails; the
    caller queues notify.mail_arrived."""
    sent = 0
    for wheel, spec in WHEELS.items():
        key = cycle(now, _show_hours(cfg, wheel)).key
        row = _row(conn, pid, wheel)
        if row is not None and row["cycle"] == key:
            continue
        if row is not None and row["cycle"]:
            score, claimed = int(row["score"]), int(row["boxes"])
            if score >= RANK_MIN_SCORE[wheel]:
                rank = _rank_of(_bots_at(wheel, 1.0), score)
                mail.deliver(conn, cfg, pid, spec.mail_rank, [rank_award(wheel, rank)],
                             int(now), body=str(rank), commit=False)
                sent += 1
                log.info("wheel %d cycle %s of player %d closed: %d points, rank %d",
                         wheel, row["cycle"], pid, score, rank)
            boxes = _reached(wheel, score, claimed)
            if boxes:
                mail.deliver(conn, cfg, pid, spec.mail_box,
                             [BOXES[wheel][i - 1][1] for i in boxes], int(now), commit=False)
                sent += 1
                log.info("wheel %d cycle %s of player %d: boxes %s mailed",
                         wheel, row["cycle"], pid, boxes)
        conn.execute(
            "INSERT INTO turntables (player_id, wheel, cycle, score, boxes) VALUES (?, ?, ?, 0, 0)"
            " ON CONFLICT(player_id, wheel) DO UPDATE SET cycle = excluded.cycle,"
            " score = 0, boxes = 0",
            (int(pid), wheel, key),
        )
    if commit:
        conn.commit()
    return sent


def slots(cfg: Config, conn: sqlite3.Connection, pid: int, now: float) -> dict[int, int]:
    """The city poll's wheel slots: both buttons always shown; the red dot
    when a box of this cycle is claimable."""
    out: dict[int, int] = {}
    for wheel, (button, dot) in SLOTS.items():
        row = _row(conn, pid, wheel)
        key = cycle(now, _show_hours(cfg, wheel)).key
        lit = (row is not None and row["cycle"] == key
               and bool(_reached(wheel, int(row["score"]), int(row["boxes"]))))
        out[button], out[dot] = 1, int(lit)
    return out


def _roll(rng, wheel: int) -> int:
    """One 1-based position by weight."""
    pool = POOLS[wheel]
    pick = rng.randrange(sum(w for _p, w in pool))
    for position, (_p, weight) in enumerate(pool, start=1):
        pick -= weight
        if pick < 0:
            return position
    raise AssertionError("unreachable")


def _add_prize(repeated, prize) -> None:
    category, refer, amount = prize
    repeated.add(category=category, refer=refer, amount=amount)


def build_res(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
              wheel: int, query: int, now: float, positions=()):
    """QueryTurntableRes of the current row (settle first)."""
    row = _row(conn, pid, wheel)
    score, claimed = int(row["score"]), int(row["boxes"])
    res = registry.message_class("QueryTurntableRes")(
        score=score, query=int(query),
        deadline=cycle(now, _show_hours(cfg, wheel)).deadline,
    )
    for obj, name, s, rank in ranking(registry, cfg, conn, pid, wheel, score, now):
        res.info.add(nickname=name, score=s, rank=rank, id=obj)
    reached = _reached(wheel, score, claimed)
    for idx, (need, prize) in enumerate(BOXES[wheel], start=1):
        state = 1 if claimed & (1 << (idx - 1)) else 2 if idx in reached else 0
        box = res.boxes.add(idx=idx, box_state=state, need_score=need)
        _add_prize(box.prize, prize)
    for position, (prize, _w) in enumerate(POOLS[wheel], start=1):
        award = res.table_awards.add(position=position)
        award.prize.category, award.prize.refer, award.prize.amount = prize
    for rank, prize in RANK_AWARDS[wheel].items():
        award = res.rank_awards.add(rank=rank, score=RANK_MIN_SCORE[wheel])
        _add_prize(award.prize, prize)
    _add_prize(res.show_prize, RANK_AWARDS[wheel][1])
    res.position.extend(int(p) for p in positions)
    fill_required(res)
    return res


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    rng = random.SystemRandom() if rng is None else rng
    now_of = clock or time.time
    M = registry.message_class

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def query_handler(wheel: int):
        spec = WHEELS[wheel]

        # QueryTurntableReq {query} -> QueryTurntableRes
        def query(session: Session, req):
            pid, now = _pid(session), now_of()
            q = int(req.query)

            def refuse(status: int, why: str):
                conn.rollback()
                log.info("5_%d {query %d} of player %d refused %d: %s",
                         spec.cmds[0], q, pid, status, why)
                session.reply_status = status
                res = M("QueryTurntableRes")()
                fill_required(res)
                return res

            mark = len(session.outbox)
            out = None
            left = None
            try:
                mails = settle(registry, cfg, conn, pid, now, commit=False)
                if q in (QUERY_OPEN, QUERY_REFRESH):
                    res = build_res(registry, cfg, conn, pid, wheel, q, now)
                elif q in (QUERY_ONE, QUERY_TEN):
                    c = cycle(now, _show_hours(cfg, wheel))
                    if now >= c.spin_end:
                        return refuse(STATUS_CLOSED, "spins stopped for this cycle")
                    ticket = _var(cfg, f"{spec.key}_TICKET")
                    if q == QUERY_ONE:
                        cost, spins = _var(cfg, f"{spec.key}_TICKET_COST"), 1
                    else:
                        cost, spins = _var(cfg, f"{spec.key}_TICKET_TENTH_COST"), 10
                    have = conn.execute(
                        "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                        (pid, ticket)).fetchone()
                    have = int(have["amount"]) if have else 0
                    if have < cost:
                        return refuse(STATUS_NO_ITEM, f"{have} tickets {ticket}, {cost} needed")
                    left = (ticket, db.take_item(conn, pid, ticket, cost, commit=False))
                    positions = [_roll(rng, wheel) for _ in range(spins)]
                    out = item.grant_prizes(conn, cfg, pid,
                                            [POOLS[wheel][p - 1][0] for p in positions],
                                            commit=False)
                    gain = spins * _var(cfg, f"{spec.key}_ONCE_GET_SCORE")
                    conn.execute(
                        "UPDATE turntables SET score = score + ? WHERE player_id = ? AND wheel = ?",
                        (gain, pid, wheel))
                    res = build_res(registry, cfg, conn, pid, wheel, q, now, positions)
                else:
                    return refuse(STATUS_BAD_REQUEST, "unknown query")
                conn.commit()
            except Exception:
                conn.rollback()
                del session.outbox[mark:]
                raise
            if mails:
                notify.mail_arrived(registry, session)
            if out is not None:
                notify.items_changed(registry, session, [left, *out["items"]])
                item.announce(registry, session, out)
                log.info("player %d spun wheel %d x%d: positions %s, score %d",
                         pid, wheel, len(res.position), list(res.position), res.score)
            return res

        return query

    def box_handler(wheel: int):
        spec = WHEELS[wheel]

        # TurntableGetBoxAwardReq {idx} -> TurntableGetBoxAwardRes {idx}
        def box(session: Session, req):
            pid, now = _pid(session), now_of()
            idx = int(req.idx)
            res = M("TurntableGetBoxAwardRes")(idx=0)
            fill_required(res)
            mark = len(session.outbox)
            try:
                mails = settle(registry, cfg, conn, pid, now, commit=False)
                row = _row(conn, pid, wheel)
                if idx not in _reached(wheel, int(row["score"]), int(row["boxes"])):
                    # Settled 4: idx 0 and no header status; the client floats h14028.
                    conn.rollback()
                    log.info("5_%d {idx %d} of player %d refused: score %d, boxes %#x",
                             spec.cmds[1], idx, pid, int(row["score"]), int(row["boxes"]))
                    return res
                out = item.grant_prizes(conn, cfg, pid, [BOXES[wheel][idx - 1][1]],
                                        commit=False)
                conn.execute(
                    "UPDATE turntables SET boxes = boxes | ? WHERE player_id = ? AND wheel = ?",
                    (1 << (idx - 1), pid, wheel))
                conn.commit()
            except Exception:
                conn.rollback()
                del session.outbox[mark:]
                raise
            if mails:
                notify.mail_arrived(registry, session)
            notify.items_changed(registry, session, out["items"])
            item.announce(registry, session, out)
            log.info("player %d claimed wheel %d box %d", pid, wheel, idx)
            res.idx = idx
            return res

        return box

    out: dict[tuple[int, int], Handler] = {}
    for wheel, spec in WHEELS.items():
        out[(5, spec.cmds[0])] = query_handler(wheel)
        out[(5, spec.cmds[1])] = box_handler(wheel)
    return out
