"""Wave 20 B3: the wonderful activity (5_2319, 5_2321, 5_2595; O-W20-7)."""

import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_item
from server.modules import item, vip, wonderful
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
NOW = 1_800_000_000

QUERY, AWARD, MAX = (5, 2319), (5, 2321), (5, 2595)
REQ = {QUERY: "QueryActivityReq", AWARD: "GetActivityAwardReq", MAX: "ActivityConvertMaxAmountReq"}


class Clock:
    def __init__(self, t: float) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture(scope="module")
def cfg():
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "player.db")
    yield c
    c.close()


@pytest.fixture
def pid(conn):
    return create_player(conn, "stefan", "stefan", guide_id=0)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "hs.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


@pytest.fixture
def clock():
    return Clock(NOW)


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return wonderful.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _set(conn, pid, **cols):
    sets = ", ".join(f"{k} = ?" for k in cols)
    conn.execute(f"UPDATE players SET {sets} WHERE id = ?", (*cols.values(), pid))
    conn.commit()


def _row(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _owned(conn, pid, entry):
    row = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                       (pid, entry)).fetchone()
    return int(row["amount"]) if row else 0


def _events(acts, activity_id):
    act = next(a for a in acts if a.activity_id == activity_id)
    return {e.event_id: e for e in act.events}


def _triples(entries):
    return [(p.category, p.refer, p.amount) for p in entries]


def test_query_where_0_answers_milestones_and_exchange(reg, hs, session) -> None:
    res = _call(reg, hs, session, QUERY, where=0)
    assert (res.status, res.where, session.reply_status) == (0, 0, 0)
    assert [a.activity_id for a in res.activitys] == [wonderful.MILESTONES, wonderful.REFINERY]
    milestones, refinery = res.activitys
    assert (milestones.icon, milestones.title, milestones.short_title) == (10001, "Milestones", "Milestones")
    assert (refinery.icon, refinery.title, refinery.short_title) == (10002, "Refinery", "Refinery")
    assert sorted(e.event_id for e in milestones.events) == [*range(101, 109), *range(201, 213)]
    assert sorted(e.event_id for e in refinery.events) == [301, 302]
    assert (refinery.start_time, refinery.end_time) == (vip.week_start_epoch(NOW), vip.next_week_epoch(NOW))
    for ev in milestones.events:
        assert len(ev.prizes) == 1 and not ev.is_convert
        assert ev.where == (10230 if ev.event_id < 200 else 10220)
    for ev in refinery.events:
        assert len(ev.prizes) == 1 and ev.is_convert
        assert (ev.progress, ev.complete_progress) == (20, 20)
    # no where at all reads as 0 (run 36a P1: the city tap sends 5_2319 without it)
    assert len(_call(reg, hs, session, QUERY).activitys) == 2


def test_milestones_activity_is_32264_with_no_time_line(reg, hs, session) -> None:
    assert wonderful.MILESTONES == 32264
    res = _call(reg, hs, session, QUERY, where=0)
    milestones = res.activitys[0]
    assert (milestones.activity_id, milestones.start_time, milestones.end_time) == (32264, 0, 0)


def test_level_event_states_follow_the_level(reg, cfg, conn, pid) -> None:
    _set(conn, pid, level=45)
    events = _events(wonderful.activities(reg, cfg, conn, pid, NOW), wonderful.MILESTONES)
    states = {eid: events[eid].event_status for eid in range(101, 109)}
    assert states == {101: 1, 102: 1, 103: 1, 104: 0, 105: 0, 106: 0, 107: 0, 108: 0}
    assert (events[104].progress, events[104].complete_progress) == (45, 50)
    assert _triples(events[101].prizes[0].prizes) == [(9, 0, 100), (1, 0, 50000)]
    assert _triples(events[108].prizes[0].prizes) == [(9, 0, 1000), (1, 0, 1000000)]
    conn.execute("INSERT INTO activity_claims (player_id, activity_id, event_id) VALUES (?, ?, 101)",
                 (pid, wonderful.MILESTONES))
    events = _events(wonderful.activities(reg, cfg, conn, pid, NOW), wonderful.MILESTONES)
    assert events[101].event_status == 2


def test_vip_event_settles_vip_first(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=0, vip_xp=vip.VIP_EXP[0])   # VIP 1 reached on xp, not yet stored
    events = _events(_call(reg, hs, session, QUERY).activitys, wonderful.MILESTONES)
    assert (events[201].event_status, events[201].progress) == (1, 1)
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=201, group_id=1)
    assert (res.status, session.reply_status) == (0, 0)
    assert _triples(res.prizes) == [(20, 1130, 2)]
    assert _row(conn, pid)["vip"] == 1
    assert session.data["vip_sent"] == (1, vip.VIP_EXP[0])
    assert _owned(conn, pid, 1130) == 2


def test_claim_pays_once_and_answers_the_updated_event(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, level=25, gold=0, diamond=0)
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=101, group_id=1)
    assert res.status == 0
    assert (res.activity_id, res.event_id) == (wonderful.MILESTONES, 101)
    assert _triples(res.prizes) == [(9, 0, 100), (1, 0, 50000)]
    assert (res.event.event_id, res.event.event_status) == (101, 2)
    row = _row(conn, pid)
    assert (row["diamond"], row["gold"]) == (100, 50000)
    claims = conn.execute("SELECT activity_id, event_id, period, used FROM activity_claims").fetchall()
    assert [tuple(r) for r in claims] == [(wonderful.MILESTONES, 101, "", 1)]
    assert session.outbox                      # the balance push left after the commit


def test_claim_not_reached_refused_332802(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, level=19, vip=0, vip_xp=0)
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=101, group_id=1)
    assert res.status == 332802
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=201, group_id=1)
    assert res.status == 332802
    assert conn.execute("SELECT COUNT(*) FROM activity_claims").fetchone()[0] == 0
    assert _row(conn, pid)["diamond"] == 0


def test_claim_twice_refused_332034(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, level=30)
    assert _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=102).status == 0
    diamond = _row(conn, pid)["diamond"]
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=102)
    assert res.status == 332034
    assert _row(conn, pid)["diamond"] == diamond


def test_exchange_max_amount_is_min_of_left_and_owned(reg, hs, session, conn, pid) -> None:
    assert _call(reg, hs, session, MAX, activity_id=wonderful.REFINERY, event_id=301).amount == 0
    grant_item(conn, pid, 1110, 23)            # 4 exchanges' worth
    res = _call(reg, hs, session, MAX, activity_id=wonderful.REFINERY, event_id=301)
    assert (res.amount, session.reply_status) == (4, 0)
    grant_item(conn, pid, 1110, 200)           # 44, capped at the 20 left
    assert _call(reg, hs, session, MAX, activity_id=wonderful.REFINERY, event_id=301).amount == 20
    conn.execute("INSERT INTO activity_claims VALUES (?, ?, 301, ?, 17)",
                 (pid, wonderful.REFINERY, date.fromtimestamp(vip.week_start_epoch(NOW)).isoformat()))
    conn.commit()
    assert _call(reg, hs, session, MAX, activity_id=wonderful.REFINERY, event_id=301).amount == 3


def test_exchange_takes_sources_pays_prizes_and_answers_all_events(reg, hs, session, conn, pid) -> None:
    grant_item(conn, pid, 1120, 50)
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=302, convert_amount=3)
    assert (res.status, session.reply_status) == (0, 0)
    assert _triples(res.prizes) == [(20, 1130, 3)]
    assert (_owned(conn, pid, 1120), _owned(conn, pid, 1130)) == (35, 3)
    assert (res.event.event_id, res.event.progress, res.event.complete_progress, res.event.event_status) == \
        (302, 17, 20, 0)
    assert res.event.is_convert
    assert sorted(e.event_id for e in res.all_events) == [301, 302]
    by_id = {e.event_id: e for e in res.all_events}
    assert (by_id[301].progress, by_id[301].event_status) == (20, 1)   # no 1110 owned
    assert (by_id[302].progress, by_id[302].event_status) == (17, 0)
    week = date.fromtimestamp(vip.week_start_epoch(NOW)).isoformat()
    claims = conn.execute("SELECT activity_id, event_id, period, used FROM activity_claims").fetchall()
    assert [tuple(r) for r in claims] == [(wonderful.REFINERY, 302, week, 3)]
    # the item push carries both new amounts
    assert session.outbox


def test_exchange_over_the_weekly_cap_refused_327952(reg, hs, session, conn, pid) -> None:
    grant_item(conn, pid, 1110, 500)
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301, convert_amount=21)
    assert res.status == 327952
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301, convert_amount=0)
    assert res.status == 327952
    assert _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301,
                 convert_amount=20).status == 0
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301, convert_amount=1)
    assert res.status == 327952
    assert _owned(conn, pid, 1110) == 400
    events = _events(_call(reg, hs, session, QUERY).activitys, wonderful.REFINERY)
    assert (events[301].progress, events[301].event_status) == (0, 2)


def test_exchange_short_of_items_refused_327942(reg, hs, session, conn, pid) -> None:
    grant_item(conn, pid, 1110, 14)
    res = _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301, convert_amount=3)
    assert res.status == 327942
    assert (_owned(conn, pid, 1110), _owned(conn, pid, 1120)) == (14, 0)
    assert conn.execute("SELECT COUNT(*) FROM activity_claims").fetchone()[0] == 0


def test_exchange_cap_resets_monday_0500(reg, hs, session, conn, pid, clock) -> None:
    grant_item(conn, pid, 1110, 500)
    assert _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301,
                 convert_amount=20).status == 0
    clock.t = vip.next_week_epoch(NOW) - 1
    assert _call(reg, hs, session, MAX, activity_id=wonderful.REFINERY, event_id=301).amount == 0
    clock.t = vip.next_week_epoch(NOW)
    assert _call(reg, hs, session, MAX, activity_id=wonderful.REFINERY, event_id=301).amount == 20
    refinery = _call(reg, hs, session, QUERY).activitys[1]
    assert refinery.start_time == vip.next_week_epoch(NOW)
    assert {e.event_id: e.progress for e in refinery.events}[301] == 20


def test_other_where_answers_closed_327974(reg, hs, session) -> None:
    res = _call(reg, hs, session, QUERY, where=10230)
    assert res.status == 327974
    assert len(res.activitys) == 0


def test_unknown_activity_or_event_refused_327687(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, level=99)
    for activity_id, event_id in ((2, 101), (wonderful.MILESTONES, 999),
                                  (wonderful.MILESTONES, 301), (wonderful.REFINERY, 101)):
        res = _call(reg, hs, session, AWARD, activity_id=activity_id, event_id=event_id, convert_amount=1)
        assert res.status == 327687, (activity_id, event_id)
    for activity_id, event_id in ((wonderful.MILESTONES, 101), (wonderful.REFINERY, 999), (7, 301)):
        res = _call(reg, hs, session, MAX, activity_id=activity_id, event_id=event_id)
        assert (res.amount, session.reply_status) == (0, 327687)
    assert conn.execute("SELECT COUNT(*) FROM activity_claims").fetchone()[0] == 0


def test_every_prize_and_source_is_grantable(cfg) -> None:
    for _eid, _n, prizes in (*wonderful.LEVEL_EVENTS, *wonderful.VIP_EVENTS):
        item._checked(cfg, prizes)
    assert sum(p[0][2] for _e, _n, p in wonderful.LEVEL_EVENTS) == 3900
    assert sum(p[1][2] for _e, _n, p in wonderful.LEVEL_EVENTS) == 3_350_000
    for _eid, source, prize in wonderful.EXCHANGES:
        item._checked(cfg, [source, prize])
        # value-neutral at item_info.price (O-W20-7)
        assert source[2] * int(cfg.item(source[1])["price"]) == prize[2] * int(cfg.item(prize[1])["price"])


def test_slot_7_lit_while_a_milestone_is_claimable(cfg, conn, pid) -> None:
    assert wonderful.SLOT == 7
    _set(conn, pid, level=10, vip=0, vip_xp=0)
    assert wonderful.slot(cfg, conn, pid, NOW) == {7: 0}
    _set(conn, pid, level=20)
    assert wonderful.slot(cfg, conn, pid, NOW) == {7: 1}
    conn.execute("INSERT INTO activity_claims (player_id, activity_id, event_id) VALUES (?, ?, 101)",
                 (pid, wonderful.MILESTONES))
    assert wonderful.slot(cfg, conn, pid, NOW) == {7: 0}
    grant_item(conn, pid, 1110, 50)            # an exchange left does not light it
    assert wonderful.slot(cfg, conn, pid, NOW) == {7: 0}


def _failing_grant(monkeypatch):
    real = item.grant_prizes

    def boom(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)


def test_failed_claim_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    _set(conn, pid, level=0, vip=0, vip_xp=vip.VIP_EXP[0], diamond=0)
    _failing_grant(monkeypatch)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, AWARD, activity_id=wonderful.MILESTONES, event_id=201)
    row = _row(conn, pid)
    assert (row["vip"], _owned(conn, pid, 1130)) == (0, 0)   # the settle is rolled back too
    assert conn.execute("SELECT COUNT(*) FROM activity_claims").fetchone()[0] == 0
    assert session.outbox == []
    assert "vip_sent" not in session.data


def test_failed_exchange_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    grant_item(conn, pid, 1110, 30)
    _failing_grant(monkeypatch)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, AWARD, activity_id=wonderful.REFINERY, event_id=301, convert_amount=2)
    assert (_owned(conn, pid, 1110), _owned(conn, pid, 1120)) == (30, 0)
    assert conn.execute("SELECT COUNT(*) FROM activity_claims").fetchone()[0] == 0
    assert session.outbox == []


def test_module_imports_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.wonderful"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
