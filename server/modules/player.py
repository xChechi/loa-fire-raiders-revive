"""QueryMyselfRes and the main-city burst."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import date, datetime, timedelta

from server import db
from server.config import Config
from server.modules import (
    angel, breakthrough, events, firstrecharge, guide, hero, item, mystery, notify, openfund, vip,
)
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.player")

SIGNET_DAY_HOUR = 5     # signet buys reset at 05:00 (O-W3-9)

# O-W6-5 (owner default; the client is silent on both numbers): spars a day
# and the cooldown seconds PkRes.cd carries. They live here, not in arena.py,
# because arena -> bots -> signet -> player is already an import chain, so
# player importing arena would be a cycle. B3's arena.py imports them.
SPAR_DAILY = 10
SPAR_CD = 60
SPAR_DAY_HOUR = 5       # the spar count rolls at 05:00 (O-W3-9 carried over)

# Profile (plan B2 Wave 4, A7). ChangeAvatarRes and ChangeNicknameRes carry a
# `status`: a non-zero one is floated by MMMsgDispatcher.lua:106-130 and the
# listener (GruopInfoCtr.lua:107-130) does not run.
STATUS_NO_DIAMOND = 327938      # language.db 钻石不足
STATUS_AVATAR = 327950          # language.db 头像还不能使用
STATUS_NAME_EMPTY = 327953      # language.db 昵称为空
STATUS_NAME_SAME = 327954       # language.db 修改前的昵称和修改后相同
STATUS_NAME_TAKEN = 327955      # language.db 昵称已经被使用
STATUS_NAME_LONG = 327964       # language.db 名字过长
AVATAR_BASE, AVATAR_HERO, AVATAR_ANGEL = 1, 2, 3    # ClientPlayer.lua:25
NAME_MAX_CHARS = 6              # ChangeNamePanel.lua:155-160, c00062 名字不能超过6个字
AVATAR_HERO_QUALITY = 40        # floor(quality / 10) >= 4 (GroupInfoHeadRenderPanel.lua:165)

# Double-reward switches (YunyinActivity) sent closed: one is open while
# s_time <= now < e_time (NpcTowerUI.lua:691-692), so s_time = e_time = 0 is
# closed; times 1 is "no multiplier". NpcTowerUI.lua:682 reads god_switch.times
# with no nil check, and once god_switch is set GameToolsBtn.lua:199-210
# indexes the other four with none either.
CLOSED_SWITCHES = (
    "god_switch", "angel_double_switch", "hero_double_switch",
    "gold_trails_switch", "memory_double_switch",
)


def _end_of_today() -> int:
    tomorrow = (datetime.now() + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return int(tomorrow.timestamp())


def build_client_player(registry: Registry, row: sqlite3.Row,
                        guild_name: str | None = None):
    """`guild_name` is the guilds row's name for row["guild_id"] (the caller
    reads it; None leaves the optional field unset, the client's nil)."""
    msg = registry.message_class("ClientPlayer")(
        id=int(row["id"]),
        username=row["username"],
        nickname=row["nickname"],
        level=int(row["level"]),
        xp=int(row["xp"]),
        gold=int(row["gold"]),
        diamond=int(row["diamond"]),
        vip=int(row["vip"]),
        energy=int(row["energy"]),
        max_energy=int(row["max_energy"]),
        avatar=int(row["avatar"]),
        guide_id=guide.REPORTED_AS_FINISHED.get(
            int(row["guide_id"]), int(row["guide_id"])
        ),
    )
    # Optional in the proto, but ClientPlayer:updateData concatenates these
    # into a print, so an absent value kills the Lua VM right after login.
    msg.nobility_level = int(row["nobility_level"])
    msg.nobility_exp = int(row["nobility_exp"])
    # Wave 5 A5: ClientPlayer.guild_id (31), guild_level_time (33, required),
    # guild_money (36, category 59), guild_name (37) and toparena_money (40,
    # category 55), read at ClientPlayer.lua:390-422.
    msg.guild_id = int(row["guild_id"])
    msg.guild_level_time = int(row["guild_level_time"])
    msg.guild_money = int(row["guild_money"])
    msg.toparena_money = int(row["toparena_money"])
    if guild_name is not None:
        msg.guild_name = guild_name
    # LevelManager:readLastLevelInfo: 0 means a fresh account and the client
    # starts the player at the first stage of chapter 1. Otherwise it is the
    # stage entry of the last stage cleared and the client computes the unlock
    # frontier from it.
    msg.last_level = int(row["last_level"])
    # Bits 1-7 claimable, bits 9-15 claimed (RoleData.lua:1699-1713).
    msg.login_award = int(row["login_award"])
    # ClientPlayer.lua:360-363 sets angel_money only when arena_point is present.
    msg.arena_point = int(row["arena_point"])
    msg.angel_money = int(row["angel_money"])
    # LevelManager.lua:427-444: 0 = elite just opened, else the last elite
    # stage cleared, the same contract as last_level.
    msg.last_elite = int(row["last_elite"])
    # Wave 3 A5: the master-dungeon frontier (LevelManager.lua:446-457, the
    # same contract as last_level), the coins of categories 75 and 86, the
    # divine-ruins progress and the artifact smelt points. signet_fight_cnt
    # needs the config and is set by build_query_myself_res.
    msg.last_signet = int(row["last_signet"])
    msg.signet_essence = int(row["signet_essence"])
    msg.pet_money = int(row["pet_money"])
    msg.last_god_level = int(row["last_god_level"])
    msg.last_god_chest = int(row["last_god_chest"])
    msg.is_draw = int(row["god_is_draw"])
    msg.artifact_smelt = int(row["artifact_smelt"])
    # A5b: category 70 reaches the client as guildlevel_point
    # (ClientPlayer.lua:436, gve_money = d.guildlevel_point).
    msg.guildlevel_point = int(row["gve_money"])
    # The divine-ruins floor's dead groups (ClientPlayer.lua:427,542-547).
    msg.fight_status = int(row["god_fight_status"])
    # Wave 4 A7: the profile's head type and the rename-was-used flag
    # (ChangeNamePanel.lua:121 shows the price when it is not 0).
    msg.avatar_type = int(row["avatar_type"])
    msg.change_nickname = int(row["change_nickname"])
    # Wave 4 A8: category 81 魔王地宫代币 (ClientPlayer.lua:454, field 67).
    msg.devil_money = int(row["devil_money"])
    # Wave 9 A2, settled 6: score coins (category 72) and master coins (73)
    # travel as tounament_point (54) and tounament_master_point (57)
    # (allProtos.proto:3380, 3383; ClientPlayer.lua:438-439).
    msg.tounament_point = int(row["cross_money"])
    msg.tounament_master_point = int(row["cross_rise_money"])
    # Wave 11 A2, settled 7: peak coins (category 79) travel as magic_money
    # (field 65, allProtos.proto:3391; ClientPlayer.lua:678-679).
    msg.magic_money = int(row["magic_money"])
    # Wave 14 A2, settled 11: 战功 (category 74 COST_GVG_TYPE) travels as
    # crusade_point (field 59, int32, allProtos.proto:3385; ClientPlayer.lua:446-447).
    msg.crusade_point = int(row["crusade_point"])
    # Wave 18 B1: vip_xp (field 30, required, ClientPlayer.lua:315-324) and
    # vip_gift_flags2 (field 70, bit k = VIP k value pack), always sent: a nil
    # one reads every value pack as bought (ClientPlayer.lua:829-840).
    msg.vip_xp = int(row["vip_xp"])
    msg.vip_gift_flags2 = int(row["vip_gift_flags2"])
    # Wave 20 A1: paid_user (field 29) = vip_xp > 0 (O-W20-8); category 77
    # Card Master tickets travel as card_master_gacha (field 63, O-W20-6).
    msg.paid_user = firstrecharge.paid(row)
    msg.card_master_gacha = int(row["card_master_gacha"])
    # Everything else required gets the proto2 zero.
    fill_required(msg)
    return msg


def build_daily_stats(
    registry: Registry, row: sqlite3.Row | None = None, today: str | None = None
):
    """`row` is a players row already passed through db.ensure_today, so its
    purchase counters are today's. The Wave 2 counters are reset by their own
    modules on their next write, so here a counter whose day column is not
    `today` (ISO, defaults to the local date) reads 0; nothing is written."""
    msg = registry.message_class("ClientDailyStats")(deadline=_end_of_today())
    if row is not None:
        today = today or date.today().isoformat()
        msg.buy_energy = int(row["buy_energy_used"])
        msg.buy_gold = int(row["buy_gold_used"])
        if row["mystery_day"] == today:
            msg.show_store_times = int(row["mystery_shown"])
            msg.energy_use = int(row["energy_use"])
        if row["gold_trails_day"] == today:
            msg.gold_trails_times = int(row["gold_trails_times"])
        # Signet buys roll at 05:00 (O-W3-9), not with `today`.
        if row["signet_day"] == db.day_key(SIGNET_DAY_HOUR):
            msg.signet_buy_cnt = int(row["signet_buy_cnt"])
        # Wave 6 A2: pk_num (field 21) is the spar button's challengeNum
        # (ClientDailyStats.lua:101, ChallengeRoleDetailInfo.lua:205-212).
        used = int(row["spar_used"]) if row["spar_day"] == db.day_key(SPAR_DAY_HOUR) else 0
        msg.pk_num = max(0, SPAR_DAILY - used)
    fill_required(msg)
    return msg


def signet_fight_count(cfg: Config, row: sqlite3.Row, now: float) -> int:
    """SIGNET_MAX_CNT minus the fights used, after one fight comes back per
    SIGNET_CNT_RECOVER_CYCLE seconds since signet_cnt_at. Read-only: B5
    settles the recovery into the row when it spends or buys. Bought fights
    are a negative `used` and do not recover (signet.settle_fights)."""
    cap = cfg.variable_int("SIGNET_MAX_CNT", 0)
    used = int(row["signet_cnt_used"])
    cycle = cfg.variable_int("SIGNET_CNT_RECOVER_CYCLE", 0)
    if used > 0 and cycle > 0:
        used = max(0, used - max(0, int(now) - int(row["signet_cnt_at"])) // cycle)
    return cap - used


def build_signet_info(registry: Registry, row: sqlite3.Row):
    """SignetInfo from a signets row; attributes not rolled yet go out empty."""
    msg = registry.message_class("SignetInfo")(
        id=int(row["id"]), entry=int(row["entry"]), level=int(row["level"]),
        equip=int(row["hero"]) != 0,
    )
    for field in ("main_attrs", "sub_attrs"):
        for attr in json.loads(row[field] or "[]"):
            getattr(msg, field).add(
                attr_type=int(attr["attr_type"]), attr_value=float(attr["attr_value"])
            )
    fill_required(msg)
    return msg


def build_client_level(registry: Registry, row: sqlite3.Row):
    msg = registry.message_class("ClientLevel")(
        level=int(row["level"]),
        star=int(row["star"]),
        count=int(row["count"]),
        deadline=int(row["deadline"]),
        reset_count=int(row["reset_count"]),
        clean_elite_count=int(row["clean_elite_count"]),
    )
    fill_required(msg)
    return msg


def build_query_myself_res(
    registry: Registry, cfg: Config, conn: sqlite3.Connection, row: sqlite3.Row,
    today: str | None = None, now: float | None = None,
):
    """`today` is the ISO day the daily counters belong to (injectable for
    tests); it defaults to the server's local date. `now` (epoch seconds,
    injectable for tests) defaults to the clock."""
    # Lazy: carnival -> (bots, team) -> player would be a cycle at module
    # level (plan B2 Wave 8 B1).
    from server.modules import carnival
    player_id = int(row["id"])
    today = today or date.today().isoformat()
    db.ensure_today(conn, player_id, today)
    # Monday 05:00 clears the breakthrough scores before the heroes go out.
    breakthrough.ensure_week(conn, player_id, time.time())
    row = conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
    now = int(time.time()) if now is None else int(now)
    # The Launch Carnival starts on the first query (O-W8-1) and, once over,
    # mails its done and unclaimed tasks before `unread` is read, so mail_new
    # counts them (O-W8-2).
    carnival.ensure_started(conn, player_id, now)
    # Wave 18 B1, O-W18-7: the launch fund's purchase window starts at the
    # first Wave 18 login; the row is re-read for client_fields below.
    openfund.ensure_deadline(conn, cfg, player_id, now)
    row = conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
    carnival.settle_end(registry, cfg, conn, player_id, now)
    unread = conn.execute(
        "SELECT 1 FROM mails WHERE player_id = ? AND checked = 0 AND expires > ?"
        " LIMIT 1", (player_id, now),
    ).fetchone()
    msg = registry.message_class("QueryMyselfRes")(
        status=0, guild=0, mail_new=1 if unread else 0
    )
    guild_name = None
    if int(row["guild_id"]):
        guild = conn.execute(
            "SELECT name FROM guilds WHERE id = ?", (int(row["guild_id"]),)
        ).fetchone()
        if guild is None:
            raise KeyError(
                f"player {player_id} names guild {row['guild_id']}, which has no guilds row"
            )
        guild_name = str(guild["name"])
    msg.player.CopyFrom(build_client_player(registry, row, guild_name))
    # ClientPlayer.open_day (48) and open_activity_delay_day (49): the city
    # shows the carnival button while open_day <= delay + 7
    # (GameActivityBtnPanel.lua:482, ClientPlayer.lua:431-432).
    msg.player.open_day = carnival.open_day(carnival.row_of(conn, player_id), now)
    msg.player.open_activity_delay_day = carnival.delay_days(cfg)
    msg.player.signet_fight_cnt = signet_fight_count(cfg, row, now)
    # ClientPlayer 51 open_server_buy, 52 open_server_end, 53
    # open_server_prize_flags, 55 open_server_deadline (openfund.client_fields).
    for name, value in openfund.client_fields(cfg, row, now).items():
        setattr(msg.player, name, value)
    # Wave 20 A1: card_master_points (field 64) are this week's only (O-W20-6);
    # first_recharge_reward (field 19) is the drop 900 preview until the claim,
    # empty after it (RoleData.lua:1109-1122, O-W20-8).
    msg.player.card_master_points = (
        int(row["card_master_points"])
        if row["card_master_week"] == breakthrough.week_key(now) else 0
    )
    if int(row["first_recharge_claimed"]) == 0:
        for category, refer, amount in firstrecharge.reward(cfg):
            msg.first_recharge_reward.add(category=category, refer=refer, amount=amount)
    msg.stats.CopyFrom(build_daily_stats(registry, row, today))
    for signet_row in conn.execute(
        "SELECT * FROM signets WHERE player_id = ? ORDER BY id", (player_id,)
    ):
        msg.signets.add().CopyFrom(build_signet_info(registry, signet_row))
    # The client counts only paid shop refreshes here (AllShopUI.lua:736-739);
    # a stores row from an older day has had no refresh yet today.
    for store_row in conn.execute(
        "SELECT store, refresh_used FROM stores WHERE player_id = ? AND refresh_day = ?",
        (player_id, today),
    ):
        store, info = int(store_row["store"]), cfg.store(int(store_row["store"]))
        field = f"store_refresh_times_{store}"
        if info is None or field not in msg.stats.DESCRIPTOR.fields_by_name:
            continue
        paid = max(0, int(store_row["refresh_used"]) - int(info["free_refresh"]))
        setattr(msg.stats, field, paid)
    # RoleData:updateData reads d.gold_trails.prize with no nil check, so the
    # sub-message must be present even though both its fields are optional.
    # Both are today's ("今日累计伤害", x02003), so another day reads 0.
    msg.gold_trails.SetInParent()
    gold_today = row["gold_trails_day"] == today
    msg.gold_trails.damage = int(row["gold_trails_best"]) if gold_today else 0
    msg.gold_trails.prize = int(row["gold_trails_prize"]) if gold_today else 0
    for name in CLOSED_SWITCHES:
        getattr(msg, name).CopyFrom(
            registry.message_class("YunyinActivity")(s_time=0, e_time=0, times=1)
        )
    for hero_row in db.heroes_of(conn, int(row["id"])):
        msg.heroes.add().CopyFrom(hero.build_client_hero_with_runes(
            registry, cfg, hero_row, hero.runes_of(conn, hero_row), conn=conn
        ))
    for stock in item.build_inventory(registry, conn, int(row["id"])):
        msg.inventory.add().CopyFrom(stock)
    # AngelManager:parseAngel overlays these on its angel_info roster
    # (AngelManager.lua:73-108).
    for angel_row in db.angels_of(conn, player_id):
        msg.angels.add().CopyFrom(angel.build_client_angel(registry, cfg, angel_row))
    for event_row in conn.execute(
        "SELECT entry, progress, done FROM events WHERE player_id = ? AND claimed = 0"
        " ORDER BY entry", (player_id,),
    ):
        event = msg.events.add()
        event.entry = int(event_row["entry"])
        event.cur_progress = int(event_row["progress"])
        event.done = int(event_row["done"])
    # Wave 4 A8: the divine beasts owned (field 44, ClientPet {entry =
    # pet_info.model, star}).
    for pet_row in conn.execute(
        "SELECT entry, star FROM pets WHERE player_id = ? ORDER BY entry", (player_id,)
    ):
        msg.pets.add(entry=int(pet_row["entry"]), star=int(pet_row["star"]))
    for level_row in db.levels_of(conn, player_id):
        msg.levels.add().CopyFrom(build_client_level(registry, level_row))
    for chapter_row in db.chapters_of(conn, player_id):
        chapter = int(chapter_row["chapter"])
        if cfg.chapter(chapter) is None:
            # LevelManager:readBoxInfo would index a nil chapter and kill the VM.
            log.warning("chapter %d is not in chapter_info, not sent", chapter)
            continue
        entry = msg.chapters.add()
        entry.chapter = chapter
        entry.award = int(chapter_row["award"])
    fill_required(msg)
    return msg


def build_bt_cards(registry: Registry, cfg: Config):
    """variables.BT_CARD_AWARD is 100000|950816,100100|950811: entry|drop_id per
    privilege card. RechangeCardPanel:_init builds its reward boxes from exactly
    that key, and RoleData:updateRechangeCardsList measures the repeated field
    with #, so both entries are always sent, owned by nobody yet."""
    res = registry.message_class("QueryBtCardRecordRes")()
    raw = cfg.variable("BT_CARD_AWARD")
    if raw is None or raw == "":
        raise KeyError("variables.BT_CARD_AWARD is missing")
    for part in (p for p in raw.split(",") if p):
        entry = int(part.split("|")[0])
        card = res.btCards.add()
        card.entry = entry
        card.isActivation = False
        card.isAward = False
    fill_required(res)
    return res


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:
    def _row(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        # Single-player server: the account name is fixed in settings.toml, and
        # the client may legitimately send 5_2005 on a reconnect before 3_2001.
        return db.find_player(conn, settings.username)

    def query_myself(session: Session, req):
        row = _row(session)
        if row is None:
            log.warning("5_2005 before any character exists, answering status 1")
            res = registry.message_class("QueryMyselfRes")(status=1)
            fill_required(res)
            return res
        session.player_id = int(row["id"])
        # Energy regenerates lazily, so the cap and the recovered amount are
        # recomputed on the way out instead of on a timer.
        row = db.refresh_energy(conn, cfg, row)
        events.refresh(conn, cfg, registry, None, session.player_id)
        # Wave 18 B1 (O-W18-4): VIP exp spent since the last poll raises the
        # stored VIP before the Res carries it.
        vip.settle(conn, session.player_id, commit=True)
        # Wave 20 A1: the paid_user this Res carries, so B4's vip.announce
        # pushes it only on a later change.
        session.data["paid_sent"] = firstrecharge.paid(conn.execute(
            "SELECT vip_xp FROM players WHERE id = ?", (session.player_id,)
        ).fetchone())
        log.info("sending QueryMyselfRes for player id %d", session.player_id)
        # REQ-generic-5: a legacy free merchant stay is marked bought (no
        # charge) before the Res, and restore below pushes its 5_2020.
        if mystery.grant_legacy_stay(conn, cfg, conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)).fetchone(),
                time.time()):
            row = conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)).fetchone()
        res = build_query_myself_res(registry, cfg, conn, row)
        # A merchant whose stay ran out while the player was away is told to
        # leave after the Res: the 5_2022 listener reads g_roleData.player
        # (RPGGame.lua:937-945), which this Res fills.
        now = time.time()
        mystery.expire(conn, cfg, registry, session, row, now)
        # A merchant still in town is announced again: the client keeps her
        # stay only from 5_2020 (mystery.restore).
        mystery.restore(conn, cfg, registry, session, row, now)
        return res

    def game_ready(session: Session, req):
        return registry.message_class("GameReadyRes")()

    def push_messages(session: Session, req):
        return registry.message_class("QueryMyPushMessageRes")()

    def bt_cards(session: Session, req):
        return build_bt_cards(registry, cfg)

    def level_reporters(session: Session, req):
        """5_2623 LevelReporterQueryReq (DesFlagPanel.lua:62-63): other
        players' clears of a stage. The listener draws cells only `if
        firstReporter` (DesFlagPanel.lua:66-75), so the single player's empty
        answer is harmless (plan B2 Wave 3 A4, O-W3-4)."""
        res = registry.message_class("LevelReporterQueryRes")()
        fill_required(res)
        return res

    def avatar_list(session: Session, req):
        """5_2169 QueryAvatarListReq: the timed special heads (imgType 4,
        avatars[] with deadlines[], GruopInfoCtr.lua:162-181). The server has
        no source of them (5_2027 refuses type 4), so the list is empty. Run
        15 opened the avatar panel twice on this answer with 0 Lua errors
        (docs/dev-loop.md section 7, run 15, B4)."""
        res = registry.message_class("QueryAvatarListRes")()
        fill_required(res)
        return res

    def _variable(key: str) -> str:
        raw = cfg.variable(key)
        if raw in (None, ""):
            raise KeyError(f"variables.{key} is missing")
        return str(raw)

    def _avatar_allowed(pid: int, avatar: int, avatar_type: int) -> bool:
        """The heads the client offers (GruopInfoCtr.lua:36-89): the
        PLAYER_BASE_IMAGE ids; the npc_info.head_icon_id of an owned hero of
        quality 40 or more (only those are drawn, GroupInfoHeadRenderPanel.lua:
        165); an owned angel's angel_entry. Type 4, the timed heads of 5_2170,
        has no source offline."""
        if avatar_type == AVATAR_BASE:
            return avatar in {int(x) for x in _variable("PLAYER_BASE_IMAGE").split(",") if x}
        if avatar_type == AVATAR_HERO:
            for hero_row in db.heroes_of(conn, pid):
                quality_row = hero.quality_row_for(cfg, int(hero_row["entry"]), int(hero_row["quality"]))
                if int(quality_row["quality"]) < AVATAR_HERO_QUALITY:
                    continue
                npc_row = cfg.npc(int(quality_row["prototype"]))
                if npc_row is None:
                    raise KeyError(f"npc_info has no row for prototype {quality_row['prototype']}")
                if npc_row["head_icon_id"] is None:
                    raise KeyError(f"npc_info.head_icon_id is NULL for prototype "
                                   f"{quality_row['prototype']}")
                if int(npc_row["head_icon_id"]) == avatar:
                    return True
            return False
        if avatar_type == AVATAR_ANGEL:
            return any(int(a["angel_entry"]) == avatar for a in db.angels_of(conn, pid))
        return False

    # 5_2027 ChangeAvatarReq {avatar, avatar_type} -> {status, avatar, avatar_type}
    def change_avatar(session: Session, req):
        row = _row(session)
        avatar, avatar_type = int(req.avatar), int(req.avatar_type)
        res = registry.message_class("ChangeAvatarRes")(status=0)
        if row is None or not _avatar_allowed(int(row["id"]), avatar, avatar_type):
            log.warning("5_2027 head %d type %d refused (%d)", avatar, avatar_type, STATUS_AVATAR)
            res.status = STATUS_AVATAR
            fill_required(res)
            return res
        conn.execute("UPDATE players SET avatar = ?, avatar_type = ? WHERE id = ?",
                     (avatar, avatar_type, int(row["id"])))
        conn.commit()
        res.avatar, res.avatar_type = avatar, avatar_type
        log.info("player %d changed the head to %d (type %d)", int(row["id"]), avatar, avatar_type)
        fill_required(res)
        return res

    # 5_2029 ChangeNicknameReq {nickname} -> {status}. The client trims the
    # name, refuses an empty one and more than 6 characters itself, and on
    # status 0 sets the nickname and change_nickname = 1 locally
    # (ChangeNamePanel.lua:146-162, GruopInfoCtr.lua:125-130); neither is a
    # PLAYER_FIELDS name, so nothing else is pushed but the diamonds paid.
    def change_nickname(session: Session, req):
        row = _row(session)
        res = registry.message_class("ChangeNicknameRes")(status=0)
        if row is None:
            log.warning("5_2029 before any character exists")
            res.status = STATUS_NAME_EMPTY
            fill_required(res)
            return res
        pid, name = int(row["id"]), str(req.nickname).strip()
        # The first rename costs CHANGE_NAME_COST_FIRSTTIME, every later one
        # CHANGE_NAME_COST (ChangeNamePanel.lua:121-137), in diamonds.
        key = "CHANGE_NAME_COST" if int(row["change_nickname"]) else "CHANGE_NAME_COST_FIRSTTIME"
        cost = int(_variable(key))
        taken = conn.execute(
            "SELECT 1 FROM players WHERE nickname = ? AND id != ?", (name, pid)
        ).fetchone()
        why = None
        if not name:
            why = STATUS_NAME_EMPTY
        elif name == row["nickname"]:
            why = STATUS_NAME_SAME
        elif len(name) > NAME_MAX_CHARS:
            why = STATUS_NAME_LONG
        elif taken:
            why = STATUS_NAME_TAKEN
        elif int(row["diamond"]) < cost:
            why = STATUS_NO_DIAMOND
        if why is not None:
            log.warning("5_2029 rename of player %d to %r refused (%d)", pid, name, why)
            res.status = why
            fill_required(res)
            return res
        # One transaction: db.spend's commit carries the pending rename with
        # it, and a failure on either side rolls both back.
        try:
            conn.execute("UPDATE players SET nickname = ?, change_nickname = 1 WHERE id = ?",
                         (name, pid))
            if cost:
                db.spend(conn, pid, diamond=cost)
            else:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        if cost:
            notify.player_changed(registry, session, {
                "diamond": int(conn.execute(
                    "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()["diamond"]),
            })
        log.info("player %d renamed %r -> %r for %d diamonds", pid, row["nickname"], name, cost)
        fill_required(res)
        return res

    return {
        (5, 2005): query_myself,
        (5, 2027): change_avatar,
        (5, 2029): change_nickname,
        (5, 2169): avatar_list,
        (5, 2317): game_ready,
        (5, 2623): level_reporters,
        (5, 2801): push_messages,
        (5, 2943): bt_cards,
    }
