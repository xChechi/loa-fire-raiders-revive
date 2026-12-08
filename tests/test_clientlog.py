"""clientlog: the client Lua error upload 134_2001 (plan 2026-12-08 Wave 17,
B7; O-W17-11). One line per report to a rotating file, rate-limited per
player, no answer, no database write."""

import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.modules import clientlog
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
STOCK = Path(".stock")
KEY = (134, 2001)


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
        client_log=tmp_path / "client-errors.log",
    )


@pytest.fixture(autouse=True)
def _release_files():
    """Close the cached file handlers so Windows can remove tmp_path."""
    yield
    for handler in clientlog._FILES.values():
        handler.close()


@pytest.fixture
def clock():
    return [datetime(2026, 12, 8, 14, 30, 5).timestamp()]


@pytest.fixture
def world(reg, settings, clock):
    handlers = clientlog.handlers(reg, settings, None, None, clock=lambda: clock[0])
    session = Session(writer=None, peer="10.0.2.15:4711", bound_port=0)
    session.player_id = 7
    return handlers, session


def _req(reg, description="attempt to index a nil value", **fields):
    req = reg.message_class("BugReportReq")()
    req.name = fields.get("name", "Stefan")
    req.build_number = fields.get("build_number", "1.0.0.5")
    req.component = fields.get("component", "lua error")
    req.category = "3"
    req.reason = fields.get("reason", "execute lua error")
    req.description = description
    return req


def _lines(settings) -> list[str]:
    path = settings.client_log
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8").splitlines()


def test_module_imports_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.clientlog"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_module_imports_only_net_settings_and_stdlib():
    source = (ROOT / "server/modules/clientlog.py").read_text(encoding="utf-8")
    imports = [ln.split()[1] for ln in source.splitlines()
               if ln.startswith(("import ", "from "))]
    own = [m for m in imports if m.startswith("server")]
    assert all(m.startswith("server.net.") or m == "server.settings" for m in own), own


def test_report_writes_one_line_with_player_id(reg, settings, world):
    handlers, session = world
    handlers[KEY](session, _req(reg))
    assert _lines(settings) == [
        "08-12-2026 14:30:05 player 7 name Stefan build 1.0.0.5 component lua error "
        "reason execute lua error | attempt to index a nil value"
    ]


def test_report_before_login_is_keyed_by_the_peer(reg, settings, world):
    handlers, _ = world
    anon = Session(writer=None, peer="10.0.2.15:4711", bound_port=0)
    handlers[KEY](anon, _req(reg))
    assert _lines(settings)[0].startswith("08-12-2026 14:30:05 player peer 10.0.2.15 name ")


def test_reconnect_from_a_new_port_shares_the_quota(reg, settings, world):
    """An unauthenticated peer is keyed by its IP: a reconnect gets a new
    port, not a new allowance."""
    handlers, _ = world
    for n in range(12):
        anon = Session(writer=None, peer=f"10.0.2.15:{4700 + n}", bound_port=0)
        handlers[KEY](anon, _req(reg, f"error {n}"))
    assert len(_lines(settings)) == 10
    ipv6 = Session(writer=None, peer="::1:4711", bound_port=0)
    handlers[KEY](ipv6, _req(reg))
    assert " player peer ::1 name " in _lines(settings)[-1]


def test_state_of_earlier_days_is_pruned(reg, settings, world, clock):
    handlers, session = world
    for n in range(5):
        anon = Session(writer=None, peer=f"10.0.0.{n}:1", bound_port=0)
        handlers[KEY](anon, _req(reg, "boom"))
        anon.player_id = 100 + n
        handlers[KEY](anon, _req(reg, "boom"))
    report = handlers[KEY]
    report(session, _req(reg, "dupe"))
    report(session, _req(reg, "dupe"))                 # counted, not written
    assert len(report.players) == 11
    assert report.skipped != {}
    clock[0] = datetime(2026, 12, 9, 0, 5, 0).timestamp()   # the next day
    report(session, _req(reg, "tomorrow"))
    assert list(report.players) == ["player 7"]
    assert report.skipped == {}


def test_no_answer_is_sent(reg, world):
    handlers, session = world
    assert handlers[KEY](session, _req(reg)) is None
    assert session.outbox == []
    assert session.reply_status == 0


def test_report_writes_no_database(reg, settings, world):
    handlers, session = world
    handlers[KEY](session, _req(reg))
    assert not settings.db_path.exists()


def test_rate_limit_per_minute_and_dedupe(reg, settings, world, clock, caplog):
    handlers, session = world
    handlers[KEY](session, _req(reg, "same"))
    clock[0] += 30
    handlers[KEY](session, _req(reg, "same"))          # identical within 60 s: counted
    assert len(_lines(settings)) == 1
    for n in range(12):                                # 9 more fit the minute, 3 do not
        handlers[KEY](session, _req(reg, f"error {n}"))
    assert len(_lines(settings)) == 10
    other = Session(writer=None, peer="p2", bound_port=0)
    other.player_id = 8
    handlers[KEY](other, _req(reg, "error 0"))         # the limit is per player
    assert len(_lines(settings)) == 11
    clock[0] += 31                                     # "same" is 61 s old now
    with caplog.at_level(logging.INFO, logger="loa.clientlog"):
        handlers[KEY](session, _req(reg, "same"))
    assert _lines(settings)[-1].endswith("| same")
    assert len(_lines(settings)) == 12
    # the suppressed reports are summarised in the server log, once
    summary = [r.getMessage() for r in caplog.records if r.name == "loa.clientlog"]
    assert summary == ["client error reports not written in the last minute: "
                       "player 7: 1 duplicate, 3 over 10 a minute"]
    clock[0] += 61
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="loa.clientlog"):
        handlers[KEY](session, _req(reg, "fresh"))
    assert [r for r in caplog.records if r.name == "loa.clientlog"] == []


def test_daily_cap(reg, settings, world, clock, caplog):
    handlers, session = world
    for n in range(205):
        clock[0] += 7                                  # under 10 a minute
        handlers[KEY](session, _req(reg, f"error {n}"))
    assert len(_lines(settings)) == 200
    assert _lines(settings)[-1].endswith("| error 199")
    clock[0] = datetime(2026, 12, 9, 0, 0, 1).timestamp()   # the next day
    with caplog.at_level(logging.INFO, logger="loa.clientlog"):
        handlers[KEY](session, _req(reg, "error tomorrow"))
    assert len(_lines(settings)) == 201
    assert "player 7: 5 over 200 a day" in " ".join(
        r.getMessage() for r in caplog.records if r.name == "loa.clientlog")


def test_every_field_escaped_and_cut(reg, settings, world):
    handlers, session = world
    long = "x" * 300
    req = _req(reg, "line1\nline2\r\n" + "d" * 5000, name="a\nb", build_number="1\r2",
               component="c\nc", reason=long + "\n")
    handlers[KEY](session, req)
    lines = _lines(settings)
    assert len(lines) == 1
    line = lines[0]
    assert "name a\\nb build 1\\r2 component c\\nc reason " + "x" * 200 + " | " in line
    description = line.split(" | ", 1)[1]
    assert description.startswith("line1\\nline2\\r\\n")
    assert len(description) == 4000


def test_every_line_break_str_splitlines_knows_is_escaped(reg, settings, world):
    handlers, session = world
    breaks = "\n\r\x0b\x0c\x1c\x1d\x1e\x85  "
    handlers[KEY](session, _req(reg, "a" + breaks + "b", component="c" + breaks))
    text = settings.client_log.read_text(encoding="utf-8")
    assert len(text.splitlines()) == 1
    assert text.endswith(" | a\\n\\r\\x0b\\x0c\\x1c\\x1d\\x1e\\x85\\u2028\\u2029b\n")
    assert " component c\\n\\r\\x0b" in text


def test_build_handlers_twice_attaches_one_file_handler(reg, settings, clock):
    first = clientlog.handlers(reg, settings, None, None, clock=lambda: clock[0])
    second = clientlog.handlers(reg, settings, None, None, clock=lambda: clock[0])
    logger = clientlog._logger_for(settings)
    assert len(logger.handlers) == 1
    assert logger.propagate is False
    handler = logger.handlers[0]
    assert handler.maxBytes == 1024 * 1024 and handler.backupCount == 5
    assert handler.encoding == "utf-8"
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = 7
    first[KEY](session, _req(reg, "one"))
    second[KEY](session, _req(reg, "two"))
    assert [ln.rsplit(" | ", 1)[1] for ln in _lines(settings)] == ["one", "two"]


def test_two_paths_write_two_files(reg, settings, tmp_path, clock):
    other = Settings(**{**settings.__dict__, "client_log": tmp_path / "other.log"})
    a = clientlog.handlers(reg, settings, None, None, clock=lambda: clock[0])
    b = clientlog.handlers(reg, other, None, None, clock=lambda: clock[0])
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = 7
    a[KEY](session, _req(reg, "to a"))
    b[KEY](session, _req(reg, "to b"))
    assert [ln.rsplit(" | ", 1)[1] for ln in _lines(settings)] == ["to a"]
    assert (tmp_path / "other.log").read_text(encoding="utf-8").endswith("| to b\n")


def test_default_path_is_next_to_the_db(reg, tmp_path, clock):
    plain = Settings(
        stock_dir=STOCK, db_path=tmp_path / "sub" / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )
    handlers = clientlog.handlers(reg, plain, None, None, clock=lambda: clock[0])
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = 7
    handlers[KEY](session, _req(reg))
    assert (tmp_path / "sub" / "client-errors.log").is_file()
