"""Other-player views (plan B2 Wave 5 B5): 5_2033, 5_2077, 5_2465, 5_2591,
5_2745. The world holds one player and the arena bots, so every view answers
the player or nothing.

What the client sends and reads (Lua under .stock/assets/scripts/app/game/,
protos .stock/assets/res/utils/net/allProtos.proto):

- 5_2033 QuerySimplePlayerReq {playerId} (proto 4826-4830) is sent by
  ChallengeRoleDetailInfo.lua:57-61 only when player_type == 1; the arena's
  bots are player_type 2 (bots.PLAYER_TYPE_BOT) and never reach it, but the
  city leaderboard sends player_type 1 for every row (top/TopRight.lua:215),
  so a bot's arena.BOT_OBJ_BASE + rank id is answered with the bot. QuerySimplePlayerRes
  {status, player ClientSimplePlayer} (4832-4838; ClientSimplePlayer
  2476-2516). The 5_2034 listener (:557-568) closes the panel on a non-zero
  status; on 0 updateSimplePlayerData (:596-607) reads guild, guild_name
  ("" shows b00019 无), nobility_level (0 = the 平民 icon, :574-577) and
  server_name. RedPackCtr.lua:31 and SociatyCampCtr.lua:31 listen and read
  nothing. An unknown id answers status 335093 目标对手不存在 (language.db,
  desc 神之遗迹). guild_position is 1 for the guild's president (role 1,
  SociatyList.lua:177-185); a guild of one has only its president.
- 5_2465 PlayerLadderReq {type} (5113-5117), sent by TopView.lua:79 for
  types 0 联盟等级 (c05303), 1 总战力, 2 guild power (rows are guilds: the
  president's nickname and guild_name swap columns, TopRightRow.lua:139-142)
  and 4 神器pve 关卡进度 (FightType.GOD_PVE 17 is the divine ruins; the
  score is a stage_info entry shown as chapter-stage, 0 shows x07048 未挑战,
  TopRightRow.lua:119-131). Type 3, the arena board, goes to 7_3025 instead
  (TopView.lua:75-77), so 5_2465 never carries it and this module answers it
  empty. PlayerLadderRes {ladder_info[LadderInfo], type, my_rank, my_score,
  my_top_rank} (5119-5131; LadderInfo 2883-2905, objId uint32). The 5_2466
  listener (TopView.lua:87-95) shows the rows and my_rank/my_score.
  TopRightRow.lua:236-250 compares rank with old_rank for the arrow, so
  old_rank = rank (no move).
  Scores: type 0 the player's level, types 1 and 2 the player's power, type 4
  players.last_god_level (the floor reached, godtower.py docstring).
  Power is bots.power over the owned heroes' fight units (the client's
  DataManager:getAttributeParameter weights), the measure the arena decides
  by (amendment 30-11-2026).
- 5_2077 LadderPlayerSimpleInfoReq {type, rank_player_id} (5151-5157), sent by
  TopRight.lua:353 (row type 1 on the guild tab) and GveRankRight.lua:268.
  LadderPlayerSimpleInfoRes {hero_count, angel_count, total_star, my_score}
  (5159-5169) has no status field, and both 5_2078 listeners return when
  msg.status ~= 0 (TopRight.lua:79-81, GveRankRight.lua:81-83), so the client
  never shows the answer. The player's id answers the owned counts; any other
  id zeros.
- 5_2591 BlessQueryPlayersReq {id} (1958-1962), ChallengeRoleDetailInfo.lua:222;
  BlessQueryPlayersRes {bless_infos} (1964-1968) opens UI_PROTECT (:394-396).
- 5_2745 SignetForAnyPlayerReq {player_id} (11350-11354),
  ChallengeRoleDetailInfo.lua:252; SignetForAnyPlayerRes {heros} (11356-11360)
  has no status and the 5_2746 listener opens only on msg.status == 0
  (:426-430), so the answer is inert.
  Both are reached only from another player's panel: TopRight.lua:210-212
  skips the player's own row and the arena offers only bots. Every id is
  answered empty. A bot's player_id is bots.BOT_OBJ_BASE + rank (bots.Bot),
  which fits these uint32 fields.
- 150_2071 SpardaArtifactMainForAnyPlayerReq {owner, district} (12158-12164),
  sent for every district by the artifact button (ChallengeRoleDetailInfo.lua
  :236-242). SpardaArtifactMainForAnyPlayerRes {af_info, equiped} (12166-12172)
  opens UI_ARTIFACT read-only (:387-391). ArtifactTotalPower.lua:72-73 reads
  af_info.base_attrs, so af_info is sent present and empty, the shape of the
  player's own 5_2534 with nothing equipped; no equipped artifacts (Wave 6 C1).

No Res here has a status except QuerySimplePlayerRes.
"""

from __future__ import annotations

import logging
import sqlite3

from server import db
from server.config import Config
from server.modules import arena, bots, team
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.otherplayer")

STATUS_OK = 0
STATUS_NO_TARGET = 335093    # 目标对手不存在

BOARD_LEVEL = 0              # TopView.TOP_TYPE_1 等级排行
BOARD_POWER = 1              # TopView.TOP_TYPE_2 玩家战力排行
BOARD_GUILD = 2              # TopView.TOP_TYPE_3 公会战力
BOARD_GOD_PVE = 4            # TopView.TOP_TYPE_5 神器pve通关排行

GUILD_PRESIDENT = 1          # ClientGuildMember.role of the president


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:
    M = registry.message_class

    def _player(session: Session) -> sqlite3.Row:
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _guild_name(row) -> str:
        gid = int(row["guild_id"])
        if not gid:
            return ""
        guild = conn.execute("SELECT name FROM guilds WHERE id = ?", (gid,)).fetchone()
        if guild is None:
            raise KeyError(f"guilds has no row {gid} (players.guild_id of {row['id']})")
        return guild["name"]

    def _power(pid: int) -> int:
        units = [
            team.build_fight_unit(registry, cfg, h, 1, conn=conn)
            for h in db.heroes_of(conn, pid)
        ]
        return bots.power(units)

    def _bot_at(pid: int, obj_id: int):
        """The bot a city-leaderboard objId (arena.BOT_OBJ_BASE + rank) names,
        or None when the player has no arena row or holds that rank."""
        rank = arena.bot_rank_of(obj_id)
        held = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (pid,)).fetchone()
        if rank is None or held is None or int(held["rank"]) == rank:
            return None
        return bots.bot(registry, cfg, conn, pid, rank)

    def simple_player(session: Session, req):
        row = _player(session)
        pid = int(row["id"])
        res = M("QuerySimplePlayerRes")()
        # The city leaderboard's Details sends player_type 1 for every row
        # (top/TopRight.lua:215-216), so ChallengeRoleDetailInfo.lua:57-61 asks
        # for a bot's profile too: answer it, guildless and nobility 0.
        b = _bot_at(pid, int(req.playerId)) if int(req.playerId) != pid else None
        if b is not None:
            res.status = STATUS_OK
            res.player.CopyFrom(M("ClientSimplePlayer")(
                id=int(req.playerId), nickname=b.nickname, level=b.level,
                ability=b.power, total_ability=b.power, vip=0, guild=0, guild_name="",
                guild_position=0, nobility_level=0, avatar=b.avatar,
                avatar_type=b.avatar_type,
            ))
            fill_required(res)
            return res
        if int(req.playerId) != pid:
            log.info("5_2033 for player %d refused %d: no player %d",
                     pid, STATUS_NO_TARGET, req.playerId)
            res.status = STATUS_NO_TARGET
            fill_required(res)
            return res
        power = _power(pid)
        gid = int(row["guild_id"])
        res.status = STATUS_OK
        res.player.CopyFrom(M("ClientSimplePlayer")(
            id=pid, nickname=row["nickname"], level=int(row["level"]),
            ability=power, total_ability=power, vip=int(row["vip"]),
            guild=gid, guild_name=_guild_name(row),
            guild_position=GUILD_PRESIDENT if gid else 0, nobility_level=0,
            avatar=int(row["avatar"]), avatar_type=int(row["avatar_type"]),
        ))
        fill_required(res)
        return res

    def ladder(session: Session, req):
        row = _player(session)
        pid = int(row["id"])
        kind = int(req.type)
        res = M("PlayerLadderRes")(type=kind)
        if kind == BOARD_LEVEL:
            obj, score = pid, int(row["level"])
        elif kind == BOARD_POWER:
            obj, score = pid, _power(pid)
        elif kind == BOARD_GUILD and int(row["guild_id"]):
            obj, score = int(row["guild_id"]), _power(pid)
        elif kind == BOARD_GOD_PVE:
            obj, score = pid, int(row["last_god_level"])
        else:
            if kind != BOARD_GUILD:
                log.info("5_2465 for player %d: no board of type %d", pid, kind)
            fill_required(res)
            return res
        res.ladder_info.add(
            rank=1, old_rank=1, objId=obj, type=kind, avatar=int(row["avatar"]),
            avatar_type=int(row["avatar_type"]), nickname=row["nickname"],
            guild_name=_guild_name(row), score=score, level=int(row["level"]),
        )
        res.my_rank, res.my_score = 1, score
        fill_required(res)
        return res

    def ladder_counts(session: Session, req):
        pid = int(_player(session)["id"])
        res = M("LadderPlayerSimpleInfoRes")(hero_count=0, angel_count=0, total_star=0)
        if int(req.rank_player_id) == pid:
            heroes = db.heroes_of(conn, pid)
            res.hero_count = len(heroes)
            res.angel_count = len(db.angels_of(conn, pid))
            res.total_star = sum(int(h["star"]) for h in heroes)
        fill_required(res)
        return res

    def bless_view(session: Session, req):
        res = M("BlessQueryPlayersRes")()
        fill_required(res)
        return res

    def signet_view(session: Session, req):
        res = M("SignetForAnyPlayerRes")()
        fill_required(res)
        return res

    def artifact_view(session: Session, req):
        res = M("SpardaArtifactMainForAnyPlayerRes")()
        res.af_info.SetInParent()
        fill_required(res)
        return res

    return {
        (5, 2033): simple_player,
        (5, 2077): ladder_counts,
        (5, 2465): ladder,
        (5, 2591): bless_view,
        (5, 2745): signet_view,
        (150, 2071): artifact_view,
    }
