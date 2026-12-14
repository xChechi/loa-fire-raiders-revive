"""Arena against bots (plan B2 Wave 5 B1): 7_3001-7_3025."""

import json
import random
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import arena, bots, fightreport, player
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = datetime(2026, 11, 30, 10, 0).timestamp()
WEAK = 100000                      # quality 10, star 1: the bots' low band
STRONG = (101000, 102000, 103000, 104000, 105000)   # quality 53, star 6
ANGEL = 500000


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
    pid = create_player(conn, "stefan", "stefan", guide_id=0, diamond=10000)
    conn.execute("UPDATE players SET level = 30 WHERE id = ?", (pid,))
    conn.commit()
    grant_hero(conn, pid, WEAK, quality=10, star=1, level=30)
    for entry in STRONG:
        grant_hero(conn, pid, entry, quality=53, star=6, level=30)
    grant_angel(conn, pid, ANGEL, level=1, star=1)
    clock = Clock(T0)
    handlers = arena.handlers(reg, settings, conn, cfg, clock=clock, rng=random.Random(5))
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, clock


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _join(reg, world):
    _, _, handlers, session, _ = world
    return handlers[(7, 3001)](session, _req(reg, "ArenaJoinReq"))


def _arena_row(conn, pid):
    return conn.execute("SELECT * FROM arena WHERE player_id = ?", (pid,)).fetchone()


def _diamond(conn, pid) -> int:
    return int(conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])


# --- commit 1: the ladder ---------------------------------------------------

def test_join_below_15_refused_327957(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    conn.execute("UPDATE players SET level = 14 WHERE id = ?", (pid,))
    conn.commit()
    res = _join(reg, world)
    assert res.status == 327957
    assert _arena_row(conn, pid) is None
    res.SerializeToString()


def test_first_join_starts_at_2001(reg, world) -> None:
    conn, pid, _, _, _ = world
    res = _join(reg, world)
    assert res.status == 0
    assert res.rank == bots.LADDER + 1 == 2001
    assert (res.score, res.daily_count, res.paid_count, res.cd_time) == (0, 0, 0, 0)
    assert (res.refresh_count, res.prize_score) == (0, 0)
    row = _arena_row(conn, pid)
    assert (row["rank"], row["best_rank"]) == (2001, 2001)
    seed = conn.execute("SELECT arena_seed FROM players WHERE id = ?", (pid,)).fetchone()[0]
    assert seed != 0
    # default defence: the five strongest heroes in slots 1-5 and the first angel
    assert len(res.heroes) == 6 and sorted(res.heroes[:5]) == sorted(STRONG)
    assert res.heroes[5] == 0 and res.angel == ANGEL
    assert json.loads(row["defence"])["angel"] == ANGEL
    # a second join keeps the row and the seed
    again = _join(reg, world)
    assert again.rank == 2001
    assert conn.execute("SELECT arena_seed FROM players WHERE id = ?", (pid,)).fetchone()[0] == seed
    res.SerializeToString()


def test_four_enemies_above_the_player(reg, world) -> None:
    res = _join(reg, world)
    assert [e.rank for e in res.enemy] == [1900, 1800, 1600, 1400]
    for e in res.enemy:
        assert e.player_type == 2 and e.player_id == arena.BOT_OBJ_BASE + e.rank
        assert len(e.heroes) == 5 and e.angel.entry > 0 and e.ability > 0
        assert e.avatar_type == 2 and e.nickname.endswith(f" {e.rank}")
    assert arena.enemy_ranks(10) == [9, 8, 7, 6]
    assert arena.enemy_ranks(3) == [2, 1]
    assert arena.enemy_ranks(1) == []


def test_refresh_costs_by_tier(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    first = _join(reg, world)
    before = [e.nickname for e in first.enemy]
    # ARENA_REFRESH_ENEMY_COST 0|1,10|5,...: the first refresh is free, the next five 10
    res = handlers[(7, 3003)](session, _req(reg, "ArenaGetEnemyReq"))
    assert res.status == 0 and _diamond(conn, pid) == 10000
    assert [e.rank for e in res.enemy] == [1900, 1800, 1600, 1400]
    assert [e.nickname for e in res.enemy] != before
    res = handlers[(7, 3003)](session, _req(reg, "ArenaGetEnemyReq"))
    assert res.status == 0 and _diamond(conn, pid) == 9990
    assert _arena_row(conn, pid)["refresh_count"] == 2
    conn.execute("UPDATE players SET diamond = 5 WHERE id = ?", (pid,))
    conn.commit()
    res = handlers[(7, 3003)](session, _req(reg, "ArenaGetEnemyReq"))
    assert res.status == 327938
    assert _arena_row(conn, pid)["refresh_count"] == 2 and _diamond(conn, pid) == 5
    res.SerializeToString()


def test_bot_lineup_answer(reg, cfg, world) -> None:
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    res = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=-1900, player_type=2))
    assert res.status == 0
    b = bots.bot(reg, cfg, conn, pid, 1900)
    assert [h.SerializeToString() for h in res.heroes[:5]] == [h.SerializeToString() for h in b.heroes]
    assert res.angel.entry == b.angel.entry
    own = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=pid, player_type=1))
    assert own.status == 0 and sorted(h.entry for h in own.heroes if h.entry) == sorted(STRONG)
    assert own.angel.entry == ANGEL
    bad = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=-2001, player_type=2))
    assert bad.status == 331011
    res.SerializeToString()


def test_arena_panel_bot_ids_fit_unsigned_fields(reg, cfg, world) -> None:
    """Run 18 row 6: the ladder row popup sent 5_2619 {id = player_id}
    (ArenaRank.lua:203 -> AddFriendPanel.lua:223) and the client's encoder
    raised on -4 for the uint32 FriendVerifyReq.id. Every bot id the arena
    sends is BOT_OBJ_BASE + rank, and 7_3007 / 7_3011 take it back."""
    conn, pid, handlers, session, _ = world
    join = _join(reg, world)
    refresh = handlers[(7, 3003)](session, _req(reg, "ArenaGetEnemyReq"))
    board = handlers[(7, 3005)](session, _req(reg, "ArenaRankReq"))
    sent = list(join.enemy) + list(refresh.enemy) + [p for p in board.players if p.player_id != pid]
    assert sent
    for p in sent:
        assert p.player_id == arena.BOT_OBJ_BASE + p.rank and 0 < p.player_id < 2**31
    # Details from the ladder row (player_type 2) and from an enemy card
    for who in (board.players[3].player_id, join.enemy[0].player_id):
        res = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=who, player_type=2))
        assert res.status == 0
    # the fight takes the new id; its answer's enemies carry it too
    e = join.enemy[0]
    res = _fight(reg, world, e.rank, STRONG_LINE, player_id=e.player_id)
    assert res.status == 0 and res.fight_result == 1
    assert all(x.player_id == arena.BOT_OBJ_BASE + x.rank for x in res.enemy)
    res.SerializeToString()


def _panel_power(res) -> int:
    """ChallengeCommonLayout:updatePanelData (ChallengeCommonLayout.lua:38-
    64): heros[1..6] indexed with no nil check, entry > 0 adds ability, then
    the angel's ability."""
    assert len(res.heroes) == 6
    return sum(h.ability for h in res.heroes if h.entry > 0) + res.angel.ability


def test_query_player_sends_six_slots_and_the_power(reg, cfg, world) -> None:
    """Run 17 row 9: five slots raised at ChallengeCommonLayout.lua:42 and the
    panel read "Power: 0"."""
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    res = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=-1900, player_type=2))
    b = bots.bot(reg, cfg, conn, pid, 1900)
    assert [h.entry for h in res.heroes] == [h.entry for h in b.heroes] + [0]
    assert (res.heroes[5].quality, res.heroes[5].ability) == (0, 0)
    assert 0 < _panel_power(res) <= b.power
    # the player's own defence keeps its slots: [0, WEAK, 0, 0, 0, 0]
    handlers[(7, 3009)](session, _req(reg, "ArenaAdjustRoleReq", heroes=[0, WEAK, 0, 0, 0, 0], angel=ANGEL))
    own = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=pid, player_type=1))
    assert [h.entry for h in own.heroes] == [0, WEAK, 0, 0, 0, 0]
    assert _panel_power(own) == own.heroes[1].ability > 0
    res.SerializeToString()
    own.SerializeToString()


def test_leaderboard_bot_rows_carry_an_id_the_detail_can_ask_for(reg, cfg, world) -> None:
    """Run 17 row 9: bot rows went out with objId 0 and the city
    leaderboard's Details asked 7_3007 for id 0 (TopRight.lua:215, player_type
    1). The id is BOT_OBJ_BASE + rank: positive in both the uint32 objId and
    the int32 player_id."""
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    conn.execute("UPDATE arena SET rank = 3 WHERE player_id = ?", (pid,))
    conn.commit()
    lad = handlers[(7, 3025)](session, _req(reg, "ArenaLadderReq"))
    for r in lad.ladder_info:
        assert r.objId == (pid if r.rank == 3 else arena.BOT_OBJ_BASE + r.rank)
    assert max(r.objId for r in lad.ladder_info) < 2**31
    row = lad.ladder_info[6]
    res = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=row.objId, player_type=1))
    assert res.status == 0
    b = bots.bot(reg, cfg, conn, pid, 7)
    assert [h.entry for h in res.heroes] == [h.entry for h in b.heroes] + [0]
    # the player's own rank, as a bot id, and ids past the ladder are no one
    for who in (arena.BOT_OBJ_BASE + 3, arena.BOT_OBJ_BASE, arena.BOT_OBJ_BASE + bots.LADDER + 1):
        bad = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=who, player_type=1))
        assert bad.status == 331011
    assert arena.bot_rank_of(arena.BOT_OBJ_BASE + 7) == 7 and arena.bot_rank_of(pid) is None
    lad.SerializeToString()


def test_defence_with_unowned_hero_refused(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    saved = _arena_row(conn, pid)["defence"]
    res = handlers[(7, 3009)](session, _req(reg, "ArenaAdjustRoleReq", heroes=[999000, 0, 0, 0, 0, 0], angel=ANGEL))
    assert res.status == 327941
    res = handlers[(7, 3009)](session, _req(reg, "ArenaAdjustRoleReq", heroes=[WEAK, 0, 0, 0, 0, 0], angel=501000))
    assert res.status == 328457
    res = handlers[(7, 3009)](session, _req(reg, "ArenaAdjustRoleReq", heroes=[0, 0, 0, 0, 0, 0], angel=ANGEL))
    assert res.status == 338030
    assert _arena_row(conn, pid)["defence"] == saved
    res = handlers[(7, 3009)](session, _req(reg, "ArenaAdjustRoleReq", heroes=[0, WEAK, 0, 0, 0, 0], angel=ANGEL))
    assert res.status == 0
    assert json.loads(_arena_row(conn, pid)["defence"]) == {"heroes": [0, WEAK, 0, 0, 0, 0], "angel": ANGEL}
    assert list(_join(reg, world).heroes) == [0, WEAK, 0, 0, 0, 0]
    res.SerializeToString()


def test_rank_lists_the_top_50(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    conn.execute("UPDATE arena SET rank = 3 WHERE player_id = ?", (pid,))
    conn.commit()
    res = handlers[(7, 3005)](session, _req(reg, "ArenaRankReq"))
    assert res.status == 0
    assert [p.rank for p in res.players] == list(range(1, 51))
    me = res.players[2]
    assert (me.player_id, me.player_type, me.nickname) == (pid, 1, "stefan")
    assert all(p.player_type == 2 for i, p in enumerate(res.players) if i != 2)
    res.SerializeToString()


def test_self_rank_and_ladder(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    before = handlers[(7, 3023)](session, _req(reg, "ArenaQuerySelfRankReq"))
    assert (before.status, before.selfRank, before.maxRank) == (0, 0, 0)
    _join(reg, world)
    conn.execute("UPDATE arena SET rank = 1500, best_rank = 1200 WHERE player_id = ?", (pid,))
    conn.commit()
    res = handlers[(7, 3023)](session, _req(reg, "ArenaQuerySelfRankReq"))
    assert (res.status, res.selfRank, res.maxRank) == (0, 1500, 1200)
    lad = handlers[(7, 3025)](session, _req(reg, "ArenaLadderReq"))
    assert (lad.my_rank, lad.my_top_rank) == (1500, 1200) and lad.my_score > 0
    assert [r.rank for r in lad.ladder_info] == list(range(1, 51))
    assert all(r.guild_name == "" and r.old_rank == r.rank for r in lad.ladder_info)
    lad.SerializeToString()


# --- commit 2: the fight ----------------------------------------------------

STRONG_LINE = [*STRONG, 0]
WEAK_LINE = [WEAK, 0, 0, 0, 0, 0]


def _fight(reg, world, rank, line, angel=ANGEL, player_id=None):
    _, _, handlers, session, _ = world
    req = _req(reg, "ArenaFightReq", player_id=-rank if player_id is None else player_id,
               rank=rank, heroes=line, angel=angel, player_type=2)
    return handlers[(7, 3011)](session, req)


def _report(reg, cfg, world, rid):
    conn, _, _, session, _ = world
    h = fightreport.handlers(reg, None, conn, cfg)
    return h[(211, 2251)](session, _req(reg, "FightReporterReq", reporter_id=rid))


def _pushes(session, ident):
    return [m for s, c, m in session.outbox if (s, c) == (5, 2008) and m.ident == ident]


def test_stronger_attacker_wins_and_swaps_ranks(reg, cfg, world) -> None:
    conn, pid, _, session, _ = world
    _join(reg, world)
    session.outbox.clear()
    res = _fight(reg, world, 1900, STRONG_LINE)
    assert res.status == 0
    assert (res.fight_result, res.rank, res.score) == (1, 1900, 2)
    assert int(res.fight_script) > 0
    assert [e.rank for e in res.enemy] == arena.enemy_ranks(1900)
    row = _arena_row(conn, pid)
    assert (row["rank"], row["best_rank"], row["daily_count"], row["score"]) == (1900, 1900, 1, 2)
    assert row["cd_until"] == int(T0) + 180
    rec = conn.execute("SELECT * FROM arena_records WHERE player_id = ?", (pid,)).fetchone()
    assert (rec["enemy_rank"], rec["is_win"], rec["change_rank"]) == (1900, 1, 101)
    assert rec["reporter_id"] == int(res.fight_script)
    # hero and angel xp: ARENA_UINT_XP / ARENA_ANGEL_XP 2 x level 30
    assert sorted(h.refer for h in res.heroes) == sorted(STRONG)
    assert res.angel.refer == ANGEL
    assert (res.owner.refer, res.owner.level) == (pid, 30)
    xp = conn.execute("SELECT SUM(xp) FROM heroes WHERE player_id = ? AND entry IN (?, ?, ?, ?, ?)",
                      (pid, *STRONG)).fetchone()[0]
    assert xp > 0
    # the rank push, ident 11 with data[1] = the new rank
    assert [list(m.data) for m in _pushes(session, 11)] == [[1900.0]]
    # the daily task 10090 counts the fight
    assert conn.execute("SELECT progress FROM events WHERE player_id = ? AND entry = 10090",
                        (pid,)).fetchone()[0] == 1
    rep = _report(reg, cfg, world, res.fight_script)
    assert (rep.status, rep.fight_result, rep.fight_score, rep.fight_type) == (0, 1, 3, 5)
    res.SerializeToString()


def test_weaker_attacker_loses_and_keeps_rank(reg, cfg, world) -> None:
    conn, pid, _, session, _ = world
    _join(reg, world)
    session.outbox.clear()
    res = _fight(reg, world, 1900, WEAK_LINE)
    assert res.status == 0
    assert (res.fight_result, res.rank, res.diamond, res.score) == (0, 2001, 0, 2)
    assert [e.rank for e in res.enemy] == [1900, 1800, 1600, 1400]
    row = _arena_row(conn, pid)
    assert (row["rank"], row["best_rank"], row["daily_count"]) == (2001, 2001, 1)
    rec = conn.execute("SELECT * FROM arena_records WHERE player_id = ?", (pid,)).fetchone()
    assert (rec["is_win"], rec["change_rank"]) == (0, 0)
    assert list(res.heroes) == []
    assert not _pushes(session, 11)
    assert conn.execute("SELECT xp FROM heroes WHERE player_id = ? AND entry = ?",
                        (pid, WEAK)).fetchone()[0] == 0
    rep = _report(reg, cfg, world, res.fight_script)
    assert (rep.fight_result, rep.fight_score) == (0, 0)


def test_report_defenders_scaled_by_rout_factor(reg, cfg, world) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    bot = bots.bot(reg, cfg, conn, pid, 1900)
    lost = _fight(reg, world, 1900, WEAK_LINE)
    clock.now += 181
    won = _fight(reg, world, 1900, STRONG_LINE)
    for res, factor in ((lost, bots.ROUT_LOSS), (won, bots.ROUT_WIN)):
        rep = _report(reg, cfg, world, res.fight_script)
        att, dfd = rep.teams[0].team, rep.teams[1].team
        assert att.id == pid and att.name == "stefan"
        assert (dfd.name, dfd.level, dfd.avatar, dfd.avatar_type) == (
            bot.nickname, bot.level, bot.avatar, 2)
        routed = bots.routed(bot, factor)
        assert [(u.type, u.refer, u.position) for u in dfd.units] == [
            (u.type, u.refer, u.position) for u in bot.units]
        for got, want in zip(dfd.units, routed):
            assert got.unit.power == pytest.approx(want.unit.power)
            assert got.unit.max_hp == want.unit.max_hp
    att = _report(reg, cfg, world, won.fight_script).teams[0].team
    assert [(u.type, u.refer, u.position) for u in att.units] == [
        *((1, e, i + 1) for i, e in enumerate(STRONG)), (2, ANGEL, 0)]
    weak = _report(reg, cfg, world, lost.fight_script).teams[0].team
    assert [(u.type, u.refer, u.position) for u in weak.units] == [(1, WEAK, 1), (2, ANGEL, 0)]


def test_moved_enemy_answers_result_2(reg, world) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    assert _fight(reg, world, 1900, STRONG_LINE).fight_result == 1
    clock.now += 181
    # 1800 was offered at 2001; from 1900 the enemies are 1805, 1710, 1520, 1330
    assert arena.enemy_ranks(1900) == [1805, 1710, 1520, 1330]
    res = _fight(reg, world, 1800, STRONG_LINE)
    assert res.status == 0 and res.fight_result == 2
    assert res.rank == 1900 and [e.rank for e in res.enemy] == arena.enemy_ranks(1900)
    assert _fight(reg, world, 1805, STRONG_LINE, player_id=-1).fight_result == 2
    row = _arena_row(conn, pid)
    assert (row["daily_count"], row["rank"]) == (1, 1900)
    assert conn.execute("SELECT COUNT(*) FROM arena_records").fetchone()[0] == 1
    res.SerializeToString()


def test_six_fights_refused_331014(reg, world) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    for _ in range(5):
        assert _fight(reg, world, 1900, WEAK_LINE).status == 0
        clock.now += 181
    res = _fight(reg, world, 1900, WEAK_LINE)
    assert res.status == 331014
    assert _arena_row(conn, pid)["daily_count"] == 5
    res.SerializeToString()


def _fights_allowed(reg, world, nobility_level, vip) -> int:
    """Fight until refused; returns how many were accepted (and checks 331014)."""
    conn, pid, _, _, clock = world
    conn.execute("UPDATE players SET nobility_level = ?, vip = ? WHERE id = ?",
                 (nobility_level, vip, pid))
    conn.commit()
    _join(reg, world)
    for n in range(20):
        res = _fight(reg, world, 1900, WEAK_LINE)
        if res.status != 0:
            assert res.status == 331014
            assert _arena_row(conn, pid)["daily_count"] == n
            return n
        clock.now += 181
    raise AssertionError("never refused")


def test_nobility_28_vip0_allows_a_sixth_fight(reg, world) -> None:
    # entry 1028 (level 28, effect_type 16): arg0 1 at vip >= vip0 0; run 28a (d) 6/5
    assert _fights_allowed(reg, world, 28, 0) == 6


def test_nobility_28_vip12_allows_eight(reg, world) -> None:
    # vip >= vip2 12 -> arg2 3
    assert _fights_allowed(reg, world, 28, 12) == 8


def test_nobility_27_no_bonus(reg, world) -> None:
    assert _fights_allowed(reg, world, 27, 12) == 5


def test_fight_refusals(reg, world) -> None:
    conn, pid, _, _, _ = world
    conn.execute("UPDATE players SET level = 14 WHERE id = ?", (pid,))
    conn.commit()
    assert _fight(reg, world, 1900, WEAK_LINE).status == 327957
    conn.execute("UPDATE players SET level = 30 WHERE id = ?", (pid,))
    conn.commit()
    _join(reg, world)
    assert _fight(reg, world, 1900, [999000, 0, 0, 0, 0, 0]).status == 327941
    assert _fight(reg, world, 1900, WEAK_LINE, angel=501000).status == 328457
    assert _fight(reg, world, 1900, [0] * 6).status == 338030
    assert _fight(reg, world, 1900, WEAK_LINE).status == 0
    assert _fight(reg, world, 1900, WEAK_LINE).status == 331009
    assert _arena_row(conn, pid)["daily_count"] == 1


def test_best_rank_diamonds_come_by_mail_1130(reg, world) -> None:
    """Owner ruling 14-12-2026 (run 38a N-05), reversing O-W5-4: the
    best-rank diamonds go out as one mail 1130 per new best ("最高排名为|名，
    上升了|名", body = best rank|ranks gained), so the popup's d00097 "sent by
    mail" is true. ArenaFightRes.diamond still names the amount, because the
    client opens that popup only when it is > 0 (ArenaCtr.lua:250-253) and
    never adds it to the balance itself."""
    from server.modules import item
    conn, pid, _, session, clock = world
    _join(reg, world)
    session.outbox.clear()
    res = _fight(reg, world, 1900, STRONG_LINE)
    # floor(35000 x (2001 - 1900) / 2000)
    assert (res.diamond, res.max_up_rank) == (1767, 101)
    assert _diamond(conn, pid) == 10000
    assert not _pushes(session, 1), "no diamond push: nothing was paid"
    assert _pushes(session, 7), "the new-mail push"
    assert _mails(conn, pid) == [(1130, "1900|101", [[item.CATEGORY_DIAMOND, 0, 1767]])]
    # no new best, no mail: back to 2001 by hand, win at 1900 again
    conn.execute("UPDATE arena SET rank = 2001 WHERE player_id = ?", (pid,))
    conn.commit()
    clock.now += 181
    again = _fight(reg, world, 1900, STRONG_LINE)
    assert again.fight_result == 1 and (again.diamond, again.max_up_rank) == (0, 0)
    assert _arena_row(conn, pid)["best_rank"] == 1900
    assert len(_mails(conn, pid)) == 1
    assert _diamond(conn, pid) == 10000


def test_records_list_the_last_5(reg, world) -> None:
    conn, pid, handlers, session, clock = world
    _join(reg, world)
    ids = []
    for _ in range(6):
        ids.append(int(_fight(reg, world, 1900, WEAK_LINE).fight_script))
        clock.now += 181
        conn.execute("UPDATE arena SET daily_count = 0 WHERE player_id = ?", (pid,))
        conn.commit()
    res = handlers[(7, 3013)](session, _req(reg, "ArenaQryFightReq"))
    assert res.status == 0
    assert [int(r.reporter_id) for r in res.fight_record] == ids[::-1][:5]
    r = res.fight_record[0]
    assert (r.is_attacker, r.is_win, r.change_rank, r.enemy_avatar_type) == (1, 0, 0, 2)
    assert r.enemy_nickname.endswith(" 1900") and r.enemy_level == 30
    assert r.fight_time == int(T0) + 5 * 181
    res.SerializeToString()


# --- commit 3: the dailies --------------------------------------------------

def _mails(conn, pid):
    return [(r["entry"], r["body"], json.loads(r["attachments"])) for r in conn.execute(
        "SELECT * FROM mails WHERE player_id = ? ORDER BY id", (pid,))]


def test_cooldown_refused_331009_and_reset_costs_100(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    reset = lambda: handlers[(7, 3017)](session, _req(reg, "ArenaResetCdReq"))  # noqa: E731
    assert reset().status == 331010
    assert _fight(reg, world, 1900, WEAK_LINE).status == 0
    assert _fight(reg, world, 1900, WEAK_LINE).status == 331009
    res = reset()
    assert res.status == 0
    assert _diamond(conn, pid) == 10000 - 100
    assert _arena_row(conn, pid)["cd_until"] == 0
    assert reset().status == 331010
    assert _fight(reg, world, 1900, WEAK_LINE).status == 0
    conn.execute("UPDATE players SET diamond = 99 WHERE id = ?", (pid,))
    conn.commit()
    assert reset().status == 327938
    assert _diamond(conn, pid) == 99
    res.SerializeToString()


def test_buy_fight_tiers(reg, world) -> None:
    conn, pid, handlers, session, clock = world
    _join(reg, world)
    buy = lambda: handlers[(7, 3015)](session, _req(reg, "ArenaBuyFightReq"))  # noqa: E731
    # ARENA_ATTACK_COST 200|2,400|2,...: two buys at 200, then 400
    for _ in range(3):
        assert buy().status == 0
    assert _diamond(conn, pid) == 10000 - 200 - 200 - 400
    assert _arena_row(conn, pid)["paid_count"] == 3
    # 5 + 3 fights now
    for _ in range(8):
        assert _fight(reg, world, 1900, WEAK_LINE).status == 0
        clock.now += 181
    assert _fight(reg, world, 1900, WEAK_LINE).status == 331014
    conn.execute("UPDATE players SET diamond = 10 WHERE id = ?", (pid,))
    conn.commit()
    assert buy().status == 327938
    conn.execute("UPDATE arena SET paid_count = 99 WHERE player_id = ?", (pid,))
    conn.execute("UPDATE players SET diamond = 100000 WHERE id = ?", (pid,))
    conn.commit()
    res = buy()
    assert res.status == 331015 and _diamond(conn, pid) == 100000
    res.SerializeToString()


def test_score_prize_once(reg, world) -> None:
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    claim = lambda s: handlers[(7, 3019)](session, _req(reg, "ArenaScorePrizeReq", score=s))  # noqa: E731
    assert claim(2).status == 331521
    _fight(reg, world, 1900, WEAK_LINE)          # ARENA_FAIL_SCORE 2
    items_before = conn.execute("SELECT COUNT(*) FROM items WHERE player_id = ?", (pid,)).fetchone()[0]
    res = claim(2)
    assert res.status == 0
    assert _arena_row(conn, pid)["prize_mask"] == 0b1
    gold_or_items = conn.execute(
        "SELECT gold FROM players WHERE id = ?", (pid,)).fetchone()[0] > 0 or conn.execute(
        "SELECT COUNT(*) FROM items WHERE player_id = ?", (pid,)).fetchone()[0] > items_before
    assert gold_or_items
    assert claim(2).status == 332034
    assert claim(4).status == 331521
    assert claim(3).status == 331521             # not a tier
    assert _arena_row(conn, pid)["prize_mask"] == 0b1
    assert _join(reg, world).prize_score == 0b1
    res.SerializeToString()


def test_rank_mail_once_after_21h(reg, cfg, world) -> None:
    conn, pid, handlers, session, clock = world
    _join(reg, world)
    assert _mails(conn, pid) == []
    clock.now = datetime(2026, 11, 30, 20, 59).timestamp()
    _join(reg, world)
    assert _mails(conn, pid) == []
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    session.outbox.clear()
    _join(reg, world)
    _join(reg, world)
    mails = _mails(conn, pid)
    assert [(e, b) for e, b, _ in mails] == [(1110, "2001")]
    assert mails[0][2], "mail 1110 carries the rank tier's drops"
    assert _pushes(session, 7)
    clock.now = datetime(2026, 12, 1, 3, 0).timestamp()
    _join(reg, world)
    assert len(_mails(conn, pid)) == 1
    clock.now = datetime(2026, 12, 1, 21, 0).timestamp()
    _join(reg, world)
    assert [e for e, _, _ in _mails(conn, pid)] == [1110, 1110]


def test_day_reset_at_5am(reg, world) -> None:
    conn, pid, handlers, session, clock = world
    _join(reg, world)
    handlers[(7, 3015)](session, _req(reg, "ArenaBuyFightReq"))
    handlers[(7, 3003)](session, _req(reg, "ArenaGetEnemyReq"))
    _fight(reg, world, 1900, WEAK_LINE)
    clock.now += 181
    _fight(reg, world, 1900, WEAK_LINE)          # score 4: tiers 2 and 4 reached
    handlers[(7, 3019)](session, _req(reg, "ArenaScorePrizeReq", score=2))
    clock.now = datetime(2026, 12, 1, 4, 59).timestamp()
    _join(reg, world)
    row = _arena_row(conn, pid)
    assert (row["daily_count"], row["score"], row["prize_mask"]) == (2, 4, 0b1)
    clock.now = datetime(2026, 12, 1, 5, 0).timestamp()
    res = _join(reg, world)
    assert (res.daily_count, res.paid_count, res.refresh_count, res.score, res.prize_score) == (
        0, 0, 0, 0, 0)
    assert res.rank == 2001
    # mail 1120 pays the reached tier 4 that was not claimed; 1110 for 30-11 21:00
    mails = _mails(conn, pid)
    assert sorted(e for e, _, _ in mails) == [1110, 1120]
    (score_mail,) = [m for m in mails if m[0] == 1120]
    assert score_mail[1] == "4" and score_mail[2]
    clock.now = datetime(2026, 12, 1, 6, 0).timestamp()
    _join(reg, world)
    assert len(_mails(conn, pid)) == 2


# --- grants and mails commit together with their state ------------------------

def _raises(*a, **k):
    raise RuntimeError("grant failed")


def _deliver_then_crash(monkeypatch):
    """mail.deliver that stores (and commits) its mail, then raises once."""
    from server.modules import mail
    real, calls = mail.deliver, []

    def wrapped(*a, **k):
        out = real(*a, **k)
        if not calls:
            calls.append(out)
            raise RuntimeError("crash after the mail")
        return out
    monkeypatch.setattr(mail, "deliver", wrapped)


def test_rank_mail_not_sent_twice_after_a_crash(reg, world, monkeypatch) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    _deliver_then_crash(monkeypatch)
    with pytest.raises(RuntimeError):
        _join(reg, world)
    conn.commit()
    _join(reg, world)
    assert [e for e, _, _ in _mails(conn, pid)] == [1110]


def test_score_mail_not_sent_twice_after_a_crash(reg, world, monkeypatch) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    _fight(reg, world, 1900, WEAK_LINE)          # score 2, tier 2 unclaimed
    clock.now = datetime(2026, 12, 1, 5, 0).timestamp()
    _deliver_then_crash(monkeypatch)
    with pytest.raises(RuntimeError):
        _join(reg, world)
    conn.commit()
    _join(reg, world)
    assert sorted(e for e, _, _ in _mails(conn, pid)) == [1110, 1120]


@pytest.mark.parametrize("target", ["deliver", "add_hero_xp"])
def test_won_fight_whose_grant_fails_changes_nothing(reg, world, monkeypatch, target) -> None:
    from server import db
    from server.modules import mail
    conn, pid, _, _, _ = world
    _join(reg, world)
    best = 2001
    if target == "add_hero_xp":
        # no best-rank mail, so the hero xp is the first grant that commits
        best = 1800
        conn.execute("UPDATE arena SET best_rank = ? WHERE player_id = ?", (best, pid))
        conn.commit()
    monkeypatch.setattr(mail if target == "deliver" else db, target, _raises)
    with pytest.raises(RuntimeError):
        _fight(reg, world, 1900, STRONG_LINE)
    conn.commit()                               # any later commit on the connection
    row = _arena_row(conn, pid)
    assert (row["rank"], row["best_rank"], row["daily_count"]) == (2001, best, 0)
    assert conn.execute("SELECT COUNT(*) FROM arena_records").fetchone()[0] == 0
    assert _diamond(conn, pid) == 10000


def test_score_prize_whose_grant_fails_keeps_the_tier(reg, world, monkeypatch) -> None:
    from server.modules import item
    conn, pid, handlers, session, _ = world
    _join(reg, world)
    _fight(reg, world, 1900, WEAK_LINE)          # ARENA_FAIL_SCORE 2
    monkeypatch.setattr(item, "grant_prizes", _raises)
    with pytest.raises(RuntimeError):
        handlers[(7, 3019)](session, _req(reg, "ArenaScorePrizeReq", score=2))
    conn.commit()
    assert _arena_row(conn, pid)["prize_mask"] == 0


# --- arena points feed the guild's daily activity (O-W5-7) --------------------

def test_fights_feed_the_guild_activity(reg, cfg, world) -> None:
    conn, pid, _, _, clock = world
    gid = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (pid, int(T0))
    ).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    _join(reg, world)
    level_exp = lambda: tuple(conn.execute(  # noqa: E731
        "SELECT level, exp FROM guilds WHERE id = ?", (gid,)).fetchone())
    rate = float(cfg.variable("ARENA_SCORE_CALC_ACTIVITY"))          # 0.02
    lost = _fight(reg, world, 1900, WEAK_LINE)                       # ARENA_FAIL_SCORE 2
    assert lost.fight_result == 0
    assert round(int(cfg.variable("ARENA_FAIL_SCORE")) / rate) == 100
    # O-W10-1: 100 x max_member 25 (level 1) = 2500 -> level 3, exp 1000
    assert level_exp() == (3, 1000)
    clock.now += 181
    won = _fight(reg, world, 1900, STRONG_LINE)                      # ARENA_WIN_SCORE 2
    assert won.fight_result == 1
    assert round(int(cfg.variable("ARENA_WIN_SCORE")) / rate) == 100
    # 100 x 26 (level 3) = 2600 -> level 5, exp 100
    assert level_exp() == (5, 100)
    task = conn.execute(
        "SELECT progress FROM events WHERE player_id = ? AND entry = 14060", (pid,)).fetchone()
    assert task is not None and int(task["progress"]) == 100 + 100   # personal, unmirrored


def test_fight_without_a_guild_feeds_nothing(reg, world) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    assert _fight(reg, world, 1900, WEAK_LINE).status == 0
    assert conn.execute("SELECT COUNT(*) FROM guilds").fetchone()[0] == 0
    assert _arena_row(conn, pid)["daily_count"] == 1


# --- a won fight commits rank, prizes, xp, events and guild activity at once ---

def _then_raise(monkeypatch, module, name):
    """module.name runs (with whatever commit it does), then raises."""
    real = getattr(module, name)

    def wrapped(*a, **k):
        real(*a, **k)
        raise RuntimeError(f"{name} failed after its writes")
    monkeypatch.setattr(module, name, wrapped)


@pytest.mark.parametrize("step", ["mail.deliver", "add_hero_xp", "add_angel_xp", "events.bump",
                                  "guild.add_arena_score"])
def test_won_fight_failing_late_leaves_the_db_as_before(reg, world, monkeypatch, step) -> None:
    from server import db
    from server.modules import events, guild, mail
    conn, pid, _, session, _ = world
    gid = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (pid, int(T0))
    ).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    _join(reg, world)
    before = list(conn.iterdump())
    queued = len(session.outbox)
    module, name = {
        "mail.deliver": (mail, "deliver"), "add_hero_xp": (db, "add_hero_xp"), "add_angel_xp": (db, "add_angel_xp"),
        "events.bump": (events, "bump"), "guild.add_arena_score": (guild, "add_arena_score"),
    }[step]
    _then_raise(monkeypatch, module, name)
    with pytest.raises(RuntimeError):
        _fight(reg, world, 1900, STRONG_LINE)       # a win from 2001: the best-rank mail too
    conn.commit()                                   # any later commit on the connection
    assert list(conn.iterdump()) == before
    assert _diamond(conn, pid) == 10000
    assert len(session.outbox) == queued        # no push of the undone fight goes out


# --- the shared 21:00 settlement: the better of the two ranks (1110 / 1171) ---

def _top_arena(conn, pid, rank, mail_day="2026-11-30"):
    conn.execute(
        "INSERT INTO top_arena (player_id, rank, best_rank, day, rank_mail_day)"
        " VALUES (?, ?, ?, '2026-11-30', ?)", (pid, rank, rank, mail_day))
    conn.commit()


def _settle(reg, cfg, conn, pid, when, session=None):
    arena.roll_day(reg, cfg, conn, session, pid, when.timestamp(), random.Random(5))


def test_settlement_pays_1171_when_the_ancient_rank_is_better(reg, cfg, world) -> None:
    conn, pid, _, session, clock = world
    _join(reg, world)                            # arena 2001, marker 30-11 (before 21:00)
    _top_arena(conn, pid, 50)
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    session.outbox.clear()
    _join(reg, world)
    _join(reg, world)
    mails = _mails(conn, pid)
    assert [(e, b) for e, b, _ in mails] == [(1171, "50")]
    assert mails[0][2], "mail 1171 carries the rank tier's drops"
    assert _pushes(session, 7)
    clock.now = datetime(2026, 12, 1, 3, 0).timestamp()
    _join(reg, world)
    assert len(_mails(conn, pid)) == 1
    clock.now = datetime(2026, 12, 1, 21, 0).timestamp()
    _join(reg, world)
    assert [e for e, _, _ in _mails(conn, pid)] == [1171, 1171]


@pytest.mark.parametrize("arena_rank, top_rank, body", [
    (2001, 2001, "2001"),                        # a tie is the arena's
    (100, 500, "100"),                           # the arena rank is better
])
def test_settlement_pays_1110_on_a_tie_or_a_better_arena_rank(
        reg, cfg, world, arena_rank, top_rank, body) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    conn.execute("UPDATE arena SET rank = ? WHERE player_id = ?", (arena_rank, pid))
    conn.commit()
    _top_arena(conn, pid, top_rank)
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    _join(reg, world)
    assert [(e, b) for e, b, _ in _mails(conn, pid)] == [(1110, body)]


def test_top_arena_only_player_gets_1171_once_a_day(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _top_arena(conn, pid, 300, mail_day="2026-11-29")
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 20, 0))
    assert _mails(conn, pid) == []               # 29-11 already settled, 30-11 not yet due
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 21, 30))
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 23, 0))
    assert [(e, b) for e, b, _ in _mails(conn, pid)] == [(1171, "300")]
    assert _arena_row(conn, pid) is None         # the settlement does not enrol the arena


def test_no_row_in_either_arena_no_mail(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 21, 30))
    assert _mails(conn, pid) == []


def test_settlement_catch_up_is_one_mail_at_the_current_rank(reg, cfg, world) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    conn.execute("UPDATE arena SET rank_mail_day = '2026-11-26' WHERE player_id = ?", (pid,))
    conn.commit()
    _top_arena(conn, pid, 40, mail_day="2026-11-26")
    clock.now = datetime(2026, 12, 1, 10, 0).timestamp()   # 26-11 .. 30-11 21:00 missed
    _join(reg, world)
    _join(reg, world)
    assert [(e, b) for e, b, _ in _mails(conn, pid)] == [(1171, "40")]


@pytest.mark.parametrize("top_rank, drop", [(1, 500000), (50, 500210), (2000, 500260)])
def test_settlement_prize_is_the_daily_rank_tier_of_the_better_rank(
        reg, cfg, world, monkeypatch, top_rank, drop) -> None:
    from server.modules import drops
    conn, pid, _, _, clock = world
    _join(reg, world)
    conn.execute("UPDATE arena SET rank = 2001 WHERE player_id = ?", (pid,))
    conn.commit()
    _top_arena(conn, pid, top_rank)
    rolled, real = [], drops.roll
    monkeypatch.setattr(drops, "roll", lambda c, d, r=None: rolled.append(d) or real(c, d, r))
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    _join(reg, world)
    expected = 1110 if top_rank >= 2001 else 1171
    assert [e for e, _, _ in _mails(conn, pid)] == [expected]
    assert rolled == [cfg.arena_rank_prize(top_rank)] == [drop]


def test_1171_not_sent_twice_after_a_crash(reg, world, monkeypatch) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    _top_arena(conn, pid, 50)
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    _deliver_then_crash(monkeypatch)
    with pytest.raises(RuntimeError):
        _join(reg, world)
    conn.commit()
    _join(reg, world)
    assert [e for e, _, _ in _mails(conn, pid)] == [1171]


# --- an arena join keeps a settlement the ancient arena already owed ----------

def test_arena_join_pays_the_settlement_the_ancient_arena_owed(reg, cfg, world) -> None:
    conn, pid, _, _, clock = world
    _top_arena(conn, pid, 300, mail_day="2026-11-29")
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 20, 0))    # login: nothing due
    assert _mails(conn, pid) == []
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    _join(reg, world)                            # enters the arena at 2001
    assert [(e, b) for e, b, _ in _mails(conn, pid)] == [(1171, "300")]
    assert _arena_row(conn, pid)["rank_mail_day"] == "2026-11-30"
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 22, 0))
    _join(reg, world)
    assert len(_mails(conn, pid)) == 1


def test_arena_join_catches_up_an_owed_settlement_as_1110(reg, cfg, world) -> None:
    conn, pid, _, _, clock = world
    _top_arena(conn, pid, 2001, mail_day="2026-11-26")
    clock.now = datetime(2026, 12, 1, 10, 0).timestamp()   # 27-11 .. 30-11 missed
    _join(reg, world)                            # arena 2001 ties the ancient arena
    _join(reg, world)
    assert [(e, b) for e, b, _ in _mails(conn, pid)] == [(1110, "2001")]


def test_arena_only_player_joining_the_ancient_arena_gets_no_extra_mail(
        reg, cfg, world, settings) -> None:
    from server.modules import toparena
    conn, pid, _, session, clock = world
    _join(reg, world)                            # 10:00 30-11: 30-11 21:00 still due
    conn.execute("UPDATE players SET level = 60 WHERE id = ?", (pid,))
    conn.commit()
    clock.now = datetime(2026, 11, 30, 21, 30).timestamp()
    top = toparena.handlers(reg, settings, conn, cfg, rng=random.Random(5), clock=clock)
    top[(7, 3029)](session, _req(reg, "TopArenaJoinReq"))
    _join(reg, world)
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 23, 0))
    assert [(e, b) for e, b, _ in _mails(conn, pid)] == [(1110, "2001")]


def test_1171_on_the_top_arena_marker_not_sent_twice_after_a_crash(
        reg, cfg, world, monkeypatch) -> None:
    conn, pid, _, _, _ = world
    _top_arena(conn, pid, 300, mail_day="2026-11-29")
    _deliver_then_crash(monkeypatch)
    with pytest.raises(RuntimeError):
        _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 21, 30))
    conn.commit()
    _settle(reg, cfg, conn, pid, datetime(2026, 11, 30, 21, 40))
    assert [e for e, _, _ in _mails(conn, pid)] == [1171]
    assert _arena_row(conn, pid) is None


# --- Wave 6 B3: spar a bot, 5_2513 (O-W6-5) -----------------------------------

def _spar(reg, world, who, line=STRONG_LINE, angel=ANGEL):
    _, _, handlers, session, _ = world
    req = _req(reg, "PkReq", player_id=who, heroes=line, angel=angel, player_type=1,
               nickname=" ", district_id=0, district_name="")
    return handlers[(5, 2513)](session, req)


def _spar_cols(conn, pid):
    row = conn.execute("SELECT spar_used, spar_day FROM players WHERE id = ?", (pid,)).fetchone()
    return int(row["spar_used"]), row["spar_day"]


def _reports(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM fight_reports").fetchone()[0]


BOT_1900 = arena.BOT_OBJ_BASE + 1900


def _refused(world, res, caplog, code, left):
    # PkRes has no status: the code goes out in the header (session.reply_status),
    # so the client floats it and never sends 211_2251 {0} (owner ruling (a)).
    session = world[3]
    assert session.reply_status == code
    session.reply_status = 0  # the dispatcher clears it after every frame
    assert (res.fight_result, res.pk_num, res.cd, res.report_id) == (0, left, 0, 0)
    assert any(r.levelname == "WARNING" and str(code) in r.getMessage() for r in caplog.records)
    res.SerializeToString()


def test_spar_below_25_refused(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    conn.execute("UPDATE players SET level = 24 WHERE id = ?", (pid,))
    conn.commit()
    _refused(world, _spar(reg, world, BOT_1900), caplog, 327957, 10)
    assert _reports(conn) == 0 and _spar_cols(conn, pid) == (0, "")


def test_spar_stronger_wins_report_type_13(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    res = _spar(reg, world, BOT_1900)
    assert (res.fight_result, res.pk_num, res.cd) == (1, 9, 60)
    assert world[3].reply_status == 0
    assert res.cd == player.SPAR_CD and res.report_id > 0
    rep = _report(reg, cfg, world, res.report_id)
    assert (rep.status, rep.fight_type, rep.fight_result, rep.fight_score) == (0, 13, 1, 3)
    bot = bots.bot(reg, cfg, conn, pid, 1900)
    assert rep.teams[1].team.name == bot.nickname
    assert sorted(u.refer for u in rep.teams[0].team.units if u.type == 1) == sorted(STRONG)
    res.SerializeToString()


def test_spar_weaker_loses_and_rank_unchanged(reg, cfg, world) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    res = _spar(reg, world, BOT_1900, WEAK_LINE)
    assert (res.fight_result, res.pk_num, res.cd) == (0, 9, 60) and res.report_id > 0
    rep = _report(reg, cfg, world, res.report_id)
    assert (rep.fight_type, rep.fight_result, rep.fight_score) == (13, 0, 0)
    row = _arena_row(conn, pid)
    assert (row["rank"], row["best_rank"], row["daily_count"]) == (2001, 2001, 0)


def test_spar_counts_down_pk_num(reg, world) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    assert [_spar(reg, world, BOT_1900).pk_num for _ in range(3)] == [9, 8, 7]
    assert _spar_cols(conn, pid) == (3, "2026-11-30")


def test_eleventh_spar_refused_338024(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    for _ in range(player.SPAR_DAILY):
        assert _spar(reg, world, BOT_1900).report_id > 0
    _refused(world, _spar(reg, world, BOT_1900), caplog, 338024, 0)
    assert _reports(conn) == 10 and _spar_cols(conn, pid) == (10, "2026-11-30")


def test_spar_inside_client_cooldown_is_fought(reg, world) -> None:
    """The cooldown lives only in client memory (ClientPlayer.lua:792-799,
    O-W6-5): a second spar at the same second is fought, not refused."""
    _join(reg, world)
    first, second = _spar(reg, world, BOT_1900), _spar(reg, world, BOT_1900)
    assert first.report_id > 0 and second.report_id > first.report_id
    assert second.pk_num == 8


def test_spar_unknown_id_refused_335093(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    # no arena row yet: no bot is anyone's opponent
    _refused(world, _spar(reg, world, BOT_1900), caplog, 335093, 10)
    assert _arena_row(conn, pid) is None
    _join(reg, world)
    for who in (12345, pid, arena.BOT_OBJ_BASE + bots.LADDER + 1):
        caplog.clear()
        _refused(world, _spar(reg, world, who), caplog, 335093, 10)
    assert _reports(conn) == 0 and _spar_cols(conn, pid) == (0, "")


def test_spar_bot_at_own_rank_refused_335093(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    conn.execute("UPDATE arena SET rank = 1900 WHERE player_id = ?", (pid,))
    conn.commit()
    _refused(world, _spar(reg, world, BOT_1900), caplog, 335093, 10)
    assert _reports(conn) == 0


def test_spar_unowned_hero_refused_327941(reg, world, caplog) -> None:
    conn, pid, _, _, _ = world
    _join(reg, world)
    _refused(world, _spar(reg, world, BOT_1900, [106000, 0, 0, 0, 0, 0]), caplog, 327941, 10)
    assert _reports(conn) == 0 and _spar_cols(conn, pid) == (0, "")


def test_spar_resets_at_5am(reg, world, caplog) -> None:
    conn, pid, _, _, clock = world
    _join(reg, world)
    conn.execute("UPDATE players SET spar_used = 10, spar_day = '2026-11-30' WHERE id = ?", (pid,))
    conn.commit()
    clock.now = datetime(2026, 12, 1, 4, 59).timestamp()
    _refused(world, _spar(reg, world, BOT_1900), caplog, 338024, 0)
    clock.now = datetime(2026, 12, 1, 5, 0).timestamp()
    res = _spar(reg, world, BOT_1900)
    assert res.report_id > 0 and res.pk_num == 9
    assert _spar_cols(conn, pid) == (1, "2026-12-01")


def _snapshot(conn, pid):
    """Every row a spar must not touch: all tables but fight_reports, and the
    players row without its two spar columns."""
    out = {}
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"
                             " AND name NOT IN ('fight_reports', 'players', 'sqlite_sequence')"):
        out[t] = [tuple(r) for r in conn.execute(f"SELECT * FROM {t}")]
    row = dict(conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone())
    del row["spar_used"], row["spar_day"]
    out["players"] = row
    return out


def test_spar_changes_no_arena_state(reg, world) -> None:
    conn, pid, _, session, _ = world
    gid = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (pid, int(T0))
    ).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    _join(reg, world)
    before = _snapshot(conn, pid)
    session.outbox.clear()
    assert _spar(reg, world, BOT_1900).fight_result == 1
    assert _spar(reg, world, BOT_1900, WEAK_LINE).fight_result == 0
    assert _snapshot(conn, pid) == before
    assert session.outbox == []


def test_spar_failing_after_the_report_leaves_the_db_as_before(reg, world, monkeypatch) -> None:
    """Standing rule 9: the report and the count commit together."""
    conn, pid, _, session, _ = world
    _join(reg, world)
    before = list(conn.iterdump())
    queued = len(session.outbox)
    _then_raise(monkeypatch, fightreport, "save")
    with pytest.raises(RuntimeError):
        _spar(reg, world, BOT_1900)
    conn.commit()                                   # any later commit on the connection
    assert list(conn.iterdump()) == before
    assert len(session.outbox) == queued
