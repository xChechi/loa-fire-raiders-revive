"""Friends with the arena bots (plan B2 Wave 6 B1, owner default O-W6-1):
5_2605, 5_2607, 5_2609, 5_2611, 5_2613, 5_2615, 5_2617, 5_2619.

Every other player is an arena bot (bots.BOT_OBJ_BASE + rank). Bots are never
online, never apply and never answer, so the list holds only the bots the
player added, and the applications list is always empty.

What the client sends and reads (Lua under .stock/assets/scripts/app/game/,
protos .stock/assets/res/utils/net/allProtos.proto 5713-5810, ids
.stock/assets/res/utils/net/msgIDMap.lua 874-880 win over the artifact debug
ids at 267-273):

- 5_2611 FriendQueryReq {} on opening (view/ui/FriendsChatUI.lua:124), from
  the search after any 5_2614 (friendsChatUI/FriendFindPanel.lua:194) and
  from the 5_2606, 5_2608, 5_2618 listeners and the ident-20 push
  (FriendsChatUI.lua:319-356). The 5_2612 listener hands friends and
  apply_friends to dealWithData (:306-311, 480-519), which reads nil as {}.
  A row (friendsChatUI/FriendsInfoItem.lua:136-158) reads name, avatar,
  avatar_type, online (`== false` greys it and shows h05015 离线, :140) and
  guild_id (`== 0` shows h05016 暂无公会, :150; guild_name only otherwise), so
  online and guild_id are always sent: a bot is guildless and offline.
  FriendsChatUI.lua:207-211 opens the player panel for a row with id, avatar,
  avatar_type, level, name and player_type 1.
- 5_2613 FriendApplyReq {nickname}: from the search (FriendFindPanel.lua:152;
  at most 6 characters, c00062, :140-143; own name pre-checked, h05020,
  :148-150) and from a player's action panel (framework/tips/
  AddFriendPanel.lua:175, the row's nickname; own name pre-checked, :170-172).
  The search's 5_2614 listener floats h05010 on any answer and re-asks 5_2611
  (FriendFindPanel.lua:186-195); the panel's is commented out and it floats
  h05010 itself on send (AddFriendPanel.lua:176-178, 201-208). A bot's name is
  "<npc name> <rank>" (bots.py:259): the trailing integer is the rank, the
  bot at that rank is built and its nickname must match exactly. A match
  accepts at once (O-W6-1): the friend row is a snapshot of the bot as it is
  now. No ident-20 push is sent. A `reply` push lights the friends button
  (manager/FriendsMsgManager.lua:47-86) and makes an open window re-ask
  5_2611 (run 20a row b), but the search lives in that window and its 5_2614
  listener re-asks 5_2611 too, so the two re-asks would leave the send lock's
  6 s timer armed and end in c00160, as the delete did (run 20 row 2). The
  cost is the button's dot after an add from a player's panel; the window
  turns it off on close anyway (run 20a outcome rule 2). Bots never apply,
  so no `apply` push either.
- 5_2619 FriendVerifyReq {id} when the action panel opens
  (AddFriendPanel.lua:223). FriendVerifyRes.friend_status: 0 好友, 1 I
  applied, 2 they applied, 3 陌生关系; the 5_2620 listener greys "Add" unless
  3 (:210-218) and the tap reads it (:162-190; nil floats c00160).
- 5_2607 FriendDelReq {id} from the action panel's delete (AddFriendPanel.lua:
  153) and the window (FriendsChatUI.lua:730). The 5_2608 listener re-asks
  5_2611 and closes the open chat when it was that friend (:319-330). The
  row's talks go with it. No ident-20 `del` push (run 20 row 2): its
  CHAT_FRIENDS_CHANGE listener (:343-356) would send a second 5_2611 before
  the first is answered, and MMNetManager:cacheSend (net/MMNetManager.lua:
  493-496, 531-571) then drops its pending entry without clearing the 6 s
  timer, so "Please wait..." and c00160 follow. The push adds nothing: the
  5_2608 listener already refreshes the list and closes that chat, and the
  `del` bit's mark-read (FriendsMsgManager.lua:63-71) has no unread mark to
  clear, since a bot never speaks and has_new_talk is always false.
- 5_2605 FriendAddReq {id} accepts and 5_2617 FriendCancelApplyReq {id}
  refuses an application (FriendsChatUI.lua:238-260); both are sent only for
  a row of apply_friends, which is always empty here. Their listeners re-ask
  5_2611 (:333-340), which answers the true state.
- 5_2609 FriendTalkReq {id, content} (friendsChatUI/FriendsChatPanel.lua:299)
  is sent from the open chat of a friend. The client escapes & and '
  (:262-263), sends no markup (getXMLFormatStr is commented out, :291), and
  pre-checks the length in UTF-8 characters against FRIEND_TALK_CONTENT_SIZE
  (m00107), empty (h05026) and the FRIEND_TALK_CD cooldown (h05027)
  (:265-290); the server does not enforce the cooldown. The 5_2610 listener
  only clears the input (:55-58). The line reaches the window only as a
  5_2458 TalkSpeakNotify push with channel 2 (manager/FriendsMsgManager.lua:
  27-46 dispatches friend_chat_msg; FriendsChatUI.lua:171-188 draws it when
  status == 0 and speakerId is the open friend or the player, and moves the
  row of `target` up). msgIDMap maps 5_2458 to TalkSpeakNotify. The push has
  the player as speaker, so it goes out only in answer to the player's own
  5_2609, when that friend is open: unsolicited, with no friend open, it
  raises FriendsMsgManager.lua:101 (run 20a row c, outcome rule 4). The words
  are stored and echoed exactly as sent (outcome rule 3). Bots never answer.
- 5_2615 FriendQueryTalkReq {id} when a friend's chat opens (FriendsChatUI.lua:
  546, 551). FriendQueryTalkRes.talks[Talk{speaker, content, created}]; the
  5_2616 listener draws them in order (:369-381), and FriendsChatPanel.lua:
  412-423 compares `created` in seconds (10 * 60 between time stamps).

No friend Res has a `status` (allProtos.proto 5713-5810), and a body status
would not float anyway (plan "Status"; run 20a row a). So a refusal changes
nothing, logs a WARNING with its language.db code, and answers the empty Res;
the re-asked 5_2611 shows what really is. Codes (language.db, table
`language`): 327960 未知的玩家昵称, 338096 不能加自己为好友, 338072 对方已是您的好友,
338073 对方不是您的好友, 338074 好友数达到上限, 332294 聊天消息太长,
338099 内容不能为空.

Variables: FRIEND_SIZE 50 (the list cap), FRIEND_TALK_SIZE 50 (lines kept per
friend), FRIEND_TALK_CONTENT_SIZE 50 (characters per line).
"""

from __future__ import annotations

import logging
import sqlite3
import time
from typing import Callable

from server.config import Config
from server.modules import bots
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.friends")

STATUS_UNKNOWN_NICKNAME = 327960   # 未知的玩家昵称
STATUS_SELF = 338096               # 不能加自己为好友
STATUS_ALREADY_FRIEND = 338072     # 对方已是您的好友
STATUS_NOT_FRIEND = 338073         # 对方不是您的好友
STATUS_FRIENDS_FULL = 338074       # 好友数达到上限
STATUS_TALK_TOO_LONG = 332294      # 聊天消息太长
STATUS_TALK_EMPTY = 338099         # 内容不能为空

CHANNEL_FRIEND = 2                 # TalkSpeakNotify.channel 好友聊天 (FriendsChatUI.lua:171)

FRIEND_STATUS_FRIEND = 0           # FriendVerifyRes.friend_status 好友 (AddFriendPanel.lua:197)
FRIEND_STATUS_STRANGER = 3         # 陌生关系


def _var_int(cfg: Config, key: str) -> int:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables has no value for {key}")
    return int(raw)


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config,
    clock: Callable[[], float] = time.time,
) -> dict[tuple[int, int], Handler]:
    M = registry.message_class
    friend_size = _var_int(cfg, "FRIEND_SIZE")
    talk_size = _var_int(cfg, "FRIEND_TALK_SIZE")
    content_size = _var_int(cfg, "FRIEND_TALK_CONTENT_SIZE")

    def _empty(name: str):
        res = M(name)()
        fill_required(res)
        return res

    def _is_friend(pid: int, fid: int) -> bool:
        return conn.execute(
            "SELECT 1 FROM friends WHERE player_id = ? AND friend_id = ?", (pid, int(fid))
        ).fetchone() is not None

    def _bot_named(pid: int, nickname: str):
        """The bot whose name is `nickname` now, or None: the trailing integer
        is its rank; no arena row, or the rank the player holds, is no bot
        (the otherplayer._bot_at rule)."""
        _, _, tail = nickname.rpartition(" ")
        if not tail.isdigit():
            return None
        rank = int(tail)
        if not 1 <= rank <= bots.LADDER:
            return None
        held = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (pid,)).fetchone()
        if held is None or int(held["rank"]) == rank:
            return None
        b = bots.bot(registry, cfg, conn, pid, rank)
        return b if b.nickname == nickname else None

    def _write(session: Session, step: Callable[[], None]) -> None:
        """One transaction (standing rule 9): a raise rolls the rows back and
        drops the pushes the step queued."""
        queued = len(session.outbox)
        try:
            step()
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise

    def query(session: Session, req):
        pid = int(session.player_id)
        res = M("FriendQueryRes")()
        for row in conn.execute(
            "SELECT * FROM friends WHERE player_id = ? ORDER BY added, friend_id", (pid,)
        ):
            res.friends.add(
                id=int(row["friend_id"]), name=row["name"], level=int(row["level"]),
                avatar=int(row["avatar"]), avatar_type=int(row["avatar_type"]),
                guild_id=0, guild_name="", online=False, has_new_talk=False,
            )
        fill_required(res)
        return res

    def apply(session: Session, req):
        pid = int(session.player_id)
        nickname = req.nickname
        own = conn.execute("SELECT nickname FROM players WHERE id = ?", (pid,)).fetchone()
        if nickname == own["nickname"]:
            log.warning("5_2613 player %d: %r is the player's own name, refused %d"
                        " 不能加自己为好友", pid, nickname, STATUS_SELF)
            return _empty("FriendApplyRes")
        b = _bot_named(pid, nickname)
        if b is None:
            log.warning("5_2613 player %d: no player named %r, refused %d 未知的玩家昵称",
                        pid, nickname, STATUS_UNKNOWN_NICKNAME)
            return _empty("FriendApplyRes")
        if _is_friend(pid, b.player_id):
            log.warning("5_2613 player %d: %r (%d) is a friend already, refused %d"
                        " 对方已是您的好友", pid, nickname, b.player_id, STATUS_ALREADY_FRIEND)
            return _empty("FriendApplyRes")
        count = 0
        for _ in conn.execute("SELECT friend_id FROM friends WHERE player_id = ?", (pid,)):
            count += 1
        if count >= friend_size:
            log.warning("5_2613 player %d: %d friends (FRIEND_SIZE %d), refused %d"
                        " 好友数达到上限", pid, count, friend_size, STATUS_FRIENDS_FULL)
            return _empty("FriendApplyRes")

        def step():
            conn.execute(
                "INSERT INTO friends (player_id, friend_id, name, level, avatar, avatar_type,"
                " added) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (pid, b.player_id, b.nickname, b.level, b.avatar, b.avatar_type, int(clock())),
            )

        _write(session, step)
        log.info("5_2613 player %d: bot %r (rank %d, id %d) is a friend now",
                 pid, b.nickname, b.rank, b.player_id)
        return _empty("FriendApplyRes")

    def verify(session: Session, req):
        pid = int(session.player_id)
        status = FRIEND_STATUS_FRIEND if _is_friend(pid, req.id) else FRIEND_STATUS_STRANGER
        res = M("FriendVerifyRes")(friend_status=status)
        fill_required(res)
        return res

    def delete(session: Session, req):
        pid, fid = int(session.player_id), int(req.id)
        if not _is_friend(pid, fid):
            log.warning("5_2607 player %d: %d is no friend, refused %d 对方不是您的好友",
                        pid, fid, STATUS_NOT_FRIEND)
            return _empty("FriendDelRes")

        def step():
            conn.execute("DELETE FROM friends WHERE player_id = ? AND friend_id = ?", (pid, fid))
            conn.execute("DELETE FROM friend_talks WHERE player_id = ? AND friend_id = ?",
                         (pid, fid))

        _write(session, step)
        log.info("5_2607 player %d: friend %d deleted with its talks", pid, fid)
        return _empty("FriendDelRes")

    def talk(session: Session, req):
        pid, fid, content = int(session.player_id), int(req.id), req.content
        if not _is_friend(pid, fid):
            log.warning("5_2609 player %d: %d is no friend, refused %d 对方不是您的好友",
                        pid, fid, STATUS_NOT_FRIEND)
            return _empty("FriendTalkRes")
        if not content:
            log.warning("5_2609 player %d: empty line to %d, refused %d 内容不能为空",
                        pid, fid, STATUS_TALK_EMPTY)
            return _empty("FriendTalkRes")
        if len(content) > content_size:
            log.warning("5_2609 player %d: %d characters to %d (FRIEND_TALK_CONTENT_SIZE %d),"
                        " refused %d 聊天消息太长", pid, len(content), fid, content_size,
                        STATUS_TALK_TOO_LONG)
            return _empty("FriendTalkRes")
        me = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        line = M("TalkSpeakNotify")(
            status=0, district=int(session.district), speakerId=pid, speaker=me["nickname"],
            avatar=int(me["avatar"]), avatar_type=int(me["avatar_type"]), vip=int(me["vip"]),
            level=int(me["level"]), flags=0, channel=CHANNEL_FRIEND, words=content,
            guild=0, guild_position=0, honor=0, target=fid, type=0, data="", template="",
        )
        fill_required(line)

        def step():
            conn.execute(
                "INSERT INTO friend_talks (player_id, friend_id, speaker, content, created)"
                " VALUES (?, ?, ?, ?, ?)", (pid, fid, pid, content, int(clock())),
            )
            conn.execute(
                "DELETE FROM friend_talks WHERE player_id = ? AND friend_id = ? AND id NOT IN"
                " (SELECT id FROM friend_talks WHERE player_id = ? AND friend_id = ?"
                " ORDER BY id DESC LIMIT ?)", (pid, fid, pid, fid, talk_size),
            )
            session.queue(5, 2458, line)

        _write(session, step)
        return _empty("FriendTalkRes")

    def query_talk(session: Session, req):
        pid, fid = int(session.player_id), int(req.id)
        res = M("FriendQueryTalkRes")()
        for row in conn.execute(
            "SELECT speaker, content, created FROM friend_talks"
            " WHERE player_id = ? AND friend_id = ? ORDER BY id", (pid, fid)
        ):
            res.talks.add(speaker=int(row["speaker"]), content=row["content"],
                          created=int(row["created"]))
        fill_required(res)
        return res

    def no_application(key: tuple[int, int], res_name: str) -> Handler:
        def answer(session: Session, req):
            log.warning("%d_%d player %d: no application from %d (bots never apply),"
                        " refused %d 对方不是您的好友", *key, int(session.player_id),
                        int(req.id), STATUS_NOT_FRIEND)
            return _empty(res_name)

        return answer

    return {
        (5, 2611): query,
        (5, 2613): apply,
        (5, 2619): verify,
        (5, 2607): delete,
        (5, 2609): talk,
        (5, 2615): query_talk,
        (5, 2605): no_application((5, 2605), "FriendAddRes"),
        (5, 2617): no_application((5, 2617), "FriendCancelApplyRes"),
    }
