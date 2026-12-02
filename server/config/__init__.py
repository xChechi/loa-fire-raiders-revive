"""Read-only typed lookups over the client config tables (spec 3.1).

The stock .db files under .stock/assets/res/data/split are the single source of
truth for game data; nothing is copied or converted. Every connection is opened
mode=ro, one per .db file, lazily, and kept for the process lifetime.

Table and column names interpolated into the SQL below are literals from this
module, never request data.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SPLIT_RELPATH = Path("assets/res/data/split")

# DataManager.DROP_BASE_SPLIT, DataManager.lua:14. Groups at or above this id
# live in drop_base_2.db, table drop_base_2, whose columns are TEXT.
DROP_BASE_SPLIT = 10_000_000


def parse_rate_ladder(text: str) -> list[tuple[int, float]]:
    """'0:0|90:0.02|…|180:1' (hero_breakthrough_info.rate,
    angel_advance_info.rate) as (score, rate) pairs in the table's order."""
    out: list[tuple[int, float]] = []
    for step in str(text or "").split("|"):
        if not step:
            continue
        score, rate = step.split(":")
        out.append((int(float(score)), float(rate)))
    return out


class Config:
    def __init__(self, split_dir: Path) -> None:
        self.split_dir = Path(split_dir)
        self._conns: dict[str, sqlite3.Connection] = {}
        self._memo: dict[str, list] = {}   # the stock is read-only: hot lists read once

    @classmethod
    def load(cls, stock_dir: Path) -> "Config":
        return cls(Path(stock_dir) / SPLIT_RELPATH)

    def conn(self, db_name: str) -> sqlite3.Connection:
        cached = self._conns.get(db_name)
        if cached is None:
            path = (self.split_dir / f"{db_name}.db").resolve()
            # A sqlite URI needs forward slashes even on Windows.
            cached = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
            cached.row_factory = sqlite3.Row
            self._conns[db_name] = cached
        return cached

    def close(self) -> None:
        for conn in self._conns.values():
            conn.close()
        self._conns.clear()

    def _one(self, db: str, table: str, column: str, value):
        return self.conn(db).execute(
            f"SELECT * FROM {table} WHERE {column} = ?", (value,)
        ).fetchone()

    def _all(self, db: str, table: str, where: str, params: tuple) -> list:
        return list(self.conn(db).execute(f"SELECT * FROM {table} {where}", params))

    # --- stages and chapters ------------------------------------------------
    def stage(self, entry: int):
        return self._one("stage_info", "stage_info", "entry", int(entry))

    def stages_in_chapter(self, chapter: int) -> list:
        return self._all(
            "stage_info", "stage_info",
            "WHERE chapter = ? ORDER BY CAST(idx AS INTEGER)", (int(chapter),),
        )

    def chapter(self, entry: int):
        return self._one("chapter_info", "chapter_info", "entry", int(entry))

    def chapters_of_type(self, type_: int = 1) -> list:
        return self._all(
            "chapter_info", "chapter_info",
            "WHERE type = ? ORDER BY CAST(idx AS INTEGER)", (int(type_),),
        )

    def first_stage(self, chapter_type: int = 1) -> int:
        """LevelManager.comEntryTable[1][1]: first stage of the first chapter."""
        chapters = self.chapters_of_type(chapter_type)
        return int(self.stages_in_chapter(int(chapters[0]["entry"]))[0]["entry"])

    def next_stage(self, entry: int) -> int:
        """LevelManager:readStageInfo nextLevel: the next idx in this chapter,
        else the first stage of the next chapter of the same type, else itself.
        """
        row = self.stage(entry)
        if row is None:
            return int(entry)
        chapter_entry = int(row["chapter"])
        siblings = [int(r["entry"]) for r in self.stages_in_chapter(chapter_entry)]
        here = siblings.index(int(entry))
        if here + 1 < len(siblings):
            return siblings[here + 1]
        chapter_row = self.chapter(chapter_entry)
        if chapter_row is None:
            return int(entry)
        entries = [int(c["entry"]) for c in self.chapters_of_type(int(chapter_row["type"]))]
        at = entries.index(chapter_entry)
        for following in entries[at + 1:]:
            stages = self.stages_in_chapter(following)
            if stages:
                return int(stages[0]["entry"])
        return int(entry)

    # --- heroes -------------------------------------------------------------
    def hero(self, entry: int):
        return self._one("hero_info", "hero_info", "entry", int(entry))

    def hero_qualities(self, hero: int) -> list:
        key = f"hero_qualities:{int(hero)}"
        if key not in self._memo:
            self._memo[key] = self._all(
                "hero_quality", "hero_quality",
                "WHERE hero = ? ORDER BY CAST(quality AS INTEGER)", (int(hero),),
            )
        return list(self._memo[key])

    def hero_growth(self, hero: int, star: int):
        rows = self._all(
            "hero_growth", "hero_growth", "WHERE hero = ? AND star = ?",
            (int(hero), int(star)),
        )
        return rows[0] if rows else None

    def npc(self, entry: int):
        return self._one("npc_info", "npc_info", "entry", int(entry))

    def hero_quality_row(self, hero: int, quality: int):
        """None when the (hero, quality) row is missing; hero.quality_row_for
        keeps its own fallback to the lowest quality."""
        rows = self._all(
            "hero_quality", "hero_quality", "WHERE hero = ? AND quality = ?",
            (int(hero), int(quality)),
        )
        return rows[0] if rows else None

    # --- skills and function unlocks (Wave 2) --------------------------------
    def spell(self, entry: int):
        return self._one("spell_info", "spell_info", "entry", int(entry))

    def spell_level_up(self, level: int):
        """spell0..spell3: the highest skill level a hero of this level may
        reach (RoleSkillRender.lua:236-263)."""
        return self._one("spell_level_up", "spell_level_up", "level", int(level))

    def function_unlock(self, entry: int) -> int:
        """function.unlock_level, the player level a feature opens at
        (FunctionType:checkIsOpend, FunctionType.lua:1152-1180). `function`
        is an SQL keyword, hence the brackets."""
        row = self._one("functions", "[function]", "entry", int(entry))
        if row is None:
            raise KeyError(f"function has no row for {entry}")
        return int(row["unlock_level"] or 0)

    # --- training (Wave 2) ---------------------------------------------------
    def train_slots(self) -> list:
        return self._all("train_info", "train_info", "ORDER BY entry", ())

    def train_quality(self, train: int, quality: int):
        rows = self._all(
            "train_quality", "train_quality", "WHERE train = ? AND quality = ?",
            (int(train), int(quality)),
        )
        return rows[0] if rows else None

    def train_level_xp(self, level: int, quality: int):
        """Keyed by player level and slot quality (TrainUI.lua:646-656)."""
        rows = self._all(
            "train_level_xp", "train_level_xp", "WHERE level = ? AND quality = ?",
            (int(level), int(quality)),
        )
        return rows[0] if rows else None

    # --- gold trial (Wave 2 B4) ----------------------------------------------
    def gold_trails_exchange(self) -> list:
        """Damage bands and their gold rate, in the order getCoinByDamage
        walks them (BattleFactoryCoinTry.lua:135-160)."""
        return self._all(
            "gold_trails_exchange_info", "gold_trails_exchange_info",
            "ORDER BY damage", (),
        )

    def gold_trails_limit(self, level: int):
        """The gold cap per run for a player level (BattleFactoryCoinTry.lua:33)."""
        return self._one(
            "gold_trails_gold_limit", "gold_trails_gold_limit", "level", int(level)
        )

    def gold_trails_prizes(self) -> list:
        """The damage prize ladder sorted by damage, as RoleData.lua:834-838
        sorts it; bit k of the prize flags is row k."""
        return self._all(
            "gold_trails_prize_info", "gold_trails_prize_info", "ORDER BY damage", ()
        )

    # --- hero trials (Wave 2 B5) ---------------------------------------------
    def herotrials_stage(self, entry: int):
        return self._one(
            "herotrials_stage_info", "herotrials_stage_info", "entry", int(entry)
        )

    def herotrials_grade(self, entry: int):
        return self._one(
            "herotrials_grade_info", "herotrials_grade_info", "entry", int(entry)
        )

    # --- angel trials (Wave 2 B6) --------------------------------------------
    def angeltrials_level(self, level: int):
        return self._one(
            "angeltrials_level_info", "angeltrials_level_info", "level", int(level)
        )

    def angeltrials_buffs(self) -> list:
        return self._all(
            "angeltrials_buff_info", "angeltrials_buff_info", "ORDER BY id", ()
        )

    def angeltrials_treasure_cost(self, n: int) -> int | None:
        """The cost of the n-th treasure opened (1-based); None past the table."""
        row = self._one(
            "angeltrials_treasure_cost", "angeltrials_treasure_cost", "id", int(n)
        )
        return None if row is None else int(row["cost"])

    def angeltrials_treasure_drops(self) -> list:
        return self._all(
            "angeltrials_treasure_drop", "angeltrials_treasure_drop", "ORDER BY id", ()
        )

    def angeltrials_rank_award(self, rank: int) -> int | None:
        """The drop id for a rank. The table lists band ends (…, 20, 50, 100,
        …, 999999), so a rank takes the first row at or above it."""
        rows = self._all(
            "angeltrials_rank_award_info", "angeltrials_rank_award_info",
            "WHERE rank >= ? ORDER BY rank LIMIT 1", (int(rank),),
        )
        return int(rows[0]["drops"]) if rows else None

    # --- runes (Wave 2 B7) ---------------------------------------------------
    def hero_runes(self, hero: int) -> list[int] | None:
        """hero_rune_info rune0..rune4 (rune_info entries), None for a hero
        with no runes."""
        row = self._one("hero_rune_info", "hero_rune_info", "hero", int(hero))
        return None if row is None else [int(row[f"rune{i}"] or 0) for i in range(5)]

    def rune(self, entry: int):
        return self._one("rune_info", "rune_info", "entry", int(entry))

    def rune_level(self, rune: int, level: int):
        """rune_level_up is keyed by rune_info.rune (e.g. 10000), not by the
        rune_info entry."""
        rows = self._all(
            "rune_level_up", "rune_level_up", "WHERE entry = ? AND level = ?",
            (int(rune), int(level)),
        )
        return rows[0] if rows else None

    # --- Wave 3 (A5) ---------------------------------------------------------
    # Keyed on data columns only, never `id`: hero_breakthrough_info stores
    # id = NULL on every row, and four stock tables have an autoindex that
    # does not match their rows (docs/protocol-coverage-2026-11-25.md).
    def hero_constellations(self) -> list:
        """hero_constellation_info, the eight constellations in idx order."""
        return self._all(
            "hero_constellation_info", "hero_constellation_info", "ORDER BY idx", ()
        )

    def bless_medals(self) -> list:
        return self._all(
            "bless_medal_info", "bless_medal_info", "ORDER BY entry", ()
        )

    def bless_crystal(self, crystal_id: int, level: int):
        """bless_crystal_level_info stores every column as TEXT."""
        rows = self._all(
            "bless_crystal_level_info", "bless_crystal_level_info",
            "WHERE CAST(crystal_id AS INTEGER) = ? AND CAST(crystal_level AS INTEGER) = ?",
            (int(crystal_id), int(level)),
        )
        return rows[0] if rows else None

    def bless_rank(self, medal_id: int, level: int):
        """The medal's bless_medal_ranklevel row at rank `level` (0-15). The
        client looks rows up by `entry`, which the server sends as ranklevel
        (BlessBreakView.lua:30, BlessMedalDataHelp.lua:466). `score` is not a
        floor: the top row (level 15) has score 0, so how a score maps to a
        level is B1's to settle. The table stores TEXT."""
        rows = self._all(
            "bless_medal_ranklevel", "bless_medal_ranklevel",
            "WHERE CAST(medal_id AS INTEGER) = ? AND CAST(level AS INTEGER) = ?",
            (int(medal_id), int(level)),
        )
        return rows[0] if rows else None

    def angel_glory(self, level: int, star: int):
        rows = self._all(
            "angel_glory_info", "angel_glory_info", "WHERE level = ? AND star = ?",
            (int(level), int(star)),
        )
        return rows[0] if rows else None

    def signet(self, entry: int):
        return self._one("signet_info", "signet_info", "entry", int(entry))

    def signet_upgrade(self, star: int, level: int):
        rows = self._all(
            "signet_upgrade_info", "signet_upgrade_info", "WHERE star = ? AND level = ?",
            (int(star), int(level)),
        )
        return rows[0] if rows else None

    def signet_attributes(self) -> list:
        return self._all(
            "signet_attribute_info", "signet_attribute_info", "ORDER BY entry", ()
        )

    def signet_changes(self) -> list:
        return self._all(
            "signet_change_info", "signet_change_info", "ORDER BY entry", ()
        )

    def signet_set(self, set_entry: int, quality: int):
        """signet_set_info by (set_entry, quality), the key the client reads
        it by (StampRenderInfoPanel.lua:105,240): set_number, the stat
        (set_attribute_type, attribute_multi) or set_buff. A missing pair is a
        config error, not a miss."""
        rows = self._all(
            "signet_set_info", "signet_set_info", "WHERE set_entry = ? AND quality = ?",
            (int(set_entry), int(quality)),
        )
        if not rows:
            raise KeyError(f"signet_set_info has no row for set {set_entry} quality {quality}")
        return rows[0]

    def signet_quality(self, amount: int) -> int:
        """The quality a signet with `amount` sub attributes shows:
        signet_quality_info by amount (StampRenderInfoPanel.lua:42-48)."""
        row = self._one("signet_quality_info", "signet_quality_info", "amount", int(amount))
        if row is None:
            raise KeyError(f"signet_quality_info has no row for amount {amount}")
        return int(row["quality"])

    def hero_breakthrough(self, level: int):
        rows = self._all(
            "hero_breakthrough_info", "hero_breakthrough_info",
            "WHERE type = 1 AND hero_breakthrough_level = ?", (int(level),),
        )
        return rows[0] if rows else None

    def hero_transmigrate(self, level: int):
        rows = self._all(
            "hero_transmigrate", "hero_transmigrate", "WHERE transmigrate_level = ?",
            (int(level),),
        )
        return rows[0] if rows else None

    def angel_advance(self, level: int):
        rows = self._all(
            "angel_advance_info", "angel_advance_info", "WHERE type = 1 AND level = ?",
            (int(level),),
        )
        return rows[0] if rows else None

    def artifact(self, entry: int):
        return self._one("artifact_info", "artifact_info", "entry", int(entry))

    def artifact_level(self, level: int):
        """artifact_level_info's `entry` is the level (1-100, upgrade_exp1..6)."""
        return self._one("artifact_level_info", "artifact_level_info", "entry", int(level))

    def artifact_sets(self, set_entry: int, quality: int) -> list:
        """artifact_set rows of one set at one item quality, by set_number
        (the key the client reads them by, ArtifactDataHelp.lua:280, 335);
        [] when the pair has none. set_entry 0 is "no set" but still has one
        row, 37 "绿色装备" at quality 2 with set_number 0, which no piece
        count reaches; callers skip set_entry 0 themselves (artifact.sets)."""
        return self._all(
            "artifact_set", "artifact_set",
            "WHERE set_entry = ? AND quality = ? ORDER BY set_number",
            (int(set_entry), int(quality)),
        )

    # --- Wave 4 (plan B2 Wave 4, A8) ------------------------------------------
    # Keyed on data columns only: hero_rune_develop_info.id, hero_godhood_info.id,
    # pet_info.entry and pet_upgrade_info.entry are NULL on every row (a full
    # scan shows it; their broken autoindex makes count(entry) lie). A miss
    # raises KeyError naming the table.
    def _row_or_raise(self, table: str, where: str, params: tuple):
        rows = self._all(table, table, where, params)
        if not rows:
            raise KeyError(f"{table} has no row for {params}")
        return rows[0]

    def upgrade_souls(self) -> list:
        """upgrade_soul_info in id order (1..101, the ladder B1 climbs)."""
        rows = self._all("upgrade_soul_info", "upgrade_soul_info", "ORDER BY id", ())
        if [int(r["id"]) for r in rows] != list(range(1, len(rows) + 1)):
            raise KeyError("upgrade_soul_info ids are not 1..n")
        return rows

    def upgrade_soul(self, idx: int, level: int):
        return self._row_or_raise(
            "upgrade_soul_info", "WHERE idx = ? AND level = ?", (int(idx), int(level)))

    def god_soul(self, entry: int):
        return self._row_or_raise("god_soul_info", "WHERE entry = ?", (int(entry),))

    def god_soul_level(self, type_id: int, level: int):
        return self._row_or_raise(
            "god_soul_level_exp_info", "WHERE type_id = ? AND level = ?",
            (int(type_id), int(level)))

    def god_soul_value(self, entry: int, level: int):
        return self._row_or_raise(
            "god_soul_property_value_info", "WHERE god_soul_entry = ? AND level = ?",
            (int(entry), int(level)))

    def pray_tower(self, tower: int):
        """pray_god_soul by id 1..5 (need_gold 10000..100000)."""
        return self._row_or_raise("pray_god_soul", "WHERE id = ?", (int(tower),))

    def memory_books(self) -> list:
        """memory_chapter_info, the 12 chronicle books (req0..7, award0..7)."""
        return self._all("memory_chapter_info", "memory_chapter_info", "ORDER BY id", ())

    def memory_chapters(self, book: int) -> list:
        """The chronicle chapters of one book: chapter_info type 11 with
        args0 = book, in args1 order."""
        return self._all(
            "chapter_info", "chapter_info",
            "WHERE type = 11 AND args0 = ? ORDER BY CAST(args1 AS INTEGER)", (int(book),))

    def memory_stage(self, chapter: int, difficulty: int):
        """The stage of one difficulty (stage_info.idx 1..3) of a chronicle chapter."""
        return self._row_or_raise(
            "stage_info", "WHERE chapter = ? AND idx = ?", (int(chapter), int(difficulty)))

    @staticmethod
    def _cast_text_row(row) -> dict:
        """awaken_info stores every column as TEXT: numbers come back as int
        (float when they carry a point); name/desc stay text."""
        out = {}
        for key in row.keys():
            value = row[key]
            try:
                out[key] = int(value)
            except (TypeError, ValueError):
                try:
                    out[key] = float(value)
                except (TypeError, ValueError):
                    out[key] = value
        return out

    def awaken_step(self, node: int, idx: int) -> dict:
        """awaken_info of hero `node` at step idx 0..35 (the client's
        getTableByTwo("awaken_info", "node", hero, "idx", i), RoleData.lua:1973)."""
        return self._cast_text_row(self._row_or_raise(
            "awaken_info", "WHERE CAST(node AS INTEGER) = ? AND CAST(idx AS INTEGER) = ?",
            (int(node), int(idx))))

    def awaken_by_entry(self, entry: int) -> dict:
        """awaken_info by entry, what ClientHero.awaken names (ClientHero.lua:30)."""
        return self._cast_text_row(self._row_or_raise(
            "awaken_info", "WHERE CAST(entry AS INTEGER) = ?", (int(entry),)))

    def hero_godhood(self, idx: int, level: int, star: int):
        return self._row_or_raise(
            "hero_godhood_info", "WHERE idx = ? AND level = ? AND star = ?",
            (int(idx), int(level), int(star)))

    def devil_floors(self) -> list:
        """The 100 catacomb floors: chapter_info type 14 in idx order."""
        return self.chapters_of_type(14)

    def devil_stages(self, floor_entry: int) -> list:
        """The three stages of one catacomb floor, in idx order."""
        stages = self.stages_in_chapter(int(floor_entry))
        if not stages:
            raise KeyError(f"stage_info has no stage for catacomb floor {floor_entry}")
        return stages

    def rune_develop(self, level: int):
        return self._row_or_raise(
            "hero_rune_develop_info", "WHERE rune_develop_level = ?", (int(level),))

    def star_soul(self, idx: int, level: int):
        return self._row_or_raise(
            "star_soul_info", "WHERE idx = ? AND level = ?", (int(idx), int(level)))

    def pet(self, model: int):
        """pet_info by model 1000..9000 (the divine beast's id on the wire)."""
        return self._row_or_raise("pet_info", "WHERE model = ?", (int(model),))

    def pet_upgrade(self, pet: int, star: int):
        return self._row_or_raise(
            "pet_upgrade_info", "WHERE pet = ? AND star = ?", (int(pet), int(star)))

    def chest(self, entry: int):
        """chest_info by entry (type, drops, image), for the B8 divine-ruins
        chests. A missing entry is a config error, not a miss."""
        row = self._one("chest_info", "chest_info", "entry", int(entry))
        if row is None:
            raise KeyError(f"chest_info has no row for {entry}")
        return row

    def magic_army_recommend(self, level_entry: int):
        return self._one(
            "magic_army_recommand_info", "magic_army_recommand_info",
            "level_entry", int(level_entry),
        )

    # --- Wave 5 (plan B2 Wave 5, A5) ------------------------------------------
    # Keyed on data columns only. arena_daily_rank_prize_info (30 rows) and
    # toparena_rank_prize_info (28) have no id: `rank` is a tier ceiling, and a
    # rank takes the first tier at or above it. guild_level_info.entry is TEXT
    # ('1'..'50'). A miss raises KeyError naming the table.
    def _tier(self, table: str, column: str, rank: int) -> int:
        rows = self._all(table, table, "WHERE rank >= ? ORDER BY rank LIMIT 1", (int(rank),))
        if not rows:
            raise KeyError(f"{table} has no tier for rank {rank}")
        return int(rows[0][column])

    def arena_rank_prize(self, rank: int) -> int:
        """The daily rank drop id (mail 1110). `drops1` is read by no Lua and
        is empty from rank 11 on, so it is not used (O-W5-5)."""
        return self._tier("arena_daily_rank_prize_info", "drops", rank)

    def toparena_rank_prize(self, rank: int) -> int:
        """The ancient-arena coins (category 55) a rank earns per
        TOP_ARENA_AWARD_DURATION (O-W5-9). The last tier is 10000."""
        return self._tier("toparena_rank_prize_info", "amount", rank)

    def guild_level(self, level: int):
        """guild_level_info: exp to the next level and max_member (50 rows)."""
        return self._row_or_raise(
            "guild_level_info", "WHERE CAST(entry AS INTEGER) = ?", (int(level),))

    def guild_buildings(self) -> list:
        """guild_building_info, the 14 buildings with their unlock_level."""
        rows = self._all("guild_building_info", "guild_building_info", "ORDER BY entry", ())
        if not rows:
            raise KeyError("guild_building_info has no rows")
        return rows

    def guild_tech(self, building: int, effect_type: int, level: int):
        return self._row_or_raise(
            "guild_technology_info", "WHERE building = ? AND effect_type = ? AND level = ?",
            (int(building), int(effect_type), int(level)))

    def guild_tech_lines(self) -> list:
        """Every (building, effect_type) research line of guild_technology_info
        (11 in stock), as its level-1 row (unlock_level, exp), by building and
        effect_type. Full scan keyed on the data columns; a line without a
        level-1 row is a config error."""
        rows = self._all(
            "guild_technology_info", "guild_technology_info",
            "ORDER BY building, effect_type, level", ())
        if not rows:
            raise KeyError("guild_technology_info has no rows")
        lines: dict[tuple[int, int], object] = {}
        for row in rows:
            lines.setdefault((int(row["building"]), int(row["effect_type"])), row)
        for (building, effect_type), row in lines.items():
            if int(row["level"]) != 1:
                raise KeyError(
                    f"guild_technology_info ({building}, {effect_type}) has no level 1")
        return list(lines.values())

    def guild_active_rewards(self) -> list:
        """guild_active_reward_info (active_val, reward drop id), lowest first."""
        rows = self._all(
            "guild_active_reward_info", "guild_active_reward_info", "ORDER BY active_val", ())
        if not rows:
            raise KeyError("guild_active_reward_info has no rows")
        return rows

    def gve_chapters(self) -> list:
        """The 18 guild-vault chapters: chapter_info type 10 in idx order."""
        rows = self.chapters_of_type(10)
        if not rows:
            raise KeyError("chapter_info has no type-10 chapter")
        return rows

    def gve_stages(self, chapter: int) -> list:
        """The stage_info rows of one guild-vault chapter. In the stock data
        each has exactly one, whose entry is the chapter's own."""
        stages = self.stages_in_chapter(int(chapter))
        if not stages:
            raise KeyError(f"stage_info has no stage for guild-vault chapter {chapter}")
        return stages

    def guildlevel_prize(self, entry: int) -> tuple[int, int, int]:
        """guildlevel_prize_info by entry as a (category, refer, amount) prize
        triple: the table holds drop_type/item/amount, not a drop id."""
        row = self._row_or_raise("guildlevel_prize_info", "WHERE entry = ?", (int(entry),))
        return int(row["drop_type"]), int(row["item"]), int(row["amount"])

    def guildlevel_rank_prize(self, kind: str, rank: int) -> int:
        """The guild-vault rank drop id: kind "one" is
        guildlevel_one_fight_prize_info (mail 100350, best single fight),
        "all" guildlevel_all_fight_prize_info (mail 100360, total)."""
        tables = {"one": "guildlevel_one_fight_prize_info",
                  "all": "guildlevel_all_fight_prize_info"}
        if kind not in tables:
            raise ValueError(f"guildlevel rank prize kind {kind!r} is not 'one' or 'all'")
        return self._tier(tables[kind], "drops", rank)

    # --- Wave 6 (plan B2 Wave 6, A2) ------------------------------------------
    def picnic_mode(self, mode: int):
        """guild_picnic_info by mode (2 rows). Every column is TEXT, mode
        too ('1', '2'), so it is cast; the caller casts the values it reads."""
        return self._row_or_raise(
            "guild_picnic_info", "WHERE CAST(mode AS INTEGER) = ?", (int(mode),))

    def mercenary_slots(self) -> list:
        """mercenarise_info (4 rows keyed on entry: idx, vip_need, level_need,
        open_type) in idx order."""
        rows = self._all("mercenarise_info", "mercenarise_info", "ORDER BY idx", ())
        if not rows:
            raise KeyError("mercenarise_info has no rows")
        return rows

    def stock_heroes(self) -> list:
        """hero_info rows (by entry) whose every hero_quality prototype has an
        npc_info row with all its spells in spell_info, the heroes a bot can
        field (O-W5-3). A bot sends the prototype's skill0..skill4 and the
        client also loads its normal_attack_skill
        (BattleUnit:initByServerFightHero, BattleUnit.lua:4004-4016); a
        missing spell_info row makes initSkillInfo index a nil mainSkill
        (BattleUnit.lua:4198-4200, DataManager.lua:212-215) and the replay
        hangs (run 17 row 3). In stock that drops only 999000 "Mystery
        Hero" (normal_attack_skill 999000), leaving 76 of 77."""
        if "stock_heroes" in self._memo:
            return list(self._memo["stock_heroes"])
        out = []
        for row in self._all("hero_info", "hero_info", "ORDER BY entry", ()):
            qualities = self.hero_qualities(int(row["entry"]))
            if qualities and all(self._spells_loadable(int(q["prototype"])) for q in qualities):
                out.append(row)
        if not out:
            raise KeyError("hero_info has no hero with an npc_info prototype")
        self._memo["stock_heroes"] = out
        return list(out)

    def _spells_loadable(self, prototype: int) -> bool:
        npc = self.npc(prototype)
        if npc is None:
            return False
        keys = ("skill0", "skill1", "skill2", "skill3", "skill4", "normal_attack_skill")
        return all(
            not int(npc[k] or 0) or self.spell(int(npc[k])) is not None for k in keys
        )

    def stock_angels(self) -> list:
        """The summonable star-1 angel_info rows (30), the roster a bot's angel
        is picked from: the same filter as angel_star1_rows."""
        if "stock_angels" in self._memo:
            return list(self._memo["stock_angels"])
        rows = self.angel_star1_rows()
        if not rows:
            raise KeyError("angel_info has no summonable star-1 row")
        self._memo["stock_angels"] = list(rows)
        return list(rows)

    # --- Wave 8 B1: the Launch Carnival ----------------------------------------
    # Every column of both tables is TEXT (opened 01-12-2026): the order is
    # cast here and callers int() the values they read.
    def open_activities(self) -> list:
        """open_activity (27 rows: entry, open_day 1-7, title, sort), by day
        then sort, the order SevenActivityMain:initData sorts each day in."""
        rows = self._all(
            "open_activity", "open_activity",
            "ORDER BY CAST(open_day AS INTEGER), CAST(sort AS INTEGER)", ())
        if not rows:
            raise KeyError("open_activity has no rows")
        return rows

    def open_activity_events(self) -> list:
        """open_activity_event (88 rows: the tasks, activity_id, kind, drop,
        num, arg0..arg4), by entry."""
        rows = self._all(
            "open_activity_event", "open_activity_event",
            "ORDER BY CAST(entry AS INTEGER)", ())
        if not rows:
            raise KeyError("open_activity_event has no rows")
        return rows

    # --- angels -------------------------------------------------------------
    # AngelManager.lua:79,295 only ever count angel_info rows whose
    # activation_item_num is not 0, so the same filter applies here.
    def angel_by_star(self, angel_entry: int, star: int):
        rows = self._all(
            "angel_info", "angel_info",
            "WHERE angel_entry = ? AND star = ? AND activation_item_num != 0"
            " ORDER BY entry",
            (int(angel_entry), int(star)),
        )
        return rows[0] if rows else None

    def angel_star1_rows(self) -> list:
        """The roster AngelManager:parseAngel builds (AngelManager.lua:75-84)."""
        return self._all(
            "angel_info", "angel_info",
            "WHERE star = 1 AND activation_item_num != 0 ORDER BY entry", (),
        )

    # --- gear crafting ------------------------------------------------------
    def item_composite(self, item_id: int):
        return self._one("item_composite", "item_composite", "item_id", int(item_id))

    # --- achievements -------------------------------------------------------
    def events_catalog(self, catalog: int) -> list:
        return self._all(
            "event_info", "event_info", "WHERE catalog = ? ORDER BY entry",
            (int(catalog),),
        )

    def event(self, entry: int):
        return self._one("event_info", "event_info", "entry", int(entry))

    def event_children(self, parent: int) -> list:
        return self._all(
            "event_info", "event_info", "WHERE parent = ? ORDER BY entry",
            (int(parent),),
        )

    # --- sign-in ------------------------------------------------------------
    def checkin_months(self) -> list[int]:
        return [
            int(r["month"])
            for r in self.conn("checkin").execute(
                "SELECT DISTINCT month FROM checkin ORDER BY month"
            )
        ]

    def checkin_rows(self, month: int) -> list:
        return self._all(
            "checkin", "checkin", "WHERE month = ? ORDER BY idx", (int(month),)
        )

    def check_award(self, award_id: int):
        # check_award stores every column as TEXT.
        return self._one("check_award", "check_award", "id", str(int(award_id)))

    def checkin_extreme(self, day: int):
        return self._one(
            "checkin_extreme_info", "checkin_extreme_info", "day", int(day)
        )

    # --- mail, stores, purchases --------------------------------------------
    def mail_template(self, entry: int):
        return self._one("mail_info", "mail_info", "entry", int(entry))

    def store(self, entry: int):
        return self._one("store_info", "store_info", "entry", int(entry))

    def merchandise(self, store: int) -> list:
        return self._all(
            "merchandise_info", "merchandise_info", "WHERE store = ? ORDER BY entry",
            (int(store),),
        )

    def buy_gold_cost(self, times: int) -> int | None:
        row = self._one("buy_gold_cost", "buy_gold_cost", "times", int(times))
        return None if row is None else int(row["cost"])

    def vip_value(self, entry: int, vip: int) -> str | None:
        """vip_info stores each VIP level in its own TEXT column vip0..vipN."""
        row = self._one("vip_info", "vip_info", "entry", int(entry))
        return None if row is None else str(row[f"vip{int(vip)}"])

    def item_buy(self, refer: int):
        return self._one("item_buy_info", "item_buy_info", "refer", int(refer))

    # --- items, levels, variables, text -------------------------------------
    def item(self, entry: int):
        # item_info stores every column as TEXT.
        return self._one("item_info", "item_info", "entry", str(int(entry)))

    def item_diamond(self, entry: int) -> int | None:
        """item_diamond_info.diamond: what one soul stone is worth in store 7
        (MysteryItemData.lua:50-55). The table stores both columns as TEXT;
        a missing row or a value that is not a number is None."""
        row = self._one("item_diamond_info", "item_diamond_info", "entry", str(int(entry)))
        try:
            return None if row is None else int(row["diamond"])
        except (TypeError, ValueError):
            return None

    def item_diamond_entries(self) -> list[int]:
        return [int(r["entry"]) for r in self._all(
            "item_diamond_info", "item_diamond_info", "ORDER BY CAST(entry AS INTEGER)", ()
        )]

    def xp_for_level(self, lvl: int):
        return self._one("xp_for_level", "xp_for_level", "lvl", int(lvl))

    def variable(self, key: str):
        row = self._one("variables", "variables", "key", key)
        return None if row is None else str(row["value"])

    def variable_int(self, key: str, default: int) -> int:
        raw = self.variable(key)
        if raw is None or raw == "":
            return default
        return int(float(raw))

    def gacha(self, entry: int):
        return self._one("gacha_info", "gacha_info", "entry", int(entry))

    def gachas(self) -> list:
        return self._all("gacha_info", "gacha_info", "ORDER BY entry", ())

    def guide(self, gid: int):
        return self._one("new_player_guide_info", "new_player_guide_info", "id", int(gid))

    def language(self, status: int):
        row = self._one("language", "language", "id", int(status))
        return None if row is None else str(row["content"])

    # --- drops --------------------------------------------------------------
    def drop_groups(self, drop_id: int) -> list:
        """DataManager:getDropBaseAry step 1: a drop id to its groups."""
        return self._all(
            "drop_group", "drop_group",
            "WHERE drop_id = ? ORDER BY drop_group_id", (int(drop_id),),
        )

    def drop_rows(self, drop_group_id: int) -> list[dict[str, int]]:
        """Step 2, with the drop_base_2 split. drop_base_2 stores TEXT, so both
        the parameter and every value are cast."""
        group = int(drop_group_id)
        db = table = "drop_base"
        param = group
        if group >= DROP_BASE_SPLIT:
            db = table = "drop_base_2"
            param = str(group)
        rows = self.conn(db).execute(
            f"SELECT drop_type, item_id, amount, weight FROM {table} "
            "WHERE drop_group_id = ? ORDER BY CAST(drop_base_id AS INTEGER)",
            (param,),
        )
        return [
            {
                "drop_type": int(r["drop_type"]),
                "item_id": int(r["item_id"]),
                "amount": int(r["amount"]),
                "weight": int(r["weight"]),
            }
            for r in rows
        ]
