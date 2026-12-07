"""Island war daily merit ranks (海岛争霸 战况; plan B2 Wave 13 B3): 150_2053
player rank and 150_2055 guild rank. Registered in C1a.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2053 `view/ui/guildBattle/GuildBattleRankUI.lua:253` `{page_index = 0}`
  (the 战况 button; also the window `150_2004` opens in states 3/4, run 27a h);
- 150_2055 `view/ui/guildBattle/GuildBattleRankUI.lua:266` `{}` (公会排行 tab).
Each tab asks once per window and reuses the answer (`:250-267`).

Fields the Lua reads:
- 150_2054 (`GuildBattleRankUI.lua:171-175` → updateData `:188-238`):
  `prize_fix` (`:192-193`, the fallback to 1 is on nil only), `players`
  (`:198`, handed to the list), `self_rank` (`:202-209`: 0 → w10033 无; also
  the help panel's rank), `self_exploit` (`:208`). Each row
  (`rank/GuildBattleRankBox.lua:26-41`): `name`, `guild_name` (shown instead
  of `district_name` on the player tab), `exploit`; a tap on a row that is not
  the player's own (`id.H32 == district and id.L32 == player.id`, `:54-55`)
  opens UI_CHALLENGE_ROLEDETAILINFO with `id.L32`, `id.H32`, `avatar`,
  `avatar_type`, `level`, `name` (`:68-72`).
- 150_2056 (`GuildBattleRankUI.lua:177-181` → updateData): `prize_fix`,
  `guilds`; `for i = 1,#tableData` (`:224`) raises on a nil list, so a status-0
  answer always carries the 8 guilds (standing rule 2); the own guild is the
  row whose `member.H32 == district and member.L32 == player.guild_id`
  (`:227`). Each row (`GuildBattleRankBox.lua:26-41`): `name`, `district_name`,
  `exploit`; guild rows do not react to a tap (`:53`).
- The help panel (`rank/GuildBattleRankingHelp.lua:87-118, 21-40`) lists
  `sparda_rank` rows of rank_type 0 (player tab) or 1 (guild tab) and
  multiplies every band by `prize_fix` (`:34-40`, `:97-98`).

Run 28a (docs/dev-loop.md §7), row (c) PASS with the `prize_fix` finding:
"150_2054: ... My Rank: 43, Total Merit: 70 ... Bot row 41 → 5_2033 +
7_3007 (stock handlers) → the player card ..., no error. `?` → ... every band
0 / 0; logcat `当前的系数为>>> 0`. 150_2056: 8 rows, own 8 QADELETE 70 last,
no GuildBattleRankUI.lua:224 error. After the restart with `pf1` (prize_fix
1.0): player help 185 / 608 (band 41-60), guild help 60 / 195 (rank 8)."
An unset optional double decodes as 0, not nil, so `prize_fix` is always sent
as sparda.PRIZE_FIX (1.0; O-W13-4); the server pays x1.

Rules (O-W13-4): both views read sparda.day_table of today (db.day_key(5))
up to now, from the season snapshot (never bots.bot), with the player's own
merit = merit_today when merit_day is today, else 0. Bot rows carry
`{DISTRICT, sparda.bot_owner(member)["id"]}` (N4), the player's row
`{DISTRICT, pid}`; guild rows `{DISTRICT, guild id}`; every district_name is
"". Neither handler writes beyond sparda.load, and both answer in every season
state (the client opens them in states 3/4, run 27a h).

Codes (language.db, verified read-only 04-12-2026; no Sparda*RankRes has a
status field, so a refusal goes in the header): 333569 你还没有加入一个公会,
338065 公会等级不足 (sparda.gate). Nothing is refused after the gate.

One transaction per handler (standing rule 9): sparda.load(commit=False), the
view, one commit; any error rolls back and trims the outbox to its mark.
Imports (standing rule 14): db, notify and sparda only; nothing imports this
module.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import notify, sparda
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardarank")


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
        """The guild gate, then one transaction around load and
        `body(pid, now, table, own, res)`, where `table` is today's
        sparda.day_table up to now and `own` the player's merit today."""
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
            row, _s, out = sparda.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            today = db.day_key(sparda.DAY_HOUR, now)
            own = int(row["merit_today"]) if str(row["merit_day"]) == today else 0
            table = sparda.day_table(conn, cfg, pid, row, today, own, now)
            body(pid, now, table, own, res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        fill_required(res)
        return res

    # -- 150_2053 ---------------------------------------------------------

    def player_rank(session: Session, req):
        def body(pid, now, table, own, res):
            for p in table["players"]:
                r = res.players.add(name=p["name"], level=int(p["level"]),
                                    avatar=int(p["avatar"]),
                                    avatar_type=int(p["avatar_type"]),
                                    guild_name=p["guild_name"], exploit=int(p["exploit"]),
                                    district_name="")
                r.id.H32, r.id.L32 = sparda.DISTRICT, int(p["id"])
            res.page_index = int(req.page_index)
            res.self_rank = int(table["self_rank"])
            res.self_exploit = own
            res.prize_fix = float(sparda.PRIZE_FIX)
            log.info("150_2053 player %d: %d rows, rank %d, merit %d", pid,
                     len(table["players"]), table["self_rank"], own)

        return _run(session, "150_2053", "SpardaPlayerRankRes", body)

    # -- 150_2055 ---------------------------------------------------------

    def guild_rank(session: Session, req):
        def body(pid, now, table, own, res):
            for g in table["guilds"]:
                r = res.guilds.add(name=g["name"], exploit=int(g["exploit"]),
                                   district_name="")
                r.member.H32, r.member.L32 = sparda.DISTRICT, int(g["id"])
            res.prize_fix = float(sparda.PRIZE_FIX)
            log.info("150_2055 player %d: %d guilds, own rank %d", pid,
                     len(table["guilds"]), table["guild_rank"])

        return _run(session, "150_2055", "SpardaGuildRankRes", body)

    return {
        (150, 2053): player_rank,
        (150, 2055): guild_rank,
    }
