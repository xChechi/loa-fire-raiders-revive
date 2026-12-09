"""Mystic divination, tavern card 3 (plan B2 Wave 19 B3, O-W19-3/4)."""

import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import divination, item

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
DAY1_10AM = datetime(2026, 11, 25, 10, 0).timestamp()


@pytest.fixture(scope="module")
def cfg():
    c = Config.load(STOCK)
    yield c
    c.close()


def _day_soul_heroes(cfg) -> dict[int, int]:
    return {
        int(r["entry"]): int(r["star"]) for r in cfg.conn("hero_info").execute(
            "SELECT entry, star FROM hero_info WHERE get_in_day_soul = 1"
        )
    }


def _pool(cfg) -> dict[int, list]:
    """gacha_soul_drop rows by group, each group in id order (the order roll walks)."""
    groups: dict[int, list] = {}
    for r in cfg.conn("gacha_soul_drop").execute(
        "SELECT * FROM gacha_soul_drop ORDER BY `group`, id"
    ):
        groups.setdefault(int(r["group"]), []).append(r)
    return groups


class _Forced:
    """An rng whose randrange lands on one chosen row per group: `picks` maps a
    group to the index of the row (in id order) to pay; other groups pay row 0."""

    def __init__(self, cfg, picks: dict[int, int]):
        self.offsets = []
        for group, rows in sorted(_pool(cfg).items()):
            index = picks.get(group, 0)
            self.offsets.append(sum(int(r["weight"]) for r in rows[:index]))
        self.offsets.reverse()

    def randrange(self, total):
        return self.offsets.pop()


def test_use_vip_is_21_as_the_client_computes(cfg) -> None:
    """DataManager:getTavernVip_Function: the first VIP in 1..22 with
    vip_info 20020 = 1, else 9."""
    assert divination.use_vip(cfg) == 21


def test_todays_are_three_distinct_day_soul_heroes(cfg) -> None:
    heroes = _day_soul_heroes(cfg)
    for day in range(30):
        got = divination.todays(cfg, DAY1_10AM + day * 86400)
        assert len(got) == 3
        assert len(set(got)) == 3
        assert all(h in heroes for h in got)


def test_todays_slot_stars_follow_gacha_day_soul(cfg) -> None:
    """Slots 1-2 roll star 1 or 2, slot 3 star 2 or 3; over many days each
    allowed star shows up."""
    heroes = _day_soul_heroes(cfg)
    seen = {1: set(), 2: set(), 3: set()}
    for day in range(200):
        for slot, hero in enumerate(divination.todays(cfg, DAY1_10AM + day * 86400), start=1):
            seen[slot].add(heroes[hero])
    assert seen == {1: {1, 2}, 2: {1, 2}, 3: {2, 3}}


def test_todays_stable_within_the_day_and_turn_at_0500(cfg) -> None:
    day1 = divination.todays(cfg, DAY1_10AM)
    assert divination.todays(cfg, datetime(2026, 11, 25, 23, 59).timestamp()) == day1
    assert divination.todays(cfg, datetime(2026, 11, 26, 4, 59).timestamp()) == day1
    day2 = divination.todays(cfg, datetime(2026, 11, 26, 5, 0).timestamp())
    assert day2 != day1                             # the 05:00 turn (no collision on these days)
    assert divination.todays(cfg, datetime(2026, 11, 26, 18, 0).timestamp()) == day2
    days = {tuple(divination.todays(cfg, DAY1_10AM + d * 86400)) for d in range(10)}
    assert len(days) > 1


def test_week_hero_rotates_monday_0500_over_twelve_rows(cfg) -> None:
    rows = {
        int(r["idx"]): int(r["hero"]) for r in cfg.conn("gacha_week_soul").execute(
            "SELECT idx, hero FROM gacha_week_soul"
        )
    }
    assert len(rows) == 12
    monday = datetime(2026, 11, 23, 5, 0)          # a Monday
    first = divination.week_hero(cfg, monday.timestamp())
    assert divination.week_hero(cfg, (monday + timedelta(days=6, hours=23)).timestamp()) == first
    assert divination.week_hero(cfg, (monday - timedelta(minutes=1)).timestamp()) != first
    heroes = [divination.week_hero(cfg, (monday + timedelta(weeks=w)).timestamp()) for w in range(12)]
    assert sorted(heroes) == sorted(rows.values())
    start = list(rows.values()).index(first)
    assert heroes == [rows[(start + w) % 12 + 1] for w in range(12)]
    assert divination.week_hero(cfg, (monday + timedelta(weeks=12)).timestamp()) == first
    expected_idx = ((monday.date().toordinal() - 1) // 7) % 12 + 1
    assert first == rows[expected_idx]


def test_roll_pays_one_row_per_group_six_drops(cfg) -> None:
    pool = _pool(cfg)
    assert len(pool) == 6
    for _ in range(50):
        rolled = divination.roll(cfg, DAY1_10AM)
        assert len(rolled) == 6
    # Forced to each group's first row, the drops follow the group order.
    rolled = divination.roll(cfg, DAY1_10AM, _Forced(cfg, {}))
    slots = divination.todays(cfg, DAY1_10AM)
    first = [rows[0] for _g, rows in sorted(pool.items())]
    assert first[0]["type"] == 200
    assert (rolled[0].category, rolled[0].amount) == (20, int(first[0]["amount"]))
    for drop, row in zip(rolled[1:], first[1:]):
        if int(row["type"]) == 20:
            assert (drop.category, drop.refer, drop.amount) == (
                20, int(row["item_id"]), int(row["amount"]))
    assert rolled[1] == divination.drops.Drop(30, slots[0], 1)


def test_type_200_pays_the_slot_heros_soul_stone(cfg) -> None:
    pool = _pool(cfg)
    slots = divination.todays(cfg, DAY1_10AM)
    for index, row in enumerate(pool[10000]):
        rolled = divination.roll(cfg, DAY1_10AM, _Forced(cfg, {10000: index}))
        hero = slots[int(row["item_id"]) - 1]
        stone = int(cfg.hero(hero)["item"])
        assert (rolled[0].category, rolled[0].refer, rolled[0].amount) == (
            20, stone, int(row["amount"]))


def test_type_300_pays_the_slot_hero_as_a_hero(cfg) -> None:
    pool = _pool(cfg)
    slots = divination.todays(cfg, DAY1_10AM)
    type_300 = [(i, r) for i, r in enumerate(pool[20000]) if int(r["type"]) == 300]
    assert sorted(int(r["item_id"]) for _i, r in type_300) == [1, 2, 3]
    for index, row in type_300:
        rolled = divination.roll(cfg, DAY1_10AM, _Forced(cfg, {20000: index}))
        k = int(row["item_id"])
        assert (rolled[1].category, rolled[1].refer, rolled[1].amount) == (30, slots[k - 1], 1)


def test_an_unknown_type_raises(cfg, monkeypatch) -> None:
    real = cfg.conn

    class _Conn:
        def __init__(self, inner):
            self.inner = inner

        def execute(self, sql, *args):
            if "gacha_soul_drop" in sql:
                return [{"group": 10000, "type": 999, "item_id": 1, "amount": 1, "weight": 1}]
            return self.inner.execute(sql, *args)

    monkeypatch.setattr(cfg, "conn", lambda name: _Conn(real(name)))
    with pytest.raises(ValueError, match="type 999"):
        divination.roll(cfg, DAY1_10AM)


def test_every_pool_row_maps_to_a_grantable_prize(cfg, tmp_path) -> None:
    """Each row on its own: forced, mapped as O-W19-4 says, and granted on an
    empty player (rolled back after each row)."""
    slots = divination.todays(cfg, DAY1_10AM)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "qa", "qa", guide_id=0)
    checked = 0
    for position, (group, rows) in enumerate(sorted(_pool(cfg).items())):
        for index, row in enumerate(rows):
            drop = divination.roll(cfg, DAY1_10AM, _Forced(cfg, {group: index}))[position]
            kind, k, amount = int(row["type"]), int(row["item_id"]), int(row["amount"])
            if kind == 20:
                expected = (20, k, amount)
            elif kind == 200:
                expected = (20, int(cfg.hero(slots[k - 1])["item"]), amount)
            else:
                assert kind == 300, row["id"]
                expected = (30, slots[k - 1], 1)
            assert (drop.category, drop.refer, drop.amount) == expected, row["id"]
            out = item.grant_prizes(conn, cfg, pid, [expected], commit=False)
            if expected[0] == 30:
                assert len(out["heroes"]) == 1, row["id"]
            else:
                assert (expected[1], expected[2]) in out["items"], row["id"]
            conn.rollback()
            checked += 1
    assert checked == 89


def test_module_imports_in_a_fresh_interpreter() -> None:
    proc = subprocess.run([sys.executable, "-c", "import server.modules.divination"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
