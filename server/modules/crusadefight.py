"""Crusade fights, fight-time buys and the refill (公会争霸, function 60030; plan
B2 Wave 14 B3): 152_2029 challenge, 152_2031 fight, 152_2017 buy a fight
time, 152_2045 refill a beaten team; pushes 152_2036, 152_2040, 152_2042.
Registered in C1.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/,
`crossServerGvG/` = `view/ui/crossServerGvG/`):
- 152_2029 `crossServerGvG/gvgArmyChoose/GVGArmyChooseCell.lua:306` (target 1
  only, `:301`) `{target, road = point_idx, defender = defenderTeam.guid,
  defender_team_id}`;
- 152_2031 `crossServerGvG/armyCompareUI/GVGCompareLine.lua:301-305` (开始战斗)
  `{road, target, defender_team_id, defender, attacker_team_id, units =
  [angel, slot 1..6]}` (`:293-299`; zeros = empty);
- 152_2017 `GVGArmyChooseCell.lua:217` after the w05008 confirm (`:276-287`)
  `{team_id, target, road}` (road = point_idx for targets 1/2, else 0,
  `:209-215`);
- 152_2045 `GVGArmyChooseCell.lua:253` after gvg000075-078 (`:225-254`)
  `{team_id}`.

Fields the Lua reads:
- 152_2030 (`gvgArmyChoose/GVGArmyChoosePanel.lua:189`) → GVGCompareLine:
  `units` and `unit_stats`, matched by `position` (goddess 0); a hero's
  `id.H32 == 1`, the goddess's 2; `fightAbility`, `level`, `star`,
  `quality`, `model`; stats `hp`, `max_hp`, `max_energy`, `died`
  (`model/GVGDataHelp.lua:340-398`).
- 152_2032 (`GVGCompareLine.lua:193, 211-276`): status ≠ 0 only hides the
  resources (a refusal strands the screen, standing rule 2, so 152_2031
  refuses only real misuse); `setPointInfo(msg.point_info)` (a missing
  point_info wipes the defender list, `GVGDataHelp.lua:970-975`);
  CrossGVGAutoResult (`CrossGVGAutoResult.lua:53-97`): `fight_result`,
  `prizes`, `point` (shown as GVG_TYPE_SCORE 995 when > 0), `reporter_id`
  (查看战报 → 211_2251), target ≠ 1 drawn as a win; the replay
  (`view/scenes/battleScene/type/BattleFactoryGVG.lua:33-44, 94-121`) reads
  `prizes` (74 as 战功), `point`, `damage` (divides by it while the damage
  rolls) and `fight_result` (forced to a win for target ≠ 1). `break`,
  `crystal_info` and `angel_info` are never read; they are set anyway.
  继续 → CROSS_SERVER_FIGHT_RESULT (`view/ui/GVGMapUI.lua:449-480`):
  target ≠ 1 re-clicks the building (152_2025 / 2027); target 1 lost →
  152_2023.
- 152_2018 (`GVGArmyChooseCell.lua:323-340`): no field; the client adds 1 to
  `buy_fight_times[1 | 2 | road + 2]` and the matching times itself.
- 152_2046 (`GVGArmyChoosePanel.lua:200` → `GVGDataHelp.lua:558-573`): no
  field; the client sets every hp to 100, `loss_of_hp` and `full_hp_cost` 0.
- Pushes (`GVGMapUI.lua:532-534`; `GVGDataHelp.lua:221-284`): 152_2036
  `{guild_id, target, road}` (onBuildDestroy), 152_2040 `{guild_id, guid,
  team_id, road}` (onTeamDie), 152_2042 `{guild, point}`
  (onGuildScoreChange). None sends a request (standing rule 11); all are
  queued and leave after the reply.

Rules (O-W14-6..10, O-W14-13, O-W14-14). Every handler: crusade.gate in the
header with no load; then one transaction around crusade.load(commit=False)
and the body; outside the fight phase the current state's stage code; a
player not joined this round 338085. 152_2029 writes nothing beyond load.
152_2031 spends the time first (crusade.spend_time), then decides a point
fight by power (crusade.wins, a tie to the attacker) against the stored
defender power, or hits the crystal / an activated goddess
(crusade.building_hit, rng = crusade.fight_rng); stores the battle and the
row counters, the report (crusade.attacker_team, point_report_team /
npc_report_team, fightreport.save), grants the 战功 (74) and mails the break
(crusade.break_mail). Every crusade write goes through the core helpers.

Run 29a (A1) has not been run (Wave 14 B3 brief, 07-12-2026): built on the
plan's defaults and A1's canned answers for rows (e)-(g).

Codes (language.db, settled 13, verified read-only 07-12-2026; no Crusade
Res has a status field, so every refusal goes in the header with an empty
Res): 327938 钻石不足, 338076 挑战次数不足, 338079-338084 the stage codes,
338085 您的公会没有参与本轮公会争霸, 338086 对手已经被击败, 338087 守护魔像已被攻破,
338101 不满足公会战参与条件, 338105 守护女神已被击败, 338106 据点已被击破.

One transaction per handler (standing rule 9): load, the body, one commit; a
refusal commits load's own writes first; any error rolls back and trims the
outbox to its mark. Imports (standing rule 14): crusade, item, notify, db and
fightreport only.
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
from server.modules import crusade, fightreport, item, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.crusadefight")

BUY_SLOTS = 5               # buy_fight_times: crystal, point, goddess 1-3 (trap 2)


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    # rng is part of the shared handler signature; every draw here comes from
    # crusade.fight_rng (the stored seed, standing rule 15).
    now_of = clock or time.time
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _run(session: Session, what: str, res_name: str, body):
        """The gate, then one transaction around load and `body(pid, now,
        player, row, c, res)`, which returns (status, why) to refuse; load's
        own writes are kept on a refusal (spardaworld.py:112-142). The bot
        events load applied are pushed after the reply (Wave 17 B6a)."""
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
            crusade.queue_bot_pushes(registry, conn, pid, session, row, out["bot"])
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

    def _phase(row, c) -> tuple[int, str]:
        """The fight phase and a joined round, else the refusal."""
        if c.state != crusade.FIGHT:
            return crusade.stage_status(c.state), f"state {c.state}"
        if not int(row["joined"]):
            return crusade.STATUS_NOT_JOINED, f"round {row['round']} not joined"
        return 0, ""

    def _team(pid: int, team_id: int):
        """A live team of the player, else None."""
        t = crusade.team_row(conn, pid, int(team_id))
        return t if t is not None and crusade.live(t) else None

    def _defender(enemy: dict, road: int, guid, team_id: int) -> tuple[int, str, int]:
        """(status, why, rank) of the requested defender team on `road`."""
        if int(guid.H32) != crusade.DISTRICT:
            return crusade.STATUS_BAD, f"defender {guid.H32}/{guid.L32} not in this district", 0
        rank = int(guid.L32) - crusade.bots.BOT_OBJ_BASE
        try:
            t = crusade.team_of(enemy, rank, int(team_id))
        except KeyError:
            return crusade.STATUS_BAD, f"no defender {guid.H32}/{guid.L32} team {team_id}", 0
        if int(t["road"]) != int(road):
            return crusade.STATUS_BAD, f"defender {rank} team {team_id} is not on road {road}", 0
        return 0, "", rank

    def _uint64(low: int):
        return crusade.uint64(registry, low)

    # -- 152_2029 ---------------------------------------------------------

    def challenge(session: Session, req):
        def body(pid, now, player, row, c, res):
            status, why = _phase(row, c)
            if status:
                return status, why
            target, road = int(req.target), int(req.road)
            if target != crusade.TARGET_POINT:
                return crusade.STATUS_BAD, f"target {target} (2029 is for points only)"
            if road not in crusade.ROADS:
                return crusade.STATUS_BAD, f"road {road}"
            battle, enemy = crusade.battle_of(row), crusade.enemy_of(row)
            if not crusade.crystal_dead(battle):
                return crusade.STATUS_BAD, "the crystal still stands"
            status, why, rank = _defender(enemy, road, req.defender, req.defender_team_id)
            if status:
                return status, why
            tid = int(req.defender_team_id)
            if (rank, tid) in crusade.beaten(battle, road):
                return crusade.STATUS_BEATEN, f"defender {rank} team {tid} is beaten"
            team = crusade.bot_team_info(registry, enemy, rank, tid, False)
            res.units.extend(team.units)
            res.unit_stats.extend(team.unit_stats)
            log.info("152_2029 player %d views defender %d team %d on road %d", pid, rank, tid,
                     road)
            return 0, ""

        return _run(session, "152_2029", "CrusadeChallengeRes", body)

    # -- 152_2031 ---------------------------------------------------------

    def _same_units(fielded: list[int], stored: list[int]) -> bool:
        """The team's unit set: the goddess first, the heroes in any slots."""
        return (len(fielded) == crusade.TEAM_SIZE and fielded[0] == stored[0]
                and sorted(e for e in fielded[1:] if e) == sorted(e for e in stored[1:] if e))

    def _check_fight(pid: int, row, req, team) -> tuple[int, str]:
        target, road = int(req.target), int(req.road)
        battle, enemy = crusade.battle_of(row), crusade.enemy_of(row)
        if target == crusade.TARGET_CRYSTAL:
            if crusade.crystal_dead(battle):
                return crusade.STATUS_CRYSTAL_DEAD, "the crystal is dead"
            if int(team["crystal_times"]) <= 0:
                return crusade.STATUS_NO_TIMES, f"team {team['team_id']}: no crystal time"
            return 0, ""
        if road not in crusade.ROADS:
            return crusade.STATUS_BAD, f"road {road}"
        if target == crusade.TARGET_POINT:
            if not crusade.crystal_dead(battle):
                return crusade.STATUS_BAD, "the crystal still stands"
            if crusade.point_broken(battle, enemy, road):
                return crusade.STATUS_POINT_BROKEN, f"point {road} is broken"
            status, why, rank = _defender(enemy, road, req.defender, req.defender_team_id)
            if status:
                return status, why
            if (rank, int(req.defender_team_id)) in crusade.beaten(battle, road):
                return crusade.STATUS_BEATEN, f"defender {rank} team {req.defender_team_id}"
            if int(team["dead"]):
                return crusade.STATUS_NO_TIMES, f"team {team['team_id']} is beaten"
            if int(team["point_times"]) <= 0:
                return crusade.STATUS_NO_TIMES, f"team {team['team_id']}: no point time"
            return 0, ""
        if target == crusade.TARGET_ANGEL:
            if not crusade.point_broken(battle, enemy, road):
                return crusade.STATUS_BAD, f"point {road} is not broken"
            if crusade.angel_hp(cfg, battle, road)[0] <= 0:
                return crusade.STATUS_ANGEL_BROKEN, f"goddess {road} is broken"
            if int(json.loads(team["angel_times"])[road - 1]) <= 0:
                return crusade.STATUS_NO_TIMES, f"team {team['team_id']}: no goddess {road} time"
            return 0, ""
        return crusade.STATUS_BAD, f"target {target}"

    def fight(session: Session, req):
        def body(pid, now, player, row, c, res):
            status, why = _phase(row, c)
            if status:
                return status, why
            team = _team(pid, req.attacker_team_id)
            if team is None or not int(team["road"]):
                return crusade.STATUS_BAD, f"team {req.attacker_team_id} unknown or idle"
            fielded = [int(x) for x in req.units]
            if not _same_units(fielded, crusade.units_of(team)):
                return crusade.STATUS_BAD, f"units {fielded} are not team {team['team_id']}'s"
            status, why = _check_fight(pid, row, req, team)
            if status:
                return status, why
            target, tid = int(req.target), int(team["team_id"])
            road = 0 if target == crusade.TARGET_CRYSTAL else int(req.road)
            battle, enemy = crusade.battle_of(row), crusade.enemy_of(row)
            fight_rng = crusade.fight_rng(row, battle)
            crusade.spend_time(conn, pid, tid, target, road)
            attacker, power = crusade.attacker_team(registry, cfg, conn, pid, fielded)
            damage, kill, broken, defender_guid = 0, None, False, None
            if target == crusade.TARGET_POINT:
                rank, dtid = int(req.defender.L32) - crusade.bots.BOT_OBJ_BASE, int(
                    req.defender_team_id)
                dpower = crusade.member_power(enemy, rank, dtid)
                win = crusade.wins(power, dpower)
                defender = crusade.point_report_team(
                    registry, crusade.defender_units(registry, enemy, rank, dtid), win,
                    member=crusade.member_of(enemy, rank))
                if win:
                    out = crusade.point_kill(cfg, battle, enemy, road, rank, dtid)
                    score, exploit, broken = out["score"], out["exploit"], out["broken"]
                    kill, defender_guid = dtid, crusade.bots.BOT_OBJ_BASE + rank
                    if broken:
                        crusade.activate_angel(battle, road)
                else:
                    score, exploit = 0, 0
                    crusade.team_state(conn, pid, tid, dead=1)
                log.info("152_2031 player %d team %d vs defender %d team %d on road %d:"
                         " power %d vs %d, %s", pid, tid, rank, dtid, road, power, dpower,
                         "win" if win else "loss")
            else:
                win = True
                if target == crusade.TARGET_CRYSTAL:
                    hp_left, order = int(battle["crystal"]["hp"]), 0
                else:
                    hp_left = crusade.angel_hp(cfg, battle, road)[0]
                    order = int(battle["angels"][str(road)]["order"])
                defender = crusade.npc_report_team(registry, cfg, target, road, hp_left,
                                                   int(battle["level"]), order)
                out = crusade.building_hit(cfg, battle, target, road, power, fight_rng)
                damage, score, exploit, broken = (out["damage"], out["score"], out["exploit"],
                                                  out["broken"])
                log.info("152_2031 player %d team %d hits target %d road %d: %d damage,"
                         " score %d%s", pid, tid, target, road, damage, score,
                         ", broken" if broken else "")
            crusade.save_battle(conn, pid, battle)
            crusade.row_state(conn, pid, exploit=int(row["exploit"]) + exploit,
                              kills=int(row["kills"]) + (1 if kill is not None else 0),
                              last_fight=now)
            rid = fightreport.save(registry, conn, pid, crusade.FIGHT_TYPE, attacker, [defender],
                                   int(win), score, fight_rng, now)
            prizes = [(crusade.CATEGORY_POINT, 0, exploit)] if exploit > 0 else []
            changed = item.grant_prizes(conn, cfg, pid, prizes, commit=False) if prizes else None
            mailed = False
            if broken:
                crusade.break_mail(conn, cfg, pid, crusade.row_of(conn, pid), target, road, now)
                mailed = True
            # the answer (trap 4: point_info, damage and point always set)
            res.fight_result = int(win)
            res.reporter_id = float(rid)
            for category, refer, amount in prizes:
                e = res.prizes.add(category=category, refer=refer, amount=amount)
                fill_required(e)
            setattr(res, "break", bool(broken))
            res.damage, res.point = int(damage), int(score)
            after = crusade.row_of(conn, pid)
            k = crusade.camp(registry, cfg, conn, pid, after, crusade.SIDE_ENEMY)
            crusade.point_info(registry, cfg, conn, pid, after, k,
                               road if target != crusade.TARGET_CRYSTAL else crusade.ROADS[0],
                               msg=res.point_info)
            if target == crusade.TARGET_CRYSTAL:
                crusade.monster_info(registry, cfg, k, target, 0, msg=res.crystal_info)
            elif target == crusade.TARGET_ANGEL:
                crusade.monster_info(registry, cfg, k, target, road, msg=res.angel_info)
            # the pushes, after the reply (O-W14-18)
            if changed is not None:
                item.announce(registry, session, changed)
            enemy_id = _uint64(crusade.ENEMY_GUILD_ID)
            if kill is not None:
                push = M("CrusadeBreakPointTeamNotify")(team_id=kill, road=road)
                push.guild_id.CopyFrom(enemy_id)
                push.guid.CopyFrom(_uint64(defender_guid))
                fill_required(push)
                session.queue(152, 2040, push)
            if broken:
                push = M("CrusadeBreakNotify")(target=target, road=road)
                push.guild_id.CopyFrom(enemy_id)
                fill_required(push)
                session.queue(152, 2036, push)
            if score > 0:
                guild = crusade.own_guild(conn, pid)
                push = M("CrusadeGuildPointChangedNotify")(point=crusade.guild_point(battle))
                push.guild.CopyFrom(_uint64(int(guild["id"])))
                fill_required(push)
                session.queue(152, 2042, push)
            if mailed and (changed is None or not changed["mails"]):
                notify.mail_arrived(registry, session)
            return 0, ""

        return _run(session, "152_2031", "CrusadeFightRes", body)

    # -- 152_2017 ---------------------------------------------------------

    def _buy_slot(target: int, road: int) -> int | None:
        """The buy_fight_times index of (target, road), None when bad."""
        if target == crusade.TARGET_CRYSTAL:
            return 0 if road == 0 else None
        if road not in crusade.ROADS:
            return None
        if target == crusade.TARGET_POINT:
            return 1
        if target == crusade.TARGET_ANGEL:
            return road + 1
        return None

    def _diamond(pid: int) -> int:
        return int(conn.execute("SELECT diamond FROM players WHERE id = ?",
                                (pid,)).fetchone()["diamond"])

    def buy(session: Session, req):
        def body(pid, now, player, row, c, res):
            status, why = _phase(row, c)
            if status:
                return status, why
            team = _team(pid, req.team_id)
            if team is None:
                return crusade.STATUS_BAD, f"team {req.team_id} unknown"
            target, road = int(req.target), int(req.road)
            k = _buy_slot(target, road)
            if k is None:
                return crusade.STATUS_BAD, f"target {target} road {road}"
            buys = [int(x) for x in json.loads(team["buys"])]
            price = crusade.buy_price(cfg, buys[k])
            if price <= 0:
                return crusade.STATUS_NO_TIMES, f"{buys[k]} bought: past the last tier"
            if _diamond(pid) < price:
                return crusade.STATUS_NO_DIAMOND, f"{_diamond(pid)} diamonds, {price} needed"
            db.spend(conn, pid, diamond=price, commit=False)
            buys[k] += 1
            tid = int(team["team_id"])
            if k == 0:
                crusade.team_state(conn, pid, tid, buys=buys,
                                   crystal_times=int(team["crystal_times"]) + 1)
            elif k == 1:
                crusade.team_state(conn, pid, tid, buys=buys,
                                   point_times=int(team["point_times"]) + 1)
            else:
                times = [int(x) for x in json.loads(team["angel_times"])]
                times[road - 1] += 1
                crusade.team_state(conn, pid, tid, buys=buys, angel_times=times)
            notify.player_changed(registry, session, {"diamond": _diamond(pid)})
            log.info("152_2017 player %d team %d buys a time of target %d road %d for %d"
                     " diamonds (buy %d)", pid, tid, target, road, price, buys[k])
            return 0, ""

        return _run(session, "152_2017", "CrusadeBuyFightTimesRes", body)

    # -- 152_2045 ---------------------------------------------------------

    def full_hp(session: Session, req):
        def body(pid, now, player, row, c, res):
            status, why = _phase(row, c)
            if status:
                return status, why
            team = _team(pid, req.team_id)
            if team is None:
                return crusade.STATUS_BAD, f"team {req.team_id} unknown"
            if not int(team["dead"]):
                return crusade.STATUS_BAD, f"team {req.team_id} has lost no HP"
            cost = crusade.full_hp_cost(cfg, crusade.HP_SHOWN)
            if _diamond(pid) < cost:
                return crusade.STATUS_NO_DIAMOND, f"{_diamond(pid)} diamonds, {cost} needed"
            db.spend(conn, pid, diamond=cost, commit=False)
            crusade.team_state(conn, pid, int(team["team_id"]), dead=0)
            notify.player_changed(registry, session, {"diamond": _diamond(pid)})
            log.info("152_2045 player %d refills team %d for %d diamonds", pid,
                     int(team["team_id"]), cost)
            return 0, ""

        return _run(session, "152_2045", "CrusadeTeamFullHpRes", body)

    return {
        (152, 2017): buy,
        (152, 2029): challenge,
        (152, 2031): fight,
        (152, 2045): full_hp,
    }
