"""Hero chronicles (英雄编年史, function 10460, level 64), plan B2 Wave 4, task B3.

Step 1, what the client reads (`.stock/assets/scripts/app/game/…`, read-only):

- Books. RecallChapterListUI.lua:54 sends 5_2673 {}; :109-139 reads
  MemoryStartRes `id[]`, `star_amount[k]` paired with `id[k]`, and a flat
  `box_state` of 8 per book addressed by book id ((id-1)*8+1 .. id*8,
  :121-129), so every book is sent, in id order. `last_open` is read by no
  Lua (:111 commented). Box state 0 = not reached, 1 = claimable (red point,
  :146-153), 2 = taken (RecallAwardListUI.lua:51, 68).
- Book lock: book n opens when book n-1 holds memory_chapter_info.unlock_star
  (5) of the previous book (recall/RecallChapterItem.lua:193-197 isOpen =
  lastStar >= lastData.unlock_star; RecallChapterListUI.lua:184-198).
- Chapters. RecallLevelListUI.lua:82 sends 5_2675 {entry = book id};
  :291-322 reads `time` (absolute end of the cooldown: RecallLevelDetailUI.
  lua:281 counts time - now), `is_cd`, `state[]` per chapter in args1 order
  (the client's own query, :54-55), `box[]` (the 8 box states of that book,
  passed as flagList to RecallAwardListUI, :530-533) and `star_amount`.
- The state: `state[k]` is a COUNT, the difficulties of chapter k cleared
  (0..3), not a bitmask: star k is lit when state >= k (recall/
  RecallLevelItem.lua:171-176; the bitmask reading 1/3/7 is commented out,
  RecallLevelListUI.lua:307-318). Chapter k is locked while chapter k-1 has
  state < 1 (RecallLevelItem.lua:152-155); difficulty d > 1 needs state >=
  d-1 (RecallLevelListUI.lua:821-827). Difficulties clear in order, so the
  count is the number of difficulties whose group mask is full.
- Difficulty. 5_2677 {entry = chapter} (RecallLevelListUI.lua:971) ->
  `result[d]` the group bitmask of difficulty d = stage_info.idx (:429,
  RecallLevelDetailUI.lua:170-177, 219-221: bit k = group k beaten), the
  difficulty is passed when result equals the mask of its non-zero
  group0..2 (getStagePassFlag, RecallLevelListUI.lua:740-748), then the fight
  button becomes the sweep button (:750-758). `remaining_battle` gates the
  fight button (:439-442) and is shown over MEMORY_SWEEP_FREE_TIMES (:49-50,
  442); `buy_times` against vip_info 20190 (:42-47, 1090). `sweep_times` is
  read by no Lua (answered with the attempts used).
- Resting units. RecallLevelDetailUI.lua:253 sends 5_2693 {entry = chapter};
  :82-103 reads the string field of the difficulty (simple/common/hard for
  idx 1/2/3) as "type,entry;type,entry;" with type 1 = hero, 2 = angel
  (the format sample is the comment at :91). RecallLine.lua:28-38, 227-245
  keep them out of the line-up (x07007 休息中).
- Fight. RecallLine.lua:364-366 (manual) and :212-214 (auto) send 5_2689
  {chapter = the stage entry}, no group. :273-280 starts the fight on any
  header-status-0 answer and never reads `flag`, so the server records the
  pending stage and pays only a fight it accepted. The end is 5_2691
  {level, group (team index from 0), heroes[6], angel (the angel_entry,
  BattleFactoryRecall.lua:119-142), result}; auto sends result 1 and
  autofight true (RecallLine.lua:285-291). The Res: forceResult takes `result`
  (BattleFactoryRecall.lua:184-186); `state` is the new group mask of the
  difficulty (:191-196, passed when it equals the full mask); `cd_time`
  (absolute end, :219-221, 64-66) and `is_cd` (:222-224); `drop` is shown
  as is (:189); xp is shown only when the difficulty is passed (:154-182).
- The required hero: chapter_info.hero_req. The client forces it into the
  line-up when owned (RecallLine.lua:45-69, 91-112, x12023) and refuses the
  entry when not owned (RecallLevelListUI.lua:760-767, x12024).
- Cooldown: is_cd 1 makes the fight ask for 5_2681 (RecallLevelDetailUI.lua:
  245-249); the cd button shows only while is_cd and time left
  (:281-284). 5_2681 {} costs MEMORY_CD_RESET_CHECKPOINT_PRICE (100) (:256-261).
- Guide 14301/14302 needs nothing here beyond 5_2041. 14301 is never saved,
  by design (run 15 finding 5): the level-up panel sends function 10460's
  functions.new_player_guide_id, 14302, through setNewFunGuideId
  (MMPlayerUpgradePanel.lua:172-176, NewGuideManager.lua:232-234), and
  new_player_guide_info 14301 has is_save 0, which NewGuideManager.lua:402
  and :723 test before 5_2041. 14302's jump_id 14301 replays the talk.

Empty Res the client applies locally (Global constraints, Status), with the
client's own pre-check that this module mirrors:
- 5_2680 box: only a box in state 1 has a button (recall/RecallAwardItem.lua:
  83-119); the client marks it 2 and shows award<box> (RecallAwardListUI.lua:
  49-85).
- 5_2682 cd reset: offered only while is_cd and time left (RecallLevelDetail
  UI.lua:283-284, 245-249); the client sets time 0 and is_cd 0 (:123-129). The
  client does not check diamonds.
- 5_2684 reset of one difficulty {entry, level = idx - 1}: the button is on
  only with a group beaten and a group left (:263-279); the client zeroes
  result[idx] (:110-121).
- 5_2688 buy {entry, times}: refused by the client at buy_times >= vip_info
  20190 (x12034, RecallLevelListUI.lua:1088-1093), times clamped to the cap
  left (:1179-1182), price MMTools:getCost over MEMORY_SWEEP_BUY_PRICE
  (:1172-1177, MMTools.lua:33-54); the client adds times to remaining and
  buy_times (:1232-1241). Diamonds are only coloured, not checked.
- 5_2686 sweep is not empty (drops), but the client takes the chosen count off
  remaining_battle on any answer (:154-175). Its pre-checks: the difficulty
  passed (:750-758), energy >= times x stage energy (:1193-1202), times <=
  remaining (:1217-1220, 1204-1208).

Rules (O-W4-12 default): remaining_battle = MEMORY_SWEEP_FREE_TIMES + bought -
used per chapter per day (05:00, db.day_key(5), memory_chapters.day); a WON
fight or each sweep uses one; a lost fight uses none and adds
MEMORY_CD_GET_CHECKPOINT_TIME (300, "每次失败的冷却时间") to players.memory_cd
(seconds piled up at players.memory_cd_at). The cooldown drains one second a
second; while the pile last written reached MEMORY_CD_MAX_TIME (1800,
"累计多少CD不让战斗") and has not drained, is_cd is 1 and fights are refused.
A group win sets its bit and rests its units for that difficulty; the win that
fills the mask clears the difficulty and pays, as level_out does for a stage,
the stage's visible_drops + invisible_drops (all category 20), its gold,
player_xp, unit_xp and angel_xp, and spends its energy (once per clear, as the
sweep pays per clear); the resting list of that difficulty empties. A fielded
resting unit (336009) or a missing hero_req (338078) pays nothing.

No Memory*Res has a `status` field (allProtos.proto:11023-11232), so every
refusal changes nothing, logs a WARNING with its language.db code and
answers the current state. Codes (language.db, table language):
327957 未满足此玩法的等级, 338026 英雄回忆录不存在, 328193 关卡未开启,
328194 关卡不可重复刷, 328196 没有进入关卡, 327939 体力不足, 338024 挑战次数不足,
331009 战斗冷却中, 338078 指定英雄未上阵, 336009 这位英雄/女神正在休息中，不可出战,
336013 数据异常,; commit 2: 327938 钻石不足, 331010 没有战斗冷却, 338021
购买次数已经达到上限, 336011 当前未击败任何对手，无需重置, 336008 宝箱已经领过了,
328197 星级不够.

Commit 2 rules: 5_2683 {entry, level 0..2} empties one partly beaten
difficulty's mask and resting list, free and unlimited (no variable names a
cost or a cap). 5_2681 clears the whole cooldown for
MEMORY_CD_RESET_CHECKPOINT_PRICE diamonds. 5_2685 {entry, check_point_entry,
times} sweeps a cleared difficulty: per time it pays what the clearing fight
pays except hero and angel xp (MemorySweepRes has no field for them, as the
campaign sweep), costs times x stage energy and uses `times` attempts.
5_2687 {entry, times} buys attempts for one chapter at the
MEMORY_SWEEP_BUY_PRICE tier of each purchase (MMTools:getCost =
godtower.tier_price per purchase), capped per chapter per day by vip_info
20190. 5_2679 {box 0..7, entry = book} pays the book's award<box> once its
stars reach req<box>.

5_2697 MemoryGetAllBoxesReq has no Lua sender and is not handled.

Red point (run 15 finding 3): RecallLevelListUI.lua:272 and RecallAwardListUI.
lua:79 write g_roleData.btnDataManager.serverGetAlertAry[19], an array the
client creates only when a 5_2008 ident-10 notify arrives (GameBtnDataManager.
lua:42-54 via GameToolsBtnPanel.lua:634-644). The main-city panel asks for it
with 5_2039 SyncRedPointReq from its ctor and every 60 s (GameToolsBtnPanel.
lua:102-120); 5_2039 has no Res. So this module answers 5_2039 with that
notify: slot 19 (notifyAry 回忆录, GameToolsBtnPanel.lua:58, drawn on the
RECALL button at :838-839) is 1 while any book holds a box in state 1, else 0.
The same notify carries slot 14 (notifyAry 七日活动, GameToolsBtnPanel.lua:53,
drawn on the city carnival button at :822-823) from carnival.slot (plan B2
Wave 10 B5, O-W10-9): 1 while a done task of an open day is unclaimed, else
0, and omitted without a carnival row or after its end. The client fills the
other slots with 0 (and forces 50-52 to 1 itself, :721-724). After a win or a
box the client sets slot 19 on its own (the two lines above). After the
ident-10 push the poll queues 153_2026 MagicSeasonRes through
magic.state_push, only when the session holds a magic_state reference (set
by the 153_2001 answer) and the peak PvP state changed since it (run 26a row
(e): the login's first 5_2039 leaves before the 153_2001 answer, which would
overwrite an earlier push).

Peak PvP settlement (plan B2 Wave 11 B5, risk 9): for a player whose `magic`
row is joined (or, during sign-up, was in the previous edition, for the
auto sign-up: magic.wants_load), the poll first runs magic.load (commit=True, its own
transaction) and queues mail_arrived when it sent mails, so the 18:00 group
mail and the 21:30 playoff mail and discount arrive without a re-login. A
raise in load rolls it back and propagates before anything is queued: that
poll sends no red points and the dispatcher logs the traceback (risk 7, fail
loud).
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from typing import Callable

from server import db
from server.config import Config
from server.modules import (
    cardmaster, carnival, drops, hero, item, magic, mystery, notify, turntable, vip, wonderful,
)
from server.modules.angel import xp_notify_fields as angel_xp_fields
from server.modules.godtower import full_mask, tier_price, var_int, vip_int
from server.net.registry import Registry
from server.net.server import Handler, Session, fill_required
from server.settings import Settings

log = logging.getLogger("loa.memory")

STATUS_LEVEL = 327957           # language.db 未满足此玩法的等级
STATUS_NO_MEMORY = 338026       # language.db 英雄回忆录不存在
STATUS_LOCKED = 328193          # language.db 关卡未开启
STATUS_CLEARED = 328194         # language.db 关卡不可重复刷
STATUS_NOT_ENTERED = 328196     # language.db 没有进入关卡
STATUS_NO_ENERGY = 327939       # language.db 体力不足
STATUS_NO_ATTEMPTS = 338024     # language.db 挑战次数不足
STATUS_IN_CD = 331009           # language.db 战斗冷却中
STATUS_HERO_REQ = 338078        # language.db 指定英雄未上阵
STATUS_RESTING = 336009         # language.db 这位英雄/女神正在休息中，不可出战
STATUS_BAD_DATA = 336013        # language.db 数据异常,
STATUS_NO_DIAMOND = 327938      # language.db 钻石不足
STATUS_NO_CD = 331010           # language.db 没有战斗冷却
STATUS_BUY_MAX = 338021         # language.db 购买次数已经达到上限
STATUS_NO_RESET_NEEDED = 336011 # language.db 当前未击败任何对手，无需重置
STATUS_BOX_TAKEN = 336008       # language.db 宝箱已经领过了
STATUS_NO_STARS = 328197        # language.db 星级不够

RED_POINT_SLOT = 19             # notifyAry 回忆录, GameToolsBtnPanel.lua:58
SLOT_CARNIVAL = 14              # notifyAry 七日活动, GameToolsBtnPanel.lua:53, 822-823
SLOT_FLIP = 39                  # notifyAry 女神翻牌显示, GameToolsBtnPanel.lua:77, 986-991
SLOT_MONEY_CAT = 31             # notifyAry 招财猫显示, GameToolsBtnPanel.lua:70, 927-934
VIP_BUY_ATTEMPTS = 20190        # vip_info 回忆录每天可购买扫荡次数

FUNCTION_MEMORY = 10460         # 英雄编年史, function.unlock_level 64
CHAPTER_MEMORY = 11             # chapter_info.type of the chronicle chapters
DAY_START_HOUR = 5              # the rules text x12033 item 9, O-W3-9
DIFFICULTIES = (1, 2, 3)        # stage_info.idx: simple, common, hard
REST_KEYS = ("simple", "common", "hard")    # RecallLevelDetailUI.lua:85
BOXES = 8                       # memory_chapter_info req0..7 / award0..7
UNIT_HERO, UNIT_ANGEL = 1, 2    # RecallLevelDetailUI.lua:96-99

FLAG_OK = 0
FLAG_REFUSED = 1

PENDING_KEY = "memory_pending"


def handlers(
    registry: Registry,
    settings: Settings,
    conn: sqlite3.Connection,
    cfg: Config,
    clock: Callable[[], float] | None = None,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], Handler]:
    now_of = clock or time.time

    def _player(session: Session):
        if session.player_id is not None:
            row = conn.execute(
                "SELECT * FROM players WHERE id = ?", (session.player_id,)
            ).fetchone()
        else:
            row = db.find_player(conn, settings.username)
        if row is not None:
            session.player_id = int(row["id"])
        return row

    def _row(pid: int):
        return conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()

    def _res(name: str, **fields):
        res = registry.message_class(name)(**fields)
        fill_required(res)
        return res

    def _warn(name: str, code: int, why: str) -> None:
        log.warning("%s refused (%d): %s; no status field, answering the current state",
                    name, code, why)

    def _level_short(row) -> str | None:
        need = cfg.function_unlock(FUNCTION_MEMORY)
        if int(row["level"]) < need:
            return f"player level {row['level']} < {need}"
        return None

    # --- per-chapter records ---------------------------------------------
    def _roll_day(pid: int, now: float) -> str:
        today = db.day_key(DAY_START_HOUR, now)
        conn.execute(
            "UPDATE memory_chapters SET used = 0, bought = 0, day = ?"
            " WHERE player_id = ? AND day != ?", (today, pid, today),
        )
        conn.commit()
        return today

    def _records(pid: int) -> dict[int, dict]:
        return {
            int(r["chapter"]): {
                "result": json.loads(r["result"]), "rest": json.loads(r["rest"]),
                "used": int(r["used"]), "bought": int(r["bought"]),
            }
            for r in conn.execute(
                "SELECT * FROM memory_chapters WHERE player_id = ?", (pid,))
        }

    def _record(records: dict, chapter: int) -> dict:
        return records.get(chapter) or {
            "result": [0, 0, 0], "rest": [[], [], []], "used": 0, "bought": 0,
        }

    def _save(pid: int, chapter: int, rec: dict, today: str) -> None:
        conn.execute(
            "INSERT INTO memory_chapters (player_id, chapter, result, rest, used,"
            " bought, day) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(player_id, chapter) DO UPDATE SET result = excluded.result,"
            " rest = excluded.rest, used = excluded.used, bought = excluded.bought,"
            " day = excluded.day",
            (pid, chapter, json.dumps(rec["result"]), json.dumps(rec["rest"]),
             int(rec["used"]), int(rec["bought"]), today),
        )
        conn.commit()

    def _remaining(rec: dict) -> int:
        free = var_int(cfg, "MEMORY_SWEEP_FREE_TIMES")
        return max(0, free + int(rec["bought"]) - int(rec["used"]))

    def _passed(chapter: int, rec: dict, difficulty: int) -> bool:
        mask = full_mask(cfg.memory_stage(chapter, difficulty))
        return mask != 0 and int(rec["result"][difficulty - 1]) == mask

    def _state(chapter: int, rec: dict) -> int:
        """The chapter's `state`: difficulties cleared, 0..3."""
        return sum(1 for d in DIFFICULTIES if _passed(chapter, rec, d))

    def _book_stars(records: dict, book: int) -> int:
        return sum(
            _state(int(c["entry"]), _record(records, int(c["entry"])))
            for c in cfg.memory_chapters(book)
        )

    def _book_open(records: dict, book: int) -> bool:
        books = [int(b["id"]) for b in cfg.memory_books()]
        at = books.index(book)
        if at == 0:
            return True
        prev = cfg.memory_books()[at - 1]
        return _book_stars(records, int(prev["id"])) >= int(prev["unlock_star"] or 0)

    def _chapter_info(chapter: int):
        info = cfg.chapter(chapter)
        if info is None or int(info["type"]) != CHAPTER_MEMORY:
            return None
        return info

    def _lock_reason(records: dict, chapter: int, difficulty: int) -> str | None:
        """Why difficulty `difficulty` of `chapter` cannot be fought, or None."""
        info = _chapter_info(chapter)
        if info is None:
            return f"chapter {chapter} is not a chronicle chapter"
        book = int(info["args0"])
        if not _book_open(records, book):
            return f"book {book} is locked"
        order = [int(c["entry"]) for c in cfg.memory_chapters(book)]
        at = order.index(chapter)
        if at > 0 and _state(order[at - 1], _record(records, order[at - 1])) < 1:
            return f"chapter {chapter}: the chapter before is not cleared"
        if difficulty > 1 and _state(chapter, _record(records, chapter)) < difficulty - 1:
            return f"chapter {chapter} difficulty {difficulty}: the one before is not cleared"
        return None

    def _box_states(pid: int, records: dict, book_row) -> list[int]:
        book = int(book_row["id"])
        taken = {
            int(r["box"]) for r in conn.execute(
                "SELECT box FROM memory_boxes WHERE player_id = ? AND book = ?", (pid, book))
        }
        stars = _book_stars(records, book)
        out = []
        for k in range(BOXES):
            if k in taken:
                out.append(2)
            elif int(book_row[f"award{k}"] or 0) and stars >= int(book_row[f"req{k}"] or 0):
                out.append(1)
            else:
                out.append(0)
        return out

    # --- cooldown --------------------------------------------------------
    def _cd(row, now: float) -> tuple[int, bool]:
        """(seconds left, locked)."""
        left = max(0, int(row["memory_cd"]) - (int(now) - int(row["memory_cd_at"])))
        locked = left > 0 and int(row["memory_cd"]) >= var_int(cfg, "MEMORY_CD_MAX_TIME")
        return left, locked

    def _cd_end(row, now: float) -> int:
        left, _locked = _cd(row, now)
        return int(now) + left if left else 0

    # 5_2673 MemoryStartReq {} -> {last_open, star_amount[], box_state[], id[]}
    def books(session: Session, req):
        res = registry.message_class("MemoryStartRes")(last_open=0)
        row = _player(session)
        if row is None:
            log.warning("5_2673 before any character exists")
            fill_required(res)
            return res
        pid = int(row["id"])
        why = _level_short(row)
        if why is not None:
            _warn("5_2673", STATUS_LEVEL, why)
            fill_required(res)
            return res
        _roll_day(pid, now_of())
        records = _records(pid)
        for book_row in cfg.memory_books():
            book = int(book_row["id"])
            res.id.append(book)
            res.star_amount.append(_book_stars(records, book))
            res.box_state.extend(_box_states(pid, records, book_row))
            if _book_open(records, book):
                res.last_open = book
        fill_required(res)
        return res

    # 5_2675 MemoryCheckpointQueryReq {entry = book} -> {time, state[], box[], star_amount, is_cd}
    def chapters(session: Session, req):
        book = int(req.entry)
        res = registry.message_class("MemoryCheckpointQueryRes")(
            time=0, star_amount=0, is_cd=0)
        row = _player(session)
        if row is None:
            log.warning("5_2675 before any character exists")
            fill_required(res)
            return res
        pid, now = int(row["id"]), now_of()
        why = _level_short(row)
        book_row = next((b for b in cfg.memory_books() if int(b["id"]) == book), None)
        if why is not None:
            _warn(f"5_2675 book {book}", STATUS_LEVEL, why)
            fill_required(res)
            return res
        if book_row is None:
            _warn(f"5_2675 book {book}", STATUS_NO_MEMORY, "no such book")
            fill_required(res)
            return res
        _roll_day(pid, now)
        records = _records(pid)
        for c in cfg.memory_chapters(book):
            res.state.append(_state(int(c["entry"]), _record(records, int(c["entry"]))))
        res.box.extend(_box_states(pid, records, book_row))
        res.star_amount = _book_stars(records, book)
        res.time = _cd_end(row, now)
        res.is_cd = 1 if _cd(row, now)[1] else 0
        fill_required(res)
        return res

    # 5_2677 MemoryChooseDifficultyReq {entry = chapter}
    #   -> {result[3], sweep_times, buy_times, remaining_battle, entry}
    def difficulty(session: Session, req):
        chapter = int(req.entry)
        res = registry.message_class("MemoryChooseDifficultyRes")(
            sweep_times=0, buy_times=0, remaining_battle=0, entry=chapter)
        row = _player(session)
        if row is None:
            log.warning("5_2677 before any character exists")
            fill_required(res)
            return res
        pid = int(row["id"])
        why = _level_short(row)
        if why is not None:
            _warn(f"5_2677 chapter {chapter}", STATUS_LEVEL, why)
            fill_required(res)
            return res
        if _chapter_info(chapter) is None:
            _warn(f"5_2677 chapter {chapter}", STATUS_NO_MEMORY, "not a chronicle chapter")
            fill_required(res)
            return res
        _roll_day(pid, now_of())
        rec = _record(_records(pid), chapter)
        res.result.extend(int(v) for v in rec["result"])
        res.sweep_times = int(rec["used"])
        res.buy_times = int(rec["bought"])
        res.remaining_battle = _remaining(rec)
        fill_required(res)
        return res

    # 5_2693 MemorySmallCheckpointQueryReq {entry = chapter} -> {simple, common, hard}
    def resting(session: Session, req):
        chapter = int(req.entry)
        res = registry.message_class("MemorySmallCheckpointQueryRes")(
            simple="", common="", hard="")
        row = _player(session)
        if row is None:
            log.warning("5_2693 before any character exists")
            fill_required(res)
            return res
        if _chapter_info(chapter) is None:
            _warn(f"5_2693 chapter {chapter}", STATUS_NO_MEMORY, "not a chronicle chapter")
            fill_required(res)
            return res
        rec = _record(_records(int(row["id"])), chapter)
        for key, units in zip(REST_KEYS, rec["rest"]):
            setattr(res, key, "".join(f"{int(t)},{int(e)};" for t, e in units))
        fill_required(res)
        return res

    def _stage_of(lvl: int):
        """(stage row, chapter, difficulty) of a chronicle stage, or None."""
        stage = cfg.stage(lvl)
        if stage is None or _chapter_info(int(stage["chapter"])) is None:
            return None
        return stage, int(stage["chapter"]), int(stage["idx"])

    # 5_2689 MemoryBattleStartReq {chapter = stage entry} -> {flag}
    def start(session: Session, req):
        lvl = int(req.chapter)
        session.data.pop(PENDING_KEY, None)
        row = _player(session)
        if row is None:
            log.warning("5_2689 stage %d before any character exists", lvl)
            return _res("MemoryBattleStartRes", flag=FLAG_REFUSED)
        pid, now = int(row["id"]), now_of()
        row = db.refresh_energy(conn, cfg, row)
        today = _roll_day(pid, now)
        records = _records(pid)
        found = _stage_of(lvl)
        why = None
        if _level_short(row) is not None:
            why = STATUS_LEVEL, _level_short(row)
        elif found is None:
            why = STATUS_NO_MEMORY, f"stage {lvl} is not a chronicle stage"
        else:
            stage, chapter, diff = found
            rec = _record(records, chapter)
            lock = _lock_reason(records, chapter, diff)
            if lock is not None:
                why = STATUS_LOCKED, lock
            elif _passed(chapter, rec, diff):
                why = STATUS_CLEARED, f"difficulty {diff} of chapter {chapter} is cleared"
            elif _remaining(rec) <= 0:
                why = STATUS_NO_ATTEMPTS, f"chapter {chapter} has no attempt left today"
            elif _cd(row, now)[1]:
                why = STATUS_IN_CD, f"cooldown {_cd(row, now)[0]} s left"
            elif int(row["energy"]) < int(stage["energy"] or 0):
                why = STATUS_NO_ENERGY, f"needs {stage['energy']} energy, has {row['energy']}"
        if why is not None:
            _warn(f"5_2689 stage {lvl} for player {pid}", *why)
            return _res("MemoryBattleStartRes", flag=FLAG_REFUSED)
        session.data[PENDING_KEY] = lvl
        log.info("5_2689 stage %d entered by player %d (day %s)", lvl, pid, today)
        return _res("MemoryBattleStartRes", flag=FLAG_OK)

    def _answer_end(res, pid: int, now: float):
        row = _row(pid)
        res.owner.refer = pid
        res.owner.level = int(row["level"])
        res.owner.xp = int(row["xp"])
        res.cd_time = _cd_end(row, now)
        res.is_cd = 1 if _cd(row, now)[1] else 0
        fill_required(res)
        return res

    # 5_2691 MemoryBattleEndReq {level, group, heroes, angel, result}
    #   -> MemoryBattleEndRes {owner, angel, heroes, drop, result, cd_time, state, is_cd}
    def end(session: Session, req):
        lvl, group = int(req.level), int(req.group)
        res = registry.message_class("MemoryBattleEndRes")(result=0, state=0)
        row = _player(session)
        if row is None:
            log.warning("5_2691 stage %d before any character exists", lvl)
            fill_required(res)
            return res
        pid, now = int(row["id"]), now_of()
        today = _roll_day(pid, now)
        found = _stage_of(lvl)
        if found is None:
            _warn(f"5_2691 stage {lvl}", STATUS_NO_MEMORY, "not a chronicle stage")
            return _answer_end(res, pid, now)
        stage, chapter, diff = found
        records = _records(pid)
        rec = _record(records, chapter)
        res.state = int(rec["result"][diff - 1])
        if session.data.get(PENDING_KEY) != lvl:
            _warn(f"5_2691 stage {lvl} for player {pid}", STATUS_NOT_ENTERED,
                  "no accepted 5_2689 on this session, paying nothing")
            return _answer_end(res, pid, now)
        session.data.pop(PENDING_KEY)

        heroes = [int(e) for e in req.heroes if int(e)]
        angel = int(req.angel)
        if int(req.result) <= 0:
            left, _locked = _cd(row, now)
            conn.execute(
                "UPDATE players SET memory_cd = ?, memory_cd_at = ? WHERE id = ?",
                (left + var_int(cfg, "MEMORY_CD_GET_CHECKPOINT_TIME"), int(now), pid),
            )
            conn.commit()
            log.info("5_2691 stage %d group %d lost by player %d", lvl, group, pid)
            return _answer_end(res, pid, now)

        mask = int(rec["result"][diff - 1])
        columns = ("group0", "group1", "group2")
        rest = rec["rest"][diff - 1]
        resting = [e for e in heroes if [UNIT_HERO, e] in rest]
        if angel and [UNIT_ANGEL, angel] in rest:
            resting.append(angel)
        need = int(_chapter_info(chapter)["hero_req"] or 0)
        why = None
        if not 0 <= group < len(columns) or not int(stage[columns[group]] or 0):
            why = STATUS_BAD_DATA, f"stage {lvl} has no group {group}"
        elif mask & (1 << group):
            why = STATUS_BAD_DATA, f"group {group} of stage {lvl} is already beaten"
        elif resting:
            why = STATUS_RESTING, f"resting unit(s) {resting} fielded"
        elif need and need not in heroes:
            why = STATUS_HERO_REQ, f"chapter {chapter} needs hero {need} in the line-up"
        if why is not None:
            _warn(f"5_2691 stage {lvl} group {group} for player {pid}", *why)
            return _answer_end(res, pid, now)

        mask |= 1 << group
        cleared = mask == full_mask(stage)
        rec["result"][diff - 1] = mask
        rec["used"] = int(rec["used"]) + 1
        if cleared:
            rec["rest"][diff - 1] = []
        else:
            rest += [[UNIT_HERO, e] for e in heroes if [UNIT_HERO, e] not in rest]
            if angel and [UNIT_ANGEL, angel] not in rest:
                rest.append([UNIT_ANGEL, angel])
        rolled: list = []
        granted = None
        gold = int(stage["gold"] or 0)
        if cleared:
            rolled = (drops.roll(cfg, int(stage["visible_drops"] or 0), rng=rng)
                      + drops.roll(cfg, int(stage["invisible_drops"] or 0), rng=rng))
            prizes = drops.as_triples(rolled)
            if gold:
                prizes.append((item.CATEGORY_GOLD, 0, gold))
            try:
                granted = item.grant_prizes(conn, cfg, pid, prizes)
            except Exception:
                # grant_prizes vets before it writes: nothing is paid, so the
                # client's retry may replay.
                session.data[PENDING_KEY] = lvl
                raise
        try:
            _save(pid, chapter, rec, today)
            xp_change = None
            hero_xp: list = []
            angel_xp = None
            if cleared:
                cost = int(stage["energy"] or 0)
                db.spend_energy(conn, pid, cost)
                mystery.on_energy_spent(conn, cfg, registry, session, pid, cost,
                                        rng=rng, now=now)
                xp_change = db.add_player_xp(conn, cfg, pid, int(stage["player_xp"] or 0))
                hero_xp = db.add_hero_xp(conn, cfg, pid, heroes, int(stage["unit_xp"] or 0))
                angel_xp = db.add_angel_xp(conn, cfg, pid, angel, int(stage["angel_xp"] or 0))
        except Exception:
            log.error("5_2691 stage %d: prizes %s granted to player %d but a later write "
                      "failed", lvl, drops.as_triples(rolled), pid, exc_info=True)
            raise

        res.result = 1
        res.state = mask
        for entry, hlevel, hxp in hero_xp:
            client_xp = res.heroes.add()
            client_xp.refer, client_xp.level, client_xp.xp = entry, hlevel, hxp
        if angel_xp is not None:
            res.angel.refer = angel
            res.angel.level, res.angel.xp = angel_xp
        if cleared:
            for prize in drops.to_prize_entries(registry, rolled):
                res.drop.add().CopyFrom(prize)
            if gold:
                gold_entry = res.drop.add()
                gold_entry.category, gold_entry.refer, gold_entry.amount = (
                    item.CATEGORY_GOLD, 0, gold)
            item.mark_converted(res.drop, granted)
            item.announce(registry, session, granted)
            notify.items_changed(registry, session, granted["items"])
            fresh = _row(pid)
            notify.player_changed(registry, session, {
                "gold": int(fresh["gold"]), "diamond": int(fresh["diamond"]),
                "xp": int(fresh["xp"]), "level": int(fresh["level"]),
                "energy": int(fresh["energy"]), "max_energy": int(fresh["max_energy"]),
            })
            if xp_change["levelled"]:
                before, after = xp_change["before"], xp_change["after"]
                notify.level_up(registry, session, (before[0], before[2], before[3]),
                                (after[0], after[2], after[3]))
            if int(stage["unit_xp"] or 0) > 0:
                for entry, _hlevel, _hxp in hero_xp:
                    hero_row = conn.execute(
                        "SELECT * FROM heroes WHERE player_id = ? AND entry = ?"
                        " ORDER BY id", (pid, entry),
                    ).fetchone()
                    notify.hero_changed(
                        registry, session, entry,
                        hero.hero_notify_fields_with_runes(
                            registry, cfg, hero_row, hero.runes_of(conn, hero_row), conn=conn
                        ),
                    )
            if angel_xp is not None and int(stage["angel_xp"] or 0) > 0:
                notify.angel_changed(registry, session, angel,
                                     angel_xp_fields(cfg, conn, pid, angel, *angel_xp))
        log.info("5_2691 stage %d group %d won by player %d (mask %d%s)", lvl, group, pid,
                 mask, f", cleared, prizes {drops.as_triples(rolled)}" if cleared else "")
        return _answer_end(res, pid, now)

    # 5_2683 MemoryResetReq {entry = chapter, level = difficulty - 1} -> {}
    def reset(session: Session, req):
        chapter, diff = int(req.entry), int(req.level) + 1
        row = _player(session)
        if row is None:
            log.warning("5_2683 before any character exists")
            return _res("MemoryResetRes")
        pid = int(row["id"])
        today = _roll_day(pid, now_of())
        if _chapter_info(chapter) is None or diff not in DIFFICULTIES:
            _warn(f"5_2683 chapter {chapter} level {req.level}", STATUS_NO_MEMORY,
                  "not a chronicle difficulty")
            return _res("MemoryResetRes")
        rec = _record(_records(pid), chapter)
        mask = int(rec["result"][diff - 1])
        if mask == 0 or _passed(chapter, rec, diff):
            # RecallLevelDetailUI.lua:263-279: a group beaten and a group left.
            _warn(f"5_2683 chapter {chapter} difficulty {diff}", STATUS_NO_RESET_NEEDED,
                  f"group mask {mask} is empty or full")
            return _res("MemoryResetRes")
        rec["result"][diff - 1] = 0
        rec["rest"][diff - 1] = []
        _save(pid, chapter, rec, today)
        log.info("5_2683 player %d reset chapter %d difficulty %d (mask was %d)",
                 pid, chapter, diff, mask)
        return _res("MemoryResetRes")

    # 5_2681 MemoryCdResetReq {} -> {}
    def cd_reset(session: Session, req):
        row = _player(session)
        if row is None:
            log.warning("5_2681 before any character exists")
            return _res("MemoryCdResetRes")
        pid, now = int(row["id"]), now_of()
        left, _locked = _cd(row, now)
        cost = var_int(cfg, "MEMORY_CD_RESET_CHECKPOINT_PRICE")
        if left <= 0:
            _warn(f"5_2681 player {pid}", STATUS_NO_CD, "no cooldown to clear")
        elif int(row["diamond"]) < cost:
            _warn(f"5_2681 player {pid}", STATUS_NO_DIAMOND,
                  f"needs {cost} diamonds, has {row['diamond']}")
        else:
            db.spend(conn, pid, diamond=cost)
            conn.execute("UPDATE players SET memory_cd = 0, memory_cd_at = ? WHERE id = ?",
                         (int(now), pid))
            conn.commit()
            notify.player_changed(registry, session, {"diamond": int(_row(pid)["diamond"])})
            log.info("5_2681 player %d cleared %d s of cooldown for %d diamonds",
                     pid, left, cost)
        return _res("MemoryCdResetRes")

    # 5_2685 MemorySweepReq {entry = chapter, check_point_entry = stage, times}
    #   -> {drops[ClientPrizes], reward}
    def sweep(session: Session, req):
        chapter, lvl, times = int(req.entry), int(req.check_point_entry), int(req.times)
        res = registry.message_class("MemorySweepRes")()
        row = _player(session)
        if row is None:
            log.warning("5_2685 before any character exists")
            fill_required(res)
            return res
        pid, now = int(row["id"]), now_of()
        row = db.refresh_energy(conn, cfg, row)
        today = _roll_day(pid, now)
        found = _stage_of(lvl)
        why = None
        if _level_short(row) is not None:
            why = STATUS_LEVEL, _level_short(row)
        elif found is None or found[1] != chapter:
            why = STATUS_NO_MEMORY, f"stage {lvl} is not in chronicle chapter {chapter}"
        else:
            stage, _chapter, diff = found
            rec = _record(_records(pid), chapter)
            energy = times * int(stage["energy"] or 0)
            if not _passed(chapter, rec, diff):
                why = STATUS_NO_STARS, f"difficulty {diff} of chapter {chapter} is not cleared"
            elif times < 1:
                why = STATUS_BAD_DATA, f"times {times}"
            elif times > _remaining(rec):
                why = STATUS_NO_ATTEMPTS, f"times {times}, {_remaining(rec)} left"
            elif int(row["energy"]) < energy:
                why = STATUS_NO_ENERGY, f"needs {energy} energy, has {row['energy']}"
        if why is not None:
            _warn(f"5_2685 chapter {chapter} stage {lvl} x{times} for player {pid}", *why)
            fill_required(res)
            return res

        per_time = [
            drops.roll(cfg, int(stage["visible_drops"] or 0), rng=rng)
            + drops.roll(cfg, int(stage["invisible_drops"] or 0), rng=rng)
            for _ in range(times)
        ]
        gold = times * int(stage["gold"] or 0)
        prizes = [t for rolled in per_time for t in drops.as_triples(rolled)]
        if gold:
            prizes.append((item.CATEGORY_GOLD, 0, gold))
        # grant_prizes vets the whole list before it writes, so it runs first.
        granted = item.grant_prizes(conn, cfg, pid, prizes)
        try:
            db.spend_energy(conn, pid, energy)
            mystery.on_energy_spent(conn, cfg, registry, session, pid, energy, rng=rng, now=now)
            rec["used"] = int(rec["used"]) + times
            _save(pid, chapter, rec, today)
            xp_change = db.add_player_xp(conn, cfg, pid, times * int(stage["player_xp"] or 0))
        except Exception:
            log.error("5_2685 stage %d x%d: prizes %s granted to player %d but a later "
                      "write failed", lvl, times, prizes, pid, exc_info=True)
            raise

        for rolled in per_time:
            entry = res.drops.add()
            for prize in drops.to_prize_entries(registry, rolled):
                entry.drop.add().CopyFrom(prize)
        # prizes is every time's drops in order, then the gold.
        item.mark_converted([d for e in res.drops for d in e.drop], granted)
        item.announce(registry, session, granted)
        notify.items_changed(registry, session, granted["items"])
        fresh = _row(pid)
        notify.player_changed(registry, session, {
            "gold": int(fresh["gold"]), "xp": int(fresh["xp"]),
            "level": int(fresh["level"]), "energy": int(fresh["energy"]),
            "max_energy": int(fresh["max_energy"]),
        })
        if xp_change["levelled"]:
            before, after = xp_change["before"], xp_change["after"]
            notify.level_up(registry, session, (before[0], before[2], before[3]),
                            (after[0], after[2], after[3]))
        log.info("5_2685 player %d swept stage %d x%d: %d energy, prizes %s",
                 pid, lvl, times, energy, prizes)
        fill_required(res)
        return res

    # 5_2687 MemoryBuySweepReq {times, entry = chapter} -> {}
    def buy(session: Session, req):
        chapter, times = int(req.entry), int(req.times)
        row = _player(session)
        if row is None:
            log.warning("5_2687 before any character exists")
            return _res("MemoryBuySweepRes")
        pid = int(row["id"])
        today = _roll_day(pid, now_of())
        why = None
        if _level_short(row) is not None:
            why = STATUS_LEVEL, _level_short(row)
        elif _chapter_info(chapter) is None:
            why = STATUS_NO_MEMORY, f"chapter {chapter} is not a chronicle chapter"
        else:
            rec = _record(_records(pid), chapter)
            bought = int(rec["bought"])
            cap = vip_int(cfg, VIP_BUY_ATTEMPTS, int(row["vip"]))
            raw = cfg.variable("MEMORY_SWEEP_BUY_PRICE")
            if raw in (None, ""):
                raise KeyError("variables.MEMORY_SWEEP_BUY_PRICE is missing")
            if times < 1:
                why = STATUS_BAD_DATA, f"times {times}"
            elif bought + times > cap:
                why = STATUS_BUY_MAX, f"{bought} + {times} > {cap} at VIP {row['vip']}"
            else:
                price = sum(tier_price(raw, n) for n in range(bought + 1, bought + times + 1))
                if int(row["diamond"]) < price:
                    why = STATUS_NO_DIAMOND, f"needs {price} diamonds, has {row['diamond']}"
        if why is not None:
            _warn(f"5_2687 chapter {chapter} x{times} for player {pid}", *why)
            return _res("MemoryBuySweepRes")
        db.spend(conn, pid, diamond=price)
        rec["bought"] = bought + times
        _save(pid, chapter, rec, today)
        notify.player_changed(registry, session, {"diamond": int(_row(pid)["diamond"])})
        log.info("5_2687 player %d bought %d attempt(s) of chapter %d for %d diamonds",
                 pid, times, chapter, price)
        return _res("MemoryBuySweepRes")

    # 5_2679 MemoryBoxReq {box 0..7, entry = book} -> {}
    def box(session: Session, req):
        book, k = int(req.entry), int(req.box)
        row = _player(session)
        if row is None:
            log.warning("5_2679 before any character exists")
            return _res("MemoryBoxRes")
        pid = int(row["id"])
        book_row = next((b for b in cfg.memory_books() if int(b["id"]) == book), None)
        why = None
        if _level_short(row) is not None:
            why = STATUS_LEVEL, _level_short(row)
        elif book_row is None or not 0 <= k < BOXES or not int(book_row[f"award{k}"] or 0):
            why = STATUS_NO_MEMORY, f"book {book} has no box {k}"
        else:
            records = _records(pid)
            state = _box_states(pid, records, book_row)[k]
            if state == 2:
                why = STATUS_BOX_TAKEN, f"box {k} of book {book} is taken"
            elif state != 1:
                why = STATUS_NO_STARS, (f"book {book} has {_book_stars(records, book)} "
                                        f"stars, box {k} needs {book_row[f'req{k}']}")
        if why is not None:
            _warn(f"5_2679 player {pid}", *why)
            return _res("MemoryBoxRes")
        rolled = drops.roll(cfg, int(book_row[f"award{k}"]), rng=rng)
        granted = item.grant_prizes(conn, cfg, pid, drops.as_triples(rolled))
        conn.execute("INSERT INTO memory_boxes (player_id, book, box) VALUES (?, ?, ?)",
                     (pid, book, k))
        conn.commit()
        item.announce(registry, session, granted)
        notify.items_changed(registry, session, granted["items"])
        notify.player_changed(registry, session, {
            "gold": granted["gold"], "diamond": granted["diamond"],
        })
        log.info("5_2679 player %d opened box %d of book %d: %s", pid, k, book,
                 drops.as_triples(rolled))
        return _res("MemoryBoxRes")

    # 5_2039 SyncRedPointReq {angel_count} -> no Res; queues 5_2008 ident 10.
    def red_points(session: Session, req):
        row = _player(session)
        if row is not None:
            magic_row = conn.execute("SELECT joined, prev_join FROM magic WHERE player_id = ?",
                                     (int(row["id"]),)).fetchone()
            if magic_row is not None and magic.wants_load(cfg, magic_row, now_of()):
                # Its own transaction; a raise propagates before anything is queued.
                info = magic.load(registry, conn, cfg, int(row["id"]), now_of(), commit=True)[2]
                if info["mails"]:
                    notify.mail_arrived(registry, session)
                if info["inspired"]:                # O-W20-10: the load bought morale
                    notify.player_changed(registry, session, {"diamond": int(conn.execute(
                        "SELECT diamond FROM players WHERE id = ?",
                        (int(row["id"]),)).fetchone()[0])})
        if row is not None:
            # Wave 20 C1 (O-W20-5): close a finished wheel cycle, its own commit.
            if turntable.settle(registry, cfg, conn, int(row["id"]), now_of(), commit=True):
                notify.mail_arrived(registry, session)
        claimable = 0
        if row is not None and _level_short(row) is None:
            pid = int(row["id"])
            records = _records(pid)
            claimable = int(any(
                state == 1
                for book_row in cfg.memory_books()
                for state in _box_states(pid, records, book_row)
            ))
        refer = int(row["id"]) if row is not None else 0
        points = {RED_POINT_SLOT: claimable}
        if row is not None:
            seven = carnival.slot(registry, cfg, conn, int(row["id"]), now_of())
            if seven is not None:
                points[SLOT_CARNIVAL] = seven
            # Wave 20 C1 (O-W20-2): Card Master 24-27, the wheels 33/34 and
            # 47/48, the wonderful dot 7.
            pid, now = int(row["id"]), now_of()
            points.update(turntable.slots(cfg, conn, pid, now))
            points.update(cardmaster.slots(cfg, conn, pid, now))
            points.update(wonderful.slot(cfg, conn, pid, now))
            # Run 36a finding 1: the push walks all 48 slots and 39 = 0 removes
            # the flip-card button (GameToolsBtnPanel.lua:986-991); send it on
            # whenever 5_2046 shows the flip cards.
            points[SLOT_FLIP] = dict(vip.function_states(cfg, int(row["vip"])))[vip.FUNCTION_FLIP]
            # Run 36 row 14: 31 = 0 removes the money cat button the same way
            # (GameToolsBtnPanel.lua:927-934); send what this poll's vip.sync
            # shows, at the level it settles (never below players.vip).
            level = max(int(row["vip"]), vip.level_for(int(row["vip_xp"])))
            points[SLOT_MONEY_CAT] = dict(vip.function_states(cfg, level))[vip.FUNCTION_MONEY_CAT]
        notify.red_points(registry, session, refer, points)
        if row is not None:
            # Wave 18 B1: ident 1 {vip, vip_xp} and 5_2046 (the flip-card and
            # money-cat buttons) on change; the first poll follows
            # QueryMyselfRes, which resets activity_function (settled 2).
            vip.sync(registry, cfg, conn, session, int(row["id"]))
        magic.state_push(registry, cfg, session, now_of())
        return None

    return {
        (5, 2039): red_points,
        (5, 2673): books,
        (5, 2675): chapters,
        (5, 2677): difficulty,
        (5, 2679): box,
        (5, 2681): cd_reset,
        (5, 2683): reset,
        (5, 2685): sweep,
        (5, 2687): buy,
        (5, 2689): start,
        (5, 2691): end,
        (5, 2693): resting,
    }
