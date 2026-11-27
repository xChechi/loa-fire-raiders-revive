"""Star soul: 5_2887 query, 5_2889 unlock, 5_2891 upgrade, 5_2893 reset
(plan B2 Wave 4, task B9; O-W4-16)."""

import logging
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, grant_item
from server.modules import signet, starsoul
from server.modules.notify import IDENT_HERO
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
HERO = 100000                        # quality 40 in the fixture
LOW_HERO = 101000                    # quality 30: not listed
STONE = 2700                         # STAR_SOUL_ITEM_ID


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=5000)
    conn.execute("UPDATE players SET level = 70 WHERE id = ?", (pid,))
    conn.commit()
    hero_id = grant_hero(conn, pid, HERO, 40, star=3, level=70)
    grant_hero(conn, pid, LOW_HERO, 30, star=1, level=10)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, hero_id, session


def _h(reg, settings, conn, cfg):
    return starsoul.handlers(reg, settings, conn, cfg)


def _stones(conn, pid) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, STONE)
    ).fetchone()
    return int(row["amount"]) if row else 0


def _set(conn, pid, idx, unlocked, level, hero=HERO) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO star_souls (player_id, hero, idx, unlocked, level)"
        " VALUES (?, ?, ?, ?, ?)", (pid, hero, idx, unlocked, level),
    )
    conn.commit()


def _souls(conn, pid, hero=HERO):
    return starsoul.souls_of(conn, pid, hero)


def _unlock(reg, h, session, idx):
    return h[(5, 2889)](session, reg.message_class("StarSoulUnlockReq")(
        hero_entry=HERO, star_idx=idx))


def _upgrade(reg, h, session, idx):
    return h[(5, 2891)](session, reg.message_class("StarSoulUpgradeReq")(
        hero_entry=HERO, star_idx=idx))


def _hero_notes(reg, session):
    cls = reg.message_class("ClientNotification")
    out = []
    for service, cmd, msg in session.outbox:
        if (service, cmd) != (5, 2008):
            continue
        if not isinstance(msg, cls):
            msg = cls.FromString(msg)
        if msg.ident == IDENT_HERO:
            out.append(msg)
    return out


def test_query_lists_quality40_heroes(reg, settings, cfg, world) -> None:
    conn, pid, _hero_id, session = world
    res = _h(reg, settings, conn, cfg)[(5, 2887)](
        session, reg.message_class("QueryStarSoulReq")())
    assert [h.hero_entry for h in res.hero_star_soul] == [HERO]
    one = res.hero_star_soul[0]
    assert one.reset_times == 0 and one.which_line == 0
    assert [s.idx for s in one.star_soul] == list(range(7))
    assert [s.is_unlocked for s in one.star_soul] == [1, 0, 0, 0, 0, 0, 0]
    assert all(s.level == 1 for s in one.star_soul)
    # first sight writes nothing
    assert conn.execute("SELECT count(*) FROM star_souls").fetchone()[0] == 0
    res.SerializeToString()


def test_unlock_needs_previous_level5(reg, settings, cfg, world, caplog) -> None:
    conn, pid, _hero_id, session = world
    grant_item(conn, pid, STONE, 100)
    h = _h(reg, settings, conn, cfg)
    _set(conn, pid, 0, 1, 4)
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _unlock(reg, h, session, 1)
    assert "338158" in caplog.text
    assert _souls(conn, pid)[1] == (0, 1) and _stones(conn, pid) == 100
    _set(conn, pid, 0, 1, 5)
    res = _unlock(reg, h, session, 1)
    assert _souls(conn, pid)[1] == (1, 1)
    assert _stones(conn, pid) == 90                  # STAR_SOUL_UNLOCK_COST 10
    # idx 3 needs idx 1 (not idx 2) at level 5
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _unlock(reg, h, session, 3)
    assert "338158" in caplog.text and _souls(conn, pid)[3] == (0, 1)
    _set(conn, pid, 1, 1, 5)
    _unlock(reg, h, session, 3)
    assert _souls(conn, pid)[3] == (1, 1) and _stones(conn, pid) == 80
    assert _hero_notes(reg, session)[-1].refer == HERO
    res.SerializeToString()


def test_choosing_line1_locks_line2(reg, settings, cfg, world, caplog) -> None:
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 100)
    _set(conn, pid, 0, 1, 5)
    h = _h(reg, settings, conn, cfg)
    _unlock(reg, h, session, 1)
    row = conn.execute("SELECT star_soul_line FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    assert int(row["star_soul_line"]) == 1
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _unlock(reg, h, session, 2)
    assert "338155" in caplog.text
    assert _souls(conn, pid)[2] == (0, 1) and _stones(conn, pid) == 90
    res = h[(5, 2887)](session, reg.message_class("QueryStarSoulReq")())
    assert res.hero_star_soul[0].which_line == 1


def test_upgrade_costs_row_cost(reg, settings, cfg, world, caplog) -> None:
    conn, pid, _hero_id, session = world
    h = _h(reg, settings, conn, cfg)
    grant_item(conn, pid, STONE, 2)
    _upgrade(reg, h, session, 0)
    # level 1 -> 2 pays star_soul_info(0, 1).cost = 2
    assert int(cfg.star_soul(0, 1)["cost"]) == 2
    assert _souls(conn, pid)[0] == (1, 2) and _stones(conn, pid) == 0
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _upgrade(reg, h, session, 0)
    assert "327942" in caplog.text and _souls(conn, pid)[0] == (1, 2)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _upgrade(reg, h, session, 1)
    assert "338156" in caplog.text
    caplog.clear()
    _set(conn, pid, 0, 1, 20)
    grant_item(conn, pid, STONE, 100)
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _upgrade(reg, h, session, 0)
    assert "338153" in caplog.text
    assert _souls(conn, pid)[0] == (1, 20) and _stones(conn, pid) == 100


def test_reset_refunds_stones(reg, settings, cfg, world, caplog) -> None:
    conn, pid, hero_id, session = world
    h = _h(reg, settings, conn, cfg)
    reset_req = reg.message_class("StarSoulHeroResetReq")(hero_entry=HERO)
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        res = h[(5, 2893)](session, reset_req)
    assert "338157" in caplog.text and res.amount == 0
    # idx 0 at 6 (5 steps), line 1: idx 1 unlocked (10) at 3 (2 steps)
    _set(conn, pid, 0, 1, 6)
    _set(conn, pid, 1, 1, 3)
    conn.execute("UPDATE heroes SET star_soul_line = 1 WHERE id = ?", (hero_id,))
    conn.commit()
    want = (sum(int(cfg.star_soul(0, lv)["cost"]) for lv in range(1, 6))
            + 10 + sum(int(cfg.star_soul(1, lv)["cost"]) for lv in range(1, 3)))
    res = h[(5, 2893)](session, reset_req)
    assert res.amount == want and _stones(conn, pid) == want
    assert _souls(conn, pid) == [(1, 1)] + [(0, 1)] * 6
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    assert int(row["star_soul_line"]) == 0 and int(row["star_soul_resets"]) == 1
    diamonds = lambda: int(conn.execute(
        "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()["diamond"])
    assert diamonds() == 5000                         # the first reset is free (h20027)
    # second reset: getCostNum("1000|2,2000|2,5000|99", 0) = 1000
    _set(conn, pid, 0, 1, 2)
    res = h[(5, 2893)](session, reset_req)
    assert diamonds() == 4000 and res.amount == int(cfg.star_soul(0, 1)["cost"])
    # resets 4 and 5 cost 2000, then 5000
    assert starsoul.shop.refresh_cost("1000|2,2000|2,5000|99", 2) == 2000
    assert starsoul.shop.refresh_cost("1000|2,2000|2,5000|99", 4) == 5000
    conn.execute("UPDATE players SET diamond = 999 WHERE id = ?", (pid,))
    conn.commit()
    _set(conn, pid, 0, 1, 2)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        res = h[(5, 2893)](session, reset_req)
    assert "327938" in caplog.text and res.amount == 0
    assert _souls(conn, pid)[0] == (1, 2) and diamonds() == 999
    res.SerializeToString()


def test_bonus_ratio_on_base_unit(reg, settings, cfg, world) -> None:
    conn, pid, hero_id, _session = world
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    base = signet.base_unit(cfg, row)
    # idx 0 at level 1: 生命 +10 % of base max_hp; nothing else yet
    got = starsoul.bonus(conn, cfg, row)
    assert got == pytest.approx({"max_hp": 0.1 * base["max_hp"]})
    # idx 1 (攻击力, property_id 9) level 2: 0.06 on power and magic;
    # idx 3 (property_id 150, a buff) adds nothing
    _set(conn, pid, 0, 1, 20)
    _set(conn, pid, 1, 1, 2)
    _set(conn, pid, 3, 1, 5)
    got = starsoul.bonus(conn, cfg, row)
    assert got == pytest.approx({
        "max_hp": 0.53 * base["max_hp"],
        "power": 0.06 * base["power"],
        "magic": 0.06 * base["magic"],
    })
    # a locked soul counts for nothing
    _set(conn, pid, 2, 0, 9)
    assert starsoul.bonus(conn, cfg, row) == pytest.approx(got)


def test_bonus_needs_level70_and_quality40(reg, settings, cfg, world) -> None:
    conn, pid, hero_id, _session = world
    low = conn.execute(
        "SELECT * FROM heroes WHERE player_id = ? AND entry = ?", (pid, LOW_HERO)).fetchone()
    assert starsoul.bonus(conn, cfg, low) == {}       # quality 30 at level 70
    conn.execute("UPDATE players SET level = 69 WHERE id = ?", (pid,))
    conn.commit()
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    assert starsoul.bonus(conn, cfg, row) == {}       # quality 40 at level 69


def test_below_level70_changes_nothing(reg, settings, cfg, world, caplog) -> None:
    conn, pid, _hero_id, session = world
    conn.execute("UPDATE players SET level = 69 WHERE id = ?", (pid,))
    conn.commit()
    grant_item(conn, pid, STONE, 10)
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _upgrade(reg, _h(reg, settings, conn, cfg), session, 0)
    assert "327957" in caplog.text
    assert _souls(conn, pid)[0] == (1, 1) and _stones(conn, pid) == 10


def test_no_player_is_refused_not_raised(reg, settings, cfg, caplog) -> None:
    conn = connect(settings.db_path)              # no player row at all
    h = _h(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    res = h[(5, 2887)](session, reg.message_class("QueryStarSoulReq")())
    assert len(res.hero_star_soul) == 0
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        _unlock(reg, h, session, 1)
        _upgrade(reg, h, session, 0)
        res = h[(5, 2893)](session, reg.message_class("StarSoulHeroResetReq")(hero_entry=HERO))
    assert caplog.text.count("327941") == 3 and res.amount == 0


def test_low_quality_hero_gets_the_quality_code(reg, settings, cfg, world, caplog) -> None:
    conn, pid, _hero_id, session = world
    grant_item(conn, pid, STONE, 10)
    h = _h(reg, settings, conn, cfg)
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        h[(5, 2891)](session, reg.message_class("StarSoulUpgradeReq")(
            hero_entry=LOW_HERO, star_idx=0))
    assert "338017" in caplog.text and "327941" not in caplog.text
    assert _souls(conn, pid, LOW_HERO)[0] == (1, 1) and _stones(conn, pid) == 10
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.starsoul"):
        h[(5, 2891)](session, reg.message_class("StarSoulUpgradeReq")(
            hero_entry=999999, star_idx=0))
    assert "327941" in caplog.text and "338017" not in caplog.text
