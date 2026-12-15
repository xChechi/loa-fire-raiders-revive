import sqlite3
from pathlib import Path

import pytest

from server import db as server_db
from server.db import connect, create_player, find_player

STOCK = Path(".stock")


def test_connect_creates_the_file_and_the_tables(tmp_path: Path) -> None:
    db = tmp_path / "nested" / "player.db"
    conn = connect(db)
    assert db.exists()
    names = {
        row["name"]
        for row in conn.execute("select name from sqlite_master where type='table'")
    }
    assert {"players", "heroes", "angels", "items"} <= names


def test_create_and_find_player(tmp_path: Path) -> None:
    conn = connect(tmp_path / "player.db")
    assert find_player(conn, "stefan") is None

    pid = create_player(conn, "stefan", "Stefan", guide_id=0)

    row = find_player(conn, "stefan")
    assert row is not None
    assert row["id"] == pid
    assert row["username"] == "stefan"
    assert row["nickname"] == "Stefan"
    assert row["level"] == 1
    assert row["guide_id"] == 0
    assert row["created_at"] is not None


def test_create_player_is_rejected_twice(tmp_path: Path) -> None:
    import sqlite3

    conn = connect(tmp_path / "player.db")
    create_player(conn, "stefan", "Stefan", guide_id=0)
    try:
        create_player(conn, "stefan", "Stefan", guide_id=0)
    except sqlite3.IntegrityError:
        pass
    else:
        raise AssertionError("username must be unique")


def test_energy_at_column_is_added_to_an_old_database(tmp_path: Path) -> None:
    """Additive migration only: a Plan A player.db must open and keep its row."""
    import sqlite3

    from server.db import PLAN_A_SCHEMA_PROBE

    path = tmp_path / "player.db"
    raw = sqlite3.connect(path)
    raw.executescript(PLAN_A_SCHEMA_PROBE)
    raw.execute(
        "INSERT INTO players (username, nickname, level, xp, gold, diamond, vip,"
        " energy, max_energy, avatar, guide_id, created_at)"
        " VALUES ('stefan', 'Stefan', 7, 310, 1234, 55, 1, 48, 72, 3, 10041,"
        " '2026-10-21T12:31:00+00:00')"
    )
    raw.commit()
    raw.close()

    conn = connect(path)
    row = find_player(conn, "stefan")
    assert row is not None
    # Every Plan A column survives untouched.
    assert (row["nickname"], row["level"], row["xp"], row["gold"]) == (
        "Stefan", 7, 310, 1234
    )
    assert (row["diamond"], row["vip"], row["energy"], row["max_energy"]) == (
        55, 1, 48, 72
    )
    assert int(row["avatar"]) == 3
    assert int(row["guide_id"]) == 10041
    assert row["created_at"] == "2026-10-21T12:31:00+00:00"
    # The columns added after Plan A carry their defaults.
    assert int(row["energy_at"]) == 0
    assert int(row["last_level"]) == 0
    assert int(row["gold_single_draws"]) == 0
    assert int(row["diamond_single_draws"]) == 0


def test_refresh_energy_regenerates_one_per_360_seconds(tmp_path: Path) -> None:
    from server.config import Config
    from server.db import refresh_energy

    cfg = Config.load(STOCK)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute(
        "UPDATE players SET energy = 40, energy_at = 1000 WHERE id = ?", (pid,)
    )
    conn.commit()

    row = refresh_energy(conn, cfg, find_player(conn, "stefan"), now=1000 + 3 * 360)
    assert int(row["energy"]) == 43
    assert int(row["energy_at"]) == 1000 + 3 * 360
    # No regeneration before a whole cycle has elapsed, and the remainder of a
    # partial cycle is not thrown away.
    row = refresh_energy(conn, cfg, row, now=1000 + 3 * 360 + 359)
    assert int(row["energy"]) == 43
    assert int(row["energy_at"]) == 1000 + 3 * 360
    row = refresh_energy(conn, cfg, row, now=1000 + 3 * 360 + 360)
    assert int(row["energy"]) == 44
    cfg.close()


def test_refresh_energy_clamps_at_the_level_cap(tmp_path: Path) -> None:
    from server.config import Config
    from server.db import refresh_energy

    cfg = Config.load(STOCK)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET energy = 59, energy_at = 0 WHERE id = ?", (pid,))
    conn.commit()
    row = refresh_energy(conn, cfg, find_player(conn, "stefan"), now=100_000)
    assert int(row["energy"]) == 60          # xp_for_level lvl 1 max_energy
    assert int(row["max_energy"]) == 60
    # At the cap the clock moves with the player: no credit accumulates.
    assert int(row["energy_at"]) == 100_000
    cfg.close()


def test_refresh_energy_keeps_energy_above_the_cap_and_adds_none(tmp_path: Path) -> None:
    """Prize and bought energy may pass the cap (GameResourcePanel.lua:189 shows
    energy/max_energy unclamped, StrengthUI.lua:292 only stops buying above
    2400). Regeneration adds nothing while above the cap and never cuts it."""
    from server.config import Config
    from server.db import refresh_energy

    cfg = Config.load(STOCK)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET energy = 140, energy_at = 0 WHERE id = ?", (pid,))
    conn.commit()
    row = refresh_energy(conn, cfg, find_player(conn, "stefan"), now=100_000)
    assert int(row["energy"]) == 140
    assert int(row["max_energy"]) == 60
    assert int(row["energy_at"]) == 100_000
    cfg.close()


def test_a_level_up_never_cuts_energy_above_the_cap(tmp_path: Path) -> None:
    from server.config import Config
    from server.db import add_player_xp

    cfg = Config.load(STOCK)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET energy = 140 WHERE id = ?", (pid,))
    conn.commit()
    need = int(cfg.xp_for_level(1)["player_xp_for_next_level"])
    change = add_player_xp(conn, cfg, pid, need)
    assert change["after"][0] == 2
    assert int(find_player(conn, "stefan")["energy"]) == 140
    cfg.close()


def test_max_energy_follows_the_player_level(tmp_path: Path) -> None:
    from server.config import Config
    from server.db import refresh_energy

    cfg = Config.load(STOCK)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 3 WHERE id = ?", (pid,))
    conn.commit()
    row = refresh_energy(conn, cfg, find_player(conn, "stefan"), now=0)
    assert int(row["max_energy"]) == 64      # xp_for_level lvl 3
    cfg.close()


def test_refresh_energy_keeps_the_stored_cap_for_a_level_config_does_not_know(
    tmp_path: Path,
) -> None:
    """xp_for_level stops at 105; a lookup past it returns None (Config rule),
    and then the stored max_energy is the cap instead of a crash."""
    from server.config import Config
    from server.db import refresh_energy

    cfg = Config.load(STOCK)
    assert cfg.xp_for_level(9999) is None
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute(
        "UPDATE players SET level = 9999, energy = 40, max_energy = 70,"
        " energy_at = 1000 WHERE id = ?", (pid,)
    )
    conn.commit()
    row = refresh_energy(conn, cfg, find_player(conn, "stefan"), now=1000 + 360)
    assert int(row["max_energy"]) == 70
    assert int(row["energy"]) == 41
    cfg.close()


def test_spend_energy_never_goes_below_zero(tmp_path: Path) -> None:
    from server.db import spend_energy

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    spend_energy(conn, pid, 12)
    assert int(find_player(conn, "stefan")["energy"]) == 48
    spend_energy(conn, pid, 500)
    assert int(find_player(conn, "stefan")["energy"]) == 0


def test_add_energy_stops_at_the_level_cap(tmp_path: Path) -> None:
    from server.config import Config
    from server.db import add_energy

    cfg = Config.load(STOCK)
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET energy = 50 WHERE id = ?", (pid,))
    conn.commit()
    add_energy(conn, cfg, pid, 4)
    assert int(find_player(conn, "stefan")["energy"]) == 54
    add_energy(conn, cfg, pid, 100)
    assert int(find_player(conn, "stefan")["energy"]) == 60
    cfg.close()


def _at_350_of_152(tmp_path: Path, cfg):
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    cap_level = next(
        lvl for lvl in range(1, 106) if int(cfg.xp_for_level(lvl)["max_energy"]) == 152
    )
    conn.execute(
        "UPDATE players SET level = ?, energy = 350, max_energy = 152, energy_at = 0"
        " WHERE id = ?", (cap_level, pid),
    )
    conn.commit()
    return conn, pid


def test_energy_reward_above_the_cap_is_not_lost(tmp_path: Path) -> None:
    """Run 25 row 10: carnival 40100 (+100) claimed at 350/152 left 152. A
    capped grant adds nothing above the cap but never cuts what is there."""
    from server.config import Config
    from server.db import add_energy, refresh_energy

    cfg = Config.load(STOCK)
    conn, pid = _at_350_of_152(tmp_path, cfg)
    add_energy(conn, cfg, pid, 100)
    assert int(find_player(conn, "stefan")["energy"]) == 350
    # Regeneration still adds nothing above the cap.
    row = refresh_energy(conn, cfg, find_player(conn, "stefan"), now=100_000)
    assert int(row["energy"]) == 350
    cfg.close()


def test_over_cap_prize_above_the_cap_adds_in_full(tmp_path: Path) -> None:
    """The kind-4 lunch / dinner prize (over_cap) is paid in full (run 11)."""
    from server.config import Config
    from server.db import add_energy

    cfg = Config.load(STOCK)
    conn, pid = _at_350_of_152(tmp_path, cfg)
    add_energy(conn, cfg, pid, 100, over_cap=True)
    assert int(find_player(conn, "stefan")["energy"]) == 450
    cfg.close()


def test_grant_item_adds_to_the_same_entry(tmp_path) -> None:
    from server.db import connect, create_player, grant_item, items_of

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    assert grant_item(conn, pid, 1100, 3) == 3
    assert grant_item(conn, pid, 1100, 2) == 5
    assert grant_item(conn, pid, 10000, 2) == 2
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        1100: 5, 10000: 2
    }


def test_upsert_level_keeps_the_best_star_and_counts_plays(tmp_path) -> None:
    from server.db import connect, create_player, level_progress, upsert_level

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    upsert_level(conn, pid, 10000, star=2, count_delta=1)
    row = level_progress(conn, pid, 10000)
    assert (int(row["star"]), int(row["count"])) == (2, 1)
    upsert_level(conn, pid, 10000, star=1, count_delta=1)
    row = level_progress(conn, pid, 10000)
    assert (int(row["star"]), int(row["count"])) == (2, 2)   # 1 does not beat 2
    upsert_level(conn, pid, 10000, star=3, count_delta=0)
    assert int(level_progress(conn, pid, 10000)["star"]) == 3


def test_chapter_award_is_remembered(tmp_path) -> None:
    from server.db import chapters_of, connect, create_player, set_chapter_award

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    set_chapter_award(conn, pid, 10000, 1)
    set_chapter_award(conn, pid, 10000, 1)
    assert [(int(r["chapter"]), int(r["award"])) for r in chapters_of(conn, pid)] == [
        (10000, 1)
    ]


def test_wave1_tables_exist(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    names = {
        row["name"]
        for row in conn.execute("select name from sqlite_master where type='table'")
    }
    assert {"mails", "checkins", "events", "stores"} <= names
    indexes = {
        row["name"]
        for row in conn.execute("select name from sqlite_master where type='index'")
    }
    assert "angels_player_entry" in indexes
    players = {r["name"] for r in conn.execute("PRAGMA table_info(players)")}
    assert {
        "login_award", "login_days", "last_login_day", "daily_day",
        "buy_energy_used", "buy_gold_used",
    } <= players


def test_hero_items_default_to_six_zeros(tmp_path) -> None:
    from server.db import grant_hero, heroes_of, set_hero_items

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    hid = grant_hero(conn, pid, 100000, quality=10)
    row = heroes_of(conn, pid)[0]
    assert [int(row[f"item{i}"]) for i in range(6)] == [0] * 6
    set_hero_items(conn, hid, [10000, 0, 0, 0, 0, 11170])
    row = heroes_of(conn, pid)[0]
    assert [int(row[f"item{i}"]) for i in range(6)] == [10000, 0, 0, 0, 0, 11170]


def test_b1_world_migrates_without_loss(tmp_path) -> None:
    """A B1 player.db (Plan A players + a heroes row with quality) opens, keeps
    its rows, and the Wave 1 columns read their defaults."""
    import sqlite3

    from server.db import PLAN_A_SCHEMA_PROBE, heroes_of

    path = tmp_path / "player.db"
    raw = sqlite3.connect(path)
    raw.executescript(PLAN_A_SCHEMA_PROBE)
    raw.executescript(
        "CREATE TABLE heroes (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " player_id INTEGER NOT NULL REFERENCES players(id), entry INTEGER NOT NULL,"
        " star INTEGER NOT NULL DEFAULT 1, level INTEGER NOT NULL DEFAULT 1,"
        " xp INTEGER NOT NULL DEFAULT 0, quality INTEGER NOT NULL DEFAULT 0);"
    )
    raw.execute(
        "INSERT INTO players (username, nickname, level, xp, gold, diamond, vip,"
        " energy, max_energy, avatar, guide_id, created_at)"
        " VALUES ('stefan', 'Stefan', 2, 15, 900, 30, 0, 50, 62, 1, 10180,"
        " '2026-11-24T08:00:00+00:00')"
    )
    raw.execute(
        "INSERT INTO heroes (player_id, entry, star, level, xp, quality)"
        " VALUES (1, 100000, 2, 3, 40, 10)"
    )
    raw.commit()
    raw.close()

    conn = connect(path)
    row = find_player(conn, "stefan")
    assert (row["nickname"], row["level"], row["xp"], row["gold"]) == (
        "Stefan", 2, 15, 900
    )
    assert int(row["guide_id"]) == 10180
    for column in ("login_award", "login_days", "buy_energy_used", "buy_gold_used"):
        assert int(row[column]) == 0
    assert row["last_login_day"] == ""
    assert row["daily_day"] == ""
    hero = heroes_of(conn, int(row["id"]))[0]
    assert (hero["entry"], hero["star"], hero["level"], hero["xp"], hero["quality"]) == (
        100000, 2, 3, 40, 10
    )
    assert [int(hero[f"item{i}"]) for i in range(6)] == [0] * 6


def test_stage3_fresh_char_world_opens(tmp_path) -> None:
    """Every kept world must still load. A COPY is opened, never the original."""
    import shutil

    import pytest

    src = Path("data") / "player.db.stage3-fresh-char"
    if not src.exists():
        pytest.skip("data/player.db.stage3-fresh-char is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    conn = connect(copy)
    assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] >= 1
    conn.close()


def test_take_item_refuses_more_than_owned_and_writes_nothing(tmp_path) -> None:
    import pytest

    from server.db import grant_item, items_of, take_item

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_item(conn, pid, 500000, 10)
    with pytest.raises(ValueError):
        take_item(conn, pid, 500000, 11)
    with pytest.raises(ValueError):
        take_item(conn, pid, 10000, 1)          # never owned
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        500000: 10
    }
    assert take_item(conn, pid, 500000, 4) == 6
    assert take_item(conn, pid, 500000, 6) == 0


def test_take_item_to_zero_removes_the_stock(tmp_path) -> None:
    """RoleData:updateItemNum drops a stock whose amount reaches 0
    (RoleData.lua:1275-1287), but the login parse keeps every ClientStock it is
    sent (RoleData.lua:1021-1024), so a row left at 0 would come back as an
    empty bag slot after a relaunch."""
    from server.db import grant_item, items_of, take_item

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_item(conn, pid, 500000, 10)
    grant_item(conn, pid, 10000, 1)
    assert take_item(conn, pid, 500000, 10) == 0
    assert [int(r["entry"]) for r in items_of(conn, pid)] == [10000]
    assert grant_item(conn, pid, 500000, 3) == 3


def test_take_item_without_commit_rolls_back(tmp_path) -> None:
    from server.db import grant_item, items_of, take_item

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_item(conn, pid, 500000, 10)
    assert take_item(conn, pid, 500000, 4, commit=False) == 6
    conn.rollback()
    assert {int(r["entry"]): int(r["amount"]) for r in items_of(conn, pid)} == {
        500000: 10
    }


def test_spend_refuses_and_writes_nothing(tmp_path) -> None:
    import pytest

    from server.db import spend

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=20)
    with pytest.raises(ValueError):
        spend(conn, pid, gold=500, diamond=21)   # diamond short: gold not taken
    with pytest.raises(ValueError):
        spend(conn, pid, gold=1001)
    row = find_player(conn, "stefan")
    assert (int(row["gold"]), int(row["diamond"])) == (1000, 20)
    spend(conn, pid, gold=400, diamond=5)
    row = find_player(conn, "stefan")
    assert (int(row["gold"]), int(row["diamond"])) == (600, 15)


def test_ensure_today_resets_daily_counters_once(tmp_path) -> None:
    from server.db import ensure_today

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute(
        "UPDATE players SET buy_energy_used = 2, buy_gold_used = 3,"
        " daily_day = '2026-11-23' WHERE id = ?", (pid,)
    )
    conn.commit()
    ensure_today(conn, pid, "2026-11-24")
    row = find_player(conn, "stefan")
    assert (int(row["buy_energy_used"]), int(row["buy_gold_used"])) == (0, 0)
    assert row["daily_day"] == "2026-11-24"
    # A purchase later the same day is not wiped by a second call.
    conn.execute("UPDATE players SET buy_energy_used = 1 WHERE id = ?", (pid,))
    conn.commit()
    ensure_today(conn, pid, "2026-11-24")
    assert int(find_player(conn, "stefan")["buy_energy_used"]) == 1


def test_angels_unique_per_player_entry(tmp_path) -> None:
    import sqlite3

    import pytest

    from server.db import angels_of, grant_angel

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    aid = grant_angel(conn, pid, 500000, level=1, star=1)
    rows = angels_of(conn, pid)
    assert [(int(r["id"]), int(r["angel_entry"]), int(r["level"]), int(r["star"]))
            for r in rows] == [(aid, 500000, 1, 1)]
    with pytest.raises(sqlite3.IntegrityError):
        grant_angel(conn, pid, 500000, level=1, star=1)
    assert len(angels_of(conn, pid)) == 1


def test_day_key_rolls_at_5am() -> None:
    """O-W2-1: the free draw, daily tasks and angel trials roll at 05:00 local
    (z00512 每日5:00后首抽免费, Language_cn.lua:696)."""
    from datetime import datetime

    from server.db import day_key

    assert day_key(5, datetime(2026, 11, 25, 4, 59).timestamp()) == "2026-11-24"
    assert day_key(5, datetime(2026, 11, 25, 5, 0).timestamp()) == "2026-11-25"
    assert day_key(0, datetime(2026, 11, 25, 0, 0).timestamp()) == "2026-11-25"


def test_add_angel_xp_moved_to_db_matches_level_out(tmp_path) -> None:
    """level_out's angel xp now lives in db.add_angel_xp (Wave 2 A4), shared
    with training. 20 + 30 = 50 xp take a level-1 angel to level 3."""
    from server import db
    from server.config import Config
    from server.modules import level

    assert not hasattr(level, "_add_angel_xp")
    cfg = Config.load(STOCK)
    try:
        conn = connect(tmp_path / "player.db")
        pid = create_player(conn, "stefan", "stefan", guide_id=0)
        assert db.add_angel_xp(conn, cfg, pid, 0, 50) is None
        assert db.add_angel_xp(conn, cfg, pid, 500000, 50) is None   # not owned
        db.grant_angel(conn, pid, 500000, level=1, star=1)
        assert db.add_angel_xp(conn, cfg, pid, 500000, 55) == (3, 5)
        row = conn.execute("SELECT level, exp FROM angels WHERE player_id = ?", (pid,)).fetchone()
        assert (int(row["level"]), int(row["exp"])) == (3, 5)
    finally:
        cfg.close()


def test_add_hero_xp_holds_a_capped_hero_at_need_minus_one(tmp_path) -> None:
    """Run 38a N-01 (EXP 252287/252000 at level 72): a fight's xp at the cap
    of xp_for_level(player level).hero_max_level stops at need - 1, the
    "full" state training already holds (O-W2-9), instead of piling past
    the bar. A hero below the cap still levels up to it first."""
    from server import db
    from server.config import Config

    cfg = Config.load(STOCK)
    try:
        conn = connect(tmp_path / "player.db")
        pid = create_player(conn, "stefan", "stefan", guide_id=0)
        cap = int(cfg.xp_for_level(1)["hero_max_level"])
        need = int(cfg.xp_for_level(cap)["hero_xp_for_next_level"])
        assert need > 1
        capped = db.grant_hero(conn, pid, 100000, 10, level=cap, xp=0)
        assert db.add_hero_xp(conn, cfg, pid, [100000], need * 5) == [(100000, cap, need - 1)]
        # an already over-full row (banked by the old code) is brought back too
        conn.execute("UPDATE heroes SET xp = ? WHERE id = ?", (need + 287, capped))
        assert db.add_hero_xp(conn, cfg, pid, [100000], 1) == [(100000, cap, need - 1)]
        low = db.grant_hero(conn, pid, 100010, 10, level=1, xp=0)
        total = sum(int(cfg.xp_for_level(lv)["hero_xp_for_next_level"]) for lv in range(1, cap))
        assert db.add_hero_xp(conn, cfg, pid, [100010], total + need * 3) == [
            (100010, cap, need - 1)]
        row = conn.execute("SELECT level, xp FROM heroes WHERE id = ?", (low,)).fetchone()
        assert (int(row["level"]), int(row["xp"])) == (cap, need - 1)
    finally:
        cfg.close()


def test_settle_stored_hero_xp_repairs_a_banked_row(tmp_path) -> None:
    """Run 38b N-03: a row the pre-N-01 code banked past its bar (EXP
    252287/252000) is settled without waiting for the next xp grant: at the
    cap to need - 1, below the cap levelled up as the next grant would.
    In-range rows are left untouched."""
    from server import db
    from server.config import Config

    cfg = Config.load(STOCK)
    try:
        conn = connect(tmp_path / "player.db")
        pid = create_player(conn, "stefan", "stefan", guide_id=0)
        cap = int(cfg.xp_for_level(1)["hero_max_level"])
        need = int(cfg.xp_for_level(cap)["hero_xp_for_next_level"])
        capped = db.grant_hero(conn, pid, 100000, 10, level=cap, xp=0)
        conn.execute("UPDATE heroes SET xp = ? WHERE id = ?", (need + 287, capped))
        fine = db.grant_hero(conn, pid, 100010, 10, level=cap, xp=need - 5)
        conn.commit()
        assert db.settle_stored_hero_xp(conn, cfg, pid) == 1
        rows = {int(r["id"]): (int(r["level"]), int(r["xp"]))
                for r in conn.execute("SELECT id, level, xp FROM heroes")}
        assert rows[capped] == (cap, need - 1)
        assert rows[fine] == (cap, need - 5)
        assert db.settle_stored_hero_xp(conn, cfg, pid) == 0
        assert cap > 2   # player level 1 caps heroes at 10 in the stock tables
        need1 = int(cfg.xp_for_level(1)["hero_xp_for_next_level"])
        low = db.grant_hero(conn, pid, 100020, 10, level=1, xp=0)
        conn.execute("UPDATE heroes SET xp = ? WHERE id = ?", (need1 + 3, low))
        assert db.settle_stored_hero_xp(conn, cfg, pid) == 1
        row = conn.execute("SELECT level, xp FROM heroes WHERE id = ?", (low,)).fetchone()
        assert (int(row["level"]), int(row["xp"])) == (2, 3)
    finally:
        cfg.close()


def test_trains_table_exists(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(trains)")}
    assert cols == {
        "player_id", "train", "quality", "refer_type", "refer_id", "cal_time", "addxp"
    }


# --- Wave 2 A6: Phase B groundwork -----------------------------------------

WAVE2_PLAYER_COLUMNS = {
    "last_elite",
    "mystery_energy", "mystery_appear", "mystery_stay", "mystery_day", "mystery_shown",
    "energy_use",
    "gold_trails_times", "gold_trails_best", "gold_trails_prize", "gold_trails_day",
    "herotrials_zs", "herotrials_fs", "herotrials_ss",
    "herotrials_zs_cd", "herotrials_fs_cd", "herotrials_ss_cd", "herotrials_day",
}


def test_wave2_tables_and_columns_exist(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    players = {r["name"]: r for r in conn.execute("PRAGMA table_info(players)")}
    assert WAVE2_PLAYER_COLUMNS <= set(players)
    for name in WAVE2_PLAYER_COLUMNS:
        text = name.endswith("_day")
        assert players[name]["type"] == ("TEXT" if text else "INTEGER"), name
        assert players[name]["notnull"] == 1, name
        assert players[name]["dflt_value"] == ("''" if text else "0"), name
    angels = {r["name"]: r for r in conn.execute("PRAGMA table_info(angels)")}
    for name in ("spell0_lv", "spell1_lv", *(f"aura{i}_lv" for i in range(6))):
        assert angels[name]["dflt_value"] == "1", name
    events = {r["name"]: r for r in conn.execute("PRAGMA table_info(events)")}
    assert events["day"]["dflt_value"] == "''"
    runes = {r["name"] for r in conn.execute("PRAGMA table_info(runes)")}
    assert runes == {"player_id", "hero", "idx", "level", "rune_val"}
    trials = {r["name"] for r in conn.execute("PRAGMA table_info(angeltrials)")}
    assert trials == {
        "player_id", "opened", "level", "points", "stars", "crash_level",
        "treasure_cum_count", "flag", "day", "buffs", "units", "pending",
        "best_level",
    }
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO angeltrials (player_id) VALUES (?)", (pid,))
    conn.execute("INSERT INTO runes (player_id, hero, idx) VALUES (?, 100000, 0)", (pid,))
    trial = conn.execute("SELECT * FROM angeltrials").fetchone()
    assert (trial["opened"], trial["level"], trial["day"]) == (0, 0, "")
    assert (trial["buffs"], trial["units"], trial["pending"]) == ("[]", "[]", "{}")
    rune = conn.execute("SELECT * FROM runes").fetchone()
    assert (rune["level"], rune["rune_val"]) == (0, 0)


def test_wave1_world_migrates_without_loss(tmp_path) -> None:
    """The Wave 1 world kept before the boss diagnosis opens in a COPY, keeps
    every row of every table, and reads the Wave 2 defaults."""
    import shutil
    import sqlite3

    import pytest

    src = Path("data") / "player.db.pre-boss-diag"
    if not src.exists():
        pytest.skip("data/player.db.pre-boss-diag is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    player = conn.execute("SELECT * FROM players ORDER BY id").fetchone()
    assert int(player["last_elite"]) == 0
    assert player["mystery_day"] == "" and player["gold_trails_day"] == ""
    assert int(player["herotrials_zs_cd"]) == 0
    for angel in conn.execute("SELECT * FROM angels"):
        assert [int(angel[f"aura{i}_lv"]) for i in range(6)] == [1] * 6
    assert {r[0] for r in conn.execute("SELECT day FROM events")} <= {""}
    conn.close()


LEGENDS_COLUMNS = {
    "legends_energy", "legends_appear", "legends_stay", "legends_shown", "legends_day",
    "legends_item",
}


def test_legends_columns_added(tmp_path) -> None:
    # Plan B2 Wave 3 A3: the celestial merchant's (store 7) own counters.
    conn = connect(tmp_path / "player.db")
    players = {r["name"]: r for r in conn.execute("PRAGMA table_info(players)")}
    assert LEGENDS_COLUMNS <= set(players)
    for name in LEGENDS_COLUMNS:
        text = name.endswith("_day")
        assert players[name]["type"] == ("TEXT" if text else "INTEGER"), name
        assert players[name]["notnull"] == 1, name
        assert players[name]["dflt_value"] == ("''" if text else "0"), name
    conn.close()


# --- Wave 3 A5: the Phase B schema --------------------------------------------

WAVE3_PLAYER_COLUMNS = {
    "last_signet", "signet_cnt_used", "signet_cnt_at", "signet_buy_cnt", "signet_essence",
    "signet_day", "pet_money", "mojun_times", "mojun_day",
    "last_god_level", "last_god_chest", "god_cd_until", "god_reset_used",
    "god_clean_used", "god_is_draw", "god_day", "artifact_smelt", "artifact_init",
}
WAVE3_HERO_COLUMNS = {"breakthrough_level", "breakthrough_score", "transmigrate_level"}
WAVE3_ANGEL_COLUMNS = {"advance_level", "advance_score", "glory_level", "glory_star"}
WAVE3_TABLES = {
    "hero_develop": {"player_id", "hero", "constellation", "p0", "p1", "p2", "p3", "pending"},
    "signets": {"id", "player_id", "entry", "level", "main_attrs", "sub_attrs", "hero"},
    "bless": {"player_id", "medal", "crystal_level", "score", "slots", "units"},
    "artifacts": {"id", "player_id", "entry", "level", "exp", "hero"},
}


def _columns(conn, table) -> dict:
    return {r["name"]: r for r in conn.execute(f"PRAGMA table_info({table})")}


def test_wave3_tables_and_columns_exist(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    for table, names in (
        ("players", WAVE3_PLAYER_COLUMNS), ("heroes", WAVE3_HERO_COLUMNS),
        ("angels", WAVE3_ANGEL_COLUMNS),
    ):
        cols = _columns(conn, table)
        assert names <= set(cols), table
        for name in names:
            text = name.endswith("_day")
            assert cols[name]["type"] == ("TEXT" if text else "INTEGER"), name
            assert cols[name]["notnull"] == 1, name
            assert cols[name]["dflt_value"] == ("''" if text else "0"), name
    for table, names in WAVE3_TABLES.items():
        assert set(_columns(conn, table)) == names, table
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute(
        "INSERT INTO hero_develop (player_id, hero, constellation) VALUES (?, 100000, 0)", (pid,)
    )
    conn.execute("INSERT INTO bless (player_id, medal) VALUES (?, 10000)", (pid,))
    develop = conn.execute("SELECT * FROM hero_develop").fetchone()
    assert [develop[f"p{k}"] for k in range(4)] == [0, 0, 0, 0]
    assert develop["pending"] == ""
    bless = conn.execute("SELECT * FROM bless").fetchone()
    assert (bless["crystal_level"], bless["score"], bless["slots"], bless["units"]) == (
        0, 0, "[]", "[]"
    )
    conn.close()


def _drop_and_reopen(path, table: str, names) -> sqlite3.Connection:
    """A world from before an A5b step: the columns are dropped from a fresh
    db, a row is kept, and connect() must add them back on the next open."""
    conn = connect(path)
    for name in names:
        conn.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
    conn.commit()
    conn.close()
    return connect(path)


A5B_GOD_COLUMNS = {
    # GodChallengeRes.fight_status, a bitmask of the stage's beaten groups
    # (ClientPlayer:isGodPveMonstorPass, ClientPlayer.lua:541-548).
    "god_fight_status": ("INTEGER", "0"),
    # GodChallengeRes.heros / .angel, the units that already fought on this
    # floor (excludeHeros/excludeAngels, NpcTowerUI.lua:914), JSON lists.
    "god_rest_heroes": ("TEXT", "'[]'"),
    "god_rest_angels": ("TEXT", "'[]'"),
    # God(Query)BuyLevelResetRes.used and God(Query)BuyChapterCleanRes.used,
    # the resets and sweeps bought today (NpcTowerUI.lua:329,
    # NpcTowerSweepDetailUI.lua:61).
    "god_reset_bought": ("INTEGER", "0"),
    "god_clean_bought": ("INTEGER", "0"),
}


def test_a5b_divine_ruins_columns_added_to_an_existing_world(tmp_path) -> None:
    path = tmp_path / "player.db"
    conn = connect(path)
    create_player(conn, "stefan", "stefan", guide_id=0)
    conn.close()
    conn = _drop_and_reopen(path, "players", A5B_GOD_COLUMNS)
    cols = _columns(conn, "players")
    for name, (kind, default) in A5B_GOD_COLUMNS.items():
        assert cols[name]["type"] == kind, name
        assert cols[name]["notnull"] == 1, name
        assert cols[name]["dflt_value"] == default, name
    row = conn.execute("SELECT * FROM players").fetchone()
    assert row["username"] == "stefan"
    assert (row["god_fight_status"], row["god_reset_bought"], row["god_clean_bought"]) == (0, 0, 0)
    assert (row["god_rest_heroes"], row["god_rest_angels"]) == ("[]", "[]")
    conn.close()


def test_a5b_hero_max_level_added_to_an_existing_world(tmp_path) -> None:
    # ClientHero.max_level "历史最高等级" (ClientHero.lua:164), the highest
    # level the hero ever reached; 0 = never above its level (B7 rebirth).
    from server.db import grant_hero

    path = tmp_path / "player.db"
    conn = connect(path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, quality=10, level=60)
    conn.close()
    conn = _drop_and_reopen(path, "heroes", ["max_level"])
    col = _columns(conn, "heroes")["max_level"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0")
    row = conn.execute("SELECT * FROM heroes").fetchone()
    assert (row["entry"], row["level"], row["max_level"]) == (100000, 60, 0)
    conn.close()


def test_add_signet_and_add_artifact_return_row_ids(tmp_path) -> None:
    from server.db import add_artifact, add_signet

    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    first, second = add_signet(conn, pid, 10101011), add_signet(conn, pid, 10101011)
    assert second == first + 1
    signet = conn.execute("SELECT * FROM signets WHERE id = ?", (first,)).fetchone()
    assert (signet["player_id"], signet["entry"], signet["level"]) == (pid, 10101011, 0)
    assert (signet["main_attrs"], signet["sub_attrs"], signet["hero"]) == ("", "", 0)
    art = add_artifact(conn, pid, 1500100)
    row = conn.execute("SELECT * FROM artifacts WHERE id = ?", (art,)).fetchone()
    assert (row["entry"], row["level"], row["exp"], row["hero"]) == (1500100, 0, 0, 0)
    conn.close()


def test_wave2_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before Wave 2 acceptance run 2 opens in a COPY, keeps
    every row of every table, and reads the Wave 3 defaults."""
    import shutil
    import sqlite3

    import pytest

    src = Path("data") / "player.db.pre-w2-acc2"
    if not src.exists():
        pytest.skip("data/player.db.pre-w2-acc2 is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    player = conn.execute("SELECT * FROM players ORDER BY id").fetchone()
    assert int(player["last_signet"]) == 0 and int(player["pet_money"]) == 0
    assert player["signet_day"] == "" and player["god_day"] == ""
    for hero in conn.execute("SELECT * FROM heroes"):
        assert int(hero["breakthrough_level"]) == 0
    for angel in conn.execute("SELECT * FROM angels"):
        assert int(angel["glory_level"]) == 0
    for table in WAVE3_TABLES:
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
    conn.close()


def test_a7_profile_columns_added_to_an_existing_world(tmp_path) -> None:
    # Plan B2 Wave 4 A7: ClientPlayer.avatar_type (field 19, "1默认的 2英雄 3女神",
    # ClientPlayer.lua:25) and change_nickname (field 23, "0没有,1有",
    # ClientPlayer.lua:38).
    path = tmp_path / "player.db"
    conn = connect(path)
    create_player(conn, "stefan", "stefan", guide_id=0)
    conn.close()
    conn = _drop_and_reopen(path, "players", ["avatar_type", "change_nickname"])
    cols = _columns(conn, "players")
    for name in ("avatar_type", "change_nickname"):
        assert (cols[name]["type"], cols[name]["notnull"], cols[name]["dflt_value"]) == (
            "INTEGER", 1, "0"), name
    row = conn.execute("SELECT * FROM players").fetchone()
    assert (row["username"], row["avatar_type"], row["change_nickname"]) == ("stefan", 0, 0)
    conn.close()


# --- Wave 4 A8, the Phase B groundwork ------------------------------------------
WAVE4_PLAYER_COLUMNS = {
    # B7 catacombs; devil_money is category 81 (ClientPlayer.COST_DEVIL_TRY,
    # ClientPlayer.lua:170, ClientPlayer.devil_money proto field 67).
    "devil_money": ("INTEGER", "0"), "devil_layer": ("INTEGER", "0"),
    "devil_clean_layer": ("INTEGER", "0"), "devil_type": ("INTEGER", "0"),
    "devil_clean_until": ("INTEGER", "0"), "devil_clean_used": ("INTEGER", "0"),
    "devil_buy_cnt": ("INTEGER", "0"), "devil_reset_cnt": ("INTEGER", "0"),
    "devil_floor_state": ("TEXT", "''"), "devil_team": ("TEXT", "''"),
    "devil_first_cleared": ("INTEGER", "0"), "devil_day": ("TEXT", "''"),
    # B2 divine soul, B3 chronicles.
    "god_soul_pool": ("INTEGER", "0"), "last_pray_id": ("INTEGER", "0"),
    "memory_cd": ("INTEGER", "0"), "memory_cd_at": ("INTEGER", "0"),
}
WAVE4_HERO_COLUMNS = {
    "rune_develop_level": ("INTEGER", "0"), "rune_develop_score": ("INTEGER", "0"),
    # O-W4-17: a hero with no row starts at (idx 1, level 0).
    "upgrade_soul_idx": ("INTEGER", "1"), "upgrade_soul_level": ("INTEGER", "0"),
    "awaken": ("INTEGER", "0"), "star_soul_line": ("INTEGER", "0"),
    "star_soul_resets": ("INTEGER", "0"),
}
WAVE4_TABLES = {
    "god_souls": {"id", "player_id", "entry", "level", "exp", "hero", "position"},
    "memory_chapters": {"player_id", "chapter", "result", "rest", "used", "bought", "day"},
    "memory_boxes": {"player_id", "book", "box"},
    "godhood": {"player_id", "hero", "idx", "level", "star"},
    "star_souls": {"player_id", "hero", "idx", "unlocked", "level"},
    "pets": {"player_id", "entry", "star"},
    "helper_configs": {"player_id", "type", "data"},
    "helper_logs": {"id", "player_id", "type", "data", "prizes", "date"},
    "hero_trial_clears": {"player_id", "entry", "star", "count"},
}


def test_wave4_tables_and_columns_exist(tmp_path) -> None:
    from server.db import add_god_soul, grant_hero

    conn = connect(tmp_path / "player.db")
    for table, want in (("players", WAVE4_PLAYER_COLUMNS), ("heroes", WAVE4_HERO_COLUMNS)):
        cols = _columns(conn, table)
        for name, (kind, default) in want.items():
            assert name in cols, (table, name)
            assert (cols[name]["type"], cols[name]["notnull"], cols[name]["dflt_value"]) == (
                kind, 1, default), (table, name)
    for table, names in WAVE4_TABLES.items():
        assert set(_columns(conn, table)) == names, table
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_hero(conn, pid, 100000, quality=10)
    hero = conn.execute("SELECT * FROM heroes").fetchone()
    assert (hero["upgrade_soul_idx"], hero["upgrade_soul_level"], hero["awaken"]) == (1, 0, 0)
    first = add_god_soul(conn, pid, 1101)
    assert add_god_soul(conn, pid, 1101) == first + 1
    soul = conn.execute("SELECT * FROM god_souls WHERE id = ?", (first,)).fetchone()
    assert (soul["player_id"], soul["entry"], soul["level"], soul["exp"], soul["hero"],
            soul["position"]) == (pid, 1101, 1, 0, 0, 0)
    for key in (("memory_chapters", "result", "[0,0,0]"), ("memory_chapters", "rest", "[[],[],[]]")):
        assert _columns(conn, key[0])[key[1]]["dflt_value"] == f"'{key[2]}'"
    conn.close()


def test_wave3_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before Wave 3 acceptance run 2 opens in a COPY, keeps
    every row of every table, and reads the Wave 4 defaults."""
    import shutil

    import pytest

    src = Path("data") / "player.db.pre-w3-acc2"
    if not src.exists():
        pytest.skip("data/player.db.pre-w3-acc2 is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    player = conn.execute("SELECT * FROM players ORDER BY id").fetchone()
    assert int(player["devil_money"]) == 0 and player["devil_day"] == ""
    assert int(player["change_nickname"]) == 0
    for hero in conn.execute("SELECT * FROM heroes"):
        assert (int(hero["upgrade_soul_idx"]), int(hero["awaken"])) == (1, 0)
    for table in WAVE4_TABLES:
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
    conn.close()


# --- Wave 5 A5, the Phase B groundwork (plan B2 Wave 5, "Schema changes") --------
WAVE5_PLAYER_COLUMNS = {
    # O-W5-2's bot seed; ClientPlayer.guild_id (31), guild_level_time (33,
    # required), guild_money (36, category 59) and toparena_money (40, category
    # 55), allProtos.proto:3338-3354.
    "arena_seed": ("INTEGER", "0"), "guild_id": ("INTEGER", "0"),
    "guild_money": ("INTEGER", "0"), "guild_level_time": ("INTEGER", "0"),
    "toparena_money": ("INTEGER", "0"),
}
WAVE5_TABLES = {
    "arena": {"player_id", "rank", "best_rank", "score", "daily_count", "paid_count",
              "cd_until", "refresh_count", "prize_mask", "defence", "day",
              "rank_mail_day"},
    "arena_records": {"id", "player_id", "reporter_id", "enemy_rank", "is_win",
                      "change_rank", "fight_time"},
    "fight_reports": {"id", "player_id", "fight_type", "body", "result", "score",
                      "created"},
    # offered joined in Wave 7 A2 (O-W7-5).
    "top_arena": {"player_id", "rank", "best_rank", "daily_count", "paid_count",
                  "cd_until", "refresh_count", "lineups", "day", "coins_at",
                  "rank_mail_day", "offered"},
    "top_arena_records": {"id", "player_id", "reporters", "enemy_rank", "results",
                          "change_rank", "fight_time"},
    "guilds": {"id", "owner", "name", "level", "exp", "announcement", "is_review",
               "review_lv", "created"},
    "guild_techs": {"guild_id", "building", "effect_type", "level", "exp"},
    # energy_activity joined in Wave 6 A2 (O-W6-7); guild_activity in Wave 10 B1.
    "guild_daily": {"player_id", "day", "gold_donations", "diamond_donations",
                    "activity", "active_rewards", "energy_activity", "guild_activity"},
    "gve": {"player_id", "chapter", "used", "bought", "day", "best_score", "total_score"},
    "gve_levels": {"player_id", "level", "progress", "prize_status"},
    "gve_chapter_prizes": {"player_id", "chapter", "position", "entry"},
}


def test_wave5_tables_and_columns_exist(tmp_path) -> None:
    import pytest

    conn = connect(tmp_path / "player.db")
    cols = _columns(conn, "players")
    for name, (kind, default) in WAVE5_PLAYER_COLUMNS.items():
        assert name in cols, name
        assert (cols[name]["type"], cols[name]["notnull"], cols[name]["dflt_value"]) == (
            kind, 1, default), name
    for table, names in WAVE5_TABLES.items():
        assert set(_columns(conn, table)) == names, table
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    row = conn.execute("SELECT * FROM players").fetchone()
    assert [row[n] for n in WAVE5_PLAYER_COLUMNS] == [0, 0, 0, 0, 0]
    conn.execute("INSERT INTO arena (player_id, rank, best_rank) VALUES (?, 2001, 2001)", (pid,))
    arena = conn.execute("SELECT * FROM arena").fetchone()
    assert (arena["score"], arena["prize_mask"], arena["defence"], arena["day"]) == (
        0, 0, "", "")
    conn.execute("INSERT INTO top_arena (player_id) VALUES (?)", (pid,))
    top = conn.execute("SELECT * FROM top_arena").fetchone()
    assert (top["rank"], top["coins_at"], top["lineups"], top["rank_mail_day"]) == (0, 0, "", "")
    first = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'g', 1)", (pid,)).lastrowid
    guild = conn.execute("SELECT * FROM guilds WHERE id = ?", (first,)).fetchone()
    assert (guild["level"], guild["exp"], guild["announcement"], guild["is_review"],
            guild["review_lv"]) == (1, 0, "", 0, 0)
    # guilds.name is UNIQUE: B3 refuses a taken name with 333603.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO guilds (owner, name, created) VALUES (?, 'g', 2)", (pid,))
    conn.execute(
        "INSERT INTO guild_techs (guild_id, building, effect_type) VALUES (?, 10000, 1)", (first,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO guild_techs (guild_id, building, effect_type) VALUES (?, 10000, 1)",
            (first,))
    report = conn.execute(
        "INSERT INTO fight_reports (player_id, fight_type, body, result, score, created)"
        " VALUES (?, 1, ?, 0, 0, 1)", (pid, b"\x08\x01")).lastrowid
    stored = conn.execute("SELECT * FROM fight_reports WHERE id = ?", (report,)).fetchone()
    assert bytes(stored["body"]) == b"\x08\x01"
    conn.execute("INSERT INTO gve_levels (player_id, level) VALUES (?, 6990100)", (pid,))
    assert tuple(conn.execute("SELECT progress, prize_status FROM gve_levels").fetchone()) == (
        0.0, 0)
    conn.close()


def test_wave4_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before Wave 3 acceptance run 2 (the newest kept world)
    opens in a COPY, keeps every row of every table, and reads the Wave 5
    defaults."""
    import shutil

    import pytest

    src = Path("data") / "player.db.pre-w3-acc2"
    if not src.exists():
        pytest.skip("data/player.db.pre-w3-acc2 is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    assert not set(WAVE5_TABLES) & set(tables)

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    for player in conn.execute("SELECT * FROM players"):
        assert [int(player[n]) for n in WAVE5_PLAYER_COLUMNS] == [0, 0, 0, 0, 0]
    for table in WAVE5_TABLES:
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
    conn.close()


# --- Wave 6 A2, the schema groundwork (plan B2 Wave 6, "Schema changes") --------
WAVE6_PLAYER_COLUMNS = {
    # B3 spar (O-W6-5) and B2 chat (TalkIgnoreLevelReq, the world-line count).
    "spar_used": ("INTEGER", "0"), "spar_day": ("TEXT", "''"),
    "talk_ignore_level": ("INTEGER", "0"), "talk_lang_closed": ("INTEGER", "0"),
    "world_talks": ("INTEGER", "0"), "world_talk_day": ("TEXT", "''"),
}
WAVE6_TABLES = {
    "friends": {"player_id", "friend_id", "name", "level", "avatar", "avatar_type",
                "added"},
    "friend_talks": {"id", "player_id", "friend_id", "speaker", "content", "created"},
    "chat_lines": {"id", "player_id", "channel", "body", "created"},
    "picnics": {"player_id", "guild_id", "idx", "mode", "created", "cook_count"},
    "picnic_daily": {"player_id", "day", "created_count", "join_count"},
    "camp": {"player_id", "pos", "hero_entry", "since"},
}


def test_wave6_tables_and_columns_exist(tmp_path) -> None:
    import pytest

    conn = connect(tmp_path / "player.db")
    cols = _columns(conn, "players")
    for name, (kind, default) in WAVE6_PLAYER_COLUMNS.items():
        assert name in cols, name
        assert (cols[name]["type"], cols[name]["notnull"], cols[name]["dflt_value"]) == (
            kind, 1, default), name
    daily = _columns(conn, "guild_daily")["energy_activity"]
    assert (daily["type"], daily["notnull"], daily["dflt_value"]) == ("INTEGER", 1, "0")
    for table, names in WAVE6_TABLES.items():
        assert set(_columns(conn, table)) == names, table
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    row = conn.execute("SELECT * FROM players").fetchone()
    assert [row[n] for n in WAVE6_PLAYER_COLUMNS] == [0, "", 0, 0, 0, ""]
    conn.execute("INSERT INTO guild_daily (player_id) VALUES (?)", (pid,))
    assert conn.execute("SELECT energy_activity FROM guild_daily").fetchone()[0] == 0
    conn.execute(
        "INSERT INTO friends (player_id, friend_id, name, level, avatar, avatar_type, added)"
        " VALUES (?, 2000000004, 'bot', 50, 1, 1, 1)", (pid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO friends (player_id, friend_id, name, level, avatar, avatar_type,"
            " added) VALUES (?, 2000000004, 'bot', 50, 1, 1, 2)", (pid,))
    line = conn.execute(
        "INSERT INTO chat_lines (player_id, channel, body, created) VALUES (?, 0, ?, 1)",
        (pid, b"\x08\x00")).lastrowid
    stored = conn.execute("SELECT body FROM chat_lines WHERE id = ?", (line,)).fetchone()
    assert bytes(stored["body"]) == b"\x08\x00"
    conn.execute(
        "INSERT INTO picnics (player_id, guild_id, idx, mode, created) VALUES (?, 1, 1, 1, 1)",
        (pid,))
    assert conn.execute("SELECT cook_count FROM picnics").fetchone()[0] == 0
    conn.execute("INSERT INTO picnic_daily (player_id) VALUES (?)", (pid,))
    assert tuple(conn.execute(
        "SELECT day, created_count, join_count FROM picnic_daily").fetchone()) == ("", 0, 0)
    conn.execute("INSERT INTO camp (player_id, pos, hero_entry, since) VALUES (?, 1, 5, 1)",
                 (pid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO camp (player_id, pos, hero_entry, since)"
                     " VALUES (?, 1, 6, 1)", (pid,))
    conn.close()


def test_wave5_world_migrates_without_loss(tmp_path) -> None:
    """The newest kept world opens in a COPY, keeps every row of every table,
    and reads the Wave 6 defaults. Skips where the file is not in the tree (a
    worktree without the data junction), like the Wave 4 test above."""
    import shutil

    import pytest

    src = Path("data") / "player.db.pre-w3-acc2"
    if not src.exists():
        pytest.skip("data/player.db.pre-w3-acc2 is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    assert not set(WAVE6_TABLES) & set(tables)

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    for player in conn.execute("SELECT * FROM players"):
        assert [player[n] for n in WAVE6_PLAYER_COLUMNS] == [0, "", 0, 0, 0, ""]
    assert "energy_activity" in _columns(conn, "guild_daily")
    for table in WAVE6_TABLES:
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
    conn.close()


# --- Wave 7 A2: the prize helpers and spend honour commit=False ---------------
WAVE7_HELPERS = {
    "grant_hero": lambda conn, cfg, pid, commit: server_db.grant_hero(
        conn, pid, 100000, quality=10, commit=commit),
    "grant_item": lambda conn, cfg, pid, commit: server_db.grant_item(
        conn, pid, 10000, 3, commit=commit),
    "grant_angel": lambda conn, cfg, pid, commit: server_db.grant_angel(
        conn, pid, 1, level=1, star=1, commit=commit),
    "add_signet": lambda conn, cfg, pid, commit: server_db.add_signet(
        conn, pid, 1, commit=commit),
    "add_energy": lambda conn, cfg, pid, commit: server_db.add_energy(
        conn, cfg, pid, 5, commit=commit),
    "add_energy over_cap": lambda conn, cfg, pid, commit: server_db.add_energy(
        conn, cfg, pid, 500, over_cap=True, commit=commit),
    "add_player_xp": lambda conn, cfg, pid, commit: server_db.add_player_xp(
        conn, cfg, pid, 1_000_000, commit=commit),
}


@pytest.fixture(scope="module")
def _w7_cfg():
    from server.config import Config

    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.mark.parametrize("helper", sorted(WAVE7_HELPERS))
def test_helpers_without_commit_roll_back_with_the_caller(tmp_path, _w7_cfg, helper) -> None:
    """Standing rule 9 (plan B2 Wave 7, A2): commit=False only writes, so the
    caller's rollback drops the write; the default still commits."""
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0, energy=1)
    before = list(conn.iterdump())
    WAVE7_HELPERS[helper](conn, _w7_cfg, pid, False)
    assert conn.in_transaction
    conn.rollback()
    assert list(conn.iterdump()) == before
    WAVE7_HELPERS[helper](conn, _w7_cfg, pid, True)
    assert not conn.in_transaction
    conn.rollback()
    assert list(conn.iterdump()) != before
    conn.close()


def test_spend_without_commit_rolls_back(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=20)
    server_db.spend(conn, pid, gold=400, diamond=5, commit=False)
    assert conn.in_transaction
    conn.rollback()
    row = find_player(conn, "stefan")
    assert (int(row["gold"]), int(row["diamond"])) == (1000, 20)
    server_db.spend(conn, pid, gold=400, diamond=5)
    assert not conn.in_transaction
    conn.rollback()
    row = find_player(conn, "stefan")
    assert (int(row["gold"]), int(row["diamond"])) == (600, 15)
    conn.close()


def test_top_arena_offered_column_exists(tmp_path) -> None:
    """O-W7-5: the comma-separated ranks of the last ancient-arena list shown."""
    conn = connect(tmp_path / "player.db")
    col = _columns(conn, "top_arena")["offered"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("TEXT", 1, "''")
    conn.close()


def test_wave6_world_migrates_without_loss(tmp_path) -> None:
    """The newest kept world opens in a COPY, keeps every row of every table,
    and gains top_arena.offered. Skips where the file is not in the tree (a
    worktree without the data junction), like the Wave 5 test above."""
    import shutil

    src = Path("data") / "player.db.pre-w3-acc2"
    if not src.exists():
        pytest.skip("data/player.db.pre-w3-acc2 is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    assert "offered" in _columns(conn, "top_arena")
    assert all(r["offered"] == "" for r in conn.execute("SELECT offered FROM top_arena"))
    conn.close()


def test_carnival_tables_exist(tmp_path) -> None:
    """Plan B2 Wave 8 A2, O-W8-1..3: the carnival's day 1 and claims."""
    conn = connect(tmp_path / "player.db")
    carnival = _columns(conn, "carnival")
    assert set(carnival) == {"player_id", "day1", "energy_base", "mystery_base", "ended"}
    assert carnival["player_id"]["pk"] == 1
    for name in ("day1", "energy_base", "mystery_base"):
        assert carnival[name]["notnull"] == 1, name
    assert (carnival["ended"]["notnull"], carnival["ended"]["dflt_value"]) == (1, "0")
    claims = _columns(conn, "carnival_claims")
    assert set(claims) == {"player_id", "event_id", "count", "claimed_at"}
    assert (claims["player_id"]["pk"], claims["event_id"]["pk"]) == (1, 2)
    assert (claims["count"]["notnull"], claims["count"]["dflt_value"]) == (1, "1")
    assert claims["claimed_at"]["notnull"] == 1
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute(
        "INSERT INTO carnival (player_id, day1, energy_base, mystery_base)"
        " VALUES (?, '2026-12-01', 3, 1)", (pid,),
    )
    conn.execute(
        "INSERT INTO carnival_claims (player_id, event_id, claimed_at) VALUES (?, 10300, 1)",
        (pid,),
    )
    assert conn.execute("SELECT ended FROM carnival").fetchone()[0] == 0
    assert conn.execute("SELECT count FROM carnival_claims").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO carnival_claims (player_id, event_id, claimed_at)"
            " VALUES (?, 10300, 2)", (pid,),
        )
    conn.close()


WAVE8_COLUMNS = (
    ("players", "energy_buys_total"),
    ("players", "mystery_diamond_buys_total"),
    ("angeltrials", "best_level"),
)


def test_new_columns_exist(tmp_path) -> None:
    """Wave 8 A2: two lifetime counters and the trial's best floor, all
    INTEGER NOT NULL DEFAULT 0."""
    conn = connect(tmp_path / "player.db")
    for table, name in WAVE8_COLUMNS:
        col = _columns(conn, table)[name]
        assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0"), name
    conn.close()


def test_wave7_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 22 opens in a COPY, keeps every row of every
    table, and gains the Wave 8 tables and columns at their defaults. Skips
    where the file is not in the tree (a worktree without data/)."""
    import shutil

    src = Path("data") / "player.db.pre-w7-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w7-acc is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    for table, name in WAVE8_COLUMNS:
        assert all(int(r[0]) == 0 for r in conn.execute(f"SELECT {name} FROM {table}")), name
    assert {"carnival", "carnival_claims"} <= {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    conn.close()


# --- Wave 9 A2: the tournament tables and the cross-server coins ---------------

TOURNAMENT_COLUMNS = {
    # name: (type, default) -- every column NOT NULL (plan B2 Wave 9, "Schema changes")
    "season": ("TEXT", "''"), "day": ("TEXT", "''"),
    "fight_used": ("INTEGER", "0"), "buy_count": ("INTEGER", "0"),
    "refresh_count": ("INTEGER", "0"), "master_refresh_count": ("INTEGER", "0"),
    "point": ("INTEGER", "0"), "star": ("INTEGER", "0"),
    "treasures": ("TEXT", "'000'"), "enemies": ("TEXT", "''"),
    "max_point_rank": ("INTEGER", "0"), "decided": ("INTEGER", "0"),
    "master_rank": ("INTEGER", "0"), "master_offer": ("TEXT", "''"),
    "coins_at": ("INTEGER", "0"), "settled": ("INTEGER", "0"),
    "defence": ("TEXT", "''"),
}

TOURNAMENT_RECORD_COLUMNS = {
    "player_id": "INTEGER", "season": "TEXT", "phase": "INTEGER",
    "defender_id": "INTEGER", "defender_rank": "INTEGER", "final_result": "INTEGER",
    "change_rank": "INTEGER", "rounds": "TEXT", "attacker_teams": "TEXT",
    "defender_teams": "TEXT", "fight_time": "INTEGER",
}

WAVE9_COLUMNS = (("players", "cross_money"), ("players", "cross_rise_money"))


def test_tournament_tables_exist(tmp_path) -> None:
    """Plan B2 Wave 9 A2, O-W9-1..10: one tournament row per player (every
    column NOT NULL with its default) and one tournament_records row per fight."""
    conn = connect(tmp_path / "player.db")
    t = _columns(conn, "tournament")
    assert set(t) == {"player_id"} | set(TOURNAMENT_COLUMNS)
    assert (t["player_id"]["type"], t["player_id"]["pk"]) == ("INTEGER", 1)
    for name, (kind, default) in TOURNAMENT_COLUMNS.items():
        col = t[name]
        assert (col["type"], col["notnull"], col["dflt_value"], col["pk"]) == (
            kind, 1, default, 0), name
    r = _columns(conn, "tournament_records")
    assert set(r) == {"id"} | set(TOURNAMENT_RECORD_COLUMNS)
    assert (r["id"]["type"], r["id"]["pk"]) == ("INTEGER", 1)
    for name, kind in TOURNAMENT_RECORD_COLUMNS.items():
        col = r[name]
        assert (col["type"], col["notnull"], col["dflt_value"]) == (kind, 1, None), name
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'tournament_records'").fetchone()[0]
    assert "AUTOINCREMENT" in sql
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO tournament (player_id) VALUES (?)", (pid,))
    row = conn.execute("SELECT * FROM tournament").fetchone()
    assert (row["treasures"], row["season"], row["master_rank"]) == ("000", "", 0)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO tournament (player_id) VALUES (?)", (pid,))
    conn.close()


def test_cross_coin_columns_exist(tmp_path) -> None:
    """Settled 6: players.cross_money (category 72) and cross_rise_money (73),
    INTEGER NOT NULL DEFAULT 0, through ADDED_COLUMNS."""
    conn = connect(tmp_path / "player.db")
    for table, name in WAVE9_COLUMNS:
        col = _columns(conn, table)[name]
        assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0"), name
    assert set(WAVE9_COLUMNS) <= {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    conn.close()


def test_wave8_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 23 opens in a COPY, keeps every row of every
    table, and gains the Wave 9 tables and the two coin columns at 0. Skips
    where the file is not in the tree (a worktree without data/)."""
    import shutil

    src = Path("data") / "player.db.pre-w8-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w8-acc is not in this tree")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    for table, name in WAVE9_COLUMNS:
        assert all(int(r[0]) == 0 for r in conn.execute(f"SELECT {name} FROM {table}")), name
    assert {"tournament", "tournament_records"} <= {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    conn.close()


def test_guild_activity_column_exists(tmp_path) -> None:
    """Wave 10 B1, O-W10-1: guild_daily.guild_activity, INTEGER NOT NULL
    DEFAULT 0, through ADDED_COLUMNS (the day's mirrored guild total)."""
    conn = connect(tmp_path / "player.db")
    col = _columns(conn, "guild_daily")["guild_activity"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0")
    assert ("guild_daily", "guild_activity") in {
        (t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    conn.close()


def _main_tree_data() -> Path:
    """data/ of the main tree: this tree's own, else the one the git common
    dir belongs to (a worktree has no data/)."""
    import subprocess

    if Path("data").is_dir():
        return Path("data")
    out = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True)
    if out.returncode != 0:
        return Path("data")
    return Path(out.stdout.strip()).parent / "data"


def test_wave9_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 24 opens in a COPY, keeps every row of every
    table, and gains guild_daily.guild_activity at 0. Skips where the file is
    not found."""
    import shutil

    src = _main_tree_data() / "player.db.pre-w9-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w9-acc is not found")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    # The kept world may predate guild_daily; connect then creates it.
    assert "guild_activity" not in columns.get("guild_daily", [])

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    assert "guild_activity" in _columns(conn, "guild_daily")
    assert all(int(r[0]) == 0 for r in conn.execute("SELECT guild_activity FROM guild_daily"))
    conn.close()


# --- Wave 11 A2, the peak cross-server PvP tables (plan B2 Wave 11, "Schema change")
MAGIC_COLUMNS = {
    # name: (type, default) -- every column NOT NULL
    "edition": ("TEXT", "''"), "joined": ("INTEGER", "0"),
    "lineup": ("TEXT", "''"), "signed": ("TEXT", "''"),
    "morale": ("INTEGER", "0"), "inspires": ("INTEGER", "0"),
    "grabbed": ("TEXT", "'[]'"), "group_mailed": ("INTEGER", "0"),
    "ko_mailed": ("INTEGER", "0"), "prev_edition": ("TEXT", "''"),
    "prev_join": ("INTEGER", "0"), "discount_left": ("INTEGER", "0"),
    "discount_pct": ("INTEGER", "100"), "discount_until": ("INTEGER", "0"),
    "auto_inspire": ("INTEGER", "0"),  # Wave 20 A1, through ADDED_COLUMNS (O-W20-10)
}

MAGIC_EDITION_COLUMNS = {
    # name: (type, default, pk position)
    "player_id": ("INTEGER", None, 1), "edition": ("TEXT", None, 2),
    "entrants": ("TEXT", None, 0), "groups": ("TEXT", None, 0),
    "own_matches": ("TEXT", "'[]'", 0), "ko": ("TEXT", "'{}'", 0),
    "group_rank": ("INTEGER", "0", 0), "final_rank": ("INTEGER", "0", 0),
}


def test_magic_tables_exist(tmp_path) -> None:
    """Plan B2 Wave 11 A2, O-W11-1..10: one magic row per player and one
    magic_editions row per (player, edition); every column NOT NULL with its
    default, both primary keys."""
    conn = connect(tmp_path / "player.db")
    m = _columns(conn, "magic")
    assert set(m) == {"player_id"} | set(MAGIC_COLUMNS)
    assert (m["player_id"]["type"], m["player_id"]["pk"]) == ("INTEGER", 1)
    for name, (kind, default) in MAGIC_COLUMNS.items():
        col = m[name]
        assert (col["type"], col["notnull"], col["dflt_value"], col["pk"]) == (
            kind, 1, default, 0), name
    e = _columns(conn, "magic_editions")
    assert set(e) == set(MAGIC_EDITION_COLUMNS)
    for name, (kind, default, pk) in MAGIC_EDITION_COLUMNS.items():
        col = e[name]
        assert (col["type"], col["notnull"], col["dflt_value"], col["pk"]) == (
            kind, 1, default, pk), name
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO magic (player_id) VALUES (?)", (pid,))
    row = conn.execute("SELECT * FROM magic").fetchone()
    assert (row["grabbed"], row["discount_pct"], row["edition"]) == ("[]", 100, "")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO magic (player_id) VALUES (?)", (pid,))
    insert = ("INSERT INTO magic_editions (player_id, edition, entrants, groups)"
              " VALUES (?, '2026-12-05', '[]', '[]')")
    conn.execute(insert, (pid,))
    row = conn.execute("SELECT * FROM magic_editions").fetchone()
    assert (row["own_matches"], row["ko"], row["group_rank"], row["final_rank"]) == (
        "[]", "{}", 0, 0)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, (pid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO magic_editions (player_id, edition, groups)"
            " VALUES (?, '2026-12-12', '[]')", (pid,))
    conn.close()


def test_magic_money_column_exists(tmp_path) -> None:
    """Settled 7: players.magic_money (category 79), INTEGER NOT NULL DEFAULT 0,
    through ADDED_COLUMNS."""
    conn = connect(tmp_path / "player.db")
    col = _columns(conn, "players")["magic_money"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0")
    assert ("players", "magic_money") in {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    conn.close()


def test_wave10_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 25 opens in a COPY, keeps every row of every
    table, and gains the two peak tables and players.magic_money at 0. Skips
    where the file is not found."""
    import shutil

    src = _main_tree_data() / "player.db.pre-w10-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w10-acc is not found")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    assert "magic_money" not in columns["players"]
    assert not {"magic", "magic_editions"} & set(tables)

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    assert all(int(r[0]) == 0 for r in conn.execute("SELECT magic_money FROM players"))
    for table in ("magic", "magic_editions"):
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == [], table
    conn.close()


# --- Wave 12 A2, the island war tables (plan B2 Wave 12, "Schema change")
SPARDA_COLUMNS = {
    # name: (type, default) -- every column NOT NULL
    "season": ("TEXT", "''"), "seed": ("INTEGER", "0"), "guilds": ("TEXT", "'[]'"),
    "defence": ("TEXT", "''"), "day": ("TEXT", "''"),
    "robs_used": ("INTEGER", "0"), "robs_bought": ("INTEGER", "0"),
    "robbed": ("TEXT", "'[]'"), "session": ("TEXT", "'{}'"),
    "exploit": ("INTEGER", "0"),
    # Wave 13 A2 (plan B2 Wave 13, "Schema change"), through ADDED_COLUMNS
    "merit_day": ("TEXT", "''"), "merit_today": ("INTEGER", "0"),
    "rank_day": ("TEXT", "''"), "rank_merit": ("INTEGER", "0"),
    "boss": ("TEXT", "'{}'"), "events": ("TEXT", "'{}'"),
}

SPARDA_MINE_COLUMNS = {
    # name: (type, default) -- every column NOT NULL; id is the primary key
    "player_id": ("INTEGER", None), "island": ("INTEGER", None),
    "entry": ("INTEGER", None), "start_time": ("INTEGER", None),
    "end_time": ("INTEGER", None), "total_output": ("INTEGER", None),
    "total_exploit": ("INTEGER", None), "ability": ("INTEGER", None),
    "fix_factor": ("REAL", None), "settled": ("INTEGER", "0"),
}


def test_sparda_tables_exist(tmp_path) -> None:
    """Plan B2 Wave 12 A2, O-W12-1..12: one sparda row per player and one
    sparda_mines row per own mine; every column NOT NULL with its default,
    both primary keys, sparda_mines.id autoincrements."""
    conn = connect(tmp_path / "player.db")
    s = _columns(conn, "sparda")
    assert set(s) == {"player_id"} | set(SPARDA_COLUMNS)
    assert (s["player_id"]["type"], s["player_id"]["pk"]) == ("INTEGER", 1)
    for name, (kind, default) in SPARDA_COLUMNS.items():
        col = s[name]
        assert (col["type"], col["notnull"], col["dflt_value"], col["pk"]) == (
            kind, 1, default, 0), name
    m = _columns(conn, "sparda_mines")
    assert set(m) == {"id"} | set(SPARDA_MINE_COLUMNS)
    assert (m["id"]["type"], m["id"]["pk"]) == ("INTEGER", 1)
    for name, (kind, default) in SPARDA_MINE_COLUMNS.items():
        col = m[name]
        assert (col["type"], col["notnull"], col["dflt_value"], col["pk"]) == (
            kind, 1, default, 0), name
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'sparda_mines'").fetchone()[0]
    assert "AUTOINCREMENT" in sql.upper()

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO sparda (player_id) VALUES (?)", (pid,))
    row = conn.execute("SELECT * FROM sparda").fetchone()
    assert (row["season"], row["seed"], row["guilds"], row["defence"], row["day"],
            row["robs_used"], row["robs_bought"], row["robbed"], row["session"],
            row["exploit"]) == ("", 0, "[]", "", "", 0, 0, "[]", "{}", 0)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO sparda (player_id) VALUES (?)", (pid,))

    insert = ("INSERT INTO sparda_mines (player_id, island, entry, start_time, end_time,"
              " total_output, total_exploit, ability, fix_factor)"
              " VALUES (?, 10020, 1, 100, 200, 1000, 10, 5, 1.5)")
    first = conn.execute(insert, (pid,)).lastrowid
    conn.execute("DELETE FROM sparda_mines WHERE id = ?", (first,))
    second = conn.execute(insert, (pid,)).lastrowid
    assert second == first + 1, "AUTOINCREMENT never reuses a deleted id"
    mine = conn.execute("SELECT * FROM sparda_mines WHERE id = ?", (second,)).fetchone()
    assert (mine["settled"], mine["fix_factor"]) == (0, 1.5)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO sparda_mines (player_id, island, entry, start_time, end_time,"
            " total_output, total_exploit, ability) VALUES (?, 10020, 1, 100, 200, 1, 1, 1)",
            (pid,))

    # A3a (pre-flight 03-12-2026): at most one open mine per island; a
    # settled (1) or cancelled (2) mine does not block the next one.
    idx = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'sparda_mines_open'"
    ).fetchone()
    assert idx is not None and "WHERE SETTLED = 0" in " ".join(idx[0].upper().split())
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, (pid,))
    conn.execute("INSERT INTO sparda_mines (player_id, island, entry, start_time, end_time,"
                 " total_output, total_exploit, ability, fix_factor)"
                 " VALUES (?, 10030, 2, 100, 200, 1, 1, 1, 1.0)", (pid,))
    conn.execute("UPDATE sparda_mines SET settled = 1 WHERE id = ?", (second,))
    conn.execute(insert, (pid,))
    conn.execute("UPDATE sparda_mines SET settled = 2 WHERE island = 10020 AND settled = 0")
    conn.execute(insert, (pid,))
    conn.close()


def test_sparda_seed_reaches_a_world_made_before_it(tmp_path) -> None:
    """A world created at dc245d4 has `sparda` without `seed`; connect adds
    it through ADDED_COLUMNS (pre-flight 03-12-2026, A3a)."""
    path = tmp_path / "player.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE sparda (player_id INTEGER PRIMARY KEY,"
                " season TEXT NOT NULL DEFAULT '')")
    raw.execute("INSERT INTO sparda (player_id, season) VALUES (1, '2026-11-30')")
    raw.commit()
    raw.close()
    conn = connect(path)
    row = conn.execute("SELECT * FROM sparda").fetchone()
    assert (row["player_id"], row["season"], row["seed"]) == (1, "2026-11-30", 0)
    conn.close()


def test_wave11_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 26 opens in a COPY, keeps every row of every
    table, and gains the two island war tables empty. Skips where the file is
    not found."""
    import shutil

    src = _main_tree_data() / "player.db.pre-w11-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w11-acc is not found")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    assert not {"sparda", "sparda_mines"} & set(tables)

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    for table in ("sparda", "sparda_mines"):
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == [], table
    conn.close()


# --- Wave 13 A2, nobility and island war II (plan B2 Wave 13, "Schema change")
WAVE13_COLUMNS = {
    # (table, name): (type, default) -- every column NOT NULL
    ("players", "nobility_level"): ("INTEGER", "0"),
    ("players", "nobility_exp"): ("INTEGER", "0"),
    ("sparda", "merit_day"): ("TEXT", "''"),
    ("sparda", "merit_today"): ("INTEGER", "0"),
    ("sparda", "rank_day"): ("TEXT", "''"),
    ("sparda", "rank_merit"): ("INTEGER", "0"),
    ("sparda", "boss"): ("TEXT", "'{}'"),
    ("sparda", "events"): ("TEXT", "'{}'"),
}


def test_wave13_columns_through_added_columns(tmp_path) -> None:
    """All eight Wave 13 columns come through ADDED_COLUMNS only (not the
    CREATE TABLE string), each NOT NULL with its default in a fresh connect."""
    added = {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    assert set(WAVE13_COLUMNS) <= added
    for (table, name) in WAVE13_COLUMNS:
        assert f" {name} " not in server_db.SCHEMA.split(
            f"CREATE TABLE IF NOT EXISTS {table} (", 1)[1].split(");", 1)[0], name
    conn = connect(tmp_path / "player.db")
    for (table, name), (kind, default) in WAVE13_COLUMNS.items():
        col = _columns(conn, table)[name]
        assert (col["type"], col["notnull"], col["dflt_value"]) == (
            kind, 1, default), (table, name)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO sparda (player_id) VALUES (?)", (pid,))
    p = conn.execute(
        "SELECT nobility_level, nobility_exp FROM players WHERE id = ?", (pid,)).fetchone()
    assert tuple(p) == (0, 0)
    s = conn.execute("SELECT merit_day, merit_today, rank_day, rank_merit, boss, events"
                     " FROM sparda WHERE player_id = ?", (pid,)).fetchone()
    assert tuple(s) == ("", 0, "", 0, "{}", "{}")
    conn.close()


def test_wave12_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 27 opens in a COPY, keeps every row of every
    table (players, mails and, where present, sparda and sparda_mines), and
    gains the Wave 13 columns at their defaults. Skips where the file is not
    found."""
    import shutil

    src = _main_tree_data() / "player.db.pre-w12-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w12-acc is not found")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(copy)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    assert "mails" in tables
    assert "nobility_level" not in columns["players"]

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    assert all(tuple(r) == (0, 0) for r in conn.execute(
        "SELECT nobility_level, nobility_exp FROM players"))
    for table in ("sparda", "sparda_mines"):
        if table not in tables:
            assert conn.execute(f"SELECT * FROM {table}").fetchall() == [], table
    have = _columns(conn, "sparda")
    assert {"merit_day", "merit_today", "rank_day", "rank_merit", "boss", "events"} <= set(have)
    conn.close()


# --- Wave 14 A2, the crusade tables and coin 74 (plan B2 Wave 14, "Schema change")
CRUSADE_COLUMNS = {
    # name: (type, default) -- every column NOT NULL; player_id is the primary key
    "round": ("TEXT", "''"), "seed": ("INTEGER", "0"), "joined": ("INTEGER", "0"),
    "number": ("INTEGER", "0"), "enemy": ("TEXT", "'{}'"), "battle": ("TEXT", "'{}'"),
    "exploit": ("INTEGER", "0"), "kills": ("INTEGER", "0"),
    "last_fight": ("INTEGER", "0"), "settled": ("INTEGER", "0"),
    "history": ("TEXT", "'[]'"), "angel_level": ("INTEGER", "0"),
    "angel_xp": ("INTEGER", "0"), "donate_day": ("TEXT", "''"),
    "matched": ("INTEGER", "0"), "last": ("TEXT", "'{}'"),
}

CRUSADE_TEAM_COLUMNS = {
    # name: (type, default) -- every column NOT NULL; (player_id, team_id) is the key
    "player_id": ("INTEGER", None), "team_id": ("INTEGER", None),
    "units": ("TEXT", "'[0,0,0,0,0,0,0]'"), "road": ("INTEGER", "0"),
    "dead": ("INTEGER", "0"), "crystal_times": ("INTEGER", "0"),
    "point_times": ("INTEGER", "0"), "angel_times": ("TEXT", "'[0,0,0]'"),
    "buys": ("TEXT", "'[0,0,0,0,0]'"),
}


def test_crusade_tables_exist(tmp_path) -> None:
    """Plan B2 Wave 14 A2, O-W14-1..21: one crusade row per player and up to
    three crusade_teams rows; every column NOT NULL with its default, both
    primary keys."""
    conn = connect(tmp_path / "player.db")
    c = _columns(conn, "crusade")
    assert set(c) == {"player_id"} | set(CRUSADE_COLUMNS)
    assert (c["player_id"]["type"], c["player_id"]["pk"]) == ("INTEGER", 1)
    for name, (kind, default) in CRUSADE_COLUMNS.items():
        col = c[name]
        assert (col["type"], col["notnull"], col["dflt_value"], col["pk"]) == (
            kind, 1, default, 0), name
    t = _columns(conn, "crusade_teams")
    assert set(t) == set(CRUSADE_TEAM_COLUMNS)
    for name, (kind, default) in CRUSADE_TEAM_COLUMNS.items():
        col = t[name]
        assert (col["type"], col["notnull"], col["dflt_value"]) == (kind, 1, default), name
    assert {n: int(t[n]["pk"]) for n in t if int(t[n]["pk"])} == {
        "player_id": 1, "team_id": 2}

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO crusade (player_id) VALUES (?)", (pid,))
    row = conn.execute("SELECT * FROM crusade").fetchone()
    assert tuple(row[n] for n in CRUSADE_COLUMNS) == (
        "", 0, 0, 0, "{}", "{}", 0, 0, 0, 0, "[]", 0, 0, "", 0, "{}")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO crusade (player_id) VALUES (?)", (pid,))
    conn.execute("INSERT INTO crusade_teams (player_id, team_id) VALUES (?, 1)", (pid,))
    team = conn.execute("SELECT * FROM crusade_teams").fetchone()
    assert (team["units"], team["road"], team["dead"], team["crystal_times"],
            team["point_times"], team["angel_times"], team["buys"]) == (
        "[0,0,0,0,0,0,0]", 0, 0, 0, 0, "[0,0,0]", "[0,0,0,0,0]")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO crusade_teams (player_id, team_id) VALUES (?, 1)", (pid,))
    conn.execute("INSERT INTO crusade_teams (player_id, team_id) VALUES (?, 2)", (pid,))
    conn.close()


def test_crusade_point_column_through_added_columns(tmp_path) -> None:
    """Settled 11: players.crusade_point (category 74) comes through
    ADDED_COLUMNS only, INTEGER NOT NULL DEFAULT 0, and reaches a world whose
    players table predates it."""
    assert ("players", "crusade_point") in {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    assert " crusade_point " not in server_db.SCHEMA.split(
        "CREATE TABLE IF NOT EXISTS players (", 1)[1].split(");", 1)[0]
    conn = connect(tmp_path / "player.db")
    col = _columns(conn, "players")["crusade_point"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    assert conn.execute(
        "SELECT crusade_point FROM players WHERE id = ?", (pid,)).fetchone()[0] == 0
    conn.close()

    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.executescript(server_db.PLAN_A_SCHEMA_PROBE)
    raw.execute("INSERT INTO players (username, nickname, created_at)"
                " VALUES ('stefan', 'stefan', '2026-10-01')")
    raw.commit()
    raw.close()
    conn = connect(path)
    assert tuple(conn.execute("SELECT username, crusade_point FROM players").fetchone()) == (
        "stefan", 0)
    conn.close()


def test_mystery_bought_column_through_added_columns(tmp_path) -> None:
    """Wave 19 B2, O-W19-2: players.mystery_bought (store 2 bought with 5_2133)
    comes through ADDED_COLUMNS only, INTEGER NOT NULL DEFAULT 0, and reaches
    a world whose players table predates it."""
    assert ("players", "mystery_bought") in {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    assert " mystery_bought " not in server_db.SCHEMA.split(
        "CREATE TABLE IF NOT EXISTS players (", 1)[1].split(");", 1)[0]
    conn = connect(tmp_path / "player.db")
    col = _columns(conn, "players")["mystery_bought"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0")
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    assert conn.execute(
        "SELECT mystery_bought FROM players WHERE id = ?", (pid,)).fetchone()[0] == 0
    conn.close()

    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.executescript(server_db.PLAN_A_SCHEMA_PROBE)
    raw.execute("INSERT INTO players (username, nickname, created_at)"
                " VALUES ('stefan', 'stefan', '2026-10-01')")
    raw.commit()
    raw.close()
    conn = connect(path)
    assert tuple(conn.execute("SELECT username, mystery_bought FROM players").fetchone()) == (
        "stefan", 0)
    conn.close()


def test_wave13_world_migrates_without_loss(tmp_path) -> None:
    """The world kept before run 28 opens in a COPY, keeps every row of every
    table (players and mails among them; sparda where the world has it: the
    kept file predates Wave 12), and gains the two crusade tables empty and
    players.crusade_point at 0. The kept file is only read (mode=ro). Skips
    where the file is not found."""
    import shutil

    src = _main_tree_data() / "player.db.pre-w13-acc"
    if not src.exists():
        pytest.skip("data/player.db.pre-w13-acc is not found")
    copy = tmp_path / "player.db"
    shutil.copy2(src, copy)
    raw = sqlite3.connect(f"file:{src.resolve().as_posix()}?mode=ro", uri=True)
    tables = [
        r[0] for r in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name != 'sqlite_sequence'"
        )
    ]
    before = {t: sorted(raw.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    columns = {t: [r[1] for r in raw.execute(f"PRAGMA table_info({t})")] for t in tables}
    raw.close()
    assert before["players"], "the kept world has a character"
    assert "mails" in tables
    assert not {"crusade", "crusade_teams"} & set(tables)
    assert "crusade_point" not in columns["players"]

    conn = connect(copy)
    for table, rows in before.items():
        cols = columns[table]
        after = sorted(
            tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")
        )
        assert after == rows, table
    assert all(int(r[0]) == 0 for r in conn.execute("SELECT crusade_point FROM players"))
    for table in ("crusade", "crusade_teams"):
        assert conn.execute(f"SELECT * FROM {table}").fetchall() == [], table
    conn.close()


# --- Wave 18 A1: VIP exp from every diamond spent (O-W18-1) -------------------

W18_COLUMNS = {
    "vip_xp": ("INTEGER", "0"), "vip_gift_flags2": ("INTEGER", "0"),
    "vip_gift_week": ("TEXT", "''"), "vip_gift_flags": ("INTEGER", "0"),
    "fund_deadline": ("INTEGER", "0"), "fund_bought": ("INTEGER", "0"),
    "fund_flags": ("INTEGER", "0"), "money_cat_week": ("TEXT", "''"),
    "money_cat_times": ("INTEGER", "0"),
}


def _w18_player(conn, diamond: int = 1000) -> int:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET diamond = ? WHERE id = ?", (diamond, pid))
    conn.execute("UPDATE players SET vip_xp = 0 WHERE id = ?", (pid,))
    conn.commit()
    return pid


def _vip_xp(conn, pid) -> int:
    return int(conn.execute("SELECT vip_xp FROM players WHERE id = ?", (pid,)).fetchone()[0])


def test_spend_adds_vip_xp(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    pid = _w18_player(conn)
    server_db.spend(conn, pid, diamond=250)
    assert _vip_xp(conn, pid) == 250
    conn.close()


def test_raw_diamond_decrease_adds_vip_xp(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    pid = _w18_player(conn)
    conn.execute("UPDATE players SET diamond = diamond - ? WHERE id = ?", (40, pid))
    conn.commit()
    assert _vip_xp(conn, pid) == 40
    conn.close()


def test_gold_only_spend_adds_nothing(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    pid = _w18_player(conn)
    conn.execute("UPDATE players SET gold = 500 WHERE id = ?", (pid,))
    conn.commit()
    server_db.spend(conn, pid, gold=300)
    assert _vip_xp(conn, pid) == 0
    conn.close()


def test_diamond_increase_adds_nothing(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    pid = _w18_player(conn)
    conn.execute("UPDATE players SET diamond = diamond + 900 WHERE id = ?", (pid,))
    conn.commit()
    assert _vip_xp(conn, pid) == 0
    conn.close()


def test_rollback_discards_vip_xp(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    pid = _w18_player(conn)
    server_db.spend(conn, pid, diamond=250, commit=False)
    assert _vip_xp(conn, pid) == 250
    conn.rollback()
    assert _vip_xp(conn, pid) == 0
    conn.close()


def test_connect_twice_keeps_one_trigger(tmp_path) -> None:
    connect(tmp_path / "player.db").close()
    conn = connect(tmp_path / "player.db")
    assert conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger'"
        " AND name = 'players_vip_xp_on_spend'").fetchone()[0] == 1
    conn.close()


def test_plan_a_db_migrates_columns_then_trigger(tmp_path) -> None:
    """The Wave 18 players columns come through ADDED_COLUMNS only, and a
    players table that predates them gets vip_xp before the trigger needs it."""
    added = {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    players_ddl = server_db.SCHEMA.split(
        "CREATE TABLE IF NOT EXISTS players (", 1)[1].split(");", 1)[0]
    for name in W18_COLUMNS:
        assert ("players", name) in added
        assert f" {name} " not in players_ddl
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.executescript(server_db.PLAN_A_SCHEMA_PROBE)
    raw.execute("INSERT INTO players (username, nickname, diamond, created_at)"
                " VALUES ('stefan', 'stefan', 700, '2026-10-01')")
    raw.commit()
    raw.close()
    conn = connect(path)
    cols = _columns(conn, "players")
    for name, (typ, dflt) in W18_COLUMNS.items():
        assert (cols[name]["type"], cols[name]["notnull"], cols[name]["dflt_value"]) == (
            typ, 1, dflt), name
    pid = int(conn.execute("SELECT id FROM players").fetchone()[0])
    assert _vip_xp(conn, pid) == 0
    server_db.spend(conn, pid, diamond=200)
    assert _vip_xp(conn, pid) == 200
    conn.close()


def test_flip_cards_table_exists(tmp_path) -> None:
    conn = connect(tmp_path / "player.db")
    cols = _columns(conn, "flip_cards")
    assert list(cols) == ["player_id", "day", "cards", "opened", "refresh_times",
                          "double_next", "last_idx"]
    assert cols["player_id"]["pk"] == 1
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("INSERT INTO flip_cards (player_id) VALUES (?)", (pid,))
    row = conn.execute("SELECT * FROM flip_cards").fetchone()
    assert tuple(row) == (pid, "", "[]", "[]", 0, 0, 0)
    conn.close()


# --- Wave 20 A1 ------------------------------------------------------------------------
W20_PLAYER_COLUMNS = {
    "card_master_gacha": ("INTEGER", "0"),
    "card_master_points": ("INTEGER", "0"),
    "card_master_week": ("TEXT", "''"),
    "first_recharge_claimed": ("INTEGER", "0"),
}


def _old_world(tmp_path):
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.executescript(server_db.PLAN_A_SCHEMA_PROBE)
    raw.execute("INSERT INTO players (username, nickname, created_at)"
                " VALUES ('stefan', 'stefan', '2026-10-01')")
    raw.commit()
    raw.close()
    return path


def test_wave20_player_columns_through_added_columns(tmp_path) -> None:
    """Wave 20 A1 (O-W20-6, O-W20-8): the four players columns come through
    ADDED_COLUMNS only, NOT NULL with their defaults, and reach a world whose
    players table predates them."""
    added = {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    players_ddl = server_db.SCHEMA.split(
        "CREATE TABLE IF NOT EXISTS players (", 1)[1].split(");", 1)[0]
    for name in W20_PLAYER_COLUMNS:
        assert ("players", name) in added, name
        assert f" {name} " not in players_ddl, name
    conn = connect(tmp_path / "player.db")
    cols = _columns(conn, "players")
    for name, (typ, dflt) in W20_PLAYER_COLUMNS.items():
        assert (cols[name]["type"], cols[name]["notnull"], cols[name]["dflt_value"]) == (
            typ, 1, dflt), name
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    assert tuple(conn.execute(
        "SELECT card_master_gacha, card_master_points, card_master_week,"
        " first_recharge_claimed FROM players WHERE id = ?", (pid,)).fetchone()) == (0, 0, "", 0)
    conn.close()

    conn = connect(_old_world(tmp_path))
    assert tuple(conn.execute(
        "SELECT username, card_master_gacha, card_master_points, card_master_week,"
        " first_recharge_claimed FROM players").fetchone()) == ("stefan", 0, 0, "", 0)
    conn.close()


def test_magic_auto_inspire_column_through_added_columns(tmp_path) -> None:
    """Wave 20 A1 (O-W20-10): magic.auto_inspire comes through ADDED_COLUMNS,
    INTEGER NOT NULL DEFAULT 0, and is not in the CREATE TABLE."""
    assert ("magic", "auto_inspire") in {(t, c) for t, c, _d in server_db.ADDED_COLUMNS}
    assert " auto_inspire " not in server_db.SCHEMA.split(
        "CREATE TABLE IF NOT EXISTS magic (", 1)[1].split(");", 1)[0]
    conn = connect(tmp_path / "player.db")
    col = _columns(conn, "magic")["auto_inspire"]
    assert (col["type"], col["notnull"], col["dflt_value"]) == ("INTEGER", 1, "0")
    conn.close()


def test_wave20_tables_exist(tmp_path) -> None:
    """Wave 20 A1: turntables, card_master_claims, activity_claims and
    gift_codes_used with their columns, defaults and primary keys."""
    conn = connect(tmp_path / "player.db")
    expected = {
        "turntables": (["player_id", "wheel", "cycle", "score", "boxes"],
                       ["player_id", "wheel"]),
        "card_master_claims": (["player_id", "week", "event_id", "used"],
                               ["player_id", "week", "event_id"]),
        "activity_claims": (["player_id", "activity_id", "event_id", "period", "used"],
                            ["player_id", "activity_id", "event_id", "period"]),
        "gift_codes_used": (["player_id", "code", "used_at"], ["player_id", "code"]),
    }
    for table, (names, pk) in expected.items():
        cols = _columns(conn, table)
        assert list(cols) == names, table
        assert [c for c in names if cols[c]["pk"]] == pk, table
        assert sorted(cols[c]["pk"] for c in pk) == list(range(1, len(pk) + 1)), table
        assert all(cols[c]["notnull"] == 1 for c in names), table
    conn.execute("INSERT INTO turntables (player_id, wheel) VALUES (1, 1)")
    assert tuple(conn.execute("SELECT * FROM turntables").fetchone()) == (1, 1, "", 0, 0)
    conn.execute("INSERT INTO card_master_claims (player_id, week, event_id) VALUES (1, '2026-12-07', 3)")
    assert tuple(conn.execute("SELECT * FROM card_master_claims").fetchone()) == (
        1, "2026-12-07", 3, 0)
    conn.execute("INSERT INTO activity_claims (player_id, activity_id, event_id) VALUES (1, 32264, 1)")
    assert tuple(conn.execute("SELECT * FROM activity_claims").fetchone()) == (1, 32264, 1, "", 0)
    conn.execute("INSERT INTO gift_codes_used (player_id, code, used_at) VALUES (1, 'LOA2026', 5)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO gift_codes_used (player_id, code, used_at) VALUES (1, 'LOA2026', 6)")
    conn.close()


def test_pending_fights_table_exists(tmp_path) -> None:
    """S-403: one open fight per player and mode, kept across a reconnect and
    a server restart."""
    conn = connect(tmp_path / "player.db")
    names = ["player_id", "mode", "stage", "entered_at", "data"]
    cols = _columns(conn, "pending_fights")
    assert list(cols) == names
    assert [c for c in names if cols[c]["pk"]] == ["player_id", "mode"]
    assert all(cols[c]["notnull"] == 1 for c in names)
    conn.close()


def test_pending_fights_reach_an_older_world(tmp_path) -> None:
    """A player.db made before the table gets it on the next connect."""
    path = tmp_path / "player.db"
    conn = connect(path)
    conn.execute("DROP TABLE pending_fights")
    conn.commit()
    conn.close()
    conn = connect(path)
    assert "pending_fights" in {
        r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    conn.close()


def test_a_pending_fight_is_taken_once_for_its_stage_while_fresh(tmp_path) -> None:
    from server.db import put_pending_fight, take_pending_fight

    conn = connect(tmp_path / "player.db")
    put_pending_fight(conn, 1, "level", 10000, [(20, 10000, 2)], now=1000)
    # the wrong stage is refused and leaves the entry for the right one
    assert take_pending_fight(conn, 1, "level", 10010, 1800, now=1001) is None
    assert take_pending_fight(conn, 1, "other", 10000, 1800, now=1001) is None
    assert take_pending_fight(conn, 1, "level", 10000, 1800, now=1001) == (
        [(20, 10000, 2)], 1000
    )
    assert take_pending_fight(conn, 1, "level", 10000, 1800, now=1002) is None
    # a newer entry replaces the old one; a stale one is refused and dropped
    put_pending_fight(conn, 1, "level", 10000, [], now=1000)
    put_pending_fight(conn, 1, "level", 10010, [], now=2000)
    assert take_pending_fight(conn, 1, "level", 10000, 1800, now=2001) is None
    assert take_pending_fight(conn, 1, "level", 10010, 1800, now=3801) is None
    assert conn.execute("SELECT COUNT(*) FROM pending_fights").fetchone()[0] == 0
    conn.close()
