"""The login module over real sockets: srvinfo, protocol, state, login, create, beat.

Every server here binds 127.0.0.1 explicitly through bind_host (settings.host stays
the client-side address) and takes port 0, so assertions use the live server.port.
"""

import asyncio
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, find_player
from server.modules import login
from server.net.registry import Registry
from server.net.server import Server, Session
from server.settings import Settings
from tests.test_server_core import Client, _run_server, _stop

STOCK = Path(".stock")
BIND = "127.0.0.1"


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg():
    conf = Config.load(STOCK)
    yield conf
    conf.close()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(STOCK, tmp_path / "player.db", "127.0.0.1", bind=BIND,
                    port=0, username="stefan", guide_id=0)


def _login_body(reg: Registry, name: str, username: str = "stefan") -> bytes:
    return reg.message_class(name)(
        username=username, token="local", datetime=1,
        device="", IMEI="LOA-HOME-0001", args=["1"],
    ).SerializeToString()


def test_srvinfo_answers_host_and_port(reg, settings, cfg) -> None:
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)
        await c.send(194, 2001, bytes.fromhex("0a0131"))
        frame = await c.recv()
        res = reg.message_class("QuerySrvInfoRes")()
        res.ParseFromString(frame.body)
        assert res.district == 1
        assert res.addr == f"127.0.0.1:{port}"  # the live port, not settings.port
        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_protocol_res_carries_a_colon(reg, settings, cfg) -> None:
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)
        await c.send(3, 2005, bytes.fromhex("0a07312e302e302e35"))
        frame = await c.recv()
        res = reg.message_class("ProtocolRes")()
        res.ParseFromString(frame.body)
        assert res.issue_required == "1.0.0.5:0"
        assert len(res.issue_required.split(":")) == 2
        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_first_login_creates_the_player_and_answers_ok(reg, settings, cfg) -> None:
    """The client never acts on 327682, so the server creates the character.

    Verified on the emulator on 21-10-2026: the server answered
    LoginRes{status = 327682}, the client's own dump printed
    `"status" = 327682`, and `LoginSocketData:loginReceiveHdr` still took its
    `rs.status == 0` branch and sent 5_2005 instead of 3_2003. The body status
    does not reach that gate (docs/protocol.md, open question 1), so a first
    login that only says "no role" leaves the account with no character for
    ever.
    """
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)

        await c.send(3, 2001, _login_body(reg, "LoginReq"))
        frame = await c.recv()
        assert (frame.service, frame.cmd) == (3, 2002)
        res = reg.message_class("LoginRes")()
        res.ParseFromString(frame.body)
        assert res.status == login.STATUS_OK
        assert res.session > 0
        row = find_player(conn, "stefan")
        assert row is not None and row["nickname"] == "stefan"

        # a second login reuses that character, it does not create another
        await c.send(3, 2001, _login_body(reg, "LoginReq"))
        frame = await c.recv()
        res2 = reg.message_class("LoginRes")()
        res2.ParseFromString(frame.body)
        assert res2.status == login.STATUS_OK
        assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 1

        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_login_uses_the_settings_account_not_the_name_the_client_sent(
    reg, settings, cfg
) -> None:
    """One player, one account. Seen live on 21-10-2026: a client reconnecting
    after the server restarted sent LoginReq with an empty username, and the
    server created a second, nameless character for it."""
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)

        await c.send(3, 2001, _login_body(reg, "LoginReq", username=""))
        assert (await c.recv()).cmd == 2002
        await c.send(3, 2001, _login_body(reg, "LoginReq", username="someone-else"))
        assert (await c.recv()).cmd == 2002

        rows = conn.execute("SELECT username FROM players").fetchall()
        assert [r["username"] for r in rows] == ["stefan"]

        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_gameplay_req_is_still_answered_if_a_client_sends_it(
    reg, settings, cfg
) -> None:
    """3_2003 stays supported: it is the stock create-character message."""
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)

        await c.send(3, 2003, _login_body(reg, "GameplayReq"))
        frame = await c.recv()
        assert (frame.service, frame.cmd) == (3, 2004)
        res = reg.message_class("GameplayRes")()
        res.ParseFromString(frame.body)
        assert res.status == login.STATUS_OK
        assert res.timestamp > 0
        row = find_player(conn, "stefan")
        assert row is not None and row["nickname"] == "stefan"

        # and sending it again does not create a second character
        await c.send(3, 2003, _login_body(reg, "GameplayReq"))
        assert (await c.recv()).cmd == 2004
        assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 1

        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_srvinfo_on_first_socket_then_login_on_second(reg, settings, cfg) -> None:
    """Review Focus 3, with the real handlers: the client uses two sockets."""
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)

        ser = await Client.connect(port)
        await ser.send(194, 2001, bytes.fromhex("0a0131"))
        assert (await ser.recv()).cmd == 2002

        game = await Client.connect(port)
        await game.send(3, 2005, bytes.fromhex("0a07312e302e302e35"))
        assert (await game.recv()).cmd == 2006
        await game.send(3, 2015)
        assert (await game.recv()).cmd == 2016
        await game.send(3, 2001, _login_body(reg, "LoginReq"))
        assert (await game.recv()).cmd == 2002

        # the first socket is still open and still answering
        await ser.send(194, 2001, bytes.fromhex("0a0131"))
        assert (await ser.recv()).cmd == 2002

        await ser.close()
        await game.close()
        await _stop(task)

    asyncio.run(scenario())


def test_heartbeat_echoes_a_time(reg, settings, cfg) -> None:
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, login.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)
        body = reg.message_class("HeartbeatReq")(time=1).SerializeToString()
        await c.send(3, 2009, body)
        frame = await c.recv()
        assert (frame.service, frame.cmd) == (3, 2010)
        res = reg.message_class("HeartbeatRes")()
        res.ParseFromString(frame.body)
        assert res.status == 0
        assert res.time > 1_700_000_000
        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_a_fresh_character_gets_the_config_starting_kit(reg, settings) -> None:
    """variables.db, not invented numbers: HERO_GOLD_INIT 1280000,
    HERO_DIAMOND_INIT 18888, PLAYER_ITEMS_INIT 1100|3,1200|2,
    HERO_FIRST_ENTRY 100000 at its lowest hero_quality (10), ENERGY_INIT 60.
    LineFrame:startFight refuses to start a stage with no hero on the field,
    which is why the first hero is granted here and not by the gacha."""
    from server.config import Config
    from server.db import connect, find_player, heroes_of, items_of
    from server.modules import login

    cfg = Config.load(STOCK)
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg)
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)

    row = find_player(conn, "stefan")
    assert int(row["gold"]) == 1280000
    assert int(row["diamond"]) == 18888
    assert int(row["energy"]) == 60
    assert int(row["max_energy"]) == 60
    heroes = heroes_of(conn, int(row["id"]))
    assert [int(h["entry"]) for h in heroes] == [100000]
    assert int(heroes[0]["quality"]) == 10
    assert int(heroes[0]["star"]) == 1
    assert int(heroes[0]["level"]) == 1
    assert {int(i["entry"]): int(i["amount"]) for i in items_of(conn, int(row["id"]))} == {
        1100: 3, 1200: 2
    }
    cfg.close()


def test_logging_in_again_does_not_grant_the_kit_twice(reg, settings) -> None:
    from server.config import Config
    from server.db import connect, find_player, heroes_of, items_of
    from server.modules import login

    cfg = Config.load(STOCK)
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg)
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, args=["1"]
    )
    session = Session(writer=None, peer="t", bound_port=0)
    handlers[(3, 2001)](session, body)
    handlers[(3, 2001)](session, body)

    row = find_player(conn, "stefan")
    assert int(row["gold"]) == 1280000
    assert len(heroes_of(conn, int(row["id"]))) == 1
    assert len(items_of(conn, int(row["id"]))) == 2
    cfg.close()


def test_a_starting_kit_variable_the_config_lacks_fails_loudly(reg, settings) -> None:
    """A missing key must name itself, not grant nothing in silence: a
    character created with no gold and no hero looks like a working login and
    then cannot start a stage."""
    class WithoutGold(Config):
        def variable(self, key: str):
            return None if key == "HERO_GOLD_INIT" else super().variable(key)

    cfg = WithoutGold.load(STOCK)
    with pytest.raises(KeyError, match="HERO_GOLD_INIT"):
        login.starting_kit(cfg)
    cfg.close()


# Every IMPL/ANS Req of the Wave 1 inventory (plan 2026-11-24, tables A-I),
# except the achievements of table H, which E1 adds.
WAVE1_IDS = [
    (5, 2303), (5, 2305),
    (5, 2105), (5, 2163), (5, 2109), (5, 2111), (5, 2725), (5, 2107), (5, 2127),
    (5, 2139),
    (5, 2137), (5, 2131), (5, 2933), (5, 2037),
    (5, 2013), (5, 2145), (5, 2141), (5, 2147), (5, 2143), (5, 2129), (5, 2135),
    (5, 2643), (5, 2649),
    (5, 2015), (5, 2009), (5, 2023), (5, 2025), (5, 2585), (5, 2043),
    (5, 2223), (5, 2225), (5, 2227),
    (5, 2205), (5, 2207), (11, 2005), (11, 2009),
]


def test_build_handlers_covers_wave1_ids(reg, settings) -> None:
    from server.__main__ import build_handlers
    from server.modules import activity

    handlers = build_handlers(reg, settings)
    missing = [k for k in [*WAVE1_IDS, *activity.CLOSED_IDS] if k not in handlers]
    assert missing == []


def _login_once(reg, settings, cfg, cmd: int = 2001, name: str = "LoginReq"):
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg)
    body = reg.message_class(name)(
        username="stefan", token="local", datetime=1, args=["1"]
    )
    res = handlers[(3, cmd)](Session(writer=None, peer="t", bound_port=0), body)
    return conn, res


def test_login_records_login_day(reg, settings, cfg) -> None:
    from datetime import date

    conn, _ = _login_once(reg, settings, cfg)
    row = find_player(conn, "stefan")
    assert row["last_login_day"] == date.today().isoformat()
    assert int(row["login_days"]) == 1
    assert int(row["login_award"]) & 1 == 1  # day 1 claimable
    assert row["daily_day"] == date.today().isoformat()

    # a second login the same day counts nothing more
    login.handlers(reg, settings, conn, cfg)[(3, 2001)](
        Session(writer=None, peer="t", bound_port=0),
        reg.message_class("LoginReq")(username="stefan", token="local"),
    )
    assert int(find_player(conn, "stefan")["login_days"]) == 1


def test_gameplay_records_login_day(reg, settings, cfg) -> None:
    from datetime import date

    conn, _ = _login_once(reg, settings, cfg, 2003, "GameplayReq")
    assert find_player(conn, "stefan")["last_login_day"] == date.today().isoformat()


def test_login_res_carries_blacklist(reg, settings, cfg) -> None:
    from server.modules import activity

    expected = activity.blacklist_entries(cfg)
    for cmd, name in ((2001, "LoginReq"), (2003, "GameplayReq")):
        _, res = _login_once(reg, settings, cfg, cmd, name)
        assert [(b.entry, b.disabled) for b in res.blacklist] == expected
        assert 10410 not in {b.entry for b in res.blacklist}  # 7-day login visible
        res.SerializeToString()


def test_login_rolls_yesterdays_stage_counts(reg, settings, cfg) -> None:
    """QueryMyselfRes.levels must carry today's counts, so a levels row whose
    deadline has passed is reset at login, before the client asks 5_2005."""
    import time

    conn, _ = _login_once(reg, settings, cfg)
    pid = int(find_player(conn, "stefan")["id"])
    conn.execute(
        "INSERT INTO levels (player_id, level, star, count, reset_count, deadline)"
        " VALUES (?, 10000, 3, 5, 1, 1)", (pid,),
    )
    conn.commit()
    login.handlers(reg, settings, conn, cfg)[(3, 2001)](
        Session(writer=None, peer="t", bound_port=0),
        reg.message_class("LoginReq")(username="stefan", token="local"),
    )
    row = conn.execute(
        "SELECT count, reset_count, deadline FROM levels WHERE player_id = ?", (pid,)
    ).fetchone()
    assert (int(row["count"]), int(row["reset_count"])) == (0, 0)
    assert int(row["deadline"]) > int(time.time())


def test_login_settles_a_hero_banked_past_its_bar(reg, settings, cfg) -> None:
    """Run 38b N-03: the stored copy showed EXP 252287/252000 until the next
    xp grant; the login now settles the row before QueryMyselfRes."""
    from server import db

    conn, _ = _login_once(reg, settings, cfg)
    pid = int(find_player(conn, "stefan")["id"])
    cap = int(cfg.xp_for_level(1)["hero_max_level"])
    need = int(cfg.xp_for_level(cap)["hero_xp_for_next_level"])
    hid = db.grant_hero(conn, pid, 100010, 10, level=cap, xp=0)
    conn.execute("UPDATE heroes SET xp = ? WHERE id = ?", (need + 287, hid))
    conn.commit()
    login.handlers(reg, settings, conn, cfg)[(3, 2001)](
        Session(writer=None, peer="t", bound_port=0),
        reg.message_class("LoginReq")(username="stefan", token="local"),
    )
    row = conn.execute("SELECT level, xp FROM heroes WHERE id = ?", (hid,)).fetchone()
    assert (int(row["level"]), int(row["xp"])) == (cap, need - 1)


# Every IMPL/ANS Req of the Wave 2 inventory (plan 2026-11-25, tables A-F);
# the 5_2020/5_2022 pushes have no Req and are not handler keys.
WAVE2_IDS = [
    (5, 2121), (5, 2123), (5, 2103), (5, 2139), (5, 2119), (5, 2117), (5, 2125),
    (5, 2165),
    (5, 2323), (5, 2309),
    (5, 2201), (5, 2203), (5, 2337),
    (5, 2129),
    (5, 2213), (5, 2215), (5, 2217),
    (5, 2331), (5, 2333), (5, 2335),
    *[(8, cmd) for cmd in range(2501, 2528, 2)],
    (5, 2161), (5, 2565),
    (5, 2241), (5, 2243),
]


def test_build_handlers_covers_wave2_ids(reg, settings) -> None:
    from server.__main__ import build_handlers

    assert len([k for k in WAVE2_IDS if k[0] == 8]) == 14
    handlers = build_handlers(reg, settings)
    assert [k for k in WAVE2_IDS if k not in handlers] == []


def _merchant_world(reg, settings, cfg, mystery_energy: int):
    """A level-16 player one stage entry (6 energy) short of
    max_appeared_cost 600, so the merchant must appear (O-W2-11)."""
    from server.db import create_player
    from server.modules import level

    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=0)
    conn.execute(
        "UPDATE players SET level = 16, mystery_energy = ? WHERE id = ?",
        (mystery_energy, pid),
    )
    conn.commit()
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, level.handlers(reg, settings, conn, cfg), session


def _merchant_pushes(session) -> list:
    return [m for s, c, m in session.outbox if (s, c) == (5, 2020)]


def test_stage_entry_feeds_the_merchant_roll(reg, settings, cfg) -> None:
    conn, pid, handlers, session = _merchant_world(reg, settings, cfg, 594)
    res = handlers[(5, 2201)](session, reg.message_class("LevelIntoReq")(level=10000))
    assert res.flag == 0
    pushes = _merchant_pushes(session)
    assert len(pushes) == 1 and pushes[0].store.store == 2 and pushes[0].onEnergyCost
    row = find_player(conn, "stefan")
    assert int(row["energy_use"]) == 6
    assert int(row["mystery_energy"]) == 0
    assert int(row["mystery_shown"]) == 1


def test_stage_sweep_feeds_the_merchant_roll(reg, settings, cfg) -> None:
    from server.db import upsert_level

    conn, pid, handlers, session = _merchant_world(reg, settings, cfg, 594)
    upsert_level(conn, pid, 10000, star=3, count_delta=1)
    res = handlers[(5, 2205)](
        session, reg.message_class("LevelCleanReq")(level=10000, times=1)
    )
    assert res.flag == 0
    assert len(_merchant_pushes(session)) == 1
    assert int(find_player(conn, "stefan")["energy_use"]) == 6


def test_query_myself_tells_an_expired_merchant_to_leave(reg, settings, cfg) -> None:
    import time

    from server.modules import player

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    handlers = player.handlers(reg, settings, conn, cfg)
    req = reg.message_class("QueryMyselfReq")()
    handlers[(5, 2005)](session, req)
    assert [(s, c) for s, c, _m in session.outbox if (s, c) == (5, 2022)] == []

    conn.execute(
        "UPDATE players SET mystery_appear = ?, mystery_stay = 3600 WHERE id = ?",
        (int(time.time()) - 3601, pid),
    )
    conn.commit()
    handlers[(5, 2005)](session, req)
    gone = [m for s, c, m in session.outbox if (s, c) == (5, 2022)]
    assert len(gone) == 1 and gone[0].store == 2


def test_a_sent_away_merchant_leaves_once_not_at_every_login(reg, settings, cfg) -> None:
    """Run 13 row 1: after 5_2589 every later login logged "merchant of store 7
    left" and queued 5_2022 {7} again. The leave notice fires once."""
    import time

    from server.modules import mystery, player

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    conn.execute(
        "UPDATE players SET level = 19, legends_appear = ?, legends_stay = 3600 WHERE id = ?",
        (int(time.time()) - 100, pid),
    )
    conn.commit()
    mystery.send_away(conn, pid, time.time())
    handlers = player.handlers(reg, settings, conn, cfg)
    req = reg.message_class("QueryMyselfReq")()
    for _ in range(3):
        handlers[(5, 2005)](session, req)
    gone = [m.store for s, c, m in session.outbox if (s, c) == (5, 2022)]
    assert gone == [7]


def test_login_during_a_stay_resends_5_2020_for_both_merchants(reg, settings, cfg) -> None:
    """Run 14: the client holds a stay only in g_roleData.legends/mystery
    Stay/AppearTime, set from 5_2020 alone (RPGGame.lua:870-872, 901-903,
    MysteryUI.lua:272); a relaunch zeroes them and the Divine Shop loops. A
    login during a stay re-sends 5_2020 with onEnergyCost false."""
    import random
    import time

    from server.modules import mystery, player

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    conn.execute("UPDATE players SET level = 19 WHERE id = ?", (pid,))
    conn.commit()
    always = random.Random(0)
    always.random = lambda: 0.0
    at = int(time.time()) - 60
    assert mystery.on_energy_spent(conn, cfg, reg, session, pid, 600, rng=always, now=at)
    stone = int(find_player(conn, "stefan")["legends_item"])
    session.outbox.clear()
    handlers = player.handlers(reg, settings, conn, cfg)
    handlers[(5, 2005)](session, reg.message_class("QueryMyselfReq")())
    shown = {m.store.store: m for s, c, m in session.outbox if (s, c) == (5, 2020)}
    assert set(shown) == {2, 7}
    for store in (2, 7):
        assert (shown[store].store.lastappear, shown[store].store.stay_time) == (at, 3600)
        assert shown[store].onEnergyCost is False
        assert len(shown[store].store.merchandise) == int(cfg.store(store)["merchandise_amount"])
    assert shown[7].store.item == stone and shown[7].store.currency_refresh is True
    assert not shown[2].store.HasField("item")
    assert [m for s, c, m in session.outbox if (s, c) == (5, 2022)] == []


def _legacy_stay(conn, pid, vip_level: int, diamond: int) -> int:
    """A pre-Wave-19 free stay (O-W21-3): stay 0, appear > 0, bought 0."""
    import time

    from server.modules import vip

    appear = int(time.time()) - 86400
    conn.execute(
        "UPDATE players SET vip = ?, vip_xp = ?, diamond = ?, mystery_appear = ?,"
        " mystery_stay = 0, mystery_bought = 0 WHERE id = ?",
        (vip_level, vip.VIP_EXP[vip_level - 1], diamond, appear, pid),
    )
    conn.commit()
    return appear


def test_login_converts_a_legacy_free_stay_without_charge(reg, settings, cfg) -> None:
    """REQ-generic-5 (TODO Open Wave 21 "Cost 6880"): the Purchase panel
    prints store_info(2).buy_cost from the client's table, so a legacy free
    stay is marked bought at login, free of charge, and 5_2020 {store 2,
    stay_time 0} goes out as after the free 5_2133."""
    from server.modules import player

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    appear = _legacy_stay(conn, pid, 14, diamond=100)
    session.outbox.clear()
    player.handlers(reg, settings, conn, cfg)[(5, 2005)](
        session, reg.message_class("QueryMyselfReq")())
    row = find_player(conn, "stefan")
    assert int(row["mystery_bought"]) == 1
    assert int(row["diamond"]) == 100
    assert (int(row["mystery_appear"]), int(row["mystery_stay"])) == (appear, 0)
    shown = [m for s, c, m in session.outbox if (s, c) == (5, 2020) and m.store.store == 2]
    assert len(shown) == 1
    assert (shown[0].store.lastappear, shown[0].store.stay_time) == (appear, 0)
    assert len(shown[0].store.merchandise) == int(cfg.store(2)["merchandise_amount"])


def test_login_leaves_a_legacy_stay_below_vip14_alone(reg, settings, cfg) -> None:
    from server.modules import player

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    _legacy_stay(conn, pid, 13, diamond=100)
    player.handlers(reg, settings, conn, cfg)[(5, 2005)](
        session, reg.message_class("QueryMyselfReq")())
    assert int(find_player(conn, "stefan")["mystery_bought"]) == 0


def test_login_after_the_stay_resends_no_5_2020(reg, settings, cfg) -> None:
    import random
    import time

    from server.modules import mystery, player

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    conn.execute("UPDATE players SET level = 19 WHERE id = ?", (pid,))
    conn.commit()
    always = random.Random(0)
    always.random = lambda: 0.0
    assert mystery.on_energy_spent(
        conn, cfg, reg, session, pid, 600, rng=always, now=int(time.time()) - 3601
    )
    session.outbox.clear()
    player.handlers(reg, settings, conn, cfg)[(5, 2005)](
        session, reg.message_class("QueryMyselfReq")()
    )
    assert [c for s, c, m in session.outbox if s == 5 and c in (2020, 2022)] == [2022, 2022]


def test_a_timed_store2_stay_of_a_player_now_vip14_is_not_told_to_leave(reg, settings, cfg) -> None:
    """VIP >= vip_buy_level 14 and bought (O-W19-2) has store 2 permanently
    (FunctionType.lua:1184-1193), so an old timed stay that ran out is no
    leave: no 5_2022 {2} at login, the stay is kept, and 5_2129 still opens it
    with its lastappear."""
    import time

    from server.modules import player, shop

    conn, pid, _h, session = _merchant_world(reg, settings, cfg, 0)
    appeared = int(time.time()) - 7200
    conn.execute(
        "UPDATE players SET vip = 14, mystery_bought = 1, mystery_appear = ?,"
        " mystery_stay = 3600 WHERE id = ?",
        (appeared, pid),
    )
    conn.commit()
    handlers = player.handlers(reg, settings, conn, cfg)
    req = reg.message_class("QueryMyselfReq")()
    handlers[(5, 2005)](session, req)
    handlers[(5, 2005)](session, req)
    assert [m.store for s, c, m in session.outbox if (s, c) == (5, 2022)] == []
    row = find_player(conn, "stefan")
    assert (int(row["mystery_appear"]), int(row["mystery_stay"])) == (appeared, 3600)
    res = shop.handlers(reg, settings, conn, cfg)[(5, 2129)](
        session, reg.message_class("QueryOrRefreshStoreInfoReq")(type=2, op=1)
    )
    assert res.status == 0
    assert (res.store.lastappear, res.store.stay_time) == (appeared, 0)


def test_login_hero_payload_carries_the_rune_stats(reg, settings, cfg) -> None:
    """QueryMyselfRes.heroes is what the client fights and shows with until a
    notify says otherwise, so a levelled rune's stats must be in it."""
    from server.db import create_player, grant_hero, heroes_of
    from server.modules import hero, player

    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, 10, star=1, level=30)
    row = find_player(conn, "stefan")
    plain = player.build_query_myself_res(reg, cfg, conn, row).heroes[0]
    conn.execute(
        "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, 1, 2, 7)",
        (pid, 100000),
    )
    # A confirmed constellation (Wave 3): only a build with conn carries it.
    conn.execute(
        "INSERT INTO hero_develop (player_id, hero, constellation, p0, p1, p2, p3)"
        " VALUES (?, ?, 2, 4, 6, 40, 2)", (pid, 100000),
    )
    conn.commit()
    sent = player.build_query_myself_res(reg, cfg, conn, row).heroes[0]
    hero_row = heroes_of(conn, pid)[0]
    expected = hero.build_client_hero_with_runes(
        reg, cfg, hero_row, hero.runes_of(conn, hero_row), conn=conn
    )
    assert expected.unit != hero.build_client_hero_with_runes(
        reg, cfg, hero_row, hero.runes_of(conn, hero_row)
    ).unit
    assert [(r.idx, r.level, r.rune_val) for r in sent.runes][1] == (1, 2, 7)
    assert sent.unit == expected.unit
    assert sent.unit != plain.unit
    assert sent.base_unit == plain.base_unit


# Every IMPL/ANS Req of the Wave 3 Phase B inventory (plan 2026-11-26,
# "Req inventory"); 5_2201/5_2203 on type-13 stages ride level.py's keys.
WAVE3_IDS = [
    (5, 2571), (5, 2573), (5, 2575), (5, 2577), (5, 2597), (5, 2671),
    (5, 2701), (5, 2703), (5, 2705),
    (5, 2727), (5, 2729), (5, 2731),
    (5, 2909), (5, 2911), (5, 2913),
    (5, 2621), (5, 2733), (5, 2735), (5, 2737), (5, 2739), (5, 2805),
    (5, 2811), (5, 2813), (5, 2815),
    (5, 2695),
    *[(5, cmd) for cmd in (2517, 2519, 2521, 2523, 2525, 2527, 2529, 2531, 2543,
                           2547, 2551, 2563)],
    *[(5, cmd) for cmd in (2533, 2535, 2537, 2539, 2541, 2545, 2549, 2553, 2555)],
    (5, 2779), (5, 2781), (5, 2783), (5, 2785), (5, 2803),
]


def test_build_handlers_covers_wave3_ids(reg, settings) -> None:
    from server.__main__ import build_handlers

    assert len(WAVE3_IDS) == len(set(WAVE3_IDS)) == 51
    handlers = build_handlers(reg, settings)
    assert [k for k in WAVE3_IDS if k not in handlers] == []


# Every IMPL/ANS Req of the Wave 4 inventory (plan 2026-11-27, "Req
# inventory"): A7, then B1-B10.
WAVE4_IDS = [
    (5, 2027), (5, 2029), (5, 2169),
    (5, 2883),
    *[(5, cmd) for cmd in (2861, 2863, 2865, 2867, 2869, 2873, 2875, 2877, 2879, 2881)],
    *[(5, cmd) for cmd in (2673, 2675, 2677, 2679, 2681, 2683, 2685, 2687, 2689, 2691,
                           2693)],
    (5, 2641),
    (5, 2769), (5, 2771), (5, 2773), (5, 2775),
    (5, 2823), (5, 2825),
    *[(5, cmd) for cmd in (2827, 2829, 2831, 2833, 2837, 2839, 2843, 2847, 2849,
                           2835, 2845)],
    (5, 2841),
    (5, 2887), (5, 2889), (5, 2891), (5, 2893),
    (5, 2939), (5, 2941),
]


def test_build_handlers_covers_wave4_ids(reg, settings) -> None:
    """The plan counts 222 ids, all registered. A7 had left 5_2169 out
    (commit 9b409b4); run 15 opened the avatar panel twice on an empty
    QueryAvatarListRes with 0 Lua errors, so it is answered empty now.
    Wave 5 C1 moved the total to 282; run 17's three unanswered ids
    (5_2435 in guild, 150_2059 and 5_2619 in activity) to 285; run 18's
    5_2613 (activity) to 286; run 19's 5_2611 (activity) to 287; Wave 6 B1
    moved 5_2611, 5_2613 and 5_2619 out of activity (friends, wired in C1),
    284; Wave 6 B2's 11_2001 and 11_2019 (chat) to 286; Wave 6 B3's 5_2513
    spar (arena) to 287; Wave 6 B4 moves 5_2435 from guild to picnic
    (registered in C1): 286; Wave 6 C1 registers friends (8), picnic (6) and
    mercenary (5) and answers 150_2071 (otherplayer) and 211_2257
    (fightreport): 286 + 19 + 2 = 307; Wave 7 B1's 5_2699 and 5_2817 (guild) to 309;
    Wave 8 C1 moves 5_2581 and 5_2583 from activity to carnival: 309;
    Wave 9 C1 moves 151_2041 from player to tourpoint and registers 16
    tournament ids: 325; Wave 11 C1 moves 153_2001 from player to
    magicgroup and registers 9 peak ids: 334; Wave 12 C1 registers 18
    island-war ids: 352; Wave 13 C1 registers 9 island-war ids: 361; Wave 14
    C1 registers 17 crusade ids: 378; Wave 17 registers 134_2001 (clientlog): 379;
    Wave 19 registers 5_2133 (mystery): 380."""
    from server.__main__ import build_handlers

    assert len(WAVE4_IDS) == len(set(WAVE4_IDS)) == 50
    handlers = build_handlers(reg, settings)
    assert [k for k in WAVE4_IDS if k not in handlers] == []
    assert len(handlers) == 380


# Every id the five finished Wave 5 modules register (plan 2026-11-30, C1),
# read from their handlers() dicts: A6 fightreport, B1 arena, B2 toparena,
# B3 guild, B4 gve, B5 otherplayer.
WAVE5_IDS = {
    "fightreport": [(211, 2251), (211, 2263), (211, 2257)],  # 211_2257: W6 C1
    "arena": [(7, cmd) for cmd in (3001, 3003, 3005, 3007, 3009, 3011, 3013, 3015,
                                   3017, 3019, 3023, 3025)] + [(5, 2513)],  # 5_2513: W6 B3
    "toparena": [(7, cmd) for cmd in range(3029, 3050, 2)],
    "guild": [(5, cmd) for cmd in (2401, 2403, 2405, 2407, 2409, 2411, 2413, 2415,
                                   2417, 2419, 2421, 2423, 2425, 2427, 2429,
                                   2461, 2463, 2471, 2475,
                                   2699, 2817)],  # 2435 moved to picnic (W6 B4); 2699, 2817: W7 B1
    "otherplayer": [(5, 2033), (5, 2077), (5, 2465), (5, 2591), (5, 2745),
                    (150, 2071)],  # 150_2071: W6 C1
    "gve": [(5, 2639), *[(5, cmd) for cmd in range(2651, 2670, 2)]],
}


def test_build_handlers_covers_wave5_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers

    ids = [k for keys in WAVE5_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 65
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE5_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
    # No Wave 5 key overwrites an earlier one: 222 + 65 distinct keys (61,
    # plus Wave 6 B3's 5_2513, minus 5_2435 moved to picnic by Wave 6 B4,
    # plus Wave 6 C1's 211_2257 and 150_2071, plus Wave 7 B1's 5_2699 and
    # 5_2817 (guild)), plus activity's 150_2059
    # (run 17); its 5_2619, 5_2613 and 5_2611 moved to friends (Wave 6 B1);
    # Wave 6 B2's 11_2001 and 11_2019 (chat); and the 19 keys of the three
    # Wave 6 modules (WAVE6_IDS); Wave 8 C1 moves 5_2581 and 5_2583 out of
    # the 222 (activity) into carnival (WAVE8_IDS); Wave 9 C1 moves 151_2041
    # out of the 222 (player) into tourpoint and registers 16 tournament ids
    # (WAVE9_IDS); Wave 11 C1 moves 153_2001 out of the 222 (player) into
    # magicgroup and registers 9 peak ids (WAVE11_IDS); Wave 12 C1 registers
    # 18 island-war ids (WAVE12_IDS); Wave 13 C1 registers 9 island-war ids
    # (WAVE13_IDS); Wave 14 C1 registers 17 crusade ids (WAVE14_IDS); Wave 17 registers 134_2001 (clientlog);
    # Wave 19 registers 5_2133 (mystery).
    assert (
        len(handlers)
        == 222 - 2 + 65 + 1 + 2 + 19 + 2 - 1 + 17 - 1 + 10 + 18 + 9 + 17 + 1
        + 1  # 5_2133 (mystery, Wave 19)
        == 380
    )


# Every id the three new Wave 6 modules register (plan 2026-11-30, C1): B1
# friends (5_2611, 5_2613 and 5_2619 moved from activity), B4 picnic (5_2435
# moved from guild), B5 mercenary. Chat (B2) and spar (B3, arena) extend
# modules registered already.
WAVE6_IDS = {
    "friends": [(5, cmd) for cmd in (2605, 2607, 2609, 2611, 2613, 2615, 2617, 2619)],
    "picnic": [(5, cmd) for cmd in (2435, 2437, 2439, 2441, 2445, 2601)],
    "mercenary": [(5, cmd) for cmd in (2339, 2341, 2343, 2347, 2433)],
}


def test_build_handlers_covers_wave6_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers
    from server.modules import activity, guild

    ids = [k for keys in WAVE6_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 19
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE6_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
    # The moved ids answer from their new modules only.
    for key in [(5, 2611), (5, 2613), (5, 2619)]:
        assert key not in activity.handlers(reg, settings, conn, cfg)
        assert handlers[key].__module__ == "server.modules.friends"
    assert (5, 2435) not in guild.handlers(reg, settings, conn, cfg)
    assert handlers[(5, 2435)].__module__ == "server.modules.picnic"
    assert reg.name_for(5, 2601) == "PicnicInviteeListReq"
    assert reg.name_for(5, 2605) == "FriendAddReq"
    assert reg.name_for(5, 2607) == "FriendDelReq"
    # 307 after Wave 6 C1; Wave 7 B1's 5_2699 and 5_2817 (guild) to 309;
    # Wave 8 C1 moves 5_2581 and 5_2583 from activity to carnival: 309;
    # Wave 9 C1 moves 151_2041 from player to tourpoint and registers 16
    # tournament ids: 325; Wave 11 C1 moves 153_2001 from player to
    # magicgroup and registers 9 peak ids: 334; Wave 12 C1 registers 18
    # island-war ids: 352; Wave 13 C1 registers 9 island-war ids: 361; Wave 14
    # C1 registers 17 crusade ids: 378; Wave 17 registers 134_2001: 379;
    # Wave 19 registers 5_2133: 380.
    assert len(handlers) == 380


# Every id the new Wave 8 module registers (plan 2026-12-01, C1): B1 carnival,
# both ids moved from activity.CLOSED_IDS.
WAVE8_IDS = {"carnival": [(5, 2581), (5, 2583)]}


def test_build_handlers_covers_wave8_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers
    from server.modules import activity

    ids = [k for keys in WAVE8_IDS.values() for k in keys]
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE8_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
    closed = activity.handlers(reg, settings, conn, cfg)
    for key in ids:
        assert key not in closed
        assert handlers[key].__module__ == "server.modules.carnival"
    assert len(handlers) == 380


# Every id the three Wave 9 tournament modules register (plan 2026-12-02,
# C1): B1 tourpoint (151_2041 moved from player), B2 tourmaster, B3 tourboard.
WAVE9_IDS = {
    "tourpoint": [(151, 2001), (151, 2003), (151, 2005), (151, 2009), (151, 2013),
                  (151, 2015), (151, 2041)],
    "tourmaster": [(151, 2029), (151, 2035), (151, 2011), (151, 2017), (151, 2021)],
    "tourboard": [(151, 2019), (151, 2025), (151, 2031), (151, 2033), (151, 2037)],
}


def test_build_handlers_covers_wave9_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers
    from server.modules import player

    ids = [k for keys in WAVE9_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 17
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE9_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}"
    assert (151, 2041) not in player.handlers(reg, settings, conn, cfg)
    assert handlers[(151, 2041)].__module__ == "server.modules.tourpoint"
    assert len(handlers) == 380


# Every id the three Wave 11 peak PvP modules register (plan 2026-12-03, C1):
# B1 magicgroup (153_2001 moved from player), B2 magicko, B3 magicmorale.
WAVE11_IDS = {
    "magicgroup": [(153, 2001), (153, 2003), (153, 2005), (153, 2011), (153, 2013)],
    "magicko": [(153, 2015), (153, 2017), (153, 2019)],
    "magicmorale": [(153, 2021), (153, 2023)],
}


def test_build_handlers_covers_wave11_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers
    from server.modules import player

    ids = [k for keys in WAVE11_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 10
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE11_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}"
    assert (153, 2001) not in player.handlers(reg, settings, conn, cfg)
    assert handlers[(153, 2001)].__module__ == "server.modules.magicgroup"
    assert len(handlers) == 380


# Every id the four Wave 12 island-war modules register (plan 2026-12-03, C1):
# B1 spardaworld, B2 spardamine, B3 spardadefence, B4 spardafight.
WAVE12_IDS = {
    "spardaworld": [(150, 2001), (150, 2005), (150, 2035), (150, 2011)],
    "spardamine": [(150, 2009), (150, 2015), (150, 2029), (150, 2057), (150, 2067),
                   (150, 2075)],
    "spardadefence": [(150, 2013), (150, 2019), (150, 2031)],
    "spardafight": [(150, 2017), (150, 2021), (150, 2023), (150, 2025), (150, 2027)],
}


def test_build_handlers_covers_wave12_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers

    ids = [k for keys in WAVE12_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 18
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE12_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}"
    assert len(handlers) == 380


# Every id the three Wave 13 island-war modules register (plan 2026-12-04, C1):
# B1 spardaevent, B2 spardaboss, B3 spardarank.
WAVE13_IDS = {
    "spardaevent": [(150, 2037), (150, 2039)],
    "spardaboss": [(150, 2043), (150, 2045), (150, 2047), (150, 2049), (150, 2051)],
    "spardarank": [(150, 2053), (150, 2055)],
}


def test_build_handlers_covers_wave13_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers

    ids = [k for keys in WAVE13_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 9
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE13_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}"
    assert len(handlers) == 380


# Every id the five Wave 14 crusade modules register (plan 2026-12-07, C1):
# B1 crusadeworld, B2 crusadeteam, B3 crusadefight, B4 crusadetrain, B5
# crusaderank.
WAVE14_IDS = {
    "crusadeworld": [(152, 2001), (152, 2003), (152, 2005), (152, 2007), (152, 2025),
                     (152, 2027)],
    "crusadeteam": [(152, 2019), (152, 2021), (152, 2023)],
    "crusadefight": [(152, 2017), (152, 2029), (152, 2031), (152, 2045)],
    "crusadetrain": [(152, 2011), (152, 2037)],
    "crusaderank": [(152, 2009), (152, 2013)],
}


def test_build_handlers_covers_wave14_ids(reg, settings, cfg) -> None:
    import importlib

    from server.__main__ import build_handlers

    ids = [k for keys in WAVE14_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 17
    handlers = build_handlers(reg, settings)
    assert [k for k in ids if k not in handlers] == []
    conn = connect(settings.db_path)
    for name, keys in WAVE14_IDS.items():
        module = importlib.import_module(f"server.modules.{name}")
        assert sorted(module.handlers(reg, settings, conn, cfg)) == sorted(keys), name
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}"
    assert (
        len(handlers)
        == 361 + len(ids) + 1  # + 134_2001 (clientlog, Wave 17)
        + 1  # 5_2133 (mystery, Wave 19)
        == 380
    )


def test_build_handlers_registers_the_client_error_upload(reg, settings) -> None:
    """Wave 17 B7: 134_2001 BugReportReq goes to clientlog (O-W17-11)."""
    from server.__main__ import build_handlers

    handlers = build_handlers(reg, settings)
    assert handlers[(134, 2001)].__module__ == "server.modules.clientlog"


WAVE18_IDS = {
    "vip": [(5, 2559), (5, 2561), (5, 2915)],
    "openfund": [(5, 2645), (5, 2647)],
    "moneycat": [(5, 2807), (5, 2809)],
    "flipcards": [(5, 2895), (5, 2897), (5, 2899)],
}


def test_build_handlers_routes_wave18_ids(reg, settings) -> None:
    """Wave 18 C1: the ten ids leave activity's closed set for their modules;
    the count stays 379 because each id was already routed (to "closed");
    Wave 19 registers 5_2133 (mystery): 380."""
    from server.__main__ import build_handlers

    ids = [k for keys in WAVE18_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 10
    handlers = build_handlers(reg, settings)
    for name, keys in WAVE18_IDS.items():
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}", key
    assert len(handlers) == 380


def test_build_handlers_routes_5_2133_to_mystery(reg, settings) -> None:
    """Wave 19 C1: 5_2133 BuyStoreReq (keep the merchant, O-W19-2) goes to
    mystery; before Wave 19 it was unregistered."""
    from server.__main__ import build_handlers

    handlers = build_handlers(reg, settings)
    assert reg.name_for(5, 2133) == "BuyStoreReq"
    assert handlers[(5, 2133)].__module__ == "server.modules.mystery"
    assert len(handlers) == 380


WAVE20_IDS = {
    "turntable": [(5, 2819), (5, 2821), (5, 2947), (5, 2949)],
    "cardmaster": [(5, 2749), (5, 2751), (5, 2753), (5, 2755)],
    "wonderful": [(5, 2319), (5, 2321), (5, 2595)],
    "firstrecharge": [(5, 2329)],
    "giftcode": [(5, 2037)],
}


def test_build_handlers_routes_wave20_ids(reg, settings, cfg) -> None:
    """Wave 20 C1: the 13 ids leave activity's closed set for their modules;
    the count stays 380 because each id was already routed (to "closed")."""
    from server.__main__ import build_handlers
    from server.modules import activity

    ids = [k for keys in WAVE20_IDS.values() for k in keys]
    assert len(ids) == len(set(ids)) == 13
    handlers = build_handlers(reg, settings)
    for name, keys in WAVE20_IDS.items():
        for key in keys:
            assert handlers[key].__module__ == f"server.modules.{name}", key
    conn = connect(settings.db_path)
    try:
        assert set(ids).isdisjoint(activity.handlers(reg, settings, conn, cfg))
    finally:
        conn.close()
    assert len(handlers) == 380


@pytest.mark.parametrize("cmd", [2001, 2003])
def test_login_drops_the_stale_vip_and_button_references(reg, settings, cfg, cmd) -> None:
    """A re-login on the same TCP session must push VIP and the activity
    buttons again: vip_sent / functions_sent go, other per-connection keys stay."""
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg)
    name = "LoginReq" if cmd == 2001 else "GameplayReq"
    body = reg.message_class(name)()
    body.ParseFromString(_login_body(reg, name))
    session = Session(writer=None, peer="t", bound_port=0)
    session.data.update(vip_sent=(3, 1), functions_sent=(1,), magic_state=2)
    handlers[(3, cmd)](session, body)
    assert "vip_sent" not in session.data
    assert "functions_sent" not in session.data
    assert session.data["magic_state"] == 2


def test_login_mails_a_finished_round(reg, settings, cfg) -> None:
    import json
    from datetime import datetime

    from server.modules import crusade

    clock = [datetime(2026, 12, 10, 10, 0).timestamp()]    # Thu of the round of 07-12
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])
    # Without a crusade row the settlement is a no-op and makes none.
    assert conn.execute("SELECT 1 FROM crusade WHERE player_id = ?", (pid,)).fetchone() is None
    battle = crusade.new_battle(cfg, 10)
    battle["points"]["1"]["score"] = 916                    # guild_point > 0: a win
    conn.execute(
        "INSERT INTO crusade (player_id, round, matched, joined, number, seed, enemy, battle,"
        " exploit) VALUES (?, '2026-12-07', 1, 1, 1, 7, ?, ?, 31)",
        (pid, json.dumps({"id": crusade.ENEMY_GUILD_ID, "name": "bot1", "members": []}),
         json.dumps(battle)),
    )
    conn.commit()

    def mails(entry):
        return conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = ?",
                            (pid, entry)).fetchone()[0]

    clock[0] = datetime(2026, 12, 14, 10, 0).timestamp()    # Mon 14-12 10:00
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert mails(crusade.MAIL_WIN) == 1
    assert mails(crusade.MAIL_RANK) == 1
    assert mails(crusade.MAIL_LOSS) == 0


def test_login_pays_the_bank_and_mails_yesterdays_ranks(reg, settings, cfg) -> None:
    from datetime import datetime

    from server.modules import sparda

    clock = [datetime(2026, 12, 8, 10, 0).timestamp()]     # Tue, season 2026-12-07
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])
    sparda.load(reg, conn, cfg, pid, clock[0])        # the season snapshot (S2)
    conn.execute("UPDATE sparda SET exploit = 500, merit_day = ?, merit_today = 70"
                 " WHERE player_id = ?", ("2026-12-08", pid))
    conn.commit()

    clock[0] = datetime(2026, 12, 9, 6, 0).timestamp()      # Wed after 05:00
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)

    def mails(entry):
        return conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = ?",
                            (pid, entry)).fetchone()[0]

    r = conn.execute("SELECT nobility_level, nobility_exp FROM players WHERE id = ?",
                     (pid,)).fetchone()
    assert (int(r["nobility_level"]), int(r["nobility_exp"])) == (1, 200)
    assert mails(sparda.MAIL_RANK_PLAYER) == 1
    assert mails(sparda.MAIL_RANK_GUILD) == 1


def test_login_settles_a_due_island_mine(reg, settings, cfg) -> None:
    from datetime import datetime

    from server.modules import sparda

    start = datetime(2026, 12, 8, 10, 0).timestamp()
    clock = [start + 4 * 3600]      # the 3 h mine ended an hour ago
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])
    conn.execute("INSERT INTO sparda (player_id) VALUES (?)", (pid,))
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, start)
    conn.commit()

    def mine_mails():
        return conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = ?",
                            (pid, sparda.MAIL_MINE)).fetchone()[0]

    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert mine_mails() == 1
    assert sparda.own_mines(conn, pid) == []
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert mine_mails() == 1


def test_login_rolls_the_peak_edition(reg, settings, cfg, monkeypatch) -> None:
    from datetime import datetime

    from server.modules import magicgroup

    clock = [datetime(2026, 12, 5, 18, 5).timestamp()]
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    # Without a magic row the real roll is a no-op and makes none.
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])
    assert conn.execute(
        "SELECT 1 FROM magic WHERE player_id = ?", (pid,)).fetchone() is None

    calls = []

    def spy(registry, c, conf, player_id, now):
        calls.append((registry, c, conf, player_id, now))
        return 0

    monkeypatch.setattr(magicgroup, "roll_season", spy)
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert calls == [(reg, conn, cfg, pid, clock[0])]

    # A config fault fails loud, as tourmaster.roll_season does.
    def boom(*a):
        raise KeyError("magic config")

    monkeypatch.setattr(magicgroup, "roll_season", boom)
    with pytest.raises(KeyError):
        handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)


def test_login_rolls_the_tournament_season(reg, settings, cfg) -> None:
    from datetime import datetime

    from server.modules import tournament

    # Thursday 03-12-2026: the score phase ends at 22:00 (plan B2 Wave 9).
    clock = [datetime(2026, 12, 3, 12, 0).timestamp()]
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])

    def qualified():
        return conn.execute(
            "SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = ?",
            (pid, tournament.MAIL_QUALIFIED),
        ).fetchone()[0]

    # Without a tournament row the roll is a no-op and makes none.
    assert conn.execute(
        "SELECT 1 FROM tournament WHERE player_id = ?", (pid,)).fetchone() is None
    tournament.load(conn, cfg, pid, clock[0])
    conn.execute("UPDATE tournament SET point = 5000 WHERE player_id = ?", (pid,))
    conn.commit()
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert qualified() == 0  # before the score end: nothing decided
    clock[0] = datetime(2026, 12, 3, 22, 5).timestamp()
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert qualified() == 1
    row = conn.execute(
        "SELECT decided, master_rank FROM tournament WHERE player_id = ?", (pid,)
    ).fetchone()
    assert int(row["decided"]) == 1 and int(row["master_rank"]) > 0
    assert not conn.in_transaction


def test_login_rolls_the_goddess_trial_day(reg, settings, cfg) -> None:
    from datetime import datetime

    from server.db import day_key

    clock = [datetime(2026, 11, 30, 10, 0).timestamp()]
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])
    # A trial played today with points: its reset mails 1160 (O-W8-4).
    conn.execute(
        "INSERT INTO angeltrials (player_id, points, stars, level, day)"
        " VALUES (?, 300, 12, 9, ?)",
        (pid, day_key(5, clock[0])),
    )
    conn.commit()

    def mails():
        return [r["entry"] for r in conn.execute(
            "SELECT entry FROM mails WHERE player_id = ? ORDER BY id", (pid,))]

    before = mails()
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert mails() == before  # same day: no reset
    clock[0] = datetime(2026, 12, 1, 5, 30).timestamp()
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert mails()[len(before):] == [1160]
    row = conn.execute(
        "SELECT points, day FROM angeltrials WHERE player_id = ?", (pid,)
    ).fetchone()
    assert (int(row["points"]), row["day"]) == (0, day_key(5, clock[0]))


def test_login_after_21h_with_an_arena_row_mails_1110_once(reg, settings, cfg) -> None:
    from datetime import datetime

    from server.db import day_key

    clock = [datetime(2026, 11, 30, 10, 0).timestamp()]
    conn = connect(settings.db_path)
    handlers = login.handlers(reg, settings, conn, cfg, clock=lambda: clock[0])
    body = reg.message_class("LoginReq")(
        username="stefan", token="local", datetime=1, device="", IMEI="x", args=["1"]
    )
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    pid = int(find_player(conn, "stefan")["id"])
    conn.execute(
        "INSERT INTO arena (player_id, rank, best_rank, day, rank_mail_day)"
        " VALUES (?, 2001, 2001, ?, ?)",
        (pid, day_key(5, clock[0]), day_key(21, clock[0])),
    )
    conn.commit()

    def mails():
        return [r["entry"] for r in conn.execute(
            "SELECT entry FROM mails WHERE player_id = ? ORDER BY id", (pid,))]

    before = mails()
    clock[0] = datetime(2026, 11, 30, 21, 30).timestamp()
    session = Session(writer=None, peer="t", bound_port=0)
    handlers[(3, 2001)](session, body)
    handlers[(3, 2001)](Session(writer=None, peer="t", bound_port=0), body)
    assert mails()[len(before):] == [1110]
    assert [m for s, c, m in session.outbox if (s, c) == (5, 2008) and m.ident == 7]
