"""The peak cross-server PvP entry, sign-up and group stage (巅峰跨服赛,
function 90080; plan B2 Wave 11 B1): 153_2001, 153_2003, 153_2005, 153_2011,
153_2013, and roll_season for login (wired in C1).

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 153_2001 `view/RPGGame.lua:336` at game load, after
  `g_roleData.cspvpState = 99` (`:335`);
- 153_2003 `type/FunctionType.lua:1633` (the `:1629` guard reads a field
  never set, so the card's noEntry is the only gate);
- 153_2005 `view/ui/crossServerPVP/panelMineDefence/CSPVPMineDefence.lua:112`
  (Sign Up, only while `is_join ~= true` and the teams are full, `:100-113`)
  and `view/ui/crossServerPVP/CSPVPDefenceLine.lua:402` (the line-up editor's
  save, same fullness check `:400-407`);
- 153_2011 `view/ui/crossServerPVP/CSPVPStageGroupPanel.lua:89` (every tab
  select) and `CrossServerPVPUICtrl.lua:457`;
- 153_2013 `CrossServerPVPUICtrl.lua:53` (a schedule row's "see" button).

Fields the Lua reads (paths under view/ui/crossServerPVP/ unless noted):
- 153_2002: `match_state` → `g_roleData.cspvpState` (`view/RPGGame.lua:338-342`).
- 153_2004 (`type/FunctionType.lua:438-448`; `CrossServerPVPUI.lua:28-36`):
  `match_state` (99 opens no window; 0 apply, 1/2 group, 3/4 half, 5/6
  finals, `CrossServerPVPUICtrl.lua:410-441, 492-518`), `is_join`
  (`panelMineDefence/CSPVPMineDefence.lua:170-173`,
  `CSPVPStageGroupPanel.lua:69` "== false" → h13045), `lineup` (21 ints,
  `CSPVPMineDefence.lua:193-213`), `prev_join` (`CSPVPStageApplyPanel.lua:162`,
  "== false" → h13003), `group_table`, `elimination_table`,
  `elimination_final_info` (`panelFinals/CSPVPFinals.lua:58-63`).
  `is_elimination` is read by no panel (a comment only,
  `CrossServerPVPUICtrl.lua:27`); it is set as the plan says.
- 153_2006: no field; sets `is_join = true` (`CrossServerPVPUICtrl.lua:157-160`).
- 153_2012: `group_table` (`CrossServerPVPUICtrl.lua:167-172`), read by
  `panelGroupMatch/CSPVPGroupMatch.lua:160-213` (`grouptableladderrecord`,
  `records`, `group_next_index` 0 → h13088, `group_next_time`, `group_score`,
  `group_rank`, `group_global_rank`), `render/CSPVPGroupMatchRender.lua:46-163`
  and `render/CSPVPGroupRankRender.lua:20-128`.
- 153_2014: `CSPVPClashPanel` eType 1 (`CrossServerPVPUICtrl.lua:240-243`):
  names, `final_result`, win times, `score`, `match_index`, `fight_time`,
  21 + 21 `ClientMagicTeam` (`defender_team` indexed with no nil check),
  `reports[k]`, `fight_results[k]`, `attacker_score[k]`, `defender_score[k]`.

Run 26a (docs/dev-loop.md §7), rows (a) and (b) PASS:
- the editor's save in state 0 sent 153_2005 (21 ints, angel then heroes 1-6
  per team) before Sign Up was tapped, and 153_2006 turned the panel
  "Registered"; so a valid 153_2005 in state 0 IS the sign-up (joined = 1),
  whichever path sent it;
- times on the wire read as HH:MM (seconds of the day); the clash panel drew
  three rows from 21 + 21 units; a bout replay (fight type 32) played and
  returned; an unplayed round drew both line-ups and "VS".
- 153_2001 answers set `session.data["magic_state"]`, the reference of B5's
  153_2026 push (magic.state_push).

Rules (O-W11-8): 153_2005 signs up or changes in state 0; in states 3-5 a
player still in the bracket may change within the units frozen at 14:00
(`signed`); 338134 for a non-qualifier or an eliminated player, 338126 in
any other state. A bad line-up is 338127; check_teams' 327941/328457 pass
through (magic.check_lineup). 153_2001 answers at any level with no load
and no write; the other four refuse below the function's level with 327957.

Codes (language.db, verified read-only 03-12-2026; no Magic*Res has a
status field, so every refusal goes in the header via session.reply_status):
327941 英雄不存在, 327957 未满足此玩法的等级, 328457 女神不存在, 338126
跨服巅峰赛不可以报名, 338127 无效的报名阵容, 338129 未加入比赛, 338132
跨服巅峰赛没有战斗, 338134 未进入淘汰赛, 338136 当前处于休赛期.

One transaction per handler (standing rule 9): magic.load(commit=False),
the body, one commit; on any error a rollback and the outbox trimmed to its
mark. Imports (standing rule 14): magic and notify only; no login, arena,
toparena, memory or tour* module.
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
from server.modules import magic, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.magicgroup")

LINEUP_INTS = 21                # three teams of angel + six hero slots (settled 10)
KO_CHANGE_STATES = (magic.STATE_KO_PREP, magic.STATE_KO, magic.STATE_FINAL_PREP)  # O-W11-8
REVIEW_STATES = (magic.STATE_SIGNUP, magic.STATE_OFF)       # the 上届回顾 tab
KO_STATES = (magic.STATE_KO_PREP, magic.STATE_KO, magic.STATE_FINAL_PREP, magic.STATE_FINAL)
FINAL_STATES = (magic.STATE_FINAL_PREP, magic.STATE_FINAL)


def roll_season(registry: Registry, conn: sqlite3.Connection, cfg: Config, pid: int,
                now: float) -> int:
    """At login: settle the player's peak edition (mails), committed. A no-op
    without a magic row or for a row not joined (nothing to mail, and no
    edition is formed for a watcher at login), except during sign-up for a
    player of the previous edition (the auto sign-up, magic.wants_load).
    Returns mails sent."""
    row = conn.execute("SELECT joined, prev_join FROM magic WHERE player_id = ?",
                       (int(pid),)).fetchone()
    if row is None or not magic.wants_load(cfg, row, now):
        return 0
    return int(magic.load(registry, conn, cfg, pid, now, commit=True)[2]["mails"])


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    # rng is part of the shared handler signature; formation draws its own
    # report ids inside magic.load.
    now_of = clock or time.time
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _run(session: Session, what: str, res_name: str, body):
        """The level gate, then one transaction around load and
        `body(pid, now, row, ed, s, res)`, which returns (status, why) to
        refuse; the load's own writes are kept on a refusal."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(res_name)()
        if int(player["level"]) < cfg.function_unlock(magic.FUNCTION):
            session.reply_status = magic.STATUS_LEVEL_LOW
            log.info("%s for player %d refused %d: level %d", what, pid,
                     magic.STATUS_LEVEL_LOW, int(player["level"]))
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, ed, out = magic.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            if out["inspired"]:                     # O-W20-10: the load bought morale
                notify.player_changed(registry, session, {"diamond": int(conn.execute(
                    "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])})
            s = magic.season(cfg, now)
            status, why = body(pid, now, row, ed, s, res)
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

    # -- 153_2001 ---------------------------------------------------------

    def state(session: Session, req):
        """No load and no write (game load); any level."""
        st = magic.season(cfg, now_of()).state
        session.data["magic_state"] = st
        res = M("MagicStateRes")(match_state=st)
        fill_required(res)
        return res

    # -- 153_2003 ---------------------------------------------------------

    def enter(session: Session, req):
        def body(pid, now, row, ed, s, res):
            joined = bool(int(row["joined"]))
            res.match_state = s.state
            res.is_join = joined
            res.lineup.extend(json.loads(row["lineup"]) if row["lineup"] else [0] * LINEUP_INTS)
            res.prev_join = bool(int(row["prev_join"]))
            res.is_elimination = ed is not None and magic.qualified(ed, pid)
            if ed is not None:
                if joined:
                    res.group_table.CopyFrom(magic.group_table(registry, cfg, pid, ed, now))
                if s.state in KO_STATES:
                    res.elimination_table.CopyFrom(magic.elimination(registry, cfg, pid, row, ed))
                if s.state in FINAL_STATES:
                    res.elimination_final_info.CopyFrom(
                        magic.final_info(registry, cfg, pid, row, ed))
            if s.state in REVIEW_STATES and res.prev_join:
                views = magic.prev_views(registry, conn, cfg, pid, str(row["prev_edition"]))
                if views is not None:
                    res.elimination_table.CopyFrom(views[0])
                    res.elimination_final_info.CopyFrom(views[1])
            return 0, ""

        return _run(session, "153_2003", "MagicEnterRes", body)

    # -- 153_2005 ---------------------------------------------------------

    def join(session: Session, req):
        def body(pid, now, row, ed, s, res):
            ints = list(req.lineup)
            if s.state == magic.STATE_SIGNUP:
                status, why = magic.check_lineup(conn, pid, ints)
                if status:
                    return status, why
                conn.execute("UPDATE magic SET lineup = ?, joined = 1 WHERE player_id = ?",
                             (json.dumps([int(x) for x in ints]), pid))
                log.info("153_2005 player %d signed up for %s: %s", pid, s.edition, ints)
                return 0, ""
            if s.state not in KO_CHANGE_STATES:
                return magic.STATUS_NO_SIGNUP, f"state {s.state}"
            if ed is None or not magic.still_in(ed, pid, now):
                return magic.STATUS_NOT_IN_KO, "not in the knock-out"
            status, why = magic.check_lineup(conn, pid, ints, signed=json.loads(row["signed"]))
            if status:
                return status, why
            conn.execute("UPDATE magic SET lineup = ? WHERE player_id = ?",
                         (json.dumps([int(x) for x in ints]), pid))
            log.info("153_2005 player %d changed the knock-out line-up: %s", pid, ints)
            return 0, ""

        return _run(session, "153_2005", "MagicJoinRes", body)

    # -- 153_2011 ---------------------------------------------------------

    def group(session: Session, req):
        def body(pid, now, row, ed, s, res):
            if s.state in REVIEW_STATES:
                return magic.STATUS_OFF_SEASON, f"state {s.state}"
            if int(row["joined"]) and ed is not None:
                res.group_table.CopyFrom(magic.group_table(registry, cfg, pid, ed, now))
            else:
                empty = M("ClientGroupTable")()     # the panel shows h13045 itself
                fill_required(empty)
                res.group_table.CopyFrom(empty)
                res.group_table.SetInParent()
            return 0, ""

        return _run(session, "153_2011", "MagicGroupRes", body)

    # -- 153_2013 ---------------------------------------------------------

    def group_report(session: Session, req):
        def body(pid, now, row, ed, s, res):
            if not int(row["joined"]):
                return magic.STATUS_NOT_JOINED, "not joined"
            if ed is None:
                return magic.STATUS_NO_FIGHT, f"edition {s.edition} not formed"
            tid = int(req.table_id)
            rounds = len(json.loads(ed["own_matches"]))
            if not 1 <= tid <= rounds:
                return magic.STATUS_NO_FIGHT, f"table_id {tid} not in 1..{rounds}"
            res.CopyFrom(magic.group_report(registry, cfg, pid, ed, tid, now))
            return 0, ""

        return _run(session, "153_2013", "MagicGroupReportRes", body)

    return {
        (153, 2001): state,
        (153, 2003): enter,
        (153, 2005): join,
        (153, 2011): group,
        (153, 2013): group_report,
    }
