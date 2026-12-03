"""Guild vault (公会秘藏, GVE) for a guild of one: 5_2651 GuildlevelQueryReq,
5_2653 GuildlevelChapterQueryReq, 5_2655 GuildlevelLevelQueryReq, 5_2657
GuildlevelFightReq, 5_2659 GuildlevelBuyCntReq, 5_2661
GuildlevelCheckLevelPrizeReq, 5_2639 GuildlevelCheckLevelsPrizeReq, 5_2663
GuildlevelQueryChapterPrizeReq, 5_2665 GuildlevelCheckChapterPrizeReq, 5_2667
GuildlevelQueryRankReq, 5_2669 GuildlevelChangeChapterReq (plan B2 Wave 5,
task B4; O-W5-8).

Step 1 (read-only; Lua under .stock/assets/scripts/app/game/, strings in
.stock/assets/res/language/Language_cn.lua):

- The rules text x10029 (Language_cn.lua:564): one chapter a day; the
  president picks tomorrow's chapter; 5 free fights a day; every fight pays a
  battle reward and score; best single and cumulative scores are ranked and
  paid by mail at 05:00; the monsters keep their HP between fights and a level
  is passed when they die; the last hit doubles the battle reward; the
  members get the passed levels' prizes; when every difficulty's levels are
  done the chapter is complete and a training level appears; then every
  member opens one chapter box; everything resets at 05:00. x10027 (:562):
  100 damage make 1 point, times the level's score rate.
- Chapters are chapter_info type 9, not 10: GuildChapterSelectedUI.lua:17-19
  (CHAPTER_TYPE 9, CHAPTER_DUMMY_TYPE 10) and :165 list type 9. The 18 type-9
  chapters (6010000..6180000) hold 15 stage_info rows each, 5 per stage
  `level` 1/2/3 (difficulty); chapter_info.relation_chapter names the type-10
  training dummy (训练假人, one stage, npc 木头人 with max_hp 2e9). So
  Config.gve_chapters()/gve_stages() (type 10) are the dummies; this module
  reads Config.chapters_of_type(9) and stages_in_chapter.
- A "level" is a stage_info entry (Level.level "关卡entry",
  allProtos.proto:9029; GVELevelSelectItem.lua:58). GUILDLEVEL_LEVEL_CNT
  "4,2,1" is "公会副本各难度关卡个数：简单,普通,困难": a chapter's levels are 4
  difficulty-1, 2 difficulty-2 and 1 difficulty-3 stages; chapter_levels takes
  the first of each by idx (the server's choice; the client lists msg.levels
  as sent, GVELevelListUI.lua:132-159).
- Score rate: stage_info.arg0 (GVELevelSelectItem.lua:136, the
  GUILDLEVEL_LEVEL_RATE read at :135 is commented out; arg0 is 1/1.6/2.5 in
  chapter 1 and grows per chapter). Score = floor(damage x 0.01 x arg0)
  (BattleFactoryGVEAuto.lua:49, x10027).
- Stage HP: the sum of npc_info.max_hp over npc_group_info(stage.group0).npc0
  ..npc5, at positions 1..6 (the replay builds them from npc_info,
  BattleUnit.lua:3947-3957; npc_info.hp_num is read by no Lua but a checksum).
  5_2656.fight_status[1].status lists {position, hp, max_hp, energy,
  max_energy, died} and MMLineUpCell:showStatus draws it by position
  (framework/MMLineUpCell.lua:134-170). The stored progress is dealt / stage
  HP, and the damage falls on the positions in order, so the per-position HP
  needs no column of its own.
- Recommended power, O-W5-8's denominator: the client shows recAbility =
  sum of npc_info.ability (+ the group angel's, 0 in every GVE group)
  (GVELevelSelectItem.lua:114-124). That column is not on the scale of
  bots.power: npc 60101001 has ability 1571 and bots.power 17116, npc
  61803009 85143 and 2178020, so any team would clamp at 1.0. The fielded
  power (bots.power over the hero units) is therefore set against
  bots.power over the stage's own npc units (stage_power): the same weights
  on both sides. recAbility stays the client's display only.
- progress is 0..1: x100 for the label (GVELevelListUI.lua:123-124,
  GVELevelSelectItem.lua:103-104, GuildChapterSelBox.lua:98), dead at >= 1
  (GVELevelSelectItem.lua:148).
- 5_2652 opens GUILD_CHAPTER_SEL_UI with the Res (FunctionType.lua:995-997):
  remain/max fight and buy counts (GuildChapterSelectedUI.lua:117-120),
  last_chapter = the highest open chapter, target_chapter = today's (status
  2, the only one attackable), next_chapter preselected in the picker
  (GuildChapterSelBox.lua:27-37, GuildChapterSelectedUI.lua:258-286,
  GuildChapterPopPanel.lua:203-219), guild_role 3 cannot pick
  (GuildChapterPopPanel.lua:152, 213).
- 5_2654 {target_chapter, progress, prize_status = the chapter box red
  point, levels[{level, progress, prize_status 0/1/2}]}
  (GVELevelListUI.lua:114-160). 5_2656: cd = seconds to the reset; the fight
  button asks x10039 "关卡已重置" once now >= now + cd (GVELevelDetailUI.lua:
  150-159, 313-318), so a level outside today's chapter answers cd 0.
- 5_2657 {level, units = [angel, hero slot 1..6]} (GVELevelLine.lua:120-135,
  186-202). The 5_2658 listener takes one fight and fetches
  msg.fights[1].reporter_id with 211_2251 (:107-113), with no status test
  that matters: a refusal with no fights would raise there, so every
  refusal answers one inert report (result 0, score 0, no prize, no
  progress). The client pre-checks the count and a dead level
  (GVELevelDetailUI.lua:320-332), not the line-up, guild or unlock.
  The end screen reads damage, score, prizes (GVELevelResult.lua:67-147);
  the replay is FightType.NPC_GVE_AUTO 20 (type/FightType.lua:35), always a
  win on the client (BattleFactoryGVEAuto.lua:81-84) and never reported
  back. A ClientFightUnit.hp/ClientFightUnitInitial is read by no replay
  Lua (only BattleTestUI), so the report's defenders carry the remaining HP
  as their max_hp and the dead ones are left out.
- Battle reward: stage_info.invisible_drops (1610100 = 100 category 70
  gve_money), doubled for the last hit. Level prize: visible_drops (shown and
  re-shown on claim, GVELevelDetailUI.lua:188-245).
- 5_2659 {buy_cnt}: the client prices buy k with GUILDLEVEL_BUY_CNT_COST
  "price|count" tiers in diamonds (GVELeftTimePanel.lua:22-30, 70-86, 136)
  and caps at remain_buy_cnt (:155-163); the listener adds buy_cnt fights
  itself (:165-176). max_buy_cnt = vip_info 20170 (公会副本购买挑战次数).
- 5_2663/5_2665: the 50 guildlevel_prize_info boxes, prize_status 0 = not
  passed (x10041), 1 = may pick, 2 = picked (x10040 "明天再接再厉"), cd to
  the reset; 5_2665 {position 0..49} answers {entry}
  (GVEChapterAwardUI.lua:193-371, 644).
- 5_2667 {rank_type = tab - 1}: 0 best single score, 1 cumulative, 2 the
  guild's chapter progress (values [chapter, progress]), 3 today's total
  (GVERankUI.lua:98-130, 197; z000046-z000049). Prizes by rank:
  guildlevel_one_fight_prize_info / guildlevel_all_fight_prize_info.
- 5_2669 {chapter}: the 5_2670 listener sets next_chapter and floats d00151
  修改成功 (GuildChapterSelectedUI.lua:137-144). It is registered without
  isRecError, so a non-zero header status skips it (MMMsgDispatcher.lua:
  121-127): the refusals 338007 and 327681 go in session.reply_status
  (Wave 10 B3, O-W10-8; run 25a d1: 338007 floats, no d00151, the picker
  stays open).

No GVE Res has a status field (allProtos.proto:8989-9173): a refusal changes
nothing, logs a WARNING with its language.db code and answers the current
state (an empty Res where there is none).

Guild of one (O-W5-6, O-W5-8; the gve table has no last/next chapter column):
today's target is gve.chapter and is always the highest open chapter. When
it is passed, the next chapter opens (last_chapter = next_chapter = the next
one) and becomes the target at the 05:00 roll. Picking that chapter changes
nothing; an earlier chapter is passed (338007); anything else 327681. The
rank is the
player alone at 1; best_score and total_score are the day's, mailed at the
roll (100350 / 100360 at rank 1, body "1") and reset with the fight counts,
the levels and the boxes.

The training dummy (Wave 10 B3, O-W10-6; x10029 point 11 "出现训练关卡供玩家
消耗多余挑战次数"): chapter_info.relation_chapter names a type-10 chapter
whose one `level` 0 stage is the dummy (6010000 -> 6990100 训练假人, six npc
60109000 at max_hp 2e9, arg0 1, invisible_drops 1610100). The client declares
CHAPTER_DUMMY_TYPE 10 and uses it nowhere (GuildChapterSelectedUI.lua:18-19);
a level item reads stage_info by entry and hides the progress bar when
stage_info.level is 0 (GVELevelSelectItem.lua:58, 63, 106), and
GVELevelListUI.lua:114-203 lists and opens any msg.levels item. So once
today's target is passed, 5_2654 lists the dummy last {level, progress 0,
prize_status 0}, 5_2655 answers it at full HP with the day's cd, and 5_2657
on it takes the normal checks (attempts, line-up), uses an attempt and
deals estimate_damage against the chapter's hard level (the last of
chapter_levels: its stage HP and stage power, capped at uint32), scored at
the dummy's arg0, paying its invisible_drops never doubled; the report shows
the dummy at full HP, fight_result 0, no gve_levels row, so 5_2661 answers
330245. Before the target is passed the dummy is refused like any level
outside the chapter (inert, 327681). Run 25a (d2): the 8th item draws with
no progress bar, the detail and the replay work, LUA ERROR 0.

The join day (Wave 10 B3, O-W10-7; x10029 point 3 "玩家加入公会当日无法参与
当日的公会秘藏玩法"): the guild of one has one join, its creation
(guilds.created). On db.day_key(05:00, created) 5_2657 is refused 338008 in
the header (session.reply_status, an empty GuildlevelFightRes): no attempt,
no report. Run 25a (d3): the client floats the code, no Lua error, the
line-up screen stays usable. Entry, lists, details and boxes stay open.

Status codes (language.db, table language):
  327681 系统内部错误, 327938 钻石不足, 327941 英雄不存在,
  327957 未满足此玩法的等级, 328457 女神不存在, 330245 未满足领取该奖励的条件,
  333569 你还没有加入一个公会, 337017 任务奖励已领取过了, 338003 没有奖励可领取,
  338007 章节已经通关了, 338008 加入公会当天暂不可参加公会秘藏，请明天再来, 338021 购买次数已经达到上限, 338024 挑战次数不足,
  338030 阵容不合法.
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Callable

from server import db
from server.config import Config
from server.modules import bots, drops, fightreport, hero, item, mail, notify, shop, team
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.gve")

FUNCTION_GVE = 60020                 # FunctionType.Guild_Gve_Chapter (FunctionType.lua:172)
CHAPTER_TYPE = 9                     # GuildChapterSelectedUI.CHAPTER_TYPE (:17)
FIGHT_TYPE_GVE = 20                  # FightType.NPC_GVE_AUTO (type/FightType.lua:35)
VIP_BUY_ENTRY = 20170                # vip_info 公会副本购买挑战次数
DAY_HOUR = 5                         # x10029 point 13: reset at 05:00
HERO_SLOTS = 6
ROLE_PRESIDENT = 1
AVATAR_TYPE_PLAYER = 0               # team.py:257, the player's own avatar
AVATAR_TYPE_HERO = 2                 # img/hero/head/ (ClientPlayer.lua:265-277)
RANK_ALONE = 1
MAIL_ONE = 100350                    # 公会秘藏单次积分排名, body = rank
MAIL_ALL = 100360                    # 公会秘藏累计积分排名, body = rank

DAMAGE_FLOOR, DAMAGE_CAP = 0.05, 1.0  # O-W5-8
DAMAGE_SPREAD = (0.9, 1.1)            # O-W5-8
SCORE_PER_DAMAGE = 0.01               # BattleFactoryGVEAuto.lua:49, x10027 point 1
LAST_HIT_FACTOR = 2                   # x10027 point 4, x10029 point 9
DAMAGE_MAX = 2**32 - 1                # uint32 GuildlevelFightRes.damage (allProtos.proto:9068-9070), O-W10-6

RANK_BEST, RANK_TOTAL, RANK_GUILD, RANK_TODAY = 0, 1, 2, 3

STATUS_INTERNAL = 327681             # 系统内部错误
STATUS_NO_DIAMOND = 327938           # 钻石不足
STATUS_NO_HERO = 327941              # 英雄不存在
STATUS_LOCKED = 327957               # 未满足此玩法的等级
STATUS_NO_ANGEL = 328457             # 女神不存在
STATUS_NOT_YET = 330245              # 未满足领取该奖励的条件
STATUS_NO_GUILD = 333569             # 你还没有加入一个公会
STATUS_CLAIMED = 337017              # 任务奖励已领取过了
STATUS_NOTHING = 338003              # 没有奖励可领取
STATUS_PASSED = 338007               # 章节已经通关了
STATUS_JOIN_DAY = 338008             # 加入公会当天暂不可参加公会秘藏，请明天再来 (O-W10-7)
STATUS_BUY_CAP = 338021              # 购买次数已经达到上限
STATUS_NO_FIGHTS = 338024            # 挑战次数不足
STATUS_BAD_LINEUP = 338030           # 阵容不合法


def _variable(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def chapters(cfg: Config) -> list:
    rows = cfg.chapters_of_type(CHAPTER_TYPE)
    if not rows:
        raise KeyError(f"chapter_info has no type-{CHAPTER_TYPE} chapter")
    return rows


def next_chapter(cfg: Config, chapter: int) -> int:
    """The chapter after `chapter` in idx order; the last one stays."""
    entries = [int(c["entry"]) for c in chapters(cfg)]
    at = entries.index(int(chapter))
    return entries[min(at + 1, len(entries) - 1)]


def chapter_levels(cfg: Config, chapter: int) -> list:
    """The stage_info rows of a chapter's levels: per difficulty (stage
    `level` 1, 2, 3) the first GUILDLEVEL_LEVEL_CNT of them by idx."""
    counts = [int(n) for n in _variable(cfg, "GUILDLEVEL_LEVEL_CNT").split(",")]
    stages = cfg.stages_in_chapter(int(chapter))
    out = []
    for difficulty, count in enumerate(counts, start=1):
        rows = [s for s in stages if int(s["level"]) == difficulty][:count]
        if len(rows) < count:
            raise KeyError(
                f"chapter {chapter} has {len(rows)} stages of level {difficulty},"
                f" GUILDLEVEL_LEVEL_CNT wants {count}")
        out.extend(rows)
    return out


def dummy_stage(cfg: Config, chapter: int):
    """The training dummy of a type-9 chapter (settled 8): the one `level` 0
    stage of its chapter_info.relation_chapter (6010000 -> 6990100)."""
    row = cfg.chapter(int(chapter))
    if row is None:
        raise KeyError(f"chapter_info has no row {chapter}")
    relation = int(row["relation_chapter"] or 0)
    rows = [s for s in cfg.stages_in_chapter(relation) if int(s["level"]) == 0]
    if len(rows) != 1:
        raise KeyError(
            f"chapter {chapter}: relation_chapter {relation} has {len(rows)} level-0 stages, want 1")
    return rows[0]


def stage_npcs(cfg: Config, stage) -> list[tuple[int, sqlite3.Row]]:
    """(position, npc_info row) of npc_group_info(stage.group0).npc0..5."""
    group_id = int(stage["group0"] or 0)
    group = cfg.conn("npc_group_info").execute(
        "SELECT * FROM npc_group_info WHERE entry = ?", (group_id,)).fetchone()
    if group is None:
        raise KeyError(f"npc_group_info has no row {group_id} (stage {stage['entry']})")
    out = []
    for k in range(HERO_SLOTS):
        entry = int(group[f"npc{k}"] or 0)
        if not entry:
            continue
        row = cfg.npc(entry)
        if row is None:
            raise KeyError(f"npc_info has no row {entry} (group {group_id})")
        out.append((k + 1, row))
    if not out:
        raise KeyError(f"npc_group_info {group_id} has no npc")
    return out


def stage_hp(cfg: Config, stage) -> int:
    return sum(int(row["max_hp"]) for _pos, row in stage_npcs(cfg, stage))


def hp_left(cfg: Config, stage, progress: float) -> list[tuple[int, sqlite3.Row, int, int]]:
    """(position, npc row, hp, max_hp) after progress x stage HP of damage,
    which falls on the positions in order."""
    npcs = stage_npcs(cfg, stage)
    total = sum(int(row["max_hp"]) for _pos, row in npcs)
    dealt = min(total, max(0, round(float(progress) * total)))
    out = []
    for position, row in npcs:
        top = int(row["max_hp"])
        take = min(top, dealt)
        dealt -= take
        out.append((position, row, top - take, top))
    return out


def estimate_damage(hp: int, power: float, stage_power: float, rng: random.Random) -> int:
    """O-W5-8: ceil(stage HP x clamp(power / stage power, 0.05, 1) x U(0.9, 1.1))."""
    ratio = min(max(float(power) / float(stage_power), DAMAGE_FLOOR), DAMAGE_CAP)
    return math.ceil(int(hp) * ratio * rng.uniform(*DAMAGE_SPREAD))


def score_of(damage: int, rate: float) -> int:
    return math.floor(int(damage) * SCORE_PER_DAMAGE * float(rate))


def seconds_to_reset(now: float) -> int:
    here = datetime.fromtimestamp(now)
    reset = here.replace(hour=DAY_HOUR, minute=0, second=0, microsecond=0)
    if reset <= here:
        reset += timedelta(days=1)
    return int(reset.timestamp() - now)


def _progress(conn: sqlite3.Connection, pid: int) -> dict[int, sqlite3.Row]:
    return {int(r["level"]): r for r in conn.execute(
        "SELECT * FROM gve_levels WHERE player_id = ?", (int(pid),))}


def chapter_progress(cfg: Config, conn: sqlite3.Connection, pid: int, chapter: int) -> float:
    """The mean of the chapter's level progresses (1.0 = passed)."""
    rows = _progress(conn, pid)
    levels = chapter_levels(cfg, chapter)
    values = [float(rows[int(s["entry"])]["progress"]) if int(s["entry"]) in rows else 0.0
              for s in levels]
    return min(1.0, sum(min(1.0, v) for v in values) / len(values))


def roll_day(
    registry: Registry, cfg: Config, conn: sqlite3.Connection, session: Session | None,
    pid: int, now: float, rng: random.Random | None = None,
) -> None:
    """The 05:00 reset (x10029 point 13), for an existing gve row: the day's
    best single and total scores are mailed at rank 1 when above 0, a passed
    target gives way to the next chapter, and counts, scores, levels and boxes
    start again."""
    row = conn.execute("SELECT * FROM gve WHERE player_id = ?", (int(pid),)).fetchone()
    if row is None:
        return
    today = db.day_key(DAY_HOUR, now)
    if row["day"] == today:
        return
    sent = False
    if row["day"]:
        for kind, entry, value in (("one", MAIL_ONE, int(row["best_score"])),
                                   ("all", MAIL_ALL, int(row["total_score"]))):
            if value <= 0:
                continue
            drop = cfg.guildlevel_rank_prize(kind, RANK_ALONE)
            prizes = drops.as_triples(drops.roll(cfg, drop, rng))
            mail.deliver(conn, cfg, pid, entry, prizes, int(now), body=str(RANK_ALONE))
            sent = True
    chapter = int(row["chapter"])
    if chapter_progress(cfg, conn, pid, chapter) >= 1.0:
        chapter = next_chapter(cfg, chapter)
    conn.execute(
        "UPDATE gve SET day = ?, chapter = ?, used = 0, bought = 0, best_score = 0,"
        " total_score = 0 WHERE player_id = ?", (today, chapter, int(pid)))
    conn.execute("DELETE FROM gve_levels WHERE player_id = ?", (int(pid),))
    conn.execute("DELETE FROM gve_chapter_prizes WHERE player_id = ?", (int(pid),))
    conn.commit()
    log.info("gve day %s for player %d: day %s ended (best %d, total %d), target %d",
             today, pid, row["day"], row["best_score"], row["total_score"], chapter)
    if sent and session is not None:
        notify.mail_arrived(registry, session)


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    rng = rng or random.Random()
    M = registry.message_class

    def _int(key: str) -> int:
        return int(float(_variable(cfg, key)))

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)).fetchone()
        return db.find_player(conn, settings.username)

    def _empty(name: str):
        res = M(name)()
        fill_required(res)
        return res

    def _refuse(name: str, cmd: str, pid: int, status: int, why: str):
        log.warning("%s for player %d refused %d: %s", cmd, pid, status, why)
        return _empty(name)

    def _guild(row):
        if int(row["guild_id"] or 0) <= 0:
            return None
        return conn.execute("SELECT * FROM guilds WHERE id = ?", (int(row["guild_id"]),)).fetchone()

    def _gve(pid: int):
        return conn.execute("SELECT * FROM gve WHERE player_id = ?", (pid,)).fetchone()

    def _enter(session: Session, name: str, cmd: str):
        """(player row, gve row, guild row, now), or (refusal Res, None, None, None)."""
        row = _player(session)
        pid = int(row["id"])
        guild_row = _guild(row)
        if guild_row is None:
            return _refuse(name, cmd, pid, STATUS_NO_GUILD, "no guild"), None, None, None
        if int(row["level"]) < cfg.function_unlock(FUNCTION_GVE):
            return (_refuse(name, cmd, pid, STATUS_LOCKED, f"level {row['level']}"),
                    None, None, None)
        now = now_of()
        if _gve(pid) is None:
            first = int(chapters(cfg)[0]["entry"])
            conn.execute("INSERT INTO gve (player_id, chapter, day) VALUES (?, ?, ?)",
                         (pid, first, db.day_key(DAY_HOUR, now)))
            conn.commit()
            log.info("player %d opens the guild vault at chapter %d", pid, first)
        else:
            roll_day(registry, cfg, conn, session, pid, now, rng)
        return _player(session), _gve(pid), guild_row, now

    # --- counts and chapters ----------------------------------------------------
    def _max_buy(row) -> int:
        raw = cfg.vip_value(VIP_BUY_ENTRY, int(row["vip"]))
        if raw in (None, ""):
            raise KeyError(f"vip_info {VIP_BUY_ENTRY} has no value for vip {row['vip']}")
        return int(float(raw))

    def _counts(row, gve_row) -> dict:
        bought, used = int(gve_row["bought"]), int(gve_row["used"])
        fights = _int("GUILDLEVEL_FIGHT_CNT") + bought
        max_buy = _max_buy(row)
        return {"remain_fight_cnt": max(0, fights - used), "max_fight_cnt": fights,
                "remain_buy_cnt": max(0, max_buy - bought), "max_buy_cnt": max_buy}

    def _chapters(pid: int, gve_row) -> tuple[int, int, float]:
        """(target, last open = next, target progress)."""
        target = int(gve_row["chapter"])
        progress = chapter_progress(cfg, conn, pid, target)
        last = next_chapter(cfg, target) if progress >= 1.0 else target
        return target, last, progress

    def _box_status(pid: int, chapter: int, progress: float) -> int:
        picked = conn.execute(
            "SELECT 1 FROM gve_chapter_prizes WHERE player_id = ? AND chapter = ?",
            (pid, chapter)).fetchone()
        if picked:
            return 2
        return 1 if progress >= 1.0 else 0

    def _levels(gve_row) -> dict[int, sqlite3.Row]:
        return {int(s["entry"]): s for s in chapter_levels(cfg, int(gve_row["chapter"]))}

    def _dummy_of(pid: int, gve_row):
        """The target's training dummy once the target is passed, else None (O-W10-6)."""
        target = int(gve_row["chapter"])
        if chapter_progress(cfg, conn, pid, target) < 1.0:
            return None
        return dummy_stage(cfg, target)

    def query(session: Session, req):
        name = "GuildlevelQueryRes"
        row, gve_row, guild_row, now = _enter(session, name, "5_2651")
        if gve_row is None:
            return row
        pid = int(row["id"])
        target, last, progress = _chapters(pid, gve_row)
        res = M(name)(
            last_chapter=last, target_chapter=target, progress=progress, next_chapter=last,
            guild_role=ROLE_PRESIDENT, **_counts(row, gve_row))
        fill_required(res)
        return res

    def chapter_query(session: Session, req):
        name = "GuildlevelChapterQueryRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2653")
        if gve_row is None:
            return row
        pid = int(row["id"])
        target, _last, progress = _chapters(pid, gve_row)
        res = M(name)(target_chapter=target, progress=progress,
                      prize_status=_box_status(pid, target, progress))
        stored = _progress(conn, pid)
        for entry in _levels(gve_row):
            got = stored.get(entry)
            res.levels.add(
                level=entry, progress=min(1.0, float(got["progress"])) if got else 0.0,
                prize_status=int(got["prize_status"]) if got else 0)
        if progress >= 1.0:
            # the training dummy, last (O-W10-6; GVELevelSelectItem.lua:106 hides
            # the progress bar of a `level` 0 stage; run 25a d2)
            res.levels.add(level=int(dummy_stage(cfg, target)["entry"]), progress=0.0,
                           prize_status=0)
        fill_required(res)
        return res

    def level_query(session: Session, req):
        name = "GuildlevelLevelQueryRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2655")
        if gve_row is None:
            return row
        pid, level = int(row["id"]), int(req.level)
        res = M(name)(progress=0.0, prize_status=0, cd=0, **_counts(row, gve_row))
        stage = _levels(gve_row).get(level)
        dummy = _dummy_of(pid, gve_row) if stage is None else None
        if dummy is not None and int(dummy["entry"]) == level:
            stage = dummy                             # always at full HP (O-W10-6)
        elif stage is None:
            log.info("5_2655 player %d asks level %d, not in chapter %d: cd 0",
                     pid, level, gve_row["chapter"])
            fill_required(res)
            return res
        got = _progress(conn, pid).get(level) if stage is not dummy else None
        progress = min(1.0, float(got["progress"])) if got else 0.0
        res.progress, res.cd = progress, seconds_to_reset(now)
        res.prize_status = int(got["prize_status"]) if got else 0
        team_status = res.fight_status.add()
        for position, npc_row, hp, top in hp_left(cfg, stage, progress):
            team_status.status.add(
                position=position, hp=hp, max_hp=top, energy=0,
                max_energy=int(npc_row["max_energy"] or 0), died=hp <= 0)
        fill_required(res)
        return res

    # --- prizes -----------------------------------------------------------------
    def _grant(session: Session, pid: int, triples) -> list:
        """grant_prizes plus the pushes; the ClientPrizeEntry list. grant_prizes
        commits the caller's staged state with the prizes; when it raises, the
        staged state is rolled back (the dispatcher never rolls back)."""
        try:
            changed = item.grant_prizes(conn, cfg, pid, triples)
        except Exception:
            conn.rollback()
            raise
        for hero_row_id in changed["heroes"]:
            hero_row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_row_id,)).fetchone()
            notify.hero_added(registry, session,
                              hero.build_client_hero(registry, cfg, hero_row, conn=conn))
        item.announce(registry, session, changed)
        notify.items_changed(registry, session, changed["items"])
        notify.player_changed(registry, session, {
            "gold": changed["gold"], "diamond": changed["diamond"], "energy": changed["energy"],
        })
        entries = [M("ClientPrizeEntry")(category=c, refer=r, amount=a) for c, r, a in triples]
        item.mark_converted(entries, changed)
        return entries

    def level_prize(session: Session, req):
        name = "GuildlevelCheckLevelPrizeRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2661")
        if gve_row is None:
            return row
        pid, level = int(row["id"]), int(req.level)
        stage = _levels(gve_row).get(level)
        got = _progress(conn, pid).get(level)
        status = int(got["prize_status"]) if got and stage is not None else 0
        if status == 2:
            return _refuse(name, "5_2661", pid, STATUS_CLAIMED, f"level {level} claimed")
        if status != 1:
            return _refuse(name, "5_2661", pid, STATUS_NOT_YET, f"level {level} not passed")
        triples = drops.as_triples(drops.roll(cfg, int(stage["visible_drops"]), rng))
        conn.execute("UPDATE gve_levels SET prize_status = 2 WHERE player_id = ? AND level = ?",
                     (pid, level))
        _grant(session, pid, triples)                 # commits the status with the prizes
        log.info("5_2661 player %d claims level %d: %s", pid, level, triples)
        return _empty(name)

    def all_level_prizes(session: Session, req):
        name = "GuildlevelCheckLevelsPrizeRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2639")
        if gve_row is None:
            return row
        pid = int(row["id"])
        stored = _progress(conn, pid)
        ready = [(e, s) for e, s in _levels(gve_row).items()
                 if e in stored and int(stored[e]["prize_status"]) == 1]
        if not ready:
            return _refuse(name, "5_2639", pid, STATUS_NOTHING, "no passed level unclaimed")
        triples = [t for _e, s in ready
                   for t in drops.as_triples(drops.roll(cfg, int(s["visible_drops"]), rng))]
        conn.executemany("UPDATE gve_levels SET prize_status = 2 WHERE player_id = ? AND level = ?",
                         [(pid, e) for e, _s in ready])
        res = M(name)()
        for entry in _grant(session, pid, triples):
            res.prizes.add().CopyFrom(entry)
        fill_required(res)
        log.info("5_2639 player %d claims levels %s: %s", pid, [e for e, _s in ready], triples)
        return res

    # --- the fight --------------------------------------------------------------
    def _check_units(pid: int, units) -> tuple[int, str] | None:
        if len(units) > 1 + HERO_SLOTS:
            return STATUS_BAD_LINEUP, f"{len(units)} units"
        heroes = [e for e in units[1:] if e]
        if not heroes or len(heroes) != len(set(heroes)):
            return STATUS_BAD_LINEUP, f"line-up {units}"
        owned = {int(r["entry"]) for r in db.heroes_of(conn, pid)}
        missing = [e for e in heroes if e not in owned]
        if missing:
            return STATUS_NO_HERO, f"heroes {missing} not owned"
        if units and units[0] and _angel_row(pid, units[0]) is None:
            return STATUS_NO_ANGEL, f"angel {units[0]} not owned"
        return None

    def _angel_row(pid: int, entry: int):
        return conn.execute(
            "SELECT * FROM angels WHERE player_id = ? AND angel_entry = ?",
            (pid, int(entry))).fetchone()

    def _attacker(row, units):
        """The fielded team (heroes at slot + 1, the angel at 0) and its power."""
        pid = int(row["id"])
        owned: dict[int, sqlite3.Row] = {}
        for hero_row in db.heroes_of(conn, pid):
            owned.setdefault(int(hero_row["entry"]), hero_row)
        hero_units = [
            team.build_fight_unit(registry, cfg, owned[e], slot + 1,
                                  hero.runes_of(conn, owned[e]), conn=conn)
            for slot, e in enumerate(units[1:]) if e
        ]
        power = bots.power(hero_units)
        base = M("ClientFightTeamBase")(
            id=pid, source=0, level=int(row["level"]), fightAbility=power,
            name=row["nickname"], avatar=int(row["avatar"]), origin="", district=0,
            avatar_type=AVATAR_TYPE_PLAYER)
        for u in hero_units:
            base.units.add().CopyFrom(u)
        if units[0]:
            base.units.add().CopyFrom(
                fightreport.angel_unit(registry, cfg, _angel_row(pid, units[0])))
        return base, power

    def _defender(stage, left, stage_power: int):
        """The stage's living npcs, each with its remaining HP as max_hp."""
        lead = left[0][1]
        base = M("ClientFightTeamBase")(
            id=int(stage["entry"]), source=0, level=int(lead["level"] or 1),
            fightAbility=stage_power, name=str(stage["name"]),
            avatar=int(lead["head_icon_id"] or 0), origin="", district=0,
            avatar_type=AVATAR_TYPE_HERO)
        for position, npc_row, hp, _top in left:
            if hp <= 0:
                continue
            u = hero.build_npc_fight_unit(registry, cfg, int(npc_row["entry"]), position)
            u.unit.max_hp = hp
            base.units.add().CopyFrom(u)
        return base

    def _inert(session: Session, req, status: int | None = None, why: str = ""):
        """A refused 5_2657 still answers one fight: GVELevelLine.lua:112
        fetches msg.fights[1].reporter_id on every answer. The report is the
        fielded team (owned units only) against the level's npcs at full HP,
        result 0, score 0; no damage, prize or progress. status None: _enter
        has logged the refusal already."""
        name = "GuildlevelFightRes"
        row = _player(session)
        pid, level = int(row["id"]), int(req.level)
        if status is not None:
            log.warning("5_2657 for player %d refused %d: %s", pid, status, why)
        units = [int(e) for e in req.units][:1 + HERO_SLOTS]
        owned = {int(r["entry"]) for r in db.heroes_of(conn, pid)}
        safe = [units[0] if units and units[0] and _angel_row(pid, units[0]) else 0]
        for e in units[1:]:
            safe.append(e if e in owned and e not in safe[1:] else 0)
        attacker, _power = _attacker(row, safe)
        stage = cfg.stage(level)
        try:
            npcs = stage_npcs(cfg, stage) if stage is not None else []
        except KeyError:
            npcs = []
        if npcs:
            stage_power = bots.power([
                hero.build_npc_fight_unit(registry, cfg, int(r["entry"]), p) for p, r in npcs])
            defender = _defender(stage, hp_left(cfg, stage, 0.0), stage_power)
        else:
            defender = M("ClientFightTeamBase")(
                id=level, source=0, level=1, fightAbility=0, name="", avatar=0, origin="",
                district=0, avatar_type=AVATAR_TYPE_HERO)
        rid = fightreport.save(registry, conn, pid, FIGHT_TYPE_GVE, attacker, [defender],
                               0, 0, rng, int(now_of()))
        conn.commit()
        res = M(name)(damage=0, rate=0, score=0, prize_status=0, chapter_prize_status=0)
        res.fights.add(reporter_id=rid, fight_result=0, score=0)
        fill_required(res)
        return res

    def _dummy_fight(session: Session, row, gve_row, dummy, units, now: float):
        """O-W10-6: damage against the chapter's hard level (its HP and stage
        power, not capped by the dummy's 6 x 2e9 HP), score at the dummy's
        arg0, its invisible_drops never doubled; an attempt is used and the
        scores count, but no gve_levels row, no level prize, fight_result 0."""
        name = "GuildlevelFightRes"
        pid, level = int(row["id"]), int(dummy["entry"])
        hard = chapter_levels(cfg, int(gve_row["chapter"]))[-1]
        stage_power = bots.power([
            hero.build_npc_fight_unit(registry, cfg, int(r["entry"]), p)
            for p, r in stage_npcs(cfg, hard)])
        attacker, power = _attacker(row, units)
        damage = min(DAMAGE_MAX, estimate_damage(stage_hp(cfg, hard), power, stage_power, rng))
        rate = float(dummy["arg0"])
        score = score_of(damage, rate)
        battle = drops.as_triples(drops.roll(cfg, int(dummy["invisible_drops"]), rng))
        mark = len(session.outbox)
        try:
            rid = fightreport.save(
                registry, conn, pid, FIGHT_TYPE_GVE, attacker,
                [_defender(dummy, hp_left(cfg, dummy, 0.0), stage_power)], 0, score, rng,
                int(now))
            conn.execute(
                "UPDATE gve SET used = used + 1, best_score = MAX(best_score, ?),"
                " total_score = total_score + ? WHERE player_id = ?", (score, score, pid))
            res = M(name)(damage=damage, rate=rate, score=score, prize_status=0,
                          chapter_prize_status=0)
            for entry in _grant(session, pid, battle):    # the one commit
                res.prizes.add().CopyFrom(entry)
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        res.fights.add(reporter_id=rid, fight_result=0, score=score)
        fill_required(res)
        log.info(
            "5_2657 player %d dummy %d: power %d vs hard level %d (stage %d), damage %d,"
            " score %d, report %d, battle reward %s", pid, level, power, int(hard["entry"]),
            stage_power, damage, score, rid, battle)
        return res

    def fight(session: Session, req):
        name = "GuildlevelFightRes"
        row, gve_row, guild_row, now = _enter(session, name, "5_2657")
        if gve_row is None:
            return _inert(session, req)               # _enter logged the refusal
        pid, level = int(row["id"]), int(req.level)
        if db.day_key(DAY_HOUR, int(guild_row["created"])) == db.day_key(DAY_HOUR, now):
            # O-W10-7 in the header (run 25a d3: floats, the line-up stays open);
            # no attempt, no report
            session.reply_status = STATUS_JOIN_DAY
            return _refuse(name, "5_2657", pid, STATUS_JOIN_DAY,
                           f"guild {guild_row['id']} joined today ({guild_row['created']})")
        units = [int(e) for e in req.units]
        if _counts(row, gve_row)["remain_fight_cnt"] <= 0:
            return _inert(session, req, STATUS_NO_FIGHTS,
                          f"{gve_row['used']} fights used, {gve_row['bought']} bought")
        stage = _levels(gve_row).get(level)
        if stage is None:
            dummy = _dummy_of(pid, gve_row)
            if dummy is not None and int(dummy["entry"]) == level:
                bad = _check_units(pid, units)
                if bad is not None:
                    return _inert(session, req, *bad)
                return _dummy_fight(session, row, gve_row, dummy, units, now)
            return _inert(session, req, STATUS_INTERNAL,
                          f"level {level} is not in chapter {gve_row['chapter']}")
        got = _progress(conn, pid).get(level)
        progress = float(got["progress"]) if got else 0.0
        if progress >= 1.0:
            return _inert(session, req, STATUS_INTERNAL, f"level {level} already cleared")
        bad = _check_units(pid, units)
        if bad is not None:
            return _inert(session, req, *bad)

        total = stage_hp(cfg, stage)
        left = hp_left(cfg, stage, progress)
        remaining = sum(hp for _p, _r, hp, _t in left)
        stage_power = bots.power([
            hero.build_npc_fight_unit(registry, cfg, int(r["entry"]), p)
            for p, r in stage_npcs(cfg, stage)])
        attacker, power = _attacker(row, units)
        damage = min(remaining, estimate_damage(total, power, stage_power, rng))
        rate = float(stage["arg0"])
        score = score_of(damage, rate)
        cleared = damage >= remaining
        new_progress = 1.0 if cleared else (total - remaining + damage) / total
        battle = drops.as_triples(drops.roll(cfg, int(stage["invisible_drops"]), rng))
        if cleared:
            battle = [(c, r, a * LAST_HIT_FACTOR) for c, r, a in battle]

        rid = fightreport.save(
            registry, conn, pid, FIGHT_TYPE_GVE, attacker, [_defender(stage, left, stage_power)],
            int(cleared), score, rng, int(now))
        conn.execute(
            "INSERT OR REPLACE INTO gve_levels (player_id, level, progress, prize_status)"
            " VALUES (?, ?, ?, ?)", (pid, level, new_progress, 1 if cleared else 0))
        conn.execute(
            "UPDATE gve SET used = used + 1, best_score = MAX(best_score, ?),"
            " total_score = total_score + ? WHERE player_id = ?", (score, score, pid))
        chapter_done = cleared and chapter_progress(cfg, conn, pid, int(gve_row["chapter"])) >= 1.0
        res = M(name)(damage=damage, rate=rate, score=score, prize_status=1 if cleared else 0,
                      chapter_prize_status=1 if chapter_done else 0)
        # grant_prizes vets the reward before it writes, and commits the report,
        # the level and the counts with it (the arena's pattern)
        for entry in _grant(session, pid, battle):
            res.prizes.add().CopyFrom(entry)
        res.fights.add(reporter_id=rid, fight_result=int(cleared), score=score)
        fill_required(res)
        log.info(
            "5_2657 player %d level %d: power %d vs stage %d, damage %d of %d left, score %d,"
            " progress %.4f -> %.4f, report %d, battle reward %s", pid, level, power,
            stage_power, damage, remaining, score, progress, new_progress, rid, battle)
        return res

    # --- buying, chapters, boxes, rank --------------------------------------------
    def buy(session: Session, req):
        name = "GuildlevelBuyCntRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2659")
        if gve_row is None:
            return row
        pid, want, bought = int(row["id"]), int(req.buy_cnt), int(gve_row["bought"])
        counts = _counts(row, gve_row)
        state = M(name)(remain_buy_cnt=counts["remain_buy_cnt"], max_buy_cnt=counts["max_buy_cnt"])
        fill_required(state)
        if want < 1:
            log.warning("5_2659 for player %d refused %d: buy_cnt %d", pid, STATUS_INTERNAL, want)
            return state
        if want > counts["remain_buy_cnt"]:
            log.warning("5_2659 for player %d refused %d: %d wanted, %d of %d left", pid,
                        STATUS_BUY_CAP, want, counts["remain_buy_cnt"], counts["max_buy_cnt"])
            return state
        tiers = _variable(cfg, "GUILDLEVEL_BUY_CNT_COST")
        cost = sum(shop.refresh_cost(tiers, bought + k) for k in range(want))
        if int(row["diamond"]) < cost:
            log.warning("5_2659 for player %d refused %d: %d buys cost %d, has %d", pid,
                        STATUS_NO_DIAMOND, want, cost, row["diamond"])
            return state
        conn.execute("UPDATE gve SET bought = bought + ? WHERE player_id = ?", (want, pid))
        db.spend(conn, pid, diamond=cost)             # commits the UPDATE too
        notify.player_changed(registry, session, {"diamond": int(row["diamond"]) - cost})
        log.info("5_2659 player %d buys %d fights for %d diamonds", pid, want, cost)
        state.remain_buy_cnt -= want
        return state

    def change_chapter(session: Session, req):
        name = "GuildlevelChangeChapterRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2669")
        if gve_row is None:
            return row
        pid, want = int(row["id"]), int(req.chapter)
        target, last, _progress_ = _chapters(pid, gve_row)
        entries = [int(c["entry"]) for c in chapters(cfg)]
        if want == last:
            log.info("5_2669 player %d picks chapter %d, already the next", pid, want)
        elif want in entries and entries.index(want) < entries.index(last):
            # O-W10-8 in the header: the 5_2670 listener is skipped, so no
            # d00151 (MMMsgDispatcher.lua:121-127; run 25a d1)
            session.reply_status = STATUS_PASSED
            log.warning("5_2669 for player %d refused %d: chapter %d is passed",
                        pid, STATUS_PASSED, want)
        else:
            session.reply_status = STATUS_INTERNAL
            log.warning("5_2669 for player %d refused %d: chapter %d is not open (last %d)",
                        pid, STATUS_INTERNAL, want, last)
        return _empty(name)

    def _box_entries() -> list[int]:
        rows = cfg.conn("guildlevel_prize_info").execute(
            "SELECT entry FROM guildlevel_prize_info ORDER BY entry").fetchall()
        if not rows:
            raise KeyError("guildlevel_prize_info has no rows")
        return [int(r["entry"]) for r in rows]

    def box_query(session: Session, req):
        name = "GuildlevelQueryChapterPrizeRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2663")
        if gve_row is None:
            return row
        pid = int(row["id"])
        target, _last, progress = _chapters(pid, gve_row)
        res = M(name)(prize_status=_box_status(pid, target, progress), cd=seconds_to_reset(now))
        for got in conn.execute(
                "SELECT * FROM gve_chapter_prizes WHERE player_id = ? AND chapter = ?"
                " ORDER BY position", (pid, target)):
            res.prizes.add(entry=int(got["entry"]), position=int(got["position"]),
                           player_name=row["nickname"], player_id=pid)
        fill_required(res)
        return res

    def box_pick(session: Session, req):
        name = "GuildlevelCheckChapterPrizeRes"
        row, gve_row, _guild_row, now = _enter(session, name, "5_2665")
        if gve_row is None:
            return row
        pid, position = int(row["id"]), int(req.position)
        target, _last, progress = _chapters(pid, gve_row)
        status = _box_status(pid, target, progress)
        if status == 2:
            return _refuse(name, "5_2665", pid, STATUS_CLAIMED, f"chapter {target} box picked")
        if status != 1:
            return _refuse(name, "5_2665", pid, STATUS_NOT_YET, f"chapter {target} not passed")
        entries = _box_entries()
        if not 0 <= position < len(entries):
            return _refuse(name, "5_2665", pid, STATUS_INTERNAL, f"box position {position}")
        entry = rng.choice(entries)
        conn.execute(
            "INSERT INTO gve_chapter_prizes (player_id, chapter, position, entry)"
            " VALUES (?, ?, ?, ?)", (pid, target, position, entry))
        prize = cfg.guildlevel_prize(entry)
        _grant(session, pid, [prize])                 # commits the row with the prize
        log.info("5_2665 player %d opens box %d of chapter %d: entry %d %s",
                 pid, position, target, entry, prize)
        res = M(name)(entry=entry)
        fill_required(res)
        return res

    def rank(session: Session, req):
        name = "GuildlevelQueryRankRes"
        row, gve_row, guild_row, now = _enter(session, name, "5_2667")
        if gve_row is None:
            return row
        pid, kind = int(row["id"]), int(req.rank_type)
        if kind == RANK_BEST:
            values = [int(gve_row["best_score"])]
        elif kind in (RANK_TOTAL, RANK_TODAY):
            values = [int(gve_row["total_score"])]
        elif kind == RANK_GUILD:
            target, _last, progress = _chapters(pid, gve_row)
            values = [target, progress]
        else:
            return _refuse(name, "5_2667", pid, STATUS_INTERNAL, f"rank_type {kind}")
        res = M(name)(rank=RANK_ALONE)
        res.values.extend(values)
        line = res.rank_lists.add(
            id=pid, name=row["nickname"], avatar=int(row["avatar"]),
            avatar_type=AVATAR_TYPE_PLAYER, level=int(row["level"]), rank=RANK_ALONE,
            updown=0, guild_id=int(guild_row["id"]), guild_name=str(guild_row["name"]),
            guild_role="", district_id=0, district_name="")
        line.values.extend(values)
        fill_required(res)
        return res

    return {
        (5, 2639): all_level_prizes,
        (5, 2651): query,
        (5, 2653): chapter_query,
        (5, 2655): level_query,
        (5, 2657): fight,
        (5, 2659): buy,
        (5, 2661): level_prize,
        (5, 2663): box_query,
        (5, 2665): box_pick,
        (5, 2667): rank,
        (5, 2669): change_chapter,
    }
