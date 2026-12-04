"""Banquets in the guild of one: 5_2435 price, 5_2437 create, 5_2439 join,
5_2441 cook, 5_2445 view, 5_2601 invitees and the end mail (plan B2 Wave 6,
task B4; O-W6-9)."""

import logging
import random
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, day_key
from server.modules import guild, item, picnic
from server.modules.notify import IDENT_ITEM, IDENT_MAIL, IDENT_PLAYER, PLAYER_FIELDS
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
NOW = 1_800_000_000
DURATION = 900                       # guild_picnic_info.duration, both modes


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
    """A level-30 player in a guild of one (3000 of 8000 diamonds spent on
    it): 1,000,000 gold, 5000 diamonds."""
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "Stefan", guide_id=0, gold=1_000_000, diamond=8000)
    conn.execute("UPDATE players SET level = 30 WHERE id = ?", (pid,))
    conn.commit()
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    guild.handlers(reg, settings, conn, cfg, clock=lambda: NOW)[(5, 2401)](
        session, reg.message_class("CreateGuildReq")(guild_name="Lions"))
    session.outbox.clear()
    return conn, pid, session


def _h(reg, settings, conn, cfg, now=NOW, seed=7):
    return picnic.handlers(reg, settings, conn, cfg, clock=lambda: now, rng=random.Random(seed))


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _create(reg, h, session, idx=0, mode=1, player_ids=()):
    return h[(5, 2437)](session, reg.message_class("PicnicCreateReq")(
        picnic_idx=idx, mode=mode, player_ids=list(player_ids)))


def _info(reg, h, session, idx=0):
    return h[(5, 2445)](session, reg.message_class("QueryPicnicInfoReq")(picnic_idx=idx))


def _cook(reg, h, session, idx=0):
    return h[(5, 2441)](session, reg.message_class("PicnicCookReq")(picnic_idx=idx))


def _prices(reg, h, session):
    res = h[(5, 2435)](session, reg.message_class("QueryPicnicPriceReq")())
    return {p.mode: (p.price, p.create_count, p.join_count) for p in res.prices}


def _notes(reg, session, ident):
    return [m for (s, c, m) in session.outbox if (s, c) == (5, 2008) and m.ident == ident]


def _player_notes(reg, session):
    out = []
    for msg in _notes(reg, session, IDENT_PLAYER):
        names = [n for i, n in enumerate(PLAYER_FIELDS) if msg.flags >> i & 1]
        out.append(dict(zip(names, msg.data)))
    return out


def _row(conn, pid):
    return conn.execute("SELECT * FROM picnics WHERE player_id = ?", (pid,)).fetchone()


def _daily(conn, pid):
    return conn.execute("SELECT * FROM picnic_daily WHERE player_id = ?", (pid,)).fetchone()


def _mails(conn, pid):
    return conn.execute("SELECT * FROM mails WHERE player_id = ? ORDER BY id", (pid,)).fetchall()


def _then_raise(monkeypatch, module, name):
    """Let the real call run, then raise: a failure after the write or push."""
    real = getattr(module, name)

    def wrapped(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError(f"{name} failed after running")

    monkeypatch.setattr(module, name, wrapped)


def _set_daily(conn, pid, created=0, joined=0, now=NOW):
    conn.execute(
        "INSERT INTO picnic_daily (player_id, day, created_count, join_count) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(player_id) DO UPDATE SET day = excluded.day,"
        " created_count = excluded.created_count, join_count = excluded.join_count",
        (pid, day_key(5, now), created, joined))
    conn.commit()


# --- 5_2435 price ------------------------------------------------------------

def test_picnic_price_lists_every_banquet_mode(reg, settings, cfg, world) -> None:
    """5_2435: SociatyPartyData:viewdata runs ipairs(data.prices), and an empty
    repeated field reaches the Lua as nil (run 17: 'bad argument #1 to ipairs').
    One row per guild_picnic_info mode, at the table's base price, nothing used.
    (Moved from test_guild.py with the handler.)"""
    conn, pid, session = world
    res = _h(reg, settings, conn, cfg)[(5, 2435)](
        session, reg.message_class("QueryPicnicPriceReq")())
    assert type(res) is reg.message_class("QueryPicnicPriceRes")
    assert [(p.mode, p.price, p.create_count, p.join_count) for p in res.prices] == [
        (1, 1000, 0, 0), (2, 5000, 0, 0)]
    assert type(res).FromString(res.SerializeToString()) == res
    assert session.outbox == []


def test_price_steps_and_caps_per_day(reg, settings, cfg, world) -> None:
    """O-W6-9: min(price_arg0 + price_arg1 x created today, price_arg2); the
    count rolls at 05:00."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _set_daily(conn, pid, created=2, joined=1)
    assert _prices(reg, h, session) == {1: (3000, 2, 1), 2: (15000, 2, 1)}
    _set_daily(conn, pid, created=5)
    assert _prices(reg, h, session)[1] == (6000, 5, 0)
    _set_daily(conn, pid, created=9)
    assert _prices(reg, h, session) == {1: (6000, 9, 0), 2: (30000, 9, 0)}
    tomorrow = _h(reg, settings, conn, cfg, now=NOW + 86400)
    assert _prices(reg, tomorrow, session) == {1: (1000, 0, 0), 2: (5000, 0, 0)}


# --- 5_2437 create -----------------------------------------------------------

def test_create_common_charges_1000_and_grants_treasure(reg, settings, cfg, world) -> None:
    """Treasure 1100000: item 204000 x1-3, 120000 gold, item 1120 x40 and 100
    guild merit (category 60, the nobility exp since Wave 13 A3), pushed as
    5_2008 ident 1 {nobility_level, nobility_exp} with no level-up."""
    conn, pid, session = world
    before = _player(conn, pid)
    res = _create(reg, _h(reg, settings, conn, cfg), session)
    assert type(res) is reg.message_class("PicnicCreateRes")
    after = _player(conn, pid)
    assert int(after["diamond"]) == int(before["diamond"]) - 1000
    assert int(after["gold"]) == int(before["gold"]) + 120000
    items = dict(conn.execute(
        "SELECT entry, amount FROM items WHERE player_id = ?", (pid,)).fetchall())
    assert items[1120] == 40 and 1 <= items[204000] <= 3
    row = _row(conn, pid)
    assert (row["idx"], row["mode"], row["created"], row["cook_count"]) == (0, 1, NOW, 0)
    assert int(row["guild_id"]) == int(after["guild_id"])
    assert int(_daily(conn, pid)["created_count"]) == 1
    notes = _player_notes(reg, session)
    assert notes[-1]["diamond"] == int(after["diamond"]) and notes[-1]["gold"] == int(after["gold"])
    pushed_items = _notes(reg, session, IDENT_ITEM)[-1].data
    assert dict(zip(pushed_items[::2], pushed_items[1::2])) == {
        1120.0: 40.0, 204000.0: float(items[204000])}
    assert (int(after["nobility_level"]), int(after["nobility_exp"])) == (
        int(before["nobility_level"]), int(before["nobility_exp"]) + 100)
    assert {"nobility_level": 0.0, "nobility_exp": 100.0} in notes
    assert [m for (s, c, m) in session.outbox if (s, c) == (5, 2468)] == []
    assert _prices(reg, _h(reg, settings, conn, cfg), session)[1] == (2000, 1, 0)


def test_create_deluxe_treasure_500_merit_levels_nobility_to_1(reg, settings, cfg, world) -> None:
    """Treasure 1101000 holds 500 merit (group 1101030). Level 0 平民 needs
    300 (nobility_level_info), so 0 -> level 1 with 200 left, pushed as
    5_2008 ident 1 and 5_2468 {oldLevel 0, newLevel 1}."""
    conn, pid, session = world
    conn.execute("UPDATE players SET vip = 4 WHERE id = ?", (pid,))
    conn.commit()
    _create(reg, _h(reg, settings, conn, cfg), session, mode=2)
    after = _player(conn, pid)
    assert (int(after["nobility_level"]), int(after["nobility_exp"])) == (1, 200)
    assert {"nobility_level": 1.0, "nobility_exp": 200.0} in _player_notes(reg, session)
    ups = [m for (s, c, m) in session.outbox if (s, c) == (5, 2468)]
    assert [(m.oldLevel, m.newLevel) for m in ups] == [(0, 1)]


def test_create_logs_no_skipped_exploit(reg, settings, cfg, world, caplog) -> None:
    """The Wave 6 skip ("is not kept") is gone: the whole roll is granted."""
    conn, pid, session = world
    with caplog.at_level(logging.INFO, logger="loa.picnic"):
        _create(reg, _h(reg, settings, conn, cfg), session)
    assert "is not kept" not in caplog.text
    assert re.search(r"\(60, \d+, 100\)", caplog.text)


def test_create_deluxe_below_vip4_refused(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET vip = 3 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _create(reg, _h(reg, settings, conn, cfg), session, mode=2)
    assert "333586" in caplog.text
    assert _row(conn, pid) is None and int(_player(conn, pid)["diamond"]) == 5000
    conn.execute("UPDATE players SET vip = 4 WHERE id = ?", (pid,))
    conn.commit()
    _create(reg, _h(reg, settings, conn, cfg), session, mode=2)
    assert int(_row(conn, pid)["mode"]) == 2 and int(_player(conn, pid)["diamond"]) == 0


def test_second_banquet_refused_333593(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session, idx=0)
    diamonds = int(_player(conn, pid)["diamond"])
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _create(reg, h, session, idx=1)
    assert "333593" in caplog.text
    assert int(_row(conn, pid)["idx"]) == 0 and int(_player(conn, pid)["diamond"]) == diamonds


def test_create_refusals_name_their_codes(reg, settings, cfg, world, caplog) -> None:
    """A grill outside 0-2 is 333584, an unknown mode 333586; invitees in a
    guild of one are ignored with 333571 and the banquet is created."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _create(reg, h, session, idx=3)
        _create(reg, h, session, mode=3)
    assert "333584" in caplog.text and "333586" in caplog.text and _row(conn, pid) is None
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _create(reg, h, session, idx=2, player_ids=[2_000_000_004])
    assert "333571" in caplog.text and int(_row(conn, pid)["idx"]) == 2


def test_create_without_guild_refused_333569(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _create(reg, _h(reg, settings, conn, cfg), session)
    assert "333569" in caplog.text and _row(conn, pid) is None


def test_create_short_diamonds_refused_and_nothing_written(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET diamond = 999 WHERE id = ?", (pid,))
    conn.commit()
    before = list(conn.iterdump())
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        res = _create(reg, _h(reg, settings, conn, cfg), session)
    assert "327938" in caplog.text
    assert res.SerializeToString() == b""
    assert list(conn.iterdump()) == before and session.outbox == []


def test_failed_create_rolls_back_charge_row_and_pushes(reg, settings, cfg, world, monkeypatch) -> None:
    """Standing rule 9: a raise after the first write leaves no charge, no
    banquet row, no day count and no queued push."""
    conn, pid, session = world
    before = list(conn.iterdump())

    def boom(*args, **kwargs):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _create(reg, _h(reg, settings, conn, cfg), session)
    conn.commit()
    assert list(conn.iterdump()) == before
    assert session.outbox == []


def test_picnic_create_failure_after_grant_leaves_no_treasure(reg, settings, cfg, world, monkeypatch) -> None:
    """Wave 7 A2: grant_prizes(commit=False) no longer commits inside its
    helpers, so a raise after the real grant leaves no charge, no row and no
    treasure item either."""
    conn, pid, session = world
    before = list(conn.iterdump())
    _then_raise(monkeypatch, item, "grant_prizes")
    with pytest.raises(RuntimeError):
        _create(reg, _h(reg, settings, conn, cfg), session)
    conn.commit()
    assert list(conn.iterdump()) == before
    assert conn.execute("SELECT * FROM items WHERE player_id = ?", (pid,)).fetchall() == []
    assert session.outbox == []


# --- 5_2445 view ---------------------------------------------------------------

def test_info_shows_host_alone(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session, idx=1)
    _cook(reg, h, session, idx=1)
    res = _info(reg, h, session, idx=1)
    assert (res.picnic_idx, res.mode, res.seat_free, res.created, res.cook_count) == (
        1, 1, 3, NOW, 1)
    assert [(m.id, m.name, m.level) for m in res.member_infos] == [(pid, "Stefan", 30)]
    assert list(res.cook_records) == ["Stefan"]
    type(res).FromString(res.SerializeToString())


def test_info_unknown_refused_333582_in_the_header(reg, settings, cfg, world, caplog) -> None:
    """Owner ruling (Board card f-a98f45, 01-12-2026): an unknown 5_2445 is a
    real refusal. QueryPicnicInfoRes has no status field, so 333582 goes out in
    the header: the client floats 酒宴不存在 and skips the 5_2446 listener,
    which opens UI_SOCIATY_PARTYSTART only on success (FunctionType.lua:805-
    813), so no panel is left half open. The body is the picnic_idx, mode 0
    and no members."""
    conn, pid, session = world
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        res = _info(reg, _h(reg, settings, conn, cfg), session, idx=2)
    assert "333582" in caplog.text
    assert session.reply_status == 333582
    assert (res.picnic_idx, res.mode, res.seat_free, res.created, res.cook_count) == (2, 0, 0, 0, 0)
    assert list(res.member_infos) == []
    type(res).FromString(res.SerializeToString())


def test_info_of_the_live_banquet_sets_no_header_status(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET diamond = 10000 WHERE id = ?", (pid,))
    conn.commit()
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    session.reply_status = 0
    res = _info(reg, h, session)
    assert session.reply_status == 0 and res.mode > 0


# --- 5_2441 cook ---------------------------------------------------------------

def test_cook_charges_gold_and_counts(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    gold = int(_player(conn, pid)["gold"])
    session.outbox.clear()
    res = _cook(reg, h, session)
    assert res.name == "Stefan"
    assert int(_player(conn, pid)["gold"]) == gold - 6000
    assert int(_row(conn, pid)["cook_count"]) == 1
    assert _player_notes(reg, session) == [{"gold": gold - 6000}]


def test_cook_after_end_refused(reg, settings, cfg, world, caplog) -> None:
    """333585; the Res carries only a name, so the client's 5_2442 listener
    counts a cook. The true banquet follows as a 5_2446 push."""
    conn, pid, session = world
    _create(reg, _h(reg, settings, conn, cfg), session)
    gold = int(_player(conn, pid)["gold"])
    session.outbox.clear()
    late = _h(reg, settings, conn, cfg, now=NOW + DURATION)
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        res = _cook(reg, late, session)
    assert "333585" in caplog.text and res.name == ""
    assert int(_player(conn, pid)["gold"]) == gold and int(_row(conn, pid)["cook_count"]) == 0
    pushed = [m for (s, c, m) in session.outbox if (s, c) == (5, 2446)]
    assert len(pushed) == 1 and (pushed[0].mode, pushed[0].created, pushed[0].cook_count) == (
        1, NOW, 0)


def test_sixth_cook_refused_333590(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    for _ in range(5):
        _cook(reg, h, session)
    gold = int(_player(conn, pid)["gold"])
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _cook(reg, h, session)
    assert "333590" in caplog.text
    assert int(_row(conn, pid)["cook_count"]) == 5 and int(_player(conn, pid)["gold"]) == gold


def test_cook_refusals_not_host_and_gold_short(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _cook(reg, h, session, idx=1)
    assert "333595" in caplog.text
    _create(reg, h, session)
    conn.execute("UPDATE players SET gold = 5999 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _cook(reg, h, session)
    assert "327937" in caplog.text and int(_row(conn, pid)["cook_count"]) == 0


def test_failed_cook_rolls_back_gold_count_and_pushes(reg, settings, cfg, world, monkeypatch) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    session.outbox.clear()
    before = list(conn.iterdump())

    _then_raise(monkeypatch, picnic.notify, "player_changed")
    with pytest.raises(RuntimeError):
        _cook(reg, h, session)
    conn.commit()
    assert list(conn.iterdump()) == before and session.outbox == []


# --- settlement ----------------------------------------------------------------

def test_settle_mails_100060_with_energy(reg, settings, cfg, world) -> None:
    """At created + duration: mail 100060 with energy cooking_effect_host 20 +
    cook_count x gain_energy 3, join_count + 1, the row gone, a mail push."""
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _cook(reg, h, session)
    _cook(reg, h, session)
    session.outbox.clear()
    assert picnic.settle_due(conn, cfg, reg, session, pid, NOW + DURATION - 1) is False
    assert _row(conn, pid) is not None
    late = _h(reg, settings, conn, cfg, now=NOW + DURATION)
    assert _prices(reg, late, session)[1] == (2000, 1, 1)
    assert _row(conn, pid) is None
    mails = _mails(conn, pid)
    assert [(m["entry"], m["body"], m["attachments"]) for m in mails] == [
        (100060, "Stefan", "[[2, 0, 26]]")]
    assert len(_notes(reg, session, IDENT_MAIL)) == 1


def test_fourth_settlement_today_pays_no_energy(reg, settings, cfg, world) -> None:
    """p00109: three participant rewards a day; the fourth end mail is empty."""
    conn, pid, session = world
    _set_daily(conn, pid, created=3, joined=3)
    conn.execute("UPDATE players SET diamond = 10000 WHERE id = ?", (pid,))
    conn.commit()
    _create(reg, _h(reg, settings, conn, cfg), session)
    late = _h(reg, settings, conn, cfg, now=NOW + DURATION)
    res = _info(reg, late, session)
    assert res.created == 0                       # settled first: refused as unknown
    assert session.reply_status == 333582
    assert [(m["entry"], m["attachments"]) for m in _mails(conn, pid)] == [(100060, "[]")]
    assert int(_daily(conn, pid)["join_count"]) == 3


def test_failed_settlement_rolls_back_mail_and_push(reg, settings, cfg, world, monkeypatch) -> None:
    conn, pid, session = world
    _create(reg, _h(reg, settings, conn, cfg), session)
    session.outbox.clear()
    before = list(conn.iterdump())

    _then_raise(monkeypatch, picnic.notify, "mail_arrived")
    with pytest.raises(RuntimeError):
        _prices(reg, _h(reg, settings, conn, cfg, now=NOW + DURATION), session)
    conn.commit()
    assert list(conn.iterdump()) == before and session.outbox == []


# --- 5_2439 join, 5_2601 invitees ------------------------------------------------

def test_join_own_banquet_refused_333592(reg, settings, cfg, world, caplog) -> None:
    conn, pid, session = world
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    before = list(conn.iterdump())
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        res = h[(5, 2439)](session, reg.message_class("PicnicJoinReq")(picnic_idx=0))
        h[(5, 2439)](session, reg.message_class("PicnicJoinReq")(picnic_idx=1))
    assert "333592" in caplog.text and "333582" in caplog.text
    assert type(res) is reg.message_class("PicnicJoinRes")
    assert list(conn.iterdump()) == before


def _invitees(reg, h, session):
    res = h[(5, 2601)](session, reg.message_class("PicnicInviteeListReq")())
    assert type(res) is reg.message_class("PicnicInviteeListRes")
    res.SerializeToString()
    return res


def test_invitee_list_of_a_guild_of_one_holds_the_player(reg, settings, cfg, world) -> None:
    """Run 25a row (c): an empty list reaches the Lua as nil and Invite raises
    at SociatyPartyInvitationPanel.lua:154. One row (the player, can false)
    builds the panel; the fields are the ones the item and panel read."""
    conn, pid, session = world
    conn.execute("UPDATE players SET level = 33, avatar = 7, avatar_type = 2 WHERE id = ?", (pid,))
    conn.commit()
    res = _invitees(reg, _h(reg, settings, conn, cfg), session)
    assert [(i.id, i.name, i.avatar, i.avatar_type, i.level, i.role, i.last_login_time, i.can)
            for i in res.invitees] == [(pid, "Stefan", 7, 2, 33, 1, 0, False)]


def test_invitee_list_without_a_guild_is_empty(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    assert list(_invitees(reg, _h(reg, settings, conn, cfg), session).invitees) == []


def test_deluxe_create_after_the_invitee_list_sends_no_ids(reg, settings, cfg, world, caplog) -> None:
    """The panel offers only can-true rows (SociatyPartyInvitationPanel.lua:
    112), so Invite sends 5_2437 with no player_ids and the create needs no
    follow-up request."""
    conn, pid, session = world
    conn.execute("UPDATE players SET vip = 4 WHERE id = ?", (pid,))
    conn.commit()
    h = _h(reg, settings, conn, cfg)
    _invitees(reg, h, session)
    with caplog.at_level(logging.WARNING, logger="loa.picnic"):
        _create(reg, h, session, mode=2)
    assert "would refuse" not in caplog.text
    assert int(_row(conn, pid)["mode"]) == 2


def test_handlers_answer_six_ids(reg, settings, cfg, world) -> None:
    conn, _, _ = world
    assert sorted(_h(reg, settings, conn, cfg)) == [
        (5, 2435), (5, 2437), (5, 2439), (5, 2441), (5, 2445), (5, 2601)]


# --- the guild scene -------------------------------------------------------------

def test_guild_view_lists_three_grills_with_the_live_picnic(reg, settings, cfg, world) -> None:
    """ClientGuildBase.picnics always holds idx 0-2 (grills 13000/14000/15000,
    read as partyData[idx + 1]); a free grill is onCancelParty's shape. At the
    end the view settles first: three free grills and the end mail."""
    conn, pid, session = world
    _create(reg, _h(reg, settings, conn, cfg), session, idx=1)
    view = guild.handlers(reg, settings, conn, cfg, clock=lambda: NOW)[(5, 2409)](
        session, reg.message_class("QueryGuildInfoReq")())
    shape = [(p.idx, p.mode, p.seat_free, p.created, p.creator, list(p.members))
             for p in view.guild.picnics]
    assert shape == [(0, 0, 0, 0, "", []), (1, 1, 3, NOW, "Stefan", [pid]),
                     (2, 0, 0, 0, "", [])]
    view.SerializeToString()
    session.outbox.clear()
    late = guild.handlers(reg, settings, conn, cfg, clock=lambda: NOW + DURATION)
    view = late[(5, 2409)](session, reg.message_class("QueryGuildInfoReq")())
    assert [(p.idx, p.mode) for p in view.guild.picnics] == [(0, 0), (1, 0), (2, 0)]
    assert [m["entry"] for m in _mails(conn, pid)] == [100060]
    assert len(_notes(reg, session, IDENT_MAIL)) == 1


# --- the banquet-hall research at guild level 18+ (Wave 10 B2, O-W10-5) ----------

def _guild_id(conn, pid):
    return int(_player(conn, pid)["guild_id"])


def _guild_level(conn, pid, level):
    conn.execute("UPDATE guilds SET level = ? WHERE id = ?", (level, _guild_id(conn, pid)))
    conn.commit()


def _tech(conn, pid, effect_type, level):
    conn.execute(
        "INSERT INTO guild_techs (guild_id, building, effect_type, level, exp)"
        " VALUES (?, 21000, ?, ?, 0)", (_guild_id(conn, pid), effect_type, level))
    conn.commit()


def test_picnic_imports_in_a_fresh_interpreter() -> None:
    """Standing rule 14: guild imports picnic, so picnic never imports guild."""
    proc = subprocess.run(
        [sys.executable, "-c",
         "import server.modules.picnic, server.modules.guild, server.__main__"],
        cwd=Path.cwd(), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_tech_effects_below_guild_level_18_are_neutral(cfg, world) -> None:
    conn, pid, _ = world
    _guild_level(conn, pid, 17)
    assert picnic.tech_effects(conn, cfg, _guild_id(conn, pid)) == {
        "discount": Fraction(1), "small": 0, "big": 0}


def test_tech_effects_at_18_read_the_level_1_rows(cfg, world) -> None:
    """Settled 4: effect 7 level 1 arg0 0.97; effect 8 level 1 (0, 1); both
    unlock at 18; no guild_techs row reads as level 1."""
    conn, pid, _ = world
    _guild_level(conn, pid, 18)
    assert picnic.tech_effects(conn, cfg, _guild_id(conn, pid)) == {
        "discount": Fraction("0.97"), "small": 0, "big": 1}


def test_tech_effects_follow_the_donated_levels(cfg, world) -> None:
    conn, pid, _ = world
    _guild_level(conn, pid, 18)
    _tech(conn, pid, 7, 3)
    _tech(conn, pid, 8, 4)
    assert picnic.tech_effects(conn, cfg, _guild_id(conn, pid)) == {
        "discount": Fraction("0.91"), "small": 2, "big": 2}


def test_prices_without_a_guild_are_the_base_prices(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    assert picnic.tech_effects(conn, cfg, 0) == {"discount": Fraction(1), "small": 0, "big": 0}
    assert _prices(reg, _h(reg, settings, conn, cfg), session) == {
        1: (1000, 0, 0), 2: (5000, 0, 0)}


def test_price_at_18_is_floored_and_discounted(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    h = _h(reg, settings, conn, cfg)
    assert _prices(reg, h, session) == {1: (970, 0, 0), 2: (4850, 0, 0)}
    _set_daily(conn, pid, created=1)
    assert _prices(reg, h, session)[1] == (1940, 1, 0)
    # 1333 x 0.94 = 1253.02 floors to 1253 (Fraction: no float drift)
    assert picnic.price({"price_arg0": 1333, "price_arg1": 0, "price_arg2": 9999}, 0,
                        Fraction("0.94")) == 1253


def test_create_charges_the_discounted_price(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    before = int(_player(conn, pid)["diamond"])
    _create(reg, _h(reg, settings, conn, cfg), session)
    assert int(_player(conn, pid)["diamond"]) == before - 970
    notes = _player_notes(reg, session)
    assert notes[-1]["diamond"] == before - 970


def test_deluxe_settle_pays_the_cook_extra(reg, settings, cfg, world) -> None:
    """Deluxe at 18: cooking_effect_host 60 + 3 cooks x (gain_energy 5 + big 1)."""
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    conn.execute("UPDATE players SET vip = 4 WHERE id = ? ", (pid,))
    conn.commit()
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session, mode=2)
    for _ in range(3):
        _cook(reg, h, session)
    _prices(reg, _h(reg, settings, conn, cfg, now=NOW + DURATION), session)
    assert [(m["entry"], m["attachments"]) for m in _mails(conn, pid)] == [
        (100070, "[[2, 0, 78]]")]


def test_dissolved_guild_banquet_settles_at_the_base_energy(reg, settings, cfg, world) -> None:
    """The guild row is gone while the picnics row still names it: tech_effects
    is neutral (its guild-is-None guard), so the Deluxe pays 60 + 3 x 5 with no
    extra and nothing raises."""
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    conn.execute("UPDATE players SET vip = 4 WHERE id = ? ", (pid,))
    conn.commit()
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session, mode=2)
    for _ in range(3):
        _cook(reg, h, session)
    gid = _guild_id(conn, pid)
    conn.execute("DELETE FROM guilds WHERE id = ?", (gid,))
    conn.commit()
    assert int(_row(conn, pid)["guild_id"]) == gid
    assert picnic.settle_due(conn, cfg, reg, session, pid, NOW + DURATION) is True
    assert [(m["entry"], m["attachments"]) for m in _mails(conn, pid)] == [
        (100070, "[[2, 0, 75]]")]
    assert _row(conn, pid) is None


def test_common_settle_extra_is_zero_at_18(reg, settings, cfg, world) -> None:
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    h = _h(reg, settings, conn, cfg)
    _create(reg, h, session)
    _cook(reg, h, session)
    _cook(reg, h, session)
    _prices(reg, _h(reg, settings, conn, cfg, now=NOW + DURATION), session)
    assert [(m["entry"], m["attachments"]) for m in _mails(conn, pid)] == [
        (100060, "[[2, 0, 26]]")]


def test_failed_discounted_create_rolls_back(reg, settings, cfg, world, monkeypatch) -> None:
    """Standing rule 9 at 18: a grant failure leaves diamonds, picnics,
    picnic_daily and the outbox as they were."""
    conn, pid, session = world
    _guild_level(conn, pid, 18)
    before = list(conn.iterdump())
    _then_raise(monkeypatch, item, "grant_prizes")
    with pytest.raises(RuntimeError):
        _create(reg, _h(reg, settings, conn, cfg), session)
    conn.commit()
    assert list(conn.iterdump()) == before
    assert _row(conn, pid) is None and _daily(conn, pid) is None
    assert session.outbox == []
