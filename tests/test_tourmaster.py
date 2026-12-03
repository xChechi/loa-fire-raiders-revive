"""The tournament master ladder and the shared panels (plan B2 Wave 9 B2):
151_2029, 151_2035, 151_2011, 151_2017, 151_2021 and roll_season."""

import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, notify, tourmaster, tournament
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
ANGELS = (500000, 600000, 700000)


def at(day: int, hour: int, minute: int = 0) -> int:
    """Local time in the week of Monday 30-11-2026 (days 30, then 1-7 of 12)."""
    month = 11 if day >= 30 else 12
    return int(datetime(2026, month, day, hour, minute).timestamp())


MON, TUE, WED, THU, FRI, SAT, SUN = 30, 1, 2, 3, 4, 5, 6
NEXT_MON = 7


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


def _hero_entries(cfg, n=15):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def pid(conn, cfg):
    """The level-75 player with 15 heroes, three angels and 10000 diamonds."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3, diamond = 10000,"
                 " avatar = 7, avatar_type = 2 WHERE id = ?", (p,))
    for entry in _hero_entries(cfg):
        quality = int(cfg.hero_qualities(entry)[0]["quality"])
        grant_hero(conn, p, entry, quality, star=1, level=75)
    for a in ANGELS:
        grant_angel(conn, p, a, level=1, star=1)
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(at(SAT, 12))


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return tourmaster.handlers(reg, settings, conn, cfg, rng=random.Random(7), clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


def _row(conn, pid):
    return conn.execute("SELECT * FROM tournament WHERE player_id = ?", (pid,)).fetchone()


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _set(conn, pid, **cols):
    conn.execute(
        "UPDATE tournament SET " + ", ".join(f"{k} = ?" for k in cols) + " WHERE player_id = ?",
        (*cols.values(), pid),
    )
    conn.commit()


def _prime(conn, cfg, pid, now, **cols):
    """The state row at `now`, loaded once (so the season's own decisions ran),
    then set."""
    tournament.load(conn, cfg, pid, now)
    if cols:
        _set(conn, pid, **cols)


def _call(reg, hs, session, key, **fields):
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


REQ = {
    (151, 2029): "TounamentMasterMainReq",
    (151, 2035): "TounamentMasterRefreshReq",
    (151, 2011): "TounamentBuyChallengeNumReq",
    (151, 2017): "TounamentPlayerInfoReq",
    (151, 2021): "TounamentSetDefenseBattleReq",
}


def _pushes(session, fields_of=None):
    """The 5_2008 player pushes as {field: value}."""
    out = []
    for svc, cmd, msg in session.outbox:
        if (svc, cmd) == (5, 2008) and msg.ident == notify.IDENT_PLAYER:
            names = [n for n in notify.PLAYER_FIELDS
                     if msg.flags & notify.flags_for([n])]
            out.append(dict(zip(names, (int(x) for x in msg.data))))
    return out


def _mail_pushes(session):
    return [m for s, c, m in session.outbox if (s, c) == (5, 2008) and m.ident == notify.IDENT_MAIL]


def _info(reg, hs, session, cid):
    return hs[(151, 2017)](session, reg.message_class("TounamentPlayerInfoReq")(player_id=cid))


def _bot_id(reg, rank):
    return tournament.client_id(reg, rank, bot=True)


def _teams(cfg):
    entries = _hero_entries(cfg)
    return [{"heros": entries[k * 5:k * 5 + 5] + [0], "angel": ANGELS[k]} for k in range(3)]


def _units(teams):
    out = []
    for t in teams:
        out += [t["angel"]] + list(t["heros"])
    return out


# -- setup ----------------------------------------------------------------------


def test_modules_import_in_a_fresh_interpreter():
    code = ("import sys, server.modules.tourmaster; "
            "bad = [m for m in ('server.modules.login', 'server.modules.arena', "
            "'server.modules.toparena') if m in sys.modules]; "
            "assert not bad, bad")
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_register_the_five_ids(hs):
    assert set(hs) == set(REQ)


# -- 151_2029 master main ----------------------------------------------------------


def test_master_main_qualified(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, coins_at=at(SAT, 12))
    res = _call(reg, hs, session, (151, 2029))
    assert session.reply_status == 0
    assert res.rank == 120
    assert [e.rank for e in res.enemys] == [114, 108, 96, 84]
    assert all(e.id.L32 == bots.BOT_OBJ_BASE + e.rank and e.id.H32 == 1 for e in res.enemys)
    assert res.end_time == at(SUN, 22)
    assert res.refresh_diamond == 100
    assert (res.max_fight_times, res.can_fight_times, res.max_buy_times, res.buy_times) == (
        10, 10, 50, 0)
    assert res.hour_award == 0
    # the default four are stored so the fight's offer check sees what was shown
    assert _row(conn, pid)["master_offer"] == "114,108,96,84"
    assert not conn.in_transaction


def test_master_main_keeps_a_stored_offer(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, master_offer="110,100,90",
           coins_at=at(SAT, 12))
    res = _call(reg, hs, session, (151, 2029))
    assert [e.rank for e in res.enemys] == [110, 100, 90]


def test_master_main_not_qualified_rank_0(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12))
    res = _call(reg, hs, session, (151, 2029))
    assert session.reply_status == 0
    assert res.rank == 0
    assert len(res.enemys) == 0
    assert res.hour_award == 0
    assert _row(conn, pid)["master_offer"] == ""


def test_master_main_sends_now_and_the_zone_offset(reg, cfg, conn, pid, hs, session, clock):
    _prime(conn, cfg, pid, at(SAT, 12))
    clock.t = at(SAT, 12, 7)
    res = _call(reg, hs, session, (151, 2029))
    assert res.timestamp == at(SAT, 12, 7)
    assert res.time_zone_offset == tournament.tz_offset()
    assert res.HasField("time_zone_offset") and res.HasField("timestamp")


def test_master_main_credits_hour_award_and_pushes_cross_rise_money(
        reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, coins_at=at(SAT, 11))
    res = _call(reg, hs, session, (151, 2029))
    # six 600 s ticks from 11:00 to 12:00 at rank 120 ("12|200" bracket)
    assert res.hour_award == 72
    assert int(_player(conn, pid)["cross_rise_money"]) == 72
    assert int(_row(conn, pid)["coins_at"]) == at(SAT, 12)
    assert _pushes(session) == [{"cross_rise_money": 72}]
    # a second read in the same minute pays nothing and pushes nothing
    session.outbox.clear()
    res = _call(reg, hs, session, (151, 2029))
    assert res.hour_award == 0
    assert _pushes(session) == []


def test_master_main_in_score_state_refused_338056(reg, cfg, conn, pid, hs, session, clock):
    clock.t = at(TUE, 12)
    _call(reg, hs, session, (151, 2029))
    assert session.reply_status == 338056
    session.reply_status = 0
    clock.t = at(FRI, 9)
    _call(reg, hs, session, (151, 2029))
    assert session.reply_status == 338057
    assert not conn.in_transaction


def test_master_main_off_season_ends_at_the_next_start_and_mails_the_settlement(
        reg, cfg, conn, pid, hs, session, clock):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, coins_at=at(SAT, 12))
    clock.t = at(SUN, 23)
    res = _call(reg, hs, session, (151, 2029))
    assert session.reply_status == 0
    assert res.end_time == at(NEXT_MON, 10)
    assert res.rank == 120
    assert res.hour_award == 0          # the leftover went with mail 100370
    assert len(_mail_pushes(session)) == 1
    assert _row(conn, pid)["settled"] == 1


def test_master_main_below_level_75_refused_327957(reg, conn, pid, hs, session):
    conn.execute("UPDATE players SET level = 74 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (151, 2029))
    assert session.reply_status == 327957
    assert _row(conn, pid) is None


# -- 151_2035 master refresh -------------------------------------------------------


def test_master_refresh_charges_the_tier(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, coins_at=at(SAT, 12))
    res = _call(reg, hs, session, (151, 2035))
    assert session.reply_status == 0
    ranks = [e.rank for e in res.enemys]
    assert len(ranks) == 4 and len(set(ranks)) == 4
    assert all(84 <= r <= 119 for r in ranks)
    row = _row(conn, pid)
    assert row["master_offer"] == ",".join(str(r) for r in ranks)
    assert row["master_refresh_count"] == 1
    assert int(_player(conn, pid)["diamond"]) == 9900
    assert _pushes(session) == [{"diamond": 9900}]
    assert res.refresh_diamond == 100      # "100|2,...": the second still 100
    res = _call(reg, hs, session, (151, 2035))
    assert res.refresh_diamond == 200
    assert int(_player(conn, pid)["diamond"]) == 9800
    assert not conn.in_transaction


def test_master_refresh_not_qualified_refused_338048(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12))
    _call(reg, hs, session, (151, 2035))
    assert session.reply_status == 338048
    assert int(_player(conn, pid)["diamond"]) == 10000


def test_master_refresh_off_season_refused_338059(reg, cfg, conn, pid, hs, session, clock):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120)
    clock.t = at(SUN, 23)
    _call(reg, hs, session, (151, 2035))
    assert session.reply_status == 338059
    clock.t = at(TUE, 12)
    session.reply_status = 0
    _call(reg, hs, session, (151, 2035))
    assert session.reply_status == 338056


def test_master_refresh_short_refused_327938(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120)
    conn.execute("UPDATE players SET diamond = 99 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (151, 2035))
    assert session.reply_status == 327938
    assert _row(conn, pid)["master_refresh_count"] == 0
    assert _pushes(session) == []


def test_master_refresh_at_rank_1_refused_335093(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=1)
    _call(reg, hs, session, (151, 2035))
    assert session.reply_status == 335093
    assert int(_player(conn, pid)["diamond"]) == 10000


# -- 151_2011 buy attempts ---------------------------------------------------------


def test_buy_score_attempt_by_tier(reg, cfg, conn, pid, hs, session, clock):
    clock.t = at(TUE, 12)
    got = [_call(reg, hs, session, (151, 2011)) for _ in range(3)]
    assert session.reply_status == 0
    assert [(r.buy_times, r.max_buy_times) for r in got] == [(1, 30), (2, 30), (3, 30)]
    # SCORE_BUY "100|2,200|3,...": 100 + 100 + 200
    assert int(_player(conn, pid)["diamond"]) == 9600
    assert _row(conn, pid)["buy_count"] == 3
    assert _pushes(session) == [{"diamond": 9900}, {"diamond": 9800}, {"diamond": 9600}]


def test_buy_master_attempt_by_tier(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), buy_count=5)
    res = _call(reg, hs, session, (151, 2011))
    # MASTER_BUY "100|2,200|3,400|5,...": the sixth costs 400
    assert (res.buy_times, res.max_buy_times) == (6, 50)
    assert int(_player(conn, pid)["diamond"]) == 9600


def test_buy_past_the_cap_refused_331015(reg, cfg, conn, pid, hs, session, clock):
    clock.t = at(TUE, 12)
    _prime(conn, cfg, pid, at(TUE, 12), buy_count=30)
    _call(reg, hs, session, (151, 2011))
    assert session.reply_status == 331015
    assert int(_player(conn, pid)["diamond"]) == 10000


def test_buy_short_refused_327938(reg, cfg, conn, pid, hs, session):
    conn.execute("UPDATE players SET diamond = 50 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (151, 2011))
    assert session.reply_status == 327938
    assert _row(conn, pid)["buy_count"] == 0
    assert _pushes(session) == []


def test_buy_in_score_over_refused_338057(reg, cfg, conn, pid, hs, session, clock):
    clock.t = at(FRI, 9)                            # state 4, score match over
    res = _call(reg, hs, session, (151, 2011))
    assert session.reply_status == 338057
    assert (res.buy_times, res.max_buy_times) == (0, 0)
    assert int(_player(conn, pid)["diamond"]) == 10000
    assert _row(conn, pid)["buy_count"] == 0
    assert _pushes(session) == []
    assert not conn.in_transaction


def test_buy_off_season_refused_338054(reg, cfg, conn, pid, hs, session, clock):
    clock.t = at(SUN, 23)                           # state 1, off season
    res = _call(reg, hs, session, (151, 2011))
    assert session.reply_status == 338054
    assert (res.buy_times, res.max_buy_times) == (0, 0)
    assert int(_player(conn, pid)["diamond"]) == 10000
    assert _row(conn, pid)["buy_count"] == 0
    assert _pushes(session) == []
    assert not conn.in_transaction


# -- 151_2017 player info ------------------------------------------------------------


def _bot_teams(reg, cfg, conn, pid, rank):
    return [tournament.simple_team(reg, b)
            for b in tournament.bot_teams(reg, cfg, conn, pid, rank, {})]


def test_player_info_of_a_point_enemy_has_rank_0_and_skip_price(
        reg, cfg, conn, pid, hs, session, clock):
    clock.t = at(TUE, 12)
    enemies = [{"rank": 1500, "star": 1, "win": 0}, {"rank": 900, "star": 2, "win": 0},
               {"rank": 200, "star": 3, "win": 0}]
    _prime(conn, cfg, pid, at(TUE, 12), enemies=json.dumps(enemies), fight_used=3)
    res = _info(reg, hs, session, _bot_id(reg, 900))
    assert session.reply_status == 0
    lead = bots.bot(reg, cfg, conn, pid, 900)
    assert (res.player_name, res.level, res.district_name) == (lead.nickname, lead.level, "")
    assert res.rank == 0
    assert res.skip_diamond == 1000          # TOUNAMENT_SCORE_SKIP_CHALLENGE_STAR2
    assert list(res.teams) == _bot_teams(reg, cfg, conn, pid, 900)
    assert (res.rest_fight_num, res.total_fight_num, res.max_buy_times, res.buy_times) == (
        7, 10, 30, 0)
    assert _info(reg, hs, session, _bot_id(reg, 200)).skip_diamond == 2000
    assert _info(reg, hs, session, _bot_id(reg, 1500)).skip_diamond == 500


def test_player_info_of_a_master_enemy_has_its_rank(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, master_offer="114,108,96,84")
    res = _info(reg, hs, session, _bot_id(reg, 114))
    assert session.reply_status == 0
    assert res.rank == 114
    assert list(res.teams) == _bot_teams(reg, cfg, conn, pid, 114)
    assert (res.max_buy_times, res.total_fight_num) == (50, 10)


def test_player_info_of_a_board_bot_has_its_teams(reg, cfg, conn, pid, hs, session, clock):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, master_offer="114,108,96,84")
    res = _info(reg, hs, session, _bot_id(reg, 5))
    assert session.reply_status == 0
    assert list(res.teams) == _bot_teams(reg, cfg, conn, pid, 5)
    assert res.rank == 5
    clock.t = at(TUE, 12)
    res = _info(reg, hs, session, _bot_id(reg, 300))
    assert session.reply_status == 0
    assert list(res.teams) == _bot_teams(reg, cfg, conn, pid, 300)


def test_player_info_of_self_shows_the_defence(reg, cfg, conn, pid, hs, session):
    teams = _teams(cfg)
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, defence=json.dumps(teams))
    res = _info(reg, hs, session, tournament.client_id(reg, pid, bot=False))
    assert session.reply_status == 0
    p = _player(conn, pid)
    assert (res.player_name, res.level) == (p["nickname"], 75)
    assert res.rank == 120
    assert list(res.teams) == [tournament.own_simple_team(reg, cfg, conn, pid, t) for t in teams]
    assert [t.angel.angelEntry for t in res.teams] == list(ANGELS)


def test_player_info_of_self_falls_back_on_the_ancient_arena_lineups(
        reg, cfg, conn, pid, hs, session):
    teams = _teams(cfg)[::-1]
    conn.execute("INSERT INTO top_arena (player_id, lineups) VALUES (?, ?)",
                 (pid, json.dumps(teams)))
    conn.commit()
    _prime(conn, cfg, pid, at(SAT, 12))
    res = _info(reg, hs, session, tournament.client_id(reg, pid, bot=False))
    assert list(res.teams) == [tournament.own_simple_team(reg, cfg, conn, pid, t) for t in teams]
    assert [t.angel.angelEntry for t in res.teams] == list(ANGELS[::-1])


def test_player_info_of_self_without_any_lineup_sends_three_empty_teams(
        reg, cfg, conn, pid, hs, session):
    res = _info(reg, hs, session, tournament.client_id(reg, pid, bot=False))
    assert session.reply_status == 0
    assert len(res.teams) == 3
    for t in res.teams:
        assert len(t.heroes) == 0
        assert t.HasField("angel") and t.angel.angelEntry == 0


def test_player_info_every_branch_fills_player_id_avatar_and_avatar_type(
        reg, cfg, conn, pid, hs, session, clock):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, master_offer="114,108,96,84")
    cases = [(tournament.client_id(reg, pid, bot=False), (pid, 7, 2)),
             (_bot_id(reg, 114), None), (_bot_id(reg, 5), None)]
    clock.t = at(TUE, 12)
    _set(conn, pid, enemies=json.dumps([{"rank": 900, "star": 2, "win": 0}]))
    for when, cid, want in [(at(SAT, 12),) + c for c in cases] + [
            (at(TUE, 12), _bot_id(reg, 900), None)]:
        clock.t = when
        res = _info(reg, hs, session, cid)
        assert session.reply_status == 0, cid
        assert res.HasField("player_id") and res.HasField("avatar") and res.HasField("avatar_type")
        assert (res.player_id.H32, res.player_id.L32) == (1, cid.L32)
        if want is None:
            lead = bots.bot(reg, cfg, conn, pid, cid.L32 - bots.BOT_OBJ_BASE)
            want = (cid.L32, lead.avatar, lead.avatar_type)
        assert (res.player_id.L32, res.avatar, res.avatar_type) == want


def test_player_info_unknown_id_refused_335093(reg, cfg, conn, pid, hs, session):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, master_offer="114,108,96,84")
    M = reg.message_class("ClientUint64")
    for cid in [M(H32=2, L32=bots.BOT_OBJ_BASE + 114),      # another district
                M(H32=1, L32=pid + 1),                       # another player
                _bot_id(reg, 1500)]:                         # no role in the master phase
        session.reply_status = 0
        _info(reg, hs, session, cid)
        assert session.reply_status == 335093, cid
    assert not conn.in_transaction


# -- 151_2021 defence ----------------------------------------------------------------


def test_defence_save_stores_21_units(reg, cfg, conn, pid, hs, session):
    teams = _teams(cfg)
    res = _call(reg, hs, session, (151, 2021), units=_units(teams))
    assert session.reply_status == 0
    assert res.ListFields() == []
    assert json.loads(_row(conn, pid)["defence"]) == teams
    assert not conn.in_transaction


def test_defence_bad_lineup_refused_338030(reg, cfg, conn, pid, hs, session):
    teams = _teams(cfg)
    _call(reg, hs, session, (151, 2021), units=_units(teams)[:20])
    assert session.reply_status == 338030
    session.reply_status = 0
    _call(reg, hs, session, (151, 2021), units=_units(teams) + [0])
    assert session.reply_status == 338030
    twice = json.loads(json.dumps(teams))
    twice[1]["heros"][0] = twice[0]["heros"][0]
    session.reply_status = 0
    _call(reg, hs, session, (151, 2021), units=_units(twice))
    assert session.reply_status == 338030
    no_angel = json.loads(json.dumps(teams))
    no_angel[2]["angel"] = 0
    session.reply_status = 0
    _call(reg, hs, session, (151, 2021), units=_units(no_angel))
    assert session.reply_status == 338030
    assert _row(conn, pid)["defence"] == ""


def test_defence_unowned_hero_refused_327941(reg, cfg, conn, pid, hs, session):
    teams = _teams(cfg)
    teams[0]["heros"][5] = int(cfg.stock_heroes()[20]["entry"])
    _call(reg, hs, session, (151, 2021), units=_units(teams))
    assert session.reply_status == 327941


# -- season roll -----------------------------------------------------------------------


def test_roll_season_without_row_is_a_no_op(cfg, conn, pid):
    assert tourmaster.roll_season(conn, cfg, pid, at(THU, 22, 5)) == 0
    assert _row(conn, pid) is None


def test_roll_season_mails_the_qualification_once(cfg, conn, pid):
    _prime(conn, cfg, pid, at(THU, 12), point=5000)
    assert tourmaster.roll_season(conn, cfg, pid, at(THU, 22, 5)) == 1
    assert tourmaster.roll_season(conn, cfg, pid, at(THU, 22, 6)) == 0
    assert _row(conn, pid)["master_rank"] == 1
    n = conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ? AND entry = ?",
                     (pid, tournament.MAIL_QUALIFIED)).fetchone()[0]
    assert n == 1
    assert not conn.in_transaction


# -- transactions (standing rule 9) ----------------------------------------------------


def _boom(*_a, **_k):
    raise RuntimeError("forced")


def test_failed_buy_rolls_back(reg, cfg, conn, pid, hs, session, monkeypatch):
    real, calls = tournament.attempts, []

    def second_raises(*a, **k):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("forced")
        return real(*a, **k)

    _prime(conn, cfg, pid, at(SAT, 12))
    monkeypatch.setattr(tournament, "attempts", second_raises)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (151, 2011))
    assert len(calls) == 2
    assert int(_player(conn, pid)["diamond"]) == 10000
    assert _row(conn, pid)["buy_count"] == 0
    assert session.outbox == []
    assert not conn.in_transaction


def test_failed_master_main_rolls_back_the_hour_credit(
        reg, cfg, conn, pid, hs, session, monkeypatch):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, coins_at=at(SAT, 11))
    monkeypatch.setattr(tournament, "master_enemy_info", _boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (151, 2029))
    assert int(_player(conn, pid)["cross_rise_money"]) == 0
    row = _row(conn, pid)
    assert int(row["coins_at"]) == at(SAT, 11)
    assert row["master_offer"] == ""
    assert session.outbox == []
    assert not conn.in_transaction


def test_failed_master_refresh_rolls_back(reg, cfg, conn, pid, hs, session, monkeypatch):
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, master_offer="114,108,96,84")
    monkeypatch.setattr(tournament, "master_enemy_info", _boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (151, 2035))
    assert int(_player(conn, pid)["diamond"]) == 10000
    row = _row(conn, pid)
    assert (row["master_refresh_count"], row["master_offer"]) == (0, "114,108,96,84")
    assert session.outbox == []
    assert not conn.in_transaction


def test_failed_defence_save_rolls_back(reg, cfg, conn, pid, hs, session, monkeypatch):
    old = json.dumps(_teams(cfg)[::-1])
    _prime(conn, cfg, pid, at(SAT, 12), defence=old)

    class Log:
        def info(self, *a, **k):
            raise RuntimeError("forced")

        def warning(self, *a, **k):
            pass

    monkeypatch.setattr(tourmaster, "log", Log())
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (151, 2021), units=_units(_teams(cfg)))
    assert _row(conn, pid)["defence"] == old
    assert session.outbox == []
    assert not conn.in_transaction


def test_failed_load_mail_push_is_trimmed(reg, cfg, conn, pid, hs, session, clock, monkeypatch):
    """A load that mails (the settlement) and a later failure: the mail and
    its push are both gone."""
    _prime(conn, cfg, pid, at(SAT, 12), master_rank=120, coins_at=at(SAT, 12))
    clock.t = at(SUN, 23)
    monkeypatch.setattr(tournament, "master_enemy_info", _boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (151, 2029))
    assert _row(conn, pid)["settled"] == 0
    assert conn.execute("SELECT COUNT(*) FROM mails WHERE player_id = ?",
                        (pid,)).fetchone()[0] == 0
    assert session.outbox == []
