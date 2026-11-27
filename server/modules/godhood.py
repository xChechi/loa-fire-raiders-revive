"""Divinity (神格, function 90110, level 66): 5_2823 HeroGodhoodQueryReq and
5_2825 HeroGodhoodUpgradeReq, plan B2 Wave 4, task B6 (O-W4-14).

What the client reads (step 1; view/ui/godhead/ unless named):

- The function is FunctionType.GOD_HEAD = 90110 (type/FunctionType.lua:202),
  opened through openUIById (:1641-1642); functions.db unlock_level 66.
- Opening the panel sends 5_2823 {} (GodheadUICtrl.lua:20), and again when
  the hero list is asked for with no data yet (:31-36). 5_2824 {heroes[]}
  goes through getHeroListData (:68-71, :140-166), which pairs every
  HeroInfo with g_roleData:getHeroByEntry(entry): an entry the player does
  not own has no heroInfo, so the list is the owned heroes only (O-W4-14:
  every owned hero). The order does not matter: GodHeadHeroList.lua:104-120
  sorts by hero level, star, quality, entry.
- HeroInfo {entry, ability, hero_godhood[]} (proto comment :122-138). The
  client indexes hero_godhood by array position: hero_godhood[i] is godhead
  i - 1 (isOpenNextIndexFun :216-219, getCurGrowUpGod :251-253,
  GodheadSelectPanel.lua:249), so all six are sent in idx order 0..5.
- HERO_GODHOOD_UNLOCK_LEVEL "20|30|40|50|60|70" split on '|' (getTopLevelAry
  :198-207, GodheadInfoPanel.lua:101-110) is both godhead i's top level and
  the gate of godhead i + 1: GodheadSelectPanel.lua:244-256 isLockByIndex,
  index 1 is never locked, index i is locked unless hero_godhood[i - 1].level
  >= top[i - 1]; a locked cell floats h15026 前一个神格达到满级才能开放 and
  sends nothing (:174-177). GodHeadHeroCell.lua:90-118 and
  roleDetailInfo/RoleDetailDataHelp.lua:57-78 walk the same lock.
- GodheadInfoPanel:getShowData (GodheadInfoPanel.lua:170-206): the row is
  hero_godhood_info (idx, level, star) of the selected godhead (getDBdata
  :694-704), or (idx, 0, star) once level >= top (:182-186; no row exists at
  the top level). The attribute NAMES come from the row's property_id0..3 /
  special_id0..1 (:197-198), the VALUES from the server's property0..3 /
  special0..1 (:199-200), so the server sends the stats; need_gold and
  need_godhood_stone of that row are the cost shown (:202-203).
- dealWithTopLevel (:112-149): level >= top is the maximum (h15027
  神格已达最高等级), the cost panel hides and both buttons grey out.
- clickCallBack (:433-483): at the maximum nothing is sent (:434-439);
  isCanOffer (:677-692) checks item 2300 first (2: h15029 神格晶石不足) and
  gold second (1: h15016 金币不足), and only result 0 sends 5_2825 {entry,
  idx = selectIndex - 1, query = etype} (:464-466). etype 1 is the 升星 /
  升级 button (:400-409; its title is 升级 when starNum >= 8, :623-627), 2 is
  一键升级 (:412-422). starTotalNum is 8 (:37).
- 5_2826 {hero} (GodheadUICtrl.lua:77-105): refreshData (:187-195) replaces
  the stored HeroInfo of that entry with msg.hero; isOpenNextIndexFun
  (:210-228) floats h15019 "$ 神格开启." when godhead i's level crosses top[i];
  isLevelUpFun (:230-245) picks the level-up animation (any godhead's level
  rose) over the star one (GodheadInfoPanel.lua:776-825); abilityChange
  shows old and new HeroInfo.ability (:101).

The table (full scan; id is NULL on all 2,430 rows, keyed (idx, level,
star)): godhead idx has levels 0..top-1, each with stars 0..8 (20+30+...+70
levels x 9 = 2,430). The values are cumulative totals (property0 of idx 0
climbs 1 -> 11 from (0, 0) to (19, 8)). One step pays the current row's
need_gold and need_godhood_stone of item 2300 and moves star 0 -> 8, then
from star 8 to (level + 1, 0). The step from (top - 1, 8) reaches (top, 0),
which opens the next godhead. A godhead at its top has no row of its own: it
keeps the stats of its last row (idx, top - 1, 8).

Status: neither Res has a status field, so a refusal changes nothing, logs
a WARNING with its language.db code and answers the current HeroInfo. 5_2826
is not empty: the client takes msg.hero as the new state, so answering the
stored state keeps it right. No Res here is applied locally by the client.
The client's own pre-checks (locked cell, maximum, stones, gold, above) mean
a refusal only follows input the stock client never sends.

language.db codes (table language); no code names 神格:
- 327937 金币不足 (gold short)
- 327941 英雄不存在 (hero not owned)
- 327942 没有足够道具 (item 2300 short)
- 327957 未满足此玩法的等级 (player below function 90110's level)
- 327963 功能暂未开放 (godhead locked: the previous one is below its top)
- 328962 已经是当前最高等级 (godhead at its top level)
- 331023 非法的操作序列 (idx outside 0..5 or query not 1|2)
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

log = logging.getLogger("loa.godhood")

FUNCTION = 90110                 # FunctionType.GOD_HEAD (FunctionType.lua:202)
STONE_ITEM = 2300                # 神格晶石 (GodheadInfoPanel.lua:598, 679)
GODHEADS = 6                     # GodheadInfoPanel.MAX_NUM (GodheadInfoPanel.lua:17)
TOP_STAR = 8                     # starTotalNum (GodheadInfoPanel.lua:37)
QUERY_ONE, QUERY_ALL = 1, 2      # 1 升级, 2 一键升级 (GodheadInfoPanel.lua:425)

STATUS_NO_GOLD = 327937          # language.db 金币不足
STATUS_NO_HERO = 327941          # language.db 英雄不存在
STATUS_NO_ITEMS = 327942         # language.db 没有足够道具
STATUS_FUNCTION_LOCKED = 327957  # language.db 未满足此玩法的等级
STATUS_LOCKED = 327963           # language.db 功能暂未开放
STATUS_TOP = 328962              # language.db 已经是当前最高等级
STATUS_BAD_REQUEST = 331023      # language.db 非法的操作序列


def top_levels(cfg: Config) -> list[int]:
    """HERO_GODHOOD_UNLOCK_LEVEL split on '|' (getTopLevelAry,
    GodheadUICtrl.lua:198-207); a missing or short value raises."""
    raw = cfg.variable("HERO_GODHOOD_UNLOCK_LEVEL")
    if not raw:
        raise KeyError("variables has no HERO_GODHOOD_UNLOCK_LEVEL")
    tops = [int(part) for part in raw.split("|")]
    if len(tops) != GODHEADS:
        raise ValueError(f"HERO_GODHOOD_UNLOCK_LEVEL {raw!r} has not {GODHEADS} levels")
    return tops


def states(conn: sqlite3.Connection, pid: int, hero: int) -> list[tuple[int, int]]:
    """(level, star) of godheads 0..5; a godhead with no row is (0, 0)."""
    out = [(0, 0)] * GODHEADS
    for row in conn.execute(
        "SELECT idx, level, star FROM godhood WHERE player_id = ? AND hero = ?",
        (int(pid), int(hero)),
    ):
        out[int(row["idx"])] = (int(row["level"]), int(row["star"]))
    return out


def is_open(tops: list[int], st: list[tuple[int, int]], idx: int) -> bool:
    """isLockByIndex (GodheadSelectPanel.lua:244-256): godhead 0 is always
    open, godhead i once godhead i - 1 reached its top level."""
    return idx == 0 or st[idx - 1][0] >= tops[idx - 1]


def stats_row(cfg: Config, tops: list[int], idx: int, level: int, star: int):
    """The row whose cumulative values the godhead shows: its own, or at the
    top level (no row exists there) the last row (idx, top - 1, 8)."""
    if level >= tops[idx]:
        return cfg.hero_godhood(idx, tops[idx] - 1, TOP_STAR)
    return cfg.hero_godhood(idx, level, star)


def _pairs(row) -> list[tuple[int, float]]:
    return [(int(row[f"property_id{k}"] or 0), float(row[f"property{k}"] or 0))
            for k in range(4)] + \
           [(int(row[f"special_id{k}"] or 0), float(row[f"special{k}"] or 0))
            for k in range(2)]


def bonus(conn: sqlite3.Connection, cfg: Config, hero_row) -> dict[str, float]:
    """O-W4-14: per open godhead, the current row's property0..3 on
    property_id0..3 and special0..1 on special_id0..1, on the unit fields
    signet.ATTR_FIELDS names (ids 1, 3, 5, 9, 10, 11, 12, 14, 16 in the
    table). Locked godheads add nothing, and nothing is added while the
    player is below function 90110's level. An id outside the map with a
    non-zero value raises."""
    pid = int(hero_row["player_id"])
    player = conn.execute("SELECT level FROM players WHERE id = ?", (pid,)).fetchone()
    if player is None or int(player["level"]) < cfg.function_unlock(FUNCTION):
        return {}
    tops = top_levels(cfg)
    st = states(conn, pid, int(hero_row["entry"]))
    out: dict[str, float] = {}
    for idx in range(GODHEADS):
        if not is_open(tops, st, idx):
            continue
        row = stats_row(cfg, tops, idx, *st[idx])
        for kind, value in _pairs(row):
            if not value:
                continue
            if kind not in ATTR_FIELDS:
                raise ValueError(
                    f"hero_godhood_info ({idx}, {st[idx]}) has attribute {kind}, "
                    "which has no unit field")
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

    def _stones(pid: int) -> int:
        row = conn.execute(
            "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
            (pid, STONE_ITEM),
        ).fetchone()
        return int(row["amount"]) if row else 0

    def _hero_info(row):
        """HeroInfo {entry, ability, hero_godhood[6]} of one heroes row."""
        tops = top_levels(cfg)
        st = states(conn, int(row["player_id"]), int(row["entry"]))
        built = hero_mod.build_client_hero_with_runes(
            registry, cfg, row, hero_mod.runes_of(conn, row), conn=conn
        )
        info = registry.message_class("HeroInfo")(
            entry=int(row["entry"]), ability=int(built.ability))
        for idx, (level, star) in enumerate(st):
            god = info.hero_godhood.add(idx=idx, level=level, star=star)
            if not is_open(tops, st, idx):
                continue
            src = stats_row(cfg, tops, idx, level, star)
            for k in range(4):
                setattr(god, f"property{k}", float(src[f"property{k}"] or 0))
            for k in range(2):
                setattr(god, f"special{k}", float(src[f"special{k}"] or 0))
        return info

    def _warn(name: str, status: int, why: str) -> None:
        log.warning("%s would refuse %d (no status field): %s", name, status, why)

    # 5_2823 HeroGodhoodQueryReq {} -> 5_2824 {heroes[]}
    def query(session: Session, req):
        name = "5_2823 HeroGodhoodQueryRes"
        res = registry.message_class("HeroGodhoodQueryRes")()
        player = _player(session)
        if player is not None:
            pid = int(player["id"])
            session.player_id = pid
            unlock = cfg.function_unlock(FUNCTION)
            if int(player["level"]) < unlock:
                _warn(name, STATUS_FUNCTION_LOCKED, f"player level {player['level']} < {unlock}")
            for row in db.heroes_of(conn, pid):
                res.heroes.append(_hero_info(row))
        fill_required(res)
        return res

    def _res(row=None, entry: int = 0):
        res = registry.message_class("HeroGodhoodUpgradeRes")()
        if row is not None:
            res.hero.CopyFrom(_hero_info(row))
        else:
            res.hero.entry = int(entry)
        fill_required(res)
        return res

    # 5_2825 HeroGodhoodUpgradeReq {entry, idx 0-5, query 1|2} -> 5_2826 {hero}
    def upgrade(session: Session, req):
        name = "5_2825 HeroGodhoodUpgradeRes"
        player = _player(session)
        entry, idx, mode = int(req.entry), int(req.idx), int(req.query)
        row = None if player is None else _hero(int(player["id"]), entry)
        if row is None:
            _warn(name, STATUS_NO_HERO, f"hero {entry} not owned")
            return _res(entry=entry)
        pid = int(player["id"])
        session.player_id = pid
        unlock = cfg.function_unlock(FUNCTION)
        if int(player["level"]) < unlock:
            _warn(name, STATUS_FUNCTION_LOCKED, f"player level {player['level']} < {unlock}")
            return _res(row)
        if not 0 <= idx < GODHEADS or mode not in (QUERY_ONE, QUERY_ALL):
            _warn(name, STATUS_BAD_REQUEST, f"idx {idx} query {mode}")
            return _res(row)
        tops = top_levels(cfg)
        st = states(conn, pid, entry)
        if not is_open(tops, st, idx):
            _warn(name, STATUS_LOCKED, f"hero {entry} godhead {idx}: godhead {idx - 1} at"
                  f" level {st[idx - 1][0]} < {tops[idx - 1]}")
            return _res(row)
        level, star = st[idx]
        if level >= tops[idx]:
            _warn(name, STATUS_TOP, f"hero {entry} godhead {idx} at level {level}")
            return _res(row)

        # Walk the steps in memory, checking each like isCanOffer (stones
        # first, then gold, GodheadInfoPanel.lua:677-692); write once.
        stones, gold = _stones(pid), int(player["gold"])
        need_stones = need_gold = steps = 0
        while level < tops[idx]:
            cost = cfg.hero_godhood(idx, level, star)
            add_stones = int(cost["need_godhood_stone"] or 0)
            add_gold = int(cost["need_gold"] or 0)
            short = None
            if stones < need_stones + add_stones:
                short = (STATUS_NO_ITEMS, f"needs {add_stones} of {STONE_ITEM}, has"
                         f" {stones - need_stones}")
            elif gold < need_gold + add_gold:
                short = (STATUS_NO_GOLD, f"needs {add_gold} gold, has {gold - need_gold}")
            if short is not None:
                if not steps:
                    _warn(name, short[0], f"hero {entry} godhead {idx} ({level}, {star}) "
                          + short[1])
                break
            need_stones += add_stones
            need_gold += add_gold
            steps += 1
            if star < TOP_STAR:
                star += 1
                levelled = False
            else:
                level, star = level + 1, 0
                levelled = True
            if mode == QUERY_ONE or levelled:
                break
        if not steps:
            return _res(row)

        # Everything is validated: write.
        stones_left = db.take_item(conn, pid, STONE_ITEM, need_stones) if need_stones \
            else stones
        if need_gold:
            db.spend(conn, pid, gold=need_gold)
        conn.execute(
            "INSERT INTO godhood (player_id, hero, idx, level, star) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(player_id, hero, idx) DO UPDATE SET level = excluded.level,"
            " star = excluded.star",
            (pid, entry, idx, level, star),
        )
        conn.commit()
        if need_stones:
            notify.items_changed(registry, session, [(STONE_ITEM, stones_left)])
        if need_gold:
            notify.player_changed(registry, session, {"gold": gold - need_gold})
        fresh = _hero(pid, entry)
        notify.hero_changed(registry, session, entry, hero_mod.hero_notify_fields_with_runes(
            registry, cfg, fresh, hero_mod.runes_of(conn, fresh), conn=conn
        ))
        log.info("player %d: hero %d godhead %d %s -> (%d, %d) in %d steps for %d gold,"
                 " %dx %d", pid, entry, idx, st[idx], level, star, steps, need_gold,
                 need_stones, STONE_ITEM)
        return _res(fresh)

    return {(5, 2823): query, (5, 2825): upgrade}
