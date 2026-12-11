"""First recharge core (plan B2 Wave 20 A1, O-W20-8): paid = vip_xp > 0 and the
FIRST_DEPOSIT_REWARD preview, which must equal the payment."""

import subprocess
import sys
from pathlib import Path

import pytest

from server.config import Config
from server.modules import firstrecharge

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def cfg():
    c = Config.load(STOCK)
    yield c
    c.close()


class _Cfg:
    """A Config stand-in: one variables value and canned drop rows."""

    def __init__(self, value, groups=(), rows=None):
        self.value, self.groups, self.rows = value, list(groups), rows or {}

    def variable(self, key):
        return self.value if key == firstrecharge.REWARD_KEY else None

    def drop_groups(self, drop_id):
        return self.groups

    def drop_rows(self, group_id):
        return self.rows.get(group_id, [])


def test_reward_is_the_four_drop_900_rows(cfg) -> None:
    assert firstrecharge.reward(cfg) == [
        (20, 800000, 70), (2, 0, 500), (20, 334000, 70), (20, 1120, 10)]


def test_every_drop_900_group_is_deterministic(cfg) -> None:
    """Settled 8: each group has probability 1 and exactly one drop_base row,
    and reward() refuses a drop that breaks either."""
    drop = int(cfg.variable(firstrecharge.REWARD_KEY))
    groups = cfg.drop_groups(drop)
    assert len(groups) == 4
    for group in groups:
        assert float(group["probability"]) == 1.0
        assert len(cfg.drop_rows(int(group["drop_group_id"]))) == 1
    one = {"drop_type": 2, "item_id": 0, "amount": 500, "weight": 1}
    chance = _Cfg("900", [{"drop_group_id": 1, "probability": 0.5}], {1: [one]})
    with pytest.raises(ValueError):
        firstrecharge.reward(chance)
    two = _Cfg("900", [{"drop_group_id": 1, "probability": 1}], {1: [one, one]})
    with pytest.raises(ValueError):
        firstrecharge.reward(two)


def test_reward_missing_variable_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        firstrecharge.reward(_Cfg(None))
    with pytest.raises(KeyError):
        firstrecharge.reward(_Cfg(""))


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.firstrecharge"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- B4: the 5_2329 claim ---------------------------------------------------------

from server.db import connect, create_player  # noqa: E402
from server.modules import item, notify  # noqa: E402
from server.net.registry import Registry  # noqa: E402
from server.net.server import Session  # noqa: E402
from server.settings import Settings  # noqa: E402

CLAIM = (5, 2329)
PACK = [(20, 800000, 70), (2, 0, 500), (20, 334000, 70), (20, 1120, 10)]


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
    return firstrecharge.handlers(reg, settings, conn, cfg)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    s.data["paid_sent"] = False      # A1 seeds it at QueryMyselfRes
    return s


def _call(reg, hs, session):
    session.reply_status = 0
    return hs[CLAIM](session, reg.message_class("FirstRechargeRewardReq")())


def _set(conn, pid, **cols):
    sets = ", ".join(f"{k} = ?" for k in cols)
    conn.execute(f"UPDATE players SET {sets} WHERE id = ?", (*cols.values(), pid))
    conn.commit()


def _row(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _items(conn, pid):
    return {e: int(r["amount"]) if (r := conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, e)).fetchone()) else 0
        for e in (800000, 334000, 1120)}


def test_claim_after_any_vip_xp_pays_drop_900_once(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip_xp=1, energy=0)
    before = _items(conn, pid)
    res = _call(reg, hs, session)
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == PACK
    after = _items(conn, pid)
    assert {e: after[e] - before[e] for e in after} == {800000: 70, 334000: 70, 1120: 10}
    row = _row(conn, pid)
    assert (row["first_recharge_claimed"], row["energy"]) == (1, 500)
    keys = [(s, c) for s, c, _m in session.outbox]
    assert (5, 2008) in keys and (5, 2046) in keys
    # the vip announce carries paid_user, the first change since the seed
    paid = notify.flags_for(["vip", "vip_xp", "paid_user"])
    vip_note = [list(m.data) for s, c, m in session.outbox
                if (s, c) == (5, 2008) and m.ident == notify.IDENT_PLAYER and m.flags == paid]
    assert vip_note == [[0.0, 1.0, 1.0]] and session.data["paid_sent"] is True


def test_claim_pays_500_energy_over_the_cap(reg, hs, session, conn, pid, cfg) -> None:
    cap = int(cfg.xp_for_level(int(_row(conn, pid)["level"]))["max_energy"])
    _set(conn, pid, vip_xp=9000, energy=cap)
    _call(reg, hs, session)
    assert session.reply_status == 0
    assert _row(conn, pid)["energy"] == cap + 500


def test_claim_at_vip_xp_0_refused_339171(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip_xp=0, energy=0)
    before = _items(conn, pid)
    _call(reg, hs, session)
    assert session.reply_status == 339171
    row = _row(conn, pid)
    assert (row["first_recharge_claimed"], row["energy"]) == (0, 0)
    assert _items(conn, pid) == before
    assert session.outbox == []


def test_claim_twice_refused_327967(reg, hs, session, conn, pid) -> None:
    _set(conn, pid, vip_xp=9000, energy=0)
    _call(reg, hs, session)
    assert session.reply_status == 0
    paid = _items(conn, pid)
    session.outbox.clear()
    _call(reg, hs, session)
    assert session.reply_status == 327967
    assert _items(conn, pid) == paid
    assert _row(conn, pid)["energy"] == 500
    assert session.outbox == []


def test_failed_claim_rolls_back(reg, hs, session, conn, pid, monkeypatch) -> None:
    _set(conn, pid, vip_xp=9000, energy=0)
    before = _items(conn, pid)

    def boom(*a, **k):
        raise RuntimeError("announce failed")

    monkeypatch.setattr(item, "announce", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session)
    row = _row(conn, pid)
    assert (row["first_recharge_claimed"], row["energy"]) == (0, 0)
    assert _items(conn, pid) == before
    assert session.outbox == []
    assert session.data["paid_sent"] is False
