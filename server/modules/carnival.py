"""The Launch Carnival (开服狂欢, function 10610): 5_2581 OpenActivityQueryReq
and 5_2583 OpenActivityEventReq (plan B2 Wave 8 B1, O-W8-1..3).

Client side (paths under .stock/assets/scripts/app/game/):

- The city button shows while `player.open_day <= player.delay_day + 7`
  (view/ui/mainUI/GameActivityBtnPanel.lua:482; delay_day is
  ClientPlayer.open_activity_delay_day, model/roleData/ClientPlayer.lua:
  431-432). player.build_query_myself_res sends both. A tap sends `5_2581 {}`
  (type/FunctionType.lua:1594-1595); the 5_2582 listener opens
  UI_SEVEN_ACTIVITY with the answer (:977-980).
- SevenActivityMain reads `open_day`, `events`, `end_time`
  (view/ui/sevenActivity/SevenActivityMain.lua:33-35), lists the
  open_activity rows of days 1-7 by `sort` and their open_activity_event rows
  by activity_id (:42-56), matches each to events[] by event_id and copies
  `progress` and `status` (:239-250), and opens on day `open_day` (:146).
  Red points only for days <= open_day (:313-340). A day tab beyond
  open_day floats z00412, except day 7, which opens the hero preview
  (SevenActivityTopNode.lua:64-71).
- Status 0 not done, 1 done, 2 claimed (SevenActivityManager.lua). The list
  cell prints `progress / num` while progress <= num, except kind 8
  (SevenActivityListCell.lua:38-57); run 23a saw a done task sent with
  progress 0 read "0/1", so a done task carries progress >= num here.
- The claim is `{event_id = entry, arg = arg}` (SevenActivityMain.lua:
  294-297); all three callers pass one argument (SevenActivityListCell via
  SevenActivityListNode.lua:123, SevenActivityBearNode.lua:122,
  SevenActivityHeroNode.lua:121), so `arg0` never arrives and is not read.
  Run 23a decoded `{'event_id': 10100}` and `{'event_id': 10300}`.
- The 5_2584 listener marks the task claimed and the panel pops the row's own
  `drop` (SevenActivityListNode.lua:128-138, SevenActivityBearNode.lua:
  169-187); only the day-7 hero node shows the answer's prizes
  (SevenActivityHeroNode.lua:147-158). Every one of the 88 drops is a single
  probability-1 group with one row (checked 02-12-2026), so the rolled drop
  is exactly what the popup shows.
- Kind 1 (half-price, SevenActivityBearNode.lua:109-199): price `arg0`,
  `arg1` struck out, button live only at status 1, `num` 0 = one purchase
  (leftNum = 1, :143-146); the client's diamond check compares with `arg2`,
  0 on all seven rows (:119), so this server is the only real check.
  Kind 2 (day-7 hero, SevenActivityHeroNode.lua:100-121): live at status 1,
  a click sends the claim whatever the status (z00421 only at status 2);
  the Lua reads only arg0, the hero shown.
- The "Go" button opens `where` (SevenActivityListCell.lua:97-101,
  SevenActivityListNode.lua:100-121), all client-side: 10230 campaign,
  10320 elite, 10040 training, 10290 hero list, 10080 arena, 10300 angels,
  10090 goddess trial, 10340 energy, 10350 mystery merchant (z00422 when
  absent), 10170 runes.

Kinds (O-W8-2, open_activity_event full scan): 4 daily login, 5 stage
cleared (arg1 the stage entry), 6 heroes at level >= arg0, star >= arg1,
quality >= arg2 (the stock rows keep the quality in arg2: 50100 "拥有5名蓝色
+1品质英雄" is num 5, arg2 31; arg3 is 0 on every row), 7 angels at star >=
arg1, 8 arena best rank <= num, 9 goddess-trial highest floor, 10 energy
buys, 11 diamond buys in the mystery merchant, 12 runes at level >= arg0,
13 arena line-up power, 14 player level, 1 half-price buy, 2 the day-7 hero.

Refusals go in the header (session.reply_status; neither Res has a status):
327974 活动尚未开启或已结束 (not started, over, or a day beyond open_day),
332802 活动任务未完成, 332803 活动任务奖励已经发放, 327938 钻石不足,
327681 系统内部错误 (an event id the table does not hold).

Red point (plan B2 Wave 10 B5, O-W10-9): `slot` is notifyAry slot 14 七日活动
(view/ui/mainUI/GameToolsBtnPanel.lua:53), which drives
updateBtnState(Seven_Activity, v > 0) (:822-823); memory's 5_2039 answer
carries it. The window clears the city dot itself when it holds no claimable
row (SevenActivityMain.lua:344-348).

No ident-18 progress push: the client sends no 5_2039 while the carnival window
is open, so a push on it never reaches the window (docs/dev-loop.md run 25a,
row (e)).

Imports: player imports this module inside build_query_myself_res, and this
module imports bots and team only inside the kind-13 branch, because bots ->
signet -> player and team -> level -> player would be cycles at module level.
memory imports this module at module level.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Callable

from server import db
from server.config import Config
from server.modules import drops, hero, item, mail, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.carnival")

STATUS_BAD_EVENT = 327681       # language.db 系统内部错误
STATUS_NO_DIAMOND = 327938      # language.db 钻石不足
STATUS_CLOSED = 327974          # language.db 活动尚未开启或已结束
STATUS_NOT_DONE = 332802        # language.db 活动任务未完成
STATUS_CLAIMED = 332803         # language.db 活动任务奖励已经发放

UNDONE, DONE, CLAIMED = 0, 1, 2     # SevenActivityManager.lua

DAY_HOUR = 5                    # the 05:00 day of every daily key in Wave 8
CARNIVAL_DAYS = 7               # GameActivityBtnPanel.lua:482, "delay_day + 7"
HERO_DAY = 7                    # kind 2 opens on day 7 (open_activity 70400)
END_MAIL = 100340               # mail_info 开服狂欢领奖通知, body "...开服狂欢的|任务..."
DELAY_KEY = "OPEN_ACTIVITY_DELAY_DAY"   # variables 开服狂欢活动延迟显示天数

KIND_BUY, KIND_HERO, KIND_LOGIN, KIND_STAGE, KIND_HEROES, KIND_ANGELS = 1, 2, 4, 5, 6, 7
KIND_ARENA_RANK, KIND_TRIAL, KIND_ENERGY, KIND_MYSTERY = 8, 9, 10, 11
KIND_RUNES, KIND_POWER, KIND_LEVEL = 12, 13, 14
MAILED_KINDS = frozenset(range(4, 15))  # O-W8-2: kinds 1 and 2 are never mailed


def row_of(conn: sqlite3.Connection, pid: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM carnival WHERE player_id = ?", (int(pid),)).fetchone()


def ensure_started(conn: sqlite3.Connection, pid: int, now: float, commit: bool = True) -> None:
    """O-W8-1: day 1 is the day of the first QueryMyselfRes that finds no
    row; the two lifetime counters are stored as the baseline of kinds 10
    and 11."""
    if row_of(conn, pid) is None:
        player = conn.execute(
            "SELECT energy_buys_total, mystery_diamond_buys_total FROM players WHERE id = ?",
            (int(pid),),
        ).fetchone()
        if player is None:
            raise KeyError(f"player {pid} has no players row")
        day1 = db.day_key(DAY_HOUR, now)
        conn.execute(
            "INSERT INTO carnival (player_id, day1, energy_base, mystery_base) VALUES (?, ?, ?, ?)",
            (int(pid), day1, int(player["energy_buys_total"]),
             int(player["mystery_diamond_buys_total"])),
        )
        log.info("player %d starts the Launch Carnival, day 1 = %s", int(pid), day1)
        if commit:
            conn.commit()


def open_day(row: sqlite3.Row, now: float) -> int:
    """1 on day1, +1 at every 05:00 since."""
    today = date.fromisoformat(db.day_key(DAY_HOUR, now))
    return (today - date.fromisoformat(str(row["day1"]))).days + 1


def delay_days(cfg: Config) -> int:
    raw = cfg.variable(DELAY_KEY)
    if raw in (None, ""):
        raise KeyError(f"variables.{DELAY_KEY} is missing")
    return int(float(raw))


def end_time(cfg: Config, row: sqlite3.Row) -> int:
    """05:00 local of day1 + 7 + delay (O-W8-1): open_day 8 + delay hides the
    button (GameActivityBtnPanel.lua:482)."""
    last = date.fromisoformat(str(row["day1"])) + timedelta(days=CARNIVAL_DAYS + delay_days(cfg))
    return int(datetime.combine(last, dtime(DAY_HOUR)).timestamp())


def _activity_days(cfg: Config) -> dict[int, int]:
    return {int(r["entry"]): int(r["open_day"]) for r in cfg.open_activities()}


def _event_day(cfg: Config, event_row) -> int:
    days = _activity_days(cfg)
    activity = int(event_row["activity_id"])
    if activity not in days:
        raise KeyError(f"open_activity has no row {activity} (event {event_row['entry']})")
    return days[activity]


def _claim_count(conn: sqlite3.Connection, pid: int, event_id: int) -> int:
    row = conn.execute(
        "SELECT count FROM carnival_claims WHERE player_id = ? AND event_id = ?",
        (int(pid), int(event_id)),
    ).fetchone()
    return int(row["count"]) if row else 0


def _arena_power(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int) -> int:
    """Kind 13: the power of the stored arena defence line-up, read as
    arena.py does (_hero_units, _defence_power; its helpers are closures):
    heroes[i] stands at position i + 1, the lowest heroes row per entry."""
    from server.modules import bots, team     # bots/team -> player: lazy (cycle)
    arena = conn.execute("SELECT defence FROM arena WHERE player_id = ?", (int(pid),)).fetchone()
    if arena is None:
        return 0
    owned: dict[int, sqlite3.Row] = {}
    for row in db.heroes_of(conn, pid):
        owned.setdefault(int(row["entry"]), row)
    units = [
        team.build_fight_unit(
            registry, cfg, owned[int(e)], i + 1, hero.runes_of(conn, owned[int(e)]), conn=conn)
        for i, e in enumerate(json.loads(arena["defence"])["heroes"])
        if int(e) and int(e) in owned
    ]
    return int(bots.power(units))


def progress(
    registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, event_row,
    open_day: int,
) -> tuple[int, bool]:
    """(progress, done) of one open_activity_event row (O-W8-2)."""
    kind, num = int(event_row["kind"]), int(event_row["num"])
    arg0, arg1, arg2 = int(event_row["arg0"]), int(event_row["arg1"]), int(event_row["arg2"])
    pid = int(pid)
    if kind == KIND_BUY:
        return _claim_count(conn, pid, int(event_row["entry"])), open_day >= _event_day(cfg, event_row)
    if kind in (KIND_LOGIN, KIND_HERO):
        done = open_day >= _event_day(cfg, event_row)
        return (1 if done else 0), done
    if kind == KIND_ARENA_RANK:
        arena = conn.execute("SELECT best_rank FROM arena WHERE player_id = ?", (pid,)).fetchone()
        if arena is None:
            return 0, False
        best = int(arena["best_rank"])
        return best, 0 < best <= num
    if kind == KIND_STAGE:
        cleared = conn.execute(
            "SELECT 1 FROM levels WHERE player_id = ? AND level = ? AND star > 0", (pid, arg1),
        ).fetchone()
        value = 1 if cleared else 0
    elif kind == KIND_HEROES:
        value = sum(
            1 for row in db.heroes_of(conn, pid)
            if int(row["level"]) >= arg0 and int(row["star"]) >= arg1
            and int(hero.quality_row_for(cfg, int(row["entry"]), int(row["quality"]))["quality"]) >= arg2
        )
    elif kind == KIND_ANGELS:
        value = sum(1 for row in db.angels_of(conn, pid) if int(row["star"]) >= arg1)
    elif kind == KIND_TRIAL:
        trial = conn.execute(
            "SELECT best_level FROM angeltrials WHERE player_id = ?", (pid,)).fetchone()
        value = int(trial["best_level"]) if trial else 0
    elif kind in (KIND_ENERGY, KIND_MYSTERY):
        carnival = row_of(conn, pid)
        if carnival is None:
            raise KeyError(f"player {pid} has no carnival row (kind {kind})")
        column, base = (("energy_buys_total", "energy_base") if kind == KIND_ENERGY
                        else ("mystery_diamond_buys_total", "mystery_base"))
        total = conn.execute(f"SELECT {column} FROM players WHERE id = ?", (pid,)).fetchone()
        value = max(0, int(total[column]) - int(carnival[base]))
    elif kind == KIND_RUNES:
        value = sum(1 for _ in conn.execute(
            "SELECT 1 FROM runes WHERE player_id = ? AND level >= ?", (pid, arg0)))
    elif kind == KIND_POWER:
        value = _arena_power(registry, cfg, conn, pid)
    elif kind == KIND_LEVEL:
        value = int(conn.execute("SELECT level FROM players WHERE id = ?", (pid,)).fetchone()["level"])
    else:
        raise ValueError(f"open_activity_event {event_row['entry']} has unknown kind {kind}")
    return value, value >= num


def _claimed(conn: sqlite3.Connection, pid: int, event_row) -> bool:
    count = _claim_count(conn, pid, int(event_row["entry"]))
    if int(event_row["kind"]) == KIND_BUY:
        return count >= max(int(event_row["num"]), 1)   # num 0 = one purchase
    return count > 0


def slot(
    registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, now: float,
) -> int | None:
    """Red-point slot 14 (O-W10-9): None without a carnival row or once it is
    over; else 1 iff some event of a day <= open_day is done and unclaimed (the
    window's own rule, SevenActivityMain.lua:313-349, so an unbought half-price
    row counts), else 0."""
    row = row_of(conn, pid)
    if row is None or now >= end_time(cfg, row):
        return None
    day = open_day(row, now)
    return int(any(
        _event_day(cfg, event_row) <= day
        and progress(registry, cfg, conn, pid, event_row, day)[1]
        and not _claimed(conn, pid, event_row)
        for event_row in cfg.open_activity_events()
    ))


def settle_end(
    registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, now: float,
    rng: random.Random | None = None,
) -> int:
    """Once the carnival is over and not yet settled: mail 100340 for every
    done, unclaimed task of kinds 4-14 with its drop, set `ended`, one commit.
    Returns the mails sent. No push: the caller (build_query_myself_res) has
    no session and counts them in mail_new."""
    row = row_of(conn, pid)
    if row is None or int(row["ended"]) or now < end_time(cfg, row):
        return 0
    day = open_day(row, now)
    sent = 0
    try:
        for event_row in cfg.open_activity_events():
            if int(event_row["kind"]) not in MAILED_KINDS or _claimed(conn, pid, event_row):
                continue
            if not progress(registry, cfg, conn, pid, event_row, day)[1]:
                continue
            prizes = drops.as_triples(drops.roll(cfg, int(event_row["drop"]), rng))
            mail.deliver(conn, cfg, pid, END_MAIL, prizes, int(now),
                         body=str(event_row["name"]), commit=False)
            sent += 1
        conn.execute("UPDATE carnival SET ended = 1 WHERE player_id = ?", (int(pid),))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    log.info("Launch Carnival of player %d is over: %d unclaimed tasks mailed", int(pid), sent)
    return sent


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config,
    clock: Callable[[], float] | None = None, rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def _pid(session: Session) -> int:
        if session.player_id is not None:
            return int(session.player_id)
        return int(db.find_player(conn, settings.username)["id"])

    def _events() -> dict[int, object]:
        return {int(r["entry"]): r for r in cfg.open_activity_events()}

    # 5_2581 OpenActivityQueryReq {} -> {events, open_day, end_time}
    def query(session: Session, req):
        pid, now = _pid(session), now_of()
        res = registry.message_class("OpenActivityQueryRes")()
        row = row_of(conn, pid)
        if row is None:
            log.warning("5_2581 player %d has no carnival yet (%d)", pid, STATUS_CLOSED)
            session.reply_status = STATUS_CLOSED
            fill_required(res)
            return res
        day = open_day(row, now)
        days = _activity_days(cfg)
        for event_row in cfg.open_activity_events():
            value, done = progress(registry, cfg, conn, pid, event_row, day)
            status = CLAIMED if _claimed(conn, pid, event_row) else (DONE if done else UNDONE)
            res.events.add(
                activity_id=int(event_row["activity_id"]), event_id=int(event_row["entry"]),
                open_day=days[int(event_row["activity_id"])], progress=max(0, value),
                status=status,
            )
        res.open_day = day
        res.end_time = end_time(cfg, row)
        fill_required(res)
        return res

    # 5_2583 OpenActivityEventReq {event_id} -> {prizes}
    def claim(session: Session, req):
        pid, now = _pid(session), now_of()
        res = registry.message_class("OpenActivityEventRes")()
        fill_required(res)
        event_id = int(req.event_id)

        def refuse(status: int, why: str):
            log.warning("5_2583 player %d event %d refused %d: %s", pid, event_id, status, why)
            session.reply_status = status
            return res

        event_row = _events().get(event_id)
        if event_row is None:
            return refuse(STATUS_BAD_EVENT, "not in open_activity_event")
        row = row_of(conn, pid)
        if row is None:
            return refuse(STATUS_CLOSED, "the carnival has not started")
        if now >= end_time(cfg, row):
            return refuse(STATUS_CLOSED, "the carnival is over")
        day = open_day(row, now)
        if _event_day(cfg, event_row) > day:
            return refuse(STATUS_CLOSED, f"day {_event_day(cfg, event_row)} is not open (day {day})")
        if _claimed(conn, pid, event_row):
            return refuse(STATUS_CLAIMED, "already claimed")
        if not progress(registry, cfg, conn, pid, event_row, day)[1]:
            return refuse(STATUS_NOT_DONE, "not done")
        kind = int(event_row["kind"])
        price = int(event_row["arg0"]) if kind == KIND_BUY else 0
        diamond = int(conn.execute(
            "SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()["diamond"])
        if diamond < price:
            return refuse(STATUS_NO_DIAMOND, f"price {price}, has {diamond}")
        rolled = drops.roll(cfg, int(event_row["drop"]), rng)
        prizes = drops.as_triples(rolled)
        # One transaction: the charge, the grant and the claim row commit
        # together; a failure rolls all three back before anything is queued.
        try:
            if price:
                db.spend(conn, pid, diamond=price, commit=False)
            out = item.grant_prizes(conn, cfg, pid, prizes, commit=False)
            conn.execute(
                "INSERT INTO carnival_claims (player_id, event_id, count, claimed_at)"
                " VALUES (?, ?, 1, ?) ON CONFLICT(player_id, event_id)"
                " DO UPDATE SET count = count + 1, claimed_at = excluded.claimed_at",
                (pid, event_id, int(now)),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        for hero_id in out["heroes"]:
            hero_row = conn.execute("SELECT * FROM heroes WHERE id = ?", (hero_id,)).fetchone()
            notify.hero_added(
                registry, session, hero.build_client_hero(registry, cfg, hero_row, conn=conn))
        notify.items_changed(registry, session, out["items"])
        notify.player_changed(registry, session, {
            "gold": out["gold"], "diamond": out["diamond"], "energy": out["energy"],
        })
        item.announce(registry, session, out)
        entries = drops.to_prize_entries(registry, rolled)
        item.mark_converted(entries, out)
        for entry in entries:
            res.prizes.add().CopyFrom(entry)
        fill_required(res)
        log.info("5_2583 player %d claimed carnival event %d (kind %d, %d diamonds): %s",
                 pid, event_id, kind, price, prizes)
        return res

    return {(5, 2581): query, (5, 2583): claim}
