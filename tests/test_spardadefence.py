"""Island war defence line-up, fallen units and records (plan B2 Wave 12 B3):
150_2013, 150_2019, 150_2031."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import sparda, spardadefence
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00
MINE = sparda.BOT_MINE_BASE + 1 * 100000 + 2 * 10000 + 0 * 1000 + 3


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


class FailingConn:
    """A connection whose execute raises on SQL starting with `prefix`."""

    def __init__(self, conn, prefix: str) -> None:
        self._conn, self._prefix = conn, prefix

    def execute(self, sql, *args):
        if sql.lstrip().startswith(self._prefix):
            raise RuntimeError(f"forced: {self._prefix}")
        return self._conn.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._conn, name)


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


@pytest.fixture
def conn(settings):
    c = connect(settings.db_path)
    yield c
    c.close()


def _hero_entries(cfg, n=16):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player with 16 heroes and three angels, in a level-22 guild,
    with a sparda row already rolled for season S (no bots.bot)."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    for entry in _hero_entries(cfg):
        quality = int(cfg.hero_qualities(entry)[0]["quality"])
        grant_hero(conn, p, entry, quality, star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=75, star=1, commit=False)
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, 22, 0)",
                       (p, f"g{p}")).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, p))
    conn.execute("INSERT INTO sparda (player_id, season, seed, guilds) VALUES (?, ?, 7, ?)",
                 (p, S, json.dumps(_snapshot())))
    conn.commit()
    return p


def _snapshot():
    guilds = []
    for slot in range(1, sparda.BOT_GUILDS + 1):
        members = [{"rank": 100 * slot + m, "name": f"bot{slot}.{m}", "level": 75,
                    "avatar": 1, "avatar_type": 2, "power": [30000, 30000, 30000],
                    "teams": [[], [], []]}
                   for m in range(1, sparda.BOT_MEMBERS + 1)]
        guilds.append({"slot": slot, "id": sparda.BOT_GUILD_BASE + slot,
                       "name": members[0]["name"], "level": 22, "members": members})
    return guilds


@pytest.fixture
def clock():
    return Clock(at(8, 12))         # Tuesday of season S: state 2


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardadefence.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (150, 2013): "SpardaSetDefenseArmyReq",
    (150, 2019): "SpardaQueryUnitsReq",
    (150, 2031): "SpardaDefenseRecordsReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


# -- imports ------------------------------------------------------------------


def test_modules_import_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.spardadefence"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- 150_2013 -----------------------------------------------------------------------


def test_set_defence_stores_21_ints(reg, hs, session, conn, cfg, pid):
    ints = _lineup(cfg)
    res = _call(reg, hs, session, (150, 2013), units=ints)
    assert session.reply_status == 0
    assert type(res).__name__ == "SpardaSetDefenseArmyRes"
    assert json.loads(_row(conn, pid)["defence"]) == ints


def test_set_defence_level_19_hero_334113(reg, hs, session, conn, cfg, pid):
    ints = _lineup(cfg)
    conn.execute("UPDATE heroes SET level = 19 WHERE player_id = ? AND entry = ?",
                 (pid, ints[1]))
    conn.commit()
    _call(reg, hs, session, (150, 2013), units=ints)
    assert session.reply_status == 334113
    assert _row(conn, pid)["defence"] == ""


def test_set_defence_unowned_327941(reg, hs, session, conn, cfg, pid):
    ints = _lineup(cfg)
    ints[1] = 999999
    _call(reg, hs, session, (150, 2013), units=ints)
    assert session.reply_status == 327941
    assert _row(conn, pid)["defence"] == ""


def test_set_defence_any_state(reg, hs, session, conn, cfg, pid, clock):
    ints = _lineup(cfg)
    for t, state in ((at(14, 5, 5), 3), (at(14, 5, 20), 4), (at(14, 6), 1), (at(9, 10), 2)):
        clock.t = t
        assert sparda.season(cfg, t).state == state
        ints = ints[7:] + ints[:7]              # rotate the teams: a new line-up each time
        _call(reg, hs, session, (150, 2013), units=ints)
        assert session.reply_status == 0, state
        assert json.loads(_row(conn, pid)["defence"]) == ints


def test_set_defence_without_guild_333569(reg, hs, session, conn, cfg, pid):
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (150, 2013), units=_lineup(cfg))
    assert session.reply_status == 333569
    assert _row(conn, pid)["defence"] == ""


# -- 150_2019 -----------------------------------------------------------------------


def test_query_units_without_session_334110(reg, hs, session, conn, cfg, pid, clock):
    res = _call(reg, hs, session, (150, 2019), mine=MINE)
    assert session.reply_status == 334110
    assert list(res.attacker_lives) == [] and list(res.died_angels) == []
    other = {"mine": MINE + 1, "cd": clock.t + 600, "fights": 3, "army": 0,
             "dead_heroes": [], "dead_angels": [], "pending": {}}
    conn.execute("UPDATE sparda SET session = ? WHERE player_id = ?", (json.dumps(other), pid))
    conn.commit()
    _call(reg, hs, session, (150, 2019), mine=MINE)
    assert session.reply_status == 334110


def test_query_units_lists_the_dead(reg, hs, session, conn, cfg, pid, clock):
    fielded = _lineup(cfg)[:7]                  # angel + five heroes + one empty slot
    ses = {"mine": MINE, "cd": clock.t + 600, "fights": 3, "army": 0,
           "dead_heroes": [], "dead_angels": [], "pending": {}}
    ses = sparda.apply_result(ses, False, fielded, cfg)     # one loss
    conn.execute("UPDATE sparda SET session = ? WHERE player_id = ?", (json.dumps(ses), pid))
    conn.commit()
    res = _call(reg, hs, session, (150, 2019), mine=MINE)   # army absent (Triage note 2)
    assert session.reply_status == 0
    lives = list(res.attacker_lives)
    assert sorted(u.refer for u in lives) == sorted(fielded[1:6])
    for u in lives:
        assert (u.type, u.hp, u.energy) == (1, 0, 0)
        assert u.max_hp > 0
    assert list(res.died_angels) == [fielded[0]]


# -- 150_2031 -----------------------------------------------------------------------


def test_records_refused_333840(reg, hs, session, conn, cfg, pid):
    res = _call(reg, hs, session, (150, 2031))
    assert session.reply_status == 333840
    assert type(res).__name__ == "SpardaDefenseRecordsRes" and list(res.records) == []


# -- transactions (standing rule 9) ------------------------------------------------


def test_failed_set_defence_rolls_back(reg, settings, conn, cfg, pid, session):
    """A mine due before now: load mails it and queues mail_arrived, then the
    defence UPDATE raises; nothing survives."""
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 8))
    before = {t: _dump(conn, t) for t in ("sparda", "sparda_mines", "mails")}
    hs = spardadefence.handlers(reg, settings, FailingConn(conn, "UPDATE sparda SET defence"),
                                cfg, clock=Clock(at(8, 12)))
    session.outbox.append(("sentinel",))
    with pytest.raises(RuntimeError, match="forced"):
        _call(reg, hs, session, (150, 2013), units=_lineup(cfg))
    assert {t: _dump(conn, t) for t in before} == before
    assert session.outbox == [("sentinel",)]


def test_refusal_keeps_the_loads_writes(reg, hs, session, conn, cfg, pid):
    """Rule 9: a refusal after load commits load's settlement mail and its push."""
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 8))
    _call(reg, hs, session, (150, 2031))
    assert session.reply_status == 333840
    assert conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = 100280",
                        (pid,)).fetchone()[0] == 1
    assert sparda.own_mines(conn, pid) == []
    assert len(session.outbox) == 1
