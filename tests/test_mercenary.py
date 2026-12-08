"""Guild camp (plan B2 Wave 6 B5): 5_2339, 5_2341, 5_2343, 5_2347, 5_2433."""

import json
import logging
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero
from server.modules import bots, mercenary, team
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = datetime(2026, 12, 1, 10, 0).timestamp()
HERO_A = 100000
HERO_B = 104000
NOT_OWNED = 101000
MAIL_CALLBACK = 100130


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


def _make(settings, cfg, reg, guild=True):
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "Stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 40 WHERE id = ?", (pid,))
    if guild:
        cur = conn.execute(
            "INSERT INTO guilds (owner, name, created) VALUES (?, 'Lions', ?)", (pid, int(T0)))
        conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (cur.lastrowid, pid))
    conn.commit()
    grant_hero(conn, pid, HERO_A, quality=10, star=1, level=40)
    grant_hero(conn, pid, HERO_B, quality=30, star=3, level=40)
    clock = Clock(T0)
    handlers = mercenary.handlers(reg, settings, conn, cfg, clock=clock)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, clock


@pytest.fixture
def world(settings, cfg, reg):
    return _make(settings, cfg, reg)


def _req(reg, name, **kw):
    return reg.message_class(name)(**kw)


def _station(reg, world, entry, pos):
    _, _, h, session, _ = world
    return h[(5, 2341)](session, _req(reg, "HeroRentOutNewReq", entry=entry, pos=pos))


def _query(reg, world):
    _, _, h, session, _ = world
    return h[(5, 2339)](session, _req(reg, "QueryHeroMarketNewReq"))


def _callback(reg, world, entry):
    _, _, h, session, _ = world
    return h[(5, 2343)](session, _req(reg, "HeroCallbackNewReq", entry=entry))


def _camp(conn, pid):
    return [tuple(r) for r in conn.execute(
        "SELECT pos, hero_entry, since FROM camp WHERE player_id = ? ORDER BY pos", (pid,))]


def _per_tick(conn, cfg, reg, pid, entry):
    row = conn.execute(
        "SELECT * FROM heroes WHERE player_id = ? AND entry = ?", (pid, entry)).fetchone()
    power = bots.power([team.build_fight_unit(reg, cfg, row, 1, conn=conn)])
    return int(int(row["level"]) * 0.3 + power * 0.003)


def test_station_hero_in_free_slot(reg, world):
    conn, pid, _, _, _ = world
    res = _station(reg, world, HERO_A, 0)
    assert res.rent.entry == HERO_A
    assert res.rent.pos == 0
    assert res.rent.HasField("pos")
    assert res.rent.rent_time == int(T0)
    assert res.rent.hero_level == 40
    assert res.rent.incoming == 0 and res.rent.rent_count == 0 and res.rent.renter_id == 0
    assert _camp(conn, pid) == [(0, HERO_A, int(T0))]
    q = _query(reg, world)
    assert [(r.entry, r.pos) for r in q.rents] == [(HERO_A, 0)]


def test_slot3_needs_vip5_and_level50(reg, world, caplog):
    conn, pid, _, _, _ = world
    caplog.set_level(logging.WARNING)
    res = _station(reg, world, HERO_A, 2)
    assert not res.HasField("rent")
    assert "333612" in caplog.text
    assert _camp(conn, pid) == []
    conn.execute("UPDATE players SET vip = 5 WHERE id = ?", (pid,))
    conn.commit()
    _station(reg, world, HERO_A, 2)
    assert _camp(conn, pid) == []
    conn.execute("UPDATE players SET level = 50 WHERE id = ?", (pid,))
    conn.commit()
    res = _station(reg, world, HERO_A, 2)
    assert res.rent.pos == 2
    assert _camp(conn, pid) == [(2, HERO_A, int(T0))]
    # slot 5 does not exist
    caplog.clear()
    _station(reg, world, HERO_B, 4)
    assert "333612" in caplog.text
    assert len(_camp(conn, pid)) == 1


def test_station_unowned_refused(reg, world, caplog):
    conn, pid, _, _, _ = world
    caplog.set_level(logging.WARNING)
    res = _station(reg, world, NOT_OWNED, 0)
    assert not res.HasField("rent")
    assert "327941" in caplog.text
    assert _camp(conn, pid) == []


def test_station_refusals_answer_the_slot_as_it_is(reg, world, caplog):
    """Run 20a: HeroRentOutNewRes has no status and the 5_2342 listener writes
    any `rent` into the slot it asked for, so a refusal answers that slot's
    true occupant (or none)."""
    conn, pid, _, _, _ = world
    caplog.set_level(logging.WARNING)
    _station(reg, world, HERO_A, 0)
    res = _station(reg, world, HERO_A, 1)  # already stationed in slot 0
    assert "331778" in caplog.text
    assert not res.HasField("rent")
    caplog.clear()
    res = _station(reg, world, HERO_B, 0)  # slot 0 taken
    assert "333612" in caplog.text
    assert res.rent.entry == HERO_A and res.rent.pos == 0
    assert _camp(conn, pid) == [(0, HERO_A, int(T0))]


def test_income_per_60s_by_level_and_power(reg, cfg, world):
    conn, pid, _, _, clock = world
    _station(reg, world, HERO_B, 1)
    per = _per_tick(conn, cfg, reg, pid, HERO_B)
    assert per > 0
    clock.now = T0 + 59
    assert _query(reg, world).rents[0].incoming == 0
    clock.now = T0 + 60
    assert _query(reg, world).rents[0].incoming == per
    clock.now = T0 + 60 * 7 + 30
    q = _query(reg, world)
    assert q.rents[0].incoming == per * 7
    assert q.rents[0].hero_ability > 0
    assert q.day_incoming == 0


def test_callback_before_1800s_refused_333611(reg, world, caplog):
    conn, pid, _, session, clock = world
    _station(reg, world, HERO_A, 0)
    caplog.set_level(logging.WARNING)
    clock.now = T0 + 1799
    assert _callback(reg, world, HERO_A) is None
    assert "333611" in caplog.text
    assert _camp(conn, pid) == [(0, HERO_A, int(T0))]
    assert conn.execute("SELECT COUNT(*) FROM mails").fetchone()[0] == 0
    # Run 20a: a rent in 5_2344 makes the client clear the slot (fireHero),
    # so the refusal queues the Res without one.
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2344)]
    assert not session.outbox[0][2].HasField("rent")


def test_callback_not_stationed_refused_331778(reg, world, caplog):
    conn, pid, _, session, _ = world
    caplog.set_level(logging.WARNING)
    assert _callback(reg, world, HERO_A) is None
    assert "331778" in caplog.text
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2344)]
    assert not session.outbox[0][2].HasField("rent")


def test_callback_mails_100130_with_gold(reg, cfg, world):
    conn, pid, _, session, clock = world
    _station(reg, world, HERO_A, 1)
    per = _per_tick(conn, cfg, reg, pid, HERO_A)
    gold_before = conn.execute("SELECT gold FROM players WHERE id = ?", (pid,)).fetchone()[0]
    clock.now = T0 + 1800 + 45
    assert _callback(reg, world, HERO_A) is None
    mails = conn.execute("SELECT entry, attachments FROM mails WHERE player_id = ?",
                         (pid,)).fetchall()
    assert [(m[0], json.loads(m[1])) for m in mails] == [(MAIL_CALLBACK, [[1, 0, per * 30]])]
    assert _camp(conn, pid) == []
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008), (5, 2344)]
    rent = session.outbox[1][2].rent
    assert rent.entry == HERO_A and rent.pos == 1 and rent.incoming == per * 30
    # gold comes with the mail, not directly
    assert conn.execute("SELECT gold FROM players WHERE id = ?",
                        (pid,)).fetchone()[0] == gold_before


def _arena_rank(conn, pid, rank):
    conn.execute("INSERT INTO arena (player_id, rank, best_rank) VALUES (?, ?, ?)",
                 (pid, rank, rank))
    conn.commit()


def _hire_list(reg, world, op=1):
    _, _, h, session, _ = world
    return h[(5, 2347)](session, _req(reg, "QueryAllHeroMarketNewReq", op=op))


def test_hire_list_holds_six_bots_above_the_player(reg, world):
    """O-W8-9: one rent per bot of the six arena ranks just above the player's."""
    conn, pid, _, _, _ = world
    _arena_rank(conn, pid, 1805)
    for op in (0, 1):
        res = _hire_list(reg, world, op)
        assert [r.renter_id for r in res.rents] == [
            bots.BOT_OBJ_BASE + rank for rank in range(1804, 1798, -1)]
        assert res.tech_mercenaries_strengthen_lvl == 0
        assert res.SerializeToString() is not None


def test_hire_list_without_arena_row_uses_ranks_1_to_6(reg, world):
    res = _hire_list(reg, world)
    assert [r.renter_id for r in res.rents] == [
        bots.BOT_OBJ_BASE + rank for rank in range(1, 7)]


def test_hire_list_near_the_top_fills_from_below(reg, world):
    """Fewer than six ranks above the player: the nearest ranks below fill
    the list, the player's own rank is never a bot."""
    conn, pid, _, _, _ = world
    _arena_rank(conn, pid, 3)
    assert [r.renter_id - bots.BOT_OBJ_BASE for r in _hire_list(reg, world).rents] == [
        2, 1, 4, 5, 6, 7]


def test_rent_hero_is_the_bots_strongest(reg, cfg, world):
    conn, pid, _, _, _ = world
    res = _hire_list(reg, world)
    assert len(res.rents) == 6
    for rent in res.rents:
        b = bots.bot(reg, cfg, conn, pid, rent.renter_id - bots.BOT_OBJ_BASE)
        heroes = [u for u in b.units if u.type == bots.UNIT_TYPE_HERO]
        best = max(heroes, key=lambda u: u.ability)
        assert rent.entry == best.refer
        assert rent.hero_ability == best.ability == max(u.ability for u in heroes)
        assert (rent.hero_level, rent.hero_quality, rent.hero_star) == (
            best.level, best.quality, best.star)
        assert rent.hero_level == 40
        assert rent.model == best.model
        assert rent.renter_name == b.nickname


def test_bot_hero_view_answers_client_hero(reg, world):
    _, _, h, session, _ = world
    rent = _hire_list(reg, world).rents[2]
    res = h[(5, 2433)](session, _req(reg, "QueryPlayerTeamReq", player_id=rent.renter_id,
                                     heroes=[rent.entry]))
    assert [x.entry for x in res.heroes] == [rent.entry]
    view = res.heroes[0]
    assert (view.level, view.quality, view.star) == (
        rent.hero_level, rent.hero_quality, rent.hero_star)
    assert view.unit.max_hp > 0
    assert res.SerializeToString() is not None
    # a hero the bot does not rent out answers nothing
    res = h[(5, 2433)](session, _req(reg, "QueryPlayerTeamReq", player_id=rent.renter_id,
                                     heroes=[NOT_OWNED]))
    assert len(res.heroes) == 0


def test_query_team_own_heroes_only(reg, world):
    _, pid, h, session, _ = world
    res = h[(5, 2433)](session, _req(reg, "QueryPlayerTeamReq", player_id=pid,
                                     heroes=[HERO_B, NOT_OWNED]))
    assert [x.entry for x in res.heroes] == [HERO_B]
    # rank 7 is outside the six bots of a player without an arena row (1..6)
    res = h[(5, 2433)](session, _req(reg, "QueryPlayerTeamReq", player_id=2000000007,
                                     heroes=[HERO_B]))
    assert len(res.heroes) == 0


def test_without_guild_everything_empty(reg, settings, cfg, caplog):
    w = _make(settings, cfg, reg, guild=False)
    conn, pid, h, session, _ = w
    caplog.set_level(logging.WARNING)
    assert len(_query(reg, w).rents) == 0
    res = _station(reg, w, HERO_A, 0)
    assert not res.HasField("rent")
    assert "333569" in caplog.text
    assert _camp(conn, pid) == []
    assert len(h[(5, 2347)](session, _req(reg, "QueryAllHeroMarketNewReq")).rents) == 0


def test_failed_callback_rolls_back_mail_and_row(reg, world, monkeypatch):
    conn, pid, _, session, clock = world
    _station(reg, world, HERO_A, 0)
    clock.now = T0 + 3600

    def boom(registry, sess):
        sess.queue(5, 2008, None)
        raise RuntimeError("forced after the first write")

    monkeypatch.setattr(mercenary.notify, "mail_arrived", boom)
    with pytest.raises(RuntimeError):
        _callback(reg, world, HERO_A)
    assert conn.execute("SELECT COUNT(*) FROM mails").fetchone()[0] == 0
    assert _camp(conn, pid) == [(0, HERO_A, int(T0))]
    assert session.outbox == []


def test_hire_bot_ability_is_its_power(reg, world):
    """O-W17-7: the hire bot's ClientHero (5_2433) carries bots.power of its
    unit, the same formula as the player's own heroes."""
    _, _, h, session, _ = world
    rent = _hire_list(reg, world).rents[2]
    res = h[(5, 2433)](session, _req(reg, "QueryPlayerTeamReq", player_id=rent.renter_id,
                                     heroes=[rent.entry]))
    view = res.heroes[0]
    assert view.ability == bots.power([view]) > 0
