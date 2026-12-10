"""Wave 20 B5: gift codes 5_2037 ExchangePackageReq (O-W20-9)."""

import subprocess
import sys
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import giftcode, item
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
NOW = 1_800_000_000
REDEEM = (5, 2037)


class Clock:
    def __init__(self, t: int) -> None:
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
def hs(reg, settings, conn, cfg):
    return giftcode.handlers(reg, settings, conn, cfg, clock=Clock(NOW))


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _call(reg, hs, session, code):
    session.reply_status = 0
    return hs[REDEEM](session, reg.message_class("ExchangePackageReq")(code=code))


def _row(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _item(conn, pid, entry):
    r = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                     (pid, entry)).fetchone()
    return int(r["amount"]) if r else 0


def _used(conn, pid):
    return [tuple(r) for r in conn.execute(
        "SELECT code, used_at FROM gift_codes_used WHERE player_id = ?", (pid,))]


def _prizes(res):
    return [(p.category, p.refer, p.amount) for p in res.prizes]


def test_shipped_code_pays_its_prizes(reg, hs, session, conn, pid) -> None:
    assert set(hs) == {REDEEM}
    before = _row(conn, pid)
    res = _call(reg, hs, session, "LOA2026")
    assert res.status == 0 and session.reply_status == 0
    assert _prizes(res) == [(9, 0, 500), (1, 0, 200000), (20, 1130, 10)]
    row = _row(conn, pid)
    assert int(row["diamond"]) - int(before["diamond"]) == 500
    assert int(row["gold"]) - int(before["gold"]) == 200000
    assert _item(conn, pid, 1130) == 10
    assert _used(conn, pid) == [("LOA2026", NOW)]
    keys = [(svc, cmd) for svc, cmd, _ in session.outbox]
    assert keys, "balance and item pushes are queued"


def test_code_is_trimmed_and_case_insensitive(reg, hs, session, conn, pid) -> None:
    res = _call(reg, hs, session, "  loa2026 \n")
    assert res.status == 0
    assert _used(conn, pid) == [("LOA2026", NOW)]
    assert _call(reg, hs, session, "Loa2026").status == 332546


def test_unknown_code_refused_332547(reg, hs, session, conn, pid) -> None:
    before = _row(conn, pid)
    res = _call(reg, hs, session, "NOPE")
    assert res.status == 332547 and list(res.prizes) == []
    assert _row(conn, pid)["diamond"] == before["diamond"]
    assert _used(conn, pid) == []
    assert session.outbox == []


def test_code_used_twice_refused_332546(reg, hs, session, conn, pid) -> None:
    assert _call(reg, hs, session, "LOA2026").status == 0
    session.outbox.clear()
    diamond = _row(conn, pid)["diamond"]
    res = _call(reg, hs, session, "LOA2026")
    assert res.status == 332546 and list(res.prizes) == []
    assert _row(conn, pid)["diamond"] == diamond
    assert _item(conn, pid, 1130) == 10
    assert session.outbox == []


def test_every_shipped_prize_is_grantable(cfg) -> None:
    assert set(giftcode.CODES) == {"LOA2026"}
    for code, prizes in giftcode.CODES.items():
        assert code == code.strip().upper()
        assert len(item._checked(cfg, prizes)) == len(prizes)


def test_failed_redeem_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    before = _row(conn, pid)

    def boom(*_a, **_k):
        raise RuntimeError("announce failed")

    monkeypatch.setattr(item, "announce", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, "LOA2026")
    row = _row(conn, pid)
    assert (row["diamond"], row["gold"]) == (before["diamond"], before["gold"])
    assert _item(conn, pid, 1130) == 0
    assert _used(conn, pid) == []
    assert session.outbox == []


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.giftcode"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
