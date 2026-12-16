"""Energy sync and the two daily purchases: 5_2013 SyncEnergyReq,
5_2145 QueryBuyEnergyReq, 5_2141 BuyEnergyReq, 5_2147 QueryBuyGoldReq,
5_2143 BuyGoldReq.

Energy sync: GameEnergryTipPanel re-asks 5_2013 at last_recover_time +
PLAYER_ENERGY_RECOVER_CYCLE and reads it as epoch seconds
(GameEnergryTipPanel.lua:45-48,61-63,186-189), which is players.energy_at
after db.refresh_energy.

Energy purchase: the daily allowance is vip_info 10000 at the player's VIP
level, the gain is ENERGY_BUY_GAIN, and the price of the n-th purchase comes
from ENERGY_BUY_COST "price|count,..." tiers the way MMTools:getCost reads
them (MMTools.lua:33-54): the first tier whose running count reaches n, else
the last tier. BuyEnergyRes follows the client's own field comments
(StrengthUI.lua:184-223): `energy` is what this purchase gave (floated as
"获得 N 体力"), `nextEnergy` and `diamond` describe the next purchase.

Gold purchase ("点金"): the allowance is vip_info 10010, the n-th purchase
costs buy_gold_cost(n) diamonds and pays DigUI:getAddGoldNum
(DigUI.lua:566-584): (GOLD_BUY_BASE + GOLD_BUY_LEVEL_BASE * level) *
n ^ GOLD_BUY_TIMES_RATIO, rounded up as DigUI.lua:550 displays it, times a
crit multiplier 1..5 rolled over vip_info 10020..10060.

Nobility effects 6 and 7 (O-W19-1): the n-th purchase of the day (1-based)
gets the reached row's effect_value as a bonus when n <= N, N being the
tip-rule tier nobility.effect(level, vip, type). Energy: ENERGY_BUY_GAIN + 20;
the client only colours the number green (StrengthUI.lua:262-281), the number
itself is the server's. Gold: (ceil(raw) + ceil(raw * 0.5)) * crit per
purchase, which is DigUI.lua:550, 586-614 for a single buy at crit 1; the
multi-buy preview rounds the sum and shows no crit (DigUI.lua:786, 807, 850),
so it can be up to n - 1 gold below the payment (accepted in O-W19-1).

At VIP 0 the gold allowance is 0, so every gold purchase is refused with
327952 购买次数不足 (plan settled point 16). The energy allowance at VIP 0 is
VIP0_ENERGY_BUYS (2, owner order 16-12-2026) instead of the stock 0.

Continuous gold (O-W21-2): DigUI offers the multi-use button only from
continueVIP, the first VIP in 0..12 with vip_info 20000 = 1, else 0
(DigUI.lua:199-216), which is 11 in stock. After every other refusal a
use_times > 1 below that level, read on max(vip, level_for(vip_xp)) without a
write, is refused with 327951 VIP等级不足 and nothing changes.
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3
from datetime import date

from server import db
from server.config import Config
from server.modules import events, nobility, notify
from server.modules import vip as vip_mod
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.buy")

STATUS_OK = 0
STATUS_NOT_ENOUGH_DIAMONDS = 327938  # language.db 钻石不足
STATUS_NO_PURCHASES_LEFT = 327952    # language.db 购买次数不足
STATUS_VIP_LOW = 327951              # language.db VIP等级不足

CONTINUE_VIP_ENTRY = 20000  # vip_info 连续点金; DigUI.lua:199
CONTINUE_VIP_MAX = 12       # DigUI.lua:203, the loop's upper bound
CONTINUE_VIP_FALLBACK = 0   # DigUI.lua:201

VIP_ENERGY_BUYS = 10000   # vip_info 体力购买次数
# Owner order 16-12-2026: VIP 0 gets two energy buys a day (stock 10000 is 0
# there); every other VIP keeps its vip_info value. The client reads only the
# 5_2146 max (FunctionType.lua:549-557, StrengthUI.lua:49-81, 287), so this one
# number drives the dialog too.
VIP0_ENERGY_BUYS = 2
VIP_GOLD_BUYS = 10010     # vip_info 点金次数
VIP_GOLD_CRIT = (10020, 10030, 10040, 10050, 10060)  # 点金1..5倍爆率


def _today() -> str:
    """The ISO day the daily counters belong to; tests replace it."""
    return date.today().isoformat()


def _roll() -> float:
    """One uniform draw in [0, 1) for a gold crit; tests replace it."""
    return random.random()


def continue_vip(cfg: Config) -> int:
    """The VIP the multi-use gold button opens at, as DigUI.lua:199-210
    computes it. A missing vip_info row raises KeyError."""
    for level in range(0, CONTINUE_VIP_MAX + 1):
        value = cfg.vip_value(CONTINUE_VIP_ENTRY, level)
        if value is None:
            raise KeyError(f"vip_info has no row {CONTINUE_VIP_ENTRY}")
        if value == "1":
            return level
    return CONTINUE_VIP_FALLBACK


def _tier_price(cost_str: str, n: int) -> int:
    """MMTools:getCost for a single purchase number n (1-based)."""
    price, running = 0, 0
    for part in (p for p in cost_str.split(",") if p):
        tier_price, count = part.split("|")
        price = int(tier_price)
        running += int(count)
        if running >= n:
            break
    return price


def handlers(
    registry: Registry, settings: Settings, conn: sqlite3.Connection, cfg: Config
) -> dict[tuple[int, int], Handler]:
    def _player(session: Session):
        if session.player_id is not None:
            pid = session.player_id
        else:
            pid = int(db.find_player(conn, settings.username)["id"])
        db.ensure_today(conn, pid, _today())
        return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()

    def _vip_int(entry: int, vip: int) -> int:
        raw = cfg.vip_value(entry, vip)
        return 0 if raw in (None, "") else int(float(raw))

    def _energy_buys(vip: int) -> int:
        return VIP0_ENERGY_BUYS if vip == 0 else _vip_int(VIP_ENERGY_BUYS, vip)

    def _energy_price(n: int) -> int:
        return _tier_price(cfg.variable("ENERGY_BUY_COST") or "", n)

    def _first_n(row, effect_type: int) -> tuple[int, str]:
        """(N, effect_value) of a nobility first-N-buys effect (O-W19-1);
        (0, "0") when the player has not reached its row."""
        rows = nobility.reached(cfg, int(row["nobility_level"]), effect_type)
        if not rows:
            return 0, "0"
        if len(rows) > 1:
            raise KeyError(f"nobility_level_info has {len(rows)} effect_type"
                           f" {int(effect_type)} rows; one expected")
        n = int(nobility.effect(cfg, int(row["nobility_level"]), int(row["vip"]),
                                effect_type))
        return n, rows[0]["effect_value"]

    def _energy_gain(row, n: int) -> int:
        most, value = _first_n(row, nobility.EFFECT_ENERGY_BUY)
        bonus = int(value) if n <= most else 0
        return cfg.variable_int("ENERGY_BUY_GAIN", 0) + bonus

    def _gold_raw(level: int, n: int) -> float:
        base = cfg.variable_int("GOLD_BUY_BASE", 0)
        per_level = cfg.variable_int("GOLD_BUY_LEVEL_BASE", 0)
        ratio = float(cfg.variable("GOLD_BUY_TIMES_RATIO") or 0)
        return (base + per_level * level) * n ** ratio

    def _gold_gain(level: int, n: int) -> int:
        return math.ceil(_gold_raw(level, n))

    def _gold_paid(row, n: int) -> int:
        """Purchase n's gold before the crit: ceil(raw) plus, for n <= N,
        ceil(raw * effect_value) (DigUI.lua:586-614)."""
        level = int(row["level"])
        most, value = _first_n(row, nobility.EFFECT_GOLD_BUY)
        bonus = math.ceil(_gold_raw(level, n) * float(value)) if n <= most else 0
        return _gold_gain(level, n) + bonus

    def _crit(vip: int) -> int:
        draw, edge = _roll(), 0.0
        for multiplier, entry in enumerate(VIP_GOLD_CRIT, start=1):
            raw = cfg.vip_value(entry, vip)
            edge += 0.0 if raw in (None, "") else float(raw)
            if draw < edge:
                return multiplier
        return 1

    def _res(name: str, **fields):
        res = registry.message_class(name)(**fields)
        fill_required(res)
        return res

    def sync_energy(session: Session, req):
        row = _player(session)
        fresh = db.refresh_energy(conn, cfg, row)
        if int(fresh["energy"]) != int(row["energy"]):
            notify.player_changed(registry, session, {"energy": int(fresh["energy"])})
        return _res("SyncEnergyRes", status=STATUS_OK,
                    last_recover_time=int(fresh["energy_at"]))

    def query_buy_energy(session: Session, req):
        row = _player(session)
        used = int(row["buy_energy_used"])
        return _res(
            "QueryBuyEnergyRes", status=STATUS_OK, used=used,
            max=_energy_buys(int(row["vip"])),
            energy=_energy_gain(row, used + 1),
            diamond=_energy_price(used + 1),
        )

    def buy_energy(session: Session, req):
        name = "BuyEnergyRes"
        row = _player(session)
        pid, used = int(row["id"]), int(row["buy_energy_used"])
        most = _energy_buys(int(row["vip"]))
        gain = _energy_gain(row, used + 1)
        if used >= most:
            log.info("energy purchase by player %d refused %d: %d/%d used",
                     pid, STATUS_NO_PURCHASES_LEFT, used, most)
            return _res(name, status=STATUS_NO_PURCHASES_LEFT, used=used, max=most)
        price = _energy_price(used + 1)
        if int(row["diamond"]) < price:
            log.info("energy purchase by player %d refused %d: %d diamonds needed",
                     pid, STATUS_NOT_ENOUGH_DIAMONDS, price)
            return _res(name, status=STATUS_NOT_ENOUGH_DIAMONDS, used=used, max=most)
        mark = len(session.outbox)
        try:
            db.spend(conn, pid, diamond=price, commit=False)
            # Uncapped: the client refuses to ask above 2400 (StrengthUI.lua:292-297).
            conn.execute(
                "UPDATE players SET energy = energy + ?, buy_energy_used = buy_energy_used + 1,"
                " energy_buys_total = energy_buys_total + 1"  # Wave 8 A2, carnival kind 10
                " WHERE id = ?", (gain, pid),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        fresh = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        notify.player_changed(registry, session, {
            "energy": int(fresh["energy"]), "diamond": int(fresh["diamond"]),
        })
        used += 1
        log.info("player %d bought %d energy for %d diamonds (%d/%d today)",
                 pid, gain, price, used, most)
        return _res(name, status=STATUS_OK, energy=gain,
                    nextEnergy=_energy_gain(row, used + 1),
                    diamond=_energy_price(used + 1), used=used, max=most)

    def query_buy_gold(session: Session, req):
        row = _player(session)
        used = int(row["buy_gold_used"])
        return _res(
            "QueryBuyGoldRes", status=STATUS_OK, used=used,
            max=_vip_int(VIP_GOLD_BUYS, int(row["vip"])),
            gold=_gold_paid(row, used + 1),
        )

    def buy_gold(session: Session, req):
        name = "BuyGoldRes"
        row = _player(session)
        pid, used, vip = int(row["id"]), int(row["buy_gold_used"]), int(row["vip"])
        most = _vip_int(VIP_GOLD_BUYS, vip)
        times = int(req.use_times)
        costs = [cfg.buy_gold_cost(n) for n in range(used + 1, used + times + 1)]
        # Validate the whole run before a single write.
        if used + times > most or None in costs:
            log.info("gold purchase x%d by player %d refused %d: %d/%d used",
                     times, pid, STATUS_NO_PURCHASES_LEFT, used, most)
            return _res(name, status=STATUS_NO_PURCHASES_LEFT, used=used, max=most)
        price = sum(costs)
        if int(row["diamond"]) < price:
            log.info("gold purchase x%d by player %d refused %d: %d diamonds needed",
                     times, pid, STATUS_NOT_ENOUGH_DIAMONDS, price)
            return _res(name, status=STATUS_NOT_ENOUGH_DIAMONDS, used=used, max=most)
        if times > 1:
            need = continue_vip(cfg)
            level = max(vip, vip_mod.level_for(int(row["vip_xp"])))
            if level < need:
                log.info("gold purchase x%d by player %d refused %d: VIP %d < %d",
                         times, pid, STATUS_VIP_LOW, level, need)
                return _res(name, status=STATUS_VIP_LOW, used=used, max=most)
        res = _res(name, status=STATUS_OK, used=used + times, max=most)
        for n in range(used + 1, used + times + 1):
            crit = _crit(vip)
            res.gold.append(_gold_paid(row, n) * crit)
            res.crit.append(crit)
        mark = len(session.outbox)
        try:
            db.spend(conn, pid, diamond=price, commit=False)
            conn.execute(
                "UPDATE players SET gold = gold + ?, buy_gold_used = buy_gold_used + ?"
                " WHERE id = ?", (sum(res.gold), times, pid),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            del session.outbox[mark:]
            raise
        fresh = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        notify.player_changed(registry, session, {
            "gold": int(fresh["gold"]), "diamond": int(fresh["diamond"]),
        })
        events.bump(conn, cfg, registry, session, pid, events.KIND_BUY_GOLD, n=times)
        log.info("player %d bought gold x%d for %d diamonds: %s crit %s (%d/%d today)",
                 pid, times, price, list(res.gold), list(res.crit), used + times, most)
        return res

    return {
        (5, 2013): sync_energy,
        (5, 2145): query_buy_energy,
        (5, 2141): buy_energy,
        (5, 2147): query_buy_gold,
        (5, 2143): buy_gold,
    }
