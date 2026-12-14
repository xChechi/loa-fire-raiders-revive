"""Save backups and the server log file (final audit S-401).

data/ is gitignored, so data/player.db had no copy anywhere; a 26-11 junction
wipe already destroyed saves (docs/TODO.md:1119-1123). The server now copies
the database at startup and once a day while it runs, and writes its log to a
file as well as stderr. Settings live in settings.toml:

    [backup]
    dir = "data/backups"      # where the copies go
    keep = 20                 # newest N startup/daily copies kept
    every_hours = 24          # 0 = startup copy only

    [log]
    file = "data/logs/server-{date}.log"   # "" = stderr only
"""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


log = logging.getLogger("loa.safety")

# Only the copies this module writes are pruned; anything else in the backup
# folder (a world moved aside by tools/play.ps1 -FreshWorld) is kept for good.
_BACKUP_NAME = re.compile(r"^player-\d{4}-\d{2}-\d{2}-\d{4}\.db$")
_LOG_KEEP = 30


@dataclass(frozen=True)
class Options:
    backup_dir: Path
    keep: int
    every_hours: float
    log_file: Path | None


def load_options(path: Path = Path("settings.toml"), now: datetime | None = None) -> Options:
    cfg = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    backup = cfg.get("backup", {})
    keep = int(backup.get("keep", 20))
    if keep < 1:
        raise SystemExit(f"settings.toml [backup] keep must be at least 1, got {keep}")
    log_file = cfg.get("log", {}).get("file", "data/logs/server-{date}.log")
    date = (now or datetime.now()).strftime("%Y-%m-%d")
    return Options(
        backup_dir=Path(backup.get("dir", "data/backups")),
        keep=keep,
        every_hours=float(backup.get("every_hours", 24)),
        log_file=Path(log_file.replace("{date}", date)) if log_file else None,
    )


def backup_db(db_path: Path, backup_dir: Path, keep: int,
              now: datetime | None = None) -> Path | None:
    """Copy db_path with sqlite's online backup API (consistent even while the
    server holds its own connection) and keep the newest `keep` copies.
    Returns the copy, or None when there is no database yet."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return None
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    out = backup_dir / f"player-{(now or datetime.now()).strftime('%Y-%m-%d-%H%M')}.db"
    src = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(out)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    copies = sorted(p for p in backup_dir.iterdir() if _BACKUP_NAME.match(p.name))
    for old in copies[:-keep]:
        old.unlink()
    log.info("backed up %s to %s (keeping the newest %d)", db_path, out, keep)
    return out


async def periodic_backups(db_path: Path, backup_dir: Path, keep: int,
                           every_seconds: float) -> None:
    while True:
        await asyncio.sleep(every_seconds)
        try:
            backup_db(db_path, backup_dir, keep)
        except (OSError, sqlite3.Error):
            log.exception("periodic backup of %s failed", db_path)


def add_file_log(path: Path, keep: int = _LOG_KEEP) -> logging.Handler:
    """Append the root log to `path` too, and delete all but the newest `keep`
    log files in its folder (one file per server-start day, ISO names sort)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s %(message)s", datefmt="%d-%m-%Y %H:%M:%S"))
    logging.getLogger().addHandler(handler)
    # Siblings of the same shape: server-2026-12-01.log matches
    # server-2026-12-14.log once digits are masked; other files are left alone.
    shape = _mask_digits(path.name)
    logs = sorted(p for p in path.parent.iterdir() if _mask_digits(p.name) == shape)
    for old in logs[:-keep]:
        if old != path:
            old.unlink()
    return handler


def _mask_digits(name: str) -> str:
    return re.sub(r"\d", "#", name)
