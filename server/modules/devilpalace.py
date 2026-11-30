"""Demon lord's catacombs (魔王地宫, function 90210, level 68), plan B2 Wave 4,
task B7.

Paths are under .stock/assets/scripts/app/game/.

What the client reads (step 1, read-only):

- The panel opens on 5_2828 (type/FunctionType.lua:1011-1013, sent by
  :1647-1648). DevilTryData:updateData (model/devilTry/DevilTryData.lua:45-66)
  reads `layer` (floors cleared; curLevel = layer + 1), `remain_times` (the
  sweeps left: DevilTryCtrl.lua:154, 284, 368), `type` (0 fight, 1 sweeping,
  2 box to take first, :35), `timestamp` (seconds left: endTimestamp =
  timestamp + now, :55), `reward`, `cleanLayer` (no nil guard: curCleanLayer
  = cleanLayer + 1, :62, so it is always sent), `first_kill_info`,
  `angel_team`, `hero_team`, `buy_times`, `reset_times`.
- The 100 floors are chapter_info type 14 by idx (DevilTryData.lua:112-119,
  174-178); each has 3 stages (stage_info.chapter, :129). A stage is one
  fight against its group0 only (view/scenes/battleScene/type/
  BattleFactoryDevilTry.lua:70-80); 5_2837 always sends group 0 (:131), so
  the stage's idx is its bit.
- 5_2829 {entry} -> {state[], team} (DevilTryCtrl.lua:91-94, 315-333):
  `team` is "1,<hero>;2,<angel>;..." (DevilTryData.lua:206-228), the units
  that rest (DevilTryLine.lua:55-73, x07007 休息中). After a fight the
  client returns with its old data and asks for the floor it fought
  (FunctionType.lua:395-399, DevilTryCtrl.lua:428-440): a cleared floor must
  answer 1,1,1, then the client shows award0 and moves up, type 2 when the
  floor has an award2 (:327-329, 549-575, 577-586).
- 5_2839 {level, heroes[6], angel, chapter} (DevilTryLine.lua:153-166;
  heroes are the six line slots, 0 = empty, view/ui/line/LineFrame.lua:
  872-886) -> {flag, attacker_buffs}. The client starts the fight on any
  header-status-0 answer (DevilTryLine.lua:99-102) and never reads `flag`,
  so flag 1 only marks a refusal; 5_2837 pays only a start accepted on this
  session. attacker_buffs is the only path the stage buffs reach the fight
  (BattleFactoryDevilTry.lua:271-273; FightData:setDevilTryBuffData has no
  caller): one ClientUnitBuffInfo per fielded hero, `position` = its slot,
  `static_buffs` = buff_info entries (view/scenes/battleScene/logic/
  BattleSandbox.lua:76-128, Battle.lua:204-215). The buffs are the arg0/arg1
  of the floor's stages already won, what the client lists in the line-up
  (DevilTryCtrl.lua:521-542, DevilTryData.lua:136-146).
- 5_2837 {level, group 0, heroes[6], angel (angel_entry), result, chapter}
  (BattleFactoryDevilTry.lua:130-164, 279) -> {owner, drop, result}; the win
  is result > 0 (forceResult :196-198). The stages carry no energy and no xp
  (energy, unit_xp, angel_xp, player_xp are 0 on all 300 rows), and toExpInfo
  shows none (:166-172: isPass is never set).
- 5_2843 {entry = the floor below curLevel} (DevilTryCtrl.lua:192-197) ->
  {flag}: 0 不可以领取, 1 领取失败, 2 已领取 (:337-349); on 2 the client
  shows award2 from the table (:391-399). The client sets type 0 on any
  answer.
- 5_2849 {chapter} -> {success 1|0} (DevilTryCtrl.lua:241-243, 373-387). The
  button needs reset_times_left > 0 (h17046) and one stage won (h17047,
  view/ui/devilTry/DevilTryLevelDetailPanel.lua:214-229, 260-270).
- 5_2835 {} -> {info[DevilPlayerRankInfo], layer} (DevilTryCtrl.lua:
  249-262); ladder_info is "nickname;avatar id;avatar type;level"
  (DevilTryRankRender.lua:22-32). 5_2845 {layer} -> first_kill_info,
  angel_team, hero_team (DevilTryData.lua:236-250; "" reads as none, :77-78).
- Sweeps (commit 2): 5_2831 {} (DevilTryCtrl.lua:146-184; client checks
  remain_times > 0, h17036, and curLevel > 1, h17040) starts a local timer of
  layer x DEVIL_BUY_CLEAN_TIME (:497-506, DevilTryData.lua:181-189). 5_2832
  {reward, layer}: one answer with layer >= data.layer ends the sweep and
  shows the merged reward (DevilTryCtrl.lua:281-306), so the server sends
  exactly one, with every floor's award1. 5_2833 {} (:204-223, only while
  type 1; cost = (curLevel - curCleanLayer) x DEVIL_BUY_CLEAR_NEED_COST,
  DevilTryData.lua:192-200) -> {reward} ends the sweep (:268-272). 5_2847 {}
  -> empty (DevilTryCtrl.lua:366-371: the client adds 1 to remain_times and
  buy_times itself); the client's pre-check is DevilTryData:isCanBuySweepTime
  (DevilTryData.lua:279-313, DevilTryOtherPanel.lua:255-276): no sweep left,
  buy_times < vip_info 20310, the tier "price|n" with buy_times + 1 <= n,
  and the diamonds.

Empty Res the client applies locally (Status, Global constraints): only
5_2848; its handler refuses exactly the client's own pre-checks. No other
Res here has a status field either, so every refusal changes nothing, logs a
WARNING with its language.db code and answers the current state.

Codes (language.db): 327938 钻石不足, 327957 未满足此玩法的等级, 328196 没有进入
关卡, 336001 您不满足进入条件, 336009 这位英雄/女神正在休息中，不可出战, 336011
当前未击败任何对手，无需重置, 336013 数据异常, 338140 魔王地宫扫荡正在冷却中, 338141
魔王地宫宝箱不可以领取, 338142 魔王地宫扫荡不在冷却中，不可以购买冷却时间, 338143
魔王地宫不可以扫荡, 338144 魔王地宫扫荡购买次数已经使用完, 338145 魔王地宫重置次数已经
使用完.

Rulings (plan defaults): O-W4-8, a floor's first clear pays award0 and
award1, a re-clear (floor idx <= devil_first_cleared) award1, the sweep
award1 per floor, 5_2843 award2; a single stage win pays nothing. O-W4-9,
DEVIL_RESET_TIMES resets a day across all floors; a reset clears the
current floor's stage states and its resting team. Every daily counter rolls
at 05:00 (players.devil_day, db.day_key(5)).

The sweep (commit 2) pays every floor at once and leaves a cooldown of
floors x DEVIL_BUY_CLEAN_TIME: while it runs a new sweep is refused (338140),
5_2828 answers type 1 with the seconds left and cleanLayer = the floors
already past, and 5_2833 clears it for 20 diamonds per floor to go. Fights
are not blocked by it: after the one 5_2832 answer the client is back at
type 0 and lets the player fight.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from typing import Callable

from server import db
from server.config import Config
from server.modules import drops, item, notify
from server.modules.godtower import var_int, vip_int
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.devilpalace")

STATUS_NO_DIAMOND = 327938      # language.db 钻石不足
STATUS_LEVEL = 327957           # language.db 未满足此玩法的等级
STATUS_NOT_ENTERED = 328196     # language.db 没有进入关卡
STATUS_ENTER = 336001           # language.db 您不满足进入条件
STATUS_RESTING = 336009         # language.db 这位英雄/女神正在休息中，不可出战
STATUS_NO_RESET_NEEDED = 336011 # language.db 当前未击败任何对手，无需重置
STATUS_BAD_DATA = 336013        # language.db 数据异常,
STATUS_CLEAN_COOLING = 338140   # language.db 魔王地宫扫荡正在冷却中
STATUS_BOX = 338141             # language.db 魔王地宫宝箱不可以领取
STATUS_NOT_COOLING = 338142     # language.db 魔王地宫扫荡不在冷却中，不可以购买冷却时间
STATUS_NO_CLEAN = 338143        # language.db 魔王地宫不可以扫荡
STATUS_BUY_USED = 338144        # language.db 魔王地宫扫荡购买次数已经使用完
STATUS_RESET_USED = 338145      # language.db 魔王地宫重置次数已经使用完

FUNCTION_DEVIL = 90210          # FunctionType.DEVIL_TRY (type/FunctionType.lua:206)
DAY_START_HOUR = 5              # O-W3-9, carried over (Global constraints)
VIP_BUY_CLEANS = 20310          # vip_info 地宫扫荡购买次数

TYPE_FIGHT, TYPE_SWEEPING, TYPE_BOX = 0, 1, 2   # DevilTryData.lua:35
FLAG_OK, FLAG_REFUSED = 0, 1
BOX_NONE, BOX_FAILED, BOX_TAKEN = 0, 1, 2       # DevilTryCtrl.lua:338
TEAM_HERO, TEAM_ANGEL = "1", "2"                # DevilTryData.lua:218-224

PENDING_KEY = "devil_pending"


def parse_team(team: str) -> tuple[list[int], list[int]]:
    """(heroes, angels) of a "1,<hero>;2,<angel>;..." string."""
    heroes: list[int] = []
    angels: list[int] = []
    for part in (p for p in str(team or "").split(";") if p):
        kind, _, entry = part.partition(",")
        if int(entry or 0):
            (heroes if kind == TEAM_HERO else angels).append(int(entry))
    return heroes, angels


def format_team(heroes, angels) -> str:
    return ";".join([f"{TEAM_HERO},{e}" for e in heroes] + [f"{TEAM_ANGEL},{e}" for e in angels])


def parse_state(raw: str, n: int) -> list[int]:
    bits = [int(b) for b in str(raw or "").split(",") if b != ""]
    return (bits + [0] * n)[:n]


def buy_price(cost: str, n: int) -> int:
    """Purchase n's price as DevilTryData:isCanBuySweepTime reads
    DEVIL_BUY_CLEAN_COST: the first "price|count" with n <= count
    (DevilTryData.lua:297-306); 0 past the end, as the client."""
    for part in (p for p in str(cost).split(",") if p):
        price, count = part.split("|")
        if n <= int(count):
            return int(price)
    return 0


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
            row = conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        else:
            row = db.find_player(conn, settings.username)
        if row is not None:
            session.player_id = int(row["id"])
        return row

    def _row(pid: int):
        return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()

    def _res(name: str, **fields):
        res = registry.message_class(name)(**fields)
        fill_required(res)
        return res

    def _warn(name: str, code: int, why: str) -> None:
        log.warning("%s refused (%d): %s; no status field, answering the current state",
                    name, code, why)

    def _today(pid: int, now: float):
        """The player row with the daily counters zeroed when they belong to
        an earlier 05:00 day."""
        today = db.day_key(DAY_START_HOUR, now)
        conn.execute(
            "UPDATE players SET devil_clean_used = 0, devil_buy_cnt = 0,"
            " devil_reset_cnt = 0, devil_day = ? WHERE id = ? AND devil_day != ?",
            (today, pid, today),
        )
        conn.commit()
        return _row(pid)

    def _floors() -> list:
        floors = cfg.devil_floors()
        if not floors:
            raise KeyError("chapter_info has no type 14 (catacomb) chapter")
        return floors

    def _floor_by_idx(idx: int):
        for floor in _floors():
            if int(floor["idx"]) == idx:
                return floor
        return None

    def _current(row):
        """The chapter_info row of the floor being climbed, None past the top."""
        return _floor_by_idx(int(row["devil_layer"]) + 1)

    def _sweeps_left(row) -> int:
        total = var_int(cfg, "DEVIL_PALACE_TOTAL_CLEAN") + int(row["devil_buy_cnt"])
        return max(0, total - int(row["devil_clean_used"]))

    def _clean_left(row, now: float) -> int:
        return max(0, int(row["devil_clean_until"]) - int(now))

    def _floors_to_go(row, now: float) -> int:
        """The floors of the sweep whose DEVIL_BUY_CLEAN_TIME has not run out:
        what the client's curLevel - curCleanLayer counts (DevilTryCtrl.lua:208)."""
        per_floor = var_int(cfg, "DEVIL_BUY_CLEAN_TIME")
        return min(int(row["devil_clean_layer"]), -(-_clean_left(row, now) // per_floor))

    def _push_balances(session: Session, pid: int, granted: dict) -> None:
        item.announce(registry, session, granted)
        notify.items_changed(registry, session, granted["items"])
        fresh = _row(pid)
        notify.player_changed(registry, session, {
            "gold": int(fresh["gold"]), "diamond": int(fresh["diamond"]),
        })

    # 5_2827 DevilPalaceStartReq {} -> DevilPalaceStartRes
    def start(session: Session, req):
        res = registry.message_class("DevilPalaceStartRes")(
            layer=0, remain_times=0, type=TYPE_FIGHT, timestamp=0, cleanLayer=0,
            first_kill_info="", buy_times=0, reset_times=0,
        )
        row = _player(session)
        if row is None:
            log.warning("5_2827 before any character exists")
            fill_required(res)
            return res
        pid, now = int(row["id"]), now_of()
        row = _today(pid, now)
        need = cfg.function_unlock(FUNCTION_DEVIL)
        if int(row["level"]) < need:
            _warn("5_2827", STATUS_LEVEL, f"player {pid} level {row['level']} < {need}")
        left = _clean_left(row, now)
        res.layer = int(row["devil_layer"])
        res.remain_times = _sweeps_left(row)
        res.buy_times = int(row["devil_buy_cnt"])
        res.reset_times = int(row["devil_reset_cnt"])
        res.cleanLayer = int(row["devil_clean_layer"])
        if left > 0:
            res.type, res.timestamp = TYPE_SWEEPING, left
            # The client prices (layer + 1) - (cleanLayer + 1) floors
            # (DevilTryCtrl.lua:208); a floor cleared during the cooldown
            # raises layer, so cleanLayer counts from devil_layer.
            res.cleanLayer = int(row["devil_layer"]) - _floors_to_go(row, now)
        else:
            res.type = int(row["devil_type"])
        fill_required(res)
        return res

    # 5_2829 DevilPalaceQueryLayerReq {entry} -> {state[], team}
    def query_layer(session: Session, req):
        entry = int(req.entry)
        res = registry.message_class("DevilPalaceQueryLayerRes")(team="")
        row = _player(session)
        floor = cfg.chapter(entry)
        if row is None or floor is None or int(floor["type"]) != 14:
            log.warning("5_2829 floor %d: no character or not a catacomb floor (%d)",
                        entry, STATUS_BAD_DATA)
            res.state.extend([0, 0, 0])
            fill_required(res)
            return res
        n = len(cfg.devil_stages(entry))
        idx, layer = int(floor["idx"]), int(row["devil_layer"])
        if idx <= layer:
            res.state.extend([1] * n)
        elif idx == layer + 1:
            res.state.extend(parse_state(row["devil_floor_state"], n))
            res.team = str(row["devil_team"] or "")
        else:
            res.state.extend([0] * n)
        fill_required(res)
        return res

    def _fight_refusal(row, stage_entry: int, heroes, angel: int) -> tuple[int, str] | None:
        level, need = int(row["level"]), cfg.function_unlock(FUNCTION_DEVIL)
        if level < need:
            return STATUS_LEVEL, f"player level {level} < {need}"
        if int(row["devil_type"]) == TYPE_BOX:
            return STATUS_ENTER, "the box of the floor below is not taken yet"
        floor = _current(row)
        stage = cfg.stage(stage_entry)
        if floor is None or stage is None or int(stage["chapter"]) != int(floor["entry"]):
            return STATUS_ENTER, (f"stage {stage_entry} is not on the current floor "
                                  f"{None if floor is None else int(floor['entry'])}")
        stages = [int(s["entry"]) for s in cfg.devil_stages(int(floor["entry"]))]
        bit = stages.index(stage_entry)
        if parse_state(row["devil_floor_state"], len(stages))[bit]:
            return STATUS_BAD_DATA, f"stage {stage_entry} is already won"
        rest_heroes, rest_angels = parse_team(row["devil_team"])
        resting = [e for e in heroes if e in rest_heroes]
        if angel and angel in rest_angels:
            resting.append(angel)
        if resting:
            return STATUS_RESTING, f"unit(s) {resting} rest on this floor"
        return None

    # 5_2839 DevilPalaceBattleStartReq {level, heroes, angel, chapter}
    #   -> {flag, attacker_buffs}
    def battle_start(session: Session, req):
        stage_entry, angel = int(req.level), int(req.angel)
        slots = [int(e) for e in req.heroes]
        heroes = [e for e in slots if e]
        session.data.pop(PENDING_KEY, None)
        row = _player(session)
        if row is None:
            log.warning("5_2839 stage %d before any character exists", stage_entry)
            return _res("DevilPalaceBattleStartRes", flag=FLAG_REFUSED)
        why = _fight_refusal(row, stage_entry, heroes, angel)
        if why is not None:
            _warn(f"5_2839 stage {stage_entry} player {row['id']}", *why)
            return _res("DevilPalaceBattleStartRes", flag=FLAG_REFUSED)
        floor = _current(row)
        stages = cfg.devil_stages(int(floor["entry"]))
        won = parse_state(row["devil_floor_state"], len(stages))
        buffs = [
            int(s[col]) for s, bit in zip(stages, won) if bit
            for col in ("arg0", "arg1") if int(s[col] or 0)
        ]
        res = registry.message_class("DevilPalaceBattleStartRes")(flag=FLAG_OK)
        if buffs:
            for position, entry in enumerate(slots, start=1):
                if entry:
                    unit = res.attacker_buffs.add(position=position)
                    unit.static_buffs.extend(buffs)
        session.data[PENDING_KEY] = stage_entry
        log.info("5_2839 stage %d started by player %d, buffs %s",
                 stage_entry, int(row["id"]), buffs)
        fill_required(res)
        return res

    def _answer_end(res, pid: int):
        row = _row(pid)
        res.owner.refer = pid
        res.owner.level = int(row["level"])
        res.owner.xp = int(row["xp"])
        fill_required(res)
        return res

    # 5_2837 DevilPalaceBattleEndReq -> DevilPalaceBattleEndRes
    def battle_end(session: Session, req):
        stage_entry, angel = int(req.level), int(req.angel)
        heroes = [int(e) for e in req.heroes if int(e)]
        res = registry.message_class("DevilPalaceBattleEndRes")(result=0)
        row = _player(session)
        if row is None:
            log.warning("5_2837 stage %d before any character exists", stage_entry)
            fill_required(res)
            return res
        pid = int(row["id"])
        if session.data.get(PENDING_KEY) != stage_entry:
            _warn(f"5_2837 stage {stage_entry} player {pid}", STATUS_NOT_ENTERED,
                  "no accepted 5_2839 on this session, paying nothing")
            return _answer_end(res, pid)
        session.data.pop(PENDING_KEY)
        why = _fight_refusal(row, stage_entry, heroes, angel)
        if why is not None:
            _warn(f"5_2837 stage {stage_entry} player {pid}", *why)
            return _answer_end(res, pid)
        if int(req.result) <= 0:
            log.info("5_2837 stage %d lost by player %d", stage_entry, pid)
            return _answer_end(res, pid)

        floor = _current(row)
        floor_entry, idx = int(floor["entry"]), int(floor["idx"])
        stages = [int(s["entry"]) for s in cfg.devil_stages(floor_entry)]
        state = parse_state(row["devil_floor_state"], len(stages))
        state[stages.index(stage_entry)] = 1
        rest_heroes, rest_angels = parse_team(row["devil_team"])
        rest_heroes += [e for e in heroes if e not in rest_heroes]
        if angel and angel not in rest_angels:
            rest_angels.append(angel)
        res.result = 1
        if not all(state):
            conn.execute(
                "UPDATE players SET devil_floor_state = ?, devil_team = ? WHERE id = ?",
                (",".join(map(str, state)), format_team(rest_heroes, rest_angels), pid),
            )
            conn.commit()
            log.info("5_2837 stage %d of floor %d won by player %d", stage_entry, idx, pid)
            return _answer_end(res, pid)

        first = idx > int(row["devil_first_cleared"])
        columns = ("award0", "award1") if first else ("award1",)
        rolled = [d for col in columns if int(floor[col] or 0)
                  for d in drops.roll(cfg, int(floor[col]), rng=rng)]
        granted = item.grant_prizes(conn, cfg, pid, drops.as_triples(rolled))
        box = TYPE_BOX if int(floor["award2"] or 0) else TYPE_FIGHT
        try:
            conn.execute(
                "UPDATE players SET devil_layer = ?, devil_floor_state = '',"
                " devil_team = '', devil_type = ?,"
                " devil_first_cleared = MAX(devil_first_cleared, ?) WHERE id = ?",
                (idx, box, idx, pid),
            )
            conn.commit()
        except Exception:
            log.error("5_2837 floor %d: prizes %s granted to player %d but a later write "
                      "failed", idx, drops.as_triples(rolled), pid, exc_info=True)
            raise
        for prize in drops.to_prize_entries(registry, rolled):
            res.drop.add().CopyFrom(prize)
        item.mark_converted(res.drop, granted)
        _push_balances(session, pid, granted)
        log.info("5_2837 floor %d cleared by player %d (%s): %s%s", idx, pid,
                 "first" if first else "again", drops.as_triples(rolled),
                 ", box waiting" if box else "")
        return _answer_end(res, pid)

    # 5_2843 DevilPalaceGetBoxReq {entry} -> {flag}
    def get_box(session: Session, req):
        entry = int(req.entry)
        row = _player(session)
        if row is None:
            log.warning("5_2843 before any character exists")
            return _res("DevilPalaceGetBoxRes", flag=BOX_NONE)
        pid = int(row["id"])
        floor = _floor_by_idx(int(row["devil_layer"]))
        if (int(row["devil_type"]) != TYPE_BOX or floor is None
                or int(floor["entry"]) != entry or not int(floor["award2"] or 0)):
            _warn(f"5_2843 floor {entry} player {pid}", STATUS_BOX,
                  f"no box waiting (type {row['devil_type']}, layer {row['devil_layer']})")
            return _res("DevilPalaceGetBoxRes", flag=BOX_NONE)
        rolled = drops.roll(cfg, int(floor["award2"]), rng=rng)
        granted = item.grant_prizes(conn, cfg, pid, drops.as_triples(rolled))
        conn.execute("UPDATE players SET devil_type = ? WHERE id = ?", (TYPE_FIGHT, pid))
        conn.commit()
        _push_balances(session, pid, granted)
        log.info("5_2843 player %d took the box of floor %d: %s",
                 pid, entry, drops.as_triples(rolled))
        return _res("DevilPalaceGetBoxRes", flag=BOX_TAKEN)

    # 5_2849 DevilPalaceResetReq {chapter} -> {success}
    def reset(session: Session, req):
        chapter = int(req.chapter)
        row = _player(session)
        if row is None:
            log.warning("5_2849 before any character exists")
            return _res("DevilPalaceResetRes", success=0)
        pid = int(row["id"])
        row = _today(pid, now_of())
        floor = _current(row)
        limit = var_int(cfg, "DEVIL_RESET_TIMES")
        why = None
        if floor is None or int(floor["entry"]) != chapter:
            why = STATUS_BAD_DATA, f"floor {chapter} is not the current floor"
        elif int(row["devil_reset_cnt"]) >= limit:
            why = STATUS_RESET_USED, f"{row['devil_reset_cnt']} of {limit} resets used today"
        elif not any(parse_state(row["devil_floor_state"], 3)):
            why = STATUS_NO_RESET_NEEDED, "no stage of the floor is won"
        if why is not None:
            _warn(f"5_2849 player {pid}", *why)
            return _res("DevilPalaceResetRes", success=0)
        conn.execute(
            "UPDATE players SET devil_floor_state = '', devil_team = '',"
            " devil_reset_cnt = devil_reset_cnt + 1 WHERE id = ?", (pid,),
        )
        conn.commit()
        log.info("5_2849 player %d reset floor %d (%d of %d today)",
                 pid, int(floor["idx"]), int(row["devil_reset_cnt"]) + 1, limit)
        return _res("DevilPalaceResetRes", success=1)

    # 5_2835 DevilPalaceQueryLadderReq {} -> {info[], layer}: offline, the
    # player alone (ANS).
    def ladder(session: Session, req):
        res = registry.message_class("DevilPalaceQueryLadderRes")(layer=0)
        row = _player(session)
        if row is not None:
            res.layer = int(row["devil_layer"])
            res.info.add(
                ladder_info=f"{row['nickname']};{int(row['avatar'])};"
                            f"{int(row['avatar_type'])};{int(row['level'])}",
                layer=int(row["devil_layer"]), rank=1, owner=int(row["id"]),
            )
        fill_required(res)
        return res

    # 5_2845 DevilPalaceQueryFirstKillReq {layer} -> no first kill (ANS).
    def first_kill(session: Session, req):
        return _res("DevilPalaceQueryFirstKillRes", first_kill_info="")

    # 5_2831 DevilPalaceCleanReq {} -> DevilPalaceCleanRes {reward, layer}
    def sweep(session: Session, req):
        res = registry.message_class("DevilPalaceCleanRes")(layer=0)
        row = _player(session)
        if row is None:
            log.warning("5_2831 before any character exists")
            fill_required(res)
            return res
        pid, now = int(row["id"]), now_of()
        row = _today(pid, now)
        layer = int(row["devil_layer"])
        # A refusal answers the current layer with no reward: that ends the
        # client's sweep at once and shows nothing (DevilTryCtrl.lua:291-294).
        res.layer = layer
        need = cfg.function_unlock(FUNCTION_DEVIL)
        why = None
        if int(row["level"]) < need:
            why = STATUS_LEVEL, f"player level {row['level']} < {need}"
        elif layer <= 0:
            why = STATUS_NO_CLEAN, "no floor cleared yet"
        elif _clean_left(row, now) > 0:
            why = STATUS_CLEAN_COOLING, f"{_clean_left(row, now)} s of the last sweep left"
        elif _sweeps_left(row) <= 0:
            why = STATUS_NO_CLEAN, "no sweep left today"
        if why is not None:
            _warn(f"5_2831 player {pid}", *why)
            fill_required(res)
            return res
        floors = [f for f in _floors() if int(f["idx"]) <= layer]
        rolled = [d for f in floors if int(f["award1"] or 0)
                  for d in drops.roll(cfg, int(f["award1"]), rng=rng)]
        granted = item.grant_prizes(conn, cfg, pid, drops.as_triples(rolled))
        until = int(now) + layer * var_int(cfg, "DEVIL_BUY_CLEAN_TIME")
        try:
            conn.execute(
                "UPDATE players SET devil_clean_used = devil_clean_used + 1,"
                " devil_clean_until = ?, devil_clean_layer = ? WHERE id = ?",
                (until, layer, pid),
            )
            conn.commit()
        except Exception:
            log.error("5_2831 prizes %s granted to player %d but a later write failed",
                      drops.as_triples(rolled), pid, exc_info=True)
            raise
        for prize in drops.to_prize_entries(registry, rolled):
            res.reward.add().CopyFrom(prize)
        item.mark_converted(res.reward, granted)
        _push_balances(session, pid, granted)
        log.info("5_2831 player %d swept floors 1-%d, cooling until %d: %s",
                 pid, layer, until, drops.as_triples(rolled))
        fill_required(res)
        return res

    # 5_2833 DevilPalaceBuyCleanReq {} -> DevilPalaceBuyCleanRes {reward}:
    # every floor was paid by 5_2831, so `reward` stays empty.
    def end_sweep(session: Session, req):
        row = _player(session)
        if row is None:
            log.warning("5_2833 before any character exists")
            return _res("DevilPalaceBuyCleanRes")
        pid, now = int(row["id"]), now_of()
        floors = _floors_to_go(row, now)
        cost = floors * var_int(cfg, "DEVIL_BUY_CLEAR_NEED_COST")
        if _clean_left(row, now) <= 0:
            _warn(f"5_2833 player {pid}", STATUS_NOT_COOLING, "no sweep is cooling")
        elif int(row["diamond"]) < cost:
            _warn(f"5_2833 player {pid}", STATUS_NO_DIAMOND,
                  f"needs {cost} diamonds, has {row['diamond']}")
        else:
            db.spend(conn, pid, diamond=cost)
            conn.execute("UPDATE players SET devil_clean_until = 0 WHERE id = ?", (pid,))
            conn.commit()
            notify.player_changed(registry, session, {"diamond": int(_row(pid)["diamond"])})
            log.info("5_2833 player %d ended the sweep %d floor(s) early for %d diamonds",
                     pid, floors, cost)
        return _res("DevilPalaceBuyCleanRes")

    # 5_2847 DevilPalaceBuyCleanTimesReq {} -> empty; the client adds the
    # sweep itself (DevilTryCtrl.lua:366-371), so only its own pre-checks
    # refuse (DevilTryData.lua:279-313).
    def buy_sweep(session: Session, req):
        row = _player(session)
        if row is None:
            log.warning("5_2847 before any character exists")
            return _res("DevilPalaceBuyCleanTimesRes")
        pid = int(row["id"])
        row = _today(pid, now_of())
        bought, vip = int(row["devil_buy_cnt"]), int(row["vip"])
        limit = vip_int(cfg, VIP_BUY_CLEANS, vip)
        cost = cfg.variable("DEVIL_BUY_CLEAN_COST")
        if cost in (None, ""):
            raise KeyError("variables.DEVIL_BUY_CLEAN_COST is missing")
        price = buy_price(cost, bought + 1)
        if _sweeps_left(row) > 0:
            _warn(f"5_2847 player {pid}", STATUS_BAD_DATA,
                  f"{_sweeps_left(row)} sweep(s) still left (the client says h17043)")
        elif bought >= limit:
            _warn(f"5_2847 player {pid}", STATUS_BUY_USED,
                  f"{bought} of {limit} bought at VIP {vip}")
        elif int(row["diamond"]) < price:
            _warn(f"5_2847 player {pid}", STATUS_NO_DIAMOND,
                  f"needs {price} diamonds, has {row['diamond']}")
        else:
            db.spend(conn, pid, diamond=price)
            conn.execute("UPDATE players SET devil_buy_cnt = devil_buy_cnt + 1 WHERE id = ?",
                         (pid,))
            conn.commit()
            notify.player_changed(registry, session, {"diamond": int(_row(pid)["diamond"])})
            log.info("5_2847 player %d bought sweep %d for %d diamonds", pid, bought + 1, price)
        return _res("DevilPalaceBuyCleanTimesRes")

    return {
        (5, 2827): start,
        (5, 2829): query_layer,
        (5, 2831): sweep,
        (5, 2833): end_sweep,
        (5, 2835): ladder,
        (5, 2837): battle_end,
        (5, 2839): battle_start,
        (5, 2843): get_box,
        (5, 2845): first_kill,
        (5, 2847): buy_sweep,
        (5, 2849): reset,
    }
