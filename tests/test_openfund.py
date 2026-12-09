"""Wave 18 A1: the launch-fund state (O-W18-7). B4 adds the handlers."""

import subprocess
import sys
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import openfund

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
