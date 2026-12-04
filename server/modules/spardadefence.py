"""The island war defence line-up, fallen units and records (海岛争霸,
function 20080; plan B2 Wave 12 B3): 150_2013, 150_2019, 150_2031.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 150_2013 `view/ui/guildBattle/GuildBattleMineDefence.lua:183` (a team swap,
  `{units = list}`) and `view/ui/guildBattle/GuildBattleDefenceLine.lua:517`
  (the editor's save, only when changed, else x05034, `:511-519`);
- 150_2019 `type/FunctionType.lua:1587` (`Sociaty_Battle_Atack_Layout2`,
  `{mine = scene.challengeData.mine_id}` only, `:1580-1587`): the required
  `army` never arrives, protobuf parses it as 0, and it is not read;
- 150_2031 `view/ui/guildBattle/guildBattleMyIsland/GuildBattleMyIslandPanel.lua:212`
  (`onShowRecord`, `{}`).

Fields the Lua reads:
- 150_2014 (`view/scenes/GuildBattleScene.lua:270-280`): no field. On
  status 0 it floats x05027 防守阵容保存成功 and copies the scene's
  `newDefenderList[1..21]` into `consortiaData.defenceUnits`. The 21 ints are
  per team `[angel, hero x 6]` (`GuildBattleDefenceLine.lua:495-505`:
  `changeList[(team - 1) * 7 + k + 1] = info[k]`, k = 0 the angel;
  `GuildBattleMineDefenceTeamPanel.lua:153-160`).
- 150_2020 (`GuildBattleScene.lua:224-232`): the whole Res goes to
  UI_SOCIATY_BATTLE_RES_LINE_2 as `serverData`. `GuildBattleLine.lua:53-91`
  looks a hero up in `attacker_lives` by `type == 1 and refer == entry` and
  takes `hp`, `max_hp`, `energy`, `max_energy`; a hero not listed gets its
  own full `unit.max_hp`. `compareHero` sorts `hp <= 0` last (`:46-49`).
  `GuildBattleResLine.lua:280-303` marks an angel dead when its
  `angel_entry` is in `died_angels` and then refuses to field it.
- 150_2032 (`GuildBattleMyIslandPanel.lua:421-427`, no `isRecError`): opens
  the record panel with `records` (`GuildFieldingRecordPanel.lua:21`). With
  no listener run on a non-zero status, a header refusal floats instead.

Rules: 150_2013 runs sparda.check_defence and stores the 21 ints in every
state (no fight, no mine opened). 150_2019 answers the session open on
`mine`: one ClientFightLiveUnit per dead hero (hp 0, energy 0, max_hp and
max_energy from the owned unit) and the dead angels; no session on `mine` is
334110. 150_2031 is always 333840 (O-W12-10: bots never attack, so there is
never a record; 150_2062 is never pushed).

Run 27a outcomes in docs/dev-loop.md: (a) and (b) pass, (e) pass, (f) 333840 floats, (g) both halls draw.

Codes (language.db, verified read-only 03-12-2026; no Sparda*Res has a
status field, so every refusal goes in the header): 327941 英雄不存在,
328457 女神不存在, 333569 你还没有加入一个公会, 333840 您当前无防守记录,
334110 掠夺时间已耗尽，挑战失败, 334113 阵容不合法, 338065 公会等级不足.

One transaction per handler (standing rule 9): sparda.gate, then
sparda.load(commit=False), the body, one commit; a refusal after load keeps
load's writes; on any error a rollback and the outbox trimmed to its mark.
Imports (standing rule 14): db, sparda, notify, tournament only.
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
from server.modules import notify, sparda, tournament
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.spardadefence")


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
        """The gate, then one transaction around load and
        `body(pid, now, row, s, res)`, which returns (status, why) to refuse;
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
            row, s, out = sparda.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            status, why = body(pid, now, row, s, res)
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

    # -- 150_2013 ---------------------------------------------------------

    def set_defence(session: Session, req):
        def body(pid, now, row, s, res):
            ints = list(req.units)
            status, why = sparda.check_defence(conn, cfg, pid, ints)
            if status:
                return status, why
            conn.execute("UPDATE sparda SET defence = ? WHERE player_id = ?",
                         (json.dumps([int(x) for x in ints]), pid))
            log.info("150_2013 player %d set the island defence: %s", pid, ints)
            return 0, ""

        return _run(session, "150_2013", "SpardaSetDefenseArmyRes", body)

    # -- 150_2019 ---------------------------------------------------------

    def query_units(session: Session, req):
        def body(pid, now, row, s, res):
            ses = sparda.session_of(row)
            mine = int(req.mine)            # req.army is not sent (Triage note 2)
            if not ses or int(ses.get("mine", 0)) != mine:
                return sparda.STATUS_TIME_UP, f"no robbing session on mine {mine}"
            dead = [int(e) for e in ses.get("dead_heroes", [])]
            for u in tournament.own_units(registry, cfg, conn, pid,
                                          {"heros": dead, "angel": 0}):
                live = M("ClientFightLiveUnit")(
                    type=int(u.type), refer=int(u.refer), hp=0, energy=0,
                    max_hp=int(u.unit.max_hp), max_energy=int(u.unit.max_energy))
                fill_required(live)
                res.attacker_lives.append(live)
            res.died_angels.extend(int(e) for e in ses.get("dead_angels", []))
            return 0, ""

        return _run(session, "150_2019", "SpardaQueryUnitsRes", body)

    # -- 150_2031 ---------------------------------------------------------

    def records(session: Session, req):
        def body(pid, now, row, s, res):
            return sparda.STATUS_NO_RECORD, "no defence records (O-W12-10)"

        return _run(session, "150_2031", "SpardaDefenseRecordsRes", body)

    return {
        (150, 2013): set_defence,
        (150, 2019): query_units,
        (150, 2031): records,
    }
