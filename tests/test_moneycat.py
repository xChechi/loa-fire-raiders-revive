"""Wave 18 B5: the money cat 招财猫, 5_2807 and 5_2809 (O-W18-8, O-W18-13)."""

import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import breakthrough, drops, item, moneycat, notify, vip
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent


def at(month: int, day: int, hour: int, minute: int = 0) -> int:
    return int(datetime(2026, month, day, hour, minute).timestamp())


TUE = at(12, 1, 12)              # Tuesday 01-12-2026 12:00, week of Monday 30-11
WEEK_START = at(11, 30, 5)       # Monday 30-11-2026 05:00
NEXT_WEEK = at(12, 7, 5)         # Monday 07-12-2026 05:00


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


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


class World:
    def __init__(self, conn, pid, h, session, clock):
        self.conn, self.pid, self.h, self.session, self.clock = conn, pid, h, session, clock


@pytest.fixture
def world(settings, cfg, reg):
    made = []

    def make(vip_level=12, diamond=100000, now=TUE, seed=7):
        conn = connect(settings.db_path)
        made.append(conn)
        pid = create_player(conn, "stefan", "stefan", guide_id=0, diamond=diamond)
        conn.execute("UPDATE players SET vip = ? WHERE id = ?", (vip_level, pid))
        conn.commit()
        clock = Clock(now)
        h = moneycat.handlers(reg, settings, conn, cfg, rng=random.Random(seed), clock=clock)
        session = Session(writer=None, peer="t", bound_port=0)
        session.player_id = pid
        return World(conn, pid, h, session, clock)

    yield make
    for c in made:
        c.close()


def _row(w):
    return w.conn.execute("SELECT * FROM players WHERE id = ?", (w.pid,)).fetchone()


def _status(w):
    s = w.session.reply_status
    w.session.reply_status = 0
    return s


def _query(w, reg):
    return w.h[(5, 2807)](w.session, reg.message_class("MoneyCatQueryReq")())


def _spin(w, reg, times):
    return w.h[(5, 2809)](w.session, reg.message_class("MoneyCatReq")(times=times))


def _stock_rows(cfg):
    return [dict(r) for r in cfg.conn("money_cat_info").execute(
        "SELECT * FROM money_cat_info ORDER BY times")]


def test_module_imports_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.moneycat"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_are_the_two_money_cat_keys(reg, world):
    assert set(world().h) == {(5, 2807), (5, 2809)}


def test_week_key_is_breakthroughs(cfg):
    for t in (TUE, WEEK_START - 1, WEEK_START, NEXT_WEEK - 1, NEXT_WEEK):
        assert moneycat.week_key(t) == breakthrough.week_key(t)


def test_query_vip12_four_spins_this_week(reg, world):
    w = world()
    res = _query(w, reg)
    assert _status(w) == 0
    assert (res.time_start, res.time_end, res.times, res.times_limit) == (
        WEEK_START, NEXT_WEEK, 0, 4)
    assert (res.time_start, res.time_end) == (vip.week_start_epoch(TUE), vip.next_week_epoch(TUE))
    assert _row(w)["money_cat_week"] == "2026-11-30"


def test_query_vip11_limit_0(reg, world):
    w = world(vip_level=11)
    res = _query(w, reg)
    assert _status(w) == 0
    assert (res.times, res.times_limit) == (0, 0)


def test_query_settles_vip_from_xp(reg, world):
    w = world(vip_level=0)
    w.conn.execute("UPDATE players SET vip_xp = ? WHERE id = ?", (vip.VIP_EXP[11], w.pid))
    w.conn.commit()
    assert _query(w, reg).times_limit == 4
    assert _row(w)["vip"] == 12


def test_spin1_costs_1888_pays_2265_to_6888(reg, world, cfg):
    w = world(diamond=10000)
    res = _spin(w, reg, 1)
    assert _status(w) == 0
    assert res.times == 1
    assert len(res.award) == 1
    prize = res.award[0]
    assert (prize.category, prize.refer) == (9, 0)
    assert 2265 <= prize.amount <= 6888
    # the same seed rolls the same amount
    assert prize.amount == drops.roll(cfg, 5000100, random.Random(7))[0].amount
    row = _row(w)
    assert int(row["diamond"]) == 10000 - 1888 + prize.amount
    assert int(row["money_cat_times"]) == 1
    assert row["money_cat_week"] == "2026-11-30"
    pushed = [m for s, c, m in w.session.outbox if (s, c) == (5, 2008)]
    assert pushed and pushed[0].ident == notify.IDENT_PLAYER


def test_every_stock_spin_pays_above_its_cost(cfg):
    rows = _stock_rows(cfg)
    assert [r["times"] for r in rows] == list(range(1, 10))
    for r in rows:
        groups = cfg.drop_groups(int(r["drop_id"]))
        assert len(groups) == 1 and float(groups[0]["probability"]) == 1
        amounts = [int(b["amount"]) for b in cfg.drop_rows(int(groups[0]["drop_group_id"]))]
        assert min(amounts) > int(r["diamond"]), r
        assert max(amounts) == int(r["drop_limit"]), r


def test_fifth_spin_refused_327952(reg, world):
    w = world()
    for k in range(1, 5):
        _spin(w, reg, k)
        assert _status(w) == 0
    before = dict(_row(w))
    res = _spin(w, reg, 5)
    assert _status(w) == 327952
    assert list(res.award) == []
    assert dict(_row(w)) == before


def test_wrong_times_refused_327952(reg, world):
    w = world()
    _spin(w, reg, 2)
    assert _status(w) == 327952
    _spin(w, reg, 0)
    assert _status(w) == 327952
    assert int(_row(w)["money_cat_times"]) == 0
    assert int(_row(w)["diamond"]) == 100000


def test_vip11_spin_refused_327952(reg, world):
    w = world(vip_level=11)
    _spin(w, reg, 1)
    assert _status(w) == 327952
    assert int(_row(w)["diamond"]) == 100000


def test_short_refused_327938(reg, world):
    w = world(diamond=1887)
    res = _spin(w, reg, 1)
    assert _status(w) == 327938
    assert list(res.award) == []
    row = _row(w)
    assert (int(row["diamond"]), int(row["money_cat_times"]), int(row["vip_xp"])) == (1887, 0, 0)


def test_new_week_resets(reg, world):
    w = world()
    for k in range(1, 5):
        _spin(w, reg, k)
    assert _query(w, reg).times == 4
    w.clock.t = NEXT_WEEK - 1
    assert _query(w, reg).times == 4
    w.clock.t = NEXT_WEEK
    res = _query(w, reg)
    assert (res.times, res.times_limit, res.time_start) == (0, 4, NEXT_WEEK)
    _spin(w, reg, 1)
    assert _status(w) == 0
    row = _row(w)
    assert (row["money_cat_week"], int(row["money_cat_times"])) == ("2026-12-07", 1)


def test_spin_refusal_persists_no_week_roll(reg, world):
    w = world(diamond=0)
    w.conn.execute("UPDATE players SET money_cat_week = '2026-11-23', money_cat_times = 4"
                   " WHERE id = ?", (w.pid,))
    w.conn.commit()
    _spin(w, reg, 1)      # valid after the roll, but 0 diamonds
    assert _status(w) == 327938
    row = _row(w)
    assert (row["money_cat_week"], int(row["money_cat_times"])) == ("2026-11-23", 4)


def test_spin_adds_vip_xp_equal_to_cost(reg, world):
    w = world()
    _spin(w, reg, 1)
    _spin(w, reg, 2)
    assert int(_row(w)["vip_xp"]) == 1888 + 2888
    assert w.session.data["vip_sent"] == (12, 1888 + 2888)


def test_spin_settles_a_level_up_and_announces_it(reg, world):
    w = world(vip_level=12)
    w.conn.execute("UPDATE players SET vip_xp = ? WHERE id = ?", (vip.VIP_EXP[12] - 1000, w.pid))
    w.conn.commit()
    _spin(w, reg, 1)
    assert _status(w) == 0
    assert int(_row(w)["vip"]) == 13
    assert w.session.data["vip_sent"] == (13, vip.VIP_EXP[12] - 1000 + 1888)
    assert any((s, c) == (5, 2046) for s, c, _ in w.session.outbox)


def test_failed_spin_rolls_back(reg, world, monkeypatch):
    w = world()
    w.conn.execute("UPDATE players SET money_cat_week = '2026-11-23', money_cat_times = 3"
                   " WHERE id = ?", (w.pid,))
    w.conn.commit()
    before = dict(_row(w))
    w.session.outbox.clear()
    notify.player_changed(reg, w.session, {"gold": 1})     # queued before the handler: kept
    kept = list(w.session.outbox)
    real = item.grant_prizes

    def boom(*a, **kw):
        out = real(*a, **kw)
        notify.player_changed(reg, w.session, {"diamond": 1})   # queued inside: trimmed
        assert len(w.session.outbox) == len(kept) + 1
        raise RuntimeError("forced")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _spin(w, reg, 1)
    assert dict(_row(w)) == before
    assert w.session.outbox == kept


def test_failed_answer_build_rolls_back_the_spin(reg, world, monkeypatch):
    """Building the Res happens before the commit: a failure there leaves the
    spin unpaid and uncounted."""
    w = world()
    before = dict(_row(w))
    w.session.outbox.clear()

    def boom(*a, **kw):
        raise RuntimeError("forced")

    monkeypatch.setattr(drops, "to_prize_entries", boom)
    with pytest.raises(RuntimeError):
        _spin(w, reg, 1)
    assert dict(_row(w)) == before
    assert w.session.outbox == []
