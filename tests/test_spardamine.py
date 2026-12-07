"""Island war mines (plan B2 Wave 12 B2): 150_2057, 150_2009, 150_2029,
150_2015, 150_2067, 150_2075."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, day_key, grant_angel, grant_hero
from server.modules import bots, sparda, spardamine
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00
OWN = {1: 10020, 2: 10030, 3: 10000, 4: 10010}      # the four mine islands of base 13000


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


@pytest.fixture
def clock():
    return Clock(at(8, 10))         # Tue 08-12 10:00, state 2 of season 07-12


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardamine.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (150, 2009): "SpardaMineLandReq",
    (150, 2015): "SpardaQueryMineReq",
    (150, 2029): "SpardaQueryOwnedMinesReq",
    (150, 2057): "SpardaIslandMineListReq",
    (150, 2067): "SpardaCancelMineReq",
    (150, 2075): "SpardaQuickMineReq",
}


def call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    res = hs[key](session, req)
    assert res.IsInitialized()
    return res


def guild22(conn, pid, level=22):
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, ?, 0)",
                       (pid, f"g{pid}", level)).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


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


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _seed_row(conn, pid, season=S, seed=7, defence=True, cfg=None, **cols):
    """A sparda row already rolled for `season` (no bots.bot), with the
    _lineup defence unless defence is False."""
    conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
    values = {"season": season, "seed": seed, "guilds": json.dumps(_snapshot()),
              "day": day_key(5, at(8, 10)), **cols}
    if defence:
        values["defence"] = json.dumps(_lineup(cfg))
    conn.execute("UPDATE sparda SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


def _ready(conn, cfg, pid, **cols):
    gid = guild22(conn, pid)
    _seed_row(conn, pid, cfg=cfg, **cols)
    return gid


def _mines(conn, pid):
    return conn.execute("SELECT * FROM sparda_mines WHERE player_id = ? ORDER BY id",
                        (pid,)).fetchall()


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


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


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.spardamine"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- 150_2057 -----------------------------------------------------------------


def test_mine_list_level_1_three_sizes(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    res = call(reg, hs, session, (150, 2057), level=1)
    assert session.reply_status == 0
    power = sparda.defence_power(reg, cfg, conn, pid, _lineup(cfg))
    f = sparda.fix_factor(cfg, power)
    assert (res.ability, res.times) == (power, pytest.approx(f))
    assert [(m.entry, m.level, m.last_time) for m in res.mineList] == [
        (1, 1, 3), (5, 1, 6), (9, 1, 12)]
    for m in res.mineList:
        eff = sparda.efficiency(cfg, m.entry)
        assert (m.resource_type, m.resource_refer, m.basic_output, m.basic_exploit) == (
            eff["resource_type"], eff["resource_refer"], eff["basic_output"],
            eff["basic_exploit"])
        assert m.expect_output == int(eff["basic_output"] * f + 1e-9)
        assert m.expect_exploit == int(eff["basic_exploit"] * f + 1e-9)


def test_mine_list_bad_level_334113(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    res = call(reg, hs, session, (150, 2057), level=5)
    assert session.reply_status == 334113 and len(res.mineList) == 0


# -- 150_2009 -----------------------------------------------------------------


def test_mine_land_opens_and_returns_id(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    entry = sparda.efficiency_for(cfg, 2, 6)["entry"]
    res = call(reg, hs, session, (150, 2009), island=OWN[2], entry=entry)
    assert session.reply_status == 0
    (m,) = _mines(conn, pid)
    assert res.mine_id == m["id"]
    power = sparda.defence_power(reg, cfg, conn, pid, _lineup(cfg))
    assert (m["island"], m["entry"], m["start_time"], m["end_time"], m["ability"],
            m["settled"]) == (OWN[2], entry, at(8, 10), at(8, 16), power, 0)


def test_mine_land_foreign_island_338010(reg, hs, session, conn, cfg, pid):
    """O-W12-6: a bot guild's island (or any non-own island) is never mined."""
    _ready(conn, cfg, pid)
    bot_island = sparda.mine_islands(cfg, 13010)[1]
    call(reg, hs, session, (150, 2009), island=bot_island, entry=1)
    assert session.reply_status == 338010
    call(reg, hs, session, (150, 2009), island=13000, entry=1)
    assert session.reply_status == 338010
    assert _mines(conn, pid) == []


def test_mine_land_wrong_level_334113(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=2)
    assert session.reply_status == 334113
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=999)
    assert session.reply_status == 334113
    assert _mines(conn, pid) == []


def test_mine_land_twice_334081(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=1)
    assert session.reply_status == 0
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=5)
    assert session.reply_status == 334081
    assert len(_mines(conn, pid)) == 1


def test_mine_land_fifth_333850(reg, hs, session, conn, cfg, pid, monkeypatch):
    _ready(conn, cfg, pid)
    real = cfg.variable
    monkeypatch.setattr(cfg, "variable",
                        lambda k: "2" if k == "SPARDA_PLAYER_MAX_POINTS" else real(k))
    for lv in (1, 2):
        call(reg, hs, session, (150, 2009), island=OWN[lv], entry=lv)
        assert session.reply_status == 0
    call(reg, hs, session, (150, 2009), island=OWN[3], entry=3)
    assert session.reply_status == 333850 and len(_mines(conn, pid)) == 2


def test_mine_land_without_defence_334111(reg, hs, session, conn, cfg, pid):
    guild22(conn, pid)
    _seed_row(conn, pid, defence=False)
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=1)
    assert session.reply_status == 334111
    angels_only = [ANGELS[0]] + [0] * 20
    conn.execute("UPDATE sparda SET defence = ? WHERE player_id = ?",
                 (json.dumps(angels_only), pid))
    conn.commit()
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=1)
    assert session.reply_status == 334111
    assert _mines(conn, pid) == []


def test_mine_land_in_state_1_333846(reg, hs, session, conn, cfg, pid, clock):
    _ready(conn, cfg, pid)
    clock.t = at(14, 6)
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=1)
    assert session.reply_status == 333846 and _mines(conn, pid) == []


def test_mine_land_without_guild_333569(reg, hs, session, conn, cfg, pid):
    _seed_row(conn, pid, cfg=cfg)
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=1)
    assert session.reply_status == 333569 and _mines(conn, pid) == []


# -- 150_2029 -----------------------------------------------------------------


def test_owned_mines_never_refused(reg, hs, session, conn, cfg, pid):
    res = call(reg, hs, session, (150, 2029))
    assert session.reply_status == 0
    assert (list(res.mines), res.occupy_limit, res.award_time) == ([], 4, 0)
    guild22(conn, pid, level=21)
    res = call(reg, hs, session, (150, 2029))
    assert session.reply_status == 0 and list(res.mines) == []


def test_owned_mines_occupy_limit_4(reg, hs, session, conn, cfg, pid, clock):
    gid = _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[1], 1, 39000, at(8, 9))
    sparda.open_mine(conn, cfg, pid, OWN[2], 2, 39000, at(8, 6))     # due at 09:00
    res = call(reg, hs, session, (150, 2029))
    assert session.reply_status == 0
    assert (res.occupy_limit, res.award_time) == (4, 0)
    (m,) = res.mines
    assert (m.island, m.entry, m.island_level, m.end_time) == (OWN[1], 1, 1, at(8, 12))
    assert (m.owner.L32, m.Guild.L32, m.rest_output, m.total_output) == (
        pid, gid, 60840, 60840)
    # the due mine was settled by load and its mail push queued
    assert [(svc, cmd) for svc, cmd, _m in session.outbox] == [(5, 2008)]


def test_owned_mines_load_failure_answers_empty_status_0(reg, hs, session, conn, cfg, pid,
                                                         monkeypatch, caplog):
    _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[1], 1, 39000, at(8, 9))
    before = {t: _dump(conn, t) for t in ("sparda", "sparda_mines", "mails")}
    session.outbox.append(("sentinel",))

    def broken(*a, **k):
        conn.execute("UPDATE sparda SET exploit = 99 WHERE player_id = ?", (pid,))
        raise RuntimeError("forced load failure")

    monkeypatch.setattr(sparda, "load", broken)
    with caplog.at_level("ERROR", logger="loa.spardamine"):
        res = call(reg, hs, session, (150, 2029))
    assert session.reply_status == 0
    assert (list(res.mines), res.occupy_limit, res.award_time) == ([], 4, 0)
    assert {t: _dump(conn, t) for t in before} == before
    assert session.outbox == [("sentinel",)]
    assert any("150_2029" in r.getMessage() for r in caplog.records)


def test_owned_mines_gate_failure_answers_empty(reg, hs, session, conn, cfg, pid,
                                                monkeypatch, caplog):
    _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[1], 1, 39000, at(8, 9))
    session.outbox.append(("sentinel",))

    def broken(*a, **k):
        raise RuntimeError("forced gate failure")

    monkeypatch.setattr(sparda, "gate", broken)
    with caplog.at_level("ERROR", logger="loa.spardamine"):
        res = call(reg, hs, session, (150, 2029))
    assert session.reply_status == 0
    assert (list(res.mines), res.occupy_limit, res.award_time) == ([], 4, 0)
    assert session.outbox == [("sentinel",)]
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1 and "150_2029" in errors[0].getMessage()
    assert errors[0].exc_info is not None


# -- 150_2015 -----------------------------------------------------------------


def _real_row(conn, pid, bot_rows):
    guilds = _snapshot()
    m = guilds[0]["members"][0]
    m["teams"] = [bot_rows, bot_rows, []]
    m["power"] = [100, 200, 0]
    conn.execute("UPDATE sparda SET guilds = ? WHERE player_id = ?", (json.dumps(guilds), pid))
    conn.commit()
    return _row(conn, pid)


def test_query_bot_mine_shows_loot_and_teams(reg, hs, session, conn, cfg, pid, bot_rows):
    _ready(conn, cfg, pid, robs_used=1, robs_bought=1)
    row = _real_row(conn, pid, bot_rows)
    s = sparda.season(cfg, at(8, 10))
    mine = sparda.bot_mine(cfg, row, s, 1, 1, 3, at(8, 10))
    res = call(reg, hs, session, (150, 2015), mine=mine["id"])
    assert session.reply_status == 0
    prizes, exploit = sparda.loot(cfg, mine)
    assert (res.defender.id.L32, res.defender.guild_id.L32, res.defender.name) == (
        bots.BOT_OBJ_BASE + 101, sparda.BOT_GUILD_BASE + 1, "bot1.1")
    assert [t.army for t in res.defender_teams] == [0, 1]
    assert [t.ability for t in res.defender_teams] == [100, 200]
    angel = next(u for u in bot_rows if u["type"] == bots.UNIT_TYPE_ANGEL)
    assert res.defender_teams[0].angel.entry == angel["entry"]
    assert (res.mine_entry, res.mine_rob, res.exploit, res.cd) == (
        mine["entry"], prizes[0][2], exploit, mine["end"])
    assert (res.total_output, res.total_exploit, res.output_type, res.times) == (
        mine["total_output"], mine["total_exploit"], mine["resource_type"],
        pytest.approx(mine["fix_factor"]))
    # VIP 0 floor (O-W12-7): 4 + 1 bought - 1 used; the next (2nd) buy costs 400
    assert (res.rob_times, res.rob_amount, res.buy_times, res.total_buy, res.cost) == (
        4, 4, 1, 3, 400)


def test_query_robbed_bot_mine_shows_no_loot(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    row = _row(conn, pid)
    s = sparda.season(cfg, at(8, 10))
    robbed = sparda.bot_mine(cfg, row, s, 1, 1, 3, at(8, 10))
    kept = sparda.bot_mine(cfg, row, s, 1, 2, 3, at(8, 10))
    _seed_row(conn, pid, cfg=cfg, robbed=json.dumps([robbed["id"]]))
    res = call(reg, hs, session, (150, 2015), mine=robbed["id"])
    assert session.reply_status == 0
    assert (res.mine_entry, res.mine_rob, res.exploit) == (robbed["entry"], 0, 0)
    res = call(reg, hs, session, (150, 2015), mine=kept["id"])
    assert session.reply_status == 0
    prizes, exploit = sparda.loot(cfg, kept)
    assert prizes[0][2] > 0
    assert (res.mine_rob, res.exploit) == (prizes[0][2], exploit)


def test_query_bot_mine_no_buys_left_cost_0(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid, robs_used=7, robs_bought=3)
    row = _row(conn, pid)
    mine = sparda.bot_mine(cfg, row, sparda.season(cfg, at(8, 10)), 2, 3, 1, at(8, 10))
    res = call(reg, hs, session, (150, 2015), mine=mine["id"])
    assert session.reply_status == 0
    assert (res.rob_times, res.buy_times, res.total_buy, res.cost) == (0, 3, 3, 0)


def test_query_own_mine_self_defender(reg, hs, session, conn, cfg, pid):
    gid = _ready(conn, cfg, pid)
    mid = sparda.open_mine(conn, cfg, pid, OWN[1], 1, 39000, at(8, 9))
    res = call(reg, hs, session, (150, 2015), mine=mid)
    assert session.reply_status == 0
    assert (res.defender.id.L32, res.defender.guild_id.L32, res.defender.name) == (
        pid, gid, "stefan")
    assert [t.army for t in res.defender_teams] == [0, 1, 2]
    assert [t.angel.entry for t in res.defender_teams] == list(ANGELS)
    assert (res.mine_entry, res.cd, res.total_output, res.total_exploit, res.output_type) == (
        1, at(8, 12), 60840, 70, 1)
    assert (res.mine_rob, res.exploit) == (0, 0)


def test_query_ended_mine_334112(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    other = create_player(conn, "other", "other", guide_id=0)
    theirs = sparda.open_mine(conn, cfg, other, OWN[2], 2, 39000, at(8, 9))
    # an unknown own-range id, a bot id that does not decode, another player's
    # mine, then a settled own mine
    for mine in (12345, sparda.BOT_MINE_BASE + 9 * 100000, theirs):
        call(reg, hs, session, (150, 2015), mine=mine)
        assert session.reply_status == 334112
    mid = sparda.open_mine(conn, cfg, pid, OWN[1], 1, 39000, at(8, 6))     # due at 09:00
    call(reg, hs, session, (150, 2015), mine=mid)
    assert session.reply_status == 334112


def test_query_ended_bot_mine_334112(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    row = _row(conn, pid)
    s = sparda.season(cfg, at(8, 10))
    first = sparda.bot_mine(cfg, row, s, 1, 1, 1, s.start)        # cycle 0, ends by 21:00 Mon
    assert first["end"] <= at(8, 10)
    call(reg, hs, session, (150, 2015), mine=first["id"])
    assert session.reply_status == 334112


# -- 150_2067 -----------------------------------------------------------------


def test_cancel_pays_nothing(reg, hs, session, conn, cfg, pid, clock):
    _ready(conn, cfg, pid)
    mid = sparda.open_mine(conn, cfg, pid, OWN[1], 1, 39000, at(8, 9))
    call(reg, hs, session, (150, 2067), mineId=mid)
    assert session.reply_status == 0
    (m,) = _mines(conn, pid)
    assert m["settled"] == 2
    clock.t = at(8, 13)
    call(reg, hs, session, (150, 2029))
    assert conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ?",
                        (pid,)).fetchone()[0] == 0
    assert _row(conn, pid)["exploit"] == 0
    call(reg, hs, session, (150, 2009), island=OWN[1], entry=1)     # the island is free again
    assert session.reply_status == 0


def test_cancel_foreign_334112(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    other = create_player(conn, "other", "other", guide_id=0)
    theirs = sparda.open_mine(conn, cfg, other, OWN[1], 1, 39000, at(8, 9))
    call(reg, hs, session, (150, 2067), mineId=theirs)
    assert session.reply_status == 334112
    call(reg, hs, session, (150, 2067), mineId=12345)
    assert session.reply_status == 334112
    assert [m["settled"] for m in _mines(conn, other)] == [0]


# -- 150_2075 -----------------------------------------------------------------


def test_quick_mine_three_islands_3h(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[4], 4, 39000, at(8, 9))
    res = call(reg, hs, session, (150, 2075), islands=[OWN[1], OWN[2], OWN[3]], lasttime=3)
    assert session.reply_status == 0
    rows = _mines(conn, pid)
    assert [(m["island"], m["entry"]) for m in rows] == [
        (OWN[4], 4), (OWN[1], 1), (OWN[2], 2), (OWN[3], 3)]
    assert all(m["end_time"] == at(8, 13) for m in rows[1:])
    assert sorted(m.island for m in res.mines) == sorted(OWN.values())


def test_quick_mine_all_or_nothing(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[3], 3, 39000, at(8, 9))
    call(reg, hs, session, (150, 2075), islands=[OWN[1], OWN[3]], lasttime=6)
    assert session.reply_status == 334081
    assert [m["island"] for m in _mines(conn, pid)] == [OWN[3]]
    call(reg, hs, session, (150, 2075), islands=[OWN[1], sparda.mine_islands(cfg, 13020)[2]],
         lasttime=6)
    assert session.reply_status == 338010
    assert [m["island"] for m in _mines(conn, pid)] == [OWN[3]]


def test_quick_mine_cumulative_limit_333850(reg, hs, session, conn, cfg, pid, monkeypatch):
    _ready(conn, cfg, pid)
    real = cfg.variable
    monkeypatch.setattr(cfg, "variable",
                        lambda k: "2" if k == "SPARDA_PLAYER_MAX_POINTS" else real(k))
    sparda.open_mine(conn, cfg, pid, OWN[4], 4, 39000, at(8, 9))
    call(reg, hs, session, (150, 2075), islands=[OWN[1], OWN[2]], lasttime=3)
    assert session.reply_status == 333850
    assert [m["island"] for m in _mines(conn, pid)] == [OWN[4]]


def test_quick_mine_bad_lasttime_334113(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    call(reg, hs, session, (150, 2075), islands=[OWN[1]], lasttime=4)
    assert session.reply_status == 334113
    call(reg, hs, session, (150, 2075), islands=[], lasttime=3)
    assert session.reply_status == 334113
    assert _mines(conn, pid) == []


def test_quick_mine_duplicate_island_334113(reg, hs, session, conn, cfg, pid):
    _ready(conn, cfg, pid)
    call(reg, hs, session, (150, 2075), islands=[OWN[1], OWN[1]], lasttime=3)
    assert session.reply_status == 334113 and _mines(conn, pid) == []


def test_quick_mine_without_defence_334111(reg, hs, session, conn, cfg, pid):
    guild22(conn, pid)
    _seed_row(conn, pid, defence=False)
    call(reg, hs, session, (150, 2075), islands=[OWN[1]], lasttime=3)
    assert session.reply_status == 334111 and _mines(conn, pid) == []


def test_quick_mine_in_state_3_333852(reg, hs, session, conn, cfg, pid, clock):
    _ready(conn, cfg, pid)
    clock.t = at(14, 5, 5)
    call(reg, hs, session, (150, 2075), islands=[OWN[1]], lasttime=3)
    assert session.reply_status == 333852 and _mines(conn, pid) == []


def test_failed_quick_mine_rolls_back(reg, hs, session, conn, cfg, pid, monkeypatch):
    _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[4], 4, 39000, at(8, 6))     # due: load mails it
    before = {t: _dump(conn, t) for t in ("sparda", "sparda_mines", "mails")}
    session.outbox.append(("sentinel",))
    real, calls = sparda.open_mine, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("forced insert failure")
        return real(*a, **k)

    monkeypatch.setattr(sparda, "open_mine", flaky)
    with pytest.raises(RuntimeError):
        hs[(150, 2075)](session, reg.message_class("SpardaQuickMineReq")(
            islands=[OWN[1], OWN[2]], lasttime=3))
    assert len(calls) == 2
    assert {t: _dump(conn, t) for t in before} == before
    assert session.outbox == [("sentinel",)]


def test_refusal_after_load_keeps_the_settlement(reg, hs, session, conn, cfg, pid):
    """Standing rule 9: a refusal after load commits load's mail, so the
    queued push matches the committed rows."""
    _ready(conn, cfg, pid)
    sparda.open_mine(conn, cfg, pid, OWN[4], 4, 39000, at(8, 6))     # due at 09:00
    call(reg, hs, session, (150, 2009), island=13000, entry=1)
    assert session.reply_status == 338010
    assert [(svc, cmd) for svc, cmd, _m in session.outbox] == [(5, 2008)]
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = 100280",
                        (pid,)).fetchone()[0] == 1
