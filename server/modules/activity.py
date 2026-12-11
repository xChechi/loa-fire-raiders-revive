"""Server-run activities with no data in the client answer "closed".

Anniversary, recharge cards, first recharge, daily gift, card master,
turntables, share, the 7-day open activity, gift codes and the discount shop
are all scheduled and filled by the original server; the client ships none of
their numbers. Wave 18 (plan 2026-12-09) opened the VIP window (view-only),
the VIP packs (5_2559/2561/2915, vip.py), the launch fund (5_2645/2647,
openfund.py), the money cat (5_2807/2809, moneycat.py) and the flip cards
(5_2895-2899, flipcards.py). Wave 20 (plan 2026-12-10) opened the two wheels
(5_2819/2821, 5_2947/2949, turntable.py), Card Master (5_2749-2755,
cardmaster.py), the wonderful activity (5_2319/2321/2595, wonderful.py),
first recharge (5_2329, firstrecharge.py) and gift codes (5_2037,
giftcode.py); the 8 ids left here stay closed on purpose, each with its
O-W20-13 reason. Every Req here is sent only
when the player taps an icon or a button (FunctionType.lua:1428-1437,
1661-1669; DiscountShopUI.lua:250,578). None of the 8 closed Res has a
`status` field; a Res with a `status` would answer 327974
活动尚未开启或已结束, which MMMsgDispatcher floats as text and does not pass
to the listener (MMMsgDispatcher.lua:107-131). A Res without `status` goes
out empty with session.reply_status = 327974, so the dispatcher puts the code
in the header (flag 2 at offset 16, the code at 20) and Lua reads it as
msg.status: the client floats 活动尚未开启或已结束 instead of running its
success branch on an empty answer (O-W8-6). Run 23a row (c2): 5_2581 under the
header refusal floats it, opens no window and leaves the city usable.

One Wave 6 request the client sends gets its empty state here, not a closed
answer (it has no Res). The island war is built (Waves 12 and 13), but its
red point still cannot be lit:

- 150_2059 SpardaRedPointReq (the island war's red point) has no Res. The
  city sends it on entering whenever player.guild_id > 0
  (view/scenes/MainScene.lua:1423-1426). The point reads
  serverGetAlertAry[58] / [59] (model/roleData/GameBtnDataManager.lua:70-74),
  which no stock listener writes: the ident-10 red-point push walks only the
  49 slots of notifyAry (view/ui/mainUI/GameToolsBtnPanel.lua:39-91, 1120),
  and alertNum is 48 (GameBtnDataManager.lua:14). With no Res and slots
  58/59 unreachable, "nothing to show" is what the client already has, so
  the handler sends nothing.

blacklist_entries is plan open question O6: the payment-only and
server-scheduled functions LoginRes.blacklist hides
(RoleData:setFunctionBlackList, RoleData.lua:203-227, keeps disabled == 1).
W1 wires both into the server.
"""

from __future__ import annotations

import logging
import sqlite3

from server.config import Config
from server.net.registry import Registry
from server.net.server import Handler, Session, stub_response
from server.settings import Settings

log = logging.getLogger("loa.activity")

STATUS_CLOSED = 327974  # language.db 活动尚未开启或已结束

# Status-less closed ids that must still go out with a clean header (A1's
# exceptions). Empty: run 23a row (c) found no city button that reaches a
# closed id except 5_2581, and row (c2) saw it float 327974 with no breakage
# under the header refusal (docs/dev-loop.md, "Run 23a").
EMPTY_ANSWER_IDS: frozenset[tuple[int, int]] = frozenset()

CLOSED_IDS: tuple[tuple[int, int], ...] = tuple(
    (5, cmd) for cmd in (  # the reasons are O-W20-13
        2885,              # double activity: no data for a "double" effect, opener 90250 blacklisted
        2945,              # privilege card award: payment-only cards
        2167,              # daily gift draw: festival city only (patch 3)
        2901, 2905, 2907,  # share, bind, like: SDK callbacks only, no SDK in this build
        2643, 2649,        # discount shop: no store-14 merchandise, recharge-derived points
    )
)

# functions.db entries, disabled = 1. 10410 (7-day login), 10600 (premium
# sign-in tab) and 10610 (7-day activity) stay visible on purpose; O-W20-2
# un-blacklisted first recharge 10100, Card Master 90010 and the wheels
# 90090 / 90360.
BLACKLISTED_FUNCTIONS = (
    10101, 10102, 10103, 70020, 90050, 90200, 90230, 90250, 90290, 90310,
    90320, 90330, 90340, 90370, 90380, 90390, 90400,
)

# FunctionType.FUN_ERROR_UPLOAD (type/FunctionType.lua:184), no functions.db
# row. Blacklisted, it makes the client upload its Lua errors as 134_2001
# (game.lua:177-182, patch 42; server/modules/clientlog.py). O-W17-11.
ERROR_UPLOAD_FUNCTION = 40020


def blacklist_entries(cfg: Config) -> list[tuple[int, int]]:
    """(entry, disabled) pairs for LoginRes.blacklist. `cfg` is the W1 call
    signature; the list itself is the O6 product default, not table data."""
    return [(entry, 1) for entry in (*BLACKLISTED_FUNCTIONS, ERROR_UPLOAD_FUNCTION)]


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:
    logged: set[tuple[int, int]] = set()

    def make(key: tuple[int, int]) -> Handler:
        def closed(session: Session, req):
            if key not in logged:
                logged.add(key)
                log.info(
                    "%d_%d %s is a server-run activity: answering closed",
                    *key, registry.name_for(*key),
                )
            # stub_response sets status only where the Res has one, and runs
            # fill_required.
            res = stub_response(registry, *key, status=STATUS_CLOSED)
            has_status = any(fd.name == "status" for fd in res.DESCRIPTOR.fields)
            if not has_status and key not in EMPTY_ANSWER_IDS:
                session.reply_status = STATUS_CLOSED
            return res

        return closed

    def sparda_red_point(session: Session, req):
        if (150, 2059) not in logged:
            logged.add((150, 2059))
            log.info("150_2059 SpardaRedPointReq: no Res and slots 58/59 unreachable,"
                     " sending nothing")
        return None

    out: dict[tuple[int, int], Handler] = {key: make(key) for key in CLOSED_IDS}
    out[(150, 2059)] = sparda_red_point
    return out
