"""The mystery merchant (神秘商人): store 2, pushed on energy spent (O-W2-11).

store_info(2): merchandise_amount 12, appeared_type 2, min/max_appeared_cost
120/600, appeared_rate 0.05, stay_time 3600, vip_buy_level 14.
MAX_SHOW_STORE_TIMES is 1 per day; function(10350).unlock_level is 16
(FunctionType.MYSTERYSTORE_TYPE, FunctionType.lua:73).

- Energy spent since the last appearance accumulates in players.mystery_energy.
  From min_appeared_cost on every spend rolls appeared_rate; at
  max_appeared_cost the merchant appears for sure.
- energy_use (ClientDailyStats field 9) and mystery_shown (show_store_times,
  field 8) belong to players.mystery_day and start again at midnight; this
  module writes mystery_day = today whenever it updates them.
- An appearance pushes 5_2020 ShowStoreNotify {store, onEnergyCost = true}
  (RPGGame.lua:846-885). The client keeps store.lastappear/stay_time and
  opens the shop only while lastappear + stay_time - now > 0, or always when
  stay_time is 0 (FunctionType.lua:598-620). Store 2 is permanent (stay_time
  0) only for VIP >= vip_buy_level (14) **and** after the player bought it
  with 5_2133 BuyStoreReq for buy_cost (6880 diamonds), players.mystery_bought
  (O-W19-2, Wave 19 B2; this replaces Wave 2's free permanence at VIP 14).
  A stay kept free before Wave 19 (mystery_stay 0, mystery_appear > 0,
  mystery_bought 0) is grandfathered: 5_2133 sets mystery_bought = 1 with no
  charge and the same push (O-W21-3, Wave 21 B3).
- 5_2133 answers BuyStoreRes {status} and, after it, pushes 5_2020
  {store 2, stay_time 0, onEnergyCost false}: without that push the client
  keeps its expired stay and the shop does not open (run 35a P1). Known
  cosmetic, not fixed: when the push lands while the merchant's 1 s walk-in
  (MysteryEnterAction) still runs, updateMystery snaps him to MysteryPos[2],
  so he and his stall end centre-stage behind the heroes instead of at the
  right (run 35a P1b).
- When the stay runs out the client sends 5_2129 {type 2, op 1}
  ("到了要给后端发查询消息才会触发离开消息", GameSceneOtherPanel.lua:75-92); the
  shop answers it with 5_2022 DisapperStoreNotify {store 2} (RPGGame.lua:937)
  through `expire`.

The celestial merchant (神界商人), store 7, is store 2's twin with its own
numbers and counters (plan B2 Wave 3 A3, O-W3-3): store_info(7)
merchandise_amount 6, min/max_appeared_cost 200/400, appeared_rate 0.005,
stay_time 3600; function(10370).unlock_level is 19 (FunctionType.LEGENDS_TYPE,
opened with 5_2129 {type 7, op 1}, FunctionType.lua:1401-1404). It keeps
players.legends_*, has its own MAX_SHOW_STORE_TIMES per day and is never
permanent (the VIP rule of FunctionType.lua:1184-1193 names store 2 only).
Its appearance is the same 5_2020 push with store 7 (RPGGame.lua:884-911); the
client opens UI_LEGENDS only while legendsAppearTime + legendsStayTime > now
(FunctionType.lua:619-627), re-asks 5_2129 {type 7} when the time runs out
(GameSceneOtherPanel.lua:95-105) and leaves on 5_2022 {store 7}
(RPGGame.lua:955-962). "Send away" is 5_2589 ExitSoulStoreReq {}
(LegendsUI.lua:156-162), which ends the stay at once (`send_away`).
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, NamedTuple

from server import db
from server.config import Config
from server.modules import guild, notify, shop, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required

if TYPE_CHECKING:
    from server.settings import Settings

log = logging.getLogger("loa.mystery")

STORE = 2
FUNCTION = 10350          # FunctionType.MYSTERYSTORE_TYPE
DAY_HOUR = 0              # the counters reset at midnight (A6)
LEGENDS_STORE = 7
LEGENDS_FUNCTION = 10370  # FunctionType.LEGENDS_TYPE, 神界商人

# Wave 19 B2, 5_2133 (O-W19-2): the language.db refusals.
STATUS_VIP_LOW = 327951
STATUS_NO_DIAMOND = 327938
STATUS_STORE_BOUGHT = 329987  # language.db 商店已经购买


class _Columns(NamedTuple):
    """The players columns and unlock function of one merchant."""
    energy: str
    appear: str
    stay: str
    shown: str
    function: int


COLUMNS = {
    STORE: _Columns("mystery_energy", "mystery_appear", "mystery_stay",
                    "mystery_shown", FUNCTION),
    LEGENDS_STORE: _Columns("legends_energy", "legends_appear", "legends_stay",
                            "legends_shown", LEGENDS_FUNCTION),
}

_default_rng = random.SystemRandom()


def is_permanent(store_row, player: sqlite3.Row) -> bool:
    """Store 2 stays open for good (FunctionType.lua:1184-1193) at VIP >=
    vip_buy_level once the player bought it with 5_2133 (O-W19-2)."""
    return (int(player["vip"]) >= int(store_row["vip_buy_level"])
            and int(player["mystery_bought"]) == 1)


def present(player: sqlite3.Row, now: float, store: int = STORE) -> bool:
    col = COLUMNS[store]
    appear, stay = int(player[col.appear]), int(player[col.stay])
    return appear > 0 and (stay == 0 or now < appear + stay)


def expire(conn: sqlite3.Connection, cfg: Config, registry: Registry, session: Session,
           player: sqlite3.Row, now: float,
           stores: tuple[int, ...] = (STORE, LEGENDS_STORE)) -> bool:
    """Queue 5_2022 {store} for each of `stores` whose stay has run out, once:
    the appearance is then cleared (appear and stay 0, as before any
    appearance), so a later login or query does not announce it again.
    Store 2 never leaves a player for whom it is permanent (VIP), even when
    an older timed stay has run out."""
    left = False
    for store in stores:
        col = COLUMNS[store]
        appear, stay = int(player[col.appear]), int(player[col.stay])
        if appear <= 0 or stay <= 0 or now < appear + stay:
            continue
        if store == STORE and is_permanent(cfg.store(STORE), player):
            continue
        msg = registry.message_class("DisapperStoreNotify")(store=store)
        fill_required(msg)
        session.queue(5, 2022, msg)
        conn.execute(
            f"UPDATE players SET {col.appear} = 0, {col.stay} = 0 WHERE id = ?",
            (int(player["id"]),),
        )
        conn.commit()
        log.info("merchant of store %d left player %d (appeared %d, stay %d)",
                 store, int(player["id"]), appear, stay)
        left = True
    return left


def restore(conn: sqlite3.Connection, cfg: Config, registry: Registry, session: Session,
            player: sqlite3.Row, now: float) -> None:
    """At login, re-send 5_2020 {store, onEnergyCost false} for each merchant
    whose stay is still running (run 14). The client holds a stay only in
    g_roleData.mystery/legendsStayTime and ...AppearTime, which only 5_2020
    sets (RPGGame.lua:870-872, 901-903; MysteryUI.lua:272); QueryMyselfRes
    carries nothing for them. After a relaunch they are 0, LegendsUI sees the
    stay as over and closes, and the 5_2130 answer opens it again in a loop
    (LegendsUI.lua:343-373, FunctionType.lua:619-627). onEnergyCost false
    places the merchant at once, without the walk-in (RPGGame.lua:904-910)."""
    pid = int(player["id"])
    for store in (STORE, LEGENDS_STORE):
        if not present(player, now, store):
            continue
        col = COLUMNS[store]
        row = conn.execute(
            "SELECT * FROM stores WHERE player_id = ? AND store = ?", (pid, store)
        ).fetchone()
        if row is None:
            log.warning("store %d stay of player %d not re-sent at login: no stores row",
                        store, pid)
            continue
        stone = None
        if store == LEGENDS_STORE:
            stone = int(player["legends_item"]) or soul_stone(conn, cfg, pid, _default_rng)
            if stone is None:
                log.warning("store 7 stay of player %d not re-sent at login: no soul stone"
                            " to name", pid)
                continue
            conn.execute("UPDATE players SET legends_item = ? WHERE id = ?", (stone, pid))
            conn.commit()
        msg = registry.message_class("ShowStoreNotify")(onEnergyCost=False)
        msg.store.CopyFrom(shop.client_store(
            registry, cfg.store(store), row, int(player[col.appear]), int(player[col.stay]),
            stone,
        ))
        fill_required(msg)
        session.queue(5, 2020, msg)
        log.info("merchant of store %d still in town for player %d: 5_2020 re-sent",
                 store, pid)


def grant_legacy_stay(conn: sqlite3.Connection, cfg: Config, player: sqlite3.Row,
                      now: float, rng=None) -> bool:
    """REQ-generic-5: a free stay from before Wave 19 (mystery_stay 0,
    mystery_appear > 0, mystery_bought 0) at VIP >= vip_buy_level is marked
    bought at login with no charge, as the free 5_2133 path does (O-W21-3),
    so the client never offers it the Purchase panel with store_info(2)'s
    "Cost 6880" (PurchasePanel.lua:67-88). A missing stores row gets fresh
    slots, as 5_2133 does, so restore's 5_2020 can carry the shop. Commits;
    True when converted."""
    pid = int(player["id"])
    store_row = cfg.store(STORE)
    if not (int(player["mystery_stay"]) == 0 and int(player["mystery_appear"]) > 0
            and int(player["mystery_bought"]) == 0
            and int(player["vip"]) >= int(store_row["vip_buy_level"])):
        return False
    conn.execute("UPDATE players SET mystery_bought = 1 WHERE id = ?", (pid,))
    if conn.execute("SELECT 1 FROM stores WHERE player_id = ? AND store = ?",
                    (pid, STORE)).fetchone() is None:
        slots = json.dumps(shop.generate_slots(conn, cfg, player, store_row,
                                               _default_rng if rng is None else rng))
        conn.execute(
            "INSERT INTO stores (player_id, store, lastupdate, slots, refresh_used,"
            " refresh_day) VALUES (?, ?, ?, ?, 0, ?)",
            (pid, STORE, int(now), slots, db.day_key(DAY_HOUR, int(now))),
        )
    conn.commit()
    log.info("player %d: legacy free merchant stay marked bought at login, no charge"
             " (REQ-generic-5)", pid)
    return True


def send_away(conn: sqlite3.Connection, pid: int, now: float) -> None:
    """5_2589: end store 7's stay now, so that appear + stay <= now. A stay of
    0 would mean "permanent", so a stay sent away in its first second moves
    the appearance one second back instead."""
    player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    appear = int(player["legends_appear"])
    if appear <= 0:
        log.info("5_2589 for player %d with no celestial merchant", pid)
        return
    stay = int(now) - appear
    if stay <= 0:
        appear, stay = int(now) - 1, 1
    conn.execute(
        "UPDATE players SET legends_appear = ?, legends_stay = ? WHERE id = ?",
        (appear, stay, pid),
    )
    conn.commit()
    log.info("celestial merchant sent away by player %d", pid)


def soul_stone(conn: sqlite3.Connection, cfg: Config, pid: int, rng) -> int | None:
    """The soul stone store 7 takes this stay ("今天我想要…灵魂石",
    GameSceneOtherPanel.lua:428-431): an item_diamond_info entry, picked at
    random among those the player owns, or among all of them when the player
    owns none. The client names it but not how it is chosen; this rule is the
    server's own (run 13 fix). None when the table is empty."""
    entries = cfg.item_diamond_entries()
    if not entries:
        log.warning("item_diamond_info is empty: store 7 has no soul stone to take")
        return None
    owned = {int(r["entry"]) for r in db.items_of(conn, pid) if int(r["amount"]) > 0}
    pool = [e for e in entries if e in owned] or entries
    return pool[rng.randrange(len(pool))]


def on_energy_spent(
    conn: sqlite3.Connection,
    cfg: Config,
    registry: Registry,
    session: Session,
    pid: int,
    amount: int,
    rng=None,
    now: float | None = None,
) -> bool:
    """Count `amount` energy spent, feed it to the guild's activity
    (guild.add_energy_activity, O-W6-7) and maybe bring store 2, then store 7.
    True when either appeared (one 5_2020 queued per appearance)."""
    rng = _default_rng if rng is None else rng
    now = time.time() if now is None else float(now)
    today = db.day_key(DAY_HOUR, now)
    player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    if player["mystery_day"] != today:
        conn.execute(
            "UPDATE players SET energy_use = 0, mystery_shown = 0, mystery_day = ?"
            " WHERE id = ?", (today, pid),
        )
    if player["legends_day"] != today:
        conn.execute(
            "UPDATE players SET legends_shown = 0, legends_day = ? WHERE id = ?",
            (today, pid),
        )
    conn.execute(
        "UPDATE players SET energy_use = energy_use + ?,"
        " mystery_energy = mystery_energy + ?, legends_energy = legends_energy + ?"
        " WHERE id = ?",
        (int(amount), int(amount), int(amount), pid),
    )
    # O-W6-7: the same spend feeds the guild; one commit covers both.
    guild.add_energy_activity(conn, cfg, registry, session, pid, int(amount), now=now,
                              commit=False)
    conn.commit()
    appeared = False
    for store in (STORE, LEGENDS_STORE):
        if _roll(conn, cfg, registry, session, pid, store, rng, now, today):
            appeared = True
    return appeared


def _roll(conn: sqlite3.Connection, cfg: Config, registry: Registry, session: Session,
          pid: int, store: int, rng, now: float, today: str) -> bool:
    """One merchant's appearance roll on its own counters (O-W2-11, O-W3-3)."""
    col = COLUMNS[store]
    player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    store_row = cfg.store(store)
    spent = int(player[col.energy])
    if (
        int(player["level"]) < cfg.function_unlock(col.function)
        or int(player[col.shown]) >= cfg.variable_int("MAX_SHOW_STORE_TIMES", 1)
        or spent < int(store_row["min_appeared_cost"])
    ):
        return False
    if spent < int(store_row["max_appeared_cost"]) and not (
        rng.random() < float(store_row["appeared_rate"])
    ):
        return False

    stone = None
    if store == LEGENDS_STORE:
        stone = soul_stone(conn, cfg, pid, rng)
        if stone is None:
            return False
        conn.execute("UPDATE players SET legends_item = ? WHERE id = ?", (stone, pid))
    at = int(now)
    permanent = store == STORE and is_permanent(store_row, player)
    stay = 0 if permanent else int(store_row["stay_time"])
    slots = json.dumps(shop.generate_slots(conn, cfg, player, store_row, rng))
    conn.execute(
        "INSERT INTO stores (player_id, store, lastupdate, slots, refresh_used, refresh_day)"
        " VALUES (?, ?, ?, ?, 0, ?) ON CONFLICT(player_id, store) DO UPDATE SET"
        " lastupdate = excluded.lastupdate, slots = excluded.slots,"
        " refresh_used = 0, refresh_day = excluded.refresh_day",
        (pid, store, at, slots, today),
    )
    conn.execute(
        f"UPDATE players SET {col.energy} = 0, {col.appear} = ?, {col.stay} = ?,"
        f" {col.shown} = {col.shown} + 1 WHERE id = ?",
        (at, stay, pid),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM stores WHERE player_id = ? AND store = ?", (pid, store)
    ).fetchone()
    msg = registry.message_class("ShowStoreNotify")(onEnergyCost=True)
    msg.store.CopyFrom(shop.client_store(registry, store_row, row, at, stay, stone))
    fill_required(msg)
    session.queue(5, 2020, msg)
    log.info("merchant of store %d appeared for player %d after %d energy (stay %d)",
             store, pid, spent, stay)
    return True


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    rng = _default_rng if rng is None else rng
    now_of = clock or time.time
    M = registry.message_class

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    # -- 5_2133 BuyStoreReq {} -> BuyStoreRes {status} (O-W19-2) ---------------
    def keep(session: Session, req):
        """"马上激活" (mystery/PurchasePanel.lua:118-135): pay store_info(2)
        buy_cost at VIP >= vip_buy_level and keep the merchant for good. One
        transaction (Wave 18 rule 9); a refusal sets status and rolls back.
        The pushes are built before the commit and only queued after it."""
        pid, now = _pid(session), int(now_of())
        mark = len(session.outbox)
        try:
            res = M("BuyStoreRes")()
            level, _xp = vip.settle(conn, pid, commit=False)
            store_row = cfg.store(STORE)
            if int(store_row["buy_cost_type"]) != shop.CURRENCY_DIAMOND:
                raise KeyError(f"store_info({STORE}).buy_cost_type"
                               f" {store_row['buy_cost_type']} is not diamond")
            cost, need = int(store_row["buy_cost"]), int(store_row["vip_buy_level"])
            player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
            status, why = 0, ""
            # O-W21-3: a free permanent stay from before Wave 19 is kept free.
            legacy = int(player["mystery_stay"]) == 0 and int(player["mystery_appear"]) > 0
            if level < need:
                status, why = STATUS_VIP_LOW, f"VIP {level} < {need}"
            elif int(player["mystery_bought"]) == 1:
                status, why = STATUS_STORE_BOUGHT, "already bought"
            elif not legacy and int(player["diamond"]) < cost:
                status, why = STATUS_NO_DIAMOND, f"diamond {player['diamond']} < {cost}"
            if status:
                res.status = status
                fill_required(res)
                conn.rollback()
                log.info("5_2133 for player %d refused %d: %s", pid, status, why)
                return res
            if not legacy:
                db.spend(conn, pid, diamond=cost, commit=False)
            appear = int(player["mystery_appear"]) or now
            conn.execute(
                "UPDATE players SET mystery_bought = 1, mystery_appear = ?, mystery_stay = 0"
                " WHERE id = ?", (appear, pid),
            )
            row = conn.execute(
                "SELECT * FROM stores WHERE player_id = ? AND store = ?", (pid, STORE)
            ).fetchone()
            if row is None:
                # As _roll's insert: a fresh set of slots for the new stay.
                slots = json.dumps(shop.generate_slots(conn, cfg, player, store_row, rng))
                conn.execute(
                    "INSERT INTO stores (player_id, store, lastupdate, slots, refresh_used,"
                    " refresh_day) VALUES (?, ?, ?, ?, 0, ?)",
                    (pid, STORE, now, slots, db.day_key(DAY_HOUR, now)),
                )
                row = conn.execute(
                    "SELECT * FROM stores WHERE player_id = ? AND store = ?", (pid, STORE)
                ).fetchone()
            level, xp = vip.settle(conn, pid, commit=False)
            diamond = int(conn.execute(
                "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])
            # Run 35a P1: without this push the client keeps its expired stay
            # and the shop does not open (see the module docstring).
            push = M("ShowStoreNotify")(onEnergyCost=False)
            push.store.CopyFrom(shop.client_store(registry, store_row, row, appear, 0))
            fill_required(push)
            fill_required(res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        notify.player_changed(registry, session, {"diamond": diamond})
        session.queue(5, 2020, push)
        vip.announce(registry, cfg, session, level, xp)
        if legacy:
            log.info("5_2133 player %d: legacy free stay kept, no charge (O-W21-3)", pid)
        else:
            log.info("player %d bought the mystery merchant for %d diamonds (VIP %d xp %d)",
                     pid, cost, level, xp)
        return res

    return {(5, 2133): keep}
