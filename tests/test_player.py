"""QueryMyselfRes for a fresh player and the five main-city stubs.

Every server here binds 127.0.0.1 explicitly through bind_host (settings.host
stays the client-side address) and takes port 0, so assertions use server.port.
"""

import asyncio
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, find_player, grant_hero, grant_item
from server.modules import player
from server.net.registry import Registry
from server.net.server import Server, fill_required
from server.settings import Settings
from tests.test_server_core import Client, _run_server, _stop

STOCK = Path(".stock")
BIND = "127.0.0.1"


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg():
    conf = Config.load(STOCK)
    yield conf
    conf.close()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(STOCK, tmp_path / "player.db", "127.0.0.1", bind=BIND,
                    port=0, username="stefan", guide_id=0)


@pytest.fixture
def row(settings: Settings):
    conn = connect(settings.db_path)
    create_player(conn, "stefan", "stefan", guide_id=0)
    return conn, find_player(conn, "stefan")


def test_query_myself_res_serializes(reg, cfg, row) -> None:
    """Review Focus 1. The fixture is a bare create_player with no starting kit,
    so this character owns nothing yet; the kit is covered by test_login.py."""
    conn, r = row
    res = player.build_query_myself_res(reg, cfg, conn, r)
    raw = res.SerializeToString()
    assert raw  # non-empty
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(raw)
    assert parsed.status == 0
    assert parsed.player.username == "stefan"
    assert parsed.player.nickname == "stefan"
    assert parsed.player.level == 1
    assert parsed.HasField("stats")
    assert parsed.HasField("gold_trails")
    assert len(parsed.heroes) == 0
    assert len(parsed.inventory) == 0
    assert len(parsed.levels) == 0
    assert len(parsed.angels) == 0


def test_query_myself_res_carries_a_granted_hero(reg, cfg, row) -> None:
    """A character that owns a hero sends it inside QueryMyselfRes, and the
    whole message still serializes with its proto2 required fields set."""
    conn, r = row
    grant_hero(conn, int(r["id"]), 100000, 10, star=1, level=1)
    res = player.build_query_myself_res(reg, cfg, conn, r)
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    assert len(parsed.heroes) == 1
    assert parsed.heroes[0].entry == 100000
    assert parsed.heroes[0].prototype == 100000
    assert parsed.heroes[0].unit.max_hp == 100


def test_query_myself_res_carries_the_bag_merged_per_entry(reg, cfg, row) -> None:
    """The bag travels in QueryMyselfRes.inventory as one ClientStock per item
    entry: a repeat grant of an entry the player already owns raises its amount
    instead of adding a second stock, and the whole message still encodes with
    its proto2 required fields filled."""
    conn, r = row
    grant_item(conn, int(r["id"]), 10000, 3)
    grant_item(conn, int(r["id"]), 1100, 2)
    grant_item(conn, int(r["id"]), 10000, 1)
    res = player.build_query_myself_res(reg, cfg, conn, r)
    fill_required(res)
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    assert [(s.entry, s.amount) for s in parsed.inventory] == [(10000, 4), (1100, 2)]
    assert [s.index for s in parsed.inventory] == [0, 1]


def test_player_sets_every_field_lua_concatenates(reg, row) -> None:
    """Review Focus 2: ClientPlayer:updateData concatenates nobility_level."""
    _, r = row
    p = player.build_client_player(reg, r)
    assert p.HasField("nobility_level")
    assert p.HasField("nobility_exp")
    assert p.HasField("guild_id")


def test_client_player_sends_stored_nobility(reg, row) -> None:
    """W13 A3: ClientPlayer carries players.nobility_level / nobility_exp."""
    conn, r = row
    conn.execute("UPDATE players SET nobility_level = 3, nobility_exp = 1200"
                 " WHERE id = ?", (int(r["id"]),))
    conn.commit()
    p = player.build_client_player(reg, find_player(conn, "stefan"))
    assert (p.nobility_level, p.nobility_exp) == (3, 1200)


def test_every_required_client_player_field_is_set(reg, row) -> None:
    _, r = row
    p = player.build_client_player(reg, r)
    missing = [
        fd.name for fd in p.DESCRIPTOR.fields if fd.is_required and not p.HasField(fd.name)
    ]
    assert missing == []
    assert len([fd for fd in p.DESCRIPTOR.fields if fd.is_required]) == 30


def test_every_required_daily_stats_field_is_set(reg) -> None:
    s = player.build_daily_stats(reg)
    missing = [
        fd.name for fd in s.DESCRIPTOR.fields if fd.is_required and not s.HasField(fd.name)
    ]
    assert missing == []
    assert len([fd for fd in s.DESCRIPTOR.fields if fd.is_required]) == 19


def test_arena_and_goddess_trial_coins_come_from_the_stored_row(reg, settings) -> None:
    """ClientPlayer.lua:360-363 reads both off the login ClientPlayer."""
    conn = connect(settings.db_path)
    create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET arena_point = 1000, angel_money = 52")
    conn.commit()
    p = player.build_client_player(reg, find_player(conn, "stefan"))
    assert (p.arena_point, p.angel_money) == (1000, 52)


def test_guide_id_comes_from_the_stored_row(reg, settings) -> None:
    conn = connect(settings.db_path)
    create_player(conn, "stefan", "stefan", guide_id=14302)
    p = player.build_client_player(reg, find_player(conn, "stefan"))
    assert p.guide_id == 14302


def test_the_five_main_city_stubs_serialize(reg, settings, cfg) -> None:
    """Every explicit main-city Res must survive proto2 required-field encoding.
    Three remain: Wave 9 C1 moved 151_2041 to tourpoint and Wave 11 C1
    moved 153_2001 to magicgroup."""
    conn = connect(settings.db_path)
    handlers = player.handlers(reg, settings, conn, cfg)
    expected = {
        (5, 2317): "GameReadyRes",
        (5, 2801): "QueryMyPushMessageRes",
        (5, 2943): "QueryBtCardRecordRes",
    }
    for key, name in expected.items():
        res = handlers[key](None, None)
        assert res.DESCRIPTOR.name == name
        fill_required(res)
        res.SerializeToString()


def test_query_myself_over_a_socket(reg, settings, row, cfg) -> None:
    conn, _ = row

    async def scenario() -> None:
        server = Server(
            reg, settings, player.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)
        await c.send(5, 2005)
        frame = await c.recv()
        assert (frame.service, frame.cmd) == (5, 2006)
        res = reg.message_class("QueryMyselfRes")()
        res.ParseFromString(frame.body)
        assert res.player.username == "stefan"
        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_query_myself_without_any_character_answers_status_one(reg, settings, cfg) -> None:
    """No login and no row: a status 1 stub, never a crash."""
    conn = connect(settings.db_path)

    async def scenario() -> None:
        server = Server(
            reg, settings, player.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)
        await c.send(5, 2005)
        frame = await c.recv()
        assert (frame.service, frame.cmd) == (5, 2006)
        res = reg.message_class("QueryMyselfRes")()
        res.ParseFromString(frame.body)
        assert res.status == 1
        assert not res.HasField("player")
        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_the_five_main_city_messages_are_answered(reg, settings, row, cfg) -> None:
    conn, _ = row
    expected = {(5, 2317): 2318, (5, 2801): 2802, (5, 2943): 2944}

    async def scenario() -> None:
        server = Server(
            reg, settings, player.handlers(reg, settings, conn, cfg), bind_host=BIND
        )
        task, port = await _run_server(server)
        c = await Client.connect(port)
        for (service, cmd), res_cmd in expected.items():
            await c.send(service, cmd)
            frame = await c.recv()
            assert (frame.service, frame.cmd) == (service, res_cmd)
        assert server.sent_unknown == set()
        await c.close()
        await _stop(task)

    asyncio.run(scenario())


def test_bt_cards_carries_both_privilege_cards(reg) -> None:
    """Review Focus 5: RoleData:updateRechangeCardsList does for i = 1,#data
    over btCards, and RechangeCardPanel builds its boxes from the same
    variables.db key, so the entries must be 100000 and 100100 in that order."""
    from server.config import Config
    from server.modules.player import build_bt_cards

    cfg = Config.load(STOCK)
    res = build_bt_cards(reg, cfg)
    assert [c.entry for c in res.btCards] == [100000, 100100]
    assert [c.isActivation for c in res.btCards] == [False, False]
    assert [c.isAward for c in res.btCards] == [False, False]
    res.SerializeToString()
    cfg.close()


def test_bt_cards_fails_loud_when_the_award_key_is_missing(reg, monkeypatch) -> None:
    """An empty btCards is the Plan A crash shape: RoleData:updateRechangeCardsList
    measures the repeated field with #, so a silently empty list is worse than a
    refusal. A missing config value raises (Task 6 rule)."""
    from server.config import Config
    from server.modules.player import build_bt_cards

    cfg = Config.load(STOCK)
    monkeypatch.setattr(cfg, "variable", lambda key: None)
    with pytest.raises(KeyError, match="variables.BT_CARD_AWARD"):
        build_bt_cards(reg, cfg)
    cfg.close()


def test_query_myself_reports_the_regenerated_energy(reg, settings, cfg) -> None:
    """5_2005 answers with the lazily regenerated energy, not the stored one."""
    from server.net.server import Session

    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute(
        "UPDATE players SET energy = 10, energy_at = 0 WHERE id = ?", (pid,)
    )
    conn.commit()
    handlers = player.handlers(reg, settings, conn, cfg)
    # Session(writer=None) is safe: query_myself only returns a message.
    res = handlers[(5, 2005)](
        Session(writer=None, peer="t", bound_port=0),
        reg.message_class("QueryMyselfReq")(),
    )
    assert res.player.energy == 60
    assert res.player.max_energy == 60


def test_levels_and_last_level_reach_the_client(reg, settings, cfg) -> None:
    """LevelManager:readLastLevelInfo takes the unlock frontier from
    player.last_level, and readServerLevelInfo takes the stars from levels."""
    from server.db import set_last_level, upsert_level

    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    upsert_level(conn, pid, 10000, star=3, count_delta=1)
    set_last_level(conn, pid, 10000)
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    assert [(l.level, l.star, l.count) for l in res.levels] == [(10000, 3, 1)]
    assert res.player.last_level == 10000
    assert res.player.last_elite == 0
    res.SerializeToString()


def test_chapters_only_contains_real_chapter_entries(reg, settings, cfg) -> None:
    """Review Focus 3: LevelManager:readBoxInfo indexes chapterEntryTable by the
    entry we send, with no nil check, so an entry chapter_info does not know
    crashes the client."""
    from server.db import set_chapter_award

    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    set_chapter_award(conn, pid, 10000, 1)
    set_chapter_award(conn, pid, 424242, 1)        # not a chapter_info entry
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    assert [c.chapter for c in res.chapters] == [10000]
    assert res.chapters[0].award == 1
    res.SerializeToString()


def test_query_myself_sends_gve_money_as_guildlevel_point(reg, cfg, row) -> None:
    """ClientPlayer.lua:436: gve_money = d.guildlevel_point (field 50)."""
    conn, r = row
    conn.execute("UPDATE players SET gve_money = 125 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    assert res.player.guildlevel_point == 125


# --- Plan B2 T6: angels, mail flag, events, login-award bits, daily counters --

def _query(reg, cfg, conn, today=None):
    res = player.build_query_myself_res(
        reg, cfg, conn, find_player(conn, "stefan"), today=today
    )
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    return parsed


def test_query_myself_carries_owned_angels(reg, cfg, row) -> None:
    """AngelManager:parseAngel overlays QueryMyselfRes.angels on its roster,
    and above level 10 an empty list forces a logout (AngelManager.lua:60-68)."""
    from server.db import grant_angel

    conn, r = row
    grant_angel(conn, int(r["id"]), 500000, level=1, star=1)
    parsed = _query(reg, cfg, conn)
    assert [(a.angel_entry, a.star, a.level) for a in parsed.angels] == [(500000, 1, 1)]
    assert list(parsed.angels[0].spells) == [5000000, 5010000]
    assert len(parsed.angels[0].auras) == 6


def test_query_myself_mail_new_only_for_unchecked_unexpired(reg, cfg, row) -> None:
    import time

    conn, r = row
    pid, now = int(r["id"]), int(time.time())
    assert _query(reg, cfg, conn).mail_new == 0
    conn.execute(
        "INSERT INTO mails (player_id, entry, created, expires, checked)"
        " VALUES (?, 99999, ?, ?, 1)", (pid, now, now + 86400),
    )
    conn.execute(
        "INSERT INTO mails (player_id, entry, created, expires, checked)"
        " VALUES (?, 99999, ?, ?, 0)", (pid, now - 90000, now - 10),
    )
    conn.commit()
    assert _query(reg, cfg, conn).mail_new == 0
    conn.execute(
        "INSERT INTO mails (player_id, entry, created, expires, checked)"
        " VALUES (?, 99999, ?, ?, 0)", (pid, now, now + 86400),
    )
    conn.commit()
    assert _query(reg, cfg, conn).mail_new == 1


def test_query_myself_events_exclude_claimed(reg, cfg, row) -> None:
    conn, r = row
    pid = int(r["id"])
    conn.executemany(
        "INSERT INTO events (player_id, entry, progress, done, claimed)"
        " VALUES (?, ?, ?, ?, ?)",
        [(pid, 10270, 3, 0, 0), (pid, 10280, 1, 1, 0), (pid, 10290, 1, 1, 1)],
    )
    conn.commit()
    parsed = _query(reg, cfg, conn)
    assert [(e.entry, e.cur_progress, e.done) for e in parsed.events] == [
        (10270, 3, 0), (10280, 1, 1)
    ]


def test_client_player_login_award_from_column(reg, cfg, row) -> None:
    conn, r = row
    conn.execute(
        "UPDATE players SET login_award = ? WHERE id = ?", (0b1_0000_0001, int(r["id"]))
    )
    conn.commit()
    assert _query(reg, cfg, conn).player.login_award == 0b1_0000_0001


def test_daily_stats_counters_reset_on_a_new_day(reg, cfg, row) -> None:
    conn, r = row
    pid = int(r["id"])
    conn.execute(
        "UPDATE players SET buy_energy_used = 2, buy_gold_used = 5,"
        " daily_day = '2026-11-24' WHERE id = ?", (pid,),
    )
    conn.commit()
    same_day = _query(reg, cfg, conn, today="2026-11-24")
    assert (same_day.stats.buy_energy, same_day.stats.buy_gold) == (2, 5)
    next_day = _query(reg, cfg, conn, today="2026-11-25")
    assert (next_day.stats.buy_energy, next_day.stats.buy_gold) == (0, 0)
    stored = find_player(conn, "stefan")
    assert (stored["buy_energy_used"], stored["daily_day"]) == (0, "2026-11-25")


def test_daily_stats_carry_paid_store_refreshes(reg, cfg, row) -> None:
    """The client counts only paid refreshes in store_refresh_times_<store>
    (AllShopUI.lua:736-739): refresh_used - free_refresh, never below 0, and 0
    for a row whose counter belongs to an older day. Store 1 has 4 free
    refreshes, store 2 none, store 3 one."""
    from datetime import date

    conn, r = row
    pid = int(r["id"])
    today = date.today().isoformat()
    for store, used, day in ((1, 6, today), (2, 3, today), (3, 1, today), (4, 5, "2000-01-01")):
        conn.execute(
            "INSERT INTO stores (player_id, store, lastupdate, slots, refresh_used,"
            " refresh_day) VALUES (?, ?, 0, '[]', ?, ?)", (pid, store, used, day),
        )
    conn.commit()
    stats = player.build_query_myself_res(reg, cfg, conn, r).stats
    assert stats.store_refresh_times_1 == 2
    assert stats.store_refresh_times_2 == 3
    assert stats.store_refresh_times_3 == 0
    assert stats.store_refresh_times_4 == 0


# --- Wave 2 A6: last_elite and the Phase B daily counters -------------------

def test_query_myself_sends_last_elite(reg, cfg, row) -> None:
    """LevelManager.lua:427-444: 0 = elite just opened, else the last elite
    stage cleared."""
    conn, r = row
    assert _query(reg, cfg, conn).player.last_elite == 0
    conn.execute("UPDATE players SET last_elite = 110010 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    assert _query(reg, cfg, conn).player.last_elite == 110010


def test_daily_stats_mystery_and_gold_trail_counters_reset_on_a_new_day(
    reg, cfg, row
) -> None:
    """show_store_times and energy_use belong to mystery_day, gold_trails_times
    and the QueryMyselfRes.gold_trails ladder ("今日累计伤害", x02003) to
    gold_trails_day. A counter from another day reads 0; nothing is written."""
    conn, r = row
    pid = int(r["id"])
    conn.execute(
        "UPDATE players SET mystery_shown = 1, energy_use = 84,"
        " mystery_day = '2026-11-24', gold_trails_times = 2,"
        " gold_trails_best = 50000, gold_trails_prize = 3,"
        " gold_trails_day = '2026-11-24' WHERE id = ?", (pid,),
    )
    conn.commit()
    same = _query(reg, cfg, conn, today="2026-11-24")
    assert (same.stats.show_store_times, same.stats.energy_use) == (1, 84)
    assert same.stats.gold_trails_times == 2
    assert (same.gold_trails.damage, same.gold_trails.prize) == (50000, 3)
    nxt = _query(reg, cfg, conn, today="2026-11-25")
    assert (nxt.stats.show_store_times, nxt.stats.energy_use) == (0, 0)
    assert nxt.stats.gold_trails_times == 0
    assert nxt.gold_trails.HasField("prize")
    assert (nxt.gold_trails.damage, nxt.gold_trails.prize) == (0, 0)
    stored = find_player(conn, "stefan")
    assert (stored["mystery_shown"], stored["gold_trails_times"]) == (1, 2)


def test_level_reporter_query_answers_empty(reg, settings, cfg) -> None:
    # DesFlagPanel.lua:62-75 sends 5_2623 when a stage's flag panel opens and
    # draws cells only `if firstReporter`: an empty answer is harmless.
    conn = connect(settings.db_path)
    handlers = player.handlers(reg, settings, conn, cfg)
    req = reg.message_class("LevelReporterQueryReq")(level=10012)
    res = handlers[(5, 2623)](None, req)
    assert res.DESCRIPTOR.name == "LevelReporterQueryRes"
    assert not res.HasField("first_reporter")
    assert len(res.reporters) == 0
    assert res.IsInitialized()
    res.SerializeToString()


def test_sync_red_point_moved_to_the_chronicles(reg, settings, cfg) -> None:
    # 5_2039 is answered by memory.py with the red-point notify (run 15
    # finding 3, tests/test_memory.py); player.py no longer registers it.
    conn = connect(settings.db_path)
    assert (5, 2039) not in player.handlers(reg, settings, conn, cfg)


def test_query_myself_sends_last_signet_and_signets(reg, cfg, row) -> None:
    """Wave 3 A5: the ClientPlayer, ClientDailyStats and QueryMyselfRes fields
    the Phase B systems read at login."""
    import json
    import time

    from server.db import add_signet, day_key

    conn, r = row
    pid = int(r["id"])
    plain = _query(reg, cfg, conn)
    assert plain.player.last_signet == 0
    assert plain.player.signet_fight_cnt == 20          # SIGNET_MAX_CNT, none used
    assert len(plain.signets) == 0
    assert plain.stats.signet_buy_cnt == 0

    unrolled = add_signet(conn, pid, 10101011)
    worn = add_signet(conn, pid, 10101012)
    attrs = [{"attr_type": 1, "attr_value": 220.0}]
    conn.execute(
        "UPDATE signets SET level = 2, main_attrs = ?, hero = 100000 WHERE id = ?",
        (json.dumps(attrs), worn),
    )
    conn.execute(
        "UPDATE players SET last_signet = 9000102, signet_essence = 65, pet_money = 12,"
        " last_god_level = 50000102, last_god_chest = 3, god_is_draw = 1,"
        " artifact_smelt = 40, signet_cnt_used = 5, signet_cnt_at = ?,"
        " signet_buy_cnt = 7, signet_day = ? WHERE id = ?",
        # Two whole 1800 s recovery cycles have passed: 5 used, 2 back.
        (int(time.time()) - 2 * 1800 - 100, day_key(5), pid),
    )
    conn.commit()
    res = _query(reg, cfg, conn)
    p = res.player
    assert (p.last_signet, p.signet_essence, p.pet_money) == (9000102, 65, 12)
    assert (p.last_god_level, p.last_god_chest, p.is_draw, p.artifact_smelt) == (
        50000102, 3, 1, 40
    )
    assert p.signet_fight_cnt == 17
    assert res.stats.signet_buy_cnt == 7
    by_id = {s.id: s for s in res.signets}
    assert set(by_id) == {unrolled, worn}
    assert (by_id[unrolled].entry, by_id[unrolled].level, by_id[unrolled].equip) == (
        10101011, 0, False
    )
    assert len(by_id[unrolled].main_attrs) == 0 and len(by_id[unrolled].sub_attrs) == 0
    assert (by_id[worn].level, by_id[worn].equip) == (2, True)
    assert [(a.attr_type, a.attr_value) for a in by_id[worn].main_attrs] == [(1, 220.0)]

    conn.execute("UPDATE players SET signet_day = '2000-01-01' WHERE id = ?", (pid,))
    conn.commit()
    assert _query(reg, cfg, conn).stats.signet_buy_cnt == 0


def test_bought_signet_fights_above_the_cap_survive_login(reg, cfg, row) -> None:
    """Bought fights are a negative signet_cnt_used that never recovers
    (signet.settle_fights); the login count must not clamp them to 0 used."""
    import time

    conn, r = row
    conn.execute(
        "UPDATE players SET signet_cnt_used = -3, signet_cnt_at = ? WHERE id = ?",
        (int(time.time()) - 10 * 1800, int(r["id"])),
    )
    conn.commit()
    assert _query(reg, cfg, conn).player.signet_fight_cnt == 20 + 3


def test_login_hero_carries_its_worn_signets_by_part(reg, cfg, row) -> None:
    """ClientHero.signets is "该英雄镶嵌的印记id数组" (ClientHero.lua:166),
    indexed by signet_info.part 1..4 (StampUI.lua:270, HeroEquipStampView
    .lua:33-49; ClientHero:updateByFields writes signet0..3 into [1]..[4]),
    0 for an empty part."""
    from server.db import add_signet

    conn, r = row
    pid = int(r["id"])
    grant_hero(conn, pid, 100000, 10, star=1, level=52)
    grant_hero(conn, pid, 101000, 10, star=1, level=52)
    part1 = add_signet(conn, pid, 10101011)        # part 1
    part2 = add_signet(conn, pid, 10101032)        # part 2
    bag = add_signet(conn, pid, 10101021)          # part 1, not worn
    conn.execute("UPDATE signets SET hero = 100000 WHERE id IN (?, ?)", (part1, part2))
    conn.commit()
    assert int(cfg.signet(10101032)["part"]) == 2
    heroes = {h.entry: h for h in _query(reg, cfg, conn).heroes}
    assert list(heroes[100000].signets) == [part1, part2, 0, 0]
    assert list(heroes[101000].signets) == [0, 0, 0, 0]
    assert bag not in heroes[100000].signets


def test_login_clears_last_weeks_breakthrough_scores(reg, cfg, row) -> None:
    """The scores reset every Monday 05:00 (h12024); QueryMyselfRes.heroes is
    what the panel shows, so the week turns before they are built."""
    import time
    from datetime import date, timedelta

    from server.modules import breakthrough

    conn, r = row
    pid = int(r["id"])
    hid = grant_hero(conn, pid, 100000, 10, star=1, level=54)
    this_week = breakthrough.week_key(time.time())
    last_week = (date.fromisoformat(this_week) - timedelta(days=7)).isoformat()
    conn.execute("UPDATE heroes SET breakthrough_score = 50 WHERE id = ?", (hid,))
    conn.execute("UPDATE players SET breakthrough_week = ? WHERE id = ?", (last_week, pid))
    conn.commit()
    assert _query(reg, cfg, conn).heroes[0].breakthrough_score == 0
    assert find_player(conn, "stefan")["breakthrough_week"] == this_week
    # Within the same week a score stays.
    conn.execute("UPDATE heroes SET breakthrough_score = 50 WHERE id = ?", (hid,))
    conn.commit()
    assert _query(reg, cfg, conn).heroes[0].breakthrough_score == 50


def test_login_sends_the_double_reward_switches_closed(reg, cfg, row) -> None:
    """NpcTowerUI.lua:682 reads g_roleData.god_switch.times with no nil check,
    and a switch is open while s_time <= now < e_time (NpcTowerUI.lua:691-692),
    so god_switch goes out closed (0, 0, times 1). Once it is set,
    GameToolsBtn.lua:199-210 also indexes the angel, hero, gold-trial and
    chronicle switches, so those four go out closed as well."""
    import time

    conn, _r = row
    res = _query(reg, cfg, conn)
    now = int(time.time())
    for name in ("god_switch", "angel_double_switch", "hero_double_switch",
                 "gold_trails_switch", "memory_double_switch"):
        assert res.HasField(name), name
        switch = getattr(res, name)
        assert (switch.s_time, switch.e_time, switch.times) == (0, 0, 1.0), name
        assert not switch.s_time <= now < switch.e_time
    # The copy-screen switches are read only behind their own nil checks
    # (GameToolsBtn.lua:130,264) and stay absent.
    for name in ("common_double_switch", "elite_double_switch", "signet_double_switch"):
        assert not res.HasField(name), name


def test_login_sends_the_divine_ruins_fight_status(reg, cfg, row) -> None:
    """ClientPlayer.fight_status (ClientPlayer.lua:427) is the floor's dead
    groups bitmask NpcTowerUI reads (:877, :947); godtower keeps it in
    players.god_fight_status."""
    conn, r = row
    assert _query(reg, cfg, conn).player.fight_status == 0
    conn.execute("UPDATE players SET god_fight_status = 5 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    assert _query(reg, cfg, conn).player.fight_status == 5


# --- profile (plan B2 Wave 4, A7) ---------------------------------------------
# PLAYER_BASE_IMAGE = 100000..107000 (type 1); a type-2 head is the
# npc_info.head_icon_id of an owned hero of quality 40 or more
# (GruopInfoCtr.lua:52-63, GroupInfoHeadRenderPanel.lua:165); type 3 an owned
# angel's angel_entry (GruopInfoCtr.lua:67-79).
def _profile(reg, settings, cfg, conn, diamond=0):
    from server.net.server import Session

    conn.execute("UPDATE players SET diamond = ?", (diamond,))
    conn.commit()
    handlers = player.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = int(find_player(conn, "stefan")["id"])
    return handlers, session


def _avatar(reg, handlers, session, avatar, avatar_type):
    res = handlers[(5, 2027)](session, reg.message_class("ChangeAvatarReq")(
        avatar=avatar, avatar_type=avatar_type))
    res.SerializeToString()
    return res


def _rename(reg, handlers, session, name):
    res = handlers[(5, 2029)](session, reg.message_class("ChangeNicknameReq")(nickname=name))
    res.SerializeToString()
    return res


def test_change_avatar_base_image(reg, settings, cfg, row) -> None:
    conn, _r = row
    handlers, session = _profile(reg, settings, cfg, conn)
    res = _avatar(reg, handlers, session, 103000, 1)
    assert (res.status, res.avatar, res.avatar_type) == (0, 103000, 1)
    stored = find_player(conn, "stefan")
    assert (stored["avatar"], stored["avatar_type"]) == (103000, 1)
    sent = player.build_client_player(reg, stored)
    assert (sent.avatar, sent.avatar_type) == (103000, 1)
    # Not one of the eight base images.
    assert _avatar(reg, handlers, session, 108000, 1).status == 327950


def test_change_avatar_unowned_hero_refused_327950(reg, settings, cfg, row) -> None:
    from server.db import grant_angel

    conn, r = row
    handlers, session = _profile(reg, settings, cfg, conn)
    assert _avatar(reg, handlers, session, 100000, 2).status == 327950       # not owned
    grant_hero(conn, int(r["id"]), 100000, 30)
    assert _avatar(reg, handlers, session, 100000, 2).status == 327950       # below purple
    conn.execute("UPDATE heroes SET quality = 40")
    conn.commit()
    res = _avatar(reg, handlers, session, 100000, 2)
    assert (res.status, res.avatar, res.avatar_type) == (0, 100000, 2)
    assert _avatar(reg, handlers, session, 500000, 3).status == 327950       # angel not owned
    grant_angel(conn, int(r["id"]), 500000, 1, 1)
    assert _avatar(reg, handlers, session, 500000, 3).status == 0
    # Type 4 (the timed heads of 5_2170) has no source offline.
    assert _avatar(reg, handlers, session, 702000, 4).status == 327950
    stored = find_player(conn, "stefan")
    assert (stored["avatar"], stored["avatar_type"]) == (500000, 3)


def test_hero_head_null_never_matches_avatar_0(reg, settings, cfg, row, monkeypatch) -> None:
    """A NULL npc_info.head_icon_id is a missing config value (standing rule
    1): it raises naming the prototype instead of reading as head 0 and
    letting a request for avatar 0 through. Stock npc_info has no NULL, so
    the row is patched."""
    conn, r = row
    handlers, session = _profile(reg, settings, cfg, conn)
    grant_hero(conn, int(r["id"]), 100000, 40)
    real = cfg.npc
    monkeypatch.setattr(cfg, "npc", lambda entry: {**dict(real(entry)), "head_icon_id": None})
    with pytest.raises(KeyError, match="head_icon_id"):
        _avatar(reg, handlers, session, 0, 2)
    stored = find_player(conn, "stefan")
    assert (stored["avatar"], stored["avatar_type"]) != (0, 2)


def test_first_rename_free_second_costs_1000(reg, settings, cfg, row) -> None:
    conn, _r = row
    handlers, session = _profile(reg, settings, cfg, conn, diamond=1500)
    assert _rename(reg, handlers, session, " 龙骑士 ").status == 0
    stored = find_player(conn, "stefan")
    assert (stored["nickname"], stored["change_nickname"], stored["diamond"]) == ("龙骑士", 1, 1500)
    assert player.build_client_player(reg, stored).change_nickname == 1
    assert _rename(reg, handlers, session, "Stefan").status == 0
    stored = find_player(conn, "stefan")
    assert (stored["nickname"], stored["diamond"]) == ("Stefan", 500)
    # The diamonds go out in an ident-1 notify before the reply.
    from server.modules import notify
    sent = [m for (s, c, m) in session.outbox if (s, c) == (5, 2008)
            and m.ident == notify.IDENT_PLAYER and m.flags & notify.flags_for(["diamond"])]
    assert sent and list(sent[-1].data) == [500]
    # The third rename needs 1000 again: refused, nothing changes.
    assert _rename(reg, handlers, session, "Other").status == 327938
    assert find_player(conn, "stefan")["nickname"] == "Stefan"


def test_paid_rename_that_fails_keeps_the_diamonds(reg, settings, cfg, row) -> None:
    """The diamond spend and the rename are one transaction: a rename the
    database refuses leaves the diamonds where they were."""
    import sqlite3

    conn, _r = row
    handlers, session = _profile(reg, settings, cfg, conn, diamond=1500)
    conn.execute("UPDATE players SET change_nickname = 1")
    conn.execute("CREATE TRIGGER no_rename BEFORE UPDATE OF nickname ON players"
                 " BEGIN SELECT RAISE(ABORT, 'no rename'); END")
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        _rename(reg, handlers, session, "Other")
    conn.commit()
    stored = find_player(conn, "stefan")
    assert (stored["nickname"], stored["diamond"]) == ("stefan", 1500)


def test_paid_rename_whose_spend_fails_keeps_the_name(reg, settings, cfg, row, monkeypatch) -> None:
    from server import db

    conn, _r = row
    handlers, session = _profile(reg, settings, cfg, conn, diamond=1500)
    conn.execute("UPDATE players SET change_nickname = 1")
    conn.commit()

    def broken_spend(*_a, **_k):
        raise ValueError("spend failed")

    monkeypatch.setattr(db, "spend", broken_spend)
    with pytest.raises(ValueError):
        _rename(reg, handlers, session, "Other")
    conn.commit()
    stored = find_player(conn, "stefan")
    assert (stored["nickname"], stored["diamond"]) == ("stefan", 1500)


def test_rename_same_refused_327954(reg, settings, cfg, row) -> None:
    conn, _r = row
    handlers, session = _profile(reg, settings, cfg, conn)
    assert _rename(reg, handlers, session, "stefan").status == 327954
    assert _rename(reg, handlers, session, "   ").status == 327953
    assert find_player(conn, "stefan")["change_nickname"] == 0


def test_rename_too_long_refused_327964(reg, settings, cfg, row) -> None:
    conn, _r = row
    handlers, session = _profile(reg, settings, cfg, conn)
    assert _rename(reg, handlers, session, "七个汉字的名字").status == 327964    # 7 characters
    assert _rename(reg, handlers, session, "六个汉字名字").status == 0          # 6 is allowed
    assert find_player(conn, "stefan")["nickname"] == "六个汉字名字"


def test_rename_taken_by_another_player_refused_327955(reg, settings, cfg, row) -> None:
    conn, _r = row
    create_player(conn, "other", "Taken", guide_id=0)
    handlers, session = _profile(reg, settings, cfg, conn)
    assert _rename(reg, handlers, session, "Taken").status == 327955


def test_query_myself_sends_pets_and_devil_money(reg, cfg, row) -> None:
    # QueryMyselfRes.pets (field 44, ClientPet {entry, star}) and
    # ClientPlayer.devil_money (field 67).
    conn, r = row
    pid = int(r["id"])
    res = _query(reg, cfg, conn)
    assert list(res.pets) == [] and res.player.devil_money == 0
    conn.execute("UPDATE players SET devil_money = 340 WHERE id = ?", (pid,))
    conn.executemany("INSERT INTO pets (player_id, entry, star) VALUES (?, ?, ?)",
                     [(pid, 3000, 2), (pid, 1000, 0)])
    conn.commit()
    res = _query(reg, cfg, conn)
    assert res.player.devil_money == 340
    assert [(p.entry, p.star) for p in res.pets] == [(1000, 0), (3000, 2)]
    res.SerializeToString()


def test_avatar_list_is_empty(reg, settings, cfg) -> None:
    # 5_2169 QueryAvatarListReq: avatars[] are the timed special heads
    # (imgType 4, deadlines[], GruopInfoCtr.lua:162-181). The server has no
    # source of them (5_2027 refuses type 4), so the list is empty. Run 15
    # opened the panel twice on this answer with 0 Lua errors.
    conn = connect(settings.db_path)
    handlers = player.handlers(reg, settings, conn, cfg)
    res = handlers[(5, 2169)](None, reg.message_class("QueryAvatarListReq")())
    assert res.DESCRIPTOR.name == "QueryAvatarListRes"
    assert list(res.avatars) == [] and list(res.deadlines) == []
    assert res.SerializeToString() == b""


def test_query_myself_sends_guild_fields(reg, cfg, row) -> None:
    """Plan B2 Wave 5 A5: ClientPlayer.guild_id (31), guild_level_time (33),
    guild_money (36), guild_name (37) and toparena_money (40) come from the
    players columns and the guilds row (ClientPlayer.lua:390-422)."""
    conn, r = row
    pid = int(r["id"])
    fresh = player.build_query_myself_res(reg, cfg, conn, r).player
    assert (fresh.guild_id, fresh.guild_level_time, fresh.guild_money,
            fresh.toparena_money) == (0, 0, 0, 0)
    assert not fresh.HasField("guild_name")
    guild = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, '狮心', 1)", (pid,)).lastrowid
    conn.execute(
        "UPDATE players SET guild_id = ?, guild_level_time = 1764000000, guild_money = 300,"
        " toparena_money = 42 WHERE id = ?", (guild, pid))
    conn.commit()
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    p = parsed.player
    assert (p.guild_id, p.guild_name, p.guild_level_time, p.guild_money, p.toparena_money) == (
        guild, "狮心", 1764000000, 300, 42)


def test_query_myself_sends_the_cross_coins(reg, cfg, row) -> None:
    """Plan B2 Wave 9 settled 6: ClientPlayer.tounament_point (54) and
    tounament_master_point (57) carry players.cross_money / cross_rise_money
    (allProtos.proto:3380, 3383; ClientPlayer.lua:438-439)."""
    conn, r = row
    pid = int(r["id"])
    fresh = player.build_query_myself_res(reg, cfg, conn, r).player
    assert fresh.HasField("tounament_point") and fresh.HasField("tounament_master_point")
    assert (fresh.tounament_point, fresh.tounament_master_point) == (0, 0)
    conn.execute(
        "UPDATE players SET cross_money = 875, cross_rise_money = 32000 WHERE id = ?", (pid,))
    conn.commit()
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    assert (parsed.player.tounament_point, parsed.player.tounament_master_point) == (875, 32000)


def test_query_myself_sends_magic_money(reg, cfg, row) -> None:
    """Plan B2 Wave 11 settled 7: ClientPlayer.magic_money (field 65,
    allProtos.proto:3391) carries players.magic_money (category 79)."""
    conn, r = row
    pid = int(r["id"])
    fresh = player.build_query_myself_res(reg, cfg, conn, r).player
    assert fresh.HasField("magic_money") and fresh.magic_money == 0
    conn.execute("UPDATE players SET magic_money = 1500 WHERE id = ?", (pid,))
    conn.commit()
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    assert parsed.player.magic_money == 1500


def test_arena_rank_changed_notify_shape(reg) -> None:
    """5_2008 ident 11 NOTIFICATION_ARENA_CHANGED (RoleData.lua:29, 287-289):
    ArenaCtr.lua:311-334 tests bit 1 of the first flag byte and reads data[1]
    as the new rank."""
    from server.modules import notify
    from server.net.server import Session

    session = Session(writer=None, peer="t", bound_port=0)
    notify.arena_rank_changed(reg, session, 1873)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert (msg.ident, msg.flags, list(msg.data)) == (11, 1, [1873.0])
    msg.SerializeToString()


# --- Wave 6 A2: pk_num, the spars left today (O-W6-5) -------------------------

def test_daily_stats_pk_num_full_on_a_new_day(reg, cfg, row) -> None:
    """ClientDailyStats.pk_num (field 21) is ChallengeRoleDetailInfo's
    challengeNum. A spar_day that is not today's 05:00 key reads SPAR_DAILY;
    nothing is written."""
    conn, r = row
    pid = int(r["id"])
    assert _query(reg, cfg, conn).stats.pk_num == player.SPAR_DAILY == 10
    conn.execute(
        "UPDATE players SET spar_used = 4, spar_day = '2000-01-01' WHERE id = ?", (pid,))
    conn.commit()
    assert _query(reg, cfg, conn).stats.pk_num == player.SPAR_DAILY
    assert int(find_player(conn, "stefan")["spar_used"]) == 4


def test_daily_stats_pk_num_after_two_spars(reg, cfg, row) -> None:
    from server import db

    conn, r = row
    conn.execute(
        "UPDATE players SET spar_used = 2, spar_day = ? WHERE id = ?",
        (db.day_key(5), int(r["id"])))
    conn.commit()
    assert _query(reg, cfg, conn).stats.pk_num == player.SPAR_DAILY - 2 == 8
    assert player.SPAR_CD == 60


# --- Wave 8 B1: the Launch Carnival (O-W8-1, O-W8-2) ---------------------------
def test_query_myself_sends_open_day_and_delay(reg, cfg, row) -> None:
    """The first query starts the carnival on day 1; a later one counts the
    05:00 days since. The delay is variables.OPEN_ACTIVITY_DELAY_DAY (0)."""
    from datetime import datetime

    conn, r = row
    start = datetime(2026, 12, 2, 12, 0).timestamp()
    res = player.build_query_myself_res(reg, cfg, conn, r, now=start)
    assert res.player.HasField("open_day") and res.player.open_day == 1
    assert res.player.HasField("open_activity_delay_day")
    assert res.player.open_activity_delay_day == 0
    later = player.build_query_myself_res(
        reg, cfg, conn, find_player(conn, "stefan"), now=start + 3 * 86400)
    assert later.player.open_day == 4
    res.SerializeToString()


def test_query_myself_counts_the_end_mail_in_mail_new(reg, cfg, row) -> None:
    """After the end the done, unclaimed tasks are mailed (100340) before
    `unread` is read, so the same answer already says mail_new 1."""
    from datetime import datetime

    conn, r = row
    start = datetime(2026, 12, 2, 12, 0).timestamp()
    assert player.build_query_myself_res(reg, cfg, conn, r, now=start).mail_new == 0
    res = player.build_query_myself_res(
        reg, cfg, conn, find_player(conn, "stefan"), now=start + 8 * 86400)
    assert res.mail_new == 1
    assert res.player.open_day == 9          # past delay + 7: the button hides
    mails = conn.execute(
        "SELECT count(*) FROM mails WHERE player_id = ? AND entry = 100340",
        (int(r["id"]),)).fetchone()[0]
    assert mails == 7                         # the seven daily logins


def test_query_myself_sends_crusade_point(reg, cfg, row) -> None:
    """Plan B2 Wave 14 settled 11: ClientPlayer.crusade_point (field 59, int32,
    allProtos.proto:3385) carries players.crusade_point (category 74)."""
    conn, r = row
    pid = int(r["id"])
    fresh = player.build_query_myself_res(reg, cfg, conn, r).player
    assert fresh.HasField("crusade_point") and fresh.crusade_point == 0
    conn.execute("UPDATE players SET crusade_point = 3075 WHERE id = ?", (pid,))
    conn.commit()
    res = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"))
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    assert parsed.player.crusade_point == 3075


# --- Wave 18 B1: VIP, VIP exp and the launch-fund fields at login --------------------
def _query_myself(reg, settings, conn, cfg):
    from server.net.server import Session
    handlers = player.handlers(reg, settings, conn, cfg)
    res = handlers[(5, 2005)](Session(writer=None, peer="t", bound_port=0),
                              reg.message_class("QueryMyselfReq")())
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    return parsed


def test_query_myself_sends_vip_xp_and_gift_flags2(reg, settings, cfg, row) -> None:
    """ClientPlayer vip_xp (30) and vip_gift_flags2 (70): field 70 always goes
    out, because a nil one reads every value pack as bought (ClientPlayer.lua:829-840)."""
    conn, r = row
    fresh = _query_myself(reg, settings, conn, cfg).player
    assert fresh.vip_xp == 0
    assert fresh.HasField("vip_gift_flags2") and fresh.vip_gift_flags2 == 0
    conn.execute("UPDATE players SET vip_xp = 9000, vip_gift_flags2 = 6 WHERE id = ?",
                 (int(r["id"]),))
    conn.commit()
    res = _query_myself(reg, settings, conn, cfg).player
    assert (res.vip_xp, res.vip_gift_flags2) == (9000, 6)


def test_query_myself_settles_vip_from_vip_xp(reg, settings, cfg, row) -> None:
    conn, r = row
    conn.execute("UPDATE players SET vip = 0, vip_xp = 45000 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    res = _query_myself(reg, settings, conn, cfg)
    assert (res.player.vip, res.player.vip_xp) == (2, 45000)
    assert int(find_player(conn, "stefan")["vip"]) == 2


def test_query_myself_keeps_a_higher_stored_vip(reg, settings, cfg, row) -> None:
    conn, r = row
    conn.execute("UPDATE players SET vip = 12, vip_xp = 45000 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    assert _query_myself(reg, settings, conn, cfg).player.vip == 12
    assert int(find_player(conn, "stefan")["vip"]) == 12


def test_query_myself_fund_fields_first_login(reg, cfg, row) -> None:
    """O-W18-7: the first Wave 18 login stamps a 30-day purchase window
    (OPEN_SERVER_VALID_DAYS); fields 51, 52, 53 and 55 all go out."""
    from datetime import datetime

    conn, r = row
    now = int(datetime(2026, 12, 9, 12, 0).timestamp())
    res = player.build_query_myself_res(reg, cfg, conn, r, now=now)
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    p = parsed.player
    for name in ("open_server_buy", "open_server_end", "open_server_prize_flags",
                 "open_server_deadline"):
        assert p.HasField(name), name
    assert p.open_server_deadline == now + 30 * 86400
    assert int(find_player(conn, "stefan")["fund_deadline"]) == now + 30 * 86400
    assert (p.open_server_buy, p.open_server_end, p.open_server_prize_flags) == (False, False, 0)
    again = player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan"),
                                          now=now + 86400)
    assert again.player.open_server_deadline == now + 30 * 86400


def test_query_myself_fund_end_after_deadline_unbought(reg, cfg, row) -> None:
    from datetime import datetime

    conn, r = row
    now = int(datetime(2026, 12, 9, 12, 0).timestamp())
    conn.execute("UPDATE players SET fund_deadline = ? WHERE id = ?", (now - 1, int(r["id"])))
    conn.commit()
    p = player.build_query_myself_res(reg, cfg, conn, r, now=now).player
    assert (p.open_server_buy, p.open_server_end, p.open_server_deadline) == (False, True, now - 1)


# --- Wave 20 A1: paid_user, first_recharge_reward and the Card Master fields --------
DROP_900 = [(20, 800000, 70), (2, 0, 500), (20, 334000, 70), (20, 1120, 10)]


def _parsed(reg, res):
    parsed = reg.message_class("QueryMyselfRes")()
    parsed.ParseFromString(res.SerializeToString())
    return parsed


def test_query_myself_seeds_paid_sent_on_the_session(reg, settings, cfg, row) -> None:
    """The value QueryMyselfRes carries is stored as session.data["paid_sent"],
    so B4's vip.announce pushes paid_user only on a later change."""
    from server.net.server import Session
    conn, r = row
    handlers = player.handlers(reg, settings, conn, cfg)
    session = Session(writer=None, peer="t", bound_port=0)
    res = handlers[(5, 2005)](session, reg.message_class("QueryMyselfReq")())
    assert session.data["paid_sent"] is False
    assert _parsed(reg, res).player.paid_user is False
    conn.execute("UPDATE players SET vip_xp = 1 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    session = Session(writer=None, peer="t", bound_port=0)
    res = handlers[(5, 2005)](session, reg.message_class("QueryMyselfReq")())
    assert session.data["paid_sent"] is True
    assert _parsed(reg, res).player.paid_user is True


def test_query_myself_paid_user_false_at_vip_xp_0(reg, settings, cfg, row) -> None:
    conn, _r = row
    p = _query_myself(reg, settings, conn, cfg).player
    assert p.HasField("paid_user")
    assert p.paid_user is False


def test_query_myself_paid_user_true_after_any_vip_xp(reg, settings, cfg, row) -> None:
    """O-W20-8: paid = vip_xp > 0, the first diamond spent or voucher used."""
    conn, r = row
    conn.execute("UPDATE players SET vip_xp = 1 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    assert _query_myself(reg, settings, conn, cfg).player.paid_user is True


def test_query_myself_first_recharge_reward_is_drop_900_until_claimed(reg, cfg, row) -> None:
    conn, r = row
    res = _parsed(reg, player.build_query_myself_res(reg, cfg, conn, r))
    assert [(e.category, e.refer, e.amount) for e in res.first_recharge_reward] == DROP_900


def test_query_myself_first_recharge_reward_empty_once_claimed(reg, cfg, row) -> None:
    conn, r = row
    conn.execute("UPDATE players SET first_recharge_claimed = 1 WHERE id = ?", (int(r["id"]),))
    conn.commit()
    res = _parsed(reg, player.build_query_myself_res(reg, cfg, conn, find_player(conn, "stefan")))
    assert len(res.first_recharge_reward) == 0


def test_query_myself_card_master_fields_this_week(reg, cfg, row) -> None:
    """ClientPlayer card_master_gacha (63, category 77 tickets) always, and
    card_master_points (64) when card_master_week is this week."""
    from datetime import datetime

    from server.modules import breakthrough
    conn, r = row
    now = int(datetime(2026, 12, 10, 12, 0).timestamp())
    conn.execute("UPDATE players SET card_master_gacha = 7, card_master_points = 120,"
                 " card_master_week = ? WHERE id = ?", (breakthrough.week_key(now), int(r["id"])))
    conn.commit()
    p = _parsed(reg, player.build_query_myself_res(
        reg, cfg, conn, find_player(conn, "stefan"), now=now)).player
    assert (p.card_master_gacha, p.card_master_points) == (7, 120)


def test_query_myself_card_master_points_0_after_the_week_turns(reg, cfg, row) -> None:
    """The week turns at Monday 05:00: points of the earlier week read 0; the
    tickets are kept."""
    from datetime import datetime

    from server.modules import breakthrough
    conn, r = row
    before = int(datetime(2026, 12, 14, 4, 59).timestamp())   # Monday 04:59
    after = int(datetime(2026, 12, 14, 5, 0).timestamp())     # Monday 05:00
    conn.execute("UPDATE players SET card_master_gacha = 7, card_master_points = 120,"
                 " card_master_week = ? WHERE id = ?", (breakthrough.week_key(before), int(r["id"])))
    conn.commit()
    p = _parsed(reg, player.build_query_myself_res(
        reg, cfg, conn, find_player(conn, "stefan"), now=before)).player
    assert (p.card_master_gacha, p.card_master_points) == (7, 120)
    p = _parsed(reg, player.build_query_myself_res(
        reg, cfg, conn, find_player(conn, "stefan"), now=after)).player
    assert p.HasField("card_master_points")
    assert (p.card_master_gacha, p.card_master_points) == (7, 0)
