"""Ancient arena (远古斗技场, function 10081, level 60): three line-ups against
the arena bots (plan B2 Wave 5 B2, O-W5-9, amendment 30-11-2026).

Step 1, what the client reads (Lua under .stock/assets/scripts/app/game/):

- Open: FunctionType.lua:1225-1227 sends 7_3029 {}; the 7_3030 listener opens
  UI_HIGH_ARENA_UI with the whole TopArenaJoinRes (FunctionType.lua:431-435).
  HighArenaUI.lua:31-45 hands it on: PlayerInfoPanel.lua:18-20 rank, max_rank;
  OtherPlayerPanel.lua:34-38 enemy[1..4] (four cards, :116); CdPanel.lua:
  130,166-185 cd_time (absolute; 0 = none, HighArenaUI.lua:386 lets a fight
  start only on 0) and refresh_count; ChallengeTimesPanel.lua:100-105
  TOP_ARENA_ATTACK_COUNT + paid_count x TOP_ARENA_BUY_ATTACK_COUNT -
  daily_count; DefencePanel.lua:259-270 lineup[1..3]. `times` is read by no Lua.
- Line-ups are always three, each with six hero slots and an angel, entry 0
  for an empty one: DefencePanel.lua:136-145, 170-180 and ClashPanel.lua:
  264-276, 298-308 index heros[1..6].entry and angel.entry, and ClashPanel.lua:
  157-161 indexes ownData[1..3] with no nil check. So an unsaved defence is
  three empty line-ups, never an empty list. HighArenaLine.lua:60-100 saves
  only when every team has a hero and an angel, and getRoleLineTeamAndPos
  (:243-262) keeps each hero and angel in one team; 7_3043 and 7_3035 check
  the same. TopArenaLineUp.ability is the client's own sum of hero and angel
  ability (ClashPanel.lua:630-656).
- Enemy card (HighPlayerRender.lua:40-71): rank, avatar, avatar_type,
  nickname, level, ability (0 -> the mean of lineup[].ability, :52-58). The
  enemy's line-ups show in LineUpTip.lua:71-96 and ClashPanel.lua:125-150.
- TOP_ARENA_TEAM_HIDE_RULE "1:1|2|3,100:2|3,500:3" is applied by the client
  from the enemy's rank (ClashPanel.lua:218-230, LineUpTip.lua:91-96, MMTools:
  getHideNum MMTools.lua:2325-2348). The server sends every team in full.
- Fight: ClashPanel.lua:294-317 sends 7_3035 {player_id, rank, lineup[3]
  FightLineUp{heros[6], angel}, player_type}. There is NO live fight: the
  7_3036 listener (ClashPanel.lua:467-501) turns the panel into the result
  screen. is_refresh != 0 floats f00239 "敌人排名改变，请重新挑战！" and closes.
  Otherwise fight_result[i] marks team i won/lost (:387-447), and two or more
  1s refresh the enemies and the rank from msg.enemy, msg.rank (:484-493,
  best of three; TopArenaBattleReportRender.lua:47-58 counts the same).
  max_up_rank > 0 opens TopArenaNewBestRankPanel(max_up_rank, rank, coins)
  (:441-443, HighArenaUI.lua:174-181). Any status-0 answer makes the client
  add 1 to daily_count and start cd_time = now + ARENA_ATTACK_CD locally
  (HighArenaUI.lua:307-313).
- attackers/defenders: 21 ClientUint64 each, per team the angel then hero
  slots 1..6 (HighArenaUI.lua:210-242, ClashPanel.lua:392-419). MMTools:
  getTopArenaBattlechangeTable (MMTools.lua:2270-2303) reads L32 = entry
  (0 = empty slot) and H32 = level | quality << 8 | star << 16 | flags << 24,
  flags bit 1 = angel, bit 2 = died (died units are greyed). It indexes
  num.L32 with no nil check, so all 21 must be sent. Nobody is marked dead.
- Reports: each team's fight is fetched only when the player taps its replay
  button, one 211_2251 {reporter_id = reported_id[i]} (ClashPanel.lua:322-
  326); 211_2263 is not used here. The 211_2252 listener builds FightData and
  forces fightType = FightType.TOP_ARENA_TYPE 16 (ClashPanel.lua:562-578,
  type/FightType.lua:31), so the reports are stored with fight_type 16.
  BattleFactoryTopArena (BattleFactoryTopArena.lua:18-50) extends
  BattleFactoryArena, gives 0 xp, and sends no result back (no 211_2253 path:
  BattleFactoryArena.lua:144 needs a reporterId no Lua sets, run 17a).
- 7_3037 cd reset: the 7_3038 listener floats d00088 and zeroes cd_time
  (HighArenaUI.lua:333-338); a non-zero status floats instead
  (MMMsgDispatcher.lua:107-130). 7_3041 buy: +1 paid_count on status 0
  (HighArenaUI.lua:323-330); price MMTools:getCostNum(TOP_ARENA_ATTACK_COST,
  paid_count) (ChallengeTimesPanel.lua:46-52), cap TOP_ARENA_MAX_ATTACK_COUNT
  (:79-92). 7_3039 refresh: +1 refresh_count, new enemies (HighArenaUI.lua:
  341-349); price getCostNum(TOP_ARENA_REFRESH_ENEMY_COST, refresh_count)
  (CdPanel.lua:45, 130).
- 7_3031 rank: TopArenaRank.lua:21-26 lists players[]; TopArenaRankRender.lua:
  44-91 reads rank, nickname, level, ability, avatar, avatar_type. A tapped
  row sends 7_3047 {ref_id = player_id, ref_type = player_type}
  (TopArenaRank.lua:53); a bot's player_id is bots.BOT_OBJ_BASE + r, which
  fits the uint32 ref_id (the old -r raised in the client's encoder, run 18
  row 6; bots.bot_rank_of still reads it and its 2**32 - r). 7_3048 lineups go to LineUpTip (:153-160).
- 7_3045 -> QueryTopArenaAwardRes {toparena_money = the accrued, uncollected
  coins, toparena_rank, arena_rank} (HighArenaReward.lua:19-21, 116-121, 196-
  217). 7_3033 is sent only when that is > 0; the 7_3034 listener shows
  prizes and reads g_roleData.player.toparena_money (:290-303), so the coins
  are pushed. The panel shows toparena_rank_prize_info.amount by rank
  (:265-285).
- 7_3049 -> 7_3050 fight_record[] (HighArenaUI.lua:464-472):
  TopArenaBattleReportRender.lua:47-130 reads fight_result[], enemy_avatar,
  enemy_avatar_type, enemy_nickname, fight_time, change_rank; "look"
  rebuilds the result panel from attackers/defenders/reporter_id
  (HighArenaUI.lua:207-268). The records table keeps no slots, so they are
  rebuilt from the three stored reports.

Status. TopArenaFightRes, TopArenaResetCdRes, TopArenaGetEnemyRes,
TopArenaBuyFightRes and TopArenaQryFightRes have `status`
(allProtos.proto:897-1013). TopArenaJoinRes, TopArenaRankRes,
GetTopArenaAwardRes, TopArenaAdjustRoleRes, QueryTopArenaAwardRes and
QueryTopArenaLineupRes do not: a refusal there changes nothing, logs a
WARNING with the code and answers the current state (standing rule 2).

Codes (language.db, opened 30-11-2026): 327957 未满足此玩法的等级, 327941
英雄不存在, 328457 女神不存在, 338030 阵容不合法, 327938 钻石不足, 331009
战斗冷却中, 331010 没有战斗冷却, 331011 没有敌人信息, 331014 挑战次数不够,
331015 达到购买上限, 335093 目标对手不存在.

Decisions (defaults, owner may overrule):
- The ladder is bots.LADDER bots; the player enters at LADDER + 1. The
  enemies are floor(rank x f), f = 0.95, 0.9, 0.8, 0.7, distinct and above
  the player (O-W5-2). A refresh draws up to four random ranks in
  [floor(0.7 x rank), rank - 1]. top_arena.offered keeps the ranks last
  shown (O-W7-5): 7_3029 shows them while each is still in that range for
  the current rank, else the default four, which it stores; 7_3039 stores
  its draw. 7_3035 fights only an offered rank's bot; any other target
  takes the stale-enemy answer (is_refresh 1, the stored offer). A fight
  that moves the rank stores the new rank's default four; one that does
  not keeps the offer, as the client keeps its cards (ClashPanel.lua:
  484-493 refreshes them only on two wins).
- The bot of rank r fields three line-ups: bots.bot at ranks r, r + 1, r + 2
  (r - 1, r - 2 past the bottom of the ladder). Its name, level and avatar
  are those of bots.bot(r); its ability is the mean of the three line-up
  powers, as the client's own fallback computes it.
- Each of the three fights is decided by power (amendment 30-11-2026):
  bots.power of the attacker's fielded units against the bot line-up's
  power; attacker >= bot wins. The report's defenders are
  bots.routed(line-up bot, ROUT_WIN or ROUT_LOSS). Two wins of three take the
  enemy's rank (the client's rule above). A new best rank pays
  floor(TOP_ARENA_BESTRANK_MONEY_AWARD x (old best - new best) / LADDER)
  toparena_money in `coins` (the O-W5-4 rule).
- Coins: one toparena_rank_prize(rank) per tick inside TOP_ARENA_AWARD_TIME,
  counted from top_arena.coins_at. Ticks fall at 9:00 + k x 3600 s up to
  21:00 local from HOURLY_FROM on (owner ruling 14-12-2026, reversing O-W5-9),
  and at 9:00 + k x 360 s (TOP_ARENA_AWARD_DURATION) before it. The ticks are valued at the rank held
  when they are read (top_arena keeps no accrued amount).
- Daily counters roll at 05:00 (db.day_key(5), O-W3-9).
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from server import db
from server.config import Config
from server.modules import angel, arena, bots, fightreport, hero, item, notify, team
from server.modules.shop import refresh_cost
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.toparena")

FUNCTION_TOP_ARENA = 10081      # FunctionType.TOP_ARENA_TYPE (FunctionType.lua:40)
FIGHT_TYPE_TOP_ARENA = 16       # FightType.TOP_ARENA_TYPE (type/FightType.lua:31)
DAY_HOUR = 5                    # O-W3-9
PLAYER_TYPE_PLAYER = 1
TEAMS = 3
HERO_SLOTS = 6
ENEMY_FACTORS = (0.95, 0.9, 0.8, 0.7)   # O-W5-2
REFRESH_FLOOR = 0.7
# Owner ruling 14-12-2026 (run 38a N-06), reversing O-W5-9's "coins every
# TOP_ARENA_AWARD_DURATION 360 s": one toparena_rank_prize per HOUR, as the
# client's reward panel says ("Every hour from 9:00 to 21:00",
# HighArenaReward.lua:263 每小时). The stock 360 stays in variables.db and still
# counts the time before HOURLY_FROM, so coins already accrued are kept.
HOURLY_STEP = 3600
HOURLY_FROM = int(datetime(2026, 12, 15, 0, 0).timestamp())   # local, after the ruling day
FLAG_ANGEL = 1                  # MMTools.lua:2290-2293

STATUS_OK = 0
STATUS_LEVEL_LOW = 327957       # 未满足此玩法的等级
STATUS_NO_HERO = 327941         # 英雄不存在
STATUS_NO_ANGEL = 328457        # 女神不存在
STATUS_BAD_LINEUP = 338030      # 阵容不合法
STATUS_NO_DIAMOND = 327938      # 钻石不足
STATUS_COOLDOWN = 331009        # 战斗冷却中
STATUS_NO_COOLDOWN = 331010     # 没有战斗冷却
STATUS_NO_ENEMY = 331011        # 没有敌人信息
STATUS_NO_COUNT = 331014        # 挑战次数不够
STATUS_BUY_CAP = 331015         # 达到购买上限
STATUS_NO_TARGET = 335093       # 目标对手不存在

_default_rng = random.SystemRandom()


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _var_int(cfg: Config, key: str) -> int:
    return int(float(_var(cfg, key)))


def default_enemy_ranks(rank: int) -> list[int]:
    out: list[int] = []
    for f in ENEMY_FACTORS:
        e = max(1, int(rank * f))
        if e < rank and e not in out:
            out.append(e)
    return out


def lineup_ranks(rank: int) -> list[int]:
    """The bots.bot ranks behind the three line-ups of the bot at `rank`."""
    return [rank + k if rank + k <= bots.LADDER else rank - k for k in range(TEAMS)]


def award_ticks(cfg: Config, since: float, now: float) -> int:
    """Coin ticks in (since, now], inside the daily TOP_ARENA_AWARD_TIME
    window; ticks fall at start + k x step, k >= 1. The step is
    TOP_ARENA_AWARD_DURATION (360 s) before HOURLY_FROM and HOURLY_STEP
    after it (owner ruling 14-12-2026), so coins a save accrued before the
    switch are kept."""
    if since < HOURLY_FROM < now:
        return award_ticks(cfg, since, HOURLY_FROM) + award_ticks(cfg, HOURLY_FROM, now)
    step = HOURLY_STEP if since >= HOURLY_FROM else _var_int(cfg, "TOP_ARENA_AWARD_DURATION")
    start_s, end_s = _var(cfg, "TOP_ARENA_AWARD_TIME").split(",")

    def _at(day, hms: str) -> float:
        h, m, s = (int(x) for x in hms.split(":"))
        return datetime(day.year, day.month, day.day, h, m, s).timestamp()

    total = 0
    day = datetime.fromtimestamp(since).date()
    last = datetime.fromtimestamp(now).date()
    while day <= last:
        start, end = _at(day, start_s), _at(day, end_s)
        lo, hi = max(since, start), min(now, end)
        if hi > lo:
            total += int((hi - start) // step) - int((lo - start) // step)
        day += timedelta(days=1)
    return total


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    rand = rng or _default_rng
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _locked(player) -> bool:
        return int(player["level"]) < cfg.function_unlock(FUNCTION_TOP_ARENA)

    def _warn(what: str, pid: int, status: int, why: str) -> None:
        log.warning("%s for player %d refused %d: %s", what, pid, status, why)

    def _state(pid: int, now: int):
        """The top_arena row, made on first use and rolled at 05:00. As the
        arena's join, the 21:00 settlement of the entry day is not owed."""
        today = db.day_key(DAY_HOUR, now)
        conn.execute(
            "INSERT OR IGNORE INTO top_arena"
            " (player_id, rank, best_rank, day, coins_at, rank_mail_day)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (pid, bots.LADDER + 1, bots.LADDER + 1, today, now,
             db.day_key(arena.RANK_MAIL_HOUR, now)),
        )
        conn.execute(
            "UPDATE top_arena SET daily_count = 0, paid_count = 0, refresh_count = 0,"
            " day = ? WHERE player_id = ? AND day != ?",
            (today, pid, today),
        )
        conn.commit()
        return conn.execute(
            "SELECT * FROM top_arena WHERE player_id = ?", (pid,)
        ).fetchone()

    # -- offer (O-W7-5) ---------------------------------------------------

    def _offer(row) -> list[int] | None:
        """The stored offer, None when empty or when a rank is outside
        [max(1, floor(rank x REFRESH_FLOOR)), min(rank, LADDER + 1))."""
        if not row["offered"]:
            return None
        ranks = [int(x) for x in str(row["offered"]).split(",")]
        rank = int(row["rank"])
        lo, hi = max(1, int(rank * REFRESH_FLOOR)), min(rank, bots.LADDER + 1)
        return ranks if all(lo <= r < hi for r in ranks) else None

    def _store_offer(pid: int, ranks, commit: bool = False) -> None:
        conn.execute("UPDATE top_arena SET offered = ? WHERE player_id = ?",
                     (",".join(str(int(r)) for r in ranks), pid))
        if commit:
            conn.commit()

    def _current_offer(pid: int, row) -> list[int]:
        """The valid stored offer, else the default four, stored uncommitted."""
        ranks = _offer(row)
        if ranks is None:
            ranks = default_enemy_ranks(int(row["rank"]))
            _store_offer(pid, ranks)
        return ranks

    # -- line-ups ---------------------------------------------------------

    def _saved(row) -> list[dict]:
        if not row or not row["lineups"]:
            return [{"heros": [0] * HERO_SLOTS, "angel": 0} for _ in range(TEAMS)]
        return json.loads(row["lineups"])

    def _check(pid: int, lineups) -> tuple[int, str]:
        """(status, why) of a three-team line-up; (0, '') when valid."""
        if len(lineups) != TEAMS:
            return STATUS_BAD_LINEUP, f"{len(lineups)} line-ups, not {TEAMS}"
        heroes = {int(r["entry"]) for r in db.heroes_of(conn, pid)}
        angels = {int(r["angel_entry"]) for r in db.angels_of(conn, pid)}
        seen: set[tuple[int, int]] = set()
        for k, lu in enumerate(lineups):
            entries = [int(e) for e in lu["heros"] if int(e)]
            if len(lu["heros"]) > HERO_SLOTS or not entries or not int(lu["angel"]):
                return STATUS_BAD_LINEUP, f"team {k + 1} needs 1-{HERO_SLOTS} heroes and an angel"
            for kind, e in [(1, e) for e in entries] + [(2, int(lu["angel"]))]:
                if (kind, e) in seen:
                    return STATUS_BAD_LINEUP, f"{e} fielded twice"
                seen.add((kind, e))
            missing = [e for e in entries if e not in heroes]
            if missing:
                return STATUS_NO_HERO, f"heroes {missing} not owned"
            if int(lu["angel"]) not in angels:
                return STATUS_NO_ANGEL, f"angel {lu['angel']} not owned"
        return STATUS_OK, ""

    def _plain(lineups) -> list[dict]:
        return [
            {"heros": [int(e) for e in lu.heros] + [0] * (HERO_SLOTS - len(lu.heros)),
             "angel": int(lu.angel)}
            for lu in lineups
        ]

    def _units(pid: int, lu: dict) -> list:
        """The fielded ClientFightUnits: heroes at slot + 1, the angel at 0."""
        heroes = {int(r["entry"]): r for r in db.heroes_of(conn, pid)}
        angels = {int(r["angel_entry"]): r for r in db.angels_of(conn, pid)}
        out = []
        for slot, e in enumerate(lu["heros"]):
            if int(e) and int(e) in heroes:
                row = heroes[int(e)]
                out.append(team.build_fight_unit(
                    registry, cfg, row, slot + 1, hero.runes_of(conn, row), conn=conn))
        if int(lu["angel"]) in angels:
            out.append(fightreport.angel_unit(registry, cfg, angels[int(lu["angel"])]))
        return out

    def _own_lineup(pid: int, lu: dict):
        """TopArenaLineUp of the player's own: six slots, the angel, the sum."""
        heroes = {int(r["entry"]): r for r in db.heroes_of(conn, pid)}
        msg = M("TopArenaLineUp")()
        for slot, e in enumerate(lu["heros"]):
            h = msg.heros.add(entry=0, level=0, star=0, quality=0, ability=0, model=0)
            if int(e) and int(e) in heroes:
                row = heroes[int(e)]
                u = team.build_fight_unit(
                    registry, cfg, row, slot + 1, hero.runes_of(conn, row), conn=conn)
                h.entry, h.level, h.star, h.quality = u.refer, u.level, u.star, u.quality
                h.ability, h.model = u.ability, u.model
        msg.angel.entry = msg.angel.level = msg.angel.star = msg.angel.ability = 0
        for row in db.angels_of(conn, pid):
            if int(row["angel_entry"]) == int(lu["angel"]):
                ca = angel.build_client_angel(registry, cfg, row)
                msg.angel.entry, msg.angel.level = ca.angel_entry, ca.level
                msg.angel.star, msg.angel.ability = ca.star, ca.ability
        msg.ability = sum(h.ability for h in msg.heros) + msg.angel.ability
        fill_required(msg)
        return msg

    # -- bots -------------------------------------------------------------

    def _bots(pid: int, rank: int, cache: dict) -> list:
        out = []
        for r in lineup_ranks(rank):
            if r not in cache:
                cache[r] = bots.bot(registry, cfg, conn, pid, r)
            out.append(cache[r])
        return out

    def _bot_lineup(b):
        msg = M("TopArenaLineUp")(ability=b.power)
        for h in b.heroes:
            msg.heros.add().CopyFrom(h)
        msg.angel.CopyFrom(b.angel)
        fill_required(msg)
        return msg

    def _enemy(pid: int, rank: int, cache: dict):
        team_bots = _bots(pid, rank, cache)
        lead = team_bots[0]
        msg = M("ClientTopArenaPlayer")(
            player_id=lead.player_id, nickname=lead.nickname,
            ability=sum(b.power for b in team_bots) // TEAMS, win_count=0,
            level=lead.level, rank=rank, avatar=lead.avatar,
            avatar_type=lead.avatar_type, player_type=lead.player_type,
        )
        for b in team_bots:
            msg.lineup.add().CopyFrom(_bot_lineup(b))
        fill_required(msg)
        return msg

    def _enemies(pid: int, ranks, cache: dict | None = None) -> list:
        cache = {} if cache is None else cache
        return [_enemy(pid, r, cache) for r in ranks]

    # -- slots ------------------------------------------------------------

    def _slots(base) -> tuple[list, list[int]]:
        """Seven ClientUint64 (angel, hero slots 1..6) and their models."""
        by_pos = {int(u.position): u for u in base.units}
        nums, models = [], []
        for pos in range(HERO_SLOTS + 1):
            u = by_pos.get(pos)
            n = M("ClientUint64")(H32=0, L32=0)
            if u is not None:
                flags = FLAG_ANGEL if pos == 0 else 0
                n.L32 = int(u.refer)
                n.H32 = ((int(u.level) & 0xFF) | (int(u.quality) & 0xFF) << 8
                         | (int(u.star) & 0xFF) << 16 | flags << 24)
            nums.append(n)
            models.append(0 if u is None else int(u.model))
        return nums, models

    def _fill_slots(msg, attacker_bases, defender_bases) -> None:
        for bases, nums, models in (
            (attacker_bases, msg.attackers, msg.attacker_models),
            (defender_bases, msg.defenders, msg.defender_models),
        ):
            for base in bases:
                n, m = _slots(base)
                for x in n:
                    nums.add().CopyFrom(x)
                models.extend(m)

    # -- handlers ---------------------------------------------------------

    def join(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M("TopArenaJoinRes")()
        if _locked(player):
            _warn("7_3029", pid, STATUS_LEVEL_LOW, f"level {player['level']}")
            rank = bots.LADDER + 1
            res.rank = res.max_rank = rank
            for lu in _saved(None):
                res.lineup.add().CopyFrom(_own_lineup(pid, lu))
            fill_required(res)
            return res
        row = _state(pid, now)
        res.max_rank, res.rank = int(row["best_rank"]), int(row["rank"])
        res.daily_count, res.paid_count = int(row["daily_count"]), int(row["paid_count"])
        res.cd_time = int(row["cd_until"]) if int(row["cd_until"]) > now else 0
        res.refresh_count = int(row["refresh_count"])
        for lu in _saved(row):
            res.lineup.add().CopyFrom(_own_lineup(pid, lu))
        ranks = _current_offer(pid, row)
        conn.commit()   # the offer, when a new one was stored
        for e in _enemies(pid, ranks):
            res.enemy.add().CopyFrom(e)
        fill_required(res)
        return res

    def adjust(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M("TopArenaAdjustRoleRes")()
        fill_required(res)
        if _locked(player):
            _warn("7_3043", pid, STATUS_LEVEL_LOW, f"level {player['level']}")
            return res
        _state(pid, now)
        lineups = _plain(req.lineups)
        status, why = _check(pid, lineups)
        if status:
            _warn("7_3043", pid, status, why)
            return res
        conn.execute("UPDATE top_arena SET lineups = ? WHERE player_id = ?",
                     (json.dumps(lineups), pid))
        conn.commit()
        return res

    def fight(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        cls = M("TopArenaFightRes")

        def refused(status: int, why: str):
            conn.rollback()     # a freshly built offer is built again next time
            log.info("7_3035 for player %d refused %d: %s", pid, status, why)
            res = cls(status=status)
            fill_required(res)
            return res

        if _locked(player):
            return refused(STATUS_LEVEL_LOW, f"level {player['level']}")
        row = _state(pid, now)
        rank = int(row["rank"])
        allowed = (_var_int(cfg, "TOP_ARENA_ATTACK_COUNT")
                   + int(row["paid_count"]) * _var_int(cfg, "TOP_ARENA_BUY_ATTACK_COUNT"))
        if int(row["daily_count"]) >= allowed:
            return refused(STATUS_NO_COUNT, f"{row['daily_count']} of {allowed} used")
        if int(row["cd_until"]) > now:
            return refused(STATUS_COOLDOWN, f"cooldown until {row['cd_until']}")
        target = int(req.rank)
        if not max(1, int(rank * REFRESH_FLOOR)) <= target < min(rank, bots.LADDER + 1):
            return refused(STATUS_NO_ENEMY, f"rank {target}, the player sits at {rank}")
        cache: dict = {}
        offer = _current_offer(pid, row)
        if target not in offer or bots.bot_rank_of(int(req.player_id)) != target:
            log.info("7_3035 for player %d: no bot %d at rank %d in the offer %s",
                     pid, req.player_id, target, offer)
            try:
                res = cls(status=STATUS_OK, is_refresh=1, rank=rank, coins=0, max_up_rank=0)
                for e in _enemies(pid, offer, cache):
                    res.enemy.add().CopyFrom(e)
                conn.commit()   # the offer, when a new one was stored
            except Exception:
                conn.rollback()
                raise
            fill_required(res)
            return res
        lineups = _plain(req.lineup)
        status, why = _check(pid, lineups)
        if status:
            return refused(status, why)

        team_bots = _bots(pid, target, cache)
        lead = cache[target]
        att_bases, def_bases, results, reporters = [], [], [], []
        for lu, b in zip(lineups, team_bots):
            units = _units(pid, lu)
            power = bots.power(units)
            won = 1 if power >= b.power else 0
            att = M("ClientFightTeamBase")(
                id=pid, level=int(player["level"]), name=str(player["nickname"]),
                avatar=int(player["avatar"]), avatar_type=int(player["avatar_type"]),
                fightAbility=power,
            )
            for u in units:
                att.units.add().CopyFrom(u)
            dfd = M("ClientFightTeamBase")(
                id=0, level=lead.level, name=lead.nickname, avatar=lead.avatar,
                avatar_type=lead.avatar_type, fightAbility=b.power,
            )
            for u in bots.routed(b, bots.ROUT_WIN if won else bots.ROUT_LOSS):
                dfd.units.add().CopyFrom(u)
            reporters.append(fightreport.save(
                registry, conn, pid, FIGHT_TYPE_TOP_ARENA, att, [dfd],
                won, 3 if won else 0, rand, now,
            ))
            results.append(won)
            att_bases.append(att)
            def_bases.append(dfd)

        best = int(row["best_rank"])
        new_rank = min(rank, target) if sum(results) * 2 > TEAMS else rank
        up = best - new_rank if new_rank < best else 0
        coins = (_var_int(cfg, "TOP_ARENA_BESTRANK_MONEY_AWARD") * up // bots.LADDER
                 if up else 0)
        # A moved rank gets its default four; an unmoved one keeps the offer.
        offer = default_enemy_ranks(new_rank) if new_rank != rank else offer
        conn.execute(
            "UPDATE top_arena SET daily_count = daily_count + 1, cd_until = ?,"
            " rank = ?, best_rank = ?, offered = ? WHERE player_id = ?",
            (now + _var_int(cfg, "TOP_ARENA_ATTACK_CD"), new_rank, min(best, new_rank),
             ",".join(str(r) for r in offer), pid),
        )
        conn.execute(
            "INSERT INTO top_arena_records (player_id, reporters, enemy_rank, results,"
            " change_rank, fight_time) VALUES (?, ?, ?, ?, ?, ?)",
            (pid, json.dumps(reporters), target, json.dumps(results), rank - new_rank, now),
        )
        if coins:
            # grant_prizes commits the rank and the record with the coins
            try:
                out = item.grant_prizes(conn, cfg, pid, [(item.CATEGORY_TOPARENA_MONEY, 0, coins)])
            except Exception:
                conn.rollback()
                raise
            item.announce(registry, session, out)
        conn.commit()
        log.info("7_3035 player %d vs rank %d: %s, rank %d -> %d, coins %d",
                 pid, target, results, rank, new_rank, coins)

        res = cls(status=STATUS_OK, coins=coins, rank=new_rank, max_up_rank=up, is_refresh=0)
        res.fight_result.extend(results)
        res.reported_id.extend(float(r) for r in reporters)
        for e in _enemies(pid, offer, cache):
            res.enemy.add().CopyFrom(e)
        _fill_slots(res, att_bases, def_bases)
        fill_required(res)
        return res

    def _diamond_action(session: Session, what: str, cls_name: str, check):
        """Shared shape of 7_3037, 7_3039 and 7_3041: refuse or pay, then act."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(cls_name)(status=STATUS_OK)
        if _locked(player):
            res.status = STATUS_LEVEL_LOW
        else:
            row = _state(pid, now)
            status, why, cost, apply = check(row, now)
            if not status and int(player["diamond"]) < cost:
                status, why = STATUS_NO_DIAMOND, f"{player['diamond']} of {cost} diamonds"
            if status:
                res.status = status
                log.info("%s for player %d refused %d: %s", what, pid, status, why)
            else:
                try:
                    apply(pid, row, res)
                    if cost:
                        db.spend(conn, pid, diamond=cost)   # commits apply's UPDATE with it
                    else:
                        conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                if cost:
                    left = conn.execute(
                        "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0]
                    notify.player_changed(registry, session, {"diamond": int(left)})
        fill_required(res)
        return res

    def reset_cd(session: Session, req):
        def check(row, now):
            if int(row["cd_until"]) <= now:
                return STATUS_NO_COOLDOWN, "no cooldown", 0, None
            return 0, "", _var_int(cfg, "TOP_ARENA_ATTACK_CD_COST"), _clear_cd

        def _clear_cd(pid, row, res):
            conn.execute("UPDATE top_arena SET cd_until = 0 WHERE player_id = ?", (pid,))

        return _diamond_action(session, "7_3037", "TopArenaResetCdRes", check)

    def buy(session: Session, req):
        def check(row, now):
            cap = _var_int(cfg, "TOP_ARENA_MAX_ATTACK_COUNT")
            if int(row["paid_count"]) >= cap:
                return STATUS_BUY_CAP, f"{row['paid_count']} of {cap} bought", 0, None
            cost = refresh_cost(_var(cfg, "TOP_ARENA_ATTACK_COST"), int(row["paid_count"]))
            return 0, "", cost, _add_count

        def _add_count(pid, row, res):
            conn.execute("UPDATE top_arena SET paid_count = paid_count + 1"
                         " WHERE player_id = ?", (pid,))

        return _diamond_action(session, "7_3041", "TopArenaBuyFightRes", check)

    def refresh(session: Session, req):
        def _pool(rank: int) -> list[int]:
            return list(range(max(1, int(rank * REFRESH_FLOOR)), min(rank, bots.LADDER + 1)))

        def check(row, now):
            if not _pool(int(row["rank"])):
                return STATUS_NO_ENEMY, f"no rank above {row['rank']} to offer", 0, None
            cost = refresh_cost(_var(cfg, "TOP_ARENA_REFRESH_ENEMY_COST"),
                                int(row["refresh_count"]))
            return 0, "", cost, _redraw

        def _redraw(pid, row, res):
            pool = _pool(int(row["rank"]))
            ranks = sorted(rand.sample(pool, min(len(ENEMY_FACTORS), len(pool))), reverse=True)
            for e in _enemies(pid, ranks):
                res.enemy.add().CopyFrom(e)
            conn.execute("UPDATE top_arena SET refresh_count = refresh_count + 1"
                         " WHERE player_id = ?", (pid,))
            _store_offer(pid, ranks)     # committed with the charge

        return _diamond_action(session, "7_3039", "TopArenaGetEnemyRes", check)

    def rank_list(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M("TopArenaRankRes")()
        if _locked(player):
            _warn("7_3031", pid, STATUS_LEVEL_LOW, f"level {player['level']}")
            fill_required(res)
            return res
        row = _state(pid, now)
        mine = int(row["rank"])
        cache: dict = {}
        for r in range(1, min(_var_int(cfg, "TOP_ARENA_RANK_DISPLAY_COUNT"), bots.LADDER) + 1):
            if r == mine:
                own = [_own_lineup(pid, lu) for lu in _saved(row)]
                res.players.add(
                    player_id=pid, nickname=str(player["nickname"]),
                    ability=sum(lu.ability for lu in own) // TEAMS, win_count=0,
                    level=int(player["level"]), rank=r, avatar=int(player["avatar"]),
                    avatar_type=int(player["avatar_type"]), player_type=PLAYER_TYPE_PLAYER,
                )
            else:
                e = _enemy(pid, r, cache)
                del e.lineup[:]
                res.players.add().CopyFrom(e)
        fill_required(res)
        return res

    def lineup_query(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M("QueryTopArenaLineupRes")()
        ref = int(req.ref_id)
        if _locked(player):
            _warn("7_3047", pid, STATUS_LEVEL_LOW, f"level {player['level']}")
        elif ref == pid:
            for lu in _saved(_state(pid, now)):
                res.lineups.add().CopyFrom(_own_lineup(pid, lu))
        elif bots.bot_rank_of(ref) is not None:
            for b in _bots(pid, bots.bot_rank_of(ref), {}):
                res.lineups.add().CopyFrom(_bot_lineup(b))
        else:
            _warn("7_3047", pid, STATUS_NO_TARGET, f"no player or bot {ref}")
        fill_required(res)
        return res

    def _accrued(row, now: int) -> int:
        return (award_ticks(cfg, int(row["coins_at"]), now)
                * cfg.toparena_rank_prize(int(row["rank"])))

    def award_query(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M("QueryTopArenaAwardRes")(toparena_money=0, toparena_rank=bots.LADDER + 1)
        arena = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (pid,)).fetchone()
        res.arena_rank = int(arena["rank"]) if arena else bots.LADDER + 1
        if _locked(player):
            _warn("7_3045", pid, STATUS_LEVEL_LOW, f"level {player['level']}")
        else:
            row = _state(pid, now)
            res.toparena_money = _accrued(row, now)
            res.toparena_rank = int(row["rank"])
        fill_required(res)
        return res

    def collect(session: Session, req):
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M("GetTopArenaAwardRes")()
        if _locked(player):
            _warn("7_3033", pid, STATUS_LEVEL_LOW, f"level {player['level']}")
            fill_required(res)
            return res
        row = _state(pid, now)
        amount = _accrued(row, now)
        conn.execute("UPDATE top_arena SET coins_at = ? WHERE player_id = ?", (now, pid))
        if amount:
            prize = (item.CATEGORY_TOPARENA_MONEY, 0, amount)
            # grant_prizes commits coins_at with the coins
            try:
                out = item.grant_prizes(conn, cfg, pid, [prize])
            except Exception:
                conn.rollback()
                raise
            item.announce(registry, session, out)
            p = res.prizes.add(category=prize[0], refer=0, amount=amount)
            fill_required(p)
        conn.commit()
        fill_required(res)
        return res

    def records(session: Session, req):
        player = _player(session)
        pid = int(player["id"])
        res = M("TopArenaQryFightRes")(status=STATUS_OK)
        if _locked(player):
            res.status = STATUS_LEVEL_LOW
            fill_required(res)
            return res
        rows = conn.execute(
            "SELECT * FROM top_arena_records WHERE player_id = ? ORDER BY id DESC LIMIT ?",
            (pid, _var_int(cfg, "TOP_ARENA_FIGHT_DISPLAY_COUNT")),
        ).fetchall()
        report_cls = M("FightReporterRes")
        for r in rows:
            rids = json.loads(r["reporters"])
            reports = []
            for rid in rids:
                body = conn.execute(
                    "SELECT body FROM fight_reports WHERE id = ? AND player_id = ?",
                    (int(rid), pid),
                ).fetchone()
                if body is not None:
                    reports.append(report_cls.FromString(bytes(body["body"])))
            if len(reports) != len(rids) or not reports:
                log.warning("7_3049 for player %d: record %d lost a report", pid, r["id"])
                continue
            enemy = reports[0].teams[1].team
            rec = res.fight_record.add(
                fight_id=int(r["id"]), enemy_nickname=enemy.name, enemy_level=enemy.level,
                enemy_avatar=enemy.avatar, change_rank=int(r["change_rank"]),
                fight_time=int(r["fight_time"]), is_attacker=1,
                enemy_avatar_type=enemy.avatar_type,
            )
            rec.fight_result.extend(int(x) for x in json.loads(r["results"]))
            rec.reporter_id.extend(float(x) for x in rids)
            _fill_slots(rec, [p.teams[0].team for p in reports],
                        [p.teams[1].team for p in reports])
        fill_required(res)
        return res

    return {
        (7, 3029): join,
        (7, 3031): rank_list,
        (7, 3033): collect,
        (7, 3035): fight,
        (7, 3037): reset_cd,
        (7, 3039): refresh,
        (7, 3041): buy,
        (7, 3043): adjust,
        (7, 3045): award_query,
        (7, 3047): lineup_query,
        (7, 3049): records,
    }
