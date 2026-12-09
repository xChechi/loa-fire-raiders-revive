"""Goddess flip cards 女神翻牌 (function 90270): 5_2895 QueryFlipCardsActivityReq,
5_2897 FlipCardsActivityReq and 5_2899 RefreshFlipCardsActivityReq (plan B2
Wave 18, B6; O-W18-9).

The game is a memory match, as the client plays it (plan "settled 4"; paths
under .stock/assets/scripts/app/game/view/ui/):
- 12 cards = the six FLIP_PRIZES twice, shuffled per deal. Indexes are 1-based
  (HeroFlopUI.lua:251-266, flop/HeroFlopItem.lua:15). is_get per card: 0 face
  down, 1 matched (front and the "claimed" stamp), 2 face up, pending (front,
  no stamp) (HeroFlopItem.lua:31-58, 80-88).
- Every click sends 5_2897 {idx} after lastIndex = currIndex; currIndex = idx
  (sendClickMsg, HeroFlopUI.lua:483-487), and every flip pays: a coupon
  1210900 when one is owned (taken first, as the client does at :276-284),
  else FLIP_CARDS_DIAMOND_COST diamonds.
- The first card of a pair stays face up and pays nothing. A second card of
  the same prize turns both to 1 and pays the prize once; a different prize
  turns both back to 0 and pays nothing (updateCardBg / cardSame / actionFlop2,
  :337-447).
- The double rule: a x1 match arms x2 for the next match, the x2 payout
  disarms it, a miss leaves it as it is. The 5_2898 listener reads only
  next_double_reward and only ever arms (:295-315), so the Res carries the arm
  state from BEFORE the flip; the client learns of a fresh arm on the next
  flip. Sending the post-match value would show x2 on the match that only
  armed it. is_get in the Res is read by no client code; it is the flipped
  card's new state, for logs and tests.
- A refresh (5_2899) deals anew and keeps the arm, because the client keeps
  isActive across it (:317-334). One free deal a day at 05:00 local
  (db.day_key(5)), up to FLIP_CARDS_REFRESH_TOTAL_TIMES paid refreshes.
- A pending card survives a new session: the query keeps it and the client
  restores it at construction (currIndex = the first is_get 2, :19, :568-575).
- Across 05:00 with the window open (the client never re-queries while it is
  open): a flip always acts on the stored deal, so the server keeps matching
  the board the window shows. A refresh whose stored day is older than today
  deals the new board and stamps day = today with refresh_times = 1: the paid
  board starts today's count, so reopening keeps it. Otherwise the next query
  deals the new day.

Rebalance (O-W18-9): every amount x FLIP_FACTOR 2, so a perfect-memory player
gets back ~100.8 % of the flip cost (seeded Monte-Carlo, 20,000 deals, 18.335
flips a deal; tests/test_flipcards.py runs it); an average memory returns
less, a mild sink.

Header refusals of 5_2897 (no status field, so session.reply_status). After
one the client's isCan stays false (HeroFlopUI.lua:270-283, 322: only the
5_2898 listener path and a refusal it floats itself set it back), and every
later click floats h20056 until the window is reopened. So 5_2897 is refused
only where the client itself does not send in normal play:
- 338160 翻牌奖励已领取, idx outside 1..12: the client sends only the index
  of one of its 12 HeroFlopItems;
- 338160, the card is matched (1) or the pending card (2): a HeroFlopItem
  dispatches its click only while `haveOpen` is false (HeroFlopItem.lua:71),
  and both states are drawn open (:36-37, updateBg at :79);
- 327938 钻石不足: the client holds no coupon and fewer diamonds than the cost;
  it floats h17021 itself and does not send (HeroFlopUI.lua:277-283).
Only a stale client view (diamonds or coupons changed outside the window while
it is open) reaches these. A day turning while the window is open changes
nothing: the flip still plays the board the window shows.

Transactions (rule 9): the query is read-only apart from its own day roll; a
flip and a refresh do the payment, the grant, the row write and
vip.settle(commit=False) in one transaction (plus a first deal when the player
has no row at all), and a refusal rolls it all back.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from typing import Callable

from server import db
from server.config import Config
from server.modules import item, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.flipcards")

STATUS_CLAIMED = 338160              # language.db 翻牌奖励已领取
STATUS_NO_REFRESH_LEFT = 338161      # language.db 翻牌刷新次数已达上限
STATUS_NOT_ENOUGH_DIAMONDS = 327938  # language.db 钻石不足

FLIP_COUPON = 1210900  # 女神翻牌券
CARDS = 12

# O-W18-9: the six base prizes (category, refer, amount), each worth about 616
# diamonds at stock prices; all six (refer, amount) pairs differ, because the
# client matches on refer/category and amount (HeroFlopUI.lua:339-345, 361-377).
FLIP_PRIZES = (
    (20, 1120, 50),  # 大经验药水: store 2, merchandise 200010, 10 for 125 -> 625
    (20, 1130, 6),   # 大经验药瓶: store 2, merchandise 200013, 10 for 875 -> 525
    (20, 1210, 3),   # 符文晶石(中): store 2, merchandise 200012, 1 for 175 -> 525
    (20, 1220, 1),   # 符文晶石(大): store 2, merchandise 200014, 1 for 910 -> 910
    (20, 1600, 40),  # 护佑晶石: store 12, merchandise 1107350, 40 for 560 -> 560
    (20, 2500, 1),   # 神魂召唤券: item_buy_info rate 550 -> 550
)
FLIP_FACTOR = 2  # O-W18-9 rebalance: perfect memory gets back ~100.8 % of the flip cost


def _var(cfg: Config, key: str) -> int:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables has no {key}")
    return int(float(raw))


def _deal(rng: random.Random) -> tuple[list[int], list[int]]:
    """cards = the six prize indexes twice, shuffled; opened = 12 zeros."""
    cards = [k for k in range(len(FLIP_PRIZES)) for _ in (0, 1)]
    rng.shuffle(cards)
    return cards, [0] * CARDS


def _load(conn: sqlite3.Connection, pid: int) -> dict | None:
    r = conn.execute("SELECT * FROM flip_cards WHERE player_id = ?", (int(pid),)).fetchone()
    if r is None:
        return None
    return {
        "day": str(r["day"]), "cards": json.loads(r["cards"]),
        "opened": json.loads(r["opened"]), "refresh_times": int(r["refresh_times"]),
        "double_next": int(r["double_next"]), "last_idx": int(r["last_idx"]),
    }


def _save(conn: sqlite3.Connection, pid: int, st: dict) -> None:
    conn.execute(
        "INSERT INTO flip_cards (player_id, day, cards, opened, refresh_times,"
        " double_next, last_idx) VALUES (?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(player_id) DO UPDATE SET day = excluded.day,"
        " cards = excluded.cards, opened = excluded.opened,"
        " refresh_times = excluded.refresh_times, double_next = excluded.double_next,"
        " last_idx = excluded.last_idx",
        (int(pid), st["day"], json.dumps(st["cards"]), json.dumps(st["opened"]),
         int(st["refresh_times"]), int(st["double_next"]), int(st["last_idx"])),
    )


def _redeal(st: dict, rng: random.Random) -> None:
    """A new deal in place; double_next is kept (the client keeps isActive)."""
    st["cards"], st["opened"] = _deal(rng)
    st["last_idx"] = 0


def _roll_day(conn: sqlite3.Connection, pid: int, now: float,
              rng: random.Random) -> dict:
    """The stored state, with a free deal and refresh_times 0 when the 05:00
    day has turned (or there is no row yet). Writes without committing."""
    day = db.day_key(vip.RESET_HOUR, now)
    st = _load(conn, pid)
    if st is not None and st["day"] == day:
        return st
    st = st or {"double_next": 0}
    st["day"], st["refresh_times"] = day, 0
    _redeal(st, rng)
    _save(conn, pid, st)
    return st


def _dealt(conn: sqlite3.Connection, pid: int, now: float,
           rng: random.Random) -> dict:
    """The board the open window shows, for a flip or a refresh: the stored
    deal whatever its day (only the query deals a new day). A first deal is
    made only when there is no row at all. Writes without committing."""
    st = _load(conn, pid)
    return st if st is not None else _roll_day(conn, pid, now, rng)


def _add_prizes(res, cards: list[int]) -> None:
    for k in cards:
        category, refer, amount = FLIP_PRIZES[k]
        res.show_prize.add(category=category, refer=refer, amount=amount * FLIP_FACTOR)


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config,
    clock: Callable[[], float] | None = None, rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    rng = rng or random.Random()

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    # 5_2895 QueryFlipCardsActivityReq {} -> {is_get, show_prize, refresh_times,
    # next_double_reward, deadline}
    def query(session: Session, req):
        pid, now = _pid(session), now_of()
        st = _roll_day(conn, pid, now, rng)
        conn.commit()
        res = registry.message_class("QueryFlipCardsActivityRes")()
        res.is_get.extend(int(v) for v in st["opened"])
        _add_prizes(res, st["cards"])
        res.refresh_times = int(st["refresh_times"])
        res.next_double_reward = int(st["double_next"])
        res.deadline = vip.next_day_epoch(vip.RESET_HOUR, now)
        fill_required(res)
        return res

    # 5_2897 FlipCardsActivityReq {idx} -> {next_double_reward, is_get}
    def flip(session: Session, req):
        pid, now = _pid(session), now_of()
        idx = int(req.idx)
        res = registry.message_class("FlipCardsActivityRes")()
        fill_required(res)

        def refuse(status: int, why: str):
            conn.rollback()
            log.warning("5_2897 player %d idx %d refused %d: %s", pid, idx, status, why)
            session.reply_status = status
            return res

        mark = len(session.outbox)
        try:
            st = _dealt(conn, pid, now, rng)
            # opened != 0 is the matched card (1) or the pending one (2, == last_idx).
            if not 1 <= idx <= CARDS:
                return refuse(STATUS_CLAIMED, "outside 1..12")
            if st["opened"][idx - 1] != 0:
                return refuse(STATUS_CLAIMED, f"card state {st['opened'][idx - 1]}")
            coupon_cost = _var(cfg, "FLIP_CARDS_COUPON_COST")
            row = conn.execute(
                "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                (pid, FLIP_COUPON)).fetchone()
            coupons = int(row["amount"]) if row else 0
            coupon_left = diamond_cost = None
            if coupons >= coupon_cost:
                coupon_left = db.take_item(conn, pid, FLIP_COUPON, coupon_cost, commit=False)
            else:
                diamond_cost = _var(cfg, "FLIP_CARDS_DIAMOND_COST")
                have = int(conn.execute(
                    "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()["diamond"])
                if have < diamond_cost:
                    return refuse(STATUS_NOT_ENOUGH_DIAMONDS,
                                  f"{have} diamonds, {diamond_cost} needed")
                db.spend(conn, pid, diamond=diamond_cost, commit=False)
            d = int(st["double_next"])
            out = None
            last = int(st["last_idx"])
            if last == 0:
                st["opened"][idx - 1] = 2
                st["last_idx"] = idx
                state = 2
            elif st["cards"][last - 1] == st["cards"][idx - 1]:
                st["opened"][last - 1] = st["opened"][idx - 1] = 1
                category, refer, amount = FLIP_PRIZES[st["cards"][idx - 1]]
                amount *= FLIP_FACTOR * (2 if d else 1)
                out = item.grant_prizes(conn, cfg, pid, [(category, refer, amount)],
                                        commit=False)
                st["double_next"] = 0 if d else 1
                st["last_idx"] = 0
                state = 1
            else:
                st["opened"][last - 1] = st["opened"][idx - 1] = 0
                st["last_idx"] = 0
                state = 0
            _save(conn, pid, st)
            level, xp = vip.settle(conn, pid, commit=False)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        pairs = []
        if coupon_left is not None:
            pairs.append((FLIP_COUPON, coupon_left))
        if out is not None:
            pairs.extend(out["items"])
            item.announce(registry, session, out)
        notify.items_changed(registry, session, pairs)
        if diamond_cost is not None:
            diamond = conn.execute(
                "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()["diamond"]
            notify.player_changed(registry, session, {"diamond": int(diamond)})
        vip.announce(registry, cfg, session, level, xp)
        log.info("player %d flipped card %d (prize %d) -> state %d, armed %d -> %d,"
                 " paid %s", pid, idx, st["cards"][idx - 1], state, d, st["double_next"],
                 "a coupon" if coupon_left is not None else f"{diamond_cost} diamonds")
        res.next_double_reward = d
        res.is_get = state
        return res

    # 5_2899 RefreshFlipCardsActivityReq {} -> {refresh_times, show_prize}
    def refresh(session: Session, req):
        pid, now = _pid(session), now_of()
        res = registry.message_class("RefreshFlipCardsActivityRes")()
        fill_required(res)

        def refuse(status: int, why: str):
            conn.rollback()
            log.warning("5_2899 player %d refused %d: %s", pid, status, why)
            session.reply_status = status
            return res

        mark = len(session.outbox)
        try:
            st = _dealt(conn, pid, now, rng)
            today = db.day_key(vip.RESET_HOUR, now)
            if st["day"] < today:
                # A window left open across 05:00: this paid deal starts today's
                # count (refresh_times 1 below), so the next query keeps it.
                st["day"], st["refresh_times"] = today, 0
            total = _var(cfg, "FLIP_CARDS_REFRESH_TOTAL_TIMES")
            if st["refresh_times"] >= total:
                return refuse(STATUS_NO_REFRESH_LEFT, f"{st['refresh_times']}/{total} used")
            cost = _var(cfg, "FLIP_CARDS_REFRESH_DIAMOND_COST")
            have = int(conn.execute(
                "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()["diamond"])
            if have < cost:
                return refuse(STATUS_NOT_ENOUGH_DIAMONDS, f"{have} diamonds, {cost} needed")
            db.spend(conn, pid, diamond=cost, commit=False)
            _redeal(st, rng)
            st["refresh_times"] += 1
            _save(conn, pid, st)
            level, xp = vip.settle(conn, pid, commit=False)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        notify.player_changed(registry, session, {"diamond": have - cost})
        vip.announce(registry, cfg, session, level, xp)
        log.info("player %d refreshed the flip cards for %d diamonds (%d/%d today)",
                 pid, cost, st["refresh_times"], total)
        res.refresh_times = int(st["refresh_times"])
        _add_prizes(res, st["cards"])
        return res

    return {
        (5, 2895): query,
        (5, 2897): flip,
        (5, 2899): refresh,
    }
