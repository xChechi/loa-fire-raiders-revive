"""The tournament point match 积分赛 (plan B2 Wave 9 B1): 151_2001, 151_2041,
151_2003, 151_2005, 151_2009, 151_2013 and 151_2015 (score and master fight).

The core (season, state row, ladders, ids, attempts, teams, relay) is in
tournament.py; this module holds only the handlers. Paths are under
.stock/assets/scripts/app/game/; the client was read on 02-12-2026 and run
24a (docs/dev-loop.md §7) saw it.

Live senders and what the listeners read (standing rule 13):
- 151_2041 TounamentQuerySeasonStateReq: view/RPGGame.lua:323 at every game
  load; 151_2042 caches the Res as "CrossServer" (RPGGame.lua:329-332) and
  card 3 of the arena selector reads season_state (view/ui/arenaTypeSelect/
  ArenaTypeRenderNew.lua:218-252). Answered at any level.
- 151_2001 TounamentQueueReq: type/FunctionType.lua:1605; 151_2002 opens
  UI_CROSS_SERVER with {data = msg} (FunctionType.lua:1000-1002), whose init
  sends 151_2003 in state 3/4 and 151_2029 in 5/1 (view/ui/crossServerArena/
  CrossServerUI.lua:81-93). The client's own level gate is openUIById, so
  this answers at any level. States 2 and 0 are never sent (settled 1).
- 151_2003 TounamentPointMainReq: CrossServerUI.lua:84; 151_2004 (:186-210)
  builds CrossServerScorePanel from point, rank (0 = s00060 无排名), the three
  treasures, star, refresh_diamond, end_time (absolute), enemys[] and the
  attempt fields max_buy_times, buy_times, can_fight_times, max_fight_times
  (:199-204). store_limit_rank is read by no Lua. The rank is
  tournament.point_rank, the source the 151_2032 board uses too, because
  that board's self_rank overwrites the panel's rank (run 24a outcome 3).
- 151_2005 TounamentPointRefreshReq: CrossServerScorePanel.lua:182 (the
  client checks the state, the diamonds and that no box is running,
  :160-185); 151_2006 → refreshEnemy: refresh_diamond, enemys, star 0, boxes
  reset (CrossServerUI.lua:248-250; CrossServerScorePanel.lua:536-567).
- 151_2009 TounamentPointTreasureReq {star}: score/ScoreBoxDetailPanel.lua:92
  (star = the box's threshold of TOUNAMENT_POINT_TREASURE); 151_2010 marks
  the box, shows prizes, and refreshes the opponents when enemys is non-empty
  (CrossServerScorePanel.lua:288-302).
- 151_2013 TounamentSkipChallengeReq {defender_id}: score/EnemyInfoPanel.lua:
  159; 151_2014 marks the enemy won, adds its star, floats point_award /
  money_award, sets point = now_point, rank = now_point_rank and adds
  money_award to cross_money locally (CrossServerScorePanel.lua:264-275,
  620-637). The cross_money push carries the absolute value and goes out
  after the reply, so the local add is overwritten correctly (settled 7).
- 151_2015 TounamentFightReq {defender_id, attacker_teams[3], defender_rank}:
  CrossServerUI.lua:155-183. Run 24a: six heroes per team with entry 0 in
  the empty slots, stale levels and abilities (so only entries are read,
  tournament.teams_from_req), no defender_rank in the score match and the
  rank in the master match. 151_2016 → openFightPanel (CrossServerUI.lua:
  242-245, 535-563): score rank = now_point_rank, master rank = master_rank;
  rank_change true skips the fight panel and the ladder takes master_enemys.
  The fight listener adds no coins itself (:537-545), so cross_money is
  pushed.

Refusals (no Tounament*Res has a status field, so every one goes in the
header through session.reply_status with an empty Res; language.db opened
02-12-2026): 327681 系统内部错误, 327938 钻石不足, 327957 未满足此玩法的等级,
328051 跨服争霸比赛未开启, 335093 目标对手不存在, 338024 挑战次数不足,
338030 阵容不合法 (and 327941 英雄不存在 / 328457 女神不存在 from
tournament.check_teams), 338032 条件未达到,无法购买, 338035
个人跨服积分赛星数宝箱已领取, 338048 玩家未入围大师赛, 338054
请求失败，当前阶段为休赛期, 338057 请求失败，积分赛已结束, 338058
请求失败，当前阶段为大师赛.

Every handler but 151_2001/151_2041 is one transaction (standing rule 9):
the outbox mark, tournament.load(commit=False), the checks, the writes and
one commit; any failure rolls back and trims the outbox. A refusal still
commits load's own writes (the row, the day roll, a catch-up decision).

Imports (standing rule 14): no login, arena or toparena.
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
from server.modules import bots, drops, item, notify, tournament
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.tourpoint")

PHASE_SCORE = 3                 # tournament_records.phase
PHASE_MASTER = 5
TREASURES = 3                   # tournament.treasures holds one flag per box
POINT_TREASURE = "TOUNAMENT_POINT_TREASURE"         # "3|2702000,7|2701000,10|2700000"
SKIP_PRICE = "TOUNAMENT_SCORE_SKIP_CHALLENGE_STAR{}"

_default_rng = random.SystemRandom()


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _boxes(cfg: Config) -> list[tuple[int, int]]:
    """(star threshold, drop id) per box, in the treasures column's order."""
    out = []
    for part in _var(cfg, POINT_TREASURE).split(","):
        star, drop = part.split("|")
        out.append((int(star), int(drop)))
    if len(out) != TREASURES:
        raise ValueError(f"variables.{POINT_TREASURE} has {len(out)} boxes, not {TREASURES}")
    return out


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    rand = rng or _default_rng
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _empty(cls: str):
        res = M(cls)()
        fill_required(res)
        return res

    def _run(session: Session, what: str, cls: str, body):
        """The shared transaction. body(player, row, season, now) returns
        (status, why, res); a non-zero status answers an empty `cls`."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        if int(player["level"]) < cfg.function_unlock(tournament.FUNCTION):
            status, why, res = tournament.STATUS_LEVEL_LOW, f"level {player['level']}", None
        else:
            mark = len(session.outbox)
            try:
                row, info = tournament.load(conn, cfg, pid, now, commit=False)
                if info["mails"]:
                    notify.mail_arrived(registry, session)
                # load may have credited a catch-up settlement: read it again.
                player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
                status, why, res = body(player, row, tournament.season(cfg, now), now)
                conn.commit()
            except Exception:
                conn.rollback()
                del session.outbox[mark:]
                raise
        if status:
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            session.reply_status = status
            return _empty(cls)
        fill_required(res)
        return res

    def _score_view_status(s) -> tuple[int, str]:
        """The score panel exists in states 3 and 4 only."""
        if s.state == tournament.STATE_MASTER:
            return tournament.STATUS_IN_MASTER, "master match"
        if s.state == tournament.STATE_OFF:
            return tournament.STATUS_OFF_SEASON, "off-season"
        return 0, ""

    def _stored(pid: int, row) -> list[dict]:
        """The season's draw, made and stored on first sight."""
        if row["enemies"]:
            return json.loads(row["enemies"])
        return _redraw(pid)

    def _redraw(pid: int) -> list[dict]:
        enemies = tournament.point_enemies(registry, cfg, conn, pid, rand)
        conn.execute("UPDATE tournament SET enemies = ? WHERE player_id = ?",
                     (json.dumps(enemies), pid))
        return enemies

    def _enemy_msgs(pid: int, enemies) -> list:
        cache: dict = {}
        return [tournament.enemy_info(registry, cfg, conn, pid, e, cache) for e in enemies]

    def _opponent(pid: int, enemies, cid) -> int | None:
        """The index of the stored, not yet beaten opponent `cid` names."""
        parsed = tournament.parse_id(cid, pid)
        if parsed is None or parsed[0] != "bot":
            return None
        return next((k for k, e in enumerate(enemies)
                     if int(e["rank"]) == parsed[1] and not int(e["win"])), None)

    def _point_fight_status(s, now) -> tuple[int, str]:
        if s.state == tournament.STATE_SCORE_OVER:
            return tournament.STATUS_SCORE_OVER, "score match over"
        if s.state != tournament.STATE_SCORE or not tournament.fight_open(cfg, s, now):
            return tournament.STATUS_CLOSED, f"state {s.state}, closed at {now}"
        return 0, ""

    def _win(pid: int, row, enemies, k: int, s, now: int) -> tuple[int, int, int, dict]:
        """O-W9-4's awards for beating or skipping opponent k: points, stars,
        the win flag, the score coins and the best point rank."""
        star = int(enemies[k]["star"])
        points, coins = tournament.POINTS_PER_STAR * star, tournament.COINS_PER_STAR * star
        enemies[k]["win"] = 1
        conn.execute(
            "UPDATE tournament SET point = point + ?, star = star + ?, enemies = ?"
            " WHERE player_id = ?", (points, star, json.dumps(enemies), pid),
        )
        out = item.grant_prizes(conn, cfg, pid, [(item.CATEGORY_CROSS_MONEY, 0, coins)],
                                commit=False)
        now_point = int(row["point"]) + points
        tournament.update_max_point_rank(conn, cfg, pid, now_point, s, now, commit=False)
        return points, coins, now_point, out

    def _use_attempt(pid: int) -> None:
        conn.execute("UPDATE tournament SET fight_used = fight_used + 1 WHERE player_id = ?",
                     (pid,))

    def _diamond(pid: int) -> int:
        return int(conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])

    # -- 151_2041 / 151_2001 ----------------------------------------------------

    def _state(cls: str):
        s = tournament.season(cfg, now_of())
        res = M(cls)(season_state=s.state, season_state_end_time=s.state_end)
        fill_required(res)
        return res

    def season_state(session: Session, req):
        return _state("TounamentQuerySeasonStateRes")

    def queue(session: Session, req):
        return _state("TounamentQueueRes")

    # -- 151_2003 ------------------------------------------------------------------

    def point_main(session: Session, req):
        def body(player, row, s, now):
            status, why = _score_view_status(s)
            if status:
                return status, why, None
            pid = int(player["id"])
            enemies = _stored(pid, row)
            view = tournament.attempts(cfg, row, s)
            res = M("TounamentPointMainRes")(
                point=int(row["point"]), star=int(row["star"]),
                rank=tournament.point_rank(cfg, int(row["point"]), s, now),
                refresh_diamond=view["refresh_price"], end_time=s.score_end,
                store_limit_rank=0, max_fight_times=view["max_fight_times"],
                can_fight_times=view["can_fight_times"],
                max_buy_times=view["max_buy_times"], buy_times=view["buy_times"],
            )
            res.treasures.extend(c == "1" for c in str(row["treasures"]))
            for e in _enemy_msgs(pid, enemies):
                res.enemys.add().CopyFrom(e)
            return 0, "", res

        return _run(session, "151_2003", "TounamentPointMainRes", body)

    # -- 151_2005 ------------------------------------------------------------------

    def point_refresh(session: Session, req):
        def body(player, row, s, now):
            if s.state != tournament.STATE_SCORE:
                status, why = _score_view_status(s)
                return (status or tournament.STATUS_SCORE_OVER), why or "score match over", None
            pid = int(player["id"])
            price = tournament.attempts(cfg, row, s)["refresh_price"]
            if int(player["diamond"]) < price:
                return (tournament.STATUS_NO_DIAMOND,
                        f"{player['diamond']} of {price} diamonds", None)
            db.spend(conn, pid, diamond=price, commit=False)
            enemies = _redraw(pid)
            conn.execute(
                "UPDATE tournament SET star = 0, treasures = '000',"
                " refresh_count = refresh_count + 1 WHERE player_id = ?", (pid,),
            )
            row = conn.execute("SELECT * FROM tournament WHERE player_id = ?", (pid,)).fetchone()
            res = M("TounamentPointRefreshRes")(
                refresh_diamond=tournament.attempts(cfg, row, s)["refresh_price"])
            for e in _enemy_msgs(pid, enemies):
                res.enemys.add().CopyFrom(e)
            notify.player_changed(registry, session, {"diamond": _diamond(pid)})
            log.info("player %d refreshed the point opponents for %d diamonds", pid, price)
            return 0, "", res

        return _run(session, "151_2005", "TounamentPointRefreshRes", body)

    # -- 151_2009 ------------------------------------------------------------------

    def point_treasure(session: Session, req):
        def body(player, row, s, now):
            status, why = _score_view_status(s)
            if status:
                return status, why, None
            pid, want = int(player["id"]), int(req.star)
            boxes = _boxes(cfg)
            k = next((i for i, (star, _drop) in enumerate(boxes) if star == want), None)
            if k is None:
                return tournament.STATUS_INTERNAL, f"no box at {want} stars", None
            flags = list(str(row["treasures"]))
            if flags[k] == "1":
                return tournament.STATUS_BOX_CLAIMED, f"box {want} claimed", None
            if int(row["star"]) < want:
                return tournament.STATUS_NOT_REACHED, f"{row['star']} of {want} stars", None
            rolled = drops.roll(cfg, boxes[k][1], rand)
            out = item.grant_prizes(conn, cfg, pid, drops.as_triples(rolled), commit=False)
            flags[k] = "1"
            conn.execute("UPDATE tournament SET treasures = ? WHERE player_id = ?",
                         ("".join(flags), pid))
            res = M("TounamentPointTreasureRes")()
            for p in drops.to_prize_entries(registry, rolled):
                res.prizes.add().CopyFrom(p)
            if all(f == "1" for f in flags):
                # O-W9-3: the claim that leaves every box claimed redraws for
                # free (CrossServerScorePanel.lua:296-300).
                enemies = _redraw(pid)
                conn.execute("UPDATE tournament SET star = 0, treasures = '000'"
                             " WHERE player_id = ?", (pid,))
                for e in _enemy_msgs(pid, enemies):
                    res.enemys.add().CopyFrom(e)
            notify.items_changed(registry, session, out["items"])
            item.announce(registry, session, out)
            log.info("player %d claimed the %d-star box (drop %d)", pid, want, boxes[k][1])
            return 0, "", res

        return _run(session, "151_2009", "TounamentPointTreasureRes", body)

    # -- 151_2013 ------------------------------------------------------------------

    def skip(session: Session, req):
        def body(player, row, s, now):
            status, why = _point_fight_status(s, now)
            if status:
                return status, why, None
            pid = int(player["id"])
            enemies = _stored(pid, row)
            k = _opponent(pid, enemies, req.defender_id)
            if k is None:
                return (tournament.STATUS_NO_TARGET,
                        f"no open opponent {req.defender_id.H32}/{req.defender_id.L32}", None)
            if not tournament.attempts(cfg, row, s)["can_fight_times"]:
                return tournament.STATUS_NO_COUNT, f"{row['fight_used']} fights used", None
            price = int(float(_var(cfg, SKIP_PRICE.format(int(enemies[k]["star"])))))
            if int(player["diamond"]) < price:
                return (tournament.STATUS_NO_DIAMOND,
                        f"{player['diamond']} of {price} diamonds", None)
            db.spend(conn, pid, diamond=price, commit=False)
            _use_attempt(pid)
            points, coins, now_point, out = _win(pid, row, enemies, k, s, now)
            notify.player_changed(registry, session,
                                  {"diamond": _diamond(pid), **out["coins"]})
            res = M("TounamentSkipChallengeRes")(
                point_award=points, money_award=coins, now_point=now_point,
                now_point_rank=tournament.point_rank(cfg, now_point, s, now),
            )
            log.info("player %d skipped bot %d for %d diamonds: +%d points, +%d coins",
                     pid, int(enemies[k]["rank"]), price, points, coins)
            return 0, "", res

        return _run(session, "151_2013", "TounamentSkipChallengeRes", body)

    # -- 151_2015 ------------------------------------------------------------------

    def _record(pid: int, s, phase: int, rank: int, defender_rank: int, out, teams,
                bots_, change: int, now: int) -> None:
        own = [tournament.own_simple_team(registry, cfg, conn, pid, t) for t in teams]
        conn.execute(
            "INSERT INTO tournament_records (player_id, season, phase, defender_id,"
            " defender_rank, final_result, change_rank, rounds, attacker_teams,"
            " defender_teams, fight_time) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, s.season_id, phase, bots.BOT_OBJ_BASE + int(rank),
             int(defender_rank), int(out.final_result), int(change), out.rounds,
             tournament.teams_to_json(own),
             tournament.teams_to_json([tournament.simple_team(registry, b) for b in bots_]),
             now),
        )

    def _offer(row) -> list[int]:
        """The master offer as stored (B2's 151_2029 stores the four it shows)."""
        return [int(x) for x in str(row["master_offer"]).split(",") if x]

    def _store_offer(pid: int, ranks) -> None:
        conn.execute("UPDATE tournament SET master_offer = ? WHERE player_id = ?",
                     (",".join(str(r) for r in ranks), pid))

    def _master_enemys(res, pid: int, ranks) -> None:
        cache: dict = {}
        for r in ranks:
            res.master_enemys.add().CopyFrom(
                tournament.master_enemy_info(registry, cfg, conn, pid, r, cache))

    def _point_fight(session, player, row, s, now, req):
        status, why = _point_fight_status(s, now)
        if status:
            return status, why, None
        pid = int(player["id"])
        enemies = _stored(pid, row)
        k = _opponent(pid, enemies, req.defender_id)
        if k is None:
            return (tournament.STATUS_NO_TARGET,
                    f"no open opponent {req.defender_id.H32}/{req.defender_id.L32}", None)
        if not tournament.attempts(cfg, row, s)["can_fight_times"]:
            return tournament.STATUS_NO_COUNT, f"{row['fight_used']} fights used", None
        teams = tournament.teams_from_req(req.attacker_teams)
        status, why = tournament.check_teams(conn, pid, teams)
        if status:
            return status, why, None
        rank = int(enemies[k]["rank"])
        bots_ = tournament.bot_teams(registry, cfg, conn, pid, rank, {})
        out = tournament.relay(registry, cfg, conn, pid, player, teams, bots_, rand, now)
        _use_attempt(pid)
        _record(pid, s, PHASE_SCORE, rank, 0, out, teams, bots_, 0, now)
        points = coins = 0
        now_point = int(row["point"])
        if out.final_result == 1:
            points, coins, now_point, granted = _win(pid, row, enemies, k, s, now)
            notify.player_changed(registry, session, granted["coins"])
        res = M("TounamentFightRes")(
            final_result=out.final_result, point_award=points, money_award=coins,
            now_point=now_point, now_point_rank=tournament.point_rank(cfg, now_point, s, now),
        )
        for r in out.results:
            res.results.add().CopyFrom(r)
        log.info("player %d fought point bot %d: result %d, +%d points",
                 pid, rank, out.final_result, points)
        return 0, "", res

    def _master_fight(session, player, row, s, now, req):
        if not tournament.fight_open(cfg, s, now):
            return tournament.STATUS_CLOSED, f"master closed at {now}", None
        pid, old = int(player["id"]), int(row["master_rank"])
        if not old:
            return tournament.STATUS_NOT_QUALIFIED, "no master rank", None
        offer = _offer(row)
        parsed = tournament.parse_id(req.defender_id, pid)
        target = int(req.defender_rank) if req.HasField("defender_rank") else 0
        if not target and parsed is not None and parsed[0] == "bot":
            target = parsed[1]
        if parsed != ("bot", target) or target not in offer:
            # CrossServerUI.lua:553, CrossServerLadderPanel.lua:496-501: the
            # client skips the fight and redraws the ladder. No stored offer
            # (no ladder was shown since decide cleared it): store and show
            # the default four.
            if not offer:
                offer = tournament.master_enemy_ranks(old)
                _store_offer(pid, offer)
            res = M("TounamentFightRes")(final_result=0, master_rank=old, rank_change=True)
            _master_enemys(res, pid, offer)
            log.info("player %d challenged master rank %d off the offer %s", pid, target, offer)
            return 0, "", res
        if not tournament.attempts(cfg, row, s)["can_fight_times"]:
            return tournament.STATUS_NO_COUNT, f"{row['fight_used']} fights used", None
        teams = tournament.teams_from_req(req.attacker_teams)
        status, why = tournament.check_teams(conn, pid, teams)
        if status:
            return status, why, None
        bots_ = tournament.bot_teams(registry, cfg, conn, pid, target, {})
        out = tournament.relay(registry, cfg, conn, pid, player, teams, bots_, rand, now)
        _use_attempt(pid)
        new = target if out.final_result == 1 and target < old else old
        if new != old:
            # The ticks since coins_at are paid at the old rank (accrue is the
            # only hour-coin credit, O-W9-6) before the rank moves.
            amount = tournament.accrue(conn, cfg, row, now, s, commit=False)
            if amount > 0:
                left = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?",
                                    (pid,)).fetchone()[0]
                notify.player_changed(registry, session, {"cross_rise_money": int(left)})
            offer = tournament.master_enemy_ranks(new)
            conn.execute("UPDATE tournament SET master_rank = ? WHERE player_id = ?",
                         (new, pid))
            _store_offer(pid, offer)
        _record(pid, s, PHASE_MASTER, target, target, out, teams, bots_, old - new, now)
        res = M("TounamentFightRes")(final_result=out.final_result, master_rank=new,
                                     rank_change=False)
        for r in out.results:
            res.results.add().CopyFrom(r)
        _master_enemys(res, pid, offer)
        log.info("player %d fought master rank %d: result %d, rank %d -> %d",
                 pid, target, out.final_result, old, new)
        return 0, "", res

    def fight(session: Session, req):
        def body(player, row, s, now):
            if s.state == tournament.STATE_MASTER and tournament.MASTER_PHASE:
                return _master_fight(session, player, row, s, now, req)
            return _point_fight(session, player, row, s, now, req)

        return _run(session, "151_2015", "TounamentFightRes", body)

    return {
        (151, 2001): queue,
        (151, 2003): point_main,
        (151, 2005): point_refresh,
        (151, 2009): point_treasure,
        (151, 2013): skip,
        (151, 2015): fight,
        (151, 2041): season_state,
    }
