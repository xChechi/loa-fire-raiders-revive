"""Other-player views: 5_2033, 5_2077, 5_2465, 5_2591, 5_2745 (plan B2 Wave 5 B5)."""

from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import otherplayer
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = int(datetime(2026, 11, 30, 10, 0).timestamp())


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
    pid = create_player(conn, "stefan", "Stefan", guide_id=0)
    conn.execute(
        "UPDATE players SET level = 40, vip = 3, avatar = 100001, avatar_type = 1,"
        " last_god_level = 0 WHERE id = ?", (pid,),
    )
    conn.commit()
    grant_hero(conn, pid, 100000, quality=10, star=1, level=40)
    grant_hero(conn, pid, 104000, quality=30, star=3, level=40)
    grant_angel(conn, pid, 500000, level=1, star=1)
    handlers = otherplayer.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _req(reg, name, **fields):
    return reg.message_class(name)(**fields)


def _with_guild(conn, pid, name="Bulnax"):
    cur = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, ?, ?)", (pid, name, T0)
    )
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (cur.lastrowid, pid))
    conn.commit()
    return int(cur.lastrowid)


def test_simple_player_self(reg, world) -> None:
    conn, pid, handlers, session = world
    gid = _with_guild(conn, pid)
    res = handlers[(5, 2033)](session, _req(reg, "QuerySimplePlayerReq", playerId=pid))
    assert res.status == 0
    p = res.player
    assert (p.id, p.nickname, p.level, p.vip) == (pid, "Stefan", 40, 3)
    assert (p.guild, p.guild_name, p.guild_position) == (gid, "Bulnax", 1)
    assert p.nobility_level == 0  # the client's 平民 icon (ChallengeRoleDetailInfo.lua:574)
    assert (p.avatar, p.avatar_type) == (100001, 1)
    assert p.ability > 0 and p.total_ability == p.ability
    res.SerializeToString()  # every required field is set


def test_simple_player_without_guild_has_no_guild_name(reg, world) -> None:
    conn, pid, handlers, session = world
    res = handlers[(5, 2033)](session, _req(reg, "QuerySimplePlayerReq", playerId=pid))
    assert (res.player.guild, res.player.guild_name, res.player.guild_position) == (0, "", 0)


def test_simple_player_unknown_refused_335093(reg, world) -> None:
    conn, pid, handlers, session = world
    res = handlers[(5, 2033)](session, _req(reg, "QuerySimplePlayerReq", playerId=pid + 99))
    assert res.status == 335093
    res.SerializeToString()


def test_simple_player_for_a_leaderboard_bot(reg, cfg, world) -> None:
    """Run 17 row 9: the city leaderboard's Details sends 5_2033 with the
    row's objId (TopRight.lua:215 sets player_type 1, so
    ChallengeRoleDetailInfo.lua:57-61 always asks)."""
    from server.modules import arena, bots
    conn, pid, handlers, session = world
    obj = arena.BOT_OBJ_BASE + 7
    # no arena row yet: no ladder, no bot
    assert handlers[(5, 2033)](session, _req(reg, "QuerySimplePlayerReq", playerId=obj)).status == 335093
    conn.execute("UPDATE players SET arena_seed = 11 WHERE id = ?", (pid,))
    conn.execute("INSERT INTO arena (player_id, rank, best_rank, defence, day, rank_mail_day)"
                 " VALUES (?, 2001, 2001, '{\"heroes\": [100000, 0, 0, 0, 0, 0], \"angel\": 0}', '', '')",
                 (pid,))
    conn.commit()
    res = handlers[(5, 2033)](session, _req(reg, "QuerySimplePlayerReq", playerId=obj))
    b = bots.bot(reg, cfg, conn, pid, 7)
    assert res.status == 0
    p = res.player
    assert (p.id, p.nickname, p.level, p.ability) == (obj, b.nickname, b.level, b.power)
    assert (p.guild, p.guild_name, p.nobility_level) == (0, "", 0)
    assert (p.avatar, p.avatar_type) == (b.avatar, b.avatar_type)
    res.SerializeToString()
    # the rank the player holds is no bot
    conn.execute("UPDATE arena SET rank = 7 WHERE player_id = ?", (pid,))
    conn.commit()
    assert handlers[(5, 2033)](session, _req(reg, "QuerySimplePlayerReq", playerId=obj)).status == 335093


def test_ladder_board_lists_the_player_alone(reg, world) -> None:
    conn, pid, handlers, session = world

    def board(kind):
        return handlers[(5, 2465)](session, _req(reg, "PlayerLadderReq", type=kind))

    level = board(otherplayer.BOARD_LEVEL)
    assert level.type == otherplayer.BOARD_LEVEL
    assert [(r.rank, r.objId, r.nickname, r.score) for r in level.ladder_info] == [
        (1, pid, "Stefan", 40)
    ]
    assert (level.my_rank, level.my_score) == (1, 40)

    power = board(otherplayer.BOARD_POWER)
    assert len(power.ladder_info) == 1 and power.ladder_info[0].score > 0
    assert power.my_score == power.ladder_info[0].score

    # No guild: the guild board is empty.
    assert list(board(otherplayer.BOARD_GUILD).ladder_info) == []
    gid = _with_guild(conn, pid)
    guild = board(otherplayer.BOARD_GUILD)
    row = guild.ladder_info[0]
    assert (row.objId, row.nickname, row.guild_name, row.score) == (
        gid, "Stefan", "Bulnax", power.my_score,
    )

    conn.execute("UPDATE players SET last_god_level = 50010101 WHERE id = ?", (pid,))
    conn.commit()
    god = board(otherplayer.BOARD_GOD_PVE)
    assert [r.score for r in god.ladder_info] == [50010101]

    # The arena board is 7_3025 (TopView.lua:75-77); 5_2465 never carries type 3.
    arena = board(3)
    assert (arena.type, list(arena.ladder_info)) == (3, [])
    for res in (level, power, guild, god, arena):
        res.SerializeToString()


def test_ladder_counts_for_the_player(reg, world) -> None:
    conn, pid, handlers, session = world
    ask = handlers[(5, 2077)]
    res = ask(session, _req(reg, "LadderPlayerSimpleInfoReq", type=1, rank_player_id=pid))
    assert (res.hero_count, res.angel_count, res.total_star) == (2, 1, 4)
    other = ask(session, _req(reg, "LadderPlayerSimpleInfoReq", type=1, rank_player_id=pid + 1))
    assert (other.hero_count, other.angel_count, other.total_star) == (0, 0, 0)
    other.SerializeToString()


def test_bless_and_signet_views_empty_for_bots(reg, world) -> None:
    conn, pid, handlers, session = world
    # A bot's int32 player_id -rank (bots.Bot) reaches these uint32 fields
    # as whatever the client encodes; any id but the player's own is "other".
    for other in (pid + 1, 2**32 - 5):
        bless = handlers[(5, 2591)](session, _req(reg, "BlessQueryPlayersReq", id=other))
        assert list(bless.bless_infos) == []
        signet = handlers[(5, 2745)](session, _req(reg, "SignetForAnyPlayerReq", player_id=other))
        assert list(signet.heros) == []
        bless.SerializeToString()
        signet.SerializeToString()


def test_artifact_overview_of_another_player_empty(reg, world) -> None:
    # 150_2071 from the challenge panel's artifact button
    # (ChallengeRoleDetailInfo.lua:236-242): the 150_2072 listener opens
    # UI_ARTIFACT read-only (:387-391). ArtifactTotalPower reads
    # af_info.base_attrs, so af_info is present and empty, as the player's
    # own 5_2534 is with nothing equipped.
    conn, pid, handlers, session = world
    for other in (pid + 1, 2**32 - 5):
        req = _req(reg, "SpardaArtifactMainForAnyPlayerReq", owner=other, district=1)
        res = handlers[(150, 2071)](session, req)
        assert res.HasField("af_info")
        assert list(res.af_info.base_attrs) == [] and list(res.af_info.set_attrs) == []
        assert res.af_info.ability == 0
        assert list(res.equiped) == []
        assert session.reply_status == 0
        res.SerializeToString()
