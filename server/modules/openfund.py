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
"""

from __future__ import annotations

import sqlite3

from server.config import Config

FUND_VIP = 2  # O-W18-7, OpenFundUI.lua:181
DAY_SECONDS = 86400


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
