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
