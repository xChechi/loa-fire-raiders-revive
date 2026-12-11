"""5_2137 SellItem, 5_2131 UseItem, 5_2933 ItemBuy.

Stock rows used below (item_info stores TEXT): 10000 粗布头巾 price 150;
1800 美味吐司 class 99 price 0; 1140 联盟经验合剂 class 45 arg0 100.
item_buy_info: category 20 refer 1210800 rate 500.
"""

from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_item, items_of
from server.modules import bag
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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=18888)
    handlers = bag.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _items(conn, pid) -> dict[int, int]:
    return {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)}


def _call(reg, handlers, session, cmd, **kw):
    name = reg.name_for(5, cmd)
    return handlers[(5, cmd)](session, reg.message_class(name)(**kw))


def _notes(session, ident):
    return [m for (_s, c, m) in session.outbox if c == 2008 and m.ident == ident]


def test_sell_10000_pays_price_150_each(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, 10000, 3)
    res = _call(reg, handlers, session, 2137, item=10000, amount=2)
    assert (res.status, res.item, res.amount) == (0, 10000, 2)
    assert int(_player(conn, pid)["gold"]) == 1000 + 300
    assert _items(conn, pid) == {10000: 1}
    assert [list(m.data) for m in _notes(session, 4)] == [[10000.0, 1.0]]
    assert [list(m.data) for m in _notes(session, 1)] == [[1300.0]]
    res.SerializeToString()


def test_sell_refused_327942_when_short(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, 10000, 1)
    assert _call(reg, handlers, session, 2137, item=10000, amount=2).status == 327942
    assert _items(conn, pid) == {10000: 1}
    assert int(_player(conn, pid)["gold"]) == 1000
    assert session.outbox == []


def test_sell_unpriced_refused_327948(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, 1800, 2)
    assert _call(reg, handlers, session, 2137, item=1800, amount=1).status == 327948
    assert _items(conn, pid) == {1800: 2}
    assert int(_player(conn, pid)["gold"]) == 1000
    assert session.outbox == []


def test_use_class45_adds_player_xp(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    from server import db

    grant_item(conn, pid, 1140, 3)
    res = _call(reg, handlers, session, 2131, item=1140, amount=2)
    assert res.status == 0 and res.amount == 2
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(11, 0, 200)]
    # The same 200 xp through db.add_player_xp on a twin player.
    twin = create_player(conn, "twin", "twin", guide_id=0)
    db.add_player_xp(conn, cfg, twin, 200)
    me, other = _player(conn, pid), _player(conn, twin)
    assert (int(me["level"]), int(me["xp"])) == (int(other["level"]), int(other["xp"]))
    assert int(me["level"]) > 1
    assert _items(conn, pid) == {1140: 1}
    assert [list(m.data) for m in _notes(session, 4)] == [[1140.0, 1.0]]
    assert len(_notes(session, 1)) == 1
    assert len([m for (_s, c, m) in session.outbox if c == 2036]) == 1
    res.SerializeToString()


def test_use_unknown_class_refused_327948(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, 1800, 2)
    res = _call(reg, handlers, session, 2131, item=1800, amount=1)
    assert res.status == 327948
    assert _items(conn, pid) == {1800: 2}
    assert session.outbox == []
    res.SerializeToString()


def test_use_refused_327942_when_short(reg, world) -> None:
    conn, pid, handlers, session = world
    res = _call(reg, handlers, session, 2131, item=1140, amount=1)
    assert res.status == 327942
    assert int(_player(conn, pid)["xp"]) == 0
    assert session.outbox == []


# Class 97 recharge voucher (Wave 18 B2, O-W18-1): 30000154 arg0 30 -> mall
# 100997 (type 9, price 30).xp 9000 VIP exp each. The client sends amount 1
# (BagLeftPanel.lua:595-596 skips BagUsePanel; BagUI.lua:379-381).
VOUCHER = 30000154


def _vip(conn, pid) -> tuple[int, int]:
    row = _player(conn, pid)
    return int(row["vip"]), int(row["vip_xp"])


def test_use_voucher_30_adds_9000_vip_xp_and_no_diamonds(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, VOUCHER, 2)
    res = _call(reg, handlers, session, 2131, item=VOUCHER, amount=1)
    assert (res.status, res.amount, len(res.prizes)) == (0, 1, 0)
    assert _vip(conn, pid) == (0, 9000)
    assert int(_player(conn, pid)["diamond"]) == 18888
    assert _items(conn, pid) == {VOUCHER: 1}
    assert [list(m.data) for m in _notes(session, 4)] == [[float(VOUCHER), 1.0]]
    res.SerializeToString()


def test_use_three_vouchers_adds_27000(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, VOUCHER, 3)
    res = _call(reg, handlers, session, 2131, item=VOUCHER, amount=3)
    assert (res.status, res.amount) == (0, 3)
    assert _vip(conn, pid) == (1, 27000)
    assert _items(conn, pid) == {}
    assert [list(m.data) for m in _notes(session, 4)] == [[float(VOUCHER), 0.0]]


def test_voucher_crossing_18000_pushes_vip_1(reg, world) -> None:
    conn, pid, handlers, session = world
    conn.execute("UPDATE players SET vip_xp = 9000 WHERE id = ?", (pid,))
    conn.commit()
    grant_item(conn, pid, VOUCHER, 1)
    assert _call(reg, handlers, session, 2131, item=VOUCHER, amount=1).status == 0
    assert _vip(conn, pid) == (1, 18000)
    assert [list(m.data) for m in _notes(session, 1)] == [[1.0, 18000.0]]
    assert len([m for (_s, c, m) in session.outbox if c == 2046]) == 1


def test_voucher_refused_327942_when_short(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, VOUCHER, 1)
    for amount in (2, 0):
        res = _call(reg, handlers, session, 2131, item=VOUCHER, amount=amount)
        assert res.status == 327942
    assert _vip(conn, pid) == (0, 0)
    assert _items(conn, pid) == {VOUCHER: 1}
    assert session.outbox == []


def test_failed_voucher_use_rolls_back(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, VOUCHER, 2)
    session.outbox.append((5, 9999, "queued before"))

    def boom(*_a, **_k):
        raise RuntimeError("forced failure after take_item")

    monkeypatch.setattr(bag.vip, "settle", boom)
    with pytest.raises(RuntimeError):
        _call(reg, handlers, session, 2131, item=VOUCHER, amount=1)
    assert _items(conn, pid) == {VOUCHER: 2}
    assert _vip(conn, pid) == (0, 0)
    assert session.outbox == [(5, 9999, "queued before")]


def test_vip_card_class98_still_refused_327948(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, 101, 1)
    res = _call(reg, handlers, session, 2131, item=101, amount=1)
    assert res.status == 327948
    assert _items(conn, pid) == {101: 1}
    assert _vip(conn, pid) == (0, 0)
    assert session.outbox == []


def test_item_buy_charges_rate(reg, world) -> None:
    conn, pid, handlers, session = world
    req = reg.message_class("ItemBuyReq")()
    req.prize.category, req.prize.refer, req.prize.amount = 20, 1210800, 2
    res = handlers[(5, 2933)](session, req)
    assert res.ListFields() == []
    assert int(_player(conn, pid)["diamond"]) == 18888 - 1000
    assert _items(conn, pid) == {1210800: 2}
    assert [list(m.data) for m in _notes(session, 4)] == [[1210800.0, 2.0]]
    assert [list(m.data) for m in _notes(session, 1)] == [[18888.0 - 1000]]
    res.SerializeToString()


def test_item_buy_short_or_unconfigured_changes_nothing(reg, world) -> None:
    conn, pid, handlers, session = world
    conn.execute("UPDATE players SET diamond = 999 WHERE id = ?", (pid,))
    conn.commit()
    for category, refer in ((20, 1210800), (20, 10000), (9, 1210800)):
        req = reg.message_class("ItemBuyReq")()
        req.prize.category, req.prize.refer, req.prize.amount = category, refer, 2
        handlers[(5, 2933)](session, req).SerializeToString()
    assert int(_player(conn, pid)["diamond"]) == 999
    assert _items(conn, pid) == {}
    assert session.outbox == []


# Wave 20 B2: Card Master tickets, category 77 refer 0 (ClientPlayer.COST_CARD_TYPE),
# item_buy_info (77, 0) rate 100; the buy panel sends 5_2933 {prize {77, 0, n}}.

def _buy_tickets(handlers, session, reg, amount):
    req = reg.message_class("ItemBuyReq")()
    req.prize.category, req.prize.refer, req.prize.amount = 77, 0, amount
    res = handlers[(5, 2933)](session, req)
    res.SerializeToString()
    return res


def test_item_buy_card_tickets_category_77_at_rate_100(reg, world) -> None:
    conn, pid, handlers, session = world
    res = _buy_tickets(handlers, session, reg, 3)
    assert res.ListFields() == []
    row = _player(conn, pid)
    assert (int(row["diamond"]), int(row["card_master_gacha"])) == (18888 - 300, 3)
    assert int(row["vip_xp"]) == 300   # a diamond spend (O-W20-14)
    assert _items(conn, pid) == {}
    notes = _notes(session, 1)
    # diamond (field 9) before card_master_gacha (field 38), PLAYER_FIELDS order.
    assert list(notes[0].data) == [18888.0 - 300, 3.0]
    assert any(list(m.data) == [0.0, 300.0] for m in notes[1:])   # vip.announce {vip, vip_xp}


def test_item_buy_category_77_short_changes_nothing(reg, world) -> None:
    conn, pid, handlers, session = world
    conn.execute("UPDATE players SET diamond = 299 WHERE id = ?", (pid,))
    conn.commit()
    xp = int(_player(conn, pid)["vip_xp"])   # the trigger counted the drop above
    for amount in (3, 0):
        _buy_tickets(handlers, session, reg, amount)
    row = _player(conn, pid)
    assert (int(row["diamond"]), int(row["card_master_gacha"]), int(row["vip_xp"])) == (299, 0, xp)
    assert session.outbox == []


def test_bag_no_longer_answers_2139(reg, world) -> None:
    """5_2139 moved to server/modules/train.py (Wave 2 A4)."""
    _conn, _pid, handlers, _session = world
    assert (5, 2139) not in handlers


# 5_2149 SellAllGoldStock. Junk per AllShopUI.lua:1099-1112: 1050 布料 and
# 1000 毛皮 are class 90 (price 500, 2000); 1202000 圣诞糖棍 is class 99 with
# auto_sell 2 and expire_time 1420041599, long past. 10000 粗布头巾 is not junk.


def test_sell_all_sells_junk_and_keeps_the_rest(reg, world) -> None:
    conn, pid, handlers, session = world
    for entry, amount in ((1050, 3), (10000, 2), (1000, 1), (1202000, 4)):
        grant_item(conn, pid, entry, amount)
    res = _call(reg, handlers, session, 2149)
    assert res.status == 0
    assert int(_player(conn, pid)["gold"]) == 1000 + 3 * 500 + 2000 + 4 * 300
    assert _items(conn, pid) == {10000: 2}
    assert [list(m.data) for m in _notes(session, 4)] == [
        [1050.0, 0.0, 1000.0, 0.0, 1202000.0, 0.0]
    ]
    assert [list(m.data) for m in _notes(session, 1)] == [[1000.0 + 4700]]
    res.SerializeToString()


def test_sell_all_with_no_junk_answers_ok_and_changes_nothing(reg, world) -> None:
    conn, pid, handlers, session = world
    grant_item(conn, pid, 10000, 2)
    res = _call(reg, handlers, session, 2149)
    assert res.status == 0
    assert _items(conn, pid) == {10000: 2}
    assert int(_player(conn, pid)["gold"]) == 1000
    assert session.outbox == []
    res.SerializeToString()


# O-W21-2: item 98 (the divination ticket, item_buy_info (20, 98) rate 5888) is
# sold from divination.use_vip (21), ItemBuyPanel.lua:72-79. ItemBuyRes has no
# fields, so the refusal goes in the header through session.reply_status.

def _buy_ticket_98(handlers, session, reg, amount):
    req = reg.message_class("ItemBuyReq")()
    req.prize.category, req.prize.refer, req.prize.amount = 20, 98, amount
    res = handlers[(5, 2933)](session, req)
    res.SerializeToString()
    return res


def test_item_98_buy_below_vip_21_refused_327951_in_the_header(reg, world) -> None:
    from server.modules import vip
    conn, pid, handlers, session = world
    conn.execute("UPDATE players SET vip = 20, vip_xp = ? WHERE id = ?",
                 (vip.VIP_EXP[20] - 1, pid))
    conn.commit()
    before = dict(_player(conn, pid))
    res = _buy_ticket_98(handlers, session, reg, 1)
    assert res.ListFields() == []
    assert session.reply_status == 327951
    assert dict(_player(conn, pid)) == before
    assert _items(conn, pid) == {}
    assert session.outbox == []


def test_item_98_buy_at_vip_21_charges_its_rate(reg, world) -> None:
    conn, pid, handlers, session = world
    conn.execute("UPDATE players SET vip = 21 WHERE id = ?", (pid,))
    conn.commit()
    res = _buy_ticket_98(handlers, session, reg, 2)
    assert res.ListFields() == []
    assert session.reply_status == 0
    assert int(_player(conn, pid)["diamond"]) == 18888 - 2 * 5888
    assert _items(conn, pid) == {98: 2}
