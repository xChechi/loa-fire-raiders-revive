"""Island war boss 魔王入侵 (plan B2 Wave 13 B2): 150_2043 damage ranking,
150_2045 info, 150_2047 damage tiers, 150_2049 fight and 150_2051 result."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import item, sparda, spardaboss
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00
W = "2026-12-09"            # the reference boss window: Wed 09-12 22:00 to Thu 10-12 22:00
TUESDAY = "2026-12-08"      # its participation day (O-W13-6)
UINT32 = 4294967295


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


NOW = at(9, 22, 30)         # Wed 09-12-2026 22:30, inside window W, state 2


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
    """A level-75 player with 16 heroes and three angels, in a level-22 guild."""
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
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(NOW)


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardaboss.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


@pytest.fixture
def ranked(monkeypatch):
    """A4a's sparda.day_table stand-in: guild rank 8, calls recorded."""
    calls = []

    def fake(conn, cfg, pid, row, day, own_merit, upto):
        calls.append((day, own_merit, upto))
        # The real table lists the player whenever own_merit > 0 (A4a), so
        # the day roll's rank mails always find a band.
        return {"players": [], "guilds": [], "self_rank": 1 if own_merit > 0 else 0,
                "guild_rank": 8}

    monkeypatch.setattr(sparda, "day_table", fake, raising=False)
    return calls


REQ = {
    (150, 2043): "SpardaBossDamageRankReq",
    (150, 2045): "SpardaBossComingInfoReq",
    (150, 2047): "SpardaBossPrizeReq",
    (150, 2049): "SpardaBossFightingReq",
    (150, 2051): "SpardaBossFightingResultReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _st(conn, pid):
    return sparda.boss_of(_row(conn, pid))


def _mails(conn, pid):
    return conn.execute("SELECT * FROM mails WHERE player_id = ? ORDER BY id",
                        (pid,)).fetchall()


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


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


def _seed(conn, pid, boss=None, season=S, seed=7):
    """A sparda row rolled for `season`; `boss` defaults to Tuesday's merit only."""
    if boss is None:
        boss = {"merits": {TUESDAY: 70}}
    conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
    conn.execute("UPDATE sparda SET season = ?, seed = ?, guilds = ?, boss = ? WHERE player_id = ?",
                 (season, seed, json.dumps(_snapshot()), json.dumps(boss), pid))
    conn.commit()
    return _row(conn, pid)


def _window(**over):
    """An opened state of W, joined at guild rank 8 (sparda.open_boss's shape)."""
    st = {"window": W, "joined": True, "guild_rank": 8, "fights": 0, "damage": 0, "prize": 0,
          "heroes": [], "angels": [], "pending": {}, "mailed": 0, "merits": {TUESDAY: 70}}
    st.update(over)
    return st


def _line(cfg, start=0):
    """6 hero ints by position (slot 3 empty) and an angel."""
    h = _hero_entries(cfg)[start:start + 5]
    return [h[0], h[1], 0, h[2], h[3], h[4]], ANGELS[0]


def _fight(reg, hs, session, cfg, start=0, angel=None):
    heroes, a = _line(cfg, start)
    return _call(reg, hs, session, (150, 2049), heroes=heroes, angel=a if angel is None else angel)


def _items(conn, pid, entry):
    r = conn.execute("SELECT amount FROM items WHERE player_id = ? AND entry = ?",
                     (pid, entry)).fetchone()
    return int(r["amount"]) if r else 0


# -- imports ------------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.spardaboss", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_five_ids(hs):
    assert set(hs) == {(150, 2043), (150, 2045), (150, 2047), (150, 2049), (150, 2051)}


def test_without_guild_333569_in_header(reg, hs, session, conn, pid):
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    res = _call(reg, hs, session, (150, 2045))
    assert session.reply_status == 333569 and res.IsInitialized()
    assert _row(conn, pid) is None and session.outbox == []


# -- 150_2045 -----------------------------------------------------------------------


def test_info_outside_the_window_334103(reg, hs, session, conn, pid, clock, ranked):
    _seed(conn, pid)
    clock.t = at(9, 21, 59)
    res = _call(reg, hs, session, (150, 2045))
    assert session.reply_status == 334103 and res.IsInitialized()
    assert _st(conn, pid) == {"merits": {TUESDAY: 70}}


def test_info_without_tuesday_merit_334108(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss={"merits": {"2026-12-07": 50, TUESDAY: 0}})
    _call(reg, hs, session, (150, 2045))
    assert session.reply_status == 334108
    st = _st(conn, pid)                             # the window state is kept (load's commit)
    assert (st["window"], st["joined"]) == (W, False)
    assert ranked == []


def test_info_fields(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid)
    res = _call(reg, hs, session, (150, 2045))
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.endTime, res.guildRank, res.completedTimes, res.totalTimes) == (at(10, 22), 8, 0, 3)
    assert (res.allDamages, res.prize, list(res.excludeHeros), list(res.excludeAngels)) == (
        0, 0, [], [])
    assert res.HasField("guildRank")
    assert ranked == [(TUESDAY, 70, at(9, 5))]


def test_info_after_a_fight_lists_the_spent_units(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    res = _call(reg, hs, session, (150, 2045))
    heroes, angel = _line(cfg)
    assert res.completedTimes == 1
    assert list(res.excludeHeros) == [h for h in heroes if h]
    assert list(res.excludeAngels) == [angel]


# -- 150_2049 -----------------------------------------------------------------------


def test_fight_spends_at_2049(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    res = _fight(reg, hs, session, cfg)
    assert session.reply_status == 0 and res.IsInitialized()
    heroes, angel = _line(cfg)
    st = _st(conn, pid)
    assert st["fights"] == 1
    assert st["heroes"] == [h for h in heroes if h] and st["angels"] == [angel]
    assert st["pending"] == {"heroes": heroes, "angel": angel, "at": NOW}


def test_fight_answers_level_stage_of_rank_8(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    res = _fight(reg, hs, session, cfg)
    assert (res.level_stage, res.player_level) == (3200002, 75)


def test_fight_outside_the_window_334103(reg, hs, session, conn, pid, cfg, clock, ranked):
    _seed(conn, pid)
    clock.t = at(10, 22)
    _fight(reg, hs, session, cfg)
    assert session.reply_status == 334103


def test_fight_not_joined_334108(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid, boss={"merits": {}})
    _fight(reg, hs, session, cfg)
    assert session.reply_status == 334108
    assert _st(conn, pid)["fights"] == 0


def test_fight_spent_hero_334113(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    heroes, _a = _line(cfg, start=5)
    heroes[5] = _line(cfg)[0][0]                    # one hero of the first fight
    _call(reg, hs, session, (150, 2049), heroes=heroes, angel=ANGELS[1])
    assert session.reply_status == 334113
    _fight(reg, hs, session, cfg, start=5)          # the spent angel
    assert session.reply_status == 334113
    assert _st(conn, pid)["fights"] == 1


def test_fight_unowned_327941(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    heroes, angel = _line(cfg)
    heroes[2] = 999999
    _call(reg, hs, session, (150, 2049), heroes=heroes, angel=angel)
    assert session.reply_status == 327941
    _fight(reg, hs, session, cfg, angel=123456)
    assert session.reply_status == 328457
    assert _st(conn, pid)["fights"] == 0


def test_fight_without_hero_334113(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    _call(reg, hs, session, (150, 2049), heroes=[0] * 6, angel=ANGELS[0])
    assert session.reply_status == 334113
    _call(reg, hs, session, (150, 2049), heroes=_hero_entries(cfg)[:7], angel=ANGELS[0])
    assert session.reply_status == 334113               # more than 6 slots


def test_fight_zero_slots_are_not_duplicates(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    h = _hero_entries(cfg)
    _call(reg, hs, session, (150, 2049), heroes=[h[0], 0, 0, 0, 0, 0], angel=0)
    assert session.reply_status == 0
    assert (_st(conn, pid)["heroes"], _st(conn, pid)["angels"]) == ([h[0]], [])
    _call(reg, hs, session, (150, 2049), heroes=[h[1], 0, h[1], 0, 0, 0], angel=0)
    assert session.reply_status == 334113


def test_fourth_fight_334106(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    for k in range(3):
        _fight(reg, hs, session, cfg, start=5 * k, angel=ANGELS[k])
        assert session.reply_status == 0
    _call(reg, hs, session, (150, 2049), heroes=[_hero_entries(cfg)[15]] + [0] * 5, angel=0)
    assert session.reply_status == 334106
    assert _st(conn, pid)["fights"] == 3


def test_fight_drops_a_previous_pending(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    _fight(reg, hs, session, cfg, start=5, angel=ANGELS[1])
    st = _st(conn, pid)
    assert st["fights"] == 2 and st["pending"]["angel"] == ANGELS[1]


# -- 150_2051 -----------------------------------------------------------------------


def _result(reg, hs, session, cfg, damage=None, start=0):
    heroes, angel = _line(cfg, start)
    fields = {"heroes": heroes, "angel": angel}
    if damage is not None:
        fields["damage"] = damage
    return _call(reg, hs, session, (150, 2051), **fields)


def test_result_banded_prize_100000(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    res = _result(reg, hs, session, cfg, damage=100000)
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(e.category, e.refer, e.amount) for e in res.prizeEntries] == [
        (59, 0, 122), (60, 0, 676)]
    heroes, angel = _line(cfg)
    assert (res.damage, res.all_damage, res.warn) == (100000, 100000, False)
    assert list(res.excludeHeros) == [h for h in heroes if h]
    assert list(res.excludeAngels) == [angel]
    assert not res.HasField("fight")
    p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(p["guild_money"]) == 122
    assert (int(p["nobility_level"]), int(p["nobility_exp"])) == (1, 676 - 300)
    st = _st(conn, pid)
    assert (st["damage"], st["pending"], st["fights"]) == (100000, {}, 1)
    pushes = [(svc, cmd) for svc, cmd, _ in session.outbox]
    assert (5, 2468) in pushes


def test_result_damage_0_pays_nothing(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    res = _result(reg, hs, session, cfg)                    # damage absent
    assert session.reply_status == 0 and res.IsInitialized()
    assert (res.damage, list(res.prizeEntries)) == (0, [])
    p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (int(p["guild_money"]), int(p["nobility_exp"])) == (0, 0)
    assert _st(conn, pid)["pending"] == {}


def test_window_damage_clamped_to_uint32(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid, boss=_window(damage=UINT32 - 5))
    _fight(reg, hs, session, cfg)
    res = _result(reg, hs, session, cfg, damage=100000)
    assert (res.damage, res.all_damage) == (100000, UINT32)
    assert _st(conn, pid)["damage"] == UINT32


def test_battle_prize_above_last_band_pays_last_rate(cfg):
    # floor once over the whole fight (N6): per-band floors would give 56124 / 500485
    assert spardaboss.battle_prize(cfg, UINT32) == [(59, 0, 56125), (60, 0, 500486)]
    assert spardaboss.battle_prize(cfg, 999_999_999) == [(59, 0, 23175), (60, 0, 170989)]
    assert spardaboss.battle_prize(cfg, 999_999_999 + 100_000) == [(59, 0, 23176),
                                                                  (60, 0, 170999)]
    assert spardaboss.battle_prize(cfg, 0) == []
    assert spardaboss.battle_prize(cfg, 100) == []          # 0.135 money, 0.75 merit: zeros omitted


def test_result_without_pending_334102(reg, hs, session, conn, pid, cfg, ranked):
    _seed(conn, pid, boss=_window())
    res = _result(reg, hs, session, cfg, damage=5)
    assert session.reply_status == 334102 and res.IsInitialized()
    _seed(conn, pid)                                         # no window at all
    _result(reg, hs, session, cfg, damage=5)
    assert session.reply_status == 334102


def test_result_after_end_within_grace_applies(reg, hs, session, conn, pid, cfg, clock, ranked):
    _seed(conn, pid)
    clock.t = at(10, 21, 58)
    _fight(reg, hs, session, cfg)
    clock.t = at(10, 22, 5)
    res = _result(reg, hs, session, cfg, damage=100000)
    assert session.reply_status == 0 and res.all_damage == 100000
    assert len(ranked) == 1                                  # open_boss not called again


def test_result_after_grace_334102(reg, hs, session, conn, pid, cfg, clock, ranked):
    _seed(conn, pid)
    clock.t = at(10, 21, 58)
    _fight(reg, hs, session, cfg)
    clock.t = at(10, 22, 11)
    _result(reg, hs, session, cfg, damage=100000)
    assert session.reply_status == 334102
    st = _st(conn, pid)
    assert (st["damage"], st["pending"], st["mailed"]) == (0, {}, 1)


def test_result_mismatched_heroes_uses_pending(reg, hs, session, conn, pid, cfg, ranked, caplog):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    with caplog.at_level("INFO", logger="loa.spardaboss"):
        res = _result(reg, hs, session, cfg, damage=100000, start=5)
    assert session.reply_status == 0
    heroes, _a = _line(cfg)
    assert list(res.excludeHeros) == [h for h in heroes if h]
    assert _st(conn, pid)["heroes"] == [h for h in heroes if h]
    assert "differ" in caplog.text


# -- 150_2043 -----------------------------------------------------------------------


def test_damage_rank_one_row(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window(damage=773113))
    res = _call(reg, hs, session, (150, 2043))
    assert session.reply_status == 0 and res.IsInitialized()
    (r,) = res.rankPlayers
    p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (r.name, r.avatar, r.avatarType, r.level, r.damage) == (
        "stefan", int(p["avatar"]), int(p["avatar_type"]), 75, 773113)


def test_damage_rank_outside_the_window_334103(reg, hs, session, conn, pid, clock, ranked):
    _seed(conn, pid)
    clock.t = at(11, 12)
    _call(reg, hs, session, (150, 2043))
    assert session.reply_status == 334103


# -- 150_2047 -----------------------------------------------------------------------


def test_claim_tier_0_at_600000(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window(damage=600000))
    res = _call(reg, hs, session, (150, 2047))              # the client's empty body
    assert session.reply_status == 0 and res.IsInitialized()
    assert [(e.category, e.refer, e.amount) for e in res.prizeEntries] == [
        (20, 1340200, 2), (2, 0, 20)]
    assert (res.prize_index, res.get_all, list(res.prize_index_list)) == (0, False, [0])
    assert _st(conn, pid)["prize"] == 1
    assert _items(conn, pid, 1340200) == 2


def test_tier_stamina_passes_the_cap(reg, hs, session, conn, pid, cfg, ranked):
    """Owner ruling 08-12-2026 (O-W16-1): a tier's stamina stacks above the cap."""
    assert int(cfg.xp_for_level(75)["max_energy"]) < 200
    conn.execute("UPDATE players SET energy = 200 WHERE id = ?", (pid,))
    _seed(conn, pid, boss=_window(damage=600000))
    _call(reg, hs, session, (150, 2047))
    assert session.reply_status == 0
    p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(p["energy"]) == 220


def test_claim_twice_334105(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window(damage=600000))
    _call(reg, hs, session, (150, 2047))
    _call(reg, hs, session, (150, 2047))
    assert session.reply_status == 334105
    assert _items(conn, pid, 1340200) == 2


def test_claim_unreached_334104(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window(damage=600000))
    _call(reg, hs, session, (150, 2047), prize_index=1)
    assert session.reply_status == 334104
    _call(reg, hs, session, (150, 2047), prize_index=15)
    assert session.reply_status == 334104
    assert _st(conn, pid)["prize"] == 0


def test_claim_without_damage_334102(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window())
    _call(reg, hs, session, (150, 2047))
    assert session.reply_status == 334102


def test_claim_outside_the_window_334103(reg, hs, session, conn, pid, clock, ranked):
    _seed(conn, pid, boss=_window(damage=600000))
    clock.t = at(10, 22, 5)
    _call(reg, hs, session, (150, 2047))
    assert session.reply_status == 334103


def test_get_all_claims_every_reached_tier(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window(damage=1_000_000))
    res = _call(reg, hs, session, (150, 2047), get_all=True)
    assert session.reply_status == 0
    assert list(res.prize_index_list) == [0, 1] and res.get_all is True
    assert [(e.category, e.refer, e.amount) for e in res.prizeEntries] == [
        (20, 1340200, 4), (2, 0, 40)]
    assert _st(conn, pid)["prize"] == 0b11
    assert _items(conn, pid, 1340200) == 4


def test_get_all_with_nothing_334104(reg, hs, session, conn, pid, ranked):
    _seed(conn, pid, boss=_window(damage=1_000_000, prize=0b11))
    _call(reg, hs, session, (150, 2047), get_all=True)
    assert session.reply_status == 334104


# -- transactions (standing rule 9) -------------------------------------------------


def _due_mine(conn, cfg, pid):
    """An own mine that is due at NOW: load mails it and queues mail_arrived."""
    sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, at(8, 6))


def _boom(*a, **k):
    raise RuntimeError("forced")


def test_failed_fight_rolls_back(reg, hs, session, conn, pid, cfg, ranked, monkeypatch):
    _seed(conn, pid, boss=_window())
    _due_mine(conn, cfg, pid)
    before = {t: _dump(conn, t) for t in ("sparda", "mails", "sparda_mines")}
    monkeypatch.setattr(sparda, "save_boss", _boom)
    with pytest.raises(RuntimeError):
        _fight(reg, hs, session, cfg)
    assert {t: _dump(conn, t) for t in before} == before
    assert _st(conn, pid)["fights"] == 0 and session.outbox == []


def test_failed_result_payout_rolls_back(reg, hs, session, conn, pid, cfg, ranked, monkeypatch):
    _seed(conn, pid)
    _fight(reg, hs, session, cfg)
    _due_mine(conn, cfg, pid)
    session.outbox.clear()
    before = {t: _dump(conn, t) for t in ("sparda", "mails", "players")}
    monkeypatch.setattr(item, "grant_prizes", _boom)
    with pytest.raises(RuntimeError):
        _result(reg, hs, session, cfg, damage=100000)
    assert {t: _dump(conn, t) for t in before} == before
    assert _st(conn, pid)["pending"] != {} and session.outbox == []


def test_failed_claim_rolls_back(reg, hs, session, conn, pid, cfg, ranked, monkeypatch):
    _seed(conn, pid, boss=_window(damage=600000))
    _due_mine(conn, cfg, pid)
    before = {t: _dump(conn, t) for t in ("sparda", "mails", "items")}
    monkeypatch.setattr(item, "grant_prizes", _boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (150, 2047))
    assert {t: _dump(conn, t) for t in before} == before
    assert _st(conn, pid)["prize"] == 0 and session.outbox == []
