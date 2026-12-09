"""Server-run activities answer "closed", and the LoginRes function blacklist."""

import asyncio
import logging
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import activity
from server.net import msgmap
from server.net.registry import Registry
from server.net.server import Server, Session, fill_required
from server.settings import Settings
from tests.test_server_core import Client, _run_server, _stop

STOCK = Path(".stock")


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


@pytest.fixture
def world(settings, cfg, reg):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    handlers = activity.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session


def _has_status(msg) -> bool:
    return any(fd.name == "status" for fd in msg.DESCRIPTOR.fields)


def _answer(reg, handlers, session, key):
    return handlers[key](session, reg.class_for(*key)())


def test_every_closed_id_refuses_327974(reg, world, caplog) -> None:
    _, _, handlers, session = world
    assert set(handlers) == set(activity.CLOSED_IDS) | {(150, 2059)}
    # Table G of the plan plus 5_2037, 5_2643 and 5_2649.
    assert {(5, 2319), (5, 2037), (5, 2643), (5, 2649)} <= set(handlers)
    with_status = set()
    with caplog.at_level(logging.INFO, logger="loa.activity"):
        for key in activity.CLOSED_IDS:
            assert reg.name_for(*key) is not None, key
            res_key = msgmap.res_key(reg.ids, *key)
            session.reply_status = 0  # no dispatcher clears it in this test
            res = _answer(reg, handlers, session, key)
            assert type(res) is reg.class_for(*res_key)
            if _has_status(res):
                assert res.status == 327974  # language.db 活动尚未开启或已结束
                with_status.add(key)
            else:
                empty = reg.class_for(*res_key)()
                fill_required(empty)
                assert res == empty
                expected = 0 if key in activity.EMPTY_ANSWER_IDS else 327974
                assert session.reply_status == expected, key
            session.reply_status = 0
            # Asked twice, logged once.
            _answer(reg, handlers, session, key)
    assert with_status == {(5, 2319), (5, 2321), (5, 2037)}
    logged = [r for r in caplog.records if r.name == "loa.activity"]
    assert len(logged) == len(activity.CLOSED_IDS)
    assert session.outbox == []


def test_status_less_closed_answer_carries_327974_in_the_header(reg, settings, cfg) -> None:
    """QueryActivity2OpenRes has no status field: the refusal rides in the header
    (flag 2 at offset 16, the code at 20), so MMMsgDispatcher floats 327974
    instead of running the success branch on an empty answer. (5_2581 was the
    example until Wave 8 C1 moved it to carnival.)"""
    key = (5, 2885)
    res_key = msgmap.res_key(reg.ids, *key)
    assert not _has_status(reg.class_for(*res_key)())
    assert key not in activity.EMPTY_ANSWER_IDS
    conn = connect(settings.db_path)
    handlers = activity.handlers(reg, settings, conn, cfg)

    async def scenario() -> list[bytes]:
        server = Server(reg, settings, handlers, bind_host="127.0.0.1")
        task, port = await _run_server(server)
        client = await Client.connect(port)
        await client.send(*key)
        await client.send(5, 2319)  # a closed id whose Res has a status
        raws = []
        for _ in range(2):
            header = await asyncio.wait_for(client.reader.readexactly(24), 5)
            length = int.from_bytes(header[0:4], "little")
            raws.append(header + await client.reader.readexactly(length))
        await client.close()
        await _stop(task)
        return raws

    first, second = asyncio.run(scenario())
    conn.close()
    assert int.from_bytes(first[8:10], "little") == res_key[0]
    assert int.from_bytes(first[10:12], "little") == res_key[1]
    assert int.from_bytes(first[16:20], "little") == 2
    assert int.from_bytes(first[20:24], "little") == 327974  # 活动尚未开启或已结束
    # the body-status Res keeps its own path into the header
    assert int.from_bytes(second[16:20], "little") == 2
    assert int.from_bytes(second[20:24], "little") == 327974


def test_closed_responses_serialise(reg, world) -> None:
    _, _, handlers, session = world
    for key in activity.CLOSED_IDS:
        res = _answer(reg, handlers, session, key)
        raw = res.SerializeToString()
        assert type(res).FromString(raw) == res


def test_blacklist_entries_exist_in_functions_table(reg, cfg) -> None:
    entries = activity.blacklist_entries(cfg)
    assert [e for e, _ in entries] == [
        10100, 10101, 10102, 10103, 70020, 90010, 90050, 90090, 90200, 90230,
        90250, 90290, 90310, 90320, 90330, 90340, 90360, 90370, 90380, 90390,
        90400, 40020,
    ]
    assert all(disabled == 1 for _, disabled in entries)
    known = {
        int(row["entry"])
        for row in cfg.conn("functions").execute("SELECT entry FROM [function]")
    }
    # 40020 (FUN_ERROR_UPLOAD, FunctionType.lua:184) has no functions.db row:
    # blacklisting it turns the client's Lua error upload on (game.lua:177-182).
    assert 40020 not in known
    assert {e for e, _ in entries} - {activity.ERROR_UPLOAD_FUNCTION} <= known
    # The pair fits LoginRes.blacklist (ClientFunctionBlackList{entry, disabled}).
    res = reg.message_class("LoginRes")()
    for entry, disabled in entries:
        res.blacklist.add(entry=entry, disabled=disabled)
    assert len(res.blacklist) == len(entries)


def test_wave18_functions_not_blacklisted(cfg) -> None:
    ids = {e for e, _ in activity.blacklist_entries(cfg)}
    # 10220 VIP window, 60010 VIP packs, 70010 launch fund, 90060 money cat,
    # 90270 flip cards (O-W18-5..9).
    assert ids.isdisjoint({10220, 60010, 70010, 90060, 90270})
    wave18 = {(5, c) for c in (2559, 2561, 2915, 2645, 2647, 2807, 2809, 2895, 2897, 2899)}
    assert wave18.isdisjoint(activity.CLOSED_IDS)
    assert (5, 2329) in activity.CLOSED_IDS
    assert len(activity.CLOSED_IDS) == 21


def test_card_master_and_wheels_stay_blacklisted(cfg) -> None:
    ids = {e for e, _ in activity.blacklist_entries(cfg)}
    assert {90010, 90090, 90360} <= ids


def test_blacklist_keeps_7day_login_and_signin_visible(cfg) -> None:
    ids = {e for e, _ in activity.blacklist_entries(cfg)}
    # 10410 7日登陆礼包, 10600 至尊签到, 10610 开服7日活动 (functions.db).
    assert ids.isdisjoint({10410, 10600, 10610})


def test_sparda_red_point_sends_nothing(reg, world, caplog) -> None:
    """150_2059 has no Res, and no stock listener can light slots 58/59."""
    _, _, handlers, session = world
    with caplog.at_level(logging.INFO, logger="loa.activity"):
        assert _answer(reg, handlers, session, (150, 2059)) is None
        assert _answer(reg, handlers, session, (150, 2059)) is None
    assert session.outbox == []
    assert len([r for r in caplog.records if "150_2059" in r.getMessage()]) == 1

