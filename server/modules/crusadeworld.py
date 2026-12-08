"""The crusade entry, map, points, timetable and building info (公会争霸 GVG,
function 60030; plan B2 Wave 14 B1): 152_2001, 152_2003, 152_2005, 152_2007,
152_2025, 152_2027, and settle_at_login for login (wired in C1).

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/,
crossServerGvG/ = view/ui/crossServerGvG/):
- 152_2001 `type/FunctionType.lua:1610-1613` (GVG_TYPE 60030, opened by
  `view/scenes/consortiaScene/ConsortiaBuild.lua:265-267` openUIByIdNotCheck,
  with no client level check; and the fight return, `FunctionType.lua:380-384`);
- 152_2003 `view/ui/GVGMapUI.lua:122` (onEnter, every map open);
- 152_2005 `crossServerGvG/GVGMapBuild.lua:426` (own point) and `:438` (enemy
  point), only when state != Rest (`:421, :434`); in Match/Rest/End every tap
  floats first (`:397-399`). The guild id is the camp's (`my_camp.guild_id` /
  `defender_camp.guild_id`), so before a match the enemy is `{1, 0}`;
- 152_2007 `gvgTimetables/GVGTimetabelsPanel.lua:111` and
  `gvgTimetables/GVGTimetabelsView.lua:69`;
- 152_2025 / 152_2027 `train/CrossGVGBuildInfoPanel.lua:29-43` (built in a
  variable: building type 1 sends 2025 `{guild_id = campData.guild_id}`, type 3
  sends 2027 `{guild_id, road}`), opened by GVG_OPEN_STONE_INFO.

Fields the Lua reads:
- 152_2002 (`FunctionType.lua:564-572`): status 0 opens UI_GVG_MAP; nothing else.
- 152_2004 (`GVGMapUI.lua:745-818`; `model/GVGDataHelp.lua:290-300`): all eight
  fields are stored; every building runs updateData(getInfoByBuildEntry)
  (`GVGMapUI.lua:756-759`): point buildings concatenate total/max or
  rest/total teams (`GVGMapBuild.lua:45-71`), crystal and goddess buildings
  compare `hp <= 0` (`:78, :91`) and read `order` (`:111`).
  `noFightShow = guild_join_flag ~= true and state > Regist`
  (`GVGMapUI.lua:864-868`); state 1 shows my_camp.join_team_num (`:927-928`).
  Both camps are therefore always fully set (trap 1, crusade.camp_info).
- 152_2006 (`GVGMapUI.lua:675-711`): setPointInfo(point_info),
  setMyTeams(my_teams) (`GVGDataHelp.lua:937-942`: replaces the player's
  team list, so every answer carries all the player's teams, own or enemy
  point), setOtherTeams(players), setRoadType(point_info.point_idx). State 4
  on an enemy point opens GVGFightPanel (reads prizes[1].amount and
  teams[].defence_fail); else CrossGVGLineUpPanel.
- 152_2008 (`GVGTimetabelsView.lua:93-164`): itemList[now_state] (0..5, trap
  5), join/match/ready/fight_state start/end, the End row starts at
  fight_state.end_time; join_team_num (h06014), matched =
  defence_guild_name ~= "" (`:141-158`), get_exploit (h06019), fight_result,
  guild_point, defence_guild_point (`GVGTimetabelsItem.lua:136-240`),
  number (h06002, `:84`), historys. close_state, account_state and get_money
  are not read.
- 152_2026 / 152_2028 (`CrossGVGBuildInfoPanel.lua:48-77`): every
  CrusadeMonsterInfo field, hp / max_hp (`:66`, max_hp > 0), level for the
  crusade_npc_level_info row, prizes of category 1 on the enemy side.

Rules: every handler checks crusade.gate first (327957 / 333569 / 338065 in
the header, no load). Then one transaction (standing rule 9):
crusade.load(commit=False), the body, one commit; a refusal after load commits
load's writes; on any error a rollback and the outbox trimmed to its mark.
No Crusade*Res has a status field, so every refusal is a header status with
an empty Res. 152_2003 and 152_2007 refuse only the gate. 152_2005 refuses a
point_idx outside 1-3 or a guild neither the own one, the round's enemy nor
the unmatched {1, 0} with 338101, and a request in Rest with 338079 (the
client never sends one then); 152_2025 / 152_2027 refuse such a guild or a
road outside 1-3 with 338101. The unmatched {1, 0} is answered with level-0
buildings at full HP and an empty point (pre-flight 07-12-2026).

Codes (language.db, settled 13): 327957 未满足此玩法的等级, 333569
你还没有加入一个公会, 338065 公会等级不足, 338079 请求失败，赛季未开始, 338101
不满足公会战参与条件.

Run 29a (A1) has not been run when this module was written: it is built on
the plan's defaults (row (a) assumed to pass).

Imports (standing rule 14): crusade, notify and db only; no gve, hero, bots,
tournament, login or other crusade* module.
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
from server.modules import crusade, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.crusadeworld")

UNMATCHED = "unmatched"         # the enemy camp {1, 0} before (or without) a match


def _dmy(iso: str) -> str:
    y, m, d = str(iso).split("-")
    return f"{d}-{m}-{y}"


def settle_at_login(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
                    now: float) -> int:
    """At login: the stored round's due bot events (crusade.apply_bots), then
    its result and rank mails, in one commit (a rollback on any failure). A
    no-op without a crusade row; never rolls the round or the match. Returns
    the mails sent."""
    row = crusade.row_of(conn, pid)
    if row is None:
        return 0
    try:
        if crusade.apply_bots(registry, conn, cfg, pid, row, now):
            row = crusade.row_of(conn, pid)
        sent = crusade.settle(conn, cfg, pid, row, now, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return sent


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

    def _run(session: Session, what: str, res_name: str, body, bot_pushes: bool = True,
             held=None):
        """The crusade gate, then one transaction around load and
        `body(pid, now, player, row, c, res)`, which returns (status, why) to
        refuse; the load's own writes are kept on a refusal. The bot events
        load applied are pushed after the reply (crusade.queue_bot_pushes),
        except all of them when `bot_pushes` is False (152_2003 draws the
        whole own camp) and the 152_2040 kills of the road `held(player,
        row)` names (152_2005 on the own point draws its rest_teams). A kill
        is drawn or pushed, never both (GVGDataHelp:onTeamDie is a delta)."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(res_name)()
        status, why = crusade.gate(conn, cfg, pid)
        if status:
            session.reply_status = status
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, c, out = crusade.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            if bot_pushes:
                crusade.queue_bot_pushes(registry, conn, pid, session, row, out["bot"],
                                         held(player, row) if held else None)
            status, why = body(pid, now, player, row, c, res)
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

    def _side(player, row, guild_id):
        """SIDE_OWN, SIDE_ENEMY (the round's matched bot guild), UNMATCHED
        ({1, 0}) or None for any other guild id."""
        h32, low = int(guild_id.H32), int(guild_id.L32)
        if h32 != crusade.DISTRICT:
            return None
        if low == int(player["guild_id"] or 0) and low:
            return crusade.SIDE_OWN
        enemy = crusade.matched_enemy(row)
        if enemy and low == int(enemy["id"]):
            return crusade.SIDE_ENEMY
        if low == 0:
            return UNMATCHED
        return None

    def _camp(pid, row, side):
        """The camp dict of a side; UNMATCHED reads no row, so it is the
        level-0 full-HP camp {1, 0} even after a match."""
        if side == UNMATCHED:
            return crusade.camp(registry, cfg, conn, pid, None, crusade.SIDE_ENEMY)
        return crusade.camp(registry, cfg, conn, pid, row, side)

    def _drawn_road(guild_id, road):
        """`held` of 152_2005: the queried road when it is the own point (its
        reply draws that point's rest_teams), else None."""
        return lambda player, row: (int(road) if _side(player, row, guild_id)
                                    == crusade.SIDE_OWN else None)

    def _teams(pid, target):
        for t in crusade.teams(conn, pid):
            crusade.team_info(registry, cfg, conn, pid, t, target=target.add())

    # -- 152_2001 ----------------------------------------------------------

    def season_state(session: Session, req):
        def body(pid, now, player, row, c, res):
            res.state_info.CopyFrom(crusade.state_info(registry, c))
            log.info("152_2001 player %d: round %s state %d", pid, _dmy(c.round), c.state)
            return 0, ""

        return _run(session, "152_2001", "CrusadeSeasonStateRes", body)

    # -- 152_2003 ----------------------------------------------------------

    def main(session: Session, req):
        def body(pid, now, player, row, c, res):
            res.state_info.CopyFrom(crusade.state_info(registry, c))
            crusade.camp_info(registry, cfg, conn, pid, row, c, crusade.SIDE_OWN,
                              msg=res.my_camp)
            crusade.camp_info(registry, cfg, conn, pid, row, c, crusade.SIDE_ENEMY,
                              msg=res.defender_camp)
            joined = bool(int(row["joined"]))
            res.player_join_flag = res.guild_join_flag = joined         # O-W14-2
            _teams(pid, res.teams)
            g = crusade.own_guild(conn, pid)
            res.is_founder = g is not None and int(g["owner"]) == pid  # O-W14-20
            res.player_vaild = (int(player["level"]) >= crusade.SIGNUP_LEVEL
                                and (c.state <= crusade.MATCH or joined))
            return 0, ""

        # run 32a: the reply draws the bot events, so no push (a 152_2040
        # on top would take the kill off rest_teams twice)
        return _run(session, "152_2003", "CrusadeMainRes", body, bot_pushes=False)

    # -- 152_2005 ----------------------------------------------------------

    def query_point(session: Session, req):
        def body(pid, now, player, row, c, res):
            road = int(req.point_idx)
            if road not in crusade.ROADS:
                return crusade.STATUS_BAD, f"point_idx {road} outside 1-3"
            side = _side(player, row, req.guild_id)
            if side is None:
                return crusade.STATUS_BAD, (f"guild {req.guild_id.H32}/{req.guild_id.L32}"
                                            " is no camp of the round")
            if c.state == crusade.REST:
                return crusade.stage_status(c.state), "no point query in Rest"
            k = _camp(pid, row, side)
            crusade.point_info(registry, cfg, conn, pid, row, k, road, msg=res.point_info)
            _teams(pid, res.my_teams)
            if side == crusade.SIDE_OWN:
                mine = [t for t in crusade.dispatched(conn, pid) if int(t["road"]) == road]
                if mine:
                    crusade.player_info(registry, crusade.player_owner(conn, pid), len(mine),
                                        target=res.players.add())
            elif side == crusade.SIDE_ENEMY:
                enemy = k["enemy"]
                ranks = []
                for rank, _tid in crusade.road_teams(enemy, road):
                    if rank not in ranks:
                        ranks.append(rank)
                for rank in ranks:
                    crusade.player_info(registry, crusade.bot_owner(crusade.member_of(enemy, rank)),
                                        1, target=res.players.add())
            return 0, ""

        return _run(session, "152_2005", "CrusadeQueryPointRes", body,
                    held=_drawn_road(req.guild_id, req.point_idx))

    # -- 152_2007 ----------------------------------------------------------

    def scheduler(session: Session, req):
        def body(pid, now, player, row, c, res):
            fields = ("close_state", "join_state", "match_state", "ready_state",
                      "fight_state", "account_state")
            for st, name in zip(crusade.STATES, fields):
                start, end = c.states[st]
                getattr(res, name).CopyFrom(M("CrusadeClientStateInfo")(
                    state=st, start_time=start, end_time=end))
            res.now_state = c.state
            res.join_team_num = len(crusade.dispatched(conn, pid))
            g = crusade.own_guild(conn, pid)
            res.my_guild_name = str(g["name"]) if g is not None else ""
            enemy = crusade.matched_enemy(row)
            res.defence_guild_name = str(enemy.get("name", "")) if enemy else ""
            battle = crusade.battle_of(row)
            point = crusade.guild_point(battle) if enemy else 0
            bot_point = crusade.guild_point(crusade.own_of(battle)) if enemy else 0
            res.get_money = 0
            res.get_exploit = int(row["exploit"])
            res.guild_point, res.defence_guild_point = point, bot_point     # O-W17-8
            res.number = int(row["number"])
            for h in json.loads(row["history"] or "[]"):
                e = res.historys.add(number=int(h["number"]), fight_member_name=str(h["name"]),
                                     fight_result=bool(h["win"]), fight_time=int(h["time"]))
                fill_required(e)
            res.fight_result = point > bot_point        # a tie loses (O-W14-11)
            return 0, ""

        return _run(session, "152_2007", "CrusadeQuerySchedulerRes", body)

    # -- 152_2025 / 152_2027 -------------------------------------------------

    def query_crystal(session: Session, req):
        def body(pid, now, player, row, c, res):
            side = _side(player, row, req.guild_id)
            if side is None:
                return crusade.STATUS_BAD, (f"guild {req.guild_id.H32}/{req.guild_id.L32}"
                                            " is no camp of the round")
            crusade.monster_info(registry, cfg, _camp(pid, row, side), crusade.TARGET_CRYSTAL,
                                 0, msg=res.crystal)
            return 0, ""

        return _run(session, "152_2025", "CrusadeQueryCrystalRes", body)

    def query_angel(session: Session, req):
        def body(pid, now, player, row, c, res):
            road = int(req.road)
            if road not in crusade.ROADS:
                return crusade.STATUS_BAD, f"road {road} outside 1-3"
            side = _side(player, row, req.guild_id)
            if side is None:
                return crusade.STATUS_BAD, (f"guild {req.guild_id.H32}/{req.guild_id.L32}"
                                            " is no camp of the round")
            crusade.monster_info(registry, cfg, _camp(pid, row, side), crusade.TARGET_ANGEL,
                                 road, msg=res.angel)
            return 0, ""

        return _run(session, "152_2027", "CrusadeQueryAngelRes", body)

    return {
        (152, 2001): season_state,
        (152, 2003): main,
        (152, 2005): query_point,
        (152, 2007): scheduler,
        (152, 2025): query_crystal,
        (152, 2027): query_angel,
    }
