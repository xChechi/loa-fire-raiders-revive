"""S-401: save backups and the server log file (server/safety.py)."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from server import safety


def _make_db(path: Path, rows: int = 3) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE players (id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany("INSERT INTO players (name) VALUES (?)", [(f"p{i}",) for i in range(rows)])
    conn.commit()
    conn.close()


def _dump(path: Path) -> list[str]:
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


# -- backups -------------------------------------------------------------------


def test_backup_is_a_valid_sqlite_copy_with_an_iso_name(tmp_path: Path) -> None:
    db = tmp_path / "player.db"
    _make_db(db)
    out = safety.backup_db(db, tmp_path / "backups", keep=20, now=datetime(2026, 12, 14, 9, 5))
    assert out == tmp_path / "backups" / "player-2026-12-14-0905.db"
    assert _dump(out) == _dump(db)


def test_backup_reads_a_db_held_open_by_another_connection(tmp_path: Path) -> None:
    """The periodic backup runs while the server holds its own connection."""
    db = tmp_path / "player.db"
    _make_db(db)
    held = sqlite3.connect(db)
    held.execute("INSERT INTO players (name) VALUES ('late')")
    held.commit()
    out = safety.backup_db(db, tmp_path / "b", keep=5, now=datetime(2026, 12, 14, 9, 5))
    held.close()
    assert ("late",) in sqlite3.connect(out).execute("SELECT name FROM players").fetchall()


def test_no_backup_when_the_db_does_not_exist_yet(tmp_path: Path) -> None:
    assert safety.backup_db(tmp_path / "player.db", tmp_path / "backups", keep=20) is None
    assert not (tmp_path / "backups").exists()
    assert not (tmp_path / "player.db").exists()


def test_backups_are_pruned_to_the_newest_n(tmp_path: Path) -> None:
    db = tmp_path / "player.db"
    _make_db(db)
    bdir = tmp_path / "backups"
    for minute in range(5):
        safety.backup_db(db, bdir, keep=3, now=datetime(2026, 12, 14, 9, minute))
    names = sorted(p.name for p in bdir.iterdir())
    assert names == ["player-2026-12-14-0902.db", "player-2026-12-14-0903.db",
                     "player-2026-12-14-0904.db"]


def test_pruning_leaves_other_files_alone(tmp_path: Path) -> None:
    """A world moved aside by play.ps1 -FreshWorld is kept for good."""
    db = tmp_path / "player.db"
    _make_db(db)
    bdir = tmp_path / "backups"
    bdir.mkdir()
    keepme = bdir / "player-before-fresh-world-2026-01-01-0000.db"
    keepme.write_bytes(b"x")
    for minute in range(3):
        safety.backup_db(db, bdir, keep=1, now=datetime(2026, 12, 14, 9, minute))
    assert keepme.exists()
    assert len(list(bdir.glob("player-2026-*.db"))) == 1


# -- options -------------------------------------------------------------------


BASE = """
[paths]
stock_dir = ".stock"
db_path = "data/player.db"
"""


def test_options_default(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(BASE, encoding="utf-8")
    opts = safety.load_options(cfg, now=datetime(2026, 12, 14, 9, 5))
    assert opts.backup_dir == Path("data/backups")
    assert opts.keep == 20
    assert opts.every_hours == 24
    assert opts.log_file == Path("data/logs/server-2026-12-14.log")


def test_options_read_from_the_file(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(BASE + '\n[backup]\nkeep = 7\ndir = "saves"\nevery_hours = 0\n'
                   '[log]\nfile = "logs/s-{date}.txt"\n', encoding="utf-8")
    opts = safety.load_options(cfg, now=datetime(2026, 12, 14, 9, 5))
    assert (opts.backup_dir, opts.keep, opts.every_hours) == (Path("saves"), 7, 0)
    assert opts.log_file == Path("logs/s-2026-12-14.txt")


def test_empty_log_file_turns_the_file_log_off(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(BASE + '\n[log]\nfile = ""\n', encoding="utf-8")
    assert safety.load_options(cfg).log_file is None


def test_keep_below_one_fails_loud(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(BASE + "\n[backup]\nkeep = 0\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        safety.load_options(cfg)


# -- log file ------------------------------------------------------------------


def test_log_file_is_written(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "server-2026-12-14.log"
    handler = safety.add_file_log(path, keep=30)
    try:
        logging.getLogger("loa.test").warning("hello file")
        handler.flush()
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()
    assert "hello file" in path.read_text(encoding="utf-8")


def test_old_log_files_are_pruned(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    for day in range(1, 6):
        (logs / f"server-2026-12-0{day}.log").write_text("x", encoding="utf-8")
    handler = safety.add_file_log(logs / "server-2026-12-14.log", keep=3)
    logging.getLogger().removeHandler(handler)
    handler.close()
    assert sorted(p.name for p in logs.iterdir()) == [
        "server-2026-12-04.log", "server-2026-12-05.log", "server-2026-12-14.log"]


# -- periodic backup -----------------------------------------------------------


def test_periodic_backup_runs_while_serving(tmp_path: Path) -> None:
    db = tmp_path / "player.db"
    _make_db(db)
    bdir = tmp_path / "backups"

    async def scenario() -> None:
        task = asyncio.create_task(safety.periodic_backups(db, bdir, keep=5, every_seconds=0.01))
        for _ in range(200):
            await asyncio.sleep(0.01)
            if bdir.exists() and any(bdir.iterdir()):
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert list(bdir.glob("player-*.db"))


# -- startup wiring (server/__main__.py) --------------------------------------


def test_startup_backs_up_before_the_db_is_opened_and_logs_to_file(tmp_path: Path, caplog) -> None:
    caplog.set_level(logging.INFO)  # main() sets INFO through basicConfig
    from server.__main__ import start_safety
    from server.settings import load

    db = tmp_path / "player.db"
    _make_db(db)
    before = _dump(db)
    cfg = tmp_path / "settings.toml"
    cfg.write_text(
        f'[paths]\nstock_dir = ".stock"\ndb_path = "{db.as_posix()}"\n'
        '[net]\nhost = "10.0.2.2"\nport = 8112\n[account]\nusername = "s"\n'
        '[player]\nguide_id = 0\n'
        f'[backup]\ndir = "{(tmp_path / "bk").as_posix()}"\nkeep = 2\n'
        f'[log]\nfile = "{(tmp_path / "logs").as_posix()}/server-{{date}}.log"\n',
        encoding="utf-8")
    opts, handler = start_safety(cfg, load(cfg))
    try:
        logging.getLogger("loa").warning("after start")
        handler.flush()
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()
    copies = list((tmp_path / "bk").glob("player-*.db"))
    assert len(copies) == 1 and _dump(copies[0]) == before
    assert opts.keep == 2
    text = opts.log_file.read_text(encoding="utf-8")
    assert "backed up" in text and "after start" in text
