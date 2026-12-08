"""Shops: 5_2129 QueryOrRefreshStoreInfoReq, 5_2135 BuyMerchandiseReq.

The client sends op 1 to open a shop and op 2 to refresh it ("1 查询 2 花代币刷新",
NormalShop.lua:178; AllShopUI.lua:621,1169). A refresh is free while
remain_free_refresh > 0 (AllShopUI.lua:1158-1169), then costs
MMTools:getCostNum(store_info.refresh_cost, paid refreshes so far) in
refresh_cost_type (MMTools.lua:1433-1451). The client counts the paid ones in
ClientDailyStats.store_refresh_times_<store> (AllShopUI.lua:736-739), so the
server's paid index is refresh_used - free_refresh.

A slot is generated from merchandise_info(store) rows that fit the player's
level, VIP and cleared chapters, `merchandise_amount` of them picked by weight
without replacement. BuyMerchandiseReq.index is the 0-based slot
(ShopBuyPanel.lua:486, buyIndex - 1).

`discount` is 100 except store 22's top-4 discount (O-W11-9) and store 1's
nobility discount, stored per slot (Wave 17 B2, O-W17-5). The client
multiplies the price by discount/100 whenever the field is present (AllShopUI.lua:831-833) and shows no badge at 100
("不打折和10折不显示", NormalShopRender.lua:245-246), so 100 is the one value
that keeps the displayed price right however the decoder treats an unset field.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from datetime import date

from server import db
from server.config import Config
from server.modules import item, mystery, nobility, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.shop")

STATUS_OK = 0
STATUS_INTERNAL = 327681             # language.db 系统内部错误
STATUS_NOT_ENOUGH_GOLD = 327937      # language.db 金币不足
STATUS_NOT_ENOUGH_DIAMOND = 327938   # language.db 钻石不足
STATUS_NO_REFRESH_LEFT = 329985      # language.db 今日刷新次数已用完
STATUS_SOLD_OUT = 329988             # language.db 此商品已经卖完
STATUS_LEVEL_LOCKED = 327957         # language.db 未满足此玩法的等级
STATUS_MERCHANT_GONE = 329986        # language.db 商人已经消失
STATUS_NOT_ENOUGH_ITEMS = 327942     # language.db 没有足够道具 (store 7's soul stones)
STATUS_NOT_ENOUGH_SMELT = 337006     # language.db 神器精华不足，可前往熔炼来获取
STATUS_NOT_ENOUGH_ARENA_COIN = 327947  # language.db 竞技场代币不足
STATUS_NOT_ENOUGH_TOPARENA_COIN = 327980  # language.db 巅峰竞技场代币不足
STATUS_NOT_ENOUGH_GUILD_COIN = 327976  # language.db 公会代币不足
STATUS_NOT_ENOUGH_GVE_COIN = 338005  # language.db 秘藏币不足
STATUS_NOT_ENOUGH_ANGEL_COIN = 327946  # language.db 女神代币不足
STATUS_NOT_ENOUGH_CROSS_MONEY = 338033  # language.db 个人跨服战积分赛代币不足
STATUS_NOT_ENOUGH_CROSS_RISE_MONEY = 338036  # language.db 个人跨服战大师赛代币不足
STATUS_RANK_LOCKED = 338032          # language.db 条件未达到,无法购买
STATUS_NOT_ENOUGH_CRUSADE_POINT = 338091  # language.db 公会争霸战功不足

OP_REFRESH = 2
NO_DISCOUNT = 100
CHAPTER_DIVINE_RUINS = 8   # chapter_info.type every unlock_chapter belongs to

# The price types this server charges, and the players column of each. Wave 1
# tracked gold and diamonds; Wave 4 A8 adds the coins of store 25 魔王地宫商店
# (81 devil_money) and store 28 神兽商店 (86 pet_money). The client checks
# the balance before it sends 5_2135 (ShopBuyPanel.lua:478-497) and no
# language.db code names either coin, so a short one answers 327942. Run 15
# adds store 11 神器商店: 618 of its 716 rows cost 61 (ClientPlayer.
# COST_ATRIFACT_TYPE, ClientPlayer.lua:156), the artifact smelt currency that
# artifact.py credits to players.artifact_smelt; short answers 337006. Wave 5
# A4 adds store 3 竞技场商店: all 128 rows cost 51, the arena coins in
# players.arena_point; short answers 327947. Wave 5 A5 adds store 9 公会商店
# (all 123 rows type 59, guild_money, short 327976), store 10 远古斗技场商店
# (all 124 rows type 55, toparena_money, short 327980) and store 12 公会秘藏
# 商店 (193 rows type 70, gve_money, short 338005; 50 rows diamonds). Store 13
# 秘藏钻石商店 is diamonds only. Wave 8 B2 (O-W8-5) adds stores 4 女神试炼商店
# (all 15 rows type 52) and 21 女神试炼装备 (123 rows type 52, 2 diamonds): the
# goddess-trial coins in players.angel_money (ClientPlayer.lua:151, 654-655),
# short 327946; the shop tab is AllShopUI.STORE_TYPE_TRIALS(_ITEM)
# (AllShopUI.lua:30, 42, 142-146) and the live send is ShopBuyPanel.lua:493.
# Wave 9 B4 (O-W9-12) adds the cross-server shops (AllShopUI.lua:37-40):
# stores 15 and 17 积分赛商店 (24 and 28 rows, all type 72 cross_money, short
# 338033, min_rank always 0) and 16 and 18 大师赛商店 (24 and 23 rows, all type
# 73 cross_rise_money, short 338036); a 16/18 row with min_rank m > 0 sells
# only when 0 < tournament.master_rank <= m, the client's own lock rule
# (StoreDataHelp.lua:82-97, rank from 151_2038 at AllShopUI.lua:670-673), else
# 338032. The rank is read by SQL, not through the tournament module.
# Wave 11 B4 adds store 22 巅峰跨服赛商店 (AllShopUI.STORE_TPYE_CROSS_PVP,
# AllShopUI.lua:43, 183-187): all 57 rows cost type 79, the peak coins in
# players.magic_money, short 327942 (no language.db code names the coin); the
# top 4 of an edition buy magic.discount_left rows at magic.discount_pct until
# magic.discount_until (O-W11-9), read by SQL, never through a magic module.
# Wave 14 B6 adds store 19 GVG随机商店 (AllShopUI.STORE_TPYE_GVG, funId 60030,
# costType 74, AllShopUI.lua:40, 163-167, 476-482): all 124 rows cost type 74
# 战功, players.crusade_point, short 338091; its refresh stays in diamonds.
# Its sibling tab 20 本周热点商店 has no store_info row and still answers
# 327681 (O-W14-17).
CURRENCY_GOLD = item.CATEGORY_GOLD
CURRENCY_DIAMOND = item.CATEGORY_DIAMOND
CURRENCY_FIELDS = {
    CURRENCY_GOLD: "gold",
    CURRENCY_DIAMOND: "diamond",
    item.CATEGORY_DEVIL_MONEY: "devil_money",
    item.CATEGORY_PET_MONEY: "pet_money",
    item.CATEGORY_ARTIFACT_SMELT: "artifact_smelt",
    item.CATEGORY_ARENA_COIN: "arena_point",
    item.CATEGORY_TOPARENA_MONEY: "toparena_money",
    item.CATEGORY_GUILD_MONEY: "guild_money",
    item.CATEGORY_GVE_MONEY: "gve_money",
    item.CATEGORY_ANGEL_TRY_COIN: "angel_money",
    item.CATEGORY_CROSS_MONEY: "cross_money",
    item.CATEGORY_CROSS_RISE_MONEY: "cross_rise_money",
    item.CATEGORY_MAGIC_MONEY: "magic_money",
    item.CATEGORY_CRUSADE_POINT: "crusade_point",
}
SHORT_STATUS = {
    CURRENCY_GOLD: STATUS_NOT_ENOUGH_GOLD,
    CURRENCY_DIAMOND: STATUS_NOT_ENOUGH_DIAMOND,
    item.CATEGORY_DEVIL_MONEY: STATUS_NOT_ENOUGH_ITEMS,
    item.CATEGORY_PET_MONEY: STATUS_NOT_ENOUGH_ITEMS,
    item.CATEGORY_ARTIFACT_SMELT: STATUS_NOT_ENOUGH_SMELT,
    item.CATEGORY_ARENA_COIN: STATUS_NOT_ENOUGH_ARENA_COIN,
    item.CATEGORY_TOPARENA_MONEY: STATUS_NOT_ENOUGH_TOPARENA_COIN,
    item.CATEGORY_GUILD_MONEY: STATUS_NOT_ENOUGH_GUILD_COIN,
    item.CATEGORY_GVE_MONEY: STATUS_NOT_ENOUGH_GVE_COIN,
    item.CATEGORY_ANGEL_TRY_COIN: STATUS_NOT_ENOUGH_ANGEL_COIN,
    item.CATEGORY_CROSS_MONEY: STATUS_NOT_ENOUGH_CROSS_MONEY,
    item.CATEGORY_CROSS_RISE_MONEY: STATUS_NOT_ENOUGH_CROSS_RISE_MONEY,
    item.CATEGORY_MAGIC_MONEY: STATUS_NOT_ENOUGH_ITEMS,
    item.CATEGORY_CRUSADE_POINT: STATUS_NOT_ENOUGH_CRUSADE_POINT,
}
MASTER_RANK_STORES = (16, 18)  # AllShopUI.STORE_TPYE_CROSSLADDER(2), AllShopUI.lua:38, 40
MAGIC_STORE = 22  # AllShopUI.STORE_TPYE_CROSS_PVP, AllShopUI.lua:43
NORMAL_STORE = 1  # AllShopUI.STORE_TYPE_NORMAL, AllShopUI.lua:28: nobility slots and discount

_default_rng = random.SystemRandom()


def refresh_cost(cost: str, paid_before: int) -> int:
    """MMTools:getCostNum: "price|count" tiers; 0 once every tier is used."""
    seen = 0
    for tier in str(cost).split(","):
        parts = tier.split("|")
        if len(parts) < 2:
            continue
        seen += int(parts[1])
        if paid_before + 1 <= seen:
            return int(parts[0])
    return 0


def _highest_cleared_chapter(conn: sqlite3.Connection, cfg: Config, pid: int) -> int:
    """The highest cleared divine-ruins chapter. No Lua reads
    merchandise_info.unlock_chapter; every non-zero value (store 11 神器商店,
    5010000-5150000) is a chapter_info type-8 entry, the divine ruins that
    the artifact get-path lists (ArtifactGetPathItem.lua:99,
    AssistantData.lua:907). Other chapter types (mojun 8010000+) do not count."""
    best = 0
    for row in db.levels_of(conn, pid):
        if int(row["star"]) <= 0:
            continue
        stage = cfg.stage(int(row["level"]))
        if stage is None:
            continue
        chapter = cfg.chapter(int(stage["chapter"]))
        if chapter is not None and int(chapter["type"]) == CHAPTER_DIVINE_RUINS:
            best = max(best, int(stage["chapter"]))
    return best


def generate_slots(
    conn: sqlite3.Connection, cfg: Config, player: sqlite3.Row, store_row, rng
) -> list[dict]:
    """`merchandise_amount` merchandise_info(store) rows that fit the player,
    picked by weight without replacement (also the mystery merchant's).
    Store 1 (Wave 17 B2, O-W17-5, "刷新后激活"): the player's nobility adds
    EFFECT_SHOP_SLOTS slots, and once EFFECT_SHOP_DISCOUNT is reached every
    slot stores its "discount" (0.9 -> 90), charged as stored."""
    level, vip = int(player["level"]), int(player["vip"])
    amount, extra = int(store_row["merchandise_amount"]), {}
    if int(store_row["entry"]) == NORMAL_STORE:
        rank = int(player["nobility_level"])
        amount += int(nobility.effect(cfg, rank, vip, nobility.EFFECT_SHOP_SLOTS))
        factor = nobility.effect(cfg, rank, vip, nobility.EFFECT_SHOP_DISCOUNT)
        if factor:
            extra = {"discount": round(100 * factor)}
    chapter = _highest_cleared_chapter(conn, cfg, int(player["id"]))
    pool = [
        r for r in cfg.merchandise(int(store_row["entry"]))
        if int(r["min_level"]) <= level <= int(r["max_level"])
        and int(r["min_vip"]) <= vip <= int(r["max_vip"])
        and int(r["unlock_chapter"] or 0) <= chapter
        and int(r["weight"] or 0) > 0
    ]
    slots: list[dict] = []
    for _ in range(min(amount, len(pool))):
        pick = rng.randrange(sum(int(r["weight"]) for r in pool))
        for at, row in enumerate(pool):
            pick -= int(row["weight"])
            if pick < 0:
                slots.append({"merchandise": int(row["entry"]), "buy": 0, **extra})
                del pool[at]
                break
    return slots


def client_store(registry: Registry, store_row, row: sqlite3.Row,
                 lastappear: int | None = None, stay_time: int | None = None,
                 item: int | None = None, discount: int = NO_DISCOUNT):
    """ClientStore from a stores row; every slot carries `discount` (store
    22's top-4 discount, O-W11-9; 100 elsewhere). Stores 2 and 7 also carry lastappear and
    stay_time (fields 4, 5; RPGGame.lua:870-872, :901-903). Store 7 also
    carries `item`, the soul stone it takes (field 6; the price is
    ceil(price / item_diamond_info[item].diamond), MysteryItemData.lua:50-55,
    LegendsUI.lua:203), and currency_refresh true (field 7), without which
    LegendsUI.lua:303-311 hides its Refresh and "Send away" buttons."""
    free_left = max(0, int(store_row["free_refresh"]) - int(row["refresh_used"]))
    msg = registry.message_class("ClientStore")(
        store=int(store_row["entry"]),
        lastupdate=int(row["lastupdate"]),
        remain_free_refresh=free_left,
    )
    if lastappear is not None:
        msg.lastappear = int(lastappear)
    if stay_time is not None:
        msg.stay_time = int(stay_time)
    if item is not None:
        msg.item = int(item)
        msg.currency_refresh = True
    for index, slot in enumerate(json.loads(row["slots"])):
        msg.merchandise.add(
            index=index,
            merchandise=int(slot["merchandise"]),
            buy=int(slot["buy"]),
            discount=int(slot.get("discount", discount)),  # store 1 nobility (O-W17-5)
        )
    fill_required(msg)
    return msg


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock=time.time,
) -> dict[tuple[int, int], Handler]:
    rng = _default_rng if rng is None else rng

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _generate(player: sqlite3.Row, store_row) -> list[dict]:
        return generate_slots(conn, cfg, player, store_row, rng)

    def _load(player: sqlite3.Row, store_row, commit: bool = True) -> sqlite3.Row:
        """The saved store, created on first sight; the refresh counter starts
        again on a new ISO day. commit=False leaves the commit to the caller."""
        pid, store = int(player["id"]), int(store_row["entry"])
        today = date.today().isoformat()
        row = conn.execute(
            "SELECT * FROM stores WHERE player_id = ? AND store = ?", (pid, store)
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO stores (player_id, store, lastupdate, slots,"
                " refresh_used, refresh_day) VALUES (?, ?, ?, ?, 0, ?)",
                (pid, store, int(time.time()),
                 json.dumps(_generate(player, store_row)), today),
            )
        elif row["refresh_day"] != today:
            conn.execute(
                "UPDATE stores SET refresh_used = 0, refresh_day = ?"
                " WHERE player_id = ? AND store = ?",
                (today, pid, store),
            )
        if commit:
            conn.commit()
        return conn.execute(
            "SELECT * FROM stores WHERE player_id = ? AND store = ?", (pid, store)
        ).fetchone()

    def _refused(name: str, status: int, why: str):
        log.info("%s refused %d: %s", name, status, why)
        res = registry.message_class(name)(status=status)
        fill_required(res)
        return res

    def _charge(session: Session, pid: int, currency: int, amount: int,
                commit: bool = True) -> None:
        """The caller checked the balance, so db.spend does not raise.
        commit=False leaves the commit (or rollback) to the caller."""
        field = CURRENCY_FIELDS[currency]
        if currency == CURRENCY_GOLD:
            db.spend(conn, pid, gold=amount, commit=commit)
        elif currency == CURRENCY_DIAMOND:
            db.spend(conn, pid, diamond=amount, commit=commit)
        else:
            conn.execute(
                f"UPDATE players SET {field} = {field} - ? WHERE id = ?", (amount, pid)
            )
            if commit:
                conn.commit()
        value = conn.execute(
            f"SELECT {field} FROM players WHERE id = ?", (pid,)
        ).fetchone()[0]
        notify.player_changed(registry, session, {field: int(value)})

    def _magic_discount(pid: int, now: int) -> int:
        """Store 22's percent for this player (O-W11-9): magic.discount_pct
        while discount_left > 0 and now < discount_until, else 100. SQL only:
        shop never imports a magic module (plan standing rule 14)."""
        row = conn.execute(
            "SELECT discount_left, discount_pct, discount_until FROM magic"
            " WHERE player_id = ?", (pid,),
        ).fetchone()
        if row is not None and int(row[0]) > 0 and now < int(row[2]):
            return int(row[1])
        return NO_DISCOUNT

    def _balance(player: sqlite3.Row, currency: int) -> int:
        return int(player[CURRENCY_FIELDS[currency]])

    def _stone(player: sqlite3.Row) -> int | None:
        """Store 7's soul stone for this stay; a stay that began before
        legends_item existed (0) gets one now. None when there is none to
        pick (empty item_diamond_info)."""
        stone = int(player["legends_item"])
        if stone == 0:
            stone = mystery.soul_stone(conn, cfg, int(player["id"]), rng)
            if stone is None:
                return None
            conn.execute(
                "UPDATE players SET legends_item = ? WHERE id = ?", (stone, int(player["id"]))
            )
            conn.commit()
        return stone

    def query_or_refresh(session: Session, req):
        name = "QueryOrRefreshStoreInfoRes"
        store, op = int(req.type), int(req.op)
        store_row = cfg.store(store)
        if store_row is None:
            return _refused(name, STATUS_INTERNAL, f"store {store} not in store_info")
        player = _player(session)
        pid = int(player["id"])
        appear: tuple[int | None, int | None] = (None, None)
        if store in mystery.COLUMNS:
            # Store 2 (mystery) and store 7 (celestial merchant, never
            # permanent): open only during the stay; after it, 329986 and the
            # leave push 5_2022 {store}.
            col = mystery.COLUMNS[store]
            now = int(clock())
            permanent = store == mystery.STORE and mystery.is_permanent(store_row, player)
            if not permanent and int(player["level"]) < cfg.function_unlock(col.function):
                return _refused(name, STATUS_LEVEL_LOCKED, f"store {store}: level")
            if not permanent and not mystery.present(player, now, store):
                mystery.expire(conn, cfg, registry, session, player, now, stores=(store,))
                return _refused(name, STATUS_MERCHANT_GONE, f"store {store}: gone")
            appear = (int(player[col.appear]), 0 if permanent else int(player[col.stay]))
        stone = _stone(player) if store == mystery.LEGENDS_STORE else None
        if store == mystery.LEGENDS_STORE and stone is None:
            return _refused(name, STATUS_INTERNAL, "store 7 has no soul stone to take")
        row = _load(player, store_row)
        if appear[0] == 0:
            # VIP >= vip_buy_level before any appearance: the store has been
            # there since it was first generated.
            appear = (int(row["lastupdate"]), appear[1])
        if op == OP_REFRESH:
            used, free = int(row["refresh_used"]), int(store_row["free_refresh"])
            if used >= free:
                currency = int(store_row["refresh_cost_type"])
                cost = refresh_cost(store_row["refresh_cost"], used - free)
                if cost <= 0:
                    return _refused(name, STATUS_NO_REFRESH_LEFT, f"store {store}: tiers used")
                if currency not in SHORT_STATUS:
                    log.warning(
                        "store %d refresh in currency %d is not tracked in Wave 1",
                        store, currency,
                    )
                    return _refused(name, STATUS_INTERNAL, f"currency {currency}")
                if _balance(player, currency) < cost:
                    return _refused(name, SHORT_STATUS[currency], f"store {store}: {cost}")
            else:
                cost = 0
            # Wave 17 B2 (rule 9): the charge and the new slots are one
            # transaction; a failure rolls both back and drops queued pushes.
            mark = len(session.outbox)
            try:
                if cost:
                    _charge(session, pid, currency, cost, commit=False)
                conn.execute(
                    "UPDATE stores SET slots = ?, lastupdate = ?, refresh_used = refresh_used + 1"
                    " WHERE player_id = ? AND store = ?",
                    (json.dumps(_generate(player, store_row)), int(time.time()), pid, store),
                )
                row = _load(player, store_row, commit=False)
                conn.commit()
            except Exception:
                conn.rollback()
                del session.outbox[mark:]
                raise
            log.info("store %d refreshed for player %d (refresh %d today)",
                     store, pid, int(row["refresh_used"]))
        discount = _magic_discount(pid, int(clock())) if store == MAGIC_STORE else NO_DISCOUNT
        res = registry.message_class(name)(status=STATUS_OK)
        res.store.CopyFrom(client_store(registry, store_row, row, *appear, stone,
                                        discount=discount))
        fill_required(res)
        return res

    def buy(session: Session, req):
        name = "BuyMerchandiseRes"
        store, index = int(req.type), int(req.index)
        store_row = cfg.store(store)
        if store_row is None:
            return _refused(name, STATUS_INTERNAL, f"store {store} not in store_info")
        player = _player(session)
        pid = int(player["id"])
        row = _load(player, store_row)
        slots = json.loads(row["slots"])
        if not 0 <= index < len(slots):
            return _refused(name, STATUS_INTERNAL, f"store {store} has no slot {index}")
        if int(slots[index]["buy"]):
            return _refused(name, STATUS_SOLD_OUT, f"store {store} slot {index} bought")
        merch = next(
            (r for r in cfg.merchandise(store)
             if int(r["entry"]) == int(slots[index]["merchandise"])),
            None,
        )
        if merch is None or cfg.item(int(merch["item"])) is None:
            return _refused(name, STATUS_INTERNAL, f"merchandise {slots[index]} unknown")
        currency, price = int(merch["price_type"]), int(merch["price"])
        min_rank = int(merch["min_rank"] or 0)
        if store in MASTER_RANK_STORES and min_rank > 0:
            ranked = conn.execute(
                "SELECT master_rank FROM tournament WHERE player_id = ?", (pid,)
            ).fetchone()
            master_rank = 0 if ranked is None else int(ranked[0])
            if not 0 < master_rank <= min_rank:
                return _refused(name, STATUS_RANK_LOCKED,
                                f"store {store} row needs master rank <= {min_rank},"
                                f" has {master_rank}")
        # Wave 11 B4 (O-W11-9): the client shows and checks floor(price *
        # discount / 100) (NormalShopRender.lua:126-128, AllShopUI.lua:831-833);
        # the server charges the same and spends one discounted buy.
        pct = _magic_discount(pid, int(clock())) if store == MAGIC_STORE else NO_DISCOUNT
        if store == NORMAL_STORE:
            # Wave 17 B2 (O-W17-5): the discount stored when the slot was made.
            pct = int(slots[index].get("discount", NO_DISCOUNT))
        if pct != NO_DISCOUNT:
            price = price * pct // 100
        # Wave 8 B2: the charge, the grant, the slot and the mystery counter
        # are one transaction; a failure anywhere rolls all of them back and
        # drops the pushes queued since `mark`.
        mark = len(session.outbox)
        try:
            if store == mystery.LEGENDS_STORE:
                # Store 7 takes soul stones, not price_type: ceil(price /
                # item_diamond_info[stone].diamond) of the stay's stone
                # (LegendsUI.lua:200-206, ShopBuyPanel.lua:266-270).
                stone = _stone(player)
                if stone is None:
                    return _refused(name, STATUS_INTERNAL, "store 7 has no soul stone to take")
                worth = cfg.item_diamond(stone) or 0
                if worth <= 0:
                    return _refused(name, STATUS_INTERNAL, f"stone {stone} has no diamond value")
                currency, price = stone, -(-price // worth)
                have = next((int(r["amount"]) for r in db.items_of(conn, pid)
                             if int(r["entry"]) == stone), 0)
                if have < price:
                    return _refused(name, STATUS_NOT_ENOUGH_ITEMS,
                                    f"{price} x {stone}, have {have}")
                left = db.take_item(conn, pid, stone, price, commit=False)
                notify.items_changed(registry, session, [(stone, left)])
            else:
                if currency not in SHORT_STATUS:
                    log.warning(
                        "merchandise %d price_type %d is not tracked in Wave 1; refused",
                        int(merch["entry"]), currency,
                    )
                    return _refused(name, STATUS_INTERNAL, f"price_type {currency}")
                if _balance(player, currency) < price:
                    return _refused(name, SHORT_STATUS[currency], f"{price} in {currency}")
                _charge(session, pid, currency, price, commit=False)
            granted = item.grant_prizes(
                conn, cfg, pid,
                [(item.CATEGORY_ITEM, int(merch["item"]), int(merch["amount"]))],
                commit=False,
            )
            notify.items_changed(registry, session, granted["items"])
            item.announce(registry, session, granted)
            slots[index]["buy"] = 1
            conn.execute(
                "UPDATE stores SET slots = ? WHERE player_id = ? AND store = ?",
                (json.dumps(slots), pid, store),
            )
            if store == MAGIC_STORE and pct != NO_DISCOUNT:
                conn.execute(
                    "UPDATE magic SET discount_left = discount_left - 1 WHERE player_id = ?",
                    (pid,),
                )
            if store == mystery.STORE and currency == CURRENCY_DIAMOND:
                # Wave 8 A2, O-W8-2: carnival kind 11 counts diamond buys in the
                # mystery merchant (store_info 2 特殊商店) only.
                conn.execute(
                    "UPDATE players SET mystery_diamond_buys_total ="
                    " mystery_diamond_buys_total + 1 WHERE id = ?", (pid,),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        log.info("player %d bought merchandise %d (store %d slot %d) for %d in %d",
                 pid, int(merch["entry"]), store, index, price, currency)
        res = registry.message_class(name)(status=STATUS_OK)
        fill_required(res)
        return res

    def exit_soul_store(session: Session, req):
        """5_2589 ExitSoulStoreReq {}: "送走神界商店" (LegendsUI.lua:156-162);
        the Res is empty."""
        player = _player(session)
        if player is None:
            log.warning("5_2589 before any character exists")
        else:
            now = clock()
            mystery.send_away(conn, int(player["id"]), now)
            # The stall leaves only on 5_2022 {7} (RPGGame.lua:955-969); no Lua
            # listens to 5_2590, so it follows the empty answer. expire also
            # clears the stay, so it is not announced again (run 14).
            mystery.expire(conn, cfg, registry, session, _player(session), now,
                           stores=(mystery.LEGENDS_STORE,))
        res = registry.message_class("ExitSoulStoreRes")()
        fill_required(res)
        return res

    return {(5, 2129): query_or_refresh, (5, 2135): buy, (5, 2589): exit_soul_store}
