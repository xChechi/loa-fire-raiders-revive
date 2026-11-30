"""Server-run activities with no data in the client answer "closed".

Anniversary, VIP gifts, open fund, recharge cards, first recharge, daily gift,
card master, money cat, turntables, flip cards, share, the 7-day open activity,
gift codes and the discount shop are all scheduled and filled by the original
server; the client ships none of their numbers. Every Req here is sent only
when the player taps an icon or a button (FunctionType.lua:1428-1437,
1661-1669; AnniversaryCtr.lua:46,189; DiscountShopUI.lua:250,578;
ExchangePanel.lua:100). A Res with a `status` answers 327974
活动尚未开启或已结束, which MMMsgDispatcher floats as text and does not pass
to the listener (MMMsgDispatcher.lua:107-131). A Res without `status` cannot
refuse, so it goes out empty, exactly like the zero stub it replaces.

Four Wave 6 requests the client sends get their empty state here, not a
closed answer (none has a Res with a `status`); none of the systems is built:

- 150_2059 SpardaRedPointReq (the new guild war's red point) has no Res. The
  city sends it on entering whenever player.guild_id > 0
  (view/scenes/MainScene.lua:1423-1426). The point reads
  serverGetAlertAry[58] / [59] (model/roleData/GameBtnDataManager.lua:70-74),
  which no stock listener writes: the ident-10 red-point push walks only the
  49 slots of notifyAry (view/ui/mainUI/GameToolsBtnPanel.lua:39-91, 1120),
  and alertNum is 48 (GameBtnDataManager.lua:14). "Nothing to show" is what
  the client already has, so the handler sends nothing.
- 5_2619 FriendVerifyReq {id} comes from the player's action panel
  (framework/tips/AddFriendPanel.lua:223). The 5_2620 listener greys "Add"
  unless friend_status is 3 and keeps it for the tap (:210-218, 162-190;
  0 好友, 1/2 申请中, 3 陌生关系). A zero stub leaves the optional field out,
  which the Lua reads as nil (the tap then floats c00160, a network error).
  This server has no friends, so every player is a stranger: 3.
- 5_2613 FriendApplyReq {nickname} is the panel's Add button
  (AddFriendPanel.lua:175), which floats h05010 "已找到玩家，正在等待对方回复"
  itself as it sends (:176-178); its 5_2614 listener is commented out
  (:201-208). The friends window's search (friendsChatUI/FriendFindPanel.lua:
  152) listens: any 5_2614 floats the same h05010 and re-asks 5_2611
  (:186-194, "失败的话后端推错误"). FriendApplyRes has no `status`
  (allProtos.proto 5738-5740), so no language.db refusal can be floated:
  the answer is the empty Res, the bytes the zero stub sent, with a WARNING.
- 5_2611 FriendQueryReq {} is sent when the friends window opens
  (FriendsChatUI.lua:124) and after every add/delete/apply. The 5_2612
  listener hands msg.friends / msg.apply_friends to dealWithData, which reads
  nil as {} (:306-311, 480-482). FriendQueryRes has no `status`
  (allProtos.proto 5713-5730); this server has no friends, so the answer is
  the empty Res: no friends, no requests.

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
from server.net.server import Handler, Session, fill_required, stub_response
from server.settings import Settings

log = logging.getLogger("loa.activity")

STATUS_CLOSED = 327974  # language.db 活动尚未开启或已结束
FRIEND_STRANGER = 3     # FriendVerifyRes.friend_status 陌生关系 (AddFriendPanel.lua:197)

CLOSED_IDS: tuple[tuple[int, int], ...] = tuple(
    (5, cmd) for cmd in (
        2319, 2321, 2595, 2885,              # anniversary / wonderful activity
        2559, 2561, 2915,                    # VIP gifts, recharge
        2645, 2647,                          # open fund
        2945,                                # recharge card
        2329,                                # first recharge
        2167,                                # daily gift draw
        2749, 2751, 2753, 2755,              # card master
        2807, 2809,                          # money cat
        2819, 2821, 2947, 2949,              # turntables
        2895, 2897, 2899,                    # flip cards
        2901, 2905, 2907,                    # share
        2581, 2583,                          # 7-day open activity (W1b follow-up)
        2037,                                # gift-code exchange
        2643, 2649,                          # discount shop
    )
)

# functions.db entries, disabled = 1. 10410 (7-day login), 10600 (premium
# sign-in tab) and 10610 (7-day activity) stay visible on purpose.
BLACKLISTED_FUNCTIONS = (
    10100, 10101, 10102, 10103, 10220, 60010, 70010, 70020, 90010, 90050,
    90060, 90090, 90200, 90230, 90250, 90270, 90290, 90310, 90320, 90330,
    90340, 90360, 90370, 90380, 90390, 90400,
)


def blacklist_entries(cfg: Config) -> list[tuple[int, int]]:
    """(entry, disabled) pairs for LoginRes.blacklist. `cfg` is the W1 call
    signature; the list itself is the O6 product default, not table data."""
    return [(entry, 1) for entry in BLACKLISTED_FUNCTIONS]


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
            return stub_response(registry, *key, status=STATUS_CLOSED)

        return closed

    def sparda_red_point(session: Session, req):
        if (150, 2059) not in logged:
            logged.add((150, 2059))
            log.info("150_2059 SpardaRedPointReq: no guild war, no red point, sending nothing")
        return None

    def friend_verify(session: Session, req):
        res = registry.message_class("FriendVerifyRes")(friend_status=FRIEND_STRANGER)
        fill_required(res)
        return res

    def friend_apply(session: Session, req):
        log.warning("5_2613 FriendApplyReq for %r: no friend system (Wave 6); FriendApplyRes"
                    " has no status, answering it empty", req.nickname)
        res = registry.message_class("FriendApplyRes")()
        fill_required(res)
        return res

    def friend_query(session: Session, req):
        if (5, 2611) not in logged:
            logged.add((5, 2611))
            log.info("5_2611 FriendQueryReq: no friend system (Wave 6), answering an empty list")
        res = registry.message_class("FriendQueryRes")()
        fill_required(res)
        return res

    out: dict[tuple[int, int], Handler] = {key: make(key) for key in CLOSED_IDS}
    out[(150, 2059)] = sparda_red_point
    out[(5, 2619)] = friend_verify
    out[(5, 2613)] = friend_apply
    out[(5, 2611)] = friend_query
    return out
