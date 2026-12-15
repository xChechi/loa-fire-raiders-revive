"""The single-player SQLite store. No ORM, one connection, per-request commits."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger("loa.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT    NOT NULL UNIQUE,
    nickname   TEXT    NOT NULL,
    level      INTEGER NOT NULL DEFAULT 1,
    xp         INTEGER NOT NULL DEFAULT 0,
    gold       INTEGER NOT NULL DEFAULT 0,
    diamond    INTEGER NOT NULL DEFAULT 0,
    vip        INTEGER NOT NULL DEFAULT 0,
    -- 60 is the client's own level-1 value: table `xp_for_level` in
    -- .stock/assets/res/data/split/xp_for_level.db, row `lvl` = 1, column
    -- `max_energy` = 60 (105 rows, lvl 1..105, max_energy grows by 2 per
    -- level; verified 21-10-2026). Level 1 only, which is all Plan A creates;
    -- Plan B reads the per-level value from config instead of defaulting it.
    energy     INTEGER NOT NULL DEFAULT 60,
    max_energy INTEGER NOT NULL DEFAULT 60,
    avatar     INTEGER NOT NULL DEFAULT 0,
    guide_id   INTEGER NOT NULL DEFAULT 0,
    created_at TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS heroes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    star      INTEGER NOT NULL DEFAULT 1,
    level     INTEGER NOT NULL DEFAULT 1,
    xp        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS angels (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id   INTEGER NOT NULL REFERENCES players(id),
    angel_entry INTEGER NOT NULL,
    level       INTEGER NOT NULL DEFAULT 1,
    exp         INTEGER NOT NULL DEFAULT 0,
    star        INTEGER NOT NULL DEFAULT 1
);
-- One angel per entry: AngelManager keys its roster by angel_entry.
CREATE UNIQUE INDEX IF NOT EXISTS angels_player_entry ON angels(player_id, angel_entry);
CREATE TABLE IF NOT EXISTS items (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    amount    INTEGER NOT NULL DEFAULT 0
);
-- One row per (player, item entry): RoleData:updateItemNum looks an item up by
-- entry and the client keeps a single ClientStock for it, so grant_item can
-- upsert on this index.
CREATE UNIQUE INDEX IF NOT EXISTS items_player_entry ON items(player_id, entry);
-- One row per stage the player has played. `star` is the best of every clear
-- (LevelManager:readServerLevelInfo paints the three stars from it) and `count`
-- counts the plays, which is what the daily-limit check reads.
CREATE TABLE IF NOT EXISTS levels (
    player_id         INTEGER NOT NULL REFERENCES players(id),
    level             INTEGER NOT NULL,
    star              INTEGER NOT NULL DEFAULT 0,
    count             INTEGER NOT NULL DEFAULT 0,
    reset_count       INTEGER NOT NULL DEFAULT 0,
    clean_elite_count INTEGER NOT NULL DEFAULT 0,
    deadline          INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, level)
);
-- Chapter prize boxes: `award` is the state LevelManager:readBoxInfo paints.
CREATE TABLE IF NOT EXISTS chapters (
    player_id INTEGER NOT NULL REFERENCES players(id),
    chapter   INTEGER NOT NULL,
    award     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, chapter)
);
-- Wave 1 (Plan B2). `attachments` is a JSON list of prize triples.
CREATE TABLE IF NOT EXISTS mails (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id   INTEGER NOT NULL REFERENCES players(id),
    entry       INTEGER NOT NULL DEFAULT 0,
    sender      TEXT    NOT NULL DEFAULT '',
    subject     TEXT    NOT NULL DEFAULT '',
    body        TEXT    NOT NULL DEFAULT '',
    attachments TEXT    NOT NULL DEFAULT '[]',
    created     INTEGER NOT NULL DEFAULT 0,
    expires     INTEGER NOT NULL DEFAULT 0,
    checked     INTEGER NOT NULL DEFAULT 0,
    claimed     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS checkins (
    player_id    INTEGER PRIMARY KEY REFERENCES players(id),
    month        INTEGER NOT NULL DEFAULT 0,
    normal_flags INTEGER NOT NULL DEFAULT 0,
    vip_flags    INTEGER NOT NULL DEFAULT 0,
    append_used  INTEGER NOT NULL DEFAULT 0,
    total_times  INTEGER NOT NULL DEFAULT 0,
    total_award  INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    progress  INTEGER NOT NULL DEFAULT 0,
    done      INTEGER NOT NULL DEFAULT 0,
    claimed   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, entry)
);
-- `slots` is a JSON list of the store's merchandise slots.
CREATE TABLE IF NOT EXISTS stores (
    player_id    INTEGER NOT NULL REFERENCES players(id),
    store        INTEGER NOT NULL,
    lastupdate   INTEGER NOT NULL DEFAULT 0,
    slots        TEXT    NOT NULL DEFAULT '[]',
    refresh_used INTEGER NOT NULL DEFAULT 0,
    refresh_day  TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (player_id, store)
);
-- Wave 2 A4: one row per opened training slot (train_info.entry). refer_type
-- 1 hero / 2 angel, refer_id the hero or angel entry (0 = empty); cal_time
-- is the epoch the passive xp is settled up to, addxp the xp settled since
-- the last op-2 query (O-W2-8, O-W2-10).
CREATE TABLE IF NOT EXISTS trains (
    player_id  INTEGER NOT NULL REFERENCES players(id),
    train      INTEGER NOT NULL,
    quality    INTEGER NOT NULL DEFAULT 1,
    refer_type INTEGER NOT NULL DEFAULT 0,
    refer_id   INTEGER NOT NULL DEFAULT 0,
    cal_time   INTEGER NOT NULL DEFAULT 0,
    addxp      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, train)
);
-- Wave 2 A6 (B7): one row per levelled rune; idx 0..4 is the hero_rune_info
-- column rune0..rune4. A missing row is a level-0 rune with no rune_val.
CREATE TABLE IF NOT EXISTS runes (
    player_id INTEGER NOT NULL REFERENCES players(id),
    hero      INTEGER NOT NULL,
    idx       INTEGER NOT NULL,
    level     INTEGER NOT NULL DEFAULT 0,
    rune_val  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, hero, idx)
);
-- Wave 2 A6 (B6): the angel-trials tower, one row per player, reset at
-- day_key(ANGELTRIALS_RANK_TIME). The JSON columns follow stores.slots.
CREATE TABLE IF NOT EXISTS angeltrials (
    player_id          INTEGER PRIMARY KEY REFERENCES players(id),
    opened             INTEGER NOT NULL DEFAULT 0,
    level              INTEGER NOT NULL DEFAULT 0,
    points             INTEGER NOT NULL DEFAULT 0,
    stars              INTEGER NOT NULL DEFAULT 0,
    crash_level        INTEGER NOT NULL DEFAULT 0,
    treasure_cum_count INTEGER NOT NULL DEFAULT 0,
    flag               INTEGER NOT NULL DEFAULT 0,
    day                TEXT    NOT NULL DEFAULT '',
    buffs              TEXT    NOT NULL DEFAULT '[]',
    units              TEXT    NOT NULL DEFAULT '[]',
    pending            TEXT    NOT NULL DEFAULT '{}'
);
-- Wave 3 A5 (B2): hero develop, one row per (hero entry, constellation idx
-- 0-7); p0..p3 the stored property values, `pending` the JSON preview of a
-- roll not yet confirmed ('' = none, O-W3-5).
CREATE TABLE IF NOT EXISTS hero_develop (
    player_id     INTEGER NOT NULL REFERENCES players(id),
    hero          INTEGER NOT NULL,
    constellation INTEGER NOT NULL,
    p0            REAL    NOT NULL DEFAULT 0,
    p1            REAL    NOT NULL DEFAULT 0,
    p2            REAL    NOT NULL DEFAULT 0,
    p3            REAL    NOT NULL DEFAULT 0,
    pending       TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (player_id, hero, constellation)
);
-- Wave 3 A5 (B5): one row per owned signet. main_attrs/sub_attrs are JSON
-- lists of {"attr_type": int, "attr_value": float} (SignetAttr's fields);
-- an empty main_attrs means "not rolled yet" (O-W3-7). `hero` is the hero
-- entry wearing it, 0 = in the bag.
CREATE TABLE IF NOT EXISTS signets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id  INTEGER NOT NULL REFERENCES players(id),
    entry      INTEGER NOT NULL,
    level      INTEGER NOT NULL DEFAULT 0,
    main_attrs TEXT    NOT NULL DEFAULT '',
    sub_attrs  TEXT    NOT NULL DEFAULT '',
    hero       INTEGER NOT NULL DEFAULT 0
);
-- Wave 3 A5 (B1): one row per blessing medal (bless_medal_info.entry); slots
-- and units are JSON lists.
CREATE TABLE IF NOT EXISTS bless (
    player_id     INTEGER NOT NULL REFERENCES players(id),
    medal         INTEGER NOT NULL,
    crystal_level INTEGER NOT NULL DEFAULT 0,
    score         INTEGER NOT NULL DEFAULT 0,
    slots         TEXT    NOT NULL DEFAULT '[]',
    units         TEXT    NOT NULL DEFAULT '[]',
    PRIMARY KEY (player_id, medal)
);
-- Wave 3 A5 (B9): one row per owned artifact; `hero` is the hero entry
-- wearing it, 0 = in the bag.
CREATE TABLE IF NOT EXISTS artifacts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    level     INTEGER NOT NULL DEFAULT 0,
    exp       INTEGER NOT NULL DEFAULT 0,
    hero      INTEGER NOT NULL DEFAULT 0
);
-- Wave 4 A8, the Phase B groundwork. B2: one row per divine soul
-- (god_soul_info.entry); `hero` the hero entry wearing it at `position`
-- (1..6), 0 = in the bag.
CREATE TABLE IF NOT EXISTS god_souls (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    level     INTEGER NOT NULL DEFAULT 1,
    exp       INTEGER NOT NULL DEFAULT 0,
    hero      INTEGER NOT NULL DEFAULT 0,
    position  INTEGER NOT NULL DEFAULT 0
);
-- B3 chronicles, one row per chapter (chapter_info type 11): `result` the
-- three difficulties' group bitmasks, `rest` their resting units (JSON),
-- attempts used and bought on `day` (day_key(5)).
CREATE TABLE IF NOT EXISTS memory_chapters (
    player_id INTEGER NOT NULL REFERENCES players(id),
    chapter   INTEGER NOT NULL,
    result    TEXT    NOT NULL DEFAULT '[0,0,0]',
    rest      TEXT    NOT NULL DEFAULT '[[],[],[]]',
    used      INTEGER NOT NULL DEFAULT 0,
    bought    INTEGER NOT NULL DEFAULT 0,
    day       TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (player_id, chapter)
);
-- B3: the book boxes taken (memory_chapter_info.id, box 0..7).
CREATE TABLE IF NOT EXISTS memory_boxes (
    player_id INTEGER NOT NULL REFERENCES players(id),
    book      INTEGER NOT NULL,
    box       INTEGER NOT NULL,
    PRIMARY KEY (player_id, book, box)
);
-- B6 divinity: godhead idx 0..5 of a hero at (level, star) of
-- hero_godhood_info.
CREATE TABLE IF NOT EXISTS godhood (
    player_id INTEGER NOT NULL REFERENCES players(id),
    hero      INTEGER NOT NULL,
    idx       INTEGER NOT NULL,
    level     INTEGER NOT NULL DEFAULT 0,
    star      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, hero, idx)
);
-- B9 star soul: slot idx 0..6 of a hero (star_soul_info idx, level).
CREATE TABLE IF NOT EXISTS star_souls (
    player_id INTEGER NOT NULL REFERENCES players(id),
    hero      INTEGER NOT NULL,
    idx       INTEGER NOT NULL,
    unlocked  INTEGER NOT NULL DEFAULT 0,
    level     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (player_id, hero, idx)
);
-- B10 divine beasts: entry = pet_info.model (pet_info.entry is NULL).
CREATE TABLE IF NOT EXISTS pets (
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    star      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, entry)
);
-- B5 assistant: the saved config of each type (JSON) and the run log.
CREATE TABLE IF NOT EXISTS helper_configs (
    player_id INTEGER NOT NULL REFERENCES players(id),
    type      INTEGER NOT NULL,
    data      TEXT    NOT NULL,
    PRIMARY KEY (player_id, type)
);
CREATE TABLE IF NOT EXISTS helper_logs (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id),
    type      INTEGER NOT NULL,
    data      TEXT    NOT NULL,
    prizes    TEXT    NOT NULL,
    date      INTEGER NOT NULL
);
-- Hero trials won (herotrials_stage_info.entry, best star, wins), for the
-- assistant's 10091. Not `levels`: entry 1000 is also a stage_info entry.
CREATE TABLE IF NOT EXISTS hero_trial_clears (
    player_id INTEGER NOT NULL REFERENCES players(id),
    entry     INTEGER NOT NULL,
    star      INTEGER NOT NULL DEFAULT 0,
    count     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, entry)
);
-- Wave 5 A5, the Phase B groundwork (plan B2 Wave 5, "Schema changes"). B1
-- arena: the player's ladder rank against bots (O-W5-2), today's counters on
-- `day` (day_key(5)), cd_until an epoch, prize_mask the ARENA_SCORE_PRIZE bits
-- claimed, defence the JSON line-up and rank_mail_day the day mail 1110 went
-- out. No sync columns: the server decides the fight (amended O-W5-1, run 17a).
CREATE TABLE IF NOT EXISTS arena (
    player_id        INTEGER PRIMARY KEY REFERENCES players(id),
    rank             INTEGER NOT NULL,
    best_rank        INTEGER NOT NULL,
    score            INTEGER NOT NULL DEFAULT 0,
    daily_count      INTEGER NOT NULL DEFAULT 0,
    paid_count       INTEGER NOT NULL DEFAULT 0,
    cd_until         INTEGER NOT NULL DEFAULT 0,
    refresh_count    INTEGER NOT NULL DEFAULT 0,
    prize_mask       INTEGER NOT NULL DEFAULT 0,
    defence          TEXT    NOT NULL DEFAULT '',
    day              TEXT    NOT NULL DEFAULT '',
    rank_mail_day    TEXT    NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS arena_records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id   INTEGER NOT NULL REFERENCES players(id),
    reporter_id INTEGER NOT NULL,
    enemy_rank  INTEGER NOT NULL,
    is_win      INTEGER NOT NULL,
    change_rank INTEGER NOT NULL,
    fight_time  INTEGER NOT NULL
);
-- A6: one FightReporterRes per server-decided fight; `id` is its reporter_id
-- (211_2251), `body` the serialized message.
CREATE TABLE IF NOT EXISTS fight_reports (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id  INTEGER NOT NULL REFERENCES players(id),
    fight_type INTEGER NOT NULL,
    body       BLOB    NOT NULL,
    result     INTEGER NOT NULL,
    score      INTEGER NOT NULL,
    created    INTEGER NOT NULL
);
-- B2 ancient arena: three line-ups (JSON), coins accrued since coins_at.
-- rank_mail_day is NOT the 21:00 settlement's marker: arena.rank_mail_day is,
-- on purpose (one settlement for both arenas, 1110/1171). It is read only for
-- a player with no arena row (arena.roll_day).
CREATE TABLE IF NOT EXISTS top_arena (
    player_id     INTEGER PRIMARY KEY REFERENCES players(id),
    rank          INTEGER NOT NULL DEFAULT 0,
    best_rank     INTEGER NOT NULL DEFAULT 0,
    daily_count   INTEGER NOT NULL DEFAULT 0,
    paid_count    INTEGER NOT NULL DEFAULT 0,
    cd_until      INTEGER NOT NULL DEFAULT 0,
    refresh_count INTEGER NOT NULL DEFAULT 0,
    lineups       TEXT    NOT NULL DEFAULT '',
    day           TEXT    NOT NULL DEFAULT '',
    coins_at      INTEGER NOT NULL DEFAULT 0,
    rank_mail_day TEXT    NOT NULL DEFAULT ''
);
-- reporters and results: JSON lists, one per line-up fought.
CREATE TABLE IF NOT EXISTS top_arena_records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id   INTEGER NOT NULL REFERENCES players(id),
    reporters   TEXT    NOT NULL DEFAULT '',
    enemy_rank  INTEGER NOT NULL,
    results     TEXT    NOT NULL DEFAULT '',
    change_rank INTEGER NOT NULL,
    fight_time  INTEGER NOT NULL
);
-- B3 a guild of one (O-W5-6); players.guild_id points here. The name is
-- UNIQUE: a taken one is refused with 333603.
CREATE TABLE IF NOT EXISTS guilds (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    owner        INTEGER NOT NULL REFERENCES players(id),
    name         TEXT    NOT NULL UNIQUE,
    level        INTEGER NOT NULL DEFAULT 1,
    exp          INTEGER NOT NULL DEFAULT 0,
    announcement TEXT    NOT NULL DEFAULT '',
    is_review    INTEGER NOT NULL DEFAULT 0,
    review_lv    INTEGER NOT NULL DEFAULT 0,
    created      INTEGER NOT NULL
);
-- One research line (guild_technology_info building, effect_type) per guild.
CREATE TABLE IF NOT EXISTS guild_techs (
    guild_id    INTEGER NOT NULL,
    building    INTEGER NOT NULL,
    effect_type INTEGER NOT NULL,
    level       INTEGER NOT NULL DEFAULT 0,
    exp         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, building, effect_type)
);
-- Today's donations, activity and active-reward bits (O-W5-7).
CREATE TABLE IF NOT EXISTS guild_daily (
    player_id         INTEGER PRIMARY KEY REFERENCES players(id),
    day               TEXT    NOT NULL DEFAULT '',
    gold_donations    INTEGER NOT NULL DEFAULT 0,
    diamond_donations INTEGER NOT NULL DEFAULT 0,
    activity          INTEGER NOT NULL DEFAULT 0,
    active_rewards    INTEGER NOT NULL DEFAULT 0
);
-- B4 guild vault (GVE): the chapter played, fights used and bought on `day`.
CREATE TABLE IF NOT EXISTS gve (
    player_id   INTEGER PRIMARY KEY REFERENCES players(id),
    chapter     INTEGER NOT NULL DEFAULT 0,
    used        INTEGER NOT NULL DEFAULT 0,
    bought      INTEGER NOT NULL DEFAULT 0,
    day         TEXT    NOT NULL DEFAULT '',
    best_score  INTEGER NOT NULL DEFAULT 0,
    total_score INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS gve_levels (
    player_id    INTEGER NOT NULL REFERENCES players(id),
    level        INTEGER NOT NULL,
    progress     REAL    NOT NULL DEFAULT 0,
    prize_status INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, level)
);
CREATE TABLE IF NOT EXISTS gve_chapter_prizes (
    player_id INTEGER NOT NULL REFERENCES players(id),
    chapter   INTEGER NOT NULL,
    position  INTEGER NOT NULL,
    entry     INTEGER NOT NULL,
    PRIMARY KEY (player_id, chapter, position)
);
-- Wave 6 A2 (plan B2 Wave 6, "Schema changes"). B1: the bots the player has
-- befriended, a snapshot of each row as FriendQueryRes.Player shows it, and
-- the friend-talk lines (speaker is a player id, created epoch seconds).
CREATE TABLE IF NOT EXISTS friends (
    player_id   INTEGER NOT NULL,
    friend_id   INTEGER NOT NULL,
    name        TEXT    NOT NULL,
    level       INTEGER NOT NULL,
    avatar      INTEGER NOT NULL,
    avatar_type INTEGER NOT NULL,
    added       INTEGER NOT NULL,
    PRIMARY KEY (player_id, friend_id)
);
CREATE TABLE IF NOT EXISTS friend_talks (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL,
    friend_id INTEGER NOT NULL,
    speaker   INTEGER NOT NULL,
    content   TEXT    NOT NULL,
    created   INTEGER NOT NULL
);
-- B2: world and guild lines, body = the serialized TalkSpeakNotify.
CREATE TABLE IF NOT EXISTS chat_lines (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL,
    channel   INTEGER NOT NULL,
    body      BLOB    NOT NULL,
    created   INTEGER NOT NULL
);
-- B4: one live banquet per player (deleted when it settles) and the day's
-- create/join counts (day = day_key(5)).
CREATE TABLE IF NOT EXISTS picnics (
    player_id  INTEGER PRIMARY KEY,
    guild_id   INTEGER NOT NULL,
    idx        INTEGER NOT NULL,
    mode       INTEGER NOT NULL,
    created    INTEGER NOT NULL,
    cook_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS picnic_daily (
    player_id     INTEGER PRIMARY KEY,
    day           TEXT    NOT NULL DEFAULT '',
    created_count INTEGER NOT NULL DEFAULT 0,
    join_count    INTEGER NOT NULL DEFAULT 0
);
-- B5: the heroes stationed in the guild camp, one per mercenarise_info slot.
CREATE TABLE IF NOT EXISTS camp (
    player_id  INTEGER NOT NULL,
    pos        INTEGER NOT NULL,
    hero_entry INTEGER NOT NULL,
    since      INTEGER NOT NULL,
    PRIMARY KEY (player_id, pos)
);
-- Wave 8 A2, O-W8-1/2: the Launch Carnival's day 1 (a day_key(5)), the
-- lifetime energy and mystery-shop diamond purchase counters at day 1, and
-- whether the end-of-carnival mail ran; one claim row per task (count = the
-- kind-1 half-price purchases made).
CREATE TABLE IF NOT EXISTS carnival (
    player_id    INTEGER PRIMARY KEY,
    day1         TEXT    NOT NULL,
    energy_base  INTEGER NOT NULL,
    mystery_base INTEGER NOT NULL,
    ended        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS carnival_claims (
    player_id  INTEGER NOT NULL,
    event_id   INTEGER NOT NULL,
    count      INTEGER NOT NULL DEFAULT 1,
    claimed_at INTEGER NOT NULL,
    PRIMARY KEY (player_id, event_id)
);
-- Wave 9 A2, O-W9-1..10: the cross-server tournament against bots. One
-- state row per player (season = ISO date of the season's Monday, the daily
-- counters on day = day_key(5)), one record per fight.
CREATE TABLE IF NOT EXISTS tournament (
    player_id            INTEGER PRIMARY KEY,
    season               TEXT    NOT NULL DEFAULT '',
    day                  TEXT    NOT NULL DEFAULT '',
    fight_used           INTEGER NOT NULL DEFAULT 0,
    buy_count            INTEGER NOT NULL DEFAULT 0,
    refresh_count        INTEGER NOT NULL DEFAULT 0,
    master_refresh_count INTEGER NOT NULL DEFAULT 0,
    point                INTEGER NOT NULL DEFAULT 0,
    star                 INTEGER NOT NULL DEFAULT 0,
    treasures            TEXT    NOT NULL DEFAULT '000',  -- one flag per box, '1' = claimed
    enemies              TEXT    NOT NULL DEFAULT '',     -- JSON [{"rank": r, "star": s, "win": 0|1}]
    max_point_rank       INTEGER NOT NULL DEFAULT 0,
    decided              INTEGER NOT NULL DEFAULT 0,      -- the score end ran (qualification)
    master_rank          INTEGER NOT NULL DEFAULT 0,      -- 0 = not qualified
    master_offer         TEXT    NOT NULL DEFAULT '',     -- comma-separated ranks
    coins_at             INTEGER NOT NULL DEFAULT 0,      -- hour awards counted up to here
    settled              INTEGER NOT NULL DEFAULT 0,      -- mail 100370 sent
    defence              TEXT    NOT NULL DEFAULT ''      -- JSON [{"heros": [6], "angel": e}] x 3
);
CREATE TABLE IF NOT EXISTS tournament_records (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id      INTEGER NOT NULL,
    season         TEXT    NOT NULL,
    phase          INTEGER NOT NULL,          -- 3 score, 5 master
    defender_id    INTEGER NOT NULL,          -- the lead bot's id
    defender_rank  INTEGER NOT NULL,          -- master rank, 0 in the score match
    final_result   INTEGER NOT NULL,
    change_rank    INTEGER NOT NULL,
    rounds         TEXT    NOT NULL,          -- JSON [{"reporter", "attacker_index", "defender_index", "fight_result"}]
    attacker_teams TEXT    NOT NULL,          -- JSON, three simple teams as sent in 151_2026
    defender_teams TEXT    NOT NULL,
    fight_time     INTEGER NOT NULL
);
-- Wave 11 A2, O-W11-1..10
CREATE TABLE IF NOT EXISTS magic (
    player_id      INTEGER PRIMARY KEY,
    edition        TEXT    NOT NULL DEFAULT '',   -- ISO Saturday of the current/upcoming edition (O-W11-1)
    joined         INTEGER NOT NULL DEFAULT 0,
    lineup         TEXT    NOT NULL DEFAULT '',   -- JSON 21 ints as last accepted
    signed         TEXT    NOT NULL DEFAULT '',   -- JSON 21 ints frozen at 14:00 (O-W11-8)
    morale         INTEGER NOT NULL DEFAULT 0,
    inspires       INTEGER NOT NULL DEFAULT 0,
    grabbed        TEXT    NOT NULL DEFAULT '[]', -- JSON ["<catalog>:<owner>"] this edition
    group_mailed   INTEGER NOT NULL DEFAULT 0,
    ko_mailed      INTEGER NOT NULL DEFAULT 0,
    prev_edition   TEXT    NOT NULL DEFAULT '',
    prev_join      INTEGER NOT NULL DEFAULT 0,
    discount_left  INTEGER NOT NULL DEFAULT 0,    -- O-W11-9
    discount_pct   INTEGER NOT NULL DEFAULT 100,
    discount_until INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS magic_editions (
    player_id   INTEGER NOT NULL,
    edition     TEXT    NOT NULL,
    entrants    TEXT    NOT NULL,                 -- JSON 128 x {"rank" (0 = self), "name", "level", "avatar", "avatar_type", "power": [3], "teams": 3 x 7 unit rows {entry, star, level, quality, type, power}} (the snapshot; reports never re-read bots.bot)
    groups      TEXT    NOT NULL,                 -- JSON 8 x 16 entrant indexes
    own_matches TEXT    NOT NULL DEFAULT '[]',    -- JSON the player's 15 group matches with bouts, units, reports
    ko          TEXT    NOT NULL DEFAULT '{}',    -- JSON {"bracket": [32], "rounds": [[winners]...], "final": {...}, "own": [...]}
    group_rank  INTEGER NOT NULL DEFAULT 0,
    final_rank  INTEGER NOT NULL DEFAULT 0,       -- 1, 2, 4, 8, 16, 32, or 0
    PRIMARY KEY (player_id, edition)
);
-- Wave 12 A2, O-W12-1..12
CREATE TABLE IF NOT EXISTS sparda (
    player_id   INTEGER PRIMARY KEY,
    season      TEXT    NOT NULL DEFAULT '',   -- ISO Monday of the season the snapshot belongs to (O-W12-1)
    seed        INTEGER NOT NULL DEFAULT 0,   -- players.arena_seed at roll time; bot mines use it (O-W12-4; pre-flight 03-12-2026)
    guilds      TEXT    NOT NULL DEFAULT '[]', -- JSON 7 x {"slot", "id", "name", "level", "members": 6 x {"rank", "name", "level", "avatar", "avatar_type", "power": [3], "teams": 3 x up to 7 unit rows {entry, star, level, quality, type, power, position, "fight": <base64 ClientFightUnit>}}} (O-W12-2/3; pre-flight 03-12-2026)
    defence     TEXT    NOT NULL DEFAULT '',   -- JSON 21 ints as accepted by 150_2013
    day         TEXT    NOT NULL DEFAULT '',   -- db.day_key(5) of the counters (O-W12-7)
    robs_used   INTEGER NOT NULL DEFAULT 0,
    robs_bought INTEGER NOT NULL DEFAULT 0,
    robbed      TEXT    NOT NULL DEFAULT '[]', -- JSON bot mine ids robbed this season
    session     TEXT    NOT NULL DEFAULT '{}', -- JSON {"mine", "cd", "fights", "army", "dead_heroes", "dead_angels", "pending"} or {} (O-W12-8)
    exploit     INTEGER NOT NULL DEFAULT 0     -- merit banked by Wave 12; paid once by Wave 13 (O-W13-1), then 0
);
CREATE TABLE IF NOT EXISTS sparda_mines (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id     INTEGER NOT NULL,
    island        INTEGER NOT NULL,            -- sparda_island_info.entry (type 2)
    entry         INTEGER NOT NULL,            -- sparda_efficiency.entry
    start_time    INTEGER NOT NULL,
    end_time      INTEGER NOT NULL,
    total_output  INTEGER NOT NULL,
    total_exploit INTEGER NOT NULL,
    ability       INTEGER NOT NULL,
    fix_factor    REAL    NOT NULL,
    settled       INTEGER NOT NULL DEFAULT 0   -- 1 once mail 100280 went out; 2 cancelled
);
CREATE UNIQUE INDEX IF NOT EXISTS sparda_mines_open ON sparda_mines(player_id, island) WHERE settled = 0;  -- Wave 12 A3a (pre-flight 03-12-2026): one open mine per island
-- Wave 14 A2, O-W14-1..21
CREATE TABLE IF NOT EXISTS crusade (
    player_id   INTEGER PRIMARY KEY,
    round       TEXT    NOT NULL DEFAULT '',   -- ISO Monday of the round (O-W14-1)
    seed        INTEGER NOT NULL DEFAULT 0,    -- players.arena_seed at the match roll (O-W14-3)
    joined      INTEGER NOT NULL DEFAULT 0,    -- 1 when the match roll found a dispatched team (O-W14-2)
    number      INTEGER NOT NULL DEFAULT 0,    -- rounds joined, this one included (O-W14-19)
    enemy       TEXT    NOT NULL DEFAULT '{}', -- JSON {"id", "name", "level", "crystal_level", "members": 6 x {"rank", "name", "level", "avatar", "avatar_type", "teams": 3 x {"team_id", "road", "power", "units": [unit rows]}}} (O-W14-3, O-W14-5)
    battle      TEXT    NOT NULL DEFAULT '{}', -- JSON {"level", "own_level", "crystal": {"hp", "score"}, "points": {"1".."3": {"beaten": [[rank, team_id]], "score"}}, "angels": {"1".."3": {"hp", "order", "score"}}, "fights"} (O-W14-5..8); goddess hp None = full at its order; read through angel_hp/monster_info
    exploit     INTEGER NOT NULL DEFAULT 0,    -- 战功 of this round (O-W14-9)
    kills       INTEGER NOT NULL DEFAULT 0,    -- defender teams beaten this round
    last_fight  INTEGER NOT NULL DEFAULT 0,    -- unix of the last fight
    settled     INTEGER NOT NULL DEFAULT 0,    -- 1 once 101070/101090 (and 101080) went out (O-W14-11)
    history     TEXT    NOT NULL DEFAULT '[]', -- JSON last HISTORY_KEEP joined rounds (O-W14-19)
    angel_level INTEGER NOT NULL DEFAULT 0,    -- trained goddess level (O-W14-15)
    angel_xp    INTEGER NOT NULL DEFAULT 0,    -- progress inside the level
    donate_day  TEXT    NOT NULL DEFAULT '',   -- db.day_key(5) of the last donation (settled 9)
    matched     INTEGER NOT NULL DEFAULT 0,    -- 1 once roll_match ran for this round, joined or not (pre-flight 07-12-2026)
    last        TEXT    NOT NULL DEFAULT '{}'  -- JSON snapshot of the finished round, read in Rest: {joined, scores and maxima, exploit, kills, last_fight, enemy name, guild_point} (pre-flight 07-12-2026)
);
CREATE TABLE IF NOT EXISTS crusade_teams (
    player_id     INTEGER NOT NULL,
    team_id       INTEGER NOT NULL,            -- 1..3, never 0 (0 = new team on the wire)
    units         TEXT    NOT NULL DEFAULT '[0,0,0,0,0,0,0]',  -- [goddess, hero x 6]
    road          INTEGER NOT NULL DEFAULT 0,  -- 0 idle, 1-3 上/中/下
    dead          INTEGER NOT NULL DEFAULT 0,  -- 1 after a lost point fight, until 152_2045 (O-W14-6, 14)
    crystal_times INTEGER NOT NULL DEFAULT 0,  -- fight times left (O-W14-13)
    point_times   INTEGER NOT NULL DEFAULT 0,
    angel_times   TEXT    NOT NULL DEFAULT '[0,0,0]',
    buys          TEXT    NOT NULL DEFAULT '[0,0,0,0,0]',      -- crystal, point, goddess 1-3
    PRIMARY KEY (player_id, team_id)
);
-- Wave 18 A1: goddess flip cards, a memory match (O-W18-9, plan B6).
CREATE TABLE IF NOT EXISTS flip_cards (
    player_id     INTEGER PRIMARY KEY REFERENCES players(id),
    day           TEXT    NOT NULL DEFAULT '',    -- db.day_key(5) of the deal
    cards         TEXT    NOT NULL DEFAULT '[]',  -- JSON, 12 indexes into flipcards.FLIP_PRIZES
    opened        TEXT    NOT NULL DEFAULT '[]',  -- JSON, 12 is_get values: 0 down, 1 matched, 2 face up pending
    refresh_times INTEGER NOT NULL DEFAULT 0,     -- paid refreshes this day
    double_next   INTEGER NOT NULL DEFAULT 0,     -- 1 = the next match pays x2
    last_idx      INTEGER NOT NULL DEFAULT 0      -- 1-based index of the pending card (state 2), 0 = none
);
-- Wave 20 A1
CREATE TABLE IF NOT EXISTS turntables (
    player_id INTEGER NOT NULL,
    wheel     INTEGER NOT NULL,              -- 1 lucky wheel 90090, 2 permanent wheel 90360 (O-W20-3)
    cycle     TEXT    NOT NULL DEFAULT '',   -- ISO Monday of the cycle
    score     INTEGER NOT NULL DEFAULT 0,
    boxes     INTEGER NOT NULL DEFAULT 0,    -- bit i-1 = box i claimed
    PRIMARY KEY (player_id, wheel)
);
CREATE TABLE IF NOT EXISTS card_master_claims (
    player_id INTEGER NOT NULL,
    week      TEXT    NOT NULL,              -- ISO Monday (O-W20-6)
    event_id  INTEGER NOT NULL,
    used      INTEGER NOT NULL DEFAULT 0,    -- exchanges used / box claimed (1)
    PRIMARY KEY (player_id, week, event_id)
);
CREATE TABLE IF NOT EXISTS activity_claims (
    player_id   INTEGER NOT NULL,
    activity_id INTEGER NOT NULL,
    event_id    INTEGER NOT NULL,
    period      TEXT    NOT NULL DEFAULT '', -- '' once-ever, the ISO Monday for weekly (O-W20-7)
    used        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, activity_id, event_id, period)
);
CREATE TABLE IF NOT EXISTS gift_codes_used (
    player_id INTEGER NOT NULL,
    code      TEXT    NOT NULL,              -- trimmed, upper-cased (O-W20-9)
    used_at   INTEGER NOT NULL,              -- epoch seconds
    PRIMARY KEY (player_id, code)
);
CREATE TABLE IF NOT EXISTS pending_fights (
    player_id  INTEGER NOT NULL,
    mode       TEXT    NOT NULL,             -- 'level' (5_2201); one open fight per mode (S-403)
    stage      INTEGER NOT NULL,             -- the stage entered
    entered_at INTEGER NOT NULL,             -- epoch seconds
    data       TEXT    NOT NULL DEFAULT '[]', -- JSON the result needs (level: the rolled [category, refer, amount])
    PRIMARY KEY (player_id, mode)
);
"""

# The Plan A schema exactly as it shipped, for the migration test only. Keep it
# frozen: it is the shape a real player.db on disk has before this plan runs.
PLAN_A_SCHEMA_PROBE = """
CREATE TABLE IF NOT EXISTS players (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT    NOT NULL UNIQUE,
    nickname   TEXT    NOT NULL,
    level      INTEGER NOT NULL DEFAULT 1,
    xp         INTEGER NOT NULL DEFAULT 0,
    gold       INTEGER NOT NULL DEFAULT 0,
    diamond    INTEGER NOT NULL DEFAULT 0,
    vip        INTEGER NOT NULL DEFAULT 0,
    energy     INTEGER NOT NULL DEFAULT 60,
    max_energy INTEGER NOT NULL DEFAULT 60,
    avatar     INTEGER NOT NULL DEFAULT 0,
    guide_id   INTEGER NOT NULL DEFAULT 0,
    created_at TEXT    NOT NULL
);
"""

# Columns added after Plan A. ALTER TABLE ADD COLUMN only, never a rebuild:
# Stefan's Plan A character must survive. last_level is added here together
# with energy_at so the migration happens once; Task 12 is what uses it.
ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("players", "energy_at", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "last_level", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "quality", "INTEGER NOT NULL DEFAULT 0"),
    # Single-draw counters, not flags: the stock interval rules
    # (GOLD_SINGLE_GACHA_NORMAL_INTERVAL and friends) are expressed in draw
    # counts, so Plan B2 reads the same two columns. A migrated Plan A/B1 row
    # starts at 0 and therefore gets the scripted tutorial draw once more on
    # its next single draw; that is accepted (the emulator re-run starts from a
    # fresh data/player.db per the Task 17 ruling).
    ("players", "gold_single_draws", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "diamond_single_draws", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 1 (Plan B2): six gear slots per hero (ClientHero.items, item0..item5
    # in HERO_FIELDS), the 7-day login gift bits, and the daily purchase
    # counters that ensure_today zeroes on a new ISO day.
    ("heroes", "item0", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "item1", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "item2", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "item3", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "item4", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "item5", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "login_award", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "login_days", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "last_login_day", "TEXT NOT NULL DEFAULT ''"),
    ("players", "daily_day", "TEXT NOT NULL DEFAULT ''"),
    ("players", "buy_energy_used", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "buy_gold_used", "INTEGER NOT NULL DEFAULT 0"),
    # Prize categories 51 (arena coin) and 52 (goddess-trial coin),
    # ClientPlayer.lua:35-37,150-151: login gift days 5 and 3 pay them.
    ("players", "arena_point", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "angel_money", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 2 A1: the day_key(5) of the last free supreme draw (O-W2-1).
    ("players", "diamond_free_day", "TEXT NOT NULL DEFAULT ''"),
    # Wave 2 A2: supreme ten-pulls made; 0 rolls FIRST_TEN_TIMES_DIAMOND_GACHA.
    ("players", "diamond_ten_draws", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 2 A3: skill levels, not ids (O-W2-6); hero.spell_at_level resolves
    # the id from the current prototype's base, so a level survives quality-up.
    ("heroes", "spell0_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("heroes", "spell1_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("heroes", "spell2_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("heroes", "spell3_lv", "INTEGER NOT NULL DEFAULT 1"),
    # Wave 2 A6, the Phase B groundwork. B2: the last elite stage cleared
    # (ClientPlayer.last_elite, LevelManager.lua:427-444).
    ("players", "last_elite", "INTEGER NOT NULL DEFAULT 0"),
    # B3, O-W2-11: energy spent since the last appearance, the appearance
    # epoch and its stay, and the day the two daily counters below belong to
    # (ClientDailyStats.show_store_times = mystery_shown, energy_use).
    ("players", "mystery_energy", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "mystery_appear", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "mystery_stay", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "mystery_day", "TEXT NOT NULL DEFAULT ''"),
    ("players", "mystery_shown", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "energy_use", "INTEGER NOT NULL DEFAULT 0"),
    # B4: runs today, today's damage ("今日累计伤害", x02003: the client adds
    # each run's damage, AssistantData.lua:658), the prize-ladder bits
    # (RoleData.lua:819-830) and the day all three belong to.
    ("players", "gold_trails_times", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "gold_trails_best", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "gold_trails_prize", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "gold_trails_day", "TEXT NOT NULL DEFAULT ''"),
    # B5: runs per vocation today and the epoch each cooldown ends.
    ("players", "herotrials_zs", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "herotrials_fs", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "herotrials_ss", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "herotrials_zs_cd", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "herotrials_fs_cd", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "herotrials_ss_cd", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "herotrials_day", "TEXT NOT NULL DEFAULT ''"),
    # B1, O-W2-6: angel spell and aura levels, not ids.
    ("angels", "spell0_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "spell1_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "aura0_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "aura1_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "aura2_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "aura3_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "aura4_lv", "INTEGER NOT NULL DEFAULT 1"),
    ("angels", "aura5_lv", "INTEGER NOT NULL DEFAULT 1"),
    # E2: the day_key(5) a daily-task row's progress belongs to.
    ("events", "day", "TEXT NOT NULL DEFAULT ''"),
    # Run 11 fix: the highest damage of one manual gold-trial run, any day;
    # the auto fight pays it (goldtrial module docstring).
    ("players", "gold_trails_top", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 3 A3, O-W3-3: the celestial merchant's (store 7) own copy of the
    # mystery_* counters above (energy spent since its last appearance, the
    # appearance epoch and stay, appearances today and the day they belong to).
    ("players", "legends_energy", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "legends_appear", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "legends_stay", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "legends_shown", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "legends_day", "TEXT NOT NULL DEFAULT ''"),
    # Wave 3 A5, the Phase B groundwork. B5 signets and the master dungeon:
    # the last type-13 stage cleared (ClientPlayer.last_signet,
    # LevelManager.lua:446-457), fights used and the epoch their recovery runs
    # from, fights bought today, essence (category 75) and the day.
    ("players", "last_signet", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "signet_cnt_used", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "signet_cnt_at", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "signet_buy_cnt", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "signet_essence", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "signet_day", "TEXT NOT NULL DEFAULT ''"),
    # Category 86 (ClientPlayer.PRIZE_PET_MONEY, ClientPlayer.lua:177).
    ("players", "pet_money", "INTEGER NOT NULL DEFAULT 0"),
    # B3 demon onslaught: runs today and their day.
    ("players", "mojun_times", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "mojun_day", "TEXT NOT NULL DEFAULT ''"),
    # B8 divine ruins (ClientPlayer.last_god_level/last_god_chest/is_draw).
    ("players", "last_god_level", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "last_god_chest", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_cd_until", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_reset_used", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_clean_used", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_is_draw", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_day", "TEXT NOT NULL DEFAULT ''"),
    # B9 artifact (ClientPlayer.artifact_smelt; the start kit flag, O-W3-10).
    ("players", "artifact_smelt", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "artifact_init", "INTEGER NOT NULL DEFAULT 0"),
    # B6 breakthrough and B7 rebirth (ClientHero fields 23, 24, 19).
    ("heroes", "breakthrough_level", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "breakthrough_score", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "transmigrate_level", "INTEGER NOT NULL DEFAULT 0"),
    # B10 angel advance and B4 radiance (ClientAngel fields 8, 9, 10).
    ("angels", "advance_level", "INTEGER NOT NULL DEFAULT 0"),
    ("angels", "advance_score", "INTEGER NOT NULL DEFAULT 0"),
    ("angels", "glory_level", "INTEGER NOT NULL DEFAULT 0"),
    ("angels", "glory_star", "INTEGER NOT NULL DEFAULT 0"),
    # A5b: category 70 (ClientPlayer.COST_GVE_TYPE, ClientPlayer.lua:157),
    # what blessing decompose pays; sent as ClientPlayer.guildlevel_point
    # (ClientPlayer.lua:436).
    ("players", "gve_money", "INTEGER NOT NULL DEFAULT 0"),
    # A5b: breakthrough.week_key (the Monday of the 05:00 week) the heroes'
    # breakthrough_score belong to; '' = never stamped (h12024).
    ("players", "breakthrough_week", "TEXT NOT NULL DEFAULT ''"),
    # A5b for B8 divine ruins. GodChallengeRes.fight_status: bit k = group k
    # of the current stage beaten (ClientPlayer.lua:541-548), 0 after a
    # reset (NpcTowerUI.lua:350). GodChallengeRes.heros/.angel: the units that
    # already fought on this floor (excludeHeros/excludeAngels,
    # NpcTowerUI.lua:914), JSON lists like stores.slots. The resets and
    # sweeps bought today, God(Query)BuyLevelResetRes.used and
    # God(Query)BuyChapterCleanRes.used (NpcTowerUI.lua:329,
    # NpcTowerSweepDetailUI.lua:61); god_reset_used/god_clean_used stay the
    # ones spent.
    ("players", "god_fight_status", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_rest_heroes", "TEXT NOT NULL DEFAULT '[]'"),
    ("players", "god_rest_angels", "TEXT NOT NULL DEFAULT '[]'"),
    ("players", "god_reset_bought", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "god_clean_bought", "INTEGER NOT NULL DEFAULT 0"),
    # A5b for B7 rebirth: ClientHero.max_level "历史最高等级" (ClientHero.lua:164),
    # the highest level the hero ever reached, kept when a rebirth drops
    # `level`. 0 = never above the current level; the value sent is
    # max(level, max_level). Not a level cap (LevelHelp.lua:16-36 caps by the
    # player level only).
    ("heroes", "max_level", "INTEGER NOT NULL DEFAULT 0"),
    # Run 13 fix: the soul stone (an item_diamond_info entry) store 7 takes in
    # payment during its current stay, ClientStore.item (MysteryData.lua:52-54).
    ("players", "legends_item", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 4 A7, the profile: ClientPlayer.avatar_type (field 19, "1默认的
    # 2英雄 3女神", ClientPlayer.lua:25) and change_nickname (field 23, "是否免费
    # 修改过名字 0没有,1有", ClientPlayer.lua:38).
    ("players", "avatar_type", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "change_nickname", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 4 A8, the Phase B groundwork. B7 catacombs: category 81
    # (ClientPlayer.COST_DEVIL_TRY 魔王地宫代币, ClientPlayer.lua:170, sent as
    # ClientPlayer.devil_money), the floor being climbed, the sweep's floor,
    # type and cooldown end, sweeps used and bought, resets used, the three
    # stage states ("0,0,0"), the resting team, the highest floor ever
    # cleared and the day_key(5) the daily counters belong to.
    ("players", "devil_money", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_layer", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_clean_layer", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_type", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_clean_until", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_clean_used", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_buy_cnt", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_reset_cnt", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_floor_state", "TEXT NOT NULL DEFAULT ''"),
    ("players", "devil_team", "TEXT NOT NULL DEFAULT ''"),
    ("players", "devil_first_cleared", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "devil_day", "TEXT NOT NULL DEFAULT ''"),
    # B2 divine soul: the exp pool and the pray tower (pray_god_soul.id).
    ("players", "god_soul_pool", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "last_pray_id", "INTEGER NOT NULL DEFAULT 0"),
    # B3 chronicles: the cooldown seconds piled up and the epoch they count from.
    ("players", "memory_cd", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "memory_cd_at", "INTEGER NOT NULL DEFAULT 0"),
    # ClientHero fields 25/26 (B8 rune engraving), 28/29 (B1 upgrade soul;
    # O-W4-17: no row yet is idx 1 level 0), 17 (B4, the awaken_info.entry,
    # 0 = none, ClientHero.lua:30) and B9's chosen line and resets.
    ("heroes", "rune_develop_level", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "rune_develop_score", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "upgrade_soul_idx", "INTEGER NOT NULL DEFAULT 1"),
    ("heroes", "upgrade_soul_level", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "awaken", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "star_soul_line", "INTEGER NOT NULL DEFAULT 0"),
    ("heroes", "star_soul_resets", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 5 A5, the Phase B groundwork. The seed the arena bots are built
    # from (O-W5-2), ClientPlayer.guild_id (field 31, the guilds row),
    # guild_level_time (33, "可加入公会的时间", ClientPlayer.lua:43), guild_money
    # (36, category 59 公会代币) and toparena_money (40, category 55 巅峰竞技场
    # 代币), ClientPlayer.lua:152-153, allProtos.proto:3338-3354.
    ("players", "arena_seed", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "guild_id", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "guild_money", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "guild_level_time", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "toparena_money", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 6 A2, the Phase B groundwork. B3 spar: spars used and their
    # day_key(5) (ClientDailyStats.pk_num, O-W6-5). B2 chat: the
    # TalkIgnoreLevelReq settings and the world lines sent on world_talk_day.
    ("players", "spar_used", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "spar_day", "TEXT NOT NULL DEFAULT ''"),
    ("players", "talk_ignore_level", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "talk_lang_closed", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "world_talks", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "world_talk_day", "TEXT NOT NULL DEFAULT ''"),
    # A3, O-W6-7: the part of guild_daily.activity that came from spent
    # energy (USE_ENERGY_CALC_ACTIVITY); the arena cap applies to the rest.
    ("guild_daily", "energy_activity", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 7 A2, O-W7-5: the comma-separated ranks of the last ancient-arena
    # list shown (B4); '' = none stored, the default four apply.
    ("top_arena", "offered", "TEXT NOT NULL DEFAULT ''"),
    # Wave 8 A2, O-W8-2: lifetime counters for carnival kinds 10 (energy
    # purchases, never reset, unlike buy_energy_used) and 11 (diamond buys in
    # the mystery merchant, store 2), and the goddess trial's highest floor
    # (kind 9).
    ("players", "energy_buys_total", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "mystery_diamond_buys_total", "INTEGER NOT NULL DEFAULT 0"),
    ("angeltrials", "best_level", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 9 A2, settled 6: score coins (category 72, ClientPlayer.cross_money)
    # and master coins (73, cross_rise_money), ClientPlayer.lua:159-160, 670-673.
    ("players", "cross_money", "INTEGER NOT NULL DEFAULT 0"),
    ("players", "cross_rise_money", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 10 B1, O-W10-1: the day's mirrored guild total (tdy_total_actives)
    ("guild_daily", "guild_activity", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 11 A2, settled 7: peak coins (category 79 COST_CROSS_PVP,
    # ClientPlayer.magic_money field 65), ClientPlayer.lua:86, 168, 678-679.
    ("players", "magic_money", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 12 A3a (pre-flight 03-12-2026): the snapshot's seed (O-W12-4). The
    # CREATE TABLE has it; this reaches a world made at dc245d4, whose sparda
    # table was created without it.
    ("sparda", "seed", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 13 A2, O-W13-1..10
    ("players", "nobility_level", "INTEGER NOT NULL DEFAULT 0"),  # ClientPlayer field 35 (settled 1-2)
    ("players", "nobility_exp", "INTEGER NOT NULL DEFAULT 0"),    # ClientPlayer field 34, progress inside the level
    ("sparda", "merit_day", "TEXT NOT NULL DEFAULT ''"),          # db.day_key(5) of merit_today (O-W13-4)
    ("sparda", "merit_today", "INTEGER NOT NULL DEFAULT 0"),      # mining + robbing merit paid on merit_day
    ("sparda", "rank_day", "TEXT NOT NULL DEFAULT ''"),           # the last closed merit day (O-W13-6)
    ("sparda", "rank_merit", "INTEGER NOT NULL DEFAULT 0"),       # its merit
    ("sparda", "boss", "TEXT NOT NULL DEFAULT '{}'"),             # JSON {"window", "joined", "guild_rank", "fights", "damage", "prize", "heroes", "angels", "pending", "mailed", "merits"} (O-W13-6..8); "merits" = {day: merit} for the last 4 closed days (pre-flight 04-12-2026)
    ("sparda", "events", "TEXT NOT NULL DEFAULT '{}'"),           # JSON {"day", "opened": [ids]} (O-W13-10)
    # Wave 14 A2, settled 11: 战功 (category 74 COST_GVG_TYPE, ClientPlayer.crusade_point field 59), ClientPlayer.lua:81, 161, 446-447, 674-675.
    ("players", "crusade_point", "INTEGER NOT NULL DEFAULT 0"),
    # Wave 18 A1
    ("players", "vip_xp", "INTEGER NOT NULL DEFAULT 0"),            # ClientPlayer field 30; every diamond spent + vouchers (O-W18-1)
    ("players", "vip_gift_flags2", "INTEGER NOT NULL DEFAULT 0"),   # ClientPlayer field 70; bit k = VIP k value pack bought
    ("players", "vip_gift_week", "TEXT NOT NULL DEFAULT ''"),       # ISO Monday of vip_gift_flags (O-W18-6)
    ("players", "vip_gift_flags", "INTEGER NOT NULL DEFAULT 0"),    # bit k = VIP k weekly pack bought this week
    ("players", "fund_deadline", "INTEGER NOT NULL DEFAULT 0"),     # epoch end of the purchase window, 0 = not stamped (O-W18-7)
    ("players", "fund_bought", "INTEGER NOT NULL DEFAULT 0"),       # 1 once the launch fund is bought
    ("players", "fund_flags", "INTEGER NOT NULL DEFAULT 0"),        # bit i = open_server_prize row i+1 claimed
    ("players", "money_cat_week", "TEXT NOT NULL DEFAULT ''"),      # ISO Monday of money_cat_times (O-W18-8)
    ("players", "money_cat_times", "INTEGER NOT NULL DEFAULT 0"),   # spins used that week
    # Wave 19 B2
    ("players", "mystery_bought", "INTEGER NOT NULL DEFAULT 0"),  # store 2 bought for store_info(2).buy_cost (O-W19-2; ClientPlayer.buy_store)
    # Wave 20 A1
    ("players", "card_master_gacha", "INTEGER NOT NULL DEFAULT 0"),  # ClientPlayer field 63, category 77 tickets (O-W20-6)
    ("players", "card_master_points", "INTEGER NOT NULL DEFAULT 0"),  # ClientPlayer field 64, points of card_master_week
    ("players", "card_master_week", "TEXT NOT NULL DEFAULT ''"),  # ISO Monday of the points, box claims and exchanges
    ("players", "first_recharge_claimed", "INTEGER NOT NULL DEFAULT 0"),  # 1 once 5_2329 paid drop 900 (O-W20-8)
    ("magic", "auto_inspire", "INTEGER NOT NULL DEFAULT 0"),  # 1 = fill morale before each knock-out round (O-W20-10)
)

# Wave 18 A1, O-W18-1: every diamond decrease is a spend and counts 1:1 as VIP
# exp, on any code path (db.spend, the gacha charge, the banquet, any future
# one), inside the caller's transaction so a rollback undoes it. Run in
# connect() after ensure_columns, so an older world has vip_xp first.
VIP_XP_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS players_vip_xp_on_spend
AFTER UPDATE OF diamond ON players
WHEN NEW.diamond < OLD.diamond
BEGIN
    UPDATE players SET vip_xp = vip_xp + (OLD.diamond - NEW.diamond) WHERE id = NEW.id;
END;
"""


def day_key(hour: int, now: float | None = None) -> str:
    """The local ISO date of `now` minus `hour` hours: the day a daily counter
    belongs to when the day starts at hour:00 (O-W2-1, 05:00 for the free
    draw, daily tasks and angel trials)."""
    now = time.time() if now is None else float(now)
    return datetime.fromtimestamp(now - int(hour) * 3600).date().isoformat()


def ensure_columns(conn: sqlite3.Connection) -> None:
    for table, column, decl in ADDED_COLUMNS:
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    conn.commit()


def connect(path: Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.commit()
    ensure_columns(conn)
    conn.executescript(VIP_XP_TRIGGER)
    return conn


def find_player(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM players WHERE username = ?", (username,)
    ).fetchone()


def create_player(
    conn: sqlite3.Connection,
    username: str,
    nickname: str,
    guide_id: int,
    gold: int = 0,
    diamond: int = 0,
    energy: int = 60,
    max_energy: int = 60,
) -> int:
    cur = conn.execute(
        "INSERT INTO players (username, nickname, guide_id, gold, diamond,"
        " energy, max_energy, energy_at, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            username, nickname, guide_id, int(gold), int(diamond),
            int(energy), int(max_energy), int(time.time()),
            datetime.now(UTC).isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def grant_hero(
    conn: sqlite3.Connection,
    player_id: int,
    entry: int,
    quality: int,
    star: int = 1,
    level: int = 1,
    xp: int = 0,
    commit: bool = True,
) -> int:
    cur = conn.execute(
        "INSERT INTO heroes (player_id, entry, quality, star, level, xp)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (int(player_id), int(entry), int(quality), int(star), int(level), int(xp)),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def grant_item(
    conn: sqlite3.Connection, player_id: int, entry: int, amount: int,
    commit: bool = True,
) -> int:
    """Upsert on (player_id, entry) and return the new absolute amount.

    The client keeps one ClientStock per item entry (RoleData:updateItemNum
    looks items up by entry), so the server does too.
    """
    conn.execute(
        "INSERT INTO items (player_id, entry, amount) VALUES (?, ?, ?)"
        " ON CONFLICT(player_id, entry) DO UPDATE SET amount = amount + ?",
        (int(player_id), int(entry), int(amount), int(amount)),
    )
    if commit:
        conn.commit()
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
        (int(player_id), int(entry)),
    ).fetchone()
    return int(row["amount"])


def take_item(
    conn: sqlite3.Connection, player_id: int, entry: int, amount: int,
    commit: bool = True,
) -> int:
    """Remove `amount` of an item and return the new absolute amount. Raises
    ValueError, writing nothing, when fewer are owned; callers check first and
    refuse with 327942. A row that reaches 0 is deleted: the client drops a
    stock at 0 (RoleData:updateItemNum, RoleData.lua:1275-1287) but would list
    a 0-amount ClientStock sent at login (RoleData.lua:1021-1024)."""
    row = conn.execute(
        "SELECT amount FROM items WHERE player_id = ? AND entry = ?",
        (int(player_id), int(entry)),
    ).fetchone()
    have = int(row["amount"]) if row else 0
    if int(amount) < 0 or have < int(amount):
        raise ValueError(f"item {entry}: have {have}, need {amount}")
    if have == int(amount):
        conn.execute(
            "DELETE FROM items WHERE player_id = ? AND entry = ?",
            (int(player_id), int(entry)),
        )
    else:
        conn.execute(
            "UPDATE items SET amount = amount - ? WHERE player_id = ? AND entry = ?",
            (int(amount), int(player_id), int(entry)),
        )
    if commit:
        conn.commit()
    return have - int(amount)


def spend(
    conn: sqlite3.Connection, player_id: int, gold: int = 0, diamond: int = 0,
    commit: bool = True,
) -> None:
    """Take gold and diamonds together. Raises ValueError, writing nothing, when
    either balance is too low."""
    row = conn.execute(
        "SELECT gold, diamond FROM players WHERE id = ?", (int(player_id),)
    ).fetchone()
    if row is None:
        raise ValueError(f"player {player_id} not found")
    if int(gold) < 0 or int(diamond) < 0:
        raise ValueError(f"negative spend gold {gold} diamond {diamond}")
    if int(row["gold"]) < int(gold) or int(row["diamond"]) < int(diamond):
        raise ValueError(
            f"player {player_id}: gold {row['gold']}/{gold},"
            f" diamond {row['diamond']}/{diamond}"
        )
    conn.execute(
        "UPDATE players SET gold = gold - ?, diamond = diamond - ? WHERE id = ?",
        (int(gold), int(diamond), int(player_id)),
    )
    if commit:
        conn.commit()


def ensure_today(conn: sqlite3.Connection, player_id: int, today_iso: str) -> None:
    """On the first call of a new day (ISO YYYY-MM-DD), zero the daily purchase
    counters. Later calls the same day change nothing."""
    conn.execute(
        "UPDATE players SET buy_energy_used = 0, buy_gold_used = 0, daily_day = ?"
        " WHERE id = ? AND daily_day != ?",
        (str(today_iso), int(player_id), str(today_iso)),
    )
    conn.commit()


def set_hero_items(conn: sqlite3.Connection, hero_id: int, items: list[int]) -> None:
    """Write the six gear slots item0..item5 of one heroes row."""
    values = [int(v) for v in items]
    if len(values) != 6:
        raise ValueError(f"a hero has six gear slots, got {len(values)}")
    conn.execute(
        "UPDATE heroes SET item0 = ?, item1 = ?, item2 = ?, item3 = ?, item4 = ?,"
        " item5 = ? WHERE id = ?",
        (*values, int(hero_id)),
    )
    conn.commit()


def angels_of(conn: sqlite3.Connection, player_id: int) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM angels WHERE player_id = ? ORDER BY id", (int(player_id),)
        )
    )


def grant_angel(
    conn: sqlite3.Connection, player_id: int, entry: int, level: int, star: int,
    commit: bool = True,
) -> int:
    """Insert one angel. The (player_id, angel_entry) index makes a second grant
    of the same entry raise sqlite3.IntegrityError."""
    cur = conn.execute(
        "INSERT INTO angels (player_id, angel_entry, level, exp, star)"
        " VALUES (?, ?, ?, 0, ?)",
        (int(player_id), int(entry), int(level), int(star)),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def add_signet(
    conn: sqlite3.Connection, player_id: int, entry: int, commit: bool = True
) -> int:
    """Insert one unrolled, unequipped level-0 signet; returns its row id."""
    cur = conn.execute(
        "INSERT INTO signets (player_id, entry) VALUES (?, ?)",
        (int(player_id), int(entry)),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def add_god_soul(conn: sqlite3.Connection, player_id: int, entry: int) -> int:
    """Insert one level-1 divine soul in the bag; returns its row id."""
    cur = conn.execute(
        "INSERT INTO god_souls (player_id, entry) VALUES (?, ?)",
        (int(player_id), int(entry)),
    )
    conn.commit()
    return int(cur.lastrowid)


def add_artifact(conn: sqlite3.Connection, player_id: int, entry: int) -> int:
    """Insert one level-0, unequipped artifact; returns its row id."""
    cur = conn.execute(
        "INSERT INTO artifacts (player_id, entry) VALUES (?, ?)",
        (int(player_id), int(entry)),
    )
    conn.commit()
    return int(cur.lastrowid)


def heroes_of(conn: sqlite3.Connection, player_id: int) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM heroes WHERE player_id = ? ORDER BY id", (int(player_id),)
        )
    )


def items_of(conn: sqlite3.Connection, player_id: int) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM items WHERE player_id = ? ORDER BY id", (int(player_id),)
        )
    )


def set_guide_id(conn: sqlite3.Connection, player_id: int, guide_id: int) -> None:
    conn.execute(
        "UPDATE players SET guide_id = ? WHERE id = ?", (int(guide_id), int(player_id))
    )
    conn.commit()


def refresh_energy(
    conn: sqlite3.Connection, cfg, row: sqlite3.Row, now: int | None = None
) -> sqlite3.Row:
    """Lazy regeneration. variables.PLAYER_ENERGY_RECOVER (1) energy per
    PLAYER_ENERGY_RECOVER_CYCLE (360 s), capped at xp_for_level(level).max_energy.
    The client reads the same two keys for its own notification
    (MyGroupInfoData.lua:131-146); xp_for_level.levelup_recovery_energy is the
    level-up bonus, not the regen rate.

    `now` is injectable so the regeneration is testable without a real clock.
    A Plan A row migrated to energy_at = 0 therefore reads as idle since the
    epoch and fills to its cap on the first refresh, which is what a character
    left alone for weeks would have anyway.
    """
    now = int(time.time()) if now is None else int(now)
    cycle = cfg.variable_int("PLAYER_ENERGY_RECOVER_CYCLE", 360)
    per_cycle = cfg.variable_int("PLAYER_ENERGY_RECOVER", 1)
    # Config returns None for a level it does not know (xp_for_level stops at
    # 105); the stored cap stands in rather than crashing the login.
    level_row = cfg.xp_for_level(int(row["level"]))
    max_energy = int(level_row["max_energy"]) if level_row else int(row["max_energy"])
    energy = int(row["energy"])
    energy_at = int(row["energy_at"])
    cycles = 0 if cycle <= 0 else max(0, (now - energy_at) // cycle)
    if energy < max_energy and cycles:
        energy = min(max_energy, energy + cycles * per_cycle)
        # Only whole cycles are consumed: the remainder carries over.
        energy_at = energy_at + cycles * cycle
    if energy >= max_energy:
        # Prize and bought energy may sit above the cap (GameResourcePanel.lua:189
        # shows it unclamped): regeneration adds nothing there and never cuts it.
        energy_at = now
    conn.execute(
        "UPDATE players SET energy = ?, max_energy = ?, energy_at = ? WHERE id = ?",
        (energy, max_energy, energy_at, int(row["id"])),
    )
    conn.commit()
    return conn.execute(
        "SELECT * FROM players WHERE id = ?", (int(row["id"]),)
    ).fetchone()


def spend_energy(conn: sqlite3.Connection, player_id: int, amount: int) -> None:
    conn.execute(
        "UPDATE players SET energy = MAX(0, energy - ?) WHERE id = ?",
        (int(amount), int(player_id)),
    )
    conn.commit()


def add_energy(
    conn: sqlite3.Connection, cfg, player_id: int, amount: int, over_cap: bool = False,
    commit: bool = True,
) -> None:
    """Add up to the level's max_energy, never cutting energy already above
    it (350/152 + 100 was cut to 152, run 25 row 10); with over_cap, add the
    whole amount (the lunch / dinner daily prize, events.KIND_TIME_WINDOW)."""
    if over_cap:
        conn.execute(
            "UPDATE players SET energy = energy + ? WHERE id = ?",
            (int(amount), int(player_id)),
        )
        if commit:
            conn.commit()
        return
    row = conn.execute(
        "SELECT * FROM players WHERE id = ?", (int(player_id),)
    ).fetchone()
    level_row = cfg.xp_for_level(int(row["level"]))
    cap = int(level_row["max_energy"]) if level_row else int(row["max_energy"])
    conn.execute(
        "UPDATE players SET energy = MAX(energy, MIN(?, energy + ?)) WHERE id = ?",
        (cap, int(amount), int(player_id)),
    )
    if commit:
        conn.commit()


def level_progress(
    conn: sqlite3.Connection, player_id: int, level: int
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM levels WHERE player_id = ? AND level = ?",
        (int(player_id), int(level)),
    ).fetchone()


def levels_of(conn: sqlite3.Connection, player_id: int) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM levels WHERE player_id = ? ORDER BY level",
            (int(player_id),),
        )
    )


def upsert_level(
    conn: sqlite3.Connection,
    player_id: int,
    level: int,
    star: int | None = None,
    count_delta: int = 0,
    reset_count: int | None = None,
) -> sqlite3.Row | None:
    """Stars only ever go up; count counts plays."""
    conn.execute(
        "INSERT INTO levels (player_id, level) VALUES (?, ?)"
        " ON CONFLICT(player_id, level) DO NOTHING",
        (int(player_id), int(level)),
    )
    if star is not None:
        conn.execute(
            "UPDATE levels SET star = MAX(star, ?) WHERE player_id = ? AND level = ?",
            (int(star), int(player_id), int(level)),
        )
    if count_delta:
        conn.execute(
            "UPDATE levels SET count = count + ? WHERE player_id = ? AND level = ?",
            (int(count_delta), int(player_id), int(level)),
        )
    if reset_count is not None:
        conn.execute(
            "UPDATE levels SET reset_count = ? WHERE player_id = ? AND level = ?",
            (int(reset_count), int(player_id), int(level)),
        )
    conn.commit()
    return level_progress(conn, player_id, level)


def chapters_of(conn: sqlite3.Connection, player_id: int) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM chapters WHERE player_id = ? ORDER BY chapter",
            (int(player_id),),
        )
    )


def set_chapter_award(
    conn: sqlite3.Connection, player_id: int, chapter: int, award: int
) -> None:
    conn.execute(
        "INSERT INTO chapters (player_id, chapter, award) VALUES (?, ?, ?)"
        " ON CONFLICT(player_id, chapter) DO UPDATE SET award = ?",
        (int(player_id), int(chapter), int(award), int(award)),
    )
    conn.commit()


def put_pending_fight(
    conn: sqlite3.Connection, player_id: int, mode: str, stage: int, data,
    now: int | None = None,
) -> None:
    """Open the player's fight in `mode` (S-403), replacing any older one."""
    now = int(time.time()) if now is None else int(now)
    conn.execute(
        "INSERT OR REPLACE INTO pending_fights"
        " (player_id, mode, stage, entered_at, data) VALUES (?, ?, ?, ?, ?)",
        (int(player_id), mode, int(stage), now, json.dumps([list(t) for t in data])),
    )
    conn.commit()


def take_pending_fight(
    conn: sqlite3.Connection, player_id: int, mode: str, stage: int,
    max_age: int, now: int | None = None,
) -> tuple[list[tuple], int] | None:
    """Close the player's open fight in `mode` for `stage` and return its data
    and entry time. None when there is none, or it is for another stage (left
    open), or it is older than max_age seconds (dropped)."""
    now = int(time.time()) if now is None else int(now)
    row = conn.execute(
        "SELECT * FROM pending_fights WHERE player_id = ? AND mode = ?",
        (int(player_id), mode),
    ).fetchone()
    if row is None or int(row["stage"]) != int(stage):
        return None
    conn.execute(
        "DELETE FROM pending_fights WHERE player_id = ? AND mode = ?",
        (int(player_id), mode),
    )
    conn.commit()
    if now - int(row["entered_at"]) > int(max_age):
        return None
    return [tuple(t) for t in json.loads(row["data"])], int(row["entered_at"])


def set_last_level(conn: sqlite3.Connection, player_id: int, level: int) -> None:
    conn.execute(
        "UPDATE players SET last_level = ? WHERE id = ?", (int(level), int(player_id))
    )
    conn.commit()


def add_player_xp(
    conn: sqlite3.Connection, cfg, player_id: int, amount: int, commit: bool = True
) -> dict:
    """xp_for_level.player_xp_for_next_level is the cost of the next level, and
    levelup_recovery_energy is the energy a level-up hands out (it is not the
    regeneration rate: that is variables.PLAYER_ENERGY_RECOVER)."""
    row = conn.execute("SELECT * FROM players WHERE id = ?", (int(player_id),)).fetchone()
    before = (int(row["level"]), int(row["xp"]), int(row["energy"]), int(row["max_energy"]))
    level, xp, energy, max_energy = before
    while True:
        need_row = cfg.xp_for_level(level)
        if need_row is None:
            break
        need = int(need_row["player_xp_for_next_level"] or 0)
        if need <= 0 or xp + amount < need:
            break
        amount -= need - xp
        xp = 0
        level += 1
        new_row = cfg.xp_for_level(level)
        if new_row is None:
            # The top of xp_for_level (lvl 105): there is no next level to go to.
            level -= 1
            break
        max_energy = int(new_row["max_energy"])
        # Capped as before, but energy already above the cap is never cut.
        energy = max(energy, min(
            max_energy, energy + int(new_row["levelup_recovery_energy"] or 0)
        ))
    xp += amount
    conn.execute(
        "UPDATE players SET level = ?, xp = ?, energy = ?, max_energy = ? WHERE id = ?",
        (level, xp, energy, max_energy, int(player_id)),
    )
    if commit:
        conn.commit()
    after = (level, xp, energy, max_energy)
    return {"before": before, "after": after, "levelled": after[0] != before[0]}


def add_hero_xp(
    conn: sqlite3.Connection, cfg, player_id: int, entries, amount: int,
    commit: bool = True,
) -> list[tuple[int, int, int]]:
    """One xp grant per hero entry that fought. A hero cannot pass
    xp_for_level(player level).hero_max_level, and at that cap its xp stops
    at need - 1, the "full" state training holds (O-W2-9; run 38a N-01 showed
    EXP 252287/252000). commit=False leaves the commit to the caller."""
    player = conn.execute(
        "SELECT * FROM players WHERE id = ?", (int(player_id),)
    ).fetchone()
    caps = cfg.xp_for_level(int(player["level"]))
    cap = int(caps["hero_max_level"]) if caps else 1
    out: list[tuple[int, int, int]] = []
    for entry in {int(e) for e in entries if int(e)}:
        row = conn.execute(
            "SELECT * FROM heroes WHERE player_id = ? AND entry = ? ORDER BY id",
            (int(player_id), entry),
        ).fetchone()
        if row is None:
            continue
        level, xp = _settle_hero_xp(cfg, int(row["level"]), int(row["xp"]) + int(amount), cap)
        conn.execute(
            "UPDATE heroes SET level = ?, xp = ? WHERE id = ?", (level, xp, int(row["id"]))
        )
        out.append((entry, level, xp))
    if commit:
        conn.commit()
    return out


def _settle_hero_xp(cfg, level: int, xp: int, cap: int) -> tuple[int, int]:
    """Level a hero up through its xp while below cap; at the cap the xp
    stops at need - 1 (run 38a N-01)."""
    while level < cap:
        need_row = cfg.xp_for_level(level)
        need = int(need_row["hero_xp_for_next_level"] or 0) if need_row else 0
        if need <= 0 or xp < need:
            break
        xp -= need
        level += 1
    if level >= cap:
        need_row = cfg.xp_for_level(level)
        need = int(need_row["hero_xp_for_next_level"] or 0) if need_row else 0
        if need > 0:
            xp = min(xp, need - 1)
    return level, xp


def settle_stored_hero_xp(conn: sqlite3.Connection, cfg, player_id: int) -> int:
    """Run 38b N-03: a hero row banked past its bar by the code before the
    N-01 fix (EXP 252287/252000) is settled at login the way the next xp
    grant would settle it, so the client never shows xp above the need.
    Rows already in range are not written. Returns the rows changed."""
    player = conn.execute(
        "SELECT level FROM players WHERE id = ?", (int(player_id),)
    ).fetchone()
    if player is None:
        return 0
    caps = cfg.xp_for_level(int(player["level"]))
    cap = int(caps["hero_max_level"]) if caps else 1
    changed = 0
    for row in conn.execute(
        "SELECT id, level, xp FROM heroes WHERE player_id = ?", (int(player_id),)
    ).fetchall():
        before = (int(row["level"]), int(row["xp"]))
        after = _settle_hero_xp(cfg, before[0], before[1], cap)
        if after != before:
            conn.execute(
                "UPDATE heroes SET level = ?, xp = ? WHERE id = ?", (*after, int(row["id"]))
            )
            log.info("hero row %d xp settled at login: level/xp %s -> %s",
                     int(row["id"]), before, after)
            changed += 1
    if changed:
        conn.commit()
    return changed


def add_angel_xp(
    conn: sqlite3.Connection, cfg, player_id: int, angel_entry: int, amount: int,
    commit: bool = True,
) -> tuple[int, int] | None:
    """stage_info.angel_xp for the fielded angel, levelled through
    xp_for_level.angel_xp_for_next_level and capped at angel_info.max_level.
    LevelOutReq.angel is the angel_entry (BattleFactoryLevel.lua:361-369),
    0 when none fought. Returns the new (level, exp), or None for no angel.
    commit=False leaves the commit to the caller."""
    if not angel_entry:
        return None
    row = conn.execute(
        "SELECT * FROM angels WHERE player_id = ? AND angel_entry = ?",
        (player_id, angel_entry),
    ).fetchone()
    if row is None:
        log.warning(
            "5_2203 names angel %d, which player %d does not own; no angel xp",
            angel_entry, player_id,
        )
        return None
    info = cfg.angel_by_star(angel_entry, int(row["star"]))
    if info is None:
        raise KeyError(
            f"angel_info has no row for angel {angel_entry} star {row['star']}"
        )
    cap = int(info["max_level"])
    level, exp = int(row["level"]), int(row["exp"]) + int(amount)
    while level < cap:
        need_row = cfg.xp_for_level(level)
        need = int(need_row["angel_xp_for_next_level"] or 0) if need_row else 0
        if need <= 0 or exp < need:
            break
        exp -= need
        level += 1
    conn.execute(
        "UPDATE angels SET level = ?, exp = ? WHERE id = ?",
        (level, exp, int(row["id"])),
    )
    if commit:
        conn.commit()
    return level, exp
