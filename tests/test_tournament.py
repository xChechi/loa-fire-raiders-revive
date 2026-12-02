"""The tournament core (plan B2 Wave 9 A3): season, state row, ladders, mails."""

import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import bots, mail, tournament
from server.net.registry import Registry

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent


def at(day: int, hour: int, minute: int = 0, month: int = 11) -> int:
    """Local time in the week of Monday 30-11-2026 (days 30, then 1-7 of 12)."""
    if day < 30:
        month = 12
    return int(datetime(2026, month, day, hour, minute).timestamp())


MON, TUE, WED, THU, FRI, SAT, SUN = 30, 1, 2, 3, 4, 5, 6
NEXT_MON = 7
SEASON = "2026-11-30"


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


@pytest.fixture
def pid(conn):
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    conn.commit()
    return p


def _row(conn, pid):
    return conn.execute("SELECT * FROM tournament WHERE player_id = ?", (pid,)).fetchone()


def _set(conn, pid, **cols):
    conn.execute(
        "UPDATE tournament SET " + ", ".join(f"{k} = ?" for k in cols) + " WHERE player_id = ?",
        (*cols.values(), pid),
    )
    conn.commit()


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _ranges(cfg, monkeypatch, **over):
    real = cfg.variable

    def fake(key):
        return over[key] if key in over else real(key)

    monkeypatch.setattr(cfg, "variable", fake)


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", [
    "server.modules.tournament", "server.modules.player", "server.modules.shop",
    "server.__main__",
])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- calendar (O-W9-1) --------------------------------------------------------


def test_season_states_through_one_week(cfg):
    cases = [
        (at(MON, 9, 59), 1, "2026-11-23", at(MON, 10)),
        (at(MON, 10), 3, SEASON, at(THU, 22)),
        (at(THU, 21, 59), 3, SEASON, at(THU, 22)),
        (at(THU, 22), 4, SEASON, at(FRI, 10)),
        (at(FRI, 10), 5, SEASON, at(SUN, 22)),
        (at(SUN, 22), 1, SEASON, at(NEXT_MON, 10)),
    ]
    for now, state, season_id, end in cases:
        s = tournament.season(cfg, now)
        assert (s.state, s.season_id, s.state_end) == (state, season_id, end), now
    s = tournament.season(cfg, at(WED, 12))
    assert (s.start, s.score_end, s.master_start, s.master_end, s.next_start) == (
        at(MON, 10), at(THU, 22), at(FRI, 10), at(SUN, 22), at(NEXT_MON, 10))


def test_season_hours_come_from_the_time_ranges(cfg, monkeypatch):
    _ranges(cfg, monkeypatch, TOUNAMENT_POINT_TIME_RANGE="08:00,20:00",
            TOUNAMENT_MASTER_TIME_RANGE="12:00,23:00")
    assert tournament.season(cfg, at(MON, 7, 59)).state == 1
    assert tournament.season(cfg, at(MON, 8)).state == 3
    assert tournament.season(cfg, at(THU, 20)).state == 4
    assert tournament.season(cfg, at(FRI, 11, 59)).state == 4
    assert tournament.season(cfg, at(FRI, 12)).state == 5
    assert tournament.season(cfg, at(SUN, 22, 30)).state == 5
    assert tournament.season(cfg, at(SUN, 23)).state == 1


def test_missing_time_range_raises(cfg, monkeypatch):
    _ranges(cfg, monkeypatch, TOUNAMENT_POINT_TIME_RANGE=None)
    with pytest.raises(KeyError, match="TOUNAMENT_POINT_TIME_RANGE"):
        tournament.season(cfg, at(TUE, 12))


def test_fight_window_closes_at_night_inside_the_score_match(cfg):
    def is_open(now):
        return tournament.fight_open(cfg, tournament.season(cfg, now), now)

    assert tournament.season(cfg, at(TUE, 23)).state == 3
    assert not is_open(at(TUE, 23))
    assert not is_open(at(TUE, 9, 59))
    assert is_open(at(TUE, 10))
    assert is_open(at(THU, 21, 59))
    assert not is_open(at(THU, 22, 30))     # state 4
    assert is_open(at(SAT, 11))
    assert not is_open(at(SAT, 23))         # state 5, night
    assert not is_open(at(SUN, 23))         # state 1


def test_tz_offset_is_the_login_offset():
    offset = datetime.now().astimezone().utcoffset()
    assert tournament.tz_offset() == int(offset.total_seconds())


# -- state row ----------------------------------------------------------------


def test_load_creates_the_row_and_rolls_counters_at_05(conn, cfg, pid):
    row, out = tournament.load(conn, cfg, pid, at(TUE, 11))
    assert out == {"mails": 0}
    assert (row["season"], row["day"]) == (SEASON, "2026-12-01")
    _set(conn, pid, fight_used=5, buy_count=2, refresh_count=1, master_refresh_count=3)
    row, _ = tournament.load(conn, cfg, pid, at(WED, 4, 59))
    assert (row["fight_used"], row["buy_count"], row["refresh_count"],
            row["master_refresh_count"]) == (5, 2, 1, 3)
    row, _ = tournament.load(conn, cfg, pid, at(WED, 5))
    assert (row["fight_used"], row["buy_count"], row["refresh_count"],
            row["master_refresh_count"], row["day"]) == (0, 0, 0, 0, "2026-12-02")
    assert not conn.in_transaction


def test_new_season_resets_the_season_columns(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(TUE, 11))
    _set(conn, pid, point=50, star=4, treasures="110", enemies='[{"rank": 5}]',
         max_point_rank=900, decided=1, master_rank=0, master_offer="1,2",
         settled=0, defence='[{"heros": [1], "angel": 2}]')
    row, out = tournament.load(conn, cfg, pid, at(NEXT_MON, 10))
    assert out == {"mails": 0}
    assert row["season"] == "2026-12-07"
    assert (row["point"], row["star"], row["treasures"], row["enemies"],
            row["max_point_rank"], row["decided"], row["master_rank"],
            row["master_offer"], row["settled"]) == (0, 0, "000", "", 0, 0, 0, "", 0)
    assert row["defence"] == '[{"heros": [1], "angel": 2}]'


# -- point ladder (O-W9-5) ----------------------------------------------------


def test_bot_points_grow_with_open_hours_only(cfg):
    s = tournament.season(cfg, at(TUE, 12))

    def pts(rank, now):
        return tournament.bot_points(cfg, rank, s, now)

    assert pts(1, at(MON, 10)) == 0
    assert pts(1, at(MON, 22)) == 300
    assert pts(1, at(TUE, 9)) == 300          # the night adds nothing
    assert pts(1, at(TUE, 16)) == 450
    assert pts(1, at(THU, 22)) == 1200
    assert pts(1, at(FRI, 12)) == 1200        # frozen after the score end
    assert pts(2000, at(MON, 22)) == 0        # floor(300 x 1 / 2000)
    assert pts(1000, at(MON, 22)) == 300 * 1001 // 2000


def test_point_rank_counts_bots_above(cfg):
    s = tournament.season(cfg, at(TUE, 12))
    # Mon 22:00: bot r holds floor(300 (2001 - r) / 2000); 994 bots hold > 150.
    assert tournament.point_rank(cfg, 150, s, at(MON, 22)) == 995
    brute = 1 + sum(1 for r in range(1, bots.LADDER + 1)
                    if tournament.bot_points(cfg, r, s, at(MON, 22)) > 150)
    assert brute == 995
    assert tournament.point_rank(cfg, 10**6, s, at(MON, 22)) == 1
    assert tournament.point_rank(cfg, 1, s, at(MON, 10)) == 1


def test_point_rank_is_zero_without_points(cfg):
    s = tournament.season(cfg, at(TUE, 12))
    assert tournament.point_rank(cfg, 0, s, at(TUE, 12)) == 0
    assert tournament.point_rank(cfg, 0, s, at(MON, 10)) == 0


def test_max_point_rank_counts_from_monday_21(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(MON, 20))
    s = tournament.season(cfg, at(MON, 20))
    assert tournament.update_max_point_rank(conn, cfg, pid, 150, s, at(MON, 20, 59)) == 0
    assert _row(conn, pid)["max_point_rank"] == 0
    got = tournament.update_max_point_rank(conn, cfg, pid, 150, s, at(MON, 21))
    assert got == tournament.point_rank(cfg, 150, s, at(MON, 21)) > 0
    assert _row(conn, pid)["max_point_rank"] == got


def test_update_max_point_rank_keeps_the_best_and_never_commits_with_false(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(TUE, 12))
    _set(conn, pid, max_point_rank=500)
    s = tournament.season(cfg, at(TUE, 12))
    assert tournament.update_max_point_rank(conn, cfg, pid, 1, s, at(TUE, 12)) == 500
    assert _row(conn, pid)["max_point_rank"] == 500
    assert tournament.update_max_point_rank(conn, cfg, pid, 10**6, s, at(TUE, 12)) == 1
    assert _row(conn, pid)["max_point_rank"] == 1
    assert conn.in_transaction
    conn.rollback()
    assert _row(conn, pid)["max_point_rank"] == 500


# -- ids ----------------------------------------------------------------------


def test_client_id_round_trips_bot_rank_and_own_id(reg, pid):
    cid = tournament.client_id(reg, 200, bot=True)
    assert (cid.H32, cid.L32) == (1, 2_000_000_200)
    assert tournament.parse_id(cid) == ("bot", 200)
    own = tournament.client_id(reg, pid, bot=False)
    assert (own.H32, own.L32) == (1, pid)
    assert tournament.parse_id(own, pid) == ("self", pid)
    assert tournament.parse_id(own) == ("self", pid)


def test_parse_id_of_another_district_or_unknown_l32_is_none(reg, pid):
    M = reg.message_class("ClientUint64")
    assert tournament.parse_id(M(H32=2, L32=2_000_000_200)) is None
    assert tournament.parse_id(M(H32=1, L32=bots.BOT_OBJ_BASE + bots.LADDER + 1)) is None
    assert tournament.parse_id(M(H32=1, L32=bots.BOT_OBJ_BASE)) is None
    assert tournament.parse_id(M(H32=1, L32=0)) is None
    assert tournament.parse_id(M(H32=1, L32=pid + 1), pid) is None


# -- attempts view (O-W9-2) ---------------------------------------------------


def test_attempts_view_fresh_day(conn, cfg, pid):
    row, _ = tournament.load(conn, cfg, pid, at(TUE, 12))
    view = tournament.attempts(cfg, row, tournament.season(cfg, at(TUE, 12)))
    assert view == {"max_fight_times": 10, "can_fight_times": 10, "max_buy_times": 30,
                    "buy_times": 0, "buy_price": 100, "refresh_price": 100}


def test_attempts_view_after_buys_uses_the_next_tier(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(TUE, 12))
    _set(conn, pid, buy_count=2, fight_used=3, refresh_count=10)
    row, _ = tournament.load(conn, cfg, pid, at(TUE, 12))
    view = tournament.attempts(cfg, row, tournament.season(cfg, at(TUE, 12)))
    # SCORE_BUY "100|2,200|3,...": the third buy costs 200; POINT_REFRESH
    # "100|10,200|20,...": the eleventh refresh costs 200.
    assert view == {"max_fight_times": 12, "can_fight_times": 9, "max_buy_times": 30,
                    "buy_times": 2, "buy_price": 200, "refresh_price": 200}


def test_attempts_view_master_phase_reads_the_master_tiers(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(SAT, 12))
    _set(conn, pid, buy_count=5, master_refresh_count=2, refresh_count=0)
    row, _ = tournament.load(conn, cfg, pid, at(SAT, 12))
    view = tournament.attempts(cfg, row, tournament.season(cfg, at(SAT, 12)))
    # MASTER_BUY "100|2,200|3,400|5,...": the sixth buy costs 400; MASTER_REFRESH
    # "100|2,200|4,...": the third refresh costs 200.
    assert view == {"max_fight_times": 15, "can_fight_times": 15, "max_buy_times": 50,
                    "buy_times": 5, "buy_price": 400, "refresh_price": 200}


# -- qualification (O-W9-6) ---------------------------------------------------


def test_score_end_qualifies_top_300_and_mails_100390_once(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(THU, 12))
    _set(conn, pid, point=5000)
    row, out = tournament.load(conn, cfg, pid, at(THU, 22, 5))
    assert out == {"mails": 1}
    assert (row["decided"], row["master_rank"], row["max_point_rank"]) == (1, 1, 1)
    assert row["coins_at"] == at(FRI, 10)
    assert len(_mails(conn, pid, tournament.MAIL_QUALIFIED)) == 1
    _, out = tournament.load(conn, cfg, pid, at(FRI, 11))
    assert out == {"mails": 0}
    assert len(_mails(conn, pid)) == 1


def test_score_end_outside_300_does_not_qualify(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(THU, 12))
    _set(conn, pid, point=10)
    row, out = tournament.load(conn, cfg, pid, at(THU, 22, 5))
    assert out == {"mails": 0}
    assert (row["decided"], row["master_rank"]) == (1, 0)
    assert _mails(conn, pid) == []


# -- master coins and settlement (O-W9-6) -------------------------------------


def test_hour_ticks_every_600_s_inside_10_to_22_fri_to_sun(cfg):
    s = tournament.season(cfg, at(SAT, 12))

    def ticks(a, b):
        return tournament.hour_ticks(cfg, a, b, s)

    assert ticks(at(FRI, 10), at(FRI, 11)) == 6
    assert ticks(at(FRI, 9), at(FRI, 10, 10)) == 1
    assert ticks(at(FRI, 21, 50), at(SAT, 10, 20)) == 3
    assert ticks(at(TUE, 10), at(THU, 22)) == 0
    assert ticks(at(THU, 12), at(NEXT_MON, 12)) == 3 * 72


def test_hour_value_by_bracket(cfg):
    got = {r: tournament.hour_value(cfg, r) for r in (0, 1, 2, 3, 4, 5, 6, 20, 21, 300, 301)}
    assert got == {0: 0, 1: 70, 2: 60, 3: 50, 4: 35, 5: 35, 6: 30, 20: 25, 21: 20,
                   300: 8, 301: 0}


def test_accrue_credits_category_73_moves_coins_at_and_returns_the_amount(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(FRI, 10))
    _set(conn, pid, decided=1, master_rank=4, coins_at=at(FRI, 10))
    row = _row(conn, pid)
    s = tournament.season(cfg, at(FRI, 11))
    assert tournament.accrue(conn, cfg, row, at(FRI, 11), s, commit=False) == 6 * 35
    money = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?", (pid,)).fetchone()
    assert money[0] == 210
    assert _row(conn, pid)["coins_at"] == at(FRI, 11)
    conn.rollback()
    assert _row(conn, pid)["coins_at"] == at(FRI, 10)
    money = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?", (pid,)).fetchone()
    assert money[0] == 0


def _settle(conn, cfg, pid, rank):
    tournament.load(conn, cfg, pid, at(SUN, 12))
    _set(conn, pid, decided=1, master_rank=rank, coins_at=at(SUN, 21))
    row, out = tournament.load(conn, cfg, pid, at(SUN, 22, 5))
    mails = _mails(conn, pid, tournament.MAIL_SETTLED)
    return row, out, mails


def _set_of(mail_row):
    return sorted(tuple(t) for t in json.loads(mail_row["attachments"]))


def test_master_end_settles_mail_100370_once_with_drop_and_leftover(conn, cfg, pid):
    row, out, mails = _settle(conn, cfg, pid, 15)
    assert out == {"mails": 1}
    assert len(mails) == 1
    assert mails[0]["body"] == "15|150"     # 6 ticks x 25 (ranks 11-20)
    assert _set_of(mails[0]) == sorted([(73, 0, 12000), (20, 1600, 300), (20, 1700, 300),
                                        (86, 0, 1300)])
    assert row["settled"] == 1
    money = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?", (pid,)).fetchone()
    assert money[0] == 150
    _, out = tournament.load(conn, cfg, pid, at(SUN, 23))
    assert out == {"mails": 0}
    assert len(_mails(conn, pid, tournament.MAIL_SETTLED)) == 1


def test_rank_1_settlement_drop_is_the_full_2500000_set(conn, cfg, pid):
    _, _, mails = _settle(conn, cfg, pid, 1)
    assert _set_of(mails[0]) == sorted([(20, 1400310, 1), (20, 1410310, 1), (73, 0, 32000),
                                        (20, 1600, 800), (20, 1700, 800), (86, 0, 5000)])


def test_low_bracket_settlement_drop_is_the_full_2509000_set(conn, cfg, pid):
    _, _, mails = _settle(conn, cfg, pid, 300)
    assert _set_of(mails[0]) == sorted([(73, 0, 4000), (20, 1600, 100), (20, 1700, 100),
                                        (86, 0, 900)])
    assert mails[0]["body"] == "300|48"     # 6 ticks x 8


def test_catch_up_decides_and_settles_an_old_season_before_the_reset(conn, cfg, pid):
    tournament.load(conn, cfg, pid, at(TUE, 12))
    _set(conn, pid, point=5000)
    row, out = tournament.load(conn, cfg, pid, at(NEXT_MON, 10, 30))
    assert out == {"mails": 2}
    q = _mails(conn, pid, tournament.MAIL_QUALIFIED)
    m = _mails(conn, pid, tournament.MAIL_SETTLED)
    assert len(q) == 1 and len(m) == 1
    assert m[0]["body"] == f"1|{3 * 72 * 70}"
    assert (20, 1400310, 1) in _set_of(m[0])
    money = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?", (pid,)).fetchone()
    assert money[0] == 3 * 72 * 70
    assert row["season"] == "2026-12-07"
    assert (row["point"], row["master_rank"], row["decided"], row["settled"]) == (0, 0, 0, 0)


def test_failed_settlement_rolls_back(conn, cfg, pid, monkeypatch):
    tournament.load(conn, cfg, pid, at(SUN, 12))
    _set(conn, pid, decided=1, master_rank=15, coins_at=at(SUN, 21))
    before = dict(_row(conn, pid))

    def boom(*a, **kw):
        raise RuntimeError("mail down")

    monkeypatch.setattr(mail, "deliver", boom)
    with pytest.raises(RuntimeError):
        tournament.load(conn, cfg, pid, at(SUN, 22, 5))
    assert dict(_row(conn, pid)) == before
    assert _mails(conn, pid) == []
    money = conn.execute("SELECT cross_rise_money FROM players WHERE id = ?", (pid,)).fetchone()
    assert money[0] == 0


# -- master opponents (O-W9-6) ------------------------------------------------


def test_master_enemy_ranks_above_the_player():
    assert tournament.master_enemy_ranks(100) == [95, 90, 80, 70]
    assert tournament.master_enemy_ranks(2) == [1]
    assert tournament.master_enemy_ranks(1) == []
    assert tournament.master_enemy_ranks(0) == []


def test_master_refresh_draws_inside_the_floor():
    for seed in range(20):
        got = tournament.master_refresh_ranks(100, random.Random(seed))
        assert len(got) == 4 and len(set(got)) == 4
        assert all(70 <= r <= 99 for r in got)
    assert tournament.master_refresh_ranks(2, random.Random(1)) == [1]
    assert tournament.master_refresh_ranks(1, random.Random(1)) == []
