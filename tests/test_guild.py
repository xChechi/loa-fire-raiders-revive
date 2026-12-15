"""A guild of one: 5_2401 create, 5_2403 search, 5_2409 view, 5_2419 leave,
5_2427 announce, 5_2471 review (plan B2 Wave 5, task B3; O-W5-6)."""

import logging
import sqlite3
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


# --- commit 2: research, activity, active rewards, the answered ids ---------

TRAIN_LINE = (11000, 3)          # 经验加成: level-1 row unlock_level 15, exp 60


def _guild_at(conn, pid, level, exp=0):
    conn.execute("UPDATE guilds SET level = ?, exp = ? WHERE owner = ?", (level, exp, pid))
    conn.commit()


def _donate(reg, h, session, donate_type, line=TRAIN_LINE):
    return h[(5, 2463)](session, reg.message_class("DonateGuildTechReq")(
        building=line[0], effect_type=line[1], donate_type=donate_type))


def test_donate_gold_5_a_day(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    for _ in range(5):
        _donate(reg, h, session, 1)
    assert int(_player(conn, pid)["gold"]) == 1_000_000 - 5 * 40000
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = _donate(reg, h, session, 1)
    assert "333615" in caplog.text
    assert int(_player(conn, pid)["gold"]) == 1_000_000 - 5 * 40000
    # 5 x 3 exp on a 60-exp level: level 1, exp 15 (the current state)
    assert (res.tech.level, res.tech.exp) == (1, 15)
    techs = h[(5, 2461)](session, reg.message_class("QueryGuildTechReq")())
    assert (techs.gold_donate_times, techs.diamond_donate_times) == (5, 0)
    assert [(t.building, t.effect_type, t.level, t.exp) for t in techs.techs] == [
        (11000, 3, 1, 15), (11000, 4, 1, 0)]
    # the 05:00 roll gives 5 more
    tomorrow = guild.handlers(reg, settings, conn, cfg, clock=lambda: NOW + 86400)
    assert tomorrow[(5, 2461)](session, reg.message_class("QueryGuildTechReq")()).gold_donate_times == 0
    techs.SerializeToString()


def test_donation_pays_300_guild_money(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    session.outbox.clear()
    res = _donate(reg, h, session, 2)
    row = _player(conn, pid)
    assert int(row["guild_money"]) == 300
    assert int(row["diamond"]) == 2000 - 500
    assert {"diamond": 1500.0, "guild_money": 300.0} in _player_notes(reg, session)
    assert (res.tech.building, res.tech.effect_type, res.tech.exp) == (11000, 3, 3)
    task = conn.execute(
        "SELECT progress, done FROM events WHERE player_id = ? AND entry = 14070", (pid,)
    ).fetchone()
    assert (int(task["progress"]), int(task["done"])) == (1, 1)
    res.SerializeToString()


def _level_ups(reg, session):
    cls = reg.message_class("NobilityLevelUpNotify")
    return [(m.oldLevel, m.newLevel) if isinstance(m, cls) else
            (cls.FromString(m).oldLevel, cls.FromString(m).newLevel)
            for s, c, m in session.outbox if (s, c) == (5, 2468)]


def _nobility(conn, pid):
    row = _player(conn, pid)
    return int(row["nobility_level"]), int(row["nobility_exp"])


def test_gold_donation_pays_300_guild_money_and_300_nobility(reg, settings, cfg, world) -> None:
    # O-W13-3 owner ruling (04-12-2026, Board card f-059ceb): both. The 300
    # 功勋 is paid as guild money (59) and as nobility exp (60); level 0 needs 300.
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    session.outbox.clear()
    res = _donate(reg, h, session, 1)
    assert int(_player(conn, pid)["guild_money"]) == 300
    assert _nobility(conn, pid) == (1, 0)
    assert {"nobility_level": 1.0, "nobility_exp": 0.0} in _player_notes(reg, session)
    assert _level_ups(reg, session) == [(0, 1)]
    res.SerializeToString()


def test_refused_donation_pays_no_nobility(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)                       # guild level 1 < 15: 333614
    session.outbox.clear()
    _donate(reg, h, session, 1)
    assert _nobility(conn, pid) == (0, 0)
    assert _level_ups(reg, session) == []
    assert not [n for n in _player_notes(reg, session) if "nobility_level" in n]


def test_failed_donation_rolls_back_nobility(reg, settings, cfg, world, monkeypatch) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    session.outbox.clear()

    def broken(*_a, **_k):
        raise ValueError("test failure")

    monkeypatch.setattr(guild.db, "spend", broken)
    with pytest.raises(ValueError):
        _donate(reg, h, session, 1)
    conn.commit()
    assert _nobility(conn, pid) == (0, 0)
    assert int(_player(conn, pid)["guild_money"]) == 0
    assert session.outbox == []


def test_donate_locked_tech_refused_333614(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)                       # guild level 1 < 15
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        _donate(reg, h, session, 1)
    assert "333614" in caplog.text
    assert int(_player(conn, pid)["gold"]) == 1_000_000
    assert int(_player(conn, pid)["guild_money"]) == 0


def _techs(reg, h, session):
    res = h[(5, 2461)](session, reg.message_class("QueryGuildTechReq")())
    res.SerializeToString()
    return [(t.building, t.effect_type, t.level, t.exp) for t in res.techs]


def test_research_lists_every_unlocked_line(reg, settings, cfg, world) -> None:
    """SociatyResearchBox.lua:71-83 draws a building locked when the answer
    has no tech for it, so a fresh guild gets every line its level has
    unlocked at level 1, exp 0 (DonateBox.lua:103-106 looks the row up at
    that level), and nothing above its level."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    assert _techs(reg, h, session) == []                   # guild level 1 < 15
    _guild_at(conn, pid, 18)
    assert _techs(reg, h, session) == [                    # unlock 17, 15, 18
        (10000, 1, 1, 0), (10000, 2, 1, 0), (11000, 3, 1, 0), (11000, 4, 1, 0),
        (21000, 7, 1, 0), (21000, 8, 1, 0)]
    _guild_at(conn, pid, 22)
    assert len(_techs(reg, h, session)) == 11


def test_research_shows_a_donated_line(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    gid = int(_player(conn, pid)["guild_id"])
    conn.execute(
        "INSERT INTO guild_techs (guild_id, building, effect_type, level, exp)"
        " VALUES (?, 11000, 4, 3, 7)", (gid,))
    conn.commit()
    assert _techs(reg, h, session) == [(11000, 3, 1, 0), (11000, 4, 3, 7)]


def test_donate_line_above_guild_level_refused_333614(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)                               # 10000 unlocks at 17
    assert (10000, 1) not in [t[:2] for t in _techs(reg, h, session)]
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        _donate(reg, h, session, 1, line=(10000, 1))
    assert "333614" in caplog.text
    assert int(_player(conn, pid)["gold"]) == 1_000_000


def test_donation_levels_the_tech(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    gid = int(_player(conn, pid)["guild_id"])
    conn.execute(
        "INSERT INTO guild_techs (guild_id, building, effect_type, level, exp)"
        " VALUES (?, 11000, 3, 1, 58)", (gid,))
    conn.commit()
    res = _donate(reg, h, session, 1)
    assert (res.tech.level, res.tech.exp) == (2, 1)       # 58 + 3 - 60


def test_donation_at_top_level_still_pays(reg, settings, cfg, world) -> None:
    """Client text ad0_alert_topLv: a maxed tech still takes donations, which
    pay 功勋 and count for tasks (Language_cn.lua:3823)."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 45)
    gid = int(_player(conn, pid)["guild_id"])
    conn.execute(
        "INSERT INTO guild_techs (guild_id, building, effect_type, level, exp)"
        " VALUES (?, 11000, 3, 20, 0)", (gid,))
    conn.commit()
    res = _donate(reg, h, session, 1)
    assert (res.tech.level, res.tech.exp) == (20, 0)
    assert int(_player(conn, pid)["guild_money"]) == 300


def test_guild_levels_from_activity(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    # ARENA_SCORE_CALC_ACTIVITY 0.02 arena points make 1 activity: 2 points = 100
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW) == 100
    # O-W10-1: 100 x max_member 25 (level 1) = 2500 -> 500 + 1000 = level 3, exp 1000
    g = conn.execute("SELECT level, exp FROM guilds WHERE owner = ?", (pid,)).fetchone()
    assert (int(g["level"]), int(g["exp"])) == (3, 1000)
    _guild_at(conn, pid, 1, 0)
    guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW)
    g = conn.execute("SELECT level, exp FROM guilds WHERE owner = ?", (pid,)).fetchone()
    assert (int(g["level"]), int(g["exp"])) == (3, 1000)
    # MAX_ARENA_SCORE_CALC_ACTIVITY 500 a day; 300 at level 3 x 26 = 7800
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 20, now=NOW) == 300
    g = conn.execute("SELECT level, exp FROM guilds WHERE owner = ?", (pid,)).fetchone()
    assert (int(g["level"]), int(g["exp"])) == (6, 2800)
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW) == 0
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert view.guild.tdy_total_actives == 12800          # 2500 + 2500 + 7800
    assert (view.member.activity_val, view.member.arena_activity_val) == (500, 500)
    task = conn.execute(
        "SELECT progress FROM events WHERE player_id = ? AND entry = 14060", (pid,)
    ).fetchone()
    assert int(task["progress"]) == 500


def test_activity_without_a_guild_counts_nothing(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW) == 0


def test_active_reward_once(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    claim = reg.message_class("ActiveRewardReq")
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        below = h[(5, 2475)](session, claim(index=0))
    assert "330245" in caplog.text and list(below.reward) == []
    # O-W10-2: the guild total is read, not the player's own 400.
    conn.execute(
        "INSERT OR REPLACE INTO guild_daily (player_id, day, activity, guild_activity)"
        " VALUES (?, ?, 400, 10000)", (pid, guild.today(NOW)))
    conn.commit()
    res = h[(5, 2475)](session, claim(index=0))
    assert res.index == 0 and len(res.reward) > 0
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        again = h[(5, 2475)](session, claim(index=0))
    assert "332034" in caplog.text and list(again.reward) == []
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert view.member.active_reward == 1
    res.SerializeToString()


def test_mall_view_answers_own_guild(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    made = _create(reg, h, session)
    res = h[(5, 2417)](session, reg.message_class("QueryGuildMallReq")())
    assert res.guild.guild_id == made.guild.guild_id
    assert [m.player_id for m in res.guild.member] == [pid]
    res.SerializeToString()


def _cook_extras(reg, h, session):
    out = []
    for key, req in (((5, 2409), "QueryGuildInfoReq"), ((5, 2417), "QueryGuildMallReq")):
        res = h[key](session, reg.message_class(req)())
        res.SerializeToString()
        out.append((res.guild.tech_picnic_small_effect, res.guild.tech_picnic_big_effect))
    return out


def test_guild_view_sends_the_cook_extras_from_level_18(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 18)
    assert _cook_extras(reg, h, session) == [(0, 1), (0, 1)]


def test_guild_view_below_18_sends_zero_extras(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 17)
    assert _cook_extras(reg, h, session) == [(0, 0), (0, 0)]


def test_kick_self_refused_333598(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = h[(5, 2421)](session, reg.message_class("GuildCleanReq")(player_id=pid))
    assert "333598" in caplog.text
    assert int(_player(conn, pid)["guild_id"]) > 0
    res.SerializeToString()


def test_answered_ids_change_nothing(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    made = _create(reg, h, session)
    before = tuple(_player(conn, pid))
    m = reg.message_class
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        answers = [
            h[(5, 2405)](session, m("GuildApplicationReq")(guild_id=99, op=1)),
            h[(5, 2407)](session, m("GuildCheckApplicationReq")(op_type=4, application_id=0)),
            h[(5, 2411)](session, m("QueryGuildTrainInfoReq")()),
            h[(5, 2413)](session, m("QueryGuildTraineeInfoReq")(trainee=77)),
            h[(5, 2415)](session, m("GuildTrainReq")(trainee=pid, train=1, refer_type=1, refer_id=1)),
            h[(5, 2423)](session, m("GuildTransferReq")(player_id=77)),
            h[(5, 2425)](session, m("GuildPromoteReq")(player_id=77, op=1)),
            h[(5, 2429)](session, m("GuildForceApplicationReq")()),
        ]
    for code in ("333574", "333576", "333571", "333579"):
        assert code in caplog.text
    for res in answers:
        res.SerializeToString()
    assert list(answers[1].member) == [] and list(answers[2].trainees) == []
    assert tuple(_player(conn, pid)) == before
    assert conn.execute("SELECT id FROM guilds").fetchall()[0][0] == made.guild.guild_id


# --- atomicity: the dispatcher never rolls back (server/net/server.py) ----------

def _fail_inserts_into(conn, table):
    conn.execute(f"CREATE TRIGGER fail_{table} BEFORE INSERT ON {table}"
                 " BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    conn.commit()


def test_create_failing_insert_keeps_the_diamonds(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    _fail_inserts_into(conn, "guilds")
    with pytest.raises(sqlite3.DatabaseError):
        _create(reg, _h(reg, settings, conn, cfg), session)
    conn.commit()                                  # the next handler's commit
    assert int(_player(conn, pid)["diamond"]) == 5000
    assert int(_player(conn, pid)["guild_id"]) == 0


def test_create_failing_spend_leaves_no_guild(reg, settings, cfg, world, monkeypatch) -> None:
    conn, pid, session = world

    def broken(*_a, **_k):
        raise ValueError("test failure")

    monkeypatch.setattr(guild.db, "spend", broken)
    with pytest.raises(ValueError):
        _create(reg, _h(reg, settings, conn, cfg), session)
    conn.commit()
    assert conn.execute("SELECT count(*) FROM guilds").fetchone()[0] == 0
    assert int(_player(conn, pid)["guild_id"]) == 0


def test_donate_failing_write_keeps_the_gold(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    _fail_inserts_into(conn, "guild_techs")
    with pytest.raises(sqlite3.DatabaseError):
        _donate(reg, h, session, 1)
    conn.commit()
    row = _player(conn, pid)
    assert (int(row["gold"]), int(row["guild_money"])) == (1_000_000, 0)
    assert guild.daily(conn, pid, NOW)["gold_donations"] == 0


def test_donate_failing_spend_writes_nothing(reg, settings, cfg, world, monkeypatch) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)

    def broken(*_a, **_k):
        raise ValueError("test failure")

    monkeypatch.setattr(guild.db, "spend", broken)
    with pytest.raises(ValueError):
        _donate(reg, h, session, 1)
    conn.commit()
    assert int(_player(conn, pid)["guild_money"]) == 0
    assert guild.daily(conn, pid, NOW)["gold_donations"] == 0
    assert conn.execute("SELECT count(*) FROM guild_techs").fetchone()[0] == 0


def test_arena_score_without_guild_row_saves_no_counter(reg, cfg, world) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET guild_id = 999 WHERE id = ?", (pid,))
    conn.commit()
    with pytest.raises(KeyError):
        guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW)
    conn.commit()
    assert guild.daily(conn, pid, NOW)["activity"] == 0


# --- Wave 6 A3: guild activity from spent energy (O-W6-7) -------------------

def test_energy_activity_capped_at_800_a_day(reg, settings, cfg, world) -> None:
    """USE_ENERGY_CALC_ACTIVITY 1 (1 energy = 1 activity), today's energy
    share capped by MAX_USE_ENERGY_CALC_ACTIVITY 800; the cap rolls at 05:00."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 600, now=NOW) == 600
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 600, now=NOW) == 200
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 6, now=NOW) == 0
    counters = guild.daily(conn, pid, NOW)
    assert (counters["activity"], counters["energy_activity"]) == (800, 800)
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 6, now=NOW + 86400) == 6


def test_arena_cap_ignores_energy_activity(reg, settings, cfg, world) -> None:
    """The arena's 500 cap applies to activity - energy_activity, so a day of
    spent energy leaves the arena its full share (500 + 800 = 1300)."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 1, 0)
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 800, now=NOW) == 800
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 20, now=NOW) == 500
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW) == 0
    counters = guild.daily(conn, pid, NOW)
    assert (counters["activity"], counters["energy_activity"]) == (1300, 800)
    task = conn.execute(
        "SELECT progress FROM events WHERE player_id = ? AND entry = 14060", (pid,)
    ).fetchone()
    assert int(task["progress"]) == 600      # task 14060's goal (events arg0)


def test_energy_activity_levels_the_guild(reg, settings, cfg, world) -> None:
    """The level steps are add_arena_score's: guild level 1 needs 500 exp,
    level 2 1000; 100 x 25 seats = 2500 from 450."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 1, 450)
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 100, now=NOW) == 100
    g = conn.execute("SELECT level, exp FROM guilds WHERE owner = ?", (pid,)).fetchone()
    assert (int(g["level"]), int(g["exp"])) == (3, 1450)


def test_member_row_splits_level_and_arena_activity(reg, settings, cfg, world) -> None:
    """SociatyMainSelectedBoxInfo2 shows level_activity_val (the energy share)
    and arena_activity_val apart; activity_val is the day's total."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    guild.add_energy_activity(conn, cfg, reg, session, pid, 120, now=NOW)
    guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW)
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    # energy 120 x 25 = 3000 (level 4, exp 0), then arena 100 x 26 = 2600
    assert view.guild.tdy_total_actives == 5600
    assert (view.member.activity_val, view.member.level_activity_val,
            view.member.arena_activity_val) == (220, 120, 100)
    view.SerializeToString()


# --- Wave 10 B1: empty seats mirror the player (O-W10-1, O-W10-2) ------------

def _guild_row(conn, pid):
    g = conn.execute("SELECT level, exp FROM guilds WHERE owner = ?", (pid,)).fetchone()
    return int(g["level"]), int(g["exp"])


def test_activity_credits_max_member_times_to_the_guild(reg, settings, cfg, world) -> None:
    """Level 1 has max_member 25: 100 activity credits 2500 to guilds.exp and
    to the day's guild total."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW) == 100
    total = conn.execute("SELECT exp FROM guilds WHERE owner = ?", (pid,)).fetchone()[0]
    assert total == 2500 - 500 - 1000                     # the level steps take 1500
    assert guild.daily(conn, pid, NOW)["guild_activity"] == 2500
    assert guild.daily(conn, pid, NOW)["activity"] == 100


def test_mirror_factor_is_read_at_the_level_before_the_add(reg, settings, cfg, world) -> None:
    """Level 14 (max_member 31), exp 6000: +100 credits 3100 -> 9100, level 14
    needs 9000 -> level 15 (max_member 32 is not used), exp 100."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 14, 6000)
    guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW)
    assert _guild_row(conn, pid) == (15, 100)
    assert guild.daily(conn, pid, NOW)["guild_activity"] == 3100


def test_personal_caps_and_task_stay_unmirrored(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 20, now=NOW) == 500
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 800, now=NOW) == 800
    assert guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW) == 0
    assert guild.add_energy_activity(conn, cfg, reg, session, pid, 1, now=NOW) == 0
    counters = guild.daily(conn, pid, NOW)
    assert (counters["activity"], counters["energy_activity"]) == (1300, 800)
    # 500 x 25 = 12500 (level 1 -> 7), then 800 x 28 (level 7) = 22400
    assert counters["guild_activity"] == 34900
    task = conn.execute(
        "SELECT progress FROM events WHERE player_id = ? AND entry = 14060", (pid,)
    ).fetchone()
    assert int(task["progress"]) == 600      # task 14060's goal, personal


def test_guild_reaches_15_from_one_full_day_twice(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    for day in (NOW, NOW + 86400):
        assert guild.add_arena_score(conn, cfg, reg, session, pid, 20, now=day) == 500
        assert guild.add_energy_activity(conn, cfg, reg, session, pid, 800, now=day) == 800
    assert _guild_row(conn, pid)[0] >= 15
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert 19000 in {b.building for b in view.guild.buildings}     # the Academy, level 15


def _seed_day(conn, pid, activity, guild_activity):
    conn.execute(
        "INSERT OR REPLACE INTO guild_daily (player_id, day, activity, guild_activity)"
        " VALUES (?, ?, ?, ?)", (pid, guild.today(NOW), activity, guild_activity))
    conn.commit()


def test_active_reward_reads_the_guild_total(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _seed_day(conn, pid, 400, 10000)
    res = h[(5, 2475)](session, reg.message_class("ActiveRewardReq")(index=0))
    assert len(res.reward) > 0
    assert guild.daily(conn, pid, NOW)["active_rewards"] == 1
    view = h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert view.guild.tdy_total_actives == 10000


def test_active_reward_below_the_guild_total_refused_330245(
        reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _seed_day(conn, pid, 10000, 9999)
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = h[(5, 2475)](session, reg.message_class("ActiveRewardReq")(index=0))
    assert "330245" in caplog.text and list(res.reward) == []
    assert guild.daily(conn, pid, NOW)["active_rewards"] == 0


def test_failed_activity_save_rolls_back_the_guild_exp(reg, settings, cfg, world) -> None:
    """With commit=True a raise in _save_daily rolls the guild's exp back."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _fail_inserts_into(conn, "guild_daily")
    for add in (lambda: guild.add_arena_score(conn, cfg, reg, session, pid, 2, now=NOW),
                lambda: guild.add_energy_activity(conn, cfg, reg, session, pid, 10, now=NOW)):
        with pytest.raises(sqlite3.DatabaseError):
            add()
        assert not conn.in_transaction
        conn.commit()                              # the next handler's commit
        assert _guild_row(conn, pid) == (1, 0)
        assert conn.execute("SELECT count(*) FROM guild_daily").fetchone()[0] == 0


# --- Wave 7 B1: 5_2699 rename (O-W7-3) ---------------------------------------

def _rename(reg, h, session, name):
    return h[(5, 2699)](session, reg.message_class("ChangeGuildNameReq")(name=name))


def _rich(conn, pid, diamond=10_000):
    conn.execute("UPDATE players SET diamond = ? WHERE id = ?", (diamond, pid))
    conn.commit()


def test_rename_charges_6000_and_stores_the_name(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    made = _create(reg, h, session)
    _rich(conn, pid)
    session.outbox.clear()
    res = _rename(reg, h, session, "  Tigers ")
    assert session.reply_status == 0
    assert int(_player(conn, pid)["diamond"]) == 4000
    row = conn.execute("SELECT name FROM guilds WHERE id = ?", (made.guild.guild_id,)).fetchone()
    assert row["name"] == "Tigers"
    assert {"diamond": 4000.0} in _player_notes(reg, session)
    assert res.SerializeToString() == b""


def _name_pushes(reg, session):
    cls = reg.message_class("GuildNameChangeNotify")
    return [(m if isinstance(m, cls) else cls.FromString(m)).guild_name
            for s, c, m in session.outbox if (s, c) == (5, 2474)]


# --- Wave 10 B1: the new guild's name reaches the profile (O-W10-10) ---------

def test_create_pushes_the_guild_name_5_2474(reg, settings, cfg, world) -> None:
    """guild_name is no ident-1 field, so create pushes 5_2474 after its
    5_2008 (RPGGame.lua:1137-1140 -> MyGroupInfoUI.lua:201-203)."""
    conn, pid, session = world
    _create(reg, _h(reg, settings, conn, cfg), session)
    ids = [(s, c) for s, c, _m in session.outbox]
    assert _name_pushes(reg, session) == ["Lions"]
    assert (5, 2008) in ids and ids.index((5, 2008)) < ids.index((5, 2474))
    for s, c, m in session.outbox:
        m.SerializeToString()


def test_refused_create_pushes_no_name(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET level = 29 WHERE id = ?", (pid,))
    conn.commit()
    _create(reg, _h(reg, settings, conn, cfg), session)
    assert _name_pushes(reg, session) == []


def test_failed_create_pushes_no_name(reg, settings, cfg, world, monkeypatch) -> None:
    conn, pid, session = world

    def broken(*_a, **_k):
        raise ValueError("test failure")

    monkeypatch.setattr(guild.db, "spend", broken)
    with pytest.raises(ValueError):
        _create(reg, _h(reg, settings, conn, cfg), session)
    assert _name_pushes(reg, session) == []


def test_rename_pushes_the_new_name_5_2474(reg, settings, cfg, world) -> None:
    # RPGGame.lua:1137-1140 caches msg.guild_name in g_roleData.player, which
    # MyGroupInfoUI.lua:201 shows; without the push it stays stale.
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid)
    session.outbox.clear()
    _rename(reg, h, session, " Tigers ")
    assert _name_pushes(reg, session) == ["Tigers"]
    for s, c, m in session.outbox:
        m.SerializeToString()


def test_refused_or_failed_rename_pushes_no_name(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid, 5999)
    session.outbox.clear()
    _rename(reg, h, session, "Tigers")
    assert session.reply_status == 327938
    assert _name_pushes(reg, session) == []
    _rich(conn, pid)
    conn.execute("CREATE TRIGGER fail_rename BEFORE UPDATE OF name ON guilds"
                 " BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    conn.commit()
    session.reply_status = 0
    with pytest.raises(sqlite3.DatabaseError):
        _rename(reg, h, session, "Tigers")
    conn.commit()
    assert _name_pushes(reg, session) == []


def test_rename_shows_in_the_guild_view(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid)
    _rename(reg, h, session, "Tigers")
    assert h[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")()).guild.guild_name == "Tigers"
    assert h[(5, 2417)](session, reg.message_class("QueryGuildMallReq")()).guild.guild_name == "Tigers"


def test_rename_short_diamonds_refused_327938_in_header(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid, 5999)
    session.outbox.clear()
    with caplog.at_level(logging.WARNING, logger="loa.guild"):
        res = _rename(reg, h, session, "Tigers")
    assert session.reply_status == 327938 and "327938" in caplog.text
    assert int(_player(conn, pid)["diamond"]) == 5999
    assert conn.execute("SELECT name FROM guilds").fetchone()["name"] == "Lions"
    assert session.outbox == []
    res.SerializeToString()


def test_rename_empty_and_too_long_refused(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid)
    for name, code in (("   ", 333604), ("", 333604), ("x" * 13, 333606)):
        session.reply_status = 0
        _rename(reg, h, session, name)
        assert session.reply_status == code, name
    assert int(_player(conn, pid)["diamond"]) == 10_000
    assert conn.execute("SELECT name FROM guilds").fetchone()["name"] == "Lions"


def test_rename_to_current_name_refused_333603(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid)
    _rename(reg, h, session, "Lions")
    assert session.reply_status == 333603
    other = create_player(conn, "other", "Other", guide_id=0, gold=0, diamond=0)
    conn.execute("INSERT INTO guilds (owner, name, created) VALUES (?, 'Bears', ?)", (other, NOW))
    conn.commit()
    session.reply_status = 0
    _rename(reg, h, session, "Bears")
    assert session.reply_status == 333603
    assert int(_player(conn, pid)["diamond"]) == 10_000


def test_rename_without_guild_refused_333569(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    _rich(conn, pid)
    res = _rename(reg, _h(reg, settings, conn, cfg), session, "Tigers")
    assert session.reply_status == 333569
    assert int(_player(conn, pid)["diamond"]) == 10_000
    res.SerializeToString()


def test_failed_rename_rolls_back_charge_and_name(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _rich(conn, pid)
    conn.execute("CREATE TRIGGER fail_rename BEFORE UPDATE OF name ON guilds"
                 " BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    conn.commit()
    session.outbox.clear()
    with pytest.raises(sqlite3.DatabaseError):
        _rename(reg, h, session, "Tigers")
    conn.commit()                                  # the next handler's commit
    assert int(_player(conn, pid)["diamond"]) == 10_000
    assert conn.execute("SELECT name FROM guilds").fetchone()["name"] == "Lions"
    assert session.outbox == []


# --- Wave 7 B1: 5_2817 mass mail (O-W7-4) ------------------------------------

def _mass_mail(reg, h, session, content):
    return h[(5, 2817)](session, reg.message_class("PresidentMassMailReq")(content=content))


def _mail_notes(reg, session):
    from server.modules.notify import IDENT_MAIL

    cls = reg.message_class("ClientNotification")
    return [m for s, c, m in session.outbox
            if (s, c) == (5, 2008) and (m if isinstance(m, cls) else cls.FromString(m)).ident
            == IDENT_MAIL]


def test_mass_mail_reaches_the_player_with_sender_and_subject(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    session.outbox.clear()
    res = _mass_mail(reg, h, session, "Fight at 20:00")
    assert session.reply_status == 0
    rows = conn.execute("SELECT * FROM mails WHERE player_id = ?", (pid,)).fetchall()
    assert [(r["entry"], r["sender"], r["subject"], r["body"], r["attachments"])
            for r in rows] == [(101300, "Stefan", "Lions", "Fight at 20:00", "[]")]
    assert int(rows[0]["expires"]) == int(rows[0]["created"]) + 7 * 86400
    assert len(_mail_notes(reg, session)) == 1
    assert res.SerializeToString() == b""


def test_mass_mail_over_70_refused_327681(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    session.outbox.clear()
    _mass_mail(reg, h, session, "字" * 70)
    assert session.reply_status == 0
    for content in ("字" * 71, ""):
        session.reply_status = 0
        with caplog.at_level(logging.WARNING, logger="loa.guild"):
            _mass_mail(reg, h, session, content)
        assert session.reply_status == 327681, content
    assert "327681" in caplog.text
    assert conn.execute("SELECT count(*) FROM mails").fetchone()[0] == 1


def test_mass_mail_of_only_spaces_refused_327681(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    session.outbox.clear()
    _mass_mail(reg, h, session, "   ")
    assert session.reply_status == 327681
    assert conn.execute("SELECT count(*) FROM mails").fetchone()[0] == 0
    assert session.outbox == []
    session.reply_status = 0
    _mass_mail(reg, h, session, "  Fight at 20:00 ")
    assert session.reply_status == 0
    assert conn.execute("SELECT body FROM mails").fetchone()["body"] == "Fight at 20:00"


def test_mass_mail_without_guild_refused(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    res = _mass_mail(reg, _h(reg, settings, conn, cfg), session, "hello")
    assert session.reply_status == 333569
    assert conn.execute("SELECT count(*) FROM mails").fetchone()[0] == 0
    assert session.outbox == []
    res.SerializeToString()


def test_failed_mass_mail_leaves_no_mail_and_no_push(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _fail_inserts_into(conn, "mails")
    session.outbox.clear()
    with pytest.raises(sqlite3.DatabaseError):
        _mass_mail(reg, h, session, "hello")
    conn.commit()                                  # the next handler's commit
    assert conn.execute("SELECT count(*) FROM mails").fetchone()[0] == 0
    assert session.outbox == []


# --- Wave 17 B1: live hero push on a nobility level-up (O-W17-15) -------------
def _noble_heroes(conn, pid, level, exp):
    from server.db import grant_hero

    for entry in (100000, 101000):
        grant_hero(conn, pid, entry, 10, star=1, level=1)
    conn.execute("UPDATE players SET nobility_level = ?, nobility_exp = ? WHERE id = ?",
                 (level, exp, pid))
    conn.commit()


def _hero_notes(reg, session):
    from server.modules.notify import HERO_FIELDS, IDENT_HERO

    cls = reg.message_class("ClientNotification")
    out = []
    for service, cmd, msg in session.outbox:
        if (service, cmd) != (5, 2008):
            continue
        if not isinstance(msg, cls):
            msg = cls.FromString(msg)
        if msg.ident == IDENT_HERO:
            names = [n for i, n in enumerate(HERO_FIELDS) if msg.flags >> i & 1]
            out.append((int(msg.refer), dict(zip(names, msg.data))))
    return out


def test_donation_level_up_pushes_heroes(reg, settings, cfg, world) -> None:
    """Nobility 1 with 1300 of 1500 exp, +300 from a gold donation: level 2,
    whose type-1 row is agility +50; every hero is re-pushed live."""
    from server.modules import hero

    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    _noble_heroes(conn, pid, 1, 1300)
    session.outbox.clear()
    _donate(reg, h, session, 1)
    assert _nobility(conn, pid) == (2, 100)
    assert _level_ups(reg, session) == [(1, 2)]
    notes = _hero_notes(reg, session)
    assert [entry for entry, _ in notes] == [100000, 101000]
    for entry, fields in notes:
        row = conn.execute("SELECT * FROM heroes WHERE player_id = ? AND entry = ?",
                           (pid, entry)).fetchone()
        built = hero.build_client_hero_with_runes(
            reg, cfg, row, hero.runes_of(conn, row), conn=conn)
        assert "agility" in fields and "ability" in fields
        assert fields["agility"] == pytest.approx(built.unit.agility)
        assert fields["agility"] == pytest.approx(built.base_unit.agility + 50)
        assert fields["ability"] == built.ability


def test_donation_without_stat_level_pushes_no_hero(reg, settings, cfg, world) -> None:
    """2 -> 3: level 3 is the shop-slot row (type 2), no hero stat changes."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    _noble_heroes(conn, pid, 2, 1200)
    session.outbox.clear()
    _donate(reg, h, session, 1)
    assert _nobility(conn, pid) == (3, 0)
    assert _level_ups(reg, session) == [(2, 3)]
    assert _hero_notes(reg, session) == []


def test_failed_donation_pushes_nothing(reg, settings, cfg, world, monkeypatch) -> None:
    """Rule 9: the hero push raising after the nobility notifies were queued
    rolls the donation back and trims the outbox."""
    from server.modules import hero

    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    _noble_heroes(conn, pid, 1, 1300)
    session.outbox.clear()

    def broken(*_a, **_k):
        raise ValueError("test failure")

    monkeypatch.setattr(hero, "push_all", broken, raising=False)
    with pytest.raises(ValueError):
        _donate(reg, h, session, 1)
    conn.commit()
    row = _player(conn, pid)
    assert _nobility(conn, pid) == (1, 1300)
    assert (int(row["gold"]), int(row["guild_money"])) == (1_000_000, 0)
    assert guild.daily(conn, pid, NOW)["gold_donations"] == 0
    assert session.outbox == []


# --- run 39 N39-02: the Academy after a gold donation ----------------------

RESEARCH_PANEL = STOCK / "assets/scripts/app/game/view/ui/sociaty/sociatyResearch/SociatyResearchPanel.lua"


def test_academy_answers_after_a_donation_keep_the_shape_the_listeners_read(
        reg, settings, cfg, world) -> None:
    """N39-02: after a gold donation to (11000, 3) the client raised at
    SociatyResearchPanel.lua:67 and the card stayed 0/60. The server side is
    pinned here: 5_2464 carries the donated tech at its new exp, and the
    next 5_2462, decoded from the wire, lists every unlocked line with all four
    ClientGuildTech fields and today's counts (SociatyResearchPanel.lua:62-73,
    SociatyResearchDonatePanel.lua:109-120, SociatyResearchDonatePopup.lua:365-374)."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 15)
    res = _donate(reg, h, session, 1)
    wire = reg.message_class("DonateGuildTechRes")()
    wire.ParseFromString(res.SerializeToString())
    assert (wire.tech.building, wire.tech.effect_type, wire.tech.level, wire.tech.exp) == (
        11000, 3, 1, 3)
    raw = h[(5, 2461)](session, reg.message_class("QueryGuildTechReq")()).SerializeToString()
    techs = reg.message_class("QueryGuildTechRes")()
    techs.ParseFromString(raw)
    assert [(t.building, t.effect_type, t.level, t.exp) for t in techs.techs] == [
        (11000, 3, 1, 3), (11000, 4, 1, 0)]
    for t in techs.techs:
        assert all(t.HasField(f) for f in ("building", "effect_type", "level", "exp"))
    assert (techs.gold_donate_times, techs.diamond_donate_times, techs.donate_cooldown) == (
        1, 0, 0)


def _lua_research_answer(res) -> str:
    rows = ", ".join(
        f"{{building = {t.building}, effect_type = {t.effect_type}, level = {t.level},"
        f" exp = {t.exp}}}" for t in res.techs)
    return (f"{{techs = {{{rows}}}, gold_donate_times = {res.gold_donate_times},"
            f" diamond_donate_times = {res.diamond_donate_times},"
            f" donate_cooldown = {res.donate_cooldown}}}")


@pytest.mark.skipif(__import__("shutil").which("luajit") is None, reason="luajit not on PATH")
def test_stock_research_listener_takes_the_answer_after_a_donation(
        reg, settings, cfg, world, tmp_path) -> None:
    """The stock SociatyResearchPanel:onReceive, run in LuaJIT (interpreted and
    hot, 200 calls), on the server's 5_2462 after a donation: every card gets
    its building's techs and nothing raises. So the :67 'insert' error of
    N39-02 is not caused by the answer's shape (request REQ2-server-1)."""
    import re
    import subprocess

    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _guild_at(conn, pid, 22)
    _donate(reg, h, session, 1)
    res = h[(5, 2461)](session, reg.message_class("QueryGuildTechReq")())
    src = RESEARCH_PANEL.read_text(encoding="utf-8").replace("\r\n", "\n")
    body = re.search(r"function SociatyResearchPanel:onReceive\(evt, rs\)\n.*?\nend\n",
                     src, re.S).group(0)
    buildings = sorted({str(t.building) for t in res.techs})
    script = tmp_path / "probe.lua"
    script.write_text(
        "local SociatyResearchPanel = {}\n" + body +
        "local got = {}\n"
        "local items = {}\n"
        f"local ids = {{{', '.join(repr(b) for b in buildings)}}}\n"
        "for _, id in ipairs(ids) do items[id] = {setData = function(_, techs)"
        " got[id] = techs and #techs or 0 end} end\n"
        "local panel = {itemsId = ids, items = items}\n"
        f"local rs = {_lua_research_answer(res)}\n"
        "for _ = 1, 200 do SociatyResearchPanel.onReceive(panel, '5_2462', rs) end\n"
        "for _, id in ipairs(ids) do io.write(id, '=', got[id], ' ') end\n",
        encoding="utf-8")
    out = subprocess.run(["luajit", str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    per_building = {}
    for t in res.techs:
        per_building[str(t.building)] = per_building.get(str(t.building), 0) + 1
    assert out.stdout.split() == [f"{b}={per_building[b]}" for b in buildings]
