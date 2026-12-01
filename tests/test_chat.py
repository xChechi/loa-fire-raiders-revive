"""Chat: 11_2005 and 11_2009 (the 11_2006 fix), and B2's lines, history and
ignore level (11_2001, 11_2019)."""

from datetime import datetime
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player
from server.modules import chat
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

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
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


@pytest.fixture
def world(settings, cfg, reg):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    handlers = chat.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def test_query_talk_data_has_exactly_one_world_entry(reg, world) -> None:
    """ChatRoom:dealWithQueryTalkDataRes reads msg.data[1].talkTimes with no
    nil check (ChatRoom.lua:1161-1166); data[2] would be the guild channel.
    B2: talkTimes is the day's remaining world lines, MAX_WORLD_TALK_TIMES 999."""
    _, _, handlers, session = world
    res = handlers[(11, 2005)](session, reg.message_class("QueryTalkDataReq")())
    assert res.status == 0
    assert len(res.data) == 1
    world_entry = res.data[0]
    assert (world_entry.channel, world_entry.talkTimes, world_entry.timeLimit) == (0, 999, 0)
    assert res.ignoreLevel == 0
    assert session.outbox == []


def test_query_history_talk_echoes_channel_and_is_empty(reg, world) -> None:
    """ChatRoom:refreshTalkTimes asks channel 0 and channel 1 (ChatRoom.lua:1180-1181)."""
    _, _, handlers, session = world
    for channel in (0, 1):
        req = reg.message_class("QueryHistoryTalkReq")(channel=channel)
        res = handlers[(11, 2009)](session, req)
        assert res.status == 0
        assert res.channel == channel
        assert list(res.speaks) == []


def test_chat_responses_serialise(reg, world) -> None:
    _, _, handlers, session = world
    talk = handlers[(11, 2005)](session, reg.message_class("QueryTalkDataReq")())
    history = handlers[(11, 2009)](
        session, reg.message_class("QueryHistoryTalkReq")(channel=1)
    )
    for res in (talk, history):
        raw = res.SerializeToString()
        again = type(res).FromString(raw)
        assert again == res
    assert reg.class_for(11, 2006) is type(talk)
    assert reg.class_for(11, 2010) is type(history)


# --- B2 (Wave 6): world and guild lines, history, ignore level -------------

NOW = datetime(2026, 12, 1, 12, 0, 0).timestamp()
# The client wraps every line it sends (ChatRoom:getXMLFormatStr,
# ChatRoom.lua:1297-1303); a bare string raises in GameMainChatPanel.lua:282
# (run 20a, row d).
WORDS = "<content> <text value='QA-DELETE-ME' color ='16770048' tag='1'/> </content>"


def _chat(reg, settings, conn, cfg, now=NOW):
    return chat.handlers(reg, settings, conn, cfg, clock=lambda: now)


def _level(conn, pid, level=40):
    conn.execute("UPDATE players SET level = ?, vip = 3, avatar = 7, avatar_type = 1"
                 " WHERE id = ?", (level, pid))
    conn.commit()


def _join_guild(conn, pid) -> int:
    gid = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (pid, int(NOW))
    ).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def _speak(reg, h, session, channel=0, words=WORDS, **extra):
    req = reg.message_class("TalkSpeakReq")(
        channel=channel, avatar=7, avatar_type=1, level=40, words=words, **extra)
    return h[(11, 2001)](session, req)


def _history(reg, h, session, channel):
    return h[(11, 2009)](session, reg.message_class("QueryHistoryTalkReq")(channel=channel))


def _talk_data(reg, h, session):
    return h[(11, 2005)](session, reg.message_class("QueryTalkDataReq")())


def _world_talks(conn, pid):
    row = conn.execute("SELECT world_talks, world_talk_day FROM players WHERE id = ?",
                       (pid,)).fetchone()
    return int(row["world_talks"]), row["world_talk_day"]


def test_speak_world_echoes_on_11_2458_and_counts(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    session.district = 1
    h = _chat(reg, settings, conn, cfg)
    res = _speak(reg, h, session, honor=0, type=0, data="")
    assert (res.status, res.channel, res.leftTimes, res.timeLimit) == (0, 0, 998, 0)
    assert _world_talks(conn, pid) == (1, db.day_key(5, NOW))
    assert len(session.outbox) == 1
    service, cmd, line = session.outbox[0]
    assert (service, cmd) == (11, 2458)
    assert line.status == 0 and line.district == 1
    assert (line.speakerId, line.speaker) == (pid, "stefan")
    assert (line.avatar, line.avatar_type, line.vip, line.level) == (7, 1, 3, 40)
    assert line.flags == 0 and line.channel == 0
    assert line.words == WORDS                       # exactly as the client sent it
    assert not line.HasField("voiceId")
    assert (line.guild, line.guild_position, line.target) == (0, 0, 0)
    assert line.template == ""
    line.SerializeToString()
    res.SerializeToString()
    assert reg.class_for(11, 2002) is type(res)


def test_speak_guild_channel_carries_the_guild(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    gid = _join_guild(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    res = _speak(reg, h, session, channel=1)
    assert (res.status, res.channel, res.leftTimes) == (0, 1, 999)   # world count untouched
    _, _, line = session.outbox[0]
    assert (line.channel, line.guild, line.guild_position) == (1, gid, 1)
    assert _world_talks(conn, pid)[0] == 0


def test_speak_keeps_a_shared_report_as_sent(reg, settings, cfg, world) -> None:
    """Battle-report shares carry type/data (ChatRoom.lua:606-651); O-W6-4
    stores and echoes them as sent."""
    conn, pid, _, session = world
    _level(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    _speak(reg, h, session, honor=5, type=1, data='{"id":12}')
    _, _, line = session.outbox[0]
    assert (line.honor, line.type, line.data) == (5, 1, '{"id":12}')
    (stored,) = _history(reg, h, session, 0).speaks
    assert stored == line


def test_speak_below_40_refused_332290(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid, level=39)
    h = _chat(reg, settings, conn, cfg)
    before = list(conn.iterdump())
    res = _speak(reg, h, session)
    assert (res.status, res.channel, res.leftTimes, res.timeLimit) == (332290, 0, 999, 0)
    assert session.outbox == []
    assert list(conn.iterdump()) == before


def test_speak_after_999_refused_332289_with_left_0(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    conn.execute("UPDATE players SET world_talks = 999, world_talk_day = ? WHERE id = ?",
                 (db.day_key(5, NOW), pid))
    conn.commit()
    h = _chat(reg, settings, conn, cfg)
    res = _speak(reg, h, session)
    assert (res.status, res.channel, res.leftTimes) == (332289, 0, 0)
    assert session.outbox == []
    assert _world_talks(conn, pid)[0] == 999
    assert list(_history(reg, h, session, 0).speaks) == []


def test_guild_channel_without_guild_refused_333569(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    res = _speak(reg, h, session, channel=1)
    assert (res.status, res.channel, res.leftTimes) == (333569, 1, 999)
    assert session.outbox == []
    assert list(_history(reg, h, session, 1).speaks) == []


def test_unknown_channel_refused_327681(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    res = _speak(reg, h, session, channel=2)
    assert (res.status, res.leftTimes) == (327681, 999)
    assert session.outbox == []


def test_history_returns_own_lines_oldest_first(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    _join_guild(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    for n in range(3):
        _speak(reg, h, session, words=WORDS.replace("QA-DELETE-ME", f"line {n}"))
    _speak(reg, h, session, channel=1, words=WORDS.replace("QA-DELETE-ME", "guild"))
    world_lines = _history(reg, h, session, 0)
    assert world_lines.channel == 0
    assert [s.words for s in world_lines.speaks] == [
        WORDS.replace("QA-DELETE-ME", f"line {n}") for n in range(3)]
    assert all(s.speakerId == pid and s.channel == 0 for s in world_lines.speaks)
    guild_lines = _history(reg, h, session, 1)
    assert [s.words for s in guild_lines.speaks] == [WORDS.replace("QA-DELETE-ME", "guild")]
    guild_lines.SerializeToString()


def test_history_keeps_newest_50(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    for n in range(53):
        _speak(reg, h, session, words=WORDS.replace("QA-DELETE-ME", f"n{n}"))
    speaks = _history(reg, h, session, 0).speaks
    assert len(speaks) == chat.CHAT_HISTORY == 50
    assert speaks[0].words == WORDS.replace("QA-DELETE-ME", "n3")
    assert speaks[-1].words == WORDS.replace("QA-DELETE-ME", "n52")
    count = sum(1 for _ in conn.execute("SELECT id FROM chat_lines WHERE player_id = ?", (pid,)))
    assert count == 50


def test_talk_data_has_guild_channel_only_in_a_guild(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    _speak(reg, h, session)
    res = _talk_data(reg, h, session)
    assert [(d.channel, d.talkTimes, d.timeLimit) for d in res.data] == [(0, 998, 0)]
    _join_guild(conn, pid)
    res = _talk_data(reg, h, session)
    assert [(d.channel, d.talkTimes, d.timeLimit) for d in res.data] == [
        (0, 998, 0), (1, -1, 0)]
    res.SerializeToString()


def test_ignore_level_stored_and_sent_in_talk_data(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    h = _chat(reg, settings, conn, cfg)
    res = h[(11, 2019)](session, reg.message_class("TalkIgnoreLevelReq")(
        ignoreLevel=35, lang_closed=True))
    assert (res.ignoreLevel, res.lang_closed) == (35, True)
    assert reg.class_for(11, 2020) is type(res)
    res.SerializeToString()
    row = conn.execute("SELECT talk_ignore_level, talk_lang_closed FROM players WHERE id = ?",
                       (pid,)).fetchone()
    assert (row[0], row[1]) == (35, 1)
    data = _talk_data(reg, h, session)
    assert (data.ignoreLevel, data.lang_closed) == (35, True)


def test_world_count_resets_at_5am(reg, settings, cfg, world) -> None:
    conn, pid, _, session = world
    _level(conn, pid)
    at_4 = datetime(2026, 12, 2, 4, 59, 0).timestamp()
    at_5 = datetime(2026, 12, 2, 5, 0, 0).timestamp()
    _speak(reg, _chat(reg, settings, conn, cfg, now=NOW), session)
    assert _talk_data(reg, _chat(reg, settings, conn, cfg, now=at_4), session).data[0].talkTimes == 998
    res = _speak(reg, _chat(reg, settings, conn, cfg, now=at_5), session)
    assert res.leftTimes == 998
    assert _world_talks(conn, pid) == (1, db.day_key(5, at_5))


def test_failed_speak_rolls_back_line_and_push(reg, settings, cfg, world, monkeypatch) -> None:
    """Standing rule 9: a raise after the first write leaves no row, no count
    and no queued push."""
    conn, pid, _, session = world
    _level(conn, pid)
    h = _chat(reg, settings, conn, cfg)
    before = list(conn.iterdump())
    real = chat._store_line

    def store_then_raise(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("boom")

    monkeypatch.setattr(chat, "_store_line", store_then_raise)
    with pytest.raises(RuntimeError):
        _speak(reg, h, session)
    conn.commit()                                   # any later commit on the connection
    assert list(conn.iterdump()) == before
    assert session.outbox == []
