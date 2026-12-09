"""The crusade 战功 ranking and the round statistics (公会争霸 GVG, function
60030; plan B2 Wave 14 B5): 152_2009 and 152_2013.

Live senders (standing rule 13; paths under .stock/assets/scripts/app/game/):
- 152_2009 `view/ui/GVGMapUI.lua:154` (map button 2, `{}`) and
  `view/ui/crossServerGvG/gvgRank/GVGRankTopView.lua:101` (only when the view
  was opened without a `rankList`, `:94`);
- 152_2013 `view/ui/GVGMapUI.lua:896` (the 统计 button, drawn in End and
  Rest, `:867, :884-899`: in Rest for everyone, since `noFightShow` is false
  at state 0, `:864`; in End only when the guild joined).

Fields the Lua reads (paths under view/ui/):
- 152_2010 → `GVGMapUI.lua:529, 722-731` opens `GVGRankPanel` with the Res;
  `crossServerGvG/gvgRank/GVGRankTopView.lua:107-128`: `my_rank` (nil or
  <= 0 shows w10033 无, `:116-121`) after gvg002007; `rankList` empty or nil
  shows b00055 (`gvgRank/GVGRankTop.lua:32, 137-145`); each row
  (`gvgRank/GVGRankTopRow.lua:67-113`): `rank` (`:69`), `name` (`:84`),
  `guild_name` ("" shows b00087, `:91-93`), `rank_value_2` under 击杀数
  (`:104`), `rank_value_1` under the last column (`:113`; gvg002005).
  `my_rank_value_*` are not read.
- 152_2014 → `GVGMapUI.lua:531, 733-743` opens `GVGFightResultPanel`;
  `crossServerGvG/gvgFightResult/GVGFightResultView.lua:50-69` reads, for
  both `my_account` and `defence_account`, the seven `*_score` and
  `*_score_max` (each drawn as `score/max` bar, `GVGFightResultRow.lua:43-64`)
  and `last_fight_time` (`:256-286`: <= 0 shows w10033 无, else os.date);
  `:103-119, 204` read `guild_name` and `my_account.fight_result` (the win
  badge's side). The total is the sum of the seven scores (`:212-215`).

Rules (O-W14-8, O-W14-11, O-W14-12; pre-flight 07-12-2026):
- Every handler checks crusade.gate first (header refusal, no load), then one
  transaction (standing rule 9): crusade.load(commit=False), mail_arrived
  when it settled, the body, one commit; a refusal after load commits load's
  writes; on any error a rollback and the outbox trimmed to its mark.
- 152_2009 answers in every state. The list is crusade.ranking (Wave 17
  B6a, O-W17-8): the player when the round's 战功 > 0 and the bot members
  whose simulated attacks earned 战功, by 战功 then kills; `my_rank` is the
  player's place, 0 when not listed. Outside Rest it reads the current
  round's row; in Rest it reads `last`, the finished round snapshotted at the
  round roll.
- 152_2013 in Rest reads `last` and refuses 338085 only when there is no
  last round to show; outside Rest a player not joined in this round refuses
  338085. `my_account` holds the scores and maxima of crusade.scores,
  `fight_result` = guild_point > the bots' (a tie loses), `last_fight_time`, the own guild's name;
  `defence_account` (GVGFightResultView.lua:50-69, 103-119: the right-hand
  side, the bot guild) holds the bots' scores on the own camp and its maxima,
  the opposite result, the bots' last attack time and the bot guild's name.
- `last` is shown only when its `round` is the round right before the
  current one (decided for both handlers alike): a player who joined a round
  and came back weeks later gets that round snapshotted into `last` by the
  round roll, and showing it then as last week's result would be wrong. A
  stale `last` is treated as no last round: an empty rank list (152_2009),
  338085 (152_2013).
- Outside Rest the stored row must be the current round's (load leaves a
  newer stored round alone when the clock moved back); otherwise the player
  counts as not joined / unranked.

Codes (language.db, verified read-only 07-12-2026): 327957 未满足此玩法的等级,
333569 你还没有加入一个公会, 338065 公会等级不足 (the gate), 338085
您的公会没有参与本轮公会争霸.

Run 29a (A1, rows (b) and (h)) has not been run: built on the plan's
defaults (Wave 14 B5 brief, 07-12-2026).

Imports (standing rule 14): db, crusade and notify only of the server modules;
no gve, hero, bots, tournament, login, sparda* or other crusade* module.
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date, timedelta

from server import db
from server.config import Config
from server.modules import crusade, notify
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.crusaderank")

ROAD_FIELDS = ("top", "mid", "bot")   # CrusadeClientAccountInfo road_*/angel_* by road 1-3


def _dmy(iso: str) -> str:
    y, m, d = str(iso).split("-")
    return f"{d}-{m}-{y}"


def previous_round(round_name: str) -> str:
    """The ISO Monday of the round before `round_name` (O-W14-1: weekly)."""
    return (date.fromisoformat(round_name) - timedelta(days=7)).isoformat()


def last_round(row, c: crusade.Cycle) -> dict:
    """The stored `last` snapshot when it is the round right before `c`'s
    and was joined, else {} (a snapshot weeks old is not last week's)."""
    if row is None:
        return {}
    last = json.loads(row["last"] or "{}")
    if not last or not int(last.get("joined", 0)):
        return {}
    if str(last.get("round", "")) != previous_round(c.round):
        return {}
    return last


def current_round(row, c: crusade.Cycle) -> dict:
    """The current round's facts in the shape of `last` (its `battle` in
    place of `scores`) when the stored row is this round's and joined, else
    {}."""
    if row is None or str(row["round"]) != c.round or not int(row["joined"]):
        return {}
    battle = crusade.battle_of(row)
    own = crusade.own_of(battle)
    return {"round": c.round, "joined": 1, "number": int(row["number"]),
            "enemy": str(crusade.enemy_of(row).get("name", "")),
            "guild_point": crusade.guild_point(battle), "exploit": int(row["exploit"]),
            "kills": int(row["kills"]), "last_fight": int(row["last_fight"]),
            "battle": battle, "bot_point": crusade.guild_point(own),
            "bot_last_fight": int(own.get("last", 0)) if own else 0,
            "bots": crusade.bot_ranking_rows(crusade.enemy_of(row), own)}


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

    def _run(session: Session, what: str, res_name: str, body):
        """The crusade gate, then one transaction around load and
        `body(pid, now, row, c, res)`, which returns (status, why) to refuse;
        the load's own writes are kept on a refusal (spardaworld._run's
        pattern, plan B2 Wave 14 Architecture)."""
        if session.player_id is not None:
            pid = int(session.player_id)
        else:
            pid = int(db.find_player(conn, settings.username)["id"])
        now = int(now_of())
        res = M(res_name)()
        status, why = crusade.gate(conn, cfg, pid)
        if status:
            session.reply_status = status
            log.info("%s for player %d refused %d: %s", what, pid, status, why)
            fill_required(res)
            return res
        mark = len(session.outbox)
        try:
            row, c, out = crusade.load(registry, conn, cfg, pid, now, commit=False)
            if out["mails"]:
                notify.mail_arrived(registry, session)
            crusade.queue_bot_pushes(registry, conn, pid, session, row, out["bot"])
            status, why = body(pid, now, row, c, res)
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

    def _round_of(row, c) -> dict:
        """Rest: the last round (if it is last week's); else this round."""
        return last_round(row, c) if c.state == crusade.REST else current_round(row, c)

    def _scores(rnd: dict) -> dict:
        if "scores" in rnd:
            return rnd["scores"]
        return crusade.scores(cfg, rnd["battle"])

    def _bot_scores(rnd: dict) -> dict:
        if "bot_scores" in rnd:
            return rnd["bot_scores"]
        if "battle" in rnd:
            return crusade.scores(cfg, crusade.own_of(rnd["battle"]))
        return crusade.scores(cfg, {})          # a `last` from before Wave 17

    def _guild_name(pid: int) -> str:
        g = crusade.own_guild(conn, pid)
        return str(g["name"]) if g is not None else ""

    # -- 152_2009 ---------------------------------------------------------

    def query_rank(session: Session, req):
        def body(pid, now, row, c, res):
            rnd = _round_of(row, c)
            exploit = int(rnd.get("exploit", 0))
            kills = int(rnd.get("kills", 0))
            rows = crusade.ranking(exploit, kills, rnd.get("bots", []))
            owner = crusade.player_owner(conn, pid)
            for n, r in enumerate(rows, 1):
                if r["player"]:
                    name, guild, guid = owner["name"], _guild_name(pid), pid
                else:
                    name, guild = r["name"], str(rnd.get("enemy", ""))
                    guid = crusade.bots.BOT_OBJ_BASE + int(r["rank"])
                e = res.rankList.add(rank=n, name=name, guild_name=guild,
                                     rank_value_1=int(r["exploit"]),
                                     rank_value_2=int(r["kills"]), rank_value_3=0,
                                     rank_value_4=0)
                e.guid.CopyFrom(crusade.uint64(registry, guid))
                fill_required(e)
            res.my_rank = crusade.player_rank(rows)
            res.my_rank_value_1, res.my_rank_value_2 = exploit, kills
            res.my_rank_value_3 = res.my_rank_value_4 = 0
            log.info("152_2009 player %d: state %d, round %s, rank %d, 战功 %d, kills %d",
                     pid, c.state, _dmy(str(rnd.get("round", c.round))), res.my_rank,
                     exploit, kills)
            return 0, ""
        return _run(session, "152_2009", "CrusadeQueryRankRes", body)

    # -- 152_2013 ---------------------------------------------------------

    def _account(target, sc: dict, win: bool, last_fight: int, name: str) -> None:
        target.fight_result = bool(win)
        target.crystal_score, target.crystal_score_max = (int(x) for x in sc["crystal"])
        for k, road in enumerate(ROAD_FIELDS):
            score, top = sc["roads"][k]
            setattr(target, f"road_{road}_score", int(score))
            setattr(target, f"road_{road}_score_max", int(top))
            score, top = sc["angels"][k]
            setattr(target, f"angel_{road}_score", int(score))
            setattr(target, f"angel_{road}_score_max", int(top))
        target.last_fight_time = max(0, int(last_fight))
        target.guild_name = str(name)
        fill_required(target)

    def query_account(session: Session, req):
        def body(pid, now, row, c, res):
            rnd = _round_of(row, c)
            if not rnd:
                why = ("no last round to show" if c.state == crusade.REST
                       else "not joined in this round")
                return crusade.STATUS_NOT_JOINED, why
            win = int(rnd["guild_point"]) > int(rnd.get("bot_point", 0))   # a tie loses
            _account(res.my_account, _scores(rnd), win, rnd["last_fight"], _guild_name(pid))
            # the bot guild's attacks on the own camp (O-W17-8)
            _account(res.defence_account, _bot_scores(rnd), not win,
                     int(rnd.get("bot_last_fight", 0)), rnd["enemy"])
            log.info("152_2013 player %d: state %d, round %s, guild point %d, %s", pid,
                     c.state, _dmy(str(rnd["round"])), int(rnd["guild_point"]),
                     "win" if win else "loss")
            return 0, ""
        return _run(session, "152_2013", "CrusadeQueryAccountRes", body)

    return {
        (152, 2009): query_rank,
        (152, 2013): query_account,
    }
