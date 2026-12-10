"""Card Master 卡牌大师 (plan B2 Wave 20, B2; O-W20-6): 5_2749 CardMasterMainReq,
5_2751 CardMasterConvertReq, 5_2753 CardMasterGachaReq, 5_2755
CardMasterPointsAwardReq.

The window (CardUI.lua, card/*, model/CardData.lua):
- 5_2750 with header status 0 opens UI_CARD (FunctionType.lua:838-842).
  CardData:onGetActivityInfo keeps activity_id and start/end_time and splits
  the events: is_convert -> exchanges, else point boxes sorted by
  complete_progress (CardData.lua:44-66).
- An exchange is disabled at complete_progress > 0 and progress >=
  complete_progress (CardExchangePanel.lua:112-121), so progress = exchanges
  used this week and complete_progress = the weekly cap. Its red dot needs
  every `sources` card in the bag (CardData.lua:88-99). The run 36a probe (P2)
  saw the rows titled by their prize, not by event.title.
- A draw costs count x floor(gem / item_buy_info(77, 0).rate) tickets, gem
  being the second field of CARD_COST_NOR / CARD_COST_ADV ("1,100" / "0,1000")
  (CardOpenPanel.lua:596-655): 1 or 10 a draw. The prop part is not read by the
  send path, so the server mirrors the client (settled 3). Each draw rolls
  CARD_DROP_NOR / CARD_DROP_ADV once and adds CARD_POINT_NOR / _ADV points.
- A point box claims at event_status 1 only (CardOpenPanel.lua:389-396) and
  its panel lists event.prizes[1].prizes (CardOpenPanel.lua:381).
- Points and tickets are ClientPlayer card_master_points / card_master_gacha
  (fields 64 / 63, ClientPlayer.lua:459-460), pushed as ident 1.

O-W20-6: a weekly cycle from Monday 05:00 (vip.week_start_epoch): points, box
claims and exchange counts reset (claims are keyed by week); tickets and cards
are kept. The exchanges and boxes below are invented. Tickets are bought with
5_2933 category 77 (bag.py), the only diamond spend of the feature.

Every handler is one transaction (Wave 18 rule 9): the week roll, the spend,
the grant and the claim write commit together; a refusal rolls back and
answers in the header (no Res here has a status field).
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime

from server import db
from server.config import Config
from server.modules import drops, item, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.cardmaster")

STATUS_BAD_REQUEST = 327687     # language.db 无效的请求
STATUS_NOT_ENOUGH_ITEMS = 327942  # language.db 没有足够道具
STATUS_CLAIMED = 332034         # language.db 奖励已领取
STATUS_NO_TICKETS = 338118      # language.db 卡牌大师兑换券不足
STATUS_NO_POINTS = 338119       # language.db 卡牌大师积分不足
STATUS_CLOSED = 338120          # language.db 卡牌大师活动未开启
STATUS_NO_EXCHANGES = 338121    # language.db 卡牌大师兑换次数不足

ACTIVITY_ID = 1
TICKET_CATEGORY = 77  # ClientPlayer.COST_CARD_TYPE (ClientPlayer.lua:166)
TYPES = {1: ("CARD_COST_NOR", "CARD_POINT_NOR", "CARD_DROP_NOR"),
         2: ("CARD_COST_ADV", "CARD_POINT_ADV", "CARD_DROP_ADV")}
COUNTS = (1, 10)  # CardOpenPanel.lua:567-583

SLOT_SHOW, SLOT_EXCHANGE, SLOT_BOX, SLOT_DRAW = 24, 25, 26, 27  # GameToolsBtnPanel.lua:868-880

CATEGORY_ITEM = 20

# O-W20-6: cards 2100100 = spade 2 ... 2100220 = spade A, 2100230 / 2100240 the
# small / big joker (item_info).
EXCHANGES = (
    {"event_id": 1, "title": "Spades 2 to 6",
     "sources": tuple((e, 1) for e in range(2100100, 2100141, 10)),
     "prize": (CATEGORY_ITEM, 1130, 10), "cap": 5},
    {"event_id": 2, "title": "Four Sevens",
     "sources": ((2100150, 4),), "prize": (CATEGORY_ITEM, 1210, 3), "cap": 5},
    {"event_id": 3, "title": "Spades 10 to Ace",
     "sources": tuple((e, 1) for e in range(2100180, 2100221, 10)),
     "prize": (CATEGORY_ITEM, 1220, 2), "cap": 3},
    {"event_id": 4, "title": "Two Jokers",
     "sources": ((2100230, 1), (2100240, 1)), "prize": (CATEGORY_ITEM, 2500, 10), "cap": 1},
    {"event_id": 5, "title": "Full Suit",
     "sources": tuple((e, 1) for e in range(2100100, 2100221, 10)),
     "prize": (CATEGORY_ITEM, 1220, 10), "cap": 1},
)

# O-W20-6: the weekly point boxes.
BOXES = (
    {"event_id": 11, "need": 100, "prize": (CATEGORY_ITEM, 1130, 2)},
    {"event_id": 12, "need": 300, "prize": (CATEGORY_ITEM, 1210, 2)},
    {"event_id": 13, "need": 600, "prize": (CATEGORY_ITEM, 1220, 1)},
    {"event_id": 14, "need": 1000, "prize": (CATEGORY_ITEM, 2500, 2)},
    {"event_id": 15, "need": 2000, "prize": (CATEGORY_ITEM, 1220, 3)},
)

_EXCHANGE_BY_ID = {ev["event_id"]: ev for ev in EXCHANGES}
_BOX_BY_ID = {b["event_id"]: b for b in BOXES}


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables has no {key}")
    return str(raw)


def week(now: float) -> str:
    """The ISO date of the Monday whose 05:00 starts `now`'s week."""
    return datetime.fromtimestamp(vip.week_start_epoch(now)).date().isoformat()


def roll_week(conn: sqlite3.Connection, pid: int, now: float, commit: bool = True) -> bool:
    """Start a new week when the stored one is not `now`'s: zero
    card_master_points and store the week. Returns True when the stored points
    changed (they were not 0)."""
    row = conn.execute(
        "SELECT card_master_points, card_master_week FROM players WHERE id = ?",
        (int(pid),)).fetchone()
    if row is None:
        raise ValueError(f"player {pid} not found")
    wk = week(now)
    if row["card_master_week"] == wk:
        return False
    conn.execute(
        "UPDATE players SET card_master_points = 0, card_master_week = ? WHERE id = ?",
        (wk, int(pid)))
    if commit:
        conn.commit()
    return int(row["card_master_points"]) != 0


def tickets_per_draw(cfg: Config, kind: int) -> int:
    """floor(gem / rate): gem the second field of CARD_COST_*, rate the
    item_buy_info row of (77, 0) (CardOpenPanel.lua:635-655)."""
    cost_key = TYPES[int(kind)][0]
    raw = _var(cfg, cost_key)
    parts = raw.split(",")
    if len(parts) != 2:
        raise KeyError(f"variables {cost_key} {raw!r} is not 'prop,gem'")
    gem = int(parts[1])
    rows = cfg.conn("item_buy_info").execute(
        "SELECT rate FROM item_buy_info WHERE category = ? AND refer = 0",
        (TICKET_CATEGORY,)).fetchall()
    if len(rows) != 1 or not int(rows[0]["rate"] or 0) > 0:
        raise KeyError(f"item_buy_info needs one ({TICKET_CATEGORY}, 0) row with a rate,"
                       f" found {[tuple(r) for r in rows]}")
    return gem // int(rows[0]["rate"])


def _state(conn: sqlite3.Connection, pid: int, now: float) -> tuple[sqlite3.Row, int, dict]:
    """(player row, this week's points, {event_id: used} of this week)."""
    row = conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()
    wk = week(now)
    points = int(row["card_master_points"]) if row["card_master_week"] == wk else 0
    used = {int(r["event_id"]): int(r["used"]) for r in conn.execute(
        "SELECT event_id, used FROM card_master_claims WHERE player_id = ? AND week = ?",
        (int(pid), wk))}
    return row, points, used


def _have(conn: sqlite3.Connection, pid: int, entry: int) -> int:
    r = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                     (int(pid), int(entry))).fetchone()
    return int(r["amount"]) if r else 0


def _affordable(conn: sqlite3.Connection, pid: int, ev: dict) -> bool:
    return all(_have(conn, pid, e) >= n for e, n in ev["sources"])


def _box_status(box: dict, points: int, used: dict) -> int:
    if used.get(box["event_id"], 0):
        return 2
    return 1 if points >= box["need"] else 0


def _event(registry: Registry, event_id: int, title: str, desc: str, prize, progress: int,
           complete: int, status: int, sort: int, convert: bool, sources=()):
    msg = registry.message_class("ClientActivityEvent")(
        event_id=event_id, title=title, icon=0, catalog=0, where=0, desc=desc,
        progress=int(progress), complete_progress=int(complete),
        event_status=int(status), sort=sort, is_convert=convert,
    )
    group = msg.prizes.add(group_id=1)
    group.prizes.add(category=prize[0], refer=prize[1], amount=prize[2])
    for entry, amount in sources:
        msg.sources.add(category=CATEGORY_ITEM, refer=entry, amount=amount)
    fill_required(msg)
    return msg


def _exchange_event(registry: Registry, ev: dict, used: int, sort: int):
    return _event(registry, ev["event_id"], ev["title"], "Trade the cards for the prize.",
                  ev["prize"], used, ev["cap"], 0, sort, True, ev["sources"])


def _box_event(registry: Registry, box: dict, points: int, status: int, sort: int):
    return _event(registry, box["event_id"], f"{box['need']} Points",
                  f"Reach {box['need']} points this week.", box["prize"], points,
                  box["need"], status, sort, False)


def activity(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int,
             now: float):
    """The ClientActivity of `now`'s week. Reads only."""
    _row, points, used = _state(conn, pid, now)
    msg = registry.message_class("ClientActivity")(
        activity_id=ACTIVITY_ID, start_time=vip.week_start_epoch(now),
        end_time=vip.next_week_epoch(now), icon=0, title="Card Master",
        short_title="Card Master",
        desc="Draw poker cards with tickets, trade sets of cards for prizes and"
             " open the point boxes. Points, boxes and trades reset every Monday 05:00.",
    )
    sort = 0
    for ev in EXCHANGES:
        sort += 1
        msg.events.append(_exchange_event(registry, ev, used.get(ev["event_id"], 0), sort))
    for box in BOXES:
        sort += 1
        msg.events.append(_box_event(registry, box, points, _box_status(box, points, used), sort))
    fill_required(msg)
    return msg


def slots(cfg: Config, conn: sqlite3.Connection, pid: int, now: float) -> dict[int, int]:
    """The poll's red-point slots 24-27: the button always, then the exchange,
    box and draw dots (GameToolsBtnPanel.lua:868-880). Reads only."""
    row, points, used = _state(conn, pid, now)
    exchange = any(used.get(ev["event_id"], 0) < ev["cap"] and _affordable(conn, pid, ev)
                   for ev in EXCHANGES)
    box = any(_box_status(b, points, used) == 1 for b in BOXES)
    draw = int(row["card_master_gacha"]) >= tickets_per_draw(cfg, 1)
    return {SLOT_SHOW: 1, SLOT_EXCHANGE: int(exchange), SLOT_BOX: int(box), SLOT_DRAW: int(draw)}


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config,
    clock: Callable[[], float] | None = None, rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _res(name: str):
        res = registry.message_class(name)()
        fill_required(res)
        return res

    def _refuse(session: Session, res, cmd: int, pid: int, status: int, why: str):
        conn.rollback()
        log.warning("5_%d player %d refused %d: %s", cmd, pid, status, why)
        session.reply_status = status
        return res

    def _counts(pid: int) -> dict:
        row = conn.execute(
            "SELECT card_master_gacha, card_master_points FROM players WHERE id = ?",
            (pid,)).fetchone()
        return {"card_master_gacha": int(row["card_master_gacha"]),
                "card_master_points": int(row["card_master_points"])}

    # 5_2749 CardMasterMainReq {} -> {activity}
    def main(session: Session, req):
        pid, now = _pid(session), now_of()
        res = registry.message_class("CardMasterMainRes")()
        mark = len(session.outbox)
        try:
            changed = roll_week(conn, pid, now, commit=False)
            res.activity.CopyFrom(activity(registry, cfg, conn, pid, now))
            fill_required(res)
            counts = _counts(pid)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        if changed:
            notify.player_changed(registry, session, counts)
        return res

    # 5_2753 CardMasterGachaReq {activity_id, type, count} -> {prizes}
    def draw(session: Session, req):
        pid, now = _pid(session), now_of()
        kind, count = int(req.type), int(req.count)
        res = _res("CardMasterGachaRes")
        mark = len(session.outbox)
        try:
            roll_week(conn, pid, now, commit=False)
            if int(req.activity_id) != ACTIVITY_ID:
                return _refuse(session, res, 2753, pid, STATUS_CLOSED,
                               f"activity {req.activity_id}")
            if kind not in TYPES or count not in COUNTS:
                return _refuse(session, res, 2753, pid, STATUS_BAD_REQUEST,
                               f"type {kind} count {count}")
            _cost_key, point_key, drop_key = TYPES[kind]
            need = count * tickets_per_draw(cfg, kind)
            have = int(conn.execute("SELECT card_master_gacha FROM players WHERE id = ?",
                                    (pid,)).fetchone()["card_master_gacha"])
            if have < need:
                return _refuse(session, res, 2753, pid, STATUS_NO_TICKETS,
                               f"{have} tickets, {need} needed")
            drop_id = int(_var(cfg, drop_key))
            points = count * int(_var(cfg, point_key))
            prizes: list[tuple[int, int, int]] = []
            for _ in range(count):
                prizes.extend(drops.as_triples(drops.roll(cfg, drop_id, rng)))
            conn.execute(
                "UPDATE players SET card_master_gacha = card_master_gacha - ?,"
                " card_master_points = card_master_points + ? WHERE id = ?",
                (need, points, pid))
            out = item.grant_prizes(conn, cfg, pid, prizes, commit=False)
            for category, refer, amount in prizes:
                res.prizes.add(category=category, refer=refer, amount=amount)
            counts = _counts(pid)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        item.announce(registry, session, out)
        notify.items_changed(registry, session, out["items"])
        notify.player_changed(registry, session, counts)
        log.info("player %d drew %d x type %d for %d tickets: %s (+%d points)",
                 pid, count, kind, need, prizes, points)
        return res

    # 5_2751 CardMasterConvertReq {activity_id, event_id} -> {prizes, event}
    def exchange(session: Session, req):
        pid, now = _pid(session), now_of()
        event_id = int(req.event_id)
        res = _res("CardMasterConvertRes")
        mark = len(session.outbox)
        try:
            roll_week(conn, pid, now, commit=False)
            if int(req.activity_id) != ACTIVITY_ID:
                return _refuse(session, res, 2751, pid, STATUS_CLOSED,
                               f"activity {req.activity_id}")
            ev = _EXCHANGE_BY_ID.get(event_id)
            if ev is None:
                return _refuse(session, res, 2751, pid, STATUS_BAD_REQUEST,
                               f"no exchange {event_id}")
            _row, _points, used = _state(conn, pid, now)
            done = used.get(event_id, 0)
            if done >= ev["cap"]:
                return _refuse(session, res, 2751, pid, STATUS_NO_EXCHANGES,
                               f"exchange {event_id} used {done}/{ev['cap']}")
            if not _affordable(conn, pid, ev):
                return _refuse(session, res, 2751, pid, STATUS_NOT_ENOUGH_ITEMS,
                               f"exchange {event_id} cards short")
            left = {}
            for entry, amount in ev["sources"]:
                left[entry] = db.take_item(conn, pid, entry, amount, commit=False)
            out = item.grant_prizes(conn, cfg, pid, [ev["prize"]], commit=False)
            conn.execute(
                "INSERT INTO card_master_claims (player_id, week, event_id, used)"
                " VALUES (?, ?, ?, 1) ON CONFLICT(player_id, week, event_id)"
                " DO UPDATE SET used = used + 1", (pid, week(now), event_id))
            res.prizes.add(category=ev["prize"][0], refer=ev["prize"][1],
                           amount=ev["prize"][2])
            res.event.CopyFrom(_exchange_event(registry, ev, done + 1,
                                               EXCHANGES.index(ev) + 1))
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        for entry, amount in out["items"]:
            left[entry] = amount
        item.announce(registry, session, out)
        notify.items_changed(registry, session, list(left.items()))
        log.info("player %d exchanged %d (%d/%d this week) for %s",
                 pid, event_id, done + 1, ev["cap"], ev["prize"])
        return res

    # 5_2755 CardMasterPointsAwardReq {activity_id, event_id} -> {prizes}
    def box(session: Session, req):
        pid, now = _pid(session), now_of()
        event_id = int(req.event_id)
        res = _res("CardMasterPointsAwardRes")
        mark = len(session.outbox)
        try:
            roll_week(conn, pid, now, commit=False)
            if int(req.activity_id) != ACTIVITY_ID:
                return _refuse(session, res, 2755, pid, STATUS_CLOSED,
                               f"activity {req.activity_id}")
            b = _BOX_BY_ID.get(event_id)
            if b is None:
                return _refuse(session, res, 2755, pid, STATUS_BAD_REQUEST,
                               f"no box {event_id}")
            _row, points, used = _state(conn, pid, now)
            if points < b["need"]:
                return _refuse(session, res, 2755, pid, STATUS_NO_POINTS,
                               f"box {event_id}: {points}/{b['need']} points")
            if used.get(event_id, 0):
                return _refuse(session, res, 2755, pid, STATUS_CLAIMED,
                               f"box {event_id} claimed")
            out = item.grant_prizes(conn, cfg, pid, [b["prize"]], commit=False)
            conn.execute(
                "INSERT INTO card_master_claims (player_id, week, event_id, used)"
                " VALUES (?, ?, ?, 1)", (pid, week(now), event_id))
            res.prizes.add(category=b["prize"][0], refer=b["prize"][1], amount=b["prize"][2])
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        item.announce(registry, session, out)
        notify.items_changed(registry, session, out["items"])
        log.info("player %d claimed box %d at %d points: %s", pid, event_id, points, b["prize"])
        return res

    return {
        (5, 2749): main,
        (5, 2751): exchange,
        (5, 2753): draw,
        (5, 2755): box,
    }
