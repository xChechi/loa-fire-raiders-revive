"""Island war mines (海岛争霸, function 20080; plan B2 Wave 12 B2): 150_2057,
150_2009, 150_2029, 150_2015, 150_2067, 150_2075. Registered in C1.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2057 `view/ui/guildBattle/islandsUI/IslandsBox.lua:138` (the empty
  box, `{level = self.type}`);
- 150_2009 `view/ui/guildBattle/islandsUI/IslandsSelectedGatherBox.lua:119`
  (`{island = self.island_id, entry = self.data.entry}`);
- 150_2029 `view/ui/guildBattle/guildBattleMyIsland/GuildBattleMyIslandPanel.lua:163,
  203, 219, 418`, `view/scenes/GuildBattleScene.lua:210`,
  `view/ui/guildBattle/GuildMiningAllPanel.lua:46`;
- 150_2015 `view/ui/guildBattle/islandsUI/IslandsPanel.lua:107`,
  `view/scenes/GuildBattleScene.lua:926, 939` (continuing a robbing session);
- 150_2067 `view/ui/guildBattle/islandsUI/IslandsBox.lua:172`,
  `view/ui/guildBattle/GuildMiningItem.lua:170` (`{mineId}`);
- 150_2075 `view/ui/guildBattle/GuildMiningAllPanel.lua:263` (`{islands =
  [mine island entries, the keys of cellInfoList, :43], lasttime = 3/6/12}`,
  `:240-264`).

Fields the Lua reads (view/ui/guildBattle/ unless noted):
- 150_2058: nil `mineList` floats w03009 (`islandsUI/IslandsPanel.lua:92-101`);
  three boxes (`islandsUI/IslandsSelectedGatherPanel.lua:101-109`), each reads
  `entry` (→ sparda_efficiency), `last_time` + w03007 小时, `resource_type`/
  `resource_refer` (the drop icon), `expect_output`, `expect_exploit`
  (`islandsUI/IslandsSelectedGatherBox.lua:36-114`).
- 150_2010: floats w03002 and closes (`IslandsSelectedGatherPanel.lua:80-85`);
  IslandsUI re-sends 150_2035 page 0 (`IslandsUI.lua:176-179`), the my-island
  panel re-sends 150_2029 (`GuildBattleMyIslandPanel.lua:417-419`, isRecError).
- 150_2030 (`GuildBattleMyIslandPanel.lua:251-364, 413`, isRecError true):
  `mines` sorted with no nil check (`:268-273`), `occupy_limit`
  (`notInCount`, the VIP upsell rows), `award_time` (0 → no ad timer), per
  mine `island_level` (`mineList[island_level]`, `:320`), and the item
  (`guildBattleMyIsland/GuildBattleMyIslandItem.lua:13-155`): `island` (a
  sparda_island_info entry), `Guild`, `rest_output`, `rob_num`, `end_time`.
- 150_2016 (`islandsChallengeUI` / `IslandsChallengeUI.lua:26-266, 396-436`):
  `defender`, `defender_teams[n].army + 1` (box n), the angel's `entry` as
  angel_entry (`islandsChallengeUI/IslandsChallengeSelectedBox.lua:62-63`),
  own mine → `total_output`/`total_exploit` with no attack button, else
  `mine_rob`/`exploit`; `cd` absolute; `rob_times`/`rob_amount`; the buy
  alert shows `cost` and `buy_times`/`total_buy`.
- 150_2068: the scene and the quick-mine panel re-send 150_2029
  (`GuildBattleScene.lua:208-212`, `GuildMiningAllPanel.lua:44-47`);
  IslandsUI re-sends 150_2035 (`IslandsUI.lua:182-186`).
- 150_2076: floats h01005 and redraws from `mines`, so `mines` is every
  owned mine (`GuildMiningAllPanel.lua:37-41, 168-215`).

Run 27a outcomes in docs/dev-loop.md: (a) and (b) pass, (e) pass, (f) 333840 floats, (g) both halls draw.

Rules (O-W12-5/6): the player mines only on its own base's four islands
(13000; a bot guild's island is 338010, sparda.open_mine does not check the
base), one mine per island (334081), at most SPARDA_PLAYER_MAX_POINTS open
(333850), with a defence line-up holding at least one hero (334111). A
mine's numbers come from the defence power at its start. 150_2075 is all or
nothing: the first failing island's code, nothing opened. A cancel pays
nothing (x06034). 150_2029 is never refused (standing rule 2): a gate
refusal answers an empty list, and a failed load is rolled back, logged at
ERROR and answered with an empty list and status 0 (the one fail-soft path).

Codes (language.db, verified read-only 03-12-2026; no Sparda*Res has a
status field, so every refusal goes in the header via session.reply_status):
333569 你还没有加入一个公会, 333846 公会战重整中, 333850 占领的矿点数达到上限,
333852 公会战赛季结算中, 334081 矿已被自己占领, 334111 没有防守阵容, 334112
矿点生产结束, 334113 阵容不合法, 338010 没有多余的资源点可供开采, 338065
公会等级不足.

One transaction per handler (standing rule 9): sparda.load(commit=False),
the body, one commit (a refusal after load commits load's writes); on any
error a rollback and the outbox trimmed to its mark. Imports (standing rule
14): db, sparda, tournament and notify only; no login, arena, toparena,
memory, magic* or tour* handler module.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import notify, sparda, tournament
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardamine")

LEVELS = (1, 2, 3, 4)                   # settled 2: one mine island per level
QUICK_HOURS = (3, 6, 12)                # GuildMiningAllPanel.lua:145-148, 246-247
LINEUP_INTS = tournament.TEAMS * sparda.TEAM_SIZE


def _max_points(cfg: Config) -> int:
    """SPARDA_PLAYER_MAX_POINTS, read fail-loud (settled 6)."""
    raw = cfg.variable(sparda.MAX_POINTS_KEY)
    if raw in (None, ""):
        raise KeyError(f"variables.{sparda.MAX_POINTS_KEY} is missing")
    return int(float(raw))


def _defence(row) -> list[int]:
    """The stored defence line-up, or 21 zeros."""
    return [int(x) for x in json.loads(row["defence"])] if row["defence"] else [0] * LINEUP_INTS


def _has_hero(ints) -> bool:
    return any(int(e) for t in tournament.teams_from_units(ints) for e in t["heros"])


def _land_status(cfg: Config, island: int, entry_level: int, taken: set, count: int,
                 has_hero: bool) -> tuple[int, str]:
    """The 150_2009 checks of one island, in order; `count` is the number of
    open mines once this one is added."""
    own = sparda.mine_islands(cfg, sparda.OWN_BASE)
    level = next((lv for lv, e in own.items() if e == int(island)), None)
    if level is None:
        return sparda.STATUS_NO_FREE_POINT, f"island {island} is not on base {sparda.OWN_BASE}"
    if int(entry_level) != level:
        return sparda.STATUS_BAD_LINEUP, f"island {island} is level {level}, not {entry_level}"
    if int(island) in taken:
        return sparda.STATUS_OWN_MINE, f"island {island} already has a mine"
    limit = _max_points(cfg)
    if count > limit:
        return sparda.STATUS_POINTS_FULL, f"{count} mines would exceed {limit}"
    if not has_hero:
        return sparda.STATUS_NO_DEFENCE, "the defence line-up has no hero"
    return sparda.STATUS_OK, ""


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

    def _run(session: Session, what: str, res_name: str, body, write: bool = False):
        """The guild gate, then one transaction around load and
        `body(pid, now, row, s, res)`, which returns (status, why) to refuse;
        load's own writes are kept on a refusal. `write` adds write_gate."""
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
            status = sparda.write_gate(s) if write else 0
            why = f"state {s.state}"
            if not status:
                status, why = body(pid, now, row, s, res)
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

    def _own_infos(pid: int, now: int) -> list:
        owner = sparda.player_owner(conn, pid)
        gid = int(conn.execute("SELECT guild_id FROM players WHERE id = ?",
                               (pid,)).fetchone()["guild_id"])
        return [sparda.mine_info(registry, cfg, sparda.own_mine_dict(m), owner, gid, [], now)
                for m in sparda.own_mines(conn, pid)]

    # -- 150_2057 ---------------------------------------------------------

    def mine_list(session: Session, req):
        def body(pid, now, row, s, res):
            level = int(req.level)
            if level not in LEVELS:
                return sparda.STATUS_BAD_LINEUP, f"level {level}"
            power = sparda.defence_power(registry, cfg, conn, pid, _defence(row))
            f = sparda.fix_factor(cfg, power)
            res.ability, res.times = power, f
            for hours in QUICK_HOURS:
                eff = sparda.efficiency_for(cfg, level, hours)
                res.mineList.add(
                    entry=int(eff["entry"]), level=level, last_time=int(eff["lasttime"]),
                    resource_type=int(eff["resource_type"]),
                    resource_refer=int(eff["resource_refer"]),
                    basic_output=int(eff["basic_output"]),
                    expect_output=sparda._scaled(eff["basic_output"], f),
                    basic_exploit=int(eff["basic_exploit"]),
                    expect_exploit=sparda._scaled(eff["basic_exploit"], f))
            return 0, ""

        return _run(session, "150_2057", "SpardaIslandMineListRes", body)

    # -- 150_2009 ---------------------------------------------------------

    def mine_land(session: Session, req):
        def body(pid, now, row, s, res):
            island, entry = int(req.island), int(req.entry)
            try:
                entry_level = int(sparda.efficiency(cfg, entry)["level"])
            except KeyError:
                return sparda.STATUS_BAD_LINEUP, f"no sparda_efficiency row {entry}"
            mines = sparda.own_mines(conn, pid)
            ints = _defence(row)
            status, why = _land_status(cfg, island, entry_level,
                                       {int(m["island"]) for m in mines}, len(mines) + 1,
                                       _has_hero(ints))
            if status:
                return status, why
            power = sparda.defence_power(registry, cfg, conn, pid, ints)
            res.mine_id = sparda.open_mine(conn, cfg, pid, island, entry, power, now,
                                           commit=False)
            log.info("150_2009 player %d opened mine %d (entry %d) on island %d, power %d",
                     pid, res.mine_id, entry, island, power)
            return 0, ""

        return _run(session, "150_2009", "SpardaMineLandRes", body, write=True)

    # -- 150_2029 ---------------------------------------------------------

    def owned(session: Session, req):
        """Never refused (standing rule 2): the listener is registered with
        isRecError and sorts `mines` with no nil check."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        limit = _max_points(cfg)

        def empty():
            res = M("SpardaQueryOwnedMinesRes")(occupy_limit=limit, award_time=0)
            fill_required(res)
            return res

        mark = len(session.outbox)
        try:
            status, why = sparda.gate(conn, cfg, pid)
            if status:
                log.info("150_2029 for player %d answers an empty list (%d: %s)",
                         pid, status, why)
                return empty()
            _row, _s, out = sparda.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            res = M("SpardaQueryOwnedMinesRes")(occupy_limit=limit, award_time=0)
            res.mines.extend(_own_infos(pid, now))
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            log.exception("150_2029 for player %d failed; answering an empty list", pid)
            return empty()
        fill_required(res)
        return res

    # -- 150_2015 ---------------------------------------------------------

    def query_mine(session: Session, req):
        def body(pid, now, row, s, res):
            mine_id = int(req.mine)
            if mine_id >= sparda.BOT_MINE_BASE:
                mine = sparda.bot_mine_by_id(cfg, row, s, mine_id, now)
                if mine is None or mine["ended"]:
                    return sparda.STATUS_MINE_ENDED, f"bot mine {mine_id} unknown or ended"
                member = sparda.member_of(row, mine["slot"], mine["member"])
                guild_id = sparda.BOT_GUILD_BASE + int(mine["slot"])
                res.defender.CopyFrom(sparda.spardaplayer(
                    registry, sparda.bot_owner(member), guild_id))
                res.defender_teams.extend(sparda.sparda_teams(
                    registry, cfg, member["teams"], member["power"]))
                if mine_id in {int(x) for x in json.loads(row["robbed"] or "[]")}:
                    res.mine_rob, res.exploit = 0, 0       # nothing left to rob
                else:
                    prizes, exploit = sparda.loot(cfg, mine)
                    res.mine_rob, res.exploit = prizes[0][2], exploit
                output_type = int(mine["resource_type"])
            else:
                m = conn.execute("SELECT * FROM sparda_mines WHERE id = ? AND player_id = ?"
                                 " AND settled = 0", (mine_id, pid)).fetchone()
                if m is None:
                    return sparda.STATUS_MINE_ENDED, f"mine {mine_id} is not an open own mine"
                mine = sparda.own_mine_dict(m)
                gid = int(conn.execute("SELECT guild_id FROM players WHERE id = ?",
                                       (pid,)).fetchone()["guild_id"])
                res.defender.CopyFrom(sparda.spardaplayer(
                    registry, sparda.player_owner(conn, pid), gid))
                res.defender_teams.extend(sparda.own_sparda_teams(
                    registry, cfg, conn, pid, _defence(row)))
                res.mine_rob, res.exploit = 0, 0           # own mines are never robbed
                output_type = int(sparda.efficiency(cfg, mine["entry"])["resource_type"])
            vip = int(conn.execute("SELECT vip FROM players WHERE id = ?",
                                   (pid,)).fetchone()["vip"])
            c = sparda.counters(cfg, row, vip, now)
            res.mine_entry, res.cd = int(mine["entry"]), int(mine["end"])
            res.rob_times, res.rob_amount = c["rob_times"], c["rob_amount"]
            res.buy_times, res.total_buy = c["buy_times"], c["total_buy"]
            res.cost = c["next_cost"] if c["buy_times"] < c["total_buy"] else 0
            res.total_output, res.total_exploit = mine["total_output"], mine["total_exploit"]
            res.output_type, res.times = output_type, float(mine["fix_factor"])
            return 0, ""

        return _run(session, "150_2015", "SpardaQueryMineRes", body)

    # -- 150_2067 ---------------------------------------------------------

    def cancel(session: Session, req):
        def body(pid, now, row, s, res):
            mine_id = int(req.mineId)
            cur = conn.execute("UPDATE sparda_mines SET settled = 2 WHERE id = ? AND"
                               " player_id = ? AND settled = 0", (mine_id, pid))
            if cur.rowcount != 1:
                return sparda.STATUS_MINE_ENDED, f"mine {mine_id} is not an open own mine"
            log.info("150_2067 player %d cancelled mine %d, no payout (x06034)", pid, mine_id)
            return 0, ""

        return _run(session, "150_2067", "SpardaCancelMineRes", body)

    # -- 150_2075 ---------------------------------------------------------

    def quick(session: Session, req):
        def body(pid, now, row, s, res):
            hours, wanted = int(req.lasttime), [int(x) for x in req.islands]
            if hours not in QUICK_HOURS:
                return sparda.STATUS_BAD_LINEUP, f"lasttime {hours}"
            if not wanted or len(set(wanted)) != len(wanted):
                return sparda.STATUS_BAD_LINEUP, f"islands {wanted}"
            mines = sparda.own_mines(conn, pid)
            taken = {int(m["island"]) for m in mines}
            ints = _defence(row)
            has_hero = _has_hero(ints)
            levels = {e: lv for lv, e in sparda.mine_islands(cfg, sparda.OWN_BASE).items()}
            plan = []
            for k, island in enumerate(wanted):
                level = levels.get(island, 0)
                entry = sparda.efficiency_for(cfg, level, hours)["entry"] if level else 0
                status, why = _land_status(cfg, island, level, taken, len(mines) + k + 1,
                                           has_hero)
                if status:
                    return status, why
                plan.append((island, int(entry)))
            power = sparda.defence_power(registry, cfg, conn, pid, ints)
            for island, entry in plan:
                sparda.open_mine(conn, cfg, pid, island, entry, power, now, commit=False)
            log.info("150_2075 player %d opened %d mines of %d h, power %d: %s",
                     pid, len(plan), hours, power, plan)
            res.mines.extend(_own_infos(pid, now))
            return 0, ""

        return _run(session, "150_2075", "SpardaQuickMineRes", body, write=True)

    return {
        (150, 2009): mine_land,
        (150, 2015): query_mine,
        (150, 2029): owned,
        (150, 2057): mine_list,
        (150, 2067): cancel,
        (150, 2075): quick,
    }
