"""Island war robbing battles (plan B2 Wave 12 B4): 150_2017 challenge,
150_2021 battle, 150_2023 result, 150_2025 give-up and 150_2027 buy."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player, day_key, grant_angel, grant_hero
from server.modules import bots, item, notify, sparda, spardafight
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

ANGELS = (500000, 600000, 700000)
S = "2026-12-07"            # the reference season: Mon 07-12 09:00 to Mon 14-12 09:00


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


NOW = at(8, 10)             # Tue 08-12-2026 10:00, state 2 of season 2026-12-07


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


class FailingConn:
    """A connection whose execute raises on SQL starting with `prefix`."""

    def __init__(self, conn, prefix: str) -> None:
        self._conn, self._prefix = conn, prefix

    def execute(self, sql, *args):
        if sql.lstrip().startswith(self._prefix):
            raise RuntimeError(f"forced: {self._prefix}")
        return self._conn.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._conn, name)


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
def conn(settings):
    c = connect(settings.db_path)
    yield c
    c.close()


def _hero_entries(cfg, n=16):
    return [int(r["entry"]) for r in cfg.stock_heroes()[:n]]


@pytest.fixture
def pid(conn, cfg):
    """A level-75 player with 16 heroes and three angels, in a level-22 guild, VIP 0."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3, vip = 0 WHERE id = ?", (p,))
    for entry in _hero_entries(cfg):
        quality = int(cfg.hero_qualities(entry)[0]["quality"])
        grant_hero(conn, p, entry, quality, star=1, level=75, commit=False)
    for a in ANGELS:
        grant_angel(conn, p, a, level=75, star=1, commit=False)
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, 22, 0)",
                       (p, f"g{p}")).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, p))
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(NOW)


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return spardafight.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


@pytest.fixture(scope="module")
def bot_rows(reg, cfg, tmp_path_factory):
    """One real bot's snapshot unit rows (angel first, with fight bytes), built once."""
    c = connect(tmp_path_factory.mktemp("tpl") / "player.db")
    p = create_player(c, "tpl", "tpl", guide_id=0)
    c.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    entry = _hero_entries(cfg)[0]
    grant_hero(c, p, entry, int(cfg.hero_qualities(entry)[0]["quality"]), star=1, level=75)
    b = bots.bot(reg, cfg, c, p, 1)
    c.close()
    return sparda._unit_rows(b.units)


REQ = {
    (150, 2017): "SpardaMineChallengeReq",
    (150, 2021): "SpardaMineBattleReq",
    (150, 2023): "SpardaMineBattleResultReq",
    (150, 2025): "SpardaGiveupMineBattleReq",
    (150, 2027): "SpardaBuyRobTimesReq",
}


def _call(reg, hs, session, key, **fields):
    session.reply_status = 0
    req = reg.message_class(REQ[key])(**fields)
    return hs[key](session, req)


def _row(conn, pid):
    return conn.execute("SELECT * FROM sparda WHERE player_id = ?", (pid,)).fetchone()


def _ses(conn, pid):
    return json.loads(_row(conn, pid)["session"])


def _snapshot(bot_rows, powers):
    """7 guilds x 6 members; guild 1's members field the real bot's three teams."""
    guilds = []
    for slot in range(1, sparda.BOT_GUILDS + 1):
        members = [{"rank": 100 * slot + m, "name": f"bot{slot}.{m}", "level": 75,
                    "avatar": 1, "avatar_type": 2, "power": list(powers),
                    "teams": [bot_rows] * 3 if slot == 1 else [[], [], []]}
                   for m in range(1, sparda.BOT_MEMBERS + 1)]
        guilds.append({"slot": slot, "id": sparda.BOT_GUILD_BASE + slot,
                       "name": members[0]["name"], "level": 22, "members": members})
    return guilds


def _seed(conn, pid, bot_rows, powers=(1, 1, 1), **cols):
    """A sparda row already rolled for season S (no bots.bot)."""
    conn.execute("INSERT OR IGNORE INTO sparda (player_id) VALUES (?)", (pid,))
    values = {"season": S, "seed": 7, "guilds": json.dumps(_snapshot(bot_rows, powers)),
              "day": day_key(5, NOW), **cols}
    conn.execute("UPDATE sparda SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


def _mine(cfg, row, member=1, level=1, now=NOW, slot=1):
    return sparda.bot_mine(cfg, row, sparda.season(cfg, now), slot, member, level, now)


def _units(cfg, k=0):
    """The 7-int fight line-up [angel, h1..h6] (five heroes, one empty)."""
    heroes = _hero_entries(cfg)
    return [ANGELS[k]] + heroes[k * 5:k * 5 + 5] + [0]


def _gold(conn, pid):
    return int(conn.execute("SELECT gold FROM players WHERE id = ?", (pid,)).fetchone()["gold"])


def _diamond(conn, pid):
    return int(conn.execute("SELECT diamond FROM players WHERE id = ?",
                            (pid,)).fetchone()["diamond"])


def _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(1, 1, 1), **cols):
    """Seed the row and open a session on guild 1 member 1's gold mine."""
    row = _seed(conn, pid, bot_rows, powers, **cols)
    mine = _mine(cfg, row)
    _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 0
    return mine


def _fight(reg, hs, session, cfg, mine, k=0, **fields):
    return _call(reg, hs, session, (150, 2021), mine=mine["id"], units=_units(cfg, k), **fields)


def _result(reg, hs, session, fight_result=1):
    fight = reg.message_class("ClientFightResult")(fight_result=fight_result, score=0)
    return _call(reg, hs, session, (150, 2023), fight=fight)


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.spardafight", "server.__main__"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# -- 150_2017 -------------------------------------------------------------------


def test_challenge_charges_one_and_opens_600s(reg, hs, session, conn, cfg, pid, bot_rows):
    row = _seed(conn, pid, bot_rows, powers=(10, 20, 30))
    mine = _mine(cfg, row)
    res = _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 0
    assert (res.cd, res.army, res.rest_rob_times, res.rest_fight_times) == (NOW + 600, 0, 3, 3)
    assert (res.increased_fight_times, res.increased_cd) == (0, 0)
    assert [t.army for t in res.defender_teams] == [0, 1, 2]
    assert [t.ability for t in res.defender_teams] == [10, 20, 30]
    assert [u.refer for u in res.defender_lives] == [u["entry"] for u in bot_rows]
    assert all(u.hp == u.max_hp > 0 for u in res.defender_lives
               if u.type == bots.UNIT_TYPE_HERO)
    assert res.IsInitialized()
    after = _row(conn, pid)
    assert after["robs_used"] == 1
    ses = json.loads(after["session"])
    assert (ses["mine"], ses["cd"], ses["fights"], ses["army"]) == (mine["id"], NOW + 600, 3, 0)


def test_challenge_same_mine_again_is_free(reg, hs, session, conn, cfg, pid, bot_rows, clock):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    clock.t = NOW + 60
    res = _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 0
    assert (res.cd, res.rest_rob_times, res.rest_fight_times) == (NOW + 600, 3, 3)
    assert _row(conn, pid)["robs_used"] == 1


def test_challenge_other_mine_334118(reg, hs, session, conn, cfg, pid, bot_rows):
    _open(reg, hs, session, conn, cfg, pid, bot_rows)
    other = _mine(cfg, _row(conn, pid), member=2)
    res = _call(reg, hs, session, (150, 2017), mine=other["id"])
    assert session.reply_status == 334118
    assert res.IsInitialized() and len(res.defender_teams) == 0
    assert _row(conn, pid)["robs_used"] == 1


def test_challenge_own_guild_mine_334117(reg, hs, session, conn, cfg, pid, bot_rows):
    _seed(conn, pid, bot_rows)
    own = sparda.open_mine(conn, cfg, pid, 10020, 1, 39000, NOW - 600)
    _call(reg, hs, session, (150, 2017), mine=own)
    assert session.reply_status == 334117
    assert _row(conn, pid)["robs_used"] == 0 and _ses(conn, pid) == {}


def test_challenge_robbed_334114(reg, hs, session, conn, cfg, pid, bot_rows):
    row = _seed(conn, pid, bot_rows)
    mine = _mine(cfg, row)
    _seed(conn, pid, bot_rows, robbed=json.dumps([mine["id"]]))
    _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 334114
    assert _row(conn, pid)["robs_used"] == 0


def test_challenge_vip0_uses_the_floor(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, robs_used=3)
    assert _row(conn, pid)["robs_used"] == 4
    assert _ses(conn, pid)["mine"] == mine["id"]


def test_challenge_out_of_robs_334116(reg, hs, session, conn, cfg, pid, bot_rows):
    row = _seed(conn, pid, bot_rows, robs_used=4)
    _call(reg, hs, session, (150, 2017), mine=_mine(cfg, row)["id"])
    assert session.reply_status == 334116
    assert _ses(conn, pid) == {}


def test_challenge_ended_mine_334112(reg, hs, session, conn, cfg, pid, bot_rows, clock):
    row = _seed(conn, pid, bot_rows)
    mine = _mine(cfg, row)
    clock.t = mine["end"]
    _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 334112
    _call(reg, hs, session, (150, 2017), mine=5)
    assert session.reply_status == 334112
    assert _row(conn, pid)["robs_used"] == 0


def test_challenge_without_guild_333569(reg, hs, session, conn, cfg, pid, bot_rows):
    row = _seed(conn, pid, bot_rows)
    conn.execute("UPDATE players SET guild_id = 0 WHERE id = ?", (pid,))
    conn.commit()
    _call(reg, hs, session, (150, 2017), mine=_mine(cfg, row)["id"])
    assert session.reply_status == 333569


def test_challenge_in_state_3_333852(reg, hs, session, conn, cfg, pid, bot_rows, clock):
    row = _seed(conn, pid, bot_rows)
    clock.t = at(14, 5, 5)
    _call(reg, hs, session, (150, 2017), mine=_mine(cfg, row, now=at(13, 20))["id"])
    assert session.reply_status == 333852


# -- 150_2021 -------------------------------------------------------------------


def _max_hps(units):
    return [int(u.unit.max_hp) for u in units]


def test_battle_stronger_wins_with_routed_defenders(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(1, 1, 1))
    res = _fight(reg, hs, session, cfg, mine)
    assert session.reply_status == 0
    team = sparda.defender_team(reg, _row(conn, pid), 1, 1, 0)
    assert spardafight.ROUT_WIN == 0.1, "run 27a row (c): at 0.3 the client's own fight is lost"
    assert _max_hps(res.defender.units) == [int(h * spardafight.ROUT_WIN)
                                           for h in _max_hps(team)]
    angel = next(u for u in bot_rows if u["type"] == bots.UNIT_TYPE_ANGEL)
    by_pos = {u["position"]: u["entry"] for u in bot_rows if u["type"] == bots.UNIT_TYPE_HERO}
    assert list(res.units) == [angel["entry"]] + [by_pos.get(p, 0) for p in range(1, 7)]
    assert (res.flag, res.defender.fightAbility, res.defender.name) == (0, 1, "bot1.1")
    ses = _ses(conn, pid)
    assert ses["pending"] == {"win": True, "fielded": _units(cfg)}
    assert ses["fights"] == 2, "the fight is spent when 150_2021 decides it"


def test_battle_weaker_loses_with_routed_defenders(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(3_000_000,) * 3)
    res = _fight(reg, hs, session, cfg, mine)
    assert session.reply_status == 0
    team = sparda.defender_team(reg, _row(conn, pid), 1, 1, 0)
    assert _max_hps(res.defender.units) == [int(h * spardafight.ROUT_LOSS)
                                           for h in _max_hps(team)]
    assert _ses(conn, pid)["pending"]["win"] is False


def test_battle_spends_the_fight_at_once(reg, hs, session, conn, cfg, pid, bot_rows):
    """Killing the app between 150_2021 and 150_2023 must not refund the fight (O-W12-8)."""
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(3_000_000,) * 3)
    assert _ses(conn, pid)["fights"] == 3
    _fight(reg, hs, session, cfg, mine)
    assert session.reply_status == 0
    ses = _ses(conn, pid)
    assert (ses["fights"], ses["pending"]["win"]) == (2, False)


def test_second_battle_before_result_refused(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(3_000_000,) * 3)
    _fight(reg, hs, session, cfg, mine)
    before = _ses(conn, pid)
    _fight(reg, hs, session, cfg, mine, k=1)            # a fresh line-up, same open fight
    assert session.reply_status == sparda.STATUS_IN_FIGHT
    assert _ses(conn, pid) == before, "the stored decision is not overwritten"


def test_battle_without_session_334110(reg, hs, session, conn, cfg, pid, bot_rows):
    row = _seed(conn, pid, bot_rows)
    _call(reg, hs, session, (150, 2021), mine=_mine(cfg, row)["id"], units=_units(cfg))
    assert session.reply_status == 334110


def test_battle_after_cd_334110(reg, hs, session, conn, cfg, pid, bot_rows, clock):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    clock.t = NOW + 600
    _fight(reg, hs, session, cfg, mine)
    assert session.reply_status == 334110


def test_battle_without_fights_334119(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    ses = _ses(conn, pid)
    conn.execute("UPDATE sparda SET session = ? WHERE player_id = ?",
                 (json.dumps({**ses, "fights": 0}), pid))
    conn.commit()
    _fight(reg, hs, session, cfg, mine)
    assert session.reply_status == 334119
    assert _ses(conn, pid)["pending"] == {}


def test_battle_with_renter_334113(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    _fight(reg, hs, session, cfg, mine, renter=7)
    assert session.reply_status == 334113


def test_battle_dead_hero_334113(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    ses = _ses(conn, pid)
    conn.execute("UPDATE sparda SET session = ? WHERE player_id = ?",
                 (json.dumps({**ses, "dead_heroes": [_units(cfg)[2]]}), pid))
    conn.commit()
    _fight(reg, hs, session, cfg, mine)
    assert session.reply_status == 334113
    assert _ses(conn, pid)["pending"] == {}


def test_battle_bad_lineups(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    units = _units(cfg)
    cases = [
        ([ANGELS[0]] + [0] * 6, 334113),            # no hero
        (units[:6], 334113),                        # six ints
        (units[:3] + [units[1]] + units[4:], 334113),   # a duplicate
        ([units[0], 999999] + units[2:], 327941),   # an unowned hero
        ([123456] + units[1:], 328457),             # an unowned angel
    ]
    for ints, code in cases:
        _call(reg, hs, session, (150, 2021), mine=mine["id"], units=ints)
        assert session.reply_status == code, ints
    assert _ses(conn, pid)["pending"] == {}


# -- 150_2023 -------------------------------------------------------------------


def test_result_without_pending_334110(reg, hs, session, conn, cfg, pid, bot_rows):
    _open(reg, hs, session, conn, cfg, pid, bot_rows)
    _result(reg, hs, session)
    assert session.reply_status == 334110


def test_result_win_advances_army_and_time(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    _fight(reg, hs, session, cfg, mine)
    res = _result(reg, hs, session)
    assert session.reply_status == 0
    assert (res.fight_result, res.score, res.warn, res.rob_success) == (1, 3, False, False)
    assert len(res.prizes) == 0
    ses = _ses(conn, pid)
    assert (ses["army"], ses["cd"], ses["fights"], ses["pending"]) == (1, NOW + 900, 5, {})
    again = _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert (again.army, again.cd, again.rest_fight_times) == (1, NOW + 900, 5)


def test_result_loss_marks_dead(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(3_000_000,) * 3)
    _fight(reg, hs, session, cfg, mine)
    res = _result(reg, hs, session, fight_result=0)
    assert (res.fight_result, res.score, res.rob_success) == (0, 0, False)
    ses = _ses(conn, pid)
    units = _units(cfg)
    assert (ses["army"], ses["fights"], ses["cd"]) == (0, 2, NOW + 600)
    assert ses["dead_heroes"] == units[1:6] and ses["dead_angels"] == [units[0]]


def test_result_after_cd_still_applies_pending(reg, hs, session, conn, cfg, pid, bot_rows,
                                               clock):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    clock.t = NOW + 590
    _fight(reg, hs, session, cfg, mine)
    clock.t = NOW + 700                     # past cd: the load keeps a pending session
    res = _result(reg, hs, session)
    assert session.reply_status == 0 and res.fight_result == 1
    ses = _ses(conn, pid)
    assert (ses["army"], ses["cd"], ses["pending"]) == (1, NOW + 900, {})


def test_result_after_cd_within_grace_still_applies(reg, hs, session, conn, cfg, pid, bot_rows,
                                                    clock):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    clock.t = NOW + 590
    _fight(reg, hs, session, cfg, mine)
    clock.t = NOW + 600 + sparda.PENDING_GRACE - 1      # the last second of the grace
    res = _result(reg, hs, session)
    assert session.reply_status == 0 and res.fight_result == 1
    ses = _ses(conn, pid)
    assert (ses["army"], ses["cd"], ses["fights"], ses["pending"]) == (1, NOW + 900, 5, {})


def test_result_after_grace_is_dropped_and_other_mines_open(reg, hs, session, conn, cfg, pid,
                                                            bot_rows, clock):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    _fight(reg, hs, session, cfg, mine)
    clock.t = NOW + 600 + sparda.PENDING_GRACE
    _result(reg, hs, session)
    assert session.reply_status == 334110 and _ses(conn, pid) == {}
    other = _mine(cfg, _row(conn, pid), member=2, now=clock.t)
    _call(reg, hs, session, (150, 2017), mine=other["id"])
    assert session.reply_status == 0 and _ses(conn, pid)["mine"] == other["id"]


def test_three_wins_rob_success_pays_loot_and_marks_robbed(reg, hs, session, conn, cfg, pid,
                                                           bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    prizes, exploit = sparda.loot(cfg, mine)
    assert prizes[0][0] == item.CATEGORY_GOLD
    gold = _gold(conn, pid)
    for k in range(3):
        _fight(reg, hs, session, cfg, mine, k=k)
        res = _result(reg, hs, session)
        assert session.reply_status == 0
    assert res.rob_success is True
    assert exploit > 0
    assert [(p.category, p.refer, p.amount) for p in res.prizes] == [tuple(prizes[0]),
                                                                     (60, 0, exploit)]
    assert _gold(conn, pid) == gold + prizes[0][2]
    row = _row(conn, pid)
    assert (row["exploit"], row["merit_today"]) == (0, exploit)
    nob = conn.execute("SELECT nobility_level, nobility_exp FROM players WHERE id = ?",
                       (pid,)).fetchone()
    assert (nob["nobility_level"], nob["nobility_exp"]) == (0, exploit)
    assert json.loads(row["robbed"]) == [mine["id"]]
    assert json.loads(row["session"]) == {}
    pushes = [(s, c) for s, c, _m in session.outbox]
    assert (5, 2008) in pushes
    nobility_flags = notify.flags_for(["nobility_level", "nobility_exp"])
    assert any(m.flags == nobility_flags and list(m.data) == [0.0, float(exploit)]
               for s, c, m in session.outbox if (s, c) == (5, 2008))
    _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 334114


def test_rob_overflow_mail_queues_mail_arrived(reg, hs, session, conn, cfg, pid, bot_rows,
                                               monkeypatch):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    real = item.grant_prizes

    def overflowing(*a, **k):
        out = real(*a, **k)
        out["mails"] = [123]
        return out

    monkeypatch.setattr(item, "grant_prizes", overflowing)
    for k in range(3):
        _fight(reg, hs, session, cfg, mine, k=k)
        session.outbox.clear()
        _result(reg, hs, session)
    idents = [m.ident for s, c, m in session.outbox if (s, c) == (5, 2008)]
    assert 7 in idents                      # notify.IDENT_MAIL


def test_result_ignores_client_fight_result(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows, powers=(3_000_000,) * 3)
    _fight(reg, hs, session, cfg, mine)
    res = _result(reg, hs, session, fight_result=1)     # the client claims a win
    assert res.fight_result == 0 and _ses(conn, pid)["army"] == 0


def test_result_upload_is_false(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    _fight(reg, hs, session, cfg, mine)
    res = _result(reg, hs, session)
    assert res.HasField("fight")
    assert (res.fight.upload, res.fight.reporter_id, res.fight.fight_result, res.fight.score,
            res.fight.check_status, res.fight.warn) == (False, 0, 1, 3, 0, False)
    # GuildBattleResResult reads fight.stats[2].stats (BattleAutoResult.lua:110)
    assert len(res.fight.stats) == 2
    assert {s.entry for s in res.fight.stats[1].stats} == {u["entry"] for u in bot_rows}
    assert all(s.died for s in res.fight.stats[1].stats)
    assert res.IsInitialized()


def test_auto_path_same_decision(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    res = _fight(reg, hs, session, cfg, mine, auto=True)
    assert session.reply_status == 0 and len(res.units) == 7
    out = _result(reg, hs, session, fight_result=0)     # the auto client always sends 0
    assert (out.fight_result, out.score) == (1, 3)
    assert _ses(conn, pid)["army"] == 1


# -- 150_2025 -------------------------------------------------------------------


def test_giveup_closes_without_refund(reg, hs, session, conn, cfg, pid, bot_rows):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    res = _call(reg, hs, session, (150, 2025))
    assert session.reply_status == 0 and res.IsInitialized()
    row = _row(conn, pid)
    assert json.loads(row["session"]) == {} and row["robs_used"] == 1
    again = _call(reg, hs, session, (150, 2017), mine=mine["id"])
    assert session.reply_status == 0 and again.rest_rob_times == 2
    _call(reg, hs, session, (150, 2025))
    _call(reg, hs, session, (150, 2025))
    assert session.reply_status == 0


# -- 150_2027 -------------------------------------------------------------------


def _give_diamonds(conn, pid, n):
    conn.execute("UPDATE players SET diamond = ? WHERE id = ?", (n, pid))
    conn.commit()


def test_buy_charges_200_then_400(reg, hs, session, conn, cfg, pid, bot_rows):
    _seed(conn, pid, bot_rows)
    _give_diamonds(conn, pid, 5000)
    costs = []
    for _ in range(3):
        before = _diamond(conn, pid)
        res = _call(reg, hs, session, (150, 2027))
        assert session.reply_status == 0
        costs.append((before - _diamond(conn, pid), res.buy_rob_cost))
    # Run 31 finding 1: at the limit the alert read "Spend 0 Diamonds ... 3/3";
    # the third buy now answers the price just paid (O-W17-12).
    assert costs == [(200, 400), (400, 400), (400, 400)]
    assert _row(conn, pid)["robs_bought"] == 3
    pushes = [m for s, c, m in session.outbox if (s, c) == (5, 2008)]
    assert pushes, "the diamond balance is pushed"
    _call(reg, hs, session, (150, 2027))
    assert session.reply_status == 334101
    assert _diamond(conn, pid) == 5000 - 1000


def test_buy_past_limit_334101(reg, hs, session, conn, cfg, pid, bot_rows):
    conn.execute("UPDATE players SET vip = 6 WHERE id = ?", (pid,))
    _seed(conn, pid, bot_rows, robs_bought=4)
    _give_diamonds(conn, pid, 5000)
    _call(reg, hs, session, (150, 2027))
    assert session.reply_status == 334101
    assert _diamond(conn, pid) == 5000


def test_buy_vip0_fourth_buy_334101(reg, hs, session, conn, cfg, pid, bot_rows):
    _seed(conn, pid, bot_rows, robs_bought=3)
    _give_diamonds(conn, pid, 5000)
    _call(reg, hs, session, (150, 2027))
    assert session.reply_status == 334101
    assert _row(conn, pid)["robs_bought"] == 3


def test_buy_short_327938(reg, hs, session, conn, cfg, pid, bot_rows):
    _seed(conn, pid, bot_rows)
    _give_diamonds(conn, pid, 199)
    _call(reg, hs, session, (150, 2027))
    assert session.reply_status == 327938
    assert (_diamond(conn, pid), _row(conn, pid)["robs_bought"]) == (199, 0)


def test_bought_attempt_lets_the_challenge_through(reg, hs, session, conn, cfg, pid, bot_rows):
    row = _seed(conn, pid, bot_rows, robs_used=4)
    _give_diamonds(conn, pid, 200)
    _call(reg, hs, session, (150, 2027))
    res = _call(reg, hs, session, (150, 2017), mine=_mine(cfg, row)["id"])
    assert session.reply_status == 0 and res.rest_rob_times == 0


# -- transactions (standing rule 9) -----------------------------------------------


def test_failed_battle_rolls_back(reg, settings, hs, session, conn, cfg, pid, bot_rows, clock):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    before = dict(_row(conn, pid))
    bad = spardafight.handlers(reg, settings, FailingConn(conn, "UPDATE sparda SET session"),
                               cfg, clock=clock)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="forced"):
        _fight(reg, bad, session, cfg, mine)
    assert dict(_row(conn, pid)) == before
    assert session.outbox == [("sentinel",)]


def test_failed_rob_payout_rolls_back(reg, hs, session, conn, cfg, pid, bot_rows, monkeypatch):
    mine = _open(reg, hs, session, conn, cfg, pid, bot_rows)
    for k in range(2):
        _fight(reg, hs, session, cfg, mine, k=k)
        _result(reg, hs, session)
    _fight(reg, hs, session, cfg, mine, k=2)
    before, gold = dict(_row(conn, pid)), _gold(conn, pid)

    def boom(*a, **k):
        raise RuntimeError("payout down")

    monkeypatch.setattr(item, "grant_prizes", boom)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="payout down"):
        _result(reg, hs, session)
    assert dict(_row(conn, pid)) == before and _gold(conn, pid) == gold
    assert session.outbox == [("sentinel",)]


def test_failed_buy_rolls_back(reg, settings, session, conn, cfg, pid, bot_rows, clock):
    _seed(conn, pid, bot_rows)
    _give_diamonds(conn, pid, 5000)
    before = dict(_row(conn, pid))
    bad = spardafight.handlers(reg, settings, FailingConn(conn, "UPDATE sparda SET robs_bought"),
                               cfg, clock=clock)
    session.outbox[:] = [("sentinel",)]
    with pytest.raises(RuntimeError, match="forced"):
        _call(reg, bad, session, (150, 2027))
    assert _diamond(conn, pid) == 5000 and dict(_row(conn, pid)) == before
    assert session.outbox == [("sentinel",)]
