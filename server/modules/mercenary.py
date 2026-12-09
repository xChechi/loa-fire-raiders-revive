"""The guild camp 雇佣兵营地 (guild building 12000): 5_2339 QueryHeroMarketNewReq,
5_2341 HeroRentOutNewReq, 5_2343 HeroCallbackNewReq, 5_2347
QueryAllHeroMarketNewReq, 5_2433 QueryPlayerTeamReq (plan B2 Wave 6, task B5;
O-W6-8, which closes O-W5-10).

A guild of one has no other members whose heroes could be hired. So the
player stations owned heroes for gold and nobody hires the player's heroes
(rent_count 0, rent_incoming 0, renter 0). The hire list offers arena bots'
heroes instead (plan B2 Wave 8 B5, O-W8-9, hire_bots), still empty without
a guild.

What the client reads (Step 1, read-only; paths under
.stock/assets/scripts/app/game/ unless noted):

- The camp (view/ui/sociaty/SociatyCampUI.lua) has two tabs: 我的佣兵, whose
  SociatyCampSelfPanel sends 5_2339 {} on open (sociatycamp/
  SociatyCampSelfPanel.lua:23), and 公会佣兵, whose SociatyCampHerosPanel
  sends 5_2347 {} (sociatycamp/SociatyCampHerosPanel.lua:25).
- The self panel draws Scampdata.rents, which starts as {-1, -1}: **two
  slots only** (model/sociaty/sociatycamp/SociatyCampData.lua:10). viewdata1
  stores rents[pos + 1] for an answer of one or two rents, so `pos` is
  0-based (:48-73), and it reads day_incoming (:49), shown as h20015
  当日雇佣次数获取金币量：$/3000000 (SociatyCampSelfPanel.lua:79-82). That is
  income from being hired, so it is 0 here. Slots 3 and 4 of
  mercenarise_info (VIP 5 / VIP 8, level 50) are never drawn by the stock
  client; the server still gates them.
- One stationed slot (sociatycamp/SociatyCampSelfRender.lua:42-59, 97-102,
  129-152) reads entry, hero_star, hero_quality, hero_level, model (head
  icon), incoming + rent_incoming (累计收入, gold icon), rent_time through
  MMTools:getTimeStr2, which shows now - rent_time (utils/MMTools.lua:
  1073-1094), so **rent_time is the epoch second the hero was stationed**,
  and rent_day_count / MERCENARIES_RENT_TIMES (今日被雇佣次数).
- Station: an empty slot sets Scampdata.torentpos = index - 1 and opens the
  selector (SociatyCampSelfRender.lua:235-239); the pick confirms
  "派出英雄至少驻守营地30分钟，是否派出?" and sends 5_2341 {entry, pos =
  torentpos} (sociatycamp/SociatyCampSelectRender.lua:131-137,
  SociatyCampUI.lua:110-122). The 5_2342 listener writes msg.rent, when
  present, into slot torentpos and reloads the panel
  (sociatycamp/SociatyCampCtr.lua:36-41, SociatyCampData.lua:79-93).
- Callback: the 召回 button refuses locally while now - rent_time < 1800
  ("英雄派出满30分钟后才可召回", SociatyCampSelfRender.lua:204-207), shows
  incoming, rent_count and rent_incoming in an alert (:220-230) and sends
  5_2343 {entry} (:251-254). The 5_2344 listener clears slot rent.pos + 1 and
  returns the hero to the selector **whenever msg.rent is present**
  (SociatyCampCtr.lua:42-47, SociatyCampData.lua:96-110).
- 5_2343's Res is named HeroCallBackNewRes (capital B) while the Req is
  HeroCallbackNewReq, so msgmap.res_key finds no Res: the handler queues
  (5, 2344) itself and returns None. The camp's listener is bound to
  "5_2344" by id (SociatyCampCtr.lua:42), so the queued frame reaches it.
- The hire list: SociatyCampHerosPanel draws msg.rents of 5_2348 (renter_name,
  renter_id, hero_ability, SociatyCampHeroRender.lua:33-60). The hire
  line-up of Divine Ruins (LineFrameHireGuild:showHireList, view/ui/line/
  LineFrameHireGuild.lua:58-67; x04024 without a guild) opens
  SociatyRentLineUI, which sends 5_2347 {op = 1} (view/ui/sociaty/
  SociatyRentLineUI.lua:83) and floats x04020 当前没有可以雇佣的佣兵 only
  when msg.rents is nil (:152-160). That never happens: pbc's decode
  (scripts/protobuf.lua:482-505) backs every message with a default table
  whose repeated fields read as {} (_reader:message_repeated, :122-135), so
  the empty list opens an empty selector with no float (run 20 row 7), in
  the stock game too. `renter` stays 0
  (view/ui/line/LineFrame.lua:951-970).
- 5_2433 {player_id = renter_id, heroes = {entry}} comes only from a hire-list
  row (SociatyCampHeroRender.lua:103); the 5_2434 listener opens the hero
  view of msg.heroes[1] (SociatyCampCtr.lua:53-63). With an empty hire list
  it is not sent in normal play.

No camp Res has a `status` field (allProtos.proto:8683-8743, 5043-5056).
Run 20a (docs/dev-loop.md) showed a refused Res runs the client's success
branch, so a refusal changes nothing, logs a WARNING with its language.db
code and answers the true state:

- 5_2341: HeroRentOutNewRes with the requested slot's current occupant, or
  no `rent` when it is empty (the listener then changes nothing).
- 5_2343: HeroCallBackNewRes **without** `rent`. With the current rent the
  listener would clear the slot (fireHero) while the hero is still there.

language.db codes (opened 01-12-2026): 333569 你还没有加入一个公会, 327941
英雄不存在, 331778 该雇佣兵不存在, 333612 该建筑功能未开放, 333611
雇佣兵召回cd中.

Income (O-W6-8; the two variables are named 驻守收益等级系数 and
驻守收益战力系数 and no Lua computes it): every whole MERCENARIES_DURATION
(60 s) since stationing earns floor(hero_level x MERCENARIES_RENT_ARGS_2 +
hero_power x MERCENARIES_RENT_ARGS_3) gold, at the hero's level and power
now. hero_power is bots.power of the hero's fight unit, the power the arena
compares; ClientHero.ability is npc_info.ability, the same for every hero.
A callback, allowed GUILD_MERCENARIES_CD (1800 s) after stationing, mails
100130 佣兵召回通知 with that gold (category 1).
"""

from __future__ import annotations

import logging
import math
import sqlite3
import time
from typing import Callable

from server.config import Config
from server.modules import bots, hero, mail, notify, team
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.mercenary")

STATUS_NO_GUILD = 333569      # 你还没有加入一个公会
STATUS_NO_HERO = 327941       # 英雄不存在
STATUS_NO_MERCENARY = 331778  # 该雇佣兵不存在
STATUS_SLOT_CLOSED = 333612   # 该建筑功能未开放
STATUS_CALLBACK_CD = 333611   # 雇佣兵召回cd中

MAIL_CALLBACK = 100130        # 佣兵召回通知
GOLD_CATEGORY = 1

# O-W8-9 (closes O-W6-8 alternative B): the hire list offers the bots of the
# six arena ranks just above the player's (ranks 1..6 without an arena row).
HIRE_BOTS = 6


def hire_ranks(conn: sqlite3.Connection, pid: int) -> list[int]:
    """The bot ranks of the hire list, nearest above the player first. Fewer
    than six above (the top of the ladder) are filled with the nearest ranks
    below; the player's own rank holds no bot (otherplayer._bot_at)."""
    row = conn.execute("SELECT rank FROM arena WHERE player_id = ?", (int(pid),)).fetchone()
    if row is None:
        return list(range(1, HIRE_BOTS + 1))
    own = int(row["rank"])
    above = [r for r in range(own - 1, own - 1 - HIRE_BOTS, -1) if r >= 1]
    below = [r for r in range(own + 1, own + 1 + HIRE_BOTS - len(above)) if r <= bots.LADDER]
    return above + below


def hire_bots(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int) -> list:
    """(bot, its strongest hero's ClientFightUnit) for each hire rank; empty
    without a guild (O-W8-9). Strongest is by bots.power at the bot's level,
    which bots.bot stores as the unit's ability."""
    player = conn.execute("SELECT guild_id FROM players WHERE id = ?", (int(pid),)).fetchone()
    if player is None:
        raise KeyError(f"players has no row {pid}")
    if not int(player["guild_id"]):
        return []
    out = []
    for rank in hire_ranks(conn, pid):
        b = bots.bot(registry, cfg, conn, pid, rank)
        heroes = [u for u in b.units if int(u.type) == bots.UNIT_TYPE_HERO]
        out.append((b, max(heroes, key=lambda u: int(u.ability))))
    return out


def _var(cfg: Config, key: str) -> float:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return float(raw)


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def M(name: str):
        return registry.message_class(name)

    def _player(session: Session):
        row = conn.execute(
            "SELECT * FROM players WHERE id = ?", (session.player_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"players has no row {session.player_id}")
        return row

    def _hero(pid: int, entry: int):
        return conn.execute(
            "SELECT * FROM heroes WHERE player_id = ? AND entry = ?", (pid, int(entry))
        ).fetchone()

    def _stationed(pid: int) -> list:
        return list(conn.execute(
            "SELECT pos, hero_entry, since FROM camp WHERE player_id = ? ORDER BY pos",
            (pid,),
        ))

    def _warn(key: str, pid: int, status: int, why: str) -> None:
        log.warning("%s player %d refused %d (no status field): %s", key, pid, status, why)

    def _income(hero_row, since: int, now: float) -> tuple[int, int]:
        """(gold accrued since `since`, the hero's power now)."""
        duration = int(_var(cfg, "MERCENARIES_DURATION"))
        if duration <= 0:
            raise ValueError(f"variables.MERCENARIES_DURATION is {duration}")
        per_level = _var(cfg, "MERCENARIES_RENT_ARGS_2")
        per_power = _var(cfg, "MERCENARIES_RENT_ARGS_3")
        power = bots.power([team.build_fight_unit(registry, cfg, hero_row, 1, conn=conn)])
        per_tick = math.floor(int(hero_row["level"]) * per_level + power * per_power)
        ticks = max(0, int(now) - int(since)) // duration
        return int(per_tick * ticks), power

    def _rent(pid: int, camp_row, now: float):
        """One ClientHeroRentInfoNew for a camp row, its income accrued to now."""
        hero_row = _hero(pid, int(camp_row["hero_entry"]))
        if hero_row is None:
            raise KeyError(
                f"camp of player {pid} holds hero {camp_row['hero_entry']}, which it does not own")
        client = hero.build_client_hero_with_runes(
            registry, cfg, hero_row, hero.runes_of(conn, hero_row), conn=conn)
        incoming, power = _income(hero_row, int(camp_row["since"]), now)
        rent = M("ClientHeroRentInfoNew")(
            entry=int(camp_row["hero_entry"]), incoming=incoming, rent_incoming=0,
            rent_time=int(camp_row["since"]), rent_count=0, pos=int(camp_row["pos"]),
            hero_level=int(client.level), hero_quality=int(client.quality),
            hero_star=int(client.star), hero_ability=int(power), renter_id=0,
            renter_name="", ifUsed=False, rent_day_count=0, model=int(client.model),
        )
        fill_required(rent)
        return rent

    def query(session: Session, req):
        """5_2339: the stationed heroes and day_incoming 0 (hire income)."""
        player = _player(session)
        pid = int(player["id"])
        res = M("QueryHeroMarketNewRes")(day_incoming=0)
        if int(player["guild_id"]):
            now = now_of()
            for r in _stationed(pid):
                res.rents.add().CopyFrom(_rent(pid, r, now))
        fill_required(res)
        return res

    def rent_out(session: Session, req):
        """5_2341 {entry, pos}: station an owned hero in a free, open slot."""
        key = "5_2341"
        player = _player(session)
        pid = int(player["id"])
        entry, pos = int(req.entry), int(req.pos)
        now = now_of()
        res = M("HeroRentOutNewRes")()

        def _refuse(status: int, why: str):
            _warn(key, pid, status, why)
            taken = conn.execute(
                "SELECT pos, hero_entry, since FROM camp WHERE player_id = ? AND pos = ?",
                (pid, pos),
            ).fetchone()
            if taken is not None and int(player["guild_id"]):
                res.rent.CopyFrom(_rent(pid, taken, now))
            fill_required(res)
            return res

        if not int(player["guild_id"]):
            return _refuse(STATUS_NO_GUILD, "not in a guild")
        if _hero(pid, entry) is None:
            return _refuse(STATUS_NO_HERO, f"hero {entry} not owned")
        stationed = _stationed(pid)
        if any(int(r["hero_entry"]) == entry for r in stationed):
            return _refuse(STATUS_NO_MERCENARY, f"hero {entry} already stationed")
        slots = {int(s["idx"]): s for s in cfg.mercenary_slots()}
        slot = slots.get(pos + 1)  # pos is 0-based, mercenarise_info.idx 1-based
        if slot is None:
            return _refuse(STATUS_SLOT_CLOSED, f"no slot at pos {pos}")
        if any(int(r["pos"]) == pos for r in stationed):
            return _refuse(STATUS_SLOT_CLOSED, f"slot {pos} taken")
        if int(player["vip"]) < int(slot["vip_need"]) or int(player["level"]) < int(slot["level_need"]):
            return _refuse(
                STATUS_SLOT_CLOSED,
                f"slot {pos} needs VIP {slot['vip_need']} and level {slot['level_need']}"
                f" (VIP {player['vip']}, level {player['level']})")
        conn.execute(
            "INSERT INTO camp (player_id, pos, hero_entry, since) VALUES (?, ?, ?, ?)",
            (pid, pos, entry, int(now)),
        )
        conn.commit()
        row = conn.execute(
            "SELECT pos, hero_entry, since FROM camp WHERE player_id = ? AND pos = ?",
            (pid, pos),
        ).fetchone()
        res.rent.CopyFrom(_rent(pid, row, now))
        fill_required(res)
        log.info("5_2341 player %d stationed hero %d in camp slot %d", pid, entry, pos)
        return res

    def call_back(session: Session, req):
        """5_2343 {entry}: queues (5, 2344) itself (HeroCallBackNewRes has no
        res_key) and returns None."""
        key = "5_2343"
        player = _player(session)
        pid = int(player["id"])
        entry = int(req.entry)
        now = now_of()
        res = M("HeroCallBackNewRes")()
        row = conn.execute(
            "SELECT pos, hero_entry, since FROM camp WHERE player_id = ? AND hero_entry = ?",
            (pid, entry),
        ).fetchone()
        if row is None or not int(player["guild_id"]):
            _warn(key, pid, STATUS_NO_MERCENARY, f"hero {entry} not stationed")
            fill_required(res)
            session.queue(5, 2344, res)
            return None
        cd = int(_var(cfg, "GUILD_MERCENARIES_CD"))
        if int(now) - int(row["since"]) < cd:
            _warn(key, pid, STATUS_CALLBACK_CD,
                  f"hero {entry} stationed {int(now) - int(row['since'])} s ago, cd {cd} s")
            fill_required(res)
            session.queue(5, 2344, res)
            return None
        rent = _rent(pid, row, now)
        income = int(rent.incoming)
        # One transaction: the mail and the row go together; a raise rolls
        # both back and drops the pushes queued here (c39a546).
        queued = len(session.outbox)
        try:
            mail.deliver(conn, cfg, pid, MAIL_CALLBACK, [(GOLD_CATEGORY, 0, income)],
                         int(now), commit=False)
            conn.execute("DELETE FROM camp WHERE player_id = ? AND pos = ?",
                         (pid, int(row["pos"])))
            notify.mail_arrived(registry, session)
            res.rent.CopyFrom(rent)
            fill_required(res)
            session.queue(5, 2344, res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        log.info("5_2343 player %d called back hero %d from slot %d: %d gold by mail",
                 pid, entry, int(row["pos"]), income)
        return None

    def hire_list(session: Session, req):
        """5_2347 {op}: one rent per hire bot, its strongest hero (O-W8-9);
        empty without a guild. Free: no Lua reads a hire cost (the only
        MERCENARIES_RENT_ARGS_0/1 are 出租收益, the lender's income)."""
        pid = int(_player(session)["id"])
        res = M("QueryAllHeroMarketNewRes")(tech_mercenaries_strengthen_lvl=0)
        for b, unit in hire_bots(registry, cfg, conn, pid):
            res.rents.add(
                entry=int(unit.refer), incoming=0, rent_incoming=0, rent_time=0,
                rent_count=0, pos=0, hero_level=int(unit.level),
                hero_quality=int(unit.quality), hero_star=int(unit.star),
                hero_ability=int(unit.ability), renter_id=b.player_id,
                renter_name=b.nickname, ifUsed=False, rent_day_count=0,
                model=int(unit.model),
            )
        fill_required(res)
        return res

    def _bot_client_hero(unit):
        """The ClientHero of a hire bot's fight unit (5_2433)."""
        entry = int(unit.refer)
        prototype = int(hero.quality_row_for(cfg, entry, int(unit.quality))["prototype"])
        npc_row = cfg.npc(prototype)
        if npc_row is None:
            raise KeyError(f"npc_info has no row for prototype {prototype} (hero {entry})")
        msg = M("ClientHero")(
            id=0, entry=entry, prototype=prototype, quality=int(unit.quality),
            star=int(unit.star), xp=0, level=int(unit.level),
            ability=bots.power([unit]), max_level=int(unit.level),  # O-W17-7
            model=int(unit.model),
        )
        msg.unit.CopyFrom(unit.unit)
        msg.base_unit.CopyFrom(unit.unit)
        msg.spells.extend(unit.spells)
        fill_required(msg)
        return msg

    def query_team(session: Session, req):
        """5_2433 {player_id, heroes}: the player's own listed heroes, or the
        rented hero of a hire bot (O-W8-9); any other id is empty."""
        player = _player(session)
        pid = int(player["id"])
        res = M("QueryPlayerTeamRes")()
        if int(req.player_id) != pid:
            offer = next((u for b, u in hire_bots(registry, cfg, conn, pid)
                          if b.player_id == int(req.player_id)), None)
            for entry in req.heroes:
                if offer is None or int(entry) != int(offer.refer):
                    _warn("5_2433", pid, STATUS_NO_MERCENARY,
                          f"player {int(req.player_id)} rents out no hero {int(entry)}")
                    continue
                res.heroes.add().CopyFrom(_bot_client_hero(offer))
            fill_required(res)
            return res
        for entry in req.heroes:
            row = _hero(pid, int(entry))
            if row is None:
                _warn("5_2433", pid, STATUS_NO_HERO, f"hero {int(entry)} not owned")
                continue
            res.heroes.add().CopyFrom(hero.build_client_hero_with_runes(
                registry, cfg, row, hero.runes_of(conn, row), conn=conn))
        fill_required(res)
        return res

    return {
        (5, 2339): query,
        (5, 2341): rent_out,
        (5, 2343): call_back,
        (5, 2347): hire_list,
        (5, 2433): query_team,
    }
