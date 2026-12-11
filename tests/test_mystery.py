"""The mystery merchant: store 2 appears on energy spent (O-W2-11).

store_info(2): merchandise_amount 12, min/max_appeared_cost 120/600,
appeared_rate 0.05, stay_time 3600, vip_buy_level 14. MAX_SHOW_STORE_TIMES is
1 and function(10350).unlock_level is 16. The push is 5_2020 ShowStoreNotify
{store, onEnergyCost} (RPGGame.lua:846-885)."""

import json
import logging
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import mystery
from server.net.registry import Registry
from server.net.server import Session

STOCK = Path(".stock")
T0 = datetime(2026, 11, 25, 10, 0).timestamp()


class FixedRng:
    """random() always answers `value`; randrange is the generator's pick."""

    def __init__(self, value: float) -> None:
        self.value = value

    def random(self) -> float:
        return self.value

    def randrange(self, n: int) -> int:
        return 0


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


@pytest.fixture
def world(tmp_path):
    conn = connect(tmp_path / "player.db")
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000, diamond=1000)
    conn.execute("UPDATE players SET level = 16 WHERE id = ?", (pid,))
    conn.commit()
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, session


def _spend(conn, cfg, reg, session, pid, amount, rng, now=T0) -> bool:
    return mystery.on_energy_spent(conn, cfg, reg, session, pid, amount, rng=rng, now=now)


def _row(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def test_no_appearance_below_120_energy_spent(reg, cfg, world) -> None:
    conn, pid, session = world
    # A roll of 0.0 would always hit 0.05, so only the 120 floor stops it.
    for amount in (6, 12, 100):
        assert _spend(conn, cfg, reg, session, pid, amount, FixedRng(0.0)) is False
    assert session.outbox == []
    row = _row(conn, pid)
    assert int(row["mystery_energy"]) == 118
    assert int(row["energy_use"]) == 118
    assert row["mystery_day"] == "2026-11-25"
    assert int(row["mystery_shown"]) == 0
    # From 120 on, every spend rolls appeared_rate.
    assert _spend(conn, cfg, reg, session, pid, 2, FixedRng(0.0)) is True


def test_roll_above_the_rate_does_not_appear(reg, cfg, world) -> None:
    conn, pid, session = world
    assert _spend(conn, cfg, reg, session, pid, 300, FixedRng(0.05)) is False
    assert session.outbox == []


def test_forced_appearance_at_600(reg, cfg, world) -> None:
    conn, pid, session = world
    never = FixedRng(0.99)
    for _ in range(4):
        assert _spend(conn, cfg, reg, session, pid, 120, never) is False
    assert _spend(conn, cfg, reg, session, pid, 120, never) is True
    row = _row(conn, pid)
    assert int(row["mystery_energy"]) == 0
    assert int(row["mystery_appear"]) == int(T0)
    assert int(row["mystery_stay"]) == 3600
    assert int(row["mystery_shown"]) == 1
    assert int(row["energy_use"]) == 600


def test_at_most_one_appearance_per_day(reg, cfg, world) -> None:
    conn, pid, session = world
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.0), now=T0 + 7200) is False
    assert len(session.outbox) == 1
    # The next day the counters start again at midnight.
    tomorrow = T0 + 86400
    assert _spend(conn, cfg, reg, session, pid, 120, FixedRng(0.0), now=tomorrow) is True
    row = _row(conn, pid)
    assert row["mystery_day"] == "2026-11-26"
    assert int(row["mystery_shown"]) == 1
    assert int(row["energy_use"]) == 120


def test_no_appearance_below_level_16(reg, cfg, world) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET level = 15 WHERE id = ?", (pid,))
    conn.commit()
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.0)) is False
    assert session.outbox == []
    assert int(_row(conn, pid)["energy_use"]) == 600


def test_appearance_queues_5_2020_with_12_slots_and_onEnergyCost(reg, cfg, world) -> None:
    conn, pid, session = world
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True
    assert len(session.outbox) == 1
    service, cmd, msg = session.outbox[0]
    assert (service, cmd) == (5, 2020)
    assert msg.onEnergyCost is True
    assert msg.store.store == 2
    assert msg.store.lastappear == int(T0)
    assert msg.store.stay_time == 3600
    slots = list(msg.store.merchandise)
    assert len(slots) == 12
    assert [s.index for s in slots] == list(range(12))
    assert len({s.merchandise for s in slots}) == 12
    rows = {int(r["entry"]): r for r in cfg.merchandise(2)}
    for s in slots:
        assert int(rows[s.merchandise]["min_level"]) <= 16 <= int(rows[s.merchandise]["max_level"])
        assert s.buy == 0
    msg.SerializeToString()
    saved = conn.execute(
        "SELECT * FROM stores WHERE player_id = ? AND store = 2", (pid,)
    ).fetchone()
    assert saved is not None
    assert int(saved["lastupdate"]) == int(T0)


def test_vip14_appearance_has_no_stay(reg, cfg, world) -> None:
    conn, pid, session = world
    # O-W19-2: permanence needs the 5_2133 purchase too.
    conn.execute("UPDATE players SET vip = 14, mystery_bought = 1 WHERE id = ?", (pid,))
    conn.commit()
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True
    assert session.outbox[0][2].store.stay_time == 0
    assert int(_row(conn, pid)["mystery_stay"]) == 0


def test_expire_queues_5_2022_after_the_stay(reg, cfg, world) -> None:
    conn, pid, session = world
    _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99))
    session.outbox.clear()
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 3599) is False
    assert session.outbox == []
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 3600) is True
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2022)
    assert msg.store == 2
    msg.SerializeToString()


def test_expire_announces_a_leave_once(reg, cfg, world) -> None:
    conn, pid, session = world
    _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99))
    session.outbox.clear()
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 3600) is True
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 7200) is False
    assert len(session.outbox) == 1
    row = _row(conn, pid)
    assert (int(row["mystery_appear"]), int(row["mystery_stay"])) == (0, 0)


# --- store 7, the celestial merchant (plan B2 Wave 3 A3, O-W3-3) -------------
# store_info(7): merchandise_amount 6, min/max_appeared_cost 200/400,
# appeared_rate 0.005, stay_time 3600; function(10370).unlock_level is 19.


def _level(conn, pid, level) -> None:
    conn.execute("UPDATE players SET level = ? WHERE id = ?", (level, pid))
    conn.commit()


def _pushed(session, store) -> list:
    return [m for (s, c, m) in session.outbox if (s, c) == (5, 2020) and m.store.store == store]


def test_store7_needs_200_energy_before_rolling(reg, cfg, world) -> None:
    conn, pid, session = world
    _level(conn, pid, 19)
    # A roll of 0.0 always hits 0.005, so only the 200 floor stops it.
    _spend(conn, cfg, reg, session, pid, 199, FixedRng(0.0))
    assert _pushed(session, 7) == []
    assert int(_row(conn, pid)["legends_energy"]) == 199
    _spend(conn, cfg, reg, session, pid, 1, FixedRng(0.0))
    assert len(_pushed(session, 7)) == 1


def test_store7_forced_at_400(reg, cfg, world) -> None:
    conn, pid, session = world
    _level(conn, pid, 19)
    never = FixedRng(0.99)
    _spend(conn, cfg, reg, session, pid, 399, never)
    assert _pushed(session, 7) == []
    assert _spend(conn, cfg, reg, session, pid, 1, never) is True
    (msg,) = _pushed(session, 7)
    assert msg.onEnergyCost is True
    assert msg.store.lastappear == int(T0)
    assert msg.store.stay_time == 3600
    row = _row(conn, pid)
    assert int(row["legends_energy"]) == 0
    assert int(row["legends_appear"]) == int(T0)
    assert int(row["legends_stay"]) == 3600
    assert int(row["legends_shown"]) == 1
    assert row["legends_day"] == "2026-11-25"
    msg.SerializeToString()


def test_store7_and_store2_counters_are_independent(reg, cfg, world) -> None:
    conn, pid, session = world
    _level(conn, pid, 19)
    never = FixedRng(0.99)
    _spend(conn, cfg, reg, session, pid, 400, never)
    assert len(_pushed(session, 7)) == 1
    assert _pushed(session, 2) == []
    row = _row(conn, pid)
    assert (int(row["legends_energy"]), int(row["mystery_energy"])) == (0, 400)
    _spend(conn, cfg, reg, session, pid, 200, never)
    assert len(_pushed(session, 2)) == 1
    row = _row(conn, pid)
    assert (int(row["legends_energy"]), int(row["mystery_energy"])) == (200, 0)
    assert int(row["energy_use"]) == 600


def test_store7_once_per_day(reg, cfg, world) -> None:
    conn, pid, session = world
    _level(conn, pid, 19)
    never = FixedRng(0.99)
    _spend(conn, cfg, reg, session, pid, 400, never)
    _spend(conn, cfg, reg, session, pid, 400, never, now=T0 + 7200)
    assert len(_pushed(session, 7)) == 1
    _spend(conn, cfg, reg, session, pid, 400, never, now=T0 + 86400)
    assert len(_pushed(session, 7)) == 2
    row = _row(conn, pid)
    assert row["legends_day"] == "2026-11-26"
    assert int(row["legends_shown"]) == 1


def test_store7_below_level19_never_appears(reg, cfg, world) -> None:
    conn, pid, session = world
    _level(conn, pid, 18)
    _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.0))
    assert _pushed(session, 7) == []
    assert int(_row(conn, pid)["legends_appear"]) == 0


def test_store7_expired_at_login_queues_5_2022(reg, cfg, world) -> None:
    # player.py's QueryMyself calls mystery.expire after the Res.
    conn, pid, session = world
    _level(conn, pid, 19)
    _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99))
    session.outbox.clear()
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 3599) is False
    assert session.outbox == []
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 3600) is True
    (service, cmd, msg), = session.outbox
    assert (service, cmd) == (5, 2022)
    assert msg.store == 7


def test_store7_with_no_soul_stone_table_does_not_appear(reg, cfg, world, monkeypatch) -> None:
    """An empty item_diamond_info leaves store 7 nothing to take, so it does
    not appear (the refusal path of _roll), and store 2 is unaffected."""
    conn, pid, session = world
    _level(conn, pid, 19)
    monkeypatch.setattr(cfg, "item_diamond_entries", lambda: [])
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99)) is False
    assert _pushed(session, 7) == []
    row = _row(conn, pid)
    assert (int(row["legends_appear"]), int(row["legends_shown"])) == (0, 0)
    assert int(row["legends_energy"]) == 400


def test_store7_second_appearance_picks_its_stone_again(reg, cfg, world) -> None:
    """legends_item belongs to one stay: the next appearance picks again from
    what the player owns then."""
    from server.db import grant_item, take_item

    conn, pid, session = world
    _level(conn, pid, 19)
    grant_item(conn, pid, 104000, 5)
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99)) is True
    assert [m.store.item for m in _pushed(session, 7)] == [104000]
    assert int(_row(conn, pid)["legends_item"]) == 104000
    session.outbox.clear()
    take_item(conn, pid, 104000, 5)
    grant_item(conn, pid, 105000, 5)
    next_day = T0 + 86400
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99), now=next_day) is True
    assert [m.store.item for m in _pushed(session, 7)] == [105000]
    assert int(_row(conn, pid)["legends_item"]) == 105000


def test_store7_appears_again_after_expire_cleared_the_stay(reg, cfg, world) -> None:
    conn, pid, session = world
    _level(conn, pid, 19)
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99)) is True
    session.outbox.clear()
    assert mystery.expire(conn, cfg, reg, session, _row(conn, pid), now=T0 + 3600) is True
    assert (int(_row(conn, pid)["legends_appear"]), int(_row(conn, pid)["legends_stay"])) == (0, 0)
    session.outbox.clear()
    next_day = T0 + 86400
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99), now=next_day) is True
    (pushed,) = _pushed(session, 7)
    assert (pushed.store.lastappear, pushed.store.stay_time) == (int(next_day), 3600)
    row = _row(conn, pid)
    assert mystery.present(row, next_day + 3599, mystery.LEGENDS_STORE)
    assert mystery.expire(conn, cfg, reg, session, row, now=next_day + 3599) is False


# --- restore at login (run 14, e279615) -----------------------------------------
def test_restore_with_no_soul_stone_logs_the_skip(reg, cfg, world, monkeypatch, caplog) -> None:
    """A store 7 stay with no legends_item and an empty item_diamond_info has
    no stone to name: restore sends no 5_2020 {7} and says so in a WARNING."""
    conn, pid, session = world
    _level(conn, pid, 19)
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99)) is True
    conn.execute("UPDATE players SET legends_item = 0 WHERE id = ?", (pid,))
    conn.commit()
    session.outbox.clear()
    monkeypatch.setattr(cfg, "item_diamond_entries", lambda: [])
    with caplog.at_level("WARNING", logger="loa.mystery"):
        mystery.restore(conn, cfg, reg, session, _row(conn, pid), T0 + 60)
    assert _pushed(session, 7) == []
    assert any(r.levelname == "WARNING" and "store 7" in r.getMessage()
               and "not re-sent" in r.getMessage() for r in caplog.records)


def test_restore_vip_permanent_store2_resends_stay_0(reg, cfg, world) -> None:
    """VIP >= vip_buy_level 14 and bought (O-W19-2) keeps store 2 with stay 0
    (permanent): restore re-sends it at any later time, with stay_time 0 and
    onEnergyCost false."""
    conn, pid, session = world
    conn.execute("UPDATE players SET vip = 14, mystery_bought = 1 WHERE id = ?", (pid,))
    conn.commit()
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True
    session.outbox.clear()
    mystery.restore(conn, cfg, reg, session, _row(conn, pid), T0 + 10 * 86400)
    (msg,) = _pushed(session, 2)
    assert (msg.store.lastappear, msg.store.stay_time, msg.onEnergyCost) == (int(T0), 0, False)
    assert len(msg.store.merchandise) == int(cfg.store(2)["merchandise_amount"])
    assert _pushed(session, 7) == []
    msg.SerializeToString()


def test_restore_store7_with_legends_item_0_picks_and_keeps_a_stone(reg, cfg, world) -> None:
    """A stay stored with legends_item 0 gets its stone at login from what the
    player owns, and restore writes it so the next login names the same one."""
    from server.db import grant_item

    conn, pid, session = world
    _level(conn, pid, 19)
    assert _spend(conn, cfg, reg, session, pid, 400, FixedRng(0.99)) is True
    conn.execute("UPDATE players SET legends_item = 0 WHERE id = ?", (pid,))
    conn.commit()
    grant_item(conn, pid, 105000, 5)
    session.outbox.clear()
    mystery.restore(conn, cfg, reg, session, _row(conn, pid), T0 + 60)
    (msg,) = _pushed(session, 7)
    assert msg.store.item == 105000
    assert int(_row(conn, pid)["legends_item"]) == 105000
    msg.SerializeToString()


def test_restore_with_no_stores_row_sends_nothing_for_that_store(reg, cfg, world,
                                                                 caplog) -> None:
    """A stay whose stores row is gone has no slots to send: restore skips that
    store with a WARNING (O-W5-11) and still re-sends the other one."""
    conn, pid, session = world
    _level(conn, pid, 19)
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True
    conn.execute("DELETE FROM stores WHERE player_id = ? AND store = 2", (pid,))
    conn.commit()
    session.outbox.clear()
    with caplog.at_level(logging.WARNING, logger="loa.mystery"):
        mystery.restore(conn, cfg, reg, session, _row(conn, pid), T0 + 60)
    assert _pushed(session, 2) == []
    assert len(_pushed(session, 7)) == 1
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "store 2 " in warnings[0]
    assert "no stores row" in warnings[0]


# --- Wave 6 A3: spent energy feeds the guild (O-W6-7) -----------------------

def test_energy_spent_adds_guild_activity(reg, cfg, world, tmp_path) -> None:
    """on_energy_spent adds the energy to the guild's activity, exp and task
    14060 inside its own single commit."""
    import sqlite3

    from server.modules import guild

    conn, pid, session = world
    gid = conn.execute(
        "INSERT INTO guilds (owner, name, created) VALUES (?, 'g', 1)", (pid,)).lastrowid
    # Level 22 opens task 14060 (events unlock_level), which the spend feeds.
    conn.execute("UPDATE players SET guild_id = ?, level = 22 WHERE id = ?", (gid, pid))
    conn.commit()
    _spend(conn, cfg, reg, session, pid, 12, FixedRng(1.0))
    assert not conn.in_transaction
    other = sqlite3.connect(tmp_path / "player.db")
    assert other.execute(
        "SELECT activity, energy_activity FROM guild_daily WHERE player_id = ?", (pid,)
    ).fetchone() == (12, 12)
    # O-W10-1: 12 x max_member 25 (level 1); the player's counters stay 12.
    assert other.execute("SELECT exp FROM guilds WHERE id = ?", (gid,)).fetchone() == (300,)
    assert other.execute(
        "SELECT progress FROM events WHERE player_id = ? AND entry = 14060", (pid,)
    ).fetchone() == (12,)
    other.close()
    assert guild.daily(conn, pid, T0)["energy_activity"] == 12


def test_on_energy_spent_without_guild_adds_nothing(reg, cfg, world) -> None:
    conn, pid, session = world
    _spend(conn, cfg, reg, session, pid, 12, FixedRng(1.0))
    assert conn.execute("SELECT * FROM guild_daily").fetchall() == []
    assert int(_row(conn, pid)["energy_use"]) == 12


# --- Wave 19 B2: keep the merchant, 5_2133 BuyStoreReq (O-W19-2) -------------
# store_info(2): buy_cost_type 9 (diamond), buy_cost 6880, vip_buy_level 14.

KEEP = (5, 2133)


def _keep_handlers(reg, cfg, conn, tmp_path, now=T0):
    from server.settings import Settings

    settings = Settings(
        stock_dir=STOCK, db_path=tmp_path / "player.db", host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )
    return mystery.handlers(reg, settings, conn, cfg, rng=FixedRng(0.99), clock=lambda: now)


def _keep(reg, hs, session):
    session.reply_status = 0
    return hs[KEEP](session, reg.message_class("BuyStoreReq")())


def _at_vip(conn, pid, level, **cols) -> None:
    from server.modules import vip

    cols = {"vip": level, "vip_xp": vip.VIP_EXP[level - 1], **cols}
    sets = ", ".join(f"{k} = ?" for k in cols)
    conn.execute(f"UPDATE players SET {sets} WHERE id = ?", (*cols.values(), pid))
    conn.commit()


def test_handlers_answer_5_2133(reg, cfg, world, tmp_path) -> None:
    conn, _pid, _s = world
    assert set(_keep_handlers(reg, cfg, conn, tmp_path)) == {KEEP}


def test_keep_below_vip14_refused_327951(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 13, diamond=10000)
    before = tuple(_row(conn, pid))
    res = _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert res.status == 327951
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == []
    assert not conn.in_transaction
    res.SerializeToString()


def test_keep_settles_vip_first(reg, cfg, world, tmp_path) -> None:
    """Stored VIP 13 with vip_xp at the VIP 14 threshold settles to 14 inside
    the handler and is accepted."""
    from server.modules import vip

    conn, pid, session = world
    _at_vip(conn, pid, 13, vip_xp=vip.VIP_EXP[13], diamond=10000)
    res = _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert res.status == 0
    row = _row(conn, pid)
    assert int(row["vip"]) >= 14
    assert int(row["mystery_bought"]) == 1


def test_keep_short_refused_327938(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=6879)
    before = tuple(_row(conn, pid))
    res = _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert res.status == 327938
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == []


def test_keep_charges_6880_sets_bought_and_stay_0(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=10000)
    before = _row(conn, pid)
    res = _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert res.status == 0 and session.reply_status == 0
    res.SerializeToString()
    row = _row(conn, pid)
    assert int(row["diamond"]) == 10000 - 6880
    assert int(row["vip_xp"]) == int(before["vip_xp"]) + 6880
    assert int(row["mystery_bought"]) == 1
    # No stay running: a new one starts now, permanent.
    assert (int(row["mystery_appear"]), int(row["mystery_stay"])) == (int(T0), 0)
    assert not conn.in_transaction
    assert mystery.is_permanent(cfg.store(2), row)


def test_keep_makes_a_running_stay_permanent(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=10000, mystery_appear=int(T0) - 7200, mystery_stay=3600)
    assert _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session).status == 0
    row = _row(conn, pid)
    assert (int(row["mystery_appear"]), int(row["mystery_stay"])) == (int(T0) - 7200, 0)


def test_keep_twice_refused_329987(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=20000)
    hs = _keep_handlers(reg, cfg, conn, tmp_path)
    assert _keep(reg, hs, session).status == 0
    session.outbox.clear()
    before = tuple(_row(conn, pid))
    assert _keep(reg, hs, session).status == 329987
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == []


def test_keep_without_a_stores_row_generates_12_slots(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=10000)
    assert conn.execute("SELECT * FROM stores WHERE player_id = ? AND store = 2",
                        (pid,)).fetchone() is None
    assert _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session).status == 0
    saved = conn.execute("SELECT * FROM stores WHERE player_id = ? AND store = 2",
                         (pid,)).fetchone()
    assert saved is not None
    assert int(saved["lastupdate"]) == int(T0)
    assert len(json.loads(saved["slots"])) == int(cfg.store(2)["merchandise_amount"]) == 12


def test_keep_keeps_an_existing_stores_row(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=10000)
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True   # timed stay
    saved = tuple(conn.execute("SELECT * FROM stores WHERE player_id = ? AND store = 2",
                               (pid,)).fetchone())
    session.outbox.clear()
    assert _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path, now=T0 + 60), session).status == 0
    assert tuple(conn.execute("SELECT * FROM stores WHERE player_id = ? AND store = 2",
                              (pid,)).fetchone()) == saved


def test_keep_queues_5_2020_stay_0_after_the_res(reg, cfg, world, tmp_path) -> None:
    """Run 35a P1: without 5_2020 {stay_time 0} the client keeps its expired
    stay and the shop does not open; with it the shop opens."""
    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=10000)
    assert _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session).status == 0
    keys = [(s, c) for s, c, _m in session.outbox]
    assert keys.index((5, 2008)) < keys.index((5, 2020))
    (msg,) = _pushed(session, 2)
    assert msg.onEnergyCost is False
    assert (msg.store.lastappear, msg.store.stay_time) == (int(T0), 0)
    assert len(msg.store.merchandise) == 12
    msg.SerializeToString()
    # The diamond balance goes out: 10000 - 6880.
    diamonds = [m for s, c, m in session.outbox if (s, c) == (5, 2008) and m.ident == 1]
    assert any(3120.0 in m.data for m in diamonds)


def test_failed_keep_rolls_back(reg, cfg, world, tmp_path, monkeypatch) -> None:
    """db.spend really spends, a push is queued, then it raises: the handler
    must discard the writes and the push."""
    from server import db
    from server.modules import notify

    conn, pid, session = world
    _at_vip(conn, pid, 14, diamond=10000)
    before = tuple(_row(conn, pid))
    session.outbox.append((1, 1, None))
    real = db.spend

    def boom(*a, **k):
        real(*a, **k)
        notify.player_changed(reg, session, {"gold": 1})
        raise RuntimeError("spend failed")

    monkeypatch.setattr(db, "spend", boom)
    with pytest.raises(RuntimeError):
        _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert tuple(_row(conn, pid)) == before
    assert int(_row(conn, pid)["mystery_bought"]) == 0
    assert session.outbox == [(1, 1, None)]
    assert conn.execute("SELECT * FROM stores WHERE player_id = ?", (pid,)).fetchall() == []


# --- Wave 21 B3: the legacy free stay (O-W21-3) ------------------------------
# Before Wave 19 VIP >= 14 got stay 0 for free; such a row (stay 0, appear > 0,
# bought 0) is grandfathered: 5_2133 marks it bought without a charge.

def _legacy(conn, pid, level, **cols) -> None:
    _at_vip(conn, pid, level, mystery_appear=int(T0) - 86400, mystery_stay=0,
            mystery_bought=0, **cols)


def test_keep_on_a_legacy_free_stay_marks_bought_without_charge(
        reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _legacy(conn, pid, 14, diamond=100)
    before = _row(conn, pid)
    res = _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert res.status == 0 and session.reply_status == 0
    res.SerializeToString()
    row = _row(conn, pid)
    assert int(row["diamond"]) == int(before["diamond"]) == 100
    assert int(row["vip_xp"]) == int(before["vip_xp"])
    assert int(row["mystery_bought"]) == 1
    assert (int(row["mystery_appear"]), int(row["mystery_stay"])) == (int(T0) - 86400, 0)
    assert not conn.in_transaction
    assert mystery.is_permanent(cfg.store(2), row)


def test_keep_legacy_stay_pushes_5_2020_stay_0(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _legacy(conn, pid, 14, diamond=100)
    assert _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session).status == 0
    (msg,) = _pushed(session, 2)
    assert msg.onEnergyCost is False
    assert (msg.store.lastappear, msg.store.stay_time) == (int(T0) - 86400, 0)
    assert len(msg.store.merchandise) == 12
    msg.SerializeToString()


def test_keep_legacy_stay_below_vip14_refused_327951(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _legacy(conn, pid, 13, diamond=10000)
    before = tuple(_row(conn, pid))
    res = _keep(reg, _keep_handlers(reg, cfg, conn, tmp_path), session)
    assert res.status == 327951
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == []
    assert not conn.in_transaction


def test_keep_after_a_legacy_grant_refused_329987(reg, cfg, world, tmp_path) -> None:
    conn, pid, session = world
    _legacy(conn, pid, 14, diamond=10000)
    hs = _keep_handlers(reg, cfg, conn, tmp_path)
    assert _keep(reg, hs, session).status == 0
    session.outbox.clear()
    before = tuple(_row(conn, pid))
    assert int(_row(conn, pid)["diamond"]) == 10000   # the grant charged nothing
    assert _keep(reg, hs, session).status == 329987
    assert tuple(_row(conn, pid)) == before
    assert session.outbox == []


def test_vip14_unbought_appearance_is_timed(reg, cfg, world) -> None:
    conn, pid, session = world
    conn.execute("UPDATE players SET vip = 14 WHERE id = ?", (pid,))
    conn.commit()
    assert _spend(conn, cfg, reg, session, pid, 600, FixedRng(0.99)) is True
    assert session.outbox[0][2].store.stay_time == 3600
    assert int(_row(conn, pid)["mystery_stay"]) == 3600


def test_handlers_import_in_a_fresh_interpreter() -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, "-c", "from server.modules import mystery; mystery.handlers"],
        cwd=root, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
