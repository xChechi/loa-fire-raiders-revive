"""Peak PvP morale and red packets (plan B2 Wave 11 B3): 153_2021, 153_2023."""

import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, item, magic, magicmorale
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
ANGELS = (500000, 600000, 700000)
STRONG = 1_000_000


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute (edition Saturday 05-12-2026)."""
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


def _hero_entries(cfg, n=16):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player, VIP 0, 10000 diamonds, 16 heroes and three angels."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3, diamond = 10000 WHERE id = ?",
                 (p,))
    for entry in _hero_entries(cfg):
        quality = int(cfg.hero_qualities(entry)[0]["quality"])
        grant_hero(conn, p, entry, quality, star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=1, star=1, commit=False)
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(at(5, 20, 5))


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return magicmorale.handlers(reg, settings, conn, cfg, rng=random.Random(7), clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


def _row(conn, pid):
    return conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()


def _set(conn, pid, **cols):
    conn.execute("UPDATE magic SET " + ", ".join(f"{k} = ?" for k in cols)
                 + " WHERE player_id = ?", (*cols.values(), pid))
    conn.commit()


def _join(reg, cfg, conn, pid, **cols):
    """Create the row on Friday 04-12 and sign up with the five-hero line-up."""
    magic.load(reg, conn, cfg, pid, at(4, 12))
    _set(conn, pid, joined=1, lineup=json.dumps(_lineup(cfg)), **cols)


def _diamond(conn, pid):
    return int(conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])


def _amount(conn, pid, entry):
    r = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                     (pid, entry)).fetchone()
    return int(r["amount"]) if r else 0


def _count(conn, table):
    return sum(1 for _ in conn.execute(f"SELECT * FROM {table}"))


def _pushes(session, cmd):
    return [m for (svc, c, m) in session.outbox if (svc, c) == (153, cmd)]


@pytest.fixture(scope="module")
def template(reg, cfg, tmp_path_factory):
    """One real bot's unit rows (with their fight bytes), built once."""
    c = connect(tmp_path_factory.mktemp("tpl") / "player.db")
    p = create_player(c, "tpl", "tpl", guide_id=0)
    c.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    entry = _hero_entries(cfg)[0]
    grant_hero(c, p, entry, int(cfg.hero_qualities(entry)[0]["quality"]), star=1, level=75)
    rows = magic._unit_rows(bots.bot(reg, cfg, c, p, 1).units)
    c.close()
    return rows


def _strong_if_full(teams):
    """The player's power: strong with two heroes in team 1, else 1."""
    return STRONG if teams and int(teams[0]["heros"][1]) else 1


@pytest.fixture
def fixed(monkeypatch, template):
    """magic._entrant with fixed powers: bot r has 100000 - r per team, the
    player STRONG with a full team 1, else 1 (the test_magic helper)."""

    def fake(registry, cfg, conn, pid, rank, cache, teams=None):
        p = _strong_if_full(teams) if rank == 0 else 100_000 - rank
        return {"rank": rank, "name": "self" if rank == 0 else f"bot {rank}", "level": 75,
                "avatar": 1, "avatar_type": 2, "power": [p] * 3,
                "teams": [json.loads(json.dumps(template)) for _ in range(3)]}

    monkeypatch.setattr(magic, "_entrant", fake)


def _ed(reg, cfg, conn, pid, now):
    """The edition as a load at `now` would see it, rolled back (nothing kept)."""
    _, ed, _ = magic.load(reg, conn, cfg, pid, now, commit=False)
    conn.rollback()
    return ed


def _inspire(hs, session, query):
    req = type("Req", (), {"query": query})()
    return hs[(153, 2021)](session, req)


def _grab(hs, session, owner, final=False):
    req = type("Req", (), {"owner": owner, "final": final})()
    return hs[(153, 2023)](session, req)


# -- imports ---------------------------------------------------------------------


def test_modules_import_in_a_fresh_interpreter():
    for module in ("server.modules.magicmorale", "server.modules.magic", "server.__main__"):
        proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                              cwd=ROOT, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr


# -- 153_2021 --------------------------------------------------------------------


def test_query_answers_price_2000_at_morale_0(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    res = _inspire(hs, session, 1)
    assert session.reply_status == 0
    assert (res.morale, res.morale_diamond, res.morale_max, res.query, res.flag) == (
        0, 2000, 100, 1, 0)
    assert _diamond(conn, pid) == 10000 and _row(conn, pid)["morale"] == 0


def test_inspire_charges_2000_adds_10_and_pushes_2034(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    res = _inspire(hs, session, 2)
    assert session.reply_status == 0
    assert _diamond(conn, pid) == 8000
    row = _row(conn, pid)
    assert (row["morale"], row["inspires"]) == (10, 1)
    assert (res.morale, res.morale_diamond, res.morale_max, res.query) == (10, 2000, 100, 2)
    [push] = _pushes(session, 2034)
    assert (push.owner, push.catalog, push.amount, push.rest, push.district) == (pid, 1, 5, 5, 1)
    diamonds = [m for (svc, c, m) in session.outbox if (svc, c) == (5, 2008)]
    assert diamonds and diamonds[-1].data[-1] == 8000


def test_inspire_in_final_prep_pushes_catalog_2(reg, cfg, conn, pid, hs, session, clock, fixed):
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 21, 5)
    _inspire(hs, session, 2)
    assert session.reply_status == 0
    [push] = _pushes(session, 2034)
    assert (push.catalog, push.amount, push.rest) == (2, 5, 5)


def test_third_inspire_costs_2500(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    _inspire(hs, session, 2)
    res = _inspire(hs, session, 2)
    assert _diamond(conn, pid) == 10000 - 4000
    assert (res.morale, res.morale_diamond) == (20, 2500)
    res = _inspire(hs, session, 2)
    assert _diamond(conn, pid) == 10000 - 4000 - 2500
    assert (res.morale, res.morale_diamond) == (30, 2500)
    assert _row(conn, pid)["inspires"] == 3
    assert [p.amount for p in _pushes(session, 2034)] == [5, 10, 15]


def test_inspire_at_100_refused_338133(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid, morale=100, inspires=10)
    res = _inspire(hs, session, 2)
    assert session.reply_status == 338133
    assert res.ByteSize() == 0
    assert _diamond(conn, pid) == 10000 and _row(conn, pid)["morale"] == 100
    assert not _pushes(session, 2034)


def test_inspire_short_refused_327938(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    conn.execute("UPDATE players SET diamond = 1999 WHERE id = ?", (pid,))
    conn.commit()
    _inspire(hs, session, 2)
    assert session.reply_status == 327938
    assert _diamond(conn, pid) == 1999 and _row(conn, pid)["morale"] == 0


def test_inspire_eliminated_refused_338134(reg, cfg, conn, pid, hs, session, clock, fixed):
    _join(reg, cfg, conn, pid)
    magic.load(reg, conn, cfg, pid, at(5, 18, 5))         # strong at 14:00: qualified
    lu = _lineup(cfg)
    for k in range(3):
        for j in range(2, 7):
            lu[k * 7 + j] = 0
    _set(conn, pid, lineup=json.dumps(lu))                 # weak at 20:00: round 0 lost
    _inspire(hs, session, 2)
    assert session.reply_status == 338134
    assert _diamond(conn, pid) == 10000 and _row(conn, pid)["morale"] == 0


def test_inspire_non_qualifier_refused_338134(reg, cfg, conn, pid, hs, session, fixed):
    magic.load(reg, conn, cfg, pid, at(4, 12))             # never joined
    _inspire(hs, session, 2)
    assert session.reply_status == 338134


def test_inspire_in_group_stage_refused_338128(reg, cfg, conn, pid, hs, session, clock, fixed):
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 15)
    res = _inspire(hs, session, 1)
    assert session.reply_status == 338128 and res.ByteSize() == 0


def test_inspire_after_the_final_refused_338128(reg, cfg, conn, pid, hs, session, clock,
                                                fixed):
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 21, 40)
    res = _inspire(hs, session, 1)                          # the query still answers in 6
    assert session.reply_status == 0 and res.morale_max == 100
    _inspire(hs, session, 2)
    assert session.reply_status == 338128
    assert _diamond(conn, pid) == 10000


def test_inspire_below_level_60_refused_327957(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    conn.execute("UPDATE players SET level = 59 WHERE id = ?", (pid,))
    conn.commit()
    _inspire(hs, session, 1)
    assert session.reply_status == 327957


def test_auto_inspire_on_at_vip_0_refused_327951_off_allowed(reg, cfg, conn, pid, hs, session,
                                                            fixed):
    # O-W20-10: turning auto-inspire off is always allowed.
    _join(reg, cfg, conn, pid)
    _inspire(hs, session, 3)
    assert session.reply_status == 327951
    assert _row(conn, pid)["auto_inspire"] == 0
    session.reply_status = 0
    res = _inspire(hs, session, 4)
    assert session.reply_status == 0 and (res.query, res.flag) == (4, 0)


def test_auto_on_at_vip16_sets_the_flag_and_answers_flag_1(reg, cfg, conn, pid, hs, session,
                                                          fixed):
    _join(reg, cfg, conn, pid)
    conn.execute("UPDATE players SET vip = 16 WHERE id = ?", (pid,))
    conn.commit()
    res = _inspire(hs, session, 3)
    assert session.reply_status == 0
    assert (res.query, res.flag, res.morale_max) == (3, 1, 100)
    assert _row(conn, pid)["auto_inspire"] == 1


def test_auto_off_clears_the_flag(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid, auto_inspire=1)
    conn.execute("UPDATE players SET vip = 16 WHERE id = ?", (pid,))
    conn.commit()
    res = _inspire(hs, session, 4)
    assert session.reply_status == 0
    assert (res.query, res.flag) == (4, 0)
    assert _row(conn, pid)["auto_inspire"] == 0


def test_auto_on_settles_vip_first(reg, cfg, conn, pid, hs, session, fixed):
    from server.modules import vip
    _join(reg, cfg, conn, pid)
    conn.execute("UPDATE players SET vip = 15, vip_xp = ? WHERE id = ?",
                 (vip.VIP_EXP[15], pid))                  # VIP 16's threshold, stored 15
    conn.commit()
    res = _inspire(hs, session, 3)
    assert session.reply_status == 0 and res.flag == 1
    assert _row(conn, pid)["auto_inspire"] == 1
    assert int(conn.execute("SELECT vip FROM players WHERE id = ?", (pid,)).fetchone()[0]) == 16


def test_query_answers_the_stored_flag(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid, auto_inspire=1)
    res = _inspire(hs, session, 1)
    assert session.reply_status == 0 and (res.query, res.flag) == (1, 1)


def test_failed_inspire_rolls_back(reg, cfg, conn, pid, hs, session, fixed):
    """The first load of the day sends the group mail in the handler's own
    transaction; the morale update fails after db.spend."""
    _join(reg, cfg, conn, pid)
    mails, eds, reports = _count(conn, "mails"), _count(conn, "magic_editions"), _count(
        conn, "fight_reports")
    conn.execute("CREATE TRIGGER boom BEFORE UPDATE OF morale ON magic"
                 " BEGIN SELECT RAISE(ABORT, 'boom'); END")
    conn.commit()
    with pytest.raises(Exception, match="boom"):
        _inspire(hs, session, 2)
    assert _diamond(conn, pid) == 10000
    row = _row(conn, pid)
    assert (row["morale"], row["inspires"], row["group_mailed"]) == (0, 0, 0)
    assert (_count(conn, "mails"), _count(conn, "magic_editions"),
            _count(conn, "fight_reports")) == (mails, eds, reports)
    assert session.outbox == []


# -- 153_2023 --------------------------------------------------------------------


def test_grab_pays_902100_and_pushes_2032(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    carrier = sorted(magic.packet_carriers(_ed(reg, cfg, conn, pid, at(5, 20, 5)), 1))[0]
    before = (_diamond(conn, pid), _amount(conn, pid, 2100), _amount(conn, pid, 1130))
    res = _grab(hs, session, carrier)
    assert session.reply_status == 0
    assert [(e.category, e.refer, e.amount) for e in res.prizeEntries] == [(0, 902100, 1)]
    after = (_diamond(conn, pid), _amount(conn, pid, 2100), _amount(conn, pid, 1130))
    assert tuple(a - b for a, b in zip(after, before)) == (90, 6, 6)
    assert json.loads(_row(conn, pid)["grabbed"]) == [f"1:{carrier}"]
    [push] = _pushes(session, 2032)
    assert (push.player1, push.player2, push.catalog, push.amount, push.rest,
            push.district1, push.district2) == (carrier, pid, 1, 5, 4, 1, 1)
    notes = [m for (svc, c, m) in session.outbox if (svc, c) == (5, 2008)]
    assert any(m.ident == 1 and after[0] in list(m.data) for m in notes)      # diamond
    assert any(2100.0 in list(m.data) and 1130.0 in list(m.data) for m in notes)


def test_grab_final_packet_of_a_finalist(reg, cfg, conn, pid, hs, session, clock, fixed):
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 21, 5)
    [carrier] = magic.packet_carriers(_ed(reg, cfg, conn, pid, clock.t), 2)
    _grab(hs, session, carrier, final=True)
    assert session.reply_status == 0
    assert json.loads(_row(conn, pid)["grabbed"]) == [f"2:{carrier}"]
    [push] = _pushes(session, 2032)
    assert (push.catalog, push.amount, push.rest) == (2, 5, 4)


def test_grab_twice_refused_338130(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    carrier = sorted(magic.packet_carriers(_ed(reg, cfg, conn, pid, at(5, 20, 5)), 1))[0]
    _grab(hs, session, carrier)
    d = _diamond(conn, pid)
    session.outbox.clear()
    res = _grab(hs, session, carrier)
    assert session.reply_status == 338130 and res.ByteSize() == 0
    assert _diamond(conn, pid) == d and not _pushes(session, 2032)


def test_grab_own_refused_327986(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid, inspires=1, morale=10)
    _grab(hs, session, pid)
    assert session.reply_status == 327986


def test_grab_final_packet_of_a_non_finalist_refused_338131(reg, cfg, conn, pid, hs, session,
                                                            clock, fixed):
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 21, 5)
    ed = _ed(reg, cfg, conn, pid, clock.t)
    other = sorted(magic.packet_carriers(ed, 1) - magic.packet_carriers(ed, 2))[0]
    _grab(hs, session, other, final=True)
    assert session.reply_status == 338131
    assert json.loads(_row(conn, pid)["grabbed"]) == []


def test_grab_not_a_carrier_refused_338131(reg, cfg, conn, pid, hs, session, fixed):
    _join(reg, cfg, conn, pid)
    _grab(hs, session, bots.BOT_OBJ_BASE + 1999)
    assert session.reply_status == 338131


def test_grab_in_group_stage_refused_338128(reg, cfg, conn, pid, hs, session, clock, fixed):
    _join(reg, cfg, conn, pid)
    clock.t = at(5, 15)
    _grab(hs, session, bots.BOT_OBJ_BASE + 1)
    assert session.reply_status == 338128


def test_failed_grab_rolls_back(reg, cfg, conn, pid, hs, session, fixed, monkeypatch):
    _join(reg, cfg, conn, pid)
    carrier = sorted(magic.packet_carriers(_ed(reg, cfg, conn, pid, at(5, 20, 5)), 1))[0]
    mails, d = _count(conn, "mails"), _diamond(conn, pid)

    def boom(*a, **k):
        raise RuntimeError("grant failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError, match="grant failed"):
        _grab(hs, session, carrier)
    row = _row(conn, pid)
    assert (row["grabbed"], row["group_mailed"]) == ("[]", 0)
    assert _diamond(conn, pid) == d and _count(conn, "mails") == mails
    assert session.outbox == []
