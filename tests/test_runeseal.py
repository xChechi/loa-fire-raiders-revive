"""Rune engraving: 5_2841 HeroRuneDevelopQueryUpgradeReq (plan B2 Wave 4,
task B8; O-W4-10)."""

import logging
import random
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, grant_item
from server.modules import runeseal
from server.modules.notify import HERO_FIELDS, IDENT_HERO, flags_for
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
HERO = 100000
STONE = runeseal.STONE_ITEM


class FixedRng(random.Random):
    """randint always gives `gain`; random() gives the rolls in turn, then
    repeats the last one."""

    def __init__(self, gain: int, *rolls: float) -> None:
        super().__init__(0)
        self._gain, self._rolls = gain, list(rolls) or [0.99]

    def randint(self, a, b):
        assert a <= self._gain <= b
        return self._gain

    def random(self):
        return self._rolls.pop(0) if len(self._rolls) > 1 else self._rolls[0]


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=5000, diamond=0)
    conn.execute("UPDATE players SET level = 68 WHERE id = ?", (pid,))
    conn.commit()
    hero_id = grant_hero(conn, pid, HERO, 10, star=1, level=30)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, hero_id, session


def _send(reg, settings, conn, cfg, session, rng, op: int):
    handlers = runeseal.handlers(reg, settings, conn, cfg, rng=rng)
    req = reg.message_class("HeroRuneDevelopQueryUpgradeReq")(hero=HERO, op=op)
    res = handlers[(5, 2841)](session, req)
    res.SerializeToString()
    return res


def _stones(conn, pid) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, STONE)
    ).fetchone()
    return int(row["amount"]) if row else 0


def _gold(conn, pid) -> int:
    return int(conn.execute("SELECT gold FROM players WHERE id = ?", (pid,)).fetchone()[0])


def _seal(conn, hero_id) -> tuple[int, int]:
    row = conn.execute(
        "SELECT rune_develop_level, rune_develop_score FROM heroes WHERE id = ?",
        (hero_id,),
    ).fetchone()
    return int(row[0]), int(row[1])


def _set_seal(conn, hero_id, level: int, score: int) -> None:
    conn.execute(
        "UPDATE heroes SET rune_develop_level = ?, rune_develop_score = ? WHERE id = ?",
        (level, score, hero_id),
    )
    conn.commit()


def _hero_notifies(reg, session):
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


def test_step_costs_next_row_10_stones_1000_gold(reg, settings, cfg, world) -> None:
    """Level 0 -> the cost is row 1's need_rune_essence 10 and need_gold 1000
    (SealPanel.lua:459-461,489-497); the gain is randint(16, 24) of row 1."""
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 15)
    res = _send(reg, settings, conn, cfg, session, FixedRng(20, 0.99), op=2)
    assert _stones(conn, pid) == 5 and _gold(conn, pid) == 4000
    assert (res.level, res.score, res.times, res.entry) == (0, 20, 0, HERO)
    assert _seal(conn, hero_id) == (0, 20)
    notes = _hero_notifies(reg, session)
    assert notes and notes[-1].refer == HERO
    want = flags_for(["ability"], HERO_FIELDS)
    assert notes[-1].flags & want == want


def test_score_reaches_200_levels_up(reg, settings, cfg, world) -> None:
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 30)
    _set_seal(conn, hero_id, 0, 190)
    res = _send(reg, settings, conn, cfg, session, FixedRng(20, 0.99), op=2)
    # 190 + 20 = 210 >= row 1's rune_develop_max 200: level 1, overflow 10 kept.
    assert (res.level, res.score, res.times) == (1, 10, 0)
    assert _seal(conn, hero_id) == (1, 10)
    # A crit (roll < 0.1) doubles the gain and counts in times: row 2 costs
    # 10 stones, 1000 gold and gives randint(40, 60); 10 + 2 x 40 = 90.
    res = _send(reg, settings, conn, cfg, session, FixedRng(40, 0.05), op=2)
    assert (res.level, res.score, res.times) == (1, 90, 1)
    assert _stones(conn, pid) == 10 and _gold(conn, pid) == 3000


def test_one_click_stops_on_shortfall(reg, settings, cfg, world) -> None:
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 25)
    res = _send(reg, settings, conn, cfg, session, FixedRng(16, 0.99), op=3)
    # Two steps of 10 stones; the third finds 5 and stops.
    assert (res.level, res.score, res.times) == (0, 32, 0)
    assert _stones(conn, pid) == 5 and _gold(conn, pid) == 3000
    # With stones and gold to spare op 3 stops at the level-up: 190 + 16.
    grant_item(conn, pid, STONE, 100)
    _set_seal(conn, hero_id, 0, 190)
    res = _send(reg, settings, conn, cfg, session, FixedRng(16, 0.99), op=3)
    assert (res.level, res.score) == (1, 6)
    assert _stones(conn, pid) == 95 and _gold(conn, pid) == 2000


def test_short_gold_answers_unchanged_327937(reg, settings, cfg, world, caplog) -> None:
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 10)
    conn.execute("UPDATE players SET gold = 999 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.runeseal"):
        res = _send(reg, settings, conn, cfg, session, FixedRng(20, 0.99), op=2)
    assert "327937" in caplog.text
    assert (res.level, res.score) == (0, 0)
    assert _stones(conn, pid) == 10 and _gold(conn, pid) == 999
    assert not _hero_notifies(reg, session)


def test_level50_unchanged(reg, settings, cfg, world) -> None:
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 1000)
    conn.execute("UPDATE players SET gold = 1000000 WHERE id = ?", (pid,))
    conn.commit()
    _set_seal(conn, hero_id, 50, 0)
    for op in (2, 3):
        res = _send(reg, settings, conn, cfg, session, FixedRng(1600, 0.99), op=op)
        assert (res.level, res.score, res.times) == (50, 0, 0)
    assert _stones(conn, pid) == 1000 and _gold(conn, pid) == 1000000
    assert _seal(conn, hero_id) == (50, 0)


def test_below_68_and_query_answer_stored(reg, settings, cfg, world, caplog) -> None:
    conn, pid, hero_id, session = world
    grant_item(conn, pid, STONE, 10)
    _set_seal(conn, hero_id, 3, 77)
    res = _send(reg, settings, conn, cfg, session, FixedRng(20, 0.99), op=1)
    assert (res.level, res.score, res.entry) == (3, 77, HERO)
    conn.execute("UPDATE players SET level = 67 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.runeseal"):
        res = _send(reg, settings, conn, cfg, session, FixedRng(20, 0.99), op=2)
    assert "327957" in caplog.text
    assert (res.level, res.score) == (3, 77) and _stones(conn, pid) == 10


def test_bonus_is_ceil_of_add_rate(reg, settings, cfg, world) -> None:
    """RuneDataHelp:getValueAfterImprove (RuneDataHelp.lua:868-876): each rune
    shows ceil(value x (1 + add_rate)); the bonus is that minus the value."""
    conn, pid, hero_id, session = world
    # Rune 0 of 100000 at level 1 is max_hp 60, rune 1 is power 12.
    for idx in (0, 1):
        conn.execute(
            "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, ?, 1, 0)",
            (pid, HERO, idx),
        )
    conn.commit()
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    assert runeseal.bonus(conn, cfg, row) == {}          # level 0, add_rate 0
    _set_seal(conn, hero_id, 1, 0)
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    # ceil(60 x 1.04) = 63, ceil(12 x 1.04) = 13.
    assert runeseal.bonus(conn, cfg, row) == {"max_hp": 3.0, "power": 1.0}
    _set_seal(conn, hero_id, 50, 0)
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
    # add_rate 2.0: ceil(60 x 3) - 60 = 120, ceil(12 x 3) - 12 = 24.
    assert runeseal.bonus(conn, cfg, row) == {"max_hp": 120.0, "power": 24.0}


def test_no_player_is_refused_not_raised(reg, settings, cfg, caplog) -> None:
    conn = connect(settings.db_path)              # no player row at all
    session = Session(writer=None, peer="t", bound_port=0)
    with caplog.at_level(logging.WARNING, logger="loa.runeseal"):
        res = _send(reg, settings, conn, cfg, session, FixedRng(1), runeseal.OP_QUERY)
    assert "327941" in caplog.text
    assert res.entry == HERO and res.level == 0
