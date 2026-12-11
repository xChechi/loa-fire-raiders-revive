"""Peak PvP morale and red packets (巅峰跨服赛 鼓舞 / 红包; plan B2 Wave 11 B3):
153_2021, 153_2023, and the pushes 153_2032 / 153_2034.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/
view/ui/crossServerPVP/):
- 153_2021 `CrossServerPVPUICtrl.lua:73` ({query 1}, the 鼓舞 button, shown
  only while the player is still in, `panelFalfMatch/CSPVPFalfMatch.lua:
  652-679, 741-764`, `panelFinals/CSPVPFinals.lua:409-426`);
  `CSPVPAddMoralePanel.lua:210` ({query 2}, after its own checks
  `isCanMorale` :226-237: morale < morale_max, morale_diamond <= diamond),
  `:217` ({query 3} auto on), `:220` ({query 4} auto off). The auto box is
  shown only at vip >= variables AUTO_INSPIRE_VIP (`:158-176, 239-244`).
- 153_2023 `panelFalfMatch/render/CSPVPFalfMatchMember.lua:140` ({owner,
  final false}, only when `get_red_packet == true`); `CSPVPFinals.lua:219,
  236` ({owner = elimination_final_info.player1/2, final true}).

Fields the Lua reads:
- 153_2022 (`CrossServerPVPUICtrl.lua:212-218`): opens or refreshes the
  panel and dispatches EVENT_MORALE_CHANGE with `morale`, `morale_max`;
  `CSPVPAddMoralePanel:update` (:156-185) reads `morale` (h13049),
  `morale_diamond` (the price label) and `flag` (1 = auto box ticked).
- 153_2024 (`CrossServerPVPUICtrl.lua:225-232`): `MMDropRewardPanel.new(nil,
  prizeEntries[1].refer)`, so the first entry's `refer` is the drop id.
- 153_2032 (`:289-317`): `player1` (owner), `district1`, `rest`, `amount`;
  `player2`/`district2` == own id/district marks it as the player's grab.
- 153_2034 (`:319-338`): the message as is (`owner`, `catalog`, `amount`,
  `rest`, `district`) to the half and finals panels.

Run 26a (docs/dev-loop.md §7, rows c-d): a grab showed drop 902100's float
(Diamonds 90, Hero Breakthrough Stone 6, Large EXP Flask 6) and the counter
dropped to 4/5 after 153_2032; the morale label followed 153_2022/153_2034;
`153_2023 {owner 2000001000, final true}` arrived decodable (the bot id is
below 2^32). The probe charged nothing for inspire; this module charges.

Rules (O-W11-5, O-W11-6): 153_2021 answers in states 3-6; inspire (query 2)
only in 3-5 for a qualifier still in the bracket, +MAGIC_PLAYOFF_INSPIRE[1]
morale up to [0], at magic.inspire_price diamonds; each inspire adds
PACKETS_PER_INSPIRE packets to the player's own cell (catalog 2 in state 5,
else 1). Auto-inspire (O-W20-10): query 3 settles VIP first (vip.settle) and
refuses below AUTO_INSPIRE_VIP, else stores magic.auto_inspire = 1; query 4
stores 0 at any VIP; every answer's `flag` is the stored flag. magic.load
then fills morale before each knock-out round (magic._auto_inspire), and a
load that bought inspires pushes the new diamond balance. 153_2023 answers
in states 3-6; a grab pays drop 902100 once per owner per catalog.

Codes (language.db, verified read-only 03-12-2026; no Magic*Res has a
status, so all go in the header through session.reply_status): 327681
系统内部错误, 327938 钻石不足, 327951 VIP等级不足, 327957 未满足此玩法的等级,
327986 不可以打开自己发的红包, 338128 淘汰赛未开启, 338130 跨服巅峰赛红包已经领取过,
338131 跨服巅峰赛没有红包可以领取, 338133 玩家士气已达上限, 338134 未进入淘汰赛.

Imports (standing rule 14): magic, item, drops, notify, vip, db; no login, arena,
toparena, memory or tour* handler module.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable

from server import db
from server.config import Config
from server.modules import drops, item, magic, notify, vip
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.magicmorale")

QUERY, INSPIRE, AUTO_ON, AUTO_OFF = 1, 2, 3, 4      # CSPVPAddMoralePanel.lua:210-220
KO_STATES = (magic.STATE_KO_PREP, magic.STATE_KO, magic.STATE_FINAL_PREP, magic.STATE_FINAL)
INSPIRE_STATES = (magic.STATE_KO_PREP, magic.STATE_KO, magic.STATE_FINAL_PREP)

_default_rng = random.SystemRandom()


def _auto_vip(cfg: Config) -> int:
    raw = cfg.variable(magic.AUTO_INSPIRE_VIP_KEY)
    if raw in (None, ""):
        raise KeyError(f"variables.{magic.AUTO_INSPIRE_VIP_KEY} is missing")
    return int(float(raw))


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    rng: random.Random | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time
    rand = rng or _default_rng
    M = registry.message_class

    def _player(session: Session):
        if session.player_id is not None:
            return conn.execute(
                "SELECT * FROM players WHERE id = ?", (int(session.player_id),)
            ).fetchone()
        return db.find_player(conn, settings.username)

    def _diamond(pid: int) -> int:
        return int(conn.execute("SELECT diamond FROM players WHERE id = ?", (pid,)).fetchone()[0])

    def _run(session: Session, what: str, res_name: str, body):
        """The level gate, then one transaction around magic.load and
        `body(pid, now, player, row, ed, s, res)`, which returns (status, why)
        to refuse; the load's own writes are kept on a refusal."""
        player = _player(session)
        pid, now = int(player["id"]), int(now_of())
        res = M(res_name)()
        if int(player["level"]) < cfg.function_unlock(magic.FUNCTION):
            session.reply_status = magic.STATUS_LEVEL_LOW
            log.info("%s for player %d refused %d: level %d", what, pid,
                     magic.STATUS_LEVEL_LOW, int(player["level"]))
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, ed, out = magic.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            if out["inspired"]:
                notify.player_changed(registry, session, {"diamond": _diamond(pid)})
            s = magic.season(cfg, now)
            status, why = body(pid, now, player, row, ed, s, res)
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

    # -- 153_2021 ---------------------------------------------------------

    def inspire(session: Session, req):
        def body(pid, now, player, row, ed, s, res):
            query = int(req.query)
            if s.state not in KO_STATES:
                return magic.STATUS_KO_CLOSED, f"state {s.state}"
            if query not in (QUERY, INSPIRE, AUTO_ON, AUTO_OFF):
                return magic.STATUS_INTERNAL, f"query {query}"
            if query == AUTO_ON:
                level = vip.settle(conn, pid, commit=False)[0]
                if level < _auto_vip(cfg):
                    return magic.STATUS_VIP_LOW, f"vip {level}, auto inspire"
            if query in (AUTO_ON, AUTO_OFF):
                conn.execute("UPDATE magic SET auto_inspire = ? WHERE player_id = ?",
                             (1 if query == AUTO_ON else 0, pid))
                row = conn.execute("SELECT * FROM magic WHERE player_id = ?",
                                   (pid,)).fetchone()
                log.info("153_2021 player %d auto-inspire %s", pid,
                         "on" if query == AUTO_ON else "off")
            if query == INSPIRE:
                if s.state not in INSPIRE_STATES:
                    return magic.STATUS_KO_CLOSED, f"inspire in state {s.state}"
                if ed is None or not magic.still_in(ed, pid, now):
                    return magic.STATUS_NOT_IN_KO, "not qualified or knocked out"
                cap = magic.morale_max(cfg)
                if int(row["morale"]) >= cap:
                    return magic.STATUS_MORALE_FULL, f"morale {int(row['morale'])} of {cap}"
                price = magic.inspire_price(cfg, int(row["morale"]))
                if _diamond(pid) < price:
                    return magic.STATUS_NO_DIAMOND, f"{_diamond(pid)} of {price} diamonds"
                db.spend(conn, pid, diamond=price, commit=False)
                conn.execute(
                    "UPDATE magic SET morale = MIN(?, morale + ?), inspires = inspires + 1"
                    " WHERE player_id = ?", (cap, magic.morale_step(cfg), pid))
                row = conn.execute("SELECT * FROM magic WHERE player_id = ?",
                                   (pid,)).fetchone()
                catalog = (magic.CATALOG_FINAL if s.state == magic.STATE_FINAL_PREP
                           else magic.CATALOG_KO)
                packets = magic.PACKETS_PER_INSPIRE * int(row["inspires"])
                notify.player_changed(registry, session, {"diamond": _diamond(pid)})
                push = M("MagicSendRedPacketNotify")(
                    owner=pid, catalog=catalog, amount=packets,
                    rest=magic.packets_rest(row, ed, pid, catalog), district=magic.DISTRICT)
                fill_required(push)
                session.queue(153, 2034, push)
                log.info("153_2021 player %d paid %d, morale %d, %d packets in catalog %d",
                         pid, price, int(row["morale"]), packets, catalog)
            res.morale = int(row["morale"])
            res.morale_diamond = magic.inspire_price(cfg, int(row["morale"]))
            res.morale_max = magic.morale_max(cfg)
            res.query = query
            res.flag = int(row["auto_inspire"])
            return 0, ""

        return _run(session, "153_2021", "MagicInspireRes", body)

    # -- 153_2023 ---------------------------------------------------------

    def red_packet(session: Session, req):
        def body(pid, now, player, row, ed, s, res):
            owner = int(req.owner)
            catalog = magic.CATALOG_FINAL if bool(req.final) else magic.CATALOG_KO
            if s.state not in KO_STATES or ed is None:
                return magic.STATUS_KO_CLOSED, f"state {s.state}"
            if owner == pid:
                return magic.STATUS_OWN_PACKET, "own packet"
            if owner not in magic.packet_carriers(ed, catalog):
                return magic.STATUS_NO_PACKET, f"owner {owner} carries none in catalog {catalog}"
            key = f"{catalog}:{owner}"
            grabbed = json.loads(row["grabbed"] or "[]")
            if key in grabbed:
                return magic.STATUS_PACKET_TAKEN, f"{key} grabbed"
            amount = magic.packets_rest(row, ed, owner, catalog)
            conn.execute("UPDATE magic SET grabbed = ? WHERE player_id = ?",
                         (json.dumps(grabbed + [key]), pid))
            drop = magic.packet_drop(cfg)
            prizes = drops.as_triples(drops.roll(cfg, drop, rand))
            changed = item.grant_prizes(conn, cfg, pid, prizes, commit=False)
            row = conn.execute("SELECT * FROM magic WHERE player_id = ?", (pid,)).fetchone()
            item.announce(registry, session, changed)
            notify.items_changed(registry, session, changed["items"])
            notify.player_changed(registry, session, {
                "gold": changed["gold"], "diamond": changed["diamond"],
                "energy": changed["energy"]})
            entry = res.prizeEntries.add()
            entry.category, entry.refer, entry.amount = 0, drop, 1
            push = M("MagicGetRedPacketNotify")(
                player1=owner, player2=pid, catalog=catalog, amount=amount,
                rest=magic.packets_rest(row, ed, owner, catalog),
                district1=magic.DISTRICT, district2=magic.DISTRICT)
            fill_required(push)
            session.queue(153, 2032, push)
            log.info("153_2023 player %d grabbed %s (drop %d): %s", pid, key, drop, prizes)
            return 0, ""

        return _run(session, "153_2023", "MagicRedPacketRes", body)

    return {
        (153, 2021): inspire,
        (153, 2023): red_packet,
    }
