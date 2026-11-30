"""Arena against bots (plan B2 Wave 5 B1): 7_3001-7_3025."""

import json
import random
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_angel, grant_hero
from server.modules import arena, bots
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
        assert e.player_type == 2 and e.player_id == -e.rank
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
    assert [h.SerializeToString() for h in res.heroes] == [h.SerializeToString() for h in b.heroes]
    assert res.angel.entry == b.angel.entry
    own = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=pid, player_type=1))
    assert own.status == 0 and sorted(h.entry for h in own.heroes) == sorted(STRONG)
    assert own.angel.entry == ANGEL
    bad = handlers[(7, 3007)](session, _req(reg, "ArenaQueryPlayerReq", player_id=-2001, player_type=2))
    assert bad.status == 331011
    res.SerializeToString()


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
