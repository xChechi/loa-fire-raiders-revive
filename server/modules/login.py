"""Login and session handlers: 194_2001, 3_2005, 3_2015, 3_2001, 3_2003, 3_2009.

Login settlements, in call order: checkin.record_login, level.roll_daily_counts,
arena.roll_day, angeltrial.roll_day, tourmaster.roll_season, magicgroup.roll_season,
spardaworld.settle_at_login, crusadeworld.settle_at_login.

The login rolls (tourmaster and magicgroup roll_season) are not wrapped in a
try/except: a config fault fails the login loud rather than skip a settlement.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime

from server import db
from server.config import Config
from server.modules import (
    activity, angeltrial, arena, checkin, crusadeworld, level, magicgroup, spardaworld,
    tourmaster,
)
from server.net.registry import Registry
from server.net.server import Handler, Session
from server.settings import Settings

log = logging.getLogger("loa.login")

STATUS_OK = 0
# LoginSocketData:loginReceiveHdr reads this value as "this account has no
# character yet" and answers with GameplayReq — but only if it ever sees it.
# It does not: on 21-10-2026 the emulator's own dump printed
# `"status" = 327682` for our LoginRes and the handler still took its
# `rs.status == 0` branch (docs/protocol.md, open question 1). Kept as the
# documented value of the status the server cannot deliver; not sent.
STATUS_NO_ROLE = 327682


def _tz_offset_seconds() -> int:
    offset = datetime.now().astimezone().utcoffset()
    return 0 if offset is None else int(offset.total_seconds())


def _variable(cfg: Config, key: str) -> str:
    """A variables.db value, or a failure that names the key.

    A silently empty kit is worse than a crash at creation time: the character
    would exist with no gold and no hero, and LineFrame:startFight refuses to
    start a stage with no hero on the field.
    """
    raw = cfg.variable(key)
    if raw is None or raw == "":
        raise KeyError(f"variables.{key} is missing from the client config")
    return raw


def _variable_int(cfg: Config, key: str) -> int:
    _variable(cfg, key)  # presence first, so a missing key names itself
    return cfg.variable_int(key, 0)


def starting_kit(cfg: Config) -> dict:
    """Everything a fresh character owns, from variables.db."""
    items: list[tuple[int, int]] = []
    for part in (p for p in _variable(cfg, "PLAYER_ITEMS_INIT").split(",") if p):
        entry, _, amount = part.partition("|")
        items.append((int(entry), int(amount or 1)))
    hero_entry = _variable_int(cfg, "HERO_FIRST_ENTRY")
    # The lowest hero_quality row, not hero_info.quality: hero 100000 reads
    # quality 0 there, and a quality with no hero_quality row crashes
    # ClientHero:getNpcProperty on the client.
    qualities = cfg.hero_qualities(hero_entry)
    if not qualities:
        raise KeyError(f"hero_quality has no row for hero {hero_entry}")
    return {
        "gold": _variable_int(cfg, "HERO_GOLD_INIT"),
        "diamond": _variable_int(cfg, "HERO_DIAMOND_INIT"),
        "energy": _variable_int(cfg, "ENERGY_INIT"),
        "max_energy": _variable_int(cfg, "ENERGY_MAX_INIT"),
        "hero_entry": hero_entry,
        "hero_quality": int(qualities[0]["quality"]),
        "items": items,
    }


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def srv_info(session: Session, req):
        log.info("server info asked for server_id=%r", req.server_id)
        # Live port from the Session, never settings.port: tests bind port 0 and
        # the fake client of Task 15 really dials this address.
        return registry.message_class("QuerySrvInfoRes")(
            district=1, addr=f"{settings.host}:{session.bound_port}"
        )

    def protocol(session: Session, req):
        # CONFIG_DEVELOP=1 makes the client ignore both halves; it only splits
        # on the colon, so the colon is the whole contract.
        return registry.message_class("ProtocolRes")(
            issue_required=f"{req.issue}:0"
        )

    def srv_state(session: Session, req):
        return registry.message_class("QuerySrvStateRes")(
            state=0, time_zone_offset=_tz_offset_seconds()
        )

    def _session_fields(cls_name: str, status: int, token: str):
        # Both Res carry the function blacklist; LoginSocketData reads it from
        # either (loginReceiveHdr :297-298, registerReceiveHdr :354-355).
        blacklist_cls = registry.message_class("ClientFunctionBlackList")
        return registry.message_class(cls_name)(
            status=status,
            token=token,
            session=random.randrange(1, 2**31),
            time_zone_offset=_tz_offset_seconds(),
            timestamp=int(time.time()),
            blacklist=[
                blacklist_cls(entry=entry, disabled=disabled)
                for entry, disabled in activity.blacklist_entries(cfg)
            ],
        )

    def _player_id(sent_username: str) -> int:
        # One player, one account: the name is settings.toml's, never the
        # client's. A client reconnecting after a server restart sends an empty
        # username, and with the name taken from the request that minted a
        # second, nameless character (seen live 21-10-2026).
        username = settings.username
        if sent_username != username:
            log.info("login as %r, serving the %r account", sent_username, username)
        row = db.find_player(conn, username)
        if row is not None:
            return int(row["id"])
        kit = starting_kit(cfg)
        player_id = db.create_player(
            conn, username, username, settings.guide_id,
            gold=kit["gold"], diamond=kit["diamond"],
            energy=kit["energy"], max_energy=kit["max_energy"],
        )
        db.grant_hero(
            conn, player_id, kit["hero_entry"], kit["hero_quality"], star=1, level=1
        )
        for entry, amount in kit["items"]:
            db.grant_item(conn, player_id, entry, amount)
        log.info(
            "created character %r as player id %d with hero %d, %d gold, %d diamonds",
            username, player_id, kit["hero_entry"], kit["gold"], kit["diamond"],
        )
        return player_id

    def _new_login(session: Session, player_id: int) -> None:
        # The client asks 5_2005 right after this Res (LoginSocketData.lua:
        # 300), so the login day and the stage counts are today's before
        # QueryMyselfRes is built.
        # A re-login on the same TCP session must push VIP and the activity
        # buttons again (vip.py keeps what it last sent here). Only these two
        # keys go: magic_state and others are per-connection state of their own.
        session.data.pop("vip_sent", None)
        session.data.pop("functions_sent", None)
        checkin.record_login(conn, cfg, player_id, date.today().isoformat())
        level.roll_daily_counts(conn, player_id)
        # Run 38b N-03: a hero banked past its bar before the N-01 fix is
        # settled before QueryMyselfRes lists it.
        db.settle_stored_hero_xp(conn, cfg, player_id)
        # The arena's 05:00 reset and 21:00 rank mail 1110 (O-W5-5); a no-op
        # for a player without an arena row.
        arena.roll_day(registry, cfg, conn, session, player_id, now_of())
        # The goddess trial's 05:00 reset and its rank mail 1160 (O-W8-4); a
        # no-op for a player without an angeltrials row.
        angeltrial.roll_day(conn, cfg, player_id, now_of())
        # The tournament's score-end qualification and master-end settlement
        # mails; a no-op for a player without a tournament row.
        tourmaster.roll_season(conn, cfg, player_id, now_of())
        # The peak edition's group and playoff mails (plan B2 Wave 11); a no-op
        # without a magic row or for a row never joined.
        magicgroup.roll_season(registry, conn, cfg, player_id, now_of())
        # The island mines' output mails 100280 (plan B2 Wave 12); a no-op
        # without a sparda row. It only settles, never rolls the bot snapshot.
        spardaworld.settle_at_login(registry, conn, cfg, player_id, now_of())
        # The crusade round's result and rank mails 101070/101090 and 101080
        # (plan B2 Wave 14); a no-op without a crusade row. It only settles,
        # never rolls a round or a match.
        crusadeworld.settle_at_login(registry, conn, cfg, player_id, now_of())

    def login(session: Session, req):
        # STATUS_NO_ROLE never reaches the client's gate, so the server creates
        # the character itself rather than wait for a 3_2003 that never comes.
        session.player_id = _player_id(req.username)
        _new_login(session, session.player_id)
        log.info("login ok, player id %d", session.player_id)
        return _session_fields("LoginRes", STATUS_OK, req.token)

    def gameplay(session: Session, req):
        session.player_id = _player_id(req.username)
        _new_login(session, session.player_id)
        return _session_fields("GameplayRes", STATUS_OK, req.token)

    def heartbeat(session: Session, req):
        return registry.message_class("HeartbeatRes")(
            status=STATUS_OK, time=int(time.time())
        )

    return {
        (194, 2001): srv_info,
        (3, 2005): protocol,
        (3, 2015): srv_state,
        (3, 2001): login,
        (3, 2003): gameplay,
        (3, 2009): heartbeat,
    }
