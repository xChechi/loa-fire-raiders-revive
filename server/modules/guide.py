"""The new-player guide: 5_2041 SaveGuideIdReq.

The guide sends nothing else. NewGuideManager:check reads
g_roleData.player.guide_id, follows that row jump_id when it has one, and
resumes there, so this one column is what makes the tutorial run once.
"""

from __future__ import annotations

import logging
import sqlite3

from server import db
from server.config import Config
from server.net.registry import Registry
from server.net.server import Handler, Session
from server.settings import Settings

log = logging.getLogger("loa.guide")

# BattleEndLayer.lua:1041-1048 sends these after every fight through
# NewGuideManager:check(id, nil, true). With no guide playing, check takes the
# isFirst branch (NewGuideManager.lua:276-288) and skips the nextid test at
# :290-298, so all of them reach the server whatever step the guide is at.
BATTLE_END_GUIDE_IDS = frozenset(
    (10160, 10159, 10290, 10330, 10380, 10500, 10540, 10580)
)

# Board f-216389. Run 17 never reached 11700's node 11710 at level 15, so a
# saved 11700 replays at every login (check(0) follows jump_id 11701,
# NewGuideManager.lua:255-259). The client is told the chain's last step
# instead: its nextid 99999 has no row, so playGuide(nil) clears (:362-366),
# like 11820. Report time only; the stored value is kept. 14202 runs again
# (run 17 row 6: 14203 in the guild scene, 14204, 99999).
# TODO: 11710's node is in the Trial carousel, whose button is inert until
# level 25 (Gold Trial, function 10070); restore 11700 once it is reachable.
REPORTED_AS_FINISHED = {11700: 11750}


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:
    def save_guide_id(session: Session, req):
        player_id = session.player_id
        if player_id is None:
            row = db.find_player(conn, settings.username)
            player_id = None if row is None else int(row["id"])
        if player_id is None:
            log.warning("5_2041 guide_id %d before any character exists", req.guide_id)
            return registry.message_class("SaveGuideIdRes")(status=1)
        gid = int(req.guide_id)
        if gid in BATTLE_END_GUIDE_IDS:
            # The test the client skips: a burst id is progress only when it
            # is the saved step itself or that step's nextid.
            saved = int(conn.execute(
                "SELECT guide_id FROM players WHERE id = ?", (player_id,)
            ).fetchone()[0])
            row = cfg.guide(saved)
            if gid != saved and (row is None or int(row["nextid"]) != gid):
                log.info(
                    "5_2041 guide_id %d from the battle-end burst is not the next"
                    " step of %d, not saved", gid, saved,
                )
                return registry.message_class("SaveGuideIdRes")(status=1)
        # Run 38b N-10: the burst test runs first, so the burst's row-less ids
        # (10159, 10330, 10500, 10540, 10580; no row's nextid names one) are
        # ignored at INFO above instead of logged as refusals below.
        # CLIENT input: NewGuideManager:check resumes by looking the row up, so
        # an id with no new_player_guide_info row would strand the tutorial.
        # Refused, not raised. No monotonicity check: the guide legitimately
        # jumps backwards through jump_id.
        if cfg.guide(gid) is None:
            log.warning(
                "5_2041 guide_id %d has no new_player_guide_info row, refused",
                req.guide_id,
            )
            return registry.message_class("SaveGuideIdRes")(status=1)
        db.set_guide_id(conn, player_id, gid)
        log.info("guide_id %d saved for player %d", req.guide_id, player_id)
        return registry.message_class("SaveGuideIdRes")(status=0)

    return {(5, 2041): save_guide_id}
