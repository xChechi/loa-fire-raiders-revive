"""Rune engraving (符文刻印): 5_2841 HeroRuneDevelopQueryUpgradeReq
(plan B2 Wave 4, task B8; O-W4-10).

What the client reads (Step 1, read-only; paths under
.stock/assets/scripts/app/game/):

- The 刻印 button shows when FunctionType:checkIsOpend(RUNE_SEAL_OPEN) passes,
  "魔王地宫开启时开启刻印功能" (view/ui/rune/RunePanel.lua:485-488);
  RUNE_SEAL_OPEN = 90220 (type/FunctionType.lua:208), unlock_level 68. Only
  the level gate; no catacomb clear.
- Req {hero, op}: "1,查询;2,一次升级;3,一键升级" (proto comment quoted at
  view/ui/rune/SealPanel.lua:444-449). The single button sends op 2, 一键刻印
  sends op 3 (SealPanel.lua:408-410,479-486).
- The client's own pre-checks before it sends (SealPanel.lua:459-478): the
  cost is getCostByLevel(nextLevelInfo) = the NEXT row's need_rune_essence of
  item 2400 and need_gold (SealPanel.lua:489-497); it refuses locally when
  item 2400 (h17012 刻印精华不足) or gold (h17014 金币不足) is short. At the top
  level nextLevelInfo is nil, both buttons are grey (SealPanel.lua:84-104).
- nextLevelInfo = hero_rune_develop_info(sealLevel + 1), curLevelInfo =
  (sealLevel), keyed on rune_develop_level (RuneDataHelp.lua:65-69,843-850,
  878-888). The bar runs sealVal / nextLevelInfo.rune_develop_max
  (SealPanel.lua:109-124), so the score climbs toward the NEXT row's max.
  The table holds levels 0..50 (51 rows, `id` NULL on every row; standing
  rule 8); row 0 is all zeros.
- Res {score, level, times, entry, add_ability} (allProtos.proto:6217-6229):
  RuneCtr's 5_2842 listener copies entry/score/level into the hero
  (RuneCtr.lua:39-49,738-746 -> RoleData:onHeroSealChange RoleData.lua:582-588
  -> ClientHero:updateSeal ClientHero.lua:481-486), refreshes the panel with
  add_ability (a level-up floats h15023 "战力增加：$" when > 0,
  SealPanel.lua:138-160) and, when times > 0, shows the crit sprite
  (SealPanel.lua:500-520: times 1 shows "x2", more shows the count).
- ClientHero.rune_develop_level / rune_develop_score come from the login hero
  (ClientHero.lua:182-183) and from updateSeal; the two lines are commented
  out of ClientHero.HERO_FIELDS (ClientHero.lua:99-100), so no ident-2 notify
  can carry them: the Res is their only path.
- Each rune value is shown as getValueAfterImprove(value, add_rate) =
  ceil(toint(value) x (1 + add_rate)), the value unchanged when add_rate is 0
  (RuneDataHelp.lua:105-116,868-876); a rune's value is its one non-zero
  rune_level_up stat column (RuneDataHelp.lua:30-50).

The Res has no status field (Global constraints, Status) and is not empty:
the client applies whatever level/score it carries, so a refusal changes
nothing, logs WARNING with its code and answers the stored values.

Score rule (O-W4-10, owner's default; the Lua never reads min/max): each op-2
step pays the next row's cost and adds randint(min, max) of that row; a 10 %
crit doubles the gain and counts in `times`; at score >= the next row's
rune_develop_max the level rises and the score keeps the overflow. Op 3
repeats until a level-up or a shortfall. Op 1 answers the stored values.

Status codes (language.db):
  327681 系统内部错误, 327937 金币不足, 327941 英雄不存在,
  327942 没有足够道具, 327957 未满足此玩法的等级.
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3

from server import db
from server.config import Config
from server.modules import hero as hero_mod
from server.modules import notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.runeseal")

FUNCTION = 90220                     # RUNE_SEAL_OPEN (FunctionType.lua:208)
STONE_ITEM = 2400                    # 符文刻印石 (SealPanel.lua:460)
OP_QUERY, OP_ONE, OP_ALL = 1, 2, 3   # SealPanel.lua:446-449
CRIT_RATE = 0.1                      # O-W4-10 default (no client source)

STATUS_INTERNAL_ERROR = 327681       # 系统内部错误
STATUS_NOT_ENOUGH_GOLD = 327937      # 金币不足
STATUS_NO_HERO = 327941              # 英雄不存在
STATUS_NOT_ENOUGH_ITEMS = 327942     # 没有足够道具
STATUS_FUNCTION_LOCKED = 327957      # 未满足此玩法的等级


def _next_row(cfg: Config, level: int):
    """hero_rune_develop_info(level + 1), None at the top (the client's own
    nextLevelInfo == nil, SealPanel.lua:84)."""
    try:
        return cfg.rune_develop(level + 1)
    except KeyError:
        return None


def bonus(conn: sqlite3.Connection, cfg: Config, hero_row) -> dict[str, float]:
    """Per rune, ceil(round(value) x (1 + add_rate)) - value of its stat
    (RuneDataHelp.lua:868-876), value = hero.rune_bonus of that rune alone
    over an empty gear bonus, so each rune is rounded as the panel shows it."""
    rate = float(cfg.rune_develop(int(hero_row["rune_develop_level"]))["add_rate"] or 0)
    if not rate:
        return {}
    entry = int(hero_row["entry"])
    runes = hero_mod.runes_of(conn, hero_row)
    out: dict[str, float] = {}
    for idx, rune in enumerate(runes):
        if not rune[0]:
            continue
        alone = [(0, 0)] * hero_mod.RUNE_SLOTS
        alone[idx] = rune
        for field, value in hero_mod.rune_bonus(cfg, entry, alone, {}).items():
            if not value:
                continue
            shown = math.ceil(math.floor(value + 0.5) * (1 + rate))
            out[field] = out.get(field, 0.0) + (shown - value)
    return out


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    rand = rng or random.Random()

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

    def _stones(pid: int) -> int:
        row = conn.execute(
            "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
            (pid, STONE_ITEM),
        ).fetchone()
        return int(row["amount"]) if row else 0

    def _ability(row) -> int:
        built = hero_mod.build_client_hero_with_runes(
            registry, cfg, row, hero_mod.runes_of(conn, row), conn=conn
        )
        return int(built.ability)

    def _res(entry: int, row, times: int = 0, add_ability: int = 0):
        res = registry.message_class("HeroRuneDevelopQueryUpgradeRes")(
            entry=int(entry), times=int(times), add_ability=max(0, int(add_ability))
        )
        if row is not None:
            res.level = int(row["rune_develop_level"])
            res.score = int(row["rune_develop_score"])
        fill_required(res)
        return res

    def _warn(op: int, status: int, why: str) -> None:
        log.warning("5_2841 op %d would refuse %d (no status field): %s", op, status, why)

    def develop(session: Session, req):
        entry, op = int(req.hero), int(req.op)
        player = _player(session)
        row = None if player is None else _hero(int(player["id"]), entry)
        if row is None:
            _warn(op, STATUS_NO_HERO, f"hero {entry}")
            return _res(entry, None)
        pid = int(player["id"])
        if op == OP_QUERY:
            return _res(entry, row)
        if op not in (OP_ONE, OP_ALL):
            _warn(op, STATUS_INTERNAL_ERROR, f"op {op}")
            return _res(entry, row)
        unlock = cfg.function_unlock(FUNCTION)
        if int(player["level"]) < unlock:
            _warn(op, STATUS_FUNCTION_LOCKED, f"player level {player['level']} < {unlock}")
            return _res(entry, row)

        # Simulate every step against the stock and the gold, then write once.
        level, score = int(row["rune_develop_level"]), int(row["rune_develop_score"])
        stones, gold = _stones(pid), int(player["gold"])
        paid_stones = paid_gold = steps = times = 0
        while True:
            nxt = _next_row(cfg, level)
            if nxt is None:
                if not steps:
                    log.info("5_2841 hero %d at the top level %d: unchanged", entry, level)
                break
            need_stones, need_gold = int(nxt["need_rune_essence"]), int(nxt["need_gold"])
            if stones - paid_stones < need_stones:
                if not steps:
                    _warn(op, STATUS_NOT_ENOUGH_ITEMS, f"{need_stones}x {STONE_ITEM}")
                break
            if gold - paid_gold < need_gold:
                if not steps:
                    _warn(op, STATUS_NOT_ENOUGH_GOLD, f"{need_gold} gold")
                break
            paid_stones += need_stones
            paid_gold += need_gold
            steps += 1
            gain = rand.randint(int(nxt["min"]), int(nxt["max"]))
            if rand.random() < CRIT_RATE:
                gain *= 2
                times += 1
            score += gain
            levelled = score >= int(nxt["rune_develop_max"])
            if levelled:
                level, score = level + 1, score - int(nxt["rune_develop_max"])
            if op == OP_ONE or levelled:
                break
        if not steps:
            return _res(entry, row)

        old_ability = _ability(row)
        left = db.take_item(conn, pid, STONE_ITEM, paid_stones)
        if paid_gold:
            db.spend(conn, pid, gold=paid_gold)
        conn.execute(
            "UPDATE heroes SET rune_develop_level = ?, rune_develop_score = ? WHERE id = ?",
            (level, score, int(row["id"])),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM heroes WHERE id = ?", (int(row["id"]),)).fetchone()
        notify.items_changed(registry, session, [(STONE_ITEM, left)])
        if paid_gold:
            notify.player_changed(
                registry, session,
                {"gold": int(conn.execute(
                    "SELECT gold FROM players WHERE id = ?", (pid,)
                ).fetchone()["gold"])},
            )
        # rune_develop_level/score are not HERO_FIELDS (ClientHero.lua:99-100):
        # they reach the client through the Res; the notify carries the stats.
        fields = hero_mod.hero_notify_fields_with_runes(
            registry, cfg, row, hero_mod.runes_of(conn, row), conn=conn
        )
        notify.hero_changed(
            registry, session, entry,
            {k: v for k, v in fields.items() if k in {"ability", *hero_mod.STAT_NAMES}},
        )
        new_ability = int(fields["ability"])
        log.info(
            "hero %d of player %d: %d engraving steps, %dx %d, %d gold, %d crits,"
            " level %d score %d", entry, pid, steps, paid_stones, STONE_ITEM,
            paid_gold, times, level, score,
        )
        return _res(entry, row, times, new_ability - old_ability)

    return {
        (5, 2841): develop,
    }
