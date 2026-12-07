"""ClientStock and prize granting (categories from ClientPlayer.lua:146-186)."""

import json
from pathlib import Path

import pytest

from server.config import Config
from server.db import (
    angels_of, connect, create_player, grant_item, heroes_of, items_of,
)
from server.modules import notify
from server.modules.item import (
    announce, build_client_stock, build_inventory, grant_prizes,
)
from server.net.registry import Registry
from server.net.server import Session

STOCK = Path(".stock")


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "player.db")


def test_build_client_stock_fields(reg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_item(conn, pid, 10000, 2)
    row = items_of(conn, pid)[0]
    stock = build_client_stock(reg, row, index=0)
    assert stock.id == int(row["id"])
    assert stock.entry == 10000
    assert stock.amount == 2
    assert stock.state == 0
    assert stock.index == 0
    stock.SerializeToString()


def test_build_inventory_is_one_stock_per_entry(reg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_item(conn, pid, 1100, 3)
    grant_item(conn, pid, 1100, 2)
    grant_item(conn, pid, 1200, 1)
    stocks = build_inventory(reg, conn, pid)
    assert [(s.entry, s.amount) for s in stocks] == [(1100, 5), (1200, 1)]
    assert [s.index for s in stocks] == [0, 1]


def test_grant_prizes_applies_every_category_this_plan_sends(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=100, diamond=10)
    out = grant_prizes(conn, cfg, pid, [
        (1, 0, 516),          # gold
        (9, 0, 600),          # diamond
        (20, 10000, 2),       # item
        (30, 101000, 1),      # hero
    ])
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(row["gold"]) == 616
    assert int(row["diamond"]) == 610
    assert out["gold"] == 616
    assert out["diamond"] == 610
    assert out["items"] == [(10000, 2)]
    assert len(out["heroes"]) == 1
    hero = [h for h in heroes_of(conn, pid) if int(h["entry"]) == 101000][0]
    assert int(hero["quality"]) == int(cfg.hero_qualities(101000)[0]["quality"])


def test_grant_prizes_returns_exactly_the_keys_callers_read(reg, cfg, conn) -> None:
    """Tasks 11, 14 and 15 read these five keys by name off the return value;
    B3 adds the ids of the overflow mails, the player xp change and the
    angels granted; W1 the indices of the heroes that became soul stones; W3
    A5 the row ids of the signets created (B5 pushes 5_2742 for each); W13 A3
    the nobility change of category 60 (None without one)."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [])
    assert set(out) == {
        "gold", "diamond", "energy", "items", "heroes", "mails", "xp", "angels",
        "converted", "coins", "signets", "nobility",
    }
    assert out["nobility"] is None
    assert out["xp"] is None and out["angels"] == [] and out["converted"] == []
    assert out["signets"] == []
    assert out["coins"] == {}


def test_categories_51_and_52_add_arena_and_goddess_trial_coins(reg, cfg, conn) -> None:
    """ClientPlayer.lua:150-151,652-655: 51 is arena_point, 52 angel_money.
    `coins` carries the new absolute value of each one touched."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(51, 0, 1000), (52, 0, 300), (52, 0, 700)])
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (int(row["arena_point"]), int(row["angel_money"])) == (1000, 1000)
    assert out["coins"] == {"arena_point": 1000, "angel_money": 1000}
    again = grant_prizes(conn, cfg, pid, [(51, 0, 5)])
    assert again["coins"] == {"arena_point": 1005}


def test_grant_category60_raises_nobility_and_announces(reg, cfg, conn) -> None:
    """Category 60 guild merit 功勋 is the nobility exp (W13 settled 1-2): two
    lines 300 + 1500 lift a fresh player 0 -> 2, the first `old` is kept, and
    announce queues 5_2008 ident 1 with both fields, then 5_2468."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(60, 0, 300), (60, 0, 1510)])
    assert out["nobility"] == {"old": 0, "level": 2, "exp": 10}
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (int(row["nobility_level"]), int(row["nobility_exp"])) == (2, 10)
    session = Session(writer=None, peer="t", bound_port=0)
    announce(reg, session, out)
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008), (5, 2468)]
    note, up = session.outbox[0][2], session.outbox[1][2]
    assert note.flags == notify.flags_for(["nobility_level", "nobility_exp"])
    assert list(note.data) == [2.0, 10.0]
    assert (up.oldLevel, up.newLevel) == (0, 2)


def test_category60_commit_false_rolls_back(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(60, 0, 300)], commit=False)
    assert out["nobility"] == {"old": 0, "level": 1, "exp": 0}
    conn.rollback()
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (int(row["nobility_level"]), int(row["nobility_exp"])) == (0, 0)


def test_category_11_adds_player_xp(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    need = int(cfg.xp_for_level(1)["player_xp_for_next_level"])
    out = grant_prizes(conn, cfg, pid, [(11, 0, need + 1)])
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert (int(row["level"]), int(row["xp"])) == (2, 1)
    assert out["xp"]["levelled"] is True
    assert out["xp"]["before"][0] == 1 and out["xp"]["after"][0] == 2
    small = grant_prizes(conn, cfg, pid, [(11, 0, 1)])
    assert small["xp"]["levelled"] is False


def test_category_40_grants_or_converts_angel(reg, cfg, conn) -> None:
    """A new angel is granted at star 1; an owned one arrives as
    ANGEL_DISCOUNT_STAR_{star} of activation_item, star and item read off the
    angel's first angel_info row (MMAwardDropItem.lua:105-129)."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(40, 500000, 1)])
    assert out["angels"] == [500000]
    rows = angels_of(conn, pid)
    assert [(int(r["angel_entry"]), int(r["star"])) for r in rows] == [(500000, 1)]
    info = cfg.angel_by_star(500000, 1)
    assert int(rows[0]["level"]) == int(info["min_level"])

    again = grant_prizes(conn, cfg, pid, [(40, 500000, 1)])
    assert again["angels"] == []
    assert len(angels_of(conn, pid)) == 1
    stones = cfg.variable_int("ANGEL_DISCOUNT_STAR_1", 0)
    assert stones == 8
    assert again["items"] == [(int(info["activation_item"]), stones)]


def test_an_angel_without_a_star1_row_raises(reg, cfg, conn) -> None:
    """5000000 is in angel_info but starts at star 3, so it cannot be granted
    at star 1; 999999 is not there at all. Both are refused before any write
    (ValueError, which test_gacha's poison case (40, 1, 1) also expects)."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=100)
    for refer in (5000000, 999999):
        with pytest.raises(ValueError, match=str(refer)):
            grant_prizes(conn, cfg, pid, [(1, 0, 500), (40, refer, 1)])
    assert angels_of(conn, pid) == []
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(row["gold"]) == 100


def test_grant_prizes_adds_energy_through_the_db_helper(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0, energy=10)
    out = grant_prizes(conn, cfg, pid, [(2, 0, 5)])
    assert out["energy"] == 15
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(row["energy"]) == 15


def test_duplicate_hero_converts_to_soul_stones(reg, cfg, conn) -> None:
    """MMAwardDropItem.lua:70-97: an owned hero arrives as
    HERO_DISCOUNT_STAR_{hero_info.star} of hero_info.item (category 20)."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(30, 100000, 1)])
    out = grant_prizes(conn, cfg, pid, [(30, 100000, 1)])
    info = cfg.hero(100000)
    stones = cfg.variable_int(f"HERO_DISCOUNT_STAR_{int(info['star'])}", 0)
    assert stones == 8
    assert len(heroes_of(conn, pid)) == 1
    assert out["heroes"] == []
    assert out["items"] == [(int(info["item"]), stones)]
    assert [(int(r["entry"]), int(r["amount"])) for r in items_of(conn, pid)] == [
        (int(info["item"]), stones)
    ]


def test_granted_hero_starts_at_hero_info_star_and_init_level(reg, cfg, conn) -> None:
    """A prize hero arrives the way the soul-stone summon (5_2105) grants one:
    hero_info.star and hero_info.init_level. 304000 (7-day gift day 2,
    LOGIN_AWARD drop 700010) is a 3-star hero starting at level 5; 100000 is
    1-star at level 1, so the two together pin both columns."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(30, 304000, 1), (30, 100000, 1)])
    by_entry = {int(h["entry"]): h for h in heroes_of(conn, pid)}
    info = cfg.hero(304000)
    assert (int(info["star"]), int(info["init_level"])) == (3, 5)
    assert int(by_entry[304000]["star"]) == 3
    assert int(by_entry[304000]["level"]) == 5
    assert int(by_entry[100000]["star"]) == 1
    assert int(by_entry[100000]["level"]) == 1


def test_two_of_one_new_hero_in_one_call_is_a_hero_and_stones(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(30, 101000, 2)])
    assert len(out["heroes"]) == 1
    assert out["items"] == [(101000, 8)]


def test_overflow_beyond_stackable_goes_to_mail_99999(reg, cfg, conn) -> None:
    """item_info.stackable caps a stock; the rest is mailed under template
    99999 物品超限提醒, one mail per call, named in the result."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    cap = int(cfg.item(10000)["stackable"])
    assert cap == 9999
    grant_item(conn, pid, 10000, cap - 9)
    out = grant_prizes(conn, cfg, pid, [(20, 10000, 20), (20, 1100, 1)])
    assert out["items"] == [(10000, cap), (1100, 1)]
    assert len(out["mails"]) == 1
    row = conn.execute("SELECT * FROM mails WHERE id = ?", (out["mails"][0],)).fetchone()
    assert int(row["player_id"]) == pid
    assert int(row["entry"]) == 99999
    assert json.loads(row["attachments"]) == [[20, 10000, 11]]
    assert row["body"] == cfg.item(10000)["name"]


def test_no_overflow_means_no_mail(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(20, 10000, 5)])
    assert out["mails"] == []
    assert conn.execute("SELECT COUNT(*) FROM mails").fetchone()[0] == 0


def test_an_unknown_category_raises(reg, cfg, conn) -> None:
    """Fail loud: a category this server cannot apply is a bug in the caller or
    a drop table this plan has not read, never a silently shrunk reward."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    with pytest.raises(ValueError, match="category 12"):
        grant_prizes(conn, cfg, pid, [(12, 0, 1)])


def test_an_unknown_category_leaves_the_earlier_prizes_unapplied(reg, cfg, conn) -> None:
    """One call is one transaction: the whole list is checked before anything is
    written, so a raise cannot leave half a reward behind."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=100)
    with pytest.raises(ValueError):
        grant_prizes(conn, cfg, pid, [(1, 0, 500), (20, 10000, 1), (12, 0, 1)])
    row = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    assert int(row["gold"]) == 100
    assert items_of(conn, pid) == []


def test_an_item_config_does_not_know_raises_with_the_entry(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    with pytest.raises(KeyError, match="999999"):
        grant_prizes(conn, cfg, pid, [(20, 999999, 1)])
    assert items_of(conn, pid) == []


def test_a_hero_config_does_not_know_raises_with_the_entry(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    with pytest.raises(KeyError, match="999999"):
        grant_prizes(conn, cfg, pid, [(30, 999999, 1)])
    assert heroes_of(conn, pid) == []


# --- W1: the client side of grant_prizes' result ------------------------------


def _session():
    from server.net.server import Session

    return Session(writer=None, peer="t", bound_port=0)


def test_grant_prizes_reports_which_hero_prizes_became_soul_stones(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(30, 100000, 1)])
    out = grant_prizes(conn, cfg, pid, [(1, 0, 5), (30, 101000, 1), (30, 100000, 1)])
    assert out["converted"] == [2]


def test_mark_converted_sets_extra_type_1_on_those_entries_only(reg, cfg, conn) -> None:
    """MMAwardDropItem.lua:74 shows the soul-stone conversion of a hero prize
    only when extra.type == 1; TavernUtil.lua:22,365 and TavernCoin.lua:115,200
    read the same flag."""
    from server.modules import item

    cls = reg.message_class("ClientPrizeEntry")
    entries = [cls(category=1, refer=0, amount=5), cls(category=30, refer=100000, amount=1)]
    item.mark_converted(entries, {"converted": [1]})
    assert not entries[0].HasField("extra")
    assert entries[1].extra.type == 1


def test_announce_queues_the_mail_notify_for_an_overflow_mail(reg, cfg, conn) -> None:
    from server.modules import item

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_item(conn, pid, 10000, int(cfg.item(10000)["stackable"]))
    out = grant_prizes(conn, cfg, pid, [(20, 10000, 3)])
    session = _session()
    item.announce(reg, session, out)
    assert [(c, m.ident) for (_s, c, m) in session.outbox] == [(2008, 7)]


def test_announce_queues_player_xp_and_the_level_up(reg, cfg, conn) -> None:
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    need = int(cfg.xp_for_level(1)["player_xp_for_next_level"])
    out = grant_prizes(conn, cfg, pid, [(11, 0, need + 1)])
    session = _session()
    item.announce(reg, session, out)
    assert [(s, c) for (s, c, _m) in session.outbox] == [(5, 2008), (5, 2036)]
    player_msg, level_up = session.outbox[0][2], session.outbox[1][2]
    assert player_msg.ident == 1
    fields = [n for n in notify.PLAYER_FIELDS if n in ("level", "xp", "energy", "max_energy")]
    assert player_msg.flags == notify.flags_for(fields)
    assert dict(zip(fields, map(int, player_msg.data)))["level"] == 2
    assert (level_up.oldLevel, level_up.newLevel) == (1, 2)


def test_announce_xp_without_a_level_up_sends_no_level_up(reg, cfg, conn) -> None:
    from server.modules import item

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    session = _session()
    item.announce(reg, session, grant_prizes(conn, cfg, pid, [(11, 0, 1)]))
    assert [(s, c) for (s, c, _m) in session.outbox] == [(5, 2008)]


def test_announce_pushes_the_coins_as_one_player_notify(reg, cfg, conn) -> None:
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    session = _session()
    item.announce(reg, session, grant_prizes(conn, cfg, pid, [(51, 0, 7), (52, 0, 9)]))
    assert [(s, c) for (s, c, _m) in session.outbox] == [(5, 2008)]
    msg = session.outbox[0][2]
    assert msg.flags == notify.flags_for(["angel_money", "arena_point"])
    # data follows PLAYER_FIELDS order: angel_money (16) before arena_point (17).
    assert list(msg.data) == [9.0, 7.0]


def test_announce_is_silent_for_plain_prizes_and_angels(reg, cfg, conn) -> None:
    """A new angel has no push the client listens to: AngelNotify 5_2932 has
    no Lua listener and ident 3 skips an angel without serverInfo
    (ClientAngel.lua:131-133). It shows up with the next QueryMyselfRes."""
    from server.modules import item

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    session = _session()
    item.announce(reg, session, grant_prizes(conn, cfg, pid, [(1, 0, 5), (40, 500000, 1)]))
    assert session.outbox == []


# --- Wave 3 A5: categories 21 (signet), 75 (signet essence), 86 (pet money) ---


def test_grant_category21_adds_a_signet_row(cfg, conn) -> None:
    # ClientPlayer.COST_MARK_TYPE = 21; refer is a signet_info entry.
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(21, 10101011, 2)])
    rows = conn.execute("SELECT * FROM signets WHERE player_id = ? ORDER BY id", (pid,)).fetchall()
    assert [int(r["entry"]) for r in rows] == [10101011, 10101011]
    assert out["signets"] == [int(r["id"]) for r in rows]
    assert all(r["main_attrs"] == "" and int(r["hero"]) == 0 for r in rows)
    with pytest.raises(KeyError):
        grant_prizes(conn, cfg, pid, [(21, 1, 1)])


def test_grant_category21_past_signet_max_number_refused_338114(cfg, conn) -> None:
    from server.db import add_signet
    from server.modules import item

    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=5)
    for _ in range(299):
        add_signet(conn, pid, 10101011)
    with pytest.raises(item.SignetBagFull) as refused:
        grant_prizes(conn, cfg, pid, [(1, 0, 100), (21, 10101011, 2)])
    assert refused.value.status == 338114     # 印记数量达到上限，请先去清理
    # Vetted before any write: the gold did not land either.
    assert int(conn.execute("SELECT gold FROM players").fetchone()[0]) == 5
    assert conn.execute("SELECT count(*) FROM signets").fetchone()[0] == 299
    grant_prizes(conn, cfg, pid, [(21, 10101011, 1)])
    assert conn.execute("SELECT count(*) FROM signets").fetchone()[0] == 300


def test_grant_category86_raises_pet_money_and_notifies(reg, cfg, conn) -> None:
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    session = _session()
    out = grant_prizes(conn, cfg, pid, [(86, 0, 12)])
    assert int(conn.execute("SELECT pet_money FROM players").fetchone()[0]) == 12
    assert out["coins"] == {"pet_money": 12}
    item.announce(reg, session, out)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert msg.flags == notify.flags_for(["pet_money"])
    assert list(msg.data) == [12.0]


def test_grant_category75_raises_signet_essence(reg, cfg, conn) -> None:
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(75, 0, 50)])
    out = grant_prizes(conn, cfg, pid, [(75, 0, 15)])
    assert int(conn.execute("SELECT signet_essence FROM players").fetchone()[0]) == 65
    assert out["coins"] == {"signet_essence": 65}
    session = _session()
    item.announce(reg, session, out)
    assert session.outbox[0][2].flags == notify.flags_for(["signet_essence"])


def test_grant_category70_raises_gve_money_and_notifies(reg, cfg, conn) -> None:
    # ClientPlayer.COST_GVE_TYPE = 70 (ClientPlayer.lua:157, read :666-667).
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(70, 0, 25)])
    out = grant_prizes(conn, cfg, pid, [(70, 0, 100)])
    assert int(conn.execute("SELECT gve_money FROM players").fetchone()[0]) == 125
    assert out["coins"] == {"gve_money": 125}
    session = _session()
    item.announce(reg, session, out)
    (_service, _cmd, msg), = session.outbox
    assert msg.flags == notify.flags_for(["gve_money"])
    assert list(msg.data) == [125.0]


def test_grant_category61_raises_artifact_smelt_and_notifies(reg, cfg, conn) -> None:
    # ARTIFACT_COM_TYPE = 61 (ClientPlayer.lua:156,188, read :664-665); the
    # smelt pays it (ArtifactComposeUI.lua:450-452).
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(61, 0, 30)])
    out = grant_prizes(conn, cfg, pid, [(61, 0, 10)])
    assert int(conn.execute("SELECT artifact_smelt FROM players").fetchone()[0]) == 40
    assert out["coins"] == {"artifact_smelt": 40}
    session = _session()
    item.announce(reg, session, out)
    (_service, _cmd, msg), = session.outbox
    assert msg.flags == notify.flags_for(["artifact_smelt"])
    assert list(msg.data) == [40.0]


def test_every_wave3_stage_drop_category_is_grantable(cfg) -> None:
    """Every drop of the divine-ruins (8), demon-onslaught (12) and
    master-dungeon (13) stages passes grant_prizes' vetting, and the
    categories are exactly the ones the inventory found."""
    from server.modules import item

    seen: dict[int, set[int]] = {}
    prizes = []
    for chapter_type in (8, 12, 13):
        for chapter in cfg.chapters_of_type(chapter_type):
            for stage in cfg.stages_in_chapter(int(chapter["entry"])):
                for column in ("visible_drops", "invisible_drops"):
                    for group in cfg.drop_groups(int(stage[column] or 0)):
                        for row in cfg.drop_rows(int(group["drop_group_id"])):
                            seen.setdefault(chapter_type, set()).add(row["drop_type"])
                            prizes.append((row["drop_type"], row["item_id"], row["amount"]))
    assert seen == {8: {20}, 12: {20, 86}, 13: {21}}
    assert len(item._checked(cfg, prizes)) == len(prizes)


def test_grant_category81_raises_devil_money_and_notifies(reg, cfg, conn) -> None:
    # ClientPlayer.COST_DEVIL_TRY 81 魔王地宫代币 (ClientPlayer.lua:170), the
    # client's devil_money (ClientPlayer.lua:454, a PLAYER_FIELDS name).
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(81, 0, 10)])
    out = grant_prizes(conn, cfg, pid, [(81, 0, 300)])
    assert int(conn.execute("SELECT devil_money FROM players").fetchone()[0]) == 310
    assert out["coins"] == {"devil_money": 310}
    session = _session()
    item.announce(reg, session, out)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert msg.flags == notify.flags_for(["devil_money"])
    assert list(msg.data) == [310.0]


def test_every_wave4_drop_category_is_grantable(cfg) -> None:
    """Every drop of the chronicles (chapter type 11) and catacomb (type 14)
    chapters and stages, and every chronicle book box, passes grant_prizes'
    vetting. Catacomb floor 1: award0 630010 = 120 diamonds + 10 x 81,
    award1 640010 = 2000 gold + 10 x 81 + 18 x 2300 + 4 x 2400."""
    from server.modules import item

    def triples(drop_id):
        return [(int(r["drop_type"]), int(r["item_id"]), int(r["amount"]))
                for g in cfg.drop_groups(int(drop_id))
                for r in cfg.drop_rows(int(g["drop_group_id"]))]

    drop_ids = []
    for chapter_type in (11, 14):
        for chapter in cfg.chapters_of_type(chapter_type):
            drop_ids += [chapter[k] for k in ("award0", "award1", "award2")]
            for stage in cfg.stages_in_chapter(int(chapter["entry"])):
                drop_ids += [stage[k] for k in ("visible_drops", "invisible_drops",
                                                "silver_card", "gold_card")]
    for book in cfg.memory_books():
        drop_ids += [book[f"award{k}"] for k in range(8)]
    prizes = [t for d in drop_ids if int(d or 0) for t in triples(d)]
    assert {c for c, _r, _a in prizes} == {1, 9, 20, 81}
    assert len(item._checked(cfg, prizes)) == len(prizes)
    assert sorted(triples(630010)) == [(9, 0, 120), (81, 0, 10)]
    assert sorted(triples(640010)) == [(1, 0, 2000), (20, 2300, 18), (20, 2400, 4), (81, 0, 10)]


def test_grant_category55_and_59_raise_coins_and_notify(reg, cfg, conn) -> None:
    # ClientPlayer.COST_TOP_ARENA_TYPE 55 巅峰竞技场代币 and COST_SOCIATYSHOP_TYPE
    # 59 公会竞技代币 (ClientPlayer.lua:152-153); the client reads them as
    # toparena_money / guild_money (ClientPlayer.lua:660-663, PLAYER_FIELDS).
    from server.modules import item, notify

    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(55, 0, 10), (59, 0, 1)])
    out = grant_prizes(conn, cfg, pid, [(55, 0, 90), (59, 0, 299)])
    row = conn.execute("SELECT toparena_money, guild_money FROM players").fetchone()
    assert (int(row[0]), int(row[1])) == (100, 300)
    assert out["coins"] == {"toparena_money": 100, "guild_money": 300}
    session = _session()
    item.announce(reg, session, out)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert msg.flags == notify.flags_for(["guild_money", "toparena_money"])
    assert list(msg.data) == [300.0, 100.0]       # PLAYER_FIELDS order: guild_money first


def test_cross_coins_are_prize_categories_72_and_73(reg, cfg, conn) -> None:
    # Plan B2 Wave 9 settled 6: COST_CROSS_SERVER 72 积分赛代币 and
    # COST_CROSS_SERVER_RISE 73 大师赛代币 (ClientPlayer.lua:159-160, 670-673),
    # the client's cross_money / cross_rise_money (PLAYER_FIELDS).
    from server.modules import item, notify

    assert (item.CATEGORY_CROSS_MONEY, item.CATEGORY_CROSS_RISE_MONEY) == (72, 73)
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(72, 0, 25), (73, 0, 7)])
    out = grant_prizes(conn, cfg, pid, [(72, 0, 100), (73, 0, 3)])
    row = conn.execute("SELECT cross_money, cross_rise_money FROM players").fetchone()
    assert (int(row[0]), int(row[1])) == (125, 10)
    assert out["coins"] == {"cross_money": 125, "cross_rise_money": 10}
    session = _session()
    item.announce(reg, session, out)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert msg.flags == notify.flags_for(["cross_money", "cross_rise_money"])
    assert list(msg.data) == [125.0, 10.0]


@pytest.mark.parametrize("drop_id, coins", [
    (2702000, (125, 50, 20)), (2701000, (250, 100, 50)), (2700000, (500, 200, 100)),
])
def test_score_box_drops_pay_cross_money(cfg, conn, drop_id, coins) -> None:
    """Settled 6: a drop pays every group (each probability 1); the star boxes
    of TOUNAMENT_POINT_TREASURE pay type 72, 61 and 86 coins, all three."""
    from server.modules import drops

    cross, smelt, pet = coins
    rolled = drops.as_triples(drops.roll(cfg, drop_id))
    assert sorted(rolled) == [(61, 0, smelt), (72, 0, cross), (86, 0, pet)]
    assert [int(g["probability"]) for g in cfg.drop_groups(drop_id)] == [1, 1, 1]
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, rolled)
    assert out["coins"] == {"cross_money": cross, "artifact_smelt": smelt, "pet_money": pet}
    row = conn.execute(
        "SELECT cross_money, artifact_smelt, pet_money, cross_rise_money FROM players"
    ).fetchone()
    assert tuple(int(v) for v in row) == (cross, smelt, pet, 0)
    assert (out["items"], out["heroes"], out["mails"]) == ([], [], [])


def test_every_wave5_drop_category_is_grantable(cfg) -> None:
    """Every Wave 5 prize source passes grant_prizes' vetting: the arena
    daily rank drops and ARENA_SCORE_PRIZE drops (1, 9, 20, 51), the guild
    active rewards (1, 20, 59), the guild-vault level prizes (prize triples
    1, 9, 20, 51) and rank drops (70), and the ancient-arena coin amounts
    (toparena_rank_prize_info.amount, paid as category 55)."""
    from server.modules import item

    def triples(drop_id):
        return [(int(r["drop_type"]), int(r["item_id"]), int(r["amount"]))
                for g in cfg.drop_groups(int(drop_id))
                for r in cfg.drop_rows(int(g["drop_group_id"]))]

    def column(table, name):
        return [int(r[name]) for r in cfg.conn(table).execute(f"SELECT {name} FROM {table}")]

    sources = {
        "arena rank": column("arena_daily_rank_prize_info", "drops"),
        "arena score": [int(t.split("|")[1])
                        for t in cfg.variable("ARENA_SCORE_PRIZE").split(",")],
        "guild active": column("guild_active_reward_info", "reward"),
        "gve one": column("guildlevel_one_fight_prize_info", "drops"),
        "gve all": column("guildlevel_all_fight_prize_info", "drops"),
    }
    seen = {}
    prizes = []
    for name, drop_ids in sources.items():
        got = [t for d in drop_ids for t in triples(d)]
        assert all(triples(d) for d in drop_ids), name
        seen[name] = {c for c, _r, _a in got}
        prizes += got
    gve_levels = [cfg.guildlevel_prize(e) for e in column("guildlevel_prize_info", "entry")]
    seen["gve level"] = {c for c, _r, _a in gve_levels}
    prizes += gve_levels
    prizes += [(item.CATEGORY_TOPARENA_MONEY, 0, a)
               for a in column("toparena_rank_prize_info", "amount")]
    assert seen == {
        "arena rank": {1, 9, 51}, "arena score": {1, 20, 51},
        "guild active": {1, 20, 59}, "gve one": {70}, "gve all": {70},
        "gve level": {1, 9, 20, 51},
    }
    assert len(item._checked(cfg, prizes)) == len(prizes)


# --- Wave 7 A2: grant_prizes(commit=False) is one unit with its caller ---------


def test_grant_prizes_without_commit_rolls_back_xp_energy_and_items(reg, cfg, conn) -> None:
    """Every helper grant_prizes calls honours its commit flag, so the caller's
    rollback drops player xp, energy, items, heroes, angels and signets alike."""
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=100, energy=1)
    before = list(conn.iterdump())
    grant_prizes(conn, cfg, pid, [
        (1, 0, 500), (2, 0, 5), (11, 0, 1_000_000), (20, 10000, 3), (30, 100000, 1),
    ], commit=False)
    assert conn.in_transaction
    conn.rollback()
    assert list(conn.iterdump()) == before


def test_grant_prizes_overflow_mail_rolls_back_without_commit(reg, cfg, conn) -> None:
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    cap = int(cfg.item(10000)["stackable"])
    grant_item(conn, pid, 10000, cap - 9)
    before = list(conn.iterdump())
    out = grant_prizes(conn, cfg, pid, [(20, 10000, 20)], commit=False)
    assert len(out["mails"]) == 1
    assert conn.in_transaction
    conn.rollback()
    assert list(conn.iterdump()) == before
    assert conn.execute("SELECT * FROM mails").fetchall() == []


def test_magic_money_is_prize_category_79(reg, cfg, conn) -> None:
    # Plan B2 Wave 11 settled 7: COST_CROSS_PVP 79 巅峰赛代币
    # (ClientPlayer.lua:86, 168, 678-679), the client's magic_money (PLAYER_FIELDS).
    from server.modules import item, notify

    assert item.CATEGORY_MAGIC_MONEY == 79
    assert item.COIN_FIELDS[79] == "magic_money"
    assert 79 in item.KNOWN_CATEGORIES
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(79, 0, 40)])
    out = grant_prizes(conn, cfg, pid, [(79, 0, 360)])
    row = conn.execute("SELECT magic_money FROM players").fetchone()
    assert int(row[0]) == 400
    assert out["coins"] == {"magic_money": 400}
    session = _session()
    item.announce(reg, session, out)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert msg.flags == notify.flags_for(["magic_money"])
    assert list(msg.data) == [400.0]


def test_group_prize_drop_900300_pays_360_magic_money(cfg, conn) -> None:
    """Settled 4: MAGIC_GROUP_RANK_PRIZE's drop 900300 (ranks 3-4) is one
    group of one drop_base row, type 79 x 360."""
    from server.modules import drops

    assert drops.as_triples(drops.roll(cfg, 900300)) == [(79, 0, 360)]
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(79, 0, 360)])
    assert out["coins"] == {"magic_money": 360}


def test_red_packet_drop_902100_pays_three_groups(cfg, conn) -> None:
    """Settled 4: red-packet drop 902100 has three groups, each probability 1:
    90 diamonds (type 9), 6 x item 2100 and 6 x item 1130."""
    from server.modules import drops

    assert [int(g["probability"]) for g in cfg.drop_groups(902100)] == [1, 1, 1]
    rolled = drops.as_triples(drops.roll(cfg, 902100))
    assert sorted(rolled) == [(9, 0, 90), (20, 1130, 6), (20, 2100, 6)]
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, rolled)
    assert out["mails"] == []


def test_crusade_point_is_prize_category_74(reg, cfg, conn) -> None:
    # Plan B2 Wave 14 settled 11: COST_GVG_TYPE 74 公会争霸战功
    # (ClientPlayer.lua:81, 161, 446-447, 674-675), the client's crusade_point
    # (PLAYER_FIELDS).
    from server.modules import item, notify

    assert item.CATEGORY_CRUSADE_POINT == 74
    assert item.COIN_FIELDS[74] == "crusade_point"
    assert 74 in item.KNOWN_CATEGORIES
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    grant_prizes(conn, cfg, pid, [(74, 0, 136)])
    out = grant_prizes(conn, cfg, pid, [(74, 0, 1200)])
    row = conn.execute("SELECT crusade_point FROM players").fetchone()
    assert int(row[0]) == 1336
    assert out["coins"] == {"crusade_point": 1336}
    session = _session()
    item.announce(reg, session, out)
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2008)
    assert msg.flags == notify.flags_for(["crusade_point"])
    assert list(msg.data) == [1336.0]


def test_bye_drop_999_rolls_1500_crusade_point_and_a_million_gold(cfg, conn) -> None:
    """Settled 8: CRUSADE_BYE_DROP 999 rolls drop groups 998 -> (74, 0, 1500)
    and 999 -> (1, 0, 1000000). The bye itself is unused (O-W14-2); this proves
    category 74 passes _checked."""
    from server.modules import drops

    assert drops.as_triples(drops.roll(cfg, 999)) == [(74, 0, 1500), (1, 0, 1000000)]
    pid = create_player(conn, "stefan", "stefan", guide_id=0)
    out = grant_prizes(conn, cfg, pid, [(74, 0, 1500), (1, 0, 1000000)])
    assert out["coins"] == {"crusade_point": 1500}
    row = conn.execute("SELECT crusade_point, gold FROM players").fetchone()
    assert (int(row[0]), int(row[1])) == (1500, 1000000)
