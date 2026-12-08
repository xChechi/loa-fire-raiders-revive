"""Crusade teams and sign-up (公会争霸, function 60030; plan B2 Wave 14 B2):
152_2019 CrusadeSetTeamReq, 152_2021 CrusadeDispatchTeamReq, 152_2023
CrusadeQueryTeamsReq, and the push 152_2044 CrusadePointTeamNumChangeNotify.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 152_2019 `view/ui/crossServerGvG/gvgArmy/GVGArmyStandByPanel.lua:193`
  (一键添加: `GVGDataHelp:oneKeyLineUp`, `model/GVGDataHelp.lua:1384-1421`,
  `{id = a free team id (a dissolved slot, getFreeTeamIds :960-968) or 0,
  units = {angel, h1..h5, 0}}`); `gvgArmy/GVGArmyInfoCell.lua:249` (解散:
  `{id = teamId, units = 7 zeros}`); `armyCompareUI/GVGLine.lua:294` (the
  line editor, `[angel, slot1..slot6]`, zeros = empty, `:277-288`).
- 152_2021 `gvgArmyLineUp/GVGArmyEditPanel.lua:143` (派遣: the ticked idle
  teams, the panel's road, owner = self); `gvgArmy/GVGArmySendAlert.lua:104`
  (换线: one team to another road).
- 152_2023 `GVGMapUI.lua:203, 445, 478, 694`, `gvgFight/GVGFightMemberRender.lua:228`
  (own guid); `gvgArmyLineUp/CrossGVGLineUpPanel.lua:280` (another player:
  a row of the 152_2006 `players`).

Fields the Lua reads:
- 152_2020 (`GVGArmyStandByPanel.lua:196`): `teams` → `GVGDataHelp:addMyTeams`
  (`GVGDataHelp.lua:884-906`) merges by `teamId`, so a dissolved team is
  echoed with its `teamId` and empty `units`; reads `teamId`, `units`, `road`.
- 152_2022 (`GVGArmyEditPanel.lua:253`; `GVGArmySendAlert.lua:82`): nothing;
  the client sets `road` itself (`GVGDataHelp.lua:867-878, 1451-1468`), so
  every later 152_2006/2024 carries the stored road.
- 152_2024 → `GVGMapUI.lua:528, 634-673` `openChoosePanel`: `setMyTeams`
  sums `units[].fightAbility` with no nil check (`GVGDataHelp.lua:977-997`);
  `gvgMember/GVGMemberArmyPanel.lua:130-131` filters `road`. A 152_2024 for
  another guid in state 4 would overwrite the player's teams
  (`GVGMapUI.lua:637, 652`), so a bot member's teams refuse 338083 then
  (O-W14-21). Trap 2/3 lengths come from crusade.team_info / bot_team_info.
- 152_2044 (`GVGMapUI.lua:535, 546-561` → `GVGDataHelp.lua:195-218`
  onBuildTeamNumChange): `guild_id`, `point_1..3` (total and rest of the own
  points, `join_team_num`); no request from the listener (standing rule 11).

Run 29a (A1) has not been run (Wave 14 B2 brief, 07-12-2026): built on the
plan's defaults and canned answers for rows (c) and (d).

Rules (O-W14-16, O-W14-20, O-W14-21): every handler checks crusade.gate
first (header refusal, no load); then one transaction (standing rule 9):
crusade.load(commit=False), the body, one commit; a refusal after load
commits load's writes; any error rolls back and trims the outbox. The body
validates every entry before its first write. No Crusade*Res has a status
field, so a refusal is a header status with an empty Res.
- 152_2019: player below SIGNUP_LEVEL 338063. In Regist an entry with id 0
  takes the smallest free slot (not one taken earlier in the request); a
  non-zero id whose slot is empty or dissolved is created in that slot; all
  zero units on a live team dissolve it (units, road, dead 0, the row kept;
  a dispatched one queues 152_2044 as 152_2021 does); else an edit. In Ready only edits with the same goddess and the same heroes
  (positions may change); anything else 338082. Other states: stage_status.
  Every new or edited team passes crusade.check_team against the player's
  other teams as they stand after the request. Creations go through
  crusade.new_team only.
- 152_2021: owner not the player 338115; state not Regist/Ready
  stage_status; Ready and not joined 338085; point_idx outside 1-3, no team
  id, an unknown team or a team without units 338101; past POINT_MAX_TEAMS
  338095. Sets road; queues 152_2044 after the reply.
- 152_2023: own guid → every team row (a dissolved one with empty units); a
  member of the round's bot guild → its three snapshot teams (338083 in the
  fight phase); anything else → an empty list.

Codes (language.db, verified read-only 07-12-2026): 338063 玩家等级不够,
338061 单位品质不够, 338062 单位等级不够, 327941 英雄不存在, 328457 女神不存在,
338079-338084 请求失败，赛季未开始 / 当前阶段为报名阶段 / 匹配阶段 / 准备阶段 /
战斗阶段 / 结算阶段, 338085 您的公会没有参与本轮公会争霸, 338095 据点队伍达到上限,
338101 不满足公会战参与条件, 338115 您没有权限.

Imports (standing rule 14): crusade, notify, db only; no gve, hero, bots,
tournament, login or sparda* module.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections import Counter
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import crusade, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.crusadeteam")

EMPTY = [0] * crusade.TEAM_SIZE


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
        """The gate, then one transaction around crusade.load and
        `body(pid, now, player, row, c, res)`, which returns (status, why) to
        refuse; load's own writes are kept on a refusal (spardaworld._run)."""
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
            # Wave 17 B6a: no reply here draws the own camp, so the bot
            # events load applied are pushed
            crusade.queue_bot_pushes(registry, conn, pid, session, row, out["bot"])
            status, why = body(pid, now, player, row, c, res)
            # Wave 17 B6a review 4: the bots' defenders and goddess level
            # follow the teams and the training until the Fight starts
            crusade.record_defence(registry, conn, cfg, pid, now)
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

    def _queue_team_num(session: Session, pid: int, player) -> None:
        """152_2044 with the dispatched team count per road, after the reply."""
        counts = Counter(int(t["road"]) for t in crusade.dispatched(conn, pid))
        push = M("CrusadePointTeamNumChangeNotify")(
            point_1=counts[1], point_2=counts[2], point_3=counts[3])
        push.guild_id.CopyFrom(crusade.uint64(registry, int(player["guild_id"])))
        fill_required(push)
        session.queue(152, 2044, push)

    # -- 152_2019 ---------------------------------------------------------------

    def set_team(session: Session, req):
        def body(pid, now, player, row, c, res):
            if int(player["level"]) < crusade.SIGNUP_LEVEL:
                return (crusade.STATUS_SIGNUP_LEVEL,
                        f"level {player['level']} < {crusade.SIGNUP_LEVEL}")
            if c.state not in (crusade.REGIST, crusade.READY):
                return crusade.stage_status(c.state), f"state {c.state}"
            rows = {int(t["team_id"]): t for t in crusade.teams(conn, pid)}
            final = {k: crusade.units_of(t) for k, t in rows.items() if crusade.live(t)}
            plan = []                   # (team_id, action, units) in request order
            touched = set()
            for entry in req.teams:
                tid, units = int(entry.id), [int(x) for x in entry.units]
                if len(units) != crusade.TEAM_SIZE:
                    return crusade.STATUS_BAD, f"team {tid}: {len(units)} units"
                if tid == 0:
                    free = [k for k in range(1, crusade.MAX_TEAMS + 1)
                            if k not in final and k not in touched]
                    if not free:
                        return crusade.STATUS_BAD, f"no free team slot of {crusade.MAX_TEAMS}"
                    tid = free[0]
                if not 1 <= tid <= crusade.MAX_TEAMS or tid in touched:
                    return crusade.STATUS_BAD, f"team id {entry.id} bad or repeated"
                touched.add(tid)
                is_live = tid in final
                if not any(units):
                    if not is_live:
                        return crusade.STATUS_BAD, f"team {tid} has nothing to dissolve"
                    action = "dissolve"
                elif is_live:
                    action = "edit"
                else:
                    action = "create"
                if c.state == crusade.READY:
                    old = final.get(tid)
                    same = (action == "edit" and old[0] == units[0]
                            and Counter(x for x in old[1:] if x)
                            == Counter(x for x in units[1:] if x))
                    if not same:
                        return (crusade.stage_status(c.state),
                                f"team {tid} {action} with other units in Ready")
                if action == "dissolve":
                    del final[tid]
                else:
                    final[tid] = units
                plan.append((tid, action, units))
            for tid, action, units in plan:
                if action == "dissolve":
                    continue
                others = [u for k, u in final.items() if k != tid]
                status, why = crusade.check_team(registry, cfg, conn, pid, units, others)
                if status:
                    return status, f"team {tid}: {why}"
            for tid, action, units in plan:
                if action == "create":
                    crusade.new_team(conn, cfg, pid, tid, units)
                elif action == "edit":
                    crusade.team_state(conn, pid, tid, units=units)
                else:
                    crusade.team_state(conn, pid, tid, units=EMPTY, road=0, dead=0)
            for tid, _action, _units in plan:
                crusade.team_info(registry, cfg, conn, pid, crusade.team_row(conn, pid, tid),
                                  target=res.teams.add())
            log.info("152_2019 player %d: %s", pid,
                     ", ".join(f"{a} {t}" for t, a, _u in plan) or "nothing")
            if any(a == "dissolve" and int(rows[t]["road"]) for t, a, _u in plan):
                _queue_team_num(session, pid, player)
            return 0, ""

        return _run(session, "152_2019", "CrusadeSetTeamRes", body)

    # -- 152_2021 ---------------------------------------------------------------

    def dispatch(session: Session, req):
        def body(pid, now, player, row, c, res):
            owner = (int(req.owner.H32), int(req.owner.L32))
            if owner != (crusade.DISTRICT, pid):
                return crusade.STATUS_NO_RIGHT, f"owner {owner} is not the player"
            if c.state not in (crusade.REGIST, crusade.READY):
                return crusade.stage_status(c.state), f"state {c.state}"
            if c.state == crusade.READY and not int(row["joined"]):
                return crusade.STATUS_NOT_JOINED, "not joined in Ready"
            road = int(req.point_idx)
            if road not in crusade.ROADS:
                return crusade.STATUS_BAD, f"point_idx {road} outside 1-3"
            ids = list(dict.fromkeys(int(x) for x in req.team_ids))
            if not ids:
                return crusade.STATUS_BAD, "no team id"
            rows = {int(t["team_id"]): t for t in crusade.teams(conn, pid)}
            for tid in ids:
                if tid not in rows or not crusade.live(rows[tid]):
                    return crusade.STATUS_BAD, f"team {tid} unknown or empty"
            on_road = {k for k, t in rows.items() if crusade.live(t) and int(t["road"]) == road}
            if len(on_road | set(ids)) > crusade.POINT_MAX_TEAMS:
                return crusade.STATUS_POINT_FULL, f"road {road} past {crusade.POINT_MAX_TEAMS}"
            for tid in ids:
                crusade.team_state(conn, pid, tid, road=road)
            _queue_team_num(session, pid, player)
            log.info("152_2021 player %d: teams %s to road %d", pid, ids, road)
            return 0, ""

        return _run(session, "152_2021", "CrusadeDispatchTeamRes", body)

    # -- 152_2023 ---------------------------------------------------------------

    def query(session: Session, req):
        def body(pid, now, player, row, c, res):
            h32, low = int(req.guid.H32), int(req.guid.L32)
            if (h32, low) == (crusade.DISTRICT, pid):
                for t in crusade.teams(conn, pid):
                    crusade.team_info(registry, cfg, conn, pid, t, target=res.teams.add())
                return 0, ""
            enemy = crusade.matched_enemy(row)
            member = next((m for m in enemy.get("members", [])
                           if h32 == crusade.DISTRICT
                           and crusade.bot_owner(m)["id"] == low), None)
            if member is None:
                log.info("152_2023 player %d: guid %d/%d unknown, empty list", pid, h32, low)
                return 0, ""
            rank = int(member["rank"])
            if c.state == crusade.FIGHT:
                return crusade.stage_status(c.state), f"bot member {rank} in the fight phase"
            battle = crusade.battle_of(row)
            for t in member["teams"]:
                tid, road = int(t["team_id"]), int(t["road"])
                hit = (rank, tid) in crusade.beaten(battle, road)
                crusade.bot_team_info(registry, enemy, rank, tid, hit, target=res.teams.add())
            return 0, ""

        return _run(session, "152_2023", "CrusadeQueryTeamsRes", body)

    return {
        (152, 2019): set_team,
        (152, 2021): dispatch,
        (152, 2023): query,
    }
