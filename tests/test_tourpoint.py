"""The tournament point match (plan B2 Wave 9 B1): 151_2001, 2041, 2003, 2005,
2009, 2013 and 2015 (the score fight and the master fight)."""

import json
import random
import subprocess
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, fightreport, notify, tournament, tourpoint
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
ANGELS = (500000, 600000, 700000)


def at(day: int, hour: int, minute: int = 0) -> int:
    """Local time in the week of Monday 30-11-2026 (30-11, then 1-7 of 12)."""
    month = 11 if day == 30 else 12
    return int(datetime(2026, month, day, hour, minute).timestamp())


MON, TUE, WED, THU, FRI, SAT, SUN = 30, 1, 2, 3, 4, 5, 6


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


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


def _heroes(cfg, n=15):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


class World:
    def __init__(self, conn, pid, h, session, clock):
        self.conn, self.pid, self.h, self.session, self.clock = conn, pid, h, session, clock


@pytest.fixture
def world(settings, cfg, reg):
    """A player with 15 level-75 heroes and three angels, at Tuesday 12:00."""
    made = []

    def make(level=75, diamond=100000, now=at(TUE, 12)):
        conn = connect(settings.db_path)
        made.append(conn)
        pid = create_player(conn, "stefan", "stefan", guide_id=0, diamond=diamond)
        conn.execute("UPDATE players SET level = ?, arena_seed = 3 WHERE id = ?", (level, pid))
        conn.commit()
        for entry in _heroes(cfg):
            quality = int(cfg.hero_qualities(entry)[0]["quality"])
            grant_hero(conn, pid, entry, quality, star=1, level=75)
        for a in ANGELS:
            grant_angel(conn, pid, a, level=1, star=1)
        clock = Clock(now)
        h = tourpoint.handlers(reg, settings, conn, cfg, rng=random.Random(5), clock=clock)
        session = Session(writer=None, peer="t", bound_port=0)
        session.player_id = pid
        return World(conn, pid, h, session, clock)

    yield make
    for c in made:
        c.close()


@pytest.fixture
def pushes(monkeypatch):
    """Every ident-1 field set pushed through notify.player_changed."""
    seen: list[dict] = []
    real = notify.player_changed

    def record(registry, session, fields):
        seen.append(dict(fields))
        real(registry, session, fields)

    monkeypatch.setattr(notify, "player_changed", record)
    return seen


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _call(w, reg, key, name, **kw):
    return w.h[key](w.session, _req(reg, name, **kw))


def _main(w, reg):
    return _call(w, reg, (151, 2003), "TounamentPointMainReq")


def _trow(w):
    return w.conn.execute("SELECT * FROM tournament WHERE player_id = ?", (w.pid,)).fetchone()


def _prow(w):
    return w.conn.execute("SELECT * FROM players WHERE id = ?", (w.pid,)).fetchone()


def _set(w, **cols):
    w.conn.execute(
        "UPDATE tournament SET " + ", ".join(f"{k} = ?" for k in cols) + " WHERE player_id = ?",
        (*cols.values(), w.pid),
    )
    w.conn.commit()


def _enemies(w):
    return json.loads(_trow(w)["enemies"])


def _bot_id(reg, rank):
    return tournament.client_id(reg, rank, bot=True)


def _status(w):
    s = w.session.reply_status
    w.session.reply_status = 0
    return s


def _lineups(cfg, per_team=5):
    entries = _heroes(cfg)
    return [{"heros": entries[k * 5:k * 5 + per_team] + [0] * (6 - per_team),
             "angel": ANGELS[k]} for k in range(3)]


def _fight_req(reg, cfg, rank, lineups=None, defender_rank=None):
    req = reg.message_class("TounamentFightReq")()
    req.defender_id.CopyFrom(_bot_id(reg, rank))
    for lu in lineups or _lineups(cfg):
        t = req.attacker_teams.add()
        for pos, e in enumerate(lu["heros"], start=1):
            t.heroes.add(entry=e, level=72 if e else 0, star=1, quality=1,
                         fightAbility=1000 if e else 0, position=pos)
        t.angel.angelEntry, t.angel.level, t.angel.star, t.angel.fightAbility = (
            lu["angel"], 1, 1, 0)
    if defender_rank is not None:
        req.defender_rank = defender_rank
    return req


def _fight(w, req):
    return w.h[(151, 2015)](w.session, req)


@pytest.fixture
def bot_power(monkeypatch):
    """Set the three bot teams' power: 1 makes the player win, 10**9 lose."""
    box = {"power": 1}
    real = tournament.bot_teams

    def patched(registry, cfg, conn, pid, rank, cache):
        return [replace(b, power=box["power"]) for b in real(registry, cfg, conn, pid, rank, cache)]

    monkeypatch.setattr(tournament, "bot_teams", patched)
    return box


# -- imports and the season ---------------------------------------------------


def test_modules_import_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.tourpoint"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_tourpoint_does_not_import_login_arena_or_toparena():
    """Standing rule 14: no tour* module imports login, arena or toparena."""
    import ast
    tree = ast.parse((ROOT / "server" / "modules" / "tourpoint.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.rsplit(".", 1)[-1] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {(node.module or "").rsplit(".", 1)[-1]} | {a.name for a in node.names}
    assert not names & {"login", "arena", "toparena"}, names


def test_queue_answers_the_season_state(reg, world):
    w = world()
    res = _call(w, reg, (151, 2001), "TounamentQueueReq")
    assert (res.season_state, res.season_state_end_time) == (3, at(THU, 22))
    w.clock.t = at(FRI, 12)
    res = _call(w, reg, (151, 2001), "TounamentQueueReq")
    assert (res.season_state, res.season_state_end_time) == (5, at(SUN, 22))
    assert _status(w) == 0


def test_season_state_at_login_answers_below_level_75(reg, world):
    w = world(level=10)
    res = _call(w, reg, (151, 2041), "TounamentQuerySeasonStateReq")
    assert (res.season_state, res.season_state_end_time) == (3, at(THU, 22))
    assert _status(w) == 0


def test_queue_answers_below_level_75(reg, world):
    w = world(level=10, now=at(THU, 23))
    res = _call(w, reg, (151, 2001), "TounamentQueueReq")
    assert (res.season_state, res.season_state_end_time) == (4, at(FRI, 10))
    assert _status(w) == 0


def test_point_main_below_75_refused_327957_in_header(reg, world):
    w = world(level=74)
    res = _main(w, reg)
    assert _status(w) == 327957
    assert list(res.enemys) == []


# -- 151_2003 -------------------------------------------------------------------


def test_point_main_draws_and_keeps_six_enemies(reg, cfg, world):
    w = world()
    res = _main(w, reg)
    assert _status(w) == 0
    assert [e.star for e in res.enemys] == [1, 1, 2, 2, 3, 3]
    stored = _enemies(w)
    assert [tournament.parse_id(e.id, w.pid) for e in res.enemys] == [("bot", e["rank"]) for e in stored]
    assert all(e.district_name == "" and not e.win for e in res.enemys)
    assert list(res.treasures) == [False, False, False]
    assert (res.point, res.star, res.end_time, res.store_limit_rank) == (0, 0, at(THU, 22), 0)
    assert (res.max_fight_times, res.can_fight_times, res.max_buy_times, res.buy_times) == (
        10, 10, 30, 0)
    assert res.refresh_diamond == 100
    again = _main(w, reg)
    assert [tournament.parse_id(e.id, w.pid) for e in again.enemys] == [
        tournament.parse_id(e.id, w.pid) for e in res.enemys]
    # the stored win flag and state are what the panel shows
    stored[2]["win"] = 1
    _set(w, enemies=json.dumps(stored), point=40, star=4, treasures="100", fight_used=3)
    shown = _main(w, reg)
    assert [e.win for e in shown.enemys] == [False, False, True, False, False, False]
    assert (shown.point, shown.star, list(shown.treasures)) == (40, 4, [True, False, False])
    assert shown.can_fight_times == 7
    s = tournament.season(cfg, at(TUE, 12))
    assert shown.rank == tournament.point_rank(cfg, 40, s, at(TUE, 12)) > 0


def test_point_main_rank_zero_without_points(reg, world):
    w = world()
    assert _main(w, reg).rank == 0


def test_point_main_after_score_end_still_answers(reg, world):
    w = world(now=at(THU, 23))
    res = _main(w, reg)
    assert _status(w) == 0
    assert len(res.enemys) == 6 and res.end_time == at(THU, 22)


def test_point_main_in_master_state_refused_338058(reg, world):
    w = world(now=at(FRI, 12))
    _main(w, reg)
    assert _status(w) == 338058
    w.clock.t = at(SUN, 23)
    _main(w, reg)
    assert _status(w) == 338054


# -- 151_2005 -------------------------------------------------------------------


def test_refresh_charges_the_tier_and_resets_stars_and_boxes(reg, world, pushes):
    w = world(diamond=1000)
    _main(w, reg)
    before = _enemies(w)
    _set(w, star=5, treasures="100")
    res = _call(w, reg, (151, 2005), "TounamentPointRefreshReq")
    assert _status(w) == 0
    row = _trow(w)
    assert (row["star"], row["treasures"], row["refresh_count"]) == (0, "000", 1)
    assert int(_prow(w)["diamond"]) == 900
    assert _enemies(w) != before and len(res.enemys) == 6
    assert [tournament.parse_id(e.id, w.pid)[1] for e in res.enemys] == [e["rank"] for e in _enemies(w)]
    assert res.refresh_diamond == 100      # 100|10: the second refresh still costs 100
    assert {"diamond": 900} in pushes


def test_refresh_short_refused_327938(reg, world):
    w = world(diamond=99)
    _main(w, reg)
    before = _enemies(w)
    _call(w, reg, (151, 2005), "TounamentPointRefreshReq")
    assert _status(w) == 327938
    assert _enemies(w) == before and int(_prow(w)["diamond"]) == 99
    assert _trow(w)["refresh_count"] == 0


def test_refresh_after_score_end_refused_338057(reg, world):
    w = world(now=at(THU, 23))
    _call(w, reg, (151, 2005), "TounamentPointRefreshReq")
    assert _status(w) == 338057
    assert int(_prow(w)["diamond"]) == 100000


# -- 151_2009 -------------------------------------------------------------------


def test_treasure_claims_by_star_threshold(reg, world):
    w = world()
    _main(w, reg)
    _set(w, star=3)
    before = _prow(w)
    res = _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=3)
    assert _status(w) == 0
    after = _prow(w)
    assert (after["cross_money"] - before["cross_money"],
            after["artifact_smelt"] - before["artifact_smelt"],
            after["pet_money"] - before["pet_money"]) == (125, 50, 20)
    assert sorted((p.category, p.refer, p.amount) for p in res.prizes) == [
        (61, 0, 50), (72, 0, 125), (86, 0, 20)]
    assert _trow(w)["treasures"] == "100"
    assert list(res.enemys) == []


def test_treasure_twice_refused_338035(reg, world):
    w = world()
    _main(w, reg)
    _set(w, star=4)
    _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=3)
    money = _prow(w)["cross_money"]
    _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=3)
    assert _status(w) == 338035
    assert _prow(w)["cross_money"] == money


def test_treasure_short_stars_refused_338032(reg, world):
    w = world()
    _main(w, reg)
    _set(w, star=6)
    _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=7)
    assert _status(w) == 338032
    assert _trow(w)["treasures"] == "000"


def test_treasure_unknown_threshold_refused_327681(reg, world):
    w = world()
    _main(w, reg)
    _set(w, star=10)
    _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=5)
    assert _status(w) == 327681


def test_last_treasure_redraws_for_free(reg, world):
    w = world(diamond=0)
    _main(w, reg)
    before = _enemies(w)
    _set(w, star=10, treasures="110")
    res = _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=10)
    assert _status(w) == 0
    assert len(res.enemys) == 6
    row = _trow(w)
    assert (row["star"], row["treasures"], row["refresh_count"]) == (0, "000", 0)
    assert _enemies(w) != before
    assert [tournament.parse_id(e.id, w.pid)[1] for e in res.enemys] == [e["rank"] for e in _enemies(w)]
    assert int(_prow(w)["cross_money"]) == 500


def test_ten_star_box_with_an_earlier_box_unclaimed_does_not_redraw(reg, world):
    w = world()
    _main(w, reg)
    before = _enemies(w)
    _set(w, star=10, treasures="100")
    res = _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=10)
    assert _status(w) == 0
    assert list(res.enemys) == []
    assert _trow(w)["treasures"] == "101" and _trow(w)["star"] == 10
    assert _enemies(w) == before


# -- 151_2013 -------------------------------------------------------------------


def test_skip_pays_and_uses_an_attempt(reg, cfg, world, pushes):
    w = world()
    _main(w, reg)
    enemy = _enemies(w)[4]      # a 3-star opponent
    res = _call(w, reg, (151, 2013), "TounamentSkipChallengeReq",
                defender_id=_bot_id(reg, enemy["rank"]))
    assert _status(w) == 0
    assert (res.point_award, res.money_award, res.now_point) == (30, 150, 30)
    s = tournament.season(cfg, at(TUE, 12))
    assert res.now_point_rank == tournament.point_rank(cfg, 30, s, at(TUE, 12))
    row, player = _trow(w), _prow(w)
    assert (row["point"], row["star"], row["fight_used"]) == (30, 3, 1)
    assert _enemies(w)[4]["win"] == 1
    assert int(player["diamond"]) == 100000 - 2000      # TOUNAMENT_SCORE_SKIP_CHALLENGE_STAR3
    assert int(player["cross_money"]) == 150
    assert {"diamond": 98000, "cross_money": 150} in pushes


def test_skip_won_enemy_refused_335093(reg, world):
    w = world()
    _main(w, reg)
    enemies = _enemies(w)
    enemies[0]["win"] = 1
    _set(w, enemies=json.dumps(enemies))
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq",
          defender_id=_bot_id(reg, enemies[0]["rank"]))
    assert _status(w) == 335093
    # a rank outside the stored draw
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq", defender_id=_bot_id(reg, 1999))
    assert _status(w) == 335093
    assert _trow(w)["fight_used"] == 0 and int(_prow(w)["diamond"]) == 100000


def test_skip_without_attempts_refused_338024(reg, world):
    w = world()
    _main(w, reg)
    _set(w, fight_used=10)
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq",
          defender_id=_bot_id(reg, _enemies(w)[0]["rank"]))
    assert _status(w) == 338024


def test_skip_short_refused_327938(reg, world):
    w = world(diamond=499)
    _main(w, reg)
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq",
          defender_id=_bot_id(reg, _enemies(w)[0]["rank"]))
    assert _status(w) == 327938
    assert _trow(w)["point"] == 0


def test_skip_at_night_or_after_score_end_refused(reg, world):
    w = world(now=at(TUE, 23))
    _main(w, reg)
    rank = _enemies(w)[0]["rank"]
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq", defender_id=_bot_id(reg, rank))
    assert _status(w) == 328051
    w.clock.t = at(THU, 23)
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq", defender_id=_bot_id(reg, rank))
    assert _status(w) == 338057


def test_skip_updates_max_point_rank(reg, cfg, world):
    w = world()
    _main(w, reg)
    _call(w, reg, (151, 2013), "TounamentSkipChallengeReq",
          defender_id=_bot_id(reg, _enemies(w)[0]["rank"]))
    s = tournament.season(cfg, at(TUE, 12))
    assert _trow(w)["max_point_rank"] == tournament.point_rank(cfg, 10, s, at(TUE, 12)) > 0


# -- 151_2015, the score match --------------------------------------------------


def test_fight_win_pays_points_coins_and_star(reg, cfg, world, bot_power, pushes):
    w = world()
    _main(w, reg)
    enemy = _enemies(w)[2]      # 2 stars
    res = _fight(w, _fight_req(reg, cfg, enemy["rank"]))
    assert _status(w) == 0
    assert res.final_result == 1
    assert [r.fight_result for r in res.results] == [1, 1, 1]
    assert (res.point_award, res.money_award, res.now_point) == (20, 100, 20)
    s = tournament.season(cfg, at(TUE, 12))
    assert res.now_point_rank == tournament.point_rank(cfg, 20, s, at(TUE, 12))
    assert not res.rank_change
    row = _trow(w)
    assert (row["point"], row["star"], row["fight_used"]) == (20, 2, 1)
    assert _enemies(w)[2]["win"] == 1
    assert int(_prow(w)["cross_money"]) == 100
    assert row["max_point_rank"] == res.now_point_rank
    assert {"cross_money": 100} in pushes


def test_fight_loss_uses_the_attempt_only(reg, cfg, world, bot_power):
    w = world()
    _main(w, reg)
    bot_power["power"] = 10**9
    enemy = _enemies(w)[0]
    res = _fight(w, _fight_req(reg, cfg, enemy["rank"]))
    assert _status(w) == 0
    assert res.final_result == 0
    assert (res.point_award, res.money_award, res.now_point, res.now_point_rank) == (0, 0, 0, 0)
    row = _trow(w)
    assert (row["point"], row["star"], row["fight_used"]) == (0, 0, 1)
    assert _enemies(w)[0]["win"] == 0
    assert int(_prow(w)["cross_money"]) == 0


def test_fight_without_attempts_refused_338024(reg, cfg, world, bot_power):
    w = world()
    _main(w, reg)
    _set(w, fight_used=10)
    _fight(w, _fight_req(reg, cfg, _enemies(w)[0]["rank"]))
    assert _status(w) == 338024
    assert _trow(w)["fight_used"] == 10


def test_fight_at_night_refused_328051(reg, cfg, world, bot_power):
    w = world(now=at(TUE, 23))
    _main(w, reg)
    _fight(w, _fight_req(reg, cfg, _enemies(w)[0]["rank"]))
    assert _status(w) == 328051
    assert _trow(w)["fight_used"] == 0


def test_fight_unknown_defender_refused_335093(reg, cfg, world, bot_power):
    w = world()
    _main(w, reg)
    _fight(w, _fight_req(reg, cfg, 1999))
    assert _status(w) == 335093
    req = _fight_req(reg, cfg, _enemies(w)[0]["rank"])
    req.defender_id.H32 = 2
    _fight(w, req)
    assert _status(w) == 335093
    assert _trow(w)["fight_used"] == 0


def test_fight_bad_lineup_refused_338030(reg, cfg, world, bot_power):
    w = world()
    _main(w, reg)
    bad = _lineups(cfg)
    bad[1]["heros"][0] = bad[0]["heros"][0]
    _fight(w, _fight_req(reg, cfg, _enemies(w)[0]["rank"], bad))
    assert _status(w) == 338030
    assert _trow(w)["fight_used"] == 0
    assert w.conn.execute("SELECT COUNT(*) FROM tournament_records").fetchone()[0] == 0


def test_fight_records_one_row_with_its_rounds(reg, cfg, world, bot_power):
    w = world()
    _main(w, reg)
    enemy = _enemies(w)[1]
    res = _fight(w, _fight_req(reg, cfg, enemy["rank"]))
    rows = w.conn.execute("SELECT * FROM tournament_records").fetchall()
    assert len(rows) == 1
    rec = rows[0]
    assert (rec["player_id"], rec["season"], rec["phase"], rec["defender_id"],
            rec["defender_rank"], rec["final_result"], rec["change_rank"], rec["fight_time"]) == (
        w.pid, "2026-11-30", 3, bots.BOT_OBJ_BASE + enemy["rank"], 0, 1, 0, at(TUE, 12))
    rounds = json.loads(rec["rounds"])
    assert [r["reporter"] for r in rounds] == [int(r.reporter_id) for r in res.results]
    att = tournament.teams_from_json(reg, rec["attacker_teams"])
    dfd = tournament.teams_from_json(reg, rec["defender_teams"])
    assert len(att) == len(dfd) == 3
    assert [h.entry for h in att[0].heroes] == _lineups(cfg)[0]["heros"][:5]
    assert att[0].angel.angelEntry == ANGELS[0]
    assert all(len(t.heroes) > 0 for t in dfd)
    for r in res.results:
        row = w.conn.execute("SELECT fight_type FROM fight_reports WHERE id = ?",
                             (int(r.reporter_id),)).fetchone()
        assert row["fight_type"] == tournament.FIGHT_TYPE


# -- 151_2015, the master match -------------------------------------------------


def _master(world, cfg, rank=120, now=at(FRI, 12)):
    w = world(now=now)
    tournament.load(w.conn, cfg, w.pid, now)
    # as B2's 151_2029 stores the four it shows
    _set(w, master_rank=rank, master_offer=",".join(
        str(r) for r in tournament.master_enemy_ranks(rank)))
    return w


def test_master_fight_win_takes_the_rank(reg, cfg, world, bot_power):
    w = _master(world, cfg)
    res = _fight(w, _fight_req(reg, cfg, 114, defender_rank=114))
    assert _status(w) == 0
    assert res.final_result == 1 and not res.rank_change
    assert res.master_rank == 114
    want = tournament.master_enemy_ranks(114)
    assert [e.rank for e in res.master_enemys] == want
    row = _trow(w)
    assert row["master_rank"] == 114
    assert row["master_offer"] == ",".join(str(r) for r in want)
    rec = w.conn.execute("SELECT * FROM tournament_records").fetchone()
    assert (rec["phase"], rec["defender_rank"], rec["change_rank"], rec["final_result"]) == (
        5, 114, 6, 1)
    # the B3 contract: the lead bot's object id, never the plain rank
    assert rec["defender_id"] == bots.BOT_OBJ_BASE + 114
    assert bots.bot_rank_of(rec["defender_id"]) == 114
    assert (res.point_award, res.money_award) == (0, 0)


def test_master_fight_uses_an_attempt_win_or_lose(reg, cfg, world, bot_power):
    w = _master(world, cfg)
    _fight(w, _fight_req(reg, cfg, 114, defender_rank=114))
    assert _trow(w)["fight_used"] == 1
    bot_power["power"] = 10**9
    offer = [int(x) for x in _trow(w)["master_offer"].split(",")]
    res = _fight(w, _fight_req(reg, cfg, offer[0], defender_rank=offer[0]))
    assert _status(w) == 0
    assert res.final_result == 0 and res.master_rank == 114
    row = _trow(w)
    assert (row["fight_used"], row["master_rank"]) == (2, 114)
    rec = w.conn.execute("SELECT * FROM tournament_records ORDER BY id DESC").fetchone()
    assert (rec["change_rank"], rec["final_result"]) == (0, 0)


def test_master_fight_reads_the_rank_from_the_id_without_defender_rank(reg, cfg, world,
                                                                       bot_power):
    w = _master(world, cfg)
    res = _fight(w, _fight_req(reg, cfg, 108))
    assert res.final_result == 1 and res.master_rank == 108


def test_master_fight_stale_rank_answers_rank_change_without_an_attempt(reg, cfg, world,
                                                                        bot_power):
    w = _master(world, cfg)
    res = _fight(w, _fight_req(reg, cfg, 50, defender_rank=50))
    assert _status(w) == 0
    assert res.rank_change is True
    assert res.master_rank == 120
    assert [e.rank for e in res.master_enemys] == tournament.master_enemy_ranks(120)
    assert list(res.results) == []
    # the id and the rank disagree
    res = _fight(w, _fight_req(reg, cfg, 108, defender_rank=114))
    assert res.rank_change is True
    assert _trow(w)["fight_used"] == 0
    assert w.conn.execute("SELECT COUNT(*) FROM tournament_records").fetchone()[0] == 0


def test_master_fight_win_pays_the_hour_coins_at_the_old_rank_first(reg, cfg, world,
                                                                     bot_power, pushes):
    w = _master(world, cfg, rank=220)       # bracket 8|300; 198 is in 12|200
    _set(w, coins_at=at(FRI, 10))
    s = tournament.season(cfg, at(FRI, 12))
    want = tournament.hour_value(cfg, 220) * tournament.hour_ticks(cfg, at(FRI, 10),
                                                                   at(FRI, 12), s)
    assert want > 0 and tournament.hour_value(cfg, 220) != tournament.hour_value(cfg, 198)
    _fight(w, _fight_req(reg, cfg, 198, defender_rank=198))
    assert int(_prow(w)["cross_rise_money"]) == want
    assert _trow(w)["coins_at"] == at(FRI, 12) and _trow(w)["master_rank"] == 198
    assert {"cross_rise_money": want} in pushes


def test_master_fight_loss_pays_no_hour_coins(reg, cfg, world, bot_power):
    w = _master(world, cfg)
    _set(w, coins_at=at(FRI, 10))
    bot_power["power"] = 10**9
    _fight(w, _fight_req(reg, cfg, 108, defender_rank=108))
    assert int(_prow(w)["cross_rise_money"]) == 0
    assert _trow(w)["coins_at"] == at(FRI, 10)


def test_master_fight_without_a_stored_offer_answers_rank_change_and_stores_it(
        reg, cfg, world, bot_power):
    w = _master(world, cfg)
    _set(w, master_offer="")
    res = _fight(w, _fight_req(reg, cfg, 114, defender_rank=114))
    assert _status(w) == 0 and res.rank_change is True
    want = tournament.master_enemy_ranks(120)
    assert [e.rank for e in res.master_enemys] == want
    assert _trow(w)["master_offer"] == ",".join(str(r) for r in want)
    assert _trow(w)["fight_used"] == 0
    # the next challenge of a stored rank fights
    assert _fight(w, _fight_req(reg, cfg, 114, defender_rank=114)).final_result == 1


def test_master_fight_validates_the_stored_offer_not_the_default_four(reg, cfg, world,
                                                                      bot_power):
    w = _master(world, cfg)
    _set(w, master_offer="110,100,90,85")
    assert _fight(w, _fight_req(reg, cfg, 114, defender_rank=114)).rank_change is True
    res = _fight(w, _fight_req(reg, cfg, 100, defender_rank=100))
    assert res.final_result == 1 and res.master_rank == 100


def test_master_fight_not_qualified_refused_338048(reg, cfg, world, bot_power):
    w = _master(world, cfg, rank=0)
    _fight(w, _fight_req(reg, cfg, 114, defender_rank=114))
    assert _status(w) == 338048


def test_master_fight_without_attempts_refused_338024(reg, cfg, world, bot_power):
    w = _master(world, cfg)
    _set(w, fight_used=10)
    _fight(w, _fight_req(reg, cfg, 114, defender_rank=114))
    assert _status(w) == 338024
    assert _trow(w)["master_rank"] == 120


def test_master_fight_at_night_refused_328051(reg, cfg, world, bot_power):
    w = _master(world, cfg, now=at(FRI, 23))
    _fight(w, _fight_req(reg, cfg, 114, defender_rank=114))
    assert _status(w) == 328051


def test_master_fight_bad_lineup_refused_338030(reg, cfg, world, bot_power):
    w = _master(world, cfg)
    bad = _lineups(cfg)
    bad[2]["angel"] = 0
    _fight(w, _fight_req(reg, cfg, 114, bad, defender_rank=114))
    assert _status(w) == 338030
    assert _trow(w)["fight_used"] == 0


def test_fight_after_score_end_refused_338057(reg, cfg, world, bot_power):
    w = world(now=at(THU, 23))
    _main(w, reg)
    _fight(w, _fight_req(reg, cfg, _enemies(w)[0]["rank"]))
    assert _status(w) == 338057


# -- transactions (standing rule 9) ---------------------------------------------


def _counts(w):
    return {t: w.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("tournament_records", "fight_reports", "mails")}


def test_failed_fight_rolls_back_and_drops_pushes(reg, cfg, world, bot_power, monkeypatch):
    w = world()
    _main(w, reg)
    trow, prow, counts = dict(_trow(w)), dict(_prow(w)), _counts(w)
    w.session.outbox.clear()
    real, calls = fightreport.save, []

    def flaky(*a, **kw):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("forced")
        return real(*a, **kw)

    monkeypatch.setattr(fightreport, "save", flaky)
    with pytest.raises(RuntimeError):
        _fight(w, _fight_req(reg, cfg, _enemies(w)[0]["rank"]))
    assert len(calls) == 2
    assert dict(_trow(w)) == trow and dict(_prow(w)) == prow and _counts(w) == counts
    assert w.session.outbox == []


def test_failed_treasure_rolls_back(reg, world, monkeypatch):
    w = world()
    _main(w, reg)
    _set(w, star=10, treasures="110")
    trow, prow = dict(_trow(w)), dict(_prow(w))
    w.session.outbox.clear()

    def boom(*a, **kw):
        raise RuntimeError("forced")

    monkeypatch.setattr(tournament, "point_enemies", boom)
    with pytest.raises(RuntimeError):
        _call(w, reg, (151, 2009), "TounamentPointTreasureReq", star=10)
    assert dict(_trow(w)) == trow and dict(_prow(w)) == prow
    assert w.session.outbox == []


def test_failed_refresh_rolls_back(reg, world, monkeypatch):
    w = world()
    _main(w, reg)
    _set(w, star=5, treasures="100")
    trow, prow = dict(_trow(w)), dict(_prow(w))
    w.session.outbox.clear()
    spent = []
    real_spend = tourpoint.db.spend

    def spend(*a, **kw):
        spent.append(1)
        return real_spend(*a, **kw)

    def boom(*a, **kw):
        assert spent, "the redraw must come after the charge"
        raise RuntimeError("forced")

    monkeypatch.setattr(tourpoint.db, "spend", spend)
    monkeypatch.setattr(tournament, "point_enemies", boom)
    with pytest.raises(RuntimeError):
        _call(w, reg, (151, 2005), "TounamentPointRefreshReq")
    assert dict(_trow(w)) == trow and dict(_prow(w)) == prow
    assert w.session.outbox == []


def test_failed_skip_rolls_back(reg, world, monkeypatch):
    w = world()
    _main(w, reg)
    trow, prow = dict(_trow(w)), dict(_prow(w))
    w.session.outbox.clear()

    def boom(*a, **kw):
        raise RuntimeError("forced")

    monkeypatch.setattr(tournament, "update_max_point_rank", boom)
    with pytest.raises(RuntimeError):
        _call(w, reg, (151, 2013), "TounamentSkipChallengeReq",
              defender_id=_bot_id(reg, _enemies(w)[0]["rank"]))
    assert dict(_trow(w)) == trow and dict(_prow(w)) == prow
    assert w.session.outbox == []


def test_load_mails_are_announced(reg, world):
    """A row of an old season decided at the next open: the mail push goes out."""
    w = world(now=at(TUE, 12))
    _main(w, reg)
    _set(w, season="2026-11-23", decided=0, point=10**6)
    w.session.outbox.clear()
    _main(w, reg)
    assert any(m.ident == notify.IDENT_MAIL for (s, c, m) in w.session.outbox
               if (s, c) == (5, 2008))
