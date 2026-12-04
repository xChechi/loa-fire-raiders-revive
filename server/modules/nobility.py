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

from server.config import Config
from server.modules import notify
from server.net.registry import Registry
from server.net.server import Session, fill_required

log = logging.getLogger("loa.nobility")

CATEGORY = 60                   # ClientPlayer.GUILD_XZ_TYPE (ClientPlayer.lua:200)
ARENA_EFFECT = 16               # 【竞技场】每日免费挑战次数增加 (PlayerInfoPanel.lua:153-180)
PUSH_LEVEL_UP = (5, 2468)       # NobilityLevelUpNotify (msgIDMap.lua:726)

_ROWS: dict[str, list[dict]] = {}   # memoised per cfg.split_dir (the stock is read-only)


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


def arena_bonus(cfg: Config, level: int, vip: int) -> int:
    """Extra daily arena attempts, PlayerInfoPanel:getNobilityAddNum verbatim:
    the first effect_type 16 row; at nobility level >= its level, arg0 if vip
    >= vip0, then arg1 if vip >= vip1, then arg2 if vip >= vip2."""
    row = next((r for r in rows(cfg) if int(r["effect_type"]) == ARENA_EFFECT), None)
    if row is None:
        raise KeyError(f"nobility_level_info has no effect_type {ARENA_EFFECT} row")
    add_num = 0
    if int(level) >= int(row["level"]):
        if int(vip) >= int(row["vip0"]):
            add_num = int(row["arg0"])
        if int(vip) >= int(row["vip1"]):
            add_num = int(row["arg1"])
        if int(vip) >= int(row["vip2"]):
            add_num = int(row["arg2"])
    return add_num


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
