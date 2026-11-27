"""Divinity (神格, 5_2823, 5_2825), plan B2 Wave 4, task B6 (O-W4-14).

hero_godhood_info (opened, keyed (idx, level, star); id is NULL on all
2,430 rows): (0, 0, 0) costs 6000 gold + 10 of item 2300 and shows
property0..3 = 1/1/1/1 on ids 1/3/5/9, special 0/0 on ids 11/14;
(0, 0, 8) costs 8000 + 18; (0, 19, 8), the last row of godhead 0, shows
11/1/1/2 and special 1/1; (1, 0, 0) shows 4/1/1/1 on ids 1/3/5/9, special
0/0 on ids 10/14. HERO_GODHOOD_UNLOCK_LEVEL is 20|30|40|50|60|70.
"""

import logging
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, grant_item
from server.modules import godhood
from server.modules.notify import HERO_FIELDS, IDENT_HERO, IDENT_ITEM, flags_for
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
KNIGHT = 100000
OTHER = 101000
STONE = 2300
LOG = "loa.godhood"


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=100000, diamond=0)
    conn.execute("UPDATE players SET level = 66 WHERE id = ?", (pid,))
    conn.commit()
    hid = grant_hero(conn, pid, KNIGHT, 41, star=5, level=60)
    handlers = godhood.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, hid, handlers, session


def _set(conn, pid, idx, level, star, hero=KNIGHT) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO godhood (player_id, hero, idx, level, star)"
        " VALUES (?, ?, ?, ?, ?)", (pid, hero, idx, level, star),
    )
    conn.commit()


def _state(conn, pid, idx, hero=KNIGHT):
    row = conn.execute(
        "SELECT level, star FROM godhood WHERE player_id = ? AND hero = ? AND idx = ?",
        (pid, hero, idx),
    ).fetchone()
    return (0, 0) if row is None else (int(row["level"]), int(row["star"]))


def _gold(conn, pid) -> int:
    return int(conn.execute("SELECT gold FROM players WHERE id = ?", (pid,)).fetchone()["gold"])


def _stones(conn, pid) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, STONE)
    ).fetchone()
    return int(row["amount"]) if row else 0


def _hero_row(conn, hid):
    return conn.execute("SELECT * FROM heroes WHERE id = ?", (hid,)).fetchone()


def _up(reg, handlers, session, idx, query=1, entry=KNIGHT):
    req = reg.message_class("HeroGodhoodUpgradeReq")(entry=entry, idx=idx, query=query)
    res = handlers[(5, 2825)](session, req)
    res.SerializeToString()
    return res


def _notes(reg, session, ident):
    cls = reg.message_class("ClientNotification")
    out = []
    for service, cmd, msg in session.outbox:
        if (service, cmd) != (5, 2008):
            continue
        if not isinstance(msg, cls):
            msg = cls.FromString(msg)
        if msg.ident == ident:
            out.append(msg)
    return out


def test_query_lists_owned_heroes(reg, cfg, world) -> None:
    conn, pid, hid, handlers, session = world
    grant_hero(conn, pid, OTHER, 41, star=5, level=60)
    _set(conn, pid, 0, 3, 2, hero=OTHER)
    res = handlers[(5, 2823)](session, reg.message_class("HeroGodhoodQueryReq")())
    res.SerializeToString()
    assert [h.entry for h in res.heroes] == [KNIGHT, OTHER]
    for hero in res.heroes:
        assert [g.idx for g in hero.hero_godhood] == [0, 1, 2, 3, 4, 5]
        assert hero.ability > 0
    first = res.heroes[0].hero_godhood[0]
    assert (first.level, first.star) == (0, 0)
    assert (first.property0, first.property1, first.property2, first.property3) == (1, 1, 1, 1)
    row = cfg.hero_godhood(0, 3, 2)
    other = res.heroes[1].hero_godhood[0]
    assert (other.level, other.star) == (3, 2)
    assert other.property0 == pytest.approx(float(row["property0"]))
    # godhead 1 is locked (godhead 0 below 20): no stats shown
    locked = res.heroes[0].hero_godhood[1]
    assert (locked.level, locked.star, locked.property0) == (0, 0, 0)


def test_query_below_66_answers_with_warning(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    conn.execute("UPDATE players SET level = 65 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger=LOG):
        res = handlers[(5, 2823)](session, reg.message_class("HeroGodhoodQueryReq")())
    assert "327957" in caplog.text
    assert [h.entry for h in res.heroes] == [KNIGHT]


def test_step_costs_6000_gold_10_stones(reg, world) -> None:
    conn, pid, hid, handlers, session = world
    grant_item(conn, pid, STONE, 25)
    res = _up(reg, handlers, session, 0)
    assert _gold(conn, pid) == 100000 - 6000
    assert _stones(conn, pid) == 15
    assert _state(conn, pid, 0) == (0, 1)
    assert res.hero.entry == KNIGHT
    assert [g.idx for g in res.hero.hero_godhood] == [0, 1, 2, 3, 4, 5]
    assert (res.hero.hero_godhood[0].level, res.hero.hero_godhood[0].star) == (0, 1)
    # the stones, the gold and the hero are pushed
    [items] = _notes(reg, session, IDENT_ITEM)
    assert list(items.data) == [STONE, 15]
    notes = _notes(reg, session, IDENT_HERO)
    assert notes and notes[-1].refer == KNIGHT
    want = flags_for(["ability", "max_hp"], HERO_FIELDS)
    assert notes[-1].flags & want == want


def test_star8_then_level_step(reg, world) -> None:
    conn, pid, hid, handlers, session = world
    _set(conn, pid, 0, 0, 8)
    grant_item(conn, pid, STONE, 18)
    res = _up(reg, handlers, session, 0)
    assert _state(conn, pid, 0) == (1, 0)
    assert _gold(conn, pid) == 100000 - 8000 and _stones(conn, pid) == 0
    assert (res.hero.hero_godhood[0].level, res.hero.hero_godhood[0].star) == (1, 0)


def test_godhead1_locked_until_godhead0_level20(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    grant_item(conn, pid, STONE, 1000)
    _set(conn, pid, 0, 19, 8)
    with caplog.at_level(logging.WARNING, logger=LOG):
        res = _up(reg, handlers, session, 1)
    assert "327963" in caplog.text
    assert _state(conn, pid, 1) == (0, 0) and _stones(conn, pid) == 1000
    assert res.hero.entry == KNIGHT
    # the last step of godhead 0 reaches its cap of 20 and opens godhead 1
    _up(reg, handlers, session, 0)
    assert _state(conn, pid, 0) == (20, 0)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=LOG):
        _up(reg, handlers, session, 0)
    assert "328962" in caplog.text
    assert _state(conn, pid, 0) == (20, 0)
    _up(reg, handlers, session, 1)
    assert _state(conn, pid, 1) == (0, 1)


def test_one_key_stops_on_shortfall(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    grant_item(conn, pid, STONE, 35)            # (0,0,0..2) cost 10 each, 5 left
    res = _up(reg, handlers, session, 0, query=2)
    assert _state(conn, pid, 0) == (0, 3)
    assert _stones(conn, pid) == 5 and _gold(conn, pid) == 100000 - 3 * 6000
    assert res.hero.hero_godhood[0].star == 3
    # nothing left for a step: unchanged, with the code
    with caplog.at_level(logging.WARNING, logger=LOG):
        _up(reg, handlers, session, 0, query=2)
    assert "327942" in caplog.text and _state(conn, pid, 0) == (0, 3)


def test_one_key_short_gold_refused_327937(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    conn.execute("UPDATE players SET gold = 5999 WHERE id = ?", (pid,))
    conn.commit()
    grant_item(conn, pid, STONE, 100)
    with caplog.at_level(logging.WARNING, logger=LOG):
        _up(reg, handlers, session, 0, query=2)
    assert "327937" in caplog.text
    assert _state(conn, pid, 0) == (0, 0) and _stones(conn, pid) == 100
    assert _gold(conn, pid) == 5999


def test_one_key_stops_after_the_level_step(reg, world) -> None:
    conn, pid, hid, handlers, session = world
    _set(conn, pid, 0, 0, 6)
    grant_item(conn, pid, STONE, 1000)
    _up(reg, handlers, session, 0, query=2)
    # (0,0,6) 14 + (0,0,7) 14 + (0,0,8) 18 stones; 6000 + 6000 + 8000 gold
    assert _state(conn, pid, 0) == (1, 0)
    assert _stones(conn, pid) == 1000 - 46
    assert _gold(conn, pid) == 100000 - 20000


def test_refusals_change_nothing(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    grant_item(conn, pid, STONE, 100)
    with caplog.at_level(logging.WARNING, logger=LOG):
        res = _up(reg, handlers, session, 0, entry=999999)
    assert "327941" in caplog.text and res.hero.entry == 999999
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=LOG):
        _up(reg, handlers, session, 6)
    assert "331023" in caplog.text
    caplog.clear()
    conn.execute("UPDATE players SET level = 65 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger=LOG):
        _up(reg, handlers, session, 0)
    assert "327957" in caplog.text
    assert _state(conn, pid, 0) == (0, 0) and _stones(conn, pid) == 100
    assert _gold(conn, pid) == 100000
    assert _notes(reg, session, IDENT_HERO) == []


def test_bonus_reads_current_row(cfg, world) -> None:
    conn, pid, hid, handlers, session = world
    row = _hero_row(conn, hid)
    # godhead 0 at (0, 0, 0): 1 each on max_hp, defence, magic_defence, power+magic
    assert godhood.bonus(conn, cfg, row) == {
        "max_hp": 1.0, "defence": 1.0, "magic_defence": 1.0, "power": 1.0, "magic": 1.0,
    }
    # godhead 0 at its cap (20, 0) keeps its last row (0, 19, 8): 11/1/1/2 +
    # special 1 on 11 duck_base and 1 on 14 block_base; godhead 1 at (0, 0)
    # is open: (1, 0, 0) 4/1/1/1; godhead 2 stays locked.
    _set(conn, pid, 0, 20, 0)
    _set(conn, pid, 2, 5, 5)
    assert godhood.bonus(conn, cfg, row) == {
        "max_hp": 15.0, "defence": 2.0, "magic_defence": 2.0, "power": 3.0, "magic": 3.0,
        "duck_base": 1.0, "block_base": 1.0,
    }
    # below level 66 the function is closed: no stats
    conn.execute("UPDATE players SET level = 65 WHERE id = ?", (pid,))
    conn.commit()
    assert godhood.bonus(conn, cfg, row) == {}
