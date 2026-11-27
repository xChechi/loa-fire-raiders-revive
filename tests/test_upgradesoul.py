"""5_2883 UpgradeSoulReq (升灵), plan B2 Wave 4, task B1.

upgrade_soul_info (opened): row 1 (1, 0) costs 1 soul stone, 0 of item 2600
and adds 1000 of property 1 (max_hp); row 2 (1, 1) 100 of 9 (power + magic);
row 3 (1, 2) 100 of 3 (defence); row 9 (1, 8) costs 2 stones + 5 of 2600;
row 10 (1, 9) 2 stones + 10 of 2600 and is the last level of idx 1; row 101
(5, 30) is all zeros, the top. Hero 100000's soul stone (hero_info.item) is
item 100000.
"""

import logging
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, grant_item
from server.modules import notify, upgradesoul
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
KNIGHT = 100000
STONE = 100000          # hero_info.item of 100000
SOUL_ITEM = 2600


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=100000, diamond=1000)
    hid = grant_hero(conn, pid, KNIGHT, 41, star=5, level=40)
    handlers = upgradesoul.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, hid, handlers, session


def _set(conn, hid, idx, level) -> None:
    conn.execute("UPDATE heroes SET upgrade_soul_idx = ?, upgrade_soul_level = ? WHERE id = ?",
                 (idx, level, hid))
    conn.commit()


def _soul(conn, hid) -> tuple[int, int]:
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hid,)).fetchone()
    return int(row["upgrade_soul_idx"]), int(row["upgrade_soul_level"])


def _amount(conn, pid, entry) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, entry)
    ).fetchone()
    return int(row["amount"]) if row else 0


def _upgrade(reg, handlers, session, entry=KNIGHT):
    req = reg.message_class("UpgradeSoulReq")(hero_entry=entry)
    res = handlers[(5, 2883)](session, req)
    res.SerializeToString()
    return res


def _hero_notes(session) -> list[dict]:
    out = []
    for _s, cmd, m in session.outbox:
        if cmd == 2008 and m.ident == notify.IDENT_HERO:
            names = [n for i, n in enumerate(notify.HERO_FIELDS) if m.flags >> i & 1]
            out.append(dict(zip(names, m.data)))
    return out


def test_first_step_costs_one_stone_and_moves_to_level1(reg, world) -> None:
    conn, pid, hid, handlers, session = world
    assert _soul(conn, hid) == (1, 0)          # O-W4-17: the column defaults
    grant_item(conn, pid, STONE, 1)
    res = _upgrade(reg, handlers, session)
    assert (res.soul_idx, res.soul_level) == (1, 1)
    assert _soul(conn, hid) == (1, 1)
    assert _amount(conn, pid, STONE) == 0
    notes = _hero_notes(session)
    assert notes and notes[-1]["upgrade_soul_idx"] == 1
    assert notes[-1]["upgrade_soul_level"] == 1
    assert "ability" in notes[-1] and "max_hp" in notes[-1]


def test_step_charges_item_2600(reg, world) -> None:
    conn, pid, hid, handlers, session = world
    _set(conn, hid, 1, 8)                      # row 9: 2 stones + 5 of 2600
    grant_item(conn, pid, STONE, 4)
    grant_item(conn, pid, SOUL_ITEM, 15)
    res = _upgrade(reg, handlers, session)
    assert (res.soul_idx, res.soul_level) == (1, 9)
    assert (_amount(conn, pid, STONE), _amount(conn, pid, SOUL_ITEM)) == (2, 10)
    res = _upgrade(reg, handlers, session)     # row 10: 2 + 10, then idx 2 begins
    assert (res.soul_idx, res.soul_level) == (2, 0)
    assert (_amount(conn, pid, STONE), _amount(conn, pid, SOUL_ITEM)) == (0, 0)
    assert _soul(conn, hid) == (2, 0)


def test_short_stones_answer_unchanged(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    _set(conn, hid, 1, 8)
    grant_item(conn, pid, STONE, 1)            # needs 2
    grant_item(conn, pid, SOUL_ITEM, 5)
    with caplog.at_level(logging.WARNING, logger="loa.upgradesoul"):
        res = _upgrade(reg, handlers, session)
    assert (res.soul_idx, res.soul_level) == (1, 8)
    assert _soul(conn, hid) == (1, 8)
    assert (_amount(conn, pid, STONE), _amount(conn, pid, SOUL_ITEM)) == (1, 5)
    assert "327942" in caplog.text
    assert not session.outbox
    grant_item(conn, pid, STONE, 1)            # stones now enough, 2600 short
    conn.execute("DELETE FROM items WHERE player_id = ? AND entry = ?", (pid, SOUL_ITEM))
    conn.commit()
    res = _upgrade(reg, handlers, session)
    assert (res.soul_idx, res.soul_level) == (1, 8)
    assert _amount(conn, pid, STONE) == 2


def test_last_row_refused_338152(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    _set(conn, hid, 5, 30)
    grant_item(conn, pid, STONE, 50)
    grant_item(conn, pid, SOUL_ITEM, 50)
    with caplog.at_level(logging.WARNING, logger="loa.upgradesoul"):
        res = _upgrade(reg, handlers, session)
    assert (res.soul_idx, res.soul_level) == (5, 30)
    assert "338152" in caplog.text
    assert (_amount(conn, pid, STONE), _amount(conn, pid, SOUL_ITEM)) == (50, 50)
    assert not session.outbox


def test_unknown_hero_refused_327941(reg, world, caplog) -> None:
    conn, pid, hid, handlers, session = world
    with caplog.at_level(logging.WARNING, logger="loa.upgradesoul"):
        res = _upgrade(reg, handlers, session, entry=999999)
    assert (res.soul_idx, res.soul_level) == (0, 0)
    assert "327941" in caplog.text


def test_bonus_sums_bought_rows(cfg, world) -> None:
    conn, pid, hid, handlers, session = world

    def hero_row():
        return conn.execute("SELECT * FROM heroes WHERE id = ?", (hid,)).fetchone()

    assert upgradesoul.bonus(conn, cfg, hero_row()) == {}
    _set(conn, hid, 1, 3)                      # rows 1-3 bought
    assert upgradesoul.bonus(conn, cfg, hero_row()) == {
        "max_hp": 1000.0, "power": 100.0, "magic": 100.0, "defence": 100.0,
    }
    _set(conn, hid, 5, 30)                     # every row bought
    want: dict[str, float] = {}
    for row in cfg.upgrade_souls()[:100]:
        for field in upgradesoul.ATTR_FIELDS.get(int(row["property_id"]), ()):
            want[field] = want.get(field, 0.0) + float(row["property"])
    assert upgradesoul.bonus(conn, cfg, hero_row()) == pytest.approx(want)
    assert want["max_hp"] > 1000
