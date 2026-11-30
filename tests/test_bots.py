"""Arena bots built from stock tables (plan B2 Wave 5 A7, O-W5-2, O-W5-3)."""

from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero
from server.modules import bots, hero
from server.net.registry import Registry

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
def world(tmp_path):
    """A level-40 player owning heroes of quality 10..30 and star 1..3."""
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 40, arena_seed = 7 WHERE id = ?", (pid,))
    conn.commit()
    grant_hero(conn, pid, 100000, quality=10, star=1, level=40)
    grant_hero(conn, pid, 104000, quality=30, star=3, level=40)
    return conn, pid


def _set_seed(conn, pid, seed) -> None:
    conn.execute("UPDATE players SET arena_seed = ? WHERE id = ?", (seed, pid))
    conn.commit()


def _hero_units(b):
    return [u for u in b.units if u.type == bots.UNIT_TYPE_HERO]


def test_bot_is_deterministic_per_seed_and_rank(reg, cfg, world) -> None:
    conn, pid = world
    a = bots.bot(reg, cfg, conn, pid, 500)
    b = bots.bot(reg, cfg, conn, pid, 500)
    assert a.nickname == b.nickname
    assert [u.SerializeToString() for u in a.units] == [u.SerializeToString() for u in b.units]
    assert [h.SerializeToString() for h in a.heroes] == [h.SerializeToString() for h in b.heroes]
    assert a.angel.SerializeToString() == b.angel.SerializeToString()
    looks = {tuple(h.entry for h in bots.bot(reg, cfg, conn, pid, r).heroes) for r in range(1, 11)}
    assert len(looks) > 1, "ten ranks under one seed all field the same heroes"
    _set_seed(conn, pid, 8)
    other = {tuple(h.entry for h in bots.bot(reg, cfg, conn, pid, r).heroes) for r in range(1, 11)}
    assert other != looks, "a new seed changes no bot"


def test_bot_scale_08_at_bottom_13_at_top(reg, cfg, world) -> None:
    conn, pid = world
    assert bots.scale(cfg, bots.LADDER) == pytest.approx(0.8)
    assert bots.scale(cfg, 1) == pytest.approx(1.3)
    assert 0.8 < bots.scale(cfg, 1000) < 1.3
    # The stats are build_client_hero_unit at the bot's level x the factor.
    b = bots.bot(reg, cfg, conn, pid, 1)
    u = _hero_units(b)[0]
    npc_row = cfg.npc(hero.prototype_for(cfg, u.refer, u.quality))
    plain = hero.build_client_hero_unit(
        reg, cfg, npc_row, cfg.hero_growth(u.refer, u.star), u.level
    )
    assert u.unit.power == pytest.approx(plain.power * 1.3)
    assert u.unit.max_hp == int(plain.max_hp * 1.3)
    assert u.unit.crit_rate == pytest.approx(plain.crit_rate)  # rates are not scaled


def test_scale_fails_loud_without_the_variable() -> None:
    class NoVars:
        def variable(self, key):
            return None

    with pytest.raises(KeyError, match="TOUNAMENT_ARENA_ABILITY"):
        bots.scale(NoVars(), 1)


def test_bot_bands_lowest_at_bottom_highest_in_top_20(reg, cfg, world) -> None:
    conn, pid = world
    bottom = bots.bot(reg, cfg, conn, pid, bots.LADDER)
    assert {(h.star, h.quality) for h in bottom.heroes} == {(1, 10)}
    top = bots.bot(reg, cfg, conn, pid, 20)
    assert {(h.star, h.quality) for h in top.heroes} == {(3, 30)}


def test_bot_heroes_are_stock_heroes_with_npc_rows(reg, cfg, world) -> None:
    conn, pid = world
    stock = {int(r["entry"]) for r in cfg.stock_heroes()}
    angels = {int(r["angel_entry"]) for r in cfg.stock_angels()}
    b = bots.bot(reg, cfg, conn, pid, 300)
    entries = [h.entry for h in b.heroes]
    assert len(entries) == 5 and len(set(entries)) == 5
    assert set(entries) <= stock
    for h in b.heroes:
        assert cfg.npc(hero.prototype_for(cfg, h.entry, h.quality)) is not None
    units = _hero_units(b)
    assert [u.refer for u in units] == entries
    assert [u.position for u in units] == [1, 2, 3, 4, 5]
    (angel,) = [u for u in b.units if u.type == bots.UNIT_TYPE_ANGEL]
    assert angel.position == 0 and angel.refer == b.angel.entry and angel.refer in angels
    assert len(angel.spells) == 8  # 2 spells then 6 auras (BattleUnit.lua:4043-4125)
    assert angel.unit.max_hp == 0 and angel.unit.power == 0
    for u in b.units:
        u.SerializeToString()


def test_bot_player_type_is_not_1(reg, cfg, world) -> None:
    conn, pid = world
    b = bots.bot(reg, cfg, conn, pid, 42)
    assert b.player_type == 2
    assert b.player_id == bots.BOT_OBJ_BASE + 42 and b.rank == 42
    assert b.avatar_type == 2
    lead = b.heroes[0]
    npc_row = cfg.npc(hero.prototype_for(cfg, lead.entry, lead.quality))
    assert b.avatar == int(npc_row["head_icon_id"])
    assert b.nickname == f"{npc_row['name']} 42"


def test_bot_rank_of_reads_every_bot_id_form() -> None:
    """Run 18 row 6: the client passes a bot's player_id into the uint32
    FriendVerifyReq.id (AddFriendPanel.lua:223), so the id is BOT_OBJ_BASE +
    rank; the old -rank and its uint32 reading 2**32 - rank still name it."""
    for r in (1, 42, bots.LADDER):
        assert bots.bot_rank_of(bots.BOT_OBJ_BASE + r) == r
        assert bots.bot_rank_of(-r) == r
        assert bots.bot_rank_of(2**32 - r) == r
    for other in (0, 1, 12345, bots.BOT_OBJ_BASE, bots.BOT_OBJ_BASE + bots.LADDER + 1,
                  -(bots.LADDER + 1), 2**32 - bots.LADDER - 1, 2**32):
        assert bots.bot_rank_of(other) is None
    assert bots.BOT_OBJ_BASE + bots.LADDER < 2**31


def test_bot_level_is_player_level(reg, cfg, world) -> None:
    conn, pid = world
    conn.execute("UPDATE players SET level = 37 WHERE id = ?", (pid,))
    conn.commit()
    b = bots.bot(reg, cfg, conn, pid, 900)
    assert b.level == 37
    assert {h.level for h in b.heroes} == {37}
    assert {u.level for u in b.units} == {37}
    assert b.angel.level == 37


def test_power_uses_the_client_attribute_weights(reg) -> None:
    unit = reg.message_class("ClientFightUnit")(type=1)
    unit.unit.max_hp = 1000      # type 1 x0.1
    unit.unit.power = 100        # type 2 x0.5
    unit.unit.crit_base = 10     # type 12 x1
    unit.unit.crit_rate = 99     # not weighted
    assert bots.power([unit, unit]) == 2 * (100 + 50 + 10)


def test_bot_power_grows_towards_rank_1(reg, cfg, world) -> None:
    conn, pid = world
    for seed in (1, 2, 3):
        _set_seed(conn, pid, seed)
        low = bots.bot(reg, cfg, conn, pid, bots.LADDER)
        high = bots.bot(reg, cfg, conn, pid, 1)
        assert low.power == bots.power(low.units) > 0
        assert high.power > low.power


def test_routed_units_scale_stats_and_leave_the_bot_unchanged(reg, cfg, world) -> None:
    conn, pid = world
    b = bots.bot(reg, cfg, conn, pid, 100)
    before = [u.SerializeToString() for u in b.units]
    weak = bots.routed(b, bots.ROUT_WIN)
    strong = bots.routed(b, bots.ROUT_LOSS)
    assert (bots.ROUT_WIN, bots.ROUT_LOSS) == (0.3, 3.0)
    assert [u.SerializeToString() for u in b.units] == before
    for orig, w, s in zip(b.units, weak, strong):
        assert (w.type, w.refer, w.position) == (orig.type, orig.refer, orig.position)
        assert w.unit.power == pytest.approx(orig.unit.power * 0.3)
        assert s.unit.defence == pytest.approx(orig.unit.defence * 3.0)
        assert s.unit.max_hp == int(orig.unit.max_hp * 3.0)
        assert w.unit.crit_rate == pytest.approx(orig.unit.crit_rate)
    assert bots.power(weak) < b.power < bots.power(strong)
