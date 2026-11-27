"""Hero awakening: 5_2641 AwakenLevelUpReq (plan B2 Wave 4, task B4).

What the client reads (the spec; paths under .stock/assets/scripts/app/game):

- The tab is gated by function 70000 AWAKE_TYPE ("这里只是为了获取开启等级",
  type/FunctionType.lua:22), unlock_level 64, checked against the player
  level when tab 4 is picked (view/ui/RoleUI.lua:364-376, f00379). A hero
  whose hero_info.awaken_enable is 0 gets a grey tab and f00381
  (RoleUI.lua:259-266, 487-503); 64 heroes are enabled, all of them
  awaken_info nodes.
- awaken_info: 73 nodes x idx 0..35 (6 levels x 6 stars), every column TEXT
  (Config.awaken_step / awaken_by_entry cast them).
- RoleData:getNextAwakeIfoById(awaken, hero) (model/RoleData.lua:1967-2015):
  ClientHero.awaken is the awaken_info.entry reached. awaken 0 is
  "初级 1级0星" (:1980): the current row is idx 0, the next idx 1. Otherwise
  the current row is awaken_by_entry(awaken) and the next is (node, idx + 1);
  no next row is isBestAwake (:1978), the top (idx 35).
- RoleData:getAwakeNeedData(data, hero) (:2019-2056), called with the
  CURRENT row (RoleAwakeView.lua:317, 380): item0..3 with amounts in
  amout0..3 (sic, :2028) must all be owned (:2036-2038), and unlock_level /
  unlock_quality / unlock_star of the current row must not exceed the hero's
  level / quality / star (:2041-2049). Hero 100000 idx 0: level 71,
  quality 40, star 3, 1700 x30 + 3000000/3000010/3000020 x20; so the first
  step needs hero level 71 although the function opens at 64.
- The gold shown is the NEXT row's `cost` (RoleAwakeView.lua:345-350); the
  button does not test it (isCanUp is conditions + items only, :145,
  :317-327). The server charges exactly what the panel shows: the current
  row's items and the next row's cost.
- The button sends 5_2641 {hero = entry} only when isCanUp (RoleAwakeView.
  lua:145-146). 5_2642 AwakenLevelUpRes is EMPTY: the client applies nothing
  itself; its listener reads hero.awaken again to play the level-change
  effect and floats f00386 觉醒成功 (:177-214). So the hero notify must reach
  the client BEFORE the Res (session.reply_last).
- ClientHero:updateByFields copies `spell4` into spells[5] (Lua 1-based, the
  awaken skill), `model` and `awaken` (model/roleData/ClientHero.lua:348-350,
  381-387). `model` is an awaken_model_info.entry, 0 = the original look
  (ClientHero.lua:28). A full scan of awaken_info: the first spell is at idx 6
  (hero 100000: 1004000, then 1004001 at 12 ... 1004005 at 35), the first
  model at idx 18 (1000001); no row has a model at idx 6.
- Each row holds the TOTAL stats of that step ("一条数值就是总数值",
  RoleData.lua:2058; the panel subtracts the previous row to show the gain,
  :2070-2176). Columns max_hp, power, defence, magic, magic_defense (sic),
  agility, hit_base, duck_base, crit_base, crit_damage_base, tenacity_base,
  resistance_base, block_base, hp_recovery, rage_recovery. bonus() is the
  current row; idx 0 is all zeros.

Status: AwakenLevelUpRes has no `status` field, so a refusal changes
nothing, logs a WARNING with the code and answers the empty Res. The client
never sends a refused request (its own pre-checks above) except for gold.

Status codes (language.db): 327937 金币不足, 327941 英雄不存在,
327957 未满足此玩法的等级, 338015 达到觉醒最大等级, 338016 英雄星级不够,
338017 英雄品质不够, 338018 英雄等级不够, 338019 道具不够,
338037 该英雄觉醒没有开启.
"""

from __future__ import annotations

import logging
import sqlite3

from server import db
from server.config import Config
from server.modules import hero as hero_mod
from server.modules import notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.awaken")

FUNCTION = 70000                     # AWAKE_TYPE (FunctionType.lua:22)
ITEM_SLOTS = 4                       # item0..3 / amout0..3 (RoleData.lua:2025-2029)

STATUS_NOT_ENOUGH_GOLD = 327937      # 金币不足
STATUS_NO_HERO = 327941              # 英雄不存在
STATUS_FUNCTION_LOCKED = 327957      # 未满足此玩法的等级
STATUS_TOP = 338015                  # 达到觉醒最大等级
STATUS_STAR = 338016                 # 英雄星级不够
STATUS_QUALITY = 338017              # 英雄品质不够
STATUS_LEVEL = 338018                # 英雄等级不够
STATUS_ITEMS = 338019                # 道具不够
STATUS_NOT_ENABLED = 338037          # 该英雄觉醒没有开启

# awaken_info stat column -> ClientHeroUnit field (the one rename is
# magic_defense -> magic_defence, RoleData.lua:2109-2113).
STAT_COLUMNS = {
    "max_hp": "max_hp", "power": "power", "defence": "defence", "magic": "magic",
    "magic_defense": "magic_defence", "agility": "agility",
    "hit_base": "hit_base", "duck_base": "duck_base", "crit_base": "crit_base",
    "crit_damage_base": "crit_damage_base", "tenacity_base": "tenacity_base",
    "resistance_base": "resistance_base", "block_base": "block_base",
    "hp_recovery": "hp_recovery", "rage_recovery": "rage_recovery",
}


def current_step(cfg: Config, hero_row) -> dict:
    """The current awaken_info row: idx 0 for awaken 0 (RoleData.lua:1980)."""
    entry = int(hero_row["awaken"])
    if not entry:
        return cfg.awaken_step(int(hero_row["entry"]), 0)
    return cfg.awaken_by_entry(entry)


def bonus(conn: sqlite3.Connection, cfg: Config, hero_row) -> dict[str, float]:
    """The current row's stat columns, which are already cumulative
    (RoleData.lua:2058). awaken 0 is idx 0, all zeros: nothing."""
    if not int(hero_row["awaken"]):
        return {}
    row = cfg.awaken_by_entry(int(hero_row["awaken"]))
    out: dict[str, float] = {}
    for column, field in STAT_COLUMNS.items():
        if column not in row:
            raise KeyError(f"awaken_info has no column {column}")
        value = float(row[column] or 0)
        if value:
            out[field] = value
    return out


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:
    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _hero(pid: int, entry: int):
        return conn.execute(
            "SELECT * FROM heroes WHERE player_id = ? AND entry = ? ORDER BY id",
            (pid, int(entry)),
        ).fetchone()

    def _res():
        res = registry.message_class("AwakenLevelUpRes")()
        fill_required(res)
        return res

    def _refused(status: int, why: str):
        log.warning("AwakenLevelUpRes would refuse %d (no status field): %s", status, why)
        return _res()

    def level_up(session: Session, req):
        player = _player(session)
        row = None if player is None else _hero(int(player["id"]), req.hero)
        if row is None:
            return _refused(STATUS_NO_HERO, f"hero {req.hero}")
        pid = int(player["id"])
        entry = int(row["entry"])
        unlock = cfg.function_unlock(FUNCTION)
        if int(player["level"]) < unlock:
            return _refused(
                STATUS_FUNCTION_LOCKED, f"player level {player['level']} < {unlock}"
            )
        info = cfg.hero(entry)
        if info is None:
            raise KeyError(f"hero_info has no row for hero {entry}")
        if not int(info["awaken_enable"] or 0):
            return _refused(STATUS_NOT_ENABLED, f"hero {entry} awaken_enable 0")
        cur = current_step(cfg, row)
        if int(cur["node"]) != entry:
            raise KeyError(f"hero {entry} stores awaken {row['awaken']} of node {cur['node']}")
        try:
            nxt = cfg.awaken_step(entry, int(cur["idx"]) + 1)
        except KeyError:
            # No next row is the client's isBestAwake (RoleData.lua:1978).
            return _refused(STATUS_TOP, f"hero {entry} at idx {cur['idx']}")
        if int(cur["unlock_level"]) > int(row["level"]):
            return _refused(
                STATUS_LEVEL, f"hero {entry} level {row['level']} < {cur['unlock_level']}"
            )
        if int(cur["unlock_quality"]) > int(row["quality"]):
            return _refused(
                STATUS_QUALITY,
                f"hero {entry} quality {row['quality']} < {cur['unlock_quality']}",
            )
        if int(cur["unlock_star"]) > int(row["star"]):
            return _refused(
                STATUS_STAR, f"hero {entry} star {row['star']} < {cur['unlock_star']}"
            )
        costs: dict[int, int] = {}
        for i in range(ITEM_SLOTS):
            item, amount = int(cur[f"item{i}"] or 0), int(cur[f"amout{i}"] or 0)
            if item and amount:
                costs[item] = costs.get(item, 0) + amount
        bag = {int(r["entry"]): int(r["amount"]) for r in db.items_of(conn, pid)}
        short = {e: n for e, n in costs.items() if bag.get(e, 0) < n}
        if short:
            return _refused(STATUS_ITEMS, f"hero {entry} idx {cur['idx']} needs {short}")
        gold = int(nxt["cost"] or 0)
        if int(player["gold"]) < gold:
            return _refused(STATUS_NOT_ENOUGH_GOLD, f"{gold} gold, have {player['gold']}")
        # Everything checked: write.
        pairs = [(e, db.take_item(conn, pid, e, n)) for e, n in costs.items()]
        db.spend(conn, pid, gold=gold)
        conn.execute(
            "UPDATE heroes SET awaken = ? WHERE id = ?", (int(nxt["entry"]), int(row["id"]))
        )
        conn.commit()
        new_row = conn.execute(
            "SELECT * FROM heroes WHERE id = ?", (int(row["id"]),)
        ).fetchone()
        fields = hero_mod.hero_notify_fields_with_runes(
            registry, cfg, new_row, hero_mod.runes_of(conn, new_row), conn=conn
        )
        fields["awaken"] = int(nxt["entry"])
        if int(nxt["model"] or 0):
            fields["model"] = int(nxt["model"])
        if int(nxt["spell"] or 0):
            fields["spell4"] = int(nxt["spell"])
        notify.items_changed(registry, session, pairs)
        gold_now = int(conn.execute(
            "SELECT gold FROM players WHERE id = ?", (pid,)
        ).fetchone()["gold"])
        notify.player_changed(registry, session, {"gold": gold_now})
        notify.hero_changed(registry, session, entry, fields)
        # The 5_2642 listener reads hero.awaken (RoleAwakeView.lua:183).
        session.reply_last = True
        log.info(
            "hero %d of player %d awakened to idx %d (%d) for %s and %d gold",
            entry, pid, nxt["idx"], nxt["entry"], costs, gold,
        )
        return _res()

    return {(5, 2641): level_up}
