"""5_2013 SyncEnergy, 5_2145/5_2141 energy purchase, 5_2147/5_2143 gold purchase.

Stock values used below: ENERGY_BUY_GAIN 150, ENERGY_BUY_COST
"250|2,500|4,..." (price|count tiers, MMTools:getCost), vip_info 10000 (energy
buys) vip0 0 (the server gives VIP 0 buy.VIP0_ENERGY_BUYS = 2) / vip1 3, vip_info 10010 (gold buys) vip0 0 / vip1 5,
buy_gold_cost(1) 50, GOLD_BUY_BASE 50000, GOLD_BUY_LEVEL_BASE 320,
GOLD_BUY_TIMES_RATIO 0.2, PLAYER_ENERGY_RECOVER_CYCLE 360.
"""

import math
import time
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import buy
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
def world(settings, cfg, reg, monkeypatch):
    monkeypatch.setattr(buy, "_today", lambda: "2026-11-24")
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=18888)
    handlers = buy.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _set(conn, pid, **cols):
    for k, v in cols.items():
        conn.execute(f"UPDATE players SET {k} = ? WHERE id = ?", (v, pid))
    conn.commit()


def _call(reg, handlers, session, cmd, **kw):
    name = reg.name_for(5, cmd)
    return handlers[(5, cmd)](session, reg.message_class(name)(**kw))


def _player_notes(session):
    return [m for (_s, c, m) in session.outbox if c == 2008 and m.ident == 1]


def test_sync_energy_returns_energy_at_and_notifies_regen(reg, world) -> None:
    conn, pid, handlers, session = world
    # Two whole cycles and a bit ago, 10 below the level-1 cap of 60.
    start = int(time.time()) - 2 * 360 - 100
    _set(conn, pid, energy=50, energy_at=start)
    res = _call(reg, handlers, session, 2013)
    row = _player(conn, pid)
    assert int(row["energy"]) == 52
    assert int(row["energy_at"]) == start + 720
    assert res.last_recover_time == start + 720
    notes = _player_notes(session)
    assert len(notes) == 1 and list(notes[0].data) == [52.0]
    res.SerializeToString()


def test_sync_energy_without_regen_sends_no_notify(reg, world) -> None:
    conn, pid, handlers, session = world
    now = int(time.time())
    _set(conn, pid, energy=50, energy_at=now)
    res = _call(reg, handlers, session, 2013)
    assert res.last_recover_time == now
    assert session.outbox == []


def test_query_buy_energy_vip0_max_2(reg, world) -> None:
    # Owner order 16-12-2026: VIP 0 buys stamina twice a day (stock 10000 is 0).
    _conn, _pid, handlers, session = world
    assert buy.VIP0_ENERGY_BUYS == 2
    res = _call(reg, handlers, session, 2145)
    assert res.status == 0
    assert (res.used, res.max, res.energy, res.diamond) == (0, 2, 150, 250)
    res.SerializeToString()


def test_buy_energy_vip0_twice_then_refused_327952(reg, world) -> None:
    conn, pid, handlers, session = world
    for n in (1, 2):
        res = _call(reg, handlers, session, 2141)
        assert res.status == 0
        assert (res.energy, res.used, res.max) == (150, n, 2)
    row = _player(conn, pid)
    # both buys in tier 1 at 250 each
    assert (int(row["energy"]), int(row["diamond"]), int(row["buy_energy_used"])) == (
        60 + 300, 18888 - 500, 2
    )
    del session.outbox[:]
    res = _call(reg, handlers, session, 2141)
    assert res.status == buy.STATUS_NO_PURCHASES_LEFT == 327952
    assert (res.used, res.max) == (2, 2)
    row = _player(conn, pid)
    assert (int(row["energy"]), int(row["diamond"]), int(row["buy_energy_used"])) == (
        360, 18388, 2
    )
    assert session.outbox == []


def test_query_buy_energy_vip1_keeps_stock_3(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1)
    assert _call(reg, handlers, session, 2145).max == 3


def test_buy_energy_vip1_first_costs_tier1_price_and_adds_150(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1)
    res = _call(reg, handlers, session, 2141)
    assert res.status == 0
    row = _player(conn, pid)
    # Uncapped: 60 + 150, past the level-1 max of 60 (the client guards 2400).
    assert int(row["energy"]) == 210
    assert int(row["diamond"]) == 18888 - 250
    assert int(row["buy_energy_used"]) == 1
    # StrengthUI.lua:184-223: energy is this purchase's gain, nextEnergy and
    # diamond describe the next purchase (tier 1 holds two buys at 250).
    assert (res.energy, res.nextEnergy, res.diamond, res.used, res.max) == (
        150, 150, 250, 1, 3
    )
    notes = _player_notes(session)
    assert len(notes) == 1 and list(notes[0].data) == [210.0, 18888.0 - 250]
    res.SerializeToString()


def test_buy_energy_third_purchase_costs_tier2(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, buy_energy_used=2, daily_day="2026-11-24")
    assert _call(reg, handlers, session, 2145).diamond == 500
    res = _call(reg, handlers, session, 2141)
    assert res.status == 0 and res.used == 3
    assert int(_player(conn, pid)["diamond"]) == 18888 - 500
    # used == max now: the next buy is refused.
    assert _call(reg, handlers, session, 2141).status == 327952


def test_buy_energy_refused_327938_when_diamonds_short(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, diamond=249)
    assert _call(reg, handlers, session, 2141).status == 327938
    row = _player(conn, pid)
    assert (int(row["energy"]), int(row["diamond"]), int(row["buy_energy_used"])) == (
        60, 249, 0
    )
    assert session.outbox == []


def test_query_buy_gold_vip0(reg, world) -> None:
    _conn, _pid, handlers, session = world
    res = _call(reg, handlers, session, 2147)
    assert res.status == 0
    assert (res.used, res.max) == (0, 0)
    # DigUI:getAddGoldNum: (base + level_base * level) * n ^ ratio, n = 1.
    assert res.gold == 50000 + 320
    res.SerializeToString()


def test_buy_gold_vip0_refused_327952(reg, world) -> None:
    conn, pid, handlers, session = world
    res = _call(reg, handlers, session, 2143, use_times=1)
    assert res.status == 327952
    row = _player(conn, pid)
    assert (int(row["gold"]), int(row["diamond"]), int(row["buy_gold_used"])) == (
        1000, 18888, 0
    )
    assert session.outbox == []


def test_buy_gold_vip1_uses_buy_gold_cost_1(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1)
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)  # inside the 1x band
    res = _call(reg, handlers, session, 2143, use_times=1)
    assert res.status == 0
    assert list(res.gold) == [50320] and list(res.crit) == [1]
    assert (res.used, res.max) == (1, 5)
    row = _player(conn, pid)
    assert int(row["diamond"]) == 18888 - 50
    assert int(row["gold"]) == 1000 + 50320
    assert int(row["buy_gold_used"]) == 1
    notes = _player_notes(session)
    assert len(notes) == 1 and list(notes[0].data) == [51320.0, 18888.0 - 50]
    res.SerializeToString()


def test_buy_gold_several_uses_roll_crit_and_grow_per_use(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1)
    # vip1 bands: 1x 0.7, 2x 0.25, 3x 0.05.
    # O-W21-2 gate off: this test is about the VIP n bands, not the gate
    monkeypatch.setattr(buy, "continue_vip", lambda cfg: 0)
    rolls = iter([0.71, 0.96, 0.1])
    monkeypatch.setattr(buy, "_roll", lambda: next(rolls))
    res = _call(reg, handlers, session, 2143, use_times=3)
    assert res.status == 0
    base = 50320
    expected = [math.ceil(base * n ** 0.2) * c for n, c in ((1, 2), (2, 3), (3, 1))]
    assert list(res.gold) == expected and list(res.crit) == [2, 3, 1]
    assert res.used == 3
    row = _player(conn, pid)
    assert int(row["diamond"]) == 18888 - 150
    assert int(row["gold"]) == 1000 + sum(expected)


def test_buy_gold_more_uses_than_left_refused_327952(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, buy_gold_used=4, daily_day="2026-11-24")
    assert _call(reg, handlers, session, 2143, use_times=2).status == 327952
    assert int(_player(conn, pid)["buy_gold_used"]) == 4


def test_buy_gold_refused_327938_when_diamonds_short(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, diamond=99)
    assert _call(reg, handlers, session, 2143, use_times=2).status == 327938
    row = _player(conn, pid)
    assert (int(row["gold"]), int(row["diamond"]), int(row["buy_gold_used"])) == (
        1000, 99, 0
    )
    assert session.outbox == []


def test_counters_reset_next_day(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, buy_energy_used=3, buy_gold_used=5, daily_day="2026-11-24")
    assert _call(reg, handlers, session, 2141).status == 327952
    assert _call(reg, handlers, session, 2143, use_times=1).status == 327952
    monkeypatch.setattr(buy, "_today", lambda: "2026-11-25")
    assert _call(reg, handlers, session, 2145).used == 0
    assert _call(reg, handlers, session, 2147).used == 0
    assert _call(reg, handlers, session, 2141).status == 0


def test_energy_purchase_counts_for_life(reg, world, monkeypatch) -> None:
    """Wave 8 A2, carnival kind 10: energy_buys_total grows with every
    purchase and, unlike buy_energy_used, never resets on a new day."""
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1)
    assert _call(reg, handlers, session, 2141).status == 0
    row = _player(conn, pid)
    assert (int(row["buy_energy_used"]), int(row["energy_buys_total"])) == (1, 1)
    monkeypatch.setattr(buy, "_today", lambda: "2026-11-25")
    assert _call(reg, handlers, session, 2141).status == 0
    row = _player(conn, pid)
    assert (int(row["buy_energy_used"]), int(row["energy_buys_total"])) == (1, 2)


def test_refused_energy_purchase_does_not_count(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, diamond=249)
    assert _call(reg, handlers, session, 2141).status == 327938
    assert int(_player(conn, pid)["energy_buys_total"]) == 0


def _fail_update_of(conn, column):
    """Make the purchase's own UPDATE raise after db.spend has run."""
    conn.execute(f"CREATE TRIGGER fail_{column} BEFORE UPDATE OF {column} ON players"
                 " BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    conn.commit()


def test_failed_energy_purchase_keeps_the_diamonds(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, daily_day="2026-11-24")
    _fail_update_of(conn, "buy_energy_used")
    with pytest.raises(Exception, match="test failure"):
        _call(reg, handlers, session, 2141)
    row = _player(conn, pid)
    assert (int(row["energy"]), int(row["diamond"]), int(row["buy_energy_used"]),
            int(row["energy_buys_total"])) == (60, 18888, 0, 0)
    assert session.outbox == []


def test_failed_gold_purchase_keeps_the_diamonds(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, daily_day="2026-11-24")
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    _fail_update_of(conn, "buy_gold_used")
    with pytest.raises(Exception, match="test failure"):
        _call(reg, handlers, session, 2143, use_times=1)
    row = _player(conn, pid)
    assert (int(row["gold"]), int(row["diamond"]), int(row["buy_gold_used"])) == (
        1000, 18888, 0
    )
    assert session.outbox == []


# --- Wave 19 B1: nobility effects 6 and 7 (O-W19-1) --------------------------
# nobility_level_info level 11: effect_type 6, effect_value '20', vip0/1/2 0/4/0,
# arg0/1/2 1/2/0; level 12: effect_type 7, effect_value '0.5', vip 0/5/8,
# arg 1/2/4 (StrengthUI.lua:262-281, DigUI.lua:586-614).

from server.modules import nobility  # noqa: E402


def _raw(level, n):
    """DigUI:getAddGoldNum before the bonus: the unrounded float."""
    return (50000 + 320 * level) * n ** 0.2


def _bonus_paid(level, n):
    raw = _raw(level, n)
    return math.ceil(raw) + math.ceil(raw * 0.5)


def test_energy_rows_6_and_7_are_one_stock_row_each(cfg) -> None:
    assert (nobility.EFFECT_ENERGY_BUY, nobility.EFFECT_GOLD_BUY) == (6, 7)
    six = [r for r in nobility.rows(cfg) if int(r["effect_type"]) == 6]
    seven = [r for r in nobility.rows(cfg) if int(r["effect_type"]) == 7]
    assert len(six) == 1 and len(seven) == 1
    assert (int(six[0]["level"]), six[0]["effect_value"]) == (11, "20")
    assert (int(seven[0]["level"]), seven[0]["effect_value"]) == (12, "0.5")
    assert [int(nobility.tier(six[0], v)) for v in (0, 3, 4, 20)] == [1, 1, 2, 2]
    assert [int(nobility.tier(seven[0], v)) for v in (0, 4, 5, 7, 8, 20)] == [
        1, 1, 2, 2, 4, 4
    ]


def test_energy_first_buy_at_nobility11_vip1_gains_170(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, nobility_level=11)
    res = _call(reg, handlers, session, 2141)
    assert res.status == 0 and res.energy == 170
    assert int(_player(conn, pid)["energy"]) == 60 + 170


def test_energy_second_buy_at_nobility11_vip1_gains_150(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, nobility_level=11)
    assert _call(reg, handlers, session, 2141).energy == 170
    res = _call(reg, handlers, session, 2141)
    assert res.status == 0 and res.energy == 150
    assert int(_player(conn, pid)["energy"]) == 60 + 170 + 150


def test_energy_vip4_first_two_buys_gain_170(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=4, nobility_level=11)
    gains = [_call(reg, handlers, session, 2141).energy for _ in range(3)]
    assert gains == [170, 170, 150]
    assert int(_player(conn, pid)["energy"]) == 60 + 170 + 170 + 150


def test_query_buy_energy_shows_the_bonus_for_the_next_buy(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, nobility_level=11)
    assert _call(reg, handlers, session, 2145).energy == 170
    assert _call(reg, handlers, session, 2141).status == 0
    assert _call(reg, handlers, session, 2145).energy == 150


def test_buy_energy_next_energy_is_the_following_buys_gain(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=4, nobility_level=11)
    first = _call(reg, handlers, session, 2141)
    assert (first.energy, first.nextEnergy) == (170, 170)
    second = _call(reg, handlers, session, 2141)
    assert (second.energy, second.nextEnergy) == (170, 150)


def test_energy_below_nobility11_unchanged(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=4, nobility_level=10)
    assert _call(reg, handlers, session, 2145).energy == 150
    res = _call(reg, handlers, session, 2141)
    assert (res.energy, res.nextEnergy) == (150, 150)
    assert int(_player(conn, pid)["energy"]) == 60 + 150


def test_gold_first_buy_at_nobility12_pays_ceil_raw_plus_ceil_half(
    reg, world, monkeypatch
) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, nobility_level=12)
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    res = _call(reg, handlers, session, 2143, use_times=1)
    assert res.status == 0
    assert list(res.gold) == [_bonus_paid(1, 1)] == [50320 + 25160]
    assert int(_player(conn, pid)["gold"]) == 1000 + 75480


def test_gold_bonus_counts_per_purchase_in_a_multi_buy(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=5, nobility_level=12)
    # O-W21-2 gate off: this test is about the VIP n bands, not the gate
    monkeypatch.setattr(buy, "continue_vip", lambda cfg: 0)
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    res = _call(reg, handlers, session, 2143, use_times=3)
    assert res.status == 0
    expected = [_bonus_paid(1, 1), _bonus_paid(1, 2), math.ceil(_raw(1, 3))]
    assert list(res.gold) == expected and list(res.crit) == [1, 1, 1]
    assert int(_player(conn, pid)["gold"]) == 1000 + sum(expected)


def test_gold_bonus_is_multiplied_by_the_crit(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, nobility_level=12)
    # vip1 bands: 1x 0.7, 2x 0.25: a draw of 0.8 is the 2x crit.
    monkeypatch.setattr(buy, "_roll", lambda: 0.8)
    res = _call(reg, handlers, session, 2143, use_times=1)
    assert list(res.crit) == [2]
    assert list(res.gold) == [_bonus_paid(1, 1) * 2]


def test_gold_paid_equals_the_client_preview(reg, world) -> None:
    """Per purchase, single buy, crit 1: the query's gold (_gold_paid of the
    next purchase) equals DigUI.lua:550, 586-614, ceil(raw + ceil(raw*0.5)).
    The multi-buy preview (a rounded sum) is not asserted (O-W19-1)."""
    conn, pid, handlers, session = world
    for level in range(1, 106):
        for n in range(1, 5):
            _set(conn, pid, vip=8, nobility_level=12, level=level,
                 buy_gold_used=n - 1, daily_day="2026-11-24")
            raw = _raw(level, n)
            got = _call(reg, handlers, session, 2147).gold
            assert got == math.ceil(raw + math.ceil(raw * 0.5)), (level, n)


def test_query_buy_gold_includes_the_bonus(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1, nobility_level=12)
    assert _call(reg, handlers, session, 2147).gold == _bonus_paid(1, 1)
    _set(conn, pid, buy_gold_used=1, daily_day="2026-11-24")
    assert _call(reg, handlers, session, 2147).gold == math.ceil(_raw(1, 2))


def test_gold_below_nobility12_unchanged(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=8, nobility_level=11)
    # O-W21-2 gate off: this test is about the VIP n bands, not the gate
    monkeypatch.setattr(buy, "continue_vip", lambda cfg: 0)
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    assert _call(reg, handlers, session, 2147).gold == 50320
    res = _call(reg, handlers, session, 2143, use_times=2)
    assert list(res.gold) == [math.ceil(_raw(1, 1)), math.ceil(_raw(1, 2))]


# --- O-W21-2: continuous 点金 (gold xN) from the client's VIP 11 ------------

def test_continue_vip_is_the_client_loop_value_11(cfg) -> None:
    # DigUI.lua:199-210: the first VIP in 0..12 with vip_info 20000 = 1.
    assert buy.continue_vip(cfg) == 11


def test_gold_multi_buy_below_continue_vip_refused_327951(reg, world) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=10)
    cols = ("gold", "diamond", "buy_gold_used", "vip", "vip_xp")
    before = [_player(conn, pid)[c] for c in cols]
    res = _call(reg, handlers, session, 2143, use_times=2)
    assert res.status == 327951
    assert list(res.gold) == [] and res.used == 0
    assert [_player(conn, pid)[c] for c in cols] == before
    assert session.outbox == []


def test_gold_multi_buy_at_continue_vip_11_accepted(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=11)
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    res = _call(reg, handlers, session, 2143, use_times=2)
    assert res.status == 0
    assert len(res.gold) == 2 and res.used == 2
    assert int(_player(conn, pid)["buy_gold_used"]) == 2


def test_gold_single_buy_below_continue_vip_unchanged(reg, world, monkeypatch) -> None:
    conn, pid, handlers, session = world
    _set(conn, pid, vip=1)
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    res = _call(reg, handlers, session, 2143, use_times=1)
    assert res.status == 0
    assert list(res.gold) == [50320]


def test_gold_gate_reads_vip_xp_not_only_the_stored_vip(reg, world, monkeypatch) -> None:
    from server.modules import vip
    conn, pid, handlers, session = world
    _set(conn, pid, vip=10, vip_xp=vip.VIP_EXP[10])  # the VIP 11 threshold
    monkeypatch.setattr(buy, "_roll", lambda: 0.0)
    res = _call(reg, handlers, session, 2143, use_times=2)
    assert res.status == 0
    assert len(res.gold) == 2
    # Read-only: the gate does not persist the settled level (rule 19).
    assert int(_player(conn, pid)["vip"]) == 10
