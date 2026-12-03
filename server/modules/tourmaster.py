"""The tournament master ladder and the shared panels (跨服争霸 大师赛; plan B2
Wave 9 B2): 151_2029, 151_2035, 151_2011, 151_2017, 151_2021, and
roll_season for login (wired in C1).

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/
view/ui/crossServerArena/):
- 151_2029 `CrossServerUI.lua:88` (states 5 and 1) and `:597`;
- 151_2035 `CrossServerLadderPanel.lua:68` (only with rank > 0 outside state 1);
- 151_2011 `CrossServerUI.lua:385`, `score/EnemyInfoPanel.lua:219`;
- 151_2017 `CrossServerScorePanel.lua:502`, `CrossServerLadderPanel.lua:404`,
  own defence `CrossServerLadderPanel.lua:166` ({L32 = own id, H32 = own
  district}), rank-board row `CrossServerUI.lua:135`;
- 151_2021 `CrossServerDefendPanel.lua:181` ({units = 21 entries}).

Fields the Lua reads:
- 151_2030 (`CrossServerUI.lua:213-239`): `g_timeManager:setTime(timestamp,
  time_zone_offset)` first, so both are the real values (settled 2); then
  `buy_times`, `max_buy_times`, `max_fight_times`, `can_fight_times`.
  `CrossServerLadderPanel` reads `rank` (0 = s00037, `:78-86`),
  `refresh_diamond` (`:44-71`), `end_time` (s00014 in state 5, s00073/s00083
  in state 1, `:283-291`), `enemys[]` (`ladder/EnemyLadderRender.lua`: `rank`,
  `hero`, `district_name`, `name`, `level`, `ability`), `hour_award` (> 0
  shows the s00047 talk, `:297-300`).
- 151_2036 (`CrossServerUI.lua:253-255`, `CrossServerLadderPanel.lua:437-442`):
  `enemys`, `refresh_diamond`.
- 151_2012 (`CrossServerUI.lua:360-365`, `EnemyInfoPanel.lua:185-193`):
  `buy_times`, `max_buy_times`; the client adds the attempt itself.
- 151_2018 (`CrossServerUI.lua:270-327` reindexes `teams[i].heroes` by
  `position`): `EnemyInfoPanel.lua:244-306` reads `district_name`,
  `player_name`, `level`, `skip_diamond`, `teams[1..3].angel.angelEntry` (a
  missing angel is a nil index, so every team carries one), the heroes'
  `fightAbility`, `rest_fight_num`, `total_fight_num`, `rank`
  (TOP_ARENA_TEAM_HIDE_RULE; 0 hides nothing); "View" reads `player_id.L32/
  H32`, `avatar`, `avatar_type` (`:111-119`), so every branch fills them.
- 151_2022 (`CrossServerDefendPanel.lua:363-372`): no field, floats f00231.

Run 24a row (b) (docs/dev-loop.md §7): the 151_2030 timestamp left the client
clock right, the own info is asked as {H32 1, L32 <own id>}, and the defence
save sent 21 units, per team the angel then heroes 1-6.

Codes (language.db; no Tounament*Res has a status, so all go in the header
through session.reply_status): 327938 钻石不足, 327941 英雄不存在, 327957
未满足此玩法的等级, 328457 女神不存在, 331015 达到购买上限, 335093 目标对手不存在,
338030 阵容不合法, 338048 玩家未入围大师赛, 338054 请求失败，当前阶段为休赛期,
338056 请求失败，当前阶段为积分赛, 338057 请求失败，积分赛已结束, 338059
请求失败，赛季已结束.

Hour coins are credited only by tournament.accrue; this module pushes
cross_rise_money and reports the amount as hour_award. Imports (standing
rule 14): no login, arena, toparena or other tour* module; the ancient-arena
line-ups (O-W9-9's fallback) are read with SQL.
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
from server.modules import notify, tournament
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.tourmaster")

SKIP_STAR = "TOUNAMENT_SCORE_SKIP_CHALLENGE_STAR"   # + the opponent's star 1-3
DEFENCE_UNITS = tournament.TEAMS * (tournament.HERO_SLOTS + 1)   # 21, run 24a

_default_rng = random.SystemRandom()


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    return str(raw)


def _ranks(offer: str) -> list[int]:
    return [int(x) for x in str(offer).split(",") if x]


def roll_season(conn: sqlite3.Connection, cfg: Config, pid: int, now: float) -> int:
    """At login: the tournament row's season roll (qualification and
    settlement mails), committed. A no-op without a row. Returns mails sent."""
    if conn.execute("SELECT 1 FROM tournament WHERE player_id = ?", (int(pid),)).fetchone() is None:
        return 0
    return int(tournament.load(conn, cfg, pid, now, commit=True)[1]["mails"])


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

    def _run(session: Session, what: str, res_name: str, body):
        """The shared frame: the level gate, then one transaction around
        load and `body(pid, now, player, row, s, res)`. body returns
        (status, why) to refuse; the load's writes are kept on a refusal."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(res_name)()
        if int(player["level"]) < cfg.function_unlock(tournament.FUNCTION):
            session.reply_status = tournament.STATUS_LEVEL_LOW
            log.info("%s for player %d refused %d: level %d", what, pid,
                     tournament.STATUS_LEVEL_LOW, int(player["level"]))
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, out = tournament.load(conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            s = tournament.season(cfg, now)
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

    def _phase_refusal(s, master_only: bool = False) -> tuple[int, str]:
        if s.state == tournament.STATE_SCORE:
            return tournament.STATUS_IN_SCORE, "score match"
        if s.state == tournament.STATE_SCORE_OVER:
            return tournament.STATUS_SCORE_OVER, "score match over"
        if master_only and s.state == tournament.STATE_OFF:
            return tournament.STATUS_SEASON_OVER, "season over"
        return 0, ""

    def _diamond(pid: int) -> int:
        return int(conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])

    def _row(pid: int):
        return conn.execute("SELECT * FROM tournament WHERE player_id = ?", (pid,)).fetchone()

    # -- 151_2029 ---------------------------------------------------------

    def master_main(session: Session, req):
        def body(pid, now, player, row, s, res):
            status, why = _phase_refusal(s)
            if status:
                return status, why
            amount = tournament.accrue(conn, cfg, row, now, s, commit=False)
            if amount > 0:
                # re-read: the core credited it (and load may have settled)
                coins = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?",
                                     (pid,)).fetchone()[0]
                notify.player_changed(registry, session, {"cross_rise_money": int(coins)})
            row = _row(pid)
            rank = int(row["master_rank"])
            ranks: list[int] = []
            if rank:
                ranks = _ranks(row["master_offer"])
                if not ranks:
                    ranks = tournament.master_enemy_ranks(rank)
                    # stored so the fight's offer check matches what was shown
                    conn.execute("UPDATE tournament SET master_offer = ? WHERE player_id = ?",
                                 (",".join(map(str, ranks)), pid))
            view = tournament.attempts(cfg, row, s)
            res.rank, res.refresh_diamond = rank, view["refresh_price"]
            res.end_time = s.master_end if s.state == tournament.STATE_MASTER else s.next_start
            cache: dict = {}
            for r in ranks:
                res.enemys.add().CopyFrom(
                    tournament.master_enemy_info(registry, cfg, conn, pid, r, cache))
            res.hour_award = int(amount)
            res.max_fight_times, res.can_fight_times = view["max_fight_times"], view["can_fight_times"]
            res.max_buy_times, res.buy_times = view["max_buy_times"], view["buy_times"]
            res.time_zone_offset, res.timestamp = tournament.tz_offset(), int(now)
            return 0, ""

        return _run(session, "151_2029", "TounamentMasterMainRes", body)

    # -- 151_2035 ---------------------------------------------------------

    def master_refresh(session: Session, req):
        def body(pid, now, player, row, s, res):
            status, why = _phase_refusal(s, master_only=True)
            if status:
                return status, why
            rank = int(row["master_rank"])
            if not rank:
                return tournament.STATUS_NOT_QUALIFIED, "not qualified"
            if rank <= 1:
                return tournament.STATUS_NO_TARGET, "no rank above 1 to draw"
            price = tournament.attempts(cfg, row, s)["refresh_price"]
            if _diamond(pid) < price:
                return tournament.STATUS_NO_DIAMOND, f"{_diamond(pid)} of {price} diamonds"
            db.spend(conn, pid, diamond=price, commit=False)
            ranks = tournament.master_refresh_ranks(rank, rand)
            conn.execute(
                "UPDATE tournament SET master_refresh_count = master_refresh_count + 1,"
                " master_offer = ? WHERE player_id = ?", (",".join(map(str, ranks)), pid))
            notify.player_changed(registry, session, {"diamond": _diamond(pid)})
            res.refresh_diamond = tournament.attempts(cfg, _row(pid), s)["refresh_price"]
            cache: dict = {}
            for r in ranks:
                res.enemys.add().CopyFrom(
                    tournament.master_enemy_info(registry, cfg, conn, pid, r, cache))
            log.info("151_2035 player %d paid %d, offer %s", pid, price, ranks)
            return 0, ""

        return _run(session, "151_2035", "TounamentMasterRefreshRes", body)

    # -- 151_2011 ---------------------------------------------------------

    def buy_challenge(session: Session, req):
        def body(pid, now, player, row, s, res):
            # attempts are bought only while a phase runs (TODO 520-522)
            if s.state == tournament.STATE_SCORE_OVER:
                return tournament.STATUS_SCORE_OVER, "score match over"
            if s.state not in (tournament.STATE_SCORE, tournament.STATE_MASTER):
                return tournament.STATUS_OFF_SEASON, "off season"
            view = tournament.attempts(cfg, row, s)
            # explicit cap: buy_price keeps the trailing |999 tier past it
            if view["buy_times"] >= view["max_buy_times"]:
                return tournament.STATUS_BUY_CAP, (
                    f"{view['buy_times']} of {view['max_buy_times']} bought")
            price = view["buy_price"]
            if _diamond(pid) < price:
                return tournament.STATUS_NO_DIAMOND, f"{_diamond(pid)} of {price} diamonds"
            db.spend(conn, pid, diamond=price, commit=False)
            conn.execute("UPDATE tournament SET buy_count = buy_count + 1 WHERE player_id = ?",
                         (pid,))
            notify.player_changed(registry, session, {"diamond": _diamond(pid)})
            after = tournament.attempts(cfg, _row(pid), s)
            res.max_buy_times, res.buy_times = after["max_buy_times"], after["buy_times"]
            log.info("151_2011 player %d paid %d, bought %d", pid, price, after["buy_times"])
            return 0, ""

        return _run(session, "151_2011", "TounamentBuyChallengeNumRes", body)

    # -- 151_2017 ---------------------------------------------------------

    def _own_lineups(pid: int, row) -> list[dict]:
        """The defence, else the ancient-arena line-ups (O-W9-9), else three
        empty teams."""
        if row["defence"]:
            return json.loads(row["defence"])
        top = conn.execute("SELECT lineups FROM top_arena WHERE player_id = ?",
                           (pid,)).fetchone()
        if top is not None and top["lineups"]:
            return json.loads(top["lineups"])
        return [{"heros": [0] * tournament.HERO_SLOTS, "angel": 0}
                for _ in range(tournament.TEAMS)]

    def player_info(session: Session, req):
        def body(pid, now, player, row, s, res):
            view = tournament.attempts(cfg, row, s)
            res.rest_fight_num, res.total_fight_num = view["can_fight_times"], view["max_fight_times"]
            res.max_buy_times, res.buy_times = view["max_buy_times"], view["buy_times"]
            res.district_name = ""
            who = tournament.parse_id(req.player_id, pid)
            if who is None:
                return tournament.STATUS_NO_TARGET, (
                    f"id {req.player_id.H32}/{req.player_id.L32}")
            kind, n = who
            if kind == "self":
                res.player_name, res.level = str(player["nickname"]), int(player["level"])
                res.avatar, res.avatar_type = int(player["avatar"]), int(player["avatar_type"])
                res.rank = int(row["master_rank"])
                for lu in _own_lineups(pid, row):
                    res.teams.add().CopyFrom(
                        tournament.own_simple_team(registry, cfg, conn, pid, lu))
                res.player_id.CopyFrom(tournament.client_id(registry, pid, bot=False))
                return 0, ""
            score = s.state in (tournament.STATE_SCORE, tournament.STATE_SCORE_OVER)
            enemies = json.loads(row["enemies"]) if row["enemies"] else []
            point = next((e for e in enemies if int(e["rank"]) == n), None) if score else None
            offer = []
            if not score and int(row["master_rank"]):
                offer = (_ranks(row["master_offer"])
                         or tournament.master_enemy_ranks(int(row["master_rank"])))
            limit = int(float(_var(cfg, tournament.RANK_LIMIT)))
            if point is not None:
                res.rank = 0                      # settled 5: no team hidden
                res.skip_diamond = int(float(_var(cfg, f"{SKIP_STAR}{int(point['star'])}")))
            elif n in offer or 1 <= n <= limit:
                res.rank = n                      # master rank, or the board rank
            else:
                return tournament.STATUS_NO_TARGET, f"bot {n} has no role in state {s.state}"
            team_bots = tournament.bot_teams(registry, cfg, conn, pid, n, {})
            lead = team_bots[0]
            res.player_name, res.level = lead.nickname, int(lead.level)
            res.avatar, res.avatar_type = int(lead.avatar), int(lead.avatar_type)
            for b in team_bots:
                res.teams.add().CopyFrom(tournament.simple_team(registry, b))
            res.player_id.CopyFrom(tournament.client_id(registry, n, bot=True))
            return 0, ""

        return _run(session, "151_2017", "TounamentPlayerInfoRes", body)

    # -- 151_2021 ---------------------------------------------------------

    def set_defence(session: Session, req):
        def body(pid, now, player, row, s, res):
            units = [int(u) for u in req.units]
            if len(units) != DEFENCE_UNITS:
                return tournament.STATUS_BAD_LINEUP, f"{len(units)} units, not {DEFENCE_UNITS}"
            teams = tournament.teams_from_units(units)
            status, why = tournament.check_teams(conn, pid, teams)
            if status:
                return status, why
            conn.execute("UPDATE tournament SET defence = ? WHERE player_id = ?",
                         (json.dumps(teams), pid))
            log.info("151_2021 player %d saved the defence %s", pid, teams)
            return 0, ""

        return _run(session, "151_2021", "TounamentSetDefenseBattleRes", body)

    return {
        (151, 2029): master_main,
        (151, 2035): master_refresh,
        (151, 2011): buy_challenge,
        (151, 2017): player_info,
        (151, 2021): set_defence,
    }
