"""Arena (竞技场, function 10080, level 15) against bots: 7_3001-7_3025 (plan B2
Wave 5 B1, O-W5-2..O-W5-5, amendment 30-11-2026).

What the client reads (Lua under .stock/assets/scripts/app/game/):

- 7_3001 ArenaJoinReq {} (type/FunctionType.lua:1213, :1036 after a spar).
  The 7_3002 listener builds ArenaData and opens the UI (FunctionType.lua:
  417-429). ArenaData:updateData (model/arenaData/ArenaData.lua:52-89) reads
  rank, score, daily_count, paid_count, cd_time (absolute epoch, 0 = none,
  :61), refresh_count, prize_score, heroes (the 6-slot defence, hero
  entries, 0 = empty; getTopLayData :92-102), angel (entry, 0 = none) and
  enemy. arena_point is not read here (:16, :57): the shop reads the player's.
- prize_score is a bitmask: bit i-1 is tier i of ARENA_SCORE_PRIZE in its
  stock order (ArenaData.lua:64-72; TopButtonPanel.lua:38-50 and
  reward/ArenaRewardScrollPanel.lua:67, 135-151 walk the same order).
- Enemy cards (view/ui/arena/PlayerRender.lua:46-58): rank, avatar,
  avatar_type, nickname, ability, level; the hover line-up shows heroes and
  angel (OtherPlayerPanel.lua:37). ClientArenaPlayer.player_type: "0普通玩家，
  2机器人" (model/arenaData/ClientArenaPlayer.lua:30); a challenge sends
  {player_id, rank, player_type} back (ArenaCtr.lua:60-66,
  ArenaBattleLine.lua:59).
- Every arena Res but ArenaLadderRes has `status`. A non-zero status floats
  its language text and skips the listener (net/MMMsgDispatcher.lua:107-131),
  so a refusal changes nothing on either side.
- Listeners (ArenaCtr.lua:271-281): 7_3016 buy (paid_count + 1 locally,
  :105-112), 7_3018 cd reset (cd_time 0, :114-120), 7_3004 refresh
  (refresh_count + 1, new enemy, :122-129), 7_3006 rank (players sorted by
  rank; ArenaRankRender.lua:45-87 reads rank, nickname, level, ability,
  avatar, avatar_type), 7_3014 records (:153-192), 7_3008 line-up
  (:195-207), 7_3020 score prize (:258-263), 7_3010 defence saved (:266-268).
- Senders: 7_3005 :47, 7_3013 :51, 7_3007 {player_id, player_type} :56 (also
  view/ui/challenge/ChallengeRoleDetailInfo.lua:64-65), 7_3019 {score} :73
  (the tier's score value, ArenaRewardScrollPanel.lua:151), 7_3015 :285,
  7_3017 :288, 7_3003 :291, 7_3009 {heroes, angel} (ArenaUI.lua:310,
  ArenaLine.lua:140), 7_3011 (ArenaBattleLine.lua:59), 7_3023
  (tryTypeSelect/TryTypeHelpPanel.lua:45, sent at TryTypeHelpBasePanel.lua:
  236), 7_3025 (TopView.lua:77).
- 7_3024 ArenaQuerySelfRankRes {status, selfRank, maxRank}: selfRank 0 reads
  as "not started" (TryTypeHelpBasePanel.lua:244), maxRank is the best rank
  (:278). Answered without creating the arena row.
- 7_3026 ArenaLadderRes {ladder_info[LadderInfo], my_rank, my_score,
  my_top_rank}, no status (allProtos.proto:779-789). TopView.lua:96-101 shows
  my_rank and my_score; TopView.TOP_TYPE_4 = 3 is "竞技场玩家历史最高占力排行"
  (:17), so `score` is power, shown raw for this tab (top/TopRightRow.lua:
  119-146). TopRightRow reads rank, old_rank (:236-250), avatar,
  avatar_type, level, nickname and guild_name (:109, compared with "", so it
  is always sent). A tap on a row returns early when objId is the player's
  id (top/TopRight.lua:209-212); bots carry objId BOT_OBJ_BASE + rank
  (LadderInfo.objId is a uint32), the same id as their player_id everywhere
  else (bots.BOT_OBJ_BASE).
- The fight (7_3011 {player_id, rank, heroes (6 slots), angel, player_type}):
  ArenaFightRes fight_result 2 = "the opponent's rank changed, no fight"
  (ArenaBattleLine.lua:67-70; ArenaCtr.lua:221-227 floats d00090 and takes
  rank and enemy). Otherwise the client sends 211_2251 {reporter_id =
  fight_script} (ArenaBattleLine.lua:75-76) and replays the report; it
  counts daily_count + 1 and starts cd_time = now + ARENA_ATTACK_CD itself on
  any non-2 result and takes `score` (ArenaCtr.lua:211-219). After the replay
  ArenaCtr:battleOverHdr floats d00091/d00092 by fight_result, takes rank and
  enemy on a win, and shows showTopPanel(max_up_rank, rank, diamond) when
  diamond > 0 (:234-255); ArenaNewRankPanel.lua:62 shows the old best as
  max_up_rank + rank. owner/angel/heroes are handed to FightData:setExpInfo,
  which is empty (model/FightData.lua:211-213).
- The client never sends 211_2253 (run 17a, docs/dev-loop.md section 7):
  BattleFactoryArena.lua:144 needs a reporterId no stock Lua sets
  (ArenaBattleLine.lua:118 is commented out). So the server decides
  (amended O-W5-1): the attacker's fielded power (bots.power over the
  5_2327-shaped units, team.build_fight_unit) against the bot's power;
  attacker >= bot wins. The report's defenders are bots.routed(bot,
  ROUT_WIN) on a win and bots.routed(bot, ROUT_LOSS) on a loss, so the
  client's own replay ends the same way; fight_result 1/0, fight_score 3/0.
- Records (ArenaCtr.lua:153-192, battleReport/BattleReportRender.lua): fight_id,
  enemy_nickname, enemy_level, enemy_avatar, enemy_avatar_type, fight_time
  (absolute epoch, MMTools:getTimeStr2 counts back from now, utils/
  MMTools.lua:1073-1094), is_attacker, is_win, change_rank (> 0 draws the up
  arrow on a win, :109-121) and reporter_id (the "watch" button sends
  211_2251, :226). The enemy header comes from the stored report's
  defender team, so it stays what the player fought after a refresh.
- Counts: attempts left = nobility bonus + ARENA_ATTACK_COUNT + paid_count x
  ARENA_BUY_ATTACK_COUNT - daily_count (arena/PlayerInfoPanel.lua:46-50). The
  nobility bonus is applied (O-W13-2): nobility.arena_bonus over
  players.nobility_level and vip (level 28: +1 at vip 0, +2 at vip 9, +3 at
  vip 12; PlayerInfoPanel.lua:153-180). A buy costs MMTools:getCostNum(ARENA_ATTACK_COST, paid_count)
  (PlayerInfoPanel.lua:128-134) and stops at ARENA_MAX_ATTACK_COUNT (:188-
  200); a refresh costs getCostNum(ARENA_REFRESH_ENEMY_COST, refresh_count)
  (CdPanel.lua:45, 141); a cd reset ARENA_ATTACK_CD_COST (CdPanel.lua:42).
  All diamonds (PlayerInfoPanel.lua c00022/c00023 "确定花费 … 钻石").
- Hero/angel xp: ARENA_UINT_XP and ARENA_ANGEL_XP x the player level
  (BattleFactoryArena.lua:35-47, 61-73), granted on a decided win.

Ladder (O-W5-2): bots at ranks 1..bots.LADDER; the player enters at
LADDER + 1. The four enemies sit at floor(rank x f), f = 0.95, 0.9, 0.8, 0.7,
each at least 1 and above the player; a rank already taken steps one rank
up (enemy_ranks). A win swaps places: the bot of rank r is always
bots.bot(seed, r), so the bot now at the player's old rank is a new one. A
refresh moves players.arena_seed on by one, so the same ranks field new bots
(seed s+1 at rank r never repeats seed s, bots.py seeds Random(s x 2001 + r)).

Best rank: a new best is worth floor(ARENA_BESTRANK_DIAMOND_AWARD x
(old best - new best) / LADDER) diamonds. Owner ruling 14-12-2026 (run 38a
N-05) reverses O-W5-4's "paid straight away, no mail 1130": the diamonds go
out as one mail 1130 "最高排名为|名，上升了|名" (body = best rank|ranks gained)
per new best, and notify.mail_arrived is pushed, so the panel's d00097
"奖励将通过邮件发放" (ArenaNewRankPanel.lua:119) is true. ArenaFightRes.diamond
and max_up_rank still name the amount: the client opens that panel only when
diamond > 0 (ArenaCtr.lua:250-253) and never adds it to the balance itself.

Dailies (O-W5-5, roll_day): counts, score and prize mask start again at
05:00; reached and unclaimed score tiers go out by mail 1120 at that roll;
mail 1110 pays the rank tier once per 21:00 on the first arena request
after it.

Refusals (language.db, table language): 327957 未满足此玩法的等级, 331014
挑战次数不够, 331009 战斗冷却中, 331010 没有战斗冷却, 327941 英雄不存在, 328457
女神不存在, 338030 阵容不合法 (an empty or duplicated line-up), 331011 没有敌人
信息 (7_3007 for nobody on the ladder), 327938 钻石不足, 331015 达到购买上限,
331521 竞技场积分不够, 332034 奖励已领取. ArenaLadderRes has no status: below
level it answers an empty ladder and logs 327957.

Spar 切磋 (function 10510, level 25; plan B2 Wave 6 B3, O-W6-5): 5_2513 PkReq.
Step 1, what the client does (same Lua root):
- The 切磋 button is built for every other player's panel with no function
  check (view/ui/challenge/ChallengeRoleDetailInfo.lua:205-212; no Lua names
  10510 but the newbie guide, LevelSelector.lua:197, LevelScene.lua:451). It
  is grey and disabled at challengeNum 0 (:289-297, hint f_noChallengeNum
  :279-287), challengeNum being ClientDailyStats.pk_num (player.py since A2).
  So the level gate is NOT pre-checked by the client: from level 15 (the
  arena, 10080) a ladder row's Details reaches the button below 25.
- The client cooldown (checkChallengeNotInCD, :335-345) lives only in client
  memory; the server never checks it (O-W6-5).
- onEnterFight sends {player_id, heroes, angel, player_type, def_heroes,
  def_angel, ...} (ChallengeBattleLine.lua:39-56). PkRes {fight_result,
  pk_num, cd, report_id} has no status (allProtos.proto:5243-5253); the
  listener's `msg.status ~= 0` check (:61) reads the native status
  MMNetManager.lua:192 writes, 0 here, so it always sets challengeNum =
  pk_num, challengeCD = now + cd and sends 211_2251 {reporter_id} (:59-72).
- A refusal therefore answers report_id 0, fightreport answers 331022 with
  no teams, and getBattleRecordsReceiveHdr (:75-119, no status check) calls
  FightData:initByReporterData (model/FightData.lua:100-133). An empty
  repeated field arrives as nil (docs/dev-loop.md run 15, line 1364), so
  `reporterData.teams[1]` at :120 raises "attempt to index field 'teams'"
  (and an empty table would raise in LineTeam.lua:60, teamInfo.team). An
  empty report raises in the client. So every refusal sets
  session.reply_status to its code (owner ruling, Wave 6 C1): the reply goes
  out with that code in the header, the client floats it and skips the
  listener (registered without isRecError), and 211_2251 {0} is never sent
  (docs/protocol.md "Encode rule"). The count is pre-checked (pk_num 0 greys
  the button); an unknown id, a bot at the player's own rank and an unowned
  hero are reachable only by odd ids; the level refusal is reachable (first
  bullet) and now floats 327957.
- The report's fight_type 13 = FightType.CHANGLLENGE (type/FightType.lua:28)
  picks BattleFactoryChallenge (BattleTypeFactory.lua:99-100), an arena
  factory with no stage, hero or angel xp (BattleFactoryChallenge.lua:19-40);
  its exit goes back to the panel (FunctionType.lua:318-320).
The bot is bots.bot_rank_of(player_id), refused when the player has no arena
row or holds that rank (otherplayer._bot_at). The fight is decided by power
like 7_3011 (_attacker_team, _defender_team, attacker >= bot wins); rank,
score, records, xp, events and guild activity do not move. Each refusal logs
a WARNING, sets session.reply_status and answers PkRes {fight_result 0,
pk_num = spars left, cd 0, report_id 0}: 327957 未满足此玩法的等级 below level 25; 338024 挑战次数不足
with no spar left today (the closest code; no 切磋 count code exists);
335093 目标对手不存在 for no such bot; 327941 英雄不存在, 328457 女神不存在 and
338030 阵容不合法 for the line-up (_check_lineup, as 7_3011).
"""

from __future__ import annotations

import json
import logging
import math
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import (
    bots, drops, events, fightreport, guild, hero, item, mail, nobility, notify, player, shop,
    team,
)
from server.modules.angel import xp_notify_fields as angel_xp_fields
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.arena")

FUNCTION_ARENA = 10080
ENEMY_FACTORS = (0.95, 0.9, 0.8, 0.7)   # O-W5-2
DEFENCE_SLOTS = 6
DEFENCE_HEROES = 5
PLAYER_TYPE_PLAYER = 1
AVATAR_TYPE_PLAYER = 0               # team.py:257, the player's own avatar
LADDER_TYPE_ARENA = 3                # TopView.TOP_TYPE_4 (TopView.lua:17)

# A bot's LadderInfo.objId on the city leaderboard (run 17 row 9). The row's
# Details opens ChallengeRoleDetailInfo with player_id = objId and player_type
# 1 (top/TopRight.lua:215-216, via AddFriendPanel.lua:134-135), which sends
# 5_2033 {playerId} (ChallengeRoleDetailInfo.lua:57-61) and 7_3007
# {player_id} (:64-65). objId and playerId are uint32, 7_3007's player_id is
# int32, so the id must be positive and below 2**31 to mean the same in all
# three. Since run 18 it is every bot's player_id (bots.BOT_OBJ_BASE).
BOT_OBJ_BASE = bots.BOT_OBJ_BASE
bot_rank_of = bots.bot_rank_of

STATUS_OK = 0
STATUS_LOCKED = 327957               # 未满足此玩法的等级
STATUS_NO_TRIES = 331014             # 挑战次数不够
STATUS_COOLDOWN = 331009             # 战斗冷却中
STATUS_NO_COOLDOWN = 331010          # 没有战斗冷却
STATUS_NO_HERO = 327941              # 英雄不存在
STATUS_NO_ANGEL = 328457             # 女神不存在
STATUS_BAD_LINEUP = 338030           # 阵容不合法
STATUS_NO_ENEMY = 331011             # 没有敌人信息
STATUS_NO_DIAMOND = 327938           # 钻石不足
STATUS_BUY_CAP = 331015              # 达到购买上限
STATUS_SCORE_SHORT = 331521          # 竞技场积分不够
STATUS_CLAIMED = 332034              # 奖励已领取
STATUS_NO_SPARS = 338024             # 挑战次数不足
STATUS_NO_TARGET = 335093            # 目标对手不存在

FUNCTION_SPAR = 10510                # 切磋, level 25
FIGHT_TYPE_SPAR = 13                 # FightType.CHANGLLENGE (type/FightType.lua:28)

DAY_HOUR = 5                         # daily counters roll at 05:00 (O-W3-9)
RANK_MAIL_HOUR = 21                  # mail 1110 "截止至本日21:00"
MAIL_RANK = 1110                     # 竞技场每日排名奖励, body = rank
MAIL_TOP_RANK = 1171                 # 斗技场每日排名奖励, body = ancient-arena rank
MAIL_SCORE = 1120                    # 竞技场每日积分奖励, body = score
MAIL_BEST_RANK = 1130                # 竞技场最高排名奖励, body = best rank|ranks gained
SCORE_PRIZE_KEY = "ARENA_SCORE_PRIZE"


def enemy_ranks(rank: int) -> list[int]:
    """The ranks of the offered enemies for a player at `rank` (O-W5-2)."""
    out: list[int] = []
    for f in ENEMY_FACTORS:
        r = max(1, math.floor(int(rank) * f))
        while r in out and r > 1:
            r -= 1
        if r < int(rank) and r not in out:
            out.append(r)
    return out


def score_tiers(cfg: Config) -> list[tuple[int, int]]:
    """ARENA_SCORE_PRIZE as (score, drop id) in stock order; bit k of
    prize_mask is tier k (ArenaData.lua:64-72)."""
    raw = cfg.variable(SCORE_PRIZE_KEY)
    if raw in (None, ""):
        raise KeyError(f"variables.{SCORE_PRIZE_KEY} is missing")
    return [(int(s), int(d)) for s, d in (t.split("|") for t in str(raw).split(","))]


def roll_day(
    registry: Registry, cfg: Config, conn: sqlite3.Connection, session: Session | None,
    pid: int, now: float, rng: random.Random | None = None,
) -> None:
    """The arena's daily turns (O-W5-5), for an existing arena row. At the
    05:00 roll the reached and unclaimed ARENA_SCORE_PRIZE tiers of the day
    that ends are mailed (1120, body = that day's score), then the counts,
    score and prize mask start again. After 21:00 one settlement for both
    arenas is mailed once for that day, at the better of the arena and
    ancient-arena ranks held at sending time (HighArenaReward.lua:115-121,
    228-254): the tier's drops of arena_daily_rank_prize_info, as 1110
    (body = arena rank; also on a tie) or as 1171 when the ancient-arena
    rank is strictly better (body = that rank). A player with a top_arena
    row and no arena row is settled on the top_arena rank with 1171; the
    day marker is arena.rank_mail_day, and top_arena.rank_mail_day only
    while there is no arena row. Called by every arena request; the login
    call is C1's."""
    row = conn.execute("SELECT * FROM arena WHERE player_id = ?", (int(pid),)).fetchone()
    top = conn.execute(
        "SELECT rank, rank_mail_day FROM top_arena WHERE player_id = ?", (int(pid),)
    ).fetchone()
    if row is None and top is None:
        return
    sent = False
    today = db.day_key(DAY_HOUR, now)
    # mail.deliver commits: each day marker is written first so that it is
    # committed with its mail, and a raise before that commit rolls it back.
    try:
        if row is not None and row["day"] != today:
            score, mask = int(row["score"]), int(row["prize_mask"])
            unclaimed = [
                d for k, (s, d) in enumerate(score_tiers(cfg))
                if score >= s and not mask & (1 << k)
            ]
            conn.execute(
                "UPDATE arena SET day = ?, daily_count = 0, paid_count = 0, refresh_count = 0,"
                " score = 0, prize_mask = 0 WHERE player_id = ?", (today, int(pid)),
            )
            if row["day"] and unclaimed:
                prizes = [t for d in unclaimed for t in drops.as_triples(drops.roll(cfg, d, rng))]
                mail.deliver(conn, cfg, pid, MAIL_SCORE, prizes, int(now), body=str(score))
                sent = True
            log.info("arena day %s for player %d: day %s ended at score %d, unclaimed drops %s",
                     today, pid, row["day"], score, unclaimed)
        mail_day = db.day_key(RANK_MAIL_HOUR, now)
        marker = row if row is not None else top
        if marker["rank_mail_day"] != mail_day:
            if top is not None and (row is None or int(top["rank"]) < int(row["rank"])):
                entry, rank = MAIL_TOP_RANK, int(top["rank"])
            else:
                entry, rank = MAIL_RANK, int(row["rank"])
            prizes = drops.as_triples(drops.roll(cfg, cfg.arena_rank_prize(rank), rng))
            table = "arena" if row is not None else "top_arena"
            conn.execute(f"UPDATE {table} SET rank_mail_day = ? WHERE player_id = ?",
                         (mail_day, int(pid)))
            mail.deliver(conn, cfg, pid, entry, prizes, int(now), body=str(rank))
            sent = True
        conn.commit()
    except Exception:
        conn.rollback()
        raise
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

    def _variable(key: str) -> str:
        raw = cfg.variable(key)
        if raw is None or raw == "":
            raise KeyError(f"variables.{key} is missing")
        return raw

    def _int(key: str) -> int:
        return int(float(_variable(key)))

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _locked(row) -> bool:
        return int(row["level"]) < cfg.function_unlock(FUNCTION_ARENA)

    def _refuse(name: str, cmd: str, pid: int, status: int, why: str):
        log.info("%s for player %d refused %d: %s", cmd, pid, status, why)
        res = M(name)(status=status)
        fill_required(res)
        return res

    def _arena(pid: int):
        return conn.execute("SELECT * FROM arena WHERE player_id = ?", (pid,)).fetchone()

    # --- line-ups ------------------------------------------------------------
    def _owned_heroes(pid: int) -> dict[int, sqlite3.Row]:
        owned: dict[int, sqlite3.Row] = {}
        for row in db.heroes_of(conn, pid):
            owned.setdefault(int(row["entry"]), row)   # the lowest id, as add_hero_xp
        return owned

    def _owned_angel(pid: int, entry: int):
        return conn.execute(
            "SELECT * FROM angels WHERE player_id = ? AND angel_entry = ?",
            (pid, int(entry)),
        ).fetchone()

    def _fight_unit(row, position: int):
        return team.build_fight_unit(
            registry, cfg, row, position, hero.runes_of(conn, row), conn=conn
        )

    def _hero_units(pid: int, slots) -> list:
        """The fight units of a 6-slot line-up, position = slot index + 1."""
        owned = _owned_heroes(pid)
        return [
            _fight_unit(owned[int(e)], i + 1)
            for i, e in enumerate(slots) if int(e) and int(e) in owned
        ]

    def _check_lineup(pid: int, slots, angel: int) -> tuple[int, str] | None:
        entries = [int(e) for e in slots if int(e)]
        if not entries or len(entries) != len(set(entries)) or len(slots) > DEFENCE_SLOTS:
            return STATUS_BAD_LINEUP, f"line-up {list(map(int, slots))}"
        owned = _owned_heroes(pid)
        missing = [e for e in entries if e not in owned]
        if missing:
            return STATUS_NO_HERO, f"heroes {missing} not owned"
        if int(angel) and _owned_angel(pid, angel) is None:
            return STATUS_NO_ANGEL, f"angel {int(angel)} not owned"
        return None

    def _default_defence(pid: int) -> dict:
        """The five strongest owned heroes by power (ClientFightUnit.ability is
        npc_info.ability, the same 1000 for every hero) and the first angel."""
        units = sorted(
            (_fight_unit(row, 0) for row in _owned_heroes(pid).values()),
            key=lambda u: (-bots.power([u]), int(u.refer)),
        )[:DEFENCE_HEROES]
        heroes = [int(u.refer) for u in units]
        heroes += [0] * (DEFENCE_SLOTS - len(heroes))
        angels = db.angels_of(conn, pid)
        return {"heroes": heroes, "angel": int(angels[0]["angel_entry"]) if angels else 0}

    def _defence(arena_row) -> dict:
        return json.loads(arena_row["defence"])

    def _defence_power(pid: int, arena_row) -> int:
        return bots.power(_hero_units(pid, _defence(arena_row)["heroes"]))

    def _empty_slot():
        # MMHeroItem2:init draws an empty frame for entry 0 / quality 0
        # (framework/MMHeroItem2.lua:39-56); ChallengeCommonLayout skips its
        # ability (entry > 0, ChallengeCommonLayout.lua:42-45).
        h = M("ClientArenaHero")(entry=0, level=0, star=0, quality=0, ability=0, model=0)
        fill_required(h)
        return h

    def _six_slots(heroes: list) -> list:
        # ChallengeCommonLayout:updatePanelData indexes heros[1..6].entry with
        # no nil check (ChallengeCommonLayout.lua:38-44), and its return, the
        # sum of the abilities, is the panel's power (ChallengeRoleDetailInfo.
        # lua:347-353). A bot's heroes sit at positions 1-5 (bots.py).
        return heroes + [_empty_slot() for _ in range(DEFENCE_SLOTS - len(heroes))]

    def _own_arena_heroes(pid: int, defence: dict):
        """Six ClientArenaHero in the defence's slot order, entry 0 = empty."""
        owned = _owned_heroes(pid)
        heroes = []
        for i, e in enumerate(defence["heroes"]):
            if not int(e) or int(e) not in owned:
                heroes.append(_empty_slot())
                continue
            u = _fight_unit(owned[int(e)], i + 1)
            h = M("ClientArenaHero")(
                entry=u.refer, level=u.level, star=u.star, quality=u.quality,
                ability=bots.power([u]), model=u.model,
            )
            fill_required(h)
            heroes.append(h)
        heroes = _six_slots(heroes)
        angel = M("ClientArenaAngel")()
        row = _owned_angel(pid, defence["angel"]) if defence["angel"] else None
        if row is not None:
            angel.entry, angel.level, angel.star = int(row["angel_entry"]), int(row["level"]), int(row["star"])
            angel.ability = 0
        fill_required(angel)
        return heroes, angel

    # --- the row -------------------------------------------------------------
    def _ensure(session: Session | None, player_row, now: float):
        """The player's arena row, created at LADDER + 1 on the first call and
        rolled through roll_day on every later one."""
        pid = int(player_row["id"])
        row = _arena(pid)
        if row is not None:
            roll_day(registry, cfg, conn, session, pid, now, rng)
            return _arena(pid)
        if int(player_row["arena_seed"]) == 0:
            conn.execute(
                "UPDATE players SET arena_seed = ? WHERE id = ?",
                (rng.randrange(1, 2**31), pid),
            )
        rank = bots.LADDER + 1
        # The 21:00 settlement's marker moves here from top_arena: a day the
        # ancient arena already owed stays owed and is paid by roll_day below.
        top = conn.execute(
            "SELECT rank_mail_day FROM top_arena WHERE player_id = ?", (pid,)
        ).fetchone()
        mail_day = (top["rank_mail_day"] if top is not None else "") or db.day_key(
            RANK_MAIL_HOUR, now)
        conn.execute(
            "INSERT INTO arena (player_id, rank, best_rank, defence, day, rank_mail_day)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (pid, rank, rank, json.dumps(_default_defence(pid)),
             db.day_key(DAY_HOUR, now), mail_day),
        )
        conn.commit()
        log.info("player %d joins the arena at rank %d", pid, rank)
        if top is not None:
            roll_day(registry, cfg, conn, session, pid, now, rng)
        return _arena(pid)

    def _enter(session: Session, name: str, cmd: str):
        """(player row, arena row, now), or (refusal Res, None, None)."""
        row = _player(session)
        pid = int(row["id"])
        if _locked(row):
            return _refuse(name, cmd, pid, STATUS_LOCKED, f"level {row['level']}"), None, None
        now = now_of()
        arena_row = _ensure(session, row, now)
        return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone(), arena_row, now

    # --- bots on the wire ----------------------------------------------------
    def _bot(pid: int, rank: int):
        return bots.bot(registry, cfg, conn, pid, rank)

    def _enemy(pid: int, b):
        e = M("ClientArenaPlayer")(
            player_id=b.player_id, nickname=b.nickname, ability=b.power, win_count=0,
            level=b.level, rank=b.rank, avatar=b.avatar, avatar_type=b.avatar_type,
            player_type=b.player_type,
        )
        for h in b.heroes:
            e.heroes.add().CopyFrom(h)
        e.angel.CopyFrom(b.angel)
        fill_required(e)
        return e

    def _enemies(pid: int, rank: int) -> list:
        return [_enemy(pid, _bot(pid, r)) for r in enemy_ranks(rank)]

    def _top(pid: int, arena_row) -> list:
        """(rank, bot or None) for the ranks the board shows; None = the player."""
        count = min(_int("ARENA_RANK_DISPLAY_COUNT"), bots.LADDER + 1)
        mine = int(arena_row["rank"])
        return [(r, None if r == mine else _bot(pid, r)) for r in range(1, count + 1)]

    # --- handlers ------------------------------------------------------------
    def join(session: Session, req):
        name = "ArenaJoinRes"
        row, arena_row, now = _enter(session, name, "7_3001")
        if arena_row is None:
            return row
        pid = int(row["id"])
        defence = _defence(arena_row)
        cd = int(arena_row["cd_until"])
        res = M(name)(
            status=STATUS_OK, rank=int(arena_row["rank"]), arena_point=int(row["arena_point"]),
            score=int(arena_row["score"]), daily_count=int(arena_row["daily_count"]),
            paid_count=int(arena_row["paid_count"]), cd_time=cd if cd > now else 0,
            refresh_count=int(arena_row["refresh_count"]), angel=int(defence["angel"]),
            prize_score=int(arena_row["prize_mask"]),
        )
        res.heroes.extend(int(e) for e in defence["heroes"])
        for e in _enemies(pid, int(arena_row["rank"])):
            res.enemy.add().CopyFrom(e)
        fill_required(res)
        log.info("7_3001 player %d: rank %d, enemies %s", pid, res.rank, [e.rank for e in res.enemy])
        return res

    def refresh(session: Session, req):
        name = "ArenaGetEnemyRes"
        row, arena_row, now = _enter(session, name, "7_3003")
        if arena_row is None:
            return row
        pid = int(row["id"])
        cost = shop.refresh_cost(_variable("ARENA_REFRESH_ENEMY_COST"), int(arena_row["refresh_count"]))
        if int(row["diamond"]) < cost:
            return _refuse(name, "7_3003", pid, STATUS_NO_DIAMOND,
                           f"refresh costs {cost}, has {row['diamond']}")
        conn.execute(
            "UPDATE arena SET refresh_count = refresh_count + 1 WHERE player_id = ?", (pid,))
        conn.execute("UPDATE players SET arena_seed = arena_seed + 1 WHERE id = ?", (pid,))
        if cost:
            db.spend(conn, pid, diamond=cost)   # commits the two updates with it
            notify.player_changed(registry, session, {"diamond": int(row["diamond"]) - cost})
        else:
            conn.commit()
        res = M(name)(status=STATUS_OK)
        for e in _enemies(pid, int(arena_row["rank"])):
            res.enemy.add().CopyFrom(e)
        fill_required(res)
        log.info("7_3003 player %d refresh %d for %d diamonds", pid,
                 int(arena_row["refresh_count"]) + 1, cost)
        return res

    def rank_list(session: Session, req):
        name = "ArenaRankRes"
        row, arena_row, now = _enter(session, name, "7_3005")
        if arena_row is None:
            return row
        pid = int(row["id"])
        power = _defence_power(pid, arena_row)
        res = M(name)(status=STATUS_OK)
        for r, b in _top(pid, arena_row):
            if b is None:
                p = res.players.add(
                    player_id=pid, nickname=row["nickname"], ability=power, rank=r,
                    avatar=int(row["avatar"]), avatar_type=AVATAR_TYPE_PLAYER,
                    player_type=PLAYER_TYPE_PLAYER, level=int(row["level"]),
                )
            else:
                p = res.players.add(
                    player_id=b.player_id, nickname=b.nickname, ability=b.power, rank=r,
                    avatar=b.avatar, avatar_type=b.avatar_type, player_type=b.player_type,
                    level=b.level,
                )
            fill_required(p)
        fill_required(res)
        return res

    def query_player(session: Session, req):
        name = "ArenaQueryPlayerRes"
        row, arena_row, now = _enter(session, name, "7_3007")
        if arena_row is None:
            return row
        pid, who = int(row["id"]), int(req.player_id)
        res = M(name)(status=STATUS_OK)
        # BOT_OBJ_BASE + rank from the arena panel (ClientArenaPlayer.player_id)
        # and the city leaderboard (LadderInfo.objId); -rank from before run 18
        rank = bot_rank_of(who)
        if who == pid:
            heroes, angel = _own_arena_heroes(pid, _defence(arena_row))
        elif rank is not None and rank != int(arena_row["rank"]):
            b = _bot(pid, rank)
            heroes, angel = _six_slots(list(b.heroes)), b.angel
        else:
            return _refuse(name, "7_3007", pid, STATUS_NO_ENEMY,
                           f"no one on the ladder has id {who} (type {int(req.player_type)})")
        for h in heroes:
            res.heroes.add().CopyFrom(h)
        res.angel.CopyFrom(angel)
        fill_required(res)
        return res

    def adjust(session: Session, req):
        name = "ArenaAdjustRoleRes"
        row, arena_row, now = _enter(session, name, "7_3009")
        if arena_row is None:
            return row
        pid = int(row["id"])
        slots = [int(e) for e in req.heroes]
        bad = _check_lineup(pid, slots, int(req.angel))
        if bad is not None:
            return _refuse(name, "7_3009", pid, *bad)
        slots += [0] * (DEFENCE_SLOTS - len(slots))
        conn.execute(
            "UPDATE arena SET defence = ? WHERE player_id = ?",
            (json.dumps({"heroes": slots, "angel": int(req.angel)}), pid),
        )
        conn.commit()
        log.info("7_3009 player %d defence %s angel %d", pid, slots, int(req.angel))
        res = M(name)(status=STATUS_OK)
        fill_required(res)
        return res

    def self_rank(session: Session, req):
        name = "ArenaQuerySelfRankRes"
        row = _player(session)
        arena_row = _arena(int(row["id"]))
        res = M(name)(status=STATUS_OK, selfRank=0, maxRank=0)
        if arena_row is not None:
            res.selfRank, res.maxRank = int(arena_row["rank"]), int(arena_row["best_rank"])
        fill_required(res)
        return res

    def ladder(session: Session, req):
        name = "ArenaLadderRes"
        row = _player(session)
        pid = int(row["id"])
        res = M(name)(my_rank=0, my_score=0, my_top_rank=0)
        if _locked(row):
            log.warning("7_3025 for player %d below the arena level: empty ladder (%d)",
                        pid, STATUS_LOCKED)
            fill_required(res)
            return res
        arena_row = _ensure(session, row, now_of())
        power = _defence_power(pid, arena_row)
        for r, b in _top(pid, arena_row):
            if b is None:
                info = res.ladder_info.add(
                    rank=r, old_rank=r, objId=pid, type=LADDER_TYPE_ARENA,
                    avatar=int(row["avatar"]), avatar_type=AVATAR_TYPE_PLAYER,
                    nickname=row["nickname"], guild_name="", score=power, level=int(row["level"]),
                )
            else:
                info = res.ladder_info.add(
                    rank=r, old_rank=r, objId=BOT_OBJ_BASE + r, type=LADDER_TYPE_ARENA,
                    avatar=b.avatar,
                    avatar_type=b.avatar_type, nickname=b.nickname, guild_name="",
                    score=b.power, level=b.level,
                )
            fill_required(info)
        res.my_rank, res.my_score = int(arena_row["rank"]), power
        res.my_top_rank = int(arena_row["best_rank"])
        fill_required(res)
        return res

    # --- the fight -----------------------------------------------------------
    def _attacker_team(row, slots, angel: int):
        """The 5_2327-shaped team of the fielded line-up and its power."""
        pid = int(row["id"])
        units = _hero_units(pid, slots)
        power = bots.power(units)
        base = M("ClientFightTeamBase")(
            id=pid, source=0, level=int(row["level"]), fightAbility=power,
            name=row["nickname"], avatar=int(row["avatar"]), origin="", district=0,
            avatar_type=AVATAR_TYPE_PLAYER,
        )
        for u in units:
            base.units.add().CopyFrom(u)
        if angel:
            base.units.add().CopyFrom(
                fightreport.angel_unit(registry, cfg, _owned_angel(pid, angel)))
        return base, power

    def _defender_team(b, factor: float):
        base = M("ClientFightTeamBase")(
            id=0, source=0, level=b.level, fightAbility=b.power, name=b.nickname,
            avatar=b.avatar, origin="", district=0, avatar_type=b.avatar_type,
        )
        for u in bots.routed(b, factor):
            base.units.add().CopyFrom(u)
        return base

    def _pay_win(session: Session, res, row, slots, angel: int, diamonds: int, rank: int,
                 up: int, now: float) -> None:
        """What a decided win adds: the best-rank mail, hero/angel xp, the push.
        Nothing here commits; fight commits it with the rank."""
        pid, level = int(row["id"]), int(row["level"])
        if diamonds:
            # Owner ruling 14-12-2026 (run 38a N-05), reversing O-W5-4: the
            # diamonds go out as mail 1130, body "best rank|ranks gained".
            mail.deliver(conn, cfg, pid, MAIL_BEST_RANK, [(item.CATEGORY_DIAMOND, 0, diamonds)],
                         int(now), body=f"{rank}|{up}", commit=False)
            notify.mail_arrived(registry, session)
        hero_xp = db.add_hero_xp(
            conn, cfg, pid, [e for e in slots if e], _int("ARENA_UINT_XP") * level, commit=False)
        angel_xp = db.add_angel_xp(conn, cfg, pid, angel, _int("ARENA_ANGEL_XP") * level,
                                   commit=False)
        for entry, hlevel, hxp in hero_xp:
            res.heroes.add(refer=entry, level=hlevel, xp=hxp)
            hero_row = _owned_heroes(pid)[entry]
            notify.hero_changed(registry, session, entry, hero.hero_notify_fields_with_runes(
                registry, cfg, hero_row, hero.runes_of(conn, hero_row), conn=conn))
        if angel_xp is not None:
            res.angel.refer = angel
            res.angel.level, res.angel.xp = angel_xp
            notify.angel_changed(registry, session, angel,
                                 angel_xp_fields(cfg, conn, pid, angel, *angel_xp))
        notify.arena_rank_changed(registry, session, rank)

    def fight(session: Session, req):
        name = "ArenaFightRes"
        row, arena_row, now = _enter(session, name, "7_3011")
        if arena_row is None:
            return row
        pid = int(row["id"])
        allowed = nobility.arena_bonus(cfg, int(row["nobility_level"]), int(row["vip"])) + _int(
            "ARENA_ATTACK_COUNT") + int(arena_row["paid_count"]) * _int("ARENA_BUY_ATTACK_COUNT")
        if int(arena_row["daily_count"]) >= allowed:
            return _refuse(name, "7_3011", pid, STATUS_NO_TRIES,
                           f"{arena_row['daily_count']} of {allowed} fights used")
        if int(arena_row["cd_until"]) > now:
            return _refuse(name, "7_3011", pid, STATUS_COOLDOWN,
                           f"cooldown until {arena_row['cd_until']}")
        slots, angel = [int(e) for e in req.heroes], int(req.angel)
        bad = _check_lineup(pid, slots, angel)
        if bad is not None:
            return _refuse(name, "7_3011", pid, *bad)
        rank, target = int(arena_row["rank"]), int(req.rank)
        if target not in enemy_ranks(rank) or bot_rank_of(int(req.player_id)) != target:
            log.info("7_3011 player %d at %d names %d at rank %d, not an offered enemy: result 2",
                     pid, rank, int(req.player_id), target)
            res = M(name)(status=STATUS_OK, fight_result=2, diamond=0, fight_script=0,
                          rank=rank, score=int(arena_row["score"]), max_up_rank=0)
            for e in _enemies(pid, rank):
                res.enemy.add().CopyFrom(e)
            fill_required(res)
            return res

        b = _bot(pid, target)
        attacker, power = _attacker_team(row, slots, angel)
        win = power >= b.power
        defender = _defender_team(b, bots.ROUT_WIN if win else bots.ROUT_LOSS)
        rid = fightreport.save(
            registry, conn, pid, fightreport.FIGHT_TYPE_ARENA, attacker, [defender],
            int(win), 3 if win else 0, rng, int(now),
        )
        score = int(arena_row["score"]) + _int("ARENA_WIN_SCORE" if win else "ARENA_FAIL_SCORE")
        new_rank, best, diamonds, up = rank, int(arena_row["best_rank"]), 0, 0
        if win:
            new_rank = target
            if target < best:
                # O-W5-4: ARENA_BESTRANK_DIAMOND_AWARD is the total over the ladder
                up = best - target
                diamonds = math.floor(_int("ARENA_BESTRANK_DIAMOND_AWARD") * up / bots.LADDER)
                best = target
        conn.execute(
            "UPDATE arena SET rank = ?, best_rank = ?, score = ?, daily_count = daily_count + 1,"
            " cd_until = ? WHERE player_id = ?",
            (new_rank, best, score, int(now) + _int("ARENA_ATTACK_CD"), pid),
        )
        conn.execute(
            "INSERT INTO arena_records (player_id, reporter_id, enemy_rank, is_win,"
            " change_rank, fight_time) VALUES (?, ?, ?, ?, ?, ?)",
            (pid, rid, target, int(win), rank - new_rank, int(now)),
        )
        res = M(name)(
            status=STATUS_OK, fight_result=int(win), diamond=diamonds, fight_script=rid,
            rank=new_rank, score=score, max_up_rank=up,
        )
        res.owner.refer, res.owner.level, res.owner.xp = pid, int(row["level"]), int(row["xp"])
        # One transaction: the rank, score and record above, the win's prizes
        # and xp, the daily task and the guild activity commit together; a
        # raise anywhere rolls all of it back, and drops the pushes it queued.
        queued = len(session.outbox)
        try:
            if win:
                _pay_win(session, res, row, slots, angel, diamonds, new_rank, up, now)
            events.bump(conn, cfg, registry, session, pid, events.KIND_ARENA_FIGHT, now=now,
                        commit=False)
            # O-W5-7: this fight's arena points feed the guild (0 without a guild)
            guild.add_arena_score(conn, cfg, registry, session, pid,
                                  score - int(arena_row["score"]), now, commit=False)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        for e in _enemies(pid, new_rank):
            res.enemy.add().CopyFrom(e)
        fill_required(res)
        log.info(
            "7_3011 player %d (power %d) vs bot %d (power %d): %s, rank %d -> %d, report %d,"
            " %d diamonds", pid, power, target, b.power, "win" if win else "loss",
            rank, new_rank, rid, diamonds,
        )
        return res

    def records(session: Session, req):
        name = "ArenaQryFightRes"
        row, arena_row, now = _enter(session, name, "7_3013")
        if arena_row is None:
            return row
        pid = int(row["id"])
        res = M(name)(status=STATUS_OK)
        for rec in conn.execute(
            "SELECT * FROM arena_records WHERE player_id = ? ORDER BY id DESC LIMIT ?",
            (pid, _int("ARENA_FIGHT_DISPLAY_COUNT")),
        ):
            body = conn.execute(
                "SELECT body FROM fight_reports WHERE id = ? AND player_id = ?",
                (int(rec["reporter_id"]), pid),
            ).fetchone()
            if body is None:
                log.warning("7_3013 record %d of player %d has no report %d; left out",
                            int(rec["id"]), pid, int(rec["reporter_id"]))
                continue
            enemy = M("FightReporterRes").FromString(bytes(body["body"])).teams[1].team
            r = res.fight_record.add(
                fight_id=int(rec["id"]), enemy_nickname=enemy.name, enemy_level=enemy.level,
                enemy_avatar=enemy.avatar, is_win=int(rec["is_win"]),
                change_rank=int(rec["change_rank"]), fight_time=int(rec["fight_time"]),
                is_attacker=1, enemy_avatar_type=enemy.avatar_type,
                reporter_id=float(rec["reporter_id"]),
            )
            fill_required(r)
        fill_required(res)
        return res

    # --- dailies -------------------------------------------------------------
    def _pay_diamonds(session: Session, row, cost: int) -> None:
        db.spend(conn, int(row["id"]), diamond=cost)   # commits the caller's UPDATE too
        notify.player_changed(registry, session, {"diamond": int(row["diamond"]) - cost})

    def buy(session: Session, req):
        name = "ArenaBuyFightRes"
        row, arena_row, now = _enter(session, name, "7_3015")
        if arena_row is None:
            return row
        pid, paid = int(row["id"]), int(arena_row["paid_count"])
        if paid >= _int("ARENA_MAX_ATTACK_COUNT"):
            return _refuse(name, "7_3015", pid, STATUS_BUY_CAP, f"{paid} buys today")
        cost = shop.refresh_cost(_variable("ARENA_ATTACK_COST"), paid)
        if int(row["diamond"]) < cost:
            return _refuse(name, "7_3015", pid, STATUS_NO_DIAMOND,
                           f"buy {paid + 1} costs {cost}, has {row['diamond']}")
        conn.execute("UPDATE arena SET paid_count = paid_count + 1 WHERE player_id = ?", (pid,))
        _pay_diamonds(session, row, cost)
        log.info("7_3015 player %d buys fight %d for %d diamonds", pid, paid + 1, cost)
        res = M(name)(status=STATUS_OK)
        fill_required(res)
        return res

    def reset_cd(session: Session, req):
        name = "ArenaResetCdRes"
        row, arena_row, now = _enter(session, name, "7_3017")
        if arena_row is None:
            return row
        pid = int(row["id"])
        if int(arena_row["cd_until"]) <= now:
            return _refuse(name, "7_3017", pid, STATUS_NO_COOLDOWN, "no cooldown running")
        cost = _int("ARENA_ATTACK_CD_COST")
        if int(row["diamond"]) < cost:
            return _refuse(name, "7_3017", pid, STATUS_NO_DIAMOND,
                           f"reset costs {cost}, has {row['diamond']}")
        conn.execute("UPDATE arena SET cd_until = 0 WHERE player_id = ?", (pid,))
        _pay_diamonds(session, row, cost)
        log.info("7_3017 player %d resets the cooldown for %d diamonds", pid, cost)
        res = M(name)(status=STATUS_OK)
        fill_required(res)
        return res

    def score_prize(session: Session, req):
        name = "ArenaScorePrizeRes"
        row, arena_row, now = _enter(session, name, "7_3019")
        if arena_row is None:
            return row
        pid, want = int(row["id"]), int(req.score)
        score, mask = int(arena_row["score"]), int(arena_row["prize_mask"])
        tiers = score_tiers(cfg)
        k = next((i for i, (s, _d) in enumerate(tiers) if s == want), None)
        if k is None or score < want:
            return _refuse(name, "7_3019", pid, STATUS_SCORE_SHORT,
                           f"tier {want} ({'no such tier' if k is None else 'not reached'}),"
                           f" score {score}")
        if mask & (1 << k):
            return _refuse(name, "7_3019", pid, STATUS_CLAIMED, f"tier {want} claimed")
        prizes = drops.as_triples(drops.roll(cfg, tiers[k][1], rng))
        conn.execute("UPDATE arena SET prize_mask = ? WHERE player_id = ?", (mask | 1 << k, pid))
        # grant_prizes vets the whole list before it writes, and commits the mask with it
        try:
            changed = item.grant_prizes(conn, cfg, pid, prizes)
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
        log.info("7_3019 player %d claims score tier %d (drop %d): %s",
                 pid, want, tiers[k][1], prizes)
        res = M(name)(status=STATUS_OK)
        fill_required(res)
        return res

    # --- spar 切磋 (Wave 6 B3) --------------------------------------------------
    def spar(session: Session, req):
        row = _player(session)
        pid, now = int(row["id"]), now_of()
        today = db.day_key(player.SPAR_DAY_HOUR, now)
        used = int(row["spar_used"]) if row["spar_day"] == today else 0
        left = max(0, player.SPAR_DAILY - used)

        def refuse(status: int, why: str):
            # PkRes has no status: change nothing, answer the true count, and
            # put the code in the header so the client floats it and skips
            # the listener that would send 211_2251 {0}
            log.warning("5_2513 for player %d refused %d: %s", pid, status, why)
            session.reply_status = status
            res = M("PkRes")(fight_result=0, pk_num=left, cd=0, report_id=0)
            fill_required(res)
            return res

        if int(row["level"]) < cfg.function_unlock(FUNCTION_SPAR):
            return refuse(STATUS_LOCKED, f"level {row['level']}")
        if left == 0:
            return refuse(STATUS_NO_SPARS, f"{used} of {player.SPAR_DAILY} spars used today")
        who = int(req.player_id)
        rank = bot_rank_of(who)
        arena_row = _arena(pid)
        if who == pid or rank is None or arena_row is None or rank == int(arena_row["rank"]):
            return refuse(STATUS_NO_TARGET, f"no bot to spar at id {who}")
        slots, angel = [int(e) for e in req.heroes], int(req.angel)
        bad = _check_lineup(pid, slots, angel)
        if bad is not None:
            return refuse(*bad)

        b = _bot(pid, rank)
        attacker, power = _attacker_team(row, slots, angel)
        win = power >= b.power
        defender = _defender_team(b, bots.ROUT_WIN if win else bots.ROUT_LOSS)
        # One transaction: the report and the count commit together.
        try:
            rid = fightreport.save(registry, conn, pid, FIGHT_TYPE_SPAR, attacker, [defender],
                                   int(win), 3 if win else 0, rng, int(now))
            conn.execute(
                "UPDATE players SET spar_used = ?, spar_day = ? WHERE id = ?",
                (used + 1, today, pid),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        res = M("PkRes")(fight_result=int(win), pk_num=left - 1, cd=player.SPAR_CD,
                         report_id=float(rid))
        fill_required(res)
        log.info("5_2513 player %d (power %d) spars bot %d (power %d): %s, report %d, %d left",
                 pid, power, rank, b.power, "win" if win else "loss", rid, left - 1)
        return res

    return {
        (5, 2513): spar,
        (7, 3001): join,
        (7, 3003): refresh,
        (7, 3005): rank_list,
        (7, 3007): query_player,
        (7, 3009): adjust,
        (7, 3011): fight,
        (7, 3013): records,
        (7, 3015): buy,
        (7, 3017): reset_cd,
        (7, 3019): score_prize,
        (7, 3023): self_rank,
        (7, 3025): ladder,
    }
