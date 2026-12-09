"""VIP from play, with no payment of any kind (plan B2 Wave 18, A1; O-R-7).

O-W18-1, the source of VIP exp (players.vip_xp, ClientPlayer field 30, "cumulative
recharged diamonds", ClientPlayer.lua:19):
- every diamond spent, 1:1, on any code path: the SQLite trigger
  players_vip_xp_on_spend (db.VIP_XP_TRIGGER) counts every diamond decrease
  inside the caller's transaction;
- the sign-in recharge voucher (item_info class 97, 30000154 paid every day by
  checkin month 202312) credits the `mall.xp` of the type-9 row whose price is
  the voucher's arg0 (voucher_xp; used from the bag by B2). No diamonds.

O-W18-2, the ladder: VIP_EXP[n] = 9,000 x D(n), D(n) being the sign-in day on
which VIP n arrives with no spending at all. Stock vip_info 10090 (0 for VIP
0-7, 300,000 at VIP 8) is not used. The client draws the bar from
DataManager:getVipExp (manager/DataManager.lua:808-817), which reads 10090;
client patch 44 (B7) puts these same numbers in front of it, and
tests/test_build_assets.py checks they equal VIP_EXP.

O-W18-3: no backfill, vip_xp starts at 0; VIP = max(stored vip, level_for(vip_xp)),
so a VIP never drops; the stock PLAYER_BASE_VIPLEVEL 7 is not applied.

O-W18-4: Wave 18 handlers settle inside their transaction (commit=False) and
announce after it, so a level-up shows at once; other spend paths are settled
by the city poll (sync) or the next login.

O-W18-5/6 (B3): the VIP window is view-only; the value and weekly packs are
built on vip_info 20320 and 20160.

5_2046 ControlActivityFunctionNotify {activitys: [{entry, show_status}]}
(allProtos.proto:3797-3803, 4989-4993; GameBtnDataManager.lua:77-107) shows
the flip cards always and the money cat from the VIP where vip_info 20270 > 0.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, time as dtime, timedelta

from server import db
from server.config import Config
from server.modules import notify
from server.net.registry import Registry
from server.net.server import Session, fill_required

log = logging.getLogger("loa.vip")

VOUCHER_DAY_XP = 9000  # mall 100997 (price 30).xp: one sign-in voucher 30000154 a day
VIP_DAYS = (2, 5, 9, 16, 24, 33, 43, 55, 68, 82, 97, 113, 130, 148, 167, 187, 208, 230, 253, 277, 302, 328, 355)  # O-W18-2
VIP_EXP = tuple(VOUCHER_DAY_XP * d for d in VIP_DAYS)

MONEY_CAT_SPINS = 20270      # vip_info: money cat spins a week per VIP (0 below VIP 12)
FUNCTION_FLIP = 90270        # 女神翻牌 (FunctionType.lua:1352-1354)
FUNCTION_MONEY_CAT = 90060   # 招财猫 (FunctionType.lua:1626-1627)

RECHARGE_MALL_TYPE = 9       # mall type 9: the recharge rows
RESET_HOUR = 5               # every Wave 18 day and week turns at 05:00 local (db.day_key(5), breakthrough.week_key)


# --- shared reset helpers (B3, B5, B6) ---------------------------------------
# Built on local datetimes, never on epoch + n x 86400, so they hold across a
# DST change.

def _at(day: date, hour: int) -> int:
    return int(datetime.combine(day, dtime(int(hour))).timestamp())


def _monday(now: float) -> date:
    day = date.fromisoformat(db.day_key(RESET_HOUR, now))
    return day - timedelta(days=day.weekday())


def week_start_epoch(now: float) -> int:
    """The Monday 05:00 local that starts `now`'s week (breakthrough.week_key's week)."""
    return _at(_monday(now), RESET_HOUR)


def next_week_epoch(now: float) -> int:
    """The next Monday 05:00 local after `now`."""
    return _at(_monday(now) + timedelta(days=7), RESET_HOUR)


def next_day_epoch(hour: int, now: float) -> int:
    """The next `hour`:00 local after `now`. The day is taken from the local
    wall clock, not from epoch - hour x 3600 (db.day_key), which is an hour off
    in the DST-change hour."""
    day = (datetime.fromtimestamp(now) - timedelta(hours=int(hour))).date()
    return _at(day + timedelta(days=1), hour)


# --- the ladder ---------------------------------------------------------------

def level_for(xp: int) -> int:
    """The highest n with VIP_EXP[n-1] <= xp, else 0."""
    level = 0
    for n, need in enumerate(VIP_EXP, start=1):
        if int(xp) >= need:
            level = n
        else:
            break
    return level


def settle(conn: sqlite3.Connection, pid: int, commit: bool = True) -> tuple[int, int]:
    """Raise players.vip to level_for(vip_xp) when that is higher (never lower
    it). Returns (vip, vip_xp)."""
    row = conn.execute(
        "SELECT vip, vip_xp FROM players WHERE id = ?", (int(pid),)
    ).fetchone()
    if row is None:
        raise ValueError(f"player {pid} not found")
    stored, xp = int(row["vip"]), int(row["vip_xp"])
    level = max(stored, level_for(xp))
    if level > stored:
        conn.execute("UPDATE players SET vip = ? WHERE id = ?", (level, int(pid)))
        log.info("player %s VIP %d -> %d at vip_xp %d", pid, stored, level, xp)
    if commit:
        conn.commit()
    return level, xp


def voucher_xp(cfg: Config, item_row) -> int:
    """The VIP exp one recharge voucher (class 97) credits: the xp of the single
    type-9 mall row whose price is the voucher's arg0 (rule 1: fail loud)."""
    entry = item_row["entry"]
    try:
        value = float(item_row["arg0"])
        if not value.is_integer():  # also rejects inf and nan
            raise ValueError("not a whole number")
        price = int(value)
    except (TypeError, ValueError) as exc:
        raise KeyError(f"voucher item {entry}: arg0 {item_row['arg0']!r} is not a price") from exc
    rows = cfg.conn("mall").execute(
        "SELECT entry, xp FROM mall WHERE type = ? AND price = ?",
        (RECHARGE_MALL_TYPE, price),
    ).fetchall()
    if len(rows) != 1:
        raise KeyError(
            f"voucher item {entry}: {len(rows)} mall rows of type"
            f" {RECHARGE_MALL_TYPE} at price {price}, need exactly 1"
        )
    try:
        return int(rows[0]["xp"])
    except (TypeError, ValueError) as exc:
        raise KeyError(
            f"voucher item {entry}: mall {rows[0]['entry']} xp {rows[0]['xp']!r} is not a number"
        ) from exc


def function_states(cfg: Config, vip: int) -> tuple[tuple[int, int], ...]:
    """The 5_2046 list: flip cards always shown, the money cat from the VIP where
    vip_info 20270 gives spins (O-W18-8)."""
    spins = cfg.vip_value(MONEY_CAT_SPINS, vip)
    if spins is None:
        raise KeyError(f"vip_info {MONEY_CAT_SPINS} missing")
    try:
        count = int(spins)  # a NULL column reads back as "None" (Config.vip_value)
    except (TypeError, ValueError) as exc:
        raise KeyError(f"vip_info {MONEY_CAT_SPINS} vip{int(vip)}: {spins!r} is not a number") from exc
    return ((FUNCTION_FLIP, 1), (FUNCTION_MONEY_CAT, int(count > 0)))


def announce(registry: Registry, cfg: Config, session: Session, vip: int, xp: int) -> None:
    """Push what changed since the last announce on this session: ident 1
    {vip, vip_xp}, then 5_2046 with the activity buttons."""
    pair = (int(vip), int(xp))
    if pair != session.data.get("vip_sent"):
        notify.player_changed(registry, session, {"vip": pair[0], "vip_xp": pair[1]})
        session.data["vip_sent"] = pair
    states = function_states(cfg, vip)
    if states != session.data.get("functions_sent"):
        msg = registry.message_class("ControlActivityFunctionNotify")()
        for entry, show in states:
            msg.activitys.add(entry=entry, show_status=show)
        fill_required(msg)
        session.queue(5, 2046, msg)
        session.data["functions_sent"] = states


def sync(registry: Registry, cfg: Config, conn: sqlite3.Connection,
         session: Session, pid: int) -> None:
    """Settle with its own commit and announce: for the city poll (B1) and other
    callers outside a handler transaction. Inside a handler transaction call
    settle(..., commit=False) and announce after the commit instead."""
    announce(registry, cfg, session, *settle(conn, pid, commit=True))
