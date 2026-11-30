"""A guild of one: 5_2401 create, 5_2403 search, 5_2409 view, 5_2419 leave,
5_2427 announce, 5_2471 review (plan B2 Wave 5, task B3; O-W5-6)."""

import logging
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import guild
from server.modules.notify import IDENT_PLAYER, PLAYER_FIELDS
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
NOW = 1_800_000_000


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
    pid = create_player(conn, "stefan", "Stefan", guide_id=0, gold=1_000_000, diamond=5000)
    conn.execute("UPDATE players SET level = 30 WHERE id = ?", (pid,))
    conn.commit()
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, session


def _h(reg, settings, conn, cfg):
    return guild.handlers(reg, settings, conn, cfg, clock=lambda: NOW)


def _create(reg, h, session, name="Lions"):
    return h[(5, 2401)](session, reg.message_class("CreateGuildReq")(guild_name=name))


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _player_notes(reg, session):
    cls = reg.message_class("ClientNotification")
    out = []
    for service, cmd, msg in session.outbox:
        if (service, cmd) != (5, 2008):
            continue
        if not isinstance(msg, cls):
            msg = cls.FromString(msg)
        if msg.ident == IDENT_PLAYER:
            names = [n for i, n in enumerate(PLAYER_FIELDS) if msg.flags >> i & 1]
            out.append(dict(zip(names, msg.data)))
    return out


def test_create_below_30_refused(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET level = 29 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = _create(reg, _h(reg, settings, conn, cfg), session)
    assert "327957" in caplog.text
    assert res.guild.guild_id == 0
    assert int(_player(conn, pid)["guild_id"]) == 0
    assert int(_player(conn, pid)["diamond"]) == 5000
    assert conn.execute("SELECT count(*) FROM guilds").fetchone()[0] == 0
    res.SerializeToString()


def test_create_costs_3000_and_sets_guild_id(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    res = _create(reg, _h(reg, settings, conn, cfg), session)
    row = _player(conn, pid)
    assert int(row["diamond"]) == 2000
    assert int(row["guild_id"]) == res.guild.guild_id > 0
    g = res.guild
    assert (g.guild_name, g.level, g.exp, g.president_name) == ("Lions", 1, 0, "Stefan")
    assert (g.member_number, g.member_max, g.rank) == (1, 25, 1)
    assert [(m.player_id, m.role) for m in g.member] == [(pid, 1)]
    assert {b.building for b in g.buildings} >= {10000, 17000}
    assert 19000 not in {b.building for b in g.buildings}   # unlock_level 15
    notes = _player_notes(reg, session)
    assert {"guild_id": float(g.guild_id), "diamond": 2000.0} in notes
    # 14050 创建或加入一个公会 is done
    done = conn.execute(
        "SELECT done FROM events WHERE player_id = ? AND entry = 14050", (pid,)
    ).fetchone()
    assert done is not None and int(done["done"]) == 1
    res.SerializeToString()


def test_name_taken_refused_333603(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    other = create_player(conn, "other", "Other", guide_id=0, gold=0, diamond=0)
    conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (other, NOW))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = _create(reg, _h(reg, settings, conn, cfg), session)
    assert "333603" in caplog.text
    assert res.guild.guild_id == 0
    assert int(_player(conn, pid)["diamond"]) == 5000
    assert int(_player(conn, pid)["guild_id"]) == 0


def test_create_name_empty_or_too_long_refused(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        _create(reg, h, session, name="  ")
        _create(reg, h, session, name="x" * 13)
    assert "333604" in caplog.text and "333606" in caplog.text
    assert conn.execute("SELECT count(*) FROM guilds").fetchone()[0] == 0


def test_second_guild_refused_333570(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    first = _create(reg, h, session)
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = _create(reg, h, session, name="Tigers")
    assert "333570" in caplog.text
    assert res.guild.guild_id == first.guild.guild_id   # the current state
    assert int(_player(conn, pid)["diamond"]) == 2000
    assert conn.execute("SELECT count(*) FROM guilds").fetchone()[0] == 1


def test_create_without_diamonds_refused_327938(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET diamond = 2999 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = _create(reg, _h(reg, settings, conn, cfg), session)
    assert "327938" in caplog.text
    assert res.guild.guild_id == 0 and int(_player(conn, pid)["diamond"]) == 2999


def test_search_lists_only_own_guild(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    other = create_player(conn, "other", "Other", guide_id=0, gold=0, diamond=0)
    conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Others', ?)", (other, NOW))
    conn.commit()
    h = _h(reg, settings, conn, cfg)
    search = reg.message_class("QueryGuildReq")
    assert list(h[(5, 2403)](session, search(search_key="")).guilds) == []
    made = _create(reg, h, session)
    res = h[(5, 2403)](session, search(search_key=""))
    assert [g.guild_id for g in res.guilds] == [made.guild.guild_id]
    assert list(h[(5, 2403)](session, search(search_key="Oth")).guilds) == []
    res.SerializeToString()


def test_view_answers_guild_and_member(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    made = _create(reg, h, session)
    res = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert res.guild.guild_id == made.guild.guild_id
    assert (res.member.player_id, res.member.role, res.member.name) == (pid, 1, "Stefan")
    res.SerializeToString()


def test_leave_dissolves_and_sets_leave_time(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    res = h[(5, 2419)](session, reg.message_class("GuildLeaveReq")())
    assert (res.guild_level_time, res.return_diamond) == (NOW, 0)
    row = _player(conn, pid)
    assert (int(row["guild_id"]), int(row["guild_level_time"])) == (0, NOW)
    assert int(row["diamond"]) == 2000                     # nothing returned
    assert conn.execute("SELECT count(*) FROM guilds").fetchone()[0] == 0
    # the name is free again
    conn.execute("UPDATE players SET diamond = 3000 WHERE id = ?", (pid,))
    conn.commit()
    assert _create(reg, h, session).guild.guild_name == "Lions"
    res.SerializeToString()


def test_announcement_stored_and_too_long_refused(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    announce = reg.message_class("GuildAnnouncementReq")
    h[(5, 2427)](session, announce(announcement="hello"))
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        h[(5, 2427)](session, announce(announcement="y" * 51))
    assert "333607" in caplog.text
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert view.guild.guild_announcement == "hello"


def test_review_settings_stored(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    h[(5, 2471)](session, reg.message_class("GuildReviewReq")(is_review=1, review_lv=40))
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert (view.guild.is_review, view.guild.review_lv) == (1, 40)
