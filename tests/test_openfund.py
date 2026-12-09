"""Wave 18 A1: the launch-fund state (O-W18-7); B4: the handlers 5_2645 / 5_2647."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import item, notify, openfund, vip
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
NOW = 1_800_000_000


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


def _row(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def test_stock_cost_and_days(cfg) -> None:
    assert openfund.cost(cfg) == 10000
    assert openfund.days(cfg) == 30
    assert openfund.FUND_VIP == 2


def test_prizes_are_the_six_stock_rows_in_level_order(cfg) -> None:
    assert openfund.prizes(cfg) == [
        {"level": 10, "drop": 2200000}, {"level": 25, "drop": 2201000},
        {"level": 35, "drop": 2202000}, {"level": 45, "drop": 2203000},
        {"level": 55, "drop": 2204000}, {"level": 65, "drop": 2205000},
    ]


def test_ensure_deadline_sets_30_days_once(cfg, conn, pid) -> None:
    assert openfund.ensure_deadline(conn, cfg, pid, NOW) == NOW + 30 * 86400
    assert openfund.ensure_deadline(conn, cfg, pid, NOW + 500) == NOW + 30 * 86400
    assert int(_row(conn, pid)["fund_deadline"]) == NOW + 30 * 86400


def test_ensure_deadline_without_commit_rolls_back(cfg, conn, pid) -> None:
    openfund.ensure_deadline(conn, cfg, pid, NOW, commit=False)
    conn.rollback()
    assert int(_row(conn, pid)["fund_deadline"]) == 0


def test_client_fields_before_and_after_the_deadline(cfg, conn, pid) -> None:
    deadline = openfund.ensure_deadline(conn, cfg, pid, NOW)
    row = _row(conn, pid)
    assert openfund.client_fields(cfg, row, NOW) == {
        "open_server_buy": False, "open_server_end": False,
        "open_server_prize_flags": 0, "open_server_deadline": deadline,
    }
    assert openfund.client_fields(cfg, row, deadline)["open_server_end"] is True
    conn.execute("UPDATE players SET fund_bought = 1, fund_flags = 5 WHERE id = ?", (pid,))
    row = _row(conn, pid)
    assert openfund.client_fields(cfg, row, deadline + 1) == {
        "open_server_buy": True, "open_server_end": False,
        "open_server_prize_flags": 5, "open_server_deadline": deadline,
    }


def test_not_stamped_is_not_ended(cfg, conn, pid) -> None:
    assert openfund.ended(cfg, _row(conn, pid), NOW) is False


def test_ended_after_all_six_claims(cfg, conn, pid) -> None:
    openfund.ensure_deadline(conn, cfg, pid, NOW)
    conn.execute("UPDATE players SET fund_bought = 1, fund_flags = 31 WHERE id = ?", (pid,))
    assert openfund.ended(cfg, _row(conn, pid), NOW) is False
    conn.execute("UPDATE players SET fund_flags = 63 WHERE id = ?", (pid,))
    assert openfund.ended(cfg, _row(conn, pid), NOW) is True


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.openfund"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- B4: 5_2645 buy and 5_2647 prize -----------------------------------------------

BUY, PRIZE = (5, 2645), (5, 2647)
REQ = {BUY: "OpenServerBuyReq", PRIZE: "OpenServerPrizeReq"}
DEADLINE = NOW + 30 * 86400


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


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
    return openfund.handlers(reg, settings, conn, cfg, clock=clock)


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


def _keys(session):
    return [(svc, cmd) for svc, cmd, _ in session.outbox]


def _item(conn, pid, entry):
    r = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                     (pid, entry)).fetchone()
    return int(r["amount"]) if r else 0


def test_handlers_register_the_two_ids(hs) -> None:
    assert set(hs) == {BUY, PRIZE}


def test_buy_at_vip2_spends_10000_and_adds_vip_xp(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=2, diamond=12000, fund_deadline=DEADLINE)
    res = _call(reg, hs, session, BUY)
    assert session.reply_status == 0 and res.IsInitialized()
    row = _row(conn, pid)
    assert (row["diamond"], row["vip_xp"], row["fund_bought"]) == (2000, 10000, 1)
    assert row["vip"] == 2
    assert (5, 2008) in _keys(session) and (5, 2046) in _keys(session)
    assert session.data["vip_sent"] == (2, 10000)


def test_buy_vip1_refused_327951(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=1, diamond=12000)
    _call(reg, hs, session, BUY)
    assert session.reply_status == 327951
    row = _row(conn, pid)
    assert (row["diamond"], row["fund_bought"], row["fund_deadline"]) == (12000, 0, 0)
    assert session.outbox == []


def test_buy_after_deadline_refused_338034(reg, hs, session, conn, pid, clock) -> None:
    _set(conn, pid, vip=2, diamond=12000, fund_deadline=DEADLINE)
    clock.t = DEADLINE
    _call(reg, hs, session, BUY)
    assert session.reply_status == 338034
    row = _row(conn, pid)
    assert (row["diamond"], row["fund_bought"], row["vip_xp"]) == (12000, 0, 0)
    clock.t = DEADLINE - 1
    _call(reg, hs, session, BUY)
    assert session.reply_status == 0


def test_buy_stamps_a_missing_deadline_first(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=2, diamond=10000)
    _call(reg, hs, session, BUY)
    assert session.reply_status == 0
    row = _row(conn, pid)
    assert (row["fund_deadline"], row["fund_bought"], row["diamond"]) == (DEADLINE, 1, 0)


def test_buy_twice_refused_338031(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=2, diamond=25000, fund_deadline=DEADLINE)
    _call(reg, hs, session, BUY)
    assert session.reply_status == 0
    session.outbox.clear()
    _call(reg, hs, session, BUY)
    assert session.reply_status == 338031
    assert _row(conn, pid)["diamond"] == 15000
    assert session.outbox == []


def test_buy_short_refused_327938(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip=2, diamond=9999, fund_deadline=DEADLINE)
    _call(reg, hs, session, BUY)
    assert session.reply_status == 327938
    row = _row(conn, pid)
    assert (row["diamond"], row["fund_bought"], row["vip_xp"]) == (9999, 0, 0)


def test_buy_settles_vip_from_earned_xp_before_the_gate(reg, hs, session, conn, pid) -> None:
    # vip 0 but vip_xp 72,000 is VIP 2 (O-W18-3): settle runs before the gate
    _set(conn, pid, vip=0, vip_xp=72000, diamond=10000, fund_deadline=DEADLINE)
    _call(reg, hs, session, BUY)
    assert session.reply_status == 0
    row = _row(conn, pid)
    assert (row["vip_xp"], row["fund_bought"]) == (82000, 1)
    assert row["vip"] == 3          # 82,000 >= VIP_EXP[2] 81,000: the level-up settles at once
    assert session.data["vip_sent"] == (3, 82000)


def test_failed_buy_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    _set(conn, pid, vip=2, diamond=10000)
    real = notify.player_changed
    queued = []

    def boom(registry, s, fields):
        real(registry, s, fields)    # the diamond push is queued, then the failure
        queued.append(len(s.outbox))
        raise RuntimeError("push failed")

    monkeypatch.setattr(notify, "player_changed", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, BUY)
    assert queued == [1]             # a push was in the outbox when it failed
    row = _row(conn, pid)
    assert (row["diamond"], row["vip_xp"], row["fund_bought"], row["fund_deadline"]) == \
        (10000, 0, 0, 0)
    assert session.outbox == []      # and the trim removed it
    assert "vip_sent" not in session.data


def _bought(conn, pid, level, **extra):
    _set(conn, pid, fund_bought=1, fund_deadline=DEADLINE, level=level,
         gold=0, diamond=0, **extra)


def test_claim_level10_pays_2200000_exactly(reg, hs, session, conn, pid) -> None:
    _bought(conn, pid, 10)
    before = _item(conn, pid, 802000)
    res = _call(reg, hs, session, PRIZE, index=0)
    assert session.reply_status == 0 and res.IsInitialized()
    row = _row(conn, pid)
    assert (row["diamond"], row["gold"], row["fund_flags"]) == (3000, 200000, 1)
    assert _item(conn, pid, 802000) - before == 10
    assert (res.open_server_end, res.open_server_prize_flags) == (False, 1)
    assert row["vip_xp"] == 0       # a diamond gain adds no VIP exp
    assert _keys(session).count((5, 2008)) >= 2     # balances and items


def test_claim_energy_above_the_cap_is_paid_in_full(reg, hs, session, conn, pid, cfg) -> None:
    cap = int(cfg.xp_for_level(55)["max_energy"])
    _bought(conn, pid, 55, energy=cap, fund_flags=0b1111)
    _call(reg, hs, session, PRIZE, index=4)
    assert session.reply_status == 0
    assert _row(conn, pid)["energy"] == cap + 200


def test_claim_level_short_refused_327943(reg, hs, session, conn, pid) -> None:
    _bought(conn, pid, 24)
    _call(reg, hs, session, PRIZE, index=1)
    assert session.reply_status == 327943
    assert (_row(conn, pid)["fund_flags"], _row(conn, pid)["diamond"]) == (0, 0)
    assert session.outbox == []


def test_claim_unbought_refused_338032(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, level=80, diamond=0)
    _call(reg, hs, session, PRIZE, index=0)
    assert session.reply_status == 338032
    _bought(conn, pid, 80)
    for bad in (6, 99):
        _call(reg, hs, session, PRIZE, index=bad)
        assert session.reply_status == 338032
    # index is uint32 on the wire, so -1 cannot be built as a proto; the
    # handler's own range check is reached with a plain request object
    session.reply_status = 0
    hs[PRIZE](session, SimpleNamespace(index=-1))
    assert session.reply_status == 338032
    row = _row(conn, pid)
    assert (row["fund_flags"], row["diamond"]) == (0, 0)
    assert session.outbox == []


def test_claim_twice_refused_332034(reg, hs, session, conn, pid) -> None:
    _bought(conn, pid, 10)
    _call(reg, hs, session, PRIZE, index=0)
    assert session.reply_status == 0
    session.outbox.clear()
    _call(reg, hs, session, PRIZE, index=0)
    assert session.reply_status == 332034
    assert _row(conn, pid)["diamond"] == 3000
    assert session.outbox == []


def test_sixth_claim_reports_end(reg, hs, session, conn, pid) -> None:
    _bought(conn, pid, 65, fund_flags=0b11111)
    res = _call(reg, hs, session, PRIZE, index=5)
    assert session.reply_status == 0
    assert (res.open_server_end, res.open_server_prize_flags) == (True, 63)
    assert _row(conn, pid)["fund_flags"] == 63


def test_failed_claim_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    _bought(conn, pid, 10)
    before = _item(conn, pid, 802000)

    def boom(*a, **k):
        raise RuntimeError("announce failed")

    monkeypatch.setattr(item, "announce", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, PRIZE, index=0)
    row = _row(conn, pid)
    assert (row["diamond"], row["gold"], row["fund_flags"]) == (0, 0, 0)
    assert _item(conn, pid, 802000) == before
    assert session.outbox == []
