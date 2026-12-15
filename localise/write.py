"""Write the English client and server data from localise/cache.sqlite.

Output (git-ignored), a mirror of the stock layout:
  data/en/assets/res/language/Language_en.lua        (from Language_cn.lua)
  data/en/assets/res/language/Language_start_en.lua  (from Language_start_cn.lua)
  data/en/assets/res/data/split/*.db                 (all 144 tables copied,
                                                      Chinese text cells replaced)
  data/en/assets/scripts/**/*.lua                    (hard-coded UI text)
  data/en/assets/res/assets/story/Story_*.lua        (story dialogue, speakers)

Every Lua file keeps its keys, order, comments and line endings; only the
string literals that hold Chinese are replaced (as double-quoted literals).
Every .db copy keeps its rows and non-text values; only TEXT cells that hold
Chinese are UPDATEd, by rowid. .stock is only read.

The digit runs masked out by extract.py go back in. A translation may reorder
the number slots ("持续#回合，提升#%" -> "+#% for # turns"), so slots are
matched by the unit next to them (%, turns, times, ...) before the digits are
put back; slots without a recognisable unit keep their order.

Run: py -3.14 -m localise.write
"""

from __future__ import annotations

import argparse
import re
import shutil
import sqlite3
from collections import Counter
from pathlib import Path

from localise.extract import (
    CJK,
    EXCLUDED_COLUMNS,
    LUA_FILES,
    build_templates,
    iter_entries,
    lua_string_spans,
    mask,
    unmask,
)
from localise.scripts import iter_script_strings
from localise.story import iter_story_strings
from localise.translate import CACHE, category, cached, open_cache
from server.settings import load as load_settings

EN_DIR = Path("data/en")
SPLIT = Path("assets/res/data/split")
LANG = Path("assets/res/language")

# --- number slots ----------------------------------------------------------

SLOT = re.compile(r"#(?:\.#)?")

# Only units that the English writes right after the number and that cannot
# be confused. Counts (个/名/把/件 vs "enemies", "Heroes", "-Piece") and levels
# ("Lv.#" comes before the number) moved digits to the wrong slot in the
# 23-11-2026 probe, so those slots keep their order instead.
_ZH_UNITS = [
    ("pct", r"%"), ("turn", r"回合"), ("time", r"次"), ("sec", r"秒"),
    ("star", r"星"), ("stack", r"层"), ("day", r"天"), ("hour", r"小时"),
    ("min", r"分钟"), ("mult", r"倍"),
]
_EN_UNITS = [
    ("pct", r"%"), ("turn", r"\s*-?turns?\b"), ("time", r"\s*-?times?\b"),
    ("sec", r"\s*-?s(?:ec(?:ond)?s?)?\b"), ("star", r"\s*-?stars?\b"),
    ("stack", r"\s*-?(?:stacks?|layers?)\b"), ("day", r"\s*-?days?\b"),
    ("hour", r"\s*-?(?:hours?|h)\b"), ("min", r"\s*-?(?:minutes?|min)\b"),
    ("mult", r"x\b"),
]


def _slots(text: str, units) -> list[tuple[str, int]]:
    """[(class, number of '#' in the slot)] in order of appearance."""
    out = []
    for m in SLOT.finditer(text):
        tail = text[m.end():]
        cls = "?"
        for name, pat in units:
            if re.match(pat, tail, re.I):
                cls = name
                break
        out.append((cls, m.group(0).count("#")))
    return out


def align_digits(zh_template: str, en_template: str, digits: list[str]) -> list[str]:
    """Digit runs reordered to the slot order of the English template."""
    zs = _slots(zh_template, _ZH_UNITS)
    es = _slots(en_template, _EN_UNITS)
    if len(zs) != len(es) or sum(n for _, n in zs) != len(digits):
        return digits
    groups, k = [], 0
    for _, n in zs:
        groups.append(digits[k : k + n])
        k += n
    used = [False] * len(zs)
    pick: list[int | None] = [None] * len(es)
    for j, (cls, n) in enumerate(es):
        if cls == "?":
            continue
        for i, (zc, zn) in enumerate(zs):
            if not used[i] and zc == cls and zn == n:
                used[i], pick[j] = True, i
                break
    for j, (cls, n) in enumerate(es):
        if pick[j] is None:
            for i, (zc, zn) in enumerate(zs):
                if not used[i] and zn == n:
                    used[i], pick[j] = True, i
                    break
    if None in pick:
        return digits
    return [d for i in pick for d in groups[i]]


# --- status effects ----------------------------------------------------------

# One rule: in skill/buff descriptions the status effects are capitalised,
# as most of the run already wrote them ("Stun", "Silence"); -ing forms stay.
STATUS = re.compile(
    r"\b(stun|stuns|stunned|silence|silences|silenced|bleed|bleeds|burn|burns"
    r"|poison|poisons|poisoned|frozen|petrify|petrified|polymorph)\b"
)


def cap_status(en: str) -> str:
    return STATUS.sub(lambda m: m.group(1).capitalize(), en)


# --- rendering -----------------------------------------------------------------


class Renderer:
    def __init__(self, tr: dict[str, str], skill_templates: set[str]) -> None:
        self.tr = tr
        self.skill = skill_templates
        self.missing: Counter = Counter()
        self.reordered: dict[str, str] = {}

    def __call__(self, text: str) -> str | None:
        """English for one stock string, or None when not translated."""
        tpl, digits = mask(text)
        en = TEMPLATE_OVERRIDES.get(tpl) or self.tr.get(tpl)
        if en is None:
            self.missing[tpl] += 1
            return None
        if tpl in self.skill:
            en = cap_status(en)
        aligned = align_digits(tpl, en, digits)
        if aligned != digits:
            self.reordered[tpl] = en
        out = unmask(en, aligned)
        # A cell that stored real line breaks gets real ones back.
        if "\n" in text and "\\n" not in text:
            out = out.replace("\\n", "\n").replace("\\t", "\t")
        # Padding spaces of the source ("等级:   " before a value) survive;
        # the translation pass strips them.
        lead = len(text) - len(text.lstrip(PAD))
        trail = len(text) - len(text.rstrip(PAD))
        if lead or trail:
            out = " " * lead + out.strip(PAD) + " " * trail
        return out


PAD = " 　"

# Cached translations that break the client, by stock template. The tip panel
# runs string.format on nobility_level_info.des1 (BanneretItemTip.lua:75); a
# lone `%` there raises "bad argument #3 to 'format'" (probe run 32a).
TEMPLATE_OVERRIDES = {
    "折扣:%d折": "Discount: Pay %d0%%",  # cache: "Discount: Pay %d0%"
    # nobility level 16 des: the two `#` (30, 15) are both %, so they fill in
    # Chinese order; the cache put the damage slot first ("-30% ... below 15%").
    "【战士】获得特殊效果“刚毅”：生命低于#%时，受到伤害减少#%":
        '[Warrior] Gains special effect "Fortitude": When HP is below #%, damage taken -#%',
    # Run 38a text sweep (14-12-2026), game-data rows.
    # item_info 131 (Tome of Darkness) description1/2: the stock ".AVI" joke
    # read like a file name (T-034).
    "黑暗圣经.AVI": "Some call it the Dark Bible.",
    # event_info quest texts whose count is 1 in every row: "1 times" (T-165).
    "进行女神试炼#次": "Complete Angel Trial x#",
    "进行金币试炼#次": "Complete Gold Trial x#",
    "进行英雄试炼#次": "Complete Hero Trial x#",
    "使用经验药水#次": "Use EXP Potion x#",
    "点金#次": "Use Alchemy x#",
    "升级英雄技能#次": "Upgrade Hero Skill x#",
    "升级英雄符文#次": "Upgrade Hero Rune x#",
    # Quest texts that ran under the yellow progress count (T-162).
    "完成任意普通或精英关卡#次": "Clear # Normal or Elite Stages",
    "完成精英关卡#次": "Clear # Elite Stages",
}

# Language keys whose label sits in a box sized for 3-5 Chinese characters,
# with a value or another label right next to it. Shorter English that keeps
# the meaning; picked on the 23-11-2026 screenshots.
KEY_OVERRIDES = {
    "h07001": "Rebirth Lv:",   # 转生等级: hero detail, value follows
    "h07002": "Rebirth Req:",  # 转生需求: hero detail, value follows
    "c00140": "Select",        # 选区: login, under the button at x 250; longer sticks out left
    "h07008": "Rebirths",      # 转: unit after the rebirth count ("0 Rebirths"), not "Spin"
    "z00004": "Collected",     # 已获得女神: angel screen, "0/30" 130 px to the right
    "z00006": "Locked",        # 未召唤: angel screen, right-aligned under the name
    "x07016": "Drops",         # 可能掉落: stage info, icons follow
    "z00201": "Drops",         # 可能掉落: item source panel, 120 px box
    "z00221": "Cost:",         # 消耗体力: stage info, 120 px box, stamina icon follows
    "c00042": "Subject:",      # 主题：: mailbox row, the subject follows (cache: "Theme:")
    # 累计充值30元，花费%d钻购买开服基金: launch fund window, the Buy button sits 100
    # past the line's end (OpenFundUI.lua:88); the cached sentence pushed it off
    # screen (run 33 P4). The window title already names the Launch Fund.
    "f00371": "Top-up 30: buy for %d Diamonds",
    # 分 after the minutes of every countdown (MMTools.lua getTimeStr*, the
    # demon boss timer, guild offline time); the cache read "Pts" (run 38a G1).
    # c00172 and c00171 小时 have the next number glued on ("19 Hours41 Pts").
    "c00164": "min",
    "c00171": " Hours ",
    "c00172": " min ",
    # 分钟 before 前 in the "N min ago" lines (MMTools.lua:1187, 1216): ends in a
    # space like c00162 天 / c00163 时 / c00171 小时, because c00165 前 is written
    # as is (CONCAT_EXACT) and so would glue on ("5 minago", run 38b T-111).
    "c00254": " min ",
    # --- Run 38a text sweep (14-12-2026): confusing or wrong English -------
    "h07011": "Rebirth now?",             # 您确定要转生吗? said "Reincarnate?" (T-022)
    "h07010": " Hero will be reset to Lv.$.",  # glued to "After Rebirth" on its left (T-022)
    "c00165": "ago",                      # 前: "13 Days Before" (T-111); see CONCAT_EXACT
    "x12010": "Enemy Teams: $",           # 对手$支队伍: "Opponent: 1 Teams" (T-081)
    "d00085": "Arena Points Rules:\nEach Arena challenge earns 2 points (points reset daily at 5:00)",  # stock indent (T-113)
    "m00106": "(Resets daily at %s)",     # spaces inside the brackets (T-156)
    "c00301": "Guests: ",                 # banquet; "Participants: 4" wrapped in its 200 px box (T-145)
    "d00162": "Sell",                     # 甩卖 button in the merchant's sell popup, "Clearance" (T-147)
    "z00404": "Time Left:",               # carnival, 200 px box wrapped "Event Time Left:" (T-184)
    "z00414": "Was:",                     # 原价: beside the struck price, 100 px box (T-185)
    "d00281": "Off",                      # 关 sound toggle, cache "Stage" (T-206)
    "d00282": "On",                       # 开 sound toggle, "Open" (T-206)
    "h12032": " to get more attempts!",   # follows "Raise VIP" (h12031) on the same line (T-199)
    "z000034": "Clear\n",                 # 完成 <chapter> 后解锁 (T-132)
    "z000035": "to unlock",
    # Sweep unlock line, five rich-text parts: z00222 <lv> z00223 <vip> z00226 (T-247)
    "z00222": "Alliance Lv.",
    "z00223": " or VIP ",
    "z00226": " unlocks Sweep",
    # 一键布阵: the tutorial says "Tap Auto Deploy" (new_player_guide_info 10140);
    # also shorter on the line-up buttons (T-241, T-070, T-120).
    "z00301": "Auto Deploy",
    # Profile rich text: label and value had no gap ("Heroes:15", T-205).
    "f00178": "Guild: ",
    "d00274": "Alliance EXP: ",
    "d00275": "Heroes: ",
    "d00276": "Angels: ",
    "d00277": "Hero Level Cap: ",
    "d00278": "Angel Level Cap: ",
    # Ancient Arena 21:00 rewards (HighArenaReward.lua:71-107, T-117).
    "f00244": "Ancient Arena rank: ",
    "f00245": " Arena rank: ",
    "f00246": " rank is higher; rewards follow it.",
    "f00247": "Hold your rank to get these at the 21:00 settlement:",
    "f00248": " every hour from 9:00 to 21:00",
    # Divination odds: list numbers glued to star counts read as decimals
    # ("1.1-Star", T-057).
    "h32030": "Normal Divination Odds:\n    1. 1-Star Hero Soulstone (30%)\n    2. 2-Star Hero Soulstone (10%)\n"
              "    3. 1-Star Hero Card (1%)\n    4. Other Items (60%)\n\nSupreme Divination Odds:\n"
              "    1. 2-Star Hero Soulstone (10%)\n    2. 3-Star Hero Soulstone (10%)\n"
              "    3. 1-Star Hero Card (15%)\n    4. 2-Star Hero Card (15%)\n    5. 3-Star Hero Card (7%)\n"
              "    6. Other Items (50%)\n\nMystic Divination:\n"
              "    1. Today's Featured Hero Soulstone*1 (18%)\n    2. Today's Featured Hero Soulstone*2 (18%)\n"
              "    3. Today's Featured Hero Soulstone*3 (12%)\n    4. Today's Featured Hero Soulstone*4 (6%)\n"
              "    5. Today's Featured Hero Soulstone*5 (5%)\n    6. Today's Featured Hero Soulstone*6 (3%)\n"
              "    7. Today's Featured Hero Soulstone*7 (1%)\n    8. Today's Featured Hero Card (0.3%)\n",
    # Card Master: one name per pack, as on the pack tips x15010 / x15012 (T-191).
    "h32028": "Card Master Draw Rates:\n"
              "    1. Common Card Pack: Spade 2 (12%), Spade 3 (12%), Spade 4 (14%), Spade 5 (16%), "
              "Spade 6 (16%), Spade 7 (14%), Spade 8 (10%), Spade 9 (6%)\n"
              "    2. Deluxe Card Pack: Spade 9 (16%), Spade 10 (20%), Jack of Spades (14%), "
              "Queen of Spades (18%), King of Spades (18%), Ace of Spades (9%), JOKER (Small) (4%), "
              "JOKER (Big) (1%)\n",
    "x15028": "During the Card Master event, draw one Common Card Pack for free. "
              "Remaining draw tickets are cleared when the event ends.",
    # --- Run 38a + static audit: shorter titles for buttons far wider than
    # their plate (patch 51 shrinks the rest) and for labels without a box.
    "h07013": "Upgrade Slot",             # 升级训练位, 147 px plate (T01, T-038)
    "h12005": "Break Once",               # 突破一次, beside "Break All" (T02, T-011)
    "h12007": "Guide",                    # 突破参考 (T03, T-011, T-017)
    "h08014": "Guide",                    # 进阶参考 (T04, T-046)
    "p00211": "Grabbed",                  # 抢到的红包, red-pack tabs (T05)
    "b00048": "Sent",                     # 发送的红包 (T08)
    "p00210": "Sent",                     # 发送的红包 (T09)
    "f00036": "Ask to Stay",              # 立即挽留, Mystic Merchant (T06)
    "f00037": "Next Time",                # 等待下次 (T27)
    "c00064": "Buy",                      # 确认购买, buy dialogs (T07, T-060)
    "s00007": "Refresh",                  # 刷新对手 (T10)
    "h19032": "Devour",                   # 吞噬神魂 (T11)
    "h19034": "Change Soul",              # 更换神魂 (T14)
    "gvg000021": "Change Lane",           # 换线 (btn_changeRoad), not a channel (T12)
    "f00167": "3-Star Win",               # 3星碾压 (T13)
    "f00420": "Scout Army",               # 侦查魔军 (T15, T-102)
    "f00102": "Speed Up",                 # 加速训练, as the train_speed_btn_bg image (T16)
    "x05019": "Set Defense",              # 确定防守 (T19)
    "x05002": "Damage Rank",              # 输出排行 (T20)
    "f00242": "Save Lineup",              # 确定阵容, as b00031 (T-120)
    "c00231": "Rank Info",                # 排行说明 (T-085)
    "w10006": "Recruit",                  # 公告招人 (T-127)
    "c00103": "Rename",                   # 更换昵称, as d00130 / c00327 (T-204)
    "h20021": "Reset",                    # 重置星魂, Star Soul panel (T-230)
    "f00024": "Multi-Use",                # 连续使用 (T22, T-232)
    "f00009": "VIP Perks",                # VIP特权 (T-234)
    "f00251": "Claim",                    # 领奖 (T-117)
    "w10047": "Activity",                 # 今日活跃 column header (T-125)
    "c00269": "Mine",                     # 我的佣兵 tab (T-139)
    "c00270": "Guild",                    # 公会佣兵 tab (T-139)
    "fu00088": "Free Refresh at:",        # 赠送刷新次数时间: (T-058)
    "z00204": "Get 3 Stars to unlock Sweep",  # (T-074)
    "d00159": 'The merchant will pay well for these "treasures"',  # (T36, T-146)
    "b00054": "Rewards received!",        # 恭喜你获得如下奖励, size 36 (T34)
    "d00120": "Only from special sources",  # 该英雄灵魂石由特殊途径掉落 (T44)
    "d00189": "Only from special sources",  # (T55)
    "d00121": "Only from special sources",  # 该女神灵魂石由特殊途径掉落 (T45)
    "d00190": "Only from special sources",  # (T56)
    "h32022": "Only from special sources",  # 该神兽灵魂石由特殊途径掉落 (T35)
    "h07009": "Growth Bonus raises the stats gained per level",  # (T38)
    "h08002": "Not Advanced yet. Advance her now!",  # (T40)
    "h08009": "Higher Advance value, higher success rate",  # (T33)
    "h08024": "Get Advance Stones from Angel Trial chests, the Angel Trial Shop and the Mystic Shop.\nGood luck!",  # (T32)
    "f00042": "Reach VIP6 to keep the Mystic Merchant",  # (T41)
    "d00037": "Binds to this Hero when equipped",  # (T52)
    "h20014": "Get Ascension Stones from Mystic Divination, Arena points and the Arena and Points Match Shops",  # (T31)
    # --- final fix wave (fz-text, 15-12-2026): requests of fz-world / generic ----
    # 上\n一\n队 / 下\n一\n队: side buttons of the three-team line-ups
    # (CSPVPDefenceLine.lua:283/289, GuildBattleDefenceLine.lua:300/306); one
    # word per line, the cache broke "Prev/ious" (run 38b T-118).
    "x06017": "Prev\nTeam",
    "x06018": "Next\nTeam",
    # Sweep of the vertical tab titles whose stock is one glyph per line
    # (奖\n励\n兑\n换): the cache copied the breaks into English words
    # ("Re ward Ex change", run 39 W2-1 / T-186). One whole word per line.
    "x15001": "Reward\nExchange",                # CardUI.lua:110
    "x15002": "Summon",
    "x15003": "My\nCards",
    "s00020": "My\nBattle\nStats",               # CrossServerReport.lua:154
    "b00095": "    Send\nRed\nEnvelope\n    ",   # RedPackInfoUI.lua:98
    "b00096": "    Grabbed\nRed\nEnvelopes\n    ",
    "b00097": "    My\nOwn\nRewards\n    ",      # RewardRedPackUI.lua:105
    # 时 after the hours of countdowns and "N hr ago" (MMTools.lua:999-1146,
    # SevenActivityHeroNode1.lua:120) and the "/hr" rate of the mine panels
    # (RBInfoLeftPanel1/3/4.lua): right for one hour and for many (T-101).
    "c00163": " hr ",
    # 至尊签到: the sign-in side tab; the page it opens is "VIP Sign-In Rewards"
    # (SignUI2.lua:896, T-170).
    "h00002": "VIP Check-in",
    # 次 after the yellow count of the Angel Assistant log lines, a separate
    # node of createContentNode with no space between ("Gold BOSS 1times",
    # GoldTryDataCell.lua:107, HeroTry/Devil/GodTomb DataCell, T-177).
    "ass000062": " times",
    "ass000066": " times",
    "ass000069": " times",
    # 消耗突破石*: the * is the times sign before the stone count, a separate
    # node (RoleBreakInfoPanel.lua:185, 260); "Breakthrough Stone* 105" (T-017).
    "h12011": "Costs Breakthrough Stones x",
    # 星 after the nobility star count on the profile (MyGroupInfoUI.lua:455
    # name .. star .. m00501): "Knight1 Star" -> "1-Star" as in f00142
    # "%s %d-Star"; written as is (CONCAT_EXACT), the space before the count
    # is a Lua request (run 39 N39-10).
    "m00501": "-Star",
    # 需要%s星: its only user, TrainCell.lua:633, fills %s with the nobility
    # "Knight 1-Star" (name .. " " .. star .. m00501, fz-heroes), which already
    # ends in Star: "Requires Knight 1-Star", not "... 1-Star Stars".
    "m00343": "Requires %s",
}

# Keys written exactly as KEY_OVERRIDES gives them, without the separating
# space of space_for_concat: every key glued before c00165 前 ("ago") already
# ends in a space (c00162 " Days ", c00171 " Hours ", c00254 " min "), so the
# added one read "14 Days  ago" with a double gap (run 38b T-111).
CONCAT_EXACT = {"c00165", "m00501"}

# Rule texts: a list number glued to its text ("1.Unlocks at Lv.64.", T-077),
# and "Lv. 20" that the label wrapped at the space ("Lv." / "20.", T-086);
# the rest of the English writes "Lv.20".
_LIST_NUMBER = re.compile(r"(^|\n)([ \t]*\d{1,2})\.(?=[A-Za-z])")
_LV_SPACE = re.compile(r"\bLv\. (?=[\d$#])")


def tidy(en: str) -> str:
    return _LV_SPACE.sub("Lv.", _LIST_NUMBER.sub(r"\1\2. ", en))

# g_lan:getTxt("key") .. value  /  value .. g_lan:getTxt("key")
_CONCAT_AFTER = re.compile(r'getTxt\(\s*"(\w+)"\s*\)\s*\.\.')
_CONCAT_BEFORE = re.compile(r'\.\.\s*g_lan:getTxt\(\s*"(\w+)"\s*\)')


def concat_keys(scripts_dir: Path) -> tuple[set[str], set[str]]:
    """Language keys glued to a value with `..` (after, before) somewhere in
    the stock Lua. Chinese needs no space there, English does ("Level2")."""
    after, before = set(), set()
    for path in Path(scripts_dir).rglob("*.lua"):
        src = path.read_bytes().decode("utf-8", errors="replace")
        after.update(_CONCAT_AFTER.findall(src))
        before.update(_CONCAT_BEFORE.findall(src))
    return after, before


def space_for_concat(en: str, after: bool, before: bool) -> str:
    if after and en and not en.endswith((" ", "(", "[", "\n", "\\n", "/", "+", "-", "x", "*")):
        en += " "
    if before and en and not en.startswith((" ", ")", "]", ",", ".", ":", ";", "!", "?", "%", "/", "\n", "\\n")):
        en = " " + en
    return en


def lua_quote(s: str) -> str:
    """Double-quoted Lua literal; `\\n` / `\\t` escapes already in s are kept."""
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and s[i + 1 : i + 2] in ("n", "t"):
            out.append(s[i : i + 2])
            i += 2
            continue
        out.append(
            {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": ""}.get(c, c)
        )
        i += 1
    return '"' + "".join(out) + '"'


def write_lua(src: Path, dst: Path, render: Renderer,
              concat: tuple[set[str], set[str]] = (set(), set())) -> tuple[int, int]:
    """Returns (strings replaced, strings left in Chinese)."""
    raw = src.read_bytes().decode("utf-8")
    parts, pos, done, left = [], 0, 0, 0
    for key, start, end, value in lua_string_spans(raw):
        if not CJK.search(value):
            continue
        en = KEY_OVERRIDES.get(key) or render(value)
        if en is None:
            left += 1
            continue
        en = tidy(en)
        if key not in CONCAT_EXACT:
            en = space_for_concat(en, key in concat[0], key in concat[1])
        parts.append(raw[pos:start])
        parts.append(lua_quote(en))
        pos = end
        done += 1
    parts.append(raw[pos:])
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes("".join(parts).encode("utf-8"))
    return done, left


def write_db(src: Path, dst: Path, render: Renderer) -> tuple[int, int]:
    """Copy one .db and replace its Chinese TEXT cells. (replaced, left)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    db = sqlite3.connect(dst)
    done = left = 0
    try:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            for col in [r[1] for r in db.execute(f"PRAGMA table_info(`{table}`)")]:
                if (table, col) in EXCLUDED_COLUMNS:
                    continue
                rows = db.execute(
                    f"SELECT rowid, `{col}` FROM `{table}` WHERE typeof(`{col}`)='text'"
                ).fetchall()
                updates = []
                for rowid, value in rows:
                    if not CJK.search(value):
                        continue
                    en = render(value)
                    if en is None:
                        left += 1
                    else:
                        updates.append((en, rowid))
                db.executemany(
                    f"UPDATE `{table}` SET `{col}` = ? WHERE rowid = ?", updates
                )
                done += len(updates)
        db.commit()
    finally:
        db.close()
    return done, left


def write_scripts(stock: Path, out: Path, render: Renderer) -> tuple[int, int, int]:
    """English copies of the Lua files with hard-coded Chinese UI text.
    Returns (files written, literals replaced, literals left)."""
    by_file: dict[str, list] = {}
    for s in iter_script_strings(stock):
        if s.verdict == "translate":
            by_file.setdefault(s.relpath, []).append(s)
    files = done = left = 0
    for rel, strings in sorted(by_file.items()):
        raw = (stock / "assets" / rel).read_bytes().decode("utf-8")
        parts, pos = [], 0
        for s in sorted(strings, key=lambda s: s.start):
            en = render(s.value)
            if en is None:
                left += 1
                continue
            parts.append(raw[pos : s.start])
            parts.append(lua_quote(en))
            pos = s.end
            done += 1
        parts.append(raw[pos:])
        dst = out / "assets" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes("".join(parts).encode("utf-8"))
        files += 1
    return files, done, left


def write_story(stock: Path, out: Path, render: Renderer) -> tuple[int, int, int]:
    """English copies of the story scripts (localise.story), same file names.
    Returns (files written, literals replaced, literals left)."""
    by_file: dict[str, list] = {}
    for s in iter_story_strings(stock):
        by_file.setdefault(s.relpath, []).append(s)
    files = done = left = 0
    for rel, strings in sorted(by_file.items()):
        raw = (stock / rel).read_bytes().decode("utf-8")
        parts, pos = [], 0
        for s in strings:
            en = render(s.value)
            if en is None:
                left += 1
                continue
            parts.append(raw[pos : s.start])
            parts.append(lua_quote(en))
            pos = s.end
            done += 1
        parts.append(raw[pos:])
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes("".join(parts).encode("utf-8"))
        files += 1
    return files, done, left


def lua_name(stock_name: str) -> str:
    return stock_name.replace("_cn.lua", "_en.lua")


def write_all(stock: Path, out: Path = EN_DIR, effort: str = "medium",
              cache: Path = CACHE) -> Renderer:
    templates = build_templates(iter_entries(stock))
    skill = {t for t, v in templates.items() if category(v) == "skill/buff description"}
    render = Renderer(cached(open_cache(cache), effort), skill)
    concat = concat_keys(stock / "assets/scripts")
    for name in LUA_FILES:
        done, left = write_lua(stock / LANG / name, out / LANG / lua_name(name), render, concat)
        print(f"{lua_name(name)}: {done} strings in English, {left} left")
    files, done, left = write_scripts(stock, out, render)
    print(f"scripts: {files} files, {done} literals in English, {left} left")
    files, done, left = write_story(stock, out, render)
    print(f"story: {files} files, {done} literals in English, {left} left")
    total_done = total_left = 0
    for src in sorted((stock / SPLIT).glob("*.db")):
        done, left = write_db(src, out / SPLIT / src.name, render)
        total_done += done
        total_left += left
    print(f"split/*.db: {total_done} cells in English, {total_left} left")
    print(f"number slots reordered in {len(render.reordered)} templates")
    return render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=Path("settings.toml"))
    parser.add_argument("--out", type=Path, default=EN_DIR)
    parser.add_argument("--effort", default="medium")
    args = parser.parse_args(argv)
    write_all(load_settings(args.settings).stock_dir, args.out, args.effort)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
