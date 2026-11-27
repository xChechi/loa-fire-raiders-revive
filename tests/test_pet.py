"""Divine beasts (plan B2 Wave 4, task B10; O-W4-15).

Beast 1000 暗影恶狼: activation 30 x soul stone 8010000; star 0 -> 1 costs
20 x 8010000 + 120 x 3000 神兽升星石; star 5 is max_star (no star-6 row).
pet_upgrade_info (1000, 0) adds attr 9 +400, 8 +250, 1 +2500."""

from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero
from server.modules import notify, pet
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
WOLF = 1000             # pet_info.model 1000, 暗影恶狼
WOLF_STONE = 8010000    # 灵魂石（暗影恶狼）
STAR_STONE = 3000       # 神兽升星石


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1_000_000, diamond=0)
    conn.execute("UPDATE players SET level = 72 WHERE id = ?", (pid,))
    conn.commit()
    handlers = pet.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _give(conn, pid, entry, amount):
    conn.execute(
        "INSERT INTO items (player_id, entry, amount) VALUES (?, ?, ?)"
        " ON CONFLICT(player_id, entry) DO UPDATE SET amount = amount + ?",
        (pid, entry, amount, amount),
    )
    conn.commit()


def _have(conn, pid, entry) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, entry)
    ).fetchone()
    return int(row["amount"]) if row else 0


def _pets(conn, pid) -> dict[int, int]:
    return {int(r["entry"]): int(r["star"]) for r in conn.execute(
        "SELECT entry, star FROM pets WHERE player_id = ?", (pid,))}


def _queued(session, service, cmd):
    return [m for (s, c, m) in session.outbox if (s, c) == (service, cmd)]


def _activate(handlers, session, reg, entry):
    return handlers[(5, 2939)](session, reg.message_class("PetNewReq")(entry=entry))


def _upgrade(handlers, session, reg, entry):
    return handlers[(5, 2941)](session, reg.message_class("PetUpgradeReq")(entry=entry))


def test_activate_costs_30_stones(world, reg):
    conn, pid, handlers, session = world
    _give(conn, pid, WOLF_STONE, 35)
    res = _activate(handlers, session, reg, WOLF)
    assert res.DESCRIPTOR.name == "PetNewRes"
    assert _pets(conn, pid) == {WOLF: 0}
    assert _have(conn, pid, WOLF_STONE) == 5
    assert _queued(session, 5, 2008)               # the inventory notify


def test_activate_short_of_stones_changes_nothing(world, reg, caplog):
    conn, pid, handlers, session = world
    _give(conn, pid, WOLF_STONE, 29)
    with caplog.at_level("WARNING", logger="loa.pet"):
        _activate(handlers, session, reg, WOLF)
    assert _pets(conn, pid) == {}
    assert _have(conn, pid, WOLF_STONE) == 29
    assert "327942" in caplog.text


def test_activate_twice_refused_338167(world, reg, caplog):
    conn, pid, handlers, session = world
    _give(conn, pid, WOLF_STONE, 60)
    _activate(handlers, session, reg, WOLF)
    with caplog.at_level("WARNING", logger="loa.pet"):
        _activate(handlers, session, reg, WOLF)
    assert _pets(conn, pid) == {WOLF: 0}
    assert _have(conn, pid, WOLF_STONE) == 30       # paid once
    assert "338167" in caplog.text


def test_upgrade_star0_costs_both_items(world, reg):
    conn, pid, handlers, session = world
    _give(conn, pid, WOLF_STONE, 30 + 25)
    _give(conn, pid, STAR_STONE, 130)
    _activate(handlers, session, reg, WOLF)
    res = _upgrade(handlers, session, reg, WOLF)
    assert (res.pet.entry, res.pet.star) == (WOLF, 1)
    assert _pets(conn, pid) == {WOLF: 1}
    assert _have(conn, pid, WOLF_STONE) == 5
    assert _have(conn, pid, STAR_STONE) == 10


def test_upgrade_short_of_one_item_changes_nothing(world, reg, caplog):
    conn, pid, handlers, session = world
    _give(conn, pid, WOLF_STONE, 30 + 20)
    _give(conn, pid, STAR_STONE, 119)
    _activate(handlers, session, reg, WOLF)
    with caplog.at_level("WARNING", logger="loa.pet"):
        res = _upgrade(handlers, session, reg, WOLF)
    assert (res.pet.entry, res.pet.star) == (WOLF, 0)   # the current state
    assert _have(conn, pid, WOLF_STONE) == 20
    assert _have(conn, pid, STAR_STONE) == 119
    assert "327942" in caplog.text


def test_max_star_refused_338168(world, reg, caplog):
    conn, pid, handlers, session = world
    conn.execute("INSERT INTO pets (player_id, entry, star) VALUES (?, ?, 5)", (pid, WOLF))
    conn.commit()
    _give(conn, pid, WOLF_STONE, 1000)
    _give(conn, pid, STAR_STONE, 1000)
    with caplog.at_level("WARNING", logger="loa.pet"):
        res = _upgrade(handlers, session, reg, WOLF)
    assert (res.pet.entry, res.pet.star) == (WOLF, 5)
    assert _pets(conn, pid) == {WOLF: 5}
    assert _have(conn, pid, WOLF_STONE) == 1000
    assert "338168" in caplog.text


def test_upgrade_unowned_answers_no_pet(world, reg):
    conn, pid, handlers, session = world
    _give(conn, pid, WOLF_STONE, 1000)
    _give(conn, pid, STAR_STONE, 1000)
    res = _upgrade(handlers, session, reg, WOLF)
    assert not res.HasField("pet")
    assert _pets(conn, pid) == {}


def test_locked_below_level_72(world, reg, caplog):
    conn, pid, handlers, session = world
    conn.execute("UPDATE players SET level = 71 WHERE id = ?", (pid,))
    conn.commit()
    _give(conn, pid, WOLF_STONE, 30)
    with caplog.at_level("WARNING", logger="loa.pet"):
        _activate(handlers, session, reg, WOLF)
    assert _pets(conn, pid) == {}
    assert "327957" in caplog.text


def test_bonus_applies_to_every_hero(world, cfg):
    conn, pid, _handlers, _session = world
    assert pet.bonus(conn, cfg, {"player_id": pid, "entry": 100000}) == {}
    conn.executemany(
        "INSERT INTO pets (player_id, entry, star) VALUES (?, ?, ?)",
        [(pid, 1000, 0), (pid, 2000, 1)],
    )
    conn.commit()
    # (1000, 0): 9 +400, 8 +250, 1 +2500; (2000, 1): 9 +480, 8 +300, 1 +3000.
    want = {
        "power": 880.0, "magic": 880.0, "defence": 550.0, "magic_defence": 550.0,
        "max_hp": 5500.0,
    }
    for entry in (100000, 101000):
        assert pet.bonus(conn, cfg, {"player_id": pid, "entry": entry}) == want
    assert set(want) <= set(notify.BASE_UNIT)


def test_activate_and_upgrade_push_every_hero(world, reg):
    conn, pid, handlers, session = world
    grant_hero(conn, pid, 100000, 10, star=1, level=10)
    grant_hero(conn, pid, 101000, 10, star=1, level=10)
    _give(conn, pid, WOLF_STONE, 50)
    _give(conn, pid, STAR_STONE, 120)

    def pushed():
        out = {int(m.refer) for m in _queued(session, 5, 2008) if m.ident == notify.IDENT_HERO}
        session.outbox.clear()
        return out

    _activate(handlers, session, reg, WOLF)
    assert pushed() == {100000, 101000}
    _upgrade(handlers, session, reg, WOLF)
    assert pushed() == {100000, 101000}


def test_no_player_is_refused_not_raised(reg, settings, cfg, caplog) -> None:
    import logging
    conn = connect(settings.db_path)              # no player row at all
    handlers = pet.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    with caplog.at_level(logging.WARNING, logger="loa.pet"):
        new = handlers[(5, 2939)](session, reg.message_class("PetNewReq")(entry=WOLF))
        up = handlers[(5, 2941)](session, reg.message_class("PetUpgradeReq")(entry=WOLF))
    assert caplog.text.count("327957") == 2
    new.SerializeToString()
    assert not up.HasField("pet")
    up.SerializeToString()
