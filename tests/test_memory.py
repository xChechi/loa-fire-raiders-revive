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
