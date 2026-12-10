"""The peak cross-server PvP knock-out, final and their reports (巅峰跨服赛,
plan B2 Wave 11 B2): 153_2015, 153_2017 and 153_2019.

The core (calendar, rows, the bracket, the views and the reports) is in
magic.py; this module holds only the handlers. Paths are under
.stock/assets/scripts/app/game/view/ui/crossServerPVP/; the client was read
on 03-12-2026 and run 26a (docs/dev-loop.md §7) saw it.

Live senders and what the listeners read (standing rule 13):
- 153_2015 MagicEliminationReq: CrossServerPVPUICtrl.lua:462 (states 3/4 of
  dealWithState, :455-462). 153_2016 stores elimination_table and switches to
  the half panel (:185-191). panelFalfMatch/CSPVPFalfMatch.lua:84-163 reads
  top_table/bottom_table (by position), next_match_index (0..3, 4 final next,
  5 over), next_match_time (seconds of the day), morale, morale_max. Members
  (render/CSPVPFalfMatchMember.lua): position, owner, district, avatar,
  avatar_type, name, district_name, level, rank, red_packets,
  red_packets_rest, get_red_packet. Self = owner == player id and district
  == 1.
- 153_2017 MagicChampionshipResultReq: CrossServerPVPUICtrl.lua:467 (state
  5) and :471 (state 6). 153_2018 stores final_info and switches to the
  finals tab (:197-201); the finals panel itself draws the Enter Res's
  elimination_final_info (panelFinals/CSPVPFinals.lua:58-63, 265-353).
- 153_2019 MagicEliminationReportReq {match_index, screen_index}:
  CrossServerPVPUICtrl.lua:62 from CSPVPFalfMatch.lua:536-550 (match_index
  0..3; screen_index global across the halves, the bottom half adds
  8/4/2/1) and panelFinals/CSPVPFinals.lua:186-188 ({4, 0}, shown only when
  champion ~= 0). 153_2020 opens the clash panel eType 2
  (CrossServerPVPUICtrl.lua:235-237), which reads the teams (21 per side),
  names, win times, final_result, fight_results, reports, match_index,
  fight_time and, for final_result 0, attacker_morale/defender_morale.
  CSPVPClashPanel.lua:228-231 calls self.nextMatchLabel:setString on a nil
  field for match_index 4 with final_result 0, so an unplayed final is never
  answered (338132).

Run 26a (03-12-2026) rows (c)-(d): the half panel, its pair reports and the
grabbed packets draw (c PASS); screen_index is global; in state 5 the uint64
player1 compares equal to the player's id (Cheer/Formation shown), and in
state 6 the final report {4, 0} draws; the review tab (state 0) draws both
halves and the final, and its pair and final reports open; a bot-vs-bot
pair's reports [0, 0, 0] float 331022 on replay (O-W11-10).

States (O-W11-1): 153_2015 answers in 3-6, 153_2017 in 5-6, both else 338128.
153_2019 answers the current edition in 3-6 (a pair not yet fought has
final_result 0 with both teams and morale) and, in 0 and 99, the previous
edition's stored bracket when prev_join is set (the 上届回顾 tab); else
338128. An unknown pair or the unplayed final (magic.NoFight) is 338132;
any other error rolls back and propagates.

Refusals (no Magic*Res has a status field, so they go in the header through
session.reply_status with an empty Res; language.db opened read-only
03-12-2026): 327957 未满足此玩法的等级, 338128 淘汰赛未开启, 338132
跨服巅峰赛没有战斗.

Every handler is one transaction (standing rule 9): the outbox mark,
magic.load(commit=False), the view, one commit; on any error a rollback and
the outbox trimmed to the mark.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import magic, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.magicko")

KO_STATES = (magic.STATE_KO_PREP, magic.STATE_KO, magic.STATE_FINAL_PREP, magic.STATE_FINAL)
FINAL_STATES = (magic.STATE_FINAL_PREP, magic.STATE_FINAL)
REVIEW_STATES = (magic.STATE_SIGNUP, magic.STATE_OFF)   # the 上届回顾 tab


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

    def _run(session: Session, what: str, cls: str, body):
        """The shared transaction. body(pid, row, ed, season, now) returns
        (status, why, res); a non-zero status answers an empty `cls`."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        if int(player["level"]) < cfg.function_unlock(magic.FUNCTION):
            status, why, res = magic.STATUS_LEVEL_LOW, f"level {player['level']}", None
        else:
            mark = len(session.outbox)
            try:
                row, ed, info = magic.load(registry, conn, cfg, pid, now, commit=False)
                if info["mails"]:
                    notify.mail_arrived(registry, session)
                if info["inspired"]:                # O-W20-10: the load bought morale
                    notify.player_changed(registry, session, {"diamond": int(conn.execute(
                        "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])})
                status, why, res = body(pid, row, ed, magic.season(cfg, now), now)
                conn.commit()
            except Exception:
                conn.rollback()
                del session.outbox[mark:]
                raise
        if status:
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            session.reply_status = status
            res = M(cls)()
        fill_required(res)
        return res

    def elimination(session: Session, req):
        def body(pid, row, ed, s, now):
            if s.state not in KO_STATES or ed is None:
                return magic.STATUS_KO_CLOSED, f"state {s.state}", None
            res = M("MagicEliminationRes")()
            res.elimination_table.CopyFrom(magic.elimination(registry, cfg, pid, row, ed))
            return 0, "", res

        return _run(session, "153_2015", "MagicEliminationRes", body)

    def championship(session: Session, req):
        def body(pid, row, ed, s, now):
            if s.state not in FINAL_STATES or ed is None:
                return magic.STATUS_KO_CLOSED, f"state {s.state}", None
            res = M("MagicChampionshipResultRes")()
            res.final_info.CopyFrom(magic.final_info(registry, cfg, pid, row, ed))
            return 0, "", res

        return _run(session, "153_2017", "MagicChampionshipResultRes", body)

    def report(session: Session, req):
        mi, si = int(req.match_index), int(req.screen_index)

        def body(pid, row, ed, s, now):
            if s.state in KO_STATES:
                view_row, view_ed = row, ed
            elif s.state in REVIEW_STATES and int(row["prev_join"]) and row["prev_edition"]:
                # the previous edition as stored: read only, never formed or resolved
                view_row, view_ed = None, magic.edition_row(
                    conn, pid, str(row["prev_edition"]))
            else:
                return magic.STATUS_KO_CLOSED, f"state {s.state}, no review", None
            if view_ed is None:
                return magic.STATUS_KO_CLOSED, f"state {s.state}, no stored edition", None
            try:
                res = magic.ko_report(registry, cfg, pid, view_row, view_ed, mi, si)
            except magic.NoFight as exc:      # any other ValueError fails loud
                return magic.STATUS_NO_FIGHT, f"{{{mi}, {si}}}: {exc}", None
            return 0, "", res

        return _run(session, "153_2019", "MagicEliminationReportRes", body)

    return {
        (153, 2015): elimination,
        (153, 2017): championship,
        (153, 2019): report,
    }
