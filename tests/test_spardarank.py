"""Island war daily merit ranks (plan B2 Wave 13 B3): 150_2053 player rank,
150_2055 guild rank."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import sparda, spardarank
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00
TUESDAY = "2026-12-08"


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
    return Clock(at(8, 10))         # Tuesday of the reference season, state 2


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardarank.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {
    (150, 2053): "SpardaPlayerRankReq",
    (150, 2055): "SpardaGuildRankReq",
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


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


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
    gid = guild22(conn, pid)
    _seed_row(conn, pid, **cols)
    return gid


def _bots_at(merit):
    """A stand-in for sparda.bot_day_merit: every bot member earned `merit`
    (or merit(slot, member) when callable)."""
    def fake(cfg, row, s, slot, member, day, upto):
        return merit(slot, member) if callable(merit) else merit
    return fake


def _players(res):
    return [(p.name, p.guild_name, p.exploit) for p in res.players]


def _guilds(res):
    return [(g.member.H32, g.member.L32, g.name, g.exploit) for g in res.guilds]


# -- imports and registration ----------------------------------------------------


def test_modules_import_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.spardarank"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_two_ids(hs):
    assert set(hs) == {(150, 2053), (150, 2055)}


# -- 150_2053 ---------------------------------------------------------------------


def test_player_rank_lists_merit_above_0(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid, merit_day=TUESDAY, merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(2880))
    res = _call(reg, hs, session, (150, 2053), page_index=0)
    assert session.reply_status == 0 and res.IsInitialized()
    assert res.page_index == 0
    assert len(res.players) == 43
    assert all(p.exploit == 2880 for p in res.players[:42])
    assert _players(res)[42] == ("stefan", f"g{pid}", 70)
    assert (res.self_rank, res.self_exploit) == (43, 70)
    assert res.HasField("prize_fix") and res.prize_fix == 1.0


def test_player_rank_leaves_out_bots_without_merit(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid, merit_day=TUESDAY, merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(
        lambda slot, member: 100 if member == 1 else 0))
    res = _call(reg, hs, session, (150, 2053), page_index=0)
    assert [n for n, _g, _e in _players(res)] == \
        [f"bot{k}.1" for k in range(1, 8)] + ["stefan"]
    assert all(e > 0 for _n, _g, e in _players(res))
    assert res.self_rank == 8


def test_player_rank_without_merit_self_rank_0(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid, merit_day=TUESDAY, merit_today=0)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(
        lambda slot, member: 50 if slot == 1 else 0))
    res = _call(reg, hs, session, (150, 2053), page_index=0)
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.self_rank, res.self_exploit) == (0, 0)
    assert [n for n, _g, _e in _players(res)] == [f"bot1.{m}" for m in range(1, 7)]
    assert res.prize_fix == 1.0


def test_player_rank_ids_and_guild_names(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid, merit_day=TUESDAY, merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(
        lambda slot, member: 500 if (slot, member) == (2, 3) else 0))
    res = _call(reg, hs, session, (150, 2053), page_index=0)
    bot, me = res.players
    member = _snapshot()[1]["members"][2]
    assert (bot.id.H32, bot.id.L32) == (1, sparda.bot_owner(member)["id"])
    assert (bot.name, bot.guild_name, bot.exploit) == ("bot2.3", "bot2.1", 500)
    assert (bot.level, bot.avatar, bot.avatar_type, bot.district_name) == (75, 1, 2, "")
    assert (me.id.H32, me.id.L32) == (1, pid)
    assert (me.name, me.guild_name, me.exploit, me.district_name) == \
        ("stefan", f"g{pid}", 70, "")


def test_player_rank_echoes_page_index(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    res = _call(reg, hs, session, (150, 2053), page_index=2)
    assert res.page_index == 2


# -- 150_2055 ---------------------------------------------------------------------


def test_guild_rank_always_8_rows_own_member_id(reg, hs, session, conn, pid, monkeypatch):
    gid = _ready(conn, pid, merit_day=TUESDAY, merit_today=0)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    res = _call(reg, hs, session, (150, 2055))
    assert session.reply_status == 0 and res.IsInitialized()
    assert len(res.guilds) == 8
    assert _guilds(res)[0] == (1, gid, f"g{pid}", 0)       # ties: own guild first
    assert [g[1] for g in _guilds(res)[1:]] == \
        [sparda.BOT_GUILD_BASE + k for k in range(1, 8)]
    assert all(g.district_name == "" for g in res.guilds)
    assert res.HasField("prize_fix") and res.prize_fix == 1.0

    conn.execute("UPDATE sparda SET merit_today = 70 WHERE player_id = ?", (pid,))
    conn.commit()
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(2880))
    res = _call(reg, hs, session, (150, 2055))
    assert len(res.guilds) == 8
    assert _guilds(res)[7] == (1, gid, f"g{pid}", 70)
    assert _guilds(res)[0] == (1, sparda.BOT_GUILD_BASE + 1, "bot1.1", 6 * 2880)


# -- every season state, the gate, the day roll ------------------------------------


def test_ranks_in_state_3_answer(reg, hs, session, conn, pid, cfg, clock, monkeypatch):
    clock.t = at(14, 5, 5)
    assert sparda.season(cfg, clock.t).state in (sparda.STATE_SETTLE, sparda.STATE_SETTLE2)
    _ready(conn, pid, merit_day="2026-12-14", merit_today=0)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(0))
    res = _call(reg, hs, session, (150, 2053), page_index=0)
    assert session.reply_status == 0 and res.IsInitialized()
    assert (len(res.players), res.self_rank, res.prize_fix) == (0, 0, 1.0)
    res = _call(reg, hs, session, (150, 2055))
    assert session.reply_status == 0 and res.IsInitialized()
    assert len(res.guilds) == 8


def test_rank_without_guild_333569_in_header(reg, hs, session, conn, pid):
    for key, fields in (((150, 2053), {"page_index": 0}), ((150, 2055), {})):
        res = _call(reg, hs, session, key, **fields)
        assert session.reply_status == 333569 and res.IsInitialized()
        assert session.outbox == []
    assert _row(conn, pid) is None


def test_rank_runs_the_day_roll(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid, merit_day="2026-12-07", merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(2880))
    res = _call(reg, hs, session, (150, 2053), page_index=0)
    assert session.reply_status == 0
    entries = [r["entry"] for r in conn.execute(
        "SELECT entry FROM mails WHERE player_id = ? ORDER BY id", (pid,))]
    assert entries == [sparda.MAIL_RANK_PLAYER, sparda.MAIL_RANK_GUILD]
    assert (5, 2008) in [(svc, cmd) for svc, cmd, _ in session.outbox]
    row = _row(conn, pid)
    assert (row["merit_day"], row["merit_today"]) == (TUESDAY, 0)
    assert (res.self_rank, res.self_exploit) == (0, 0)


# -- transactions (standing rule 9) -----------------------------------------------


def test_failed_rank_after_load_rolls_back(reg, hs, session, conn, pid, monkeypatch):
    _ready(conn, pid, merit_day="2026-12-07", merit_today=70)
    monkeypatch.setattr(sparda, "bot_day_merit", _bots_at(2880))
    before = {t: _dump(conn, t) for t in ("sparda", "mails", "players")}
    real = sparda.day_table

    def view_fails(conn_, cfg_, pid_, row, day, own, upto):
        if day == TUESDAY:                  # the view's table, after load rolled Monday
            raise RuntimeError("forced in the view")
        return real(conn_, cfg_, pid_, row, day, own, upto)

    monkeypatch.setattr(sparda, "day_table", view_fails)
    for key, fields in (((150, 2053), {"page_index": 0}), ((150, 2055), {})):
        with pytest.raises(RuntimeError):
            _call(reg, hs, session, key, **fields)
        assert {t: _dump(conn, t) for t in before} == before
        assert session.outbox == []
