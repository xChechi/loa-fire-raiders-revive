"""The crusade 战功 ranking and round statistics (plan B2 Wave 14 B5):
152_2009 and 152_2013."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from server.config import Config
from server.db import connect, create_player
from server.modules import crusade, crusaderank
from server.net.registry import Registry
from server.net.server import Session
from server.settings import Settings

STOCK = Path(".stock")
ROOT = Path(__file__).resolve().parent.parent

R = "2026-12-07"            # the reference round: Mon 07-12 00:00 to Mon 14-12 00:00


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> int:
    """Local unix time of day-month-2026 hour:minute."""
    return int(datetime(2026, month, day, hour, minute).timestamp())


class Clock:
    def __init__(self, t: int) -> None:
        self.t = t

    def __call__(self) -> float:
        return float(self.t)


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


@pytest.fixture
def pid(conn):
    """A level-75 player in no guild (the ranking needs no units)."""
    p = create_player(conn, "stefan", "stefan", guide_id=0)
    conn.execute("UPDATE players SET level = 75, arena_seed = 3 WHERE id = ?", (p,))
    conn.commit()
    return p


@pytest.fixture
def clock():
    return Clock(at(13, 12))        # Sunday of the reference round, state 4 Fight


@pytest.fixture
def hs(reg, settings, conn, cfg, clock):
    return crusaderank.handlers(reg, settings, conn, cfg, clock=clock)


@pytest.fixture
def session(pid):
    s = Session(writer=None, peer="t", bound_port=0)
    s.player_id = pid
    return s


REQ = {(152, 2009): "CrusadeQueryRankReq", (152, 2013): "CrusadeQueryAccountReq"}


def _call(reg, hs, session, key):
    session.reply_status = 0
    return hs[key](session, reg.message_class(REQ[key])())


def guild30(conn, pid, level=30):
    gid = conn.execute("INSERT INTO guilds (owner, name, level, created) VALUES (?, ?, ?, 0)",
                       (pid, f"g{pid}", level)).lastrowid
    conn.execute("UPDATE players SET guild_id = ? WHERE id = ?", (gid, pid))
    conn.commit()
    return gid


def _row(conn, pid):
    return conn.execute("SELECT * FROM crusade WHERE player_id = ?", (pid,)).fetchone()


def _mails(conn, pid, entry=None):
    sql, args = "SELECT * FROM mails WHERE player_id = ?", [pid]
    if entry is not None:
        sql, args = sql + " AND entry = ?", args + [entry]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _dump(conn, table):
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))


def _enemy():
    """A hand-written bot guild snapshot: 6 members x 3 teams (no bots.bot)."""
    ms = [{"rank": 1800 + m, "name": f"bot{m}", "level": 75, "avatar": 1, "avatar_type": 2,
           "teams": [{"team_id": crusade.BOT_TEAM_BASE + t, "road": t, "power": 30000,
                      "units": []}
                     for t in crusade.ROADS]} for m in range(1, crusade.BOT_MEMBERS + 1)]
    return {"id": crusade.ENEMY_GUILD_ID, "name": "bot1", "level": 30, "crystal_level": 10,
            "members": ms}


def _battle(cfg):
    """The crystal broken (1000), road 1 one kill of six (250 + 666 = 916),
    the 上路 goddess not yet activated but the 下路 one activated first."""
    b = crusade.new_battle(cfg, 10)
    b["crystal"].update(hp=0, score=1000)
    b["points"]["1"] = {"beaten": [[1801, crusade.BOT_TEAM_BASE + 1]], "score": 916}
    b["angels"]["3"]["order"] = 1
    return b


def _joined_row(conn, cfg, pid, rnd=R, battle=None, **cols):
    """A crusade row already matched and joined in round `rnd`."""
    conn.execute("INSERT OR IGNORE INTO crusade (player_id) VALUES (?)", (pid,))
    values = {"round": rnd, "matched": 1, "joined": 1, "number": 1, "seed": 7,
              "enemy": json.dumps(_enemy()),
              "battle": json.dumps(battle if battle is not None else _battle(cfg)),
              "exploit": 120, "kills": 1, "last_fight": at(13, 12), **cols}
    conn.execute("UPDATE crusade SET " + ", ".join(f"{k} = ?" for k in values)
                 + " WHERE player_id = ?", (*values.values(), pid))
    conn.commit()
    return _row(conn, pid)


def _account_tuple(a):
    return (a.fight_result, a.crystal_score, a.crystal_score_max,
            a.road_top_score, a.road_top_score_max, a.road_mid_score, a.road_mid_score_max,
            a.road_bot_score, a.road_bot_score_max, a.angel_top_score, a.angel_top_score_max,
            a.angel_mid_score, a.angel_mid_score_max, a.angel_bot_score,
            a.angel_bot_score_max, a.last_fight_time, a.guild_name)


# -- imports ------------------------------------------------------------------


@pytest.mark.parametrize("module", ["server.modules.crusaderank"])
def test_modules_import_in_a_fresh_interpreter(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_imports_no_handler_or_bot_module():
    """Standing rule 14: crusaderank imports crusade and notify, nothing that
    imports it, and never gve, hero, bots or tournament."""
    src = (ROOT / "server/modules/crusaderank.py").read_text(encoding="utf-8")
    imports = [ln for ln in src.splitlines() if ln.startswith(("import ", "from "))]
    joined = "\n".join(imports)
    for name in ("gve", "hero", "bots", "tournament", "login", "sparda", "crusadeworld",
                 "crusadeteam", "crusadefight", "crusadetrain"):
        assert name not in joined, name


# -- the gate -----------------------------------------------------------------


@pytest.mark.parametrize("key", [(152, 2009), (152, 2013)])
def test_gate_refuses_in_the_header_without_load(reg, hs, session, conn, pid, key):
    conn.execute("UPDATE players SET level = 59 WHERE id = ?", (pid,))
    conn.commit()
    guild30(conn, pid)
    _call(reg, hs, session, key)
    assert session.reply_status == crusade.STATUS_PLAYER_LEVEL
    assert _row(conn, pid) is None


def test_gate_without_guild_333569(reg, hs, session, conn, pid):
    _call(reg, hs, session, (152, 2009))
    assert session.reply_status == crusade.STATUS_NO_GUILD


# -- 152_2009 -----------------------------------------------------------------


def test_rank_empty_before_any_exploit(reg, hs, session, conn, pid, clock):
    guild30(conn, pid)
    clock.t = at(10, 10)            # Regist
    res = _call(reg, hs, session, (152, 2009))
    assert session.reply_status == 0
    assert list(res.rankList) == []
    assert (res.my_rank, res.my_rank_value_1, res.my_rank_value_2) == (0, 0, 0)
    assert _row(conn, pid)["round"] == R           # load ran


def test_rank_player_first_with_exploit_and_kills(reg, hs, session, conn, cfg, pid):
    gid = guild30(conn, pid)
    _joined_row(conn, cfg, pid, exploit=136, kills=3)
    res = _call(reg, hs, session, (152, 2009))
    assert session.reply_status == 0
    assert len(res.rankList) == 1
    e = res.rankList[0]
    assert (e.rank, e.guid.H32, e.guid.L32, e.name, e.guild_name) == (
        1, crusade.DISTRICT, pid, "stefan", f"g{gid}")
    assert (e.rank_value_1, e.rank_value_2, e.rank_value_3, e.rank_value_4) == (136, 3, 0, 0)
    assert (res.my_rank, res.my_rank_value_1, res.my_rank_value_2) == (1, 136, 3)
    assert session.outbox == []


def test_rank_joined_without_exploit_is_empty(reg, hs, session, conn, cfg, pid):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, exploit=0, kills=0)
    res = _call(reg, hs, session, (152, 2009))
    assert list(res.rankList) == [] and res.my_rank == 0


def test_rank_in_rest_reads_last(reg, hs, session, conn, cfg, pid, clock):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, exploit=136, kills=3)
    clock.t = at(14, 10)            # Mon 14-12, Rest of round 2026-12-14
    res = _call(reg, hs, session, (152, 2009))
    assert session.reply_status == 0
    row = _row(conn, pid)
    assert (row["round"], row["exploit"]) == ("2026-12-14", 0)
    assert json.loads(row["last"])["round"] == R
    assert [(e.rank, e.rank_value_1, e.rank_value_2) for e in res.rankList] == [(1, 136, 3)]
    assert res.my_rank == 1


def test_rank_in_rest_ignores_a_last_weeks_old(reg, hs, session, conn, cfg, pid, clock):
    """A joined round snapshotted into `last` three weeks later is not last
    week's result: the list is empty."""
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, exploit=136, kills=3)
    clock.t = at(28, 10)            # Mon 28-12, Rest of round 2026-12-28
    res = _call(reg, hs, session, (152, 2009))
    assert session.reply_status == 0
    assert json.loads(_row(conn, pid)["last"])["round"] == R
    assert list(res.rankList) == [] and res.my_rank == 0


def test_rank_in_regist_does_not_read_last(reg, hs, session, conn, cfg, pid, clock):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, exploit=136, kills=3)
    clock.t = at(16, 10)            # Wed 16-12, Regist of round 2026-12-14
    res = _call(reg, hs, session, (152, 2009))
    assert list(res.rankList) == [] and res.my_rank == 0


def test_rank_runs_the_round_settlement(reg, hs, session, conn, cfg, pid, clock):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    clock.t = at(14, 10)
    _call(reg, hs, session, (152, 2009))
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008)]
    assert len(_mails(conn, pid, crusade.MAIL_WIN)) == 1
    assert len(_mails(conn, pid, crusade.MAIL_RANK)) == 1
    assert _row(conn, pid)["settled"] == 0      # the new round's row
    session.outbox.clear()
    _call(reg, hs, session, (152, 2009))
    assert session.outbox == []
    assert len(_mails(conn, pid)) == 2


# -- 152_2013 -----------------------------------------------------------------


def test_account_scores_and_maxima(reg, hs, session, conn, cfg, pid, clock):
    gid = guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    clock.t = at(13, 23, 30)        # End
    res = _call(reg, hs, session, (152, 2013))
    assert session.reply_status == 0
    assert _account_tuple(res.my_account) == (
        True, 1000, 1000, 916, 5500, 0, 5500, 0, 5500,
        0, 500, 0, 1000, 0, 500, at(13, 12), f"g{gid}")
    assert _account_tuple(res.defence_account) == (
        False, 0, 1000, 0, 5500, 0, 5500, 0, 5500,
        0, 500, 0, 1000, 0, 2000, 0, "bot1")


def test_account_zero_points_is_a_loss(reg, hs, session, conn, cfg, pid):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, battle=crusade.new_battle(cfg, 10), exploit=0, last_fight=0)
    res = _call(reg, hs, session, (152, 2013))
    assert session.reply_status == 0
    assert (res.my_account.fight_result, res.defence_account.fight_result) == (False, True)
    assert res.my_account.last_fight_time == 0


@pytest.mark.parametrize("when", [at(10, 10), at(13, 12), at(13, 23, 30)])
def test_account_not_joined_338085(reg, hs, session, conn, pid, clock, when):
    guild30(conn, pid)
    clock.t = when
    _call(reg, hs, session, (152, 2013))
    assert session.reply_status == crusade.STATUS_NOT_JOINED
    assert _row(conn, pid)["round"] == R            # load's writes kept


def test_account_in_rest_reads_last(reg, hs, session, conn, cfg, pid, clock):
    gid = guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    clock.t = at(14, 10)
    res = _call(reg, hs, session, (152, 2013))
    assert session.reply_status == 0
    assert _account_tuple(res.my_account) == (
        True, 1000, 1000, 916, 5500, 0, 5500, 0, 5500,
        0, 500, 0, 1000, 0, 500, at(13, 12), f"g{gid}")
    assert res.defence_account.guild_name == "bot1"
    assert [(s, c) for s, c, _ in session.outbox] == [(5, 2008)]     # it settled too


def test_account_in_rest_with_empty_last_338085(reg, hs, session, conn, pid, clock):
    guild30(conn, pid)
    clock.t = at(8, 10)             # Tue 08-12, Rest, never joined
    _call(reg, hs, session, (152, 2013))
    assert session.reply_status == crusade.STATUS_NOT_JOINED


def test_account_in_rest_with_a_last_weeks_old_338085(reg, hs, session, conn, cfg, pid,
                                                      clock):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    clock.t = at(28, 10)
    _call(reg, hs, session, (152, 2013))
    assert session.reply_status == crusade.STATUS_NOT_JOINED
    assert json.loads(_row(conn, pid)["last"])["round"] == R
    assert len(_mails(conn, pid, crusade.MAIL_WIN)) == 1      # settled, committed


# -- transactions (standing rule 9) -----------------------------------------------


def _boom(*a, **k):
    raise RuntimeError("boom")


def test_failed_rank_after_load_rolls_back(reg, hs, session, conn, cfg, pid, clock,
                                           monkeypatch):
    """load settles and rolls the round, then the view raises: the row, the
    mails and the outbox are as before."""
    guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    before = (_dump(conn, "crusade"), _dump(conn, "mails"), _dump(conn, "players"))
    clock.t = at(14, 10)
    monkeypatch.setattr(crusade, "player_owner", _boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (152, 2009))
    assert (_dump(conn, "crusade"), _dump(conn, "mails"), _dump(conn, "players")) == before
    assert session.outbox == []


def test_failed_account_after_load_rolls_back(reg, hs, session, conn, cfg, pid, clock,
                                              monkeypatch):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid)
    before = (_dump(conn, "crusade"), _dump(conn, "mails"))
    clock.t = at(14, 10)
    monkeypatch.setattr(crusade, "own_guild", _boom)
    with pytest.raises(RuntimeError):
        _call(reg, hs, session, (152, 2013))
    assert (_dump(conn, "crusade"), _dump(conn, "mails")) == before
    assert session.outbox == []


# -- helpers ----------------------------------------------------------------------


def test_previous_round_is_the_monday_before():
    assert crusaderank.previous_round("2026-12-14") == R
    assert crusaderank.previous_round("2027-01-04") == "2026-12-28"


# -- Wave 17 B6a: the bots in the 战功 ranking (O-W17-8) ----------------------------------------


def _bot_battle(cfg, members, crystal_score=0):
    """_battle with the own camp: every bot event applied (none left to
    run), the bot members' 战功 and kills as given."""
    b = _battle(cfg)
    b["own"] = crusade.new_own(cfg, 0)
    b["own"].update(applied=18, defence={"1": [], "2": [], "3": []}, last=at(13, 20),
                    members={str(r): {"exploit": e, "kills": k} for r, e, k in members})
    b["own"]["crystal"].update(hp=0, score=crystal_score)
    return b


def test_rank_list_has_bots_and_player_by_exploit(reg, hs, session, conn, cfg, pid):
    gid = guild30(conn, pid)
    battle = _bot_battle(cfg, [(1801, 500, 2), (1802, 50, 0), (1803, 0, 0), (1804, 120, 0)])
    _joined_row(conn, cfg, pid, battle=battle, exploit=120, kills=1)
    res = _call(reg, hs, session, (152, 2009))
    assert session.reply_status == 0
    got = [(e.rank, e.name, e.guild_name, e.guid.L32, e.rank_value_1, e.rank_value_2)
           for e in res.rankList]
    assert got == [
        (1, "bot1", "bot1", crusade.bots.BOT_OBJ_BASE + 1801, 500, 2),
        (2, "stefan", f"g{gid}", pid, 120, 1),                 # 120 / 1 kill beats 120 / 0
        (3, "bot4", "bot1", crusade.bots.BOT_OBJ_BASE + 1804, 120, 0),
        (4, "bot2", "bot1", crusade.bots.BOT_OBJ_BASE + 1802, 50, 0)]
    assert (res.my_rank, res.my_rank_value_1, res.my_rank_value_2) == (2, 120, 1)
    # without 战功 the player is unlisted, the bots stay
    _joined_row(conn, cfg, pid, battle=battle, exploit=0, kills=0)
    res = _call(reg, hs, session, (152, 2009))
    assert [e.name for e in res.rankList] == ["bot1", "bot4", "bot2"] and res.my_rank == 0


def test_rank_list_in_rest_reads_the_bots_of_last(reg, hs, session, conn, cfg, pid, clock):
    guild30(conn, pid)
    _joined_row(conn, cfg, pid, battle=_bot_battle(cfg, [(1802, 900, 1)]), exploit=120)
    clock.t = at(14, 10)
    res = _call(reg, hs, session, (152, 2009))
    assert [(e.rank, e.name, e.rank_value_1) for e in res.rankList] == [
        (1, "bot2", 900), (2, "stefan", 120)]
    assert res.my_rank == 2


def test_rank_mail_band_from_merged_rank(conn, cfg, pid):
    guild30(conn, pid)
    battle = _bot_battle(cfg, [(1801, 500, 2), (1802, 300, 0)])
    row = _joined_row(conn, cfg, pid, battle=battle, exploit=120, kills=1)
    assert crusade.rank_band(cfg, 3) > 0
    assert crusade.settle(conn, cfg, pid, row, at(14, 0)) == 2
    rank, = _mails(conn, pid, crusade.MAIL_RANK)
    assert rank["body"] == "3"
    assert json.loads(rank["attachments"]) == [[74, 0, crusade.rank_band(cfg, 3)]]


def test_account_defence_side_is_the_bots_attacks(reg, hs, session, conn, cfg, pid, clock):
    guild30(conn, pid)
    battle = _bot_battle(cfg, [(1801, 500, 2)], crystal_score=1000)
    battle["own"]["points"]["2"].update(score=5500, broken=True)
    battle["own"]["angels"]["2"].update(order=1, hp=10, score=40)
    _joined_row(conn, cfg, pid, battle=battle)
    clock.t = at(13, 23, 30)        # End
    res = _call(reg, hs, session, (152, 2013))
    assert session.reply_status == 0
    # the player 1916 against the bots' 6540: a loss
    assert _account_tuple(res.defence_account) == (
        True, 1000, 1000, 0, 5500, 5500, 5500, 0, 5500,
        0, 500, 40, 500, 0, 2000, at(13, 20), "bot1")
    assert res.my_account.fight_result is False
