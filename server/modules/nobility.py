"""Nobility 爵位: category 60 guild merit 功勋 is its exp (plan B2 Wave 13 A3).

Settled 1-3 of the Wave 13 plan:
- ClientPlayer.GUILD_XZ_TYPE = 60 (ClientPlayer.lua:200); the island scene
  draws resource 60 as nobility_exp / nobility_level_info.exp of the current
  level (GuildBattleScene.lua:698-707, 728-731).
- nobility_exp is the progress inside the current level (SociatyBanneretUI.lua:
  98-100, 161-166; BanneretGiftBagRender.lua:97). nobility_level_info holds
  levels 0..40; level 0 平民 needs 300, level 40 has exp 0: the top.
- A level-up is announced by the push 5_2468 NobilityLevelUpNotify {oldLevel,
  newLevel} (listener RPGGame.lua:1122-1133 opens BanneretAdvancePanel; the
  nobility panels send no request).
- The arena bonus is the first row with effect_type 16 (PlayerInfoPanel.lua:
  154-182, the same rule in ArenaUI.lua:370-371, 413-430).

O-W13-2 (OWNER RULING 04-12-2026, Board card f-78b515): only the arena bonus
is built of the nobility effects; B4 wires `arena_bonus` into arena.py. The
other effects (hero stats, shop, trials, gold trial, lunch energy) wait for a
later wave.

Run 28a (docs/dev-loop.md §7, 04-12-2026), the rows this module rests on:
- (b) "`5_2468` opens `BanneretAdvancePanel` without error → A3 keeps `5_2468`
  and `5_2008`." The probe pushed 5_2008 ident 1 {nobility_level 1,
  nobility_exp 10} and 5_2468 {0, 1}: "Title Up!" Commoner 0-Star → Knight
  1-Star over the drop panel, and the header 250/300 → 10/1500.
- (d) Nobility display PASS: island header 250/300; Hall of Merit "Commoner
  250/300 → Knight 1-Star"; at level 28 the Hall reads Warlord 2-Star 0/300000
  and Arena "Attempts Left 6/5".

Imports only server.config, server.net.* and notify (Wave 13 rule 14): item,
arena and guild import this module, never the other way round.
"""

from __future__ import annotations

import logging
import sqlite3
from fractions import Fraction

from server.config import Config
from server.modules import notify
from server.net.registry import Registry
from server.net.server import Session, fill_required

log = logging.getLogger("loa.nobility")

CATEGORY = 60                   # ClientPlayer.GUILD_XZ_TYPE (ClientPlayer.lua:200)
ARENA_EFFECT = 16               # 【竞技场】每日免费挑战次数增加 (PlayerInfoPanel.lua:153-180)
PUSH_LEVEL_UP = (5, 2468)       # NobilityLevelUpNotify (msgIDMap.lua:726)

# nobility_level_info effect_type ids (Wave 17 plan, the nobility table); the
# values themselves are read from the table (rule 1).
EFFECT_HERO_STAT = 1            # levels 1, 2, 5, 6, 9, 10, 13, 17, 18, 21, 22: all heroes 生命/敏捷/攻击力/... +arg
EFFECT_SHOP_SLOTS = 2           # level 3: store 1 slots +2 (VIP 2: +3, VIP 5: +4), 刷新后激活
EFFECT_SHOP_DISCOUNT = 3        # level 4: store 1 price 9折 (VIP 6: 8折), 刷新后激活
EFFECT_TRIAL_POTION = 4         # level 7: 【英雄试炼】potions +10 % (VIP 4: 20 %)
EFFECT_TRIAL_SWEEP = 5          # level 8: 【英雄试炼】sweep tickets +20 % (VIP 5: 40 %)
EFFECT_TRAIN_SLOT = 9           # level 19: +1 training slot (VIP 6: +2)
EFFECT_TRAIN_EXP = 10           # level 20: training exp +5 % (VIP 7: 10 %, VIP 11: 15 %)
EFFECT_ANGEL_GOLD = 11          # level 23: 【女神试炼】free chest gold +15 % (VIP 10: 30 %)
EFFECT_ANGEL_TOKEN = 12         # level 24: 【女神试炼】free chest tokens +10 % (VIP 9: 20 %, VIP 12: 30 %)
EFFECT_GOLD_TRIAL_GOLD = 13     # level 25: 【金币试炼】damage-reward gold +20 % (VIP 8: 30 %, VIP 12: 50 %)
EFFECT_GOLD_TRIAL_TICKS = 14    # level 26: 【金币试炼】fight time +300 ticks (VIP 10: 600)
EFFECT_MEAL_ENERGY = 15         # level 27: lunch / dinner energy +15 (VIP 11: +30)
EFFECT_ENERGY_BUY = 6  # level 11: first 1 (VIP 4: 2) energy buys +20 (StrengthUI.lua:262-281)
EFFECT_GOLD_BUY = 7  # level 12: first 1 (VIP 5: 2, VIP 8: 4) 点金 +50 % (DigUI.lua:586-614)

# Attribute type -> ClientHeroUnit fields, a copy of signet.ATTR_FIELDS
# (signet.py:321-327, GameAttrManager.lua:30-96,166-240): this module may not
# import signet (rule 14); test_attr_map_equals_signet keeps the two equal.
ATTR_FIELDS = {
    1: ("max_hp",), 2: ("power",), 3: ("defence",), 4: ("magic",),
    5: ("magic_defence",), 6: ("agility",), 8: ("defence", "magic_defence"),
    9: ("power", "magic"), 10: ("hit_base",), 11: ("duck_base",),
    12: ("crit_base",), 13: ("crit_damage_base",), 14: ("block_base",),
    16: ("tenacity_base",), 17: ("resistance_base",),
}

_ROWS: dict[str, list[dict]] = {}   # memoised per cfg.split_dir (the stock is read-only)
_HERO_BONUS: dict[tuple[str, int], dict[str, float]] = {}   # per (split_dir, level)


def rows(cfg: Config) -> list[dict]:
    """nobility_level_info by level; index i is level i. Raises KeyError
    naming the first missing level when the levels are not 0..N contiguous."""
    key = str(cfg.split_dir)
    if key not in _ROWS:
        table = [dict(r) for r in cfg.conn("nobility_level_info").execute(
            "SELECT * FROM nobility_level_info ORDER BY level")]
        for want, row in enumerate(table):
            if int(row["level"]) != want:
                raise KeyError(f"nobility_level_info has no row for level {want}")
        if not table:
            raise KeyError("nobility_level_info has no row for level 0")
        _ROWS[key] = table
    return _ROWS[key]


def add(conn: sqlite3.Connection, cfg: Config, pid: int, amount: int,
        commit: bool = True) -> dict:
    """Add `amount` merit (O-W13-2): while exp >= row(level).exp > 0, subtract
    it and go up a level. At the top level (exp 0) the progress stays 0 and
    the surplus is dropped with a log. Returns {"old", "level", "exp"}."""
    table = rows(cfg)
    row = conn.execute(
        "SELECT nobility_level, nobility_exp FROM players WHERE id = ?", (int(pid),)
    ).fetchone()
    if row is None:
        raise KeyError(f"players has no row {pid}")
    old = level = int(row["nobility_level"])
    exp = int(row["nobility_exp"]) + int(amount)
    if level >= len(table):
        raise KeyError(f"nobility_level_info has no row for level {level}")
    while int(table[level]["exp"]) > 0 and exp >= int(table[level]["exp"]):
        if level + 1 >= len(table):
            raise KeyError(f"nobility_level_info has no row for level {level + 1}")
        exp -= int(table[level]["exp"])
        level += 1
    if int(table[level]["exp"]) <= 0 and exp > 0:
        log.info("player %d is at the top nobility level %d: %d merit dropped",
                 int(pid), level, exp)
        exp = 0
    conn.execute(
        "UPDATE players SET nobility_level = ?, nobility_exp = ? WHERE id = ?",
        (level, exp, int(pid)),
    )
    if commit:
        conn.commit()
    return {"old": old, "level": level, "exp": exp}


def tier(row: dict, vip: int) -> Fraction:
    """The Hall of Merit tip rule (BanneretItemTip.lua:63-89): arg0, then
    arg<k> for each k in 1..3 with vip<k> != 0 and vip >= vip<k>. Exact
    (arg0..arg3 are REAL), so callers round like the client (rule 18)."""
    value = row["arg0"]
    for k in (1, 2, 3):
        need = int(row[f"vip{k}"])
        if need != 0 and int(vip) >= need:
            value = row[f"arg{k}"]
    return Fraction(str(value))


def reached(cfg: Config, level: int, effect_type: int) -> list[dict]:
    """The effect_type rows at a level <= `level` (O-W17-1: each level's
    effect is active from that level on). Raises KeyError naming the type
    when the table has no row of it (rule 1)."""
    of_type = [r for r in rows(cfg) if int(r["effect_type"]) == int(effect_type)]
    if not of_type:
        raise KeyError(f"nobility_level_info has no effect_type {int(effect_type)} row")
    return [r for r in of_type if int(r["level"]) <= int(level)]


def effect(cfg: Config, level: int, vip: int, effect_type: int) -> Fraction:
    """Σ tier(row, vip) over the reached rows of the type; 0 when none is."""
    return sum((tier(r, vip) for r in reached(cfg, level, effect_type)), Fraction(0))


def hero_bonus(cfg: Config, level: int) -> dict[str, float]:
    """All-hero stats of the reached type-1 rows: arg0 on each ClientHeroUnit
    field of ATTR_FIELDS[effect_value] (effect_value is TEXT). Memoised per
    (split_dir, level); the caller gets its own copy."""
    key = (str(cfg.split_dir), int(level))
    if key not in _HERO_BONUS:
        bonus: dict[str, float] = {}
        for r in reached(cfg, level, EFFECT_HERO_STAT):
            for field in ATTR_FIELDS[int(r["effect_value"])]:
                bonus[field] = bonus.get(field, 0.0) + float(r["arg0"])
        _HERO_BONUS[key] = bonus
    return dict(_HERO_BONUS[key])


def gift_event(cfg: Config, level: int) -> int:
    """The current tier's daily gift event (BanneretGiftBagRender.lua:105-137);
    level 0's row carries 0."""
    table = rows(cfg)
    if not 0 <= int(level) < len(table):
        raise KeyError(f"nobility_level_info has no row for level {level}")
    return int(table[int(level)]["event_id"])


def arena_bonus(cfg: Config, level: int, vip: int) -> int:
    """Extra daily arena attempts (PlayerInfoPanel:getNobilityAddNum): the
    effect_type 16 value by the tip rule."""
    return int(effect(cfg, level, vip, ARENA_EFFECT))


def announce(registry: Registry, session: Session, change: dict) -> None:
    """5_2008 ident 1 {nobility_level, nobility_exp}; then, when the level
    rose, 5_2468 {oldLevel, newLevel}. Both are queued and leave after the
    reply (rule 11)."""
    notify.player_changed(registry, session, {
        "nobility_level": change["level"], "nobility_exp": change["exp"],
    })
    if change["level"] > change["old"]:
        msg = registry.message_class("NobilityLevelUpNotify")(
            oldLevel=int(change["old"]), newLevel=int(change["level"]),
        )
        fill_required(msg)
        session.queue(*PUSH_LEVEL_UP, msg)
