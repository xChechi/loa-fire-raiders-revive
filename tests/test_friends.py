"""Friends with the arena bots (plan B2 Wave 6 B1, O-W6-1): 5_2605-5_2619."""

import logging
import sqlite3
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero
from server.modules import bots, friends, notify
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = 1_796_000_000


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
    conn.execute("UPDATE players SET arena_seed = 11, level = 30 WHERE id = ?", (pid,))
    conn.execute("INSERT INTO arena (player_id, rank, best_rank, defence, day, rank_mail_day)"
                 " VALUES (?, 2001, 2001, '{\"heroes\": [100000, 0, 0, 0, 0, 0], \"angel\": 0}',"
                 " '', '')", (pid,))
    conn.commit()
    grant_hero(conn, pid, 100000, quality=10, star=1, level=30)     # bots.bot needs one
    handlers = friends.handlers(reg, settings, conn, cfg, clock=lambda: T0)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _bot(reg, cfg, conn, pid, rank):
    return bots.bot(reg, cfg, conn, pid, rank)


def _apply(reg, world, nickname):
    _, _, handlers, session = world
    return handlers[(5, 2613)](session, _req(reg, "FriendApplyReq", nickname=nickname))


def _friend_rows(conn, pid):
    return conn.execute(
        "SELECT * FROM friends WHERE player_id = ? ORDER BY friend_id", (pid,)
    ).fetchall()


def _add_rows(conn, pid, ranks):
    for r in ranks:
        conn.execute(
            "INSERT INTO friends (player_id, friend_id, name, level, avatar, avatar_type, added)"
            " VALUES (?, ?, ?, 30, 1, 2, ?)", (pid, bots.BOT_OBJ_BASE + r, f"Bot {r}", T0 + r))
    conn.commit()


def test_handlers_are_the_friend_ids(reg, world) -> None:
    _, _, handlers, _ = world
    assert set(handlers) == {(5, c) for c in (2605, 2607, 2609, 2611, 2613, 2615, 2617, 2619)}


def test_query_lists_friends_offline_and_no_applications(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    res = handlers[(5, 2611)](session, _req(reg, "FriendQueryReq"))
    assert type(res) is reg.message_class("FriendQueryRes")
    assert list(res.friends) == [] and list(res.apply_friends) == []
    assert res.SerializeToString() == b""
    b = _bot(reg, cfg, conn, pid, 4)
    _apply(reg, world, b.nickname)
    res = handlers[(5, 2611)](session, _req(reg, "FriendQueryReq"))
    assert len(res.friends) == 1 and list(res.apply_friends) == []
    p = res.friends[0]
    assert (p.id, p.name, p.level, p.avatar, p.avatar_type) == (
        b.player_id, b.nickname, b.level, b.avatar, b.avatar_type)
    # FriendsInfoItem.lua:140 compares online == false and :150 guild_id == 0,
    # so both are sent, not left nil.
    for field in ("guild_id", "guild_name", "online", "has_new_talk"):
        assert p.HasField(field), field
    assert (p.guild_id, p.guild_name, p.online, p.has_new_talk) == (0, "", False, False)
    assert type(res).FromString(res.SerializeToString()) == res


def test_apply_bot_name_adds_friend_and_pushes_reply(reg, cfg, world) -> None:
    conn, pid, _, session = world
    b = _bot(reg, cfg, conn, pid, 4)
    res = _apply(reg, world, b.nickname)
    assert type(res) is reg.message_class("FriendApplyRes")
    assert res.SerializeToString() == b""
    rows = _friend_rows(conn, pid)
    assert [(r["friend_id"], r["name"], r["level"], r["avatar"], r["avatar_type"], r["added"])
            for r in rows] == [(b.player_id, b.nickname, b.level, b.avatar, b.avatar_type, T0)]
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008)]
    push = session.outbox[0][2]
    assert (push.ident, push.refer, list(push.data)) == (notify.IDENT_FRIENDS, b.player_id, [1.0])
    assert push.flags == 0b100                       # the reply bit only


@pytest.mark.parametrize("case", ["unknown", "own", "held_rank", "no_arena", "not_a_number"])
def test_apply_unknown_name_warns_327960_and_adds_nothing(reg, cfg, world, caplog, case) -> None:
    conn, pid, _, session = world
    name = {"unknown": "Nobody 5", "own": "stefan", "not_a_number": "Medusa x"}.get(case)
    if case == "held_rank":
        name = _bot(reg, cfg, conn, pid, 9).nickname
        conn.execute("UPDATE arena SET rank = 9 WHERE player_id = ?", (pid,))
    elif case == "no_arena":
        name = _bot(reg, cfg, conn, pid, 9).nickname
        conn.execute("DELETE FROM arena WHERE player_id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.friends"):
        res = _apply(reg, world, name)
    assert res.SerializeToString() == b""
    assert _friend_rows(conn, pid) == []
    assert session.outbox == []
    code = "338096" if case == "own" else "327960"
    assert [r.levelno for r in caplog.records if code in r.getMessage()] == [logging.WARNING]


def test_apply_twice_warns_338072(reg, cfg, world, caplog) -> None:
    conn, pid, _, session = world
    b = _bot(reg, cfg, conn, pid, 4)
    _apply(reg, world, b.nickname)
    session.outbox.clear()
    with caplog.at_level(logging.WARNING, logger="loa.friends"):
        res = _apply(reg, world, b.nickname)
    assert res.SerializeToString() == b""
    assert len(_friend_rows(conn, pid)) == 1 and session.outbox == []
    assert "338072" in caplog.text


def test_apply_at_50_friends_warns_338074(reg, cfg, world, caplog) -> None:
    conn, pid, _, session = world
    assert int(cfg.variable("FRIEND_SIZE")) == 50
    _add_rows(conn, pid, range(100, 150))
    b = _bot(reg, cfg, conn, pid, 4)
    with caplog.at_level(logging.WARNING, logger="loa.friends"):
        _apply(reg, world, b.nickname)
    assert len(_friend_rows(conn, pid)) == 50 and session.outbox == []
    assert "338074" in caplog.text


def test_verify_friend_0_stranger_3(reg, cfg, world) -> None:
    conn, pid, handlers, session = world
    b = _bot(reg, cfg, conn, pid, 4)
    verify = lambda i: handlers[(5, 2619)](session, _req(reg, "FriendVerifyReq", id=i))
    res = verify(b.player_id)
    assert type(res) is reg.message_class("FriendVerifyRes")
    assert res.HasField("friend_status") and res.friend_status == 3
    _apply(reg, world, b.nickname)
    assert verify(b.player_id).friend_status == 0
    assert verify(bots.BOT_OBJ_BASE + 5).friend_status == 3


def test_delete_removes_friend_and_talks(reg, cfg, world, caplog) -> None:
    conn, pid, handlers, session = world
    _add_rows(conn, pid, [4, 5])
    for f in (4, 5):
        conn.execute("INSERT INTO friend_talks (player_id, friend_id, speaker, content, created)"
                     " VALUES (?, ?, ?, 'hi', ?)", (pid, bots.BOT_OBJ_BASE + f, pid, T0))
    conn.commit()
    fid = bots.BOT_OBJ_BASE + 4
    res = handlers[(5, 2607)](session, _req(reg, "FriendDelReq", id=fid))
    assert type(res) is reg.message_class("FriendDelRes") and res.SerializeToString() == b""
    assert [r["friend_id"] for r in _friend_rows(conn, pid)] == [bots.BOT_OBJ_BASE + 5]
    assert [r[0] for r in conn.execute("SELECT friend_id FROM friend_talks")] == [
        bots.BOT_OBJ_BASE + 5]
    # No ident-20 push (run 20 row 2): the 5_2608 listener re-asks 5_2611 and a
    # `del` push would make the open window re-ask it again before the answer,
    # which leaves MMNetManager:cacheSend's 6 s timer armed (c00160).
    assert session.outbox == []
    # Not a friend (any more): a WARNING, nothing changes, no push.
    with caplog.at_level(logging.WARNING, logger="loa.friends"):
        res = handlers[(5, 2607)](session, _req(reg, "FriendDelReq", id=fid))
    assert res.SerializeToString() == b"" and session.outbox == []
    assert len(_friend_rows(conn, pid)) == 1
    assert "338073" in caplog.text


@pytest.mark.parametrize("key,req_name,res_name", [
    ((5, 2605), "FriendAddReq", "FriendAddRes"),
    ((5, 2617), "FriendCancelApplyReq", "FriendCancelApplyRes"),
])
def test_accept_without_application_changes_nothing(reg, world, caplog, key, req_name,
                                                    res_name) -> None:
    conn, pid, handlers, session = world
    before = list(conn.iterdump())
    with caplog.at_level(logging.WARNING, logger="loa.friends"):
        res = handlers[key](session, _req(reg, req_name, id=bots.BOT_OBJ_BASE + 4))
    assert type(res) is reg.message_class(res_name) and res.SerializeToString() == b""
    assert list(conn.iterdump()) == before and session.outbox == []
    assert [r.levelno for r in caplog.records if "338073" in r.getMessage()] == [logging.WARNING]


def _then_raise(monkeypatch, module, name):
    real = getattr(module, name)

    def wrapped(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("forced")

    monkeypatch.setattr(module, name, wrapped)


def test_failed_apply_rolls_back_row_and_push(reg, cfg, world, monkeypatch) -> None:
    conn, pid, _, session = world
    b = _bot(reg, cfg, conn, pid, 4)
    _then_raise(monkeypatch, notify, "friends_changed")
    with pytest.raises(RuntimeError):
        _apply(reg, world, b.nickname)
    conn.commit()                                   # any later commit on the connection
    assert _friend_rows(conn, pid) == []
    assert session.outbox == []


def test_failed_delete_rolls_back_rows(reg, world) -> None:
    conn, pid, handlers, session = world
    _add_rows(conn, pid, [4])
    conn.execute("INSERT INTO friend_talks (player_id, friend_id, speaker, content, created)"
                 " VALUES (?, ?, ?, 'hi', ?)", (pid, bots.BOT_OBJ_BASE + 4, pid, T0))
    # The talks' DELETE fails after the friend row's DELETE has run.
    conn.execute("CREATE TRIGGER forced BEFORE DELETE ON friend_talks"
                 " BEGIN SELECT RAISE(ABORT, 'forced'); END")
    conn.commit()
    before = list(conn.iterdump())
    with pytest.raises(sqlite3.IntegrityError):
        handlers[(5, 2607)](session, _req(reg, "FriendDelReq", id=bots.BOT_OBJ_BASE + 4))
    conn.commit()
    assert list(conn.iterdump()) == before
    assert session.outbox == []


def _talk(reg, world, fid, content):
    _, _, handlers, session = world
    return handlers[(5, 2609)](session, _req(reg, "FriendTalkReq", id=fid, content=content))


def _talks(conn, pid, fid):
    return [(r["speaker"], r["content"], r["created"]) for r in conn.execute(
        "SELECT * FROM friend_talks WHERE player_id = ? AND friend_id = ? ORDER BY id",
        (pid, fid))]


def test_talk_stores_and_echoes_on_5_2458(reg, world) -> None:
    conn, pid, _, session = world
    conn.execute("UPDATE players SET avatar = 100001, avatar_type = 1, vip = 3 WHERE id = ?",
                 (pid,))
    conn.commit()
    session.district = 7
    _add_rows(conn, pid, [4])
    fid = bots.BOT_OBJ_BASE + 4
    # Stored and echoed exactly as sent (run 20a rule 3): the client escapes
    # & and ' itself (FriendsChatPanel.lua:262-263) and sends no markup.
    words = "hi &#38; &#180;bye"
    res = _talk(reg, world, fid, words)
    assert type(res) is reg.message_class("FriendTalkRes") and res.SerializeToString() == b""
    assert _talks(conn, pid, fid) == [(pid, words, T0)]
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2458)]
    line = session.outbox[0][2]
    assert type(line) is reg.message_class("TalkSpeakNotify")
    assert line.HasField("status") and line.status == 0
    assert (line.district, line.speakerId, line.speaker, line.avatar, line.avatar_type,
            line.vip, line.level, line.flags) == (7, pid, "stefan", 100001, 1, 3, 30, 0)
    assert (line.channel, line.words, line.target) == (2, words, fid)
    assert (line.guild, line.guild_position, line.honor, line.type, line.data,
            line.template) == (0, 0, 0, 0, "", "")
    assert not line.HasField("voiceId")
    assert type(line).FromString(line.SerializeToString()) == line


@pytest.mark.parametrize("case,code", [("stranger", "338073"), ("too_long", "332294"),
                                       ("empty", "338099")])
def test_talk_to_non_friend_warns_338073(reg, cfg, world, caplog, case, code) -> None:
    conn, pid, _, session = world
    _add_rows(conn, pid, [4])
    fid = bots.BOT_OBJ_BASE + (5 if case == "stranger" else 4)
    size = int(cfg.variable("FRIEND_TALK_CONTENT_SIZE"))
    assert size == 50
    content = {"stranger": "hi", "too_long": "字" * (size + 1), "empty": ""}[case]
    with caplog.at_level(logging.WARNING, logger="loa.friends"):
        res = _talk(reg, world, fid, content)
    assert res.SerializeToString() == b""
    assert conn.execute("SELECT id FROM friend_talks").fetchall() == []
    assert session.outbox == []
    assert [r.levelno for r in caplog.records if code in r.getMessage()] == [logging.WARNING]
    # 50 characters (not bytes) are allowed.
    if case == "too_long":
        _talk(reg, world, fid, "字" * size)
        assert len(_talks(conn, pid, fid)) == 1


def test_talk_keeps_newest_50(reg, cfg, world) -> None:
    conn, pid, _, session = world
    assert int(cfg.variable("FRIEND_TALK_SIZE")) == 50
    _add_rows(conn, pid, [4, 5])
    fid, other = bots.BOT_OBJ_BASE + 4, bots.BOT_OBJ_BASE + 5
    _talk(reg, world, other, "kept")
    for i in range(53):
        _talk(reg, world, fid, f"line {i}")
    assert [c for _, c, _ in _talks(conn, pid, fid)] == [f"line {i}" for i in range(3, 53)]
    assert [c for _, c, _ in _talks(conn, pid, other)] == ["kept"]


def test_query_talk_oldest_first(reg, world) -> None:
    conn, pid, handlers, session = world
    _add_rows(conn, pid, [4, 5])
    fid = bots.BOT_OBJ_BASE + 4
    for i, content in enumerate(["one", "two", "three"]):
        conn.execute("INSERT INTO friend_talks (player_id, friend_id, speaker, content, created)"
                     " VALUES (?, ?, ?, ?, ?)", (pid, fid, pid, content, T0 + i))
    conn.execute("INSERT INTO friend_talks (player_id, friend_id, speaker, content, created)"
                 " VALUES (?, ?, ?, 'other', ?)", (pid, bots.BOT_OBJ_BASE + 5, pid, T0))
    conn.commit()
    res = handlers[(5, 2615)](session, _req(reg, "FriendQueryTalkReq", id=fid))
    assert type(res) is reg.message_class("FriendQueryTalkRes")
    assert [(t.speaker, t.content, t.created) for t in res.talks] == [
        (pid, "one", T0), (pid, "two", T0 + 1), (pid, "three", T0 + 2)]
    assert type(res).FromString(res.SerializeToString()) == res
    empty = handlers[(5, 2615)](session, _req(reg, "FriendQueryTalkReq", id=bots.BOT_OBJ_BASE + 9))
    assert list(empty.talks) == [] and session.outbox == []


def test_failed_talk_rolls_back_line_and_push(reg, world, monkeypatch) -> None:
    conn, pid, _, session = world
    _add_rows(conn, pid, [4])
    before = list(conn.iterdump())
    real_queue = Session.queue

    def queue_then_raise(self, *args):
        real_queue(self, *args)
        raise RuntimeError("forced")

    monkeypatch.setattr(Session, "queue", queue_then_raise)
    with pytest.raises(RuntimeError):
        _talk(reg, world, bots.BOT_OBJ_BASE + 4, "hi")
    conn.commit()
    assert list(conn.iterdump()) == before
    assert session.outbox == []
