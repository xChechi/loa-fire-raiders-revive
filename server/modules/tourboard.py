"""Tournament reports, rank boards and the shop ranks (跨服争霸; plan B2 Wave 9 B3):
151_2019, 151_2025, 151_2031, 151_2033, 151_2037. Registered in C1.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 151_2019 TounamentFightReportReq: view/ui/crossServerArena/CrossServerLadderPanel.lua:140
  (the score panel's report button is commented out, CrossServerScorePanel.lua:209-215).
- 151_2025 TounamentQueryReportDetailReq {report_id}: CrossServerReportRenderM.lua:163
  `g_socketManager:sendMsg("151_2025",{report_id = self.data.report_id})`, and
  CrossServerReportRenderO.lua:116 (the same line).
- 151_2031 TounamentPointRankReq {index}: CrossServerScorePanel.lua:235 (index 0), paging
  CrossServerRankPanel.lua:297 `g_socketManager:sendMsg("151_2031",{index = self.page+dir})`.
- 151_2033 TounamentMasterRankReq {index}: CrossServerLadderPanel.lua:119, paging
  CrossServerRankPanel.lua:299.
- 151_2037 TounamentRpcPlayerInfoReq {player_id, player_district}: view/ui/AllShopUI.lua:
  608-615 on a store 15-18 tab (`{player_id = g_roleData.player.id, player_district =
  g_roleData.player.district}`); run 24a decoded it as {player_id 1, player_district 1}.

What the client reads:
- 151_2020 (CrossServerReport.lua:210-213): my_reports, no1_reports, is_master_player
  (false selects the champion tab, :215-221). A row (CrossServerReportRenderM.lua:64-133)
  compares attacker_id / defender_id L32 and H32 to the player, then reads the other
  side's name, district (g_tools:getServerName, :69, :81), avatar, avatar_type,
  fight_result (:64), fight_time (:105-107), change_rank (:114, :124) and report_id
  (:163). CrossServerReportRenderO.lua:78-109 reads every attacker_* / defender_* field.
- 151_2026 (CrossServerUI.lua:330-332, 440-499): defender_id (:444), attacker_teams /
  defender_teams, three per side, each `heroes[].fightAbility` and `angel.fightAbility`
  / `angel.angelEntry` (:464-484, so the angel must be present), final_result (:487),
  details[].report_id / fight_result / attacker_index / defender_index (:490-496; the
  report_id is the round's replay id). fight_index and the dead flags are read by no
  Lua (grep); they are filled from the round anyway.
- 151_2032 / 151_2034 (CrossServerRankPanel.lua:22-55): self_rank (0 = z000050, > 300 =
  s00093, :57-64), self_points (:68), players[], index (:45). Rows are numbered
  page x 50 + i by the client (:268), 50 a page up to TOUNAMENT_MASTER_RANK_LIMIT
  (:242, :307-322). A row (CrossServerRankPanelRender.lua:40-93) reads district_name,
  name, level, ability (master) or points (point board), avatar, avatar_type; a tap
  asks 151_2017 with the row's id (CrossServerRankPanel.lua:85, CrossServerUI.lua:
  133-136). Run 24a outcome 3: 151_2032.self_rank overwrites the score panel's rank,
  so it comes from tournament.point_rank, the source 151_2003 uses.
- 151_2038 (AllShopUI.lua:669-674): max_point_rank and now_master_rank, for
  StoreDataHelp:getCrossShopData (view/ui/allStore/StoreDataHelp.lua:58-107).

Rules (O-W9-5, O-W9-6, O-W9-9, O-W9-10):
- Reports are this season's tournament_records of the player, newest first, at most
  tournament.REPORT_LIMIT; no1_reports is empty (no champion is simulated);
  is_master_player = master_rank > 0. The attacker is the player, the defender the
  lead bot (records' defender_id = bots.Bot.player_id, BOT_OBJ_BASE + rank).
- The point board holds the bots by tournament.bot_points with the player inserted at
  tournament.point_rank when it has points (the bots below it move down one); the
  master board holds the bot of each rank and the player at master_rank. The player's
  own row's ability is the power of its stored defence, else of its ancient-arena
  line-ups (O-W9-9's fallback, read with SQL: no toparena import), else 0.
- 151_2037 answers at any level and phase (the shop asks for it); the other four
  refuse below cfg.function_unlock(80000).

Codes (language.db, in the header through session.reply_status; no Tounament*Res has a
status field): 327957 未满足此玩法的等级, 331022 战报已过期 (the code fightreport.py
uses), 335093 目标对手不存在 (a 151_2037 id that is not the player's own).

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
from server.modules import bots, notify, tournament
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.tourboard")

PAGE_ROWS = 50                  # CrossServerRankPanel.lua:268, 309
STATUS_LEVEL_LOW = tournament.STATUS_LEVEL_LOW      # 327957 未满足此玩法的等级
STATUS_EXPIRED = 331022                             # 战报已过期 (fightreport.py:80)
STATUS_NO_TARGET = tournament.STATUS_NO_TARGET      # 335093 目标对手不存在


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _locked(player) -> bool:
        return int(player["level"]) < cfg.function_unlock(tournament.FUNCTION)

    def _empty(name: str):
        res = M(name)()
        fill_required(res)
        return res

    def _refused(session: Session, name: str, pid: int, status: int, why: str):
        log.warning("%s for player %d refused %d: %s", name, pid, status, why)
        session.reply_status = status
        return _empty(name)

    def _limit() -> int:
        raw = cfg.variable(tournament.RANK_LIMIT)
        if raw in (None, ""):
            raise KeyError(f"variables.{tournament.RANK_LIMIT} is missing")
        return int(float(raw))

    def _serve(session: Session, name: str, build, gated: bool = True):
        """One transaction: load (which may decide, settle and mail), build the
        answer, commit once; on failure roll back and drop the queued pushes."""
        player = _player(session)
        pid = int(player["id"])
        if gated and _locked(player):
            return _refused(session, name, pid, STATUS_LEVEL_LOW,
                            f"player level {player['level']}")
        mark = len(session.outbox)
        try:
            now = int(now_of())
            row, out = tournament.load(conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            res = build(session, player, row, now)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        return res

    # -- the player's own row -------------------------------------------------

    def _own_ability(pid: int, row) -> int:
        teams = json.loads(row["defence"]) if row["defence"] else None
        if teams is None:
            top = conn.execute("SELECT lineups FROM top_arena WHERE player_id = ?",
                               (pid,)).fetchone()
            teams = json.loads(top["lineups"]) if top and top["lineups"] else []
        return sum(bots.power(tournament.own_units(registry, cfg, conn, pid, t))
                   for t in teams)

    def _own_row(name: str, player, row):
        pid = int(player["id"])
        msg = M(name)(
            name=str(player["nickname"]), level=int(player["level"]),
            avatar=int(player["avatar"]), avatar_type=int(player["avatar_type"]),
            ability=_own_ability(pid, row), district_name="",
        )
        msg.id.CopyFrom(tournament.client_id(registry, pid, bot=False))
        return msg

    def _ranks(index: int) -> range:
        first = PAGE_ROWS * int(index) + 1
        return range(first, min(first + PAGE_ROWS - 1, _limit()) + 1)

    # -- 151_2019 reports -----------------------------------------------------

    def _lead(pid: int, defender_id: int, cache: dict):
        rank = bots.bot_rank_of(defender_id)
        if rank is None:
            raise ValueError(f"tournament_records.defender_id {defender_id} names no bot")
        if rank not in cache:
            cache[rank] = bots.bot(registry, cfg, conn, pid, rank)
        return rank, cache[rank]

    def reports(session: Session, req):
        def build(session, player, row, now):
            pid = int(player["id"])
            res = M("TounamentFightReportRes")(is_master_player=int(row["master_rank"]) > 0)
            cache: dict = {}
            recs = conn.execute(
                "SELECT * FROM tournament_records WHERE player_id = ? AND season = ?"
                " ORDER BY id DESC LIMIT ?", (pid, str(row["season"]), tournament.REPORT_LIMIT),
            ).fetchall()
            for rec in recs:
                rank, lead = _lead(pid, int(rec["defender_id"]), cache)
                r = res.my_reports.add(
                    report_id=int(rec["id"]),
                    attacker_name=str(player["nickname"]), attacker_district="",
                    attacker_level=int(player["level"]), attacker_avatar=int(player["avatar"]),
                    attacker_avatar_type=int(player["avatar_type"]),
                    defender_name=lead.nickname, defender_district="",
                    defender_level=int(lead.level), defender_avatar=int(lead.avatar),
                    defender_avatar_type=int(lead.avatar_type),
                    fight_result=int(rec["final_result"]), fight_time=int(rec["fight_time"]),
                    change_rank=int(rec["change_rank"]),
                )
                r.attacker_id.CopyFrom(tournament.client_id(registry, pid, bot=False))
                r.defender_id.CopyFrom(tournament.client_id(registry, rank, bot=True))
            fill_required(res)
            log.info("151_2019 player %d: %d reports, master player %s",
                     pid, len(recs), res.is_master_player)
            return res

        return _serve(session, "TounamentFightReportRes", build)

    # -- 151_2025 report detail -----------------------------------------------

    def detail(session: Session, req):
        name = "TounamentQueryReportDetailRes"

        def build(session, player, row, now):
            pid = int(player["id"])
            rec = conn.execute(
                "SELECT * FROM tournament_records WHERE id = ? AND player_id = ?",
                (int(req.report_id), pid),
            ).fetchone()
            if rec is None:
                return _refused(session, name, pid, STATUS_EXPIRED,
                                f"no record {req.report_id} of this player")
            rank = bots.bot_rank_of(int(rec["defender_id"]))
            if rank is None:
                raise ValueError(f"tournament_records.defender_id {rec['defender_id']} names no bot")
            att = tournament.teams_from_json(registry, str(rec["attacker_teams"]))
            dfd = tournament.teams_from_json(registry, str(rec["defender_teams"]))
            res = M(name)(final_result=int(rec["final_result"]))
            for t in att:
                res.attacker_teams.add().CopyFrom(t)
            for t in dfd:
                res.defender_teams.add().CopyFrom(t)
            for k, rd in enumerate(json.loads(rec["rounds"]), start=1):
                a, d, won = int(rd["attacker_index"]), int(rd["defender_index"]), int(rd["fight_result"])
                det = res.details.add(
                    report_id=int(rd["reporter"]), fight_result=won, fight_index=k,
                    attacker_index=a, defender_index=d,
                    attacker_angel_dead=not won, defender_angel_dead=bool(won),
                )
                det.attacker_hero_deads.extend([not won] * len(att[a].heroes))
                det.defender_hero_deads.extend([bool(won)] * len(dfd[d].heroes))
            res.attacker_id.CopyFrom(tournament.client_id(registry, pid, bot=False))
            res.defender_id.CopyFrom(tournament.client_id(registry, rank, bot=True))
            fill_required(res)
            log.info("151_2025 player %d: record %d, %d rounds", pid, int(rec["id"]),
                     len(res.details))
            return res

        return _serve(session, name, build)

    # -- 151_2031 point board -------------------------------------------------

    def point_board(session: Session, req):
        def build(session, player, row, now):
            pid = int(player["id"])
            s = tournament.season(cfg, now)
            points = int(row["point"])
            self_rank = tournament.point_rank(cfg, points, s, now)
            res = M("TounamentPointRankRes")(self_points=points, self_rank=self_rank,
                                              index=int(req.index))
            cache: dict = {}
            for k in _ranks(req.index):
                if self_rank and k == self_rank:
                    p = _own_row("TounamentPointRankRes.Player", player, row)
                    p.points = points
                    fill_required(p)
                else:
                    b = k - 1 if self_rank and k > self_rank else k
                    p = tournament.board_row(registry, cfg, conn, pid, b, cache,
                                             points=tournament.bot_points(cfg, b, s, now))
                res.players.add().CopyFrom(p)
            fill_required(res)
            log.info("151_2031 player %d: page %d, %d rows, %d points, rank %d",
                     pid, int(req.index), len(res.players), points, self_rank)
            return res

        return _serve(session, "TounamentPointRankRes", build)

    # -- 151_2033 master board ------------------------------------------------

    def master_board(session: Session, req):
        def build(session, player, row, now):
            pid = int(player["id"])
            self_rank = int(row["master_rank"])
            res = M("TounamentMasterRankRes")(self_rank=self_rank, index=int(req.index))
            cache: dict = {}
            for k in _ranks(req.index):
                if self_rank and k == self_rank:
                    p = _own_row("TounamentMasterRankRes.Player", player, row)
                    p.change = 0
                    fill_required(p)
                else:
                    p = tournament.board_row(registry, cfg, conn, pid, k, cache)
                res.players.add().CopyFrom(p)
            fill_required(res)
            log.info("151_2033 player %d: page %d, %d rows, master rank %d",
                     pid, int(req.index), len(res.players), self_rank)
            return res

        return _serve(session, "TounamentMasterRankRes", build)

    # -- 151_2037 shop ranks --------------------------------------------------

    def shop_ranks(session: Session, req):
        name = "TounamentRpcPlayerInfoRes"

        def build(session, player, row, now):
            pid = int(player["id"])
            cid = M("ClientUint64")(L32=int(req.player_id), H32=int(req.player_district))
            if tournament.parse_id(cid, pid) != ("self", pid):
                return _refused(session, name, pid, STATUS_NO_TARGET,
                                f"asked for {req.player_id} of district {req.player_district}")
            s = tournament.season(cfg, now)
            res = M(name)(
                now_point_rank=tournament.point_rank(cfg, int(row["point"]), s, now),
                max_point_rank=int(row["max_point_rank"]),
                now_master_rank=int(row["master_rank"]),
            )
            fill_required(res)
            log.info("151_2037 player %d: point rank %d, best %d, master rank %d", pid,
                     res.now_point_rank, res.max_point_rank, res.now_master_rank)
            return res

        return _serve(session, name, build, gated=False)

    return {
        (151, 2019): reports,
        (151, 2025): detail,
        (151, 2031): point_board,
        (151, 2033): master_board,
        (151, 2037): shop_ranks,
    }
