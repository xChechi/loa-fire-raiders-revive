"""Island war random events, the treasure chest on the map (海岛争霸; plan B2
Wave 13 B1): 150_2037 and 150_2039. Registered in C1a.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2037 `view/scenes/GuildBattleScene.lua:852` (every 30 s while the scene
  is shown) and `:854` (on show), body `{}`;
- 150_2039 `view/scenes/guildBattle/GuildBattleGift.lua:31` (a tap on the
  chest), body `{id = self.stateData.id}`.

Fields the Lua reads:
- 150_2038 (`GuildBattleScene.lua:214-216`): `initEventShow(data.revents or
  {})` (`:384-439`), so an empty list is a valid answer. `GuildBattleData:
  saveEventList` (`model/GuildBattleData.lua:173-194`) diffs by `id`: a new id
  is drawn, a known one updated, an id no longer listed removed. A new id looks
  up its `sparda_random_event_info` row by `entry` (`GuildBattleScene.lua:
  415`) and draws `GuildBattleElementFactory.createEvent(model)` (`guildBattle/
  GuildBattleElementFactory.lua:38-50`: type 1 → GuildBattleGift) at a random
  free point of `model.coords` (`:420-436`). The element keeps the RandomEvent
  as `stateData` (`GuildBattleEventEle.lua:27-30, 47-49`) and reads `image_id`
  and `action` for its display (`:38-40`).
- 150_2040 (`GuildBattleScene.lua:218-221`): `MMDropRewardPanel.new(data.
  prizes)`, then `removeEventEle(data.id)` (`:367-382`). No isRecError, so a
  header refusal floats the code and the chest stays until the next poll.

Run 28a (docs/dev-loop.md §7), row (b) PASS: "a chest with a diamond bubble on
the sea. Tap → 150_2039 {id 2026120810} → 150_2040 ... the drop panel ... The
next poll still lists the id, so the chest comes back at another random point.
evx → tap → 150_2040(6) with 327974: float '…already ended', the chest stays."
So an opened id is never listed again.

Schedule (O-W13-10), for every sparda_random_event_info row (stock: one, entry
1000, settled 9): spawn 1 of day D comes at D 05:00 and spawn k+1
randint(refresh_lowerlimit, refresh_upperlimit) seconds after spawn k, while
inside the day (to D+1 05:00). Spawn k has randint(count_min, count_max)
chests. Both draws come from random.Random(f"{sparda.seed}:{D}:{entry}"), the
stored season seed (standing rule 15). Times are built with datetime/timedelta
like sparda._at, not epoch plus seconds (N2). Ids are YYYYMMDD x 100 + 10k + i.
A spawn's chests are listed from its time until the next spawn replaces them;
opened chests are not listed; nothing is listed once `limit` chests of the row
were opened that day, or while the season state is not 2 (truce_refresh 0).
`scope`, `image_id` and `action` are display-only and not read.

Opening rolls drops.roll(cfg, value, random.Random(f"{sparda.seed}:{id}"))
(drop 1329900: diamonds and items, no category 60) and pays it with
grant_prizes; the id joins `sparda.events` {"day", "opened"} for the day (reset
when the stored day differs).

Note (N8): on the Monday season roll the stored seed changes, so an id opened
earlier the same 05:00 day under the old seed may name a different spawn of the
new schedule. This is cosmetic: the id is still counted as opened.

Rules: both handlers check sparda.gate first (333569 no guild, 338065 guild
level) in the header, with no load. Then one transaction (standing rule 9):
sparda.load(commit=False), the body, one commit; a refusal after load commits
load's writes; on any error a rollback and the outbox trimmed to its mark.
150_2037 is never refused after the gate. 150_2039 on a chest that is not live
refuses 327974 in the header with an empty Res (no Sparda*Res has a status).

Codes (language.db, verified read-only 04-12-2026): 327974 活动尚未开启或已结束,
333569 你还没有加入一个公会, 338065 公会等级不足.

Imports (standing rule 14): sparda, item, notify, drops and db only; nothing
that imports this module.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as dtime

from server import db
from server.config import Config
from server.modules import drops, item, notify, sparda
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardaevent")

TABLE = "sparda_random_event_info"     # not guildwar_random_event_info (standing rule 8)
STATUS_NOT_LIVE = 327974               # 活动尚未开启或已结束
MAX_SPAWNS = 9                         # O-W13-10: 10k + i must stay inside the day's 100 ids
MAX_CHESTS = 10


def event_rows(cfg: Config) -> list[dict]:
    """The sparda_random_event_info rows by entry, every TEXT column cast;
    raises when the table is empty or a row's numbers cannot drive a schedule."""
    def build():
        rows = [Config._cast_text_row(r)
                for r in cfg.conn(TABLE).execute(f"SELECT * FROM {TABLE}")]
        if not rows:
            raise ValueError(f"{TABLE} has no row")
        for r in rows:
            for key in ("entry", "refresh_lowerlimit", "refresh_upperlimit", "count_min",
                        "count_max", "limit", "value"):
                if not isinstance(r.get(key), int):
                    raise KeyError(f"{TABLE} entry {r.get('entry')}: {key} is missing")
            if not 0 < r["refresh_lowerlimit"] <= r["refresh_upperlimit"]:
                raise ValueError(f"{TABLE} entry {r['entry']}: bad refresh limits")
            if not 0 <= r["count_min"] <= r["count_max"] <= MAX_CHESTS:
                raise ValueError(f"{TABLE} entry {r['entry']}: bad chest counts")
        return sorted(rows, key=lambda r: r["entry"])
    return sparda._memo(cfg, "random_events", build)


def _spawns(row, day: str, ev: dict) -> list[tuple[int, int, list[tuple[int, int]]]]:
    """[(k, unix time, [(id, entry)])] of one event row on `day` (O-W13-10)."""
    entry = int(ev["entry"])
    rng = random.Random(f"{int(row['seed'])}:{day}:{entry}")
    start = datetime.combine(date.fromisoformat(day), dtime(sparda.DAY_HOUR))
    end = start + timedelta(days=1)
    stamp = int(start.strftime("%Y%m%d")) * 100
    out, t, k = [], start, 1
    while t < end:
        if k > MAX_SPAWNS:
            raise ValueError(f"{TABLE} entry {entry}: more than {MAX_SPAWNS} spawns a day")
        n = rng.randint(int(ev["count_min"]), int(ev["count_max"]))
        out.append((k, int(t.timestamp()), [(stamp + 10 * k + i, entry) for i in range(n)]))
        t += timedelta(seconds=rng.randint(int(ev["refresh_lowerlimit"]),
                                           int(ev["refresh_upperlimit"])))
        k += 1
    return out


def schedule(cfg: Config, row, day: str) -> list[tuple[int, int, list[tuple[int, int]]]]:
    """Every spawn of `day` (a db.day_key(5) ISO date) for the sparda row's
    stored seed, by time: [(k, unix time, [(id, entry)])]. Raises when two event
    rows would share an id."""
    out = [sp for ev in event_rows(cfg) for sp in _spawns(row, day, ev)]
    ids = [i for _k, _t, chests in out for i, _e in chests]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{TABLE}: two rows share a chest id on {day}")
    return sorted(out, key=lambda sp: (sp[1], sp[2]))


def opened_of(row, day: str) -> list[int]:
    """The ids opened on `day` (sparda.events); none when the stored day differs."""
    ev = json.loads(row["events"] or "{}")
    return [int(i) for i in ev.get("opened", [])] if ev.get("day") == day else []


def live(cfg: Config, row, s: sparda.Season, now: float) -> list[tuple[int, int]]:
    """[(id, entry)] of the chests on the map at `now` (O-W13-10)."""
    if s.state != sparda.STATE_OPEN:
        return []
    day = db.day_key(sparda.DAY_HOUR, now)
    opened = set(opened_of(row, day))
    out = []
    for ev in event_rows(cfg):
        spawns = _spawns(row, day, ev)
        ids = {i for _k, _t, chests in spawns for i, _e in chests}
        if len(opened & ids) >= int(ev["limit"]):
            continue
        current = [chests for _k, t, chests in spawns if t <= int(now)]
        if current:
            out += [(i, e) for i, e in current[-1] if i not in opened]
    return out


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    # rng is part of the shared handler signature; every draw here is seeded
    # from the stored sparda.seed (standing rule 15).
    now_of = clock or time.time
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _run(session: Session, what: str, res_name: str, body):
        """The guild gate, then one transaction around load and
        `body(pid, now, player, row, s, res)`, which returns (status, why) to
        refuse; the load's own writes are kept on a refusal."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(res_name)()
        status, why = sparda.gate(conn, cfg, pid)
        if status:
            session.reply_status = status
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, s, out = sparda.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            status, why = body(pid, now, player, row, s, res)
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        if status:
            session.reply_status = status
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            res = M(res_name)()
        fill_required(res)
        return res

    # -- 150_2037 ---------------------------------------------------------

    def query(session: Session, req):
        def body(pid, now, player, row, s, res):
            for eid, entry in live(cfg, row, s, now):
                res.revents.add(id=eid, entry=entry)
            return 0, ""

        return _run(session, "150_2037", "SpardaQueryRandomEventRes", body)

    # -- 150_2039 ---------------------------------------------------------

    def finish(session: Session, req):
        def body(pid, now, player, row, s, res):
            eid = int(req.id)
            entry = dict(live(cfg, row, s, now)).get(eid)
            if entry is None:
                return STATUS_NOT_LIVE, f"chest {eid} is not live"
            ev = next(r for r in event_rows(cfg) if int(r["entry"]) == entry)
            day = db.day_key(sparda.DAY_HOUR, now)
            conn.execute("UPDATE sparda SET events = ? WHERE player_id = ?",
                         (json.dumps({"day": day, "opened": opened_of(row, day) + [eid]}), pid))
            rolled = drops.roll(cfg, int(ev["value"]),
                                random.Random(f"{int(row['seed'])}:{eid}"))
            triples = drops.as_triples(rolled)
            changed = item.grant_prizes(conn, cfg, pid, triples, commit=False)
            item.announce(registry, session, changed)
            notify.items_changed(registry, session, changed["items"])
            notify.player_changed(registry, session, {
                "gold": changed["gold"], "diamond": changed["diamond"],
                "energy": changed["energy"]})
            res.id = eid
            res.prizes.extend(drops.to_prize_entries(registry, rolled))
            log.info("150_2039 player %d opened chest %d (entry %d, day %s): %s",
                     pid, eid, entry, sparda._dmy(day), triples)
            return 0, ""

        return _run(session, "150_2039", "SpardaFinishTreasureEventRes", body)

    return {
        (150, 2037): query,
        (150, 2039): finish,
    }
