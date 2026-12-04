"""Category 60 guild merit 功勋 raises nobility 爵位 (plan B2 Wave 13 A3,
settled 1-3, O-W13-2)."""

import sqlite3
import subprocess
import sys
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
