"""The money cat 招财猫 (plan B2 Wave 18 B5): 5_2807 MoneyCatQueryReq and
5_2809 MoneyCatReq.

Client (paths under .stock/assets/scripts/app/game/, read 09-12-2026):
- MoneyCatUI.lua:29 sends 5_2807 {}; the 5_2808 listener (:184-190,
  :305-327) reads time_start, time_end, times (used) and times_limit, and
  shows the cost and the ceiling of money_cat_info[times = used + 1]
  (diamond, drop_limit; :317-320). The countdown is time_end - now (:313).
- MoneyCatUI.lua:298 sends 5_2809 {times = used + 1}; the 5_2810 listener
  (:197-214) sets used = msg.times and scrolls to msg.award[1].amount, then
  opens the drop panel on msg.award.
- Every Res here has no status field, so a refusal goes in the header through
  session.reply_status (Wave 18 rule 2): 327952 购买次数不足, 327938 钻石不足.

O-W18-8: open permanently from the VIP where vip_info 20270 (vip.MONEY_CAT_SPINS)
is > 0 (VIP 12, 4 spins). Spins are counted per week, turning Monday 05:00
local (the week of breakthrough.week_key; boundaries from vip.week_start_epoch
and vip.next_week_epoch). time_start / time_end are that week.

O-W18-13: the diamonds a spin costs count as VIP exp like any spend (the
players_vip_xp_on_spend trigger), although every stock spin pays back more
than it costs.

Transactions (rule 9): the query rolls the week and settles VIP in its own
transaction. The spin does the week roll, the checks, the spend, the roll, the
grant, the count and vip.settle(commit=False) in one transaction; a refusal
rolls it all back, the week roll included, so nothing is persisted.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime

from server import db
from server.config import Config
from server.modules import drops, item, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.moneycat")

STATUS_NO_TIMES = 327952        # language.db 购买次数不足
STATUS_NO_DIAMOND = 327938      # language.db 钻石不足

_default_rng = random.SystemRandom()


def week_key(now: float) -> str:
    """The ISO Monday of `now`'s week, the week turning Monday 05:00 local:
    the same value as breakthrough.week_key, built on vip.week_start_epoch."""
    return datetime.fromtimestamp(vip.week_start_epoch(now)).date().isoformat()


def spin_row(cfg: Config, times: int) -> dict:
    """money_cat_info where times = `times` (rule 1: raise when missing)."""
    row = cfg.conn("money_cat_info").execute(
        "SELECT * FROM money_cat_info WHERE times = ?", (int(times),)
    ).fetchone()
    if row is None:
        raise KeyError(f"money_cat_info has no row for times {times}")
    return dict(row)


def limit(cfg: Config, vip_level: int) -> int:
    """Spins a week at this VIP, vip_info 20270 (rule 1: raise when missing)."""
    value = cfg.vip_value(vip.MONEY_CAT_SPINS, vip_level)
    if value is None:
        raise KeyError(f"vip_info {vip.MONEY_CAT_SPINS} missing")
    return int(float(value))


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

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _roll_week(pid: int, now: float) -> int:
        """Reset the count when the stored week is not this one; returns the
        spins used this week. Writes without a commit."""
        key = week_key(now)
        row = conn.execute(
            "SELECT money_cat_week, money_cat_times FROM players WHERE id = ?", (pid,)
        ).fetchone()
        if row["money_cat_week"] != key:
            conn.execute(
                "UPDATE players SET money_cat_week = ?, money_cat_times = 0 WHERE id = ?",
                (key, pid),
            )
            return 0
        return int(row["money_cat_times"])

    def query(session: Session, req):
        pid, now = _pid(session), now_of()
        mark = len(session.outbox)
        try:
            used = _roll_week(pid, now)
            level, xp = vip.settle(conn, pid, commit=False)
            res = M("MoneyCatQueryRes")(
                time_start=vip.week_start_epoch(now), time_end=vip.next_week_epoch(now),
                times=used, times_limit=limit(cfg, level),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        vip.announce(registry, cfg, session, level, xp)
        fill_required(res)
        return res

    def spin(session: Session, req):
        pid, now = _pid(session), now_of()
        want = int(req.times)
        mark = len(session.outbox)
        status, why = 0, ""
        try:
            used = _roll_week(pid, now)
            level, _xp = vip.settle(conn, pid, commit=False)
            cap = limit(cfg, level)
            if want != used + 1 or used >= cap:
                status, why = STATUS_NO_TIMES, f"times {want}, used {used} of {cap} at VIP {level}"
            else:
                row = spin_row(cfg, want)
                cost = int(row["diamond"])
                have = int(conn.execute(
                    "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])
                if have < cost:
                    status, why = STATUS_NO_DIAMOND, f"{have} of {cost} diamonds"
            if status:
                conn.rollback()
            else:
                db.spend(conn, pid, diamond=cost, commit=False)
                rolled = drops.roll(cfg, int(row["drop_id"]), rand)
                if len(rolled) != 1:
                    raise ValueError(
                        f"money_cat_info times {want}: drop {row['drop_id']} rolled"
                        f" {len(rolled)} prizes, need 1")
                item.grant_prizes(conn, cfg, pid, drops.as_triples(rolled), commit=False)
                conn.execute(
                    "UPDATE players SET money_cat_times = money_cat_times + 1 WHERE id = ?",
                    (pid,),
                )
                level, xp = vip.settle(conn, pid, commit=False)
                res = M("MoneyCatRes")(times=want)
                for p in drops.to_prize_entries(registry, rolled):
                    res.award.add().CopyFrom(p)
                fill_required(res)
                conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        if status:
            log.info("5_2809 for player %d refused %d: %s", pid, status, why)
            session.reply_status = status
            res = M("MoneyCatRes")()
            fill_required(res)
            return res
        diamond = int(conn.execute(
            "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])
        notify.player_changed(registry, session, {"diamond": diamond})
        vip.announce(registry, cfg, session, level, xp)
        log.info("player %d spun the money cat %d/%d for %d diamonds: %d",
                 pid, want, cap, cost, rolled[0].amount)
        return res

    return {
        (5, 2807): query,
        (5, 2809): spin,
    }
