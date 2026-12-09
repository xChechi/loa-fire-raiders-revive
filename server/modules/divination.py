"""Mystic divination: tavern card 3, gacha_info 3000000 (plan B2 Wave 19 B3).

Pure functions on the stock tables, no writes and no handlers; gacha.py calls
them from 5_2121 (todays, week) and 5_2123 {gacha = 3000000} (the draw).

The client:
- the card's back shows GachaInfoRes.todays[1..3] and .week as hero boxes
  (tavern/fg/TavernCoins.lua:39-59, hero tip TipDrop.new(30, id)). Empty
  todays / week 0 is a LUA ERROR there (run 35a P2a: MMHeroItem.lua:223
  starPanel nil via addHeroCoins), so 5_2121 always sends three hero entry
  ids and one week hero entry id, at every VIP;
- the card is visible from VIP 7: DataManager:getTavernVip_Unlock loops vip1..12
  over vip_info 20010, finds no 1 and falls back to 7 (DataManager.lua:821-839);
- a draw is sent from getTavernVip_Function, the first VIP in 1..22 with vip_info
  20020 = 1, else 9 (DataManager.lua:841-859) = 21; below it the client pops
  z00518 and sends nothing (TavernFace.lua:239-245);
- one draw costs floor(gacha_info.cost / item_buy_info(98).rate) = 1 ticket 98
  (TavernFace.lua:212-237);
- a six-prize GachaRes plays six cards and lists all six with LUA ERROR 0
  (run 35a P2b), so no fallback is needed.

O-W19-3: the server refuses a draw below use_vip(cfg) (the client's computed
21) with 327951; no client patch.

O-W19-4, the pool reading (invented: the client only registers the tables,
SqlManager.lua:45-48, 231-234):
- daily heroes: slot k (1..3) rolls a star in gacha_day_soul group k by weight,
  then one hero uniformly from the hero_info.get_in_day_soul = 1 heroes of that
  star in entry order, distinct across the slots; seeded by the 05:00 day, so
  the heroes are stable for the day;
- week hero: the gacha_week_soul hero at idx ((monday.toordinal() - 1) // 7)
  % rows + 1, monday being vip.week_start_epoch's date; it turns Monday 05:00;
- a draw pays one row from each gacha_soul_drop group, in ascending group order,
  by weight, day_group ignored: type 20 the item, type 200 the soul stone of the
  slot hero todays[item_id-1] (hero_info.item), type 300 the slot hero
  todays[item_id-1] itself as a hero (x1); any other type raises.
"""

from __future__ import annotations

import random
from datetime import date

from server import db
from server.config import Config
from server.modules import drops, vip

GACHA = 3000000
TICKET = 98
RESET_HOUR = vip.RESET_HOUR
USE_ENTRY = 20020
USE_FALLBACK = 9  # DataManager.lua:858
USE_MAX_VIP = 22  # DataManager.lua:847, the loop's upper bound

SLOTS = 3  # O-W19-4: TavernCoins.lua:39-46 shows todays[1..3]
TYPE_ITEM = 20  # O-W19-4: the item itself
TYPE_SLOT_STONE = 200  # O-W19-4: the soul stone of todays[item_id-1]
TYPE_SLOT_HERO = 300  # O-W19-4: the hero todays[item_id-1], x1

CATEGORY_ITEM = 20
CATEGORY_HERO = 30


def use_vip(cfg: Config) -> int:
    """The VIP a draw is sent from, as getTavernVip_Function computes it."""
    for level in range(1, USE_MAX_VIP + 1):
        if cfg.vip_value(USE_ENTRY, level) == "1":
            return level
    return USE_FALLBACK


def _weighted(rng, rows, what: str):
    total = sum(max(0, int(r["weight"])) for r in rows)
    if total <= 0:
        raise KeyError(f"{what} has no weight")
    pick = rng.randrange(total)
    for row in rows:
        pick -= max(0, int(row["weight"]))
        if pick < 0:
            return row
    raise AssertionError("unreachable")


def todays(cfg: Config, now: float) -> list[int]:
    """The three daily hero entries (O-W19-4); stable from 05:00 to 05:00."""
    rng = random.Random(f"divination:{db.day_key(RESET_HOUR, now)}")
    slots: dict[int, list] = {}
    for r in cfg.conn("gacha_day_soul").execute(
        "SELECT * FROM gacha_day_soul ORDER BY `group`, id"
    ):
        slots.setdefault(int(r["group"]), []).append(r)
    if len(slots) != SLOTS:
        raise KeyError(f"gacha_day_soul has {len(slots)} groups, need {SLOTS}")
    heroes = cfg.conn("hero_info").execute(
        "SELECT entry, star FROM hero_info WHERE get_in_day_soul = 1 ORDER BY entry"
    ).fetchall()
    picked: list[int] = []
    for group in sorted(slots):
        star = int(_weighted(rng, slots[group], f"gacha_day_soul group {group}")["star"])
        pool = [int(h["entry"]) for h in heroes
                if int(h["star"]) == star and int(h["entry"]) not in picked]
        if not pool:
            raise KeyError(f"no get_in_day_soul hero of star {star} left for slot {group}")
        picked.append(rng.choice(pool))
    return picked


def week_hero(cfg: Config, now: float) -> int:
    """The week's hero entry (O-W19-4); turns Monday 05:00."""
    rows = {
        int(r["idx"]): int(r["hero"]) for r in cfg.conn("gacha_week_soul").execute(
            "SELECT idx, hero FROM gacha_week_soul"
        )
    }
    if not rows:
        raise KeyError("gacha_week_soul is empty")
    monday = date.fromtimestamp(vip.week_start_epoch(now))
    idx = ((monday.toordinal() - 1) // 7) % len(rows) + 1
    if idx not in rows:
        raise KeyError(f"gacha_week_soul has no idx {idx}")
    return rows[idx]


def roll(cfg: Config, now: float, rng=None) -> list[drops.Drop]:
    """One draw: one prize per gacha_soul_drop group, ascending (O-W19-4)."""
    rng = random.SystemRandom() if rng is None else rng
    slots = todays(cfg, now)
    groups: dict[int, list] = {}
    for r in cfg.conn("gacha_soul_drop").execute(
        "SELECT * FROM gacha_soul_drop ORDER BY `group`, id"
    ):
        groups.setdefault(int(r["group"]), []).append(r)
    if not groups:
        raise KeyError("gacha_soul_drop is empty")
    out: list[drops.Drop] = []
    for group in sorted(groups):
        row = _weighted(rng, groups[group], f"gacha_soul_drop group {group}")
        kind, refer, amount = int(row["type"]), int(row["item_id"]), int(row["amount"])
        if kind == TYPE_ITEM:
            out.append(drops.Drop(CATEGORY_ITEM, refer, amount))
            continue
        if kind not in (TYPE_SLOT_STONE, TYPE_SLOT_HERO):
            raise ValueError(f"gacha_soul_drop group {group}: type {kind} is not known")
        if not 1 <= refer <= len(slots):
            raise KeyError(f"gacha_soul_drop group {group}: slot {refer} is not 1..{len(slots)}")
        hero = slots[refer - 1]
        if kind == TYPE_SLOT_HERO:
            out.append(drops.Drop(CATEGORY_HERO, hero, 1))
            continue
        info = cfg.hero(hero)
        if info is None or not info["item"]:
            raise KeyError(f"hero_info has no soul stone for hero {hero}")
        out.append(drops.Drop(CATEGORY_ITEM, int(info["item"]), amount))
    return out
