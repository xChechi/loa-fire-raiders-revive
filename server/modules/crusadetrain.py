"""Crusade goddess training by daily donation (公会争霸 守护女神培养, function
60030; plan B2 Wave 14 B4): 152_2037 CrusadeQueryTrainReq and 152_2011
CrusadeDonateReq. Registered in C1.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 152_2037 `view/ui/GVGMapUI.lua:271` (`openDetailPanelCall`, from map button 4
  `:150` with itemType 1 goddess, and from GVG_PEYANG_BUILD `:430-434`). `:270`
  "策划改了需求，不要防御塔的培养了": only the goddess is trained.
- 152_2011 `view/ui/crossServerGvG/train/CrossGVGDonatePanel.lua:121`
  `{type = self.boxData.type}` after the confirm (`:127-136`: `isHaveDonate`
  floats f00459 client-side; f00460/f00461 show the cost). type 1 防御水晶
  (gold), 2 守护女神普通 (gold), 3 守护女神至尊 (diamonds)
  (`train/DonateBox.lua:9-10, 41-43`; the goddess panel (itemType 1) shows
  boxes 2 and 3, `CrossGVGDonatePanel.lua:69-75`).

Fields the Lua reads:
- 152_2038 (`GVGMapUI.lua:527, 714-721` → `model/GVGDataHelp.lua:714-721`
  onGetTrainInfo): crystal_level, crystal_xp, crystal_is_donate, angel_level,
  angel_xp, angel_is_donate, all six stored. `isHaveDonate(1)` reads
  angel_is_donate, any other type crystal_is_donate (`:724-730`).
  `getDetailInfoByLevel` (`:752-800`) looks up crusade_npc_level_info
  (npc, level) and (npc, level + 1); `curInfo.exp` is the exp of the level
  and the bar draws angel_xp / curInfo.exp (`train/CrossGVGTrainDetailView.lua:
  92-96`; `CrossGVGDonatePanel.lua:105-108`), "Max" when there is no next row
  and xp >= exp (`:106-108`; level 100 has exp 0).
- 152_2012 (`CrossGVGDonatePanel.lua:145-160`): level and exp, written into
  the panel's item by the panel's itemType (goddess for itemType 1), not by
  `type`; sets the donated flag and plays the effect.
- The cost / exp / 体力 shown come from the client's own read of
  CRUSADE_*_DONATE "cost,exp,体力" (`GVGDataHelp.lua:700-711`): the box shows
  the unmirrored exp (30 / 100); the server credits the O-W14-15 mirror.

Rules (O-W14-15, settled 9): 152_2037 answers in every state. 152_2011 type 1
refuses 338089 (the crystal is not trained: its rows have exp 0); a type
outside 1-3 338101; a second donation in the same db.day_key(5) day 338102
(the goddess's normal and 至尊 share the slot, f00458 每日捐献 0/1); a goddess
at level 100 338089; gold / diamonds short 327937 / 327938. Else spend, grant
the 体力 as (2, 0, n) through grant_prizes (capped), add exp x max_member of
the guild's level (the O-W5-7 seat mirror, as guild._add_guild_exp reads it,
guild.py:396-398) to angel_xp and step levels while xp >= row(level).exp > 0
up to 100; at 100 the xp is 0 (as the guild tech's top level, guild.py:747-748).
Allowed in every state.

Every handler checks crusade.gate first (header refusal, no load), then one
transaction (standing rule 9): crusade.load(commit=False), the body, one
commit; a refusal after load commits load's writes; on any error a rollback
and the outbox trimmed to its mark. No Crusade*Res has a status field, so a
refusal is a header status with an empty Res.

Codes (language.db, verified read-only 07-12-2026): 327937 金币不足, 327938
钻石不足, 338089 等级已满，无需捐献, 338101 不满足公会战参与条件, 338102
您已捐献过，请明天再来; the gate's 327957 / 333569 / 338065 (crusade.gate).

Run 29a (A1) has not been run (07-12-2026): built on the plan's defaults; its
row (b) outcome is to be quoted here once recorded.

Imports (standing rule 14): crusade, item, notify, db only; no gve, hero,
bots, tournament, login or sparda* module. The crusade row is written only
through crusade.row_state.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import crusade, item, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.crusadetrain")

DONATE_CRYSTAL, DONATE_ANGEL, DONATE_ANGEL_SUPER = 1, 2, 3   # DonateBox.lua:9-10
# type -> (variables key "cost,exp,体力", the player column paid, its refusal)
DONATE_TERMS = {
    DONATE_ANGEL: (crusade.ANGEL_DONATE_KEY, "gold", crusade.STATUS_NO_GOLD),
    DONATE_ANGEL_SUPER: (crusade.ANGEL_SUPER_DONATE_KEY, "diamond", crusade.STATUS_NO_DIAMOND),
}


def donate_terms(cfg: Config, key: str) -> tuple[int, int, int]:
    """(cost, exp, 体力) of a CRUSADE_*_DONATE variable (fail loud)."""
    raw = cfg.variable(key)
    if raw in (None, ""):
        raise KeyError(f"variables.{key} is missing")
    parts = str(raw).split(",")
    if len(parts) != 3:
        raise ValueError(f"variables.{key} {raw!r}: want cost,exp,energy")
    cost, exp, energy = (int(float(p)) for p in parts)
    return cost, exp, energy


def seat_factor(conn: sqlite3.Connection, cfg: Config, pid: int) -> int:
    """max_member of the player's guild level (the O-W5-7 mirror, O-W14-15)."""
    g = crusade.own_guild(conn, pid)
    if g is None:
        raise KeyError(f"player {pid} has no guild")
    return int(cfg.guild_level(int(g["level"]))["max_member"])


def step_levels(cfg: Config, level: int, xp: int) -> tuple[int, int]:
    """Step the goddess level while xp >= row(level).exp > 0, up to MAX_LEVEL;
    the xp is 0 at the top level."""
    level, xp = int(level), int(xp)
    while level < crusade.MAX_LEVEL:
        need = int(crusade.npc_row(cfg, crusade.ANGEL_NPC, level)["exp"])
        if need <= 0 or xp < need:
            break
        xp -= need
        level += 1
    if level >= crusade.MAX_LEVEL:
        level, xp = crusade.MAX_LEVEL, 0
    return level, xp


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
        """The crusade gate, then one transaction around load and
        `body(pid, now, row, c, res)`, which returns (status, why) to refuse;
        load's own writes are kept on a refusal (the spardaworld._run rule)."""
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
            # Wave 17 B6a: no reply here draws the own camp, so the bot
            # events load applied are pushed
            crusade.queue_bot_pushes(registry, conn, pid, session, row, out["bot"])
            status, why = body(pid, now, row, c, res)
            # Wave 17 B6a review 4: the bots' defenders and goddess level
            # follow the teams and the training until the Fight starts
            crusade.record_defence(registry, conn, cfg, pid, now)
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

    def _donated_today(row, now: int) -> bool:
        return str(row["donate_day"]) == db.day_key(crusade.DAY_HOUR, now)

    # -- 152_2037 -----------------------------------------------------------

    def query_train(session: Session, req):
        def body(pid, now, row, c, res):
            own = crusade.camp(registry, cfg, conn, pid, row, crusade.SIDE_OWN)
            donated = _donated_today(row, now)
            res.crystal_level = int(own["crystal_level"])
            res.crystal_xp = 0
            res.crystal_is_donate = donated
            res.angel_level = int(row["angel_level"])
            res.angel_xp = int(row["angel_xp"])
            res.angel_is_donate = donated
            log.info("152_2037 player %d: goddess level %d xp %d, crystal level %d,"
                     " donated today %s", pid, res.angel_level, res.angel_xp,
                     res.crystal_level, donated)
            return 0, ""
        return _run(session, "152_2037", "CrusadeQueryTrainRes", body)

    # -- 152_2011 -----------------------------------------------------------

    def donate(session: Session, req):
        kind = int(req.type)

        def body(pid, now, row, c, res):
            if kind == DONATE_CRYSTAL:
                return crusade.STATUS_LEVEL_FULL, "the crystal is not trained (settled 9)"
            if kind not in DONATE_TERMS:
                return crusade.STATUS_BAD, f"donation type {kind}"
            if _donated_today(row, now):
                return crusade.STATUS_DONATED, f"already donated on {row['donate_day']}"
            level = int(row["angel_level"])
            if level >= crusade.MAX_LEVEL:
                return crusade.STATUS_LEVEL_FULL, f"goddess level {level}"
            key, paid, short = DONATE_TERMS[kind]
            cost, exp, energy = donate_terms(cfg, key)
            have = int(conn.execute(f"SELECT {paid} FROM players WHERE id = ?",
                                    (pid,)).fetchone()[paid])
            if have < cost:
                return short, f"{paid} {have} < {cost}"
            # Every config read before the first write.
            factor = seat_factor(conn, cfg, pid)
            credited = exp * factor
            new_level, new_xp = step_levels(cfg, level, int(row["angel_xp"]) + credited)
            db.spend(conn, pid, **{paid: cost}, commit=False)
            out = item.grant_prizes(conn, cfg, pid, [(item.CATEGORY_ENERGY, 0, energy)],
                                    energy_over_cap=True, commit=False)
            crusade.row_state(conn, pid, angel_level=new_level, angel_xp=new_xp,
                              donate_day=db.day_key(crusade.DAY_HOUR, now))
            notify.player_changed(registry, session, {paid: out[paid], "energy": out["energy"]})
            item.announce(registry, session, out)
            res.level, res.exp = new_level, new_xp
            log.info("152_2011 player %d donated type %d: %d %s, +%d exp (%d x %d seats),"
                     " goddess level %d -> %d xp %d, energy %d", pid, kind, cost, paid,
                     credited, exp, factor, level, new_level, new_xp, out["energy"])
            return 0, ""
        return _run(session, "152_2011", "CrusadeDonateRes", body)

    return {
        (152, 2037): query_train,
        (152, 2011): donate,
    }
