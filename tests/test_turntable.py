"""Wave 20 B1: the lucky wheel (90090) and the permanent wheel (90360):
5_2819 / 5_2947 QueryTurntableReq, 5_2821 / 5_2949 TurntableGetBoxAwardReq
(O-W20-3/4/5).

Stock values used below: TURNTABLE[_2]_TICKET 1210800 / 1210810, _TICKET_COST 1,
_TICKET_TENTH_COST 10, _ONCE_GET_SCORE 50, _SHOW_TIME 4; item_buy_info rates
500 / 3000; mails 101700 / 101710 (rank) and 101800 / 101810 (boxes).
"""

import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, grant_item
from server.modules import bots, item, turntable
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
NOW = int(datetime(2026, 12, 9, 12, 0).timestamp())          # a Wednesday
WEEK_START = int(datetime(2026, 12, 7, 5, 0).timestamp())     # Monday 05:00
DEADLINE = int(datetime(2026, 12, 14, 5, 0).timestamp())      # next Monday 05:00
SPIN_END = int(datetime(2026, 12, 14, 1, 0).timestamp())      # deadline - 4 h
TICKET = {1: 1210800, 2: 1210810}
CMD = {1: (2819, 2821), 2: (2947, 2949)}

# Store values per unit (plan B2 Wave 18 B6 sources, O-W20-4).
VALUE = {1120: 12.5, 1130: 87.5, 1210: 175, 1220: 910, 1600: 14, 2500: 550}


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


class Forced:
    """An rng whose randrange lands on the given 1-based wheel positions, in order."""

    def __init__(self, wheel: int, positions):
        weights = [w for _p, w in turntable.POOLS[wheel]]
        self.offsets = [sum(weights[:p - 1]) for p in positions]

    def randrange(self, total):
        return self.offsets.pop(0)


class World:
    def __init__(self, reg, cfg, settings):
        self.reg, self.cfg = reg, cfg
        self.now = NOW
        self.rng = random.Random(7)
        self.conn = connect(settings.db_path)
        self.pid = create_player(self.conn, "stefan", "stefan", guide_id=0)
        grant_hero(self.conn, self.pid, 100000, quality=10, star=1, level=40)
        self.handlers = turntable.handlers(
            reg, settings, self.conn, cfg, rng=self, clock=lambda: self.now,
        )
        self.session = Session(writer=None, peer="t", bound_port=0)
        self.session.player_id = self.pid

    # the handlers' rng: delegates, so a test can swap in a Forced one
    def randrange(self, total):
        return self.rng.randrange(total)

    def call(self, cmd, **kw):
        name = self.reg.name_for(5, cmd)
        self.session.reply_status = 0
        return self.handlers[(5, cmd)](self.session, self.reg.message_class(name)(**kw))

    def query(self, wheel=1, q=1):
        return self.call(CMD[wheel][0], query=q)

    def box(self, wheel, idx):
        return self.call(CMD[wheel][1], idx=idx)

    def tickets(self, wheel=1, n=0):
        if n:
            grant_item(self.conn, self.pid, TICKET[wheel], n)
        return self.items().get(TICKET[wheel], 0)

    def items(self) -> dict[int, int]:
        return {int(r["entry"]): int(r["amount"]) for r in self.conn.execute(
            "SELECT entry, amount FROM items WHERE player_id = ?", (self.pid,))}

    def row(self, wheel):
        r = self.conn.execute(
            "SELECT * FROM turntables WHERE player_id = ? AND wheel = ?",
            (self.pid, wheel)).fetchone()
        return None if r is None else dict(r)

    def set_row(self, wheel, cycle, score, boxes=0):
        self.conn.execute(
            "INSERT INTO turntables (player_id, wheel, cycle, score, boxes) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(player_id, wheel) DO UPDATE SET cycle = excluded.cycle,"
            " score = excluded.score, boxes = excluded.boxes",
            (self.pid, wheel, cycle, score, boxes))
        self.conn.commit()

    def mails(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM mails WHERE player_id = ? ORDER BY id", (self.pid,))]


@pytest.fixture
def w(reg, cfg, settings) -> World:
    return World(reg, cfg, settings)


def _prize(p):
    return (p.category, p.refer, p.amount)


# --- open, deadline, refresh --------------------------------------------------

def test_open_query_1_answers_ten_positions_five_boxes_and_the_deadline(w) -> None:
    for wheel in (1, 2):
        res = w.query(wheel, 1)
        assert w.session.reply_status == 0
        assert res.query == 1
        assert res.deadline == DEADLINE
        assert res.score == 0
        assert list(res.position) == []
        assert [a.position for a in res.table_awards] == list(range(1, 11))
        assert [_prize(a.prize) for a in res.table_awards] == [p for p, _w in turntable.POOLS[wheel]]
        assert [b.idx for b in res.boxes] == [1, 2, 3, 4, 5]
        assert [b.need_score for b in res.boxes] == [n for n, _p in turntable.BOXES[wheel]]
        assert [b.box_state for b in res.boxes] == [0] * 5
        assert [[_prize(p) for p in b.prize] for b in res.boxes] == [
            [p] for _n, p in turntable.BOXES[wheel]]
        assert len(res.info) == 10
        assert [_prize(p) for p in res.show_prize] == [turntable.RANK_AWARDS[wheel][1]]
        # Run 36a P3 (d): one row per RankAward, so 1, 2, 3 and 10 draw "1", "2", "3", "4-10".
        assert [(a.rank, a.score) for a in res.rank_awards] == [
            (r, turntable.RANK_MIN_SCORE[wheel]) for r in (1, 2, 3, 10)]
    assert w.row(1)["cycle"] == "2026-12-07"
    assert w.row(2)["cycle"] == "2026-12-07"


def test_deadline_is_next_monday_0500() -> None:
    start, spin_end, deadline, key = turntable.cycle(NOW, 4)
    assert (start, spin_end, deadline, key) == (WEEK_START, SPIN_END, DEADLINE, "2026-12-07")
    # Monday 04:59 still belongs to the old week; 05:00 starts the next.
    assert turntable.cycle(DEADLINE - 60, 4)[3] == "2026-12-07"
    assert turntable.cycle(DEADLINE, 4)[3] == "2026-12-14"


def test_refresh_query_4_answers_query_4_without_a_spin(w) -> None:
    w.tickets(1, 5)
    res = w.query(1, 4)
    assert w.session.reply_status == 0
    assert res.query == 4
    assert list(res.position) == []
    assert len(res.table_awards) == 10
    assert w.tickets(1) == 5
    assert w.row(1)["score"] == 0


def test_unknown_query_refused_327687(w) -> None:
    w.tickets(1, 5)
    w.query(1, 9)
    assert w.session.reply_status == 327687
    w.query(1, 0)
    assert w.session.reply_status == 327687
    assert w.tickets(1) == 5


# --- spins --------------------------------------------------------------------

def test_one_spin_takes_one_ticket_adds_50_score_and_pays_its_position(w) -> None:
    w.tickets(1, 3)
    w.rng = Forced(1, [3])
    res = w.query(1, 2)
    assert w.session.reply_status == 0
    assert res.query == 2
    assert list(res.position) == [3]
    assert res.score == 50
    assert w.tickets(1) == 2
    assert w.row(1)["score"] == 50
    assert w.items()[1210] == 2                  # position 3: (20, 1210, 2)
    pushed = [m for (_s, c, m) in w.session.outbox if c == 2008]
    data = [list(m.data) for m in pushed if m.ident == 4]
    assert data and [1210800.0, 2.0] == data[0][:2]
    assert [1210.0, 2.0] == data[0][2:4]


def test_ten_spins_take_ten_tickets_and_pay_ten_positions(w) -> None:
    w.tickets(1, 12)
    w.rng = Forced(1, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    res = w.query(1, 3)
    assert w.session.reply_status == 0
    assert list(res.position) == list(range(1, 11))
    assert res.score == 500
    assert w.tickets(1) == 2
    expected: dict[int, int] = {}
    for (_c, refer, amount), _wt in turntable.POOLS[1]:
        expected[refer] = expected.get(refer, 0) + amount
    got = w.items()
    for refer, amount in expected.items():
        assert got[refer] == amount, refer
    # Box 1 (500) is reached by the ten spins.
    assert [b.box_state for b in res.boxes] == [2, 0, 0, 0, 0]


def test_spin_short_of_tickets_refused_327942_takes_nothing(w) -> None:
    w.tickets(1, 9)
    w.query(1, 1)
    w.session.outbox.clear()
    w.query(1, 3)
    assert w.session.reply_status == 327942
    assert w.tickets(1) == 9
    assert w.row(1)["score"] == 0
    assert w.session.outbox == []
    w.conn.execute("DELETE FROM items WHERE player_id = ?", (w.pid,))
    w.conn.commit()
    w.query(1, 2)
    assert w.session.reply_status == 327942


def test_spin_in_the_last_four_hours_refused_327974(w) -> None:
    w.tickets(1, 5)
    w.query(1, 1)
    w.now = SPIN_END
    w.query(1, 2)
    assert w.session.reply_status == 327974
    w.now = SPIN_END + 3 * 3600
    w.query(1, 3)
    assert w.session.reply_status == 327974
    assert w.tickets(1) == 5
    assert w.row(1)["score"] == 0
    w.now = SPIN_END - 1
    w.query(1, 2)
    assert w.session.reply_status == 0
    assert w.tickets(1) == 4


def test_wheels_1_and_2_keep_separate_scores_and_tickets(w) -> None:
    w.tickets(1, 3)
    w.tickets(2, 3)
    w.query(2, 2)
    assert w.session.reply_status == 0
    assert w.tickets(2) == 2
    assert w.tickets(1) == 3
    assert w.row(2)["score"] == 50
    assert w.row(1)["score"] == 0
    w.query(1, 2)
    w.query(1, 2)
    assert (w.row(1)["score"], w.row(2)["score"]) == (100, 50)
    assert w.query(2, 1).score == 50
    assert w.query(1, 1).score == 100


def test_failed_spin_rolls_back(w, monkeypatch) -> None:
    w.tickets(1, 15)
    w.query(1, 2)
    before = (w.tickets(1), w.row(1)["score"], len(w.session.outbox))

    def boom(*a, **k):
        raise RuntimeError("forced")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        w.query(1, 3)
    assert (w.tickets(1), w.row(1)["score"], len(w.session.outbox)) == before


# --- boxes --------------------------------------------------------------------

def test_box_claim_at_score_pays_and_marks_claimed(w) -> None:
    w.query(1, 1)
    w.set_row(1, "2026-12-07", 1500)
    res = w.box(1, 2)
    assert w.session.reply_status == 0
    assert res.idx == 2
    assert w.items()[1210] == 3                  # box 2: (20, 1210, 3)
    assert w.row(1)["boxes"] == 0b10
    states = [b.box_state for b in w.query(1, 1).boxes]
    assert states == [2, 1, 0, 0, 0]


def test_box_claim_below_score_answers_idx_0(w) -> None:
    w.query(1, 1)
    w.set_row(1, "2026-12-07", 1499)
    res = w.box(1, 2)
    assert res.idx == 0
    assert w.session.reply_status == 0           # settled 4: no header status
    assert w.row(1)["boxes"] == 0
    assert w.items() == {}
    for idx in (0, 6):
        assert w.box(1, idx).idx == 0
        assert w.session.reply_status == 0


def test_box_claimed_twice_answers_idx_0(w) -> None:
    w.query(2, 1)
    w.set_row(2, "2026-12-07", 250)
    assert w.box(2, 1).idx == 1
    assert w.items()[2500] == 1
    assert w.box(2, 1).idx == 0
    assert w.session.reply_status == 0
    assert w.items()[2500] == 1


def test_failed_box_claim_rolls_back(w, monkeypatch) -> None:
    w.query(1, 1)
    w.set_row(1, "2026-12-07", 500)
    mark = len(w.session.outbox)

    def boom(*a, **k):
        raise RuntimeError("forced")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        w.box(1, 1)
    assert w.row(1)["boxes"] == 0
    assert len(w.session.outbox) == mark
    assert w.items() == {}


# --- ranking ------------------------------------------------------------------

def test_ranking_has_nine_bots_and_the_player_sorted_by_score(w) -> None:
    rows = turntable.ranking(w.reg, w.cfg, w.conn, w.pid, 1, 1000, NOW)
    assert len(rows) == 10
    assert [r[3] for r in rows] == list(range(1, 11))
    scores = [r[2] for r in rows]
    assert scores == sorted(scores, reverse=True)
    ids = [r[0] for r in rows]
    assert w.pid in ids
    assert sorted(i for i in ids if i != w.pid) == [bots.BOT_OBJ_BASE + r for r in range(1, 10)]
    names = {r[0]: r[1] for r in rows}
    assert names[w.pid] == "stefan"
    assert names[bots.BOT_OBJ_BASE + 1] == bots.bot(w.reg, w.cfg, w.conn, w.pid, rank=1).nickname
    # A tie ranks the bot first.
    bot_scores = turntable.bot_scores(w.cfg, 1, NOW)
    tied = turntable.ranking(w.reg, w.cfg, w.conn, w.pid, 1, bot_scores[2], NOW)
    at = [r[0] for r in tied].index(w.pid)
    assert tied[at - 1][0] == bots.BOT_OBJ_BASE + 3
    assert tied[at - 1][2] == tied[at][2]
    # The Res carries the same rows.
    res = w.query(1, 1)
    assert [(i.id, i.nickname, i.score, i.rank) for i in res.info] == list(
        turntable.ranking(w.reg, w.cfg, w.conn, w.pid, 1, 0, NOW))


def test_bot_scores_grow_with_the_cycle_and_stop_at_spin_end(cfg) -> None:
    for wheel, top in ((1, 6000), (2, 2000)):
        assert turntable.bot_scores(cfg, wheel, WEEK_START) == [0] * 9
        full = turntable.bot_scores(cfg, wheel, SPIN_END)
        assert full == [int(top * 0.8 ** (r - 1) // 50) * 50 for r in range(1, 10)]
        assert turntable.bot_scores(cfg, wheel, SPIN_END + 3600) == full
        assert turntable.bot_scores(cfg, wheel, DEADLINE - 1) == full
        last = [0] * 9
        for hours in range(0, 7 * 24, 12):
            now = WEEK_START + hours * 3600
            got = turntable.bot_scores(cfg, wheel, now)
            assert all(a >= b for a, b in zip(got, last))
            assert all(s % 50 == 0 for s in got)
            assert got == sorted(got, reverse=True)
            last = got
        assert turntable.bot_scores(cfg, wheel, NOW) != full


# --- the cycle end ------------------------------------------------------------

def test_cycle_end_mails_rank_award_and_unclaimed_boxes_once(w) -> None:
    # Wheel 1 last week: 3000 points (final rank 5), box 1 claimed.
    w.set_row(1, "2026-11-30", 3000, boxes=0b1)
    # Wheel 2 last week: 2100 points beat every bot (2000 top): rank 1, no box claimed.
    w.set_row(2, "2026-11-30", 2100)
    sent = turntable.settle(w.reg, w.cfg, w.conn, w.pid, NOW)
    assert sent == 4
    mails = w.mails()
    by = {m["entry"]: m for m in mails}
    assert sorted(by) == [101700, 101710, 101800, 101810]
    assert by[101700]["body"] == "5"
    assert json.loads(by[101700]["attachments"]) == [list(turntable.RANK_AWARDS[1][10])]
    assert by[101710]["body"] == "1"
    assert json.loads(by[101710]["attachments"]) == [list(turntable.RANK_AWARDS[2][1])]
    assert json.loads(by[101800]["attachments"]) == [
        list(p) for _n, p in turntable.BOXES[1][1:3]]
    assert json.loads(by[101810]["attachments"]) == [
        list(p) for _n, p in turntable.BOXES[2][:3]]
    assert turntable.settle(w.reg, w.cfg, w.conn, w.pid, NOW) == 0
    assert len(w.mails()) == 4
    # Below RANK_MIN_SCORE: no rank mail, and no box mail without a reached box.
    w.set_row(1, "2026-11-30", 450)
    w.set_row(2, "2026-11-30", 200)
    assert turntable.settle(w.reg, w.cfg, w.conn, w.pid, NOW) == 0
    # Each final rank 1..10 names itself in the body.
    full = turntable.bot_scores(w.cfg, 1, SPIN_END)
    for rank in range(1, 11):
        score = full[rank - 1] + 50 if rank <= 9 else 500
        w.conn.execute("DELETE FROM mails")
        w.set_row(1, "2026-11-30", score, boxes=0b11111)
        turntable.settle(w.reg, w.cfg, w.conn, w.pid, NOW)
        rank_mail = [m for m in w.mails() if m["entry"] == 101700]
        assert [m["body"] for m in rank_mail] == [str(rank)]


def test_new_cycle_resets_score_and_boxes(w) -> None:
    w.tickets(1, 3)
    w.set_row(1, "2026-11-30", 600, boxes=0b1)
    res = w.query(1, 1)
    assert res.score == 0
    assert [b.box_state for b in res.boxes] == [0] * 5
    assert w.row(1) == {"player_id": w.pid, "wheel": 1, "cycle": "2026-12-07",
                        "score": 0, "boxes": 0}
    assert any(c == 2008 and m.ident == 7 for (_s, c, m) in w.session.outbox)
    # The spin after the turn counts in the new cycle.
    w.now = DEADLINE + 3600
    w.query(1, 2)
    assert w.row(1)["cycle"] == "2026-12-14"
    assert w.row(1)["score"] == 50


# --- the city slots -----------------------------------------------------------

def test_slots_show_both_wheels_and_light_a_claimable_box(w) -> None:
    assert turntable.slots(w.cfg, w.conn, w.pid, NOW) == {33: 1, 34: 0, 47: 1, 48: 0}
    w.set_row(1, "2026-12-07", 500)
    assert turntable.slots(w.cfg, w.conn, w.pid, NOW) == {33: 1, 34: 1, 47: 1, 48: 0}
    w.box(1, 1)
    assert turntable.slots(w.cfg, w.conn, w.pid, NOW) == {33: 1, 34: 0, 47: 1, 48: 0}
    w.set_row(2, "2026-12-07", 250)
    assert turntable.slots(w.cfg, w.conn, w.pid, NOW)[48] == 1
    # Last week's score does not light this week's box.
    w.set_row(2, "2026-11-30", 4000)
    assert turntable.slots(w.cfg, w.conn, w.pid, NOW)[48] == 0


# --- the tables ---------------------------------------------------------------

def test_pool_expected_value_is_80_to_90_percent_of_the_ticket(cfg) -> None:
    expected = {1: 419.5, 2: 2505.4}
    for wheel in (1, 2):
        pool = turntable.POOLS[wheel]
        assert len(pool) == 10
        total = sum(wt for _p, wt in pool)
        assert total == 200
        ev = sum(VALUE[refer] * amount * wt for (_c, refer, amount), wt in pool) / total
        assert ev == pytest.approx(expected[wheel])
        rate = int(cfg.item_buy(TICKET[wheel])["rate"])
        assert rate == (500, 3000)[wheel - 1]
        assert 0.80 <= ev / rate <= 0.90


def test_every_prize_is_grantable(cfg, tmp_path) -> None:
    conn = connect(tmp_path / "grant.db")
    pid = create_player(conn, "qa", "qa", guide_id=0)
    prizes = []
    for wheel in (1, 2):
        prizes += [p for p, _wt in turntable.POOLS[wheel]]
        prizes += [p for _n, p in turntable.BOXES[wheel]]
        prizes += list(turntable.RANK_AWARDS[wheel].values())
    assert len(prizes) == 2 * (10 + 5 + 4)
    for prize in prizes:
        out = item.grant_prizes(conn, cfg, pid, [prize], commit=False)
        assert (prize[1], prize[2]) in out["items"], prize
        conn.rollback()


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.turntable"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
