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
the flip cards always, the money cat from the VIP where vip_info 20270 > 0 and
(Wave 20 C1, O-W20-2) the wonderful activity always.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime, time as dtime, timedelta
from typing import TYPE_CHECKING

from server import db
from server.config import Config
from server.modules import drops, item, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required

if TYPE_CHECKING:
    from server.settings import Settings

log = logging.getLogger("loa.vip")

VOUCHER_DAY_XP = 9000  # mall 100997 (price 30).xp: one sign-in voucher 30000154 a day
VIP_DAYS = (2, 5, 9, 16, 24, 33, 43, 55, 68, 82, 97, 113, 130, 148, 167, 187, 208, 230, 253, 277, 302, 328, 355)  # O-W18-2
VIP_EXP = tuple(VOUCHER_DAY_XP * d for d in VIP_DAYS)

MONEY_CAT_SPINS = 20270      # vip_info: money cat spins a week per VIP (0 below VIP 12)
FUNCTION_FLIP = 90270        # 女神翻牌 (FunctionType.lua:1352-1354)
FUNCTION_WONDERFUL = 10360   # FunctionType.lua:75; addBtnById :830-833
FUNCTION_MONEY_CAT = 90060   # 招财猫 (FunctionType.lua:1626-1627)

RECHARGE_MALL_TYPE = 9       # mall type 9: the recharge rows
RESET_HOUR = 5               # every Wave 18 day and week turns at 05:00 local (db.day_key(5), breakthrough.week_key)

# B3: the packs (O-W18-5/6)
VALUE_PACK = 20320           # vip_info: "drop|price|old price" of the VIP n value pack (5_2915)
WEEKLY_PACK = 20160          # vip_info: "drop|price|description" of the VIP n weekly pack (5_2561)
WEEKLY_MIN_VIP = 12          # min_vip_level, MyApp.lua:8 (vip_info 20160 is 0 below it)
STATUS_VIP_LOW = 327951      # language.db VIP等级不足
STATUS_NO_DIAMOND = 327938   # language.db 钻石不足
STATUS_VALUE_BOUGHT = 337012   # language.db 当前VIP等级的礼包已经购买了
STATUS_WEEKLY_TAKEN = 338014   # language.db 当前VIP等级的礼包已经领取了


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
    vip_info 20270 gives spins (O-W18-8), the wonderful activity always (O-W20-2)."""
    spins = cfg.vip_value(MONEY_CAT_SPINS, vip)
    if spins is None:
        raise KeyError(f"vip_info {MONEY_CAT_SPINS} missing")
    try:
        count = int(spins)  # a NULL column reads back as "None" (Config.vip_value)
    except (TypeError, ValueError) as exc:
        raise KeyError(f"vip_info {MONEY_CAT_SPINS} vip{int(vip)}: {spins!r} is not a number") from exc
    return ((FUNCTION_FLIP, 1), (FUNCTION_MONEY_CAT, int(count > 0)), (FUNCTION_WONDERFUL, 1))


def announce(registry: Registry, cfg: Config, session: Session, vip: int, xp: int) -> None:
    """Push what changed since the last announce on this session: ident 1
    {vip, vip_xp}, then 5_2046 with the activity buttons.

    Wave 20 B4 (O-W20-8): paid_user (vip_xp > 0) joins the ident-1 push only
    when it differs from session.data["paid_sent"], seeded at QueryMyselfRes; a
    session without the seed takes the current value, so nothing extra goes
    out. A paid change always comes with a vip_xp change."""
    pair = (int(vip), int(xp))
    paid = pair[1] > 0
    last = session.data.setdefault("paid_sent", paid)
    if pair != session.data.get("vip_sent"):
        fields = {"vip": pair[0], "vip_xp": pair[1]}
        if paid != last:
            fields["paid_user"] = paid
            session.data["paid_sent"] = paid
        notify.player_changed(registry, session, fields)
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


# --- B3: the value packs (5_2915) and the weekly packs (5_2559, 5_2561) -------

def pack(cfg: Config, entry: int, vip: int) -> tuple[int, int]:
    """(drop id, diamond price) of the VIP `vip` pack in vip_info `entry`
    ("drop|price|..."); fails loud on a missing or empty value (rule 1)."""
    value = cfg.vip_value(entry, vip)
    parts = (value or "").split("|")
    if len(parts) < 2 or int(parts[0] or 0) <= 0:
        raise KeyError(f"vip_info {entry} has no pack at VIP {vip}: {value!r}")
    return int(parts[0]), int(parts[1])


def roll_week(conn: sqlite3.Connection, pid: int, now: float, commit: bool = True) -> int:
    """Zero the weekly-pack bits when vip_gift_week is not now's week and store
    the week; returns the bits."""
    from server.modules import breakthrough  # lazy: breakthrough imports hero (rule 14)

    week = breakthrough.week_key(now)
    row = conn.execute(
        "SELECT vip_gift_week, vip_gift_flags FROM players WHERE id = ?", (int(pid),)
    ).fetchone()
    if str(row["vip_gift_week"]) == week:
        return int(row["vip_gift_flags"])
    conn.execute(
        "UPDATE players SET vip_gift_week = ?, vip_gift_flags = 0 WHERE id = ?",
        (week, int(pid)),
    )
    if commit:
        conn.commit()
    return 0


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

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _buy(session: Session, what: str, res_name: str, want: int, weekly: bool):
        """One transaction: (week roll), settle, the checks, the spend, the
        prizes, the bit, settle, the answer built; a refusal rolls back and goes
        in the header. Only the pushes run after the commit."""
        pid, now = _pid(session), now_of()
        entry, column, min_vip, taken = (
            (WEEKLY_PACK, "vip_gift_flags", WEEKLY_MIN_VIP, STATUS_WEEKLY_TAKEN) if weekly
            else (VALUE_PACK, "vip_gift_flags2", 1, STATUS_VALUE_BOUGHT)
        )
        mark = len(session.outbox)
        try:
            res = M(res_name)()
            if weekly:
                roll_week(conn, pid, now, commit=False)
            level, _xp = settle(conn, pid, commit=False)
            row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
            bits = int(row[column])
            status, why, drop, price = 0, "", 0, 0
            if want < min_vip or want > level:
                status, why = STATUS_VIP_LOW, f"pack VIP {want}, player VIP {level}"
            elif bits >> want & 1:
                status, why = taken, f"VIP {want} bit already set in {column} {bits}"
            else:
                drop, price = pack(cfg, entry, want)
                if int(row["diamond"]) < price:
                    status, why = STATUS_NO_DIAMOND, f"diamond {row['diamond']} < {price}"
            if status:
                fill_required(res)
                conn.rollback()
                session.reply_status = status
                log.info("%s for player %d refused %d: %s", what, pid, status, why)
                return res
            prizes = drops.as_triples(drops.roll(cfg, drop, rng))
            db.spend(conn, pid, diamond=price, commit=False)
            out = item.grant_prizes(conn, cfg, pid, prizes, energy_over_cap=True, commit=False)
            bits |= 1 << want
            conn.execute(f"UPDATE players SET {column} = ? WHERE id = ?", (bits, pid))
            level, xp = settle(conn, pid, commit=False)
            if not weekly:
                res.flags = bits
            fill_required(res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        item.announce(registry, session, out)
        notify.items_changed(registry, session, out["items"])
        notify.player_changed(registry, session, {
            "gold": out["gold"], "diamond": out["diamond"], "energy": out["energy"]})
        announce(registry, cfg, session, level, xp)
        log.info("%s player %d bought the VIP %d pack: drop %d for %d diamonds, %s %d,"
                 " VIP %d xp %d", what, pid, want, drop, price, column, bits, level, xp)
        return res

    # -- 5_2915 GetVipGift2Req {vip} -> {flags} ------------------------------
    def value_pack(session: Session, req):
        return _buy(session, "5_2915", "GetVipGift2Res", int(req.vip), weekly=False)

    # -- 5_2559 QueryVipGiftReq -> {vip_gift, reset_time} --------------------
    def query_weekly(session: Session, req):
        pid, now = _pid(session), now_of()
        res = M("QueryVipGiftRes")()
        res.vip_gift = roll_week(conn, pid, now, commit=True)
        res.reset_time = next_week_epoch(now)
        fill_required(res)
        return res

    # -- 5_2561 GetVipGiftReq {vip} -> {} -------------------------------------
    def weekly_pack(session: Session, req):
        return _buy(session, "5_2561", "GetVipGiftRes", int(req.vip), weekly=True)

    return {
        (5, 2915): value_pack,
        (5, 2559): query_weekly,
        (5, 2561): weekly_pack,
    }
