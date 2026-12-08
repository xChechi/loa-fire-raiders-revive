"""5_2327 QuerySelfTeamReq / 5_2328 QuerySelfTeamRes.

The emulator run of Task 17 found this one: the client sends 5_2327 between
LevelIntoRes and openFight, and an empty 5_2328 leaves team_base nil, which
kills the Lua VM at LineTeam.lua:34 before any fight can start.

Request slots (FunctionType.lua:1104-1133): param[pos+1] = the hero entry of
the layout unit at pos, the angel goes to param[1], and seven slots are always
sent. So units[0] is the angel slot and units[i] is layout position i.
"""

import random
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, upsert_level
from server.modules import level, team
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")

# The starting hero: PLAYER_HERO_INIT 100000, hero_quality quality 10,
# prototype npc_info 100000 (ability 1000, max_hp 100, power 15, skill0
# 1000000 and no other skill).
HERO = 100000
QUALITY = 10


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
    """A fresh character with exactly the starting hero, as login grants it."""
    conn = connect(settings.db_path)
    pid = create_player(
        conn, "stefan", "stefan", guide_id=0, gold=1280000, diamond=18888
    )
    row_id = grant_hero(conn, pid, HERO, QUALITY, star=1, level=1)
    handlers = team.handlers(reg, settings, conn, cfg, rng=random.Random(7))
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, row_id, handlers, session


def _req(reg, units: list[int], fight_type: int = 1):
    msg = reg.message_class("QuerySelfTeamReq")(fight_type=fight_type, refer=0)
    for entry in units:
        msg.units.append(entry)
    for _ in range(7):
        msg.renter_units.append(0)
    return msg


def test_the_fresh_character_team_carries_its_one_hero(reg, cfg, world) -> None:
    conn, pid, row_id, handlers, session = world
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0]))
    assert res.HasField("team_base")
    assert [u.refer for u in res.team_base.units] == [HERO]
    unit = res.team_base.units[0]
    # ClientFightUnit has no field for our heroes row id: type 1 means refer is
    # the hero entry, the key BattleUnit:initByServerFightHero looks hero_quality
    # up by (BattleUnit.lua:3941-3946). The row is what supplies the rest.
    assert unit.type == 1
    assert unit.position == 1
    assert (unit.star, unit.quality, unit.level) == (1, QUALITY, 1)
    assert unit.ability == 32               # bots.power of the unit (O-W17-7)
    assert list(unit.spells) == [1000000]
    assert unit.unit.max_hp == 100          # npc_info 100000, never a literal here
    assert unit.unit.power == 15
    assert row_id == 1                      # the row the values came from
    res.SerializeToString()


def test_the_team_base_names_the_player(reg, cfg, world) -> None:
    conn, pid, _row_id, handlers, session = world
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0]))
    base = res.team_base
    assert base.id == pid
    assert base.name == "stefan"
    assert base.level == 1                  # BattleFactoryBase:getTeamLevel
    assert base.fightAbility == 32          # the one hero's ability, bots.power (O-W17-7)
    assert base.origin == ""


def test_the_response_carries_64_randoms(reg, cfg, world) -> None:
    """FightData:initSelfTeam overwrites FightData.randoms with this list and
    traces !!!!!!!!ERR no randoms below 64 (FightData.lua:92-95)."""
    _conn, _pid, _row_id, handlers, session = world
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0]))
    assert len(res.urandom) == 64
    assert all(0 <= v < 10000 for v in res.urandom)


def test_the_slot_follows_the_request_index(reg, cfg, world) -> None:
    """getServerAttackerInfo matches toint(serverInfo.position) against the
    layout place (BattleFactoryBase.lua:171-184), and getLayoutTeam numbers
    heroes from 1 with the angel at 8."""
    _conn, _pid, _row_id, handlers, session = world
    res = handlers[(5, 2327)](session, _req(reg, [0, 0, 0, HERO, 0, 0, 0]))
    assert [u.position for u in res.team_base.units] == [3]


def test_a_player_with_no_heroes_gets_a_team_with_no_units(
    reg, cfg, settings, world
) -> None:
    """LineTeam:initByServerTeamBase indexes team itself (line 34) but reads
    `self.units=team.units or {}` (line 42), and a missing server unit is only
    a trace in getServerAttackerInfo. So an empty unit list is survivable and a
    missing team_base is not."""
    conn, pid, _row_id, handlers, session = world
    conn.execute("DELETE FROM heroes WHERE player_id = ?", (pid,))
    conn.commit()
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0]))
    assert res.HasField("team_base")
    assert len(res.team_base.units) == 0
    assert res.team_base.name == "stefan"
    assert len(res.urandom) == 64
    res.SerializeToString()


def test_query_self_team_answers_an_empty_team_when_no_character_exists(
    reg, cfg, settings, caplog
) -> None:
    """The row-is-None branch (team.py:158-165). QuerySelfTeamRes has no status
    field, so the client cannot be refused: a missing team_base kills the Lua
    VM at LineTeam.lua:34. An empty team plus a WARNING is the only answer."""
    conn = connect(settings.db_path)
    handlers = team.handlers(reg, settings, conn, cfg, rng=random.Random(7))
    session = Session(writer=None, peer="t", bound_port=0)

    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0]))

    assert session.player_id is None
    assert res.HasField("team_base")
    assert len(res.team_base.units) == 0
    assert len(res.urandom) == 64
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    res.SerializeToString()


def test_an_entry_the_player_does_not_own_is_skipped_and_logged(
    reg, cfg, world, caplog
) -> None:
    _conn, _pid, _row_id, handlers, session = world
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, _req(reg, [0, 303000, HERO, 0, 0, 0, 0]))
    assert [u.refer for u in res.team_base.units] == [HERO]
    assert "303000" in caplog.text


def test_the_angel_slot_is_not_read_as_a_hero(reg, cfg, world, caplog) -> None:
    """units[0] is the angel (FunctionType.lua:1117 param[1]); it is never
    built as a hero, and an angel the player does not own is logged."""
    _conn, _pid, _row_id, handlers, session = world
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, _req(reg, [701000, HERO, 0, 0, 0, 0, 0]))
    assert [u.position for u in res.team_base.units] == [1]
    assert "701000" in caplog.text


def test_an_owned_angel_in_the_angel_slot_is_accepted_silently(
    reg, cfg, world, caplog
) -> None:
    """The client builds the angel unit itself from QueryMyselfRes.angels
    (plan B2 settled point 7), so team_base carries heroes only and an owned
    angel needs no warning."""
    from server.db import grant_angel

    conn, pid, _row_id, handlers, session = world
    grant_angel(conn, pid, 500000, level=1, star=1)
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, _req(reg, [500000, HERO, 0, 0, 0, 0, 0]))
    assert [u.refer for u in res.team_base.units] == [HERO]
    assert [r for r in caplog.records if r.levelname == "WARNING"] == []


def test_the_refer_of_the_request_is_echoed(reg, cfg, world) -> None:
    """BattleFactoryCoinTry:199 sends attackerTeamRefer back to the server."""
    _conn, _pid, _row_id, handlers, session = world
    req = _req(reg, [0, HERO, 0, 0, 0, 0, 0])
    req.refer = 4242
    res = handlers[(5, 2327)](session, req)
    assert res.refer == 4242


def test_a_hired_unit_is_refused_and_logged(reg, cfg, world, caplog) -> None:
    _conn, _pid, _row_id, handlers, session = world
    req = _req(reg, [0, HERO, 0, 0, 0, 0, 0])
    req.renter = 99
    req.renter_units[1] = 303000
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, req)
    assert [u.refer for u in res.team_base.units] == [HERO]
    assert "renter" in caplog.text.lower() or "hire" in caplog.text.lower()


def _join_guild(conn, pid) -> None:
    cur = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', 0)", (pid,))
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (cur.lastrowid, pid))
    conn.commit()


def test_query_self_team_builds_the_hired_bot_unit(reg, cfg, world, caplog) -> None:
    """Run 23a rows d/d2: the client looks the hired unit up in team_base.units
    by position == its index in renter_units (BattleFactoryBase.lua:171-224);
    without it BattleUnit.lua:3703 raises and the fight never starts."""
    from server.modules import bots, mercenary

    conn, pid, _row_id, handlers, session = world
    _join_guild(conn, pid)
    b, offer = mercenary.hire_bots(reg, cfg, conn, pid)[3]
    req = _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=17)
    req.renter = b.player_id
    req.renter_units[6] = int(offer.refer)
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, req)
    assert [(u.position, u.refer) for u in res.team_base.units] == [
        (1, HERO), (6, int(offer.refer))]
    hired = res.team_base.units[1]
    assert hired.type == bots.UNIT_TYPE_HERO
    assert (hired.level, hired.star, hired.quality, hired.ability) == (
        offer.level, offer.star, offer.quality, offer.ability)
    assert hired.unit.max_hp == offer.unit.max_hp
    # the hired hero is not the player's power
    assert res.team_base.fightAbility == 32   # bots.power of the one own hero (O-W17-7)
    assert [r for r in caplog.records if r.levelname == "WARNING"] == []
    res.SerializeToString()


def test_unknown_renter_is_ignored_with_a_warning(reg, cfg, world, caplog) -> None:
    """Risk 9: a bot outside the six (or a hero it does not rent out) keeps
    the WARNING and the hired units are left out."""
    from server.modules import bots, mercenary

    conn, pid, _row_id, handlers, session = world
    _join_guild(conn, pid)
    b, offer = mercenary.hire_bots(reg, cfg, conn, pid)[0]
    req = _req(reg, [0, HERO, 0, 0, 0, 0, 0])
    req.renter = bots.BOT_OBJ_BASE + 7      # ranks 1..6 without an arena row
    req.renter_units[6] = int(offer.refer)
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, req)
    assert [u.refer for u in res.team_base.units] == [HERO]
    assert str(bots.BOT_OBJ_BASE + 7) in caplog.text
    caplog.clear()
    req.renter = b.player_id
    req.renter_units[6] = 303000 if int(offer.refer) != 303000 else 300000
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, req)
    assert [u.refer for u in res.team_base.units] == [HERO]
    assert str(int(req.renter_units[6])) in caplog.text


# ---------------------------------------------------------------------------
# The stock support hero of the newbie fights (variables.NEW_FIGHT_HELP_HERO).
# npc_info 1103009 冰雪女皇, level 6, and the memo of the variable says
# "the supporting hero NPC of the newbie fights (stages 1-2)".
SUPPORT = 1103009
NEWBIE_STAGE = 10000


def _entered(session, stage: int = NEWBIE_STAGE) -> None:
    """What 5_2201 leaves on the session: the stage with its rolled drops."""
    session.data[level.PENDING_KEY] = {stage: []}


def test_a_newbie_fight_gets_the_stock_support_hero(reg, cfg, world, caplog) -> None:
    """Stage 1-1 is unwinnable with three level-1 heroes (runs 4 and 5), and the
    stock server answers it with an npc of its own: a type-3 ClientFightUnit
    whose refer is an npc_info entry (BattleUnit.lua:3947-3957)."""
    _conn, _pid, _row_id, handlers, session = world
    _entered(session)
    with caplog.at_level("INFO"):
        res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    units = {int(u.position): u for u in res.team_base.units}
    assert sorted(units) == [1, 2]
    assert units[1].refer == HERO
    support = units[2]
    assert support.type == 3
    assert support.refer == SUPPORT
    # Every value below is the npc_info 1103009 row, never a literal decision.
    assert (support.level, support.max_level) == (6, 6)
    assert (support.star, support.quality, support.ability) == (1, 10, 1000)
    assert support.model == 0
    assert support.unit.max_hp == 2098
    assert support.unit.power == 222
    assert support.unit.initial_energy == 500
    assert support.unit.max_energy == 1000
    assert list(support.spells) == [3110001, 10000000]
    assert "support hero 1103009 joins at position 2" in caplog.text
    res.SerializeToString()


def test_the_second_stage_of_the_first_chapter_is_also_a_newbie_fight(
    reg, cfg, world
) -> None:
    _conn, _pid, _row_id, handlers, session = world
    assert int(cfg.stage(10010)["idx"]) == 2
    _entered(session, 10010)
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    assert [u.refer for u in res.team_base.units] == [HERO, SUPPORT]


def test_a_later_stage_of_the_first_chapter_gets_no_support(reg, cfg, world) -> None:
    """The variable's memo names stages 1-2 only, so idx 3 upwards fights alone."""
    _conn, _pid, _row_id, handlers, session = world
    assert int(cfg.stage(10020)["idx"]) not in (1, 2)
    _entered(session, 10020)
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    assert [u.refer for u in res.team_base.units] == [HERO]


def test_the_third_stage_of_the_first_chapter_gets_no_support(reg, cfg, world) -> None:
    """idx 3 is stage 10012, the first stage the memo's "stages 1-2" leaves out."""
    _conn, _pid, _row_id, handlers, session = world
    assert int(cfg.stage(10012)["idx"]) == 3
    _entered(session, 10012)
    res = handlers[(5, 2327)](
        session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2)
    )
    assert [u.refer for u in res.team_base.units] == [HERO]


def test_an_already_cleared_newbie_fight_gets_no_support(reg, cfg, world) -> None:
    conn, pid, _row_id, handlers, session = world
    upsert_level(conn, pid, NEWBIE_STAGE, star=1, count_delta=1)
    _entered(session)
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    assert [u.refer for u in res.team_base.units] == [HERO]


def test_a_lost_newbie_fight_still_gets_the_support(reg, cfg, world) -> None:
    """A levels row with star 0 is the loss Task 17 recorded, not a clear."""
    conn, pid, _row_id, handlers, session = world
    upsert_level(conn, pid, NEWBIE_STAGE, star=0, count_delta=1)
    _entered(session)
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    assert [u.refer for u in res.team_base.units] == [HERO, SUPPORT]


def test_a_team_query_outside_a_stage_gets_no_support(reg, cfg, world) -> None:
    """5_2327 is also sent from the line-up screen, where no 5_2201 has run."""
    _conn, _pid, _row_id, handlers, session = world
    assert session.data.get(level.PENDING_KEY) is None
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    assert [u.refer for u in res.team_base.units] == [HERO]


def test_the_support_hero_takes_the_first_free_position(reg, cfg, world) -> None:
    conn, pid, _row_id, handlers, session = world
    grant_hero(conn, pid, 101000, QUALITY, star=1, level=1)
    grant_hero(conn, pid, 102000, QUALITY, star=1, level=1)
    _entered(session)
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 101000, 102000, 0, 0, 0], fight_type=2))
    units = {int(u.position): int(u.refer) for u in res.team_base.units}
    assert units == {1: HERO, 2: 101000, 3: 102000, 4: SUPPORT}


def test_a_full_team_leaves_no_room_for_the_support(reg, cfg, world, caplog) -> None:
    """Six heroes fill places 1-6 and place 0 is the angel slot, so there is
    nowhere to put the npc: the fight runs as the player laid it out."""
    conn, pid, _row_id, handlers, session = world
    others = [101000, 102000, 103000, 104000, 105000]
    for entry in others:
        grant_hero(conn, pid, entry, QUALITY, star=1, level=1)
    _entered(session)
    with caplog.at_level("WARNING"):
        res = handlers[(5, 2327)](session, _req(reg, [0, HERO] + others, fight_type=2))
    assert [int(u.refer) for u in res.team_base.units] == [HERO] + others
    assert [int(u.type) for u in res.team_base.units] == [1] * 6
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert str(SUPPORT) in caplog.text


def test_a_missing_support_variable_fails_loud(reg, cfg, world, monkeypatch) -> None:
    """Task 6 rule: a missing config value raises naming the key, it is not
    guessed and not silently skipped."""
    _conn, _pid, _row_id, handlers, session = world
    monkeypatch.setattr(cfg, "variable", lambda key: None)
    _entered(session)
    with pytest.raises(KeyError, match="variables.NEW_FIGHT_HELP_HERO is missing"):
        handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))


def test_the_support_hero_does_not_count_towards_the_fight_ability(
    reg, cfg, world
) -> None:
    """team_base.fightAbility is the player's own power, shown on the end
    screen; the server's npc is not part of it."""
    _conn, _pid, _row_id, handlers, session = world
    _entered(session)
    res = handlers[(5, 2327)](session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=2))
    assert len(res.team_base.units) == 2
    assert res.team_base.fightAbility == 32        # the one owned hero's ability (O-W17-7)


def test_a_fight_outside_the_campaign_gets_no_support(reg, cfg, world, caplog) -> None:
    """The rule belongs to the campaign alone (FightType.MAIN_LINE_COPY = 2).

    A 5_2201 whose 5_2203 never arrives - the client dropped out of the fight,
    or the fight was abandoned - leaves its stage on the session, so a later
    5_2327 for a fight of another kind would otherwise be answered with the
    support hero of the newbie fights.
    """
    _conn, _pid, _row_id, handlers, session = world
    _entered(session)                              # a stale pending stage 10000
    with caplog.at_level("DEBUG"):
        res = handlers[(5, 2327)](
            session, _req(reg, [0, HERO, 0, 0, 0, 0, 0], fight_type=1)
        )
    assert [u.refer for u in res.team_base.units] == [HERO]
    assert "not the campaign" in caplog.text
