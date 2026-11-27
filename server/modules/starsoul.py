"""Star soul (星魂): 5_2887 QueryStarSoulReq, 5_2889 StarSoulUnlockReq,
5_2891 StarSoulUpgradeReq, 5_2893 StarSoulHeroResetReq (plan B2 Wave 4,
task B9; O-W4-16).

What the client reads (Step 1, read-only; paths under
.stock/assets/scripts/app/game/):

- The function is 90260 星魂, unlock_level 70; opening it sends 5_2887 {}
  (type/FunctionType.lua:1348-1349) and 5_2888 opens the UI with the message
  as its data (FunctionType.lua:666-670).
- 5_2888 {hero_star_soul[HeroesStarSoul{hero_entry, reset_times, which_line,
  star_soul[StarSoulInfo{idx, is_unlocked, level}]}]} (allProtos.proto:
  12220-12246). HeroStarInfo:getStarSoulInfoByEntry reads reset_times,
  which_line and star_soul per hero_entry (view/ui/heroStar/HeroStarInfo.lua:
  391-397). updateUI walks the seven soul items 0..6 by list position,
  starInfo[i].idx and .level, and looks the (idx, level) row up in
  star_soul_info (:418-434), so every hero carries all seven souls in idx
  order, locked ones at level 1 (the reset writes level 1 to every soul,
  :666-680). HeroStarSoulItem:updateState reads data.is_unlocked, data.level,
  data.idx (heroStar/HeroStarSoulItem.lua:79-117).
- The hero list: HeroStarListView:getHerosData looks every hero_entry up with
  g_roleData:getHeroByEntry and reads .quality with no nil check, keeping
  quality >= 40 (heroStar/HeroStarListView.lua:146-157; h20026
  "英雄品质达到紫色开启星魂"). So only owned heroes are listed; the server lists
  quality >= 40 too.
- Lines: idx 0 is the root; idx 1, 3, 5 are line 1 and idx 2, 4, 6 line 2
  (an odd idx sets curLine 1, an even one 2, HeroStarInfo.lua:369-373; the
  lock images, :482-486 and HeroStarSoulItem.lua:94-100). The soul before
  idx is idx - 2 for idx >= 3 and idx 0 for idx 1, 2 (getLastSoulLevel,
  :584-601). which_line is 0 until idx 1 or 2 is unlocked.
- Stone 2700 星魂石 (g_roleData:getItemNum(2700), :207,227,246,259;
  STAR_SOUL_ITEM_ID 2700). Each listener of INFO_CHANGE_NTF_ITEM re-reads it
  (:334-337), so the item notify keeps the count right.

Empty Res, applied locally by the client (Global constraints, "Status"):

- 5_2890 StarSoulUnlockRes {}: changeInfo(2) marks the soul unlocked, sets
  the line and refreshes the other line (:318-321, 358-379). The client's own
  pre-checks before sending 5_2889 (:216-254, 462-530):
  * the soul is locked (canUnlock is set only for is_unlock 0, :462-479);
  * the soul before it is at level >= STAR_SOUL_UNLOCK_LEVEL 5 (the button is
    enabled only then, :519-529);
  * idx 1 or 2 with a line already chosen floats h20029 "已经选择了解锁路线"
    and sends nothing (:223-225); a soul of the other line has its button
    frame hidden (:480-486);
  * the stones held >= needCostNum, which for every locked soul is
    STAR_SOUL_UNLOCK_COST 10 (:470, checked :227-228 for idx 1/2 and
    :246-247 for the rest).
- 5_2892 StarSoulUpgradeRes {}: changeInfo(1) raises the level by one
  (:313-316, 341-357). Pre-checks before 5_2891 (:255-267, 494-504): the soul
  is unlocked, a row for level + 1 exists (else f00405, nothing sent), and the
  stones held >= the CURRENT row's `cost` (needCostNum = value.cost, :494).
- 5_2894 StarSoulHeroResetRes {amount}: floats h20032, clears the hero
  locally (idx 0 unlocked, the rest locked, every level 1, line 0, times + 1,
  :666-680) and shows `amount` of item 2700 as returned (:324-331). Pre-checks
  (:119-140, 400-412): idx 0 at level 1 floats h20030 "星魂不能重置" and sends
  nothing; the price is 0 for the first reset (h20027 "每个英雄可免费重置1次")
  and MMTools:getCostNum(HERO_STAR_SOUL_RESET_COST, reset_times - 1)
  afterwards (:125-127, 401-402), checked against the diamonds (h17021).
  h20028 "返回所有花费资源": every stone spent comes back.

A refusal changes nothing, logs a WARNING with the code below and answers
the (empty) Res; the stock client never sends such a request.

Bonus (O-W4-16, owner's default): an unlocked soul at idx 0-2 (property_id 1
生命, 9 攻击力, 8 防御, HeroStarInfo.lua:15-23) adds property_add (the row's
total at that level, the panel shows next - current as the gain, :505-509) x
the hero's base_unit value of signet.ATTR_FIELDS[property_id]. idx 3-6
(property_id 150-153) and every buff_id are not applied: no client path
found; the panel still shows them.

Status codes (language.db):
  327938 钻石不足, 327941 英雄不存在, 327942 没有足够道具,
  327957 未满足此玩法的等级, 338017 英雄品质不够, 338153 星魂等级已经达到上限,
  338154 星魂不存在, 338155 星魂已解锁, 338156 星魂未解锁,
  338157 星魂不需要重置, 338158 星魂解锁等级不够.
338155 also names an idx 1/2 unlock once a line is chosen: the line already
has its unlocked soul (the client's own text h20029 has no language.db twin).
"""

from __future__ import annotations

import logging
import sqlite3

from server import db
from server.config import Config
from server.modules import hero as hero_mod
from server.modules import notify, shop, signet
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.starsoul")

FUNCTION = 90260                     # 星魂 (FunctionType.lua:1348-1349)
SOULS = 7                            # idx 0..6 (HeroStarInfo.lua:94)
MIN_QUALITY = 40                     # HeroStarListView.lua:153
RATIO_IDX = (0, 1, 2)                # O-W4-16: property_id 1, 9, 8

STATUS_NOT_ENOUGH_DIAMOND = 327938   # 钻石不足
STATUS_NO_HERO = 327941              # 英雄不存在
STATUS_NOT_ENOUGH_ITEMS = 327942     # 没有足够道具
STATUS_FUNCTION_LOCKED = 327957      # 未满足此玩法的等级
STATUS_QUALITY = 338017              # 英雄品质不够
STATUS_TOP_LEVEL = 338153            # 星魂等级已经达到上限
STATUS_NO_SOUL = 338154              # 星魂不存在
STATUS_UNLOCKED = 338155             # 星魂已解锁
STATUS_LOCKED = 338156               # 星魂未解锁
STATUS_NO_RESET = 338157             # 星魂不需要重置
STATUS_UNLOCK_LEVEL = 338158         # 星魂解锁等级不够


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables has no value for {key}")
    return raw


def stone_item(cfg: Config) -> int:
    return int(_var(cfg, "STAR_SOUL_ITEM_ID"))


def line_of(idx: int) -> int:
    """1 for idx 1, 3, 5; 2 for idx 2, 4, 6; 0 for the root."""
    if idx == 0:
        return 0
    return 1 if idx % 2 else 2


def previous_idx(idx: int) -> int:
    """getLastSoulLevel (HeroStarInfo.lua:584-601)."""
    return 0 if idx < 3 else idx - 2


def souls_of(conn: sqlite3.Connection, pid: int, entry: int) -> list[tuple[int, int]]:
    """(unlocked, level) of idx 0..6. A soul with no row is locked at level 1;
    idx 0 with no row is unlocked at level 1 (first sight)."""
    stored = {
        int(r["idx"]): (int(r["unlocked"]), int(r["level"]))
        for r in conn.execute(
            "SELECT idx, unlocked, level FROM star_souls WHERE player_id = ? AND hero = ?",
            (int(pid), int(entry)),
        )
    }
    out = []
    for idx in range(SOULS):
        default = (1, 1) if idx == 0 else (0, 1)
        out.append(stored.get(idx, default))
    return out


def spent_stones(cfg: Config, souls: list[tuple[int, int]]) -> int:
    """Every stone the hero's souls cost: the unlock of each unlocked soul
    above the root and the current-row cost of each level step bought."""
    unlock = int(_var(cfg, "STAR_SOUL_UNLOCK_COST"))
    total = 0
    for idx, (unlocked, level) in enumerate(souls):
        if not unlocked:
            continue
        if idx:
            total += unlock
        for lv in range(1, level):
            total += int(cfg.star_soul(idx, lv)["cost"])
    return total


def bonus(conn: sqlite3.Connection, cfg: Config, hero_row) -> dict[str, float]:
    """O-W4-16: property_add x base_unit for the unlocked souls at idx 0-2.
    Nothing while the player is below function 90260's level or the hero is
    below quality 40, the same gate as the 5_2887 list."""
    pid = int(hero_row["player_id"])
    player = conn.execute("SELECT level FROM players WHERE id = ?", (pid,)).fetchone()
    if player is None or int(player["level"]) < cfg.function_unlock(FUNCTION):
        return {}
    quality = hero_mod.quality_row_for(cfg, int(hero_row["entry"]), int(hero_row["quality"]))
    if int(quality["quality"]) < MIN_QUALITY:
        return {}
    souls = souls_of(conn, pid, int(hero_row["entry"]))
    out: dict[str, float] = {}
    base: dict[str, float] | None = None
    for idx in RATIO_IDX:
        unlocked, level = souls[idx]
        if not unlocked:
            continue
        row = cfg.star_soul(idx, level)
        kind = int(row["property_id"])
        fields = signet.ATTR_FIELDS.get(kind)
        if fields is None:
            raise KeyError(f"star_soul_info idx {idx}: property_id {kind} has no unit field")
        if base is None:
            base = signet.base_unit(cfg, hero_row)
        share = float(row["property_add"] or 0)
        for field in fields:
            out[field] = out.get(field, 0.0) + share * base[field]
    return out


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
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

    def _quality(row) -> int:
        return int(hero_mod.quality_row_for(cfg, int(row["entry"]), int(row["quality"]))["quality"])

    def _stones(pid: int) -> int:
        row = conn.execute(
            "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
            (pid, stone_item(cfg)),
        ).fetchone()
        return int(row["amount"]) if row else 0

    def _warn(name: str, status: int, why: str) -> None:
        log.warning("%s would refuse %d (no status field): %s", name, status, why)

    def _empty(name: str, **fields):
        res = registry.message_class(name)(**fields)
        fill_required(res)
        return res

    def _set_soul(pid: int, entry: int, idx: int, unlocked: int, level: int) -> None:
        conn.execute(
            "INSERT INTO star_souls (player_id, hero, idx, unlocked, level)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT(player_id, hero, idx)"
            " DO UPDATE SET unlocked = excluded.unlocked, level = excluded.level",
            (pid, int(entry), int(idx), int(unlocked), int(level)),
        )

    def _changed(session: Session, pid: int, row) -> None:
        notify.items_changed(registry, session, [(stone_item(cfg), _stones(pid))])
        row = conn.execute("SELECT * FROM heroes WHERE id = ?", (int(row["id"]),)).fetchone()
        fields = hero_mod.hero_notify_fields_with_runes(
            registry, cfg, row, hero_mod.runes_of(conn, row), conn=conn
        )
        notify.hero_changed(registry, session, int(row["entry"]), fields)

    def _gate(name: str, player, req):
        """The hero row, or None after a logged refusal (function level,
        unknown hero, quality below 40, idx outside 0..6)."""
        if player is None:
            _warn(name, STATUS_NO_HERO, f"hero {req.hero_entry}: no player for this session")
            return None
        unlock = cfg.function_unlock(FUNCTION)
        if int(player["level"]) < unlock:
            _warn(name, STATUS_FUNCTION_LOCKED, f"player level {player['level']} < {unlock}")
            return None
        row = _hero(int(player["id"]), req.hero_entry)
        if row is None:
            _warn(name, STATUS_NO_HERO, f"hero {req.hero_entry} not owned")
            return None
        if _quality(row) < MIN_QUALITY:
            _warn(name, STATUS_QUALITY, f"hero {req.hero_entry} below quality {MIN_QUALITY}")
            return None
        if hasattr(req, "star_idx") and not 0 <= int(req.star_idx) < SOULS:
            _warn(name, STATUS_NO_SOUL, f"star_idx {req.star_idx}")
            return None
        return row

    def query(session: Session, req):
        player = _player(session)
        if player is None:
            return _empty("QueryStarSoulRes")
        pid = int(player["id"])
        unlock = cfg.function_unlock(FUNCTION)
        if int(player["level"]) < unlock:
            _warn("QueryStarSoulRes", STATUS_FUNCTION_LOCKED,
                  f"player level {player['level']} < {unlock}")
        res = registry.message_class("QueryStarSoulRes")()
        for row in db.heroes_of(conn, pid):
            if _quality(row) < MIN_QUALITY:
                continue
            entry = int(row["entry"])
            item = res.hero_star_soul.add(
                hero_entry=entry,
                reset_times=int(row["star_soul_resets"]),
                which_line=int(row["star_soul_line"]),
            )
            for idx, (unlocked, level) in enumerate(souls_of(conn, pid, entry)):
                item.star_soul.add(idx=idx, is_unlocked=unlocked, level=level)
        fill_required(res)
        return res

    def unlock_soul(session: Session, req):
        name = "StarSoulUnlockRes"
        player = _player(session)
        row = _gate(name, player, req)
        if row is None:
            return _empty(name)
        pid = int(player["id"])
        entry, idx = int(row["entry"]), int(req.star_idx)
        souls = souls_of(conn, pid, entry)
        line = int(row["star_soul_line"])
        if souls[idx][0]:
            _warn(name, STATUS_UNLOCKED, f"hero {entry} soul {idx}")
            return _empty(name)
        if line and line_of(idx) != line:
            _warn(name, STATUS_UNLOCKED, f"hero {entry} chose line {line}, soul {idx} is line {line_of(idx)}")
            return _empty(name)
        prev_unlocked, prev_level = souls[previous_idx(idx)]
        need_level = int(_var(cfg, "STAR_SOUL_UNLOCK_LEVEL"))
        if not prev_unlocked or prev_level < need_level:
            _warn(name, STATUS_UNLOCK_LEVEL,
                  f"hero {entry} soul {previous_idx(idx)} at level {prev_level} < {need_level}")
            return _empty(name)
        cost = int(_var(cfg, "STAR_SOUL_UNLOCK_COST"))
        if _stones(pid) < cost:
            _warn(name, STATUS_NOT_ENOUGH_ITEMS, f"needs {cost}x {stone_item(cfg)}")
            return _empty(name)
        db.take_item(conn, pid, stone_item(cfg), cost)
        _set_soul(pid, entry, idx, 1, 1)
        if idx in (1, 2):
            conn.execute("UPDATE heroes SET star_soul_line = ? WHERE id = ?",
                         (line_of(idx), int(row["id"])))
        conn.commit()
        _changed(session, pid, row)
        log.info("hero %d of player %d: star soul %d unlocked for %dx %d",
                 entry, pid, idx, cost, stone_item(cfg))
        return _empty(name)

    def upgrade_soul(session: Session, req):
        name = "StarSoulUpgradeRes"
        player = _player(session)
        row = _gate(name, player, req)
        if row is None:
            return _empty(name)
        pid = int(player["id"])
        entry, idx = int(row["entry"]), int(req.star_idx)
        unlocked, level = souls_of(conn, pid, entry)[idx]
        if not unlocked:
            _warn(name, STATUS_LOCKED, f"hero {entry} soul {idx}")
            return _empty(name)
        try:
            cfg.star_soul(idx, level + 1)
        except KeyError:
            _warn(name, STATUS_TOP_LEVEL, f"hero {entry} soul {idx} at level {level}")
            return _empty(name)
        cost = int(cfg.star_soul(idx, level)["cost"])
        if _stones(pid) < cost:
            _warn(name, STATUS_NOT_ENOUGH_ITEMS, f"needs {cost}x {stone_item(cfg)}")
            return _empty(name)
        db.take_item(conn, pid, stone_item(cfg), cost)
        _set_soul(pid, entry, idx, 1, level + 1)
        conn.commit()
        _changed(session, pid, row)
        log.info("hero %d of player %d: star soul %d to level %d for %dx %d",
                 entry, pid, idx, level + 1, cost, stone_item(cfg))
        return _empty(name)

    def reset(session: Session, req):
        name = "StarSoulHeroResetRes"
        player = _player(session)
        row = _gate(name, player, req)
        if row is None:
            return _empty(name, amount=0)
        pid = int(player["id"])
        entry = int(row["entry"])
        souls = souls_of(conn, pid, entry)
        if souls[0][1] == 1:
            _warn(name, STATUS_NO_RESET, f"hero {entry} soul 0 at level 1")
            return _empty(name, amount=0)
        times = int(row["star_soul_resets"])
        price = 0 if times == 0 else shop.refresh_cost(
            _var(cfg, "HERO_STAR_SOUL_RESET_COST"), times - 1)
        if int(player["diamond"]) < price:
            _warn(name, STATUS_NOT_ENOUGH_DIAMOND, f"reset {times + 1} costs {price}")
            return _empty(name, amount=0)
        refund = spent_stones(cfg, souls)
        if price:
            db.spend(conn, pid, diamond=price)
        conn.execute("DELETE FROM star_souls WHERE player_id = ? AND hero = ?", (pid, entry))
        conn.execute(
            "UPDATE heroes SET star_soul_line = 0, star_soul_resets = star_soul_resets + 1"
            " WHERE id = ?", (int(row["id"]),),
        )
        conn.commit()
        if refund:
            db.grant_item(conn, pid, stone_item(cfg), refund)
        if price:
            notify.player_changed(registry, session, {"diamond": int(player["diamond"]) - price})
        _changed(session, pid, row)
        log.info("hero %d of player %d: star souls reset (%d), %d diamonds, %dx %d back",
                 entry, pid, times + 1, price, refund, stone_item(cfg))
        return _empty(name, amount=refund)

    return {
        (5, 2887): query,
        (5, 2889): unlock_soul,
        (5, 2891): upgrade_soul,
        (5, 2893): reset,
    }
