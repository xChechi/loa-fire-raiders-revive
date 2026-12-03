"""The Launch Carnival (开服狂欢, plan B2 Wave 8 B1): 5_2581, 5_2583, the end mail."""

import json
import random
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player
from server.modules import bots, carnival, hero, team
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
DAY = 86400
# 12:00 local on 02-12-2026: day_key(5) is 2026-12-02, so this is day 1.
NOW = datetime(2026, 12, 2, 12, 0).timestamp()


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


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def world(settings, cfg, reg):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=20000)
    clock = Clock(NOW)
    handlers = carnival.handlers(reg, settings, conn, cfg, clock=clock, rng=random.Random(1))
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, clock


def _event(cfg, entry: int):
    return next(r for r in cfg.open_activity_events() if int(r["entry"]) == entry)


def _progress(reg, cfg, conn, pid, entry: int, open_day: int = 1):
    return carnival.progress(reg, cfg, conn, pid, _event(cfg, entry), open_day)


def _query(reg, h, session):
    session.reply_status = 0        # the dispatcher clears it after every reply
    return h[(5, 2581)](session, reg.message_class("OpenActivityQueryReq")())


def _claim(reg, h, session, event_id: int):
    session.reply_status = 0
    return h[(5, 2583)](session, reg.message_class("OpenActivityEventReq")(event_id=event_id))


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _claims(conn, pid):
    return {int(r["event_id"]): int(r["count"]) for r in conn.execute(
        "SELECT event_id, count FROM carnival_claims WHERE player_id = ?", (pid,))}


def _item(conn, pid, entry: int) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, entry)).fetchone()
    return int(row["amount"]) if row else 0


# --- imports, start, days ------------------------------------------------------
def test_modules_import_in_a_fresh_interpreter() -> None:
    """player imports carnival lazily and carnival imports bots/team lazily:
    bots -> signet -> player and team -> level -> player are cycles at
    module level (plan B1, import cycle)."""
    for module in ("server.modules.player", "server.modules.carnival"):
        proc = subprocess.run(
            [sys.executable, "-c", f"import {module}"],
            cwd=Path.cwd(), capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stderr


def test_first_query_myself_starts_the_carnival_on_day_1(reg, cfg, world) -> None:
    from server.modules import player
    conn, pid, h, session, clock = world
    assert carnival.row_of(conn, pid) is None
    res = player.build_query_myself_res(
        reg, cfg, conn, _player(conn, pid), now=NOW)
    row = carnival.row_of(conn, pid)
    assert row["day1"] == "2026-12-02"
    assert res.player.open_day == 1
    # a second query keeps the stored day 1
    player.build_query_myself_res(reg, cfg, conn, _player(conn, pid), now=NOW + 2 * DAY)
    assert carnival.row_of(conn, pid)["day1"] == "2026-12-02"


def test_open_day_counts_05_00_days(world) -> None:
    conn, pid, *_ = world
    carnival.ensure_started(conn, pid, NOW)
    row = carnival.row_of(conn, pid)
    assert carnival.open_day(row, NOW) == 1
    assert carnival.open_day(row, datetime(2026, 12, 3, 4, 59).timestamp()) == 1
    assert carnival.open_day(row, datetime(2026, 12, 3, 5, 0).timestamp()) == 2
    assert carnival.open_day(row, NOW + 6 * DAY) == 7
    assert carnival.open_day(row, NOW + 7 * DAY) == 8


def test_delay_day_comes_from_variables(cfg, world, monkeypatch) -> None:
    conn, pid, *_ = world
    carnival.ensure_started(conn, pid, NOW)
    row = carnival.row_of(conn, pid)
    # OPEN_ACTIVITY_DELAY_DAY is 0 in stock: the end is 05:00 of day 8.
    assert carnival.delay_days(cfg) == 0
    assert carnival.end_time(cfg, row) == int(datetime(2026, 12, 9, 5, 0).timestamp())
    real = cfg.variable
    monkeypatch.setattr(
        cfg, "variable", lambda k: "2" if k == "OPEN_ACTIVITY_DELAY_DAY" else real(k))
    assert carnival.delay_days(cfg) == 2
    assert carnival.end_time(cfg, row) == int(datetime(2026, 12, 11, 5, 0).timestamp())
    monkeypatch.setattr(
        cfg, "variable", lambda k: None if k == "OPEN_ACTIVITY_DELAY_DAY" else real(k))
    with pytest.raises(KeyError, match="OPEN_ACTIVITY_DELAY_DAY"):
        carnival.delay_days(cfg)


def test_query_lists_all_88_events(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    clock.now = NOW + 2 * DAY
    res = _query(reg, h, session)
    assert session.reply_status == 0
    assert len(res.events) == 88
    assert res.open_day == 3
    assert res.end_time == int(datetime(2026, 12, 9, 5, 0).timestamp())
    by_id = {e.event_id: e for e in res.events}
    assert by_id[10100].activity_id == 10100 and by_id[10100].open_day == 1
    assert by_id[70400].open_day == 7
    # the daily logins of days 1-3 are done, carrying progress = num (run 23a)
    assert [(by_id[e].progress, by_id[e].status) for e in (10000, 20000, 30000, 40000)] == [
        (1, 1), (1, 1), (1, 1), (0, 0)]
    res.SerializeToString()


def test_query_before_the_start_refuses_327974(reg, world) -> None:
    conn, pid, h, session, clock = world
    _query(reg, h, session)
    assert session.reply_status == carnival.STATUS_CLOSED


# --- progress per kind -----------------------------------------------------------
def test_kind_4_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 20000, open_day=1) == (0, False)
    assert _progress(reg, cfg, conn, pid, 20000, open_day=2) == (1, True)


def test_kind_5_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 10100) == (0, False)     # stage 10022
    db.upsert_level(conn, pid, 10022, count_delta=1)               # played, no star
    assert _progress(reg, cfg, conn, pid, 10100) == (0, False)
    db.upsert_level(conn, pid, 10022, star=2)
    assert _progress(reg, cfg, conn, pid, 10100) == (1, True)
    db.upsert_level(conn, pid, 110020, star=1)                     # elite 10110
    assert _progress(reg, cfg, conn, pid, 10110) == (1, True)


def test_kind_6_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    entries = [int(r["entry"]) for r in cfg.stock_heroes()[:6]]
    for e in entries[:5]:
        db.grant_hero(conn, pid, e, 10, star=1, level=40)
    db.grant_hero(conn, pid, entries[5], 10, star=1, level=39)
    assert _progress(reg, cfg, conn, pid, 10200) == (5, True)      # five at level 40
    assert _progress(reg, cfg, conn, pid, 10210) == (0, False)     # five at level 60
    # 20200: five at star >= 2
    conn.execute("UPDATE heroes SET star = 2 WHERE player_id = ? AND entry IN (?, ?)",
                 (pid, entries[0], entries[1]))
    assert _progress(reg, cfg, conn, pid, 20200) == (2, False)
    # 50100: quality >= 31 (the table keeps it in arg2), read through
    # hero.quality_row_for
    conn.execute("UPDATE heroes SET quality = 40 WHERE player_id = ? AND entry = ?",
                 (pid, entries[0]))
    conn.execute("UPDATE heroes SET quality = 31 WHERE player_id = ? AND entry = ?",
                 (pid, entries[1]))
    assert _progress(reg, cfg, conn, pid, 50100) == (2, False)
    assert _progress(reg, cfg, conn, pid, 50140) == (1, False)     # two at quality 40


def test_kind_7_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    angels = [int(a["angel_entry"]) for a in cfg.stock_angels()[:4]]
    for i, a in enumerate(angels):
        db.grant_angel(conn, pid, a, level=1, star=3 if i < 3 else 1)
    assert _progress(reg, cfg, conn, pid, 30200) == (4, True)      # four angels
    assert _progress(reg, cfg, conn, pid, 30210) == (3, True)      # three at star 3
    assert _progress(reg, cfg, conn, pid, 30220) == (0, False)     # two at star 4


def test_kind_8_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 20170) == (0, False)     # no arena row
    conn.execute(
        "INSERT INTO arena (player_id, rank, best_rank, defence) VALUES (?, ?, ?, ?)",
        (pid, 1900, 1805, json.dumps({"heroes": [0] * 6, "angel": 0})))
    assert _progress(reg, cfg, conn, pid, 20170) == (1805, True)   # best <= 3000
    assert _progress(reg, cfg, conn, pid, 20160) == (1805, False)  # best <= 1000


def test_kind_9_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 30100) == (0, False)     # no trial row
    conn.execute("INSERT INTO angeltrials (player_id, best_level) VALUES (?, 12)", (pid,))
    assert _progress(reg, cfg, conn, pid, 30100) == (12, True)
    assert _progress(reg, cfg, conn, pid, 30110) == (12, False)


def test_kind_10_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    carnival.ensure_started(conn, pid, NOW)
    conn.execute("UPDATE players SET energy_buys_total = 5 WHERE id = ?", (pid,))
    assert _progress(reg, cfg, conn, pid, 40100) == (5, True)
    assert _progress(reg, cfg, conn, pid, 40110) == (5, False)


def test_kind_11_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    carnival.ensure_started(conn, pid, NOW)
    conn.execute("UPDATE players SET mystery_diamond_buys_total = 4 WHERE id = ?", (pid,))
    assert _progress(reg, cfg, conn, pid, 40200) == (4, False)


def test_counters_progress_from_day1_baseline(reg, cfg, world) -> None:
    conn, pid, *_ = world
    conn.execute(
        "UPDATE players SET energy_buys_total = 3, mystery_diamond_buys_total = 7 WHERE id = ?",
        (pid,))
    carnival.ensure_started(conn, pid, NOW)
    row = carnival.row_of(conn, pid)
    assert (int(row["energy_base"]), int(row["mystery_base"])) == (3, 7)
    assert _progress(reg, cfg, conn, pid, 40100) == (0, False)
    conn.execute(
        "UPDATE players SET energy_buys_total = 8, mystery_diamond_buys_total = 12 WHERE id = ?",
        (pid,))
    assert _progress(reg, cfg, conn, pid, 40100) == (5, True)
    assert _progress(reg, cfg, conn, pid, 40200) == (5, True)


def test_kind_12_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    for i in range(12):
        conn.execute(
            "INSERT INTO runes (player_id, hero, idx, level) VALUES (?, ?, ?, ?)",
            (pid, 100000 + 1000 * (i // 5), i % 5, 10 if i < 10 else 15))
    assert _progress(reg, cfg, conn, pid, 60100) == (12, True)     # ten at level 10
    assert _progress(reg, cfg, conn, pid, 60110) == (2, False)     # ten at level 15


def test_kind_13_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 70100) == (0, False)     # no arena row


def test_kind_13_reads_the_arena_defence_line_up(reg, cfg, world) -> None:
    conn, pid, *_ = world
    db.grant_hero(conn, pid, 100000, 10, star=1, level=30)
    db.grant_hero(conn, pid, 101000, 10, star=1, level=30)
    db.grant_hero(conn, pid, 102000, 10, star=1, level=80)         # not in the line-up
    conn.execute(
        "INSERT INTO arena (player_id, rank, best_rank, defence) VALUES (?, ?, ?, ?)",
        (pid, 1900, 1900, json.dumps({"heroes": [0, 100000, 0, 101000, 0, 0], "angel": 0})))
    rows = {int(r["entry"]): r for r in db.heroes_of(conn, pid)}
    units = [
        team.build_fight_unit(reg, cfg, rows[e], pos, hero.runes_of(conn, rows[e]), conn=conn)
        for e, pos in ((100000, 2), (101000, 4))
    ]
    expected = bots.power(units)
    assert expected > 0
    assert _progress(reg, cfg, conn, pid, 70100) == (expected, expected >= 30000)


def test_kind_14_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    conn.execute("UPDATE players SET level = 45 WHERE id = ?", (pid,))
    assert _progress(reg, cfg, conn, pid, 70200) == (45, True)
    assert _progress(reg, cfg, conn, pid, 70210) == (45, True)
    assert _progress(reg, cfg, conn, pid, 70220) == (45, False)


def test_kind_1_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 20300, open_day=1) == (0, False)
    assert _progress(reg, cfg, conn, pid, 20300, open_day=2) == (0, True)
    conn.execute(
        "INSERT INTO carnival_claims (player_id, event_id, count, claimed_at) VALUES (?, ?, 1, 0)",
        (pid, 20300))
    assert _progress(reg, cfg, conn, pid, 20300, open_day=2) == (1, True)


def test_kind_2_progress(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _progress(reg, cfg, conn, pid, 70400, open_day=6) == (0, False)
    assert _progress(reg, cfg, conn, pid, 70400, open_day=7) == (1, True)


def test_unknown_kind_raises(reg, cfg, world) -> None:
    conn, pid, *_ = world
    synthetic = dict(_event(cfg, 10000))
    synthetic["entry"], synthetic["kind"] = "99999", "3"
    with pytest.raises(ValueError, match="99999"):
        carnival.progress(reg, cfg, conn, pid, synthetic, 1)


# --- 5_2583 claims and buys --------------------------------------------------------
def test_claim_grants_the_drop_and_marks_claimed(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    db.upsert_level(conn, pid, 10022, star=3)
    res = _claim(reg, h, session, 10100)
    assert session.reply_status == 0
    # drop 1802000 is fixed: exactly the row's own drop, what the popup shows
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [
        (d.category, d.refer, d.amount) for d in carnival.drops.roll(cfg, 1802000)]
    for p in res.prizes:
        assert _item(conn, pid, p.refer) == p.amount
    assert _claims(conn, pid) == {10100: 1}
    assert any((s, c) == (5, 2008) for s, c, _ in session.outbox)
    by_id = {e.event_id: e for e in _query(reg, h, session).events}
    assert (by_id[10100].progress, by_id[10100].status) == (1, 2)
    res.SerializeToString()


def test_claim_twice_refused_332803(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    _claim(reg, h, session, 10000)
    assert session.reply_status == 0
    session.outbox.clear()
    res = _claim(reg, h, session, 10000)
    assert session.reply_status == carnival.STATUS_CLAIMED
    assert list(res.prizes) == [] and session.outbox == []


def test_claim_undone_refused_332802(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    _claim(reg, h, session, 10100)                                  # stage not cleared
    assert session.reply_status == carnival.STATUS_NOT_DONE
    assert _claims(conn, pid) == {}


def test_claim_future_day_refused_327974(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    conn.execute("UPDATE players SET level = 80 WHERE id = ?", (pid,))
    _claim(reg, h, session, 70200)                                  # day 7, done
    assert session.reply_status == carnival.STATUS_CLOSED
    assert _claims(conn, pid) == {}


def test_claim_after_end_refused_327974(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    clock.now = NOW + 7 * DAY                                        # day 8, 12:00
    _claim(reg, h, session, 10000)
    assert session.reply_status == carnival.STATUS_CLOSED
    assert _claims(conn, pid) == {}


def test_claim_unknown_event_refused_327681(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    _claim(reg, h, session, 12345)
    assert session.reply_status == carnival.STATUS_BAD_EVENT


def test_half_price_charges_arg0_once(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    res = _claim(reg, h, session, 10300)                            # 5000 for 25 x 1210
    assert session.reply_status == 0
    assert int(_player(conn, pid)["diamond"]) == 15000
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(20, 1210, 25)]
    assert _item(conn, pid, 1210) == 25
    assert _claims(conn, pid) == {10300: 1}
    # num 0 is one purchase: a second tap is refused and charges nothing
    _claim(reg, h, session, 10300)
    assert session.reply_status == carnival.STATUS_CLAIMED
    assert int(_player(conn, pid)["diamond"]) == 15000
    # the end never charges it again either
    carnival.settle_end(reg, cfg, conn, pid, NOW + 8 * DAY)
    assert int(_player(conn, pid)["diamond"]) == 15000


def test_half_price_short_refused_327938(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    conn.execute("UPDATE players SET diamond = 4999 WHERE id = ?", (pid,))
    _claim(reg, h, session, 10300)
    assert session.reply_status == carnival.STATUS_NO_DIAMOND
    assert int(_player(conn, pid)["diamond"]) == 4999
    assert _claims(conn, pid) == {} and _item(conn, pid, 1210) == 0


def test_day7_hero_claim_needs_only_day_7(reg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    clock.now = NOW + 5 * DAY                                        # day 6
    _claim(reg, h, session, 70400)
    assert session.reply_status == carnival.STATUS_CLOSED
    clock.now = NOW + 6 * DAY                                        # day 7
    res = _claim(reg, h, session, 70400)
    assert session.reply_status == 0
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(20, 307000, 70)]
    assert int(_player(conn, pid)["diamond"]) == 20000              # free


def test_failed_claim_leaves_no_claim_no_charge_and_no_push(reg, world, monkeypatch) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)

    def broken(*_a, **_k):
        raise ValueError("test failure")

    monkeypatch.setattr(carnival.item, "grant_prizes", broken)
    with pytest.raises(ValueError):
        _claim(reg, h, session, 10300)                              # spend, then grant
    conn.commit()                                                    # the next handler's commit
    assert int(_player(conn, pid)["diamond"]) == 20000
    assert _claims(conn, pid) == {}
    assert session.outbox == []


# --- the end -----------------------------------------------------------------------
def _mails(conn, pid):
    return list(conn.execute(
        "SELECT * FROM mails WHERE player_id = ? AND entry = 100340 ORDER BY id", (pid,)))


def test_end_mails_done_unclaimed_tasks_once(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    conn.execute("UPDATE players SET level = 80 WHERE id = ?", (pid,))
    _claim(reg, h, session, 10000)                                   # day 1 login claimed
    assert carnival.settle_end(reg, cfg, conn, pid, NOW + 6 * DAY) == 0   # not over yet
    sent = carnival.settle_end(reg, cfg, conn, pid, NOW + 8 * DAY)
    # six daily logins (days 2-7) and the six player-level tasks (35-77)
    assert sent == 12
    mails = _mails(conn, pid)
    assert len(mails) == 12
    names = {str(_event(cfg, e)["name"]) for e in (20000, 70200, 70250)}
    assert names <= {m["body"] for m in mails}
    login2 = next(m for m in mails if m["body"] == str(_event(cfg, 20000)["name"]))
    assert json.loads(login2["attachments"]) == [
        [d.category, d.refer, d.amount] for d in carnival.drops.roll(cfg, 1818000)]
    assert int(carnival.row_of(conn, pid)["ended"]) == 1
    assert carnival.settle_end(reg, cfg, conn, pid, NOW + 9 * DAY) == 0
    assert len(_mails(conn, pid)) == 12


def test_end_never_mails_kinds_1_and_2(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    carnival.settle_end(reg, cfg, conn, pid, NOW + 8 * DAY)
    kinds = {int(r["entry"]): int(r["kind"]) for r in cfg.open_activity_events()}
    by_name = {str(r["name"]): int(r["entry"]) for r in cfg.open_activity_events()}
    mailed = {by_name[m["body"]] for m in _mails(conn, pid)}
    assert mailed and all(kinds[e] not in (1, 2) for e in mailed)
    assert int(_player(conn, pid)["diamond"]) == 20000


# --- slot 14, the city red point (plan B2 Wave 10 B5, O-W10-9) ----------------------
def _slot(reg, cfg, conn, pid, now=NOW):
    return carnival.slot(reg, cfg, conn, pid, now)


def test_slot_on_while_a_done_task_of_an_open_day_is_unclaimed(reg, cfg, world) -> None:
    conn, pid, *_ = world
    carnival.ensure_started(conn, pid, NOW)
    # day 1: the daily login 10000 and the unbought half-price 10300 are done
    assert _slot(reg, cfg, conn, pid) == 1
    conn.execute(
        "INSERT INTO carnival_claims (player_id, event_id, count, claimed_at) VALUES (?, ?, 1, 0)",
        (pid, 10000))
    assert _slot(reg, cfg, conn, pid) == 1                          # 10300 still unbought


def test_slot_ignores_days_not_yet_open(reg, cfg, world) -> None:
    conn, pid, *_ = world
    carnival.ensure_started(conn, pid, NOW)
    for event_id in (10000, 10300):                                 # day 1 all claimed
        conn.execute(
            "INSERT INTO carnival_claims (player_id, event_id, count, claimed_at)"
            " VALUES (?, ?, 1, 0)", (pid, event_id))
    conn.execute("UPDATE players SET energy_buys_total = 5 WHERE id = ?", (pid,))
    assert _progress(reg, cfg, conn, pid, 40100, open_day=4) == (5, True)   # a day-4 task
    assert _slot(reg, cfg, conn, pid) == 0                          # day 2 login, 40100 closed
    assert _slot(reg, cfg, conn, pid, NOW + DAY) == 1               # day 2: login 20000


def test_slot_off_after_the_claim(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    carnival.ensure_started(conn, pid, NOW)
    assert _slot(reg, cfg, conn, pid) == 1
    _claim(reg, h, session, 10000)
    assert session.reply_status == 0
    _claim(reg, h, session, 10300)
    assert session.reply_status == 0
    assert _slot(reg, cfg, conn, pid) == 0


def test_slot_none_without_a_row_or_after_the_end(reg, cfg, world) -> None:
    conn, pid, *_ = world
    assert _slot(reg, cfg, conn, pid) is None
    carnival.ensure_started(conn, pid, NOW)
    end = carnival.end_time(cfg, carnival.row_of(conn, pid))
    assert _slot(reg, cfg, conn, pid, end - 1) == 1
    assert _slot(reg, cfg, conn, pid, end) is None
