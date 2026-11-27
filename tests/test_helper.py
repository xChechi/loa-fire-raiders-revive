"""The assistant (小助手): 5_2769 query, 5_2771 save, 5_2773 exec, 5_2775 log.

T0 is Wednesday 25-11-2026 10:00 local: today's demon is chapter 8030000
(stage 8030100 is difficulty 1), and the angel tower day (05:00) has begun.
"""

import json
import logging
import random
from datetime import date, datetime
from pathlib import Path

import pytest

from server import db
from server.config import Config
from server.db import connect, create_player
from server.modules import angeltrial, goldtrial, helper
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
T0 = datetime(2026, 11, 25, 10, 0).timestamp()
ALL_TYPES = [10090, 10070, 10091, 50000, 10092]


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(STOCK)


@pytest.fixture(scope="module")
def cfg() -> Config:
    c = Config.load(STOCK)
    yield c
    c.close()


def _settings(path) -> Settings:
    return Settings(
        stock_dir=STOCK, db_path=path, host="127.0.0.1",
        bind="127.0.0.1", port=0, username="stefan", guide_id=0,
    )


def _world(tmp_path, cfg, reg, level=65, diamond=0, vip=0, name="player.db"):
    settings = _settings(tmp_path / name)
    conn = connect(settings.db_path)
    pid = create_player(conn, "stefan", "stefan", guide_id=0, gold=1000,
                        diamond=diamond, energy=100, max_energy=100)
    conn.execute("UPDATE players SET level = ?, vip = ?, energy_at = ? WHERE id = ?",
                 (level, vip, int(T0), pid))
    conn.commit()
    clock = {"now": T0}
    handlers = helper.handlers(
        reg, settings, conn, cfg, clock=lambda: clock["now"], rng=random.Random(7)
    )
    session = Session(writer=None, peer="t", bound_port=0)
    session.player_id = pid
    return conn, pid, handlers, session, clock


def _query(reg, handlers, session, types=ALL_TYPES):
    res = handlers[(5, 2769)](session, reg.message_class("HelperQueryReq")(types=types))
    res.SerializeToString()
    return res


def _save(reg, handlers, session, configs: dict):
    req = reg.message_class("HelperSaveConfigReq")()
    for type_, data in configs.items():
        req.configs.add(type=type_).data.extend(data)
    res = handlers[(5, 2771)](session, req)
    res.SerializeToString()
    return res


def _exec(reg, handlers, session, types):
    res = handlers[(5, 2773)](session, reg.message_class("HelperExecReq")(types=types))
    res.SerializeToString()
    return res


def _logs(reg, handlers, session):
    res = handlers[(5, 2775)](session, reg.message_class("HelperLogReq")())
    res.SerializeToString()
    return res


def _reals(res) -> dict:
    return {int(r.type): [float(v) for v in r.data] for r in res.reals}


def _player(conn, pid):
    return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()


def _log_rows(conn, pid):
    return list(conn.execute("SELECT * FROM helper_logs WHERE player_id = ? ORDER BY id", (pid,)))


def test_query_below_65_refused(reg, cfg, tmp_path, caplog):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, level=64)
    with caplog.at_level(logging.WARNING, logger="loa.helper"):
        res = _query(reg, handlers, session)
        _exec(reg, handlers, session, ALL_TYPES)
    # No status on HelperQueryRes: every real carries 327957 in data[0], at
    # its full length (AssistantData:ctor reads each one by position).
    reals = _reals(res)
    assert sorted(reals) == sorted(ALL_TYPES)
    for type_, data in reals.items():
        assert data[0] == 327957
        assert len(data) == helper.REAL_LENGTH[type_]
    assert "327957" in caplog.text
    assert _log_rows(conn, pid) == []


def test_save_then_query_round_trips(reg, cfg, tmp_path):
    _conn, _pid, handlers, session, _clock = _world(tmp_path, cfg, reg)
    # Before any save every type answers an all-zero config of its length.
    fresh = {int(c.type): list(c.data) for c in _query(reg, handlers, session).configs}
    assert fresh[10091] == [0.0] * 9 and fresh[10092] == [0.0] * 7
    _save(reg, handlers, session, {
        10090: [3, 1, 1, 0, 2], 50000: [5000000, 2, 0, 1], 10092: [8010100] + [0] * 6,
    })
    configs = {int(c.type): list(c.data) for c in _query(reg, handlers, session).configs}
    assert configs[10090] == [3.0, 1.0, 1.0, 0.0, 2.0]
    assert configs[50000] == [5000000.0, 2.0, 0.0, 1.0]
    assert configs[10092] == [8010100.0] + [0.0] * 6
    assert configs[10070] == [0.0, 0.0, 0.0]


def test_exec_gold_trial_pays_like_a_manual_run(reg, cfg, tmp_path):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg)
    conn.execute("UPDATE players SET gold_trails_top = 100000 WHERE id = ?", (pid,))
    conn.commit()
    reals = _reals(_query(reg, handlers, session, [10070]))
    assert reals[10070][:4] == [0, 90000, 2, 0.9]

    # The same two runs by hand, at 90 % of the best damage, then the ladder.
    manual = _settings(tmp_path / "manual.db")
    mconn = connect(manual.db_path)
    mpid = create_player(mconn, "stefan", "stefan", guide_id=0, gold=1000)
    mconn.execute("UPDATE players SET level = 65, gold_trails_top = 100000 WHERE id = ?",
                  (mpid,))
    mconn.commit()
    gold_h = goldtrial.handlers(reg, manual, mconn, cfg, clock=lambda: date(2026, 11, 25))
    msession = Session(writer=None, peer="m", bound_port=0)
    msession.player_id = mpid
    for _ in range(2):
        gold_h[(5, 2215)](msession, reg.message_class("GoldTrailsResultReq")(damage=90000))
    gold_h[(5, 2217)](msession, reg.message_class("GoldTrailsPrizeReq")(get_all=True))

    _exec(reg, handlers, session, [10070])
    mine, theirs = _player(conn, pid), _player(mconn, mpid)
    assert int(mine["gold"]) == int(theirs["gold"]) > 1000
    assert int(mine["gold_trails_times"]) == 2
    assert int(mine["gold_trails_prize"]) == int(theirs["gold_trails_prize"]) != 0
    [row] = _log_rows(conn, pid)
    assert json.loads(row["data"]) == [0, 2, 180000]
    assert json.loads(row["prizes"]) == [[1, 0, int(mine["gold"]) - 1000]]
    # No run left: the next exec runs nothing (the client's condition 2).
    _exec(reg, handlers, session, [10070])
    assert int(_player(conn, pid)["gold"]) == int(mine["gold"])
    assert len(_log_rows(conn, pid)) == 1


def test_exec_skips_unbeaten_content_with_condition1(reg, cfg, tmp_path, caplog):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, diamond=5000, vip=10)
    reals = _reals(_query(reg, handlers, session))
    # The values that make the client log condition 1 itself
    # (AssistantData.lua:999-1115): no angel history, no gold damage, no hero
    # stage, no cleared ruins chapter, no demon stage passed.
    assert reals[10090][2] == 0
    assert reals[10070][1] == 0
    assert reals[10091][10:] == [0] * 9
    assert reals[50000][1] == 0
    assert reals[10092][1:8] == [0] * 7
    before = _player(conn, pid)
    with caplog.at_level(logging.WARNING, logger="loa.helper"):
        _exec(reg, handlers, session, ALL_TYPES)
    after = _player(conn, pid)
    assert (after["gold"], after["diamond"], after["energy"]) == (
        before["gold"], before["diamond"], before["energy"])
    assert _log_rows(conn, pid) == []
    assert caplog.text.count("condition 1") == 5


@pytest.mark.parametrize("cleared, price", [(4, 200), (12, 600)])
def test_exec_charges_angel_climb_tiers(reg, cfg, tmp_path, cleared, price):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, diamond=1000)
    angeltrial.load_state(conn, cfg, pid, T0)
    conn.execute("UPDATE angeltrials SET crash_level = ? WHERE player_id = ?", (cleared, pid))
    conn.commit()
    real = _reals(_query(reg, handlers, session, [10090]))[10090]
    # Floor 1, history = cleared + 1, VIP 0 reaches 0 % of it for free.
    assert real[:6] == [0, 1, cleared + 1, 0, 0, price]
    _save(reg, handlers, session, {10090: [1, 1, 0, 0, 0]})
    _exec(reg, handlers, session, [10090])
    state = angeltrial.load_state(conn, cfg, pid, T0)
    assert state["level"] == cleared + 1
    [row] = _log_rows(conn, pid)
    data, prizes = json.loads(row["data"]), json.loads(row["prizes"])
    assert data[:4] == [0, 1, cleared + 1, state["points"]]
    paid_back = sum(a for c, _r, a in prizes if c == 9)
    assert int(_player(conn, pid)["diamond"]) == 1000 - price + paid_back


def test_angel_climb_buys_buffs_and_extra_treasure_opens(reg, cfg, tmp_path):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, diamond=2000)
    angeltrial.load_state(conn, cfg, pid, T0)
    conn.execute("UPDATE angeltrials SET crash_level = 12 WHERE player_id = ?", (pid,))
    conn.commit()
    _save(reg, handlers, session, {10090: [1, 1, 1, 1, 1]})
    _exec(reg, handlers, session, [10090])
    state = angeltrial.load_state(conn, cfg, pid, T0)
    [row] = _log_rows(conn, pid)
    data, prizes = json.loads(row["data"]), json.loads(row["prizes"])
    buffs = {int(b["id"]): b for b in cfg.angeltrials_buffs()}
    # Floors 1-12 hold treasures on 4, 8 and 10; every buff kept is attack or
    # defence and the log adds up their values.
    assert data[7:] == [3, 1]
    assert data[4] == len(state["buffs"])
    assert all(int(buffs[b]["effect"]) in (2, 3, 4) for b in state["buffs"])
    assert data[5] == pytest.approx(sum(
        float(buffs[b]["effect_value"]) for b in state["buffs"] if int(buffs[b]["effect"]) == 2))
    paid_back = sum(a for c, _r, a in prizes if c == 9)
    # 600 for the climb, then one extra open (100) on each of three treasures.
    assert int(_player(conn, pid)["diamond"]) == 2000 - 600 - 3 * 100 + paid_back


def test_angel_climb_short_of_diamonds_logs_no_extra_opens(reg, cfg, tmp_path):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, diamond=600)
    angeltrial.load_state(conn, cfg, pid, T0)
    conn.execute("UPDATE angeltrials SET crash_level = 12 WHERE player_id = ?", (pid,))
    conn.commit()
    _save(reg, handlers, session, {10090: [1, 1, 0, 0, 1]})
    _exec(reg, handlers, session, [10090])
    [row] = _log_rows(conn, pid)
    data, prizes = json.loads(row["data"]), json.loads(row["prizes"])
    # The climb takes all 600; the three treasures give their free prize but
    # no extra open is paid (8_2523 answers unchanged).
    assert data[7:] == [3, 0]
    paid_back = sum(a for c, _r, a in prizes if c == 9)
    assert paid_back < 100
    assert int(_player(conn, pid)["diamond"]) == paid_back


def test_angel_nothing_to_climb_logs_338122(reg, cfg, tmp_path):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, diamond=1000)
    angeltrial.load_state(conn, cfg, pid, T0)
    conn.execute("UPDATE angeltrials SET crash_level = 10 WHERE player_id = ?", (pid,))
    conn.commit()
    # Without level_max the target is the VIP share (0 % at VIP 0).
    _save(reg, handlers, session, {10090: [1, 0, 0, 0, 0]})
    _exec(reg, handlers, session, [10090])
    [row] = _log_rows(conn, pid)
    assert json.loads(row["data"])[0] == 338122
    assert int(_player(conn, pid)["diamond"]) == 1000
    assert angeltrial.load_state(conn, cfg, pid, T0)["opened"] == 0


def _clear(conn, pid, entry, star=3):
    conn.execute(
        "INSERT INTO hero_trial_clears (player_id, entry, star, count) VALUES (?, ?, ?, 1)",
        (pid, entry, star),
    )
    conn.commit()


def test_query_hero_trials_reports_the_best_cleared_stage(reg, cfg, tmp_path):
    """max_level of each slot (days 1..6, Sunday vocation 1..3) is the
    highest herotrials_stage_info entry won of that weekday and vocation
    (HeroTryPanel.lua:315-326, AssistantData.lua:1156-1173)."""
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg)
    for entry in (1000, 1200, 2200, 1020, 1220):
        _clear(conn, pid, entry)
    real = _reals(_query(reg, handlers, session, [10091]))[10091]
    assert real[:10] == [0] + [3] * 9                    # no run used yet
    assert real[10:] == [1000, 0, 2200, 0, 0, 0, 1020, 0, 1220]


def test_exec_hero_trials_repeats_a_cleared_stage(reg, cfg, tmp_path, caplog):
    """T0 is Wednesday: slot 3 (vocation 3). The run is 5_2333 + 5_2335 at
    the stage's best star, paid like a manual win, one helper_logs row with
    the runs and the stage (HeroTryDataCell.lua). The 60 s cooldown of
    herotrial (O-W3-1) stops the run after one win; a run inside it is
    logged with 333314."""
    from server.modules import herotrial

    conn, pid, handlers, session, clock = _world(tmp_path, cfg, reg)
    _clear(conn, pid, 1200, star=2)
    _exec(reg, handlers, session, [10091])
    after = _player(conn, pid)
    assert (after["herotrials_ss"], after["herotrials_ss_cd"]) == (1, int(T0) + 60)
    assert (after["herotrials_zs"], after["herotrials_fs"]) == (0, 0)
    [row] = _log_rows(conn, pid)
    data = json.loads(row["data"])
    assert len(data) == helper.REAL_LENGTH[10091]
    assert data == [0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1200, 0, 0, 0, 0, 0, 0]
    prizes = json.loads(row["prizes"])
    assert prizes
    owned = {int(r["entry"]): int(r["amount"]) for r in db.items_of(conn, pid)}
    for category, refer, amount in prizes:
        assert category == 20 and owned.get(refer, 0) >= amount
    assert herotrial.cleared(conn, pid) == {1200: 2}
    # Inside the cooldown: refused by 5_2333, logged with its code.
    with caplog.at_level(logging.WARNING, logger="loa.helper"):
        _exec(reg, handlers, session, [10091])
    assert json.loads(_log_rows(conn, pid)[-1]["data"])[0] == 333314
    assert int(_player(conn, pid)["herotrials_ss"]) == 1
    # After it: the next runs, then the runs run out (the client's condition 2).
    clock["now"] = T0 + 60
    _exec(reg, handlers, session, [10091])
    clock["now"] = T0 + 120
    _exec(reg, handlers, session, [10091])
    assert int(_player(conn, pid)["herotrials_ss"]) == 3
    assert len(_log_rows(conn, pid)) == 4
    clock["now"] = T0 + 180
    _exec(reg, handlers, session, [10091])
    assert len(_log_rows(conn, pid)) == 4


def test_exec_hero_trials_skips_an_unbeaten_stage(reg, cfg, tmp_path, caplog):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg)
    _clear(conn, pid, 1000)                         # Monday's, not today's
    with caplog.at_level(logging.WARNING, logger="loa.helper"):
        _exec(reg, handlers, session, [10091])
        _save(reg, handlers, session, {10091: [0, 0, 2200, 0, 0, 0, 0, 0, 0]})
        _clear(conn, pid, 1200)
        _exec(reg, handlers, session, [10091])      # configured 2200: not won
    assert "condition 1" in caplog.text
    assert _log_rows(conn, pid) == []
    assert int(_player(conn, pid)["herotrials_ss"]) == 0


def test_exec_divine_ruins_sweeps_a_cleared_chapter(reg, cfg, tmp_path):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg, vip=10)
    db.upsert_level(conn, pid, 5000900, star=1, count_delta=1)
    # godtower refreshes energy on the wall clock: park the regeneration.
    conn.execute("UPDATE players SET energy_at = ? WHERE id = ?", (int(T0) + 10**8, pid))
    conn.commit()
    assert _reals(_query(reg, handlers, session, [50000]))[50000] == [0, 5000000, 0, 0]
    _save(reg, handlers, session, {50000: [5000000, 1, 0, 0]})
    _exec(reg, handlers, session, [50000])
    row = _player(conn, pid)
    assert int(row["god_clean_used"]) == 1
    assert int(row["energy"]) == 100 - 60
    [log_row] = _log_rows(conn, pid)
    assert json.loads(log_row["data"]) == [0, 1, 5000000]
    assert json.loads(log_row["prizes"])


def test_exec_demon_onslaught_repeats_the_passed_stage(reg, cfg, tmp_path):
    conn, pid, handlers, session, _clock = _world(tmp_path, cfg, reg)
    db.upsert_level(conn, pid, 8030100, star=1, count_delta=1)
    real = _reals(_query(reg, handlers, session, [10092]))[10092]
    assert real[3] == 8030100 and real[8] == 2      # Wednesday = day 3
    _exec(reg, handlers, session, [10092])
    assert int(_player(conn, pid)["mojun_times"]) == 2
    [row] = _log_rows(conn, pid)
    assert json.loads(row["data"]) == [0, 2, 8030100]


def test_log_newest_first(reg, cfg, tmp_path):
    conn, pid, handlers, session, clock = _world(tmp_path, cfg, reg)
    conn.execute("UPDATE players SET gold_trails_top = 100000 WHERE id = ?", (pid,))
    conn.commit()
    angeltrial.load_state(conn, cfg, pid, T0)
    conn.execute("UPDATE angeltrials SET crash_level = 10 WHERE player_id = ?", (pid,))
    conn.commit()
    _exec(reg, handlers, session, [10070])
    clock["now"] = T0 + 60
    _exec(reg, handlers, session, [10090])
    logs = _logs(reg, handlers, session).logs
    assert [int(e.type) for e in logs] == [10090, 10070]
    assert [int(e.date) for e in logs] == [int(T0) + 60, int(T0)]
    assert [int(p.category) for p in logs[1].prizes] == [1]
