"""5_2129 QueryOrRefreshStoreInfoReq and 5_2135 BuyMerchandiseReq.

Store 1 (普通金币商店) shows store_info.merchandise_amount = 8 slots, has
free_refresh = 4 and refresh_cost "100|2,200|2,..." in refresh_cost_type 9
(diamond). The client sends op 1 to open the shop and op 2 to refresh it
(AllShopUI.lua:621,1169; NormalShop.lua:439,715). Merchandise 100020 is item
100000 x1 for 20000 gold (price_type 1)."""

import json
import random
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, items_of
from server.modules import shop
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


@pytest.fixture
def world(settings, cfg, reg):
    conn = connect(settings.db_path)
    pid = create_player(
        conn, "stefan", "stefan", guide_id=0, gold=1280000, diamond=18888
    )
    handlers = shop.handlers(reg, settings, conn, cfg, rng=random.Random(7))
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _query(reg, handlers, session, store=1, op=1):
    return handlers[(5, 2129)](
        session, reg.message_class("QueryOrRefreshStoreInfoReq")(type=store, op=op)
    )


def _buy(reg, handlers, session, store=1, index=0, number=1):
    return handlers[(5, 2135)](
        session,
        reg.message_class("BuyMerchandiseReq")(type=store, index=index, number=number),
    )


def _wallet(conn, pid) -> tuple[int, int]:
    row = conn.execute("SELECT gold, diamond FROM players WHERE id = ?", (pid,)).fetchone()
    return int(row["gold"]), int(row["diamond"])


def _seed_slots(conn, pid, store, entries) -> None:
    conn.execute(
        "UPDATE stores SET slots = ? WHERE player_id = ? AND store = ?",
        (json.dumps([{"merchandise": e, "buy": 0} for e in entries]), pid, store),
    )
    conn.commit()


def test_store1_has_eight_slots_within_level_range(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    res = _query(reg, handlers, session)
    assert res.status == 0
    assert res.store.store == 1
    assert res.store.lastupdate > 0
    assert res.store.remain_free_refresh == 4
    slots = list(res.store.merchandise)
    assert len(slots) == 8
    assert [s.index for s in slots] == list(range(8))
    entries = [s.merchandise for s in slots]
    assert len(set(entries)) == 8
    rows = {int(r["entry"]): r for r in cfg.merchandise(1)}
    for s in slots:
        row = rows[s.merchandise]
        assert int(row["min_level"]) <= 1 <= int(row["max_level"])
        assert int(row["min_vip"]) <= 0 <= int(row["max_vip"])
        assert s.buy == 0
        # 100 = no discount: the client multiplies the price by discount/100
        # whenever the field is present (AllShopUI.lua:831-833).
        assert s.discount == 100
    # Level 1 never sees the level-50 row 100010.
    assert 100010 not in entries
    res.SerializeToString()


def test_query_twice_returns_same_slots(reg, world) -> None:
    conn, pid, handlers, session = world
    first = _query(reg, handlers, session)
    second = _query(reg, handlers, session, op=1)
    assert [s.merchandise for s in first.store.merchandise] == [
        s.merchandise for s in second.store.merchandise
    ]
    assert first.store.lastupdate == second.store.lastupdate


def test_refresh_free_four_times_then_costs(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    gold, diamond = _wallet(conn, pid)
    for left in (3, 2, 1, 0):
        res = _query(reg, handlers, session, op=2)
        assert res.status == 0
        assert res.store.remain_free_refresh == left
        assert len(res.store.merchandise) == 8
    assert _wallet(conn, pid) == (gold, diamond)
    assert session.outbox == []
    # The fifth refresh is the first paid one: tier "100|2" costs 100 diamonds.
    res = _query(reg, handlers, session, op=2)
    assert res.status == 0
    assert _wallet(conn, pid) == (gold, diamond - 100)
    assert len(session.outbox) == 1
    # Paid refreshes 2 and 3 cost 100 and 200 (MMTools:getCostNum).
    _query(reg, handlers, session, op=2)
    _query(reg, handlers, session, op=2)
    assert _wallet(conn, pid) == (gold, diamond - 400)


def test_refresh_short_of_diamonds_refused_327938(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    for _ in range(4):
        _query(reg, handlers, session, op=2)
    conn.execute("UPDATE players SET diamond = 99 WHERE id = ?", (pid,))
    conn.commit()
    before = [s.merchandise for s in _query(reg, handlers, session).store.merchandise]
    res = _query(reg, handlers, session, op=2)
    assert res.status == 327938
    assert _wallet(conn, pid)[1] == 99
    assert [s.merchandise for s in _query(reg, handlers, session).store.merchandise] == before


def test_refresh_past_the_last_tier_refused_329985(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    tiers = sum(int(t.split("|")[1]) for t in cfg.store(1)["refresh_cost"].split(","))
    conn.execute(
        "UPDATE stores SET refresh_used = ? WHERE player_id = ? AND store = 1",
        (4 + tiers, pid),
    )
    conn.commit()
    res = _query(reg, handlers, session, op=2)
    assert res.status == 329985


def test_buy_marks_slot_and_charges_gold(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _seed_slots(conn, pid, 1, [100020, 100030])
    gold, diamond = _wallet(conn, pid)
    res = _buy(reg, handlers, session, index=1)
    assert res.status == 0
    res.SerializeToString()
    assert _wallet(conn, pid) == (gold - 20000, diamond)
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {101000: 1}
    slots = list(_query(reg, handlers, session).store.merchandise)
    assert [(s.merchandise, s.buy) for s in slots] == [(100020, 0), (100030, 1)]
    # One gold notify and one item notify.
    assert len(session.outbox) == 2


def test_buy_same_slot_refused_329988(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _seed_slots(conn, pid, 1, [100020])
    assert _buy(reg, handlers, session, index=0).status == 0
    gold, _ = _wallet(conn, pid)
    res = _buy(reg, handlers, session, index=0)
    assert res.status == 329988
    assert _wallet(conn, pid)[0] == gold


def test_buy_short_of_gold_refused_327937(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _seed_slots(conn, pid, 1, [100020])
    conn.execute("UPDATE players SET gold = 19999 WHERE id = ?", (pid,))
    conn.commit()
    res = _buy(reg, handlers, session, index=0)
    assert res.status == 327937
    assert items_of(conn, pid) == []


def test_unsupported_currency_refused_and_logged(reg, cfg, world, caplog) -> None:
    conn, pid, handlers, session = world
    # Store 5 sells for price type 53, which stays untracked (O-W5-13).
    merch = next(r for r in cfg.merchandise(5) if int(r["price_type"]) == 53)
    _query(reg, handlers, session, store=5)
    _seed_slots(conn, pid, 5, [int(merch["entry"])])
    before = _wallet(conn, pid)
    with caplog.at_level("WARNING", logger="loa.shop"):
        res = _buy(reg, handlers, session, store=5, index=0)
    assert res.status == 327681
    assert "price_type 53" in caplog.text
    assert _wallet(conn, pid) == before
    assert items_of(conn, pid) == []


def test_buy_past_the_stack_limit_queues_the_mail_notify(reg, cfg, world) -> None:
    """Merchandise 100030 is one hero-soul item 101000; a full stack sends the
    rest to mail 99999, and the client is told a mail arrived."""
    from server.db import grant_item

    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _seed_slots(conn, pid, 1, [100030])
    grant_item(conn, pid, 101000, int(cfg.item(101000)["stackable"]))
    assert _buy(reg, handlers, session, index=0).status == 0
    assert 7 in [m.ident for (_s, c, m) in session.outbox if c == 2008]


# --- store 2, the mystery merchant (O-W2-11) --------------------------------

T0 = 1_800_000_000


@pytest.fixture
def merchant(settings, cfg, reg):
    """A level-16 player and a shop whose clock is T0."""
    from server.modules import mystery

    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=1000)
    conn.execute("UPDATE players SET level = 16 WHERE id = ?", (pid,))
    conn.commit()
    clock = {"now": T0}
    handlers = shop.handlers(
        reg, settings, conn, cfg, rng=random.Random(7), clock=lambda: clock["now"]
    )
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid

    def appear(now=T0):
        always = random.Random(0)
        always.random = lambda: 0.0
        assert mystery.on_energy_spent(
            conn, cfg, reg, session, pid, 600, rng=always, now=now
        )
        session.outbox.clear()

    return conn, pid, handlers, session, clock, appear


def test_store2_opens_during_the_stay_with_lastappear(reg, merchant) -> None:
    conn, pid, handlers, session, clock, appear = merchant
    appear()
    clock["now"] = T0 + 3599
    res = _query(reg, handlers, session, store=2)
    assert res.status == 0
    assert res.store.store == 2
    assert res.store.lastappear == T0
    assert res.store.stay_time == 3600
    assert len(res.store.merchandise) == 12
    res.SerializeToString()


def test_store2_closed_after_stay_refused_329986(reg, merchant) -> None:
    conn, pid, handlers, session, clock, appear = merchant
    appear()
    # GameSceneOtherPanel.lua:75-92 sends op 1 when the stay runs out, so that
    # the server answers with the leave push 5_2022.
    clock["now"] = T0 + 3600
    res = _query(reg, handlers, session, store=2)
    assert res.status == 329986
    assert [(s, c, m.store) for (s, c, m) in session.outbox] == [(5, 2022, 2)]


def test_store2_never_appeared_refused_329986(reg, merchant) -> None:
    conn, pid, handlers, session, clock, appear = merchant
    res = _query(reg, handlers, session, store=2)
    assert res.status == 329986
    assert session.outbox == []


def test_store2_below_level16_refused_327957(reg, merchant) -> None:
    conn, pid, handlers, session, clock, appear = merchant
    appear()
    conn.execute("UPDATE players SET level = 15 WHERE id = ?", (pid,))
    conn.commit()
    res = _query(reg, handlers, session, store=2)
    assert res.status == 327957


def test_vip14_store2_has_no_stay(reg, merchant) -> None:
    conn, pid, handlers, session, clock, appear = merchant
    # VIP >= vip_buy_level 14 skips the level unlock (FunctionType.lua:1184-1193)
    # and keeps the store open (stay_time 0, FunctionType.lua:598-620), once
    # bought with 5_2133 (O-W19-2).
    conn.execute("UPDATE players SET level = 1, vip = 14, mystery_bought = 1 WHERE id = ?",
                 (pid,))
    conn.commit()
    clock["now"] = T0 + 10 * 86400
    res = _query(reg, handlers, session, store=2)
    assert res.status == 0
    assert res.store.stay_time == 0
    assert len(res.store.merchandise) == 12
    assert session.outbox == []


# --- store 7, the celestial merchant (plan B2 Wave 3 A3) ----------------------


@pytest.fixture
def legends(merchant, cfg, reg):
    """The merchant fixture at level 19 with store 7 brought in at T0 (400
    energy forces it; 0.99 never rolls store 2 in, which needs 600)."""
    from server.modules import mystery

    conn, pid, handlers, session, clock, _appear = merchant
    conn.execute("UPDATE players SET level = 19 WHERE id = ?", (pid,))
    conn.commit()
    never = random.Random(0)
    never.random = lambda: 0.99
    assert mystery.on_energy_spent(conn, cfg, reg, session, pid, 400, rng=never, now=T0)
    session.outbox.clear()
    return conn, pid, handlers, session, clock


def test_store7_query_has_six_slots_from_store7_rows(reg, cfg, legends) -> None:
    conn, pid, handlers, session, clock = legends
    clock["now"] = T0 + 3599
    res = _query(reg, handlers, session, store=7)
    assert res.status == 0
    assert res.store.store == 7
    assert res.store.lastappear == T0
    assert res.store.stay_time == 3600
    slots = list(res.store.merchandise)
    assert len(slots) == 6
    store7 = {int(r["entry"]) for r in cfg.merchandise(7)}
    assert len(store7) == 179
    assert {s.merchandise for s in slots} <= store7
    assert len({s.merchandise for s in slots}) == 6
    res.SerializeToString()


def test_store7_below_level19_refused_327957(reg, legends) -> None:
    conn, pid, handlers, session, clock = legends
    conn.execute("UPDATE players SET level = 18 WHERE id = ?", (pid,))
    conn.commit()
    res = _query(reg, handlers, session, store=7)
    assert res.status == 327957


def test_store7_after_the_stay_refused_329986_and_queues_5_2022(reg, legends) -> None:
    conn, pid, handlers, session, clock = legends
    clock["now"] = T0 + 3600
    res = _query(reg, handlers, session, store=7)
    assert res.status == 329986
    assert [(s, c, m.store) for (s, c, m) in session.outbox] == [(5, 2022, 7)]


def test_send_away_queues_5_2022_store7_once_with_its_answer(reg, cfg, settings, legends) -> None:
    """Run 14 finding 2: the stall is drawn from shenIsCome and leaves only on
    5_2022 {7} (RPGGame.lua:955-969 -> legends_update_event ->
    GameSceneOtherPanel:updateLegends). No Lua listens to 5_2590, so the
    notice simply follows the empty answer. It fires once: neither the next
    query nor the next login repeats it."""
    from server.modules import player

    conn, pid, handlers, session, clock = legends
    # LegendsUI.lua:156-162 sends 5_2589 {} and closes the shop.
    res = handlers[(5, 2589)](session, reg.message_class("ExitSoulStoreReq")())
    assert type(res).__name__ == "ExitSoulStoreRes"
    res.SerializeToString()
    assert [(s, c, m.store) for (s, c, m) in session.outbox] == [(5, 2022, 7)]
    assert session.reply_after == 0 and session.reply_last is False
    session.outbox.clear()
    res = _query(reg, handlers, session, store=7)
    assert res.status == 329986
    assert session.outbox == []
    player.handlers(reg, settings, conn, cfg)[(5, 2005)](
        session, reg.message_class("QueryMyselfReq")()
    )
    assert [c for (s, c, m) in session.outbox if (s, c) in ((5, 2020), (5, 2022))] == []


def _legends_owning(merchant, cfg, reg, stones: dict[int, int]):
    """The merchant fixture at level 19 owning `stones`, then store 7 brought
    in at T0; returns the 5_2020 store as well."""
    from server.db import grant_item
    from server.modules import mystery

    conn, pid, handlers, session, clock, _appear = merchant
    conn.execute("UPDATE players SET level = 19 WHERE id = ?", (pid,))
    conn.commit()
    for entry, amount in stones.items():
        grant_item(conn, pid, entry, amount)
    never = random.Random(0)
    never.random = lambda: 0.99
    assert mystery.on_energy_spent(conn, cfg, reg, session, pid, 400, rng=never, now=T0)
    pushed = [m.store for (s, c, m) in session.outbox if (s, c) == (5, 2020)]
    session.outbox.clear()
    return conn, pid, handlers, session, clock, pushed


def test_store7_carries_the_soul_stone_it_takes_and_currency_refresh(reg, cfg, merchant) -> None:
    """MysteryData.lua:52-58 reads ClientStore.item (the soul stone the store
    takes) and currency_refresh; MysteryItemData.lua:50-55 divides the price by
    item_diamond_info[item].diamond, LegendsUI.lua:303-311 draws Refresh and
    "Send away" only when currency_refresh is true."""
    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 30}
    )
    assert [p.item for p in pushed] == [104000]
    assert pushed[0].currency_refresh is True
    res = _query(reg, handlers, session, store=7)
    assert res.status == 0
    assert res.store.item == 104000
    assert res.store.currency_refresh is True
    assert cfg.item_diamond(104000) == 280
    # A refresh keeps the stone of this stay.
    res = _query(reg, handlers, session, store=7, op=2)
    assert res.status == 0
    assert res.store.item == 104000
    assert res.store.currency_refresh is True


def test_store7_owning_no_soul_stone_still_names_one(reg, cfg, merchant) -> None:
    conn, pid, handlers, session, clock, pushed = _legends_owning(merchant, cfg, reg, {})
    res = _query(reg, handlers, session, store=7)
    assert res.status == 0
    assert cfg.item_diamond(res.store.item) > 0
    assert pushed[0].item == res.store.item


def test_store7_stay_from_before_the_fix_gets_a_stone_on_query(reg, cfg, merchant) -> None:
    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 30}
    )
    conn.execute("UPDATE players SET legends_item = 0 WHERE id = ?", (pid,))
    conn.commit()
    res = _query(reg, handlers, session, store=7)
    assert res.store.item == 104000
    row = conn.execute("SELECT legends_item FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(row[0]) == 104000


def test_store2_carries_no_soul_stone(reg, merchant) -> None:
    conn, pid, handlers, session, clock, appear = merchant
    appear()
    res = _query(reg, handlers, session, store=2)
    assert not res.store.HasField("item")
    assert not res.store.HasField("currency_refresh")


def test_store7_buy_charges_soul_stones_not_diamonds(reg, cfg, merchant) -> None:
    """Merchandise 700020 is item 100000 x5 for price 2800; store 7 takes
    ceil(2800 / item_diamond_info[104000].diamond 280) = 10 stones of 104000
    (LegendsUI.lua:203, ShopBuyPanel.lua:266-270)."""
    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 12}
    )
    _query(reg, handlers, session, store=7)
    _seed_slots(conn, pid, 7, [700020])
    gold, diamond = _wallet(conn, pid)
    res = _buy(reg, handlers, session, store=7, index=0)
    assert res.status == 0
    assert _wallet(conn, pid) == (gold, diamond)
    owned = {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)}
    assert owned == {104000: 2, 100000: 5}
    changed = [list(m.data) for (s, c, m) in session.outbox if c == 2008 and m.ident == 4]
    assert [104000.0, 2.0] in changed


def test_store7_buy_short_of_soul_stones_refused_327942(reg, cfg, merchant) -> None:
    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 9}
    )
    _query(reg, handlers, session, store=7)
    _seed_slots(conn, pid, 7, [700020])
    before = _wallet(conn, pid)
    res = _buy(reg, handlers, session, store=7, index=0)
    assert res.status == 327942
    assert _wallet(conn, pid) == before
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {104000: 9}


def test_failed_store7_buy_keeps_the_stones(reg, cfg, merchant, monkeypatch) -> None:
    """The soul stones are taken in the buy's one transaction: a failed grant
    rolls them back with the slot and the queued pushes."""
    from server.modules import item

    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 12}
    )
    _query(reg, handlers, session, store=7)
    _seed_slots(conn, pid, 7, [700020])
    session.outbox.clear()

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, store=7, index=0)
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {104000: 12}
    assert _slot_bought(conn, pid, 7) == 0
    assert session.outbox == []


# --- store 11 (神器商店): unlock_chapter is a divine-ruins (type 8) chapter --


def _store11_unlocks(conn, cfg) -> set[int]:
    """unlock_chapter of every store-11 row generate_slots may pick."""
    from server.db import find_player

    store_row = {"entry": 11, "merchandise_amount": 10_000}
    slots = shop.generate_slots(conn, cfg, find_player(conn, "stefan"), store_row,
                                random.Random(1))
    by_entry = {int(r["entry"]): int(r["unlock_chapter"] or 0) for r in cfg.merchandise(11)}
    return {by_entry[s["merchandise"]] for s in slots}


def test_mojun_win_does_not_unlock_store11_items(cfg, world) -> None:
    """Mojun stages sit in type-12 chapters 8010000+, above every store-11
    unlock_chapter (5010000-5150000)."""
    from server.db import upsert_level

    conn, pid, _handlers, _session = world
    upsert_level(conn, pid, 8010100, star=3)
    assert _store11_unlocks(conn, cfg) == {0}


def test_divine_ruins_clear_unlocks_its_chapter_only(cfg, world) -> None:
    from server.db import upsert_level

    conn, pid, _handlers, _session = world
    upsert_level(conn, pid, 5010000, star=1)          # first stage of 第2章
    upsert_level(conn, pid, 8010100, star=3)
    assert _store11_unlocks(conn, cfg) == {0, 5010000}


def test_store7_with_no_soul_stone_table_refuses_327681(reg, cfg, merchant, monkeypatch) -> None:
    """A stay from before legends_item with an empty item_diamond_info: the
    query and a buy refuse 327681 instead of raising."""
    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 30}
    )
    _seed_slots(conn, pid, 7, [700020])
    conn.execute("UPDATE players SET legends_item = 0 WHERE id = ?", (pid,))
    conn.commit()
    monkeypatch.setattr(cfg, "item_diamond_entries", lambda: [])
    assert _query(reg, handlers, session, store=7).status == 327681
    assert _buy(reg, handlers, session, store=7, index=0).status == 327681
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {104000: 30}


def test_store7_stone_without_a_diamond_value_refuses_the_buy_327681(
    reg, cfg, merchant, monkeypatch
) -> None:
    conn, pid, handlers, session, clock, pushed = _legends_owning(
        merchant, cfg, reg, {104000: 30}
    )
    _query(reg, handlers, session, store=7)
    _seed_slots(conn, pid, 7, [700020])
    monkeypatch.setattr(cfg, "item_diamond", lambda entry: None)
    assert _buy(reg, handlers, session, store=7, index=0).status == 327681
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {104000: 30}


# --- stores 25 (魔王地宫商店) and 28 (神兽商店), plan B2 Wave 4 A8 ---------------
# Store 25 sells six rows for category 81 (devil_money) and three for
# diamonds; store 28 five for category 86 (pet_money) and one for diamonds.
# The client checks the balance itself before 5_2135 (ShopBuyPanel.lua:478-497).
def _coin_buy(reg, cfg, world, store, currency, column, short=327942):
    from server.modules import notify

    conn, pid, handlers, session = world
    merch = next(r for r in cfg.merchandise(store) if int(r["price_type"]) == currency)
    price = int(merch["price"])
    _query(reg, handlers, session, store=store)
    _seed_slots(conn, pid, store, [int(merch["entry"])])
    conn.execute(f"UPDATE players SET {column} = ? WHERE id = ?", (price - 1, pid))
    conn.commit()
    assert _buy(reg, handlers, session, store=store, index=0).status == short
    conn.execute(f"UPDATE players SET {column} = ? WHERE id = ?", (price + 5, pid))
    conn.commit()
    before = _wallet(conn, pid)
    session.outbox.clear()
    assert _buy(reg, handlers, session, store=store, index=0).status == 0
    assert int(conn.execute(f"SELECT {column} FROM players WHERE id = ?", (pid,)).fetchone()[0]) == 5
    assert _wallet(conn, pid) == before
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        int(merch["item"]): int(merch["amount"])}
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for([column])]
    assert [list(m.data) for m in pushed] == [[5.0]]


def test_store25_sells_for_devil_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 25, 81, "devil_money")


def test_store28_sells_for_pet_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 28, 86, "pet_money")


# --- store 11 (神器商店), run 15 finding 1 ---------------------------------------
# 618 of its 716 rows cost price type 61, the artifact smelt currency
# (ClientPlayer.COST_ATRIFACT_TYPE, players.artifact_smelt); the rest diamonds.
def _artifact_store(reg, cfg, world):
    conn, pid, handlers, session = world
    merch = next(r for r in cfg.merchandise(11) if int(r["price_type"]) == 61)
    _query(reg, handlers, session, store=11)
    _seed_slots(conn, pid, 11, [int(merch["entry"])])
    return conn, pid, handlers, session, merch


def _smelt(conn, pid) -> int:
    return int(conn.execute(
        "SELECT artifact_smelt FROM players WHERE id = ?", (pid,)).fetchone()[0])


def test_store11_sells_for_smelt_currency(reg, cfg, world) -> None:
    from server.modules import notify

    conn, pid, handlers, session, merch = _artifact_store(reg, cfg, world)
    price = int(merch["price"])
    conn.execute("UPDATE players SET artifact_smelt = ? WHERE id = ?", (price + 5, pid))
    conn.commit()
    before = _wallet(conn, pid)
    session.outbox.clear()
    assert _buy(reg, handlers, session, store=11, index=0).status == 0
    assert _smelt(conn, pid) == 5
    assert _wallet(conn, pid) == before
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        int(merch["item"]): int(merch["amount"])}
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for(["artifact_smelt"])]
    assert [list(m.data) for m in pushed] == [[5.0]]


def test_store11_short_smelt_currency_refuses_337006(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch = _artifact_store(reg, cfg, world)
    conn.execute("UPDATE players SET artifact_smelt = ? WHERE id = ?",
                 (int(merch["price"]) - 1, pid))
    conn.commit()
    before = _wallet(conn, pid)
    session.outbox.clear()
    assert _buy(reg, handlers, session, store=11, index=0).status == 337006
    assert _smelt(conn, pid) == int(merch["price"]) - 1
    assert _wallet(conn, pid) == before
    assert list(items_of(conn, pid)) == []
    slots = json.loads(conn.execute(
        "SELECT slots FROM stores WHERE player_id = ? AND store = 11", (pid,)).fetchone()[0])
    assert slots[0]["buy"] == 0
    assert session.outbox == []


# --- store 3 (竞技场商店), plan B2 Wave 5 A4 --------------------------------------
# All 128 rows cost price type 51, the arena coins (players.arena_point);
# short answers 327947 竞技场代币不足.
def _arena_store(reg, cfg, world):
    conn, pid, handlers, session = world
    merch = next(r for r in cfg.merchandise(3) if int(r["price_type"]) == 51)
    _query(reg, handlers, session, store=3)
    _seed_slots(conn, pid, 3, [int(merch["entry"])])
    return conn, pid, handlers, session, merch


def _arena_point(conn, pid) -> int:
    return int(conn.execute(
        "SELECT arena_point FROM players WHERE id = ?", (pid,)).fetchone()[0])


def test_store3_sells_for_arena_coins(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch = _arena_store(reg, cfg, world)
    price = int(merch["price"])
    conn.execute("UPDATE players SET arena_point = ? WHERE id = ?", (price + 5, pid))
    conn.commit()
    before = _wallet(conn, pid)
    assert _buy(reg, handlers, session, store=3, index=0).status == 0
    assert _arena_point(conn, pid) == 5
    assert _wallet(conn, pid) == before
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        int(merch["item"]): int(merch["amount"])}
    slots = json.loads(conn.execute(
        "SELECT slots FROM stores WHERE player_id = ? AND store = 3", (pid,)).fetchone()[0])
    assert slots[0]["buy"] == 1


def test_store3_short_refused_327947(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch = _arena_store(reg, cfg, world)
    conn.execute("UPDATE players SET arena_point = ? WHERE id = ?",
                 (int(merch["price"]) - 1, pid))
    conn.commit()
    before = _wallet(conn, pid)
    session.outbox.clear()
    assert _buy(reg, handlers, session, store=3, index=0).status == 327947
    assert _arena_point(conn, pid) == int(merch["price"]) - 1
    assert _wallet(conn, pid) == before
    assert list(items_of(conn, pid)) == []
    assert session.outbox == []


def test_store3_purchase_pushes_arena_point(reg, cfg, world) -> None:
    from server.modules import notify

    conn, pid, handlers, session, merch = _arena_store(reg, cfg, world)
    conn.execute("UPDATE players SET arena_point = ? WHERE id = ?",
                 (int(merch["price"]) + 5, pid))
    conn.commit()
    session.outbox.clear()
    assert _buy(reg, handlers, session, store=3, index=0).status == 0
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for(["arena_point"])]
    assert [list(m.data) for m in pushed] == [[5.0]]


# --- stores 9, 10 and 12, plan B2 Wave 5 A5 ----------------------------------------
# Store 9 公会商店: 123 rows, all price type 59 (guild_money), short 327976
# 公会代币不足. Store 10 远古斗技场商店: 124 rows, all type 55 (toparena_money),
# short 327980 巅峰竞技场代币不足. Store 12 公会秘藏商店: 193 rows type 70
# (gve_money), short 338005 秘藏币不足, and 50 for diamonds. Store 13 is
# diamonds only and already sold.
def test_store9_sells_for_guild_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 9, 59, "guild_money", short=327976)


def test_store10_sells_for_toparena_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 10, 55, "toparena_money", short=327980)


def test_store12_sells_for_gve_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 12, 70, "gve_money", short=338005)


# --- Wave 8 A2: the lifetime mystery-shop diamond counter (carnival kind 11) --


def _mystery_total(conn, pid) -> int:
    return int(conn.execute(
        "SELECT mystery_diamond_buys_total FROM players WHERE id = ?", (pid,)
    ).fetchone()[0])


def _store2_row(cfg, currency):
    return next(
        r for r in cfg.merchandise(2)
        if int(r["price_type"]) == currency and cfg.item(int(r["item"])) is not None
    )


def _store2_buy(reg, cfg, merchant, currency, wallet):
    conn, pid, handlers, session, clock, appear = merchant
    appear()
    assert _query(reg, handlers, session, store=2).status == 0
    merch = _store2_row(cfg, currency)
    _seed_slots(conn, pid, 2, [int(merch["entry"])])
    column = shop.CURRENCY_FIELDS[currency]
    conn.execute(
        f"UPDATE players SET {column} = ? WHERE id = ?", (wallet(int(merch["price"])), pid)
    )
    conn.commit()
    return _buy(reg, handlers, session, store=2, index=0)


def test_mystery_diamond_buy_counts(reg, cfg, merchant) -> None:
    conn, pid = merchant[0], merchant[1]
    res = _store2_buy(reg, cfg, merchant, shop.CURRENCY_DIAMOND, lambda price: price)
    assert res.status == 0
    assert _mystery_total(conn, pid) == 1
    assert _wallet(conn, pid)[1] == 0


def test_other_store_buys_do_not_count(reg, cfg, merchant) -> None:
    conn, pid, handlers, session = merchant[:4]
    # Store 1 for gold.
    _query(reg, handlers, session)
    _seed_slots(conn, pid, 1, [100020])
    conn.execute("UPDATE players SET gold = 20000 WHERE id = ?", (pid,))
    conn.commit()
    assert _buy(reg, handlers, session, index=0).status == 0
    assert _mystery_total(conn, pid) == 0
    # Store 2 for gold.
    res = _store2_buy(reg, cfg, merchant, shop.CURRENCY_GOLD, lambda price: price)
    assert res.status == 0
    assert _mystery_total(conn, pid) == 0


def test_failed_buy_does_not_count(reg, cfg, merchant) -> None:
    conn, pid = merchant[0], merchant[1]
    res = _store2_buy(reg, cfg, merchant, shop.CURRENCY_DIAMOND, lambda price: price - 1)
    assert res.status == 327938
    assert _mystery_total(conn, pid) == 0


# --- Wave 8 B2 commit 1a: one transaction per purchase -------------------------


def _slot_bought(conn, pid, store) -> int:
    slots = json.loads(conn.execute(
        "SELECT slots FROM stores WHERE player_id = ? AND store = ?", (pid, store)
    ).fetchone()[0])
    return int(slots[0]["buy"])


@pytest.mark.parametrize("store, currency, column", [
    (1, 1, "gold"),           # store 1 普通金币商店, gold through db.spend
    (3, 51, "arena_point"),   # store 3 竞技场商店, a coin column
])
def test_failed_buy_rolls_back_the_charge(reg, cfg, world, monkeypatch,
                                          store, currency, column) -> None:
    from server.modules import item

    conn, pid, handlers, session = world
    merch = next(r for r in cfg.merchandise(store) if int(r["price_type"]) == currency
                 and cfg.item(int(r["item"])) is not None)
    _query(reg, handlers, session, store=store)
    _seed_slots(conn, pid, store, [int(merch["entry"])])
    conn.execute(f"UPDATE players SET {column} = ? WHERE id = ?",
                 (int(merch["price"]) + 5, pid))
    conn.commit()
    session.outbox.clear()

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, store=store, index=0)
    balance = int(conn.execute(
        f"SELECT {column} FROM players WHERE id = ?", (pid,)).fetchone()[0])
    assert balance == int(merch["price"]) + 5
    assert _slot_bought(conn, pid, store) == 0
    assert items_of(conn, pid) == []
    assert session.outbox == []


# --- Wave 8 B2 commit 1b: stores 4 and 21 sell for goddess coins (O-W8-5) ------
# Store 4 女神试炼商店: all 15 rows price type 52; store 21 女神试炼装备: 123 rows
# type 52 and 2 diamonds. Type 52 is players.angel_money (ClientPlayer.lua:151,
# 654-655); short answers 327946 女神代币不足.


def _angel_money(conn, pid) -> int:
    return int(conn.execute(
        "SELECT angel_money FROM players WHERE id = ?", (pid,)).fetchone()[0])


def test_store4_sells_for_goddess_coins(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 4, 52, "angel_money", short=327946)


def test_store21_sells_for_goddess_coins(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 21, 52, "angel_money", short=327946)


def _goddess_store(reg, cfg, world, coins):
    conn, pid, handlers, session = world
    merch = next(r for r in cfg.merchandise(4) if int(r["price_type"]) == 52)
    _query(reg, handlers, session, store=4)
    _seed_slots(conn, pid, 4, [int(merch["entry"])])
    conn.execute("UPDATE players SET angel_money = ? WHERE id = ?",
                 (coins(int(merch["price"])), pid))
    conn.commit()
    session.outbox.clear()
    return conn, pid, handlers, session, merch


def test_goddess_coins_short_refused_327946(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch = _goddess_store(
        reg, cfg, world, lambda price: price - 1)
    before = _wallet(conn, pid)
    assert _buy(reg, handlers, session, store=4, index=0).status == 327946
    assert _angel_money(conn, pid) == int(merch["price"]) - 1
    assert _wallet(conn, pid) == before
    assert items_of(conn, pid) == []
    assert _slot_bought(conn, pid, 4) == 0
    assert session.outbox == []


def test_goddess_coin_buy_pushes_angel_money(reg, cfg, world) -> None:
    from server.modules import notify

    conn, pid, handlers, session, merch = _goddess_store(
        reg, cfg, world, lambda price: price + 7)
    assert _buy(reg, handlers, session, store=4, index=0).status == 0
    assert _angel_money(conn, pid) == 7
    assert _slot_bought(conn, pid, 4) == 1
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for(["angel_money"])]
    assert [list(m.data) for m in pushed] == [[7.0]]


def test_failed_goddess_coin_buy_keeps_the_coins(reg, cfg, world, monkeypatch) -> None:
    from server.modules import item

    conn, pid, handlers, session, merch = _goddess_store(
        reg, cfg, world, lambda price: price + 7)

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, store=4, index=0)
    assert _angel_money(conn, pid) == int(merch["price"]) + 7
    assert _slot_bought(conn, pid, 4) == 0
    assert items_of(conn, pid) == []
    assert session.outbox == []


# --- Wave 9 B4: the cross-server shops sell (stores 15-18, O-W9-12) -----------
# Stores 15 and 17 (积分赛商店) sell every row for type 72, players.cross_money,
# short 338033 个人跨服战积分赛代币不足; their min_rank is always 0. Stores 16
# and 18 (天梯赛/大师赛商店) sell for type 73, players.cross_rise_money, short
# 338036 个人跨服战大师赛代币不足. A store 16/18 row with min_rank m > 0 sells
# only when 0 < tournament.master_rank <= m (StoreDataHelp.lua:82-97), else
# 338032 条件未达到,无法购买.


def _cross_store(reg, cfg, world, store, coins, rank_row, master_rank=None):
    """One slot of `store` (a row whose min_rank is > 0 when `rank_row`, else
    0), the coin column at coins(price), and a tournament row at `master_rank`
    (None = no row)."""
    conn, pid, handlers, session = world
    merch = next(r for r in cfg.merchandise(store)
                 if (int(r["min_rank"]) > 0) == rank_row
                 and cfg.item(int(r["item"])) is not None)
    column = shop.CURRENCY_FIELDS[int(merch["price_type"])]
    _query(reg, handlers, session, store=store)
    _seed_slots(conn, pid, store, [int(merch["entry"])])
    conn.execute(f"UPDATE players SET {column} = ? WHERE id = ?",
                 (coins(int(merch["price"])), pid))
    if master_rank is not None:
        conn.execute("INSERT INTO tournament (player_id, master_rank) VALUES (?, ?)",
                     (pid, master_rank))
    conn.commit()
    session.outbox.clear()
    return conn, pid, handlers, session, merch, column


def _set_master_rank(conn, pid, rank) -> None:
    conn.execute("UPDATE tournament SET master_rank = ? WHERE player_id = ?", (rank, pid))
    conn.commit()


def _coins(conn, pid, column) -> int:
    return int(conn.execute(
        f"SELECT {column} FROM players WHERE id = ?", (pid,)).fetchone()[0])


def _bought_ok(conn, pid, store, merch, column, left) -> None:
    assert _coins(conn, pid, column) == left
    assert _slot_bought(conn, pid, store) == 1
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        int(merch["item"]): int(merch["amount"])}


def _refused_untouched(conn, pid, store, column, coins, session) -> None:
    assert _coins(conn, pid, column) == coins
    assert _slot_bought(conn, pid, store) == 0
    assert items_of(conn, pid) == []
    assert session.outbox == []


def test_store15_sells_for_cross_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 15, 72, "cross_money", short=338033)


def test_store17_sells_for_cross_money(reg, cfg, world) -> None:
    _coin_buy(reg, cfg, world, 17, 72, "cross_money", short=338033)


def test_store16_sells_inside_its_rank(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price + 3, rank_row=True,
        master_rank=10_000)
    m = int(merch["min_rank"])
    assert _buy(reg, handlers, session, store=16, index=0).status == 338032
    _set_master_rank(conn, pid, m + 1)
    assert _buy(reg, handlers, session, store=16, index=0).status == 338032
    _refused_untouched(conn, pid, 16, column, int(merch["price"]) + 3, session)
    _set_master_rank(conn, pid, 1)
    assert _buy(reg, handlers, session, store=16, index=0).status == 0
    _bought_ok(conn, pid, 16, merch, column, 3)


def test_store16_sells_at_rank_equal_to_min_rank(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price, rank_row=True, master_rank=0)
    _set_master_rank(conn, pid, int(merch["min_rank"]))
    assert _buy(reg, handlers, session, store=16, index=0).status == 0
    _bought_ok(conn, pid, 16, merch, column, 0)


def test_store16_rank_row_refused_338032_without_master_rank(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price + 3, rank_row=True, master_rank=0)
    assert _buy(reg, handlers, session, store=16, index=0).status == 338032
    _refused_untouched(conn, pid, 16, column, int(merch["price"]) + 3, session)


def test_store16_rank_row_refused_338032_without_a_tournament_row(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price + 3, rank_row=True)
    assert _buy(reg, handlers, session, store=16, index=0).status == 338032
    _refused_untouched(conn, pid, 16, column, int(merch["price"]) + 3, session)


def test_store18_rank_0_row_sells_without_master_rank(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 18, lambda price: price + 2, rank_row=False)
    assert int(merch["min_rank"]) == 0
    assert _buy(reg, handlers, session, store=18, index=0).status == 0
    _bought_ok(conn, pid, 18, merch, column, 2)


def test_cross_money_short_refused_338033(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 15, lambda price: price - 1, rank_row=False)
    assert column == "cross_money"
    before = _wallet(conn, pid)
    assert _buy(reg, handlers, session, store=15, index=0).status == 338033
    _refused_untouched(conn, pid, 15, column, int(merch["price"]) - 1, session)
    assert _wallet(conn, pid) == before


def test_cross_rise_money_short_refused_338036(reg, cfg, world) -> None:
    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price - 1, rank_row=True, master_rank=1)
    assert column == "cross_rise_money"
    before = _wallet(conn, pid)
    assert _buy(reg, handlers, session, store=16, index=0).status == 338036
    _refused_untouched(conn, pid, 16, column, int(merch["price"]) - 1, session)
    assert _wallet(conn, pid) == before


def test_cross_coin_buy_pushes_the_coin(reg, cfg, world) -> None:
    from server.modules import notify

    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price + 9, rank_row=True, master_rank=1)
    assert _buy(reg, handlers, session, store=16, index=0).status == 0
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for(["cross_rise_money"])]
    assert [list(m.data) for m in pushed] == [[9.0]]


def test_failed_cross_coin_buy_keeps_the_coins(reg, cfg, world, monkeypatch) -> None:
    from server.modules import item

    conn, pid, handlers, session, merch, column = _cross_store(
        reg, cfg, world, 16, lambda price: price + 9, rank_row=True, master_rank=1)

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, store=16, index=0)
    _refused_untouched(conn, pid, 16, column, int(merch["price"]) + 9, session)


# --- Wave 11 B4: store 22 sells for peak coins, with the top-4 discount -------
# Store 22 巅峰跨服赛商店 (AllShopUI.STORE_TPYE_CROSS_PVP, AllShopUI.lua:43,
# 183-187): all 57 merchandise_info rows cost price type 79, players.magic_money;
# short answers 327942 没有足够道具 (plan settled 7). The top 4 of an edition get
# magic.discount_left buys at discount_pct (20, MAGIC_STORE_DISCOUNT) until
# discount_until (O-W11-9). The client shows floor(price * discount / 100)
# (NormalShopRender.lua:126-128, AllShopUI.lua:831-833), run 26a row (f).
M3000, M576, M500 = 2300050, 2300400, 2300140   # store 22 rows priced 3000, 576, 500


@pytest.fixture
def peak(settings, cfg, reg):
    """`world` with an injected clock at T0 (O-W11-9 reads discount_until)."""
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1280000, diamond=18888)
    now = [T0]
    handlers = shop.handlers(reg, settings, conn, cfg, rng=random.Random(7),
                             clock=lambda: now[0])
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, now


def _peak_store(reg, peak, entries, coins, left=None, until=T0 + 3600):
    """Store 22 seeded with `entries`, `coins` peak coins and, when `left` is
    not None, a magic row with that many 20 % buys until `until`."""
    conn, pid, handlers, session, now = peak
    _query(reg, handlers, session, store=22)
    _seed_slots(conn, pid, 22, entries)
    conn.execute("UPDATE players SET magic_money = ? WHERE id = ?", (coins, pid))
    if left is not None:
        conn.execute(
            "INSERT INTO magic (player_id, discount_left, discount_pct, discount_until)"
            " VALUES (?, ?, 20, ?)", (pid, left, until))
    conn.commit()
    session.outbox.clear()


def _magic_money(conn, pid) -> int:
    return _coins(conn, pid, "magic_money")


def _discount_left(conn, pid) -> int:
    return int(conn.execute(
        "SELECT discount_left FROM magic WHERE player_id = ?", (pid,)).fetchone()[0])


def _discounts(reg, peak, store=22) -> set[int]:
    _c, _p, handlers, session, _n = peak
    res = _query(reg, handlers, session, store=store)
    assert res.status == 0
    return {s.discount for s in res.store.merchandise}


def test_store22_sells_for_magic_money(reg, cfg, peak) -> None:
    from server.modules import notify

    conn, pid, handlers, session, _now = peak
    _peak_store(reg, peak, [M500], 5000)
    before = _wallet(conn, pid)
    assert _buy(reg, handlers, session, store=22, index=0).status == 0
    assert _magic_money(conn, pid) == 4500
    assert _wallet(conn, pid) == before
    assert _slot_bought(conn, pid, 22) == 1
    merch = next(r for r in cfg.merchandise(22) if int(r["entry"]) == M500)
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        int(merch["item"]): int(merch["amount"])}
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for(["magic_money"])]
    assert [list(m.data) for m in pushed] == [[4500.0]]


def test_store22_short_refused_327942(reg, peak) -> None:
    conn, pid, handlers, session, _now = peak
    _peak_store(reg, peak, [M500], 499)
    assert _buy(reg, handlers, session, store=22, index=0).status == 327942
    _refused_untouched(conn, pid, 22, "magic_money", 499, session)
    # With a discount the same 499 covers the 100 the client shows.
    conn.execute("INSERT INTO magic (player_id, discount_left, discount_pct, discount_until)"
                 " VALUES (?, 1, 20, ?)", (pid, T0 + 3600))
    conn.commit()
    assert _buy(reg, handlers, session, store=22, index=0).status == 0
    assert _magic_money(conn, pid) == 399


def test_store22_lists_discount_20_for_a_champion(reg, peak) -> None:
    _peak_store(reg, peak, [M3000, M576, M500], 5000, left=3)
    assert _discounts(reg, peak) == {20}


def test_store22_discounted_buy_charges_floor(reg, peak) -> None:
    conn, pid, handlers, session, _now = peak
    _peak_store(reg, peak, [M3000, M576, M500], 5000, left=3)
    assert _buy(reg, handlers, session, store=22, index=0).status == 0
    assert (_magic_money(conn, pid), _discount_left(conn, pid)) == (4400, 2)   # 3000 * 20 // 100 = 600
    assert _buy(reg, handlers, session, store=22, index=1).status == 0
    assert (_magic_money(conn, pid), _discount_left(conn, pid)) == (4285, 1)   # 576 * 20 // 100 = 115
    assert _buy(reg, handlers, session, store=22, index=2).status == 0
    assert (_magic_money(conn, pid), _discount_left(conn, pid)) == (4185, 0)   # 500 * 20 // 100 = 100


def test_store22_after_the_last_discounted_buy_lists_100(reg, peak) -> None:
    conn, pid, handlers, session, _now = peak
    _peak_store(reg, peak, [M500, M500], 5000, left=1)
    assert _buy(reg, handlers, session, store=22, index=0).status == 0
    assert (_magic_money(conn, pid), _discount_left(conn, pid)) == (4900, 0)
    assert _discounts(reg, peak) == {100}
    # The next buy pays the full 500 and leaves discount_left at 0.
    assert _buy(reg, handlers, session, store=22, index=1).status == 0
    assert (_magic_money(conn, pid), _discount_left(conn, pid)) == (4400, 0)


def test_store22_discount_expires_at_until(reg, peak) -> None:
    conn, pid, handlers, session, now = peak
    _peak_store(reg, peak, [M500], 5000, left=3, until=T0 + 100)
    now[0] = T0 + 99
    assert _discounts(reg, peak) == {20}
    now[0] = T0 + 100
    assert _discounts(reg, peak) == {100}
    assert _buy(reg, handlers, session, store=22, index=0).status == 0
    assert (_magic_money(conn, pid), _discount_left(conn, pid)) == (4500, 3)


def test_store22_without_a_magic_row_lists_100(reg, peak) -> None:
    conn, pid, _h, _s, _now = peak
    _peak_store(reg, peak, [M500], 5000)
    assert conn.execute("SELECT 1 FROM magic WHERE player_id = ?", (pid,)).fetchone() is None
    assert _discounts(reg, peak) == {100}


def test_other_stores_keep_discount_100(reg, peak) -> None:
    conn, pid, handlers, session, _now = peak
    _peak_store(reg, peak, [M500], 5000, left=3)
    assert _discounts(reg, peak, store=1) == {100}
    _seed_slots(conn, pid, 1, [100020])
    gold, _ = _wallet(conn, pid)
    assert _buy(reg, handlers, session, store=1, index=0).status == 0
    assert _wallet(conn, pid)[0] == gold - 20000
    assert _discount_left(conn, pid) == 3


def test_failed_discounted_buy_keeps_coins_and_discount(reg, peak, monkeypatch) -> None:
    from server.modules import item

    conn, pid, handlers, session, _now = peak
    _peak_store(reg, peak, [M500], 5000, left=3)

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, store=22, index=0)
    _refused_untouched(conn, pid, 22, "magic_money", 5000, session)
    assert _discount_left(conn, pid) == 3


# --- Wave 14 B6: store 19 GVG随机商店 sells for 战功 (coin 74) ---------------------
# store_info 19: merchandise_amount 10, free_refresh 1, refresh_cost
# "100|2,200|2,..." in diamonds (type 9). All 124 merchandise_info rows cost
# price type 74 (ClientPlayer.COST_GVG_TYPE, players.crusade_point); short
# answers 338091 公会争霸战功不足. Store 20 has no store_info row (O-W14-17).
CRUSADE_STORE = 19
M1900060 = 1900060  # merchandise_info: item 30000 x1 for 380 战功


def _crusade_point(conn, pid) -> int:
    return int(conn.execute(
        "SELECT crusade_point FROM players WHERE id = ?", (pid,)).fetchone()[0])


def _crusade_store(reg, world, coins):
    conn, pid, handlers, session = world
    assert _query(reg, handlers, session, store=CRUSADE_STORE).status == 0
    _seed_slots(conn, pid, CRUSADE_STORE, [M1900060])
    conn.execute("UPDATE players SET crusade_point = ? WHERE id = ?", (coins, pid))
    conn.commit()
    session.outbox.clear()
    return conn, pid, handlers, session


def test_store19_lists_ten_slots_priced_in_crusade_point(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    res = _query(reg, handlers, session, store=CRUSADE_STORE)
    assert res.status == 0
    assert res.store.store == CRUSADE_STORE
    assert res.store.remain_free_refresh == 1
    slots = list(res.store.merchandise)
    assert len(slots) == 10
    assert len({s.merchandise for s in slots}) == 10
    rows = {int(r["entry"]): r for r in cfg.merchandise(CRUSADE_STORE)}
    assert len(rows) == 124
    assert {int(r["price_type"]) for r in rows.values()} == {74}
    for s in slots:
        assert int(rows[s.merchandise]["price_type"]) == 74
        assert s.discount == 100


def test_store19_sells_for_crusade_point(reg, cfg, world) -> None:
    from server.modules import notify

    conn, pid, handlers, session = _crusade_store(reg, world, 1000)
    before = _wallet(conn, pid)
    res = _buy(reg, handlers, session, store=CRUSADE_STORE, index=0)
    assert res.status == 0
    assert _crusade_point(conn, pid) == 620
    assert _wallet(conn, pid) == before
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {30000: 1}
    assert _slot_bought(conn, pid, CRUSADE_STORE) == 1
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
              and m.flags == notify.flags_for(["crusade_point"])]
    assert [list(m.data) for m in pushed] == [[620.0]]


def test_store19_failed_buy_rolls_back(reg, cfg, world, monkeypatch) -> None:
    from server.modules import item

    conn, pid, handlers, session = _crusade_store(reg, world, 1000)

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, store=CRUSADE_STORE, index=0)
    assert _crusade_point(conn, pid) == 1000
    assert _slot_bought(conn, pid, CRUSADE_STORE) == 0
    assert items_of(conn, pid) == []
    assert session.outbox == []


def test_store19_short_refused_338091(reg, cfg, world) -> None:
    conn, pid, handlers, session = _crusade_store(reg, world, 379)
    res = _buy(reg, handlers, session, store=CRUSADE_STORE, index=0)
    assert res.status == 338091
    assert _crusade_point(conn, pid) == 379
    assert _slot_bought(conn, pid, CRUSADE_STORE) == 0
    assert items_of(conn, pid) == []
    assert session.outbox == []


def test_store19_refresh_costs_diamonds_after_the_free_one(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session, store=CRUSADE_STORE)
    gold, diamond = _wallet(conn, pid)
    res = _query(reg, handlers, session, store=CRUSADE_STORE, op=2)
    assert res.status == 0
    assert res.store.remain_free_refresh == 0
    assert _wallet(conn, pid) == (gold, diamond)
    res = _query(reg, handlers, session, store=CRUSADE_STORE, op=2)
    assert res.status == 0
    assert len(res.store.merchandise) == 10
    assert _wallet(conn, pid) == (gold, diamond - 100)
    assert _crusade_point(conn, pid) == 0


def test_store20_still_refused_327681(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    assert cfg.store(20) is None
    assert _query(reg, handlers, session, store=20).status == 327681
    assert _buy(reg, handlers, session, store=20, index=0).status == 327681


# --- Wave 17 B2: nobility shop slots and discount (O-W17-5) ----------------------
# nobility_level_info level 3, effect_type 2: store 1 slots +2 (VIP 2: +3, VIP 5:
# +4); level 4, effect_type 3: store 1 price x0.9 (VIP 6: x0.8). Both "刷新后激活":
# they apply at the next slot generation, and the discount is stored per slot in
# stores.slots so a level-up never reprices a shown slot. The client draws
# #store.merchandise cells (AllShopUI.lua:940) and shows floor(price *
# discount / 100) (AllShopUI.lua:831-833); run 32a row (d) saw 10 cells, 9.0折.
M100020 = 100020  # merchandise_info store 1: item 100000 x1 for 20000 gold


def _nobility(conn, pid, level, vip=0) -> None:
    conn.execute("UPDATE players SET nobility_level = ?, vip = ? WHERE id = ?",
                 (level, vip, pid))
    conn.commit()


def _stored_slots(conn, pid, store=1) -> list[dict]:
    return json.loads(conn.execute(
        "SELECT slots FROM stores WHERE player_id = ? AND store = ?", (pid, store)
    ).fetchone()[0])


def _slot0_is(conn, pid, merchandise, store=1) -> None:
    """Swap slot 0's merchandise, keeping every other key the slot was given."""
    slots = _stored_slots(conn, pid, store)
    slots[0]["merchandise"] = merchandise
    conn.execute("UPDATE stores SET slots = ? WHERE player_id = ? AND store = ?",
                 (json.dumps(slots), pid, store))
    conn.commit()


def test_store1_nobility3_vip0_ten_slots_after_refresh(reg, world) -> None:
    conn, pid, handlers, session = world
    assert len(_query(reg, handlers, session).store.merchandise) == 8
    _nobility(conn, pid, 3)
    # 刷新后激活: the shown store keeps its 8 slots until the next generation.
    assert len(_query(reg, handlers, session).store.merchandise) == 8
    res = _query(reg, handlers, session, op=2)
    assert res.status == 0
    slots = list(res.store.merchandise)
    assert [s.index for s in slots] == list(range(10))
    assert len({s.merchandise for s in slots}) == 10
    assert {s.discount for s in slots} == {100}
    assert all("discount" not in s for s in _stored_slots(conn, pid))
    res.SerializeToString()


def test_store1_nobility4_discount_90_charged_and_sent(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _nobility(conn, pid, 4)
    res = _query(reg, handlers, session, op=2)
    assert len(res.store.merchandise) == 10          # level 3's slots stay reached
    assert {s.discount for s in res.store.merchandise} == {90}
    assert {s["discount"] for s in _stored_slots(conn, pid)} == {90}
    _slot0_is(conn, pid, M100020)
    gold, diamond = _wallet(conn, pid)
    assert _buy(reg, handlers, session, index=0).status == 0
    assert _wallet(conn, pid) == (gold - 20000 * 90 // 100, diamond)
    shown = _query(reg, handlers, session).store.merchandise[0]
    assert (shown.merchandise, shown.buy, shown.discount) == (M100020, 1, 90)


def test_level_up_does_not_reprice_shown_slots(reg, world) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _nobility(conn, pid, 3)
    _query(reg, handlers, session, op=2)
    _slot0_is(conn, pid, M100020)
    _nobility(conn, pid, 4)
    assert {s.discount for s in _query(reg, handlers, session).store.merchandise} == {100}
    gold, _ = _wallet(conn, pid)
    assert _buy(reg, handlers, session, index=0).status == 0
    assert _wallet(conn, pid)[0] == gold - 20000
    res = _query(reg, handlers, session, op=2)
    assert {s.discount for s in res.store.merchandise} == {90}


@pytest.mark.parametrize("store", [3, CRUSADE_STORE])
def test_other_stores_unchanged(reg, cfg, world, store) -> None:
    """Store 1 only (O-W17-5): at nobility 4 another store keeps its
    merchandise_amount and sends 100."""
    conn, pid, handlers, session = world
    _nobility(conn, pid, 4)
    for op in (1, 2):
        res = _query(reg, handlers, session, store=store, op=op)
        assert res.status == 0
        assert len(res.store.merchandise) == int(cfg.store(store)["merchandise_amount"])
        assert {s.discount for s in res.store.merchandise} == {100}
        assert all("discount" not in s for s in _stored_slots(conn, pid, store))


def test_failed_discounted_buy_rolls_back(reg, world, monkeypatch) -> None:
    from server.modules import item

    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    _nobility(conn, pid, 4)
    _query(reg, handlers, session, op=2)
    _slot0_is(conn, pid, M100020)
    before_slots = _stored_slots(conn, pid)
    wallet = _wallet(conn, pid)
    session.outbox.clear()

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _buy(reg, handlers, session, index=0)
    assert _wallet(conn, pid) == wallet
    assert _stored_slots(conn, pid) == before_slots
    assert items_of(conn, pid) == []
    assert session.outbox == []


def test_failed_refresh_keeps_old_slots(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _query(reg, handlers, session)
    for _ in range(4):                      # the free refreshes; the next one costs 100
        _query(reg, handlers, session, op=2)
    _nobility(conn, pid, 4)
    before_slots = _stored_slots(conn, pid)
    used = int(conn.execute("SELECT refresh_used FROM stores WHERE player_id = ?"
                            " AND store = 1", (pid,)).fetchone()[0])
    wallet = _wallet(conn, pid)
    session.outbox.clear()

    def boom(*args, **kwargs):
        raise RuntimeError("generate failed")

    monkeypatch.setattr(shop, "generate_slots", boom)
    with pytest.raises(RuntimeError):
        _query(reg, handlers, session, op=2)
    assert _wallet(conn, pid) == wallet
    assert _stored_slots(conn, pid) == before_slots
    assert int(conn.execute("SELECT refresh_used FROM stores WHERE player_id = ?"
                            " AND store = 1", (pid,)).fetchone()[0]) == used
    assert session.outbox == []
