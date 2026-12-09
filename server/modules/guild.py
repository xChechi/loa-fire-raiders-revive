"""A guild of one (公会): 5_2401 CreateGuildReq, 5_2403 QueryGuildReq, 5_2409
QueryGuildInfoReq, 5_2419 GuildLeaveReq, 5_2427 GuildAnnouncementReq, 5_2471
GuildReviewReq; 5_2417 QueryGuildMallReq, 5_2461 QueryGuildTechReq, 5_2463
DonateGuildTechReq, 5_2475 ActiveRewardReq; and the answered ids 5_2405,
5_2407, 5_2411, 5_2413, 5_2415, 5_2421, 5_2423, 5_2425, 5_2429 (plan B2 Wave
5, task B3; O-W5-6, O-W5-7); 5_2699 ChangeGuildNameReq (plan B2 Wave 7, task
B1; O-W7-3) and 5_2817 PresidentMassMailReq (O-W7-4).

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
(notify.PLAYER_FIELDS); guild_id and diamond are pushed. So create also
queues 5_2474 GuildNameChangeNotify {guild_name} after those pushes (plan B2
Wave 10 B1, O-W10-10): its listener stores player.guild_name
(view/RPGGame.lua:1137-1140), which the profile shows, f00177 "None" while it
is "" or guild_id == 0 (view/ui/MyGroupInfoUI.lua:201-203). The rename uses
the same push (run 22). A leave needs none: guild_id 0 reads as None
(MyGroupInfoUI.lua:202).

Research (5_2461 QueryGuildTechReq, 5_2463 DonateGuildTechReq):

- SociatyResearchPanel sends 5_2461 {} on open (sociatyResearch/
  SociatyResearchPanel.lua:16-17) and groups msg.techs by building; a
  building with no tech in the answer is drawn locked with "$科技需要\n公会$级
  后解锁" and the level-1 row's unlock_level (SociatyResearchBox.lua:68-83,
  Language_cn.lua:3794), so guild_technology_info.unlock_level is a guild
  level. It reads gold_donate_times, diamond_donate_times, donate_cooldown
  (SociatyResearchPanel.lua:62-73).
- Each tech row is looked up at (building, effect_type, level) and shows
  exp / that row's exp; a row with exp 0 is the top level (SociatyResearch
  DonateBox.lua:101-112), so a line starts at level 1, exp 0.
- The donate popup splits GUILD_TECH_DONATE_GOLD / _DIAMOND into res | exp |
  功勋 | per day (SociatyResearchDonatePopup.lua:21-36), pre-checks gold or
  diamonds and the day's count (:308-339), sends 5_2463 {building,
  effect_type, donate_type 1 gold / 2 diamond} (:341-356); the 5_2464
  listener adds 1 to its own count and shows rs.tech (:358-368). At the top
  level it still donates after ad0_alert_topLv "该项科技已满级，但是捐献仍然
  可以获得功勋、完成任务和精彩活动" (:316-318, Language_cn.lua:3823): a donation to
  a maxed tech pays 功勋 and counts task 14070, with no tech exp. That is the
  client's rule, so 333617 is never answered.
- The 功勋 is paid twice (O-W13-3 OWNER RULING 04-12-2026, Board card
  f-059ceb): its 300 as guild money (category 59, guild_money, Wave 10) and
  the same 300 as nobility exp (category 60, nobility.add; the popup draws it
  with costIcon60, SociatyResearchDonatePopup.lua:138-139, 182-183). Both are
  written in the donation's one transaction; nobility.announce queues 5_2008
  ident 1 and, on a level-up, 5_2468 after the reply.
- A level step needs the next row's unlock_level <= the guild level; until
  then exp stops at the row's exp (the server's choice; no client path).
- 5_2461 lists every line of Config.guild_tech_lines whose level-1
  unlock_level <= the guild level, at its guild_techs state or level 1, exp
  0. Lines above the guild level are omitted, so their building is drawn
  locked (SociatyResearchBox.lua:71-83) and 5_2463 is not sent for them.

Activity (O-W5-7) and active rewards (5_2475 ActiveRewardReq):

- ARENA_SCORE_CALC_ACTIVITY 0.02 is "竞技场多少积分换算1点公会活跃": 0.02 arena
  points make 1 activity, so activity = score / 0.02 (a 2-point fight is
  100), capped by MAX_ARENA_SCORE_CALC_ACTIVITY 500 a day, which is exactly
  ARENA_ATTACK_COUNT 5 x ARENA_WIN_SCORE 2 / 0.02. add_arena_score is the
  entry point for the arena (B1). The stock data also has
  USE_ENERGY_CALC_ACTIVITY 1 (cap 800) and ANGEL_SCORE_CALC_ACTIVITY 10 (cap
  1000), the member's level_ and angel_activity_val (SociatyMainSelectedBox.
  lua:38-41). Wave 6 A3 (O-W6-7) wires spent energy: add_energy_activity,
  called by mystery.on_energy_spent, keeps its share in
  guild_daily.energy_activity (sent as level_activity_val); the arena cap
  applies to activity - energy_activity. The angel source stays 0.
- Empty seats mirror the player (plan B2 Wave 10 B1, O-W5-7 -> O-W10-1). A
  guild of one could not level: its sources give at most 1,300 a day against
  57,500 exp to level 15. guild_level_info (50 rows: entry, level, exp,
  max_member) gives the exp to the next level (500 at level 1, +500 a level
  to 5000 at 10, 6000-9000 at 11-14, 10000 at 15, ..., 0 at 50 = the top)
  and max_member (25 at levels 1-2, +1 every two levels: 32 at 15, 35 at
  22, 40 at 30). Each add credits added x max_member of the guild's level
  read BEFORE the add (the player's seat plus max_member - 1 empty ones) to
  guilds.exp, with its level steps up to GUILD_MAX_LEVEL (no cap, O-W10-3),
  and the same to guild_daily.guild_activity, the day's guild total. The
  player's activity, energy_activity, the 500 / 800 daily caps and task
  14060 stay personal. The 人员增加 research (+1 member) is not counted, as
  member_max ignores it. Only activity earned after Wave 10 is mirrored.
- SociatyMainAwardPanel reads guild.tdy_total_actives (ClientGuildBase,
  allProtos.proto:8306) and the player's member.active_reward bits (bit
  index = row - 1) against guild_active_reward_info.active_val (10000 ->
  1330000, 20000 -> 1330100, 40000 -> 1330200; SociatyMainAwardPanel.lua:
  24-39, 138-180, a box lights at tdy_total_actives >= active_val, :31,
  146-147); the box sends 5_2475 {index = row - 1} and the 5_2476 listener
  shows resData.reward and sets bit `index` (SociatyMainAwardBox.lua:
  118-137). _base sends guild_activity as tdy_total_actives, and 5_2475
  checks the same total (O-W10-2), so the server pays what the panel
  lights.
- 5_2417 QueryGuildMallReq is the hall's own view (SociatyMain.lua:186,
  209-219): QueryGuildMallRes {guild}.

Answered ids, the guild of one (O-W5-6): each logs its code and changes
nothing. 5_2405 apply (SociatySelectedBox.lua:139, 184) 333574; 5_2407
applications (SociatyMain.lua:381) 333576 with an empty member list; 5_2411
train info (FunctionType.lua:1481, no trainees); 5_2413 a trainee
(sociatyTrainUI/SociatyTrainCtr.lua:21) 333571; 5_2415 train
(sociatyTrainView/TrainCtr.lua:89) 333579 for the player, 333571 for anyone
else; 5_2421 kick (sociatyMain/SociatyMainSelectedBox.lua:253) 333598 for the
player, 333571 for anyone else; 5_2423 / 5_2425 transfer / promote
(:262 / :275) 333571; 5_2429 force apply (sociatyList/SociatySelectedBox.lua:
146) 333574. The 5_2424 listener demotes the player to role 3 on any answer
(SociatyMain.lua:308-347); no stock path reaches it, because the member list
holds only the player.

Rename (5_2699 ChangeGuildNameReq, plan B2 Wave 7 B1, O-W7-3):

- The 改名 button is shown only for role 1 (SociatyMain.lua:87-89, 528-533)
  and pre-checks player.diamond >= GUILD_CHANGE_NAME_COST (6000, read at
  :38 and SociatyNameChangeAlert.lua:107; all10003 otherwise, :422-428).
  The alert's field caps at 12 (SociatyNameChangeAlert.lua:122-123) and
  floats c00283 for an empty name or the placeholder (:154-156);
  SociatyMain:createStart keeps the name in self.guild_name and sends
  5_2699 {name} (:666-671).
- The only 5_2700 listener (SociatyMain.lua:431-434) sets the name label to
  self.guild_name and floats gh000001 公会改名成功 on any answer that has no
  header status. ChangeGuildNameRes is empty, so every refusal goes out
  through session.reply_status. guild_name is read from the guild views
  (SociatyMain, SociatyList, SociatySelectedBox, SociatyRightCell), which
  _base fills from guilds.name, so the next 5_2409 / 5_2417 carries it.

Mass mail (5_2817 PresidentMassMailReq, Wave 7 B1, O-W7-4):

- The president taps the own member row (sociatyMain/SociatyMainSelectedBox.
  lua:167-172) -> 群发邮件 -> SociatyMainEditEmailPanel (MAX_LENGTH 70,
  :20, 123-124). SociatyMainEmailDetailedPanel:sendEmail floats h12015 for
  an empty content (:51-55) and sends 5_2817 {content} (:64). Client patch
  36 registers a one-shot 5_2818 listener first and floats h12042
  公会邮件已发送！ only on success; a refusal floats its header code instead
  (run 23 row 7).
- Mail 101300 (mail_info): sender_nickname |, subject |公会邮件, body
  "全体会员：\n       |", expires 7. The client fills each | from the mail's
  own sender / subject / body (mail.py docstring, "Text").

Status codes (language.db, table language, verified 30-11-2026):
  327681 系统内部错误, 327937 金币不足, 327938 钻石不足,
  327957 未满足此玩法的等级, 330245 未满足领取该奖励的条件, 332034 奖励已领取,
  333569 你还没有加入一个公会, 333570 你已经在公会中了,
  333571 此玩家不在此公会中, 333574 没有此公会, 333576 没有公会申请记录,
  333578 没有此权限, 333579 不能训练自己, 333598 不能踢出自己,
  333603 公会名称已经被注册, 333604 公会名称为空, 333606 公会名称过长,
  333607 公告过长, 333614 公会技能未开放,
  333615 公会技能金币捐赠次数用完, 333616 公会技能钻石捐赠次数用完.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from fractions import Fraction
from typing import Callable

from server import db
from server.config import Config
from server.modules import drops, events, item, mail, nobility, notify, picnic
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.guild")

FUNCTION = 10250                     # 公会, unlock_level 30 (functions.db)
ROLE_PRESIDENT = 1                   # SociatyList.lua:184
NAME_MAX = 12                        # SociatyCreateAlertPanel.lua:121
ANNOUNCEMENT_MAX = 50                # SociatyMainAnnouncementPanel.lua:123
MASS_MAIL_MAX = 70                   # O-W7-4: SociatyMainEditEmailPanel.MAX_LENGTH (:20)
MASS_MAIL_ENTRY = 101300             # mail_info: sender |, subject |公会邮件, expires 7
DAY_HOUR = 5                         # the 05:00 day boundary (O-W3-9)
DONATE_GOLD = 1                      # SociatyResearchDonatePopup.lua:342
DONATE_DIAMOND = 2                   # SociatyResearchDonatePopup.lua:350

STATUS_INTERNAL = 327681             # 系统内部错误
STATUS_NOT_ENOUGH_GOLD = 327937      # 金币不足
STATUS_NOT_ENOUGH_DIAMOND = 327938   # 钻石不足
STATUS_FUNCTION_LOCKED = 327957      # 未满足此玩法的等级
STATUS_REWARD_NOT_REACHED = 330245   # 未满足领取该奖励的条件
STATUS_REWARD_CLAIMED = 332034       # 奖励已领取
STATUS_NO_GUILD = 333569             # 你还没有加入一个公会
STATUS_IN_GUILD = 333570             # 你已经在公会中了
STATUS_NOT_MEMBER = 333571           # 此玩家不在此公会中
STATUS_NO_SUCH_GUILD = 333574        # 没有此公会
STATUS_NO_APPLICATION = 333576       # 没有公会申请记录
STATUS_NO_PERMISSION = 333578        # 没有此权限
STATUS_TRAIN_SELF = 333579           # 不能训练自己
STATUS_KICK_SELF = 333598            # 不能踢出自己
STATUS_NAME_TAKEN = 333603           # 公会名称已经被注册
STATUS_NAME_EMPTY = 333604           # 公会名称为空
STATUS_NAME_TOO_LONG = 333606        # 公会名称过长
STATUS_ANNOUNCEMENT_TOO_LONG = 333607  # 公告过长
STATUS_TECH_LOCKED = 333614          # 公会技能未开放
STATUS_GOLD_DONATIONS_USED = 333615  # 公会技能金币捐赠次数用完
STATUS_DIAMOND_DONATIONS_USED = 333616  # 公会技能钻石捐赠次数用完


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables has no value for {key}")
    return raw


def today(now: float | None = None) -> str:
    return db.day_key(DAY_HOUR, now)


def daily(conn: sqlite3.Connection, pid: int, now: float | None = None) -> dict:
    """Today's guild_daily counters; a row of another day reads as all 0."""
    day = today(now)
    row = conn.execute("SELECT * FROM guild_daily WHERE player_id = ?", (int(pid),)).fetchone()
    out = {"gold_donations": 0, "diamond_donations": 0, "activity": 0, "active_rewards": 0,
           "energy_activity": 0, "guild_activity": 0}
    if row is not None and row["day"] == day:
        out = {key: int(row[key]) for key in out}
    return out


def _save_daily(conn: sqlite3.Connection, pid: int, counters: dict, now: float | None) -> None:
    conn.execute(
        "INSERT INTO guild_daily (player_id, day, gold_donations, diamond_donations,"
        " activity, active_rewards, energy_activity, guild_activity)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(player_id)"
        " DO UPDATE SET day = excluded.day, gold_donations = excluded.gold_donations,"
        " diamond_donations = excluded.diamond_donations, activity = excluded.activity,"
        " active_rewards = excluded.active_rewards,"
        " energy_activity = excluded.energy_activity,"
        " guild_activity = excluded.guild_activity",
        (int(pid), today(now), counters["gold_donations"], counters["diamond_donations"],
         counters["activity"], counters["active_rewards"], counters["energy_activity"],
         counters["guild_activity"]),
    )


def _donate_terms(cfg: Config, key: str) -> tuple[int, int, int, int]:
    """GUILD_TECH_DONATE_*: res | exp | 功勋 | per day."""
    parts = _var(cfg, key).split("|")
    if len(parts) != 4:
        raise ValueError(f"{key} is not res|exp|功勋|per day: {parts}")
    res, exp, money, per_day = (int(p) for p in parts)
    return res, exp, money, per_day


def add_arena_score(
    conn: sqlite3.Connection, cfg: Config, registry: Registry, session: Session | None,
    pid: int, score: int, now: float | None = None, commit: bool = True,
) -> int:
    """O-W5-7: turn arena points into guild activity (score /
    ARENA_SCORE_CALC_ACTIVITY, today's total capped by
    MAX_ARENA_SCORE_CALC_ACTIVITY), add it to the guild's exp with its level
    steps and to task 14060. Returns the activity added (0 without a guild).
    commit=False leaves the commit to the caller."""
    pid = int(pid)
    player = conn.execute("SELECT guild_id FROM players WHERE id = ?", (pid,)).fetchone()
    if player is None or not int(player["guild_id"]):
        return 0
    guild_id = int(player["guild_id"])
    rate = Fraction(_var(cfg, "ARENA_SCORE_CALC_ACTIVITY"))
    cap = int(_var(cfg, "MAX_ARENA_SCORE_CALC_ACTIVITY"))
    counters = daily(conn, pid, now)
    # The arena's share of today is the total minus the energy share (O-W6-7).
    arena_today = counters["activity"] - counters["energy_activity"]
    added = max(0, min(int(Fraction(int(score)) / rate), cap - arena_today))
    if not added:
        return 0
    counters["activity"] += added
    try:
        level, exp, credited = _add_guild_exp(conn, cfg, pid, guild_id, added)
        counters["guild_activity"] += credited
        _save_daily(conn, pid, counters, now)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    events.bump(conn, cfg, registry, session, pid, events.KIND_GUILD_ACTIVITY, n=added, now=now,
                commit=commit)
    log.info("player %d: %d arena points, +%d guild activity (%d today); guild %d credited %d"
             " (x%d seats, %d today) level %d exp %d", pid, score, added, counters["activity"],
             guild_id, credited, credited // added, counters["guild_activity"], level, exp)
    return added


def add_energy_activity(
    conn: sqlite3.Connection, cfg: Config, registry: Registry, session: Session | None,
    pid: int, energy: int, now: float | None = None, commit: bool = True,
) -> int:
    """O-W6-7: turn spent energy into guild activity (energy /
    USE_ENERGY_CALC_ACTIVITY, today's energy share capped by
    MAX_USE_ENERGY_CALC_ACTIVITY), add it to activity and energy_activity, to
    the guild's exp with its level steps and to task 14060. Returns the
    activity added (0 without a guild). commit=False leaves the commit to the
    caller (mystery.on_energy_spent)."""
    pid = int(pid)
    player = conn.execute("SELECT guild_id FROM players WHERE id = ?", (pid,)).fetchone()
    if player is None or not int(player["guild_id"]):
        return 0
    guild_id = int(player["guild_id"])
    rate = Fraction(_var(cfg, "USE_ENERGY_CALC_ACTIVITY"))
    cap = int(_var(cfg, "MAX_USE_ENERGY_CALC_ACTIVITY"))
    counters = daily(conn, pid, now)
    added = max(0, min(int(Fraction(int(energy)) / rate), cap - counters["energy_activity"]))
    if not added:
        return 0
    counters["activity"] += added
    counters["energy_activity"] += added
    try:
        level, exp, credited = _add_guild_exp(conn, cfg, pid, guild_id, added)
        counters["guild_activity"] += credited
        _save_daily(conn, pid, counters, now)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
        raise
    events.bump(conn, cfg, registry, session, pid, events.KIND_GUILD_ACTIVITY, n=added, now=now,
                commit=commit)
    log.info("player %d: %d energy spent, +%d guild activity (%d today, %d from energy);"
             " guild %d credited %d (x%d seats, %d today) level %d exp %d", pid, energy, added,
             counters["activity"], counters["energy_activity"], guild_id, credited,
             credited // added, counters["guild_activity"], level, exp)
    return added


def _add_guild_exp(
    conn: sqlite3.Connection, cfg: Config, pid: int, guild_id: int, added: int,
) -> tuple[int, int, int]:
    """O-W10-1: credit `added` x max_member of the guild's level before the
    add (the player's seat and the empty ones) to the guild's exp, step its
    level up through guild_level_info (exp to the next level, 0 at the top)
    up to GUILD_MAX_LEVEL, store it and return (level, exp, credited). Every
    raise comes before the one write."""
    guild = conn.execute("SELECT level, exp FROM guilds WHERE id = ?", (guild_id,)).fetchone()
    if guild is None:
        raise KeyError(f"player {pid} names guild {guild_id}, which has no guilds row")
    level = int(guild["level"])
    factor = int(cfg.guild_level(level)["max_member"])   # read before the level steps
    credited = int(added) * factor
    exp = int(guild["exp"]) + credited
    top = int(_var(cfg, "GUILD_MAX_LEVEL"))
    while level < top:
        need = int(cfg.guild_level(level)["exp"])
        if need <= 0 or exp < need:
            break
        exp -= need
        level += 1
    conn.execute("UPDATE guilds SET level = ?, exp = ? WHERE id = ?", (level, exp, guild_id))
    return level, exp, credited


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
    rng: random.Random | None = None,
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
        counters = daily(conn, int(player["id"]), now_of())
        msg.activity_val = counters["activity"]
        # O-W6-7: the energy share shows as level_activity_val, the rest is the arena's.
        msg.level_activity_val = counters["energy_activity"]
        msg.arena_activity_val = counters["activity"] - counters["energy_activity"]
        msg.active_reward = counters["active_rewards"]
        fill_required(msg)

    def _base(msg, guild, player, session: Session) -> None:
        """Fill a ClientGuildBase with the guild of one. The player's banquet
        settles first when it is due (B4), so picnics shows the grills as they
        are."""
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
        msg.tdy_total_actives = daily(conn, int(player["id"]), now_of())["guild_activity"]
        effects = picnic.tech_effects(conn, cfg, int(guild["id"]))
        msg.tech_picnic_small_effect = effects["small"]
        msg.tech_picnic_big_effect = effects["big"]
        for building in cfg.guild_buildings():
            if int(building["unlock_level"]) <= level:
                msg.buildings.add(
                    building=int(building["entry"]), level=1,
                    location_x=int(building["location_x"]),
                    location_y=int(building["location_y"]),
                )
        _member(msg.member.add(), player)
        now = now_of()
        picnic.settle_due(conn, cfg, registry, session, int(player["id"]), now)
        for grill in picnic.picnic_infos(conn, cfg, int(guild["id"]), now):
            msg.picnics.add(**grill)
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
                _base(res.guild, current, player, session)
            fill_required(res)
            return res
        try:
            cur = conn.execute(
                "INSERT INTO guilds (owner, name, created) VALUES (?, ?, ?)",
                (pid, guild_name, int(now_of())),
            )
            guild_id = int(cur.lastrowid)
            conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (guild_id, pid))
            db.spend(conn, pid, diamond=cost)         # commits the guild with the spend
        except Exception:
            conn.rollback()
            raise
        player = _player(session)
        notify.player_changed(registry, session, {
            "guild_id": guild_id, "diamond": int(player["diamond"])})
        notify.guild_name_changed(registry, session, guild_name)   # O-W10-10
        events.refresh(conn, cfg, registry, session, pid, now=now_of())
        _base(res.guild, _guild_of(player), player, session)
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
            _base(res.guilds.add(), guild, player, session)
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
            _base(res.guild, guild, player, session)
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

    def mall(session: Session, req):
        name = "QueryGuildMallRes"
        res = registry.message_class(name)()
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
        else:
            if req.HasField("guild_id") and int(req.guild_id) not in (0, int(guild["id"])):
                _warn(name, STATUS_NO_SUCH_GUILD, f"guild {req.guild_id}; answering the own guild")
            _base(res.guild, guild, player, session)
        fill_required(res)
        return res

    # --- research -----------------------------------------------------------
    def _tech_state(guild_id: int, building: int, effect_type: int) -> tuple[int, int]:
        row = conn.execute(
            "SELECT level, exp FROM guild_techs WHERE guild_id = ? AND building = ?"
            " AND effect_type = ?", (guild_id, building, effect_type),
        ).fetchone()
        return (int(row["level"]), int(row["exp"])) if row is not None else (1, 0)

    def techs(session: Session, req):
        """Every research line the guild level has unlocked (its level-1
        unlock_level <= the guild level), at its guild_techs state or level 1,
        exp 0, and today's donation counts. A locked line is omitted: the
        client draws a building locked exactly when the answer has no tech for
        it (SociatyResearchBox.lua:71-83), and DonateBox.lua:103-106 needs a
        guild_technology_info row at the sent level, which starts at 1."""
        name = "QueryGuildTechRes"
        res = registry.message_class(name)(donate_cooldown=0)
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
            fill_required(res)
            return res
        guild_id, guild_level = int(guild["id"]), int(guild["level"])
        for line in cfg.guild_tech_lines():
            if int(line["unlock_level"]) > guild_level:
                continue
            building, effect_type = int(line["building"]), int(line["effect_type"])
            level, exp = _tech_state(guild_id, building, effect_type)
            res.techs.add(building=building, effect_type=effect_type, level=level, exp=exp)
        counters = daily(conn, int(player["id"]), now_of())
        res.gold_donate_times = counters["gold_donations"]
        res.diamond_donate_times = counters["diamond_donations"]
        fill_required(res)
        return res

    def donate(session: Session, req):
        name = "DonateGuildTechRes"
        building, effect_type = int(req.building), int(req.effect_type)
        res = registry.message_class(name)()
        res.tech.building, res.tech.effect_type = building, effect_type
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
            fill_required(res)
            return res
        pid, guild_id, now = int(player["id"]), int(guild["id"]), now_of()
        level, exp = _tech_state(guild_id, building, effect_type)
        res.tech.level, res.tech.exp = level, exp
        counters = daily(conn, pid, now)
        refusal = None
        try:
            first = cfg.guild_tech(building, effect_type, 1)
        except KeyError:
            first = None
        if req.donate_type == DONATE_GOLD:
            key, count, have, short, used = (
                "GUILD_TECH_DONATE_GOLD", "gold_donations", int(player["gold"]),
                STATUS_NOT_ENOUGH_GOLD, STATUS_GOLD_DONATIONS_USED)
        elif req.donate_type == DONATE_DIAMOND:
            key, count, have, short, used = (
                "GUILD_TECH_DONATE_DIAMOND", "diamond_donations", int(player["diamond"]),
                STATUS_NOT_ENOUGH_DIAMOND, STATUS_DIAMOND_DONATIONS_USED)
        else:
            key = None
        if key is None:
            refusal = (STATUS_INTERNAL, f"donate_type {req.donate_type}")
        elif first is None:
            refusal = (STATUS_TECH_LOCKED, f"no guild_technology_info line ({building}, {effect_type})")
        elif int(guild["level"]) < int(first["unlock_level"]):
            refusal = (STATUS_TECH_LOCKED,
                       f"guild level {guild['level']} < {first['unlock_level']}")
        else:
            cost, add_exp, money, per_day = _donate_terms(cfg, key)
            if counters[count] >= per_day:
                refusal = (used, f"{counters[count]}/{per_day} today")
            elif have < cost:
                refusal = (short, f"{have} < {cost}")
        if refusal is not None:
            _warn(name, *refusal)
            fill_required(res)
            return res
        # The new level and exp first: a config raise below writes nothing.
        need = int(cfg.guild_tech(building, effect_type, level)["exp"])  # a stored level must exist
        if need > 0:                                  # 0 = the top level: 功勋 only
            exp += add_exp
            while need > 0 and exp >= need:
                try:
                    nxt = cfg.guild_tech(building, effect_type, level + 1)
                except KeyError:
                    raise KeyError(
                        f"guild_technology_info ({building}, {effect_type}) level {level}"
                        f" has exp {need} but no level {level + 1}") from None
                if int(guild["level"]) < int(nxt["unlock_level"]):
                    exp = need                         # waits for the guild level
                    break
                exp -= need
                level += 1
                need = int(nxt["exp"])
            if need <= 0:
                exp = 0
        mark = len(session.outbox)
        try:
            conn.execute(
                "INSERT INTO guild_techs (guild_id, building, effect_type, level, exp)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT(guild_id, building, effect_type)"
                " DO UPDATE SET level = excluded.level, exp = excluded.exp",
                (guild_id, building, effect_type, level, exp),
            )
            conn.execute("UPDATE players SET guild_money = guild_money + ? WHERE id = ?",
                         (money, pid))
            # O-W13-3 owner ruling: the same 功勋 is also nobility exp (category 60)
            change = nobility.add(conn, cfg, pid, money, commit=False)
            counters[count] += 1
            _save_daily(conn, pid, counters, now)
            if req.donate_type == DONATE_GOLD:
                db.spend(conn, pid, gold=cost, commit=False)
            else:
                db.spend(conn, pid, diamond=cost, commit=False)
            player = _player(session)
            paid = "gold" if req.donate_type == DONATE_GOLD else "diamond"
            notify.player_changed(registry, session, {
                paid: int(player[paid]), "guild_money": int(player["guild_money"])})
            nobility.announce(registry, session, change)
            # O-W17-15: only this merit source re-pushes the heroes live, when
            # the new level reached a type-1 (all-hero stat) row.
            if (len(nobility.reached(cfg, change["level"], nobility.EFFECT_HERO_STAT))
                    > len(nobility.reached(cfg, change["old"], nobility.EFFECT_HERO_STAT))):
                from server.modules import hero     # lazily, as hero reaches nobility

                hero.push_all(registry, cfg, conn, session, pid)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        events.bump(conn, cfg, registry, session, pid, events.KIND_GUILD_DONATE, now=now)
        res.tech.level, res.tech.exp = level, exp
        log.info("player %d donated %d (%s) to tech (%d, %d): level %d exp %d, +%d guild_money,"
                 " +%d nobility exp (nobility %d -> %d, exp %d)",
                 pid, cost, key, building, effect_type, level, exp, money,
                 money, change["old"], change["level"], change["exp"])
        fill_required(res)
        return res

    def active_reward(session: Session, req):
        name = "ActiveRewardRes"
        index = int(req.index)
        res = registry.message_class(name)(index=index)
        player = _player(session)
        guild = _guild_of(player)
        if guild is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
            return res
        rows = cfg.guild_active_rewards()
        pid, now = int(player["id"]), now_of()
        counters = daily(conn, pid, now)
        if not 0 <= index < len(rows):
            _warn(name, STATUS_REWARD_NOT_REACHED, f"index {index} of {len(rows)}")
            return res
        need = int(rows[index]["active_val"])
        if counters["guild_activity"] < need:              # O-W10-2: the guild total
            _warn(name, STATUS_REWARD_NOT_REACHED,
                  f"guild activity {counters['guild_activity']} < {need}")
            return res
        if counters["active_rewards"] >> index & 1:
            _warn(name, STATUS_REWARD_CLAIMED, f"index {index}")
            return res
        rolled = drops.roll(cfg, int(rows[index]["reward"]), rng)
        triples = drops.as_triples(rolled)
        changed = item.grant_prizes(conn, cfg, pid, triples)
        counters["active_rewards"] |= 1 << index
        _save_daily(conn, pid, counters, now)
        conn.commit()
        item.announce(registry, session, changed)
        notify.items_changed(registry, session, changed["items"])
        notify.player_changed(registry, session, {
            "gold": changed["gold"], "diamond": changed["diamond"], "energy": changed["energy"]})
        entries = drops.to_prize_entries(registry, rolled)
        item.mark_converted(entries, changed)
        for entry in entries:
            res.reward.add().CopyFrom(entry)
        log.info("player %d: guild active reward %d (%d activity)", pid, index, need)
        return res

    # --- the guild of one: answered ids --------------------------------------
    def apply(session: Session, req):
        _warn("GuildApplicationRes", STATUS_NO_SUCH_GUILD, f"guild {req.guild_id} op {req.op}")
        return _empty("GuildApplicationRes", guild_id=int(req.guild_id), op=int(req.op),
                      review_pass=0)

    def applications(session: Session, req):
        _warn("GuildCheckApplicationRes", STATUS_NO_APPLICATION, f"op_type {req.op_type}")
        return _empty("GuildCheckApplicationRes", op_type=int(req.op_type),
                      application_id=int(req.application_id))

    def train_info(session: Session, req):
        name = "QueryGuildTrainInfoRes"
        if _guild_of(_player(session)) is None:
            _warn(name, STATUS_NO_GUILD, "no guild")
        return _empty(name, train_times=0, trainee_times=0)

    def trainee(session: Session, req):
        _warn("QueryGuildTraineeInfoRes", STATUS_NOT_MEMBER, f"trainee {req.trainee}")
        return _empty("QueryGuildTraineeInfoRes")

    def _self_or_member(name: str, target: int, self_status: int, session: Session) -> None:
        player = _player(session)
        if player is not None and target == int(player["id"]):
            _warn(name, self_status, f"player {target} is the player")
        else:
            _warn(name, STATUS_NOT_MEMBER, f"player {target}")

    def train(session: Session, req):
        _self_or_member("GuildTrainRes", int(req.trainee), STATUS_TRAIN_SELF, session)
        return _empty("GuildTrainRes", trainee=int(req.trainee), train=int(req.train))

    def kick(session: Session, req):
        _self_or_member("GuildCleanRes", int(req.player_id), STATUS_KICK_SELF, session)
        return _empty("GuildCleanRes")

    def _role_of(session: Session, target: int) -> int:
        player = _player(session)
        if player is not None and target == int(player["id"]) and _guild_of(player) is not None:
            return ROLE_PRESIDENT
        return 0

    def transfer(session: Session, req):
        _warn("GuildTransferRes", STATUS_NOT_MEMBER, f"player {req.player_id}")
        return _empty("GuildTransferRes", player_id=int(req.player_id),
                      role=_role_of(session, int(req.player_id)))

    def promote(session: Session, req):
        _warn("GuildPromoteRes", STATUS_NOT_MEMBER, f"player {req.player_id} op {req.op}")
        return _empty("GuildPromoteRes", player_id=int(req.player_id),
                      role=_role_of(session, int(req.player_id)))

    def force_apply(session: Session, req):
        player = _player(session)
        _warn("GuildForceApplicationRes", STATUS_NO_SUCH_GUILD, "no other guild")
        leave_time = int(player["guild_level_time"]) if player is not None else 0
        return _empty("GuildForceApplicationRes", guild_level_time=leave_time)

    # --- Wave 7 B1: refusals reach Lua through the header ---------------------
    def _refuse(session: Session, name: str, status: int, why: str):
        """Standing rule 2: the Res has no status field, so the code goes out
        in the header (session.reply_status) and the client skips its
        success branch."""
        log.warning("%s refused %d: %s", name, status, why)
        session.reply_status = status
        return _empty(name)

    def rename(session: Session, req):
        """5_2699 {name} (O-W7-3): the president pays GUILD_CHANGE_NAME_COST
        diamonds and the guild takes the new name."""
        name = "ChangeGuildNameRes"
        cost = int(_var(cfg, "GUILD_CHANGE_NAME_COST"))
        player = _player(session)
        guild = _guild_of(player)
        new_name = str(req.name).strip()
        refusal = None
        if guild is None:
            refusal = (STATUS_NO_GUILD, "no guild")
        elif int(guild["owner"]) != int(player["id"]):
            refusal = (STATUS_NO_PERMISSION, f"player {player['id']} is not the president")
        elif not new_name:
            refusal = (STATUS_NAME_EMPTY, "empty name")
        elif len(new_name) > NAME_MAX:
            refusal = (STATUS_NAME_TOO_LONG, f"{len(new_name)} characters > {NAME_MAX}")
        elif conn.execute("SELECT 1 FROM guilds WHERE name = ?", (new_name,)).fetchone():
            refusal = (STATUS_NAME_TAKEN, f"name {new_name!r}")
        elif int(player["diamond"]) < cost:
            refusal = (STATUS_NOT_ENOUGH_DIAMOND, f"{player['diamond']} < {cost}")
        if refusal is not None:
            return _refuse(session, name, *refusal)
        pid, guild_id = int(player["id"]), int(guild["id"])
        queued = len(session.outbox)
        try:
            db.spend(conn, pid, diamond=cost, commit=False)
            conn.execute("UPDATE guilds SET name = ? WHERE id = ?", (new_name, guild_id))
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        notify.player_changed(registry, session, {"diamond": int(_player(session)["diamond"])})
        notify.guild_name_changed(registry, session, new_name)
        log.info("player %d renamed guild %d %r -> %r for %d diamonds",
                 pid, guild_id, str(guild["name"]), new_name, cost)
        return _empty(name)

    def mass_mail(session: Session, req):
        """5_2817 {content} (O-W7-4): mail 101300 to every member (the guild
        of one: the player), sender the president's nickname, subject the
        guild name, body the content, no attachments."""
        name = "PresidentMassMailRes"
        player = _player(session)
        guild = _guild_of(player)
        content = str(req.content).strip()
        refusal = None
        if guild is None:
            refusal = (STATUS_NO_GUILD, "no guild")
        elif int(guild["owner"]) != int(player["id"]):
            refusal = (STATUS_NO_PERMISSION, f"player {player['id']} is not the president")
        # O-W7-4: no language.db code fits an empty or long mail (333607 公告过长
        # is the announcement's), so both answer 327681 系统内部错误.
        elif not content:
            refusal = (STATUS_INTERNAL, "empty content")
        elif len(content) > MASS_MAIL_MAX:
            refusal = (STATUS_INTERNAL, f"{len(content)} characters > {MASS_MAIL_MAX}")
        if refusal is not None:
            return _refuse(session, name, *refusal)
        pid, guild_id, now = int(player["id"]), int(guild["id"]), int(now_of())
        members = [int(r["id"]) for r in conn.execute(
            "SELECT id FROM players WHERE guild_id = ? ORDER BY id", (guild_id,))]
        queued = len(session.outbox)
        try:
            for member in members:
                mail.deliver(conn, cfg, member, MASS_MAIL_ENTRY, [], now, body=content,
                             commit=False, sender=str(player["nickname"]),
                             subject=str(guild["name"]))
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        if pid in members:
            notify.mail_arrived(registry, session)
        log.info("player %d mailed guild %d (%d members): %r", pid, guild_id, len(members), content)
        return _empty(name)

    return {
        (5, 2401): create,
        (5, 2403): search,
        (5, 2405): apply,
        (5, 2407): applications,
        (5, 2409): view,
        (5, 2411): train_info,
        (5, 2413): trainee,
        (5, 2415): train,
        (5, 2417): mall,
        (5, 2419): leave,
        (5, 2421): kick,
        (5, 2423): transfer,
        (5, 2425): promote,
        (5, 2427): announce,
        (5, 2429): force_apply,
        (5, 2461): techs,
        (5, 2463): donate,
        (5, 2471): review,
        (5, 2475): active_reward,
        (5, 2699): rename,
        (5, 2817): mass_mail,
    }
