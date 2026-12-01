"""211_2251 FightReporterReq and 211_2263 FightReportersReq: stored reports of
the fights the server decides (arena, ancient arena, guild vault).

For those fights the server answers with a reporter id and the client fetches
the fight with 211_2251 and replays it (ArenaBattleLine.lua:65-77,
GVELevelLine.lua:36-58). The replay is a live client simulation, not a
playback: the client never sends its own result back (run 17a,
docs/dev-loop.md section 7; the 211_2253 guard BattleFactoryArena.lua:144 needs
a reporterId no stock Lua sets, ArenaBattleLine.lua:118 is commented out). The
caller decides the fight and shapes the units so the replay ends the same way
(plan B2 Wave 5, amendment 30-11-2026).

Report shape, as run 17a replayed it with 0 Lua errors (Lua under
.stock/assets/scripts/app/game/):
- teams[0] is the attacker, teams[1..] the defenders (FightData.lua:120-130,
  1-based in Lua). Each ClientFightReporterTeam.team is a ClientFightTeamBase
  whose header (avatar, fightAbility, id, level, name, origin...) and units
  are taken raw (LineTeam.lua:27-61).
- An attacker hero unit stands at position = slot index + 1 of the six-slot
  7_3011.heroes (LineFrame.lua:872-887). Type 1 = hero (refer = hero entry),
  type 3 = npc_info entry (BattleUnit.lua:3946-3957).
- The angel is a type-2 unit at position 0 (ANGEL_PLACE, BattleDefine.lua:159),
  refer = angel_entry, with 2 spells then 6 auras in `spells` (auras read from
  spells[3..8], BattleUnit.lua:4043-4125) and an all-zero stat block, as the
  client's own angel gets initByPropertyUnit({}) (BattleUnit.lua:3790).
  ClientHeroUnit fields are required, so the block is fill_required. See
  angel_unit().
- fight_mode 0 = MODE_GLOBAL_AUTO (BattleFactoryArena.lua:118-130,
  BattleDefine.lua:74); op empty (options.commands, BattleFactoryArena.lua:124).
- urandom: exactly 64 values or none, else "Invalid algorithm urandom size."
  (BattleAlthm.lua:175-190); each an integer in [0, 10000) divided by SCALE
  10000 (BattleAlthm.lua:26, 55-63). The [0,1) floats comment at
  FightData.lua:149 is stale. level.roll_urandom gives that shape.
- reporter_id = the fight_script the caller answered; ArenaBattleLine.lua:83-86
  drops a report whose id differs.
- max_tick 0 -> MAX_TICK_SIZE 4500 (Battle.lua:136-142); flag 0 (bit 1 =
  attacker wins when all die, FightData.lua:114); ticks 0.
- fight_type is the caller's (5 = FightType.ARENA, type/FightType.lua:18).

Storage. fight_reports.body holds the FightReporterRes bytes with no status.
Every FightReporterRes field number equals ClientFightReporter's
(allProtos.proto:7344-7380 and 7382-7415), so the same bytes parse as the 211_2264 entry.
save() does not commit: the caller writes its own state in the same
transaction and commits once.

Refusal. An unknown id, or another player's, answers status 331022 战报已过期
(language.db, desc 竞技场). 211_2263 has no status field
(FightReportersRes {reporters}, allProtos.proto:7426-7430); unknown ids are
skipped. Its one Lua sender is DesFlagCell.lua:47 (main-line flag reports).

211_2257 FightQueryTeamsReq {reporter_ids} (allProtos.proto:7490-7505) comes
from a chat line's ancient-arena report (ChatRoom.lua:965-972). No such report
is stored, so it answers FightQueryTeamsRes with no reporters (Wave 6 C1).
ChatRoom:showClashPanel (:792-802) indexes msg.reporters[1].teams[1] and
would raise on that, and the Res has no status field, so the answer carries
331022 in the header (session.reply_status): the client floats it and skips
the listener (docs/protocol.md "Encode rule").
"""

from __future__ import annotations

import logging
import random
import sqlite3

from server import db
from server.config import Config
from server.modules import angel, level
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.fightreport")

FIGHT_TYPE_ARENA = 5     # FightType.ARENA (type/FightType.lua:18)
FIGHT_MODE_AUTO = 0      # MODE_GLOBAL_AUTO (BattleDefine.lua:74)
UNIT_TYPE_ANGEL = 2      # BattleUnit.lua:4043
ANGEL_POSITION = 0       # ANGEL_PLACE (BattleDefine.lua:159)
STATUS_OK = 0
STATUS_EXPIRED = 331022  # 战报已过期


def angel_unit(registry: Registry, cfg: Config, row: sqlite3.Row):
    """The type-2 ClientFightUnit for an owned angel row (run 17a shape)."""
    ca = angel.build_client_angel(registry, cfg, row)
    u = registry.message_class("ClientFightUnit")(
        type=UNIT_TYPE_ANGEL, refer=ca.angel_entry, position=ANGEL_POSITION,
        star=ca.star, quality=0, level=ca.level, max_level=ca.level,
        ability=0, model=0,
    )
    u.spells.extend(list(ca.spells) + list(ca.auras))
    u.unit.SetInParent()
    fill_required(u.unit)
    fill_required(u)
    return u


def save(
    registry: Registry, conn: sqlite3.Connection, pid: int, fight_type: int,
    attacker_team, defender_teams: list, result: int, score: int,
    rng: random.Random, now: int,
) -> int:
    """Store one report; returns its id, which is the reporter_id.
    `attacker_team` and each of `defender_teams` are ClientFightTeamBase."""
    cur = conn.execute(
        "INSERT INTO fight_reports (player_id, fight_type, body, result, score,"
        " created) VALUES (?, ?, ?, ?, ?, ?)",
        (int(pid), int(fight_type), b"", int(result), int(score), int(now)),
    )
    rid = int(cur.lastrowid)
    res = registry.message_class("FightReporterRes")(
        fight_mode=FIGHT_MODE_AUTO, fight_type=int(fight_type), reporter_id=rid,
        fight_result=int(result), fight_score=int(score), max_score=0,
        max_tick=0, ticks=0, flag=0, hp_recovery_rate=0, energy_recovery_rate=0,
    )
    for base in [attacker_team, *defender_teams]:
        res.teams.add().team.CopyFrom(base)
    res.urandom.extend(level.roll_urandom(rng))
    fill_required(res)
    conn.execute(
        "UPDATE fight_reports SET body = ? WHERE id = ?",
        (res.SerializeToString(), rid),
    )
    return rid


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _body(pid: int, reporter_id: float) -> bytes | None:
        rid = int(reporter_id)
        if rid != reporter_id:
            return None
        row = conn.execute(
            "SELECT body FROM fight_reports WHERE id = ? AND player_id = ?",
            (rid, pid),
        ).fetchone()
        return None if row is None else bytes(row["body"])

    def reporter(session: Session, req):
        pid = _pid(session)
        cls = registry.message_class("FightReporterRes")
        body = _body(pid, req.reporter_id)
        if body is None:
            log.info("211_2251 for player %d refused %d: no report %s",
                     pid, STATUS_EXPIRED, req.reporter_id)
            res = cls(status=STATUS_EXPIRED, reporter_id=req.reporter_id)
            fill_required(res)
            return res
        res = cls.FromString(body)
        res.status = STATUS_OK
        return res

    def reporters(session: Session, req):
        pid = _pid(session)
        res = registry.message_class("FightReportersRes")()
        for rid in req.reporter_ids:
            body = _body(pid, rid)
            if body is None:
                log.info("211_2263 for player %d skips unknown report %s", pid, rid)
                continue
            res.reporters.add().ParseFromString(body)
        fill_required(res)
        return res

    def query_teams(session: Session, req):
        log.warning("211_2257 for player %d refused %d: no team reports %s",
                    _pid(session), STATUS_EXPIRED, list(req.reporter_ids))
        session.reply_status = STATUS_EXPIRED
        res = registry.message_class("FightQueryTeamsRes")()
        fill_required(res)
        return res

    return {(211, 2251): reporter, (211, 2263): reporters, (211, 2257): query_teams}
