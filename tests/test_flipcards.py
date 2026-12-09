"""Wave 18 B6: goddess flip cards as a memory match (5_2895, 5_2897, 5_2899; O-W18-9).

Stock values used below: FLIP_CARDS_DIAMOND_COST 600, FLIP_CARDS_REFRESH_DIAMOND_COST
1000, FLIP_CARDS_REFRESH_TOTAL_TIMES 6, FLIP_CARDS_COUPON_COST 1, coupon 1210900.
"""

import json
import random
import subprocess
import sys
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player
from server.modules import flipcards, vip
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
NOW = int(datetime(2026, 12, 9, 12, 0).timestamp())
DAY = 86400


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
        self.reg = reg
        self.now = NOW
        self.conn = connect(settings.db_path)
        self.pid = create_player(self.conn, "stefan", "stefan", guide_id=0, diamond=100_000)
        self.handlers = flipcards.handlers(
            reg, settings, self.conn, cfg, clock=lambda: self.now, rng=random.Random(7),
        )
        self.session = self.new_session()

    def new_session(self) -> Session:
        session = Session(writer=None, peer="t", bound_port=0)
        session.player_id = self.pid
        return session

    def call(self, cmd, session=None, **kw):
        session = session or self.session
        name = self.reg.name_for(5, cmd)
        return self.handlers[(5, cmd)](session, self.reg.message_class(name)(**kw))

    def query(self, session=None):
        return self.call(2895, session)

    def flip(self, idx):
        return self.call(2897, idx=idx)

    def refresh(self):
        return self.call(2899)

    def row(self):
        r = self.conn.execute(
            "SELECT * FROM flip_cards WHERE player_id = ?", (self.pid,)).fetchone()
        return None if r is None else {
            "day": r["day"], "cards": json.loads(r["cards"]), "opened": json.loads(r["opened"]),
            "refresh_times": int(r["refresh_times"]), "double_next": int(r["double_next"]),
            "last_idx": int(r["last_idx"]),
        }

    def player(self):
        return self.conn.execute("SELECT * FROM players WHERE id = ?", (self.pid,)).fetchone()

    def diamond(self) -> int:
        return int(self.player()["diamond"])

    def items(self) -> dict[int, int]:
        return {int(r["entry"]): int(r["amount"]) for r in self.conn.execute(
            "SELECT entry, amount FROM items WHERE player_id = ?", (self.pid,))}

    def pairs(self) -> list[tuple[int, int]]:
        """The 1-based index pairs of the current deal, by prize."""
        by: dict[int, list[int]] = {}
        for i, k in enumerate(self.row()["cards"], start=1):
            by.setdefault(k, []).append(i)
        return [tuple(v) for _k, v in sorted(by.items())]

    def prize_at(self, idx):
        return flipcards.FLIP_PRIZES[self.row()["cards"][idx - 1]]


@pytest.fixture
def w(reg, cfg, settings):
    world = World(reg, cfg, settings)
    yield world
    world.conn.close()


def _paid(prize, mult=1):
    category, refer, amount = prize
    return category, refer, amount * flipcards.FLIP_FACTOR * mult


# --- query --------------------------------------------------------------------

def test_query_deals_six_pairs(w) -> None:
    res = w.query()
    assert w.session.reply_status == 0
    assert list(res.is_get) == [0] * 12
    shown = [(p.category, p.refer, p.amount) for p in res.show_prize]
    assert len(shown) == 12
    want = sorted(_paid(p) for p in flipcards.FLIP_PRIZES for _ in (0, 1))
    assert sorted(shown) == want
    assert len(set(shown)) == 6
    assert res.refresh_times == 0 and res.next_double_reward == 0
    assert res.deadline == vip.next_day_epoch(5, NOW)
    row = w.row()
    assert row["day"] == db.day_key(5, NOW)
    assert sorted(row["cards"]) == sorted(list(range(6)) * 2)
    assert row["opened"] == [0] * 12 and row["last_idx"] == 0
    assert w.session.outbox == []


def test_prize_table_and_factor() -> None:
    assert flipcards.FLIP_FACTOR == 2
    assert flipcards.FLIP_COUPON == 1210900
    assert flipcards.FLIP_PRIZES == (
        (20, 1120, 50), (20, 1130, 6), (20, 1210, 3),
        (20, 1220, 1), (20, 1600, 40), (20, 2500, 1),
    )
    assert len({(r, a) for _c, r, a in flipcards.FLIP_PRIZES}) == 6


# --- flip -------------------------------------------------------------------

def test_first_flip_charges_600_turns_the_card_face_up_and_grants_nothing(w) -> None:
    w.query()
    before = w.diamond()
    res = w.flip(3)
    assert w.session.reply_status == 0
    assert res.is_get == 2 and res.next_double_reward == 0
    assert w.diamond() == before - 600
    assert int(w.player()["vip_xp"]) == 600
    assert w.items() == {}
    row = w.row()
    assert row["opened"][2] == 2 and row["last_idx"] == 3
    assert sum(row["opened"]) == 2


def test_matching_second_flip_pays_the_prize_once_and_arms_double(w) -> None:
    w.query()
    a, b = w.pairs()[0]
    w.flip(a)
    before = w.diamond()
    res = w.flip(b)
    assert w.session.reply_status == 0
    assert res.is_get == 1 and res.next_double_reward == 0
    assert w.diamond() == before - 600
    _c, refer, amount = _paid(w.prize_at(a))
    assert w.items() == {refer: amount}
    row = w.row()
    assert row["opened"][a - 1] == row["opened"][b - 1] == 1
    assert row["last_idx"] == 0 and row["double_next"] == 1
    pushed = [(c, m) for (_s, c, m) in w.session.outbox if c == 2008 and m.ident == 4]
    assert pushed, "the granted item is pushed"


def test_armed_match_pays_twice_and_disarms(w) -> None:
    w.query()
    (a, b), (c, d) = w.pairs()[0], w.pairs()[1]
    w.flip(a)
    w.flip(b)
    first = w.flip(c)
    assert first.next_double_reward == 1  # the client lights the buff here
    res = w.flip(d)
    assert res.is_get == 1 and res.next_double_reward == 1
    _c, refer, amount = _paid(w.prize_at(c), mult=2)
    assert w.items()[refer] == amount
    row = w.row()
    assert row["double_next"] == 0 and row["last_idx"] == 0


def test_mismatch_turns_both_down_grants_nothing_and_keeps_the_arm(w) -> None:
    w.query()
    pairs = w.pairs()
    w.flip(pairs[0][0])
    w.flip(pairs[0][1])  # arms
    held = w.items()
    before = w.diamond()
    w.flip(pairs[1][0])
    res = w.flip(pairs[2][0])
    assert res.is_get == 0 and res.next_double_reward == 1
    assert w.diamond() == before - 1200
    assert w.items() == held
    row = w.row()
    assert row["opened"][pairs[1][0] - 1] == row["opened"][pairs[2][0] - 1] == 0
    assert row["last_idx"] == 0 and row["double_next"] == 1


def test_coupon_taken_before_diamonds(w) -> None:
    w.query()
    db.grant_item(w.conn, w.pid, flipcards.FLIP_COUPON, 1)
    before = w.diamond()
    w.flip(1)
    assert w.session.reply_status == 0
    assert w.diamond() == before
    assert flipcards.FLIP_COUPON not in w.items()
    coupon_pushes = [m for (_s, c, m) in w.session.outbox if c == 2008 and m.ident == 4
                     and list(m.data[:2]) == [float(flipcards.FLIP_COUPON), 0.0]]
    assert coupon_pushes
    w.flip(2)
    assert w.diamond() == before - 600


def test_matched_card_refused_338160(w) -> None:
    w.query()
    a, b = w.pairs()[0]
    w.flip(a)
    w.flip(b)
    before, row, held = w.diamond(), w.row(), w.items()
    mark = len(w.session.outbox)
    w.flip(a)
    assert w.session.reply_status == 338160
    assert (w.diamond(), w.row(), w.items()) == (before, row, held)
    assert len(w.session.outbox) == mark


def test_pending_card_refused_338160(w) -> None:
    w.query()
    w.flip(5)
    before, row = w.diamond(), w.row()
    w.flip(5)
    assert w.session.reply_status == 338160
    assert (w.diamond(), w.row()) == (before, row)


@pytest.mark.parametrize("idx", [0, 13])
def test_index_out_of_range_refused_338160(w, idx) -> None:
    w.query()
    before, row = w.diamond(), w.row()
    w.flip(idx)
    assert w.session.reply_status == 338160
    assert (w.diamond(), w.row()) == (before, row)


def test_query_keeps_a_pending_card(w) -> None:
    w.query()
    w.flip(7)
    w.now += 60
    res = w.query(w.new_session())
    assert list(res.is_get)[6] == 2
    assert sum(res.is_get) == 2
    assert w.row()["last_idx"] == 7


def test_flip_short_refused_327938(w) -> None:
    w.query()
    w.conn.execute("UPDATE players SET diamond = 599 WHERE id = ?", (w.pid,))
    w.conn.commit()
    row = w.row()
    w.flip(1)
    assert w.session.reply_status == 327938
    assert w.diamond() == 599 and w.row() == row


# --- refresh ------------------------------------------------------------------

def test_refresh_charges_1000_new_deal_and_keeps_the_arm(w) -> None:
    w.query()
    a, b = w.pairs()[0]
    w.flip(a)
    w.flip(b)  # arms
    w.flip(w.pairs()[1][0])  # a pending card the refresh drops
    before = w.diamond()
    res = w.refresh()
    assert w.session.reply_status == 0
    assert res.refresh_times == 1 and len(res.show_prize) == 12
    assert w.diamond() == before - 1000
    row = w.row()
    assert row["opened"] == [0] * 12 and row["last_idx"] == 0
    assert row["double_next"] == 1 and row["refresh_times"] == 1
    assert [(p.category, p.refer, p.amount) for p in res.show_prize] == [
        _paid(flipcards.FLIP_PRIZES[k]) for k in row["cards"]]


def test_seventh_refresh_refused_338161(w) -> None:
    w.query()
    for n in range(1, 7):
        assert w.refresh().refresh_times == n
        assert w.session.reply_status == 0
    before, row = w.diamond(), w.row()
    w.refresh()
    assert w.session.reply_status == 338161
    assert (w.diamond(), w.row()) == (before, row)


def test_refresh_short_refused_327938(w) -> None:
    w.query()
    w.conn.execute("UPDATE players SET diamond = 999 WHERE id = ?", (w.pid,))
    w.conn.commit()
    row = w.row()
    w.refresh()
    assert w.session.reply_status == 327938
    assert w.diamond() == 999 and w.row() == row


def test_new_day_free_deal(w) -> None:
    w.query()
    w.refresh()
    w.flip(1)
    before = w.diamond()
    w.now += DAY
    res = w.query()
    assert res.refresh_times == 0 and list(res.is_get) == [0] * 12
    assert res.deadline == vip.next_day_epoch(5, NOW + DAY)
    assert w.diamond() == before
    row = w.row()
    assert row["day"] == db.day_key(5, NOW + DAY)
    assert row["refresh_times"] == 0 and row["last_idx"] == 0


def test_flip_across_0500_pays_from_the_dealt_board(w) -> None:
    """Only the query deals a new day: a flip and a refresh act on the board
    the open window shows, even after 05:00 has passed."""
    w.now = int(datetime(2026, 12, 9, 4, 59).timestamp())
    w.query()
    w.refresh()
    old = w.row()
    a, b = w.pairs()[0]
    w.flip(a)
    w.now = int(datetime(2026, 12, 9, 5, 1).timestamp())
    res = w.flip(b)
    assert w.session.reply_status == 0
    assert res.is_get == 1
    _c, refer, amount = _paid(flipcards.FLIP_PRIZES[old["cards"][a - 1]])
    assert w.items() == {refer: amount}
    row = w.row()
    assert row["day"] == old["day"] == "2026-12-08"
    assert row["cards"] == old["cards"] and row["refresh_times"] == 1
    res = w.query()
    assert res.refresh_times == 0 and list(res.is_get) == [0] * 12
    assert w.row()["day"] == "2026-12-09"


def test_refresh_after_0500_starts_the_new_day(w) -> None:
    """A refresh in a window left open across 05:00 deals the new board and
    stamps today with refresh_times 1, so reopening keeps the paid board."""
    w.now = int(datetime(2026, 12, 9, 4, 59).timestamp())
    w.query()
    for _ in range(6):
        w.refresh()
    assert w.row()["refresh_times"] == 6
    w.flip(1)  # a pending card on the old board
    w.now = int(datetime(2026, 12, 9, 5, 1).timestamp())
    before = w.diamond()
    res = w.refresh()
    assert w.session.reply_status == 0
    assert res.refresh_times == 1
    assert w.diamond() == before - 1000
    paid = w.row()
    assert paid["day"] == "2026-12-09" and paid["refresh_times"] == 1
    assert paid["opened"] == [0] * 12 and paid["last_idx"] == 0
    res = w.query()
    assert res.refresh_times == 1 and list(res.is_get) == [0] * 12
    assert w.row() == paid
    assert [(p.category, p.refer, p.amount) for p in res.show_prize] == [
        _paid(flipcards.FLIP_PRIZES[k]) for k in paid["cards"]]


def test_refusal_persists_nothing(w) -> None:
    w.query()
    w.refresh()
    yesterday = w.row()
    w.now += DAY
    w.flip(13)
    assert w.session.reply_status == 338160
    assert w.row() == yesterday


# --- rollback (rule 9) --------------------------------------------------------

def _boom(*_a, **_k):
    raise RuntimeError("forced")


def test_failed_flip_rolls_back(w, monkeypatch) -> None:
    w.query()
    a, b = w.pairs()[0]
    w.flip(a)
    before = (w.diamond(), int(w.player()["vip_xp"]), w.row(), w.items())
    mark = len(w.session.outbox)
    monkeypatch.setattr(vip, "settle", _boom)
    with pytest.raises(RuntimeError):
        w.flip(b)
    assert (w.diamond(), int(w.player()["vip_xp"]), w.row(), w.items()) == before
    assert len(w.session.outbox) == mark


def test_failed_refresh_rolls_back(w, monkeypatch) -> None:
    w.query()
    before = (w.diamond(), int(w.player()["vip_xp"]), w.row())
    mark = len(w.session.outbox)
    monkeypatch.setattr(vip, "settle", _boom)
    with pytest.raises(RuntimeError):
        w.refresh()
    assert (w.diamond(), int(w.player()["vip_xp"]), w.row()) == before
    assert len(w.session.outbox) == mark


# --- economy ------------------------------------------------------------------

def _unit_price(cfg, refer) -> Fraction:
    """Diamonds per unit at the source the FLIP_PRIZES comments name."""
    rows = {1120: 200010, 1130: 200013, 1210: 200012, 1220: 200014, 1600: 1107350}
    if refer in rows:
        r = cfg.conn("merchandise_info").execute(
            "SELECT item, amount, price, price_type FROM merchandise_info WHERE entry = ?",
            (rows[refer],)).fetchone()
        assert int(r["item"]) == refer and int(r["price_type"]) == 9
        return Fraction(int(r["price"]), int(r["amount"]))
    r = cfg.conn("item_buy_info").execute(
        "SELECT rate FROM item_buy_info WHERE category = 20 AND refer = ?", (refer,)).fetchone()
    return Fraction(int(r["rate"]))


def _base_values(cfg) -> list[Fraction]:
    return [_unit_price(cfg, refer) * amount for _c, refer, amount in flipcards.FLIP_PRIZES]


def test_prize_base_mean_is_615_8_from_stock_prices(cfg) -> None:
    values = _base_values(cfg)
    assert values == [625, 525, 525, 910, 560, 550]
    assert round(float(sum(values) / 6), 1) == 615.8


def _layout(rng: random.Random) -> list[int]:
    cards = [i for i in range(6) for _ in (0, 1)]
    rng.shuffle(cards)
    return cards


def _perfect_memory_deal(rng: random.Random, first, second) -> None:
    """One clear of a deal by a perfect-memory player (the plan's strategy):
    both cards of a known pair; else an unknown card, then its known partner,
    else another unknown card. first(i) / second(i) flip 0-based card i and
    return its prize index; the rng is drawn exactly as in the plan's script."""
    known: dict[int, int] = {}
    matched: set[int] = set()
    while len(matched) < 12:
        byp: dict[int, list[int]] = {}
        for i, p in known.items():
            byp.setdefault(p, []).append(i)
        pair = next((v for v in byp.values() if len(v) == 2), None)
        if pair:
            first(pair[0])
            second(pair[1])
            for i in pair:
                matched.add(i)
                del known[i]
            continue
        unknown = [i for i in range(12) if i not in matched and i not in known]
        a = rng.choice(unknown)
        p = first(a)
        partner = byp.get(p)
        b = partner[0] if partner else rng.choice([i for i in unknown if i != a])
        q = second(b)
        if q == p:
            matched.update((a, b))
            known.pop(b, None)
        else:
            known[a] = p
            known[b] = q


def _model(seed: int, deals: int) -> dict:
    """The O-W18-9 model: a match pays x2 when armed, a x1 match arms, the x2
    payout disarms, a miss keeps the arm, the arm carries across deals.
    units[k] = prize k paid, in multiples of its x FLIP_FACTOR amount."""
    rng = random.Random(seed)
    m = {"flips": 0, "d": 0, "units": [0] * 6}
    for _ in range(deals):
        cards = _layout(rng)
        shown: list[int] = []

        def first(i):
            m["flips"] += 1
            shown[:] = [cards[i]]
            return cards[i]

        def second(i):
            m["flips"] += 1
            if cards[i] == shown[0]:
                m["units"][cards[i]] += 2 if m["d"] else 1
                m["d"] = 0 if m["d"] else 1
            return cards[i]

        _perfect_memory_deal(rng, first, second)
    return m


def test_perfect_memory_return_is_95_to_110_percent(cfg) -> None:
    """The plan's seeded Monte-Carlo (O-W18-9): 20,000 consecutive deals, a
    perfect-memory player, double_next carried from deal to deal, a miss keeps
    the arm. test_handlers_replay_the_model ties this model to the handlers."""
    values = [int(v) * flipcards.FLIP_FACTOR for v in _base_values(cfg)]
    cost = int(cfg.variable("FLIP_CARDS_DIAMOND_COST"))
    m = _model(20261209, 20000)
    paid = sum(v * u for v, u in zip(values, m["units"]))
    flips_a_deal = m["flips"] / 20000
    ret = 100 * paid / (m["flips"] * cost)
    assert round(flips_a_deal, 3) == 18.335
    assert 95 <= ret <= 110
    assert round(ret, 1) == 100.8


def test_handlers_replay_the_model(w) -> None:
    """40 seeded deals played through flipcards.handlers by the same strategy
    on the same layouts (written into the row before each deal), the arm
    carried by the handler itself: flips, diamonds spent and items paid equal
    the model's numbers for those layouts."""
    seed, deals = 20261209, 40
    m = _model(seed, deals)
    w.conn.execute("UPDATE players SET diamond = 1000000 WHERE id = ?", (w.pid,))
    w.conn.commit()
    w.query()
    start_diamond, start_items = w.diamond(), w.items()
    rng = random.Random(seed)
    flips = [0]
    for _ in range(deals):
        cards = _layout(rng)
        w.conn.execute(
            "UPDATE flip_cards SET cards = ?, opened = ?, last_idx = 0 WHERE player_id = ?",
            (json.dumps(cards), json.dumps([0] * 12), w.pid))
        w.conn.commit()
        shown: list[int] = []

        def first(i):
            res = w.flip(i + 1)
            assert w.session.reply_status == 0 and res.is_get == 2
            flips[0] += 1
            w.session.outbox.clear()
            shown[:] = [cards[i]]
            return cards[i]

        def second(i):
            res = w.flip(i + 1)
            assert w.session.reply_status == 0
            assert res.is_get == (1 if cards[i] == shown[0] else 0)
            flips[0] += 1
            w.session.outbox.clear()
            return cards[i]

        _perfect_memory_deal(rng, first, second)
    assert flips[0] == m["flips"]
    assert start_diamond - w.diamond() == m["flips"] * 600
    got = {r: n - start_items.get(r, 0) for r, n in w.items().items()}
    want = {refer: amount * flipcards.FLIP_FACTOR * u
            for (_c, refer, amount), u in zip(flipcards.FLIP_PRIZES, m["units"]) if u}
    assert got == want
    assert sum(m["units"]) > 6 * deals  # some matches paid x2
    assert w.row()["double_next"] == m["d"]


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.flipcards"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
