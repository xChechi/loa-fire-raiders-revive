"""Hero chronicles (英雄编年史, function 10460, level 64): books 5_2673,
chapters 5_2675, difficulty 5_2677, resting 5_2693, fight 5_2689/5_2691.

Book 1 (memory_chapter_info 1, unlock_star 5, req0 3 / award0 2301100) holds
chapters 7010100..7010800 (chapter_info type 11, args0 1, args1 1..8);
chapter 7010500 needs hero 100000 (hero_req). Chapter 7010100's stages:
7010100 simple (group0 only), 7010110 common (2 groups), 7010120 hard (3
groups), each 6 energy, player_xp 6, unit_xp 210, visible_drops 3010100+idx.
Book 2 starts with chapter 7020100 (stage 7020100).
"""

import json
import logging
import random
from datetime import datetime
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player, grant_hero
from server.modules import memory
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = datetime(2026, 11, 25, 10, 0).timestamp()
CH1, CH5 = 7010100, 7010500
SIMPLE1, COMMON1, HARD1 = 7010100, 7010110, 7010120
BOOK1_CHAPTERS = [7010100, 7010200, 7010300, 7010400, 7010500, 7010600, 7010700, 7010800]
CH_BOOK2 = 7020100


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


def _world(settings, cfg, reg, level=64, diamond=0, vip=0):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000,
                        diamond=diamond, energy=500, max_energy=500)
    conn.execute("UPDATE players SET level = ?, vip = ? WHERE id = ?", (level, vip, pid))
    conn.commit()
    grant_hero(conn, pid, 100000, 10)
    grant_hero(conn, pid, 300000, 10)
    clock = {"now": T0}
    handlers = memory.handlers(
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


def _start(reg, handlers, session, stage):
    return _call(reg, handlers, session, 2689, "MemoryBattleStartReq", chapter=stage)


def _end(reg, handlers, session, stage, group, heroes=(), angel=0, result=1):
    req = reg.message_class("MemoryBattleEndReq")(
        level=stage, group=group, angel=angel, result=result)
    req.heroes.extend(list(heroes) + [0] * (6 - len(heroes)))
    res = handlers[(5, 2691)](session, req)
    res.SerializeToString()
    return res


def _fight(reg, handlers, session, stage, group, heroes=(100000,), result=1):
    assert _start(reg, handlers, session, stage).flag == memory.FLAG_OK
    return _end(reg, handlers, session, stage, group, heroes, result=result)


def _difficulty(reg, handlers, session, chapter):
    return _call(reg, handlers, session, 2677, "MemoryChooseDifficultyReq", entry=chapter)


def _seed(conn, pid, chapter, result, used=0, bought=0, now=T0):
    conn.execute(
        "INSERT INTO memory_chapters (player_id, chapter, result, used, bought, day)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (pid, chapter, json.dumps(result), used, bought, db.day_key(5, now)),
    )
    conn.commit()


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _items(conn, pid):
    return {
        int(r["entry"]): int(r["amount"])
        for r in conn.execute("SELECT * FROM items WHERE player_id = ?", (pid,))
    }


def test_query_below_64_refused(reg, settings, cfg, caplog):
    _conn, _pid, handlers, session, _clock = _world(settings, cfg, reg, level=63)
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        res = _call(reg, handlers, session, 2673, "MemoryStartReq")
        flag = _start(reg, handlers, session, SIMPLE1).flag
    assert "327957" in caplog.text
    assert list(res.id) == [] and list(res.box_state) == []
    assert flag == memory.FLAG_REFUSED


def test_books_list_all_twelve_with_eight_boxes_each(reg, world):
    _conn, _pid, handlers, session, _clock = world
    res = _call(reg, handlers, session, 2673, "MemoryStartReq")
    assert list(res.id) == list(range(1, 13))
    assert list(res.star_amount) == [0] * 12
    assert len(res.box_state) == 12 * 8 and set(res.box_state) == {0}
    assert res.last_open == 1


def test_book2_locked_below_5_stars(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    for chapter in BOOK1_CHAPTERS[:4]:
        _seed(conn, pid, chapter, [1, 0, 0])          # simple cleared: one star each
    books = _call(reg, handlers, session, 2673, "MemoryStartReq")
    assert list(books.star_amount)[:2] == [4, 0] and books.last_open == 1
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        assert _start(reg, handlers, session, CH_BOOK2).flag == memory.FLAG_REFUSED
    assert "328193" in caplog.text

    conn.execute("UPDATE memory_chapters SET result = '[1,3,0]' WHERE player_id = ?"
                 " AND chapter = ?", (pid, BOOK1_CHAPTERS[0]))
    conn.commit()
    books = _call(reg, handlers, session, 2673, "MemoryStartReq")
    assert list(books.star_amount)[:2] == [5, 0] and books.last_open == 2
    assert _start(reg, handlers, session, CH_BOOK2).flag == memory.FLAG_OK


def test_chapter_list_states_count_cleared_difficulties(reg, world):
    conn, pid, handlers, session, clock = world
    _seed(conn, pid, CH1, [1, 3, 0])
    res = _call(reg, handlers, session, 2675, "MemoryCheckpointQueryReq", entry=1)
    assert list(res.state) == [2, 0, 0, 0, 0, 0, 0, 0]
    assert res.star_amount == 2 and (res.time, res.is_cd) == (0, 0)
    assert list(res.box) == [0] * 8


def test_win_simple_sets_bit_and_rests_units(reg, world):
    conn, pid, handlers, session, _clock = world
    assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_OK
    before = _player(conn, pid)
    res = _end(reg, handlers, session, SIMPLE1, 0, heroes=[100000])
    assert res.result == 1 and res.state == 0b1
    # One group: the win clears the difficulty and pays visible_drops 3010100.
    assert len(res.drop) >= 1
    paid = _items(conn, pid)
    for prize in res.drop:
        assert prize.category == 20 and paid[prize.refer] >= prize.amount
    after = _player(conn, pid)
    assert int(after["energy"]) == int(before["energy"]) - 6
    assert [h.refer for h in res.heroes] == [100000]
    detail = _difficulty(reg, handlers, session, CH1)
    assert list(detail.result) == [1, 0, 0] and detail.remaining_battle == 4
    # The fight is not replayable: the difficulty is cleared.
    assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_REFUSED


def test_hard_needs_three_group_wins(reg, world):
    conn, pid, handlers, session, _clock = world
    _seed(conn, pid, CH1, [1, 3, 0])
    res = _fight(reg, handlers, session, HARD1, 0, heroes=[100000])
    assert (res.result, res.state, len(res.drop)) == (1, 0b001, 0)
    rest = _call(reg, handlers, session, 2693, "MemorySmallCheckpointQueryReq", entry=CH1)
    assert (rest.simple, rest.common, rest.hard) == ("", "", "1,100000;")

    # A resting hero fielded again pays nothing (336009).
    res = _fight(reg, handlers, session, HARD1, 1, heroes=[100000])
    assert (res.result, res.state) == (0, 0b001)

    res = _fight(reg, handlers, session, HARD1, 1, heroes=[300000])
    assert (res.result, res.state, len(res.drop)) == (1, 0b011, 0)
    before = _player(conn, pid)
    res = _fight(reg, handlers, session, HARD1, 2, heroes=[])
    assert (res.result, res.state) == (1, 0b111) and len(res.drop) >= 1
    assert int(_player(conn, pid)["energy"]) == int(before["energy"]) - 6
    rest = _call(reg, handlers, session, 2693, "MemorySmallCheckpointQueryReq", entry=CH1)
    assert rest.hard == ""
    states = _call(reg, handlers, session, 2675, "MemoryCheckpointQueryReq", entry=1)
    assert list(states.state)[0] == 3


def test_required_hero_absent_pays_nothing(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    for chapter in BOOK1_CHAPTERS[:4]:
        _seed(conn, pid, chapter, [1, 0, 0])
    stage = CH5                         # chapter 7010500 simple, hero_req 100000
    before = _items(conn, pid)
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        res = _fight(reg, handlers, session, stage, 0, heroes=[300000])
    assert "338078" in caplog.text
    assert (res.result, res.state, len(res.drop)) == (0, 0, 0)
    assert _items(conn, pid) == before
    assert list(_difficulty(reg, handlers, session, CH5).result) == [0, 0, 0]

    res = _fight(reg, handlers, session, stage, 0, heroes=[300000, 100000])
    assert (res.result, res.state) == (1, 1) and len(res.drop) >= 1


def test_loss_adds_300s_and_1800_blocks(reg, world, caplog):
    conn, pid, handlers, session, clock = world
    res = _fight(reg, handlers, session, SIMPLE1, 0, result=0)
    assert (res.result, res.state, len(res.drop)) == (0, 0, 0)
    assert (res.cd_time, res.is_cd) == (int(T0) + 300, 0)
    # A loss uses no attempt.
    assert _difficulty(reg, handlers, session, CH1).remaining_battle == 5
    for _ in range(5):
        res = _fight(reg, handlers, session, SIMPLE1, 0, result=0)
    assert (res.cd_time, res.is_cd) == (int(T0) + 1800, 1)
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_REFUSED
    assert "331009" in caplog.text
    listing = _call(reg, handlers, session, 2675, "MemoryCheckpointQueryReq", entry=1)
    assert (listing.time, listing.is_cd) == (int(T0) + 1800, 1)

    # Still locked below 1800 s left; free once it drains.
    clock["now"] += 600
    assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_REFUSED
    clock["now"] += 1200
    assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_OK


def test_end_without_start_pays_nothing(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        res = _end(reg, handlers, session, SIMPLE1, 0, heroes=[100000])
    assert "328196" in caplog.text
    assert (res.result, len(res.drop)) == (0, 0)


def test_attempts_reset_at_5am(reg, world, caplog):
    conn, pid, handlers, session, clock = world
    _seed(conn, pid, CH1, [0, 0, 0], used=5)
    assert _difficulty(reg, handlers, session, CH1).remaining_battle == 0
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_REFUSED
    assert "338024" in caplog.text
    # 04:59 the next day is still the same 05:00 day; 05:00 is a new one.
    clock["now"] = datetime(2026, 11, 26, 4, 59).timestamp()
    assert _difficulty(reg, handlers, session, CH1).remaining_battle == 0
    clock["now"] = datetime(2026, 11, 26, 5, 0).timestamp()
    assert _difficulty(reg, handlers, session, CH1).remaining_battle == 5
    assert _start(reg, handlers, session, SIMPLE1).flag == memory.FLAG_OK


def test_reset_clears_a_partly_beaten_difficulty(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    _seed(conn, pid, CH1, [1, 0, 0])
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        # Nothing beaten on common yet: nothing to reset (336011).
        _call(reg, handlers, session, 2683, "MemoryResetReq", entry=CH1, level=1)
    assert "336011" in caplog.text
    _fight(reg, handlers, session, COMMON1, 0, heroes=[100000])
    assert list(_difficulty(reg, handlers, session, CH1).result) == [1, 1, 0]
    _call(reg, handlers, session, 2683, "MemoryResetReq", entry=CH1, level=1)
    assert list(_difficulty(reg, handlers, session, CH1).result) == [1, 0, 0]
    rest = _call(reg, handlers, session, 2693, "MemorySmallCheckpointQueryReq", entry=CH1)
    assert rest.common == ""
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        # A cleared difficulty is not reset either (the button needs a group left).
        _call(reg, handlers, session, 2683, "MemoryResetReq", entry=CH1, level=0)
    assert "336011" in caplog.text
    assert list(_difficulty(reg, handlers, session, CH1).result) == [1, 0, 0]


def test_cd_reset_costs_100(reg, settings, cfg, caplog):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, diamond=0)
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _call(reg, handlers, session, 2681, "MemoryCdResetReq")
    assert "331010" in caplog.text
    _fight(reg, handlers, session, SIMPLE1, 0, result=0)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _call(reg, handlers, session, 2681, "MemoryCdResetReq")
    assert "327938" in caplog.text
    listing = _call(reg, handlers, session, 2675, "MemoryCheckpointQueryReq", entry=1)
    assert listing.time == int(T0) + 300

    conn.execute("UPDATE players SET diamond = 150 WHERE id = ?", (pid,))
    conn.commit()
    session.outbox.clear()
    _call(reg, handlers, session, 2681, "MemoryCdResetReq")
    assert int(_player(conn, pid)["diamond"]) == 50
    assert session.outbox, "the diamond change is pushed"
    listing = _call(reg, handlers, session, 2675, "MemoryCheckpointQueryReq", entry=1)
    assert (listing.time, listing.is_cd) == (0, 0)


def _sweep(reg, handlers, session, chapter, stage, times):
    return _call(reg, handlers, session, 2685, "MemorySweepReq",
                 entry=chapter, check_point_entry=stage, times=times)


def test_sweep_uses_attempts_and_energy(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    _seed(conn, pid, CH1, [1, 0, 0])
    before = _player(conn, pid)
    res = _sweep(reg, handlers, session, CH1, SIMPLE1, 2)
    assert len(res.drops) == 2 and all(len(d.drop) >= 1 for d in res.drops)
    paid = _items(conn, pid)
    for entry in res.drops:
        for prize in entry.drop:
            assert prize.category == 20 and paid[prize.refer] >= prize.amount
    after = _player(conn, pid)
    assert int(after["energy"]) == int(before["energy"]) - 12
    assert int(after["xp"]) > int(before["xp"]) or int(after["level"]) > int(before["level"])
    assert _difficulty(reg, handlers, session, CH1).remaining_battle == 3

    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        assert len(_sweep(reg, handlers, session, CH1, COMMON1, 1).drops) == 0
        assert len(_sweep(reg, handlers, session, CH1, SIMPLE1, 4).drops) == 0
    assert "328197" in caplog.text and "338024" in caplog.text
    assert _difficulty(reg, handlers, session, CH1).remaining_battle == 3
    assert int(_player(conn, pid)["energy"]) == int(after["energy"])


def _buy(reg, handlers, session, chapter, times):
    return _call(reg, handlers, session, 2687, "MemoryBuySweepReq", entry=chapter, times=times)


def test_buy_tiers_40_then_60(reg, settings, cfg, caplog):
    # vip_info 20190 at VIP 6: 10 buys a day; MEMORY_SWEEP_BUY_PRICE 40|5,60|5,...
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, diamond=1000, vip=6)
    _buy(reg, handlers, session, CH1, 5)
    assert int(_player(conn, pid)["diamond"]) == 1000 - 5 * 40
    _buy(reg, handlers, session, CH1, 2)
    assert int(_player(conn, pid)["diamond"]) == 800 - 2 * 60
    detail = _difficulty(reg, handlers, session, CH1)
    assert (detail.buy_times, detail.remaining_battle) == (7, 12)
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _buy(reg, handlers, session, CH1, 4)        # 7 + 4 > 10
    assert "338021" in caplog.text
    assert int(_player(conn, pid)["diamond"]) == 680
    # Each chapter counts its own buys.
    assert _difficulty(reg, handlers, session, BOOK1_CHAPTERS[1]).buy_times == 0


def test_buy_huge_times_refused_before_pricing(reg, settings, cfg, caplog):
    import time
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, diamond=1000, vip=6)
    started = time.monotonic()
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _buy(reg, handlers, session, CH1, 4000000000)
    assert time.monotonic() - started < 2
    assert "338021" in caplog.text
    assert int(_player(conn, pid)["diamond"]) == 1000
    assert _difficulty(reg, handlers, session, CH1).buy_times == 0


def test_buy_at_vip0_refused(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _buy(reg, handlers, session, CH1, 1)
    assert "338021" in caplog.text
    assert _difficulty(reg, handlers, session, CH1).buy_times == 0


def _box(reg, handlers, session, book, box):
    return _call(reg, handlers, session, 2679, "MemoryBoxReq", entry=book, box=box)


def test_box_needs_3_stars(reg, world, caplog):
    conn, pid, handlers, session, _clock = world
    _seed(conn, pid, BOOK1_CHAPTERS[0], [1, 3, 0])
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _box(reg, handlers, session, 1, 0)
    assert "328197" in caplog.text
    assert _items(conn, pid) == {}

    conn.execute("UPDATE memory_chapters SET result = '[1,3,7]' WHERE player_id = ?", (pid,))
    conn.commit()
    listing = _call(reg, handlers, session, 2675, "MemoryCheckpointQueryReq", entry=1)
    assert list(listing.box)[:2] == [1, 0]
    session.outbox.clear()
    _box(reg, handlers, session, 1, 0)
    assert _items(conn, pid), "award0 2301100 is paid"
    assert session.outbox
    books = _call(reg, handlers, session, 2673, "MemoryStartReq")
    assert list(books.box_state)[:8] == [2, 0, 0, 0, 0, 0, 0, 0]

    paid = _items(conn, pid)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.memory"):
        _box(reg, handlers, session, 1, 0)
    assert "336008" in caplog.text
    assert _items(conn, pid) == paid


def _red_points(reg, handlers, session):
    """5_2039 SyncRedPointReq has no Res; the handler queues one ident-10 5_2008,
    then (Wave 18 B1) the VIP announce frames, ident 1 and 5_2046, on change."""
    session.outbox.clear()
    req = reg.message_class("SyncRedPointReq")(angel_count=0)
    assert handlers[(5, 2039)](session, req) is None
    assert [(s, c) for s, c, _m in session.outbox][:1] == [(5, 2008)]
    assert [(s, c) for s, c, _m in session.outbox][1:] in ([], [(5, 2008), (5, 2046)])
    msg = session.outbox[0][2]
    msg.SerializeToString()
    return msg


def _points(msg) -> dict[int, float]:
    """{slot: value} of an ident-10 notify: bit i-1 of flags names slot i, data
    holds one value per set bit in slot order (notify.red_points)."""
    slots = [i + 1 for i in range(64) if msg.flags >> i & 1]
    assert len(slots) == len(msg.data)
    return dict(zip(slots, msg.data))


# Wave 20 C1: the slots every poll of a player row carries besides 14 and 19 —
# wonderful 7 (a level milestone is claimable from level 20), Card Master
# 24-27, the wheels 33/34 and 47/48, the flip-card button 39 and the money cat
# button 31 (0 below VIP 12).
WAVE20_SLOTS = {7: 1.0, 24: 1.0, 25: 0.0, 26: 0.0, 27: 0.0, 31: 0.0, 33: 1.0, 34: 0.0,
                39: 1.0, 47: 1.0, 48: 0.0}


def test_red_point_notify_creates_the_chronicles_slot(reg, world):
    # GameToolsBtnPanel.lua:102 sends 5_2039 from its ctor; the ident-10
    # 5_2008 builds serverGetAlertAry (GameBtnDataManager.lua:42-54), which
    # RecallLevelListUI.lua:272 and RecallAwardListUI.lua:79 index at [19].
    _conn, pid, handlers, session, _clock = world
    msg = _red_points(reg, handlers, session)
    assert msg.ident == 10
    assert msg.flags & 1 << 18         # notifyAry[19] 回忆录, GameToolsBtnPanel.lua:58
    assert msg.refer == pid
    assert _points(msg) == {**WAVE20_SLOTS, 19: 0.0}


def test_red_point_lit_while_a_box_is_claimable(reg, world):
    conn, pid, handlers, session, _clock = world
    _seed(conn, pid, BOOK1_CHAPTERS[0], [1, 3, 7])     # 3 stars, box 0 needs 3
    assert _points(_red_points(reg, handlers, session))[19] == 1.0
    _box(reg, handlers, session, 1, 0)
    assert _points(_red_points(reg, handlers, session))[19] == 0.0


def test_red_point_sent_below_64_with_the_slot_off(reg, settings, cfg):
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, level=10)
    _seed(conn, pid, BOOK1_CHAPTERS[0], [1, 3, 7])
    msg = _red_points(reg, handlers, session)
    # level 10: no level milestone reached yet, so slot 7 is 0
    assert _points(msg) == {**WAVE20_SLOTS, 7: 0.0, 19: 0.0}


# --- slot 14, the city carnival red point (plan B2 Wave 10 B5, O-W10-9) -------------
def test_memory_imports_in_a_fresh_interpreter() -> None:
    """Standing rule 14: memory imports carnival and magic at module level,
    carnival keeps bots/team lazy."""
    import subprocess
    import sys
    proc = subprocess.run(
        [sys.executable, "-c",
         "import server.modules.memory, server.modules.carnival, server.modules.magic,"
         " server.__main__"],
        cwd=Path.cwd(), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_red_points_carry_slot_14_and_19(reg, world) -> None:
    from server.modules import carnival
    conn, pid, handlers, session, _clock = world
    carnival.ensure_started(conn, pid, T0)       # day 1: login 10000 done, unclaimed
    msg = _red_points(reg, handlers, session)
    assert msg.ident == 10
    assert msg.flags & (1 << 13 | 1 << 18) == 1 << 13 | 1 << 18  # notifyAry[14] 七日活动, [19] 回忆录
    assert _points(msg) == {**WAVE20_SLOTS, 14: 1.0, 19: 0.0}


def test_red_points_without_a_carnival_send_slot_19_alone(reg, world) -> None:
    _conn, _pid, handlers, session, _clock = world
    msg = _red_points(reg, handlers, session)
    assert _points(msg) == {**WAVE20_SLOTS, 19: 0.0}


def test_red_points_carry_the_wave20_slots(reg, settings, cfg) -> None:
    """Wave 20 C1 (O-W20-2): a fresh level-72 player sees the wonderful dot (7,
    level milestones claimable), the Card Master button (24) and both wheel
    buttons (33, 47); no exchange, box, draw or wheel-box dot."""
    _conn, _pid, handlers, session, _clock = _world(settings, cfg, reg, level=72)
    msg = _red_points(reg, handlers, session)
    for slot in (7, 24, 25, 26, 27, 33, 34, 47, 48):
        assert msg.flags & 1 << (slot - 1), slot
    got = _points(msg)
    assert {k: got[k] for k in (7, 24, 25, 26, 27, 33, 34, 47, 48)} == {
        7: 1.0, 24: 1.0, 25: 0.0, 26: 0.0, 27: 0.0, 33: 1.0, 34: 0.0, 47: 1.0, 48: 0.0}


def test_red_points_keep_the_flip_cards_button_on_every_poll(reg, world) -> None:
    """Run 36a finding 1: the ident-10 push walks all 48 serverGetAlertAry slots
    (pre-filled 0, GameBtnDataManager.lua:43-49), and slot 39 = 0 runs
    removeBtn2(HERO_FLOP) (GameToolsBtnPanel.lua:986-991), so the flip-card
    button vanished from the second poll on. Every poll sends 39 = 1 while
    vip.function_states shows the flip cards (always, O-W18-9)."""
    _conn, _pid, handlers, session, _clock = world
    for _ in range(2):
        msg = _red_points(reg, handlers, session)
        assert msg.flags & 1 << 38
        assert _points(msg)[39] == 1.0


def test_red_points_keep_the_money_cat_button_on_every_poll(reg, settings, cfg) -> None:
    """Run 36 row 14: slot 31 = 0 runs removeBtn2(MONEY_CAT)
    (GameToolsBtnPanel.lua:927-934), so on VIP >= 12 the money cat button
    vanished from the second poll on. Every poll sends 31 = 1 exactly while
    vip.function_states shows the money cat (vip_info 20270 > 0, O-W18-8)."""
    _conn, _pid, handlers, session, _clock = _world(settings, cfg, reg, vip=12)
    for _ in range(2):
        msg = _red_points(reg, handlers, session)
        assert msg.flags & 1 << 30
        assert _points(msg)[31] == 1.0


def test_red_points_hide_the_money_cat_below_vip12(reg, world) -> None:
    _conn, _pid, handlers, session, _clock = world
    assert _points(_red_points(reg, handlers, session))[31] == 0.0


def test_red_points_money_cat_follows_the_vip_this_poll_settles(reg, settings, cfg) -> None:
    """vip_xp already at VIP 12 with players.vip still 0: the same poll's
    vip.sync settles VIP 12 and shows 90060, so slot 31 must not remove it."""
    from server.modules import vip
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg)
    conn.execute("UPDATE players SET vip_xp = ? WHERE id = ?", (vip.VIP_EXP[11], pid))
    conn.commit()
    assert _points(_red_points(reg, handlers, session))[31] == 1.0


def test_poll_settles_a_closed_wheel_cycle_and_queues_the_mail(reg, settings, cfg) -> None:
    """Wave 20 C1: the poll settles the wheels first (O-W20-5); a mailed cycle
    queues mail_arrived (ident 7) before the red points."""
    from server.modules import turntable
    conn, pid, handlers, session, clock = _world(settings, cfg, reg, level=72)
    conn.execute("INSERT INTO turntables (player_id, wheel, cycle, score, boxes)"
                 " VALUES (?, 1, '2026-01-05', 3000, 0)", (pid,))
    conn.commit()
    out = _poll(reg, handlers, session)
    assert _frames(out)[:2] == [(5, 2008, 7), (5, 2008, 10)]
    entries = [m["entry"] for m in _mail_rows(conn, pid)]
    assert turntable.WHEELS[1].mail_rank in entries
    assert turntable.WHEELS[1].mail_box in entries
    row = conn.execute("SELECT cycle, score FROM turntables WHERE player_id = ? AND wheel = 1",
                       (pid,)).fetchone()
    assert row["cycle"] != "2026-01-05" and row["score"] == 0


# --- the peak PvP settlement on the city poll (plan B2 Wave 11 B5) ------------------
MAGIC_E = "2026-12-05"                                      # the edition's Saturday
FRI_1200 = datetime(2026, 12, 4, 12, 0).timestamp()         # state 0, sign-up
SAT_1805 = datetime(2026, 12, 5, 18, 5).timestamp()         # state 3, past the 18:00 mail


def _magic_formed(reg, cfg, conn, pid, group_rank=3):
    """A joined row of edition 05-12-2026 whose snapshot was formed at 14:00
    (an empty stand-in: the 18:00 mail reads group_rank only)."""
    from server.modules import magic
    magic.load(reg, conn, cfg, pid, FRI_1200)
    conn.execute("UPDATE magic SET joined = 1, lineup = ? WHERE player_id = ?",
                 (json.dumps([0] * 21), pid))
    conn.execute("INSERT INTO magic_editions (player_id, edition, entrants, groups,"
                 " group_rank) VALUES (?, ?, '[]', '[]', ?)", (pid, MAGIC_E, group_rank))
    conn.commit()


def _poll(reg, handlers, session):
    session.outbox.clear()
    req = reg.message_class("SyncRedPointReq")(angel_count=0)
    assert handlers[(5, 2039)](session, req) is None
    return session.outbox


def _frames(out):
    """(service, cmd, ident); 5_2046 has no ident (None)."""
    return [(s, c, getattr(m, "ident", None)) for s, c, m in out]


# Wave 18 B1: the first poll of a session also announces VIP (ident 1) and the
# activity buttons (5_2046) after the ident-10 red points.
VIP_FRAMES = [(5, 2008, 1), (5, 2046, None)]


def _mail_rows(conn, pid):
    return conn.execute("SELECT * FROM mails WHERE player_id = ? ORDER BY id", (pid,)).fetchall()


def test_poll_settles_the_group_mail_at_1805_for_an_online_player(reg, cfg, world) -> None:
    conn, pid, handlers, session, clock = world
    _magic_formed(reg, cfg, conn, pid)
    clock["now"] = SAT_1805
    out = _poll(reg, handlers, session)
    # group rank 3 -> MAGIC_GROUP_RANK_PRIZE "...,900300|4,..." -> drop 900300 = 360 coins 79
    got = _mail_rows(conn, pid)
    assert [(m["entry"], m["body"]) for m in got] == [(101500, "3")]
    assert json.loads(got[0]["attachments"]) == [[79, 0, 360]]
    assert _frames(out) == [(5, 2008, 7), (5, 2008, 10)] + VIP_FRAMES
    row = conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()
    assert int(row["group_mailed"]) == 1
    clock["now"] = SAT_1805 + 60
    out = _poll(reg, handlers, session)
    assert len(_mail_rows(conn, pid)) == 1
    assert _frames(out) == [(5, 2008, 10)]


def test_poll_of_a_non_joined_player_loads_nothing(reg, world) -> None:
    conn, pid, handlers, session, clock = world
    clock["now"] = SAT_1805
    assert _frames(_poll(reg, handlers, session)) == [(5, 2008, 10)] + VIP_FRAMES
    assert conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone() is None
    assert conn.execute("SELECT * FROM magic_editions").fetchall() == []


def test_poll_load_failure_raises_and_queues_nothing(reg, cfg, world, monkeypatch) -> None:
    """Risk 7, fail loud: a failure after load's first write rolls it back and
    propagates (the dispatcher logs it); that poll sends no red points."""
    from server.modules import mail
    conn, pid, handlers, session, clock = world
    _magic_formed(reg, cfg, conn, pid)
    before = dict(conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone())

    def boom(*a, **k):
        raise RuntimeError("mail down")

    monkeypatch.setattr(mail, "deliver", boom)
    clock["now"] = SAT_1805
    session.outbox.clear()
    req = reg.message_class("SyncRedPointReq")(angel_count=0)
    with pytest.raises(RuntimeError, match="mail down"):
        handlers[(5, 2039)](session, req)
    assert session.outbox == []
    assert dict(conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()) \
        == before
    assert _mail_rows(conn, pid) == []


SAT_1400 = datetime(2026, 12, 5, 14, 0).timestamp()         # state 1, group prep


def test_poll_pushes_153_2026_once_after_a_state_change(reg, world) -> None:
    _conn, _pid, handlers, session, clock = world
    session.data["magic_state"] = 0             # the 153_2001 answer seen at sign-up
    clock["now"] = SAT_1400
    out = _poll(reg, handlers, session)
    assert _frames(out[:3]) == [(5, 2008, 10)] + VIP_FRAMES
    assert [(s, c) for s, c, _m in out[3:]] == [(153, 2026)]
    assert out[3][2].magic_state == 1
    out[3][2].SerializeToString()
    assert session.data["magic_state"] == 1
    clock["now"] = SAT_1400 + 60
    assert [(s, c) for s, c, _m in _poll(reg, handlers, session)] == [(5, 2008)]


def test_poll_without_reference_pushes_no_2026(reg, world) -> None:
    """Run 26a row (e): the login's first 5_2039 leaves before the 153_2001
    answer; no reference yet, so no push the 153_2002 would overwrite."""
    _conn, _pid, handlers, session, clock = world
    clock["now"] = SAT_1400
    assert _frames(_poll(reg, handlers, session)) == [(5, 2008, 10)] + VIP_FRAMES
    assert "magic_state" not in session.data


# --- Wave 18 B1: VIP and the activity buttons on the city poll ---------------------
def test_poll_pushes_vip_and_5_2046_once(reg, world) -> None:
    """Settled 2: 5_2046 must follow QueryMyselfRes, and the city poll always
    comes later; a second poll with nothing changed pushes neither."""
    _conn, _pid, handlers, session, _clock = world
    out = _poll(reg, handlers, session)
    assert _frames(out) == [(5, 2008, 10)] + VIP_FRAMES
    assert list(out[1][2].data) == [0.0, 0.0]                  # vip, vip_xp
    assert [(a.entry, a.show_status) for a in out[2][2].activitys] == [
        (90270, 1), (90060, 0), (10360, 1)]
    out[2][2].SerializeToString()
    assert _frames(_poll(reg, handlers, session)) == [(5, 2008, 10)]


def test_poll_after_spend_pushes_new_vip_xp(reg, settings, cfg) -> None:
    conn, pid, handlers, session, _clock = _world(settings, cfg, reg, diamond=50000)
    _poll(reg, handlers, session)
    db.spend(conn, pid, diamond=20000)
    out = _poll(reg, handlers, session)
    assert _frames(out) == [(5, 2008, 10), (5, 2008, 1)]
    # The spend trigger counted 20,000; VIP 1 needs 18,000, VIP 2 45,000. The
    # buttons are unchanged below VIP 12, so no second 5_2046.
    assert list(out[1][2].data) == [1.0, 20000.0, 1.0]         # vip, vip_xp, paid_user (O-W20-8, B4)
    assert int(_player(conn, pid)["vip"]) == 1


def test_poll_shows_money_cat_at_vip12(reg, settings, cfg) -> None:
    _conn, _pid, handlers, session, _clock = _world(settings, cfg, reg, vip=12)
    out = _poll(reg, handlers, session)
    assert _frames(out) == [(5, 2008, 10)] + VIP_FRAMES
    assert list(out[1][2].data) == [12.0, 0.0]
    assert [(a.entry, a.show_status) for a in out[2][2].activitys] == [
        (90270, 1), (90060, 1), (10360, 1)]


# --- Wave 20 B6: auto-inspire inside the poll's load (O-W20-10) ---------------------
def test_poll_pushes_diamond_after_an_auto_inspire(reg, settings, cfg) -> None:
    from server.modules import magic
    conn, pid, handlers, session, clock = _world(settings, cfg, reg, diamond=31000)
    magic.load(reg, conn, cfg, pid, FRI_1200)
    conn.execute("UPDATE magic SET joined = 1, auto_inspire = 1, lineup = ? WHERE player_id = ?",
                 (json.dumps([0] * 21), pid))
    # a qualified stand-in snapshot: entrant 0 is the player, in the bracket, no round played
    conn.execute("INSERT INTO magic_editions (player_id, edition, entrants, groups, ko,"
                 " group_rank) VALUES (?, ?, ?, '[]', ?, 3)",
                 (pid, MAGIC_E, json.dumps([{"rank": 0}, {"rank": 1000}]),
                  json.dumps({"bracket": [0, 1]})))
    conn.commit()
    clock["now"] = SAT_1805
    out = _poll(reg, handlers, session)
    assert int(_player(conn, pid)["diamond"]) == 1000
    assert conn.execute("SELECT morale FROM magic WHERE player_id = ?",
                        (pid,)).fetchone()[0] == 100
    diamonds = [list(m.data) for s, c, m in out
                if (s, c) == (5, 2008) and m.ident == 1 and len(m.data) == 1]
    assert diamonds == [[1000.0]]


def test_poll_loads_a_previous_entrant_during_sign_up_for_auto_sign_up(
    reg, settings, cfg, monkeypatch
) -> None:
    """vip_info 20280: auto sign-up needs a load while sign-up is open, so the
    poll loads a player of the previous edition then (magic.wants_load),
    and not outside sign-up."""
    from server.modules import magic
    conn, pid, handlers, session, clock = _world(settings, cfg, reg)
    magic.load(reg, conn, cfg, pid, FRI_1200)
    conn.execute("UPDATE magic SET joined = 0, prev_join = 1 WHERE player_id = ?", (pid,))
    conn.commit()
    calls = []
    real = magic.load
    monkeypatch.setattr(magic, "load", lambda *a, **k: calls.append(a[4]) or real(*a, **k))
    clock["now"] = FRI_1200
    _poll(reg, handlers, session)
    assert calls == [FRI_1200]
    clock["now"] = SAT_1805
    _poll(reg, handlers, session)
    assert calls == [FRI_1200]
