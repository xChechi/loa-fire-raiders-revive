"""The peak PvP knock-out, final and reports (plan B2 Wave 11 B2): 153_2015,
153_2017 and 153_2019."""

import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, magic, magicko
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent
E = "2026-12-05"            # the reference edition (Saturday)
ANGELS = (500000, 600000, 700000)
BOT = bots.BOT_OBJ_BASE


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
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


def _hero_entries(cfg, n=16):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


def _lineup(cfg):
    """21 ints: per team the angel, then heroes 1-6 (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    out = []
    for k in range(3):
        out += [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]
    return out


class World:
    def __init__(self, conn, pid, h, session, clock):
        self.conn, self.pid, self.h, self.session, self.clock = conn, pid, h, session, clock


@pytest.fixture
def world(settings, cfg, reg):
    """A level-75 player with 16 heroes and three angels, the clock on Friday
    04-12-2026 12:00 (sign-up of edition 05-12-2026)."""
    made = []

    def make(level=75, now=at(4, 12)):
        conn = connect(settings.db_path)
        made.append(conn)
        pid = create_player(conn, "stefan", "stefan", guide_id=0)
        conn.execute("UPDATE players SET level = ?, arena_seed = 3 WHERE id = ?", (level, pid))
        for entry in _hero_entries(cfg):
            quality = int(cfg.hero_qualities(entry)[0]["quality"])
            grant_hero(conn, pid, entry, quality, star=1, level=75, commit=False)
        for a in ANGELS:
            grant_angel(conn, pid, a, level=1, star=1, commit=False)
        conn.commit()
        clock = Clock(now)
        h = magicko.handlers(reg, settings, conn, cfg, rng=random.Random(5), clock=clock)
        session = Session(writer=None, peer="t", bound_port=0)
        session.player_id = pid
        return World(conn, pid, h, session, clock)

    yield make
    for c in made:
        c.close()


@pytest.fixture(scope="module")
def template(reg, cfg, tmp_path_factory):
    """One real bot's unit rows (with their fight bytes), built once."""
    c = connect(tmp_path_factory.mktemp("tpl") / "player.db")
    p = create_player(c, "tpl", "tpl", guide_id=0)
    c.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    entry = _hero_entries(cfg)[0]
    grant_hero(c, p, entry, int(cfg.hero_qualities(entry)[0]["quality"]), star=1, level=75)
    rows = magic._unit_rows(bots.bot(reg, cfg, c, p, 1).units)
    c.close()
    return rows


@pytest.fixture
def fixed(monkeypatch, template):
    """magic._entrant with fixed powers (plan "Fixtures"): every team has the
    template's five heroes; a bot of rank r has 100000 - r per team, the
    player 1,000,000 (it wins every match)."""
    def fake(registry, cfg, conn, pid, rank, cache, teams=None):
        p = 1_000_000 if rank == 0 else 100_000 - rank
        return {"rank": rank, "name": "self" if rank == 0 else f"bot {rank}", "level": 75,
                "avatar": 1, "avatar_type": 2, "power": [p] * 3,
                "teams": [json.loads(json.dumps(template)) for _ in range(3)]}

    monkeypatch.setattr(magic, "_entrant", fake)


def _set(w, **cols):
    w.conn.execute("UPDATE magic SET " + ", ".join(f"{k} = ?" for k in cols)
                   + " WHERE player_id = ?", (*cols.values(), w.pid))
    w.conn.commit()


def _join(w, reg, cfg, **cols):
    """Create the row in sign-up and sign up with the five-hero line-up."""
    magic.load(reg, w.conn, cfg, w.pid, at(4, 12))
    _set(w, joined=1, lineup=json.dumps(_lineup(cfg)), **cols)


def _ed(w, edition=E):
    return w.conn.execute("SELECT * FROM magic_editions WHERE player_id = ? AND edition = ?",
                          (w.pid, edition)).fetchone()


def _ko(w, edition=E):
    return json.loads(_ed(w, edition)["ko"])


def _entrants(w, edition=E):
    return json.loads(_ed(w, edition)["entrants"])


def _owner(w, entrants, idx):
    r = int(entrants[idx]["rank"])
    return w.pid if r == 0 else BOT + r


def _count(conn, table):
    return sum(1 for _ in conn.execute(f"SELECT * FROM {table}"))


def _elim(w, reg):
    return w.h[(153, 2015)](w.session, reg.message_class("MagicEliminationReq")())


def _final(w, reg):
    return w.h[(153, 2017)](w.session, reg.message_class("MagicChampionshipResultReq")())


def _report(w, reg, match_index, screen_index):
    req = reg.message_class("MagicEliminationReportReq")(match_index=match_index,
                                                         screen_index=screen_index)
    return w.h[(153, 2019)](w.session, req)


def _at(w, t):
    w.clock.t = t
    w.session.reply_status = 0


def _load(w, reg, cfg):
    """Load at the clock, as the handler will, so the test can read the edition."""
    magic.load(reg, w.conn, cfg, w.pid, w.clock.t)


# -- imports and registration ---------------------------------------------------------


def test_modules_import_in_a_fresh_interpreter():
    proc = subprocess.run([sys.executable, "-c", "import server.modules.magicko"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_handlers_registers_the_three_ids(world):
    w = world()
    assert set(w.h) == {(153, 2015), (153, 2017), (153, 2019)}


def test_below_level_60_refused_327957_in_header(world, reg):
    w = world(level=59, now=at(5, 20, 5))
    for call in (lambda: _elim(w, reg), lambda: _final(w, reg), lambda: _report(w, reg, 0, 0)):
        w.session.reply_status = 0
        res = call()
        assert w.session.reply_status == 327957
        assert res.ListFields() == []
    assert _count(w.conn, "magic") == 0              # refused before any load


# -- 153_2015 ---------------------------------------------------------------------------


def test_elimination_in_group_stage_refused_338128(world, reg, fixed):
    w = world(now=at(5, 15))
    res = _elim(w, reg)
    assert w.session.reply_status == 338128 and not res.HasField("elimination_table")
    for t in (at(4, 12), at(5, 14, 10), at(5, 23)):    # states 0, 1, 99
        _at(w, t)
        _elim(w, reg)
        assert w.session.reply_status == 338128


def test_elimination_at_2010_round_0_played(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    _at(w, at(5, 20, 10))
    res = _elim(w, reg)
    assert w.session.reply_status == 0
    el = res.elimination_table
    assert [r.position for r in el.top_table] == list(range(16))
    assert [r.position for r in el.bottom_table] == list(range(16, 32))
    ko, entrants = _ko(w), _entrants(w)
    assert len(ko["rounds"]) == 1                     # round 1 is at 20:15
    winners = {ko["bracket"].index(i) for i in ko["rounds"][0]}
    cells = list(el.top_table) + list(el.bottom_table)
    assert {r.position for r in cells if r.rank == 16} == winners
    assert {r.position for r in cells if r.rank == 32} == set(range(32)) - winners
    # round 0 pairs (2i, 2i+1): the player wins, else the lower bot rank (more power)
    for i in range(16):
        a, b = ko["bracket"][2 * i], ko["bracket"][2 * i + 1]
        assert ko["rounds"][0][i] == min(a, b, key=lambda x: entrants[x]["rank"])
    # 20:15 = 72000 + 15 x 60
    assert (el.next_match_index, el.next_match_time) == (1, 72900)
    assert (el.morale, el.morale_diamond, el.morale_max) == (0, 2000, 100)


def test_elimination_self_flag_by_owner_and_district_1(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    _at(w, at(5, 18, 5))
    el = _elim(w, reg).elimination_table
    cells = list(el.top_table) + list(el.bottom_table)
    mine = [r for r in cells if r.owner == w.pid and r.district == 1]
    assert len(mine) == 1
    assert mine[0].position == _ko(w)["bracket"].index(0)
    assert (mine[0].red_packets, mine[0].get_red_packet) == (0, False)    # 5 x 0 inspires
    others = [r for r in cells if r.owner != w.pid]
    assert len(others) == 31 and all(r.owner > BOT and r.district == 1 for r in others)
    assert all((r.red_packets, r.red_packets_rest, r.get_red_packet) == (5, 5, True)
               for r in others)


# -- 153_2017 ---------------------------------------------------------------------------


def test_final_info_champion_side(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    _at(w, at(5, 21))                                 # state 5: finalists known, no champion
    fi = _final(w, reg).final_info
    assert w.session.reply_status == 0
    finalists = _ko(w)["rounds"][3]
    entrants = _entrants(w)
    assert (fi.player1, fi.player2) == (_owner(w, entrants, finalists[0]),
                                        _owner(w, entrants, finalists[1]))
    assert fi.champion == 0 and fi.fight_time == 77400     # 21:30
    _at(w, at(5, 21, 30))                             # state 6: the final is fought
    fi = _final(w, reg).final_info
    assert w.session.reply_status == 0
    side = 1 if finalists[0] == 0 else 2              # the dominant player wins
    assert fi.champion == side
    assert (fi.player1 if side == 1 else fi.player2) == w.pid


def test_final_info_before_state_5_refused_338128(world, reg, fixed):
    w = world(now=at(5, 20, 30))
    res = _final(w, reg)
    assert w.session.reply_status == 338128 and not res.HasField("final_info")
    for t in (at(4, 12), at(5, 18, 5), at(5, 23)):     # states 0, 3, 99
        _at(w, t)
        _final(w, reg)
        assert w.session.reply_status == 338128


# -- 153_2019 ---------------------------------------------------------------------------


def test_report_round_0_top_and_bottom(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    _at(w, at(5, 20, 5))
    _load(w, reg, cfg)
    ko, entrants = _ko(w), _entrants(w)
    br = ko["bracket"]
    for screen in (0, 8):                             # top pair (0, 1), bottom pair (16, 17)
        a, b = br[2 * screen], br[2 * screen + 1]
        rep = _report(w, reg, 0, screen)
        assert w.session.reply_status == 0
        assert (rep.attacker_id, rep.defender_id) == (_owner(w, entrants, a),
                                                      _owner(w, entrants, b))
        a_won = ko["rounds"][0][screen] == a
        assert rep.final_result == (1 if a_won else 2)
        assert rep.match_index == 0 and rep.fight_time == 72000
        assert len(rep.attacker_team) == len(rep.defender_team) == 21
        assert len(rep.fight_results) == 3
        assert (rep.attacker_win_times, rep.defender_win_times) == (
            (3, 0) if a_won else (0, 3))              # equal powers per team: 3:0
    own = br.index(0) // 2
    rep = _report(w, reg, 0, own)
    rids = [int(r) for r in rep.reports]
    assert len(rids) == 3 and all(rids)
    types = {r["fight_type"] for r in w.conn.execute(
        "SELECT fight_type FROM fight_reports WHERE id IN (?, ?, ?)", rids)}
    assert types == {32}


def test_report_unplayed_round_has_morale_and_no_reports(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg, morale=30)
    _at(w, at(5, 20, 5))                              # round 0 fought, round 1 at 20:15
    _load(w, reg, cfg)
    ko = _ko(w)
    q = ko["rounds"][0].index(0)                      # the player's slot among the winners
    rep = _report(w, reg, 1, q // 2)
    assert w.session.reply_status == 0
    assert rep.final_result == 0 and len(rep.reports) == 0 and len(rep.fight_results) == 0
    mine_a = q % 2 == 0
    assert (rep.attacker_morale, rep.defender_morale) == ((30, 0) if mine_a else (0, 30))
    assert (rep.attacker_id if mine_a else rep.defender_id) == w.pid
    assert rep.match_index == 1 and rep.fight_time == 72900
    assert len(rep.attacker_team) == len(rep.defender_team) == 21


def test_report_in_state_3_round_0_is_unplayed(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg, morale=20)
    _at(w, at(5, 18, 5))
    _load(w, reg, cfg)
    br = _ko(w)["bracket"]
    p = br.index(0)
    rep = _report(w, reg, 0, p // 2)
    assert w.session.reply_status == 0
    assert rep.final_result == 0 and len(rep.reports) == 0
    assert len(rep.attacker_team) == len(rep.defender_team) == 21
    assert any(t.entry for t in rep.attacker_team) and any(t.entry for t in rep.defender_team)
    assert (rep.attacker_morale, rep.defender_morale) == ((20, 0) if p % 2 == 0 else (0, 20))
    assert rep.fight_time == 72000
    other = (p // 2 + 1) % 16                         # a bot-vs-bot pair, unplayed too
    rep = _report(w, reg, 0, other)
    assert w.session.reply_status == 0
    assert rep.final_result == 0 and (rep.attacker_morale, rep.defender_morale) == (0, 0)


def test_report_in_group_stage_refused_338128(world, reg, fixed):
    w = world(now=at(5, 15))
    _report(w, reg, 0, 0)
    assert w.session.reply_status == 338128
    _at(w, at(5, 14, 10))
    _report(w, reg, 0, 0)
    assert w.session.reply_status == 338128


def test_report_in_signup_reads_the_previous_bracket(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    magic.load(reg, w.conn, cfg, w.pid, at(5, 14))    # formed while joined
    for t in (at(5, 23), at(6, 12)):                  # state 99, then state 0 of 12-12
        _at(w, t)
        rep = _report(w, reg, 0, 8)
        assert w.session.reply_status == 0
        row = w.conn.execute("SELECT * FROM magic WHERE player_id = ?", (w.pid,)).fetchone()
        assert (row["prev_edition"], row["prev_join"]) == (E, 1)
        ko, entrants = _ko(w), _entrants(w)
        a, b = ko["bracket"][16], ko["bracket"][17]
        assert (rep.attacker_id, rep.defender_id) == (_owner(w, entrants, a),
                                                      _owner(w, entrants, b))
        assert rep.final_result == (1 if ko["rounds"][0][8] == a else 2)
        rep = _report(w, reg, 4, 0)                   # the stored final
        assert w.session.reply_status == 0
        assert rep.final_result == (1 if ko["final"]["a_won"] else 2)
        assert w.pid in (rep.attacker_id, rep.defender_id) and len(rep.reports) == 3
    assert _count(w.conn, "magic_editions") == 1      # the review never forms 12-12
    _set(w, prev_join=0)
    _report(w, reg, 0, 8)
    assert w.session.reply_status == 338128


def test_report_in_signup_without_a_previous_edition_refused_338128(world, reg, fixed):
    w = world(now=at(6, 12))
    _report(w, reg, 0, 0)
    assert w.session.reply_status == 338128


def test_report_unplayed_final_refused_338132(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    _at(w, at(5, 21))                                 # state 5: the finalists, no final yet
    res = _report(w, reg, 4, 0)
    assert w.session.reply_status == 338132 and res.ListFields() == []
    _at(w, at(5, 21, 30))
    rep = _report(w, reg, 4, 0)
    assert w.session.reply_status == 0
    assert rep.final_result in (1, 2) and rep.match_index == 4 and rep.fight_time == 77400


def test_report_bad_screen_refused_338132(world, reg, fixed):
    w = world(now=at(5, 20, 5))
    # round 0 has 16 pairs, round 1 8; round 2's pairs are not known at 20:05;
    # the final has screen 0 only; there is no round 5
    for mi, si in ((0, 16), (1, 8), (2, 0), (5, 0)):
        w.session.reply_status = 0
        res = _report(w, reg, mi, si)
        assert w.session.reply_status == 338132, (mi, si)
        assert res.ListFields() == []
    _at(w, at(5, 21, 30))
    _report(w, reg, 4, 1)
    assert w.session.reply_status == 338132


def test_report_bot_vs_bot_has_zero_report_ids(world, reg, fixed):
    w = world(now=at(5, 20, 5))                       # not joined: 128 bots
    rep = _report(w, reg, 0, 0)
    assert w.session.reply_status == 0
    assert rep.final_result in (1, 2) and [int(r) for r in rep.reports] == [0, 0, 0]
    assert len(rep.fight_results) == 3
    assert _count(w.conn, "fight_reports") == 0


# -- transactions (standing rule 9) -----------------------------------------------------


def test_failed_elimination_rolls_back_the_resolution(world, reg, cfg, fixed, monkeypatch):
    w = world()
    _join(w, reg, cfg)
    magic.load(reg, w.conn, cfg, w.pid, at(5, 14))    # formed: 45 group reports
    before = _ed(w)["ko"]
    reports = _count(w.conn, "fight_reports")
    assert reports == 45 and _count(w.conn, "mails") == 0

    def boom(*a, **k):
        raise RuntimeError("view failed")

    monkeypatch.setattr(magic, "elimination", boom)
    _at(w, at(5, 20, 5))                              # load resolves round 0 and mails 101500
    with pytest.raises(RuntimeError):
        _elim(w, reg)
    assert _ed(w)["ko"] == before
    assert _count(w.conn, "fight_reports") == reports
    assert _count(w.conn, "mails") == 0
    assert w.session.outbox == []
    row = w.conn.execute("SELECT * FROM magic WHERE player_id = ?", (w.pid,)).fetchone()
    assert row["group_mailed"] == 0


def test_report_config_fault_raises_and_rolls_back(world, reg, cfg, fixed, monkeypatch):
    w = world()
    _join(w, reg, cfg)
    magic.load(reg, w.conn, cfg, w.pid, at(5, 14))    # formed: 45 group reports
    before = _ed(w)["ko"]
    reports = _count(w.conn, "fight_reports")
    real, calls = magic.ko_round_times, []

    def faulty(*a, **k):
        """The load's resolution reads the times; the report's read is the fault."""
        calls.append(1)
        if len(calls) > 1:
            raise ValueError("variables.MAGIC_ELIMINATION_INTERVAL is corrupt")
        return real(*a, **k)

    monkeypatch.setattr(magic, "ko_round_times", faulty)
    _at(w, at(5, 20, 5))                              # load resolves round 0 and mails 101500
    with pytest.raises(ValueError, match="corrupt"):
        _report(w, reg, 0, 0)
    assert len(calls) == 2
    assert w.session.reply_status == 0               # not answered as a refusal
    assert w.session.outbox == []
    assert _ed(w)["ko"] == before
    assert _count(w.conn, "fight_reports") == reports and _count(w.conn, "mails") == 0


def test_load_mail_queues_mail_arrived(world, reg, cfg, fixed):
    w = world()
    _join(w, reg, cfg)
    magic.load(reg, w.conn, cfg, w.pid, at(5, 14))
    _at(w, at(5, 20, 5))
    _elim(w, reg)
    assert w.session.reply_status == 0
    assert [(s, c) for s, c, _m in w.session.outbox] == [(5, 2008)]


def test_load_pushes_diamond_after_an_auto_inspire(world, reg, cfg, fixed):
    # O-W20-10: the handler's load bought the morale; the client hears the new balance.
    from server.modules import notify
    w = world()
    _join(w, reg, cfg)
    magic.load(reg, w.conn, cfg, w.pid, at(5, 18, 5))       # formed, group mail sent
    w.conn.execute("UPDATE players SET diamond = 31000 WHERE id = ?", (w.pid,))
    _set(w, auto_inspire=1)
    _at(w, at(5, 20, 5))
    _elim(w, reg)
    assert w.session.reply_status == 0
    diamonds = [m for s, c, m in w.session.outbox
                if (s, c) == (5, 2008) and m.ident == notify.IDENT_PLAYER]
    assert [list(m.data) for m in diamonds] == [[1000.0]]
    k, i = _ko(w)["own"][0]
    rec = _ko(w)["matches"][k][i]
    assert rec["morale"][0 if rec["a"] == 0 else 1] == 100
