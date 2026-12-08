"""Client Lua error upload: 134_2001 BugReportReq (plan 2026-12-08 Wave 17,
B7; O-W17-11).

The client sends REPORT_SERVER_ERR (GameGlobal.lua:180-201) on a Lua error
when function 40020 is blacklisted (game.lua:177-182; activity.
ERROR_UPLOAD_FUNCTION); patch 42 makes the request encodable (run 32a row l).
BugReportRes has no id, so the client waits for nothing and the handler
answers None (server/net/server.py sends no frame then).

One line per report goes to a rotating file (settings.client_log, 1 MiB x 5),
never to the database:

    dd-mm-yyyy HH:MM:SS player <id> name <n> build <b> component <c> reason <r> | <description>

Every string field has every line break escaped and is cut (description 4000
characters, the others 200), so one report is always one line. Per player
(session.player_id, else the peer's IP): at most 10 written lines in any 60 s, an
identical description within 60 s of its last written line is counted, not
written, and at most 200 lines a day. What is not written is counted and
summarised in the server log (logger `loa.clientlog`) by the first report
that arrives a minute or more after the previous summary.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections import Counter, deque
from collections.abc import Callable
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from server.net.registry import Registry
from server.net.server import Handler, Session
from server.settings import Settings

log = logging.getLogger("loa.clientlog")

PER_MINUTE = 10
DUPLICATE_WINDOW = 60.0
PER_DAY = 200
SUMMARY_EVERY = 60.0
DESCRIPTION_CHARS = 4000
FIELD_CHARS = 200
MAX_BYTES = 1024 * 1024
BACKUPS = 5

# One file handler per resolved log path, on its own child logger of
# loa.clientlog that does not propagate: building the handlers again (the
# tests do, many times) reuses it, and two paths never share lines.
_FILES: dict[Path, RotatingFileHandler] = {}
_LOGGERS: dict[Path, logging.Logger] = {}

_REASONS = (("duplicate", "duplicate"), ("minute", f"over {PER_MINUTE} a minute"),
            ("day", f"over {PER_DAY} a day"))


def _path(settings: Settings) -> Path:
    path = settings.client_log or Path(settings.db_path).parent / "client-errors.log"
    return Path(path).resolve()


def _logger_for(settings: Settings) -> logging.Logger:
    path = _path(settings)
    logger = _LOGGERS.get(path)
    if logger is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS,
                                      encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger = logging.getLogger(f"loa.clientlog.file{len(_LOGGERS)}")
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)
        _FILES[path] = handler
        _LOGGERS[path] = logger
    return logger


# Every character str.splitlines breaks a line on, escaped, so a report is
# one line for any reader of the file.
_BREAKS = str.maketrans({
    "\n": "\\n", "\r": "\\r", "\x0b": "\\x0b", "\x0c": "\\x0c", "\x1c": "\\x1c",
    "\x1d": "\\x1d", "\x1e": "\\x1e", "\x85": "\\x85", " ": "\\u2028",
    " ": "\\u2029",
})


def _clean(value: object, limit: int) -> str:
    return str(value).translate(_BREAKS)[:limit]


class _Player:
    def __init__(self) -> None:
        self.written: deque[float] = deque()      # times of the last minute's lines
        self.last_seen: dict[str, float] = {}     # description -> last written time
        self.day = ""
        self.day_count = 0


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    out = _logger_for(settings)
    players: dict[str, _Player] = {}
    skipped: dict[str, Counter] = {}
    summary_at = [now_of()]

    def summarise(now: float) -> None:
        if now - summary_at[0] < SUMMARY_EVERY:
            return
        summary_at[0] = now
        if not skipped:
            return
        parts = []
        for who, counts in skipped.items():
            parts.append(f"{who}: " + ", ".join(
                f"{counts[key]} {text}" for key, text in _REASONS if counts[key]))
        skipped.clear()
        log.warning("client error reports not written in the last minute: %s",
                    "; ".join(parts))

    def report(session: Session, req) -> None:
        now = now_of()
        # Before login the key is the peer's IP: a reconnect gets a new port,
        # never a new allowance ("ip:port", server.py; "::1:port" for IPv6).
        who = (f"player {session.player_id}" if session.player_id is not None
               else f"player peer {_clean(session.peer.rsplit(':', 1)[0], FIELD_CHARS)}")
        stamp = datetime.fromtimestamp(now)
        day = stamp.strftime("%Y-%m-%d")
        # Earlier days' state is dropped once its minute window has passed, so
        # the dict holds today's reporters only.
        for key, old in list(players.items()):
            if old.day < day and (not old.written or now - old.written[-1] >= 60.0):
                del players[key]
        state = players.setdefault(who, _Player())
        if state.day != day:
            state.day, state.day_count = day, 0
        while state.written and now - state.written[0] >= 60.0:
            state.written.popleft()
        for text, seen in list(state.last_seen.items()):
            if now - seen >= DUPLICATE_WINDOW:
                del state.last_seen[text]

        description = req.description
        if state.day_count >= PER_DAY:
            reason = "day"
        elif description in state.last_seen:
            reason = "duplicate"
        elif len(state.written) >= PER_MINUTE:
            reason = "minute"
        else:
            reason = None
        if reason is not None:
            skipped.setdefault(who, Counter())[reason] += 1
        else:
            state.written.append(now)
            state.last_seen[description] = now
            state.day_count += 1
            out.info(
                "%s %s name %s build %s component %s reason %s | %s",
                stamp.strftime("%d-%m-%Y %H:%M:%S"), who,
                _clean(req.name, FIELD_CHARS), _clean(req.build_number, FIELD_CHARS),
                _clean(req.component, FIELD_CHARS), _clean(req.reason, FIELD_CHARS),
                _clean(description, DESCRIPTION_CHARS),
            )
        summarise(now)
        return None

    # The quota state, for the tests. `skipped` empties at every summary.
    report.players = players
    report.skipped = skipped
    return {(134, 2001): report}
