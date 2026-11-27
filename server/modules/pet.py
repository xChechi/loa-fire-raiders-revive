"""Divine beasts (神兽, function 90350, level 72), plan B2 Wave 4, task B10.

What the client reads (step 1, `.stock/assets/scripts/app/game/…`):

- A beast is named by pet_info.model 1000..9000 (pet_info.entry is NULL on
  all 9 rows): the panel indexes pet_info by tostring(model) and
  pet_upgrade_info by "<pet>_<star>" (view/ui/petGrowth/PetGrowthCtrl.lua:
  74-82), and getInfoByIndex sends entry = toint(value.model) (:136-141).
- Login: RoleData copies QueryMyselfRes.pets {entry, star} into
  g_roleData.pets (model/RoleData.lua:1040-1046); PetGrowthCtrl.serverData is
  that list (PetGrowthCtrl.lua:87). getPetStar: an entry not in the list is
  not activated (:96-103).
- 5_2939 PetNewReq {entry} (PetGrowthCtrl.lua:54-62). PetNewRes is EMPTY and
  applied locally: the 5_2940 listener calls g_roleData:petActivate(entry),
  which inserts {entry, star = 0} unless already there (PetGrowthCtrl.lua:
  31-37, RoleData.lua:2591-2600). The client's own pre-check isFullActivate
  (PetGrowthCtrl.lua:212-225): not yet activated (else 2, h32011 神兽已经激活)
  and g_roleData:getItemNum(pet_info.item) >= pet_info.item_amount (else 1,
  h32010 资源不足); only status 0 sends (view/ui/petGrowth/PetInfoPanel.lua:
  431-443). A server refusal here leaves the client showing the beast until
  the next login, so the server refuses exactly what that pre-check refuses.
- 5_2941 PetUpgradeReq {entry} (PetGrowthCtrl.lua:64-71) -> PetUpgradeRes
  {pet {entry, star}}; the 5_2942 listener calls updatePetData(msg.pet), which
  sets the star of that entry or inserts it (PetGrowthCtrl.lua:44-47,
  RoleData.lua:2602-2615). Pre-check isFullUpgrade (PetGrowthCtrl.lua:
  228-248): activated (else 3, h32009 神兽未激活), not at the top (else 2,
  h32008 已经到达最高级: isPetUpperLimit, no "<entry>_<star+1>" row, :106-116),
  and for i 0..1 item{i} x item_amount{i} of the CURRENT (pet, star) row owned
  (else 1, h32007); only status 0 sends (PetInfoPanel.lua:413-429).
- getMaxStar is the largest pet_upgrade_info.star of the beast
  (PetGrowthCtrl.lua:251-261); it equals pet_info.max_star (5) for all nine.
- Attributes: the panel shows attr_id0..5/attr_value0..5 (both > 0) of the
  CURRENT (pet, star) row only, not a sum over stars (getInfoByIndex
  PetGrowthCtrl.lua:167-179); calcAbility weighs that row (:287-322); the
  preview lists each star 0..max_star with bGet = star <= current
  (getPreviewData :325-370, view/ui/petGrowth/PetAttrPreview.lua:62-78).
  Labels h32019 属性加成 and h32020 技能加成 (PetAttrPreview.lua:127-150).
- The buff of the row is only shown as buffInfo.description
  (PetAttrPreview.lua:152-158, view/ui/petGrowth/PetSelectPanel.lua:83-90,
  95-110); the ability label follows "abilityChange" (PetSelectPanel.lua:
  69-74). O-W4-15 default: the attributes of an activated beast's current
  star add to EVERY hero (as artifacts); the buff is not applied.
- pet_upgrade_info: 54 rows, (pet, star) 1000..9000 x 0..5; item0 is the
  beast's soul stone, item1 3000 神兽升星石, both 0 on the star-5 row;
  attr ids 1, 8, 9, 10, 11, 12, 14, 16 (all in signet.ATTR_FIELDS).

Neither Res has `status`: a refusal changes nothing, logs a WARNING with the
language.db code it would have used and answers the current state. Codes:
338167 神兽已经存在, 338168 达到最大星数, 327942 没有足够道具, 327957
未满足此玩法的等级. No language.db code says 神兽不存在 / 神兽未激活: an entry
that is no pet_info.model, or an upgrade of a beast not owned, logs a WARNING
without a code (the stock client never sends either: it lists pet_info and
sends 5_2941 only for an activated beast). 338169 道具使用过多 is unused.
"""

from __future__ import annotations

import logging
import sqlite3

from server import db
from server.config import Config
from server.modules import hero, notify
from server.modules.signet import ATTR_FIELDS
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.pet")

FUNCTION_PET = 90350             # FunctionType.PET_TYPE 神兽系统 (FunctionType.lua:232)
ATTR_SLOTS = 6                   # max_attr_num (PetGrowthCtrl.lua:16)
COST_SLOTS = 2                   # max_cost_num (PetGrowthCtrl.lua:17)

STATUS_NO_ITEMS = 327942         # language.db 没有足够道具
STATUS_LEVEL = 327957            # language.db 未满足此玩法的等级
STATUS_EXISTS = 338167           # language.db 神兽已经存在
STATUS_MAX_STAR = 338168         # language.db 达到最大星数


def _pets(conn: sqlite3.Connection, pid: int) -> list:
    return conn.execute(
        "SELECT entry, star FROM pets WHERE player_id = ? ORDER BY entry", (int(pid),)
    ).fetchall()


def costs(row) -> dict[int, int]:
    """{item: amount} of a pet_upgrade_info row (item0..1 x item_amount0..1,
    both > 0, as isFullUpgrade reads them)."""
    out: dict[int, int] = {}
    for i in range(COST_SLOTS):
        entry, amount = int(row[f"item{i}"] or 0), int(row[f"item_amount{i}"] or 0)
        if entry > 0 and amount > 0:
            out[entry] = out.get(entry, 0) + amount
    return out


def bonus(conn: sqlite3.Connection, cfg: Config, hero_row) -> dict[str, float]:
    """Σ over the player's beasts of their current (pet, star) row's
    attr_id/attr_value on unit fields; the same for every hero (O-W4-15)."""
    out: dict[str, float] = {}
    for owned in _pets(conn, int(hero_row["player_id"])):
        row = cfg.pet_upgrade(int(owned["entry"]), int(owned["star"]))
        for i in range(ATTR_SLOTS):
            kind, value = int(row[f"attr_id{i}"] or 0), float(row[f"attr_value{i}"] or 0)
            if kind <= 0 or value <= 0:
                continue
            if kind not in ATTR_FIELDS:
                raise KeyError(f"pet_upgrade_info attr_id{i} {kind} maps to no unit field")
            for field in ATTR_FIELDS[kind]:
                out[field] = out.get(field, 0.0) + value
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
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _warn(what: str, status: int, why: str) -> None:
        log.warning("%s would refuse %d (no status field): %s", what, status, why)

    def _locked(player) -> bool:
        return int(player["level"]) < cfg.function_unlock(FUNCTION_PET)

    def _have(pid: int, entry: int) -> int:
        row = conn.execute(
            "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, int(entry))
        ).fetchone()
        return int(row["amount"]) if row else 0

    def _star(pid: int, entry: int) -> int | None:
        row = conn.execute(
            "SELECT star FROM pets WHERE player_id = ? AND entry = ?", (pid, int(entry))
        ).fetchone()
        return None if row is None else int(row["star"])

    def _info(entry: int):
        try:
            return cfg.pet(entry)
        except KeyError:
            return None

    def _short(pid: int, need: dict[int, int]) -> str | None:
        for e, n in need.items():
            if _have(pid, e) < n:
                return f"item {e}: has {_have(pid, e)}, needs {n}"
        return None

    def _pay(session: Session, pid: int, need: dict[int, int]) -> None:
        left = [(e, db.take_item(conn, pid, e, n)) for e, n in sorted(need.items())]
        notify.items_changed(registry, session, left)

    def _heroes_changed(session: Session, pid: int) -> None:
        """The beasts are in every hero's unit (bonus, O-W4-15; summed in
        from C1): push each hero's unit stats and ability."""
        for row in db.heroes_of(conn, pid):
            fields = hero.hero_notify_fields_with_runes(
                registry, cfg, row, hero.runes_of(conn, row), conn=conn
            )
            notify.hero_changed(registry, session, int(row["entry"]), fields)

    # 5_2939 PetNewReq {entry} -> PetNewRes {} (the client inserts star 0)
    def activate(session: Session, req):
        player = _player(session)
        name = "5_2940 PetNewRes"
        res = registry.message_class("PetNewRes")()
        fill_required(res)
        if player is None:
            _warn(name, STATUS_LEVEL, "no player for this session")
            return res
        pid, entry = int(player["id"]), int(req.entry)
        info = _info(entry)
        if _locked(player):
            _warn(name, STATUS_LEVEL, f"player level {player['level']}")
            return res
        if info is None:
            log.warning("%s: %d is no pet_info.model (no language.db code)", name, entry)
            return res
        if _star(pid, entry) is not None:
            _warn(name, STATUS_EXISTS, f"beast {entry} already activated")
            return res
        need = {int(info["item"]): int(info["item_amount"])}
        short = _short(pid, need)
        if short:
            _warn(name, STATUS_NO_ITEMS, short)
            return res
        _pay(session, pid, need)
        conn.execute(
            "INSERT INTO pets (player_id, entry, star) VALUES (?, ?, 0)", (pid, entry)
        )
        conn.commit()
        _heroes_changed(session, pid)
        log.info("player %d activated beast %d for %s", pid, entry, need)
        return res

    # 5_2941 PetUpgradeReq {entry} -> PetUpgradeRes {pet {entry, star}}
    def upgrade(session: Session, req):
        player = _player(session)
        name = "5_2942 PetUpgradeRes"
        if player is None:
            _warn(name, STATUS_LEVEL, "no player for this session")
            res = registry.message_class("PetUpgradeRes")()
            fill_required(res)
            return res
        pid, entry = int(player["id"]), int(req.entry)

        def answer():
            res = registry.message_class("PetUpgradeRes")()
            star = _star(pid, entry)
            if star is not None:
                res.pet.entry, res.pet.star = entry, star
            fill_required(res)
            return res

        info = _info(entry)
        star = _star(pid, entry)
        if _locked(player):
            _warn(name, STATUS_LEVEL, f"player level {player['level']}")
            return answer()
        if info is None or star is None:
            log.warning("%s: beast %d is not owned (no language.db code)", name, entry)
            return answer()
        if star >= int(info["max_star"]):
            _warn(name, STATUS_MAX_STAR, f"beast {entry} at star {star}")
            return answer()
        need = costs(cfg.pet_upgrade(entry, star))
        short = _short(pid, need)
        if short:
            _warn(name, STATUS_NO_ITEMS, short)
            return answer()
        _pay(session, pid, need)
        conn.execute(
            "UPDATE pets SET star = ? WHERE player_id = ? AND entry = ?", (star + 1, pid, entry)
        )
        conn.commit()
        _heroes_changed(session, pid)
        log.info("player %d raised beast %d to star %d for %s", pid, entry, star + 1, need)
        return answer()

    return {
        (5, 2939): activate,
        (5, 2941): upgrade,
    }
