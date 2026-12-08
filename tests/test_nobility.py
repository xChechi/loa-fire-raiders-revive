"""Category 60 guild merit 功勋 raises nobility 爵位 (plan B2 Wave 13 A3,
settled 1-3, O-W13-2)."""

import math
import sqlite3
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import nobility, notify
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
    return connect(tmp_path / "player.db")


@pytest.fixture
def pid(conn):
    return create_player(conn, "stefan", "stefan", guide_id=0)


def _stored(conn, pid) -> tuple[int, int]:
    row = conn.execute(
        "SELECT nobility_level, nobility_exp FROM players WHERE id = ?", (pid,)
    ).fetchone()
    return int(row["nobility_level"]), int(row["nobility_exp"])


@pytest.mark.parametrize("module", [
    "server.modules.nobility", "server.modules.item", "server.modules.arena",
    "server.modules.guild", "server.modules.player",
    # Wave 17 rule 14: every nobility consumer of Phase B.
    "server.modules.hero", "server.modules.shop", "server.modules.events",
    "server.modules.train", "server.modules.herotrial", "server.modules.angeltrial",
    "server.modules.goldtrial", "server.modules.mercenary",
])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_add_299_stays_level_0(cfg, conn, pid) -> None:
    change = nobility.add(conn, cfg, pid, 299)
    assert change == {"old": 0, "level": 0, "exp": 299}
    assert _stored(conn, pid) == (0, 299)


def test_add_300_reaches_level_1_exp_0(cfg, conn, pid) -> None:
    change = nobility.add(conn, cfg, pid, 300)
    assert change == {"old": 0, "level": 1, "exp": 0}
    assert _stored(conn, pid) == (1, 0)


def test_add_1800_from_0_reaches_level_2(cfg, conn, pid) -> None:
    """300 (level 0) + 1500 (level 1) = 1800."""
    assert nobility.add(conn, cfg, pid, 1800) == {"old": 0, "level": 2, "exp": 0}
    assert nobility.add(conn, cfg, pid, 1499) == {"old": 2, "level": 2, "exp": 1499}
    assert _stored(conn, pid) == (2, 1499)


def test_add_past_the_top_stops_at_40_exp_0(cfg, conn, pid) -> None:
    """Cumulative merit to level 40 is 12,450,300 (settled 2); level 40 has
    exp 0, so the surplus is dropped and the progress stays 0."""
    change = nobility.add(conn, cfg, pid, 12_450_300 + 777)
    assert change == {"old": 0, "level": 40, "exp": 0}
    assert _stored(conn, pid) == (40, 0)
    assert nobility.add(conn, cfg, pid, 5) == {"old": 40, "level": 40, "exp": 0}


def test_add_commit_false_leaves_the_commit_to_the_caller(cfg, conn, pid) -> None:
    nobility.add(conn, cfg, pid, 300, commit=False)
    conn.rollback()
    assert _stored(conn, pid) == (0, 0)


def test_arena_bonus_level_27_is_0(cfg) -> None:
    for vip in (0, 9, 12, 15):
        assert nobility.arena_bonus(cfg, 27, vip) == 0


def test_arena_bonus_level_28_vip0_1_vip9_2_vip12_3(cfg) -> None:
    """Row 1028 督军: vip0 0 / vip1 9 / vip2 12 → arg0 1 / arg1 2 / arg2 3
    (PlayerInfoPanel.lua:154-182)."""
    assert [nobility.arena_bonus(cfg, 28, v) for v in (0, 8, 9, 11, 12, 15)] == [
        1, 1, 2, 2, 3, 3]
    assert nobility.arena_bonus(cfg, 40, 0) == 1


def test_announce_pushes_2008_and_2468_on_level_up(reg, cfg, conn, pid) -> None:
    session = Session(writer=None, peer="t", bound_port=0)
    change = nobility.add(conn, cfg, pid, 1800)
    nobility.announce(reg, session, change)
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008), (5, 2468)]
    note, up = session.outbox[0][2], session.outbox[1][2]
    assert note.ident == notify.IDENT_PLAYER
    assert note.flags == notify.flags_for(["nobility_level", "nobility_exp"])
    assert list(note.data) == [2.0, 0.0]
    assert type(up) is reg.message_class("NobilityLevelUpNotify")
    assert (up.oldLevel, up.newLevel) == (0, 2)

    session.outbox.clear()
    nobility.announce(reg, session, nobility.add(conn, cfg, pid, 10))
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008)]
    assert list(session.outbox[0][2].data) == [2.0, 10.0]


def test_missing_level_row_raises(tmp_path) -> None:
    """Levels must run 0..N contiguously; a gap names the missing level."""
    split = tmp_path / "split"
    split.mkdir()
    db = sqlite3.connect(split / "nobility_level_info.db")
    db.execute("CREATE TABLE nobility_level_info (entry INTEGER, level INTEGER,"
               " exp INTEGER, effect_type INTEGER)")
    db.executemany("INSERT INTO nobility_level_info VALUES (?, ?, ?, ?)",
                   [(1000, 0, 300, 0), (1001, 1, 1500, 1), (1003, 3, 0, 1)])
    db.commit()
    db.close()
    bad = Config(split)
    try:
        with pytest.raises(KeyError, match="level 2"):
            nobility.rows(bad)
    finally:
        bad.close()


# --- Wave 17 A2: effect values by the Hall of Merit tier rule ------------------

def test_tier_rule_matches_the_tip(cfg) -> None:
    """BanneretItemTip.lua:63-89: line k exists when k == 0 or vip<k> != 0;
    the green line is the last existing one with vip >= vip<k>."""
    table = nobility.rows(cfg)
    assert [nobility.tier(table[3], v) for v in (0, 2, 5)] == [2, 3, 4]
    assert [nobility.tier(table[3], v) for v in (1, 4, 15)] == [2, 3, 4]
    assert [nobility.tier(table[4], v) for v in (0, 6)] == [
        Fraction(9, 10), Fraction(8, 10)]
    assert [nobility.tier(table[26], v) for v in (9, 10)] == [300, 600]
    assert all(type(nobility.tier(table[lvl], 0)) is Fraction for lvl in (3, 4, 26))


def test_effects_add_up_across_levels(cfg) -> None:
    """O-W17-1: level 1 (HP +200) and level 17 (HP +400) both count from 17."""
    assert nobility.hero_bonus(cfg, 16)["max_hp"] == 200
    assert nobility.hero_bonus(cfg, 17)["max_hp"] == 600
    assert nobility.effect(cfg, 2, 0, nobility.EFFECT_SHOP_SLOTS) == 0
    assert nobility.effect(cfg, 3, 0, nobility.EFFECT_SHOP_SLOTS) == 2
    assert nobility.effect(cfg, 40, 6, nobility.EFFECT_SHOP_DISCOUNT) == Fraction(8, 10)


def test_hero_bonus_maps_attack_and_defence_to_both_fields(cfg) -> None:
    assert nobility.hero_bonus(cfg, 0) == {}
    assert nobility.hero_bonus(cfg, 6) == {
        "max_hp": 200, "agility": 50, "power": 80, "magic": 80,
        "defence": 80, "magic_defence": 80,
    }
    # A caller adding into the result does not change the memo.
    nobility.hero_bonus(cfg, 6)["max_hp"] += 1
    assert nobility.hero_bonus(cfg, 6)["max_hp"] == 200


def test_attr_map_equals_signet() -> None:
    from server.modules import signet
    assert nobility.ATTR_FIELDS == signet.ATTR_FIELDS


def test_missing_effect_type_raises(cfg) -> None:
    with pytest.raises(KeyError, match="effect_type 99"):
        nobility.effect(cfg, 40, 0, 99)
    with pytest.raises(KeyError, match="effect_type 99"):
        nobility.reached(cfg, 40, 99)


def test_gift_event(cfg) -> None:
    assert [nobility.gift_event(cfg, lvl) for lvl in (0, 1, 27, 40)] == [
        0, 20000, 20070, 52000]


def _drop_lines(cfg, drop_id: int) -> list[dict]:
    out = []
    for group in cfg.drop_groups(drop_id):
        out += cfg.drop_rows(int(group["drop_group_id"]))
    return out


def _stock_amounts(cfg) -> dict[int, set[int]]:
    """The stock amounts each share type multiplies (plan rows 7, 8, 23-25)."""
    from server.modules import item
    out = {t: set() for t in (4, 5, 11, 12, 13)}
    for stage in cfg.conn("herotrials_stage_info").execute(
            "SELECT * FROM herotrials_stage_info"):
        for col in ("one_star_drops", "two_star_drops", "three_star_drops"):
            for line in _drop_lines(cfg, int(stage[col] or 0)):
                if line["item_id"] == 1120:      # 大经验药水
                    out[4].add(line["amount"])
                elif line["item_id"] == 1300:    # 精英扫荡券
                    out[5].add(line["amount"])
    for level in cfg.conn("angeltrials_level_info").execute(
            "SELECT * FROM angeltrials_level_info"):
        for line in _drop_lines(cfg, int(level["angel_advance_free_drop"] or 0)):
            if line["drop_type"] == item.CATEGORY_GOLD:
                out[11].add(line["amount"])
            elif line["drop_type"] == item.CATEGORY_ANGEL_TRY_COIN:
                out[12].add(line["amount"])
    out[13] = {int(r["gold"]) for r in cfg.gold_trails_prizes()}
    return out


def test_share_rounds_like_the_client(cfg) -> None:
    """Rule 18: amount + floor(amount × arg) in exact arithmetic, as
    GoldTryAwardItem.lua:127-132 draws it; floats give 114 for 100 at 0.15."""
    def share(amount, rate):
        return amount + math.floor(amount * rate)

    table = nobility.rows(cfg)
    assert share(100, nobility.tier(table[23], 0)) == 115
    assert share(12, nobility.tier(table[7], 0)) == 13

    amounts = _stock_amounts(cfg)
    # The stock goddess free drops pay only item 1900 女神进阶石: no gold
    # and no category 52 lines, so types 11 and 12 have no stock amount.
    assert amounts[4] and amounts[5] and amounts[13]
    pairs = 0
    for etype, values in amounts.items():
        row = next(r for r in table if int(r["effect_type"]) == etype)
        drawn = {Fraction(str(row[f"arg{k}"])) for k in range(4)
                 if k == 0 or int(row[f"vip{k}"]) != 0}
        rates = {nobility.effect(cfg, 40, vip, etype) for vip in range(16)}
        assert rates == drawn
        for rate in rates:
            for amount in values:
                assert share(amount, rate) == amount + math.floor(
                    Fraction(amount) * Fraction(str(rate))), (etype, amount, rate)
                pairs += 1
    assert pairs > 0
