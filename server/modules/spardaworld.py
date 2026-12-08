"""The island war entry, world map, islands and guild halls (海岛争霸,
function 20080; plan B2 Wave 12 B1): 150_2001, 150_2005, 150_2035, 150_2011,
and settle_at_login for login (wired in C1).

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2001 `type/FunctionType.lua:1752` (`openGuildBattleScene2`, `:1709-1753`;
  not sent when `player.guild_id <= 0`), from the Docks tap
  (`view/scenes/consortiaScene/ConsortiaBuild.lua:240`) and from a fight's
  return (`FunctionType.lua:309-317`);
- 150_2005 `type/FunctionType.lua:919`, only after a 150_2004 with
  `season_state == 2`;
- 150_2035 `view/ui/guildBattle/IslandsUI.lua:143` `{hide, member, level,
  page}` and `:178` (after a 150_2010, `page = 0`, no `hide`);
- 150_2011 `view/scenes/guildBattle/GuildBattleCampsite.lua:192` (a base tap).

Fields the Lua reads:
- 150_2002: only a non-zero status (`FunctionType.lua:909-914`, no
  isRecError, so a header refusal floats).
- 150_2042 (Wave 13 B2, O-W13-5; `FunctionType.lua:972-975`):
  `saveGuildBossTime2(now - 1, endTime)`; queued before 150_2004 while a boss
  window is open (run 28a row a: 150_2002, 150_2042, 150_2004).
- 150_2004 (`FunctionType.lua:915-941`): `status`, `season_state` (2 sends
  150_2005; 3/4 open UI_GUILD_BATTLE_RANK and float x05047/x05046; 1 floats
  x05049). `season_state_end_time` is not read. The push is queued, so it
  leaves after the 150_2002 reply (standing rule 11; reply_last never set).
- 150_2006 (`FunctionType.lua:943-952` → SCENE_GUILD_BATTLE;
  `model/GuildBattleData.lua:117-162`): `lands` sorted by guild_id H32 then
  L32, each `{guild_id, name, island}`; `units` (21 ints), `renter_times`,
  `max_renter_times`, `rob_times`, `rob_amount`, `buy_rob_cost`,
  `buy_rob_times`, `total_buy`. `GuildBattleScene.lua:904-947`
  (checkContinueFight): `state == 1` → dialog x05021 → 150_2015 `{mine}`
  with `mine_island`, `mine_guild`, or 150_2025.
- 150_2036 (`IslandsUI.lua:151-172`): `page`, `total_page` (arrows when
  > 1), `can_mine`, `mine_list` (`islandsUI/IslandsPanel.lua:54-86`, at most 6
  boxes; `islandsUI/IslandsBox.lua:43-174` reads entry, island_level, level,
  nickname, owner.L32, end_time, can_rob, real_ability).
- 150_2012 (`GuildBattleScene.lua:234-237` → UI_SOCIATY_MAIN): `guild`, read
  as `serverInfo.guild` (`SociatyMain.lua:170-180`); own-guild buttons only
  for `guild_id == player.guild_id` (`:519-530`).

Run 27a outcomes in docs/dev-loop.md: (a) and (b) pass, (e) pass, (f) 333840 floats, (g) both halls draw.

Rules: every handler checks sparda.gate first (333569 no guild, 338065 guild
level) in the header, with no load. Then one transaction (standing rule 9):
sparda.load(commit=False), the body, one commit; a refusal after load commits
load's writes; on any error a rollback and the outbox trimmed to its mark.
150_2005 outside state 2 refuses with sparda.write_gate (333846 / 333852).
150_2035 refuses an unknown member 334088 and a level outside 1-4 334113;
150_2011 refuses an unknown guild 334088. No Sparda*Res has a status field,
so every refusal is a header status with an empty Res.

Codes (language.db, verified read-only 03-12-2026): 333569 你还没有加入一个公会,
338065 公会等级不足, 333846 公会战重整中, 333852 公会战赛季结算中, 334088
没有找到公会信息, 334113 阵容不合法.

Imports (standing rule 14): sparda and notify only; no login, arena,
toparena, memory, magic* or tour* module.
"""

from __future__ import annotations

import json
import logging
import math
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import notify, sparda
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardaworld")

LINEUP_INTS = 21                # three teams of angel + six hero slots (settled 10)
LEVELS = range(1, 5)            # the four mine-island levels (settled 2)


def settle_at_login(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
                    now: float) -> int:
    """At login: mail the player's due mines, committed. A no-op without a
    sparda row; never rolls the bot snapshot. Returns the mails sent."""
    row = conn.execute("SELECT 1 FROM sparda WHERE player_id = ?", (int(pid),)).fetchone()
    if row is None:
        return 0
    return sparda.settle(conn, cfg, pid, now, commit=True)


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    # rng is part of the shared handler signature; nothing here draws.
    now_of = clock or time.time
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _run(session: Session, what: str, res_name: str, body):
        """The guild gate, then one transaction around load and
        `body(pid, now, player, row, s, res)`, which returns (status, why) to
        refuse; the load's own writes are kept on a refusal."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(res_name)()
        status, why = sparda.gate(conn, cfg, pid)
        if status:
            session.reply_status = status
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, s, out = sparda.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            status, why = body(pid, now, player, row, s, res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        if status:
            session.reply_status = status
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            res = M(res_name)()
        fill_required(res)
        return res

    def _own_guild_id(player) -> int:
        return int(player["guild_id"])

    def _bot_slot(row, low: int) -> int | None:
        for g in sparda.guilds_of(row):
            if sparda.BOT_GUILD_BASE + int(g["slot"]) == int(low):
                return int(g["slot"])
        return None

    # -- 150_2001 ---------------------------------------------------------

    def queue(session: Session, req):
        """Load, an empty Res, and the queued 150_2004 push (it leaves after
        the reply). The request's guild is ignored: the player's own is used.
        While a boss window is open, 150_2042 {endTime = window end} is queued
        first, whatever the participation (O-W13-5; listener FunctionType.lua:
        972-975 stores the times, no request)."""
        def body(pid, now, player, row, s, res):
            w = sparda.boss_window(cfg, now)
            if w is not None:
                boss = M("SpardaBossComingNotify")(endTime=w.end)
                fill_required(boss)
                session.queue(150, 2042, boss)
            push = M("SpardaConfirmedNotify")(season_state=s.state,
                                              season_state_end_time=s.state_end)
            fill_required(push)
            session.queue(150, 2004, push)
            log.info("150_2001 player %d: season %s state %d", pid, sparda._dmy(s.name),
                     s.state)
            return 0, ""

        return _run(session, "150_2001", "SpardaQueueRes", body)

    # -- 150_2005 ---------------------------------------------------------

    def world(session: Session, req):
        def body(pid, now, player, row, s, res):
            status = sparda.write_gate(s)
            if status:
                return status, f"state {s.state}"
            ints = json.loads(row["defence"]) if row["defence"] else [0] * LINEUP_INTS
            res.match = s.match
            res.lands.extend(sparda.land_infos(registry, conn, pid, row, s))
            res.units.extend(int(x) for x in ints)
            res.ability = (sparda.defence_power(registry, cfg, conn, pid, ints)
                           if any(ints) else 0)
            ses = sparda.session_of(row)
            if ses:
                mine = sparda.bot_mine_by_id(cfg, row, s, ses["mine"], now)
                if mine is None:
                    raise ValueError(f"sparda session mine {ses['mine']} does not decode")
                res.state, res.mine, res.mine_island = 1, int(mine["id"]), int(mine["island"])
                res.mine_guild.CopyFrom(M("ClientUint64")(
                    H32=sparda.DISTRICT, L32=sparda.BOT_GUILD_BASE + int(mine["slot"])))
                res.cd = int(ses["cd"])
            else:
                res.state = 0
            res.renter_times, res.max_renter_times = 0, 0       # O-W12-9
            c = sparda.counters(cfg, row, int(player["vip"]), now)
            res.rob_times, res.rob_amount = c["rob_times"], c["rob_amount"]
            res.buy_rob_cost = c["next_cost"] if c["buy_times"] < c["total_buy"] else 0
            res.buy_rob_times = c["buy_times"]
            res.total_buy = c["total_buy"]
            return 0, ""

        return _run(session, "150_2005", "SpardaWorldRes", body)

    # -- 150_2035 ---------------------------------------------------------

    def land(session: Session, req):
        def body(pid, now, player, row, s, res):
            h32, low = int(req.member.H32), int(req.member.L32)
            own = _own_guild_id(player)
            slot = _bot_slot(row, low) if h32 == sparda.DISTRICT else None
            is_own = h32 == sparda.DISTRICT and low == own
            if not is_own and slot is None:
                return sparda.STATUS_NO_GUILD_INFO, f"member {h32}/{low} is no guild of the room"
            level = int(req.level)
            if level not in LEVELS:
                return sparda.STATUS_BAD_LINEUP, f"level {level} outside 1-4"
            if is_own:
                island = sparda.mine_islands(cfg, sparda.OWN_BASE)[level]
                owned = sparda.own_mines(conn, pid)
                owner = sparda.player_owner(conn, pid)
                mines = [sparda.mine_info(registry, cfg, sparda.own_mine_dict(m), owner, own,
                                          [], now)
                         for m in owned if int(m["island"]) == island]
                limit = sparda._int(cfg, sparda.MAX_POINTS_KEY)
                can_mine = (not mines and len(owned) < limit
                            and s.state == sparda.STATE_OPEN)
            else:
                robbed = json.loads(row["robbed"] or "[]")
                mines = []
                for member in range(1, sparda.BOT_MEMBERS + 1):
                    m = sparda.bot_mine(cfg, row, s, slot, member, level, now)
                    if m is None:
                        continue
                    owner = sparda.bot_owner(sparda.member_of(row, slot, member))
                    mines.append(sparda.mine_info(registry, cfg, m, owner, low, robbed, now))
                can_mine = False
            count = len(mines)
            if req.hide:
                mines = [m for m in mines if m.can_rob]
            total = max(1, math.ceil(len(mines) / sparda.PAGE))
            page = int(req.page)
            if not 1 <= page <= total:
                page = 1
            res.member.CopyFrom(M("ClientUint64")(H32=h32, L32=low))
            res.level, res.page, res.total_page = level, page, total
            res.mine_count, res.can_mine = count, can_mine
            res.mine_list.extend(mines[(page - 1) * sparda.PAGE:page * sparda.PAGE])
            return 0, ""

        return _run(session, "150_2035", "SpardaLandRes", body)

    # -- 150_2011 ---------------------------------------------------------

    def guild_island(session: Session, req):
        def body(pid, now, player, row, s, res):
            h32, low = int(req.guild_id.H32), int(req.guild_id.L32)
            base = (sparda.guild_base(registry, conn, cfg, pid, row, low, now)
                    if h32 == sparda.DISTRICT else None)
            if base is None:
                return sparda.STATUS_NO_GUILD_INFO, f"guild {h32}/{low} is no guild of the room"
            res.guild.CopyFrom(base)
            return 0, ""

        return _run(session, "150_2011", "SpardaGuildIslandRes", body)

    return {
        (150, 2001): queue,
        (150, 2005): world,
        (150, 2035): land,
        (150, 2011): guild_island,
    }
