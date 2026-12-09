"""Launch fund 开服基金 (plan B2 Wave 18, A1 state; B4 adds 5_2645 and 5_2647).

Stock data is complete: OPEN_SERVER_BUY_COST 10000 diamonds,
OPEN_SERVER_VALID_DAYS 30, and open_server_prize (6 rows, levels
10/25/35/45/55/65 -> drops 2200000-2205000), read in table order as the client
does (getWholeTable, OpenFundUI.lua:146-166; bit i-1 belongs to row i).

O-W18-7: the gate is VIP >= FUND_VIP, the client's own rule; the purchase
window is OPEN_SERVER_VALID_DAYS from the player's first Wave 18 login
(players.fund_deadline, stamped by ensure_deadline); claims stay open for ever
after a purchase ("%s left to buy. Permanent once purchased.", f00370).
OPEN_SERVER_COUNT (a recharge total) is ignored.

ClientPlayer fields 51 open_server_buy, 52 open_server_end, 53
open_server_prize_flags and 55 open_server_deadline (54 is tounament_point).

B4 handlers (OpenFundUI.lua:178-226, fund/FundRewardRender.lua:68-75):
- 5_2645 OpenServerBuyReq {} -> OpenServerBuyRes {}: ensure_deadline, then
  vip.settle, then refuse 338031 无法购买 (already bought), 338034
  开服基金活动已结束 (fund_deadline > 0 and now >= fund_deadline), 327951
  VIP等级不足 (vip < FUND_VIP), 327938 钻石不足; else spend the cost, set
  fund_bought, settle again, commit; push the diamonds, then vip.announce.
- 5_2647 OpenServerPrizeReq {index} (0-based, bit index) -> OpenServerPrizeRes
  {open_server_end, open_server_prize_flags}: refuse 338032 条件未达到,无法购买
  (not bought, or index outside the table), 327943 玩家等级不够, 332034
  奖励已领取; else grant the row's drop with energy_over_cap (the client shows
  the full 200 energy), set the bit, commit.
Neither Res has a status field: refusals go in the header (session.reply_status)
after conn.rollback(), so the deadline stamp and settle of a refused buy are
not kept. One transaction per handler (rule 9).
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import drops, item, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.openfund")

FUND_VIP = 2  # O-W18-7, OpenFundUI.lua:181
DAY_SECONDS = 86400

STATUS_BOUGHT = 338031        # 无法购买
STATUS_NOT_READY = 338032     # 条件未达到,无法购买
STATUS_ENDED = 338034         # 开服基金活动已结束
STATUS_NO_VIP = 327951        # VIP等级不足
STATUS_NO_DIAMOND = 327938    # 钻石不足
STATUS_LEVEL = 327943         # 玩家等级不够
STATUS_CLAIMED = 332034       # 奖励已领取


def _variable_int(cfg: Config, key: str) -> int:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables.{key} missing")
    return int(float(raw))


def cost(cfg: Config) -> int:
    return _variable_int(cfg, "OPEN_SERVER_BUY_COST")


def days(cfg: Config) -> int:
    return _variable_int(cfg, "OPEN_SERVER_VALID_DAYS")


def prizes(cfg: Config) -> list[dict]:
    rows = cfg.conn("open_server_prize").execute(
        "SELECT level, \"drop\" FROM open_server_prize ORDER BY rowid"
    ).fetchall()
    if not rows:
        raise KeyError("open_server_prize is empty")
    return [{"level": int(r["level"]), "drop": int(r["drop"])} for r in rows]


def ensure_deadline(conn: sqlite3.Connection, cfg: Config, pid: int, now: float,
                    commit: bool = True) -> int:
    """Stamp the purchase window's end once (now + days); return the deadline."""
    row = conn.execute(
        "SELECT fund_deadline FROM players WHERE id = ?", (int(pid),)
    ).fetchone()
    if row is None:
        raise ValueError(f"player {pid} not found")
    deadline = int(row["fund_deadline"])
    if deadline == 0:
        deadline = int(now) + days(cfg) * DAY_SECONDS
        conn.execute("UPDATE players SET fund_deadline = ? WHERE id = ?", (deadline, int(pid)))
    if commit:
        conn.commit()
    return deadline


def ended(cfg: Config, row, now: float) -> bool:
    """Bought with every row claimed, or not bought and the window is over."""
    bought, flags, deadline = int(row["fund_bought"]), int(row["fund_flags"]), int(row["fund_deadline"])
    if bought:
        return flags == (1 << len(prizes(cfg))) - 1
    return deadline > 0 and now >= deadline


def client_fields(cfg: Config, row, now: float) -> dict:
    return {
        "open_server_buy": bool(int(row["fund_bought"])),
        "open_server_end": ended(cfg, row, now),
        "open_server_prize_flags": int(row["fund_flags"]),
        "open_server_deadline": int(row["fund_deadline"]),
    }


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

    def _player(pid: int):
        return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()

    def _refuse(session: Session, res, what: str, pid: int, status: int, why: str):
        conn.rollback()
        session.reply_status = status
        log.info("%s for player %d refused %d: %s", what, pid, status, why)
        fill_required(res)
        return res

    # -- 5_2645 ------------------------------------------------------------------

    def buy(session: Session, req):
        pid, now = _pid(session), int(now_of())
        res = M("OpenServerBuyRes")()
        price = cost(cfg)
        mark = len(session.outbox)
        try:
            deadline = ensure_deadline(conn, cfg, pid, now, commit=False)
            level, _xp = vip.settle(conn, pid, commit=False)
            row = _player(pid)
            if int(row["fund_bought"]):
                return _refuse(session, res, "5_2645", pid, STATUS_BOUGHT, "already bought")
            if deadline > 0 and now >= deadline:
                return _refuse(session, res, "5_2645", pid, STATUS_ENDED,
                               f"now {now} >= deadline {deadline}")
            if level < FUND_VIP:
                return _refuse(session, res, "5_2645", pid, STATUS_NO_VIP,
                               f"VIP {level} < {FUND_VIP}")
            if int(row["diamond"]) < price:
                return _refuse(session, res, "5_2645", pid, STATUS_NO_DIAMOND,
                               f"diamond {row['diamond']} < {price}")
            db.spend(conn, pid, diamond=price, commit=False)
            conn.execute("UPDATE players SET fund_bought = 1 WHERE id = ?", (pid,))
            level, xp = vip.settle(conn, pid, commit=False)
            diamond = int(_player(pid)["diamond"])
            notify.player_changed(registry, session, {"diamond": diamond})
            fill_required(res)
            log.info("5_2645 player %d bought the launch fund for %d diamonds (VIP %d,"
                     " vip_xp %d, deadline %d)", pid, price, level, xp, deadline)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        vip.announce(registry, cfg, session, level, xp)
        return res

    # -- 5_2647 ------------------------------------------------------------------

    def prize(session: Session, req):
        pid, now = _pid(session), int(now_of())
        index = int(req.index)
        res = M("OpenServerPrizeRes")()
        table = prizes(cfg)
        mark = len(session.outbox)
        try:
            row = _player(pid)
            if not int(row["fund_bought"]):
                return _refuse(session, res, "5_2647", pid, STATUS_NOT_READY, "not bought")
            if not 0 <= index < len(table):
                return _refuse(session, res, "5_2647", pid, STATUS_NOT_READY,
                               f"index {index} outside 0..{len(table) - 1}")
            need = table[index]["level"]
            if int(row["level"]) < need:
                return _refuse(session, res, "5_2647", pid, STATUS_LEVEL,
                               f"level {row['level']} < {need}")
            flags = int(row["fund_flags"])
            if flags & (1 << index):
                return _refuse(session, res, "5_2647", pid, STATUS_CLAIMED,
                               f"bit {index} set in {flags}")
            triples = drops.as_triples(drops.roll(cfg, table[index]["drop"], rng))
            out = item.grant_prizes(conn, cfg, pid, triples, energy_over_cap=True,
                                    commit=False)
            flags |= 1 << index
            conn.execute("UPDATE players SET fund_flags = ? WHERE id = ?", (flags, pid))
            notify.player_changed(registry, session, {
                "gold": out["gold"], "diamond": out["diamond"], "energy": out["energy"],
            })
            notify.items_changed(registry, session, out["items"])
            item.announce(registry, session, out)
            row = _player(pid)
            res.open_server_end = ended(cfg, row, now)
            res.open_server_prize_flags = flags
            fill_required(res)
            log.info("5_2647 player %d claimed launch-fund row %d (level %d, drop %d): %s;"
                     " flags %d, ended %s", pid, index, need, table[index]["drop"], triples,
                     flags, res.open_server_end)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        return res

    return {
        (5, 2645): buy,
        (5, 2647): prize,
    }
