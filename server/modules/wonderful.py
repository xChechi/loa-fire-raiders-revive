"""The wonderful activity 精彩活动, function 10360 (plan B2 Wave 20 B3).

O-W20-7: two activities, both server-made (the client ships no content):
- 32264 "Milestones", permanent: eight level events (101-108, `where` 10230
  FunctionType.COPY_TYPE, FunctionType.lua:30) and twelve VIP events (201-212,
  `where` 10220 CHARGE_TYPE, FunctionType.lua:26), each claimed once ever
  (activity_claims.period ''). The info panel prints no time line for 32264
  (wonderfulactivity2/WonderActInfoPanel.lua:17-38), so start/end are 0.
- 1 "Refinery", weekly (Monday 05:00, vip.week_start_epoch): two potion
  exchanges, value-neutral at item_info.price (5 x 1110 @ 300 = 1 x 1120 @ 1500,
  5 x 1120 = 1 x 1130 @ 7500), 20 a week each (activity_claims.period = the
  ISO Monday, used = exchanges done).

The client (WonderfulActCtr.lua, WonderfulActRewardRender.lua,
ExchangeInfoUI.lua, model/wonderfulActivity/WonderActRender*.lua):
- 5_2320 with where 0 opens the window after a city tap (FunctionType.lua:
  737-742); the client prepends its own privilege-card tab 99999. The city tap
  sends 5_2319 with no `where` (run 36a P1), which reads as 0. Any other
  `where` comes from blacklisted openers only and answers 327974 with no
  activities (the stock listener floats it and opens nothing).
- One prize group per event keeps the plain list (more makes "pick one").
- Claim rows: status 0 not done ("go" opens `where`), 1 claimable (sends
  5_2321 {activity_id, event_id, group_id}), 2 claimed.
- Exchange rows (is_convert): status 0 exchanges left, 1 left but too few
  items, 2 none left; the label is "exchanges left progress/complete_progress",
  so progress = exchanges left. The button sends 5_2595 for the maximum; the
  quantity panel (-/+/Max, run 36a P1) is capped by 5_2596.amount; "exchange"
  sends 5_2321 {..., convert_amount}.
- 5_2322: the prize panel, the row's status from `event`, every exchange row
  from `all_events`.
- The window's close sends the slot-7 dot (GameToolsBtnPanel.lua:797-802) from
  its own data; slot() gives the poll the same answer.

QueryActivityRes and GetActivityAwardRes carry `status` (refusals set it);
ActivityConvertMaxAmountRes does not, so its refusal goes in the header.
Refusals: 327687 unknown activity or event, 332802 not reached, 332034
claimed, 327952 no exchanges left (or 0 asked), 327942 too few items.
One transaction per handler; pushes are queued after the commit (rule 9).
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from server import db
from server.config import Config
from server.modules import item, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required

if TYPE_CHECKING:
    from server.settings import Settings

log = logging.getLogger("loa.wonderful")

GOLD, DIAMOND, ITEM = item.CATEGORY_GOLD, item.CATEGORY_DIAMOND, item.CATEGORY_ITEM

MILESTONES = 32264  # WonderActInfoPanel.lua:24-29 prints no time line for this id
MILESTONES_ICON = 10001  # res/assets/ui/wonderfulActivity/10001.png
MILESTONES_TITLE = "Milestones"
WHERE_LEVEL = 10230  # FunctionType.COPY_TYPE (FunctionType.lua:30): the adventure map
WHERE_VIP = 10220    # FunctionType.CHARGE_TYPE (FunctionType.lua:26): the VIP window

# O-W20-7: (event_id, level, prizes); 3,900 diamonds and 3,350,000 gold in all.
LEVEL_EVENTS: tuple[tuple[int, int, tuple[tuple[int, int, int], ...]], ...] = tuple(
    (101 + i, level, ((DIAMOND, 0, diamonds), (GOLD, 0, gold)))
    for i, (level, diamonds, gold) in enumerate((
        (20, 100, 50_000), (30, 200, 100_000), (40, 300, 200_000), (50, 400, 300_000),
        (60, 500, 400_000), (70, 600, 500_000), (80, 800, 800_000), (90, 1000, 1_000_000),
    ))
)
# O-W20-7: (event_id, VIP, prizes): 2n large EXP flasks 1130 at VIP n.
VIP_EVENTS: tuple[tuple[int, int, tuple[tuple[int, int, int], ...]], ...] = tuple(
    (201 + i, n, ((ITEM, 1130, 2 * n),))
    for i, n in enumerate((1, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 23))
)

REFINERY = 1
REFINERY_ICON = 10002  # res/assets/ui/wonderfulActivity/10002.png
REFINERY_TITLE = "Refinery"
# O-W20-7: (event_id, source, prize) per exchange; value-neutral at item_info.price.
EXCHANGES: tuple[tuple[int, tuple[int, int, int], tuple[int, int, int]], ...] = (
    (301, (ITEM, 1110, 5), (ITEM, 1120, 1)),
    (302, (ITEM, 1120, 5), (ITEM, 1130, 1)),
)
WEEKLY_EXCHANGES = 20  # O-W20-7: per exchange per week

SLOT = 7  # GameToolsBtnPanel.lua:797-802

CATALOG = 1  # run 36a P1 rendered with catalog 1; no Lua branch on it in the window

STATUS_CLOSED = 327974     # 活动尚未开启或已结束
STATUS_INVALID = 327687    # 无效的请求
STATUS_NOT_DONE = 332802   # 活动任务未完成
STATUS_CLAIMED = 332034    # 奖励已领取
STATUS_NO_TIMES = 327952   # 购买次数不足
STATUS_NO_ITEM = 327942    # 没有足够道具


# --- state ----------------------------------------------------------------------

def week(now: float) -> str:
    """The ISO Monday of now's Monday-05:00 week (activity_claims.period)."""
    return date.fromtimestamp(vip.week_start_epoch(now)).isoformat()


def _vip(row) -> int:
    """The VIP a settle would give, without writing it."""
    return max(int(row["vip"]), vip.level_for(int(row["vip_xp"])))


def _claimed(conn: sqlite3.Connection, pid: int) -> set[int]:
    return {
        int(r["event_id"]) for r in conn.execute(
            "SELECT event_id FROM activity_claims WHERE player_id = ? AND activity_id = ?"
            " AND period = ''", (int(pid), MILESTONES),
        )
    }


def _used(conn: sqlite3.Connection, pid: int, event_id: int, now: float) -> int:
    row = conn.execute(
        "SELECT used FROM activity_claims WHERE player_id = ? AND activity_id = ?"
        " AND event_id = ? AND period = ?", (int(pid), REFINERY, int(event_id), week(now)),
    ).fetchone()
    return int(row["used"]) if row else 0


def _owned(conn: sqlite3.Connection, pid: int, entry: int) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (int(pid), int(entry))
    ).fetchone()
    return int(row["amount"]) if row else 0


def _milestone(event_id: int):
    """(kind, need, prizes) of a milestone event, or None."""
    for eid, level, prizes in LEVEL_EVENTS:
        if eid == event_id:
            return "level", level, prizes
    for eid, n, prizes in VIP_EVENTS:
        if eid == event_id:
            return "vip", n, prizes
    return None


def _exchange(event_id: int):
    for eid, source, prize in EXCHANGES:
        if eid == event_id:
            return source, prize
    return None


def _exchange_state(conn: sqlite3.Connection, pid: int, event_id: int, now: float) -> tuple[int, int, int]:
    """(left this week, max amount, event_status) of one exchange."""
    source, _prize = _exchange(event_id)
    left = max(0, WEEKLY_EXCHANGES - _used(conn, pid, event_id, now))
    can = _owned(conn, pid, source[1]) // source[2]
    status = 2 if left == 0 else (1 if can == 0 else 0)
    return left, min(left, can), status


def max_amount(conn: sqlite3.Connection, pid: int, event_id: int, now: float) -> int:
    """min(left this week, owned // need) of an exchange event."""
    return _exchange_state(conn, pid, event_id, now)[1]


def _milestone_states(conn: sqlite3.Connection, pid: int) -> list[tuple[int, int, int, int]]:
    """(event_id, progress, need, status) of every milestone event, in order."""
    row = conn.execute("SELECT level, vip, vip_xp FROM players WHERE id = ?", (int(pid),)).fetchone()
    if row is None:
        raise ValueError(f"player {pid} not found")
    claimed = _claimed(conn, pid)
    out = []
    for events, have in ((LEVEL_EVENTS, int(row["level"])), (VIP_EVENTS, _vip(row))):
        for eid, need, _prizes in events:
            status = 2 if eid in claimed else (1 if have >= need else 0)
            out.append((eid, have, need, status))
    return out


# --- messages -----------------------------------------------------------------

def _event(registry: Registry, eid: int, title: str, where: int, prizes, progress: int,
           complete: int, status: int, sort: int, sources=()):
    ev = registry.message_class("ClientActivityEvent")(
        event_id=eid, title=title, icon=0, catalog=CATALOG, where=where, desc=title,
        progress=progress, complete_progress=complete, event_status=status, sort=sort,
        is_convert=bool(sources),
    )
    group = ev.prizes.add(group_id=1)
    for category, refer, amount in prizes:
        fill_required(group.prizes.add(category=category, refer=refer, amount=amount))
    for category, refer, amount in sources:
        fill_required(ev.sources.add(category=category, refer=refer, amount=amount))
    fill_required(ev)
    return ev


def _milestone_events(registry: Registry, conn: sqlite3.Connection, pid: int) -> dict[int, object]:
    events = {}
    for sort, (eid, progress, need, status) in enumerate(_milestone_states(conn, pid), start=1):
        kind, _need, prizes = _milestone(eid)
        title, where = (f"Reach level {need}", WHERE_LEVEL) if kind == "level" else (
            f"Reach VIP {need}", WHERE_VIP)
        events[eid] = _event(registry, eid, title, where, prizes, progress, need, status, sort)
    return events


def _exchange_events(registry: Registry, conn: sqlite3.Connection, pid: int, now: float) -> dict[int, object]:
    events = {}
    for sort, (eid, source, prize) in enumerate(EXCHANGES, start=1):
        left, _max, status = _exchange_state(conn, pid, eid, now)
        events[eid] = _event(registry, eid, "Refine potions", 0, (prize,), left,
                             WEEKLY_EXCHANGES, status, sort, sources=(source,))
    return events


def activities(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, now: float) -> list:
    """The two ClientActivity of where 0 (O-W20-7)."""
    M = registry.message_class
    milestones = M("ClientActivity")(
        activity_id=MILESTONES, start_time=0, end_time=0, icon=MILESTONES_ICON,
        title=MILESTONES_TITLE, short_title=MILESTONES_TITLE,
        desc="Reach a level or a VIP level to claim its reward, once.",
    )
    for ev in _milestone_events(registry, conn, pid).values():
        milestones.events.add().CopyFrom(ev)
    fill_required(milestones)
    refinery = M("ClientActivity")(
        activity_id=REFINERY, start_time=vip.week_start_epoch(now), end_time=vip.next_week_epoch(now),
        icon=REFINERY_ICON, title=REFINERY_TITLE, short_title=REFINERY_TITLE,
        desc=f"Refine 5 potions into 1 of the next size, {WEEKLY_EXCHANGES} times a week each.",
    )
    for ev in _exchange_events(registry, conn, pid, now).values():
        refinery.events.add().CopyFrom(ev)
    fill_required(refinery)
    return [milestones, refinery]


def slot(cfg: Config, conn: sqlite3.Connection, pid: int, now: float) -> dict[int, int]:
    """{7: 1} while a milestone is claimable, else {7: 0}."""
    return {SLOT: int(any(s[3] == 1 for s in _milestone_states(conn, pid)))}


# --- handlers -------------------------------------------------------------------

def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    M = registry.message_class

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    # -- 5_2319 QueryActivityReq {where} -> QueryActivityRes ------------------
    def query(session: Session, req):
        pid, now = _pid(session), now_of()
        where = int(req.where) if req.HasField("where") else 0
        res = M("QueryActivityRes")()
        if where != 0:
            res.status = STATUS_CLOSED
            fill_required(res)
            log.info("5_2319 player %d where %d: closed %d", pid, where, STATUS_CLOSED)
            return res
        res.status, res.where = 0, 0
        for act in activities(registry, cfg, conn, pid, now):
            res.activitys.add().CopyFrom(act)
        fill_required(res)
        return res

    # -- 5_2321 GetActivityAwardReq -> GetActivityAwardRes ---------------------
    def award(session: Session, req):
        pid, now = _pid(session), now_of()
        activity_id, event_id = int(req.activity_id), int(req.event_id)
        amount = int(req.convert_amount) if req.HasField("convert_amount") else 0
        res = M("GetActivityAwardRes")()
        mark = len(session.outbox)

        def refuse(status: int, why: str):
            conn.rollback()
            res.status = status
            fill_required(res)
            log.info("5_2321 player %d activity %d event %d refused %d: %s",
                     pid, activity_id, event_id, status, why)
            return res

        settled = None
        try:
            if activity_id == MILESTONES and _milestone(event_id) is not None:
                kind, need, prizes = _milestone(event_id)
                if kind == "vip":
                    settled = vip.settle(conn, pid, commit=False)
                state = next(s for s in _milestone_states(conn, pid) if s[0] == event_id)
                if state[3] == 2:
                    return refuse(STATUS_CLAIMED, "already claimed")
                if state[3] == 0:
                    return refuse(STATUS_NOT_DONE, f"{kind} {state[1]} < {need}")
                out = item.grant_prizes(conn, cfg, pid, prizes, commit=False)
                conn.execute(
                    "INSERT INTO activity_claims (player_id, activity_id, event_id, period, used)"
                    " VALUES (?, ?, ?, '', 1)", (pid, MILESTONES, event_id),
                )
                taken: list[tuple[int, int]] = []
                granted = list(prizes)
                res.event.CopyFrom(_milestone_events(registry, conn, pid)[event_id])
            elif activity_id == REFINERY and _exchange(event_id) is not None:
                source, prize = _exchange(event_id)
                left, _max, _status = _exchange_state(conn, pid, event_id, now)
                if amount <= 0 or amount > left:
                    return refuse(STATUS_NO_TIMES, f"convert_amount {amount}, {left} left")
                have = _owned(conn, pid, source[1])
                if amount > have // source[2]:
                    return refuse(STATUS_NO_ITEM, f"{amount} x {source[2]} of {source[1]}, own {have}")
                taken = [(source[1], db.take_item(conn, pid, source[1], source[2] * amount, commit=False))]
                granted = [(prize[0], prize[1], prize[2] * amount)]
                out = item.grant_prizes(conn, cfg, pid, granted, commit=False)
                conn.execute(
                    "INSERT INTO activity_claims (player_id, activity_id, event_id, period, used)"
                    " VALUES (?, ?, ?, ?, ?) ON CONFLICT(player_id, activity_id, event_id, period)"
                    " DO UPDATE SET used = used + excluded.used",
                    (pid, REFINERY, event_id, week(now), amount),
                )
                events = _exchange_events(registry, conn, pid, now)
                res.event.CopyFrom(events[event_id])
                for ev in events.values():
                    res.all_events.add().CopyFrom(ev)
            else:
                return refuse(STATUS_INVALID, "unknown activity or event")
            res.status, res.activity_id, res.event_id = 0, activity_id, event_id
            for category, refer, value in granted:
                fill_required(res.prizes.add(category=category, refer=refer, amount=value))
            fill_required(res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        item.announce(registry, session, out)
        changed = dict(taken)
        changed.update(out["items"])
        notify.items_changed(registry, session, list(changed.items()))
        notify.player_changed(registry, session, {
            "gold": out["gold"], "diamond": out["diamond"], "energy": out["energy"]})
        if settled is not None:
            vip.announce(registry, cfg, session, *settled)
        log.info("5_2321 player %d activity %d event %d x%d: took %s, paid %s",
                 pid, activity_id, event_id, max(amount, 1), taken, granted)
        return res

    # -- 5_2595 ActivityConvertMaxAmountReq -> ActivityConvertMaxAmountRes -----
    def convert_max(session: Session, req):
        pid, now = _pid(session), now_of()
        activity_id, event_id = int(req.activity_id), int(req.event_id)
        res = M("ActivityConvertMaxAmountRes")(amount=0)
        if activity_id != REFINERY or _exchange(event_id) is None:
            session.reply_status = STATUS_INVALID
            log.info("5_2595 player %d activity %d event %d: not an exchange, %d",
                     pid, activity_id, event_id, STATUS_INVALID)
        else:
            res.amount = max_amount(conn, pid, event_id, now)
        fill_required(res)
        return res

    return {
        (5, 2319): query,
        (5, 2321): award,
        (5, 2595): convert_max,
    }
