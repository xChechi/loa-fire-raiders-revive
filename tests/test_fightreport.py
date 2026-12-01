"""211_2251 FightReporterReq and 211_2263 FightReportersReq: stored reports of
the fights the server decides (arena, ancient arena, guild vault)."""

import random
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import angels_of, connect, create_player, grant_angel, grant_hero, heroes_of
from server.modules import fightreport, hero, team
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = int(datetime(2026, 11, 30, 10, 0).timestamp())
HERO = 100000
QUALITY = 10
ANGEL = 500000
# npc_group_info 170401 (stage 17040), the defenders run 17a sent.
NPCS = (1704001, 1704003, 1704002)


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, HERO, QUALITY, star=1, level=1)
    grant_angel(conn, pid, ANGEL, level=1, star=1)
    handlers = fightreport.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _attacker(reg, cfg, conn, pid):
    base = reg.message_class("ClientFightTeamBase")(id=pid, level=1, name="stefan")
    row = heroes_of(conn, pid)[0]
    # slot index 1 of the six-slot 7_3011.heroes -> position 2
    base.units.add().CopyFrom(team.build_fight_unit(reg, cfg, row, 2, conn=conn))
    base.units.add().CopyFrom(fightreport.angel_unit(reg, cfg, angels_of(conn, pid)[0]))
    return base


def _defender(reg, cfg, name="bot"):
    base = reg.message_class("ClientFightTeamBase")(id=0, level=51, name=name, avatar_type=2)
    for pos, npc in enumerate(NPCS, start=1):
        base.units.add().CopyFrom(hero.build_npc_fight_unit(reg, cfg, npc, pos))
    return base


def _save(reg, cfg, conn, pid, result=1, score=3, seed=1, name="bot"):
    return fightreport.save(
        reg, conn, pid, fightreport.FIGHT_TYPE_ARENA, _attacker(reg, cfg, conn, pid),
        [_defender(reg, cfg, name)], result, score, random.Random(seed), T0,
    )


def _one(reg, rid):
    return reg.message_class("FightReporterReq")(reporter_id=rid)


def test_save_then_query_round_trips(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    rid = _save(reg, cfg, conn, pid, result=1, score=3)
    res = handlers[(211, 2251)](session, _one(reg, rid))
    assert res.status == 0
    assert int(res.reporter_id) == rid
    assert res.fight_type == 5 and res.fight_mode == 0
    assert list(res.op) == []
    assert len(res.urandom) == 64 and all(0 <= v < 10000 for v in res.urandom)
    assert (res.fight_result, res.fight_score) == (1, 3)
    assert (res.max_tick, res.ticks, res.flag) == (0, 0, 0)
    row = conn.execute("SELECT * FROM fight_reports WHERE id = ?", (rid,)).fetchone()
    assert (row["player_id"], row["fight_type"], row["result"], row["score"]) == (pid, 5, 1, 3)
    assert row["created"] == T0
    res.SerializeToString()


def test_urandom_comes_from_the_given_rng(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    a = handlers[(211, 2251)](session, _one(reg, _save(reg, cfg, conn, pid, seed=7)))
    b = handlers[(211, 2251)](session, _one(reg, _save(reg, cfg, conn, pid, seed=7)))
    assert list(a.urandom) == list(b.urandom)


def test_unknown_reporter_refused_331022(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    res = handlers[(211, 2251)](session, _one(reg, 999))
    assert res.status == 331022
    assert list(res.teams) == []
    res.SerializeToString()


def test_other_players_reporter_refused_331022(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    other = create_player(conn, "bob", "bob", guide_id=0)
    grant_hero(conn, other, HERO, QUALITY)
    grant_angel(conn, other, ANGEL, level=1, star=1)
    rid = _save(reg, cfg, conn, other)
    assert handlers[(211, 2251)](session, _one(reg, rid)).status == 331022


def test_reporters_batch_skips_unknown(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    r1 = _save(reg, cfg, conn, pid, result=1, score=3, name="first")
    r2 = _save(reg, cfg, conn, pid, result=0, score=0, name="second")
    req = reg.message_class("FightReportersReq")(reporter_ids=[r2, 999, r1], fix=True)
    res = handlers[(211, 2263)](session, req)
    assert [int(r.reporter_id) for r in res.reporters] == [r2, r1]
    assert [r.teams[1].team.name for r in res.reporters] == ["second", "first"]
    assert [r.fight_result for r in res.reporters] == [0, 1]
    res.SerializeToString()


def test_report_teams_attacker_first(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    res = handlers[(211, 2251)](session, _one(reg, _save(reg, cfg, conn, pid)))
    assert len(res.teams) == 2
    att, dfd = res.teams[0].team, res.teams[1].team
    assert att.id == pid and att.name == "stefan"
    assert [(u.type, u.refer, u.position) for u in att.units] == [
        (1, HERO, 2), (2, ANGEL, 0)
    ]
    assert [(u.type, u.refer, u.position) for u in dfd.units] == [
        (3, 1704001, 1), (3, 1704003, 2), (3, 1704002, 3)
    ]


def test_angel_unit_shape(reg, cfg, world) -> None:
    conn, pid, _, _ = world
    u = fightreport.angel_unit(reg, cfg, angels_of(conn, pid)[0])
    assert (u.type, u.refer, u.position, u.star, u.level) == (2, ANGEL, 0, 1, 1)
    assert len(u.spells) == 8  # 2 spells then 6 auras
    assert u.HasField("unit")
    assert all(
        getattr(u.unit, fd.name) == 0
        for fd in u.unit.DESCRIPTOR.fields
        if fd.is_required and fd.type != fd.TYPE_MESSAGE
    )
    u.SerializeToString()


def test_query_teams_answers_empty(reg, cfg, world) -> None:
    # 211_2257 from a chat line's ancient-arena report (ChatRoom.lua:965-972).
    # ChatRoom:showClashPanel (:792-802) indexes msg.reporters[1].teams[1]
    # and raises on an empty list, so the empty answer carries 331022 in the
    # header: the client floats it and skips that listener (docs/protocol.md
    # "Encode rule"). FightQueryTeamsRes has no status field.
    conn, pid, handlers, session = world
    rid = _save(reg, cfg, conn, pid)
    req = reg.message_class("FightQueryTeamsReq")(reporter_ids=[rid, 999])
    res = handlers[(211, 2257)](session, req)
    assert list(res.reporters) == []
    assert session.reply_status == 331022
    res.SerializeToString()
