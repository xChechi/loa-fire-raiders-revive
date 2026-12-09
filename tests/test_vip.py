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
from server.modules import breakthrough, notify, vip
from server.net.registry import Registry
from server.net.server import Session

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
    assert vip.function_states(cfg, 11) == ((vip.FUNCTION_FLIP, 1), (vip.FUNCTION_MONEY_CAT, 0))
    assert vip.function_states(cfg, 12) == ((vip.FUNCTION_FLIP, 1), (vip.FUNCTION_MONEY_CAT, 1))
    assert (vip.FUNCTION_FLIP, vip.FUNCTION_MONEY_CAT) == (90270, 90060)


def test_announce_pushes_only_on_change(reg, cfg) -> None:
    session = Session(writer=None, peer="t", bound_port=0)
    vip.announce(reg, cfg, session, 2, 45000)
    vip.announce(reg, cfg, session, 2, 45000)
    assert [(s, c) for s, c, _m in session.outbox] == [(5, 2008), (5, 2046)]
    note = session.outbox[0][2]
    assert note.ident == notify.IDENT_PLAYER
    assert list(note.data) == [2.0, 45000.0]
    activitys = [(a.entry, a.show_status) for a in session.outbox[1][2].activitys]
    assert activitys == [(90270, 1), (90060, 0)]
    vip.announce(reg, cfg, session, 12, 1017000)
    assert [(s, c) for s, c, _m in session.outbox[2:]] == [(5, 2008), (5, 2046)]
    assert [(a.entry, a.show_status) for a in session.outbox[3][2].activitys] == [
        (90270, 1), (90060, 1)]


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
