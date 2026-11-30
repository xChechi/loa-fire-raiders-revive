"""A guild of one (公会): 5_2401 CreateGuildReq, 5_2403 QueryGuildReq, 5_2409
QueryGuildInfoReq, 5_2419 GuildLeaveReq, 5_2427 GuildAnnouncementReq, 5_2471
GuildReviewReq (plan B2 Wave 5, task B3; O-W5-6).

What the client reads (Step 1, read-only; paths under
.stock/assets/scripts/app/game/ unless noted):

- Entry (type/FunctionType.lua:1264-1275): with player.guild_id > 0 the
  client sends 5_2409 {}; else it opens UI_SOCIATY_LIST, which sends 5_2403
  {search_key = ""} on open (view/ui/sociaty/SociatyList.lua:154), on the
  search button (:145, the typed text) and on the back button (:120).
- 5_2404 QueryGuildRes {guilds}: SociatySelectedPanel:updateView(msg.guilds)
  (SociatyList.lua:188-199). Each row reads rank, guild_name, level,
  president_name, member_number, member_max, guild_announcement, review_lv,
  is_review, has_application, guild_id (sociatyList/SociatySelectedBox.lua:
  55-202).
- Create: the create button pops SociatyCreateAlertPanel ("您是否花费 3000
  钻石来创建公会？", the 3000 is a literal, sociatyList/
  SociatyCreateAlertPanel.lua:108); its text field has setMaxLength(12)
  (:120-121), an empty name floats c00283 and sends nothing (:150-154), then
  SociatyList:createStart sends 5_2401 {guild_name} (SociatyList.lua:168-172).
  The button first requires player.vip >= MAX_CREATE_GUILD_VIP_LEVEL, which
  is 13 (SociatyList.lua:101-104, app/MyApp.lua:5): below VIP 13 the stock
  client floats "需要VIP13才能创建公会" and never sends 5_2401.
- 5_2402 CreateGuildRes {guild}: the listener sets player.guild_id =
  msg.guild.guild_id and opens the guild with member {player_id, role 1,
  name} (SociatyList.lua:178-185, FunctionType.lua:1266-1268 ->
  SCENE_CONSORTIA).
- 5_2410 QueryGuildInfoRes {guild, member}: opens SCENE_CONSORTIA with both
  (FunctionType.lua:818-829). ConsortiaScene:getSelfPlace reads member.
  player_id and member.role (view/scenes/ConsortiaScene.lua:74-86); init
  reads guild.picnics (:705); initElements walks every guild_building_info
  row, takes its level from guild.buildings (default 1 when absent), its
  position from the table row, and locks it while unlock_level > guild.level
  (:626-663; consortiaScene/ConsortiaBuild.lua:198-200).
  So ClientGuildBase.buildings lists the buildings whose unlock_level <= the
  guild level, each at level 1 with the table's location.
- The hall (SociatyMain) sends 5_2417 when opened without data
  (view/ui/sociaty/SociatyMain.lua:181-187) and reads from QueryGuildMallRes.
  guild: member (the member list, and the player's own role from it,
  sociatyMain/SociatyMainSelectedPanel.lua:100-121), applications, level and
  exp against guild_level_info.exp (0 = 已满级), guild_name, member_number,
  member_max, rank, is_review (SociatyMain.lua:209-219, 604-641).
- Member rows (sociatyMain/SociatyMainSelectedBoxInfo1.lua:56-140,
  SociatyMainSelectedBoxInfo2.lua:57-91): name, avatar, avatar_type, level,
  role, last_login_time (0 = w10037 在线), activity_val, level_/angel_/
  arena_activity_val, player_id, rank and ability. Info1:84 concatenates
  data.rank before it checks for the player's own row, so rank is always set.
- Leave: the dismiss button confirms w10018 and sends 5_2419 {}
  (SociatyMain.lua:387-390, 487-490). The 5_2420 listener sets guild_id 0 and
  guild_level_time = msg.guild_level_time itself and floats f00185 (returned
  diamonds) or w10012 您已离开公会 when return_diamond is 0 (:259-276).
- Announcement: SociatyMainAnnouncementPanel's field has setMaxLength(50)
  (sociatyMain/SociatyMainAnnouncementPanel.lua:122-123); SociatyMain:
  changeAnnouncement sends 5_2427 {announcement} and sets it locally
  (SociatyMain.lua:479-484).
- Review: the auto-review check box sends 5_2471 {is_review, review_lv}
  (SociatyMain.lua:456-466); the Res is empty.

No guild Res has a `status` field (allProtos.proto:8385-8940), and the frame
header has none either, so every Lua `msg.status ~= 0` test sees 0 (Global
constraints, "Status"). A refusal changes nothing, logs a WARNING with its
language.db code and answers the current state.

The player's ClientPlayer.guild_name (field 37) is not a 5_2008 ident-1 field
(notify.PLAYER_FIELDS), so a new name reaches the client only through the
next QueryMyselfRes; guild_id and diamond are pushed.

Status codes (language.db, table language, verified 30-11-2026):
  327938 钻石不足, 327957 未满足此玩法的等级,
  333569 你还没有加入一个公会, 333570 你已经在公会中了,
  333603 公会名称已经被注册, 333604 公会名称为空, 333606 公会名称过长,
  333607 公告过长.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from typing import Callable

from server import db
from server.config import Config
from server.modules import events, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.guild")

FUNCTION = 10250                     # 公会, unlock_level 30 (functions.db)
ROLE_PRESIDENT = 1                   # SociatyList.lua:184
NAME_MAX = 12                        # SociatyCreateAlertPanel.lua:121
ANNOUNCEMENT_MAX = 50                # SociatyMainAnnouncementPanel.lua:123

STATUS_NOT_ENOUGH_DIAMOND = 327938   # 钻石不足
STATUS_FUNCTION_LOCKED = 327957      # 未满足此玩法的等级
STATUS_NO_GUILD = 333569             # 你还没有加入一个公会
STATUS_IN_GUILD = 333570             # 你已经在公会中了
STATUS_NAME_TAKEN = 333603           # 公会名称已经被注册
STATUS_NAME_EMPTY = 333604           # 公会名称为空
STATUS_NAME_TOO_LONG = 333606        # 公会名称过长
STATUS_ANNOUNCEMENT_TOO_LONG = 333607  # 公告过长


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables has no value for {key}")
    return raw


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _guild_of(player):
        if player is None or not int(player["guild_id"]):
            return None
        row = conn.execute(
            "SELECT * FROM guilds WHERE id = ?", (int(player["guild_id"]),)
        ).fetchone()
        if row is None:
            raise KeyError(
                f"player {player['id']} names guild {player['guild_id']}, which has no guilds row")
        return row

    def _warn(name: str, status: int, why: str) -> None:
        log.warning("%s would refuse %d (no status field): %s", name, status, why)

    def _empty(name: str, **fields):
        res = registry.message_class(name)(**fields)
        fill_required(res)
        return res

    def _member(msg, player) -> None:
        """Fill a ClientGuildMember with the player, the president (role 1)."""
        arena = conn.execute(
            "SELECT rank FROM arena WHERE player_id = ?", (int(player["id"]),)
        ).fetchone()
        msg.player_id = int(player["id"])
        msg.name = str(player["nickname"])
        msg.avatar = int(player["avatar"])
        msg.avatar_type = int(player["avatar_type"])
        msg.role = ROLE_PRESIDENT
        msg.last_login_time = 0                     # w10037 在线: the player is online
        msg.level = int(player["level"])
        msg.rank = int(arena["rank"]) if arena is not None else 0
        fill_required(msg)

    def _base(msg, guild, player) -> None:
        """Fill a ClientGuildBase with the guild of one."""
        level = int(guild["level"])
        msg.guild_id = int(guild["id"])
        msg.level = level
        msg.exp = int(guild["exp"])
        msg.guild_name = str(guild["name"])
        msg.guild_announcement = str(guild["announcement"])
        msg.president_name = str(player["nickname"])
        msg.member_number = 1
        msg.member_max = int(cfg.guild_level(level)["max_member"])
        msg.rank = 1
        msg.is_review = int(guild["is_review"])
        msg.review_lv = int(guild["review_lv"])
        for building in cfg.guild_buildings():
            if int(building["unlock_level"]) <= level:
                msg.buildings.add(
                    building=int(building["entry"]), level=1,
                    location_x=int(building["location_x"]),
                    location_y=int(building["location_y"]),
                )
        _member(msg.member.add(), player)
        fill_required(msg)

    def create(session: Session, req):
        name = "CreateGuildRes"
        res = registry.message_class(name)()
        player = _player(session)
        if player is None:
            _warn(name, STATUS_FUNCTION_LOCKED, "no player for this session")
            fill_required(res)
            return res
        pid = int(player["id"])
        current = _guild_of(player)
        unlock = cfg.function_unlock(FUNCTION)
        guild_name = str(req.guild_name).strip()
        cost = int(_var(cfg, "CREATE_GUILD_COST"))
        refusal = None
        if int(player["level"]) < unlock:
            refusal = (STATUS_FUNCTION_LOCKED, f"player level {player['level']} < {unlock}")
        elif current is not None:
            refusal = (STATUS_IN_GUILD, f"already in guild {current['id']}")
        elif not guild_name:
            refusal = (STATUS_NAME_EMPTY, "empty name")
        elif len(guild_name) > NAME_MAX:
            refusal = (STATUS_NAME_TOO_LONG, f"{len(guild_name)} characters > {NAME_MAX}")
        elif conn.execute("SELECT 1 FROM guilds WHERE name = ?", (guild_name,)).fetchone():
            refusal = (STATUS_NAME_TAKEN, f"name {guild_name!r}")
        elif int(player["diamond"]) < cost:
            refusal = (STATUS_NOT_ENOUGH_DIAMOND, f"{player['diamond']} < {cost}")
        if refusal is not None:
            _warn(name, *refusal)
            if current is not None:
                _base(res.guild, current, player)
            fill_required(res)
            return res
        db.spend(conn, pid, diamond=cost)
        cur = conn.execute(
            "INSERT INTO guilds (owner, name, created) VALUES (?, ?, ?)",
            (pid, guild_name, int(now_of())),
        )
        guild_id = int(cur.lastrowid)
        conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (guild_id, pid))
        conn.commit()
        player = _player(session)
        notify.player_changed(registry, session, {
            "guild_id": guild_id, "diamond": int(player["diamond"])})
        events.refresh(conn, cfg, registry, session, pid, now=now_of())
        _base(res.guild, _guild_of(player), player)
        log.info("player %d created guild %d %r for %d diamonds", pid, guild_id, guild_name, cost)
        fill_required(res)
        return res

    def search(session: Session, req):
        """O-W5-6: the only guild there is to find is the player's own."""
        res = registry.message_class("QueryGuildRes")()
        player = _player(session)
        guild = _guild_of(player)
        key = str(req.search_key)
        if guild is not None and key in str(guild["name"]):
            _base(res.guilds.add(), guild, player)
        fill_required(res)
        return res

    def view(session: Session, req):
        name = "QueryGuildInfoRes"
        res = registry.message_class(name)()
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
        else:
            _base(res.guild, guild, player)
            _member(res.member, player)
        fill_required(res)
        return res

    def leave(session: Session, req):
        """O-W5-6: the president is the only member, so leaving dissolves the
        guild; GUILD_DISSOLVE_RETURN_DIAMOND_PERCENT is 0."""
        name = "GuildLeaveRes"
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild to leave")
            leave_time = int(player["guild_level_time"]) if player is not None else 0
            return _empty(name, guild_level_time=leave_time, return_diamond=0)
        pid, guild_id, now = int(player["id"]), int(guild["id"]), int(now_of())
        percent = int(_var(cfg, "GUILD_DISSOLVE_RETURN_DIAMOND_PERCENT"))
        refund = int(_var(cfg, "CREATE_GUILD_COST")) * percent // 100
        conn.execute("DELETE FROM guild_techs WHERE guild_id = ?", (guild_id,))
        conn.execute("DELETE FROM guilds WHERE id = ?", (guild_id,))
        conn.execute(
            "UPDATE players SET guild_id = 0, guild_level_time = ?, diamond = diamond + ?"
            " WHERE id = ?", (now, refund, pid))
        conn.commit()
        if refund:
            notify.player_changed(registry, session, {"diamond": int(player["diamond"]) + refund})
        log.info("player %d left and dissolved guild %d (%d diamonds back)", pid, guild_id, refund)
        return _empty(name, guild_level_time=now, return_diamond=refund)

    def announce(session: Session, req):
        name = "GuildAnnouncementRes"
        player = _player(session)
        guild = _guild_of(player)
        text = str(req.announcement)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
        elif len(text) > ANNOUNCEMENT_MAX:
            _warn(name, STATUS_ANNOUNCEMENT_TOO_LONG, f"{len(text)} characters > {ANNOUNCEMENT_MAX}")
        else:
            conn.execute("UPDATE guilds SET announcement = ? WHERE id = ?", (text, int(guild["id"])))
            conn.commit()
        return _empty(name)

    def review(session: Session, req):
        name = "GuildReviewRes"
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
            return _empty(name)
        review_lv = int(req.review_lv) if req.HasField("review_lv") else int(guild["review_lv"])
        conn.execute(
            "UPDATE guilds SET is_review = ?, review_lv = ? WHERE id = ?",
            (int(req.is_review), review_lv, int(guild["id"])),
        )
        conn.commit()
        return _empty(name)

    return {
        (5, 2401): create,
        (5, 2403): search,
        (5, 2409): view,
        (5, 2419): leave,
        (5, 2427): announce,
        (5, 2471): review,
    }
