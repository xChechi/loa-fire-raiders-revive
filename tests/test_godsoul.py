"""Divine soul (神魂, function 90240, level 62), plan B2 Wave 4, task B2.

pray_god_soul (opened): tower 1 costs 10000 gold and rolls '1|0.5', '2|0.3'
(else 5000 gold), advances with 0.4 and stays with 0.6; tower 2 costs 15000,
advances 0.3, stays 0.25 (else back to 1); towers 4/5 are the call-up towers
(soul_call_up_rate 0.7 / 0.3). god_soul_info type 1 starts at entry 1000
(攻击神魂, property 9); god_soul_level_exp_info type 1 level 1 exchanges for 2
exp, type 2 level 1 for 4."""

import logging
import random
from pathlib import Path

import pytest

from server.config import Config
from server.db import add_god_soul, connect, create_player, grant_item
from server.modules import godsoul, notify
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
COUPON = 2500


class Seq(random.Random):
    """random() answers the scripted values in order; randrange picks 0."""

    def __init__(self, values):
        super().__init__(0)
        self.values = list(values)

    def random(self):
        return self.values.pop(0)

    def randrange(self, *args, **kwargs):
        return 0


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1_000_000, diamond=5000)
    conn.execute("UPDATE players SET level = 62 WHERE id = ?", (pid,))
    conn.commit()
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, session


def _h(reg, settings, conn, cfg, values=()):
    return godsoul.handlers(reg, settings, conn, cfg, rng=Seq(values))


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _souls(conn, pid):
    return conn.execute(
        "SELECT * FROM god_souls WHERE player_id = ? ORDER BY id", (pid,)
    ).fetchall()


def _queued(session, service, cmd):
    return [m for (s, c, m) in session.outbox if (s, c) == (service, cmd)]


def _set_tower(conn, pid, tower):
    conn.execute("UPDATE players SET last_pray_id = ? WHERE id = ?", (tower, pid))
    conn.commit()


# --- commit 1: pray and call-up ------------------------------------------------
def test_query_below_62_refused(reg, cfg, settings, world, caplog) -> None:
    conn, pid, session = world
    add_god_soul(conn, pid, 1000)
    conn.execute("UPDATE players SET level = 61 WHERE id = ?", (pid,))
    conn.commit()
    handlers = _h(reg, settings, conn, cfg)
    with caplog.at_level(logging.WARNING, logger="loa.godsoul"):
        res = handlers[(5, 2861)](session, reg.message_class("QueryPrayGodSoulReq")())
    assert "327957" in caplog.text
    assert len(res.god_soul) == 0
    conn.execute("UPDATE players SET level = 62 WHERE id = ?", (pid,))
    conn.commit()
    res = handlers[(5, 2861)](session, reg.message_class("QueryPrayGodSoulReq")())
    assert res.last_pray_id == 1            # a new player stands at tower 1
    assert [(s.entry, s.level, s.experience, s.hero, s.position) for s in res.god_soul] \
        == [(1000, 1, 0, 0, 0)]
    assert res.exp_pool == 0


def test_pray_at_tower1_costs_10000(reg, cfg, settings, world) -> None:
    conn, pid, session = world
    # soul roll 0.1 -> type 1; tower roll 0.1 < advance 0.4 -> tower 2
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.1])
    res = handlers[(5, 2863)](session, reg.message_class("PrayOnceReq")())
    assert (res.last_pray_id, res.god_soul_id, res.gold) == (2, 1000, 0)
    assert int(_player(conn, pid)["gold"]) == 1_000_000 - 10000
    assert int(_player(conn, pid)["last_pray_id"]) == 2
    assert [int(r["entry"]) for r in _souls(conn, pid)] == [1000]
    # soul roll 0.9 at tower 1 -> no soul, get_gold_amout 5000 instead
    _set_tower(conn, pid, 1)
    handlers = _h(reg, settings, conn, cfg, [0.9, 0.5])
    res = handlers[(5, 2863)](session, reg.message_class("PrayOnceReq")())
    assert (res.last_pray_id, res.god_soul_id, res.gold) == (1, 0, 5000)
    assert int(_player(conn, pid)["gold"]) == 1_000_000 - 20000 + 5000
    assert len(_souls(conn, pid)) == 1


def test_pray_moves_tower_by_rng(reg, cfg, settings, world) -> None:
    conn, pid, session = world
    # tower 2: advance 0.3, stay 0.25, else back to 1
    for move, expected in ((0.1, 3), (0.5, 2), (0.9, 1)):
        _set_tower(conn, pid, 2)
        handlers = _h(reg, settings, conn, cfg, [0.1, move])
        res = handlers[(5, 2863)](session, reg.message_class("PrayOnceReq")())
        assert res.last_pray_id == expected
    # tower 5 never advances (advance_rate 0)
    _set_tower(conn, pid, 5)
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.05])
    res = handlers[(5, 2863)](session, reg.message_class("PrayOnceReq")())
    assert res.last_pray_id == 5


def test_auto_step_with_budget_below_cost_refused_338149(
    reg, cfg, settings, world, caplog
) -> None:
    conn, pid, session = world
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.1])
    req = reg.message_class("PrayMoreTimesReq")(gold=9999, times=1)
    with caplog.at_level(logging.WARNING, logger="loa.godsoul"):
        res = handlers[(5, 2865)](session, req)
    assert "338149" in caplog.text
    assert res.last_pray_id == godsoul.STOP_PRAY_ID     # the client's own stop signal
    assert int(_player(conn, pid)["gold"]) == 1_000_000
    assert _souls(conn, pid) == []
    # A budget that covers the step prays once.
    req = reg.message_class("PrayMoreTimesReq")(gold=10000, times=1)
    res = handlers[(5, 2865)](session, req)
    assert (res.last_pray_id, res.god_soul_id, res.experience) == (2, 1000, 0)
    assert int(_player(conn, pid)["gold"]) == 1_000_000 - 10000


def test_settle_returns_several_souls(reg, cfg, settings, world) -> None:
    conn, pid, session = world
    # Budget 35000 at tower 1: 10000 (stay), 10000 (stay), 10000 (stay); 5000 left.
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.9, 0.6, 0.9, 0.95, 0.9])
    req = reg.message_class("PrayMoreTimesStopReq")(gold=35000)
    res = handlers[(5, 2881)](session, req)
    assert list(res.god_soul_id) == [1000, 1100]        # type 1, type 2, then gold
    assert res.get_gold == 5000
    assert res.last_pray_id == 1
    assert res.experience == 0
    assert int(_player(conn, pid)["gold"]) == 1_000_000 - 30000 + 5000
    assert [int(r["entry"]) for r in _souls(conn, pid)] == [1000, 1100]


def test_listed_colour_turns_into_pool_exp(reg, cfg, settings, world) -> None:
    conn, pid, session = world
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.9])
    req = reg.message_class("PrayMoreTimesReq")(gold=50000, soul_type=[1], times=1)
    res = handlers[(5, 2865)](session, req)
    # type 1 level 1 exchange_experience = 2; no soul is kept.
    assert (res.god_soul_id, res.experience) == (0, 2)
    assert int(_player(conn, pid)["god_soul_pool"]) == 2
    assert _souls(conn, pid) == []
    # settle: one type-1 (pool) and one type-2 (kept)
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.9, 0.6, 0.9])
    req = reg.message_class("PrayMoreTimesStopReq")(gold=20000, soul_type=[1])
    res = handlers[(5, 2881)](session, req)
    assert list(res.god_soul_id) == [1100]
    assert res.experience == 2
    assert int(_player(conn, pid)["god_soul_pool"]) == 4


def test_stop_answers_the_tower(reg, cfg, settings, world) -> None:
    conn, pid, session = world
    _set_tower(conn, pid, 3)
    res = _h(reg, settings, conn, cfg)[(5, 2867)](session, reg.message_class("PrayStopReq")())
    assert (res.last_pray_id, res.experience) == (3, 0)


def test_callup_ten_costs_10_coupons(reg, cfg, settings, world) -> None:
    conn, pid, session = world
    grant_item(conn, pid, COUPON, 11)
    # ten times: tower roll (0.5 < 0.7 -> 4, 0.8 -> 5), then the soul roll.
    values = []
    for k in range(10):
        values += [0.5 if k % 2 == 0 else 0.8, 0.1]
    handlers = _h(reg, settings, conn, cfg, values)
    res = handlers[(5, 2869)](session, reg.message_class("GodSoulCallUpReq")(times=2))
    assert list(res.pray_id) == [4, 5] * 5
    # tower 4 0.1 -> type 2 (1100); tower 5 0.1 -> type 3 (1200)
    assert list(res.god_soul_id) == [1100, 1200] * 5
    assert len(_souls(conn, pid)) == 10
    assert int(_player(conn, pid)["last_pray_id"]) == 5
    left = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, COUPON)
    ).fetchone()
    assert int(left["amount"]) == 1
    [note] = [m for m in _queued(session, 5, 2008) if m.ident == notify.IDENT_ITEM]
    assert list(note.data) == [COUPON, 1]
    # A single call-up costs one coupon and only moves to tower 4
    # (HeroSoulCtrl.lua:472-478).
    _set_tower(conn, pid, 1)
    res = handlers[(5, 2869)](session, reg.message_class("GodSoulCallUpReq")(times=1))
    assert list(res.god_soul_id) == [] and list(res.pray_id) == []
    assert int(_player(conn, pid)["last_pray_id"]) == 4
    assert conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, COUPON)
    ).fetchone() is None
    # Short of coupons: 327942, nothing changes.
    _set_tower(conn, pid, 1)
    res = handlers[(5, 2869)](session, reg.message_class("GodSoulCallUpReq")(times=1))
    assert int(_player(conn, pid)["last_pray_id"]) == 1


def test_bag_full_refused_338150(reg, cfg, settings, world, caplog) -> None:
    conn, pid, session = world
    for _ in range(100):
        add_god_soul(conn, pid, 1000)
    handlers = _h(reg, settings, conn, cfg, [0.1, 0.1])
    with caplog.at_level(logging.WARNING, logger="loa.godsoul"):
        res = handlers[(5, 2863)](session, reg.message_class("PrayOnceReq")())
    assert "338150" in caplog.text
    assert (res.last_pray_id, res.god_soul_id) == (1, 0)
    assert int(_player(conn, pid)["gold"]) == 1_000_000
    assert len(_souls(conn, pid)) == 100
    # An equipped soul is not in the bag (HeroSoulData.lua:621-629).
    conn.execute("UPDATE god_souls SET hero = 100000, position = 1 WHERE id = "
                 "(SELECT MIN(id) FROM god_souls)")
    conn.commit()
    res = handlers[(5, 2863)](session, reg.message_class("PrayOnceReq")())
    assert res.god_soul_id == 1000
    assert len(_souls(conn, pid)) == 101
