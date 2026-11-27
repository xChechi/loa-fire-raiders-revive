"""The assistant (小助手, function 90020, level 65): 5_2769 HelperQuery,
5_2771 HelperSaveConfig, 5_2773 HelperExec, 5_2775 HelperLog (plan B2 Wave 4,
task B5).

What the client reads (paths under .stock/assets/scripts/app/game/):

- The live sender is the activity button: below function 90020's unlock level
  it floats ass000075 and sends nothing; else it sends 5_2769 {types = {10090,
  10070, 10091, 50000, 10092}} (view/ui/mainUI/GameActivityBtnPanel.lua:
  1148-1160, type/FunctionType.lua:1615-1616). The same code in
  view/scenes/MainScene.lua:719-744 sits inside a --[[ ]] block (dead).
- 5_2770 HelperQueryRes {configs, reals}: `if msg.status ~= 0` is the frame
  header's 0 (the Res has no status), then UI_ASSISTANT opens with the Res
  (FunctionType.lua:575-582). AssistantData:ctor reads every type of `reals`
  and `configs` by position (view/ui/assistant/AssistantData.lua:16-110) and
  then prices the run (initCost, :1353-1356), which does arithmetic on the
  reals of the angel and divine-ruins types whatever is ticked
  (:112-136, :265-360). So every real is sent at its full length, refused or
  not, and a type with no saved config gets an all-zero one.
- Real data (`reals[i].data`, 1-based in Lua, 0-based below):
    10090 angel trials (:522-533): [status, curLevel, historyLevel,
          crash_level, vip_rate (shown x100), max_cost, cur_box_count,
          max_box_count]. curLevel 51 = all cleared (AngelTryPanel.lua:41-44);
          historyLevel 0 = "女神试炼 -- 请先手动完成" (:68-74, ass000086);
          historyLevel == curLevel = ass000085 (:76-82). ass000013 "你可直达
          历史最高层数$%（$层）" is {vip_rate, crash_level}; ass000014 "$-$层
          （简单对手）" {crash_level, history}; ass000021 "$-$层共$个宝箱"
          {curLevel, crash_level or history, box count} (AngelTryPanel.lua:
          86-96, 161, 275-278). The commented formula crash_level =
          historyLevel x vip_rate (AssistantData.lua:532) is the one used here.
    10070 gold trial (:611-618): [status, damage, left_times, damage_rate
          (shown x100), gold_count].
    10091 hero trials (:701-742): [status, times day 1..6, times Sunday x3,
          max_level day 1..6, max_level Sunday x3]; max_level is the highest
          stage entry cleared (HeroTryPanel.lua:315-326), times the runs left
          ("剩余 $ 次", :337-343). Day d's vocation is 1/2/3 for d = 1,4 / 2,5 /
          3,6 (AssistantData.lua:1188-1196); the Sunday slots are shown as
          vocation 1, 2, 3 (HeroTryPanel.lua:205-227 with titleNames 1-3).
    50000 divine ruins (:863-871): [status, last_chapter (the last fully
          cleared type-8 chapter, 0 = none), challenge_times (sweeps used
          today), buy_count (sweeps bought today)]; the sweeps left are
          vipFree - challenge_times + buy_count (:311-327).
    10092 demon onslaught (:812-832): [status, max_levels day 1..7 (the
          highest passed stage entry of each day's monster), left_times].
- Config data, as 5_2771 sends it (getNetAllConfigs, :977-985):
    10090 [curLevel, level_max (1 = climb to the history best), attack_buff,
          defend_buff, buy_box_count (extra opens per treasure)] (:535-542).
    10070 [damage, left_times, damage_rate]; never read back (:78, 483).
    10091 9 stage entries: days 1..6, then Sunday vocation 1, 2, 3
          (HeroTryPanel.lua:145-148, 227, 323).
    50000 [chapter_entry, challenge_times (sweeps wanted), gold_card,
          sliver_card] (:873-879, GodTombPanel.lua:53-57, 596).
    10092 7 stage entries, one per weekday (DevilPanel.lua:108, 176).
- The run (AssistantPanel.lua): "全部开始" checks the total diamonds/energy
  (isConditionComplete, :238-261) and sends 5_2771 {configs} (:286-306).
  5_2772 (empty) makes the client drop the types it can tell are not ready,
  each with its own client-side "condition" log line (startFunctions,
  AssistantData.lua:999-1115: 1 = "请先手动完成", 2 = no runs left, 3 =
  divine-ruins sweeps set to 0), then send 5_2773 {types} (:316-329). 5_2774
  (empty) switches to the log tab (:331-338), which sends 5_2775 {} (:485).
  5_2776 HelperLogRes {logs} is formatted per type (:357-382; formatLogs,
  AssistantData.lua:452-474, sorted by date, newest first, :443-449).
  HelperLogNotify (5_2778, :384-401) is never needed: the tab asks.
- Log data (`logs[i].data`, `prizes`, `date` epoch shown HH:MM:SS,
  :591-609). data[0] is a status: non-zero shows its language.db text
  (AngelTryDataCell.lua:108-115, GoldTryDataCell.lua:89-96, ...):
    10090 [status, from floor, to floor (51 = 顶), points, buffs bought,
          attack rate, defence rate (both shown x100), treasure floors,
          extra opens each] (:544-579, AngelTryDataCell.lua:118-178).
    10070 [status, runs, damage of all runs]; the client adds the damage to
          its own today's total and sets its runs to the maximum when runs ==
          GOLD_TRAILS_TIMES - its runs (:620-667). Every prize is drawn at the
          same spot (GoldTryDataCell.lua:160-166), so the gold is one entry.
    50000 [status, sweeps, chapter] (:881-904, GodTombDataCell.lua:106-111).
    10092 [status, runs, stage entry] (:842-861, DevilDataCell.lua:97-105).
- Angel climb price: ANGELTRIALS_HELPER_LEVELS_COST "200|5,400|5,..."; the
  price is the first tier whose running count covers history (51 read as
  50) - max(curLevel, crash_level), charged once, only with level_max
  (getCostOfAngelTry, AssistantData.lua:1327-1351; initAngelCost, :112-136).
  A treasure's extra opens cost angeltrials_treasure_cost 1..n each
  (getCostOfBoxes, :1440-1450), which angeltrial's 8_2523 charges itself.
- The rules text (Language_cn.lua:4413-4431, ass000094): the gold trial runs
  at 90 % of the best damage and also claims the damage ladder; only attack
  and defence buffs are bought.

Empty Res: HelperSaveConfigRes and HelperExecRes carry nothing and the client
applies nothing locally from them; they only trigger the next step. No Res
here has a status. So a refusal of a whole request (below level 65) logs a
WARNING with 327957 未满足此玩法的等级 and changes nothing; 5_2769 then sends
every real with data[0] = 327957, which each panel shows (AngelTryPanel.lua:
58-66, HeroTryPanel.lua:57-65, ...).

The outcome (O-W4-13): the server plays no fight, so the assistant repeats
only content already beaten, each counted as a win with the normal prizes and
costs, by calling the modules' own handlers on the player's session:

- 10090: angeltrial. "History best" is the module's crash_level (the floors
  cleared on the day before, the only record it keeps): historyLevel =
  crash_level + 1, 0 when none. The climb opens the tower (8_2503) and runs
  floor by floor: a fight floor is the fast clear 8_2527 (allowed while the
  floor <= crash_level, so every floor below historyLevel), a treasure floor
  is 8_2505 (the free prize) + 8_2523 x buy_box_count + 8_2525, a buff shop
  is 8_2505 + 8_2509 for each offered attack (effect 2) or defence (effects
  3 and 4, 物理/法术防御) card the stars pay for + 8_2521. Nothing to climb
  (target <= curLevel) logs 338122 女神试炼小助手已打到最高层.
- 10070: goldtrial 5_2215 once per run left, damage = 90 % of
  players.gold_trails_top, no line-up (so no star bonus), then 5_2217
  get_all when a ladder row is reached.
- 50000: godtower 5_2525, the configured chapter (or the last cleared one)
  for min(wanted, left) sweeps.
- 10092: mojun 5_2729 + 5_2731 (result 1, no line-up, so no unit xp) once per
  run left, on the configured stage of today's monster or the highest passed.
- 10091 hero trials: herotrial's 5_2335 records each win in
  hero_trial_clears (best star; its own table, as entry 1000 is also a
  stage_info entry). max_level of a slot is the highest stage won of that
  weekday and vocation (0: the client shows ass000083 and drops the type).
  The run takes today's slots (herotrial.weekday, the 05:00 day; Sunday has
  three), the configured stage or the best won, and calls 5_2333 + 5_2335 at
  its best star once per run left, stopping at the first refusal. Owner
  check: herotrial's 60 s cooldown per vocation (O-W3-1) refuses the second
  run of an exec, so each exec wins once per vocation; an exec inside the
  cooldown logs 333314 英雄试炼处于冷却中.

What the client filters itself (no history, no runs left, sweeps set to 0) is
a WARNING here and writes no log row; the client already shows its own
condition line. Any other refusal writes the type's log row with that status.
One helper_logs row per type that ran; 5_2775 answers every row newest first.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime

from server import db
from server.config import Config
from server.modules import angeltrial, godtower, goldtrial, herotrial, item, mojun, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.helper")

FUNCTION_HELPER = 90020          # FunctionType.Assistant (FunctionType.lua:188)

TYPE_ANGEL = 10090
TYPE_GOLD = 10070
TYPE_HERO = 10091
TYPE_GOD = 50000
TYPE_DEVIL = 10092
TYPES = (TYPE_ANGEL, TYPE_GOLD, TYPE_HERO, TYPE_GOD, TYPE_DEVIL)

STATUS_OK = 0
STATUS_LEVEL = 327957            # language.db 未满足此玩法的等级
STATUS_ANGEL_TOP = 338122        # language.db 女神试炼小助手已打到最高层
STATUS_NO_DIAMOND = 327938       # language.db 钻石不足
STATUS_NO_ENERGY = 327939        # language.db 体力不足
STATUS_BAD_DATA = 336013         # language.db 数据异常,

# Lengths of each real and config (module docstring).
REAL_LENGTH = {TYPE_ANGEL: 8, TYPE_GOLD: 5, TYPE_HERO: 19, TYPE_GOD: 4, TYPE_DEVIL: 9}
CONFIG_LENGTH = {TYPE_ANGEL: 5, TYPE_GOLD: 3, TYPE_HERO: 9, TYPE_GOD: 4, TYPE_DEVIL: 7}
ANGEL_LOG_LENGTH = 9

ANGEL_COST_KEY = "ANGELTRIALS_HELPER_LEVELS_COST"
VIP_ANGEL_RATE = 20070           # vip_info 女神试炼快速通关层数比例
GOLD_DAMAGE_RATE = 0.9           # ass000094 point 4 (Language_cn.lua:4425-4426)
ATTACK_EFFECTS = (2,)            # angeltrials_buff_info 强攻
DEFENCE_EFFECTS = (3, 4)         # 善守 物理防御, 识破 法术防御
# The nine 10091 slots, (herotrials weekday 0 = Sunday, vocation): days 1..6
# (AssistantData.lua:1188-1196), then Sunday vocation 1, 2, 3
# (HeroTryPanel.lua:205-227). Config, real and log index them alike.
HERO_SLOTS = ((1, 1), (2, 2), (3, 3), (4, 1), (5, 2), (6, 3), (0, 1), (0, 2), (0, 3))


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables.{key} is missing")
    return raw


def climb_price(cfg: Config, history: int, start: int, top: int) -> int:
    """getCostOfAngelTry(start): the tier covering history - start, the top's
    sentinel top + 1 read as top (AssistantData.lua:1327-1351)."""
    tmp = (top if history == top + 1 else history) - int(start)
    running = 0
    for part in (p for p in _var(cfg, ANGEL_COST_KEY).split(",") if p):
        price, count = part.split("|")
        running += int(count)
        if tmp <= running:
            return int(price)
    return 0


def _triples(entries) -> list[list[int]]:
    return [[int(p.category), int(p.refer), int(p.amount)] for p in entries]


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    angel_h = angeltrial.handlers(registry, settings, conn, cfg, rng=rng, clock=now_of)
    gold_h = goldtrial.handlers(
        registry, settings, conn, cfg,
        clock=lambda: datetime.fromtimestamp(now_of()).date(), rng=rng,
    )
    hero_h = herotrial.handlers(registry, settings, conn, cfg, clock=now_of, rng=rng)
    god_h = godtower.handlers(registry, settings, conn, cfg, clock=now_of, rng=rng)
    mojun_h = mojun.handlers(registry, settings, conn, cfg, clock=now_of, rng=rng)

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

    def _call(table, key, session: Session, name: str, **fields):
        return table[key](session, registry.message_class(name)(**fields))

    def _locked(row) -> bool:
        return int(row["level"]) < cfg.function_unlock(FUNCTION_HELPER)

    # --- stored configs and the log -----------------------------------------
    def _config(pid: int, type_: int) -> list[float]:
        row = conn.execute(
            "SELECT data FROM helper_configs WHERE player_id = ? AND type = ?",
            (pid, type_),
        ).fetchone()
        data = list(json.loads(row["data"])) if row else []
        return data + [0.0] * max(0, CONFIG_LENGTH[type_] - len(data))

    def _write_log(pid: int, type_: int, data, prizes) -> None:
        conn.execute(
            "INSERT INTO helper_logs (player_id, type, data, prizes, date)"
            " VALUES (?, ?, ?, ?, ?)",
            (pid, type_, json.dumps([float(v) for v in data]), json.dumps(prizes),
             int(now_of())),
        )
        conn.commit()

    # --- angel trials ---------------------------------------------------------
    def _angel_view(row) -> dict:
        pid = int(row["id"])
        state = angeltrial.load_state(conn, cfg, pid, now_of())
        top = angeltrial.top_level(cfg)
        cleared = min(int(state["crash_level"]), top)
        history = cleared + 1 if cleared > 0 else 0
        cur = int(state["level"]) if state["opened"] else 1
        raw = cfg.vip_value(VIP_ANGEL_RATE, int(row["vip"]))
        if raw in (None, ""):
            raise KeyError(f"vip_info has no value for {VIP_ANGEL_RATE} at VIP {row['vip']}")
        rate = float(raw)
        crash = int(history * rate)
        max_cost = climb_price(cfg, history, max(cur, crash), top) if cur < history else 0

        def treasures(stop: int) -> int:
            return sum(
                1 for floor in range(cur, min(stop, top + 1))
                if int(cfg.angeltrials_level(floor)["event"]) == angeltrial.EVENT_TREASURE
            )

        return {
            "state": state, "top": top, "history": history, "cur": cur, "rate": rate,
            "crash": crash, "max_cost": max_cost,
            "cur_boxes": treasures(crash), "max_boxes": treasures(history),
        }

    def _angel_real(row) -> list[float]:
        v = _angel_view(row)
        return [STATUS_OK, v["cur"], v["history"], v["crash"], v["rate"], v["max_cost"],
                v["cur_boxes"], v["max_boxes"]]

    def _exec_angel(session: Session, row) -> None:
        pid = int(row["id"])
        conf = [int(x) for x in _config(pid, TYPE_ANGEL)]
        level_max, attack, defend, boxes = conf[1], conf[2], conf[3], conf[4]
        v = _angel_view(row)
        if v["history"] == 0:
            log.warning("5_2773 angel trials for player %d: no floor on record, "
                        "condition 1 (do it by hand first); nothing run", pid)
            return
        target = v["history"] if level_max == 1 else v["crash"]
        cur = v["cur"]
        if target <= cur:
            log.warning("5_2773 angel trials for player %d refused %d: floor %d, "
                        "target %d", pid, STATUS_ANGEL_TOP, cur, target)
            _write_log(pid, TYPE_ANGEL, [STATUS_ANGEL_TOP] + [0] * (ANGEL_LOG_LENGTH - 1), [])
            return
        price = v["max_cost"] if level_max == 1 else 0
        if int(row["diamond"]) < price:
            log.warning("5_2773 angel trials for player %d refused %d: the climb "
                        "costs %d diamonds, has %d", pid, STATUS_NO_DIAMOND, price,
                        int(row["diamond"]))
            _write_log(pid, TYPE_ANGEL, [STATUS_NO_DIAMOND] + [0] * (ANGEL_LOG_LENGTH - 1), [])
            return
        if price:
            db.spend(conn, pid, diamond=price)
            notify.player_changed(registry, session, {"diamond": int(_row(pid)["diamond"])})
        if not v["state"]["opened"]:
            _call(angel_h, (8, 2503), session, "StartAngeltrialsReq")
        buffs = {int(b["id"]): b for b in cfg.angeltrials_buffs()}
        wanted = (ATTACK_EFFECTS if attack else ()) + (DEFENCE_EFFECTS if defend else ())
        prizes: list[list[int]] = []
        bought = treasure_floors = 0
        opens_each = None            # extra opens made on every treasure floor so far
        attack_rate = defence_rate = 0.0
        floor = cur
        while floor < target:
            event = int(cfg.angeltrials_level(floor)["event"])
            if event == angeltrial.EVENT_FIGHT:
                res = _call(angel_h, (8, 2527), session, "AngeltrialsCrashLevelReq")
                if int(res.newLevel) <= floor:
                    log.warning("5_2773 angel trials for player %d: fast clear of "
                                "floor %d refused, climb stops", pid, floor)
                    break
            else:
                res = _call(angel_h, (8, 2505), session, "TriggerAngeltrialsEventReq",
                            level=floor, event=event)
                if int(res.status) != STATUS_OK:
                    log.warning("5_2773 angel trials for player %d: floor %d event "
                                "%d refused %d, climb stops", pid, floor, event,
                                int(res.status))
                    break
                if event == angeltrial.EVENT_TREASURE:
                    treasure_floors += 1
                    prizes += _triples(res.eventResult.treasureEvent.prizes)
                    made = 0
                    if boxes > 0:
                        opened = _call(angel_h, (8, 2523), session,
                                       "AngeltrialsBuyTreasureReq", count=boxes)
                        # A shortfall answers no prizes: nothing was paid or opened.
                        if len(opened.prizes):
                            made = boxes
                        prizes += _triples(opened.prizes)
                    opens_each = made if opens_each is None else min(opens_each, made)
                    _call(angel_h, (8, 2525), session, "AngeltrialsEndBuyTreasureReq")
                else:
                    for index, buff_id in enumerate(res.eventResult.buffShopEvent.angeltrialsBuffs):
                        buff = buffs[int(buff_id)]
                        if int(buff["effect"]) not in wanted:
                            continue
                        stars = angeltrial.load_state(conn, cfg, pid, now_of())["stars"]
                        if stars < int(buff["cost_star"] or 0):
                            continue
                        got = _call(angel_h, (8, 2509), session, "AngeltrialsBuyBuffReq",
                                    index=index)
                        if int(got.angeltrialsBuff):
                            bought += 1
                            value = float(buff["effect_value"] or 0)
                            if int(buff["effect"]) in ATTACK_EFFECTS:
                                attack_rate += value
                            else:
                                defence_rate += value
                    _call(angel_h, (8, 2521), session, "AngeltrialsEndBuyBuffReq")
            state = angeltrial.load_state(conn, cfg, pid, now_of())
            if int(state["level"]) <= floor:
                log.warning("5_2773 angel trials for player %d: floor %d did not "
                            "advance, climb stops", pid, floor)
                break
            floor = int(state["level"])
        state = angeltrial.load_state(conn, cfg, pid, now_of())
        _write_log(pid, TYPE_ANGEL, [
            STATUS_OK, cur, int(state["level"]), int(state["points"]), bought,
            attack_rate, defence_rate, treasure_floors, opens_each or 0,
        ], prizes)
        log.info("5_2773 angel trials for player %d: floors %d -> %d for %d diamonds, "
                 "%d buff(s), %d treasure(s), prizes %s", pid, cur, int(state["level"]),
                 price, bought, treasure_floors, prizes)

    # --- gold trial -----------------------------------------------------------
    def _gold_state(row) -> tuple[int, int, int]:
        """(runs left today, damage per assistant run, gold per run)."""
        total = int(float(_var(cfg, goldtrial.TIMES_KEY)))
        today = datetime.fromtimestamp(now_of()).date().isoformat()
        used = int(row["gold_trails_times"]) if row["gold_trails_day"] == today else 0
        damage = int(int(row["gold_trails_top"]) * GOLD_DAMAGE_RATE)
        bands = [(int(r["damage"]), int(r["gold"])) for r in cfg.gold_trails_exchange()]
        gold = goldtrial.coin_by_damage(bands, damage)
        limit = cfg.gold_trails_limit(int(row["level"]))
        if limit is not None:
            gold = min(gold, int(limit["gold"]))
        return max(0, total - used), damage, gold

    def _gold_real(row) -> list[float]:
        left, damage, gold = _gold_state(row)
        return [STATUS_OK, damage, left, GOLD_DAMAGE_RATE, gold]

    def _exec_gold(session: Session, row) -> None:
        pid = int(row["id"])
        left, damage, _gold = _gold_state(row)
        if damage <= 0:
            log.warning("5_2773 gold trial for player %d: no manual run on record, "
                        "condition 1 (do it by hand first); nothing run", pid)
            return
        if left <= 0:
            log.warning("5_2773 gold trial for player %d: no run left today (%d), "
                        "condition 2; nothing run", pid, goldtrial.STATUS_NO_TRIES)
            return
        runs = gold = 0
        for _ in range(left):
            res = _call(gold_h, (5, 2215), session, "GoldTrailsResultReq",
                        damage=damage, auto=False)
            if int(res.status) != STATUS_OK:
                log.warning("5_2773 gold trial for player %d: run refused %d",
                            pid, int(res.status))
                break
            runs += 1
            gold += int(res.gold) + int(res.addition_gold)
        fresh = _row(pid)
        today = datetime.fromtimestamp(now_of()).date().isoformat()
        total = int(fresh["gold_trails_best"]) if fresh["gold_trails_day"] == today else 0
        flags = int(fresh["gold_trails_prize"]) if fresh["gold_trails_day"] == today else 0
        reached = any(
            total >= int(r["damage"]) and not flags & (1 << k)
            for k, r in enumerate(cfg.gold_trails_prizes())
        )
        if reached:
            ladder = _call(gold_h, (5, 2217), session, "GoldTrailsPrizeReq",
                           index=0, get_all=True)
            gold += sum(int(p.amount) for p in ladder.prizeEntries)
        prizes = [[item.CATEGORY_GOLD, 0, gold]] if gold else []
        _write_log(pid, TYPE_GOLD, [STATUS_OK, runs, runs * damage], prizes)
        log.info("5_2773 gold trial for player %d: %d run(s) at %d damage, %d gold "
                 "(ladder %s)", pid, runs, damage, gold, "claimed" if reached else "none")

    # --- hero trials ----------------------------------------------------------
    def _hero_left(session: Session) -> dict[int, int]:
        info = _call(hero_h, (5, 2331), session, "HerotrialsInfoReq")
        limit = int(info.maxTrialTimes)
        return {
            v: max(0, limit - int(getattr(info, f"{name}_trialTimes")))
            for v, name in herotrial.VOCATIONS.items()
        }

    def _hero_best(won: dict[int, int], weekday: int, vocation: int) -> int:
        """The highest stage entry won of that weekday and vocation, 0 for
        none (the rows run in difficulty order, AssistantData.lua:1156-1173)."""
        best = 0
        for entry in won:
            stage = cfg.herotrials_stage(entry)
            if stage is None:
                raise KeyError(f"hero_trial_clears holds unknown stage {entry}")
            if (int(stage["weekday"]), int(stage["vocation"])) == (weekday, vocation):
                best = max(best, entry)
        return best

    def _hero_real(session: Session, row) -> list[float]:
        left = _hero_left(session)
        times = [left[v] for _w, v in HERO_SLOTS]
        won = herotrial.cleared(conn, int(row["id"]))
        return [STATUS_OK] + times + [_hero_best(won, w, v) for w, v in HERO_SLOTS]

    def _exec_hero(session: Session, row) -> None:
        pid = int(row["id"])
        now = now_of()
        today = herotrial.weekday(now)
        conf = [int(x) for x in _config(pid, TYPE_HERO)]
        won = herotrial.cleared(conn, pid)
        data = [STATUS_OK] + [0] * (REAL_LENGTH[TYPE_HERO] - 1)
        prizes: list[list[int]] = []
        ran = False
        for slot, (weekday, vocation) in enumerate(HERO_SLOTS):
            if weekday != today:
                continue
            entry = conf[slot] or _hero_best(won, weekday, vocation)
            stage = cfg.herotrials_stage(entry) if entry else None
            if (stage is None or entry not in won
                    or (int(stage["weekday"]), int(stage["vocation"])) != (weekday, vocation)):
                log.warning("5_2773 hero trials for player %d: stage %d of weekday %d "
                            "vocation %d not won, condition 1 (do it by hand first); "
                            "nothing run", pid, entry, weekday, vocation)
                continue
            left = _hero_left(session)[vocation]
            if left <= 0:
                log.warning("5_2773 hero trials for player %d: vocation %d has no run "
                            "left (%d), condition 2; nothing run", pid, vocation,
                            herotrial.STATUS_NO_TIMES)
                continue
            ran = True
            runs = 0
            for _ in range(left):
                _call(hero_h, (5, 2333), session, "HerotrialsBattleReq", trialEntry=entry)
                res = _call(hero_h, (5, 2335), session, "HerotrialsBattleResultReq",
                            trialEntry=entry, star=won[entry], auto=True)
                if not res.success:
                    break
                runs += 1
                prizes += _triples(res.prizes)
            if not runs:
                # The one refusal a won stage of today can meet: the cooldown.
                name = herotrial.VOCATIONS[vocation]
                cooling = int(_row(pid)[f"herotrials_{name}_cd"]) > now
                status = herotrial.STATUS_COOLDOWN if cooling else STATUS_BAD_DATA
                log.warning("5_2773 hero trials for player %d stage %d refused %d",
                            pid, entry, status)
                data[0] = status
            data[1 + slot] = runs
            data[1 + len(HERO_SLOTS) + slot] = entry
        if not ran:
            return
        _write_log(pid, TYPE_HERO, data, prizes)
        log.info("5_2773 hero trials for player %d: %s, prizes %s", pid, data, prizes)

    # --- divine ruins ---------------------------------------------------------
    def _god_last_chapter(pid: int) -> int:
        last = 0
        for chapter in cfg.chapters_of_type(godtower.CHAPTER_GOD):
            if godtower.chapter_cleared(conn, cfg, pid, int(chapter["entry"])):
                last = int(chapter["entry"])
        return last

    def _god_sweeps(session: Session):
        return _call(god_h, (5, 2527), session, "GodQueryBuyChapterCleanReq")

    def _god_real(session: Session, row) -> list[float]:
        q = _god_sweeps(session)
        return [STATUS_OK, _god_last_chapter(int(row["id"])), int(q.clean_num), int(q.used)]

    def _exec_god(session: Session, row) -> None:
        pid = int(row["id"])
        conf = [int(x) for x in _config(pid, TYPE_GOD)]
        chapter, wanted = conf[0] or _god_last_chapter(pid), conf[1]
        gold_card, silver_card = bool(conf[2]), bool(conf[3])
        if not chapter or not godtower.chapter_cleared(conn, cfg, pid, chapter):
            log.warning("5_2773 divine ruins for player %d: chapter %d not cleared, "
                        "condition 1 (do it by hand first); nothing run", pid, chapter)
            return
        if wanted <= 0:
            log.warning("5_2773 divine ruins for player %d: 0 sweeps configured, "
                        "condition 3; nothing run", pid)
            return
        q = _god_sweeps(session)
        left = int(q.clean_max) - int(q.clean_num)
        if left <= 0:
            log.warning("5_2773 divine ruins for player %d: no sweep left (%d), "
                        "condition 2; nothing run", pid, godtower.STATUS_CLEAN_USED)
            return
        times = min(wanted, left)
        stages = cfg.stages_in_chapter(chapter)
        energy = times * sum(int(s["energy"] or 0) for s in stages)
        card = (godtower.var_int(cfg, "GOD_SILVER_CARD_COST") if silver_card else 0) + (
            godtower.var_int(cfg, "GOD_GOLD_CARD_COST") if gold_card else 0)
        diamond = times * len(stages) * card
        row = db.refresh_energy(conn, cfg, _row(pid), now=int(now_of()))
        why = None
        if int(row["energy"]) < energy:
            why = STATUS_NO_ENERGY, f"needs {energy} energy, has {row['energy']}"
        elif int(row["diamond"]) < diamond:
            why = STATUS_NO_DIAMOND, f"needs {diamond} diamonds, has {row['diamond']}"
        if why is None:
            res = _call(god_h, (5, 2525), session, "GodChapterCleanReq", chapter=chapter,
                        times=times, silver_card=silver_card, gold_card=gold_card)
            if int(_row(pid)["god_clean_used"]) != int(q.clean_num) + times:
                why = STATUS_BAD_DATA, "the sweep paid nothing"
        if why is not None:
            log.warning("5_2773 divine ruins for player %d chapter %d x%d refused %d: %s",
                        pid, chapter, times, *why)
            _write_log(pid, TYPE_GOD, [why[0], 0, chapter], [])
            return
        prizes = [
            p for target in (res.drops, res.silver_drops, res.gold_drops)
            for entry in target for p in _triples(entry.drop)
        ]
        _write_log(pid, TYPE_GOD, [STATUS_OK, times, chapter], prizes)
        log.info("5_2773 divine ruins for player %d: chapter %d swept x%d, prizes %s",
                 pid, chapter, times, prizes)

    # --- demon onslaught ------------------------------------------------------
    def _devil_times() -> int:
        return int(float(_var(cfg, "MAGIC_ARMY_DAY_TIMES")))

    def _devil_best(pid: int, chapter: int) -> int:
        """The stage entry of the highest passed difficulty, 0 for none."""
        state = mojun.state_of(conn, cfg, pid, chapter)
        for stage in cfg.stages_in_chapter(chapter):
            if int(stage["idx"]) == state:
                return int(stage["entry"])
        return 0

    def _devil_real(session: Session, row) -> list[float]:
        pid = int(row["id"])
        chapters = {int(c["idx"]): int(c["entry"])
                    for c in cfg.chapters_of_type(mojun.CHAPTER_MOJUN)}
        best = [_devil_best(pid, chapters[d]) if d in chapters else 0 for d in range(1, 8)]
        today = mojun.today_chapter(cfg, now_of())
        q = _call(mojun_h, (5, 2727), session, "MagicArmyQueryReq", entry=today)
        left = max(0, _devil_times() - int(q.battle_times))
        return [STATUS_OK] + best + [left]

    def _exec_devil(session: Session, row) -> None:
        pid = int(row["id"])
        now = now_of()
        day, chapter = mojun.client_day(now), mojun.today_chapter(cfg, now)
        q = _call(mojun_h, (5, 2727), session, "MagicArmyQueryReq", entry=chapter)
        state = int(q.state)
        conf = [int(x) for x in _config(pid, TYPE_DEVIL)]
        stage_entry = conf[day - 1] or _devil_best(pid, chapter)
        stage = cfg.stage(stage_entry) if stage_entry else None
        if (state == 0 or stage is None or int(stage["chapter"]) != chapter
                or int(stage["idx"]) > state):
            log.warning("5_2773 demon onslaught for player %d: stage %d of chapter %d "
                        "not passed (passed %d), condition 1 (do it by hand first); "
                        "nothing run", pid, stage_entry, chapter, state)
            return
        left = _devil_times() - int(q.battle_times)
        if left <= 0:
            log.warning("5_2773 demon onslaught for player %d: no run left (%d), "
                        "condition 2; nothing run", pid, mojun.STATUS_MAX_TIMES)
            return
        runs, prizes = 0, []
        for _ in range(left):
            start = _call(mojun_h, (5, 2729), session, "MagicArmyBattleStartReq",
                          level=stage_entry)
            if int(start.flag) != mojun.FLAG_OK:
                break
            end = _call(mojun_h, (5, 2731), session, "MagicArmyBattleEndReq",
                        level=stage_entry, group=1, result=1)
            if int(end.result) != 1:
                break
            runs += 1
            prizes += _triples(end.drop)
        _write_log(pid, TYPE_DEVIL, [STATUS_OK, runs, stage_entry], prizes)
        log.info("5_2773 demon onslaught for player %d: stage %d x%d, prizes %s",
                 pid, stage_entry, runs, prizes)

    # --- the four requests ----------------------------------------------------
    def query(session: Session, req):
        res = registry.message_class("HelperQueryRes")()
        row = _player(session)
        if row is None:
            log.warning("5_2769 before any character exists")
            fill_required(res)
            return res
        pid = int(row["id"])
        types = [int(t) for t in req.types if int(t) in TYPES]
        locked = _locked(row)
        if locked:
            log.warning("5_2769 player %d level %d < %d (%d); HelperQueryRes has no "
                        "status, every real carries it", pid, int(row["level"]),
                        cfg.function_unlock(FUNCTION_HELPER), STATUS_LEVEL)
        for type_ in types:
            res.configs.add(type=type_).data.extend(_config(pid, type_))
            if locked:
                data = [STATUS_LEVEL] + [0] * (REAL_LENGTH[type_] - 1)
            elif type_ == TYPE_ANGEL:
                data = _angel_real(row)
            elif type_ == TYPE_GOLD:
                data = _gold_real(row)
            elif type_ == TYPE_HERO:
                data = _hero_real(session, row)
            elif type_ == TYPE_GOD:
                data = _god_real(session, row)
            else:
                data = _devil_real(session, row)
            res.reals.add(type=type_).data.extend(float(v) for v in data)
        fill_required(res)
        log.info("5_2769 player %d: types %s", pid, types)
        return res

    def save(session: Session, req):
        res = registry.message_class("HelperSaveConfigRes")()
        fill_required(res)
        row = _player(session)
        if row is None:
            log.warning("5_2771 before any character exists")
            return res
        pid = int(row["id"])
        if _locked(row):
            log.warning("5_2771 player %d refused %d: level %d", pid, STATUS_LEVEL,
                        int(row["level"]))
            return res
        for config in req.configs:
            type_ = int(config.type)
            if type_ not in TYPES:
                log.warning("5_2771 player %d: %d is not an assistant type, ignored",
                            pid, type_)
                continue
            conn.execute(
                "INSERT INTO helper_configs (player_id, type, data) VALUES (?, ?, ?)"
                " ON CONFLICT(player_id, type) DO UPDATE SET data = excluded.data",
                (pid, type_, json.dumps([float(v) for v in config.data])),
            )
        conn.commit()
        log.info("5_2771 player %d saved %s", pid, [int(c.type) for c in req.configs])
        return res

    def execute(session: Session, req):
        res = registry.message_class("HelperExecRes")()
        fill_required(res)
        row = _player(session)
        if row is None:
            log.warning("5_2773 before any character exists")
            return res
        pid = int(row["id"])
        if _locked(row):
            log.warning("5_2773 player %d refused %d: level %d", pid, STATUS_LEVEL,
                        int(row["level"]))
            return res
        runners = {TYPE_ANGEL: _exec_angel, TYPE_GOLD: _exec_gold, TYPE_HERO: _exec_hero,
                   TYPE_GOD: _exec_god, TYPE_DEVIL: _exec_devil}
        for type_ in (int(t) for t in req.types):
            if type_ not in runners:
                log.warning("5_2773 player %d: %d is not an assistant type, ignored",
                            pid, type_)
                continue
            runners[type_](session, _row(pid))
        return res

    def logs(session: Session, req):
        res = registry.message_class("HelperLogRes")()
        row = _player(session)
        if row is None:
            log.warning("5_2775 before any character exists")
            fill_required(res)
            return res
        for entry in conn.execute(
            "SELECT * FROM helper_logs WHERE player_id = ? ORDER BY date DESC, id DESC",
            (int(row["id"]),),
        ):
            out = res.logs.add(type=int(entry["type"]), date=int(entry["date"]))
            out.data.extend(float(v) for v in json.loads(entry["data"]))
            for category, refer, amount in json.loads(entry["prizes"]):
                out.prizes.add(category=int(category), refer=int(refer), amount=int(amount))
        fill_required(res)
        return res

    return {(5, 2769): query, (5, 2771): save, (5, 2773): execute, (5, 2775): logs}
