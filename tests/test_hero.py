"""ClientHero built from hero_quality + npc_info + hero_growth, never invented."""

from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, heroes_of
from server.modules.hero import build_client_hero, prototype_for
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
def hero_row(tmp_path, cfg):
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, 10, star=1, level=1)
    return heroes_of(conn, pid)[0]


def _granted(tmp_path, entry, quality, star=1, level=1):
    conn = connect(tmp_path / "p.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, entry, quality, star=star, level=level)
    return heroes_of(conn, pid)[0]


def test_prototype_comes_from_hero_quality(cfg) -> None:
    assert prototype_for(cfg, 100000, 10) == 100000
    assert prototype_for(cfg, 100000, 20) == 100010


def test_client_hero_quality_exists_in_hero_quality(reg, cfg, hero_row, tmp_path) -> None:
    """Review Focus 2: ClientHero:getNpcProperty indexes npcList[1][key] with no
    nil check, so a quality with no hero_quality row kills the Lua VM."""
    keys = {int(r["quality"]) for r in cfg.hero_qualities(100000)}
    hero = build_client_hero(reg, cfg, hero_row)
    assert hero.quality in keys
    assert cfg.npc(hero.prototype) is not None
    # hero_info.quality for 100000 is 0 and hero_quality has no row for 0, so a
    # row stamped from hero_info must still leave the client a usable key.
    assert int(cfg.hero(100000)["quality"]) not in keys
    off = build_client_hero(reg, cfg, _granted(tmp_path, 100000, 0))
    assert off.quality in keys
    assert cfg.npc(off.prototype) is not None


def test_client_hero_level_one_is_the_prototype_row(reg, cfg, hero_row) -> None:
    hero = build_client_hero(reg, cfg, hero_row)
    assert hero.entry == 100000
    assert hero.prototype == 100000
    assert hero.quality == 10
    assert hero.star == 1
    assert hero.level == 1
    assert hero.xp == 0
    assert hero.ability == 32         # bots.power: 100 x 0.1 + (15+5+15+5+5) x 0.5 (O-W17-7)
    assert hero.unit.max_hp == 100
    assert hero.unit.power == 15.0
    assert hero.unit.defence == 5.0
    assert hero.unit.hit_rate == 0.95
    assert hero.unit.initial_energy == 500.0
    assert hero.unit.max_energy == 1000.0
    assert hero.base_unit.max_hp == 100
    assert list(hero.spells) == [1000000]
    assert hero.SerializeToString()


def test_client_hero_level_three_adds_growth_twice(reg, cfg, tmp_path) -> None:
    row = _granted(tmp_path, 100000, 10, star=1, level=3)
    hero = build_client_hero(reg, cfg, row)
    # npc 100 + 2 x hero_growth(100000, 1).max_hp 40.92 = 181.84, int for uint32
    assert hero.unit.max_hp == 181
    assert round(hero.unit.power, 3) == round(15 + 2 * 5.346, 3)


def test_every_required_field_is_set(reg, cfg, hero_row) -> None:
    """Review Focus 1 of Plan A: proto2 required fields raise at send time."""
    hero = build_client_hero(reg, cfg, hero_row)
    hero.SerializeToString()
    assert not hero.FindInitializationErrors()


def test_a_hero_with_no_config_rows_fails_loud(reg, cfg, tmp_path) -> None:
    """Task 6 rule: a missing config row raises instead of inventing a stat."""
    row = _granted(tmp_path, 999999999, 10)
    with pytest.raises(KeyError, match="999999999"):
        build_client_hero(reg, cfg, row)


# --- Wave 1: gear slots (ClientHero.lua:153,525,580-584) ---------------------
def _geared(tmp_path, items):
    from server.db import set_hero_items

    conn = connect(tmp_path / "g.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    hid = grant_hero(conn, pid, 100000, 10, star=1, level=2)
    set_hero_items(conn, hid, items)
    return heroes_of(conn, pid)[0]


def test_client_hero_has_six_item_slots(reg, cfg, hero_row) -> None:
    hero = build_client_hero(reg, cfg, hero_row)
    assert list(hero.items) == [0, 0, 0, 0, 0, 0]


def test_equipped_10000_adds_its_stats_to_unit_not_base_unit(reg, cfg, tmp_path) -> None:
    hero = build_client_hero(reg, cfg, _geared(tmp_path, [10000, 0, 0, 0, 0, 0]))
    assert list(hero.items) == [10000, 0, 0, 0, 0, 0]
    # item_info 10000: max_hp 10, power/defence/magic/magic_defence 2 each.
    assert hero.unit.max_hp - hero.base_unit.max_hp == 10
    for field in ("power", "defence", "magic", "magic_defence"):
        diff = getattr(hero.unit, field) - getattr(hero.base_unit, field)
        assert round(diff, 6) == 2.0, field
    assert hero.unit.agility == hero.base_unit.agility
    assert hero.unit.hit_rate == hero.base_unit.hit_rate
    hero.SerializeToString()


def test_hero_without_gear_unit_equals_base_unit(reg, cfg, tmp_path) -> None:
    hero = build_client_hero(reg, cfg, _geared(tmp_path, [0] * 6))
    assert hero.unit == hero.base_unit


def test_hero_notify_fields_names_are_all_hero_fields(reg, cfg, tmp_path) -> None:
    from server.modules.hero import hero_notify_fields
    from server.modules.notify import HERO_FIELDS

    row = _geared(tmp_path, [10000, 0, 0, 0, 0, 0])
    fields = hero_notify_fields(reg, cfg, row)
    assert set(fields) <= set(HERO_FIELDS)
    for name in ("item0", "item5", "ability", "level", "xp", "star", "quality",
                 "prototype", "max_level", "max_hp", "power", "resistance_base"):
        assert name in fields, name
    hero = build_client_hero(reg, cfg, row)
    assert fields["item0"] == 10000
    assert fields["level"] == 2
    assert fields["max_hp"] == hero.unit.max_hp
    assert fields["power"] == hero.unit.power


def test_client_hero_has_five_runes(reg, cfg, tmp_path) -> None:
    """ClientHero.runes is cloned as is (ClientHero.lua:177) and indexed by
    idx + 1 (ClientHero:updateRune, RuneDataHelp:asynRuneServerData), so all
    five are sent, zeros where no runes row exists yet."""
    from server.modules.hero import build_client_hero_with_runes, runes_of

    conn = connect(tmp_path / "r.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, 10, star=1, level=30)
    conn.execute(
        "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, 1, 2, 7)",
        (pid, 100000),
    )
    conn.commit()
    row = heroes_of(conn, pid)[0]
    plain = build_client_hero(reg, cfg, row)
    assert [(r.idx, r.level, r.rune_val) for r in plain.runes] == [
        (i, 0, 0) for i in range(5)
    ]
    built = build_client_hero_with_runes(reg, cfg, row, runes_of(conn, row))
    assert [(r.idx, r.level, r.rune_val) for r in built.runes] == [
        (0, 0, 0), (1, 2, 7), (2, 0, 0), (3, 0, 0), (4, 0, 0),
    ]
    # rune1 of 100000 is rune_info 1001000 -> rune 20000; its level-2 row's
    # stats go to unit only.
    level2 = cfg.rune_level(int(cfg.rune(cfg.hero_runes(100000)[1])["rune"]), 2)
    from server.modules.hero import NPC_UNIT_FIELDS

    stats = [n for n in NPC_UNIT_FIELDS if n in level2.keys()]
    assert any(float(level2[n] or 0) for n in stats)
    for name in stats:
        diff = getattr(built.unit, name) - getattr(plain.unit, name)
        assert diff == pytest.approx(float(level2[name] or 0), abs=0.01), name
    assert built.base_unit == plain.base_unit
    built.SerializeToString()


# --- Wave 3 A5: client fields of the Wave 3 systems ---------------------------


def test_client_hero_carries_breakthrough_and_transmigrate(reg, cfg, tmp_path) -> None:
    conn = connect(tmp_path / "w3.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, 10, star=1, level=1)
    conn.execute(
        "UPDATE heroes SET breakthrough_level = 3, breakthrough_score = 47,"
        " transmigrate_level = 2 WHERE player_id = ?", (pid,),
    )
    conn.commit()
    row = heroes_of(conn, pid)[0]
    hero = build_client_hero(reg, cfg, row)
    assert (hero.breakthrough_level, hero.breakthrough_score, hero.transmigrate_level) == (3, 47, 2)
    # The unit is unchanged until C1 adds the Wave 3 bonuses.
    conn.execute(
        "UPDATE heroes SET breakthrough_level = 0, breakthrough_score = 0,"
        " transmigrate_level = 0 WHERE player_id = ?", (pid,),
    )
    conn.commit()
    plain = build_client_hero(reg, cfg, heroes_of(conn, pid)[0])
    assert plain.unit == hero.unit
    hero.SerializeToString()


def test_client_angel_carries_advance_and_glory(reg, cfg, tmp_path) -> None:
    from server.db import angels_of, grant_angel
    from server.modules.angel import build_client_angel

    conn = connect(tmp_path / "w3a.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    entry = int(cfg.angel_star1_rows()[0]["angel_entry"])
    grant_angel(conn, pid, entry, level=1, star=1)
    conn.execute(
        "UPDATE angels SET advance_level = 4, glory_level = 2, glory_star = 5"
        " WHERE player_id = ?", (pid,),
    )
    conn.commit()
    angel = build_client_angel(reg, cfg, angels_of(conn, pid)[0])
    assert (angel.advance_level, angel.glory_level, angel.glory_star) == (4, 2, 5)
    angel.SerializeToString()


# --- Wave 3 C1: the six Wave 3 bonuses reach ClientHero.unit -----------------
W3_HERO = 100000                    # vocation 1: blessed by medal 10000
W3_PLACED = (203000, 207000, 213000)  # bless medal 10000 units (test_bless)
W3_SIGNET = 106010511               # fixed attrs: main 9|176, subs (test_signet)
W3_DAGGER = 1502000                 # artifact, position 7 (test_artifact)


def _wave3_world(tmp_path, cfg):
    """One level-60 hero with one entry per Wave 3 stat system, plus a
    level-2 rune and an item so the Wave 2 bonuses are in play too."""
    import json

    from server.db import add_artifact, add_signet, set_hero_items
    from server.modules import artifact, signet

    conn = connect(tmp_path / "w3c1.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    hid = grant_hero(conn, pid, W3_HERO, 10, star=1, level=60)
    for entry in W3_PLACED:
        grant_hero(conn, pid, entry, 10, level=45)
    set_hero_items(conn, hid, [10000, 0, 0, 0, 0, 0])
    conn.execute(
        "UPDATE heroes SET breakthrough_level = 3, transmigrate_level = 1 WHERE id = ?",
        (hid,),
    )
    conn.execute(
        "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, 1, 2, 7)",
        (pid, W3_HERO),
    )
    conn.execute(
        "INSERT INTO hero_develop (player_id, hero, constellation, p0, p1, p2, p3)"
        " VALUES (?, ?, 0, 2, 4, 20, 1)", (pid, W3_HERO),
    )
    conn.execute(
        "INSERT INTO bless (player_id, medal, slots, units) VALUES (?, 10000, '[3]', ?)",
        (pid, json.dumps([0, *W3_PLACED, 0, 0])),
    )
    sid = add_signet(conn, pid, W3_SIGNET)
    signet.ensure_rolled(
        conn, cfg, conn.execute("SELECT * FROM signets WHERE id = ?", (sid,)).fetchone()
    )
    conn.execute("UPDATE signets SET hero = ? WHERE id = ?", (W3_HERO, sid))
    aid = add_artifact(conn, pid, W3_DAGGER)
    conn.execute("UPDATE artifacts SET level = 1, hero = ? WHERE id = ?",
                 (artifact.EQUIPPED, aid))
    conn.commit()
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hid,)).fetchone()
    return conn, pid, row


def test_hero_unit_sums_wave3_bonuses(reg, cfg, tmp_path) -> None:
    from server.modules import (
        artifact, bless, breakthrough, herodevelop, player, rebirth, signet, team,
    )
    from server.modules.hero import (
        NPC_UNIT_FIELDS, build_client_hero_with_runes, hero_notify_fields_with_runes,
        runes_of,
    )

    conn, pid, row = _wave3_world(tmp_path, cfg)
    runes = runes_of(conn, row)
    wave2 = build_client_hero_with_runes(reg, cfg, row, runes)
    parts = [m.bonus(conn, cfg, row)
             for m in (herodevelop, bless, signet, breakthrough, rebirth, artifact)]
    assert all(parts), [bool(p) for p in parts]
    built = build_client_hero_with_runes(reg, cfg, row, runes, conn=conn)
    for field in NPC_UNIT_FIELDS:
        extra = sum(p.get(field, 0.0) for p in parts)
        got, plain = getattr(built.unit, field), getattr(wave2.unit, field)
        if field == "max_hp":
            # an int on the wire: the float sum is truncated once
            assert abs(got - (plain + extra)) < 1
        else:
            assert got == pytest.approx(plain + extra, rel=1e-5), field
    assert built.base_unit == wave2.base_unit
    # The login payload, the notify fields and the fight unit carry the same.
    player_row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    sent = player.build_query_myself_res(reg, cfg, conn, player_row).heroes
    assert next(h for h in sent if h.entry == W3_HERO).unit == built.unit
    fields = hero_notify_fields_with_runes(reg, cfg, row, runes, conn=conn)
    assert fields["power"] == built.unit.power
    fight = team.build_fight_unit(reg, cfg, row, 1, runes, conn=conn)
    assert fight.unit == built.unit


def test_wave2_unit_unchanged_without_wave3_rows(reg, cfg, tmp_path) -> None:
    from server.modules.hero import build_client_hero_with_runes, runes_of

    from server.db import set_hero_items

    conn = connect(tmp_path / "w2.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    hid = grant_hero(conn, pid, W3_HERO, 10, star=1, level=60)
    set_hero_items(conn, hid, [10000, 0, 0, 0, 0, 0])
    conn.execute(
        "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, 1, 2, 7)",
        (pid, W3_HERO),
    )
    conn.commit()
    row = heroes_of(conn, pid)[0]
    runes = runes_of(conn, row)
    wave2 = build_client_hero_with_runes(reg, cfg, row, runes)
    with_conn = build_client_hero_with_runes(reg, cfg, row, runes, conn=conn)
    assert with_conn.unit == wave2.unit
    assert with_conn.base_unit == wave2.base_unit
    assert wave2.unit != wave2.base_unit      # gear and rune still count


def test_client_hero_max_level_is_the_highest_level_reached(reg, cfg, tmp_path) -> None:
    """ClientHero.max_level is "历史最高等级" (ClientHero.lua:164): the stored
    heroes.max_level when a rebirth dropped the level below it, else level."""
    from server.modules import team

    conn = connect(tmp_path / "ml.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    hid = grant_hero(conn, pid, 100000, 10, star=1, level=30)
    row = heroes_of(conn, pid)[0]
    assert build_client_hero(reg, cfg, row).max_level == 30
    conn.execute("UPDATE heroes SET max_level = 60 WHERE id = ?", (hid,))
    conn.commit()
    row = heroes_of(conn, pid)[0]
    assert build_client_hero(reg, cfg, row).max_level == 60
    assert build_client_hero(reg, cfg, row).level == 30
    assert team.build_fight_unit(reg, cfg, row, 1).max_level == 60
    conn.execute("UPDATE heroes SET level = 70 WHERE id = ?", (hid,))
    conn.commit()
    assert build_client_hero(reg, cfg, heroes_of(conn, pid)[0]).max_level == 70


def test_client_hero_carries_singet_set(reg, cfg, tmp_path) -> None:
    """ClientHero.singet_set is the signet_set_info.entry the client shows
    (StampDataHelp.lua:459-466): 10101 for four star-1 猛攻 pieces of
    quality 1, 0 with three. The notify fields carry the same value."""
    import random

    from server.db import add_signet
    from server.modules import signet
    from server.modules.hero import (
        build_client_hero_with_runes, hero_notify_fields_with_runes, runes_of,
    )

    conn = connect(tmp_path / "set.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, 10, star=1, level=10)
    for part in range(1, 5):
        sid = add_signet(conn, pid, 10101010 + part)
        signet.ensure_rolled(conn, cfg, conn.execute(
            "SELECT * FROM signets WHERE id = ?", (sid,)).fetchone(), random.Random(2))
        conn.execute("UPDATE signets SET hero = 100000 WHERE id = ?", (sid,))
    conn.commit()
    row = heroes_of(conn, pid)[0]
    runes = runes_of(conn, row)
    assert build_client_hero_with_runes(reg, cfg, row, runes, conn=conn).singet_set == 10101
    assert hero_notify_fields_with_runes(reg, cfg, row, runes, conn=conn)["singet_set"] == 10101
    conn.execute("UPDATE signets SET hero = 0 WHERE id = ?", (sid,))
    conn.commit()
    assert build_client_hero_with_runes(reg, cfg, row, runes, conn=conn).singet_set == 0


def test_client_hero_carries_wave4_fields(reg, cfg, tmp_path) -> None:
    """ClientHero 25/26 rune_develop_*, 28/29 upgrade_soul_*, 17 awaken (the
    awaken_info.entry, ClientHero.lua:30) and 16 model (the awaken row's
    awaken_model_info.entry, 0 = the original look, ClientHero.lua:28)."""
    from server.modules.hero import build_client_hero_with_runes, runes_of

    conn = connect(tmp_path / "w4.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    hid = grant_hero(conn, pid, 100000, 40, star=3, level=71)
    row = heroes_of(conn, pid)[0]
    fresh = build_client_hero_with_runes(reg, cfg, row, runes_of(conn, row), conn=conn)
    assert (fresh.rune_develop_level, fresh.rune_develop_score) == (0, 0)
    assert (fresh.upgrade_soul_idx, fresh.upgrade_soul_level) == (1, 0)
    assert (fresh.awaken, fresh.model) == (0, 0)
    conn.execute(
        "UPDATE heroes SET rune_develop_level = 3, rune_develop_score = 150,"
        " upgrade_soul_idx = 2, upgrade_soul_level = 4, awaken = 100010 WHERE id = ?", (hid,))
    conn.commit()
    row = heroes_of(conn, pid)[0]
    built = build_client_hero_with_runes(reg, cfg, row, runes_of(conn, row), conn=conn)
    assert (built.rune_develop_level, built.rune_develop_score) == (3, 150)
    assert (built.upgrade_soul_idx, built.upgrade_soul_level) == (2, 4)
    assert (built.awaken, built.model) == (100010, 0)      # idx 1: no new model yet
    conn.execute("UPDATE heroes SET awaken = ? WHERE id = ?",
                 (cfg.awaken_step(100000, 18)["entry"], hid))
    conn.commit()
    row = heroes_of(conn, pid)[0]
    built = build_client_hero_with_runes(reg, cfg, row, runes_of(conn, row), conn=conn)
    assert built.model == 1000001
    # C1 wired the Wave 4 bonuses: awaken idx 18 and upgrade soul (2, 4) count.
    assert built.unit != fresh.unit
    assert built.base_unit == fresh.base_unit


# --- Wave 4 C1: the seven Wave 4 bonuses reach ClientHero.unit -----------------
W4_GOD_SOUL = 1000                  # property 9, attack (test_godsoul)
W4_PET = 1000                       # pet_info.model (test_pet)


def _wave4_world(tmp_path, cfg):
    """A level-72 player and one quality-40 hero with one entry per Wave 4
    stat system: upgrade soul (1, 3), a worn divine soul, awaken idx 7,
    godhead 0 at (2, 3), rune engraving level 1 over a level-1 rune, star
    soul idx 1 unlocked at level 2, and one divine beast."""
    from server.db import add_god_soul

    conn = connect(tmp_path / "w4c1.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 72 WHERE id = ?", (pid,))
    hid = grant_hero(conn, pid, W3_HERO, 40, star=3, level=71)
    conn.execute(
        "UPDATE heroes SET upgrade_soul_idx = 1, upgrade_soul_level = 3, awaken = ?,"
        " rune_develop_level = 1 WHERE id = ?",
        (cfg.awaken_step(W3_HERO, 7)["entry"], hid),
    )
    sid = add_god_soul(conn, pid, W4_GOD_SOUL)
    conn.execute("UPDATE god_souls SET hero = ?, position = 1 WHERE id = ?", (W3_HERO, sid))
    conn.execute(
        "INSERT INTO godhood (player_id, hero, idx, level, star) VALUES (?, ?, 0, 2, 3)",
        (pid, W3_HERO),
    )
    conn.execute(
        "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, 0, 1, 0)",
        (pid, W3_HERO),
    )
    conn.execute(
        "INSERT INTO star_souls (player_id, hero, idx, unlocked, level) VALUES (?, ?, 1, 1, 2)",
        (pid, W3_HERO),
    )
    conn.execute("INSERT INTO pets (player_id, entry, star) VALUES (?, ?, 0)", (pid, W4_PET))
    conn.commit()
    row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hid,)).fetchone()
    return conn, pid, row


def test_hero_unit_sums_wave4_bonuses(reg, cfg, tmp_path) -> None:
    from server.modules import (
        artifact, awaken, bless, breakthrough, godhood, godsoul, herodevelop, pet,
        player, rebirth, runeseal, signet, starsoul, team, upgradesoul,
    )
    from server.modules.hero import (
        NPC_UNIT_FIELDS, build_client_hero_with_runes, hero_notify_fields_with_runes,
        runes_of,
    )

    conn, pid, row = _wave4_world(tmp_path, cfg)
    runes = runes_of(conn, row)
    wave2 = build_client_hero_with_runes(reg, cfg, row, runes)
    wave3 = [m.bonus(conn, cfg, row)
             for m in (herodevelop, bless, signet, breakthrough, rebirth, artifact)]
    wave4 = [m.bonus(conn, cfg, row)
             for m in (upgradesoul, godsoul, awaken, godhood, runeseal, starsoul, pet)]
    assert all(wave4), [bool(p) for p in wave4]
    built = build_client_hero_with_runes(reg, cfg, row, runes, conn=conn)
    for field in NPC_UNIT_FIELDS:
        extra = sum(p.get(field, 0.0) for p in (*wave3, *wave4))
        got, plain = getattr(built.unit, field), getattr(wave2.unit, field)
        if field == "max_hp":
            # an int on the wire: the float sum is truncated once
            assert abs(got - (plain + extra)) < 1
        else:
            assert got == pytest.approx(plain + extra, rel=1e-5), field
    assert built.base_unit == wave2.base_unit
    # The login payload, the notify fields and the fight unit carry the same.
    player_row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    sent = player.build_query_myself_res(reg, cfg, conn, player_row).heroes
    assert next(h for h in sent if h.entry == W3_HERO).unit == built.unit
    fields = hero_notify_fields_with_runes(reg, cfg, row, runes, conn=conn)
    assert (fields["power"], fields["max_hp"]) == (built.unit.power, built.unit.max_hp)
    fight = team.build_fight_unit(reg, cfg, row, 1, runes, conn=conn)
    assert fight.unit == built.unit


def test_wave3_unit_unchanged_without_wave4_rows(reg, cfg, tmp_path) -> None:
    """The Wave 3 world (player level 1, a quality-10 hero, no Wave 4 rows):
    every Wave 4 bonus is empty, so unit is Wave 2 plus the six Wave 3 parts
    exactly as before C1."""
    from server.modules import (
        artifact, awaken, bless, breakthrough, godhood, godsoul, herodevelop, pet,
        rebirth, runeseal, signet, starsoul, upgradesoul,
    )
    from server.modules.hero import NPC_UNIT_FIELDS, build_client_hero_with_runes, runes_of

    conn, _pid, row = _wave3_world(tmp_path, cfg)
    runes = runes_of(conn, row)
    assert [m.bonus(conn, cfg, row) for m in (
        upgradesoul, godsoul, awaken, godhood, runeseal, starsoul, pet)] == [{}] * 7
    wave2 = build_client_hero_with_runes(reg, cfg, row, runes)
    wave3 = [m.bonus(conn, cfg, row)
             for m in (herodevelop, bless, signet, breakthrough, rebirth, artifact)]
    built = build_client_hero_with_runes(reg, cfg, row, runes, conn=conn)
    for field in NPC_UNIT_FIELDS:
        extra = sum(p.get(field, 0.0) for p in wave3)
        got, plain = getattr(built.unit, field), getattr(wave2.unit, field)
        if field == "max_hp":
            assert abs(got - (plain + extra)) < 1
        else:
            assert got == pytest.approx(plain + extra, rel=1e-5), field


# --- Wave 17 B1: nobility hero stats and real hero power (O-W17-7) ------------
def _noble_world(tmp_path, nobility_level, heroes=(100000,)):
    conn = connect(tmp_path / "n.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    for entry in heroes:
        grant_hero(conn, pid, entry, 10, star=1, level=1)
    conn.execute("UPDATE players SET nobility_level = ? WHERE id = ?", (nobility_level, pid))
    conn.commit()
    return conn, pid


def test_nobility_stats_in_unit_not_base_unit(reg, cfg, tmp_path) -> None:
    """Nobility 6 reaches the type-1 rows of levels 1, 2, 5 and 6
    (nobility_level_info): max_hp +200, agility +50, power and magic +80,
    defence and magic_defence +80, in unit only (the panel shows unit -
    base_unit as the bonus)."""
    from server.modules.hero import build_client_hero_with_runes, runes_of

    conn0, _ = _noble_world(tmp_path / "a", 0)
    conn6, _ = _noble_world(tmp_path / "b", 6)
    row0, row6 = heroes_of(conn0, 1)[0], heroes_of(conn6, 1)[0]
    plain = build_client_hero_with_runes(reg, cfg, row0, runes_of(conn0, row0), conn=conn0)
    noble = build_client_hero_with_runes(reg, cfg, row6, runes_of(conn6, row6), conn=conn6)
    assert noble.unit.max_hp == plain.unit.max_hp + 200
    assert noble.unit.agility == pytest.approx(plain.unit.agility + 50)
    for field in ("power", "magic", "defence", "magic_defence"):
        assert getattr(noble.unit, field) == pytest.approx(getattr(plain.unit, field) + 80), field
    assert noble.unit.hit_base == pytest.approx(plain.unit.hit_base)
    assert noble.base_unit == plain.base_unit


def test_ability_is_bots_power_of_the_unit(reg, cfg, tmp_path) -> None:
    """O-W17-7: ClientHero.ability is bots.power of its own unit, the formula
    the bots show, and it rises with a rune level."""
    from server.modules import bots
    from server.modules.hero import RUNE_SLOTS, build_client_hero_with_runes, runes_of

    conn, _ = _noble_world(tmp_path, 6)
    row = heroes_of(conn, 1)[0]
    built = build_client_hero_with_runes(reg, cfg, row, runes_of(conn, row), conn=conn)
    assert built.ability == bots.power([built]) > 0
    bare = build_client_hero_with_runes(reg, cfg, row, [(0, 0)] * RUNE_SLOTS)
    assert bare.ability == bots.power([bare])
    runed = build_client_hero_with_runes(
        reg, cfg, row, [(1, 0)] + [(0, 0)] * (RUNE_SLOTS - 1))
    assert runed.ability == bots.power([runed]) > bare.ability


def test_push_all_reads_nobility_once(reg, cfg, tmp_path) -> None:
    """hero.push_all reads players.nobility_level once for every hero and
    pushes one ident-2 notify per hero with the nobility stats and ability."""
    from server.modules import hero, notify
    from server.net.server import Session

    conn, pid = _noble_world(tmp_path, 2, heroes=(100000, 101000, 102000))
    session = Session(writer=None, peer="t", bound_port=0)
    reads = []
    conn.set_trace_callback(
        lambda sql: reads.append(sql) if "nobility_level" in sql else None)
    hero.push_all(reg, cfg, conn, session, pid)
    conn.set_trace_callback(None)
    assert len(reads) == 1
    cls = reg.message_class("ClientNotification")
    notes = [m for s, c, m in session.outbox if (s, c) == (5, 2008)]
    assert [int(m.refer) for m in notes] == [100000, 101000, 102000]
    for m in notes:
        assert isinstance(m, cls) and m.ident == notify.IDENT_HERO
        names = [n for i, n in enumerate(notify.HERO_FIELDS) if m.flags >> i & 1]
        fields = dict(zip(names, m.data))
        row = conn.execute("SELECT * FROM heroes WHERE player_id = ? AND entry = ?",
                           (pid, int(m.refer))).fetchone()
        built = hero.build_client_hero_with_runes(
            reg, cfg, row, hero.runes_of(conn, row), conn=conn)
        assert fields["agility"] == pytest.approx(built.unit.agility)
        assert fields["ability"] == built.ability
