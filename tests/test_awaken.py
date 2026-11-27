"""Hero awakening: 5_2641 AwakenLevelUpReq (plan B2 Wave 4, task B4)."""

import logging
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, grant_hero, grant_item
from server.modules import awaken
from server.modules.notify import HERO_FIELDS, IDENT_HERO
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
HERO = 100000                        # 玫瑰骑士, awaken_info node 100000
# awaken_info(100000, idx 0): items of the first step, opened.
STEP0_ITEMS = {1700: 30, 3000000: 20, 3000010: 20, 3000020: 20}
STEP1_COST = 33000                   # awaken_info(100000, idx 1).cost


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


@pytest.fixture
def world(settings, cfg, reg):
    """Player level 71, hero 100000 at level 71, quality 40, star 3: every
    gate of idx 0 met. Nothing owned yet."""
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=0, diamond=0)
    conn.execute("UPDATE players SET level = 71 WHERE id = ?", (pid,))
    conn.commit()
    hero_id = grant_hero(conn, pid, HERO, 40, star=3, level=71)
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, hero_id, session


def _send(reg, settings, conn, cfg, session, hero=HERO):
    handlers = awaken.handlers(reg, settings, conn, cfg)
    res = handlers[(5, 2641)](session, reg.message_class("AwakenLevelUpReq")(hero=hero))
    res.SerializeToString()
    return res


def _hero(conn, hero_id):
    return conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()


def _amount(conn, pid, entry) -> int:
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?", (pid, entry)
    ).fetchone()
    return int(row["amount"]) if row else 0


def _gold(conn, pid) -> int:
    return int(conn.execute("SELECT gold FROM players WHERE id = ?", (pid,)).fetchone()["gold"])


def _stock(conn, pid, items, gold) -> None:
    for entry, amount in items.items():
        grant_item(conn, pid, entry, amount)
    conn.execute("UPDATE players SET gold = ? WHERE id = ?", (gold, pid))
    conn.commit()


def _hero_fields(reg, session) -> dict:
    """The fields of the last ident-2 notify, by HERO_FIELDS name."""
    cls = reg.message_class("ClientNotification")
    notes = []
    for service, cmd, msg in session.outbox:
        if (service, cmd) != (5, 2008):
            continue
        if not isinstance(msg, cls):
            msg = cls.FromString(msg)
        if msg.ident == IDENT_HERO:
            notes.append(msg)
    assert notes, "no hero notify"
    note = notes[-1]
    assert note.refer == HERO
    names = [n for i, n in enumerate(HERO_FIELDS) if note.flags >> i & 1]
    return dict(zip(names, note.data))


def test_awaken_needs_hero_level71(reg, settings, cfg, world, caplog) -> None:
    """idx 0 unlock_level 71 (RoleData.lua:2041): a level-70 hero is refused
    338018 although the function opens at 64; nothing is spent."""
    conn, pid, hero_id, session = world
    conn.execute("UPDATE players SET level = 70 WHERE id = ?", (pid,))
    conn.execute("UPDATE heroes SET level = 70 WHERE id = ?", (hero_id,))
    conn.commit()
    _stock(conn, pid, STEP0_ITEMS, STEP1_COST)
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "338018" in caplog.text
    assert int(_hero(conn, hero_id)["awaken"]) == 0
    assert _gold(conn, pid) == STEP1_COST and _amount(conn, pid, 1700) == 30
    assert session.outbox == []
    # below the function's level 64: 327957
    conn.execute("UPDATE players SET level = 63 WHERE id = ?", (pid,))
    conn.commit()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "327957" in caplog.text
    # quality 30 < 40: 338017; star 2 < 3: 338016
    conn.execute("UPDATE players SET level = 71 WHERE id = ?", (pid,))
    conn.execute("UPDATE heroes SET level = 71, quality = 30 WHERE id = ?", (hero_id,))
    conn.commit()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "338017" in caplog.text
    conn.execute("UPDATE heroes SET quality = 40, star = 2 WHERE id = ?", (hero_id,))
    conn.commit()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "338016" in caplog.text
    assert int(_hero(conn, hero_id)["awaken"]) == 0


def test_awaken_charges_items_and_gold(reg, settings, cfg, world, caplog) -> None:
    """The current row's items (RoleAwakeView.lua:317) and the next row's
    cost (RoleAwakeView.lua:345): idx 0 items, idx 1 gold."""
    conn, pid, hero_id, session = world
    # one item short: 338019, nothing spent
    _stock(conn, pid, {**STEP0_ITEMS, 1700: 29}, STEP1_COST)
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "338019" in caplog.text
    assert _amount(conn, pid, 1700) == 29 and _gold(conn, pid) == STEP1_COST
    # items complete, one gold short: 327937, nothing spent
    grant_item(conn, pid, 1700, 1)
    conn.execute("UPDATE players SET gold = ? WHERE id = ?", (STEP1_COST - 1, pid))
    conn.commit()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "327937" in caplog.text
    assert _amount(conn, pid, 1700) == 30 and int(_hero(conn, hero_id)["awaken"]) == 0
    # enough: everything paid, awaken = idx 1's entry
    conn.execute("UPDATE players SET gold = ? WHERE id = ?", (STEP1_COST + 5, pid))
    grant_item(conn, pid, 1700, 2)
    conn.commit()
    _send(reg, settings, conn, cfg, session)
    assert _gold(conn, pid) == 5
    assert _amount(conn, pid, 1700) == 2
    for entry in (3000000, 3000010, 3000020):
        assert _amount(conn, pid, entry) == 0
    assert int(_hero(conn, hero_id)["awaken"]) == cfg.awaken_step(HERO, 1)["entry"]
    fields = _hero_fields(reg, session)
    assert fields["awaken"] == cfg.awaken_step(HERO, 1)["entry"]
    assert "model" not in fields and "spell4" not in fields
    # the hero notify goes out before the Res (the 5_2642 listener reads
    # hero.awaken, RoleAwakeView.lua:183)
    assert session.reply_last is True


def test_awaken_sets_model_and_spell_at_idx6(reg, settings, cfg, world) -> None:
    """idx 6 (level 2 star 0) brings spell 1004000 into spells[4]; no hero has
    a model at idx 6 (a full scan of awaken_info: the first model is at
    idx 18), so the model arrives with idx 18 (model 1000001)."""
    conn, pid, hero_id, session = world
    conn.execute("UPDATE players SET level = 85 WHERE id = ?", (pid,))
    conn.execute("UPDATE heroes SET level = 85, star = 4 WHERE id = ?", (hero_id,))
    conn.execute(
        "UPDATE heroes SET awaken = ? WHERE id = ?",
        (cfg.awaken_step(HERO, 5)["entry"], hero_id),
    )
    conn.commit()
    row5, row6 = cfg.awaken_step(HERO, 5), cfg.awaken_step(HERO, 6)
    _stock(conn, pid, {row5[f"item{i}"]: row5[f"amout{i}"] for i in range(4)}, row6["cost"])
    _send(reg, settings, conn, cfg, session)
    assert int(_hero(conn, hero_id)["awaken"]) == row6["entry"]
    fields = _hero_fields(reg, session)
    assert fields["spell4"] == 1004000 == row6["spell"]
    assert "model" not in fields
    # idx 17 -> 18: the new look
    session.outbox.clear()
    conn.execute(
        "UPDATE heroes SET awaken = ? WHERE id = ?",
        (cfg.awaken_step(HERO, 17)["entry"], hero_id),
    )
    conn.commit()
    row17, row18 = cfg.awaken_step(HERO, 17), cfg.awaken_step(HERO, 18)
    _stock(conn, pid, {row17[f"item{i}"]: row17[f"amout{i}"] for i in range(4)}, row18["cost"])
    _send(reg, settings, conn, cfg, session)
    fields = _hero_fields(reg, session)
    assert fields["model"] == 1000001 == row18["model"]
    assert fields["spell4"] == row18["spell"]
    assert fields["awaken"] == row18["entry"]


def test_rebuilt_hero_keeps_awakened_spell_and_model(reg, settings, cfg, world) -> None:
    """A relaunch builds the hero again from its heroes row: the login
    payload and the fight unit must carry the awaken row's spell in spells[4]
    (ClientHero.lua:348-350) and its model, not the npc_info.skill4."""
    from server.db import find_player
    from server.modules import hero as hero_mod
    from server.modules import player, team

    conn, pid, hero_id, session = world
    conn.execute("UPDATE players SET level = 85 WHERE id = ?", (pid,))
    conn.execute("UPDATE heroes SET level = 85, star = 4 WHERE id = ?", (hero_id,))

    def step_to(idx: int):
        cur, nxt = cfg.awaken_step(HERO, idx - 1), cfg.awaken_step(HERO, idx)
        conn.execute("UPDATE heroes SET awaken = ? WHERE id = ?", (cur["entry"], hero_id))
        conn.commit()
        _stock(conn, pid, {cur[f"item{i}"]: cur[f"amout{i}"] for i in range(4)}, nxt["cost"])
        _send(reg, settings, conn, cfg, session)
        assert int(_hero(conn, hero_id)["awaken"]) == nxt["entry"]
        row = _hero(conn, hero_id)
        runes = hero_mod.runes_of(conn, row)
        built = hero_mod.build_client_hero_with_runes(reg, cfg, row, runes, conn=conn)
        sent = next(h for h in player.build_query_myself_res(
            reg, cfg, conn, find_player(conn, "stefan")).heroes if h.entry == HERO)
        fight = team.build_fight_unit(reg, cfg, row, 1, runes, conn=conn)
        return nxt, built, sent, fight

    row6, built, sent, fight = step_to(6)
    assert built.spells[4] == sent.spells[4] == fight.spells[4] == 1004000 == row6["spell"]
    assert built.model == sent.model == 0
    row18, built, sent, fight = step_to(18)
    assert built.spells[4] == sent.spells[4] == fight.spells[4] == row18["spell"]
    assert built.model == sent.model == fight.model == 1000001 == row18["model"]
    # The first four spells still follow their levels.
    plain = hero_mod.build_client_hero(reg, cfg, _hero(conn, hero_id))
    assert built.spells[:4] == plain.spells[:4]


def test_awaken_max_refused_338015(reg, settings, cfg, world, caplog) -> None:
    conn, pid, hero_id, session = world
    top = cfg.awaken_step(HERO, 35)
    conn.execute("UPDATE players SET level = 95 WHERE id = ?", (pid,))
    conn.execute(
        "UPDATE heroes SET level = 95, star = 5, awaken = ? WHERE id = ?",
        (top["entry"], hero_id),
    )
    conn.commit()
    _stock(conn, pid, {top[f"item{i}"]: top[f"amout{i}"] for i in range(4)}, 10**8)
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session)
    assert "338015" in caplog.text
    assert int(_hero(conn, hero_id)["awaken"]) == top["entry"]
    assert _gold(conn, pid) == 10**8 and session.outbox == []


def test_unknown_or_disabled_hero_refused(reg, settings, cfg, world, caplog) -> None:
    """327941 for a hero not owned; 338037 for hero_info.awaken_enable 0
    (RoleUI.lua:259-266, 103000 has no awaken_info rows)."""
    conn, pid, hero_id, session = world
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session, hero=999999)
    assert "327941" in caplog.text
    grant_hero(conn, pid, 103000, 40, star=3, level=71)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        _send(reg, settings, conn, cfg, session, hero=103000)
    assert "338037" in caplog.text
    assert session.outbox == []


def test_bonus_is_cumulative_row(reg, settings, cfg, world) -> None:
    """Each awaken_info row holds the totals (RoleData.lua:2058), so the
    bonus is the current row alone, magic_defense on magic_defence."""
    conn, pid, hero_id, session = world
    assert awaken.bonus(conn, cfg, _hero(conn, hero_id)) == {}
    row7 = cfg.awaken_step(HERO, 7)
    conn.execute("UPDATE heroes SET awaken = ? WHERE id = ?", (row7["entry"], hero_id))
    conn.commit()
    out = awaken.bonus(conn, cfg, _hero(conn, hero_id))
    assert out["max_hp"] == 829 and out["power"] == 109
    assert out["magic_defence"] == 66 == row7["magic_defense"]
    assert out["duck_base"] == 72 and out["block_base"] == 57
    assert "magic_defense" not in out
    assert all(v != 0 for v in out.values())


def test_no_player_is_refused_not_raised(reg, settings, cfg, caplog) -> None:
    conn = connect(settings.db_path)              # no player row at all
    session = Session(writer=None, peer="t", bound_port=0)
    with caplog.at_level(logging.WARNING, logger="loa.awaken"):
        res = _send(reg, settings, conn, cfg, session)
    assert "327941" in caplog.text
    assert res == reg.message_class("AwakenLevelUpRes")()
