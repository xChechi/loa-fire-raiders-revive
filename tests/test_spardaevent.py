"""Island war random events, the treasure chest on the map (plan B2 Wave 13
B1): 150_2037, 150_2039."""

import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player
from server.modules import drops, item, sparda, spardaevent
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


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


@pytest.fixture
def pid(conn):
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(at(8, 6))          # Tuesday of the reference season, state 2


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardaevent.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (150, 2037): "SpardaQueryRandomEventReq",
    (150, 2039): "SpardaFinishTreasureEventReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def guild22(conn, pid, level=22):
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, ?, 0)",
                       (pid, f"g{pid}", level)).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _snapshot():
    """A hand-written snapshot: 7 guilds x 6 members (no bots.bot)."""
    guilds = []
    for slot in range(1, sparda.BOT_GUILDS + 1):
        members = [{"rank": 100 * slot + m, "name": f"bot{slot}.{m}", "level": 75,
                    "avatar": 1, "avatar_type": 2, "power": [30000, 30000, 30000],
                    "teams": [[], [], []]}
                   for m in range(1, sparda.BOT_MEMBERS + 1)]
        guilds.append({"slot": slot, "id": sparda.BOT_GUILD_BASE + slot,
                       "name": members[0]["name"], "level": 22, "members": members})
    return guilds


def _seed_row(conn, pid, season=S, seed=7, **cols):
    """A sparda row already rolled for `season`."""
    conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
    values = {"season": season, "seed": seed, "guilds": json.dumps(_snapshot()), **cols}
    conn.execute("UPDATE sparda SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


def _ready(conn, pid, **cols):
    guild22(conn, pid)
    return _seed_row(conn, pid, **cols)


def _events(conn, pid):
    return json.loads(_row(conn, pid)["events"])


def _listed(res):
    return [(e.id, e.entry) for e in res.revents]


def _balances(conn, pid):
    p = conn.execute("SELECT gold, diamond, energy FROM players WHERE id = ?", (pid,)).fetchone()
    items = conn.execute("SELECT entry, amount FROM items WHERE player_id = ? ORDER BY entry",
                         (pid,)).fetchall()
    return tuple(p), [tuple(r) for r in items]


# -- imports and registration ----------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.spardaevent", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_two_ids(hs):
    assert set(hs) == {(150, 2037), (150, 2039)}


# -- the schedule (O-W13-10) -----------------------------------------------------


def test_first_spawn_at_0500_then_7h30_to_8h(conn, pid, cfg):
    row = _seed_row(conn, pid)
    sched = spardaevent.schedule(cfg, row, "2026-12-08")
    times = [t for _k, t, _ids in sched]
    assert [k for k, _t, _ids in sched] == list(range(1, len(sched) + 1))
    assert times[0] == at(8, 5)
    assert all(27000 <= b - a <= 28800 for a, b in zip(times, times[1:]))
    assert all(at(8, 5) <= t < at(9, 5) for t in times)
    assert len(sched) >= 3
    assert all(len(ids) == 1 for _k, _t, ids in sched)          # count_min = count_max = 1


def test_ids_encode_day_and_spawn(conn, pid, cfg):
    row = _seed_row(conn, pid)
    sched = spardaevent.schedule(cfg, row, "2026-12-08")
    assert sched[0][2] == [(2026120810, 1000)]
    for k, _t, ids in sched:
        assert [i for i, _e in ids] == [2026120800 + 10 * k]
        assert all(i < 2 ** 32 for i, _e in ids)


def test_same_seed_same_schedule(conn, pid, cfg):
    row = _seed_row(conn, pid)
    assert spardaevent.schedule(cfg, row, "2026-12-08") == \
        spardaevent.schedule(cfg, row, "2026-12-08")
    other = _seed_row(conn, pid, seed=8)
    assert spardaevent.schedule(cfg, other, "2026-12-08") != \
        spardaevent.schedule(cfg, row, "2026-12-08")


def test_other_day_other_schedule(conn, pid, cfg):
    row = _seed_row(conn, pid)

    def gaps(day, start):
        return [t - start for _k, t, _ids in spardaevent.schedule(cfg, row, day)]

    assert gaps("2026-12-08", at(8, 5)) != gaps("2026-12-09", at(9, 5))


def test_schedule_uses_the_stored_seed_not_arena_seed(conn, pid, cfg):
    row = _seed_row(conn, pid)
    before = spardaevent.schedule(cfg, row, "2026-12-08")
    conn.execute("UPDATE players SET arena_seed = 99 WHERE id = ?", (pid,))
    conn.commit()
    assert spardaevent.schedule(cfg, _row(conn, pid), "2026-12-08") == before


# -- 150_2037 ---------------------------------------------------------------------


def test_query_lists_the_current_chest(reg, hs, session, conn, pid):
    _ready(conn, pid)
    res = _call(reg, hs, session, (150, 2037))
    assert session.reply_status == 0 and res.IsInitialized()
    assert _listed(res) == [(2026120810, 1000)]


def test_query_lists_the_later_spawn_after_its_time(reg, hs, session, conn, pid, cfg, clock):
    row = _ready(conn, pid)
    sched = spardaevent.schedule(cfg, row, "2026-12-08")
    clock.t = sched[1][1] - 1
    assert _listed(_call(reg, hs, session, (150, 2037))) == [(2026120810, 1000)]
    clock.t = sched[1][1]
    assert _listed(_call(reg, hs, session, (150, 2037))) == [(2026120820, 1000)]


def test_query_state_1_lists_nothing(reg, hs, session, conn, pid, clock):
    _ready(conn, pid)
    clock.t = at(14, 6)
    res = _call(reg, hs, session, (150, 2037))
    assert session.reply_status == 0 and res.IsInitialized()
    assert _listed(res) == []


def test_query_without_guild_333569_in_header(reg, hs, session, conn, pid):
    res = _call(reg, hs, session, (150, 2037))
    assert session.reply_status == 333569
    assert res.IsInitialized() and _listed(res) == [] and session.outbox == []
    assert _row(conn, pid) is None


# -- 150_2039 ---------------------------------------------------------------------


def test_open_pays_the_roll_and_hides_the_chest(reg, hs, session, conn, pid, cfg, clock):
    row = _ready(conn, pid)
    (_g, diamond0, _e), items0 = _balances(conn, pid)
    expect = drops.roll(cfg, 1329900, random.Random(f"7:{2026120810}"))
    res = _call(reg, hs, session, (150, 2039), id=2026120810)
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.id == 2026120810
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == drops.as_triples(expect)
    gems = sum(d.amount for d in expect if d.category == item.CATEGORY_DIAMOND)
    (_g, diamond1, _e), items1 = _balances(conn, pid)
    assert gems > 0 and diamond1 == diamond0 + gems
    assert len(items1) > len(items0)
    assert _events(conn, pid) == {"day": "2026-12-08", "opened": [2026120810]}
    assert (5, 2008) in [(svc, cmd) for svc, cmd, _ in session.outbox]
    session.outbox.clear()
    assert _listed(_call(reg, hs, session, (150, 2037))) == []
    sched = spardaevent.schedule(cfg, row, "2026-12-08")
    clock.t = sched[1][1]
    assert _listed(_call(reg, hs, session, (150, 2037))) == [(2026120820, 1000)]


def test_open_twice_327974(reg, hs, session, conn, pid):
    _ready(conn, pid)
    _call(reg, hs, session, (150, 2039), id=2026120810)
    before = _balances(conn, pid)
    session.outbox.clear()
    res = _call(reg, hs, session, (150, 2039), id=2026120810)
    assert session.reply_status == 327974
    assert res.IsInitialized() and list(res.prizes) == []
    assert _balances(conn, pid) == before and session.outbox == []
    assert _events(conn, pid)["opened"] == [2026120810]


def test_open_unknown_id_327974(reg, hs, session, conn, pid):
    _ready(conn, pid)
    before = _balances(conn, pid)
    for bad in (2026120820, 2026120710, 123):
        res = _call(reg, hs, session, (150, 2039), id=bad)
        assert session.reply_status == 327974 and res.IsInitialized()
    assert _balances(conn, pid) == before
    assert _events(conn, pid) == {}


def test_open_in_state_1_327974(reg, hs, session, conn, pid, clock):
    _ready(conn, pid)
    clock.t = at(14, 6)
    _call(reg, hs, session, (150, 2039), id=2026121410)
    assert session.reply_status == 327974


def test_limit_3_a_day(reg, hs, session, conn, pid, cfg, clock):
    row = _ready(conn, pid)
    sched = spardaevent.schedule(cfg, row, "2026-12-08")
    assert len(sched) == 4                  # seed 7: a fourth spawn before 09-12 05:00
    for k in range(3):
        clock.t = sched[k][1]
        _call(reg, hs, session, (150, 2039), id=sched[k][2][0][0])
        assert session.reply_status == 0
    clock.t = sched[3][1]
    assert _listed(_call(reg, hs, session, (150, 2037))) == []
    _call(reg, hs, session, (150, 2039), id=sched[3][2][0][0])
    assert session.reply_status == 327974
    assert len(_events(conn, pid)["opened"]) == 3


def test_new_day_resets_opened(reg, hs, session, conn, pid, clock):
    _ready(conn, pid)
    _call(reg, hs, session, (150, 2039), id=2026120810)
    clock.t = at(9, 5)
    assert _listed(_call(reg, hs, session, (150, 2037))) == [(2026120910, 1000)]
    _call(reg, hs, session, (150, 2039), id=2026120910)
    assert session.reply_status == 0
    assert _events(conn, pid) == {"day": "2026-12-09", "opened": [2026120910]}


def test_refusal_commits_the_load(reg, hs, session, conn, pid):
    _ready(conn, pid, day="2026-12-01", robs_used=3)
    _call(reg, hs, session, (150, 2039), id=123)
    assert session.reply_status == 327974
    conn.rollback()
    row = _row(conn, pid)
    assert (row["day"], row["robs_used"]) == ("2026-12-08", 0)


# -- transactions (standing rule 9) -----------------------------------------------


def test_failed_open_rolls_back(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid)
    before, events = _balances(conn, pid), _events(conn, pid)
    real = item.grant_prizes

    def boom(*a, **k):
        real(*a, **k)
        raise RuntimeError("forced after the grant")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (150, 2039), id=2026120810)
    assert _balances(conn, pid) == before
    assert _events(conn, pid) == events
    assert session.outbox == []
