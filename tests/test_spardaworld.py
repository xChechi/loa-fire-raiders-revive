"""Island war entry, world map, islands and guild halls (plan B2 Wave 12 B1):
150_2001, 150_2005, 150_2035, 150_2011, and settle_at_login for C1."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, day_key, grant_angel, grant_hero
from server.modules import sparda, spardaworld
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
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
    return Clock(at(9, 12))         # Wednesday of the reference season, state 2


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardaworld.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (150, 2001): "SpardaQueueReq",
    (150, 2005): "SpardaWorldReq",
    (150, 2035): "SpardaLandReq",
    (150, 2011): "SpardaGuildIslandReq",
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


def vip(conn, pid, n):
    conn.execute("UPDATE players SET vip = ? WHERE id = ?", (n, pid))
    conn.commit()


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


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


def _uint64(low):
    return {"H32": 1, "L32": int(low)}


# -- imports ----------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.spardaworld", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_four_ids(hs):
    assert set(hs) == {(150, 2001), (150, 2005), (150, 2035), (150, 2011)}


# -- 150_2001 -----------------------------------------------------------------------


def test_queue_without_guild_refused_333569_in_header(reg, hs, session, conn, pid):
    res = _call(reg, hs, session, (150, 2001), guild=0)
    assert session.reply_status == 333569
    assert res.IsInitialized() and session.outbox == []
    assert _row(conn, pid) is None


def test_queue_guild_level_21_refused_338065(reg, hs, session, conn, pid):
    guild22(conn, pid, level=21)
    _call(reg, hs, session, (150, 2001), guild=0)
    assert session.reply_status == 338065
    assert session.outbox == [] and _row(conn, pid) is None


def test_queue_queues_2004_after_the_reply(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2001), guild=gid)
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(svc, cmd) for svc, cmd, _ in session.outbox] == [(150, 2004)]
    push = session.outbox[0][2]
    assert (push.season_state, push.season_state_end_time) == (2, at(14, 5))
    assert session.reply_last is False


def test_queue_state_3_pushes_3(reg, hs, session, conn, pid, clock):
    guild22(conn, pid)
    _seed_row(conn, pid)
    clock.t = at(14, 5, 5)
    _call(reg, hs, session, (150, 2001), guild=0)
    assert session.reply_status == 0
    push = session.outbox[-1][2]
    assert (push.season_state, push.season_state_end_time) == (3, at(14, 5, 15))


# -- 150_2005 -----------------------------------------------------------------------


def test_world_has_8_lands_own_first(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2005))
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.match == 20261207
    assert [(x.guild_id.H32, x.guild_id.L32, x.island) for x in res.lands] == [
        (1, gid, 13000)] + [(1, 1_000_000_000 + k, 13000 + 10 * k) for k in range(1, 8)]
    assert [x.name for x in res.lands][1:] == [f"bot{k}.1" for k in range(1, 8)]
    assert list(res.units) == [0] * 21 and res.ability == 0
    assert (res.state, res.renter_times, res.max_renter_times) == (0, 0, 0)


def test_world_echoes_the_stored_defence(reg, hs, session, conn, pid, cfg):
    guild22(conn, pid)
    heroes = _hero_entries(cfg)
    ints = []
    for k in range(3):
        ints += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    _seed_row(conn, pid, defence=json.dumps(ints))
    res = _call(reg, hs, session, (150, 2005))
    assert list(res.units) == ints
    assert res.ability == sparda.defence_power(reg, cfg, conn, pid, ints) > 0


def test_world_vip0_counters_floor_4_of_4(reg, hs, session, conn, pid):
    guild22(conn, pid)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2005))
    assert (res.rob_times, res.rob_amount, res.buy_rob_times, res.total_buy,
            res.buy_rob_cost) == (4, 4, 0, 3, 200)


def test_island_info_no_buys_left_cost_0(reg, hs, session, conn, pid, clock):
    guild22(conn, pid)
    today = day_key(sparda.DAY_HOUR, clock.t)
    _seed_row(conn, pid, day=today, robs_bought=2)
    res = _call(reg, hs, session, (150, 2005))
    assert (res.buy_rob_times, res.total_buy, res.buy_rob_cost) == (2, 3, 400)
    _seed_row(conn, pid, day=today, robs_bought=3)
    res = _call(reg, hs, session, (150, 2005))
    assert (res.buy_rob_times, res.total_buy, res.buy_rob_cost) == (3, 3, 0)


def test_world_vip5_counters_4_of_4(reg, hs, session, conn, pid):
    guild22(conn, pid)
    vip(conn, pid, 5)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2005))
    assert (res.rob_times, res.rob_amount, res.total_buy) == (4, 4, 3)


def test_world_reports_an_open_session_as_state_1(reg, hs, session, conn, pid, cfg, clock):
    guild22(conn, pid)
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, clock.t)
    mine = sparda.bot_mine(cfg, row, s, 3, 2, 2, clock.t)
    ses = sparda.start_session(row, mine, clock.t - 60, cfg)
    _seed_row(conn, pid, session=json.dumps(ses))
    res = _call(reg, hs, session, (150, 2005))
    assert session.reply_status == 0
    assert (res.state, res.mine, res.mine_island, res.cd) == (
        1, mine["id"], mine["island"], ses["cd"])
    assert (res.mine_guild.H32, res.mine_guild.L32) == (1, 1_000_000_003)


def test_world_state_1_refused_333846(reg, hs, session, conn, pid, clock):
    guild22(conn, pid)
    _seed_row(conn, pid)
    clock.t = at(14, 6)
    res = _call(reg, hs, session, (150, 2005))
    assert session.reply_status == 333846
    assert len(res.lands) == 0 and res.IsInitialized()


def test_world_state_3_refused_333852(reg, hs, session, conn, pid, clock):
    guild22(conn, pid)
    _seed_row(conn, pid)
    clock.t = at(14, 5, 1)
    _call(reg, hs, session, (150, 2005))
    assert session.reply_status == 333852


def test_world_refusal_keeps_the_load_mail(reg, hs, session, conn, pid, clock, cfg):
    """Standing rule 9: a refusal after load commits load's writes, so the
    queued mail_arrived push matches the committed mail."""
    guild22(conn, pid)
    _seed_row(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(14, 1))
    clock.t = at(14, 6)
    _call(reg, hs, session, (150, 2005))
    assert session.reply_status == 333846
    assert len(_mails(conn, pid, sparda.MAIL_MINE)) == 1
    assert [(svc, cmd) for svc, cmd, _ in session.outbox] == [(5, 2008)]


# -- 150_2035 -----------------------------------------------------------------------


def test_land_own_island_can_mine(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2035), member=_uint64(gid), level=2, page=1)
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.member.L32, res.level, res.page, res.total_page, res.mine_count,
            res.can_mine) == (gid, 2, 1, 1, 0, True)
    assert len(res.mine_list) == 0


def test_land_own_island_with_mine_cannot_mine(reg, hs, session, conn, pid, cfg, clock):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    sparda.open_mine(conn, cfg, pid, 10030, 4 + 2, 39000, clock.t - 600)  # level 2, 6 h
    res = _call(reg, hs, session, (150, 2035), member=_uint64(gid), level=2, page=1)
    assert (res.mine_count, res.can_mine) == (1, False)
    (m,) = res.mine_list
    assert (m.island, m.owner.L32, m.Guild.L32, m.can_rob) == (10030, pid, gid, False)
    other = _call(reg, hs, session, (150, 2035), member=_uint64(gid), level=1, page=1)
    assert (other.mine_count, other.can_mine) == (0, True)


def test_land_own_island_at_the_cap_cannot_mine(reg, hs, session, conn, pid, cfg, clock):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    for level, island in sparda.mine_islands(cfg, sparda.OWN_BASE).items():
        if level != 4:
            sparda.open_mine(conn, cfg, pid, island, level, 39000, clock.t - 600)
    conn.execute("INSERT INTO sparda_mines (player_id, island, entry, start_time, end_time,"
                 " total_output, total_exploit, ability, fix_factor)"
                 " VALUES (?, 10310, 4, ?, ?, 1, 1, 1, 1.0)", (pid, clock.t, clock.t + 3600))
    conn.commit()
    res = _call(reg, hs, session, (150, 2035), member=_uint64(gid), level=4, page=1)
    assert (res.mine_count, res.can_mine) == (0, False)


def test_land_own_island_outside_state_2_cannot_mine(reg, hs, session, conn, pid, clock):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    clock.t = at(14, 6)
    res = _call(reg, hs, session, (150, 2035), member=_uint64(gid), level=2, page=1)
    assert session.reply_status == 0 and res.can_mine is False


def test_land_bot_island_6_mines_one_page(reg, hs, session, conn, pid, cfg, clock):
    guild22(conn, pid)
    row = _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2035), member=_uint64(1_000_000_004), level=3, page=1)
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.page, res.total_page, res.mine_count, res.can_mine) == (1, 1, 6, False)
    s = sparda.season(cfg, clock.t)
    want = [sparda.bot_mine(cfg, row, s, 4, m, 3, clock.t)["id"] for m in range(1, 7)]
    assert [m.id for m in res.mine_list] == want
    assert {m.island for m in res.mine_list} == {sparda.mine_islands(cfg, 13040)[3]}
    assert [m.owner.L32 for m in res.mine_list] == [2_000_000_000 + 400 + k for k in range(1, 7)]
    assert all(m.can_rob and m.Guild.L32 == 1_000_000_004 for m in res.mine_list)


def test_land_hide_drops_robbed(reg, hs, session, conn, pid, cfg, clock):
    guild22(conn, pid)
    row = _seed_row(conn, pid)
    s = sparda.season(cfg, clock.t)
    robbed = [sparda.bot_mine(cfg, row, s, 4, m, 3, clock.t)["id"] for m in (2, 5)]
    _seed_row(conn, pid, robbed=json.dumps(robbed))
    res = _call(reg, hs, session, (150, 2035), member=_uint64(1_000_000_004), level=3,
                page=1, hide=True)
    assert (res.mine_count, len(res.mine_list), res.total_page) == (6, 4, 1)
    assert not set(robbed) & {m.id for m in res.mine_list}
    shown = _call(reg, hs, session, (150, 2035), member=_uint64(1_000_000_004), level=3,
                  page=1, hide=False)
    assert len(shown.mine_list) == 6
    assert [m.can_rob for m in shown.mine_list].count(False) == 2


def test_land_page_0_is_page_1(reg, hs, session, conn, pid):
    guild22(conn, pid)
    _seed_row(conn, pid)
    for page in (0, 7):
        res = _call(reg, hs, session, (150, 2035), member=_uint64(1_000_000_001), level=1,
                    page=page)
        assert (res.page, len(res.mine_list)) == (1, 6)


def test_land_unknown_member_334088(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    for member in (_uint64(1_000_000_008), _uint64(gid + 1), {"H32": 2, "L32": gid}):
        res = _call(reg, hs, session, (150, 2035), member=member, level=1, page=1)
        assert session.reply_status == 334088
        assert len(res.mine_list) == 0 and res.IsInitialized()


def test_land_bad_level_334113(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    for level in (0, 5):
        _call(reg, hs, session, (150, 2035), member=_uint64(gid), level=level, page=1)
        assert session.reply_status == 334113


# -- 150_2011 -----------------------------------------------------------------------


def test_guild_island_bot_guild(reg, hs, session, conn, pid, cfg):
    guild22(conn, pid)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2011), guild_id=_uint64(1_000_000_002))
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.guild.guild_id, res.guild.guild_name, res.guild.member_number) == (
        1_000_000_002, "bot2.1", 6)
    assert [m.role for m in res.guild.member] == [1, 3, 3, 3, 3, 3]


def test_guild_island_own_guild(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    res = _call(reg, hs, session, (150, 2011), guild_id=_uint64(gid))
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.guild.guild_id, res.guild.guild_name, res.guild.member_number) == (
        gid, f"g{pid}", 1)
    assert res.guild.member[0].player_id == pid


def test_guild_island_unknown_334088(reg, hs, session, conn, pid):
    gid = guild22(conn, pid)
    _seed_row(conn, pid)
    for guild_id in (_uint64(1_000_000_009), _uint64(gid + 5), {"H32": 2, "L32": gid}):
        res = _call(reg, hs, session, (150, 2011), guild_id=guild_id)
        assert session.reply_status == 334088
        assert res.IsInitialized() and len(res.guild.member) == 0    # fill_required's empty guild


# -- settle_at_login (C1) -------------------------------------------------------------


def test_settle_at_login_without_row_is_a_no_op(reg, conn, cfg, pid):
    assert spardaworld.settle_at_login(reg, conn, cfg, pid, at(9, 12)) == 0
    assert _row(conn, pid) is None
    assert _mails(conn, pid) == []


def test_settle_at_login_mails_a_due_mine_once(reg, conn, cfg, pid, monkeypatch):
    guild22(conn, pid)
    _seed_row(conn, pid, season="2026-11-30")
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 10))
    monkeypatch.setattr(sparda, "roll", lambda *a, **k: pytest.fail("rolled at login"))
    # 100280, then Tuesday closed: 100300 and 100310 (Wave 13 A4a, O-W13-4)
    assert spardaworld.settle_at_login(reg, conn, cfg, pid, at(9, 12)) == 3
    assert spardaworld.settle_at_login(reg, conn, cfg, pid, at(9, 13)) == 0
    (m,) = _mails(conn, pid, sparda.MAIL_MINE)
    assert _row(conn, pid)["season"] == "2026-11-30"
    assert _row(conn, pid)["exploit"] == 0 and [60, 0, 70] in json.loads(m["attachments"])
    conn.rollback()                 # committed: a rollback keeps the mail
    assert len(_mails(conn, pid, sparda.MAIL_MINE)) == 1


# -- transactions (standing rule 9) -----------------------------------------------------


def test_failed_world_after_roll_rolls_back(reg, hs, session, conn, pid, cfg, monkeypatch):
    guild22(conn, pid)
    old = json.dumps(_snapshot())
    _seed_row(conn, pid, season="2026-11-30")
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 6))     # due: a mail on load
    rolled = []
    real_roll = sparda.roll

    def tracking_roll(*a, **k):
        rolled.append(1)
        return real_roll(*a, **k)

    def boom(*a, **k):
        raise RuntimeError("forced view failure")

    monkeypatch.setattr(sparda, "roll", tracking_roll)
    monkeypatch.setattr(sparda, "land_infos", boom)
    with pytest.raises(RuntimeError, match="forced view failure"):
        _call(reg, hs, session, (150, 2005))
    assert rolled == [1]
    row = _row(conn, pid)
    assert (row["season"], row["guilds"]) == ("2026-11-30", old)
    assert _mails(conn, pid) == []
    assert [int(m["settled"]) for m in conn.execute("SELECT settled FROM sparda_mines")] == [0]
    assert session.outbox == []


# -- Wave 13 B2: the 150_2042 boss push (O-W13-5) -----------------------------------------


def test_queue_in_the_boss_window_pushes_2042_then_2004(reg, hs, session, conn, pid, clock):
    guild22(conn, pid)
    _seed_row(conn, pid)
    clock.t = at(9, 22, 30)
    res = _call(reg, hs, session, (150, 2001), guild=0)
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(svc, cmd) for svc, cmd, _ in session.outbox] == [(150, 2042), (150, 2004)]
    assert session.outbox[0][2].endTime == at(10, 22)
    assert session.reply_last is False


def test_queue_outside_the_window_pushes_only_2004(reg, hs, session, conn, pid, clock):
    guild22(conn, pid)
    _seed_row(conn, pid)
    for t in (at(9, 21, 59), at(10, 22)):
        session.outbox.clear()
        clock.t = t
        _call(reg, hs, session, (150, 2001), guild=0)
        assert [(svc, cmd) for svc, cmd, _ in session.outbox] == [(150, 2004)]
