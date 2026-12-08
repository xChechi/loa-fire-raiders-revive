"""Crusade goddess training (plan B2 Wave 14 B4): 152_2037 and 152_2011."""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import crusade, crusadetrain, item
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

QUERY, DONATE = (152, 2037), (152, 2011)
REQ = {QUERY: "CrusadeQueryTrainReq", DONATE: "CrusadeDonateReq"}


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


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


def guild30(conn, pid, level=30):
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, ?, 0)",
                       (pid, f"g{pid}", level)).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def funds(conn, pid, gold=0, diamond=0, energy=0):
    conn.execute("UPDATE players SET gold = ?, diamond = ?, energy = ? WHERE id = ?",
                 (gold, diamond, energy, pid))
    conn.commit()


@pytest.fixture
def pid(conn):
    """A level-75 player in a level-30 guild (max_member 40), 200000 gold."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75 WHERE id = ?", (p,))
    conn.commit()
    guild30(conn, p)
    funds(conn, p, gold=200000)
    return p


@pytest.fixture
def clock():
    return Clock(at(10, 10))        # Thursday of the reference round, state 1 Regist


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return crusadetrain.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _row(conn, pid):
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (pid,)).fetchone()


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _keys(session):
    return [(svc, cmd) for svc, cmd, _ in session.outbox]


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.crusadetrain", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_two_ids(hs):
    assert set(hs) == {QUERY, DONATE}


# -- 152_2037 -------------------------------------------------------------------


def test_train_info_fresh_player(reg, hs, session, conn, pid):
    res = _call(reg, hs, session, QUERY)
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.crystal_level, res.crystal_xp, res.crystal_is_donate) == (0, 0, False)
    assert (res.angel_level, res.angel_xp, res.angel_is_donate) == (0, 0, False)
    assert session.outbox == []
    assert _row(conn, pid) is not None          # load made the row


def test_train_info_without_guild_333569_in_header(reg, hs, session, conn, pid):
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    res = _call(reg, hs, session, QUERY)
    assert session.reply_status == crusade.STATUS_NO_GUILD
    assert res.IsInitialized() and _row(conn, pid) is None


def test_train_info_in_every_state_reports_the_donation(reg, hs, session, conn, pid, clock):
    _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0
    # Regist, Match, Ready, Fight, End, then Rest of the next round
    for t in (at(10, 11), at(12, 4), at(12, 6), at(13, 12), at(13, 23, 30), at(14, 6)):
        clock.t = t
        res = _call(reg, hs, session, QUERY)
        assert session.reply_status == 0 and res.IsInitialized()
        assert (res.angel_level, res.angel_xp) == (1, 700)
    clock.t = at(10, 11)
    res = _call(reg, hs, session, QUERY)
    assert res.angel_is_donate is True and res.crystal_is_donate is True
    clock.t = at(11, 5)
    res = _call(reg, hs, session, QUERY)
    assert res.angel_is_donate is False and res.crystal_is_donate is False


# -- 152_2011 ---------------------------------------------------------------------


def test_gold_donation_mirrors_40_seats(reg, hs, session, conn, pid, cfg):
    assert int(cfg.guild_level(30)["max_member"]) == 40
    res = _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0 and res.IsInitialized()
    # 30 x 40 = 1200: level 0 needs 500 -> level 1 with 700 (level 1 needs 1000)
    assert (res.level, res.exp) == (1, 700)
    row = _row(conn, pid)
    assert (row["angel_level"], row["angel_xp"]) == (1, 700)
    assert row["donate_day"] == "2026-12-10"
    p = _player(conn, pid)
    assert p["gold"] == 200000 - 80000
    assert p["energy"] == 60
    assert _keys(session) == [(5, 2008)]
    push = session.outbox[0][2]
    assert list(push.data) == [60.0, 120000.0]   # energy, gold in field order


def test_super_donation_costs_2000_diamonds(reg, hs, session, conn, pid):
    funds(conn, pid, gold=0, diamond=2500)
    res = _call(reg, hs, session, DONATE, type=3)
    assert session.reply_status == 0
    # 100 x 40 = 4000: 500 + 1000 + 1500 -> level 3 with 1000
    assert (res.level, res.exp) == (3, 1000)
    p = _player(conn, pid)
    assert (p["diamond"], p["gold"], p["energy"]) == (500, 0, 120)


def test_donation_stamina_passes_the_cap(reg, hs, session, conn, pid, cfg):
    """Owner ruling 08-12-2026 (O-W16-1): the donation's stamina stacks above the cap."""
    assert int(cfg.xp_for_level(75)["max_energy"]) < 200
    funds(conn, pid, gold=200000, energy=200)
    _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0
    assert _player(conn, pid)["energy"] == 260
    assert list(session.outbox[0][2].data)[0] == 260.0


def test_super_donation_short_327938(reg, hs, session, conn, pid):
    funds(conn, pid, gold=200000, diamond=1999)
    res = _call(reg, hs, session, DONATE, type=3)
    assert session.reply_status == crusade.STATUS_NO_DIAMOND
    assert res.IsInitialized() and (res.level, res.exp) == (0, 0)
    assert _row(conn, pid)["donate_day"] == ""
    assert _player(conn, pid)["diamond"] == 1999


def test_second_donation_today_338102(reg, hs, session, conn, pid, clock):
    _call(reg, hs, session, DONATE, type=2)
    session.outbox.clear()
    clock.t = at(11, 4, 59)                     # still the 10-12 day (05:00 to 05:00)
    res = _call(reg, hs, session, DONATE, type=3)
    assert session.reply_status == crusade.STATUS_DONATED
    assert res.IsInitialized() and session.outbox == []
    assert _player(conn, pid)["gold"] == 120000


def test_next_day_at_0500_allowed(reg, hs, session, conn, pid, clock):
    _call(reg, hs, session, DONATE, type=2)
    clock.t = at(11, 5)
    res = _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0
    # 700 + 1200 = 1900: level 1 needs 1000 -> level 2 with 900
    assert (res.level, res.exp) == (2, 900)
    assert _row(conn, pid)["donate_day"] == "2026-12-11"
    assert _player(conn, pid)["gold"] == 40000


def test_crystal_donation_338089(reg, hs, session, conn, pid):
    res = _call(reg, hs, session, DONATE, type=1)
    assert session.reply_status == crusade.STATUS_LEVEL_FULL
    assert res.IsInitialized() and session.outbox == []
    assert _player(conn, pid)["gold"] == 200000
    assert _row(conn, pid) is not None          # load's row kept (refusal commits it)


def test_unknown_type_338101(reg, hs, session, conn, pid):
    _call(reg, hs, session, DONATE, type=4)
    assert session.reply_status == crusade.STATUS_BAD
    assert _player(conn, pid)["gold"] == 200000


def test_level_100_338089(reg, hs, session, conn, pid):
    conn.execute("INSERT INTO crusade (player_id, angel_level) VALUES (?, 100)", (pid,))
    conn.commit()
    _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == crusade.STATUS_LEVEL_FULL
    assert _player(conn, pid)["gold"] == 200000
    assert _row(conn, pid)["donate_day"] == ""


def test_donation_reaching_100_stops_with_xp_0(reg, hs, session, conn, pid):
    conn.execute("INSERT INTO crusade (player_id, angel_level, angel_xp) VALUES (?, 99, 164000)",
                 (pid,))
    conn.commit()
    res = _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0
    assert (res.level, res.exp) == (100, 0)


def test_short_gold_327937(reg, hs, session, conn, pid):
    funds(conn, pid, gold=79999)
    res = _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == crusade.STATUS_NO_GOLD
    assert res.IsInitialized() and session.outbox == []
    row = _row(conn, pid)
    assert (row["angel_level"], row["angel_xp"], row["donate_day"]) == (0, 0, "")
    assert _player(conn, pid)["gold"] == 79999


def test_donation_guild_29_338065_in_header(reg, hs, session, conn, pid):
    conn.execute("UPDATE guilds SET level = 29")
    conn.commit()
    _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == crusade.STATUS_GUILD_LEVEL
    assert _row(conn, pid) is None and _player(conn, pid)["gold"] == 200000


# -- transactions ---------------------------------------------------------------------


def test_failed_donation_rolls_back(reg, hs, session, conn, pid, monkeypatch):
    _call(reg, hs, session, QUERY)              # the row exists before the failure
    before = tuple(_row(conn, pid))
    session.outbox.clear()

    def boom(*a, **k):
        raise RuntimeError("grant_prizes failed")

    monkeypatch.setattr(item, "grant_prizes", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, DONATE, type=2)
    assert tuple(_row(conn, pid)) == before
    row = _row(conn, pid)
    assert (row["angel_level"], row["angel_xp"], row["donate_day"]) == (0, 0, "")
    p = _player(conn, pid)
    assert (p["gold"], p["energy"]) == (200000, 0)
    assert session.outbox == []


def test_failed_announce_after_every_write_rolls_back(reg, hs, session, conn, pid,
                                                     monkeypatch):
    """A failure after the spend, the energy grant, the row write and the
    queued 5_2008 keeps nothing: gold, energy, the row, the push."""
    session.outbox.append((1, 1, None))         # a push queued before the request survives

    def boom(*a, **k):
        raise RuntimeError("announce failed")

    monkeypatch.setattr(item, "announce", boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, DONATE, type=2)
    assert _row(conn, pid) is None              # load's insert rolled back too
    p = _player(conn, pid)
    assert (p["gold"], p["energy"]) == (200000, 0)
    assert session.outbox == [(1, 1, None)]



# -- Wave 17 B6a review 2: bot events applied here are pushed ---------------------------------


def test_train_handlers_push_the_bot_events_their_load_applied(reg, hs, session, conn, cfg,
                                                                pid, clock):
    import json
    enemy = {"id": crusade.ENEMY_GUILD_ID, "name": "bot1", "level": 30, "crystal_level": 10,
             "members": [{"rank": 1800 + m, "name": f"bot{m}", "level": 75, "avatar": 1,
                          "avatar_type": 2,
                          "teams": [{"team_id": crusade.BOT_TEAM_BASE + t, "road": t,
                                     "power": 10**9, "units": []} for t in crusade.ROADS]}
                         for m in range(1, crusade.BOT_MEMBERS + 1)]}
    battle = crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    battle["own"]["defence"] = {"1": [], "2": [], "3": []}
    conn.execute("INSERT INTO crusade (player_id, round, matched, joined, number, seed, enemy,"
                 " battle) VALUES (?, '2026-12-07', 1, 1, 1, 7, ?, ?)",
                 (pid, json.dumps(enemy), json.dumps(battle)))
    conn.commit()
    clock.t = at(13, 23)                            # End: every bot event is due
    _call(reg, hs, session, QUERY)
    keys = [k for k in _keys(session) if k in {(152, 2036), (152, 2042)}]
    assert (152, 2036) in keys and keys[-1] == (152, 2042)
    session.outbox.clear()
    _call(reg, hs, session, QUERY)
    assert _keys(session) == []


def test_donation_before_the_fight_refreshes_the_frozen_goddess_level(reg, hs, session, conn,
                                                                      cfg, pid, clock):
    """B6a review 3 + 4: training before the Fight start is what the bots
    meet; training during the Fight is not."""
    import json
    battle = crusade.new_battle(cfg, 10)
    battle["own"] = crusade.new_own(cfg, 0)
    battle["own"].update(defence={"1": [], "2": [], "3": []}, angel_level=0)
    conn.execute("INSERT INTO crusade (player_id, round, matched, joined, number, seed, enemy,"
                 " battle, angel_level) VALUES (?, '2026-12-07', 1, 1, 1, 7, '{}', ?, 5)",
                 (pid, json.dumps(battle)))
    conn.commit()

    def frozen():
        return json.loads(_row(conn, pid)["battle"])["own"]["angel_level"]

    clock.t = at(12, 10)                            # Ready
    _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0
    level = int(_row(conn, pid)["angel_level"])
    assert frozen() == level
    funds(conn, pid, gold=200000)
    clock.t = at(13, 12)                            # Fight, the next donation day
    _call(reg, hs, session, DONATE, type=2)
    assert session.reply_status == 0
    assert frozen() == level
