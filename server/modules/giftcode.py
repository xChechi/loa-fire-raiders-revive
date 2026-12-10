"""Gift codes 兑换码 (plan B2 Wave 20 B5): 5_2037 ExchangePackageReq.

Profile -> Redeem (function 10400, MyGroupInfoUI.lua:374-377, 492-493) opens
myGroupInfo/ExchangePanel, which sends ExchangePackageReq {code}
(ExchangePanel.lua:93-101). ExchangePackageRes {status, prizes}
(allProtos.proto:4858-4864): status 0 shows the prizes (ExchangePanel.lua:
183-185, 216-220); a non-zero status is floated by the dispatcher
(net/MMMsgDispatcher.lua:105-115). The Res has a status field, so refusals set
it (Wave 20 rule 2), not the header.

O-W20-9: the codes live in CODES below; one code is shipped, LOA2026 -> 500
diamonds, 200,000 gold and 10 x item 1130. A code is trimmed and upper-cased
before the lookup and pays once per player (gift_codes_used, Wave 20 A1).
Unknown -> 332547 码不存在; already used by this player -> 332546 码已经失效.

To add a code: add a CODES entry whose key is already upper-case with no
surrounding spaces and whose value is a tuple of (category, refer, amount)
prize triples that item.grant_prizes accepts (test_every_shipped_prize_is_
grantable checks both).

One transaction per handler (rule 9).
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import item, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.giftcode")

CODES: dict[str, tuple[tuple[int, int, int], ...]] = {
    "LOA2026": ((9, 0, 500), (1, 0, 200000), (20, 1130, 10)),
}  # O-W20-9

STATUS_NO_CODE = 332547   # 码不存在
STATUS_USED = 332546      # 码已经失效


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    M = registry.message_class

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _refuse(res, pid: int, code: str, status: int, why: str):
        conn.rollback()
        res.status = status
        log.info("5_2037 for player %d code %r refused %d: %s", pid, code, status, why)
        fill_required(res)
        return res

    def redeem(session: Session, req):
        pid = _pid(session)
        code = str(req.code).strip().upper()
        res = M("ExchangePackageRes")()
        mark = len(session.outbox)
        try:
            prizes = CODES.get(code)
            if prizes is None:
                return _refuse(res, pid, code, STATUS_NO_CODE, "unknown code")
            used = conn.execute(
                "SELECT used_at FROM gift_codes_used WHERE player_id = ? AND code = ?",
                (pid, code),
            ).fetchone()
            if used is not None:
                return _refuse(res, pid, code, STATUS_USED,
                               f"used at {used['used_at']}")
            out = item.grant_prizes(conn, cfg, pid, prizes, commit=False)
            conn.execute(
                "INSERT INTO gift_codes_used (player_id, code, used_at) VALUES (?, ?, ?)",
                (pid, code, int(now_of())),
            )
            notify.player_changed(registry, session, {
                "gold": out["gold"], "diamond": out["diamond"], "energy": out["energy"],
            })
            notify.items_changed(registry, session, out["items"])
            item.announce(registry, session, out)
            res.status = 0
            for category, refer, amount in prizes:
                res.prizes.add(category=category, refer=refer, amount=amount)
            fill_required(res)
            log.info("5_2037 player %d redeemed %s: %s", pid, code, prizes)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        return res

    return {(5, 2037): redeem}
