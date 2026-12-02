"""Tournament reports, rank boards and the shop ranks (plan B2 Wave 9 B3):
151_2019, 151_2025, 151_2031, 151_2033, 151_2037."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, tourboard, tournament
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
ANGELS = (500000, 600000, 700000)


def at(day: int, hour: int, minute: int = 0, month: int = 11) -> int:
    """Local time in the week of Monday 30-11-2026 (days 30, then 1-7 of 12)."""
    if day < 30:
        month = 12
    return int(datetime(2026, month, day, hour, minute).timestamp())


MON, TUE, WED, THU, FRI, SAT, SUN = 30, 1, 2, 3, 4, 5, 6
SEASON = "2026-11-30"
OLD_SEASON = "2026-11-23"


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


@pytest.fixture
def world(settings, cfg, reg):
    """A player at `level` with 15 level-75 heroes and three angels; the
    tourboard handlers on a clock at Tuesday 12:00 (score match)."""
    made = []

    def make(level=75, now=None):
        conn = connect(settings.db_path)
        made.append(conn)
        pid = create_player(conn, "stefan", "stefan", guide_id=0)
        conn.execute("UPDATE players SET level = ?, arena_seed = 3 WHERE id = ?", (level, pid))
        conn.commit()
        for entry in [int(r["entry"]) for r in cfg.stock_heroes()[:15]]:
            quality = int(cfg.hero_qualities(entry)[0]["quality"])
            grant_hero(conn, pid, entry, quality, star=1, level=75)
        for a in ANGELS:
            grant_angel(conn, pid, a, level=1, star=1)
        clock = Clock(at(TUE, 12) if now is None else now)
        handlers = tourboard.handlers(reg, settings, conn, cfg, clock=clock)
        session = Session(writer=None, peer="t", bound_port=0)
        session.player_id = pid
        return conn, pid, handlers, session, clock

    yield make
    for c in made:
        c.close()


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _row(conn, pid):
    return conn.execute("SELECT * FROM tournament WHERE player_id = ?", (pid,)).fetchone()


def _set(conn, pid, **cols):
    conn.execute(
        "UPDATE tournament SET " + ", ".join(f"{k} = ?" for k in cols) + " WHERE player_id = ?",
        (*cols.values(), pid),
    )
    conn.commit()


def _mails(conn, pid):
    return conn.execute("SELECT * FROM mails WHERE player_id = ? ORDER BY id", (pid,)).fetchall()


def _teams_json(reg, cfg, conn, pid, rank):
    """(attacker_teams, defender_teams) JSON as B1 writes them."""
    entries = [int(r["entry"]) for r in cfg.stock_heroes()[:15]]
    own = [tournament.own_simple_team(reg, cfg, conn, pid,
                                      {"heros": entries[k * 5:k * 5 + 4] + [0, 0],
                                       "angel": ANGELS[k]})
           for k in range(3)]
    enemy = [tournament.simple_team(reg, b)
             for b in tournament.bot_teams(reg, cfg, conn, pid, rank, {})]
    return tournament.teams_to_json(own), tournament.teams_to_json(enemy)


def _defence(cfg):
    entries = [int(r["entry"]) for r in cfg.stock_heroes()[:15]]
    return [{"heros": entries[k * 5:k * 5 + 5] + [0], "angel": ANGELS[k]} for k in range(3)]


def _own_power(reg, cfg, conn, pid, teams):
    return sum(bots.power(tournament.own_units(reg, cfg, conn, pid, t)) for t in teams)


def _record(conn, pid, *, season=SEASON, rank=700, phase=3, final=1, change=0,
            when=None, rounds=None, teams=("[]", "[]")):
    rounds = rounds if rounds is not None else [
        {"reporter": 11, "attacker_index": 0, "defender_index": 0, "fight_result": 1}]
    cur = conn.execute(
        "INSERT INTO tournament_records (player_id, season, phase, defender_id, defender_rank,"
        " final_result, change_rank, rounds, attacker_teams, defender_teams, fight_time)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (pid, season, phase, bots.BOT_OBJ_BASE + rank, rank if phase == 5 else 0, final,
         change, json.dumps(rounds), teams[0], teams[1],
         at(TUE, 11) if when is None else when),
    )
    conn.commit()
    return cur.lastrowid


# -- setup ------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.tourboard"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_boards_and_reports_below_75_refused_327957_in_header(reg, world):
    conn, pid, handlers, session, _ = world(level=74)
    for key, name, kw in [((151, 2019), "TounamentFightReportReq", {}),
                          ((151, 2025), "TounamentQueryReportDetailReq", {"report_id": 1}),
                          ((151, 2031), "TounamentPointRankReq", {"index": 0}),
                          ((151, 2033), "TounamentMasterRankReq", {"index": 0})]:
        session.reply_status = 0
        res = handlers[key](session, _req(reg, name, **kw))
        assert session.reply_status == 327957, key
        assert res.IsInitialized()
    assert _row(conn, pid) is None


# -- reports (151_2019, 151_2025) -------------------------------------------


def test_reports_newest_first_at_most_20(reg, cfg, world):
    conn, pid, handlers, session, _ = world()
    conn.execute("UPDATE players SET nickname = 'Stefan', avatar = 7 WHERE id = ?", (pid,))
    conn.commit()
    ids = [_record(conn, pid, rank=600 + k, when=at(TUE, 10) + k, change=k % 3)
           for k in range(22)]
    _record(conn, pid, season=OLD_SEASON, rank=5)
    _record(conn, pid + 1, rank=6)
    res = handlers[(151, 2019)](session, _req(reg, "TounamentFightReportReq"))
    assert session.reply_status == 0
    assert [r.report_id for r in res.my_reports] == ids[::-1][:20]
    assert list(res.no1_reports) == []
    top = res.my_reports[0]
    lead = bots.bot(reg, cfg, conn, pid, 621)
    player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (top.attacker_id.H32, top.attacker_id.L32) == (1, pid)
    assert (top.attacker_name, top.attacker_district, top.attacker_level,
            top.attacker_avatar, top.attacker_avatar_type) == (
        "Stefan", "", 75, 7, int(player["avatar_type"]))
    assert (top.defender_id.H32, top.defender_id.L32) == (1, bots.BOT_OBJ_BASE + 621)
    assert (top.defender_name, top.defender_district, top.defender_level,
            top.defender_avatar, top.defender_avatar_type) == (
        lead.nickname, "", lead.level, lead.avatar, lead.avatar_type)
    assert (top.fight_result, top.fight_time, top.change_rank) == (1, at(TUE, 10) + 21, 0)
    assert res.my_reports[1].change_rank == 20 % 3
    assert res.IsInitialized()


def test_reports_flag_is_master_player(reg, world):
    conn, pid, handlers, session, clock = world(now=at(SAT, 12))
    res = handlers[(151, 2019)](session, _req(reg, "TounamentFightReportReq"))
    assert res.HasField("is_master_player") and res.is_master_player is False
    _set(conn, pid, master_rank=42)
    res = handlers[(151, 2019)](session, _req(reg, "TounamentFightReportReq"))
    assert res.is_master_player is True


def test_report_detail_rebuilds_rounds_and_teams(reg, cfg, world):
    conn, pid, handlers, session, _ = world()
    teams = _teams_json(reg, cfg, conn, pid, 700)
    rounds = [
        {"reporter": 11, "attacker_index": 0, "defender_index": 0, "fight_result": 1},
        {"reporter": 12, "attacker_index": 0, "defender_index": 1, "fight_result": 0},
        {"reporter": 13, "attacker_index": 1, "defender_index": 1, "fight_result": 1},
        {"reporter": 14, "attacker_index": 1, "defender_index": 2, "fight_result": 1},
    ]
    rid = _record(conn, pid, rank=700, rounds=rounds, teams=teams)
    res = handlers[(151, 2025)](session, _req(reg, "TounamentQueryReportDetailReq",
                                               report_id=rid))
    assert session.reply_status == 0
    assert res.final_result == 1
    assert (res.attacker_id.H32, res.attacker_id.L32) == (1, pid)
    assert (res.defender_id.H32, res.defender_id.L32) == (1, bots.BOT_OBJ_BASE + 700)
    assert list(res.attacker_teams) == tournament.teams_from_json(reg, teams[0])
    assert list(res.defender_teams) == tournament.teams_from_json(reg, teams[1])
    assert len(res.attacker_teams) == len(res.defender_teams) == 3
    got = [(d.report_id, d.fight_index, d.attacker_index, d.defender_index, d.fight_result)
           for d in res.details]
    assert got == [(11, 1, 0, 0, 1), (12, 2, 0, 1, 0), (13, 3, 1, 1, 1), (14, 4, 1, 2, 1)]
    first, second = res.details[0], res.details[1]
    n_att0 = len(res.attacker_teams[0].heroes)
    n_def0 = len(res.defender_teams[0].heroes)
    n_def1 = len(res.defender_teams[1].heroes)
    assert n_att0 == 4 and n_def0 > 0
    # Round 1 the attacker won: the defender's team is dead, the attacker's not.
    assert (first.attacker_angel_dead, list(first.attacker_hero_deads)) == (False, [False] * n_att0)
    assert (first.defender_angel_dead, list(first.defender_hero_deads)) == (True, [True] * n_def0)
    # Round 2 the attacker lost.
    assert (second.attacker_angel_dead, list(second.attacker_hero_deads)) == (True, [True] * n_att0)
    assert (second.defender_angel_dead, list(second.defender_hero_deads)) == (
        False, [False] * n_def1)
    assert res.IsInitialized()


def test_report_detail_of_another_player_refused_331022(reg, world):
    conn, pid, handlers, session, _ = world()
    other = _record(conn, pid + 1, rank=6)
    res = handlers[(151, 2025)](session, _req(reg, "TounamentQueryReportDetailReq",
                                               report_id=other))
    assert session.reply_status == 331022
    assert list(res.details) == [] and res.IsInitialized()
    session.reply_status = 0
    handlers[(151, 2025)](session, _req(reg, "TounamentQueryReportDetailReq", report_id=999))
    assert session.reply_status == 331022


# -- boards (151_2031, 151_2033) --------------------------------------------


def test_point_board_page_0_has_50_rows_with_the_player_inserted(reg, cfg, world):
    now = at(WED, 12)
    conn, pid, handlers, session, _ = world(now=now)
    tournament.load(conn, cfg, pid, now)
    s = tournament.season(cfg, now)
    points = tournament.bot_points(cfg, 20, s, now)
    _set(conn, pid, point=points, defence=json.dumps(_defence(cfg)))
    rank = tournament.point_rank(cfg, points, s, now)
    assert 1 <= rank <= 50
    res = handlers[(151, 2031)](session, _req(reg, "TounamentPointRankReq", index=0))
    assert session.reply_status == 0
    assert (res.index, res.self_points, res.self_rank) == (0, points, rank)
    assert len(res.players) == 50
    own = res.players[rank - 1]
    player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (own.id.H32, own.id.L32) == (1, pid)
    assert (own.name, own.level, own.points, own.district_name) == (
        player["nickname"], 75, points, "")
    assert own.ability == _own_power(reg, cfg, conn, pid, _defence(cfg)) > 0
    for k, p in enumerate(res.players, start=1):
        if k == rank:
            continue
        bot_rank = k if k < rank else k - 1
        assert p.id.L32 == bots.BOT_OBJ_BASE + bot_rank, k
        assert p.points == tournament.bot_points(cfg, bot_rank, s, now), k
    assert all(p.points > points for p in res.players[:rank - 1])
    assert all(p.points <= points for p in res.players[rank:])
    assert res.IsInitialized()


def test_point_board_last_page_ends_at_300(reg, cfg, world):
    conn, pid, handlers, session, _ = world()
    res = handlers[(151, 2031)](session, _req(reg, "TounamentPointRankReq", index=5))
    assert (res.index, res.self_points, res.self_rank) == (5, 0, 0)
    assert [p.id.L32 - bots.BOT_OBJ_BASE for p in res.players] == list(range(251, 301))
    res = handlers[(151, 2031)](session, _req(reg, "TounamentPointRankReq", index=6))
    assert list(res.players) == [] and res.index == 6 and res.IsInitialized()


def test_master_board_holds_the_player_at_its_rank(reg, cfg, world):
    now = at(SAT, 12)
    conn, pid, handlers, session, _ = world(now=now)
    tournament.load(conn, cfg, pid, now)
    _set(conn, pid, master_rank=30, decided=1, coins_at=now)
    # No defence stored: the ancient-arena line-ups stand in (O-W9-9).
    conn.execute("INSERT INTO top_arena (player_id, lineups) VALUES (?, ?)",
                 (pid, json.dumps(_defence(cfg))))
    conn.commit()
    res = handlers[(151, 2033)](session, _req(reg, "TounamentMasterRankReq", index=0))
    assert session.reply_status == 0
    assert (res.index, res.self_rank) == (0, 30)
    assert len(res.players) == 50
    for k, p in enumerate(res.players, start=1):
        want = pid if k == 30 else bots.BOT_OBJ_BASE + k
        assert (p.id.H32, p.id.L32, p.change) == (1, want, 0), k
    own = res.players[29]
    assert own.level == 75 and own.ability == _own_power(reg, cfg, conn, pid, _defence(cfg)) > 0
    res = handlers[(151, 2033)](session, _req(reg, "TounamentMasterRankReq", index=1))
    assert [p.id.L32 - bots.BOT_OBJ_BASE for p in res.players] == list(range(51, 101))
    assert res.self_rank == 30 and res.IsInitialized()


# -- shop ranks (151_2037) --------------------------------------------------


def test_rpc_player_info_answers_the_three_ranks(reg, cfg, world):
    now = at(WED, 12)
    conn, pid, handlers, session, _ = world(now=now)
    tournament.load(conn, cfg, pid, now)
    s = tournament.season(cfg, now)
    points = tournament.bot_points(cfg, 120, s, now)
    _set(conn, pid, point=points, max_point_rank=40, master_rank=12)
    res = handlers[(151, 2037)](session, _req(reg, "TounamentRpcPlayerInfoReq",
                                               player_id=pid, player_district=1))
    assert session.reply_status == 0
    assert (res.now_point_rank, res.max_point_rank, res.now_master_rank) == (
        tournament.point_rank(cfg, points, s, now), 40, 12)


def test_rpc_player_info_answers_below_level_75(reg, world):
    conn, pid, handlers, session, _ = world(level=10, now=at(SAT, 12))
    res = handlers[(151, 2037)](session, _req(reg, "TounamentRpcPlayerInfoReq",
                                               player_id=pid, player_district=1))
    assert session.reply_status == 0
    assert (res.now_point_rank, res.max_point_rank, res.now_master_rank) == (0, 0, 0)
    assert res.IsInitialized()


def test_rpc_player_info_of_a_foreign_id_refused_335093(reg, world):
    conn, pid, handlers, session, _ = world()
    for player_id, district in [(pid + 1, 1), (pid, 2), (bots.BOT_OBJ_BASE + 5, 1)]:
        session.reply_status = 0
        res = handlers[(151, 2037)](session, _req(reg, "TounamentRpcPlayerInfoReq",
                                                   player_id=player_id,
                                                   player_district=district))
        assert session.reply_status == 335093, (player_id, district)
        assert res.IsInitialized()


# -- transactions (standing rule 9) -----------------------------------------


def test_failed_board_after_load_write_rolls_back(reg, cfg, world, monkeypatch):
    conn, pid, handlers, session, _ = world()
    old = int(datetime(2026, 11, 24, 12).timestamp())     # Tuesday of the old season
    tournament.load(conn, cfg, pid, old)
    _set(conn, pid, point=10 ** 7)
    before = dict(_row(conn, pid))
    assert before["season"] == OLD_SEASON

    def boom(*a, **kw):
        raise RuntimeError("board down")

    monkeypatch.setattr(tournament, "board_row", boom)
    with pytest.raises(RuntimeError):
        handlers[(151, 2033)](session, _req(reg, "TounamentMasterRankReq", index=0))
    assert dict(_row(conn, pid)) == before
    assert _mails(conn, pid) == []
    assert session.outbox == []
    monkeypatch.undo()
    # Unbroken, the same request decides and settles the old season (two mails).
    handlers[(151, 2033)](session, _req(reg, "TounamentMasterRankReq", index=0))
    assert len(_mails(conn, pid)) == 2
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008)]
