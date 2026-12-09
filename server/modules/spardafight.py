"""Island war robbing battles (海岛争霸, function 20080; plan B2 Wave 12 B4):
150_2017 challenge, 150_2021 battle, 150_2023 result, 150_2025 give-up and
150_2027 attempt purchase. Registered in C1.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2017 `view/ui/guildBattle/IslandsChallengeUI.lua:308` (掠夺), `:283`
  (after a buy), `view/ui/guildBattle/GuildBattleResResult.lua:39` (auto
  result, not robbed yet);
- 150_2021 `view/ui/guildBattle/GuildBattleResLine.lua:191` (auto, `auto =
  true`) and `:324` (manual) `{units, renter, renter_units, mine}`; the
  compiled SpardaMineBattleReq has no `army` (Triage);
- 150_2023 `view/scenes/battleScene/type/BattleFactorySpardaRes.lua:35`
  (manual) and `GuildBattleResLine.lua:231` (auto, `fight_result = 0`);
- 150_2025 `IslandsChallengeUI.lua:442`, `view/scenes/GuildBattleScene.lua:941`;
- 150_2027 `IslandsChallengeUI.lua:419`, `GuildBattleScene.lua:353`.

Fields the Lua reads:
- 150_2018 (`IslandsChallengeUI.lua:314-377`; `GuildBattleScene.lua:291-297`):
  `rest_rob_times`, `rest_fight_times` (<= 0 → b00101), `cd` (absolute; the
  b00102 alert fires at it), `increased_cd`/`increased_fight_times` (> 0 only
  animates), `army + 1` = the current box, `defender_teams[n].army`,
  `defender_lives` (an angel with energy <= 0 draws dead,
  `islandsChallengeUI/IslandsChallengeSelectedBox.lua:208-253`).
- 150_2022 (`GuildBattleResLine.lua:221-277`): status ≠ 0 → x05033. Auto:
  `units` becomes the result panel's right team, read by
  `framework/MMLineUpCell.lua:280-322` as `[angel, position 1..6]`; manual:
  `defender` (`LineTeam:initByData`), `attacker_delta`, `attacker_buffs`,
  `defender_delta`, `defender_buffs`.
- 150_2024: manual → `BattleFactoryBase.lua:870-903` (status 0 shows the
  result), `fight.upload` (`:1005-1020`, always false here); auto →
  `GuildBattleResLine.lua:86-134` and `scenes/battleScene/BattleAutoResult.lua:
  90-116`: `rob_success`, `fight_result`, and `fight.stats[2].stats` (the
  defender's position/star/quality/model) indexed with no nil check, so
  `fight.stats` always carries [attacker, defender].
- 150_2028 (`IslandsChallengeUI.lua:273-285`; `GuildBattleScene.lua:299-306`):
  `buy_rob_cost` (the next price, the last price at the limit); the client
  adds 1 to both counters itself.

Rules (O-W12-7, O-W12-8, O-W12-9). 150_2017 charges one attempt and opens the
session (sparda.start_session); the same mine again answers the open session
for free. 150_2021 decides by power, without rng, against the snapshot
team's stored power, spends the fight and stores `pending {win, fielded}` in
one write, so killing the app before 150_2023 refunds nothing; a second
150_2021 while `pending` is stored is 334083. The defenders go out routed
(ROUT_WIN / ROUT_LOSS) so the client's own simulation ends the same way.
150_2023 applies `pending` through sparda.apply_result even after `cd`, ignores the client's fight_result (logged when it
differs) and pays the loot once the last team falls, its merit as category 60
(Wave 13 A4a, O-W13-1), counted for the day by sparda.credit (O-W13-4) and no
longer banked in sparda.exploit. Hires are off: renter ≠ 0
is 334113.

Run 27a (docs/dev-loop.md §7): row (c) passes with the fallback, at
ROUT_WIN 0.3 the client's own manual fight is lost (150_2023 {fight_result 0,
score 1}), at 0.1 it is won ({1, 3}, twice), so ROUT_WIN is 0.1 here and
ROUT_LOSS stays bots' value (not probed); row (d) passes, 150_2027 as planned.

Codes (language.db, verified read-only 03-12-2026; no Sparda*Res has a status
field, so every refusal goes in the header via session.reply_status):
327938 钻石不足, 327941 英雄不存在, 328457 女神不存在, 333569 你还没有加入一个公会,
333846 公会战重整中, 333852 公会战赛季结算中, 338065 公会等级不足,
334083 矿点战斗中, 334101 当天购买抢夺次数已达到上限, 334110 掠夺时间已耗尽，挑战失败 (also: no session
or no pending), 334112 矿点生产结束, 334113 阵容不合法, 334114 您已掠夺过该资源点，
请换个目标吧, 334116 您的掠夺次数不足, 334117 不可掠夺己方公会矿点, 334118
矿点正在被掠夺, 334119 战斗次数已用完，请放弃此次掠夺.

One transaction per handler (standing rule 9): sparda.load(commit=False),
the body, one commit; a refusal commits load's own writes first; any error
rolls back and trims the outbox to its mark. Imports (standing rule 14):
db, item, notify, bots and sparda only.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from types import SimpleNamespace

from server import db
from server.config import Config
from server.modules import bots, item, notify, sparda
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardafight")

# The rout factors of the decided fight (O-W12-8). Local so that run 27a /
# ACC row 7 can widen them here without touching bots (A1 outcome rule c).
# Run 27a row (c): at bots' 0.3 the client's own manual fight is lost and it
# sends 150_2023 {fight_result 0, score 1}; at 0.1 it wins, {fight_result 1,
# score 3}, twice. ROUT_LOSS was not probed and stays bots' value.
ROUT_WIN = 0.1
ROUT_LOSS = bots.ROUT_LOSS
LINEUP_INTS = 7             # [angel, h1..h6] (settled 10, LineFrame.lua:951-969)
SCORE_WIN = 3


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    # rng is part of the shared handler signature; the decision uses none.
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
        `body(player, now, row, s, res)`, which returns (status, why) to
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
            status, why = body(player, now, row, s, res)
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

    def _write_session(pid: int, ses: dict) -> None:
        conn.execute("UPDATE sparda SET session = ? WHERE player_id = ?",
                     (json.dumps(ses), pid))

    # -- 150_2017 ---------------------------------------------------------

    def _fill_challenge(res, row, ses: dict, vip: int, now: int) -> None:
        member = sparda.member_of(row, ses["slot"], ses["member"])
        teams, army = member["teams"], int(ses["army"])
        res.cd, res.army = int(ses["cd"]), army
        if army < len(teams) and teams[army]:
            for u in sparda.live_units(registry, cfg, teams[army], army):
                res.defender_lives.add().CopyFrom(u)
        for t in sparda.sparda_teams(registry, cfg, teams, member["power"]):
            res.defender_teams.add().CopyFrom(t)
        res.rest_rob_times = sparda.counters(cfg, row, vip, now)["rob_times"]
        res.rest_fight_times = max(0, int(ses["fights"]))
        res.increased_fight_times, res.increased_cd = 0, 0

    def challenge(session: Session, req):
        def body(player, now, row, s, res):
            pid, mine_id = int(player["id"]), int(req.mine)
            status = sparda.write_gate(s)
            if status:
                return status, f"state {s.state}"
            if mine_id < sparda.BOT_MINE_BASE:
                own = conn.execute("SELECT 1 FROM sparda_mines WHERE id = ? AND player_id = ?",
                                   (mine_id, pid)).fetchone()
                if own is not None:
                    return sparda.STATUS_OWN_GUILD, f"mine {mine_id} is the player's own"
                return sparda.STATUS_MINE_ENDED, f"mine {mine_id} unknown"
            mine = sparda.bot_mine_by_id(cfg, row, s, mine_id, now)
            if mine is None or mine["ended"] or int(mine["start"]) > now:
                return sparda.STATUS_MINE_ENDED, f"mine {mine_id} not running"
            if mine_id in {int(x) for x in json.loads(row["robbed"])}:
                return sparda.STATUS_ROBBED, f"mine {mine_id} robbed this season"
            ses = sparda.session_of(row)
            if ses and int(ses["mine"]) != mine_id:
                return sparda.STATUS_BEING_ROBBED, f"a session is open on mine {ses['mine']}"
            vip = int(player["vip"])
            if not ses:
                left = sparda.counters(cfg, row, vip, now)["rob_times"]
                if left <= 0:
                    return sparda.STATUS_NO_ROBS, "no robbing attempt left"
                ses = sparda.start_session(row, mine, now, cfg)
                conn.execute("UPDATE sparda SET robs_used = robs_used + 1, session = ?"
                             " WHERE player_id = ?", (json.dumps(ses), pid))
                row = conn.execute("SELECT * FROM sparda WHERE player_id = ?",
                                   (pid,)).fetchone()
                log.info("150_2017 player %d robs mine %d (guild %d member %d), %d left",
                         pid, mine_id, ses["slot"], ses["member"], left - 1)
            _fill_challenge(res, row, ses, vip, now)
            return 0, ""

        return _run(session, "150_2017", "SpardaMineChallengeRes", body)

    # -- 150_2021 ---------------------------------------------------------

    def _check_units(pid: int, units: list[int], ses: dict) -> tuple[int, str]:
        if len(units) != LINEUP_INTS:
            return sparda.STATUS_BAD_LINEUP, f"{len(units)} units, not {LINEUP_INTS}"
        heroes = [e for e in units[1:] if e]
        if not heroes:
            return sparda.STATUS_BAD_LINEUP, "no hero"
        if len(heroes) != len(set(heroes)):
            return sparda.STATUS_BAD_LINEUP, f"a hero is fielded twice: {units}"
        owned = {int(r["entry"]) for r in db.heroes_of(conn, pid)}
        missing = [e for e in heroes if e not in owned]
        if missing:
            return sparda.STATUS_NO_HERO, f"heroes {missing} not owned"
        angels = {int(r["angel_entry"]) for r in db.angels_of(conn, pid)}
        if units[0] and units[0] not in angels:
            return sparda.STATUS_NO_ANGEL, f"angel {units[0]} not owned"
        dead = [e for e in heroes if e in {int(x) for x in ses.get("dead_heroes", [])}]
        if units[0] and units[0] in {int(x) for x in ses.get("dead_angels", [])}:
            dead.append(units[0])
        if dead:
            return sparda.STATUS_BAD_LINEUP, f"{dead} fell in this session"
        return 0, ""

    def _positions(rows: list) -> list[int]:
        """[angel, hero at position 1..6] of snapshot rows (MMLineUpCell.lua:291-321)."""
        out = [0] * LINEUP_INTS
        for u in rows:
            if int(u["type"]) == bots.UNIT_TYPE_ANGEL:
                out[0] = int(u["entry"])
            elif 1 <= int(u["position"]) < LINEUP_INTS:
                out[int(u["position"])] = int(u["entry"])
        return out

    def battle(session: Session, req):
        def body(player, now, row, s, res):
            pid, mine_id = int(player["id"]), int(req.mine)
            status = sparda.write_gate(s)
            if status:
                return status, f"state {s.state}"
            ses = sparda.session_of(row)
            if not ses or int(ses["mine"]) != mine_id:
                return sparda.STATUS_TIME_UP, f"no session on mine {mine_id}"
            if int(ses["cd"]) <= now:
                return sparda.STATUS_TIME_UP, f"session ended at {ses['cd']}"
            if ses.get("pending"):
                return sparda.STATUS_IN_FIGHT, "a decided fight awaits 150_2023"
            if int(ses["fights"]) <= 0:
                return sparda.STATUS_NO_FIGHTS, "no fight left"
            if int(req.renter):
                return sparda.STATUS_BAD_LINEUP, f"renter {req.renter} (hires are off, O-W12-9)"
            units = [int(x) for x in req.units]
            status, why = _check_units(pid, units, ses)
            if status:
                return status, why
            power, _fight = sparda.own_power(registry, cfg, conn, pid, units, ses)
            slot, idx, army = int(ses["slot"]), int(ses["member"]), int(ses["army"])
            member = sparda.member_of(row, slot, idx)
            defender_power = int(member["power"][army])
            win = sparda.decide(power, defender_power)
            team = sparda.defender_team(registry, row, slot, idx, army)
            base = M("ClientFightTeamBase")(
                id=0, source=0, level=int(member["level"]), fightAbility=defender_power,
                name=str(member["name"]), avatar=int(member["avatar"]), origin="", district=0,
                avatar_type=int(member["avatar_type"]))
            for u in bots.routed(SimpleNamespace(units=team), ROUT_WIN if win else ROUT_LOSS):
                base.units.add().CopyFrom(u)
            res.defender.CopyFrom(base)
            res.units.extend(_positions(member["teams"][army]))
            res.flag = 0
            _write_session(pid, {**ses, "fights": int(ses["fights"]) - 1,
                                 "pending": {"win": win, "fielded": units}})
            log.info("150_2021 player %d mine %d team %d%s: power %d vs %d, %s", pid, mine_id,
                     army + 1, " (auto)" if req.auto else "", power, defender_power,
                     "win" if win else "loss")
            return 0, ""

        return _run(session, "150_2021", "SpardaMineBattleRes", body)

    # -- 150_2023 ---------------------------------------------------------

    def _team_stats(units, died: bool):
        msg = M("ClientFightTeamStats")()
        for u in units:
            hp = int(u.unit.max_hp)
            msg.stats.add(entry=int(u.refer), type=int(u.type), position=int(u.position),
                          hp=0 if died else hp, max_hp=hp, died=died, level=int(u.level),
                          star=int(u.star), quality=int(u.quality), model=int(u.model),
                          ability=int(u.ability))
        return msg

    def result(session: Session, req):
        def body(player, now, row, s, res):
            pid = int(player["id"])
            status = sparda.write_gate(s)
            if status:
                return status, f"state {s.state}"
            ses = sparda.session_of(row)
            pending = ses.get("pending") or {}
            if not pending:
                return sparda.STATUS_TIME_UP, "no pending fight"
            win, fielded = bool(pending["win"]), [int(x) for x in pending["fielded"]]
            if req.HasField("fight") and int(req.fight.fight_result) != int(win):
                log.info("150_2023 player %d: the client says %d, the server decided %d",
                         pid, int(req.fight.fight_result), int(win))
            slot, idx, army = int(ses["slot"]), int(ses["member"]), int(ses["army"])
            member = sparda.member_of(row, slot, idx)
            _power, attacker = sparda.own_power(registry, cfg, conn, pid, fielded, {})
            defender = sparda.defender_team(registry, row, slot, idx, army)
            new = sparda.apply_result(ses, win, fielded, cfg)
            done = win and sparda.rob_done(new, member["teams"])
            if done:
                exploit = int(ses["exploit"])
                prizes = [tuple(int(x) for x in p) for p in ses["prizes"]] + [
                    (sparda.CATEGORY_MERIT, 0, exploit)]
                changed = item.grant_prizes(conn, cfg, pid, prizes, commit=False)
                sparda.credit(conn, pid, exploit)
                robbed = [int(x) for x in json.loads(row["robbed"])] + [int(ses["mine"])]
                conn.execute("UPDATE sparda SET session = '{}', robbed = ? WHERE player_id = ?",
                             (json.dumps(robbed), pid))
                item.announce(registry, session, changed)
                notify.items_changed(registry, session, changed["items"])
                notify.player_changed(registry, session, {"gold": changed["gold"]})
                for category, refer, amount in prizes:
                    res.prizes.add(category=category, refer=refer, amount=amount)
                log.info("150_2023 player %d robbed mine %d: %s, merit %d paid", pid,
                         int(ses["mine"]), prizes, exploit)
            else:
                _write_session(pid, new)
            score = SCORE_WIN if win else 0
            res.fight_result, res.score, res.warn, res.rob_success = int(win), score, False, done
            fight = M("ClientFightResultFromServer")(
                reporter_id=0, fight_result=int(win), score=score, check_status=0, warn=False,
                upload=False)
            fight.stats.add().CopyFrom(_team_stats(attacker, died=not win))
            fight.stats.add().CopyFrom(_team_stats(defender, died=win))
            res.fight.CopyFrom(fight)
            log.info("150_2023 player %d mine %d team %d: %s, army %d, %d fights left", pid,
                     int(ses["mine"]), army + 1, "win" if win else "loss", int(new["army"]),
                     int(new["fights"]))
            return 0, ""

        return _run(session, "150_2023", "SpardaMineBattleResultRes", body)

    # -- 150_2025 ---------------------------------------------------------

    def giveup(session: Session, req):
        def body(player, now, row, s, res):
            ses = sparda.session_of(row)
            if ses:
                _write_session(int(player["id"]), {})
                log.info("150_2025 player %d gives up mine %d (the attempt is not refunded)",
                         int(player["id"]), int(ses["mine"]))
            return 0, ""

        return _run(session, "150_2025", "SpardaGiveupMineBattleRes", body)

    # -- 150_2027 ---------------------------------------------------------

    def buy(session: Session, req):
        def body(player, now, row, s, res):
            pid = int(player["id"])
            status = sparda.write_gate(s)
            if status:
                return status, f"state {s.state}"
            c = sparda.counters(cfg, row, int(player["vip"]), now)
            if c["buy_times"] >= c["total_buy"]:
                return sparda.STATUS_BUY_LIMIT, f"{c['buy_times']} of {c['total_buy']} bought"
            price = int(c["next_cost"])
            if int(player["diamond"]) < price:
                return sparda.STATUS_NO_DIAMOND, f"{player['diamond']} diamonds, {price} needed"
            db.spend(conn, pid, diamond=price, commit=False)
            conn.execute("UPDATE sparda SET robs_bought = robs_bought + 1 WHERE player_id = ?",
                         (pid,))
            bought = c["buy_times"] + 1
            res.buy_rob_cost = sparda.buy_price(cfg, bought + 1) if bought < c["total_buy"] else price
            diamond = conn.execute("SELECT diamond FROM players WHERE id = ?",
                                   (pid,)).fetchone()["diamond"]
            notify.player_changed(registry, session, {"diamond": int(diamond)})
            log.info("150_2027 player %d buys robbing attempt %d of %d for %d diamonds", pid,
                     bought, c["total_buy"], price)
            return 0, ""

        return _run(session, "150_2027", "SpardaBuyRobTimesRes", body)

    return {
        (150, 2017): challenge,
        (150, 2021): battle,
        (150, 2023): result,
        (150, 2025): giveup,
        (150, 2027): buy,
    }
