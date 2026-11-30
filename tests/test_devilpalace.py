"""Demon lord's catacombs (魔王地宫, function 90210, level 68): plan B2 Wave 4,
task B7.

Floor 1 is chapter_info 10001000 (type 14, idx 1) with stages 10001010,
10001020, 10001030. Its award0 630010 = 120 diamonds + 10 devil money; its
award1 640010 = 2000 gold + 10 devil money + one of (18 x item 2300, 4 x item
2400). Floor 5 (10005000) has award2 650050 = 300 devil money + 500 x 2300 +
100 x 2400. Every drop group has probability 1.
"""

import logging
import random
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import devilpalace
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = datetime(2026, 11, 25, 10, 0).timestamp()
FLOOR1, FLOOR5, FLOOR6 = 10001000, 10005000, 10006000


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


def _world(settings, cfg, reg, level=68, diamond=0, vip=0, layer=0, now=T0):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000,
                        diamond=diamond, energy=100, max_energy=100)
    conn.execute(
        "UPDATE players SET level = ?, vip = ?, energy_at = ?, devil_layer = ?,"
        " devil_first_cleared = ? WHERE id = ?",
        (level, vip, int(now), layer, layer, pid),
    )
    conn.commit()
    clock = {"now": now}
    handlers = devilpalace.handlers(
        reg, settings, conn, cfg, clock=lambda: clock["now"], rng=random.Random(7)
    )
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, clock


@pytest.fixture
def world(settings, cfg, reg):
    return _world(settings, cfg, reg)


def _call(reg, handlers, session, cmd, name, **fields):
    res = handlers[(5, cmd)](session, reg.message_class(name)(**fields))
    res.SerializeToString()
    return res


def _start_state(reg, handlers, session):
    return _call(reg, handlers, session, 2827, "DevilPalaceStartReq")


def _layer(reg, handlers, session, floor):
    return _call(reg, handlers, session, 2829, "DevilPalaceQueryLayerReq", entry=floor)


def _begin(reg, handlers, session, stage, floor, heroes=(), angel=0):
    req = reg.message_class("DevilPalaceBattleStartReq")(level=stage, angel=angel, chapter=floor)
    req.heroes.extend(list(heroes) + [0] * (6 - len(heroes)))
    res = handlers[(5, 2839)](session, req)
    res.SerializeToString()
    return res


def _end(reg, handlers, session, stage, floor, heroes=(), angel=0, result=1):
    req = reg.message_class("DevilPalaceBattleEndReq")(
        level=stage, group=0, angel=angel, result=result, chapter=floor
    )
    req.heroes.extend(list(heroes) + [0] * (6 - len(heroes)))
    res = handlers[(5, 2837)](session, req)
    res.SerializeToString()
    return res


def _fight(reg, handlers, session, stage, floor, heroes=(), angel=0, result=1):
    _begin(reg, handlers, session, stage, floor, heroes, angel)
    return _end(reg, handlers, session, stage, floor, heroes, angel, result)


def _stages(cfg, floor):
    return [int(s["entry"]) for s in cfg.devil_stages(floor)]


def _clear(reg, cfg, handlers, session, floor, first_hero=100000):
    res = None
    for k, stage in enumerate(_stages(cfg, floor)):
        res = _fight(reg, handlers, session, stage, floor, heroes=[first_hero + k * 1000],
                     angel=k + 1)
    return res


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _items(conn, pid):
    return {
        int(r["entry"]): int(r["amount"])
        for r in conn.execute("SELECT * FROM items WHERE player_id = ?", (pid,))
    }


def test_start_below_68_refused(reg, settings, cfg, caplog):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, level=67)
    stage = _stages(cfg, FLOOR1)[0]
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        state = _start_state(reg, handlers, session)
        begin = _begin(reg, handlers, session, stage, FLOOR1, heroes=[100000], angel=1)
        end = _end(reg, handlers, session, stage, FLOOR1, heroes=[100000], angel=1)
    assert "327957" in caplog.text
    # No status field: the state is answered, the fight is refused and pays nothing.
    assert state.layer == 0 and state.cleanLayer == 0
    assert begin.flag == devilpalace.FLAG_REFUSED
    assert end.result == 0
    assert _player(conn, pid)["devil_floor_state"] in ("", "0,0,0")


def test_floor1_three_wins_pay_award0_and_award1(reg, cfg, world):
    conn, pid, handlers, session, _clock = world
    stages = _stages(cfg, FLOOR1)
    before = _player(conn, pid)
    for stage in stages[:2]:
        res = _fight(reg, handlers, session, stage, FLOOR1, heroes=[100000 + stage % 100])
        assert res.result == 1 and len(res.drop) == 0
    assert list(_layer(reg, handlers, session, FLOOR1).state) == [1, 1, 0]
    res = _fight(reg, handlers, session, stages[2], FLOOR1, heroes=[209000])
    assert res.result == 1
    row = _player(conn, pid)
    # award0 630010: 120 diamonds + 10 devil money; award1 640010: 2000 gold +
    # 10 devil money + 18 x 2300 or 4 x 2400.
    assert int(row["diamond"]) == int(before["diamond"]) + 120
    assert int(row["gold"]) == int(before["gold"]) + 2000
    assert int(row["devil_money"]) == 20
    items = _items(conn, pid)
    assert items.get(2300) == 18 or items.get(2400) == 4
    assert {(p.category, p.amount) for p in res.drop} >= {(9, 120), (1, 2000), (81, 10)}
    assert int(row["devil_layer"]) == 1 and int(row["devil_first_cleared"]) == 1
    # The client asks 5_2829 for the floor it just cleared and expects 1,1,1.
    assert list(_layer(reg, handlers, session, FLOOR1).state) == [1, 1, 1]
    assert _start_state(reg, handlers, session).layer == 1
    # The clear pushes the balances (player notify) and the items.
    assert session.outbox


def test_single_stage_win_pays_nothing_and_loss_changes_nothing(reg, cfg, world):
    conn, pid, handlers, session, _clock = world
    stage = _stages(cfg, FLOOR1)[0]
    res = _fight(reg, handlers, session, stage, FLOOR1, heroes=[100000], result=0)
    assert res.result == 0
    assert list(_layer(reg, handlers, session, FLOOR1).state) == [0, 0, 0]
    assert _layer(reg, handlers, session, FLOOR1).team == ""
    before = _player(conn, pid)
    res = _fight(reg, handlers, session, stage, FLOOR1, heroes=[100000])
    assert res.result == 1 and len(res.drop) == 0
    assert int(_player(conn, pid)["gold"]) == int(before["gold"])


def test_end_without_start_pays_nothing(reg, cfg, world, caplog):
    conn, pid, handlers, session, _clock = world
    stage = _stages(cfg, FLOOR1)[0]
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        res = _end(reg, handlers, session, stage, FLOOR1, heroes=[100000])
    assert res.result == 0 and "328196" in caplog.text
    assert list(_layer(reg, handlers, session, FLOOR1).state) == [0, 0, 0]


def test_rested_units_listed_in_team(reg, cfg, world, caplog):
    _conn, _pid, handlers, session, _clock = world
    stages = _stages(cfg, FLOOR1)
    _fight(reg, handlers, session, stages[0], FLOOR1, heroes=[100000, 209000], angel=3)
    layer = _layer(reg, handlers, session, FLOOR1)
    # DevilTryData:setExcludeRole (DevilTryData.lua:206-228): "1,<hero>;2,<angel>".
    assert layer.team == "1,100000;1,209000;2,3"
    # A resting hero fields again: refused, nothing paid.
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        res = _fight(reg, handlers, session, stages[1], FLOOR1, heroes=[209000], angel=4)
    assert res.result == 0 and "336009" in caplog.text
    assert list(_layer(reg, handlers, session, FLOOR1).state) == [1, 0, 0]
    # 5_2840 carries the won stage's arg0 buff (100000007) on every fielded hero.
    begin = _begin(reg, handlers, session, stages[1], FLOOR1, heroes=[301000, 0, 302000], angel=4)
    assert begin.flag == devilpalace.FLAG_OK
    assert [(b.position, list(b.static_buffs)) for b in begin.attacker_buffs] == [
        (1, [100000007]), (3, [100000007]),
    ]


def test_fifth_floor_needs_box_first(reg, settings, cfg, caplog):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, layer=4)
    _clear(reg, cfg, handlers, session, FLOOR5)
    row = _player(conn, pid)
    assert int(row["devil_layer"]) == 5 and int(row["devil_type"]) == 2
    assert _start_state(reg, handlers, session).type == 2
    stage6 = _stages(cfg, FLOOR6)[0]
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        begin = _begin(reg, handlers, session, stage6, FLOOR6, heroes=[100000], angel=1)
        res = _end(reg, handlers, session, stage6, FLOOR6, heroes=[100000], angel=1)
    assert begin.flag == devilpalace.FLAG_REFUSED and res.result == 0
    assert "336001" in caplog.text
    box = _call(reg, handlers, session, 2843, "DevilPalaceGetBoxReq", entry=FLOOR5)
    assert box.flag == devilpalace.BOX_TAKEN
    res = _fight(reg, handlers, session, stage6, FLOOR6, heroes=[100000], angel=1)
    assert res.result == 1


def test_box_pays_award2_once(reg, settings, cfg, caplog):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, layer=4)
    _clear(reg, cfg, handlers, session, FLOOR5)
    money = int(_player(conn, pid)["devil_money"])
    items = _items(conn, pid)
    box = _call(reg, handlers, session, 2843, "DevilPalaceGetBoxReq", entry=FLOOR5)
    assert box.flag == devilpalace.BOX_TAKEN
    row = _player(conn, pid)
    assert int(row["devil_money"]) == money + 300 and int(row["devil_type"]) == 0
    after = _items(conn, pid)
    assert after[2300] == items.get(2300, 0) + 500
    assert after[2400] == items.get(2400, 0) + 100
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        again = _call(reg, handlers, session, 2843, "DevilPalaceGetBoxReq", entry=FLOOR5)
    assert again.flag == devilpalace.BOX_NONE and "338141" in caplog.text
    assert int(_player(conn, pid)["devil_money"]) == money + 300


def test_reset_clears_floor_and_counts_10_a_day(reg, cfg, world, caplog):
    conn, pid, handlers, session, _clock = world
    stages = _stages(cfg, FLOOR1)
    # Nothing won yet: the client greys the button (h17047); the server refuses.
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        res = _call(reg, handlers, session, 2849, "DevilPalaceResetReq", chapter=FLOOR1)
    assert res.success == 0 and "336011" in caplog.text
    for n in range(10):
        _fight(reg, handlers, session, stages[0], FLOOR1, heroes=[100000 + n * 1000], angel=1)
        res = _call(reg, handlers, session, 2849, "DevilPalaceResetReq", chapter=FLOOR1)
        assert res.success == 1
        layer = _layer(reg, handlers, session, FLOOR1)
        assert list(layer.state) == [0, 0, 0] and layer.team == ""
    assert _start_state(reg, handlers, session).reset_times == 10
    _fight(reg, handlers, session, stages[0], FLOOR1, heroes=[100000], angel=1)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        res = _call(reg, handlers, session, 2849, "DevilPalaceResetReq", chapter=FLOOR1)
    assert res.success == 0 and "338145" in caplog.text
    assert list(_layer(reg, handlers, session, FLOOR1).state) == [1, 0, 0]


def test_ladder_lists_only_the_player(reg, settings, cfg):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, layer=7)
    res = _call(reg, handlers, session, 2835, "DevilPalaceQueryLadderReq")
    assert res.layer == 7 and len(res.info) == 1
    row = res.info[0]
    assert (row.layer, row.rank, row.owner) == (7, 1, pid)
    # DevilTryRankRender.lua:22,32: "nickname;avatar id;avatar type;level".
    assert row.ladder_info.split(";")[0] == "stefan"
    assert row.ladder_info.split(";")[3] == "68"
    kill = _call(reg, handlers, session, 2845, "DevilPalaceQueryFirstKillReq", layer=8)
    assert kill.first_kill_info == "" and len(kill.hero_team) == 0


def test_day_reset_at_5am(reg, settings, cfg):
    day = datetime(2026, 11, 26, 4, 59).timestamp()
    conn, pid, handlers, session, clock = _world(settings, cfg, reg, now=day)
    stage = _stages(cfg, FLOOR1)[0]
    _fight(reg, handlers, session, stage, FLOOR1, heroes=[100000], angel=1)
    assert _call(reg, handlers, session, 2849, "DevilPalaceResetReq", chapter=FLOOR1).success == 1
    assert _start_state(reg, handlers, session).reset_times == 1
    clock["now"] = datetime(2026, 11, 26, 5, 0).timestamp()
    assert _start_state(reg, handlers, session).reset_times == 0


def _sweep(reg, handlers, session):
    return _call(reg, handlers, session, 2831, "DevilPalaceCleanReq")


def test_sweep_pays_award1_per_floor_and_sets_cooldown(reg, settings, cfg, caplog):
    conn, pid, handlers, session, clock = _world(settings, cfg, reg, layer=3)
    before = _player(conn, pid)
    res = _sweep(reg, handlers, session)
    # One answer with layer >= the client's layer ends the sweep
    # (DevilTryCtrl.lua:291-295); award1 of floors 1-3: 2000 + 2100 + 2200
    # gold, 3 x 10 devil money; award0 is never paid again.
    assert res.layer == 3
    row = _player(conn, pid)
    gold = sum(p.amount for p in res.reward if p.category == 1)
    assert gold == int(row["gold"]) - int(before["gold"]) > 0
    assert sum(p.amount for p in res.reward if p.category == 81) == 30
    assert int(row["devil_money"]) == 30 and int(row["diamond"]) == int(before["diamond"])
    assert int(row["devil_layer"]) == 3
    # Cooldown: 3 floors x DEVIL_BUY_CLEAN_TIME 20 s.
    state = _start_state(reg, handlers, session)
    assert (state.type, state.timestamp, state.remain_times) == (1, 60, 0)
    assert state.cleanLayer == 0
    clock["now"] += 25
    state = _start_state(reg, handlers, session)
    assert (state.timestamp, state.cleanLayer) == (35, 1)
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        again = _sweep(reg, handlers, session)
    assert "338140" in caplog.text and len(again.reward) == 0 and again.layer == 3
    clock["now"] += 60
    assert _start_state(reg, handlers, session).type == 0
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        again = _sweep(reg, handlers, session)
    assert "338143" in caplog.text and len(again.reward) == 0
    assert int(_player(conn, pid)["devil_money"]) == 30


def test_sweep_needs_a_cleared_floor(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        res = _sweep(reg, handlers, session)
    assert "338143" in caplog.text and len(res.reward) == 0 and res.layer == 0
    assert _start_state(reg, handlers, session).remain_times == 1


def test_end_sweep_costs_20_per_floor(reg, settings, cfg, caplog):
    conn, pid, handlers, session, clock = _world(settings, cfg, reg, layer=3, diamond=100)
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        _call(reg, handlers, session, 2833, "DevilPalaceBuyCleanReq")
    assert "338142" in caplog.text and int(_player(conn, pid)["diamond"]) == 100
    _sweep(reg, handlers, session)
    clock["now"] += 25       # 35 s left = 2 floors still to go
    res = _call(reg, handlers, session, 2833, "DevilPalaceBuyCleanReq")
    assert len(res.reward) == 0     # every floor was paid by 5_2831
    row = _player(conn, pid)
    assert int(row["diamond"]) == 100 - 2 * 20 and int(row["devil_clean_until"]) == 0
    assert _start_state(reg, handlers, session).type == 0


def _client_price(cfg, state):
    # DevilTryCtrl.lua:208 with DevilTryData.lua:61-62: (layer + 1) - (cleanLayer + 1).
    cost = int(cfg.variable("DEVIL_BUY_CLEAR_NEED_COST"))
    return ((state.layer + 1) - (state.cleanLayer + 1)) * cost


def test_early_finish_price_matches_client_after_a_floor_cleared_during_cooldown(
        reg, settings, cfg):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, layer=2, diamond=100)
    _sweep(reg, handlers, session)
    _clear(reg, cfg, handlers, session, 10003000)
    assert int(_player(conn, pid)["devil_layer"]) == 3
    state = _start_state(reg, handlers, session)
    assert state.type == 1
    price = _client_price(cfg, state)
    before = int(_player(conn, pid)["diamond"])     # floor 3's award0 paid diamonds
    _call(reg, handlers, session, 2833, "DevilPalaceBuyCleanReq")
    assert before - int(_player(conn, pid)["diamond"]) == price == 2 * 20


def test_early_finish_price_unchanged_without_a_new_floor(reg, settings, cfg):
    conn, pid, handlers, session, clock = _world(settings, cfg, reg, layer=3, diamond=100)
    _sweep(reg, handlers, session)
    clock["now"] += 25       # 35 s left = 2 floors still to go
    state = _start_state(reg, handlers, session)
    assert (state.layer, state.cleanLayer) == (3, 1)
    price = _client_price(cfg, state)
    _call(reg, handlers, session, 2833, "DevilPalaceBuyCleanReq")
    assert 100 - int(_player(conn, pid)["diamond"]) == price == 2 * 20


def test_end_sweep_short_of_diamonds_refused(reg, settings, cfg, caplog):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, layer=3, diamond=59)
    _sweep(reg, handlers, session)
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        _call(reg, handlers, session, 2833, "DevilPalaceBuyCleanReq")
    assert "327938" in caplog.text
    row = _player(conn, pid)
    assert int(row["diamond"]) == 59 and int(row["devil_clean_until"]) > 0


def test_buy_sweep_needs_vip21(reg, settings, cfg, caplog):
    conn, pid, handlers, session, clock = _world(
        settings, cfg, reg, layer=1, diamond=30000, vip=20)
    buy = lambda: _call(reg, handlers, session, 2847, "DevilPalaceBuyCleanTimesReq")
    # A sweep is still left: the client says h17043 and never sends it.
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        buy()
    assert "336013" in caplog.text
    _sweep(reg, handlers, session)
    caplog.clear()
    # vip_info 20310 is 0 up to VIP 20.
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        buy()
    assert "338144" in caplog.text and int(_player(conn, pid)["diamond"]) == 30000
    conn.execute("UPDATE players SET vip = 21 WHERE id = ?", (pid,))
    conn.commit()
    buy()
    # DEVIL_BUY_CLEAN_COST 8000|1,12000|2: the first buy costs 8000.
    row = _player(conn, pid)
    assert int(row["diamond"]) == 22000 and int(row["devil_buy_cnt"]) == 1
    state = _start_state(reg, handlers, session)
    assert (state.remain_times, state.buy_times) == (1, 1)
    clock["now"] += 3600
    assert _sweep(reg, handlers, session).layer == 1
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.devilpalace"):
        buy()
    assert "338144" in caplog.text and int(_player(conn, pid)["diamond"]) == 22000


def test_buy_price_reads_the_tiers_as_the_client():
    assert devilpalace.buy_price("8000|1,12000|2", 1) == 8000
    assert devilpalace.buy_price("8000|1,12000|2", 2) == 12000
