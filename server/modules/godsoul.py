"""Divine soul (神魂, function 90240, level 62), plan B2 Wave 4, task B2.

What the client reads (step 1; paths under .stock/assets/scripts/app/game/):

- 5_2861 QueryPrayGodSoulReq {} is sent by the function opener
  (type/FunctionType.lua:1345-1346). Of the Res the client keeps
  last_pray_id, exp_pool and every god_soul with entry > 0
  (view/ui/heroSoul/HeroSoulData.lua:33-44); entries/ability are read by no
  Lua (HeroSoulData.lua:46-52, commented out).
- A soul has no id on the wire: ClientGodSoul {entry, experience, level, hero,
  position} (allProtos.proto:8091-8103). The client finds its own copy by
  those fields (HeroSoulData.lua:509-526, 552-573, 590-619), so the server does
  the same, oldest row first.
- Every god_soul_id in a Res is a god_soul_info.entry: addSoulInfo stores it as
  a new level-1 bag soul (HeroSoulData.lua:488-495).
- The bag is the unequipped souls (getTotalUnEquipSoulNum, HeroSoulData.lua:
  621-629) against GOD_SOUL_AMOUNT_LIMIT (HeroSoulData.lua:58, 632-638).
- A tower's price is pray_god_soul.need_gold of last_pray_id; 0 for an unknown
  id (getPrayCost, HeroSoulData.lua:372-384), so a stored 0 is answered as 1.
- 5_2863 PrayOnceReq {}: the button checks the bag is not full and
  need_gold < gold (HeroPrayPanel.lua:351-363, HeroSoulData.lua:400-408).
  Res {last_pray_id, god_soul_id, gold}: the soul drops from the tower prayed
  at, then the panel moves to last_pray_id; gold is only floated
  (HeroSoulCtrl.lua:425-445, 600-620), so the server pushes the balance.
- Auto-pray is client-driven: every 0.5 s one 5_2865 {gold = the remaining
  budget, soul_type[], times} while budget >= need_gold and the bag is not
  full; the client lowers its budget itself (HeroSoulCtrl.lua:219-229,
  365-413). Res {last_pray_id, experience, god_soul_id, get_gold}; experience
  is added to exp_pool; last_pray_id > 10 makes the client stop the timer
  (HeroSoulCtrl.lua:524-545), which a refused step uses (STOP_PRAY_ID).
  soul_type[] are the colours 1-4 ticked "分解为经验" (HeroSoulMulPray.lua:
  98-152, h19038).
- 5_2867 PrayStopReq {} -> {last_pray_id, experience}: the client re-selects
  the tower (HeroSoulCtrl.lua:236-243, 552-561).
- 5_2881 PrayMoreTimesStopReq {gold, soul_type[]} "settle all" sends the
  remaining budget (HeroSoulCtrl.lua:258-269); Res {last_pray_id, experience,
  god_soul_id[], get_gold} adds every soul and the experience
  (HeroSoulCtrl.lua:570-596).
- 5_2869 GodSoulCallUpReq {times 1|2} costs GOD_SOUL_CALL_UP_COUPON_COST /
  _TENTH_COST of item GOD_SOUL_CALL_UP_COUPON_ID; the diamond price is
  switched off ("屏蔽直接拿钻石抽取", HeroSoulData.lua:413-451). The button
  checks the bag is not full and is grey from tower 4 up (HeroPrayPanel.lua:
  91-95, 256-271). Res {god_soul_id[], pray_id[]}: with no pray_id the client
  only moves to tower 4 ("肯定停留在橙色的塔"); otherwise it adds the souls
  pair by pair and stays on the last pray_id (HeroSoulCtrl.lua:469-495,
  HeroPrayPanel.lua:166-194). So times 1 answers empty lists and moves to
  GOD_SOUL_CALL_UP_START_PRAY_ID; times 2 prays ten times.

O-W4-11 default (the Lua reads none of pray_god_soul's rates): a pray at tower
T pays need_gold, rolls one "type|p" of get_soul_type_rate0..2 (the rest of
the mass: no soul, get_gold_amout gold), the soul is one god_soul_info row of
that type_id picked uniformly, then T moves to T+1 with advance_rate, stays
with stay_rate, else falls back to tower 1. Each of the ten call-up prays
picks tower 4 with its soul_call_up_rate, else tower 5, and rolls there. A
soul whose type_id is listed in soul_type[] becomes its level-1
exchange_experience in the pool. No pool cap.

None of these Res has a `status` field, so a refusal changes nothing, logs a
WARNING with the code and answers the current state.
"""

from __future__ import annotations

import logging
import random
import sqlite3

from server import db
from server.config import Config
from server.modules import notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.godsoul")

FUNCTION_GOD_SOUL = 90240        # 神魂 (functions.db function, unlock_level 62)
TOWERS = 5                       # pray_god_soul ids 1..5
STOP_PRAY_ID = 11                # > 10 stops the client's auto-pray (HeroSoulCtrl.lua:528)

STATUS_NO_GOLD = 327937          # language.db 金币不足
STATUS_NO_ITEM = 327942          # language.db 没有足够道具
STATUS_LEVEL = 327957            # language.db 未满足此玩法的等级
STATUS_BUDGET = 338149           # language.db 神魂多次祈福请求的金币不足
STATUS_BAG_FULL = 338150         # language.db 玩家背包中的神魂数量已经达到极限

_default_rng = random.SystemRandom()


def _var_int(cfg: Config, key: str) -> int:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables has no {key}")
    return int(raw)


def _souls_of_type(cfg: Config, type_id: int) -> list[sqlite3.Row]:
    """The god_soul_info rows of one colour (8 per type, full scan)."""
    rows = list(cfg.conn("god_soul_info").execute(
        "SELECT * FROM god_soul_info WHERE type_id = ? ORDER BY entry", (int(type_id),)
    ))
    if not rows:
        raise KeyError(f"god_soul_info has no row of type_id {type_id}")
    return rows


def _rates(text) -> tuple[int, float] | None:
    """'type|p' of get_soul_type_rate0..2; '0' is no entry."""
    text = str(text or "0")
    if text == "0":
        return None
    kind, p = text.split("|")
    return int(kind), float(p)


def roll_soul(cfg: Config, tower: int, rng: random.Random) -> tuple[int, int]:
    """(god_soul_info.entry or 0, gold) of one pray at `tower` (O-W4-11)."""
    row = cfg.pray_tower(tower)
    r, acc = rng.random(), 0.0
    for i in range(3):
        pair = _rates(row[f"get_soul_type_rate{i}"])
        if pair is None:
            continue
        acc += pair[1]
        if r < acc:
            souls = _souls_of_type(cfg, pair[0])
            return int(souls[rng.randrange(len(souls))]["entry"]), 0
    return 0, int(row["get_gold_amout"] or 0)


def move_tower(cfg: Config, tower: int, rng: random.Random) -> int:
    row = cfg.pray_tower(tower)
    r = rng.random()
    advance, stay = float(row["advance_rate"] or 0), float(row["stay_rate"] or 0)
    if r < advance:
        return min(tower + 1, TOWERS)
    if r < advance + stay:
        return tower
    return 1


def _build_soul(registry: Registry, row) -> object:
    return registry.message_class("ClientGodSoul")(
        entry=int(row["entry"]), experience=int(row["exp"]), level=int(row["level"]),
        hero=int(row["hero"]), position=int(row["position"]),
    )


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    rand = rng or _default_rng

    def _row(pid: int) -> sqlite3.Row:
        return conn.execute("SELECT * FROM players WHERE id = ?", (int(pid),)).fetchone()

    def _player(session: Session):
        if session.player_id is not None:
            return _row(session.player_id)
        return db.find_player(conn, settings.username)

    def _warn(what: str, status: int, why: str) -> None:
        log.warning("%s would refuse %d (no status field): %s", what, status, why)

    def _res(name: str, **fields):
        res = registry.message_class(name)(**fields)
        fill_required(res)
        return res

    def _locked(player) -> bool:
        return int(player["level"]) < cfg.function_unlock(FUNCTION_GOD_SOUL)

    def _tower(player) -> int:
        tower = int(player["last_pray_id"])
        return tower if 1 <= tower <= TOWERS else 1

    def _bag(pid: int) -> int:
        return int(conn.execute(
            "SELECT COUNT(*) FROM god_souls WHERE player_id = ? AND hero = 0", (pid,)
        ).fetchone()[0])

    def _bag_full(pid: int) -> bool:
        return _bag(pid) >= _var_int(cfg, "GOD_SOUL_AMOUNT_LIMIT")

    def _pray(pid: int, tower: int, listed: set[int]) -> tuple[int, int, int, int]:
        """One paid pray: (new tower, soul entry kept or 0, pool exp, gold won).
        The caller has checked gold and bag."""
        cost = int(cfg.pray_tower(tower)["need_gold"])
        entry, gold = roll_soul(cfg, tower, rand)
        new_tower = move_tower(cfg, tower, rand)
        db.spend(conn, pid, gold=cost)
        exp = 0
        if entry and int(cfg.god_soul(entry)["type_id"]) in listed:
            exp = int(cfg.god_soul_level(int(cfg.god_soul(entry)["type_id"]), 1)
                      ["exchange_experience"])
            entry = 0
        if entry:
            db.add_god_soul(conn, pid, entry)
        conn.execute(
            "UPDATE players SET gold = gold + ?, god_soul_pool = god_soul_pool + ?,"
            " last_pray_id = ? WHERE id = ?", (gold, exp, new_tower, pid),
        )
        conn.commit()
        log.info("player %d prayed at tower %d for %d gold: soul %d, exp %d, gold %d -> %d",
                 pid, tower, cost, entry, exp, gold, new_tower)
        return new_tower, entry, exp, gold

    def _gold_changed(session: Session, pid: int) -> None:
        notify.player_changed(registry, session, {"gold": int(_row(pid)["gold"])})

    def _pray_refusal(name: str, player, budget: int | None) -> int | None:
        """The code a pray at the player's tower is refused with, or None."""
        pid, tower = int(player["id"]), _tower(player)
        cost = int(cfg.pray_tower(tower)["need_gold"])
        if _locked(player):
            _warn(name, STATUS_LEVEL, f"player level {player['level']}")
            return STATUS_LEVEL
        if budget is not None and budget < cost:
            _warn(name, STATUS_BUDGET, f"budget {budget} < tower {tower} cost {cost}")
            return STATUS_BUDGET
        if int(player["gold"]) < cost:
            _warn(name, STATUS_NO_GOLD, f"gold {player['gold']} < tower {tower} cost {cost}")
            return STATUS_NO_GOLD
        if _bag_full(pid):
            _warn(name, STATUS_BAG_FULL, f"{_bag(pid)} souls in the bag")
            return STATUS_BAG_FULL
        return None

    # 5_2861 QueryPrayGodSoulReq {} -> {last_pray_id, god_soul[], exp_pool}
    def query(session: Session, req):
        player = _player(session)
        res = registry.message_class("QueryPrayGodSoulRes")()
        if _locked(player):
            _warn("5_2861 QueryPrayGodSoulRes", STATUS_LEVEL, f"player level {player['level']}")
            fill_required(res)
            return res
        pid = int(player["id"])
        res.last_pray_id = _tower(player)
        res.exp_pool = int(player["god_soul_pool"])
        for row in conn.execute(
            "SELECT * FROM god_souls WHERE player_id = ? ORDER BY id", (pid,)
        ):
            res.god_soul.add().CopyFrom(_build_soul(registry, row))
        fill_required(res)
        return res

    # 5_2863 PrayOnceReq {} -> {last_pray_id, god_soul_id, gold}
    def pray_once(session: Session, req):
        player = _player(session)
        pid = int(player["id"])
        if _pray_refusal("5_2863 PrayOnceRes", player, None) is not None:
            return _res("PrayOnceRes", last_pray_id=_tower(player))
        tower, entry, _, gold = _pray(pid, _tower(player), set())
        _gold_changed(session, pid)
        return _res("PrayOnceRes", last_pray_id=tower, god_soul_id=entry, gold=gold)

    # 5_2865 PrayMoreTimesReq {gold, soul_type[], times}
    #   -> {last_pray_id, experience, god_soul_id, get_gold}
    def pray_step(session: Session, req):
        player = _player(session)
        pid = int(player["id"])
        if _pray_refusal("5_2865 PrayMoreTimesRes", player, int(req.gold)) is not None:
            return _res("PrayMoreTimesRes", last_pray_id=STOP_PRAY_ID)
        tower, entry, exp, gold = _pray(pid, _tower(player), {int(t) for t in req.soul_type})
        _gold_changed(session, pid)
        return _res("PrayMoreTimesRes", last_pray_id=tower, experience=exp,
                    god_soul_id=entry, get_gold=gold)

    # 5_2867 PrayStopReq {} -> {last_pray_id, experience}
    def pray_stop(session: Session, req):
        return _res("PrayStopRes", last_pray_id=_tower(_player(session)), experience=0)

    # 5_2881 PrayMoreTimesStopReq {gold, soul_type[]}
    #   -> {last_pray_id, experience, god_soul_id[], get_gold}
    def pray_settle(session: Session, req):
        player = _player(session)
        pid, budget = int(player["id"]), int(req.gold)
        listed = {int(t) for t in req.soul_type}
        res = registry.message_class("PrayMoreTimesStopRes")()
        exp_total = gold_total = prays = 0
        name = "5_2881 PrayMoreTimesStopRes"
        while _pray_refusal(name, player, budget) is None:
            budget -= int(cfg.pray_tower(_tower(player))["need_gold"])
            _, entry, exp, gold = _pray(pid, _tower(player), listed)
            prays += 1
            exp_total += exp
            gold_total += gold
            if entry:
                res.god_soul_id.append(entry)
            player = _row(pid)
        res.last_pray_id = _tower(player)
        res.experience = exp_total
        res.get_gold = gold_total
        if prays:
            _gold_changed(session, pid)
        log.info("player %d settled %d prays: %d souls, %d exp, %d gold",
                 pid, prays, len(res.god_soul_id), exp_total, gold_total)
        fill_required(res)
        return res

    # 5_2869 GodSoulCallUpReq {times 1|2} -> {god_soul_id[], pray_id[]}
    def call_up(session: Session, req):
        player = _player(session)
        pid, times = int(player["id"]), int(req.times)
        name = "5_2869 GodSoulCallUpRes"
        res = registry.message_class("GodSoulCallUpRes")()
        fill_required(res)
        coupon = _var_int(cfg, "GOD_SOUL_CALL_UP_COUPON_ID")
        if times not in (1, 2):
            _warn(name, STATUS_NO_ITEM, f"times {times}")
            return res
        cost = _var_int(cfg, "GOD_SOUL_CALL_UP_COUPON_COST" if times == 1
                        else "GOD_SOUL_CALL_UP_COUPON_TENTH_COST")
        have = conn.execute(
            "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, coupon)
        ).fetchone()
        have = int(have["amount"]) if have else 0
        if _locked(player):
            _warn(name, STATUS_LEVEL, f"player level {player['level']}")
            return res
        if have < cost:
            _warn(name, STATUS_NO_ITEM, f"{have} of item {coupon}, needs {cost}")
            return res
        if _bag_full(pid):
            _warn(name, STATUS_BAG_FULL, f"{_bag(pid)} souls in the bag")
            return res
        left = db.take_item(conn, pid, coupon, cost)
        start = _var_int(cfg, "GOD_SOUL_CALL_UP_START_PRAY_ID")
        tower = start
        if times == 2:
            for _ in range(10):
                rate = float(cfg.pray_tower(start)["soul_call_up_rate"] or 0)
                tower = start if rand.random() < rate else start + 1
                entry, gold = roll_soul(cfg, tower, rand)
                if entry:
                    db.add_god_soul(conn, pid, entry)
                    res.god_soul_id.append(entry)
                    res.pray_id.append(tower)
                elif gold:
                    conn.execute("UPDATE players SET gold = gold + ? WHERE id = ?", (gold, pid))
        conn.execute("UPDATE players SET last_pray_id = ? WHERE id = ?", (tower, pid))
        conn.commit()
        notify.items_changed(registry, session, [(coupon, left)])
        log.info("player %d called up x%d for %d coupons: souls %s, tower %d",
                 pid, 1 if times == 1 else 10, cost, list(res.god_soul_id), tower)
        return res

    return {
        (5, 2861): query,
        (5, 2863): pray_once,
        (5, 2865): pray_step,
        (5, 2867): pray_stop,
        (5, 2869): call_up,
        (5, 2881): pray_settle,
    }
