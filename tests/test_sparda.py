"""The island war core (plan B2 Wave 12 A3a): the weekly season, the gate,
the map and the mines tables, the bot-guild snapshot, bot mines, own mines
and their settlement mail, the robbing counters, the defence check and load."""

import base64
import json
import logging
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, day_key, grant_angel, grant_hero
from server.modules import bots, item, mail, sparda
from server.net.registry import Registry

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "player.db")
    yield c
    c.close()


def _hero_entries(cfg, n=16):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player with 16 heroes and three angels, in no guild."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    for entry in _hero_entries(cfg):
        quality = int(cfg.hero_qualities(entry)[0]["quality"])
        grant_hero(conn, p, entry, quality, star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=75, star=1, commit=False)
    conn.commit()
    return p


def guild22(conn, pid, level=22):
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, ?, 0)",
                       (pid, f"g{pid}", level)).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def vip(conn, pid, n):
    conn.execute("UPDATE players SET vip = ? WHERE id = ?", (n, pid))
    conn.commit()


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


def _snapshot(powers=(30000, 30000, 30000)):
    """A hand-written snapshot: 7 guilds x 6 members with fixed powers."""
    guilds = []
    for slot in range(1, sparda.BOT_GUILDS + 1):
        members = [{"rank": 100 * slot + m, "name": f"bot{slot}.{m}", "level": 75,
                    "avatar": 1, "avatar_type": 2, "power": list(powers),
                    "teams": [[], [], []]}
                   for m in range(1, sparda.BOT_MEMBERS + 1)]
        guilds.append({"slot": slot, "id": sparda.BOT_GUILD_BASE + slot,
                       "name": members[0]["name"], "level": 22, "members": members})
    return guilds


def _seed_row(conn, pid, season=S, seed=7, **cols):
    """A sparda row already rolled for `season` (no bots.bot)."""
    conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
    values = {"season": season, "seed": seed, "guilds": json.dumps(_snapshot()), **cols}
    conn.execute("UPDATE sparda SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", [
    "server.modules.sparda", "server.modules.tournament", "server.modules.guild",
    "server.modules.player", "server.modules.shop", "server.__main__",
])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- calendar (O-W12-1, settled 1) ------------------------------------------------


def test_states_through_the_week(cfg):
    def st(t):
        s = sparda.season(cfg, t)
        return s.state, s.name

    assert st(at(7, 4, 59)) == (2, "2026-11-30")
    assert st(at(7, 5, 0)) == (3, "2026-11-30")
    assert st(at(7, 5, 14)) == (3, "2026-11-30")
    assert st(at(7, 5, 15)) == (4, "2026-11-30")
    assert st(at(7, 5, 30)) == (1, "2026-11-30")
    assert st(at(7, 8, 59)) == (1, "2026-11-30")
    s = sparda.season(cfg, at(7, 9, 0))
    assert (s.state, s.name, s.match) == (2, S, 20261207)
    assert (s.start, s.end) == (at(7, 9), at(14, 9))
    assert st(at(13, 23, 0)) == (2, S)
    assert st(at(14, 5, 0)) == (3, S)


def test_state_end_is_the_next_boundary(cfg):
    assert sparda.season(cfg, at(8, 10)).state_end == at(14, 5)
    s = sparda.season(cfg, at(7, 6))
    assert (s.state, s.state_end) == (1, at(7, 9))


def test_missing_schedule_row_raises(cfg, monkeypatch):
    rows = [r for r in sparda._schedule_rows(cfg) if r["state"] != 3]
    monkeypatch.setattr(sparda, "_schedule_rows", lambda _cfg: rows)
    with pytest.raises(ValueError, match="state"):
        sparda.season(cfg, at(8, 10))


# -- map and mine tables (settled 2-4) -------------------------------------------


def test_four_mine_islands_per_base(cfg):
    assert sparda.mine_islands(cfg, 13000) == {1: 10020, 2: 10030, 3: 10000, 4: 10010}
    assert len(sparda.islands(cfg)) == 73
    for k in range(8):
        assert sorted(sparda.mine_islands(cfg, 13000 + 10 * k)) == [1, 2, 3, 4]


def test_efficiency_for_level_and_lasttime(cfg):
    assert int(sparda.efficiency_for(cfg, 1, 3)["entry"]) == 1
    assert int(sparda.efficiency_for(cfg, 4, 12)["entry"]) == 12
    with pytest.raises(KeyError):
        sparda.efficiency_for(cfg, 4, 5)


def test_fix_factor_first_row_at_or_above(cfg):
    assert sparda.fix_factor(cfg, 5000) == 1.0
    assert sparda.fix_factor(cfg, 39000) == 1.04
    assert sparda.fix_factor(cfg, 40000) == 1.04
    assert sparda.fix_factor(cfg, 500000) == 3.2


# -- gate ----------------------------------------------------------------------------


def test_gate_no_guild_333569(conn, cfg, pid):
    assert sparda.gate(conn, cfg, pid)[0] == 333569


def test_gate_level_21_338065(conn, cfg, pid):
    guild22(conn, pid, level=21)
    assert sparda.gate(conn, cfg, pid)[0] == 338065
    conn.execute("UPDATE guilds SET level = 22")
    assert sparda.gate(conn, cfg, pid) == (0, "")


def test_write_gate_codes(cfg):
    assert sparda.write_gate(sparda.season(cfg, at(7, 6))) == 333846
    assert sparda.write_gate(sparda.season(cfg, at(7, 5, 0))) == 333852
    assert sparda.write_gate(sparda.season(cfg, at(7, 5, 20))) == 333852
    assert sparda.write_gate(sparda.season(cfg, at(8, 10))) == 0


def test_bases_own_guild_first(conn, cfg, pid):
    gid = guild22(conn, pid)
    out = sparda.bases(conn, pid, _seed_row(conn, pid))
    assert out[0] == (gid, 13000)
    assert out[1:] == [(sparda.BOT_GUILD_BASE + k, 13000 + 10 * k) for k in range(1, 8)]


# -- the season snapshot (O-W12-2/3) -------------------------------------------


def test_roll_builds_7_guilds_of_6_around_the_arena_rank(reg, conn, cfg, pid, caplog):
    guild22(conn, pid)
    conn.execute("INSERT INTO arena (player_id, rank, best_rank) VALUES (?, 1805, 1805)", (pid,))
    conn.execute("INSERT INTO sparda (player_id, robbed, session) VALUES (?, '[1]', '{\"mine\": 1}')",
                 (pid,))
    conn.commit()
    s = sparda.season(cfg, at(8, 10))
    t0 = time.perf_counter()
    with caplog.at_level(logging.INFO, logger="loa.sparda"):
        sparda.roll(reg, conn, cfg, pid, _row(conn, pid), s, {})
    ms = (time.perf_counter() - t0) * 1000
    print(f"roll elapsed {ms:.0f} ms")
    row = _row(conn, pid)
    guilds = json.loads(row["guilds"])
    assert (row["season"], row["seed"], row["robbed"], row["session"]) == (S, 3, "[]", "{}")
    assert [g["id"] for g in guilds] == [1_000_000_000 + k for k in range(1, 8)]
    assert [m["rank"] for m in guilds[0]["members"]] == list(range(1785, 1791))
    assert [m["rank"] for m in guilds[6]["members"]] == list(range(1821, 1827))
    for g in guilds:
        assert g["name"] == g["members"][0]["name"]
        assert g["level"] == 22
        assert len(g["members"]) == 6
    lead = bots.bot(reg, cfg, conn, pid, 1785)
    assert guilds[0]["name"] == lead.nickname
    m = guilds[0]["members"][0]
    assert len(m["power"]) == 3 and len(m["teams"]) == 3
    unit = m["teams"][0][0]
    assert {"entry", "star", "level", "quality", "type", "power", "position", "fight"} <= set(unit)
    parsed = reg.message_class("ClientFightUnit").FromString(
        __import__("base64").b64decode(unit["fight"]))
    assert int(parsed.refer) == unit["entry"]
    assert any("ms" in r.getMessage() for r in caplog.records)


def test_roll_unranked_player_takes_the_bottom(reg, conn, cfg, pid):
    guild22(conn, pid)
    conn.execute("INSERT INTO sparda (player_id) VALUES (?)", (pid,))
    sparda.roll(reg, conn, cfg, pid, _row(conn, pid), sparda.season(cfg, at(8, 10)), {})
    guilds = json.loads(_row(conn, pid)["guilds"])
    assert guilds[0]["members"][0]["rank"] == 1959
    assert guilds[6]["members"][5]["rank"] == 2000


def test_roll_once_per_season_and_clears_robbed_and_session(reg, conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    calls = []

    def fake_roll(registry, c, cf, p, row, s, cache):
        calls.append(s.name)
        c.execute("UPDATE sparda SET season = ?, seed = 9, guilds = ?, robbed = '[]',"
                  " session = '{}' WHERE player_id = ?", (s.name, json.dumps(_snapshot()), p))

    monkeypatch.setattr(sparda, "roll", fake_roll)
    sparda.load(reg, conn, cfg, pid, at(8, 10))
    sparda.load(reg, conn, cfg, pid, at(9, 10))
    assert calls == [S]
    conn.execute("UPDATE sparda SET robbed = '[5]', session = ? WHERE player_id = ?",
                 (json.dumps({"mine": 5, "cd": at(20, 10), "pending": {"win": True}}), pid))
    conn.commit()
    sparda.load(reg, conn, cfg, pid, at(14, 10))
    assert calls == [S, "2026-12-14"]
    row = _row(conn, pid)
    assert (row["season"], row["robbed"], row["session"]) == ("2026-12-14", "[]", "{}")


def test_roll_real_through_load_does_not_raise(reg, conn, cfg, pid):
    """The real roll through load, for a player with no arena row."""
    guild22(conn, pid)
    row, s, out = sparda.load(reg, conn, cfg, pid, at(8, 10))
    assert (row["season"], s.name, out) == (S, S, {"mails": 0})
    assert len(json.loads(row["guilds"])) == 7


# -- bot mines (O-W12-4) ---------------------------------------------------------


def test_bot_mines_are_stable_within_a_season(conn, cfg, pid):
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, at(9, 12))
    a = [sparda.bot_mine(cfg, row, s, 3, 2, lv, at(9, 12)) for lv in (1, 2, 3, 4)]
    b = [sparda.bot_mine(cfg, row, s, 3, 2, lv, at(9, 12)) for lv in (1, 2, 3, 4)]
    assert a == b
    assert all(m is not None for m in a)
    other = _seed_row(conn, pid, seed=8)
    c = [sparda.bot_mine(cfg, other, s, 3, 2, lv, at(9, 12)) for lv in (1, 2, 3, 4)]
    assert [m["entry"] for m in a] != [m["entry"] for m in c] or \
        [m["start"] for m in a] != [m["start"] for m in c]


def test_bot_mine_ids_decode(conn, cfg, pid):
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, at(9, 12))
    for slot in range(1, 8):
        for member in range(1, 7):
            for lv in range(1, 5):
                m = sparda.bot_mine(cfg, row, s, slot, member, lv, at(9, 12))
                assert sparda.BOT_MINE_BASE <= m["id"] < 2**32
                back = sparda.bot_mine_by_id(cfg, row, s, m["id"], at(9, 12))
                assert {k: back[k] for k in m} == m
                assert (back["slot"], back["member"], back["level"]) == (slot, member, lv)
                assert back["island"] == sparda.mine_islands(cfg, 13000 + 10 * slot)[lv]
                assert back["base"] == 13000 + 10 * slot
                assert back["ended"] is False
    m = sparda.bot_mine(cfg, row, s, 1, 1, 1, at(9, 12))
    # rebuilt by its own cycle whatever `now` is
    later = sparda.bot_mine_by_id(cfg, row, s, m["id"], at(13, 20))
    assert (later["start"], later["end"], later["entry"], later["ended"]) == (
        m["start"], m["end"], m["entry"], True)
    assert sparda.bot_mine_by_id(cfg, row, s, 5, at(9, 12)) is None
    assert sparda.bot_mine_by_id(cfg, row, s, sparda.BOT_MINE_BASE + 8 * 100000 + 10000,
                                 at(9, 12)) is None
    assert sparda.bot_mine_by_id(cfg, row, s, m["id"] - m["c"] + 999, at(9, 12)) is None


def test_bot_mines_cover_now_and_chain_back_to_back(conn, cfg, pid):
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, at(9, 12))
    first = sparda.bot_mine(cfg, row, s, 2, 4, 3, s.start)
    assert first["c"] == 0 and first["start"] <= s.start < first["end"]
    assert s.start - first["start"] < first["lasttime"] * 3600
    prev = first
    t = first["end"]
    while t < s.end:
        m = sparda.bot_mine(cfg, row, s, 2, 4, 3, t)
        assert m["c"] == prev["c"] + 1 and m["start"] == prev["end"]
        assert m["end"] - m["start"] == m["lasttime"] * 3600
        assert int(sparda.efficiency(cfg, m["entry"])["level"]) == 3
        prev, t = m, m["end"]
    assert prev["c"] < 1000
    mid = sparda.bot_mine(cfg, row, s, 2, 4, 3, at(10, 13, 17))
    assert mid["start"] <= at(10, 13, 17) < mid["end"]
    power = sum(sparda.member_of(row, 2, 4)["power"])
    f = sparda.fix_factor(cfg, power)
    eff = sparda.efficiency(cfg, mid["entry"])
    assert (mid["ability"], mid["fix_factor"]) == (power, f)
    assert mid["total_output"] == int(eff["basic_output"] * f + 1e-9)


# -- own mines (O-W12-5) ------------------------------------------------------------


def test_open_mine_numbers(conn, cfg, pid):
    mid = sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 10))
    m = conn.execute("SELECT * FROM sparda_mines WHERE id = ?", (mid,)).fetchone()
    assert (m["island"], m["entry"], m["start_time"], m["end_time"]) == (
        10020, 1, at(8, 10), at(8, 13))
    assert (m["total_output"], m["total_exploit"], m["ability"], m["fix_factor"],
            m["settled"]) == (60840, 70, 39000, 1.04, 0)
    assert [r["id"] for r in sparda.own_mines(conn, pid)] == [mid]


def test_settle_mails_100280_once(reg, conn, cfg, pid):
    _seed_row(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 10))
    _row_, _s, out = sparda.load(reg, conn, cfg, pid, at(8, 12, 59))
    assert out == {"mails": 0} and _mails(conn, pid) == []
    _row_, _s, out = sparda.load(reg, conn, cfg, pid, at(8, 13))
    assert out == {"mails": 1}
    (m,) = _mails(conn, pid, 100280)
    assert m["body"] == "金币岛"
    assert mail.attachments_of(m) == [(1, 0, 60840), (60, 0, 70)]
    assert (_row(conn, pid)["exploit"], _row(conn, pid)["merit_today"]) == (0, 70)
    assert sparda.own_mines(conn, pid) == []
    _row_, _s, out = sparda.load(reg, conn, cfg, pid, at(8, 14))
    assert out == {"mails": 0} and len(_mails(conn, pid)) == 1
    assert (_row(conn, pid)["exploit"], _row(conn, pid)["merit_today"]) == (0, 70)


def test_settle_item_mine_attachment(conn, cfg, pid):
    conn.execute("INSERT INTO sparda (player_id) VALUES (?)", (pid,))
    mid = sparda.open_mine(conn, cfg, pid, 10030, 2, 10000, at(8, 10))
    exploit = int(conn.execute("SELECT total_exploit FROM sparda_mines WHERE id = ?",
                               (mid,)).fetchone()[0])
    assert exploit > 0
    assert sparda.settle(conn, cfg, pid, at(8, 13)) == 1
    (m,) = _mails(conn, pid, 100280)
    assert (m["body"], mail.attachments_of(m)) == ("药水岛", [(20, 1120, 30), (60, 0, exploit)])


# -- merit paid as category 60, the day roll and the ranks (Wave 13 A4a, O-W13-1/4) ----


def _nobility(conn, pid):
    r = conn.execute("SELECT nobility_level, nobility_exp FROM players WHERE id = ?",
                     (pid,)).fetchone()
    return int(r["nobility_level"]), int(r["nobility_exp"])


def _bots_at(merit):
    """A stand-in for sparda.bot_day_merit: every bot member earned `merit`."""
    def fake(cfg, row, s, slot, member, day, upto):
        return merit(slot, member) if callable(merit) else merit
    return fake


def test_bank_paid_once_into_nobility(conn, cfg, pid):
    _seed_row(conn, pid, exploit=500)
    assert sparda.settle(conn, cfg, pid, at(8, 10)) == 0
    assert _row(conn, pid)["exploit"] == 0
    assert _nobility(conn, pid) == (1, 200)              # 300 to level 1, 200 into it
    assert sparda.settle(conn, cfg, pid, at(8, 11)) == 0
    assert _nobility(conn, pid) == (1, 200)


def test_failed_bank_grant_rolls_back(conn, cfg, pid, monkeypatch):
    _seed_row(conn, pid, exploit=500)

    def broken(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(item, "grant_prizes", broken)
    with pytest.raises(RuntimeError):
        sparda.settle(conn, cfg, pid, at(8, 10))
    assert _row(conn, pid)["exploit"] == 500
    assert _nobility(conn, pid) == (0, 0)


def test_day_roll_mails_ranks_once(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    _seed_row(conn, pid, merit_day="2026-12-08", merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(2880))
    assert sparda.settle(conn, cfg, pid, at(9, 6)) == 2
    (p,) = _mails(conn, pid, 100300)
    assert (p["body"], mail.attachments_of(p)) == ("70|43", [(59, 0, 185), (60, 0, 608)])
    (g,) = _mails(conn, pid, 100310)
    assert (g["body"], mail.attachments_of(g)) == (f"g{pid}|70|8", [(59, 0, 60), (60, 0, 195)])
    row = _row(conn, pid)
    assert (row["rank_day"], row["rank_merit"]) == ("2026-12-08", 70)
    assert (row["merit_day"], row["merit_today"]) == ("2026-12-09", 0)
    assert sparda.boss_of(row)["merits"] == {"2026-12-08": 70}
    assert sparda.settle(conn, cfg, pid, at(9, 7)) == 0
    assert len(_mails(conn, pid)) == 2


def test_failed_rank_mail_rolls_back(conn, cfg, pid, monkeypatch):
    """Rule 9: the bank grant and 100300 are written, 100310 fails: nothing stays."""
    guild22(conn, pid)
    _seed_row(conn, pid, exploit=500, merit_day="2026-12-08", merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    before = {t: _dump(conn, t) for t in ("sparda", "mails", "players")}
    real = mail.deliver

    def flaky(conn_, cfg_, pid_, entry, *a, **k):
        if entry == sparda.MAIL_RANK_GUILD:
            raise RuntimeError("disk full")
        return real(conn_, cfg_, pid_, entry, *a, **k)

    monkeypatch.setattr(mail, "deliver", flaky)
    with pytest.raises(RuntimeError):
        sparda.settle(conn, cfg, pid, at(9, 6))
    assert {t: _dump(conn, t) for t in before} == before


def test_day_roll_with_no_merit_mails_nothing(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    _seed_row(conn, pid, merit_day="2026-12-08", merit_today=0, rank_day="2026-12-07",
              rank_merit=9)
    monkeypatch.setattr(sparda, "bot_day_merit", lambda *a, **k: pytest.fail("ranked"))
    assert sparda.settle(conn, cfg, pid, at(9, 6)) == 0
    assert _mails(conn, pid) == []
    row = _row(conn, pid)
    assert (row["rank_day"], row["rank_merit"]) == ("2026-12-07", 9)     # M1: kept
    assert (row["merit_day"], row["merit_today"]) == ("2026-12-09", 0)
    assert sparda.boss_of(row)["merits"] == {"2026-12-08": 0}


def test_first_day_roll_only_sets_the_day(conn, cfg, pid):
    _seed_row(conn, pid)
    assert sparda.settle(conn, cfg, pid, at(8, 10)) == 0
    row = _row(conn, pid)
    assert (row["merit_day"], row["merit_today"], row["boss"]) == ("2026-12-08", 0, "{}")


@pytest.mark.parametrize("cols", [{"season": ""}, {"guilds": "[]"}])
def test_day_roll_without_snapshot_warns_and_still_rolls(conn, cfg, pid, caplog, cols):
    """S2: this path runs at login; it never raises."""
    guild22(conn, pid)
    _seed_row(conn, pid, merit_day="2026-12-08", merit_today=70, **cols)
    with caplog.at_level(logging.WARNING, logger="loa.sparda"):
        assert sparda.settle(conn, cfg, pid, at(9, 6)) == 0
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert _mails(conn, pid) == []
    row = _row(conn, pid)
    assert (row["merit_day"], row["merit_today"]) == ("2026-12-09", 0)
    assert (row["rank_day"], row["rank_merit"]) == ("2026-12-08", 70)
    assert sparda.boss_of(row)["merits"] == {"2026-12-08": 70}


def test_late_settle_credits_the_mine_end_day(conn, cfg, pid, monkeypatch):
    """S4: a mine that ends Tuesday 13:00 and is settled Wednesday 21:00 counts
    on Tuesday, which is then closed and ranked."""
    guild22(conn, pid)
    _seed_row(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 10))
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    assert sparda.settle(conn, cfg, pid, at(9, 21)) == 3
    assert [m["entry"] for m in _mails(conn, pid)] == [100280, 100300, 100310]
    assert _mails(conn, pid, 100300)[0]["body"] == "70|1"
    row = _row(conn, pid)
    assert sparda.boss_of(row)["merits"] == {"2026-12-08": 70}
    assert (row["rank_day"], row["rank_merit"]) == ("2026-12-08", 70)
    assert (row["merit_day"], row["merit_today"]) == ("2026-12-09", 0)


def test_mines_roll_in_end_order(conn, cfg, pid, monkeypatch):
    """A Wednesday mine opened first must not close Tuesday before a Tuesday mine."""
    guild22(conn, pid)
    _seed_row(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(9, 6))     # ends Wed 09:00
    sparda.open_mine(conn, cfg, pid, 10060, 1, 39000, at(8, 10))    # ends Tue 13:00
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    sparda.settle(conn, cfg, pid, at(9, 21))
    row = _row(conn, pid)
    assert sparda.boss_of(row)["merits"] == {"2026-12-08": 70}
    assert (row["merit_day"], row["merit_today"]) == ("2026-12-09", 70)


def test_credit_adds_to_the_day(conn, cfg, pid):
    _seed_row(conn, pid, merit_day="2026-12-08", merit_today=5)
    sparda.credit(conn, pid, 32)
    assert _row(conn, pid)["merit_today"] == 37


def test_season_of_names_the_monday(cfg):
    assert sparda.season_of(cfg, S) == sparda.season(cfg, at(8, 10))
    with pytest.raises(ValueError):
        sparda.season_of(cfg, "2026-12-08")


def _bot_cycles(cfg, row, s, slot, member):
    """Every cycle of a bot member, rebuilt through the public bot_mine_by_id."""
    out = []
    for level in range(1, 5):
        for c in range(1000):
            m = sparda.bot_mine_by_id(cfg, row, s, sparda.BOT_MINE_BASE + slot * 100000
                                      + member * 10000 + (level - 1) * 1000 + c, 0)
            if m is None:
                break
            out.append(m)
    return out


def test_bot_day_merit_counts_cycles_ending_in_the_day(conn, cfg, pid):
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, at(8, 10))
    day, end_of_day = "2026-12-08", at(9, 5)
    cycles = _bot_cycles(cfg, row, s, 2, 3)
    whole = sum(m["total_exploit"] for m in cycles if day_key(5, m["end"]) == day)
    assert whole > 0
    assert sparda.bot_day_merit(cfg, row, s, 2, 3, day, end_of_day) == whole
    noon = at(8, 12)
    assert sparda.bot_day_merit(cfg, row, s, 2, 3, day, noon) == sum(
        m["total_exploit"] for m in cycles if day_key(5, m["end"]) == day and m["end"] <= noon)
    assert sparda.bot_day_merit(cfg, row, s, 2, 3, day, at(8, 5)) == 0


def test_day_table_lists_only_merit_above_0_and_8_guilds(conn, cfg, pid, monkeypatch):
    gid = guild22(conn, pid)
    row = _seed_row(conn, pid)
    # member 1 of slot k earns 100 k, member 2 earns 10; the others nothing
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(
        lambda slot, member: 100 * slot if member == 1 else 10 if member == 2 else 0))
    t = sparda.day_table(conn, cfg, pid, row, "2026-12-08", 250, at(9, 5))
    names = [(p["rank"], p["name"], p["exploit"]) for p in t["players"]]
    assert names[:6] == [(1, "bot7.1", 700), (2, "bot6.1", 600), (3, "bot5.1", 500),
                         (4, "bot4.1", 400), (5, "bot3.1", 300), (6, "stefan", 250)]
    assert len(t["players"]) == 15 and t["self_rank"] == 6
    me = t["players"][5]
    assert (me["id"], me["guild_id"], me["guild_name"], me["level"]) == (pid, gid, f"g{pid}", 75)
    bot = t["players"][0]
    assert (bot["id"], bot["guild_id"], bot["guild_name"], bot["avatar"], bot["avatar_type"]) == (
        bots.BOT_OBJ_BASE + 701, sparda.BOT_GUILD_BASE + 7, "bot7.1", 1, 2)
    guilds = [(g["rank"], g["id"], g["exploit"]) for g in t["guilds"]]
    assert len(guilds) == 8
    assert guilds[:3] == [(1, sparda.BOT_GUILD_BASE + 7, 710), (2, sparda.BOT_GUILD_BASE + 6, 610),
                          (3, sparda.BOT_GUILD_BASE + 5, 510)]
    assert (t["guild_rank"], t["guilds"][5]["name"]) == (6, f"g{pid}")


def test_day_table_tie_puts_the_player_first(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    row = _seed_row(conn, pid)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(
        lambda slot, member: 70 if member == 1 else 0))
    t = sparda.day_table(conn, cfg, pid, row, "2026-12-08", 70, at(9, 5))
    assert [p["name"] for p in t["players"]][:3] == ["stefan", "bot1.1", "bot2.1"]
    assert (t["self_rank"], t["guild_rank"]) == (1, 1)
    assert [g["rank"] for g in t["guilds"]] == list(range(1, 9))
    assert [g["id"] for g in t["guilds"]][1:3] == [sparda.BOT_GUILD_BASE + 1,
                                                    sparda.BOT_GUILD_BASE + 2]
    none = sparda.day_table(conn, cfg, pid, row, "2026-12-08", 0, at(9, 5))
    assert none["self_rank"] == 0 and "stefan" not in [p["name"] for p in none["players"]]
    assert len(none["guilds"]) == 8 and none["guild_rank"] == 8


def test_rank_reward_bands(cfg):
    assert sparda.PRIZE_FIX == 1
    assert sparda.rank_reward(cfg, sparda.RANK_PLAYER, 1) == [(59, 0, 320), (60, 0, 1095)]
    assert sparda.rank_reward(cfg, sparda.RANK_PLAYER, 43) == [(59, 0, 185), (60, 0, 608)]
    assert sparda.rank_reward(cfg, sparda.RANK_PLAYER, 9999) == [(59, 0, 110), (60, 0, 345)]
    assert sparda.rank_reward(cfg, sparda.RANK_GUILD, 8) == [(59, 0, 60), (60, 0, 195)]
    for rank_type, rank in ((sparda.RANK_PLAYER, 0), (sparda.RANK_GUILD, 9)):
        with pytest.raises(ValueError):
            sparda.rank_reward(cfg, rank_type, rank)


def test_load_settles_before_rolling_the_season(reg, conn, cfg, pid, monkeypatch):
    """Risk 5: Sunday is ranked against the old season's snapshot, then the season rolls."""
    guild22(conn, pid)
    _seed_row(conn, pid, season="2026-11-30", merit_day="2026-12-06", merit_today=70)
    events = []

    def ranked(cfg_, row, s, slot, member, day, upto):
        events.append(("rank", s.name, str(row["season"])))
        return 0

    def rolled(registry, conn_, cfg_, pid_, row, s, cache):
        events.append(("roll", s.name))
        conn_.execute("UPDATE sparda SET season = ? WHERE player_id = ?", (s.name, pid_))

    monkeypatch.setattr(sparda, "bot_day_merit", ranked)
    monkeypatch.setattr(sparda, "roll", rolled)
    _row_, s, out = sparda.load(reg, conn, cfg, pid, at(7, 10))
    assert s.name == S and out == {"mails": 2}
    assert events[0] == ("rank", "2026-11-30", "2026-11-30")
    assert events[-1] == ("roll", S) and events.count(("roll", S)) == 1
    assert _mails(conn, pid, 100300)[0]["body"] == "70|1"


# -- counters (O-W12-7, settled 5-6) ----------------------------------------------


def test_vip0_gets_the_floor_4_robs_and_3_buys(conn, cfg, pid):
    row = _seed_row(conn, pid, day=day_key(5, at(8, 10)), robs_used=1)
    c = sparda.counters(cfg, row, 0, at(8, 10))
    assert (c["rob_amount"], c["total_buy"], c["rob_times"], c["buy_times"],
            c["next_cost"]) == (4, 3, 3, 0, 200)
    c6 = sparda.counters(cfg, row, 6, at(8, 10))
    assert (c6["rob_amount"], c6["total_buy"]) == (8, 4)


def test_vip5_has_4_robs_and_3_buys(conn, cfg, pid):
    row = _seed_row(conn, pid, day=day_key(5, at(8, 10)), robs_used=2, robs_bought=1)
    c = sparda.counters(cfg, row, 5, at(8, 10))
    assert (c["rob_amount"], c["total_buy"], c["rob_times"], c["buy_times"],
            c["next_cost"]) == (4, 3, 3, 1, 400)


def test_counters_reset_at_0500(conn, cfg, pid):
    row = _seed_row(conn, pid, day=day_key(5, at(8, 10)), robs_used=4, robs_bought=2)
    before = sparda.counters(cfg, row, 0, at(9, 4, 59))
    assert (before["rob_times"], before["buy_times"]) == (2, 2)
    after = sparda.counters(cfg, row, 0, at(9, 5, 0))
    assert (after["rob_times"], after["buy_times"], after["next_cost"]) == (4, 0, 200)


def test_load_rolls_the_day(reg, conn, cfg, pid):
    _seed_row(conn, pid, day=day_key(5, at(8, 10)), robs_used=4, robs_bought=2)
    sparda.load(reg, conn, cfg, pid, at(9, 5, 0))
    row = _row(conn, pid)
    assert (row["day"], row["robs_used"], row["robs_bought"]) == (day_key(5, at(9, 5)), 0, 0)


def test_buy_price_tiers(cfg):
    assert [sparda.buy_price(cfg, n) for n in (1, 2, 4, 5, 10)] == [200, 400, 400, 600, 800]
    with pytest.raises(ValueError):
        sparda.buy_price(cfg, 10_000)


# -- defence ---------------------------------------------------------------------


def test_check_defence_codes(conn, cfg, pid):
    ints = _lineup(cfg)
    assert sparda.check_defence(conn, cfg, pid, ints) == (0, "")
    assert sparda.check_defence(conn, cfg, pid, ints[:20])[0] == 334113
    dup = list(ints)
    dup[8] = dup[1]
    assert sparda.check_defence(conn, cfg, pid, dup)[0] == 334113
    unowned = list(ints)
    unowned[1] = 999999
    assert sparda.check_defence(conn, cfg, pid, unowned)[0] == 327941
    no_angel = list(ints)
    no_angel[0] = 123456
    assert sparda.check_defence(conn, cfg, pid, no_angel)[0] == 328457
    empty = list(ints)
    empty[14:21] = [0] * 7
    assert sparda.check_defence(conn, cfg, pid, empty) == (0, "")
    conn.execute("UPDATE heroes SET level = 19 WHERE player_id = ? AND entry = ?",
                 (pid, ints[1]))
    assert sparda.check_defence(conn, cfg, pid, ints)[0] == 334113


def test_defence_power_sums_three_teams(reg, conn, cfg, pid):
    ints = _lineup(cfg)
    total = sparda.defence_power(reg, cfg, conn, pid, ints)
    assert total > 0
    one = list(ints)
    one[7:21] = [0] * 14
    assert 0 < sparda.defence_power(reg, cfg, conn, pid, one) < total


# -- load --------------------------------------------------------------------------


def test_load_expires_a_session_past_cd(reg, conn, cfg, pid):
    _seed_row(conn, pid, session=json.dumps({"mine": 5, "cd": at(8, 10), "pending": {}}))
    sparda.load(reg, conn, cfg, pid, at(8, 9, 59))
    assert json.loads(_row(conn, pid)["session"])["mine"] == 5
    sparda.load(reg, conn, cfg, pid, at(8, 10))
    assert _row(conn, pid)["session"] == "{}"
    pending = {"mine": 6, "cd": at(8, 10), "pending": {"win": True}}
    _seed_row(conn, pid, session=json.dumps(pending))
    sparda.load(reg, conn, cfg, pid, at(8, 10) + sparda.PENDING_GRACE - 1)
    assert json.loads(_row(conn, pid)["session"]) == pending


def test_load_drops_a_stale_pending_after_grace(reg, conn, cfg, pid):
    """An abandoned fight must not block every other mine with 334118 forever."""
    assert sparda.PENDING_GRACE == 300
    stale = {"mine": 6, "cd": at(8, 10), "fights": 2, "pending": {"win": True}}
    _seed_row(conn, pid, session=json.dumps(stale))
    sparda.load(reg, conn, cfg, pid, at(8, 10) + sparda.PENDING_GRACE)
    assert _row(conn, pid)["session"] == "{}"


def test_load_leaves_a_newer_season_alone(reg, conn, cfg, pid, monkeypatch):
    _seed_row(conn, pid, season="2026-12-14", robbed="[3]", day="2026-12-14")
    before = tuple(_row(conn, pid))
    monkeypatch.setattr(sparda, "roll", lambda *a, **k: pytest.fail("rolled"))
    row, s, out = sparda.load(reg, conn, cfg, pid, at(8, 10))
    assert tuple(row) == before and s.name == S and out == {"mails": 0}


def test_failed_mail_rolls_back(reg, conn, cfg, pid, monkeypatch):
    _seed_row(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 10))
    sparda.open_mine(conn, cfg, pid, 10030, 2, 39000, at(8, 10))
    before = {t: _dump(conn, t) for t in ("sparda", "sparda_mines", "mails")}
    real, calls = mail.deliver, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("disk full")
        return real(*a, **k)

    monkeypatch.setattr(mail, "deliver", flaky)
    with pytest.raises(RuntimeError):
        sparda.load(reg, conn, cfg, pid, at(8, 14))
    assert len(calls) == 2
    assert {t: _dump(conn, t) for t in before} == before


# == A3b: the views, the robbing session and the decision ==========================


@pytest.fixture(scope="module")
def bot_rows(reg, cfg, tmp_path_factory):
    """One real bot's snapshot unit rows (angel first, with fight bytes), built once."""
    c = connect(tmp_path_factory.mktemp("tpl") / "player.db")
    p = create_player(c, "tpl", "tpl", guide_id=0)
    c.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    entry = _hero_entries(cfg)[0]
    grant_hero(c, p, entry, int(cfg.hero_qualities(entry)[0]["quality"]), star=1, level=75)
    b = bots.bot(reg, cfg, c, p, 1)
    c.close()
    return sparda._unit_rows(b.units)


def _real_row(conn, pid, bot_rows, team3=None):
    """A rolled row whose guild-1 member 1 fields the real bot's teams."""
    guilds = _snapshot()
    m = guilds[0]["members"][0]
    m["teams"] = [bot_rows, bot_rows, team3 if team3 is not None else bot_rows]
    m["power"] = [100, 200, 300]
    return _seed_row(conn, pid, guilds=json.dumps(guilds))


def test_guilds_of_parses_the_snapshot_once(conn, cfg, pid, monkeypatch):
    row = _seed_row(conn, pid, seed=11)
    calls = []
    real = json.loads

    def counting(s, *a, **k):
        calls.append(1)
        return real(s, *a, **k)

    monkeypatch.setattr(json, "loads", counting)
    s = sparda.season(cfg, at(9, 12))
    for slot in range(1, 8):
        for member in range(1, 7):
            for lv in range(1, 5):
                sparda.bot_mine(cfg, row, s, slot, member, lv, at(9, 12))
    assert len(calls) <= 1
    assert sparda.guilds_of(row) is sparda.guilds_of(_row(conn, pid))


def test_land_infos_eight_in_base_order(reg, conn, cfg, pid):
    gid = guild22(conn, pid)
    row = _seed_row(conn, pid)
    lands = sparda.land_infos(reg, conn, pid, row, sparda.season(cfg, at(9, 12)))
    assert [(x.guild_id.H32, x.guild_id.L32, x.island) for x in lands] == [(1, gid, 13000)] + [
        (1, 1_000_000_000 + k, 13000 + 10 * k) for k in range(1, 8)]
    assert [x.name for x in lands] == [f"g{pid}"] + [f"bot{k}.1" for k in range(1, 8)]
    assert {x.match for x in lands} == {20261207} and {x.level for x in lands} == {22}
    assert all(x.IsInitialized() for x in lands)


def test_mine_info_bot_mine_fields(reg, conn, cfg, pid):
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, at(9, 12))
    mine = sparda.bot_mine(cfg, row, s, 3, 2, 2, at(9, 12))
    owner = sparda.bot_owner(sparda.member_of(row, 3, 2))
    msg = sparda.mine_info(reg, cfg, mine, owner, sparda.BOT_GUILD_BASE + 3, [], at(9, 12))
    eff = sparda.efficiency(cfg, mine["entry"])
    assert (msg.owner.H32, msg.owner.L32) == (1, 2_000_000_000 + 302)
    assert (msg.Guild.H32, msg.Guild.L32) == (1, 1_000_000_003)
    assert (msg.id, msg.island, msg.entry, msg.island_level) == (
        mine["id"], mine["island"], mine["entry"], 2)
    assert (msg.start_time, msg.end_time) == (mine["start"], mine["end"])
    assert (msg.nickname, msg.mine_name, msg.action, msg.quality) == (
        "bot3.2", eff["name"], eff["action"], eff["quality"])
    assert (msg.total_output, msg.rest_output, msg.rob_num, msg.hold_num, msg.can_rob) == (
        mine["total_output"], mine["total_output"], 0, 0, True)
    assert (msg.real_ability, msg.ability, msg.extra_tech_level,
            msg.extra_exploit_factor) == (mine["ability"], mine["ability"], 0, 0.0)
    assert msg.IsInitialized()
    robbed = sparda.mine_info(reg, cfg, mine, owner, sparda.BOT_GUILD_BASE + 3,
                              [mine["id"]], at(9, 12))
    prizes, exploit = sparda.loot(cfg, mine)
    assert (robbed.can_rob, robbed.rob_num, robbed.rest_output, robbed.rest_exploit) == (
        False, 1, mine["total_output"] - prizes[0][2], mine["total_exploit"] - exploit)
    ended = sparda.mine_info(reg, cfg, mine, owner, sparda.BOT_GUILD_BASE + 3, [], mine["end"])
    assert ended.can_rob is False


def test_mine_info_own_mine_rest_output_equals_total(reg, conn, cfg, pid):
    gid = guild22(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 10))
    (m,) = sparda.own_mines(conn, pid)
    mine = sparda.own_mine_dict(m)
    assert (mine["id"], mine["start"], mine["end"], mine["total_output"]) == (
        m["id"], at(8, 10), at(8, 13), 60840)
    msg = sparda.mine_info(reg, cfg, mine, sparda.player_owner(conn, pid), gid, [], at(8, 11))
    assert (msg.owner.H32, msg.owner.L32, msg.Guild.L32) == (1, pid, gid)
    assert (msg.rest_output, msg.rest_exploit, msg.rob_num, msg.can_rob) == (60840, 70, 0, False)
    assert (msg.island_level, msg.nickname) == (1, "stefan")
    assert msg.fix_factor == pytest.approx(1.04)
    assert msg.IsInitialized()


def test_spardaplayer_ids(reg, conn, cfg, pid):
    gid = guild22(conn, pid)
    msg = sparda.spardaplayer(reg, sparda.player_owner(conn, pid), gid)
    assert (msg.id.H32, msg.id.L32, msg.guild_id.L32, msg.name, msg.level) == (
        1, pid, gid, "stefan", 75)
    assert msg.IsInitialized()


def test_sparda_teams_angel_entry_and_army(reg, cfg, bot_rows):
    teams = sparda.sparda_teams(reg, cfg, [bot_rows, [], bot_rows], [100, 0, 300])
    assert [t.army for t in teams] == [0, 2]
    assert [t.ability for t in teams] == [100, 300]
    angel = next(u for u in bot_rows if u["type"] == bots.UNIT_TYPE_ANGEL)
    assert teams[0].angel.entry == angel["entry"]
    heroes = [u for u in bot_rows if u["type"] == bots.UNIT_TYPE_HERO]
    assert [(h.entry, h.position) for h in teams[0].heros] == [
        (u["entry"], u["position"]) for u in heroes]
    assert all(t.IsInitialized() for t in teams)


def test_own_sparda_teams(reg, conn, cfg, pid):
    ints = _lineup(cfg)
    ints[14:21] = [0] * 7
    teams = sparda.own_sparda_teams(reg, cfg, conn, pid, ints)
    assert [t.army for t in teams] == [0, 1]
    assert teams[0].angel.entry == ANGELS[0] and len(teams[0].heros) == 5
    assert teams[0].ability > 0


def test_live_units_angel_energy_shown_alive(reg, cfg, bot_rows):
    lives = sparda.live_units(reg, cfg, bot_rows, 1)
    by_type = {}
    for u in lives:
        by_type.setdefault(u.type, []).append(u)
    (angel,) = by_type[bots.UNIT_TYPE_ANGEL]
    assert (angel.energy, angel.max_energy) == (1, 1)
    assert len(by_type[bots.UNIT_TYPE_HERO]) == 5
    for h in by_type[bots.UNIT_TYPE_HERO]:
        assert (h.energy, h.max_energy) == (300, 300)
        assert h.hp == h.max_hp > 0
    assert [u.refer for u in lives] == [u["entry"] for u in bot_rows]


def test_guild_base_bot_guild_lists_6_members(reg, conn, cfg, pid):
    row = _seed_row(conn, pid)
    msg = sparda.guild_base(reg, conn, cfg, pid, row, sparda.BOT_GUILD_BASE + 2, at(9, 12))
    assert (msg.guild_id, msg.guild_name, msg.president_name, msg.level) == (
        sparda.BOT_GUILD_BASE + 2, "bot2.1", "bot2.1", 22)
    assert (msg.member_number, msg.member_max) == (6, int(cfg.guild_level(22)["max_member"]))
    assert [m.role for m in msg.member] == [1, 3, 3, 3, 3, 3]
    assert [m.player_id for m in msg.member] == [2_000_000_000 + 200 + k for k in range(1, 7)]
    assert len(msg.buildings) == 0 and len(msg.picnics) == 0
    assert msg.IsInitialized()
    assert sparda.guild_base(reg, conn, cfg, pid, row, sparda.BOT_GUILD_BASE + 9,
                             at(9, 12)) is None


def test_guild_base_own_guild_one_member(reg, conn, cfg, pid):
    gid = guild22(conn, pid)
    row = _seed_row(conn, pid)
    msg = sparda.guild_base(reg, conn, cfg, pid, row, gid, at(9, 12))
    assert (msg.guild_id, msg.guild_name, msg.level, msg.member_number) == (gid, f"g{pid}", 22, 1)
    (m,) = msg.member
    assert (m.player_id, m.role, m.name) == (pid, 1, "stefan")
    assert len(msg.buildings) == 0 and len(msg.picnics) == 0
    assert msg.IsInitialized()


def test_start_session_numbers(conn, cfg, pid):
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, at(9, 12))
    mine = sparda.bot_mine(cfg, row, s, 4, 5, 1, at(9, 12))
    ses = sparda.start_session(row, mine, at(9, 12), cfg)
    prizes, exploit = sparda.loot(cfg, mine)
    assert (ses["mine"], ses["cd"], ses["fights"], ses["army"]) == (
        mine["id"], at(9, 12) + 600, 3, 0)
    assert (ses["dead_heroes"], ses["dead_angels"], ses["pending"]) == ([], [], {})
    assert (ses["slot"], ses["member"], ses["rank"]) == (4, 5, 405)
    assert (ses["prizes"], ses["exploit"]) == ([list(p) for p in prizes], exploit)
    assert json.loads(json.dumps(ses)) == ses
    assert sparda.session_of(_seed_row(conn, pid, session=json.dumps(ses))) == ses
    assert sparda.session_of(_seed_row(conn, pid, session="{}")) == {}


def test_decide_tie_goes_to_attacker():
    assert sparda.decide(100, 100) is True
    assert sparda.decide(101, 100) is True
    assert sparda.decide(99, 100) is False


def _ses(**kw):
    return {"mine": 1, "cd": 1000, "fights": 3, "army": 0, "dead_heroes": [],
            "dead_angels": [], "pending": {"win": True}, **kw}


def test_apply_win_advances_army_and_adds_time_and_fights(cfg):
    out = sparda.apply_result(_ses(), True, [ANGELS[0], 11, 12, 0, 0, 0, 0], cfg)
    assert (out["army"], out["cd"], out["fights"], out["pending"]) == (1, 1300, 6, {}), \
        "150_2021 already spent the fight; the result only adds the bonus"
    assert (out["dead_heroes"], out["dead_angels"]) == ([], [])


def test_apply_loss_marks_fielded_dead(cfg):
    ses = _ses(dead_heroes=[9])
    out = sparda.apply_result(ses, False, [ANGELS[0], 11, 0, 12, 0, 0, 0], cfg)
    assert (out["army"], out["cd"], out["fights"], out["pending"]) == (0, 1000, 3, {})
    assert (out["dead_heroes"], out["dead_angels"]) == ([9, 11, 12], [ANGELS[0]])
    assert ses["dead_heroes"] == [9], "the input is not mutated"


def test_rob_done_after_the_last_non_empty_team(bot_rows):
    teams = [bot_rows, bot_rows, []]
    assert sparda.rob_done({"army": 1}, teams) is False
    assert sparda.rob_done({"army": 2}, teams) is True
    assert sparda.rob_done({"army": 2}, [bot_rows] * 3) is False
    assert sparda.rob_done({"army": 3}, [bot_rows] * 3) is True


def test_loot_small_gold_mine(cfg):
    mine = {"entry": 1, "total_output": 60840, "total_exploit": 70}
    assert sparda.loot(cfg, mine) == ([(1, 0, 27986)], 32)


def test_own_power_skips_dead_units(reg, conn, cfg, pid):
    heroes = _hero_entries(cfg)
    units = [ANGELS[0]] + heroes[:5] + [0]
    full, full_units = sparda.own_power(reg, cfg, conn, pid, units, {})
    assert len(full_units) == 6 and full > 0
    dead = {"dead_heroes": [heroes[0]], "dead_angels": [ANGELS[0]]}
    less, less_units = sparda.own_power(reg, cfg, conn, pid, units, dead)
    assert len(less_units) == 4 and less < full
    assert heroes[0] not in [int(u.refer) for u in less_units if u.type == bots.UNIT_TYPE_HERO]
    assert not [u for u in less_units if u.type == bots.UNIT_TYPE_ANGEL]


def test_defender_team_parses_the_snapshot(reg, conn, cfg, pid, bot_rows, monkeypatch):
    row = _real_row(conn, pid, bot_rows, team3=[])
    monkeypatch.setattr(bots, "bot", lambda *a, **k: pytest.fail("bots.bot called"))
    units = sparda.defender_team(reg, row, 1, 1, 0)
    assert [u.SerializeToString() for u in units] == [
        base64.b64decode(u["fight"]) for u in bot_rows]
    assert sparda.defender_team(reg, row, 1, 1, 2) == []


# == Wave 13 A4b: the boss calendar, the window state, tiers and mail 100250 ========

W = "2026-12-09"            # the reference boss window: Wed 09-12 22:00 to Thu 10-12 22:00


def _boss(**over):
    """A window state of W (O-W13-6..8), as open_boss writes it."""
    st = {"window": W, "joined": True, "guild_rank": 8, "fights": 0, "damage": 0, "prize": 0,
          "heroes": [], "angels": [], "pending": {}, "mailed": 0,
          "merits": {"2026-12-08": 70}}
    st.update(over)
    return st


def _fake_day_table(calls, guild_rank):
    """A stand-in for A4a's public sparda.day_table that records its calls."""
    def fake(conn, cfg, pid, row, day, own_merit, upto):
        calls.append((day, own_merit, upto))
        return {"players": [], "guilds": [], "self_rank": 0, "guild_rank": guild_rank}
    return fake


def test_boss_window_wed_and_sat(cfg):
    assert sparda.boss_window(cfg, at(9, 21, 59)) is None
    w = sparda.boss_window(cfg, at(9, 22, 0))
    assert (w.name, w.start, w.end) == (W, at(9, 22), at(10, 22))
    assert sparda.boss_window(cfg, at(10, 21, 59)).name == W
    assert sparda.boss_window(cfg, at(10, 22, 0)) is None
    sat = sparda.boss_window(cfg, at(12, 22, 0))
    assert (sat.name, sat.start, sat.end) == ("2026-12-12", at(12, 22), at(13, 22))
    assert sparda.boss_window(cfg, at(14, 10)) is None
    assert sparda.boss_window_named(cfg, W) == w
    with pytest.raises(ValueError):
        sparda.boss_window_named(cfg, "2026-12-08")         # a Tuesday is no boss day


def test_boss_calendar_missing_variable_raises(cfg, monkeypatch):
    real = cfg.variable
    monkeypatch.setattr(cfg, "variable",
                        lambda k: None if k == sparda.BOSS_TIME_KEY else real(k))
    with pytest.raises(KeyError, match=sparda.BOSS_TIME_KEY):
        sparda.boss_window(cfg, at(9, 22, 30))


def test_boss_row_by_rank(cfg):
    assert [int(sparda.boss_row(cfg, r)["level_stage"]) for r in (1, 2, 3, 8)] == [
        3200000, 3200001, 3200001, 3200002]
    for bad in (0, 9):
        with pytest.raises(ValueError):
            sparda.boss_row(cfg, bad)


def test_tier_rows_by_damage(cfg):
    rows = sparda.tier_rows(cfg)
    assert len(rows) == 15
    assert [(r["damage"], r["bonus_times"]) for r in rows[:2]] == [(500000, 2), (1000000, 2)]
    assert rows[-1]["damage"] == 2000000000


def test_tier_prizes_rank_8(cfg):
    assert sparda.tier_prizes(cfg, 8, [0]) == [(20, 1340200, 2), (2, 0, 20)]
    assert sparda.tier_prizes(cfg, 8, [0, 1]) == [(20, 1340200, 4), (2, 0, 40)]
    assert sparda.tier_prizes(cfg, 1, [3]) == [(20, 1340000, 3), (2, 0, 45)]
    with pytest.raises(ValueError):
        sparda.tier_prizes(cfg, 8, [15])


def test_record_day_merit_keeps_the_last_4_days():
    st = {}
    for d, m in (("2026-12-05", 1), ("2026-12-06", 2), ("2026-12-07", 0), ("2026-12-08", 70),
                 ("2026-12-09", 5)):
        sparda.record_day_merit(st, d, m)
    assert st["merits"] == {"2026-12-06": 2, "2026-12-07": 0, "2026-12-08": 70,
                            "2026-12-09": 5}


def test_save_boss_writes_without_committing(conn, cfg, pid):
    _seed_row(conn, pid)
    sparda.save_boss(conn, pid, _boss(damage=5))
    assert sparda.boss_of(_row(conn, pid))["damage"] == 5
    conn.rollback()
    assert sparda.boss_of(_row(conn, pid)) == {}


def test_open_boss_joined_by_tuesday_merit(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    row = _seed_row(conn, pid, boss=json.dumps({"merits": {"2026-12-08": 70}}))
    calls = []
    monkeypatch.setattr(sparda, "day_table", _fake_day_table(calls, 5), raising=False)
    w = sparda.boss_window(cfg, at(9, 22, 30))
    st = sparda.open_boss(conn, cfg, pid, row, w, at(9, 22, 30))
    assert calls == [("2026-12-08", 70, at(9, 5))]
    assert st == _boss(guild_rank=5)
    assert sparda.boss_of(_row(conn, pid)) == st
    conn.rollback()                         # written without a commit
    assert sparda.boss_of(_row(conn, pid)) == {"merits": {"2026-12-08": 70}}


def test_open_boss_not_joined_without_it(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    merits = {"2026-12-07": 50, "2026-12-08": 0, "2026-12-09": 10}
    row = _seed_row(conn, pid, boss=json.dumps({"merits": merits}))
    monkeypatch.setattr(sparda, "day_table", lambda *a, **k: pytest.fail("ranked"),
                        raising=False)
    st = sparda.open_boss(conn, cfg, pid, row, sparda.boss_window(cfg, at(10, 8)), at(10, 8))
    assert (st["joined"], st["guild_rank"], st["merits"]) == (False, 8, merits)
    no_map = _seed_row(conn, pid, boss="{}")
    st = sparda.open_boss(conn, cfg, pid, no_map, sparda.boss_window(cfg, at(10, 8)), at(10, 8))
    assert (st["joined"], st["guild_rank"]) == (False, 8)


def test_open_boss_freezes_guild_rank(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    _seed_row(conn, pid, boss=json.dumps({"merits": {"2026-12-08": 70}}))
    calls = []
    monkeypatch.setattr(sparda, "day_table", _fake_day_table(calls, 3), raising=False)
    w = sparda.boss_window(cfg, at(9, 22, 30))
    sparda.open_boss(conn, cfg, pid, _row(conn, pid), w, at(9, 22, 30))
    st = sparda.boss_of(_row(conn, pid))
    st["fights"], st["damage"] = 2, 900
    sparda.save_boss(conn, pid, st)
    monkeypatch.setattr(sparda, "day_table", _fake_day_table(calls, 1), raising=False)
    again = sparda.open_boss(conn, cfg, pid, _row(conn, pid), w, at(10, 21))
    assert (again["guild_rank"], again["fights"], again["damage"]) == (3, 2, 900)
    assert len(calls) == 1


def test_open_boss_after_two_day_rolls_is_still_joined(reg, conn, cfg, pid, monkeypatch):
    """M1: Tuesday is closed by the load at Wednesday 10:00 and Wednesday by the
    load at Thursday 08:00; the first boss touch on Thursday still reads
    Tuesday's merit."""
    guild22(conn, pid)
    _seed_row(conn, pid)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    sparda.load(reg, conn, cfg, pid, at(8, 10))
    sparda.credit(conn, pid, 70)                        # Tuesday's merit
    conn.commit()
    sparda.load(reg, conn, cfg, pid, at(9, 10))
    row, _s, _out = sparda.load(reg, conn, cfg, pid, at(10, 8))
    assert sparda.boss_of(row)["merits"] == {"2026-12-08": 70, "2026-12-09": 0}
    w = sparda.boss_window(cfg, at(10, 8))
    st = sparda.open_boss(conn, cfg, pid, row, w, at(10, 8))
    assert (st["joined"], st["guild_rank"]) == (True, 1)


def test_open_boss_new_window_settles_the_old_one(conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    _seed_row(conn, pid, boss=json.dumps(_boss(damage=600000,
                                               merits={"2026-12-11": 9})))
    monkeypatch.setattr(sparda, "day_table", _fake_day_table([], 8), raising=False)
    w = sparda.boss_window(cfg, at(12, 22, 30))
    st = sparda.open_boss(conn, cfg, pid, _row(conn, pid), w, at(12, 22, 30))
    assert (st["window"], st["joined"], st["damage"], st["merits"]) == (
        "2026-12-12", True, 0, {"2026-12-11": 9})
    assert len(_mails(conn, pid, sparda.MAIL_BOSS)) == 1


def test_settle_boss_mails_unclaimed_tiers_once_after_grace(reg, conn, cfg, pid):
    assert sparda.BOSS_PENDING_GRACE == 600
    guild22(conn, pid)
    _seed_row(conn, pid, boss=json.dumps(_boss(damage=600000,
                                               pending={"heroes": [1], "angel": 2, "at": 0})))
    sparda.load(reg, conn, cfg, pid, at(10, 22, 9))
    assert _mails(conn, pid, sparda.MAIL_BOSS) == []
    assert sparda.boss_of(_row(conn, pid))["pending"] != {}
    _r, _s, out = sparda.load(reg, conn, cfg, pid, at(10, 22, 10))
    assert out == {"mails": 1}
    (m,) = _mails(conn, pid, sparda.MAIL_BOSS)
    assert m["body"] == f"g{pid}|600000"
    assert mail.attachments_of(m) == [(20, 1340200, 2), (2, 0, 20)]
    st = sparda.boss_of(_row(conn, pid))
    assert (st["pending"], st["mailed"], st["window"]) == ({}, 1, W)
    _r, _s, out = sparda.load(reg, conn, cfg, pid, at(10, 23))
    assert out == {"mails": 0} and len(_mails(conn, pid, sparda.MAIL_BOSS)) == 1


def test_settle_boss_mails_only_unclaimed_tiers(conn, cfg, pid):
    guild22(conn, pid)
    row = _seed_row(conn, pid, boss=json.dumps(_boss(damage=2_600_000, prize=0b010)))
    assert sparda.settle_boss(conn, cfg, pid, row, at(10, 22, 10)) == 1
    (m,) = _mails(conn, pid, sparda.MAIL_BOSS)
    assert mail.attachments_of(m) == [(20, 1340200, 4), (2, 0, 40)]     # tiers 0 and 2


def test_settle_boss_without_reached_tier_mails_nothing(conn, cfg, pid):
    guild22(conn, pid)
    row = _seed_row(conn, pid, boss=json.dumps(_boss(damage=499_999)))
    assert sparda.settle_boss(conn, cfg, pid, row, at(11, 9)) == 0
    assert _mails(conn, pid) == []
    assert sparda.boss_of(_row(conn, pid))["mailed"] == 1
    claimed = _seed_row(conn, pid, boss=json.dumps(_boss(damage=600_000, prize=1)))
    assert sparda.settle_boss(conn, cfg, pid, claimed, at(11, 9)) == 0
    assert _mails(conn, pid) == []
    empty = _seed_row(conn, pid, boss="{}")
    assert sparda.settle_boss(conn, cfg, pid, empty, at(11, 9)) == 0
    assert sparda.boss_of(_row(conn, pid)) == {}


def test_failed_boss_mail_rolls_back(reg, conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    _seed_row(conn, pid, boss=json.dumps(_boss(damage=600000)))
    before = {t: _dump(conn, t) for t in ("sparda", "mails")}

    def broken(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(mail, "deliver", broken)
    with pytest.raises(RuntimeError):
        sparda.load(reg, conn, cfg, pid, at(10, 22, 10))
    assert {t: _dump(conn, t) for t in before} == before
