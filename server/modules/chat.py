"""Chat: 11_2001 TalkSpeakReq, 11_2005 QueryTalkDataReq, 11_2009
QueryHistoryTalkReq, 11_2019 TalkIgnoreLevelReq (function 10190, level 40).

Paths are .stock/assets/scripts/app/game/... unless given in full; protos are
.stock/assets/res/utils/net/allProtos.proto.

What the client reads (Plan B2 Wave 6, B2 step 1):

- Send: ChatRoom sends TalkSpeakReq {honor, channel = curChannel - 1, avatar,
  avatar_type, level, words} (view/ui/chatRoom/ChatRoom.lua:585-588); a
  report share adds type and data (:640-649), shareWords sends the same
  without them (:686). `words` is always wrapped by getXMLFormatStr
  (:1297-1303). The client pre-checks empty (m00101, :545), talkTimes == 0
  on world (m00102, :551), timeLimit > 0 (m00103, :556-563), the unlock
  level of function 10190 (m00104, :572-575; :80-81 reads it) and
  MAX_CHAT_VIP_LEVEL (:578-581, patch 30 under O-W6-3).
- TalkSpeakRes: the listener runs dealWithTalkSpeakRes when status == 0
  (:693-700), and that status is overwritten by the native one, always 0
  here (plan "Status"; run 20a row a). Channel 0 sets talkTimes = leftTimes
  and timeLimit; channel 1 sets guildTimeLimit (:1139-1158). So every
  refusal still answers the true leftTimes and timeLimit 0.
- TalkSpeakNotify on 11_2458 and 5_2458 (ChatRoom.lua:703-732;
  view/ui/mainUI/GameMainChatPanel.lua:163-185; 5_2458 is "公会特殊聊天消息",
  ChatRoom.lua:720, and the city strip skips its channel 2). Every line goes
  out on 11_2458, guild lines included. dealWithTalkSpeakNotify
  (ChatRoom.lua:1004-1135) reads channel, avatar, avatar_type, speakerId,
  speaker, level, vip, flags, honor, words, type, data; flags 1<<8 is GM,
  1<<9 guide and 1<<10 a guild system line read through `template`
  (:1041-1047, :1088-1110), so flags is 0. A line whose speakerId is the
  player draws as the player's own bubble (:1059-1062). GameMainChatPanel
  inserts the name after the first `>` of words (:279-282): a bare string
  raises (run 20a row d), so words go out exactly as the client sent them.
- guild_position is drawn nowhere (only the commented proto in
  view/ui/FriendsChatUI.lua:144); it is 1 on a guild line, as the plan says.
- QueryTalkDataRes: data[1] is world (talkTimes, timeLimit), data[2] if
  present is guild (only timeLimit is read), ignoreLevel the shielding level
  (ChatRoom.lua:1161-1181). A zero stub with empty data was the 11_2006 Lua
  error.
- QueryHistoryTalkReq {channel} for 0 and 1 when the city opens
  (GameMainChatPanel.lua:87-88); each speak goes through
  dealWithTalkSpeakNotify (ChatRoom.lua:985-991, GameMainChatPanel.lua:
  194-197).
- 11_2019 {ignoreLevel} from the settings box (view/ui/chatRoom/
  SettingView.lua:127); the 11_2020 listener sets shieldingLevel
  (ChatRoom.lua:752-755, 994-1001). Lines below it on channel 0 are hidden
  (:1065-1067).

Res with `status`: TalkSpeakRes, QueryTalkDataRes, QueryHistoryTalkRes.
TalkIgnoreLevelRes has none.

Codes (language.db): 332290 未满足世界聊天等级需求, 332289 世界聊天次数已用完,
333569 你还没有加入一个公会, 327681 系统内部错误 (a channel other than 0/1).

O-W6-4: only the player's own lines exist; the newest CHAT_HISTORY per
channel are kept in chat_lines as serialized TalkSpeakNotify; talkTimes =
MAX_WORLD_TALK_TIMES - today's world lines (day = day_key(5)); timeLimit 0.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger(__name__)

STATUS_OK = 0
WORLD_CHANNEL = 0
GUILD_CHANNEL = 1
FUNCTION_CHAT = 10190
# O-W6-4: the newest lines kept per channel; the client is silent.
CHAT_HISTORY = 50
# The guild channel has no count limit; the client treats -1 as unlimited
# (ChatRoom.lua:1198, 656).
GUILD_TALK_TIMES = -1
LEVEL_TOO_LOW = 332290    # 未满足世界聊天等级需求
WORLD_TIMES_USED = 332289  # 世界聊天次数已用完
NO_GUILD = 333569          # 你还没有加入一个公会
BAD_CHANNEL = 327681       # 系统内部错误


def _store_line(conn: sqlite3.Connection, pid: int, channel: int, body: bytes,
                now: int) -> None:
    """Insert one line and keep the newest CHAT_HISTORY of its channel."""
    conn.execute(
        "INSERT INTO chat_lines (player_id, channel, body, created) VALUES (?, ?, ?, ?)",
        (pid, channel, body, now),
    )
    conn.execute(
        "DELETE FROM chat_lines WHERE player_id = ? AND channel = ? AND id NOT IN"
        " (SELECT id FROM chat_lines WHERE player_id = ? AND channel = ?"
        " ORDER BY id DESC LIMIT ?)",
        (pid, channel, pid, channel, CHAT_HISTORY),
    )


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def _max_world_times() -> int:
        raw = cfg.variable("MAX_WORLD_TALK_TIMES")
        if raw is None or raw == "":
            raise KeyError("variables has no MAX_WORLD_TALK_TIMES")
        return int(float(raw))

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _world_used(player, today: str) -> int:
        return int(player["world_talks"]) if player["world_talk_day"] == today else 0

    def speak(session: Session, req):
        now = now_of()
        today = db.day_key(5, now)
        player = _player(session)
        pid = int(player["id"])
        used = _world_used(player, today)
        left = _max_world_times() - used
        channel = int(req.channel)
        res = registry.message_class("TalkSpeakRes")(
            status=STATUS_OK, channel=channel, leftTimes=left, timeLimit=0
        )

        def refuse(code: int, why: str):
            log.warning("11_2001 player %d channel %d: %s (%d), nothing changed",
                        pid, channel, why, code)
            res.status = code
            fill_required(res)
            return res

        if int(player["level"]) < cfg.function_unlock(FUNCTION_CHAT):
            return refuse(LEVEL_TOO_LOW, f"level {int(player['level'])} below the chat unlock")
        if channel not in (WORLD_CHANNEL, GUILD_CHANNEL):
            return refuse(BAD_CHANNEL, "unknown channel")
        guild_id = int(player["guild_id"])
        if channel == WORLD_CHANNEL and left <= 0:
            return refuse(WORLD_TIMES_USED, f"{used} world lines today")
        if channel == GUILD_CHANNEL and not guild_id:
            return refuse(NO_GUILD, "no guild")

        in_guild = channel == GUILD_CHANNEL
        line = registry.message_class("TalkSpeakNotify")(
            status=STATUS_OK, district=int(session.district), speakerId=pid,
            speaker=player["nickname"], avatar=int(player["avatar"]),
            avatar_type=int(player["avatar_type"]), vip=int(player["vip"]),
            level=int(player["level"]), flags=0, channel=channel, words=req.words,
            guild=guild_id if in_guild else 0, guild_position=1 if in_guild else 0,
            honor=req.honor, type=req.type, data=req.data, target=0, template="",
        )
        fill_required(line)
        # One transaction: the count, the stored line and the queued echo; a
        # raise rolls the rows back and drops the push.
        queued = len(session.outbox)
        try:
            if channel == WORLD_CHANNEL:
                conn.execute(
                    "UPDATE players SET world_talks = ?, world_talk_day = ? WHERE id = ?",
                    (used + 1, today, pid),
                )
                res.leftTimes = left - 1
            session.queue(11, 2458, line)
            _store_line(conn, pid, channel, line.SerializeToString(), int(now))
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        fill_required(res)
        return res

    def query_talk_data(session: Session, req):
        player = _player(session)
        left = _max_world_times() - _world_used(player, db.day_key(5, now_of()))
        res = registry.message_class("QueryTalkDataRes")(
            status=STATUS_OK, ignoreLevel=int(player["talk_ignore_level"]),
            lang_closed=bool(player["talk_lang_closed"]),
        )
        res.data.add(channel=WORLD_CHANNEL, talkTimes=left, timeLimit=0)
        if int(player["guild_id"]):
            res.data.add(channel=GUILD_CHANNEL, talkTimes=GUILD_TALK_TIMES, timeLimit=0)
        fill_required(res)
        return res

    def query_history_talk(session: Session, req):
        player = _player(session)
        res = registry.message_class("QueryHistoryTalkRes")(
            status=STATUS_OK, channel=req.channel
        )
        rows = conn.execute(
            "SELECT body FROM chat_lines WHERE player_id = ? AND channel = ? ORDER BY id",
            (int(player["id"]), int(req.channel)),
        ).fetchall()
        for row in rows:
            res.speaks.add().ParseFromString(bytes(row["body"]))
        fill_required(res)
        return res

    def ignore_level(session: Session, req):
        player = _player(session)
        conn.execute(
            "UPDATE players SET talk_ignore_level = ?, talk_lang_closed = ? WHERE id = ?",
            (int(req.ignoreLevel), int(bool(req.lang_closed)), int(player["id"])),
        )
        conn.commit()
        res = registry.message_class("TalkIgnoreLevelRes")(
            ignoreLevel=req.ignoreLevel, lang_closed=req.lang_closed
        )
        fill_required(res)
        return res

    return {
        (11, 2001): speak,
        (11, 2005): query_talk_data,
        (11, 2009): query_history_talk,
        (11, 2019): ignore_level,
    }
