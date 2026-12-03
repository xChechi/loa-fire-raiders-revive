"""Guild vault (plan B2 Wave 5 B4): 5_2639, 5_2651-5_2669."""

import logging
import math
import random
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import fightreport, gve
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = datetime(2026, 11, 30, 10, 0).timestamp()
WEAK = 100000                      # quality 10, star 1, level 1: power far below the stage
ANGEL = 500000
CH1, CH2 = 6010000, 6020000        # chapter_info type 9, idx 1 and 2
EASY1 = 6011001                    # chapter 1, stage level 1, arg0 1
NPC_HP = 150712                    # npc_info 60101001 / 60101002 max_hp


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
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def world(settings, cfg, reg):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "Stefan", guide_id=0, diamond=10000)
    conn.execute("UPDATE players SET level = 40 WHERE id = ?", (pid,))
    cur = conn.execute(                    # joined the day before, x10029 point 3
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (pid, int(T0) - 86400))
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (cur.lastrowid, pid))
    conn.commit()
    grant_hero(conn, pid, WEAK, quality=10, star=1, level=1)
    grant_angel(conn, pid, ANGEL, level=1, star=1)
    clock = Clock(T0)
    handlers = gve.handlers(reg, settings, conn, cfg, clock=clock, rng=random.Random(7))
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, clock


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _query(reg, world):
    _, _, h, session, _ = world
    return h[(5, 2651)](session, _req(reg, "GuildlevelQueryReq"))


def _fight(reg, world, level=EASY1, heroes=(WEAK,), angel=ANGEL):
    _, _, h, session, _ = world
    units = [angel] + list(heroes) + [0] * (6 - len(heroes))
    return h[(5, 2657)](session, _req(reg, "GuildlevelFightReq", level=level, units=units))


def _gve_row(conn, pid):
    return conn.execute("SELECT * FROM gve WHERE player_id = ?", (pid,)).fetchone()


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _set_progress(conn, pid, level, progress, prize_status=0):
    conn.execute(
        "INSERT OR REPLACE INTO gve_levels (player_id, level, progress, prize_status)"
        " VALUES (?, ?, ?, ?)", (pid, level, progress, prize_status))
    conn.commit()


def _clear_chapter(cfg, conn, pid, chapter):
    for stage in gve.chapter_levels(cfg, chapter):
        _set_progress(conn, pid, int(stage["entry"]), 1.0, 1)


# --- state ---------------------------------------------------------------------

def test_query_without_guild_refused_333569(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _query(reg, world)
    assert "333569" in caplog.text
    assert res.last_chapter == 0 and res.target_chapter == 0
    assert _gve_row(conn, pid) is None
    res.SerializeToString()


def test_query_below_40_refused_327957(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    conn.execute("UPDATE players SET level = 39 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _query(reg, world)
    assert "327957" in caplog.text
    assert res.target_chapter == 0 and _gve_row(conn, pid) is None


def test_first_query_targets_chapter_one(reg, world) -> None:
    conn, pid, _, _, _ = world
    res = _query(reg, world)
    assert (res.last_chapter, res.target_chapter, res.next_chapter) == (CH1, CH1, CH1)
    assert res.progress == 0.0
    # GUILDLEVEL_FIGHT_CNT 5; vip_info 20170 is 0 below VIP 8
    assert (res.remain_fight_cnt, res.max_fight_cnt) == (5, 5)
    assert (res.remain_buy_cnt, res.max_buy_cnt) == (0, 0)
    assert res.guild_role == 1
    assert _gve_row(conn, pid)["chapter"] == CH1
    res.SerializeToString()


def test_chapter_levels_are_4_2_1_of_the_type_9_chapter(reg, cfg, world) -> None:
    levels = gve.chapter_levels(cfg, CH1)
    assert [int(s["entry"]) for s in levels] == [
        6011001, 6011002, 6011003, 6011004, 6012001, 6012002, 6013001]
    _, _, h, session, _ = world
    _query(reg, world)
    res = h[(5, 2653)](session, _req(reg, "GuildlevelChapterQueryReq"))
    assert res.target_chapter == CH1 and res.progress == 0.0 and res.prize_status == 0
    assert [lv.level for lv in res.levels] == [int(s["entry"]) for s in levels]
    assert all(lv.progress == 0.0 and lv.prize_status == 0 for lv in res.levels)


def test_level_query_shows_hp_by_position(reg, cfg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    total = 6 * NPC_HP
    assert gve.stage_hp(cfg, cfg.stage(EASY1)) == total
    # 1.5 units' worth of damage: position 1 dead, position 2 at half
    _set_progress(conn, pid, EASY1, 1.5 * NPC_HP / total)
    res = h[(5, 2655)](session, _req(reg, "GuildlevelLevelQueryReq", level=EASY1))
    status = res.fight_status[0].status
    assert [s.position for s in status] == [1, 2, 3, 4, 5, 6]
    assert status[0].died and status[0].hp == 0
    assert not status[1].died and status[1].hp == NPC_HP // 2 + NPC_HP % 2
    assert all(s.max_hp == NPC_HP for s in status)
    assert [s.hp for s in status[2:]] == [NPC_HP] * 4
    assert res.cd == int(datetime(2026, 12, 1, 5, 0).timestamp() - T0)
    assert (res.remain_fight_cnt, res.max_fight_cnt) == (5, 5)
    # a level outside today's chapter answers cd 0 ("关卡已重置", x10039)
    other = h[(5, 2655)](session, _req(reg, "GuildlevelLevelQueryReq", level=6021001))
    assert other.cd == 0 and len(other.fight_status) == 0


# --- the fight -------------------------------------------------------------------

def test_damage_clamped_and_seeded() -> None:
    rng = random.Random(3)
    u = random.Random(3).uniform(0.9, 1.1)
    assert gve.estimate_damage(1000, 1, 100, rng) == math.ceil(1000 * 0.05 * u)
    u = random.Random(4).uniform(0.9, 1.1)
    assert gve.estimate_damage(1000, 500, 100, random.Random(4)) == math.ceil(1000 * 1.0 * u)
    u = random.Random(5).uniform(0.9, 1.1)
    assert gve.estimate_damage(1000, 30, 100, random.Random(5)) == math.ceil(1000 * 0.3 * u)
    # 100 damage make 1 point, times the stage's arg0 (x10027, BattleFactoryGVEAuto.lua:49)
    assert gve.score_of(12345, 1.6) == 197


def test_fight_uses_one_of_5(reg, cfg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    res = _fight(reg, world)
    total = gve.stage_hp(cfg, cfg.stage(EASY1))
    u = random.Random(7).uniform(0.9, 1.1)
    assert res.damage == math.ceil(total * 0.05 * u)
    assert res.rate == 1.0 and res.score == gve.score_of(res.damage, 1.0)
    assert res.prize_status == 0 and res.chapter_prize_status == 0
    # the battle reward: stage invisible_drops 1610100 = 100 gve_money
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(70, 0, 100)]
    assert _player(conn, pid)["gve_money"] == 100
    assert len(res.fights) == 1
    rid = int(res.fights[0].reporter_id)
    report = h_report(reg, cfg, world, rid)
    assert report.fight_type == gve.FIGHT_TYPE_GVE == 20
    attacker, defender = report.teams[0].team, report.teams[1].team
    assert [u.refer for u in attacker.units] == [WEAK, ANGEL]
    assert [u.type for u in defender.units] == [3] * 6
    row = _gve_row(conn, pid)
    assert (row["used"], row["best_score"], row["total_score"]) == (1, res.score, res.score)
    level = conn.execute("SELECT * FROM gve_levels WHERE player_id = ? AND level = ?",
                         (pid, EASY1)).fetchone()
    assert level["progress"] == pytest.approx(res.damage / total)
    assert _query(reg, world).remain_fight_cnt == 4
    for _ in range(4):
        _fight(reg, world)
    assert _gve_row(conn, pid)["used"] == 5


def h_report(reg, cfg, world, rid):
    conn, _, _, session, _ = world
    h = fightreport.handlers(reg, Settings(
        stock_dir=STOCK, db_path=Path("unused.db"), host="127.0.0.1", bind="127.0.0.1",
        port=0, username="stefan", guide_id=0), conn, cfg)
    return h[(211, 2251)](session, _req(reg, "FightReporterReq", reporter_id=rid))


def test_sixth_fight_refused_338024(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    conn.execute("UPDATE gve SET used = 5 WHERE player_id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world)
    assert "338024" in caplog.text
    assert _gve_row(conn, pid)["used"] == 5
    _assert_inert(reg, cfg, world, res)


def _assert_inert(reg, cfg, world, res, level=EASY1, attacker_refers=(WEAK, ANGEL)):
    """A refused 5_2657 answers one inert report (GVELevelLine.lua:112 reads
    msg.fights[1].reporter_id on every answer): no damage, score, prize or
    progress, the fielded team against the level's npcs at full HP."""
    conn, pid, _, _, _ = world
    assert (res.damage, res.score, res.prize_status, res.chapter_prize_status) == (0, 0, 0, 0)
    assert len(res.prizes) == 0 and len(res.fights) == 1
    fight = res.fights[0]
    assert (fight.fight_result, fight.score) == (0, 0)
    report = h_report(reg, cfg, world, int(fight.reporter_id))
    assert report.fight_type == gve.FIGHT_TYPE_GVE
    assert (report.fight_result, report.fight_score) == (0, 0)
    attacker, defender = report.teams[0].team, report.teams[1].team
    assert [u.refer for u in attacker.units] == list(attacker_refers)
    if level is None:
        assert len(defender.units) == 0
    else:
        full = [top for _p, _r, _hp, top in gve.hp_left(cfg, cfg.stage(level), 0.0)]
        assert [u.unit.max_hp for u in defender.units] == full
    assert _player(conn, pid)["gve_money"] == 0
    assert conn.execute("SELECT count(*) FROM gve_levels").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM fight_reports").fetchone()[0] == 1
    res.SerializeToString()


def test_fight_with_unowned_hero_refused_327941(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world, heroes=(101000,))
    assert "327941" in caplog.text
    assert _gve_row(conn, pid)["used"] == 0
    # the unowned hero is left out of the inert report
    _assert_inert(reg, cfg, world, res, attacker_refers=(ANGEL,))


def test_fight_with_bad_lineup_refused_338030(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world, heroes=(WEAK, WEAK))
    assert "338030" in caplog.text and _gve_row(conn, pid)["used"] == 0
    _assert_inert(reg, cfg, world, res, attacker_refers=(WEAK, ANGEL))


def test_fight_with_unowned_angel_refused_328457(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world, angel=ANGEL + 1)
    assert "328457" in caplog.text and _gve_row(conn, pid)["used"] == 0
    _assert_inert(reg, cfg, world, res, attacker_refers=(WEAK,))


def test_fight_level_outside_the_chapter_refused_inert(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world, level=6021001)
    assert "327681" in caplog.text and _gve_row(conn, pid)["used"] == 0
    _assert_inert(reg, cfg, world, res, level=6021001)
    # a level that is no stage at all: an empty defender team
    conn.execute("DELETE FROM fight_reports")
    conn.commit()
    res = _fight(reg, world, level=1)
    _assert_inert(reg, cfg, world, res, level=None)


def test_fight_without_guild_refused_333569_inert(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world)
    assert "333569" in caplog.text and _gve_row(conn, pid) is None
    _assert_inert(reg, cfg, world, res)


def test_fight_below_40_refused_327957_inert(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    conn.execute("UPDATE players SET level = 39 WHERE id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world)
    assert "327957" in caplog.text and _gve_row(conn, pid) is None
    _assert_inert(reg, cfg, world, res)


def test_level_at_full_progress_pays_once(reg, cfg, world, caplog) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    total = gve.stage_hp(cfg, cfg.stage(EASY1))
    _set_progress(conn, pid, EASY1, 1 - 10 / total)       # 10 hp left
    res = _fight(reg, world)
    assert res.damage == 10 and res.prize_status == 1
    # the last hit doubles the battle reward (x10027 point 4)
    assert [(p.category, p.amount) for p in res.prizes] == [(70, 200)]
    assert _player(conn, pid)["gve_money"] == 200
    # a cleared level cannot be fought again
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        again = _fight(reg, world)
    assert "cleared" in caplog.text and again.damage == 0 and len(again.prizes) == 0
    assert [(f.fight_result, f.score) for f in again.fights] == [(0, 0)]
    assert _player(conn, pid)["gve_money"] == 200
    # the level prize: stage visible_drops 1620110 = 40 gve_money, once
    claim = h[(5, 2661)](session, _req(reg, "GuildlevelCheckLevelPrizeReq", level=EASY1))
    claim.SerializeToString()
    assert _player(conn, pid)["gve_money"] == 240
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        h[(5, 2661)](session, _req(reg, "GuildlevelCheckLevelPrizeReq", level=EASY1))
    assert "337017" in caplog.text and _player(conn, pid)["gve_money"] == 240
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        h[(5, 2661)](session, _req(reg, "GuildlevelCheckLevelPrizeReq", level=6011002))
    assert "330245" in caplog.text


def test_all_level_prizes_at_once(reg, cfg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    _set_progress(conn, pid, 6011001, 1.0, 1)
    _set_progress(conn, pid, 6012001, 1.0, 1)
    _set_progress(conn, pid, 6013001, 1.0, 2)
    res = h[(5, 2639)](session, _req(reg, "GuildlevelCheckLevelsPrizeReq"))
    # 1620110 = 40 and 1620120 = 68 gve_money; the claimed one is skipped
    assert sorted(p.amount for p in res.prizes) == [40, 68]
    assert _player(conn, pid)["gve_money"] == 108
    statuses = {r["level"]: r["prize_status"] for r in conn.execute(
        "SELECT level, prize_status FROM gve_levels WHERE player_id = ?", (pid,))}
    assert statuses == {6011001: 2, 6012001: 2, 6013001: 2}


def test_clearing_the_last_level_clears_the_chapter(reg, cfg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    levels = [int(s["entry"]) for s in gve.chapter_levels(cfg, CH1)]
    for entry in levels[:-1]:
        _set_progress(conn, pid, entry, 1.0, 2)
    total = gve.stage_hp(cfg, cfg.stage(levels[-1]))
    _set_progress(conn, pid, levels[-1], 1 - 5 / total)
    res = _fight(reg, world, level=levels[-1])
    assert res.prize_status == 1 and res.chapter_prize_status == 1
    state = _query(reg, world)
    assert state.progress == 1.0
    assert (state.target_chapter, state.last_chapter, state.next_chapter) == (CH1, CH2, CH2)


# --- buying fights -----------------------------------------------------------------

def test_buy_tiers_and_vip_cap(reg, world, caplog) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    buy = lambda n: h[(5, 2659)](session, _req(reg, "GuildlevelBuyCntReq", buy_cnt=n))
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = buy(1)                                  # VIP 0: vip_info 20170 is 0
    assert "338021" in caplog.text and (res.remain_buy_cnt, res.max_buy_cnt) == (0, 0)
    conn.execute("UPDATE players SET vip = 8 WHERE id = ?", (pid,))
    conn.commit()
    # GUILDLEVEL_BUY_CNT_COST 300|2,600|2,1000|2,...: buys 1-2 300, 3-4 600, 5 1000
    res = buy(3)
    assert (res.remain_buy_cnt, res.max_buy_cnt) == (17, 20)
    assert _player(conn, pid)["diamond"] == 10000 - 300 - 300 - 600
    res = buy(2)
    assert _player(conn, pid)["diamond"] == 8800 - 600 - 1000
    assert _gve_row(conn, pid)["bought"] == 5
    assert _query(reg, world).remain_fight_cnt == 10
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = buy(16)
    assert "338021" in caplog.text and _gve_row(conn, pid)["bought"] == 5
    conn.execute("UPDATE players SET diamond = 100 WHERE id = ?", (pid,))
    conn.commit()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = buy(1)
    assert "327938" in caplog.text and res.remain_buy_cnt == 15
    assert _gve_row(conn, pid)["bought"] == 5


# --- chapters, boxes, rank, the day ---------------------------------------------------

def test_change_to_cleared_chapter_refused_338007(reg, cfg, world, caplog) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    change = lambda c: h[(5, 2669)](session, _req(reg, "GuildlevelChangeChapterReq", chapter=c))
    _clear_chapter(cfg, conn, pid, CH1)
    change(CH2).SerializeToString()                   # the next chapter: nothing to change
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        change(CH1)
    assert "338007" in caplog.text
    # O-W10-8 in the header (run 25a d1: 338007 floats, no d00151)
    assert session.reply_status == 338007
    assert _gve_row(conn, pid)["chapter"] == CH1
    session.reply_status = 0                          # the dispatcher clears it per reply
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        change(6030000)
    assert "327681" in caplog.text
    assert session.reply_status == 327681


def test_change_to_the_next_chapter_sets_no_header_status(reg, cfg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    res = h[(5, 2669)](session, _req(reg, "GuildlevelChangeChapterReq", chapter=CH2))
    assert session.reply_status == 0
    res.SerializeToString()


def test_chapter_box_once_after_clear(reg, cfg, world, caplog) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    query = lambda: h[(5, 2663)](session, _req(reg, "GuildlevelQueryChapterPrizeReq"))
    pick = lambda p: h[(5, 2665)](session, _req(reg, "GuildlevelCheckChapterPrizeReq", position=p))
    assert query().prize_status == 0
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        pick(3)
    assert "330245" in caplog.text
    _clear_chapter(cfg, conn, pid, CH1)
    state = query()
    assert state.prize_status == 1 and len(state.prizes) == 0 and state.cd > 0
    res = pick(3)
    category, refer, amount = cfg.guildlevel_prize(res.entry)
    state = query()
    assert state.prize_status == 2
    assert [(p.entry, p.position, p.player_id, p.player_name) for p in state.prizes] == [
        (res.entry, 3, pid, "Stefan")]
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        pick(4)
    assert "337017" in caplog.text
    assert conn.execute("SELECT count(*) FROM gve_chapter_prizes").fetchone()[0] == 1


def test_rank_lists_only_the_player(reg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    fought = _fight(reg, world)
    rank = lambda t: h[(5, 2667)](session, _req(reg, "GuildlevelQueryRankReq", rank_type=t))
    for t in (0, 1, 3):
        res = rank(t)
        assert [r.id for r in res.rank_lists] == [pid]
        assert res.rank == 1 and res.rank_lists[0].rank == 1
        assert list(res.values) == [fought.score]
        assert list(res.rank_lists[0].values) == [fought.score]
        assert res.rank_lists[0].guild_name == "Lions"
        res.SerializeToString()
    progress = rank(2)
    assert list(progress.values)[0] == CH1 and 0 < list(progress.values)[1] < 1


def test_day_roll_mails_scores_and_advances_a_cleared_chapter(reg, cfg, world) -> None:
    conn, pid, h, session, clock = world
    _query(reg, world)
    _fight(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    clock.now = datetime(2026, 12, 1, 6, 0).timestamp()
    state = _query(reg, world)
    assert (state.target_chapter, state.last_chapter) == (CH2, CH2)
    assert state.remain_fight_cnt == 5 and state.progress == 0.0
    row = _gve_row(conn, pid)
    assert (row["used"], row["bought"], row["best_score"], row["total_score"]) == (0, 0, 0, 0)
    assert conn.execute("SELECT count(*) FROM gve_levels").fetchone()[0] == 0
    mails = [r["entry"] for r in conn.execute(
        "SELECT entry FROM mails WHERE player_id = ? ORDER BY id", (pid,))]
    assert mails == [100350, 100360]
    # a second query the same day mails nothing more
    _query(reg, world)
    assert conn.execute("SELECT count(*) FROM mails").fetchone()[0] == 2


# --- a failing grant rolls the staged state back (the dispatcher never does) -------

class GrantFailure(Exception):
    pass


def _raise(*_a, **_k):
    raise GrantFailure("test failure")


def test_level_prize_failing_grant_stays_claimable(reg, world, monkeypatch) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    _set_progress(conn, pid, EASY1, 1.0, 1)
    monkeypatch.setattr(gve.item, "grant_prizes", _raise)
    with pytest.raises(GrantFailure):
        h[(5, 2661)](session, _req(reg, "GuildlevelCheckLevelPrizeReq", level=EASY1))
    with pytest.raises(GrantFailure):
        h[(5, 2639)](session, _req(reg, "GuildlevelCheckLevelsPrizeReq"))
    conn.commit()                                  # the next handler's commit
    assert conn.execute("SELECT prize_status FROM gve_levels WHERE player_id = ? AND level = ?",
                        (pid, EASY1)).fetchone()[0] == 1


def test_fight_failing_grant_writes_nothing(reg, world, monkeypatch) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    monkeypatch.setattr(gve.item, "grant_prizes", _raise)
    with pytest.raises(GrantFailure):
        _fight(reg, world)
    conn.commit()
    assert _gve_row(conn, pid)["used"] == 0 and _gve_row(conn, pid)["total_score"] == 0
    assert conn.execute("SELECT count(*) FROM gve_levels").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM fight_reports").fetchone()[0] == 0


def test_box_pick_failing_grant_stays_pickable(reg, cfg, world, monkeypatch) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    monkeypatch.setattr(gve.item, "grant_prizes", _raise)
    with pytest.raises(GrantFailure):
        h[(5, 2665)](session, _req(reg, "GuildlevelCheckChapterPrizeReq", position=3))
    conn.commit()
    assert conn.execute("SELECT count(*) FROM gve_chapter_prizes").fetchone()[0] == 0


# --- the training dummy (Wave 10 B3, O-W10-6; run 25a d2) -------------------------

DUMMY1 = 6990100                   # chapter_info 6010000.relation_chapter, 训练假人
DUMMY_NPC_HP = 2000000000          # npc_info 60109000 max_hp


def _chapter_query(reg, world):
    _, _, h, session, _ = world
    return h[(5, 2653)](session, _req(reg, "GuildlevelChapterQueryReq"))


def _stage_power(reg, cfg, stage):
    return gve.bots.power([
        gve.hero.build_npc_fight_unit(reg, cfg, int(r["entry"]), p)
        for p, r in gve.stage_npcs(cfg, stage)])


def test_dummy_stage_is_the_relation_chapters_level_0_stage(cfg) -> None:
    dummy = gve.dummy_stage(cfg, CH1)
    assert int(dummy["entry"]) == DUMMY1 and int(dummy["level"]) == 0
    assert float(dummy["arg0"]) == 1.0 and int(dummy["invisible_drops"]) == 1610100
    assert int(gve.dummy_stage(cfg, CH2)["entry"]) == 6990200


def test_chapter_query_lists_the_dummy_after_the_chapter_is_passed(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    res = _chapter_query(reg, world)
    levels = [int(s["entry"]) for s in gve.chapter_levels(cfg, CH1)]
    assert [lv.level for lv in res.levels] == levels + [DUMMY1]
    dummy = res.levels[-1]
    assert (dummy.progress, dummy.prize_status) == (0.0, 0)
    res.SerializeToString()


def test_chapter_query_has_no_dummy_before(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    levels = gve.chapter_levels(cfg, CH1)
    for stage in levels[:-1]:
        _set_progress(conn, pid, int(stage["entry"]), 1.0, 1)
    res = _chapter_query(reg, world)
    assert DUMMY1 not in [lv.level for lv in res.levels] and len(res.levels) == 7


def test_level_query_of_the_dummy_shows_full_hp(reg, cfg, world) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    res = h[(5, 2655)](session, _req(reg, "GuildlevelLevelQueryReq", level=DUMMY1))
    assert (res.progress, res.prize_status) == (0.0, 0)
    assert res.cd == int(datetime(2026, 12, 1, 5, 0).timestamp() - T0)
    status = res.fight_status[0].status
    assert [s.position for s in status] == [1, 2, 3, 4, 5, 6]
    assert all(s.hp == s.max_hp == DUMMY_NPC_HP and not s.died for s in status)
    res.SerializeToString()


def test_dummy_fight_uses_an_attempt_and_pays_score_and_battle_reward(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    res = _fight(reg, world, level=DUMMY1)
    assert res.damage > 0 and res.rate == 1.0
    assert res.score == gve.score_of(res.damage, 1.0)
    assert (res.prize_status, res.chapter_prize_status) == (0, 0)
    # invisible_drops 1610100 = 100 gve_money, never doubled (the dummy never dies)
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [(70, 0, 100)]
    assert _player(conn, pid)["gve_money"] == 100
    assert [(f.fight_result, f.score) for f in res.fights] == [(0, res.score)]
    row = _gve_row(conn, pid)
    assert (row["used"], row["best_score"], row["total_score"]) == (1, res.score, res.score)
    assert conn.execute("SELECT count(*) FROM gve_levels WHERE level = ?",
                        (DUMMY1,)).fetchone()[0] == 0
    report = h_report(reg, cfg, world, int(res.fights[0].reporter_id))
    assert report.fight_type == gve.FIGHT_TYPE_GVE and report.fight_result == 0
    defender = report.teams[1].team
    assert [u.unit.max_hp for u in defender.units] == [DUMMY_NPC_HP] * 6
    # a second dummy fight: another attempt, the total grows
    again = _fight(reg, world, level=DUMMY1)
    row = _gve_row(conn, pid)
    assert row["used"] == 2 and row["total_score"] == res.score + again.score
    res.SerializeToString()


def test_dummy_damage_is_the_hard_level_estimate(reg, cfg, world, monkeypatch) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    seen = []
    real = gve.estimate_damage

    def spy(hp, power, stage_power, rng):
        seen.append((hp, power, stage_power))
        return real(hp, power, stage_power, rng)

    monkeypatch.setattr(gve, "estimate_damage", spy)
    res = _fight(reg, world, level=DUMMY1)
    hard = gve.chapter_levels(cfg, CH1)[-1]
    assert int(hard["entry"]) == 6013001
    [(hp, power, stage_power)] = seen
    assert hp == gve.stage_hp(cfg, hard) and stage_power == _stage_power(reg, cfg, hard)
    # the fixture's rng Random(7): the fight is its first draw
    assert res.damage == real(hp, power, stage_power, random.Random(7))
    report = h_report(reg, cfg, world, int(res.fights[0].reporter_id))
    assert report.teams[1].team.fightAbility == stage_power


def test_dummy_before_the_chapter_is_passed_refused_inert_327681(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world, level=DUMMY1)
    assert "327681" in caplog.text and _gve_row(conn, pid)["used"] == 0
    _assert_inert(reg, cfg, world, res, level=DUMMY1)


def test_dummy_level_prize_refused_330245(reg, cfg, world, caplog) -> None:
    conn, pid, h, session, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    _fight(reg, world, level=DUMMY1)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        h[(5, 2661)](session, _req(reg, "GuildlevelCheckLevelPrizeReq", level=DUMMY1))
    assert "330245" in caplog.text and _player(conn, pid)["gve_money"] == 100


def test_dummy_fight_without_attempts_refused_338024(reg, cfg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    conn.execute("UPDATE gve SET used = 5 WHERE player_id = ?", (pid,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world, level=DUMMY1)
    assert "338024" in caplog.text
    assert (res.damage, res.score, len(res.prizes), len(res.fights)) == (0, 0, 0, 1)
    row = _gve_row(conn, pid)
    assert (row["used"], row["total_score"]) == (5, 0)
    assert _player(conn, pid)["gve_money"] == 0


def test_failed_dummy_fight_rolls_back(reg, cfg, world, monkeypatch) -> None:
    conn, pid, _, session, _ = world
    _query(reg, world)
    _clear_chapter(cfg, conn, pid, CH1)
    before = list(session.outbox)
    monkeypatch.setattr(gve.item, "grant_prizes", _raise)
    with pytest.raises(GrantFailure):
        _fight(reg, world, level=DUMMY1)
    conn.commit()                                  # the next handler's commit
    row = _gve_row(conn, pid)
    assert (row["used"], row["best_score"], row["total_score"]) == (0, 0, 0)
    assert conn.execute("SELECT count(*) FROM fight_reports").fetchone()[0] == 0
    assert session.outbox == before


# --- the join day (Wave 10 B3, O-W10-7; run 25a d3: header refusal) -----------------

def _set_created(conn, pid, ts):
    conn.execute("UPDATE guilds SET created = ? WHERE owner = ?", (int(ts), pid))
    conn.commit()


def test_fight_on_the_join_day_refused_338008(reg, world, caplog) -> None:
    conn, pid, _, session, _ = world
    _query(reg, world)
    _set_created(conn, pid, T0 - 3600)                # 09:00 the same day
    before = list(session.outbox)
    with caplog.at_level(logging.WARNING, logger="loa.gve"):
        res = _fight(reg, world)
    assert "338008" in caplog.text
    assert session.reply_status == 338008             # GuildlevelFightRes has no status
    assert (res.damage, res.score, len(res.prizes), len(res.fights)) == (0, 0, 0, 0)
    assert _gve_row(conn, pid)["used"] == 0
    assert conn.execute("SELECT count(*) FROM fight_reports").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM gve_levels").fetchone()[0] == 0
    assert session.outbox == before
    res.SerializeToString()


def test_fight_the_day_after_joining_is_allowed(reg, world) -> None:
    conn, pid, _, session, _ = world
    _query(reg, world)
    _set_created(conn, pid, datetime(2026, 11, 29, 23, 0).timestamp())
    res = _fight(reg, world)
    assert session.reply_status == 0
    assert res.damage > 0 and len(res.fights) == 1 and _gve_row(conn, pid)["used"] == 1


def test_join_day_rolls_at_05(reg, world) -> None:
    conn, pid, _, session, clock = world
    _set_created(conn, pid, datetime(2026, 11, 30, 4, 30).timestamp())
    clock.now = datetime(2026, 11, 30, 6, 0).timestamp()
    _query(reg, world)
    res = _fight(reg, world)
    assert session.reply_status == 0
    assert res.damage > 0 and _gve_row(conn, pid)["used"] == 1
