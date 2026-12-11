"""First recharge 首充 (plan B2 Wave 20 A1 core; B4 adds the 5_2329 handler).

O-W20-8: "paid" is `vip_xp > 0`, the client's own reading of vip_xp as the
cumulative recharged diamonds (ClientPlayer.lua:19): the first diamond spent or
voucher used. RoleData:getFirstRewardStatus (RoleData.lua:1908-1925) gives 1
while ClientPlayer.paid_user (field 29) is false, else 2 while
QueryMyselfRes.first_recharge_reward (field 19) is non-empty, 3 after
(RoleData.lua:1109-1122). At status 2 FirstRechargeUI sends 5_2329
(FirstRechargeUI.lua:132-149).

The pack is variables FIRST_DEPOSIT_REWARD = drop 900: four groups of
probability 1 with one drop_base row each (read 10-12-2026), so the preview the
login sends equals what the claim pays (settled 8). reward() refuses a drop
that breaks that.

B4 handler 5_2329 FirstRechargeRewardReq {} -> FirstRechargeRewardRes {prizes}
(allProtos.proto:5057-5065), one transaction (rule 9): vip.settle, then refuse
339171 未达成充值条件 (not paid) or 327967 不可重新领取首充奖励 (already
claimed) in the header; else grant the pack with its 500 energy over the cap
(O-W20-8), set players.first_recharge_claimed, commit, and vip.announce, which
pushes paid_user when it changed since QueryMyselfRes.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING

from server import db
from server.config import Config
from server.modules import drops, item, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required

if TYPE_CHECKING:
    from server.settings import Settings

log = logging.getLogger("loa.firstrecharge")

REWARD_KEY = "FIRST_DEPOSIT_REWARD"
STATUS_NOT_PAID = 339171   # 未达成充值条件
STATUS_CLAIMED = 327967    # 不可重新领取首充奖励


def paid(row) -> bool:
    """O-W20-8: any VIP exp at all makes the player a paid user."""
    return int(row["vip_xp"]) > 0


def reward(cfg: Config) -> list[tuple[int, int, int]]:
    """The first-deposit pack as (category, refer, amount) triples, in
    drop_group order. Raises KeyError when the variable is missing or empty and
    ValueError when any group is not certain (probability 1, one row)."""
    raw = cfg.variable(REWARD_KEY)
    if raw is None or raw == "":
        raise KeyError(f"variables.{REWARD_KEY} is missing")
    drop = int(raw)
    for group in cfg.drop_groups(drop):
        probability = float(group["probability"] or 0)
        rows = cfg.drop_rows(int(group["drop_group_id"]))
        if probability != 1.0 or len(rows) != 1:
            raise ValueError(
                f"{REWARD_KEY} drop {drop} group {group['drop_group_id']}: probability"
                f" {probability!r} with {len(rows)} rows is not deterministic"
            )
    return drops.as_triples(drops.roll(cfg, drop))


def handlers(
    registry: Registry,
    settings: "Settings",
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    M = registry.message_class

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _refuse(session: Session, res, pid: int, status: int, why: str):
        conn.rollback()
        session.reply_status = status
        log.info("5_2329 for player %d refused %d: %s", pid, status, why)
        fill_required(res)
        return res

    # -- 5_2329 ------------------------------------------------------------------

    def claim(session: Session, req):
        pid = _pid(session)
        res = M("FirstRechargeRewardRes")()
        mark = len(session.outbox)
        try:
            level, xp = vip.settle(conn, pid, commit=False)
            row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
            if not paid(row):
                return _refuse(session, res, pid, STATUS_NOT_PAID, f"vip_xp {row['vip_xp']}")
            if int(row["first_recharge_claimed"]) == 1:
                return _refuse(session, res, pid, STATUS_CLAIMED, "already claimed")
            triples = reward(cfg)
            out = item.grant_prizes(conn, cfg, pid, triples, energy_over_cap=True,
                                    commit=False)
            conn.execute("UPDATE players SET first_recharge_claimed = 1 WHERE id = ?", (pid,))
            res.prizes.extend(drops.to_prize_entries(
                registry, [drops.Drop(c, r, a) for c, r, a in triples]))
            item.announce(registry, session, out)
            notify.items_changed(registry, session, out["items"])
            notify.player_changed(registry, session, {
                "gold": out["gold"], "diamond": out["diamond"], "energy": out["energy"],
            })
            fill_required(res)
            log.info("5_2329 player %d claimed the first-recharge pack (VIP %d, vip_xp %d): %s",
                     pid, level, xp, triples)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        vip.announce(registry, cfg, session, level, xp)
        return res

    return {(5, 2329): claim}
