"""Upgrade soul (升灵, 5_2883), plan B2 Wave 4, task B1.

What the client reads (step 1; view/ui/roleUI/ unless named):

- The panel is RoleCostStonePanel. initData reads ClientHero.upgrade_soul_idx
  and upgrade_soul_level as the current (idx, level) and the whole
  upgrade_soul_info table (RoleCostStonePanel.lua:42-54).
- getCurData is the row whose idx/level equal the hero's; with no such row it
  falls back to dbList[1] (RoleCostStonePanel.lua:66-77). O-W4-17 default: a
  hero with no row starts at (idx 1, level 0), the heroes column defaults
  (server/db.py ADDED_COLUMNS), which is row 1.
- The bonus shown is every row with idx < current idx, or the same idx and
  level < current level, summed by property_id (getAddAttrInfo,
  RoleCostStonePanel.lua:79-106). Ids run 1..101 in (idx, level) order, so
  that is every row before the current one.
- The cost is the CURRENT row's soul_stone_cost of the hero's own soul stone,
  hero_info.item (getSoulStoneByEntry, RoleCostStonePanel.lua:670-681), and
  item_cost of item 2600 (isCanOffer, RoleCostStonePanel.lua:154-184; the
  cost panel, :418-483).
- The button (RoleCostStonePanel.lua:287-325): isMaxLevel (no dbList[id + 1],
  :779-783) floats h20009 到最高级了 and sends nothing; isCanOffer false
  floats h20010 "$ $ 不足" (or offers the arena shop when item 2600 is short)
  and sends nothing; else it sends 5_2883 {hero_entry = self.entry} (:313).
- 5_2884 UpgradeSoulRes {soul_idx, soul_level} (:625-649): the listener plays
  the effect, calls g_roleData:updateHeroSoulInfo(entry, soul_idx,
  soul_level) (model/RoleData.lua:2523-2529, sets the two ClientHero fields)
  and redraws from them. INFO_CHANGE_NTF_ITEM redraws the cost panel
  (:651-653).
- The panel opens from the star-up button (RoleUpStarPanel.lua:220-262) when
  the hero has no hero_growth row for star + 1 (:237-247) or when star >= 5
  and the soul stones held are below star_up_cost (:254-259). That button is
  the only star gate; there is no function row. The server does not gate on
  star (plan settled point 1) and logs a DEBUG line below star 5.

Status: UpgradeSoulRes has no status field, so a refusal changes nothing,
logs a WARNING with its language.db code and answers the current (idx,
level). The client applies the answer as the new state, so answering the
stored state keeps it right. The client's own pre-checks (max level, both
costs, above) mean a refusal only follows input the stock client never sends.

language.db codes (table language):
- 327941 英雄不存在 (unknown hero)
- 327942 没有足够道具 (soul stones or item 2600 short)
- 338152 升灵等级已经达到上限 (at row 101, the last row)
"""

from __future__ import annotations

import logging
import sqlite3

from server import db
from server.config import Config
from server.modules import hero as hero_mod
from server.modules import notify
from server.modules.signet import ATTR_FIELDS
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.upgradesoul")

SOUL_ITEM = 2600                 # 英雄升灵石 (RoleCostStonePanel.lua:161)
STAR_SHOWN = 5                   # RoleUpStarPanel.lua:255, the client's gate

STATUS_NO_HERO = 327941          # language.db 英雄不存在
STATUS_NO_ITEMS = 327942         # language.db 没有足够道具
STATUS_MAX = 338152              # language.db 升灵等级已经达到上限


def _position(cfg: Config, hero_row) -> tuple[list, int]:
    """(the ladder, the 0-based index of the hero's current row). A stored
    (idx, level) with no row raises KeyError (cfg.upgrade_soul)."""
    ladder = cfg.upgrade_souls()
    current = cfg.upgrade_soul(int(hero_row["upgrade_soul_idx"]),
                               int(hero_row["upgrade_soul_level"]))
    return ladder, int(current["id"]) - 1


def bonus(conn: sqlite3.Connection, cfg: Config, hero_row) -> dict[str, float]:
    """Σ property of every row before the current one, by property_id, on the
    unit fields signet.ATTR_FIELDS names (getAddAttrInfo,
    RoleCostStonePanel.lua:79-106). A property_id outside that map with a
    non-zero property raises."""
    ladder, at = _position(cfg, hero_row)
    out: dict[str, float] = {}
    for row in ladder[:at]:
        kind, value = int(row["property_id"] or 0), float(row["property"] or 0)
        if not value:
            continue
        if kind not in ATTR_FIELDS:
            raise ValueError(
                f"upgrade_soul_info {row['id']} has property_id {kind}, which has no unit field")
        for field in ATTR_FIELDS[kind]:
            out[field] = out.get(field, 0.0) + value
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

    def _res(idx: int = 0, level: int = 0):
        res = registry.message_class("UpgradeSoulRes")(soul_idx=int(idx), soul_level=int(level))
        fill_required(res)
        return res

    def _have(pid: int, entry: int) -> int:
        row = conn.execute(
            "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, int(entry))
        ).fetchone()
        return int(row["amount"]) if row else 0

    # 5_2883 UpgradeSoulReq {hero_entry} -> {soul_idx, soul_level}
    def upgrade(session: Session, req):
        name = "5_2883 UpgradeSoulRes"
        player = _player(session)
        entry = int(req.hero_entry)
        row = None if player is None else _hero(int(player["id"]), entry)
        if row is None:
            log.warning("%s would refuse %d (no status field): hero %d not owned",
                        name, STATUS_NO_HERO, entry)
            return _res()
        pid = int(player["id"])
        session.player_id = pid
        idx, level = int(row["upgrade_soul_idx"]), int(row["upgrade_soul_level"])
        if int(row["star"]) < STAR_SHOWN:
            log.debug("%s: hero %d at star %d (the client shows 升灵 from star %d)",
                      name, entry, int(row["star"]), STAR_SHOWN)
        ladder, at = _position(cfg, row)
        if at + 1 >= len(ladder):
            log.warning("%s would refuse %d (no status field): hero %d at (%d, %d), row %d",
                        name, STATUS_MAX, entry, idx, level, at + 1)
            return _res(idx, level)
        current, nxt = ladder[at], ladder[at + 1]
        info = cfg.hero(entry)
        if info is None:
            raise KeyError(f"hero_info has no row for hero {entry}")
        stone = int(info["item"])
        need = {}
        for item_entry, amount in ((stone, int(current["soul_stone_cost"] or 0)),
                                   (SOUL_ITEM, int(current["item_cost"] or 0))):
            if amount:
                need[item_entry] = need.get(item_entry, 0) + amount
        short = {e: (_have(pid, e), n) for e, n in need.items() if _have(pid, e) < n}
        if short:
            log.warning("%s would refuse %d (no status field): hero %d at (%d, %d) needs %s,"
                        " has/needs %s", name, STATUS_NO_ITEMS, entry, idx, level, need, short)
            return _res(idx, level)

        # Everything is validated: write.
        pairs = [(e, db.take_item(conn, pid, e, n)) for e, n in need.items()]
        new_idx, new_level = int(nxt["idx"]), int(nxt["level"])
        conn.execute(
            "UPDATE heroes SET upgrade_soul_idx = ?, upgrade_soul_level = ? WHERE id = ?",
            (new_idx, new_level, int(row["id"])),
        )
        conn.commit()
        if pairs:
            notify.items_changed(registry, session, pairs)
        fresh = _hero(pid, entry)
        fields = hero_mod.hero_notify_fields_with_runes(
            registry, cfg, fresh, hero_mod.runes_of(conn, fresh), conn=conn
        )
        notify.hero_changed(registry, session, entry, {
            **fields, "upgrade_soul_idx": new_idx, "upgrade_soul_level": new_level,
        })
        log.info("player %d: hero %d upgrade soul (%d, %d) -> (%d, %d) for %s",
                 pid, entry, idx, level, new_idx, new_level, need)
        return _res(new_idx, new_level)

    return {(5, 2883): upgrade}
