"""Wave 20 B2: Card Master (5_2749 main, 5_2751 exchange, 5_2753 draw, 5_2755
point box; O-W20-6).

Stock values used below (read 10-12-2026): CARD_COST_NOR "1,100", CARD_COST_ADV
"0,1000", CARD_POINT_NOR 10, CARD_POINT_ADV 100, CARD_DROP_NOR 1125000 (cards
2100100-2100170, spades 2-9), CARD_DROP_ADV 1126000 (cards 2100170-2100240,
spade 9 to the big joker), item_buy_info (77, 0) rate 100.
"""

import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_item, items_of
from server.modules import cardmaster, item, notify
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
NOW = int(datetime(2026, 12, 9, 12, 0).timestamp())   # a Wednesday
WEEK = "2026-12-07"
LAST_WEEK = "2026-11-30"
NOR_CARDS = set(range(2100100, 2100171, 10))
ADV_CARDS = set(range(2100170, 2100241, 10))


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg():
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


class World:
    def __init__(self, reg, cfg, settings):
        self.reg, self.cfg = reg, cfg
        self.now = NOW
        self.conn = connect(settings.db_path)
        self.pid = create_player(self.conn, "stefan", "stefan", guide_id=0, diamond=10_000)
        self.handlers = cardmaster.handlers(
            reg, settings, self.conn, cfg, clock=lambda: self.now, rng=random.Random(7),
        )
        self.session = Session(writer=None, peer="t", bound_port=0)
        self.session.player_id = self.pid

    def call(self, cmd, **kw):
        self.session.reply_status = 0
        name = self.reg.name_for(5, cmd)
        res = self.handlers[(5, cmd)](self.session, self.reg.message_class(name)(**kw))
        res.SerializeToString()
        return res

    def set(self, **fields):
        cols = ", ".join(f"{k} = ?" for k in fields)
        self.conn.execute(f"UPDATE players SET {cols} WHERE id = ?", (*fields.values(), self.pid))
        self.conn.commit()

    def player(self):
        return self.conn.execute("SELECT * FROM players WHERE id = ?", (self.pid,)).fetchone()

    def items(self) -> dict[int, int]:
        return {int(r["entry"]): int(r["amount"]) for r in items_of(self.conn, self.pid)}

    def claims(self) -> dict[int, int]:
        rows = self.conn.execute(
            "SELECT event_id, used FROM card_master_claims WHERE player_id = ? AND week = ?",
            (self.pid, WEEK)).fetchall()
        return {int(r["event_id"]): int(r["used"]) for r in rows}

    def notes(self, ident):
        return [m for (_s, c, m) in self.session.outbox if c == 2008 and m.ident == ident]


@pytest.fixture
def w(reg, cfg, settings) -> World:
    return World(reg, cfg, settings)


def _player_note(m) -> dict:
    names = [n for i, n in enumerate(notify.PLAYER_FIELDS) if m.flags >> i & 1]
    return dict(zip(names, m.data))


def _events(activity) -> tuple[dict, dict]:
    ex = {e.event_id: e for e in activity.events if e.is_convert}
    box = {e.event_id: e for e in activity.events if not e.is_convert}
    return ex, box


def test_main_answers_the_week_activity_with_exchanges_and_boxes(w) -> None:
    w.set(card_master_week=WEEK, card_master_points=300)
    w.conn.execute("INSERT INTO card_master_claims VALUES (?, ?, 11, 1)", (w.pid, WEEK))
    w.conn.execute("INSERT INTO card_master_claims VALUES (?, ?, 2, 4)", (w.pid, WEEK))
    w.conn.commit()
    res = w.call(2749)
    assert w.session.reply_status == 0
    act = res.activity
    assert act.activity_id == cardmaster.ACTIVITY_ID == 1
    assert act.start_time == int(datetime(2026, 12, 7, 5).timestamp())
    assert act.end_time == int(datetime(2026, 12, 14, 5).timestamp())
    assert act.title and act.short_title and act.desc
    ex, box = _events(act)
    assert sorted(ex) == [1, 2, 3, 4, 5] and sorted(box) == [11, 12, 13, 14, 15]
    assert [(s.category, s.refer, s.amount) for s in ex[2].sources] == [(20, 2100150, 4)]
    assert (ex[2].progress, ex[2].complete_progress, ex[2].event_status) == (4, 5, 0)
    assert [(p.category, p.refer, p.amount) for p in ex[2].prizes[0].prizes] == [(20, 1210, 3)]
    assert (ex[1].progress, ex[1].complete_progress) == (0, 5)
    assert len(ex[5].sources) == 13
    assert [(box[e].progress, box[e].complete_progress, box[e].event_status)
            for e in (11, 12, 13)] == [(300, 100, 2), (300, 300, 1), (300, 600, 0)]
    assert [(p.category, p.refer, p.amount) for p in box[14].prizes[0].prizes] == [(20, 2500, 2)]
    assert w.notes(1) == []


def test_main_rolls_the_week_and_pushes_points_0(w) -> None:
    w.set(card_master_week=LAST_WEEK, card_master_points=500, card_master_gacha=7)
    res = w.call(2749)
    row = w.player()
    assert (row["card_master_week"], int(row["card_master_points"])) == (WEEK, 0)
    assert [_player_note(m) for m in w.notes(1)] == [
        {"card_master_gacha": 7.0, "card_master_points": 0.0}]
    _ex, box = _events(res.activity)
    assert all(e.progress == 0 and e.event_status == 0 for e in box.values())


def test_normal_draw_takes_1_ticket_adds_10_points_pays_a_card_from_1125000(w) -> None:
    w.set(card_master_gacha=3)
    res = w.call(2753, activity_id=1, type=1, count=1)
    assert w.session.reply_status == 0
    prizes = [(p.category, p.refer, p.amount) for p in res.prizes]
    assert len(prizes) == 1 and prizes[0][0] == 20 and prizes[0][1] in NOR_CARDS
    assert prizes[0][2] == 1
    row = w.player()
    assert (int(row["card_master_gacha"]), int(row["card_master_points"])) == (2, 10)
    assert row["card_master_week"] == WEEK
    assert w.items() == {prizes[0][1]: 1}
    assert [list(m.data) for m in w.notes(4)] == [[float(prizes[0][1]), 1.0]]
    assert [_player_note(m) for m in w.notes(1)] == [
        {"card_master_gacha": 2.0, "card_master_points": 10.0}]


def test_advanced_draw_takes_10_tickets_adds_100_points_pays_from_1126000(w) -> None:
    w.set(card_master_gacha=12)
    res = w.call(2753, activity_id=1, type=2, count=1)
    assert w.session.reply_status == 0
    assert len(res.prizes) == 1 and res.prizes[0].refer in ADV_CARDS
    row = w.player()
    assert (int(row["card_master_gacha"]), int(row["card_master_points"])) == (2, 100)


def test_ten_draws_take_ten_times_the_cost(w) -> None:
    w.set(card_master_gacha=105)
    res = w.call(2753, activity_id=1, type=2, count=10)
    assert len(res.prizes) == 10 and all(p.refer in ADV_CARDS for p in res.prizes)
    row = w.player()
    assert (int(row["card_master_gacha"]), int(row["card_master_points"])) == (5, 1000)
    assert sum(w.items().values()) == 10
    w.set(card_master_gacha=10)
    res = w.call(2753, activity_id=1, type=1, count=10)
    assert len(res.prizes) == 10 and all(p.refer in NOR_CARDS for p in res.prizes)
    row = w.player()
    assert (int(row["card_master_gacha"]), int(row["card_master_points"])) == (0, 1100)


def test_draw_short_of_tickets_refused_338118(w) -> None:
    w.set(card_master_gacha=9)
    w.call(2753, activity_id=1, type=2, count=1)
    assert w.session.reply_status == 338118
    w.call(2753, activity_id=1, type=1, count=10)
    assert w.session.reply_status == 338118
    row = w.player()
    assert (int(row["card_master_gacha"]), int(row["card_master_points"])) == (9, 0)
    assert w.items() == {} and w.session.outbox == []


def test_draw_wrong_activity_refused_338120(w) -> None:
    w.set(card_master_gacha=50)
    w.call(2753, activity_id=2, type=1, count=1)
    assert w.session.reply_status == 338120
    for kind, count in ((3, 1), (1, 5)):
        w.call(2753, activity_id=1, type=kind, count=count)
        assert w.session.reply_status == 327687
    assert int(w.player()["card_master_gacha"]) == 50
    assert w.items() == {} and w.session.outbox == []


def test_exchange_takes_the_cards_and_pays(w) -> None:
    grant_item(w.conn, w.pid, 2100150, 9)
    res = w.call(2751, activity_id=1, event_id=2)
    assert w.session.reply_status == 0
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(20, 1210, 3)]
    assert (res.event.event_id, res.event.progress, res.event.complete_progress) == (2, 1, 5)
    assert res.event.is_convert
    assert w.items() == {2100150: 5, 1210: 3}
    assert w.claims() == {2: 1}
    assert [list(m.data) for m in w.notes(4)] == [[2100150.0, 5.0, 1210.0, 3.0]]


def test_exchange_missing_cards_refused_327942(w) -> None:
    grant_item(w.conn, w.pid, 2100150, 3)
    w.call(2751, activity_id=1, event_id=2)
    assert w.session.reply_status == 327942
    w.call(2751, activity_id=1, event_id=99)
    assert w.session.reply_status == 327687
    w.call(2751, activity_id=7, event_id=2)
    assert w.session.reply_status == 338120
    assert w.items() == {2100150: 3} and w.claims() == {}
    assert w.session.outbox == []


def test_exchange_over_the_weekly_cap_refused_338121(w) -> None:
    grant_item(w.conn, w.pid, 2100230, 3)
    grant_item(w.conn, w.pid, 2100240, 3)
    w.call(2751, activity_id=1, event_id=4)
    assert w.session.reply_status == 0
    w.session.outbox.clear()
    w.call(2751, activity_id=1, event_id=4)
    assert w.session.reply_status == 338121
    assert w.items() == {2100230: 2, 2100240: 2, 2500: 10}
    assert w.session.outbox == []
    w.now += 7 * 86400   # next week: the count resets
    w.call(2751, activity_id=1, event_id=4)
    assert w.session.reply_status == 0


def test_box_claim_at_points_pays_once(w) -> None:
    w.set(card_master_week=WEEK, card_master_points=300)
    res = w.call(2755, activity_id=1, event_id=12)
    assert w.session.reply_status == 0
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(20, 1210, 2)]
    assert w.items() == {1210: 2} and w.claims() == {12: 1}
    assert [list(m.data) for m in w.notes(4)] == [[1210.0, 2.0]]
    assert int(w.player()["card_master_points"]) == 300


def test_box_claim_below_points_refused_338119(w) -> None:
    w.set(card_master_week=WEEK, card_master_points=299)
    w.call(2755, activity_id=1, event_id=12)
    assert w.session.reply_status == 338119
    w.call(2755, activity_id=1, event_id=3)
    assert w.session.reply_status == 327687
    # Points of an old week count as 0.
    w.set(card_master_week=LAST_WEEK, card_master_points=5000)
    w.call(2755, activity_id=1, event_id=11)
    assert w.session.reply_status == 338119
    assert w.items() == {} and w.claims() == {} and w.session.outbox == []


def test_box_claimed_twice_refused_332034(w) -> None:
    w.set(card_master_week=WEEK, card_master_points=100)
    w.call(2755, activity_id=1, event_id=11)
    assert w.session.reply_status == 0
    w.session.outbox.clear()
    w.call(2755, activity_id=1, event_id=11)
    assert w.session.reply_status == 332034
    assert w.items() == {1130: 2} and w.session.outbox == []


def test_every_exchange_source_is_a_poker_card_and_every_prize_grantable(w, cfg) -> None:
    cards = set(range(2100100, 2100241, 10))
    for ev in cardmaster.EXCHANGES:
        assert ev["sources"] and ev["cap"] > 0
        for entry, amount in ev["sources"]:
            assert entry in cards and amount > 0 and cfg.item(entry) is not None
    prizes = [ev["prize"] for ev in cardmaster.EXCHANGES] + [b["prize"] for b in cardmaster.BOXES]
    out = item.grant_prizes(w.conn, cfg, w.pid, prizes)
    assert out["mails"] == []
    needs = [b["need"] for b in cardmaster.BOXES]
    assert needs == sorted(needs) and len(set(needs)) == len(needs)
    ids = [ev["event_id"] for ev in cardmaster.EXCHANGES] + [b["event_id"] for b in cardmaster.BOXES]
    assert len(set(ids)) == len(ids)


def test_slots_24_to_27(w, cfg) -> None:
    s = cardmaster.slots
    assert s(cfg, w.conn, w.pid, w.now) == {24: 1, 25: 0, 26: 0, 27: 0}
    w.set(card_master_gacha=1, card_master_week=WEEK, card_master_points=100)
    grant_item(w.conn, w.pid, 2100150, 4)
    assert s(cfg, w.conn, w.pid, w.now) == {24: 1, 25: 1, 26: 1, 27: 1}
    # Exchange 2 at its cap, box 11 claimed: both dots go out.
    w.conn.execute("INSERT INTO card_master_claims VALUES (?, ?, 2, 5)", (w.pid, WEEK))
    w.conn.execute("INSERT INTO card_master_claims VALUES (?, ?, 11, 1)", (w.pid, WEEK))
    w.conn.commit()
    assert s(cfg, w.conn, w.pid, w.now) == {24: 1, 25: 0, 26: 0, 27: 1}
    # An old week's points do not light the box dot.
    w.set(card_master_week=LAST_WEEK, card_master_points=900)
    assert s(cfg, w.conn, w.pid, w.now)[26] == 0


def test_failed_draw_rolls_back(w, monkeypatch) -> None:
    w.set(card_master_gacha=5)
    w.session.outbox.append((5, 9999, "queued before"))

    def boom(*_a, **_k):
        raise RuntimeError("forced failure in the grant")

    monkeypatch.setattr(cardmaster.item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        w.call(2753, activity_id=1, type=1, count=1)
    row = w.player()
    assert (int(row["card_master_gacha"]), int(row["card_master_points"])) == (5, 0)
    assert w.items() == {}
    assert w.session.outbox == [(5, 9999, "queued before")]


def test_failed_exchange_rolls_back(w, monkeypatch) -> None:
    grant_item(w.conn, w.pid, 2100150, 4)
    w.session.outbox.append((5, 9999, "queued before"))

    def boom(*_a, **_k):
        raise RuntimeError("forced failure in the grant")

    monkeypatch.setattr(cardmaster.item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        w.call(2751, activity_id=1, event_id=2)
    assert w.items() == {2100150: 4} and w.claims() == {}
    assert w.session.outbox == [(5, 9999, "queued before")]


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.cardmaster"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
