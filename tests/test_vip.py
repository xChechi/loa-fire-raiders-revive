"""Wave 18 A1: the VIP core (O-W18-1..4), the invented ladder O-W18-2 and the
shared reset helpers (plan 2026-12-09, pre-flight item 6)."""

import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player
from server.modules import breakthrough, item, notify, vip
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg():
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "player.db")
    yield c
    c.close()


@pytest.fixture
def pid(conn):
    return create_player(conn, "stefan", "stefan", guide_id=0)


def _set(conn, pid, **cols) -> None:
    for name, value in cols.items():
        conn.execute(f"UPDATE players SET {name} = ? WHERE id = ?", (value, pid))
    conn.commit()


def _stored(conn, pid) -> tuple[int, int]:
    row = conn.execute("SELECT vip, vip_xp FROM players WHERE id = ?", (pid,)).fetchone()
    return int(row["vip"]), int(row["vip_xp"])


def test_ladder_is_voucher_xp_times_days(cfg) -> None:
    row = cfg.conn("mall").execute("SELECT xp FROM mall WHERE entry = 100997").fetchone()
    assert vip.VOUCHER_DAY_XP == int(row["xp"]) == 9000
    assert vip.VIP_EXP == tuple(9000 * d for d in vip.VIP_DAYS)
    assert vip.VIP_EXP[0] == 18000 and vip.VIP_EXP[3] == 144000 and vip.VIP_EXP[-1] == 3195000


def test_ladder_has_max_vip_level_entries(cfg) -> None:
    assert len(vip.VIP_EXP) == int(cfg.variable("MAX_VIP_LEVEL")) == 23
    assert all(a < b for a, b in zip(vip.VIP_EXP, vip.VIP_EXP[1:]))


@pytest.mark.parametrize("xp, level", [
    (0, 0), (17999, 0), (18000, 1), (44999, 1), (45000, 2), (3194999, 22),
    (3195000, 23), (10 ** 9, 23),
])
def test_level_for_edges(xp, level) -> None:
    assert vip.level_for(xp) == level


def test_settle_raises_never_lowers(conn, pid) -> None:
    _set(conn, pid, vip=12, vip_xp=0)
    assert vip.settle(conn, pid) == (12, 0)
    assert _stored(conn, pid) == (12, 0)
    _set(conn, pid, vip=0, vip_xp=45000)
    assert vip.settle(conn, pid) == (2, 45000)
    assert _stored(conn, pid) == (2, 45000)


def test_settle_without_commit_rolls_back(conn, pid) -> None:
    _set(conn, pid, vip=0, vip_xp=18000)
    assert vip.settle(conn, pid, commit=False) == (1, 18000)
    conn.rollback()
    assert _stored(conn, pid) == (0, 18000)


@pytest.mark.parametrize("entry, xp", [
    (30000151, 300000), (30000152, 29400), (30000153, 15000), (30000154, 9000),
    (30000155, 1800), (30000160, 194400), (30000170, 98400), (30000180, 59400),
])
def test_voucher_xp_for_all_eight_vouchers(cfg, entry, xp) -> None:
    assert vip.voucher_xp(cfg, cfg.item(entry)) == xp


def test_voucher_xp_unknown_price_raises(cfg) -> None:
    item = dict(cfg.item(30000154))
    item["arg0"] = "31"
    with pytest.raises(KeyError, match="30000154"):
        vip.voucher_xp(cfg, item)


@pytest.mark.parametrize("arg0", ["30.9", "inf", "nan", "", None])
def test_voucher_xp_bad_price_raises_keyerror(cfg, arg0) -> None:
    item = dict(cfg.item(30000154))
    item["arg0"] = arg0
    with pytest.raises(KeyError, match="30000154"):
        vip.voucher_xp(cfg, item)


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeMallCfg:
    """A config whose mall answers one type-9 row with the given xp."""

    def __init__(self, xp):
        self._xp = xp

    def conn(self, name):
        assert name == "mall"
        return self

    def execute(self, _sql, _params):
        return _FakeCursor([{"entry": 100997, "xp": self._xp}])


@pytest.mark.parametrize("xp", [None, "", "None", "9000.5"])
def test_voucher_xp_bad_mall_xp_raises_keyerror(cfg, xp) -> None:
    with pytest.raises(KeyError, match="30000154"):
        vip.voucher_xp(_FakeMallCfg(xp), cfg.item(30000154))


class _FakeVipCfg:
    def __init__(self, value):
        self._value = value

    def vip_value(self, entry, vip_level):
        return self._value


@pytest.mark.parametrize("value", [None, "None", "", "x"])
def test_function_states_bad_spins_raise_keyerror(value) -> None:
    with pytest.raises(KeyError, match=str(vip.MONEY_CAT_SPINS)):
        vip.function_states(_FakeVipCfg(value), 12)


def test_function_states_money_cat_from_vip12(cfg) -> None:
    assert vip.function_states(cfg, 11) == (
        (vip.FUNCTION_FLIP, 1), (vip.FUNCTION_MONEY_CAT, 0), (vip.FUNCTION_WONDERFUL, 1))
    assert vip.function_states(cfg, 12) == (
        (vip.FUNCTION_FLIP, 1), (vip.FUNCTION_MONEY_CAT, 1), (vip.FUNCTION_WONDERFUL, 1))
    assert (vip.FUNCTION_FLIP, vip.FUNCTION_MONEY_CAT, vip.FUNCTION_WONDERFUL) == (90270, 90060, 10360)


def test_announce_pushes_only_on_change(reg, cfg) -> None:
    session = Session(writer=None, peer="t", bound_port=0)
    vip.announce(reg, cfg, session, 2, 45000)
    vip.announce(reg, cfg, session, 2, 45000)
    assert [(s, c) for s, c, _m in session.outbox] == [(5, 2008), (5, 2046)]
    note = session.outbox[0][2]
    assert note.ident == notify.IDENT_PLAYER
    assert list(note.data) == [2.0, 45000.0]
    activitys = [(a.entry, a.show_status) for a in session.outbox[1][2].activitys]
    assert activitys == [(90270, 1), (90060, 0), (10360, 1)]
    vip.announce(reg, cfg, session, 12, 1017000)
    assert [(s, c) for s, c, _m in session.outbox[2:]] == [(5, 2008), (5, 2046)]
    assert [(a.entry, a.show_status) for a in session.outbox[3][2].activitys] == [
        (90270, 1), (90060, 1), (10360, 1)]


def test_sync_settles_and_announces(reg, cfg, conn, pid) -> None:
    _set(conn, pid, vip=0, vip_xp=18000)
    session = Session(writer=None, peer="t", bound_port=0)
    vip.sync(reg, cfg, conn, session, pid)
    assert _stored(conn, pid) == (1, 18000)
    assert list(session.outbox[0][2].data) == [1.0, 18000.0]


def _local(ts: int) -> datetime:
    return datetime.fromtimestamp(ts)


@pytest.mark.parametrize("now", [
    datetime(2026, 12, 9, 12, 0),   # Wednesday
    datetime(2026, 12, 7, 4, 59),   # Monday before 05:00: still last week
    datetime(2026, 12, 7, 5, 0),    # Monday 05:00: the new week
    datetime(2026, 12, 13, 23, 0),  # Sunday
])
def test_week_start_and_next_week_are_monday_0500_local(now) -> None:
    ts = now.timestamp()
    start, nxt = _local(vip.week_start_epoch(ts)), _local(vip.next_week_epoch(ts))
    assert (start.weekday(), start.hour, start.minute) == (0, 5, 0)
    assert (nxt.weekday(), nxt.hour, nxt.minute) == (0, 5, 0)
    assert start <= now < nxt
    assert nxt.date() - start.date() == timedelta(days=7)
    assert start.date().isoformat() == breakthrough.week_key(ts)


def test_next_day_epoch_before_and_after_the_hour() -> None:
    before = datetime(2026, 12, 9, 4, 59).timestamp()
    after = datetime(2026, 12, 9, 5, 0).timestamp()
    assert _local(vip.next_day_epoch(5, before)) == datetime(2026, 12, 9, 5, 0)
    assert _local(vip.next_day_epoch(5, after)) == datetime(2026, 12, 10, 5, 0)
    assert db.day_key(5, vip.next_day_epoch(5, before)) == "2026-12-09"


@pytest.mark.parametrize("thursday", [date(2027, 3, 25), date(2027, 10, 28)])
def test_reset_helpers_hold_across_a_dst_change(thursday) -> None:
    """The last Sundays of March and October 2027 lie inside the week. On a
    zone without DST the test still passes; it just proves less."""
    now = datetime(thursday.year, thursday.month, thursday.day, 12).timestamp()
    nxt = _local(vip.next_week_epoch(now))
    assert (nxt.date(), nxt.hour, nxt.minute) == (thursday + timedelta(days=4), 5, 0)
    sat = datetime(thursday.year, thursday.month, thursday.day + 2, 12).timestamp()
    day = _local(vip.next_day_epoch(5, sat))
    assert (day.date(), day.hour) == (thursday + timedelta(days=3), 5)


@pytest.mark.parametrize("now, expected", [
    # Spring 28-03-2027: 03:00 -> 04:00, so 05:30 local is only 4.5 h past
    # midnight in real time; epoch - 5 h lands on Saturday.
    (datetime(2027, 3, 28, 5, 30), datetime(2027, 3, 29, 5, 0)),
    # Autumn 31-10-2027: 04:00 -> 03:00, so 04:30 local is 5.5 h past midnight
    # in real time; epoch - 5 h lands on Sunday.
    (datetime(2027, 10, 31, 4, 30), datetime(2027, 10, 31, 5, 0)),
])
def test_next_day_epoch_in_the_dst_hour(now, expected) -> None:
    """Probes the hour where epoch arithmetic and the wall clock disagree; on a
    zone without DST it still passes but proves less."""
    ts = now.timestamp()
    nxt = vip.next_day_epoch(5, ts)
    assert ts < nxt < ts + 24 * 3600
    assert _local(nxt) == expected


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.vip"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# --- B3: the VIP value packs (5_2915) and weekly VIP packs (5_2559, 5_2561) --

VALUE, QUERY, WEEKLY = (5, 2915), (5, 2559), (5, 2561)
REQ = {VALUE: "GetVipGift2Req", QUERY: "QueryVipGiftReq", WEEKLY: "GetVipGiftReq"}
WEDNESDAY = datetime(2026, 12, 9, 12, 0).timestamp()
NEXT_MONDAY = datetime(2026, 12, 14, 5, 0).timestamp()


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock(WEDNESDAY)


@pytest.fixture
def hs(reg, cfg, conn, clock, tmp_path):
    settings = Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )
    return vip.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid) -> Session:
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    return hs[key](session, reg.message_class(REQ[key])(**fields))


def _row(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _amount(conn, pid, entry) -> int:
    row = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                       (pid, entry)).fetchone()
    return int(row["amount"]) if row else 0


def _at_vip(conn, pid, level, **cols) -> None:
    _set(conn, pid, vip=level, vip_xp=vip.VIP_EXP[level - 1] if level else 0, **cols)


def _grant_push_then_fail(monkeypatch, reg, session) -> None:
    """item.grant_prizes really grants, a push is queued, then it raises: the
    handler must discard both the writes and the push."""
    real = item.grant_prizes

    def boom(*a, **k):
        real(*a, **k)
        notify.player_changed(reg, session, {"gold": 1})
        assert len(session.outbox) == 2
        raise RuntimeError("grant_prizes failed")

    monkeypatch.setattr(item, "grant_prizes", boom)


def test_handlers_answer_the_three_requests(hs) -> None:
    assert set(hs) == {VALUE, QUERY, WEEKLY}


def test_value_pack_vip1_pays_1601000_for_one_diamond(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 1, diamond=10)
    before = _row(conn, pid)
    items = {e: _amount(conn, pid, e) for e in (90020000, 1120, 1200)}
    res = _call(reg, hs, session, VALUE, vip=1)
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.flags == 1 << 1
    after = _row(conn, pid)
    assert {e: _amount(conn, pid, e) - n for e, n in items.items()} == {
        90020000: 20, 1120: 10, 1200: 10}
    assert after["gold"] - before["gold"] == 100000
    assert after["diamond"] == 9
    assert after["vip_xp"] - before["vip_xp"] == 1
    assert after["vip_gift_flags2"] == 1 << 1
    pushed = [(s, c) for s, c, _m in session.outbox]
    assert (5, 2008) in pushed and (5, 2046) in pushed


def test_value_pack_above_vip_refused_327951(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=0, vip_xp=vip.VIP_EXP[0], diamond=10)   # settles to VIP 1
    _call(reg, hs, session, VALUE, vip=2)
    assert session.reply_status == 327951
    row = _row(conn, pid)
    assert (row["vip"], row["diamond"], row["vip_gift_flags2"]) == (0, 10, 0)
    _call(reg, hs, session, VALUE, vip=0)
    assert session.reply_status == 327951


def test_value_pack_twice_refused_337012(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 1, diamond=10)
    _call(reg, hs, session, VALUE, vip=1)
    assert session.reply_status == 0
    _call(reg, hs, session, VALUE, vip=1)
    assert session.reply_status == 337012
    assert _row(conn, pid)["diamond"] == 9


def test_value_pack_short_refused_327938(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 1, diamond=0)
    gold = _row(conn, pid)["gold"]
    _call(reg, hs, session, VALUE, vip=1)
    assert session.reply_status == 327938
    row = _row(conn, pid)
    assert (row["gold"], row["vip_gift_flags2"]) == (gold, 0)


def test_every_value_pack_drop_is_grantable(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 23, diamond=100)
    for level in range(1, 24):
        _call(reg, hs, session, VALUE, vip=level)
        assert session.reply_status == 0, level
    row = _row(conn, pid)
    assert row["vip_gift_flags2"] == sum(1 << n for n in range(1, 24))
    assert row["diamond"] == 100 - 23


def test_failed_value_pack_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    _set(conn, pid, vip=0, vip_xp=vip.VIP_EXP[0], diamond=10)   # settles to VIP 1 inside
    before = tuple(_row(conn, pid))
    session.outbox.append((1, 1, None))
    _grant_push_then_fail(monkeypatch, reg, session)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, VALUE, vip=1)
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == [(1, 1, None)]


def test_weekly_query_bits_and_next_monday(reg, hs, session, conn, pid, clock) -> None:
    _set(conn, pid, vip_gift_week=breakthrough.week_key(WEDNESDAY), vip_gift_flags=1 << 12)
    res = _call(reg, hs, session, QUERY)
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.vip_gift == 1 << 12
    assert res.reset_time == vip.next_week_epoch(WEDNESDAY)
    assert _local(res.reset_time) == datetime(2026, 12, 14, 5, 0)
    clock.now = NEXT_MONDAY
    res = _call(reg, hs, session, QUERY)
    assert res.vip_gift == 0
    row = _row(conn, pid)
    assert (row["vip_gift_week"], row["vip_gift_flags"]) == ("2026-12-14", 0)


def test_weekly_vip12_charges_58888_pays_1600120(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 12, diamond=60000, energy=0)
    before = _row(conn, pid)
    stones = _amount(conn, pid, 1130)
    res = _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 0 and res.IsInitialized()
    after = _row(conn, pid)
    assert after["diamond"] == 60000 - 58888
    assert after["vip_xp"] - before["vip_xp"] == 58888
    assert after["gold"] - before["gold"] == 2000000
    assert after["energy"] == 200
    assert _amount(conn, pid, 1130) - stones == 20
    assert after["vip_gift_flags"] == 1 << 12
    assert after["vip_gift_week"] == breakthrough.week_key(WEDNESDAY)


def test_weekly_pack_energy_above_the_cap_is_paid_in_full(reg, hs, session, conn, pid,
                                                          cfg) -> None:
    cap = int(cfg.xp_for_level(int(_row(conn, pid)["level"]))["max_energy"])
    _at_vip(conn, pid, 12, diamond=60000, energy=cap)
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 0
    assert _row(conn, pid)["energy"] == cap + 200


def test_weekly_refusal_persists_no_week_roll(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 11, diamond=60000, vip_gift_week="2026-11-30",
            vip_gift_flags=1 << 12)
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 327951
    row = _row(conn, pid)
    assert (row["vip_gift_week"], row["vip_gift_flags"]) == ("2026-11-30", 1 << 12)


def test_weekly_below_12_refused_327951(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 23, diamond=10 ** 7)
    _call(reg, hs, session, WEEKLY, vip=11)
    assert session.reply_status == 327951
    assert _row(conn, pid)["diamond"] == 10 ** 7


def test_weekly_twice_same_week_refused_338014(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 12, diamond=200000)
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 0
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 338014
    assert _row(conn, pid)["diamond"] == 200000 - 58888


def test_weekly_vip13_twice_same_week_refused_338014(reg, hs, session, conn, pid,
                                                     cfg) -> None:
    # TODO 942-945, O-W19-9: the bit test covers the bits above VIP 12 too.
    _at_vip(conn, pid, 13, diamond=200000)
    price = vip.pack(cfg, vip.WEEKLY_PACK, 13)[1]
    _call(reg, hs, session, WEEKLY, vip=13)
    assert session.reply_status == 0
    _call(reg, hs, session, WEEKLY, vip=13)
    assert session.reply_status == 338014
    row = _row(conn, pid)
    assert row["diamond"] == 200000 - price
    assert row["vip_gift_flags"] == 1 << 13


def test_weekly_query_sends_bits_above_12(reg, hs, session, conn, pid) -> None:
    # Run 35a P3: VIPGiftUI reads isVipGiftGet over every bit of vip_gift.
    _at_vip(conn, pid, 13, diamond=200000)
    _call(reg, hs, session, WEEKLY, vip=13)
    assert session.reply_status == 0
    res = _call(reg, hs, session, QUERY)
    assert session.reply_status == 0
    assert res.vip_gift == 1 << 13
    assert res.vip_gift >> 13 & 1 and not res.vip_gift >> 12 & 1


def test_weekly_short_refused_327938(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 12, diamond=58887)
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 327938
    assert _row(conn, pid)["vip_gift_flags"] == 0


def test_weekly_next_week_buys_again(reg, hs, session, conn, pid, clock) -> None:
    _at_vip(conn, pid, 12, diamond=200000)
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 0
    clock.now = NEXT_MONDAY - 1                 # Monday 04:59:59: still the old week
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 338014
    assert _row(conn, pid)["vip_gift_week"] == breakthrough.week_key(WEDNESDAY)
    clock.now = NEXT_MONDAY
    _call(reg, hs, session, WEEKLY, vip=12)
    assert session.reply_status == 0
    row = _row(conn, pid)
    assert row["diamond"] == 200000 - 2 * 58888
    assert (row["vip_gift_week"], row["vip_gift_flags"]) == ("2026-12-14", 1 << 12)


def test_every_weekly_drop_is_grantable(reg, hs, session, conn, pid) -> None:
    _at_vip(conn, pid, 23, diamond=10 ** 7)
    for level in range(12, 24):
        _call(reg, hs, session, WEEKLY, vip=level)
        assert session.reply_status == 0, level
    assert _row(conn, pid)["vip_gift_flags"] == sum(1 << n for n in range(12, 24))


def test_failed_weekly_buy_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    _set(conn, pid, vip=0, vip_xp=vip.VIP_EXP[11], diamond=60000,   # settles to 12 inside
         vip_gift_week="2026-11-30", vip_gift_flags=1 << 13)
    before = tuple(_row(conn, pid))
    session.outbox.append((1, 1, None))
    _grant_push_then_fail(monkeypatch, reg, session)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, WEEKLY, vip=12)
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == [(1, 1, None)]


# -- Wave 20 B4: paid_user rides the ident-1 push once (O-W20-8) ----------------------

def test_announce_pushes_paid_user_when_vip_xp_turns_positive(reg, cfg) -> None:
    session = Session(writer=None, peer="t", bound_port=0)
    session.data["paid_sent"] = False
    vip.announce(reg, cfg, session, 0, 9000)
    notes = [m for s, c, m in session.outbox if (s, c) == (5, 2008)]
    assert len(notes) == 1
    assert notes[0].ident == notify.IDENT_PLAYER
    assert list(notes[0].data) == [0.0, 9000.0, 1.0]
    assert notes[0].flags == notify.flags_for(["vip", "vip_xp", "paid_user"])
    assert session.data["paid_sent"] is True


def test_announce_does_not_repeat_paid_user(reg, cfg) -> None:
    session = Session(writer=None, peer="t", bound_port=0)
    session.data["paid_sent"] = False
    vip.announce(reg, cfg, session, 0, 9000)
    vip.announce(reg, cfg, session, 1, 18000)
    notes = [m for s, c, m in session.outbox if (s, c) == (5, 2008)]
    assert [list(n.data) for n in notes] == [[0.0, 9000.0, 1.0], [1.0, 18000.0]]
