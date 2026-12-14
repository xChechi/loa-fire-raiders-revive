"""Ancient arena (远古斗技场, 7_3029-7_3049): three line-ups against bots."""

import json
import logging
import random
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import bots, fightreport, toparena
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
# 10:00 local: inside the 9:00-21:00 coin window.
T0 = int(datetime(2026, 11, 30, 10, 0).timestamp())
ANGELS = (500000, 600000, 700000)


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


def _heroes(cfg, n):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def world(settings, cfg, reg):
    """A level-60 player with 15 heroes and 3 angels at `hero_level`."""

    def make(hero_level=60, player_level=60, diamond=10000):
        conn = connect(settings.db_path)
        pid = create_player(conn, "stefan", "stefan", guide_id=0, diamond=diamond)
        conn.execute("UPDATE players SET level = ?, arena_seed = 3 WHERE id = ?",
                     (player_level, pid))
        conn.commit()
        for entry in _heroes(cfg, 15):
            quality = int(cfg.hero_qualities(entry)[0]["quality"])
            grant_hero(conn, pid, entry, quality, star=1, level=hero_level)
        for a in ANGELS:
            grant_angel(conn, pid, a, level=1, star=1)
        clock = Clock(T0)
        handlers = toparena.handlers(reg, settings, conn, cfg,
                                     rng=random.Random(5), clock=clock)
        session = Session(writer=None, peer="t", bound_port=0)
        session.player_id = pid
        return conn, pid, handlers, session, clock

    return make


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _lineups(cfg, per_team=5):
    entries = _heroes(cfg, 15)
    out = []
    for k in range(3):
        heros = entries[k * 5:k * 5 + per_team] + [0] * (6 - per_team)
        out.append({"heros": heros, "angel": ANGELS[k]})
    return out


def _fight(reg, handlers, session, enemy, lineups):
    req = _req(reg, "TopArenaFightReq", player_id=enemy.player_id, rank=enemy.rank,
               player_type=enemy.player_type)
    for lu in lineups:
        f = req.lineup.add()
        f.heros.extend(lu["heros"])
        f.angel = lu["angel"]
    return handlers[(7, 3035)](session, req)


def _join(reg, handlers, session):
    return handlers[(7, 3029)](session, _req(reg, "TopArenaJoinReq"))


def _row(conn, pid):
    return conn.execute("SELECT * FROM top_arena WHERE player_id = ?", (pid,)).fetchone()


def test_join_below_60_refused(reg, cfg, world, caplog) -> None:
    conn, pid, handlers, session, _ = world(player_level=59)
    with caplog.at_level(logging.WARNING, logger="loa.toparena"):
        res = _join(reg, handlers, session)
    assert "327957" in caplog.text
    assert _row(conn, pid) is None
    assert list(res.enemy) == []
    res.SerializeToString()
    fight = _fight(reg, handlers, session, bots.bot(reg, cfg, conn, pid, 1900),
                   _lineups(cfg))
    assert fight.status == 327957
    assert _row(conn, pid) is None


def test_first_join_starts_at_2001_with_three_empty_lineups(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world()
    res = _join(reg, handlers, session)
    assert (res.rank, res.max_rank) == (bots.LADDER + 1, bots.LADDER + 1)
    assert (res.daily_count, res.paid_count, res.cd_time, res.refresh_count) == (0, 0, 0, 0)
    assert len(res.lineup) == 3
    for lu in res.lineup:
        assert [h.entry for h in lu.heros] == [0] * 6
        assert lu.HasField("angel") and lu.angel.entry == 0
    # O-W5-2 factors 0.95, 0.9, 0.8, 0.7 of 2001.
    assert [e.rank for e in res.enemy] == [1900, 1800, 1600, 1400]
    for e in res.enemy:
        assert e.player_id == bots.BOT_OBJ_BASE + e.rank and e.player_type == bots.PLAYER_TYPE_BOT
        assert len(e.lineup) == 3
        assert all(len(lu.heros) == 5 for lu in e.lineup)
        assert e.ability == sum(lu.ability for lu in e.lineup) // 3
    # Three distinct teams: line-up k is the bot of the neighbouring rank.
    first = res.enemy[0]
    assert len({tuple(h.entry for h in lu.heros) for lu in first.lineup}) == 3
    assert [lu.ability for lu in first.lineup] == [
        bots.bot(reg, cfg, conn, pid, r).power for r in (1900, 1901, 1902)
    ]
    row = _row(conn, pid)
    assert (row["rank"], row["best_rank"], row["coins_at"]) == (2001, 2001, T0)
    res.SerializeToString()


def test_three_lineups_saved(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world()
    _join(reg, handlers, session)
    req = _req(reg, "TopArenaAdjustRoleReq")
    for lu in _lineups(cfg, per_team=2):
        x = req.lineups.add()
        x.heros.extend(lu["heros"])
        x.angel = lu["angel"]
    handlers[(7, 3043)](session, req).SerializeToString()
    assert json.loads(_row(conn, pid)["lineups"]) == _lineups(cfg, per_team=2)
    res = _join(reg, handlers, session)
    entries = _heroes(cfg, 15)
    assert [h.entry for h in res.lineup[1].heros] == entries[5:7] + [0] * 4
    assert res.lineup[1].angel.entry == ANGELS[1]
    # the angel's power counts too (owner ruling 14-12-2026, angel.ability; was 0)
    assert res.lineup[1].angel.ability == 35       # level 1, star 1, three level-1 slots
    assert res.lineup[1].ability == sum(h.ability for h in res.lineup[1].heros) + 35
    assert res.lineup[1].heros[0].level == 60


def test_lineup_with_unowned_hero_or_repeat_changes_nothing(reg, cfg, world, caplog) -> None:
    conn, pid, handlers, session, _ = world()
    _join(reg, handlers, session)
    bad = _lineups(cfg)
    bad[0]["heros"][0] = 999999
    repeat = _lineups(cfg)
    repeat[1]["heros"][0] = repeat[0]["heros"][0]
    no_angel = _lineups(cfg)
    no_angel[2]["angel"] = 0
    for lineups, code in ((bad, "327941"), (repeat, "338030"), (no_angel, "338030")):
        req = _req(reg, "TopArenaAdjustRoleReq")
        for lu in lineups:
            x = req.lineups.add()
            x.heros.extend(lu["heros"])
            x.angel = lu["angel"]
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="loa.toparena"):
            handlers[(7, 3043)](session, req)
        assert code in caplog.text
        assert _row(conn, pid)["lineups"] == ""
    # A fight with the empty default line-ups is refused 338030.
    res = _join(reg, handlers, session)
    empty = [{"heros": [0] * 6, "angel": 0}] * 3
    assert _fight(reg, handlers, session, res.enemy[0], empty).status == 338030
    assert _row(conn, pid)["daily_count"] == 0


def test_fight_makes_three_reports(reg, cfg, world) -> None:
    conn, pid, handlers, session, clock = world()
    enemy = _join(reg, handlers, session).enemy[0]
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    assert res.status == 0 and res.is_refresh == 0
    assert len(res.fight_result) == 3 and len(res.reported_id) == 3
    fr = fightreport.handlers(reg, None, conn, cfg)
    for k, rid in enumerate(res.reported_id):
        rep = fr[(211, 2251)](session, _req(reg, "FightReporterReq", reporter_id=rid))
        assert rep.status == 0
        assert rep.fight_type == toparena.FIGHT_TYPE_TOP_ARENA == 16
        assert rep.fight_result == res.fight_result[k]
        assert rep.fight_score == (3 if res.fight_result[k] else 0)
        att, dfd = rep.teams[0].team, rep.teams[1].team
        assert att.id == pid
        assert sorted(u.position for u in att.units) == [0, 1, 2, 3, 4, 5]
        assert sorted(u.position for u in dfd.units) == [0, 1, 2, 3, 4, 5]
    # 21 slots a side: per team the angel, then hero slots 1..6.
    assert len(res.attackers) == len(res.defenders) == 21
    assert len(res.attacker_models) == len(res.defender_models) == 21
    entries = _heroes(cfg, 15)
    for k in range(3):
        angel = res.attackers[k * 7]
        assert angel.L32 == ANGELS[k] and angel.H32 >> 24 == 1
        assert [res.attackers[k * 7 + j].L32 for j in range(1, 7)] == entries[k * 5:k * 5 + 5] + [0]
        hero = res.attackers[k * 7 + 1]
        assert hero.H32 & 0xFF == 60 and hero.H32 >> 24 == 0
    row = _row(conn, pid)
    assert row["daily_count"] == 1
    assert row["cd_until"] == T0 + int(cfg.variable("TOP_ARENA_ATTACK_CD"))
    rec = conn.execute("SELECT * FROM top_arena_records WHERE player_id = ?", (pid,)).fetchall()
    assert len(rec) == 1
    assert json.loads(rec[0]["reporters"]) == [int(r) for r in res.reported_id]
    assert json.loads(rec[0]["results"]) == list(res.fight_result)
    res.SerializeToString()


def test_fight_counts_the_heroes_runes(reg, cfg, world) -> None:
    """A level-1 rune idx 0 adds max hp (test_angeltrial.py); the ancient
    arena builds its units with the runes like the arena (arena.py:281-284)."""
    from server.db import heroes_of
    from server.modules import hero, team
    conn, pid, handlers, session, _ = world()
    first = _heroes(cfg, 1)[0]
    conn.execute(
        "INSERT INTO runes (player_id, hero, idx, level, rune_val) VALUES (?, ?, 0, 1, 0)",
        (pid, first),
    )
    conn.commit()
    row = next(r for r in heroes_of(conn, pid) if int(r["entry"]) == first)
    bare = team.build_fight_unit(reg, cfg, row, 1, conn=conn)
    own = team.build_fight_unit(reg, cfg, row, 1, runes=hero.runes_of(conn, row), conn=conn)
    assert own.unit.max_hp > bare.unit.max_hp
    enemy = _join(reg, handlers, session).enemy[0]
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    fr = fightreport.handlers(reg, None, conn, cfg)
    rep = fr[(211, 2251)](session, _req(reg, "FightReporterReq", reporter_id=res.reported_id[0]))
    (unit,) = [u for u in rep.teams[0].team.units if u.refer == first]
    assert unit.unit.max_hp == own.unit.max_hp


def _decided(reg, cfg, conn, pid, enemy_rank, lineups):
    """The rule the module must follow: attacker power >= the bot line-up's."""
    from server.db import angels_of, heroes_of
    from server.modules import team
    rows = {int(r["entry"]): r for r in heroes_of(conn, pid)}
    angels = {int(r["angel_entry"]): r for r in angels_of(conn, pid)}
    out = []
    for k, lu in enumerate(lineups):
        units = [team.build_fight_unit(reg, cfg, rows[e], slot + 1, conn=conn)
                 for slot, e in enumerate(lu["heros"]) if e]
        units.append(fightreport.angel_unit(reg, cfg, angels[lu["angel"]]))
        r = enemy_rank + k if enemy_rank + k <= bots.LADDER else enemy_rank - k
        out.append(1 if bots.power(units) >= bots.bot(reg, cfg, conn, pid, r).power else 0)
    return out


def test_stronger_attacker_wins_two_of_three_and_takes_the_rank(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=100)
    enemy = _join(reg, handlers, session).enemy[0]
    expected = _decided(reg, cfg, conn, pid, enemy.rank, _lineups(cfg))
    assert sum(expected) >= 2, "fixture: level-100 heroes should beat rank 1900"
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    assert list(res.fight_result) == expected
    assert res.rank == enemy.rank == 1900
    row = _row(conn, pid)
    assert (row["rank"], row["best_rank"]) == (1900, 1900)
    # A new best rank: max_up_rank and floor(8000 x (2001 - 1900) / 2000) coins.
    assert res.max_up_rank == 101
    assert res.coins == 8000 * 101 // 2000
    toparena_money = conn.execute(
        "SELECT toparena_money FROM players WHERE id = ?", (pid,)).fetchone()[0]
    assert toparena_money == res.coins
    assert [e.rank for e in res.enemy] == [1805, 1710, 1520, 1330]
    rec = conn.execute("SELECT change_rank FROM top_arena_records").fetchone()
    assert rec[0] == 101


def test_weaker_attacker_loses_and_keeps_rank(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=1)
    enemy = _join(reg, handlers, session).enemy[0]
    expected = _decided(reg, cfg, conn, pid, enemy.rank, _lineups(cfg))
    assert expected == [0, 0, 0]
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    assert list(res.fight_result) == [0, 0, 0]
    assert res.rank == 2001 and res.max_up_rank == 0 and res.coins == 0
    assert (_row(conn, pid)["rank"], _row(conn, pid)["best_rank"]) == (2001, 2001)


@pytest.mark.parametrize("level, factor", [(100, bots.ROUT_WIN), (1, bots.ROUT_LOSS)])
def test_report_defenders_scaled_by_rout_factor(reg, cfg, world, level, factor) -> None:
    conn, pid, handlers, session, _ = world(hero_level=level)
    enemy = _join(reg, handlers, session).enemy[0]
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    fr = fightreport.handlers(reg, None, conn, cfg)
    k = list(res.fight_result).index(1 if factor == bots.ROUT_WIN else 0)
    rep = fr[(211, 2251)](session, _req(reg, "FightReporterReq",
                                         reporter_id=res.reported_id[k]))
    b = bots.bot(reg, cfg, conn, pid, enemy.rank + k)
    want = {u.position: u for u in bots.routed(b, factor)}
    dfd = rep.teams[1].team
    assert dfd.name == b.nickname and dfd.avatar == b.avatar
    assert len(dfd.units) == len(want)
    for u in dfd.units:
        assert u.refer == want[u.position].refer
        assert u.unit.power == pytest.approx(want[u.position].unit.power)
        assert u.unit.max_hp == want[u.position].unit.max_hp


def test_enemy_moved_answers_is_refresh(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world()
    _join(reg, handlers, session)
    enemy = _join(reg, handlers, session).enemy[0]
    req = _req(reg, "TopArenaFightReq", player_id=-5, rank=enemy.rank, player_type=2)
    for lu in _lineups(cfg):
        f = req.lineup.add()
        f.heros.extend(lu["heros"])
        f.angel = lu["angel"]
    res = handlers[(7, 3035)](session, req)
    assert res.status == 0 and res.is_refresh == 1
    assert list(res.reported_id) == []
    assert _row(conn, pid)["daily_count"] == 0
    # A rank at or below the player's is no enemy: 331011.
    req.player_id, req.rank = -2001, 2001
    assert handlers[(7, 3035)](session, req).status == 331011


def test_target_below_the_offer_floor_refused(reg, cfg, world) -> None:
    """A crafted 7_3035 at rank 2001 naming rank 1 is no enemy the player
    could be offered (the refresh floor is floor(0.7 x 2001) = 1400)."""
    conn, pid, handlers, session, _ = world(hero_level=100)
    _join(reg, handlers, session)
    req = _req(reg, "TopArenaFightReq", player_id=-1, rank=1, player_type=2)
    for lu in _lineups(cfg):
        f = req.lineup.add()
        f.heros.extend(lu["heros"])
        f.angel = lu["angel"]
    assert handlers[(7, 3035)](session, req).status == 331011
    req.player_id, req.rank = -1399, 1399
    assert handlers[(7, 3035)](session, req).status == 331011
    row = _row(conn, pid)
    assert (row["rank"], row["best_rank"], row["daily_count"]) == (2001, 2001, 0)
    # The floor itself is a rank a refresh can offer.
    req.player_id, req.rank = bots.BOT_OBJ_BASE + 1400, 1400
    assert handlers[(7, 3035)](session, req).status == 0


def test_fights_counted_and_cooldown(reg, cfg, world) -> None:
    conn, pid, handlers, session, clock = world(hero_level=1)
    enemy = _join(reg, handlers, session).enemy[0]
    assert _fight(reg, handlers, session, enemy, _lineups(cfg)).status == 0
    assert _fight(reg, handlers, session, enemy, _lineups(cfg)).status == 331009
    for _ in range(4):
        clock.t += 181
        assert _fight(reg, handlers, session, enemy, _lineups(cfg)).status == 0
    clock.t += 181
    assert _fight(reg, handlers, session, enemy, _lineups(cfg)).status == 331014
    assert _row(conn, pid)["daily_count"] == 5


def test_cd_and_buy_use_top_arena_variables(reg, cfg, world) -> None:
    conn, pid, handlers, session, clock = world(hero_level=1, diamond=1000)
    enemy = _join(reg, handlers, session).enemy[0]
    assert handlers[(7, 3037)](session, _req(reg, "TopArenaResetCdReq")).status == 331010
    _fight(reg, handlers, session, enemy, _lineups(cfg))
    res = handlers[(7, 3037)](session, _req(reg, "TopArenaResetCdReq"))
    assert res.status == 0
    assert _row(conn, pid)["cd_until"] == 0
    diamond = lambda: conn.execute(  # noqa: E731
        "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0]
    assert diamond() == 1000 - 100     # TOP_ARENA_ATTACK_CD_COST
    # TOP_ARENA_ATTACK_COST 200|2,400|2,...: 200, 200, then 400.
    paid = []
    for _ in range(3):
        before = diamond()
        assert handlers[(7, 3041)](session, _req(reg, "TopArenaBuyFightReq")).status == 0
        paid.append(before - diamond())
    assert paid == [200, 200, 400]
    assert _row(conn, pid)["paid_count"] == 3
    # 100 diamonds left: the next buy (400) is refused 327938.
    assert handlers[(7, 3041)](session, _req(reg, "TopArenaBuyFightReq")).status == 327938
    assert _row(conn, pid)["paid_count"] == 3
    conn.execute("UPDATE top_arena SET paid_count = 99")
    conn.commit()
    assert handlers[(7, 3041)](session, _req(reg, "TopArenaBuyFightReq")).status == 331015
    # The day rolls at 05:00.
    clock.t += 24 * 3600
    res = _join(reg, handlers, session)
    assert (res.daily_count, res.paid_count) == (0, 0)


def test_coins_accrue_per_360s_before_the_hourly_switch(reg, cfg, world) -> None:
    """30-11-2026 lies before toparena.HOURLY_FROM, so the stock 360 s tick holds."""
    conn, pid, handlers, session, clock = world()
    _join(reg, handlers, session)
    award = lambda: handlers[(7, 3045)](session, _req(reg, "QueryTopArenaAwardReq"))  # noqa: E731
    per = cfg.toparena_rank_prize(2001)
    assert per == 26
    res = award()
    assert (res.toparena_money, res.toparena_rank, res.arena_rank) == (0, 2001, 2001)
    clock.t += 359
    assert award().toparena_money == 0
    clock.t += 1
    assert award().toparena_money == per
    clock.t += 3 * 360
    assert award().toparena_money == 4 * per
    got = handlers[(7, 3033)](session, _req(reg, "GetTopArenaAwardReq"))
    assert [(p.category, p.amount) for p in got.prizes] == [(55, 4 * per)]
    assert conn.execute("SELECT toparena_money FROM players").fetchone()[0] == 4 * per
    assert award().toparena_money == 0
    assert session.outbox, "the toparena_money push"
    # Nothing accrues between 21:00 and 9:00: from 20:59 to 9:00 next day.
    clock.t = int(datetime(2026, 11, 30, 20, 54).timestamp())
    handlers[(7, 3033)](session, _req(reg, "GetTopArenaAwardReq"))
    clock.t = int(datetime(2026, 12, 1, 9, 5).timestamp())
    assert award().toparena_money == per          # 21:00 only
    clock.t = int(datetime(2026, 12, 1, 9, 6).timestamp())
    assert award().toparena_money == 2 * per      # + 9:06


def test_coins_accrue_per_hour_after_the_owner_ruling(reg, cfg, world) -> None:
    """Owner ruling 14-12-2026 (run 38a N-06): the coins are paid once per
    HOUR, as the client's reward panel says (HighArenaReward.lua:263), from
    toparena.HOURLY_FROM on; the data's 360 s stays for the time before."""
    conn, pid, handlers, session, clock = world()
    clock.t = int(datetime(2026, 12, 16, 10, 0).timestamp())
    _join(reg, handlers, session)
    award = lambda: handlers[(7, 3045)](session, _req(reg, "QueryTopArenaAwardReq"))  # noqa: E731
    per = cfg.toparena_rank_prize(2001)
    clock.t += 3599
    assert award().toparena_money == 0
    clock.t += 1
    assert award().toparena_money == per
    clock.t = int(datetime(2026, 12, 16, 23, 0).timestamp())
    assert award().toparena_money == 11 * per      # 11:00 .. 21:00
    clock.t = int(datetime(2026, 12, 17, 23, 0).timestamp())
    assert award().toparena_money == 23 * per      # + 12 for 10:00 .. 21:00


def test_coins_accrued_before_the_hourly_switch_are_kept(reg, cfg, world) -> None:
    """Owner ruling 14-12-2026: a save's coins accrued at 360 s before
    HOURLY_FROM stay; only the time after it is counted per hour."""
    assert toparena.HOURLY_FROM == int(datetime(2026, 12, 15, 0, 0).timestamp())
    since = int(datetime(2026, 12, 14, 20, 0).timestamp())
    now = int(datetime(2026, 12, 15, 11, 0).timestamp())
    # 20:06 .. 21:00 on 14-12 is 10 ticks of 360 s; 10:00, 11:00 on 15-12 is 2.
    assert toparena.award_ticks(cfg, since, now) == 12
    old = int(datetime(2026, 11, 30, 11, 40, 28).timestamp())
    assert toparena.award_ticks(cfg, old, toparena.HOURLY_FROM) == 94 + 14 * 120


def test_rank_lists_top_50_with_the_player(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world()
    _join(reg, handlers, session)
    conn.execute("UPDATE top_arena SET rank = 7")
    conn.commit()
    res = handlers[(7, 3031)](session, _req(reg, "TopArenaRankReq"))
    assert [p.rank for p in res.players] == list(range(1, 51))
    me = res.players[6]
    assert me.player_id == pid and me.player_type == 1 and me.nickname == "stefan"
    assert all(p.player_id == bots.BOT_OBJ_BASE + p.rank for p in res.players if p.rank != 7)
    res.SerializeToString()


def test_lineup_query_for_a_bot_and_for_the_player(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world()
    _join(reg, handlers, session)
    # The client puts the bot's int32 -12 into a uint32: it arrives as 2**32 - 12.
    res = handlers[(7, 3047)](session, _req(reg, "QueryTopArenaLineupReq",
                                            ref_id=2**32 - 12, ref_type=2))
    assert [lu.ability for lu in res.lineups] == [
        bots.bot(reg, cfg, conn, pid, r).power for r in (12, 13, 14)
    ]
    own = handlers[(7, 3047)](session, _req(reg, "QueryTopArenaLineupReq",
                                            ref_id=pid, ref_type=1))
    assert len(own.lineups) == 3
    # Run 18 row 6: the rank row now carries BOT_OBJ_BASE + rank, which fits
    # the uint32 ref_id as is (TopArenaRank.lua:53)
    new = handlers[(7, 3047)](session, _req(reg, "QueryTopArenaLineupReq",
                                            ref_id=bots.BOT_OBJ_BASE + 12, ref_type=2))
    assert [lu.ability for lu in new.lineups] == [lu.ability for lu in res.lineups]


def test_hide_rule_left_to_the_client_full_teams_sent(reg, cfg, world) -> None:
    """TOP_ARENA_TEAM_HIDE_RULE is applied by the client (ClashPanel.lua:218-230,
    LineUpTip.lua:91-96) from the enemy's rank, so the server sends every team."""
    conn, pid, handlers, session, _ = world()
    _join(reg, handlers, session)
    conn.execute("UPDATE top_arena SET rank = 50")
    conn.commit()
    res = _join(reg, handlers, session)
    assert [e.rank for e in res.enemy] == [47, 45, 40, 35]   # all hide teams 2|3
    for e in res.enemy:
        assert len(e.lineup) == 3
        assert all(len(lu.heros) == 5 and lu.angel.entry for lu in e.lineup)


def test_records_rebuild_the_slots_from_the_reports(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=100)
    enemy = _join(reg, handlers, session).enemy[0]
    fight = _fight(reg, handlers, session, enemy, _lineups(cfg))
    res = handlers[(7, 3049)](session, _req(reg, "TopArenaQryFightReq"))
    assert res.status == 0 and len(res.fight_record) == 1
    rec = res.fight_record[0]
    assert list(rec.fight_result) == list(fight.fight_result)
    assert list(rec.reporter_id) == list(fight.reported_id)
    assert [(u.H32, u.L32) for u in rec.attackers] == [(u.H32, u.L32) for u in fight.attackers]
    assert [(u.H32, u.L32) for u in rec.defenders] == [(u.H32, u.L32) for u in fight.defenders]
    assert rec.is_attacker == 1 and rec.change_rank == 101 and rec.fight_time == T0
    assert rec.enemy_nickname == bots.bot(reg, cfg, conn, pid, enemy.rank).nickname
    res.SerializeToString()


def test_refresh_costs_by_tier(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(diamond=15)
    _join(reg, handlers, session)
    refresh = lambda: handlers[(7, 3039)](session, _req(reg, "TopArenaGetEnemyReq"))  # noqa: E731
    first = refresh()       # TOP_ARENA_REFRESH_ENEMY_COST 0|1: free
    assert first.status == 0 and 1 <= len(first.enemy) <= 4
    assert all(1400 <= e.rank < 2001 for e in first.enemy)
    assert refresh().status == 0            # 10 diamonds
    assert refresh().status == 327938       # 10 more, 5 left
    assert _row(conn, pid)["refresh_count"] == 2


def test_refresh_at_rank_1_refused_before_charging(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(diamond=100)
    _join(reg, handlers, session)
    conn.execute("UPDATE top_arena SET rank = 1, best_rank = 1, refresh_count = 1")
    conn.commit()
    res = handlers[(7, 3039)](session, _req(reg, "TopArenaGetEnemyReq"))
    assert res.status == 331011 and list(res.enemy) == []
    diamond = conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0]
    assert diamond == 100
    assert _row(conn, pid)["refresh_count"] == 1
    # Rank 2 still has rank 1 to offer.
    conn.execute("UPDATE top_arena SET rank = 2")
    conn.commit()
    res = handlers[(7, 3039)](session, _req(reg, "TopArenaGetEnemyReq"))
    assert res.status == 0 and [e.rank for e in res.enemy] == [1]


def test_paid_refresh_that_fails_keeps_the_diamonds(reg, cfg, world, monkeypatch) -> None:
    conn, pid, handlers, session, _ = world(diamond=15)
    _join(reg, handlers, session)
    refresh = lambda: handlers[(7, 3039)](session, _req(reg, "TopArenaGetEnemyReq"))  # noqa: E731
    assert refresh().status == 0            # free
    def broken(*a, **k):
        raise RuntimeError("bot build failed")
    monkeypatch.setattr(bots, "bot", broken)
    with pytest.raises(RuntimeError):
        refresh()                           # would cost 10
    conn.commit()                           # any later commit on the connection
    diamond = conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0]
    assert diamond == 15
    assert _row(conn, pid)["refresh_count"] == 1


def _raises(*a, **k):
    raise RuntimeError("grant failed")


def test_won_fight_whose_coins_fail_changes_nothing(reg, cfg, world, monkeypatch) -> None:
    from server.modules import item
    conn, pid, handlers, session, _ = world(hero_level=100)
    enemy = _join(reg, handlers, session).enemy[0]
    monkeypatch.setattr(item, "grant_prizes", _raises)
    with pytest.raises(RuntimeError):
        _fight(reg, handlers, session, enemy, _lineups(cfg))
    conn.commit()                               # any later commit on the connection
    row = _row(conn, pid)
    assert (row["rank"], row["best_rank"], row["daily_count"]) == (2001, 2001, 0)
    assert conn.execute("SELECT COUNT(*) FROM top_arena_records").fetchone()[0] == 0


def test_collect_whose_grant_fails_keeps_the_coins(reg, cfg, world, monkeypatch) -> None:
    from server.modules import item
    conn, pid, handlers, session, clock = world()
    _join(reg, handlers, session)
    clock.t += 360
    monkeypatch.setattr(item, "grant_prizes", _raises)
    with pytest.raises(RuntimeError):
        handlers[(7, 3033)](session, _req(reg, "GetTopArenaAwardReq"))
    conn.commit()
    award = handlers[(7, 3045)](session, _req(reg, "QueryTopArenaAwardReq"))
    assert award.toparena_money == cfg.toparena_rank_prize(2001)


def test_first_join_does_not_pay_a_settlement_at_once(reg, cfg, world) -> None:
    """Like the arena's join: the 21:00 settlement (1171, arena.roll_day) of
    the day the player enters is not owed; the next one is."""
    from server.modules import arena
    conn, pid, handlers, session, clock = world()
    clock.t = int(datetime(2026, 11, 30, 21, 30).timestamp())
    _join(reg, handlers, session)
    mails = lambda: [r["entry"] for r in conn.execute(  # noqa: E731
        "SELECT entry FROM mails WHERE player_id = ?", (pid,))]
    arena.roll_day(reg, cfg, conn, None, pid, clock.t, random.Random(5))
    assert mails() == []
    arena.roll_day(reg, cfg, conn, None, pid,
                   datetime(2026, 12, 1, 21, 0).timestamp(), random.Random(5))
    assert mails() == [1171]


# -- the offer (O-W7-5) ----------------------------------------------------

DEFAULT_2001 = [1900, 1800, 1600, 1400]


def _offered(conn, pid) -> str:
    return _row(conn, pid)["offered"]


def _bot_at(reg, cfg, conn, pid, rank):
    return bots.bot(reg, cfg, conn, pid, rank)


def _refresh(reg, handlers, session):
    return handlers[(7, 3039)](session, _req(reg, "TopArenaGetEnemyReq"))


def test_open_stores_the_default_offer(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world()
    res = _join(reg, handlers, session)
    assert [e.rank for e in res.enemy] == DEFAULT_2001
    assert _offered(conn, pid) == "1900,1800,1600,1400"
    assert not conn.in_transaction


def test_fight_without_stored_offer_builds_and_stores_it(reg, cfg, world) -> None:
    """A row from before A2 has offered ''. 7_3035 builds the default four,
    stores them and checks the target against them."""
    conn, pid, handlers, session, _ = world(hero_level=1)
    _join(reg, handlers, session)
    conn.execute("UPDATE top_arena SET offered = ''")
    conn.commit()
    # 1500 is in the refresh range but not in the default four.
    res = _fight(reg, handlers, session, _bot_at(reg, cfg, conn, pid, 1500), _lineups(cfg))
    assert res.status == 0 and res.is_refresh == 1
    assert [e.rank for e in res.enemy] == DEFAULT_2001
    assert _offered(conn, pid) == "1900,1800,1600,1400"
    assert _row(conn, pid)["daily_count"] == 0
    assert not conn.in_transaction
    conn.execute("UPDATE top_arena SET offered = ''")
    conn.commit()
    enemy = _join(reg, handlers, session).enemy[0]
    conn.execute("UPDATE top_arena SET offered = ''")
    conn.commit()
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    assert res.status == 0 and res.is_refresh == 0 and len(res.fight_result) == 3
    assert _offered(conn, pid) == "1900,1800,1600,1400"
    assert _row(conn, pid)["daily_count"] == 1


def test_refresh_offer_survives_reopen(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=1)
    _join(reg, handlers, session)
    drawn = [e.rank for e in _refresh(reg, handlers, session).enemy]
    assert drawn and drawn != DEFAULT_2001
    assert _offered(conn, pid) == ",".join(str(r) for r in drawn)
    res = _join(reg, handlers, session)
    assert [e.rank for e in res.enemy] == drawn
    # A drawn rank is fought; the lost fight keeps the offer (the client keeps its cards).
    fought = _fight(reg, handlers, session, res.enemy[-1], _lineups(cfg))
    assert fought.status == 0 and fought.is_refresh == 0 and fought.rank == 2001
    assert [e.rank for e in fought.enemy] == drawn
    assert _offered(conn, pid) == ",".join(str(r) for r in drawn)


def test_fight_outside_offer_answers_is_refresh_with_the_offer(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=100)
    _join(reg, handlers, session)
    drawn = [e.rank for e in _refresh(reg, handlers, session).enemy]
    outside = next(r for r in DEFAULT_2001 if r not in drawn)
    res = _fight(reg, handlers, session, _bot_at(reg, cfg, conn, pid, outside), _lineups(cfg))
    assert res.status == 0 and res.is_refresh == 1
    assert list(res.reported_id) == []
    assert [e.rank for e in res.enemy] == drawn
    row = _row(conn, pid)
    assert (row["rank"], row["daily_count"]) == (2001, 0)
    assert row["offered"] == ",".join(str(r) for r in drawn)
    assert conn.execute("SELECT COUNT(*) FROM top_arena_records").fetchone()[0] == 0


def test_win_stores_the_new_default_offer(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=100)
    enemy = _join(reg, handlers, session).enemy[0]
    res = _fight(reg, handlers, session, enemy, _lineups(cfg))
    assert res.rank == 1900
    assert [e.rank for e in res.enemy] == [1805, 1710, 1520, 1330]
    assert _offered(conn, pid) == "1805,1710,1520,1330"
    assert [e.rank for e in _join(reg, handlers, session).enemy] == [1805, 1710, 1520, 1330]


def test_offer_invalid_after_rank_change_is_redrawn(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world(hero_level=1)
    _join(reg, handlers, session)
    conn.execute("UPDATE top_arena SET rank = 50")
    conn.commit()
    assert [e.rank for e in _join(reg, handlers, session).enemy] == [47, 45, 40, 35]
    assert _offered(conn, pid) == "47,45,40,35"
    # The fight path redraws too: rank 1000 with the old 2001 offer stored.
    conn.execute("UPDATE top_arena SET rank = 1000, offered = '1900,1800,1600,1400'")
    conn.commit()
    res = _fight(reg, handlers, session, _bot_at(reg, cfg, conn, pid, 950), _lineups(cfg))
    assert res.status == 0 and res.is_refresh == 0
    assert _offered(conn, pid) == "950,900,800,700"


def test_failed_refresh_rolls_back_offer_and_charge(reg, cfg, world, monkeypatch) -> None:
    from server import db
    conn, pid, handlers, session, _ = world(diamond=15)
    _join(reg, handlers, session)
    first = _refresh(reg, handlers, session)    # free
    assert first.status == 0
    kept = _offered(conn, pid)
    pushes = len(session.outbox)

    def broken(*a, **k):
        raise RuntimeError("spend failed")
    monkeypatch.setattr(db, "spend", broken)
    with pytest.raises(RuntimeError):
        _refresh(reg, handlers, session)       # would cost 10, after the offer write
    conn.commit()                               # any later commit on the connection
    row = _row(conn, pid)
    assert row["offered"] == kept and row["refresh_count"] == 1
    assert conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0] == 15
    assert len(session.outbox) == pushes
