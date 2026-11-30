"""Arena bots built from stock tables (plan B2 Wave 5 A7, O-W5-2, O-W5-3).

Every "other player" of the arena and the ancient arena is a bot at a fixed
rank 1..LADDER, never online and never attacking. The bot of rank r is built
deterministically from (players.arena_seed, r) through random.Random, so a
bot that swaps places with the player changes look.

- Heroes: five distinct hero_info heroes that have an npc_info prototype
  (Config.stock_heroes), one stock star-1 angel (Config.stock_angels).
- Level: the player's level. Star and quality bands by rank: the bottom third
  of the ladder takes the player's lowest owned star/quality, the top
  TOP_BAND ranks the highest, linear in between (a hero's quality is the
  highest hero_quality key at or below the band value, so it is always a key
  ClientHero:getNpcProperty can look up).
- Stats: hero.build_client_hero_unit at that level, the attribute stats
  (hero.GROWTH_FIELDS) multiplied by scale(rank), linear from 0.8 at rank
  LADDER to 1.3 at rank 1 (variables.TOUNAMENT_ARENA_ABILITY "0.8,1.3",
  竞技场对手战力范围). Rates, recoveries and energy are not scaled.
- player_type 2: ChallengeRoleDetailInfo.lua:57-61 asks 5_2033 for a profile
  only when player_type == 1. avatar_type 2 is a hero head
  (ClientPlayer:getGroupHeadUrl, ClientPlayer.lua:265-277, img/hero/head/),
  so avatar is the lead hero's npc_info.head_icon_id. The nickname is that
  hero's npc_info name plus the rank.

Step 1 (A7): team.build_fight_unit cannot take a non-DB hero row. It goes
through hero.build_client_hero_with_runes, which reads heroes columns a bot
does not have (id, xp, awaken, item0..5, spell{i}_lv, rune_develop_*,
upgrade_soul_*, breakthrough_*, transmigrate_level, max_level). So bots build
their ClientFightUnit here with team.py:81-96's field set (type, refer,
position, star, quality, level, max_level, ability, model, spells, unit).

Units, as run 17a replayed them (docs/dev-loop.md §7 run 17a): heroes are
type 1 (refer = hero entry) at positions 1-5; the angel is a type-2 unit
(refer = angel_entry, star) at position 0 with spell0, spell1 then aura0..5
(BattleUnit.lua:4043-4125) and an all-zero fill_required stat block, as the
client's own angel gets initByPropertyUnit({}) (BattleUnit.lua:3790).

Power (amendment 30-11-2026, O-W5-1): the client's DataManager:
getAttributeParameter weights (DataManager.lua:955-989, artifact.
POWER_WEIGHTS) over each unit's stats, by the attribute type that names one
unit field (signet.ATTR_FIELDS; 8 and 9 name two fields and are left out so
no stat counts twice). The server decides a fight by comparing powers and
sends the defenders routed(bot, ROUT_WIN or ROUT_LOSS) so the client's own
replay ends the same way.
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass

from server import db
from server.config import Config
from server.modules import angel, artifact, hero
from server.modules.signet import ATTR_FIELDS
from server.net.registry import Registry
from server.net.server import fill_required

LADDER = 2000                # O-W5-2: bot ranks 1..2000; the player enters at 2001
TOP_BAND = 20                # O-W5-3: ranks 1..20 take the player's highest star/quality
BOTTOM_BAND = LADDER - LADDER // 3   # ranks 1334..2000 (the bottom third) take the lowest
HEROES_PER_BOT = 5
SCALE_KEY = "TOUNAMENT_ARENA_ABILITY"

# A bot's player_id on the wire. The client passes it on into uint32 fields:
# the arena ladder row's popup sends 5_2619 {id = player_id}
# (view/ui/arena/rank/ArenaRank.lua:203 -> framework/tips/AddFriendPanel.lua:
# 223, FriendVerifyReq.id uint32) and the ancient arena's row sends 7_3047
# {ref_id = player_id} (view/ui/highArena/TopArenaRank.lua:53, uint32); the
# old -rank raised in the encoder there (run 18 row 6, protobuf.lua:248). The
# arena's own fields (ClientArenaPlayer, ArenaQueryPlayerReq, ArenaFightReq,
# TopArenaFightReq player_id) are int32, so the id must be positive and below
# 2**31. Real player ids are sqlite rowids, far below it.
BOT_OBJ_BASE = 2_000_000_000

PLAYER_TYPE_BOT = 2          # anything but 1 (ChallengeRoleDetailInfo.lua:57-61)
AVATAR_TYPE_HERO = 2         # img/hero/head/ (ClientPlayer.lua:265-277)
UNIT_TYPE_HERO = 1           # BattleUnit:initByServerFightHero, refer = hero entry
UNIT_TYPE_ANGEL = 2          # refer = angel_entry (BattleUnit.lua:4043-4125)
ANGEL_POSITION = 0           # BattleDefine.ANGEL_PLACE (BattleDefine.lua:159)

# Amendment 30-11-2026: the defenders' stats in a decided fight's report.
ROUT_WIN = 0.3               # the server decided the attacker wins
ROUT_LOSS = 3.0              # the server decided the attacker loses

# The attribute types that name exactly one ClientHeroUnit field.
_POWER_FIELDS = {
    kind: fields[0] for kind, fields in ATTR_FIELDS.items() if len(fields) == 1
}


@dataclass(frozen=True)
class Bot:
    player_id: int           # BOT_OBJ_BASE + rank
    rank: int
    nickname: str
    level: int
    avatar: int
    avatar_type: int
    player_type: int
    heroes: tuple            # ClientArenaHero x5
    angel: object            # ClientArenaAngel
    units: tuple             # ClientFightUnit: heroes at 1-5, the angel at 0
    power: int


def bot_rank_of(obj_id: int) -> int | None:
    """The ladder rank a bot id names, or None. Reads BOT_OBJ_BASE + rank and,
    for answers still in flight from before it, -rank and the uint32 reading of
    -rank, 2**32 - rank."""
    obj_id = int(obj_id)
    for rank in (obj_id - BOT_OBJ_BASE, -obj_id, 2**32 - obj_id):
        if 1 <= rank <= LADDER:
            return rank
    return None


def scale(cfg: Config, rank: int) -> float:
    """The stat factor of the bot at `rank`: lo at LADDER, hi at 1."""
    raw = cfg.variable(SCALE_KEY)
    if raw in (None, ""):
        raise KeyError(f"variables.{SCALE_KEY} is missing")
    lo, hi = (float(x) for x in str(raw).split(","))
    rank = min(max(int(rank), 1), LADDER)
    return lo + (hi - lo) * (LADDER - rank) / (LADDER - 1)


def power(units) -> int:
    """The weighted stat sum of fight units (DataManager:getAttributeParameter)."""
    values: dict[int, float] = {}
    for u in units:
        for kind, field in _POWER_FIELDS.items():
            values[kind] = values.get(kind, 0) + float(getattr(u.unit, field))
    return artifact.power(values)


def _scaled_unit(unit, factor: float) -> None:
    for field in hero.GROWTH_FIELDS:
        value = getattr(unit, field) * factor
        setattr(unit, field, int(value) if field == "max_hp" else value)


def routed(bot: Bot, factor: float) -> list:
    """Copies of the bot's fight units with the attribute stats x factor."""
    out = []
    for u in bot.units:
        copy = type(u)()
        copy.CopyFrom(u)
        _scaled_unit(copy.unit, float(factor))
        out.append(copy)
    return out


def _band(rank: int) -> float:
    """0 in the bottom third, 1 in the top TOP_BAND ranks, linear between."""
    if rank <= TOP_BAND:
        return 1.0
    if rank >= BOTTOM_BAND:
        return 0.0
    return (BOTTOM_BAND - rank) / (BOTTOM_BAND - TOP_BAND)


def _owned_bands(cfg: Config, conn: sqlite3.Connection, pid: int):
    rows = db.heroes_of(conn, pid)
    if not rows:
        raise ValueError(f"player {pid} owns no hero; a bot's star/quality band needs one")
    stars = [int(r["star"]) for r in rows]
    qualities = [
        int(hero.quality_row_for(cfg, int(r["entry"]), int(r["quality"]))["quality"])
        for r in rows
    ]
    return (min(stars), max(stars)), (min(qualities), max(qualities))


def _quality_at(cfg: Config, entry: int, target: float):
    rows = cfg.hero_qualities(entry)
    if not rows:
        raise KeyError(f"hero_quality has no row for hero {entry}")
    fit = [r for r in rows if int(r["quality"]) <= target]
    return fit[-1] if fit else rows[0]


def bot(registry: Registry, cfg: Config, conn: sqlite3.Connection, pid: int, rank: int) -> Bot:
    rank = int(rank)
    if not 1 <= rank <= LADDER:
        raise ValueError(f"bot rank {rank} is outside 1..{LADDER}")
    player = conn.execute(
        "SELECT level, arena_seed FROM players WHERE id = ?", (int(pid),)
    ).fetchone()
    if player is None:
        raise KeyError(f"players has no row {pid}")
    level = int(player["level"])
    rng = random.Random(int(player["arena_seed"]) * (LADDER + 1) + rank)
    picked = rng.sample(cfg.stock_heroes(), HEROES_PER_BOT)
    angel_row = rng.choice(cfg.stock_angels())

    (star_lo, star_hi), (q_lo, q_hi) = _owned_bands(cfg, conn, pid)
    t = _band(rank)
    star = round(star_lo + t * (star_hi - star_lo))
    quality_target = q_lo + t * (q_hi - q_lo)
    factor = scale(cfg, rank)

    M = registry.message_class
    heroes, units = [], []
    lead_npc = None
    for position, row in enumerate(picked, start=1):
        entry = int(row["entry"])
        quality_row = _quality_at(cfg, entry, quality_target)
        prototype = int(quality_row["prototype"])
        npc_row = cfg.npc(prototype)
        if npc_row is None:
            raise KeyError(f"npc_info has no row for prototype {prototype} (hero {entry})")
        growth_row = cfg.hero_growth(entry, star)
        if level > 1 and growth_row is None:
            raise KeyError(f"hero_growth has no row for hero {entry} star {star}")
        lead_npc = lead_npc or npc_row
        stats = hero.build_client_hero_unit(registry, cfg, npc_row, growth_row, level)
        _scaled_unit(stats, factor)
        unit = M("ClientFightUnit")(
            type=UNIT_TYPE_HERO, refer=entry, position=position, star=star,
            quality=int(quality_row["quality"]), level=level, max_level=level,
            model=0,
        )
        for key in hero.SPELL_FIELDS:
            spell = int(npc_row[key] or 0)
            if spell:
                unit.spells.append(spell)
        unit.unit.CopyFrom(stats)
        unit.ability = power([unit])
        fill_required(unit)
        units.append(unit)
        arena_hero = M("ClientArenaHero")(
            entry=entry, level=level, star=star, quality=unit.quality,
            ability=unit.ability, model=0,
        )
        fill_required(arena_hero)
        heroes.append(arena_hero)

    angel_entry, angel_star = int(angel_row["angel_entry"]), int(angel_row["star"])
    angel_unit = M("ClientFightUnit")(
        type=UNIT_TYPE_ANGEL, refer=angel_entry, position=ANGEL_POSITION,
        star=angel_star, quality=0, level=level, max_level=level, ability=0, model=0,
    )
    angel_unit.spells.extend(
        [int(angel_row[f"spell{i}"] or 0) for i in range(angel.SPELL_SLOTS)]
        + [int(angel_row[f"aura{i}"] or 0) for i in range(angel.AURA_SLOTS)]
    )
    angel_unit.unit.SetInParent()
    fill_required(angel_unit.unit)
    fill_required(angel_unit)
    units.append(angel_unit)
    arena_angel = M("ClientArenaAngel")(entry=angel_entry, level=level, star=angel_star, ability=0)
    fill_required(arena_angel)

    if lead_npc["head_icon_id"] is None:
        raise KeyError(f"npc_info.head_icon_id is NULL for prototype {lead_npc['entry']}")
    return Bot(
        player_id=BOT_OBJ_BASE + rank, rank=rank, nickname=f"{lead_npc['name']} {rank}", level=level,
        avatar=int(lead_npc["head_icon_id"]), avatar_type=AVATAR_TYPE_HERO,
        player_type=PLAYER_TYPE_BOT, heroes=tuple(heroes), angel=arena_angel,
        units=tuple(units), power=power(units),
    )
