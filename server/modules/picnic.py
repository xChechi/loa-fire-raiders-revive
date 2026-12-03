"""Banquets in the guild of one (宴会): 5_2435 QueryPicnicPriceReq, 5_2437
PicnicCreateReq, 5_2439 PicnicJoinReq, 5_2441 PicnicCookReq, 5_2445
QueryPicnicInfoReq, 5_2601 PicnicInviteeListReq and the end mail (plan B2
Wave 6, task B4; O-W6-9).

What the client reads (Step 1, read-only; paths under
.stock/assets/scripts/app/game/ unless noted):

- Banquet Hall (moved from guild.py): the hall's SociatyPartyCtr sends 5_2435
  QueryPicnicPriceReq {} on open (view/ui/sociaty/sociatyParty/
  SociatyPartyCtr.lua:7) and hands 5_2436 to SociatyPartyData:viewdata, which
  runs ipairs(data.prices) inside a loop over guild_picnic_info
  (model/sociaty/sociatyparty/SociatyPartyData.lua:14-27). An empty repeated
  field reaches the Lua as nil, so the zero stub raised "bad argument #1 to
  'ipairs'" (run 17). Every row then reads finalprice and mytimes
  (sociatyParty/SociatyPartyRenderBox.lua:153-179, 221), so the answer holds
  one ModePrice per table mode. mytimes is join_count only
  (SociatyPartyData.lua:22); at 3 the box adds p00109 您本日已领取了3次参与者
  奖励 (SociatyPartyRenderBox.lua:158-162).
- Price currency: diamonds. The box shows finalprice with d00245 钻石 and
  colours it against player.diamond (SociatyPartyRenderBox.lua:153-157).
  Deluxe (mode 2) needs player.vip >= VIP_REQUEST_OF_DELUXE_BANQUET (:229-260).
  Mode 1 sends 5_2437 {picnic_idx, mode} at once; mode 2 sends 5_2601 first
  (:284-308), whose listener builds SociatyPartyInvitationUI from msg.invitees
  and skips a nil list (SociatyPartyInvitationUI.lua:20), then 5_2437 {...,
  player_ids} (:215-219).
- 5_2438 (create answered) re-asks 5_2445 for FunctionType.partyIndex and
  floats c00298 宴会宝箱已经发送到包裹 on any answer (SociatyPartyCtr.lua:18-26);
  5_2440 (join answered) re-asks 5_2445 too (type/FunctionType.lua:794-800).
  So a refused create or join gets the true state from the 5_2445 answer.
- 5_2446 QueryPicnicInfoRes opens UI_SOCIATY_PARTYSTART on any answer
  (FunctionType.lua:805-813). SociatyPartyStart:ctor looks guild_picnic_info
  up by msg.mode and reads .duration (view/ui/sociaty/SociatyPartyStart.lua:
  42-43), so a mode with no row (0) raises; SociatyPartyStartPanel:update takes
  #data.member_infos (sociatyPartyStart/SociatyPartyStartPanel.lua:42), which
  raises on nil (an empty list). A 5_2445 for a banquet that is not there is
  refused with 333582 in the header (session.reply_status; owner ruling,
  Board card f-a98f45, 01-12-2026): the client floats 酒宴不存在 and skips
  the 5_2446 listener, which opens the panel and dispatches GUILD_PARTY_CHANGE
  only on success, so nothing is left half open. Its three senders either
  close their own panel first (SociatyPartyCtr.lua:18-26,
  SociatyPartyRenderBox.lua:133-137) or ask from the scene for a grill whose
  own timer still runs (ConsortiaBuildParty.lua:235-247, getMyPartyBuild
  needs getLeftSeconds() > 1, ConsortiaScene.lua:727-742); that grill clears
  itself when its time runs out. The body is picnic_idx, mode 0 and no
  members. A queued 5_2446 push (after a refused cook) goes out with status 0
  and still carries an ended banquet as mode 1, created 0, the player alone:
  the panel shows x04011 宴会已结束, floats x04025 and goes back to the
  creation panel of that grill (SociatyPartyStart.lua:390-401).
- Cook currency: gold, the alert x04017 是否花费$金币对宴会进行加料 with
  cooking_cost (SociatyPartyStartPanel.lua:105-112). The client refuses after
  created + duration (x04011) and at cooking_count (x04018) itself (:91-100).
  The 5_2442 listener adds data.name to the log and one cook on any answer
  (SociatyPartyStart.lua:112-122), so a refused cook is followed by a 5_2446
  push of the true banquet, which reopens the panel with it.
- The shown gain is cook_count x (gain_energy + tech extra) + base, base =
  cooking_effect_host for the first member (SociatyPartyStart.lua:219-235).
- Grills: guild_building_info 13000/14000/15000 (烤架a/b/c, unlock_level 1);
  ConsortiaBuildParty:getIdx is entry / 1000 - 13 (consortiaScene/
  ConsortiaBuildParty.lua:272). updateState reads mode (> 0 looks the model
  up), created (seconds: getLeftSeconds is partyCD + created -
  ServerTimeManager:getTime, :290, manager/ServerTimeManager.lua:60-61),
  creator, seat_free (:75-130). ConsortiaScene:init keeps guild.picnics as
  partyData, indexed partyData[idx + 1] (view/scenes/ConsortiaScene.lua:705,
  297-298); getMyParty skips mode 0 and nil members (:747-760);
  onCancelParty writes the free shape {mode 0, seat_free 0, created 0,
  creator "", members {}} (:227-245). members holds ids (:130-131).
- Tech (guild_technology_info, opened 01-12-2026): building 21000 has two
  lines, effect 7 开宴打折 (arg0 a price factor, 0.97 at level 1) and effect 8
  酱料升级 (arg0/arg1 the small/big cook extra, 0/1 at level 1), both from
  guild level 18. ClientGuildBase.tech_picnic_small/_big_effect are read by
  ConsortiaScene:getPartyExtraAddNum (:679-689), whose callers are
  SociatyPartyStart.lua:229-230, 282-283 and sociatyPartyStart/
  SociatyPartyStartPanel.lua:136-137. The price is the server's
  (SociatyPartyData.lua:21); the client computes no discount.
  O-W10-5 (Wave 10 B2; supersedes O-W6-9, which kept both at 0): tech_effects
  reads the guild level and the guild_techs levels of (21000, 7) and (21000,
  8) with SQL (guild imports picnic, so picnic never imports guild). A line
  is on iff the guild level >= its level-1 unlock_level (18 for both); its
  row is the one at the stored level, level 1 when there is no row
  (guild.py:597-602). Effect 7 arg0 is the price factor (0.97 ... 0.70 at
  levels 1-10): price = floor(min(...) x factor) for 5_2435 and 5_2437.
  Effect 8 arg0/arg1 are the common/deluxe extra per cook ((0,1) at level
  1): the end mail pays cooking_effect_host + cook_count x (gain_energy +
  extra). Its arg1 for effect 7 is read by no Lua and is ignored.
- Invitees (5_2602, run 25a row c): the 5_2602 listener passes msg.invitees
  to SociatyPartyInvitationUI.new (SociatyPartyCtr.lua:31-36). An empty list
  reaches the Lua as nil, so the panel's ctor skips updateUI and selectedList
  is never made (SociatyPartyInvitationPanel.lua:41-43, 93); Invite then
  raises at getSelectedInfo (:154). The panel draws only rows with can ==
  true (:110-115), sorted by role then level (:118-124), and keys
  selectedList by id (:70, 138). An item reads avatar, avatar_type (via
  getGroupHeadUrl), name, level, role (w10038-40) and last_login_time (0 =
  h03005 在线) (SociatyPartyInvitationItem.lua:150-171). The guild of one
  has no other member (no bot roster; member_number 1, guild.py:474), so the
  answer is the player alone, as guild._member fills it (role 1, online),
  with can false: the panel reads "0/<capacity-1>" and Invite sends 5_2437
  with no player_ids (SociatyPartyInvitationUI.lua:178-219), no follow-up
  request. Without a guild the answer stays empty.
- No banquet Res has a `status` field (allProtos.proto:8755-8850).

Treasure: drops 1100000 / 1101000 hold a category-60 group (公会功勋,
ClientPlayer.GUILD_XZ_TYPE, model/roleData/ClientPlayer.lua:200), the island
war's merit. This server keeps no such balance (the war is closed, O-W6-6) and
item.grant_prizes knows no category 60, so that line is left out of the grant
and logged.

Status codes (language.db, table language, verified 01-12-2026):
  327937 金币不足, 327938 钻石不足, 333569 你还没有加入一个公会,
  333571 此玩家不在此公会中, 333582 酒宴不存在, 333584 酒宴进行中,
  333585 酒宴未创建/已结束, 333586 酒宴模式非法, 333590 酒宴加料上限,
  333592 玩家已参加当前酒宴, 333593 玩家已参加其他酒宴, 333595 玩家不是酒宴创建者.
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3
import time
from fractions import Fraction
from typing import Callable

from server import db
from server.config import Config
from server.modules import drops, item, mail, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.picnic")

DAY_HOUR = 5                         # the 05:00 day boundary (O-W3-9)
GRILLS = (13000, 14000, 15000)       # idx = entry / 1000 - 13 (ConsortiaBuildParty.lua:272)
MODE_COMMON = 1
MODE_DELUXE = 2
END_MAILS = {MODE_COMMON: 100060, MODE_DELUXE: 100070}  # 宴会烤鸡 / 宴会烤猪 (mail_info)
PARTICIPANT_REWARDS = 3              # p00109 您本日已领取了3次参与者奖励 (SociatyPartyRenderBox.lua:158-162)
CATEGORY_GUILD_EXPLOIT = 60          # 公会功勋 (ClientPlayer.lua:200); no balance here
# Banquet-hall research, guild_technology_info (plan Wave 10 settled 4, O-W10-5):
TECH_BUILDING = 21000                # 宴会厅
EFFECT_DISCOUNT = 7                  # 开宴打折: arg0 the price factor
EFFECT_SAUCE = 8                     # 酱料升级: arg0/arg1 the common/deluxe cook extra
ROLE_PRESIDENT = 1                   # guild.ROLE_PRESIDENT (picnic never imports guild)

STATUS_NOT_ENOUGH_GOLD = 327937      # 金币不足
STATUS_NOT_ENOUGH_DIAMOND = 327938   # 钻石不足
STATUS_NO_GUILD = 333569             # 你还没有加入一个公会
STATUS_NOT_MEMBER = 333571           # 此玩家不在此公会中
STATUS_NO_PICNIC = 333582            # 酒宴不存在
STATUS_PICNIC_RUNNING = 333584       # 酒宴进行中
STATUS_PICNIC_ENDED = 333585         # 酒宴未创建/已结束
STATUS_BAD_MODE = 333586             # 酒宴模式非法
STATUS_COOK_LIMIT = 333590           # 酒宴加料上限
STATUS_JOINED_THIS = 333592          # 玩家已参加当前酒宴
STATUS_JOINED_OTHER = 333593         # 玩家已参加其他酒宴
STATUS_NOT_HOST = 333595             # 玩家不是酒宴创建者


def _var(cfg: Config, key: str) -> str:
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables has no value for {key}")
    return raw


def _model(cfg: Config, mode: int) -> dict:
    """guild_picnic_info(mode) with every value cast to int (the table is
    TEXT); the text columns are dropped."""
    row = cfg.picnic_mode(mode)
    keys = ("mode", "capacity", "price_arg0", "price_arg1", "price_arg2", "cooking_count",
            "cooking_effect_host", "cooking_cost", "treasure", "gain_energy", "duration")
    return {key: int(row[key]) for key in keys}


def _modes(cfg: Config) -> list[int]:
    return [int(r["mode"]) for r in cfg.conn("guild_picnic_info").execute(
        "SELECT mode FROM guild_picnic_info ORDER BY CAST(mode AS INTEGER)")]


def daily(conn: sqlite3.Connection, pid: int, now: float) -> dict:
    """Today's picnic_daily counters; a row of another day reads as all 0."""
    row = conn.execute("SELECT * FROM picnic_daily WHERE player_id = ?", (int(pid),)).fetchone()
    if row is None or row["day"] != db.day_key(DAY_HOUR, now):
        return {"created_count": 0, "join_count": 0}
    return {"created_count": int(row["created_count"]), "join_count": int(row["join_count"])}


def _save_daily(conn: sqlite3.Connection, pid: int, counters: dict, now: float) -> None:
    conn.execute(
        "INSERT INTO picnic_daily (player_id, day, created_count, join_count) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(player_id) DO UPDATE SET day = excluded.day,"
        " created_count = excluded.created_count, join_count = excluded.join_count",
        (int(pid), db.day_key(DAY_HOUR, now), counters["created_count"], counters["join_count"]),
    )


def tech_effects(conn: sqlite3.Connection, cfg: Config, guild_id: int) -> dict:
    """The banquet-hall research of the guild (O-W10-5): {"discount":
    Fraction, "small": int, "big": int}. No guild (guild_id 0) or no guild
    row is neutral (Fraction(1), 0, 0); a locked line is neutral too. A
    missing guild_technology_info row raises (standing rule 1)."""
    neutral = {"discount": Fraction(1), "small": 0, "big": 0}
    if not guild_id:
        return neutral
    guild = conn.execute("SELECT level FROM guilds WHERE id = ?", (int(guild_id),)).fetchone()
    if guild is None:
        return neutral
    out = dict(neutral)
    for effect in (EFFECT_DISCOUNT, EFFECT_SAUCE):
        if int(guild["level"]) < int(cfg.guild_tech(TECH_BUILDING, effect, 1)["unlock_level"]):
            continue
        state = conn.execute(
            "SELECT level FROM guild_techs WHERE guild_id = ? AND building = ? AND effect_type = ?",
            (int(guild_id), TECH_BUILDING, effect)).fetchone()
        row = cfg.guild_tech(TECH_BUILDING, effect, int(state["level"]) if state else 1)
        if effect == EFFECT_DISCOUNT:
            out["discount"] = Fraction(str(row["arg0"]))
        else:
            out["small"], out["big"] = int(row["arg0"]), int(row["arg1"])
    return out


def price(model: dict, created_today: int, discount: Fraction = Fraction(1)) -> int:
    """O-W6-9: price_arg1 is the step per banquet created today, price_arg2
    the cap; O-W10-5: times the research's discount, floored."""
    return math.floor(min(model["price_arg0"] + model["price_arg1"] * created_today,
                          model["price_arg2"]) * discount)


def settle_due(
    conn: sqlite3.Connection, cfg: Config, registry: Registry, session: Session | None,
    pid: int, now: float, commit: bool = True,
) -> bool:
    """End the player's banquet once now >= created + duration: mail
    100060/100070 (body = the host's nickname) with energy (category 2) =
    cooking_effect_host + cook_count x (gain_energy + the research's small or
    big extra, O-W10-5) while today's join_count <
    3 (then join_count + 1), delete the row and queue notify.mail_arrived.
    Returns whether it settled. commit=False leaves the commit to the caller;
    with commit=True a raise rolls back and drops the queued push."""
    pid = int(pid)
    row = conn.execute("SELECT * FROM picnics WHERE player_id = ?", (pid,)).fetchone()
    if row is None:
        return False
    model = _model(cfg, int(row["mode"]))
    if now < int(row["created"]) + model["duration"]:
        return False
    player = conn.execute("SELECT nickname FROM players WHERE id = ?", (pid,)).fetchone()
    counters = daily(conn, pid, now)
    effects = tech_effects(conn, cfg, int(row["guild_id"]))
    extra = effects["small"] if model["mode"] == MODE_COMMON else effects["big"]
    energy = model["cooking_effect_host"] + int(row["cook_count"]) * (model["gain_energy"] + extra)
    attachments = []
    if counters["join_count"] < PARTICIPANT_REWARDS:
        attachments = [(item.CATEGORY_ENERGY, 0, energy)]
        counters["join_count"] += 1
    queued = len(session.outbox) if session is not None else 0
    try:
        mail.deliver(conn, cfg, pid, END_MAILS[model["mode"]], attachments, int(now),
                     body=str(player["nickname"]), commit=False)
        _save_daily(conn, pid, counters, now)
        conn.execute("DELETE FROM picnics WHERE player_id = ?", (pid,))
        if session is not None:
            notify.mail_arrived(registry, session)
        if commit:
            conn.commit()
    except Exception:
        if commit:
            conn.rollback()
            if session is not None:
                del session.outbox[queued:]
        raise
    log.info("player %d: banquet at grill %d (mode %d, %d cooks) ended; mail %d, %s",
             pid, int(row["idx"]), model["mode"], int(row["cook_count"]),
             END_MAILS[model["mode"]], attachments or "no energy (3 rewards today)")
    return True


def picnic_infos(conn: sqlite3.Connection, cfg: Config, guild_id: int, now: float) -> list[dict]:
    """ClientGuildBase.picnics as PicnicInfo fields: always three, idx 0-2 for
    grills 13000/14000/15000. A free grill (or one past its end, which the
    caller should have settled) is {idx, mode 0, seat_free 0, created 0,
    creator "", members []}, ConsortiaScene:onCancelParty's own shape."""
    live = {int(r["idx"]): r for r in conn.execute(
        "SELECT p.*, pl.nickname FROM picnics p JOIN players pl ON pl.id = p.player_id"
        " WHERE p.guild_id = ?", (int(guild_id),))}
    out = []
    for idx in range(len(GRILLS)):
        row = live.get(idx)
        model = _model(cfg, int(row["mode"])) if row is not None else None
        if row is None or now >= int(row["created"]) + model["duration"]:
            out.append({"idx": idx, "mode": 0, "seat_free": 0, "created": 0, "creator": "",
                        "members": []})
        else:
            out.append({"idx": idx, "mode": int(row["mode"]),
                        "seat_free": model["capacity"] - 1, "created": int(row["created"]),
                        "creator": str(row["nickname"]), "members": [int(row["player_id"])]})
    return out


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _warn(name: str, status: int, why: str) -> None:
        log.warning("%s would refuse %d (no status field): %s", name, status, why)

    def _live(pid: int):
        return conn.execute("SELECT * FROM picnics WHERE player_id = ?", (pid,)).fetchone()

    def _settled(session: Session, pid: int, now: float) -> None:
        settle_due(conn, cfg, registry, session, pid, now)

    def _info(player, idx: int):
        """The QueryPicnicInfoRes of the player's banquet at idx, or an ended
        banquet when there is none (see the module docstring)."""
        res = registry.message_class("QueryPicnicInfoRes")(picnic_idx=idx)
        row = _live(int(player["id"])) if player is not None else None
        if row is not None and int(row["idx"]) == idx:
            model = _model(cfg, int(row["mode"]))
            res.mode, res.created = int(row["mode"]), int(row["created"])
            res.seat_free = model["capacity"] - 1
            res.cook_count = int(row["cook_count"])
            res.cook_records.extend([str(player["nickname"])] * int(row["cook_count"]))
        else:
            res.mode, res.seat_free, res.created, res.cook_count = MODE_COMMON, 0, 0, 0
        if player is not None:
            res.member_infos.add(id=int(player["id"]), name=str(player["nickname"]),
                                 avatar=int(player["avatar"]),
                                 avatar_type=int(player["avatar_type"]),
                                 level=int(player["level"]))
        fill_required(res)
        return res

    def prices(session: Session, req):
        res = registry.message_class("QueryPicnicPriceRes")()
        player = _player(session)
        now = now_of()
        counters = {"created_count": 0, "join_count": 0}
        discount = Fraction(1)
        if player is not None:
            _settled(session, int(player["id"]), now)
            counters = daily(conn, int(player["id"]), now)
            discount = tech_effects(conn, cfg, int(player["guild_id"]))["discount"]
        for mode in _modes(cfg):
            res.prices.add(mode=mode,
                           price=price(_model(cfg, mode), counters["created_count"], discount),
                           create_count=counters["created_count"],
                           join_count=counters["join_count"])
        fill_required(res)
        return res

    def create(session: Session, req):
        name = "PicnicCreateRes"
        res = registry.message_class(name)()
        player = _player(session)
        idx, mode, now = int(req.picnic_idx), int(req.mode), now_of()
        refusal = None
        if player is None or not int(player["guild_id"]):
            refusal = (STATUS_NO_GUILD, "no guild")
        else:
            pid, guild_id = int(player["id"]), int(player["guild_id"])
            own = _live(pid)
            if own is not None:
                refusal = (STATUS_JOINED_OTHER, f"banquet at grill {own['idx']} still on")
            elif not 0 <= idx < len(GRILLS) or conn.execute(
                    "SELECT 1 FROM picnics WHERE guild_id = ? AND idx = ?",
                    (guild_id, idx)).fetchone():
                refusal = (STATUS_PICNIC_RUNNING, f"grill {idx} is not free")
            elif mode not in _modes(cfg):
                refusal = (STATUS_BAD_MODE, f"mode {mode}")
            elif mode == MODE_DELUXE and int(player["vip"]) < int(
                    _var(cfg, "VIP_REQUEST_OF_DELUXE_BANQUET")):
                refusal = (STATUS_BAD_MODE, f"deluxe at VIP {player['vip']}")
        if refusal is None:
            model = _model(cfg, mode)
            counters = daily(conn, pid, now)
            cost = price(model, counters["created_count"],
                         tech_effects(conn, cfg, guild_id)["discount"])
            if int(player["diamond"]) < cost:
                refusal = (STATUS_NOT_ENOUGH_DIAMOND, f"{player['diamond']} < {cost}")
        if refusal is not None:
            _warn(name, *refusal)
            return res
        if list(req.player_ids):
            _warn(name, STATUS_NOT_MEMBER, f"invitees {list(req.player_ids)} ignored")
        rolled = drops.roll(cfg, model["treasure"], rng)
        skipped = [d for d in rolled if d.category == CATEGORY_GUILD_EXPLOIT]
        if skipped:
            log.info("player %d: treasure %d's guild exploit %s is not kept",
                     pid, model["treasure"], [d.amount for d in skipped])
        triples = drops.as_triples([d for d in rolled if d.category != CATEGORY_GUILD_EXPLOIT])
        queued = len(session.outbox)
        # One transaction: the charge, the row and the count first, the grant
        # last (grant_prizes vets the whole list before its first write).
        try:
            conn.execute("UPDATE players SET diamond = diamond - ? WHERE id = ?", (cost, pid))
            conn.execute(
                "INSERT INTO picnics (player_id, guild_id, idx, mode, created, cook_count)"
                " VALUES (?, ?, ?, ?, ?, 0)", (pid, guild_id, idx, mode, int(now)))
            counters["created_count"] += 1
            _save_daily(conn, pid, counters, now)
            changed = item.grant_prizes(conn, cfg, pid, triples, commit=False)
            item.announce(registry, session, changed)
            notify.items_changed(registry, session, changed["items"])
            notify.player_changed(registry, session, {
                "gold": changed["gold"], "diamond": changed["diamond"],
                "energy": changed["energy"]})
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        log.info("player %d opened a mode-%d banquet at grill %d for %d diamonds; treasure %s",
                 pid, mode, idx, cost, triples)
        fill_required(res)
        return res

    def join(session: Session, req):
        name = "PicnicJoinRes"
        idx = int(req.picnic_idx)
        player = _player(session)
        own = _live(int(player["id"])) if player is not None else None
        if own is not None and int(own["idx"]) == idx:
            _warn(name, STATUS_JOINED_THIS, f"grill {idx} is the player's own banquet")
        else:
            _warn(name, STATUS_NO_PICNIC, f"no banquet at grill {idx}")
        res = registry.message_class(name)()
        fill_required(res)
        return res

    def cook(session: Session, req):
        name = "PicnicCookRes"
        idx, now = int(req.picnic_idx), now_of()
        player = _player(session)
        res = registry.message_class(name)(name="")
        row = _live(int(player["id"])) if player is not None else None
        refusal = None
        if row is None or int(row["idx"]) != idx:
            refusal = (STATUS_NOT_HOST, f"grill {idx} is not the player's banquet")
        else:
            pid = int(player["id"])
            model = _model(cfg, int(row["mode"]))
            if now >= int(row["created"]) + model["duration"]:
                refusal = (STATUS_PICNIC_ENDED, f"ended at {int(row['created']) + model['duration']}")
            elif int(row["cook_count"]) >= model["cooking_count"]:
                refusal = (STATUS_COOK_LIMIT, f"{row['cook_count']}/{model['cooking_count']} cooks")
            elif int(player["gold"]) < model["cooking_cost"]:
                refusal = (STATUS_NOT_ENOUGH_GOLD, f"{player['gold']} < {model['cooking_cost']}")
        if refusal is not None:
            _warn(name, *refusal)
            # The 5_2442 listener counts a cook on any answer: send the truth.
            session.queue(5, 2446, _info(player, idx))
            fill_required(res)
            return res
        queued = len(session.outbox)
        try:
            conn.execute("UPDATE players SET gold = gold - ? WHERE id = ?",
                         (model["cooking_cost"], pid))
            conn.execute("UPDATE picnics SET cook_count = cook_count + 1 WHERE player_id = ?",
                         (pid,))
            notify.player_changed(registry, session,
                                  {"gold": int(player["gold"]) - model["cooking_cost"]})
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[queued:]
            raise
        res.name = str(player["nickname"])
        log.info("player %d cooked banquet %d (%d/%d) for %d gold", pid, idx,
                 int(row["cook_count"]) + 1, model["cooking_count"], model["cooking_cost"])
        fill_required(res)
        return res

    def info(session: Session, req):
        idx = int(req.picnic_idx)
        player = _player(session)
        if player is not None:
            _settled(session, int(player["id"]), now_of())
        row = _live(int(player["id"])) if player is not None else None
        if row is None or int(row["idx"]) != idx:
            log.warning("5_2445 refused %d (header status): no banquet at grill %d",
                        STATUS_NO_PICNIC, idx)
            session.reply_status = STATUS_NO_PICNIC
            res = registry.message_class("QueryPicnicInfoRes")(picnic_idx=idx, mode=0)
            fill_required(res)
            return res
        return _info(player, idx)

    def invitees(session: Session, req):
        res = registry.message_class("PicnicInviteeListRes")()
        player = _player(session)
        if player is not None and int(player["guild_id"]):
            res.invitees.add(
                id=int(player["id"]), name=str(player["nickname"]),
                avatar=int(player["avatar"]), avatar_type=int(player["avatar_type"]),
                level=int(player["level"]), role=ROLE_PRESIDENT, last_login_time=0,
                can=False)
        fill_required(res)
        return res

    return {
        (5, 2435): prices,
        (5, 2437): create,
        (5, 2439): join,
        (5, 2441): cook,
        (5, 2445): info,
        (5, 2601): invitees,
    }
