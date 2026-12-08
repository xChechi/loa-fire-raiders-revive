"""The island war boss 魔王入侵 (海岛争霸, function 20080; plan B2 Wave 13 B2):
150_2043 damage ranking, 150_2045 info, 150_2047 damage tiers, 150_2049
fight and 150_2051 result. Registered in C1a. The 150_2042 push comes from
spardaworld's 150_2001.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2045 `type/FunctionType.lua:1590` `{}` (Sociaty_Battle_Boss2 57004, from
  `GuildBattleBoss:onOpen`);
- 150_2043 `view/ui/guildBattle/GuildBattleBossInfoUI.lua:270` `{}` (输出排行);
- 150_2047 `view/ui/guildBattle/guildBattleBoss/GuildBattleBossAwardItem.lua:99`
  `{prize_index = index (0-based), get_all = false}` and
  `view/ui/guildBattle/GuildBattleBossAwardUI.lua:188` `{prize_index = 0,
  get_all = true}`; the client's encoder drops zeros and false, so a single
  claim of tier 0 arrives as `{}` (run 28a row a);
- 150_2049 `view/ui/guildBattle/GuildBattleBossLine.lua:220` `{heroes = 6 ints
  by line position, 0 = empty slot, angel}` (`:203-221`);
- 150_2051 `view/scenes/battleScene/type/BattleFactorySpardaBoss.lua:173`
  (`requestServerInfo`), `{heroes, angel, ops, damage}` with `damage =
  tonumber(self.totalOutDam or 0)` (`:229`).

Fields the Lua reads:
- 150_2046 (`view/scenes/GuildBattleScene.lua:240-246` → guildBattle.
  GuildDemonBoss): `guildRank` and `endTime` feed GuildDemonBossList:
  initDataView (`DemonBoss/GuildDemonBossList.lua:82-101`);
  `GuildDemonBossListRow.lua:97-98` concatenates and compares `guildRank`, so
  it is always set (1-8). GuildBattleBossInfoUI stores `prize` and
  `allDamages` (`:26-31`), picks the boss row by guildRank (`:36-55`), and its
  fight button checks `totalTimes <= completedTimes` (x05028), the end (x05030)
  and the start (x05057) (`:306-313`). GuildBattleBossLine greys
  `excludeHeros` / `excludeAngels` (`:20-40`).
- 150_2044 (`GuildBattleBossInfoUI.lua:103-108` → GuildRankingListPanel,
  nil-safe, sorted by `damage`): `rankPlayers {name, avatar, avatarType,
  level, damage}`.
- 150_2048 (`GuildBattleBossAwardUI.lua:74-112`): a single claim sets its own
  bit and shows `prizeEntries`; get-all iterates `prize_index_list` with
  `pairs` and no nil check, so a status-0 get-all always carries a non-empty
  list (standing rule 2).
- 150_2050 (`GuildBattleBossLine.lua:51-53, 161-194`): `level_stage` (the
  fight's levelEntry) and `player_level` (scales the boss,
  `BattleFactorySpardaBoss.lua:47-70`).
- 150_2052 through `BattleFactoryBase:requestServerInfo`
  (`BattleFactoryBase.lua:871-931`): status 0 → showResult
  (`BattleFactorySpardaBoss.lua:156-161`: `prizeEntries or {}`), the end panel
  reads `damage` (`BattleEndLayer.lua:359-425`); a refusal floats and retries,
  so 150_2051 refuses only without a decided fight. `fight` is left unset:
  run 28a row (a) drew the same end panel with and without it.

Run 28a (docs/dev-loop.md §7), row (a) PASS: "`150_2049 {heroes [206000,
315000, 0, 210000, 309000, 209000], angel 502000}` ... `150_2051 {heroes [same
6], angel 502000, ops [1 entry, 166 ints], damage 773113}` → end panel 'Battle
Over', Round Damage 773113, Rewards 122 (icon 59) and 676 (icon 60)"; the end
panel needs no `fight`; Claim → `150_2047` with an empty body; Claim All →
`{get_all: true}`.

Rules (O-W13-6..9). 150_2043, 2045, 2047 and 2049 need the open window
(sparda.boss_window, else 334103) and take its state from sparda.open_boss.
150_2045 and 2049 need the window joined (334108). 150_2049 spends the fight
and its units at once (standing rule 15) and stores `pending {heroes, angel,
at}`; zeros are empty slots, not duplicates (N3). 150_2051 reads the stored
state, never open_boss (S3), and applies `pending` while now < window end +
BOSS_PENDING_GRACE; the damage is the client's own, trusted (OWNER RULING
04-12-2026, Board card f-c751e1), clamped to uint32 only as a wire guard
(S7). The fight pays battle_prize: banded over
sparda_boss_coming_battle_prize_info, floored once (N6), the last band's rate
above its top (S7). Tiers pay sparda.tier_prizes of the frozen guild rank.

Codes (language.db, verified read-only 04-12-2026; no SpardaBoss*Res has a
status field, so every refusal goes in the header): 327941 英雄不存在, 328457
女神不存在, 333569 你还没有加入一个公会, 338065 公会等级不足, 334102 还未抵御过魔王入侵,
334103 魔王入侵活动在每周三六开启, 334104 请更加努力的抵御魔王入侵吧, 334105
魔王入侵奖励已领取, 334106 魔王入侵活动的挑战次数已用完, 334108 由于您的公会昨日未参与
海岛争霸\\n今日的魔王入侵活动无法参与, 334113 阵容不合法.

One transaction per handler (standing rule 9): sparda.load(commit=False),
the body, one commit; a refusal commits load's own writes first; any error
rolls back and trims the outbox to its mark. Imports (standing rule 14): db,
item, notify and sparda only; nothing imports this module.
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3
import time
from collections.abc import Callable
from fractions import Fraction

from server import db
from server.config import Config
from server.modules import item, notify, sparda
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardaboss")

STATUS_NO_FIGHT = 334102        # 还未抵御过魔王入侵
STATUS_CLOSED = 334103          # 魔王入侵活动在每周三六开启
STATUS_NOT_REACHED = 334104     # 请更加努力的抵御魔王入侵吧
STATUS_CLAIMED = 334105         # 魔王入侵奖励已领取
STATUS_NO_TIMES = 334106        # 魔王入侵活动的挑战次数已用完
STATUS_NOT_JOINED = 334108      # 由于您的公会昨日未参与海岛争霸 今日的魔王入侵活动无法参与

UINT32_MAX = 4294967295         # S7: the wire's uint32, a guard, not a game cap
HERO_SLOTS = 6                  # GuildBattleBossLine.lua:207 heros={0,0,0,0,0,0}
CATEGORY_GUILD_MONEY = item.CATEGORY_GUILD_MONEY            # 59
CATEGORY_GUILD_EXPLOIT = item.CATEGORY_GUILD_EXPLOIT        # 60


def _bands(cfg: Config) -> list[dict]:
    """sparda_boss_coming_battle_prize_info (TEXT, cast), by damage."""
    rows = sorted((Config._cast_text_row(r) for r in cfg.conn(
        "sparda_boss_coming_battle_prize_info").execute(
        "SELECT * FROM sparda_boss_coming_battle_prize_info")),
        key=lambda r: int(r["damage"]))
    if not rows:
        raise KeyError("sparda_boss_coming_battle_prize_info has no row")
    return rows


def battle_prize(cfg: Config, damage: int) -> list[tuple[int, int, int]]:
    """The prize of one boss fight (O-W13-7): floor(sum of band width x rate)
    per currency, floored once at the end (N6); a damage above the last band
    pays the rest at its rate (S7). Zeros are omitted."""
    damage = max(0, int(damage))
    money = merit = Fraction(0)
    low = 0
    bands = _bands(cfg)
    for k, b in enumerate(bands):
        top = damage if k == len(bands) - 1 else min(damage, int(b["damage"]))
        if top > low:
            money += (top - low) * Fraction(str(b["guild_money_rate"]))
            merit += (top - low) * Fraction(str(b["exploit_rate"]))
        low = max(low, int(b["damage"]))
        if damage <= low:
            break
    out = [(CATEGORY_GUILD_MONEY, 0, math.floor(money)),
           (CATEGORY_GUILD_EXPLOIT, 0, math.floor(merit))]
    return [p for p in out if p[2] > 0]


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    # rng is part of the shared handler signature; nothing here draws.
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
        `body(player, now, row, res)`, which returns (status, why) to refuse;
        the load's own writes are kept on a refusal."""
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
            row, _s, out = sparda.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            status, why = body(player, now, row, res)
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

    def _window(player, now, row):
        """(window, state) of the open window, or (None, None)."""
        w = sparda.boss_window(cfg, now)
        if w is None:
            return None, None
        return w, sparda.open_boss(conn, cfg, int(player["id"]), row, w, now)

    def _pay(session: Session, pid: int, prizes, res_entries) -> None:
        changed = item.grant_prizes(conn, cfg, pid, prizes, energy_over_cap=True,
                                    commit=False)
        item.announce(registry, session, changed)
        if changed["items"]:
            notify.items_changed(registry, session, changed["items"])
        if any(c == item.CATEGORY_ENERGY for c, _r, _a in prizes):
            notify.player_changed(registry, session, {"energy": changed["energy"]})
        for category, refer, amount in prizes:
            res_entries.add(category=category, refer=refer, amount=amount)

    # -- 150_2045 ---------------------------------------------------------

    def info(session: Session, req):
        def body(player, now, row, res):
            w, st = _window(player, now, row)
            if w is None:
                return STATUS_CLOSED, "no boss window open"
            if not st["joined"]:
                return STATUS_NOT_JOINED, f"no merit on the day before {sparda._dmy(w.name)}"
            res.endTime, res.guildRank = w.end, int(st["guild_rank"])
            res.completedTimes = int(st["fights"])
            res.totalTimes = sparda._int(cfg, sparda.BOSS_TIMES_KEY)
            res.allDamages, res.prize = int(st["damage"]), int(st["prize"])
            res.excludeHeros.extend(int(x) for x in st["heroes"])
            res.excludeAngels.extend(int(x) for x in st["angels"])
            return 0, ""

        return _run(session, "150_2045", "SpardaBossComingInfoRes", body)

    # -- 150_2043 ---------------------------------------------------------

    def damage_rank(session: Session, req):
        def body(player, now, row, res):
            w, st = _window(player, now, row)
            if w is None:
                return STATUS_CLOSED, "no boss window open"
            # O-W13-9: a guild of one, the player alone
            res.rankPlayers.add(name=str(player["nickname"]), avatar=int(player["avatar"]),
                                avatarType=int(player["avatar_type"]),
                                level=int(player["level"]), damage=int(st["damage"]))
            return 0, ""

        return _run(session, "150_2043", "SpardaBossDamageRankRes", body)

    # -- 150_2047 ---------------------------------------------------------

    def prize(session: Session, req):
        def body(player, now, row, res):
            pid = int(player["id"])
            w, st = _window(player, now, row)
            if w is None:
                return STATUS_CLOSED, "no boss window open"
            damage, claimed = int(st["damage"]), int(st["prize"])
            if damage <= 0:
                return STATUS_NO_FIGHT, "no damage in this window"
            tiers = sparda.tier_rows(cfg)
            reached = [k for k, t in enumerate(tiers) if damage >= int(t["damage"])]
            if req.get_all:
                indices = [k for k in reached if not claimed >> k & 1]
                if not indices:
                    return STATUS_NOT_REACHED, f"nothing to claim at damage {damage}"
            else:
                k = int(req.prize_index)
                if k not in reached:
                    return STATUS_NOT_REACHED, f"tier {k} not reached at damage {damage}"
                if claimed >> k & 1:
                    return STATUS_CLAIMED, f"tier {k} already claimed"
                indices = [k]
            for k in indices:
                claimed |= 1 << k
            st["prize"] = claimed
            sparda.save_boss(conn, pid, st)
            prizes = sparda.tier_prizes(cfg, int(st["guild_rank"]), indices)
            _pay(session, pid, prizes, res.prizeEntries)
            res.prize_index, res.get_all = int(req.prize_index), bool(req.get_all)
            res.prize_index_list.extend(indices)
            log.info("150_2047 player %d boss window %s: tiers %s claimed, %s", pid,
                     sparda._dmy(w.name), indices, prizes)
            return 0, ""

        return _run(session, "150_2047", "SpardaBossPrizeRes", body)

    # -- 150_2049 ---------------------------------------------------------

    def _check_line(pid: int, heroes: list[int], angel: int, st: dict) -> tuple[int, str]:
        if len(heroes) > HERO_SLOTS:
            return sparda.STATUS_BAD_LINEUP, f"{len(heroes)} hero slots, not {HERO_SLOTS}"
        fielded = [e for e in heroes if e]           # zeros are empty slots (N3)
        if not fielded:
            return sparda.STATUS_BAD_LINEUP, "no hero"
        if len(fielded) != len(set(fielded)):
            return sparda.STATUS_BAD_LINEUP, f"a hero is fielded twice: {heroes}"
        owned = {int(r["entry"]) for r in db.heroes_of(conn, pid)}
        missing = [e for e in fielded if e not in owned]
        if missing:
            return sparda.STATUS_NO_HERO, f"heroes {missing} not owned"
        if angel and angel not in {int(r["angel_entry"]) for r in db.angels_of(conn, pid)}:
            return sparda.STATUS_NO_ANGEL, f"angel {angel} not owned"
        spent = [e for e in fielded if e in {int(x) for x in st["heroes"]}]
        if angel and angel in {int(x) for x in st["angels"]}:
            spent.append(angel)
        if spent:
            return sparda.STATUS_BAD_LINEUP, f"{spent} already fought in this window"
        return 0, ""

    def fight(session: Session, req):
        def body(player, now, row, res):
            pid = int(player["id"])
            w, st = _window(player, now, row)
            if w is None:
                return STATUS_CLOSED, "no boss window open"
            if not st["joined"]:
                return STATUS_NOT_JOINED, f"no merit on the day before {sparda._dmy(w.name)}"
            total = sparda._int(cfg, sparda.BOSS_TIMES_KEY)
            if int(st["fights"]) >= total:
                return STATUS_NO_TIMES, f"{st['fights']} of {total} fights used"
            heroes, angel = [int(x) for x in req.heroes], int(req.angel)
            status, why = _check_line(pid, heroes, angel, st)
            if status:
                return status, why
            if st["pending"]:
                log.info("150_2049 player %d: the pending fight %s is dropped unapplied",
                         pid, st["pending"])
            st["fights"] = int(st["fights"]) + 1
            st["heroes"] = [int(x) for x in st["heroes"]] + [e for e in heroes if e]
            st["angels"] = [int(x) for x in st["angels"]] + ([angel] if angel else [])
            st["pending"] = {"heroes": heroes, "angel": angel, "at": now}
            sparda.save_boss(conn, pid, st)
            res.level_stage = int(sparda.boss_row(cfg, int(st["guild_rank"]))["level_stage"])
            res.player_level = int(player["level"])
            log.info("150_2049 player %d boss window %s: fight %d of %d, stage %d", pid,
                     sparda._dmy(w.name), st["fights"], total, res.level_stage)
            return 0, ""

        return _run(session, "150_2049", "SpardaBossFightingRes", body)

    # -- 150_2051 ---------------------------------------------------------

    def result(session: Session, req):
        def body(player, now, row, res):
            pid = int(player["id"])
            st = sparda.boss_of(row)                 # never open_boss (S3)
            if not st.get("window"):
                return STATUS_NO_FIGHT, "no boss window state"
            w = sparda.boss_window_named(cfg, st["window"])
            if now >= w.end + sparda.BOSS_PENDING_GRACE:
                return STATUS_NO_FIGHT, f"past the grace of window {sparda._dmy(w.name)}"
            pending = st.get("pending") or {}
            if not pending:
                return STATUS_NO_FIGHT, "no pending fight"
            sent = ([int(x) for x in req.heroes], int(req.angel))
            if sent != ([int(x) for x in pending["heroes"]], int(pending["angel"])):
                log.info("150_2051 player %d: the line-up %s differs from the pending %s;"
                         " the pending one is used", pid, sent, pending)
            d = min(int(req.damage), UINT32_MAX) if req.HasField("damage") else 0
            st["damage"] = min(int(st["damage"]) + d, UINT32_MAX)
            st["pending"] = {}
            sparda.save_boss(conn, pid, st)
            prizes = battle_prize(cfg, d)
            if prizes:
                _pay(session, pid, prizes, res.prizeEntries)
            res.damage, res.all_damage, res.warn = d, int(st["damage"]), False
            res.excludeHeros.extend(int(x) for x in st["heroes"])
            res.excludeAngels.extend(int(x) for x in st["angels"])
            log.info("150_2051 player %d boss window %s: damage %d, window %d, %s", pid,
                     sparda._dmy(w.name), d, st["damage"], prizes)
            return 0, ""

        return _run(session, "150_2051", "SpardaBossFightingResultRes", body)

    return {
        (150, 2043): damage_rank,
        (150, 2045): info,
        (150, 2047): prize,
        (150, 2049): fight,
        (150, 2051): result,
    }
