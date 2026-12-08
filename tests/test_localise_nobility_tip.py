"""English strings the Hall of Merit tip panel feeds to string.format.

BanneretItemTip.lua:67-75 (and BanneretAdvancePanel.lua:226-232) run
string.format(des1, arg * show_ratio) whenever nobility_level_info.des1
contains "%d"; the panel title and labels format f00142 / f00143 / f00148,
and BanneretAdvancePanel.lua:267 / :273 format f00145 / f00146.
A lone `%` in such a string raises "bad argument #3 to 'format'" and the tip
never opens (probe run 32a, level 4 "Discount: Pay %d0%"). A des1 without
"%d" is shown as is, so a `%%` there would reach the screen doubled.

The real-data test renders the stock table through localise.write with the
translation cache; it skips when .stock or localise/cache.sqlite is missing.
"""

import re
import sqlite3
from pathlib import Path

import pytest

from localise.extract import CJK, lua_string_spans
from localise.translate import CACHE, cached, open_cache
from localise.write import LANG, SPLIT, Renderer

STOCK = Path(".stock")
TIP_KEYS = ("f00142", "f00143", "f00144", "f00145", "f00146", "f00147", "f00148")
FORMATTED_KEYS = {"f00142", "f00143", "f00145", "f00146", "f00148"}

# A Lua format item: "%%" or flags/width/precision and a conversion letter.
# Group 1 is None for a lone `%`.
_SPEC = re.compile(r"%(%|[-+ #0]*\d*(?:\.\d*)?[cdiouxXeEfgGqs])?")


def specs(text: str) -> tuple[int, int]:
    """(format specifiers, lone `%`) in a Lua format string."""
    groups = [m.group(1) for m in _SPEC.finditer(text)]
    return (sum(1 for g in groups if g and g != "%"), sum(1 for g in groups if g is None))


def test_specs_counts_lone_percent():
    assert specs("Discount: Pay %d0%") == (1, 1)
    assert specs("Discount: Pay %d0%%") == (1, 0)
    assert specs("Gain a %d%% bonus") == (1, 0)
    assert specs("%s %d-Star") == (2, 0)


def des1_problem(zh: str, en: str) -> str | None:
    """Why the English des1 would misbehave in the tip, or None."""
    if specs(en)[0] != specs(zh)[0]:
        return "format items differ from the Chinese"
    if "%d" in en:
        return "lone % in a formatted string" if specs(en)[1] else None
    return "%% shown literally (no %d, not formatted)" if "%%" in en else None


def test_des1_problem_both_directions():
    assert des1_problem("折扣:%d折", "Discount: Pay %d0%") == "lone % in a formatted string"
    assert des1_problem("折扣:%d折", "Discount: Pay %d0%%") is None
    assert des1_problem("生命+6%", "HP +6%%") == "%% shown literally (no %d, not formatted)"
    assert des1_problem("生命+6%", "HP +6%") is None


def test_level_4_discount_renders_without_a_lone_percent():
    # The cache holds the broken translation; the writer must not emit it.
    render = Renderer({"折扣:%d折": "Discount: Pay %d0%"}, set())
    en = render("折扣:%d折")
    assert specs(en) == (1, 0), en
    assert en % 8 == "Discount: Pay 80%"


def test_level_16_fortitude_keeps_hp_30_and_damage_15():
    # Stock: HP below 30% -> damage taken -15%. The template has no printf
    # items, only two `#` digit slots (30, 15) of the same unit, which
    # unmask fills in Chinese order; the cached English swapped their roles.
    zh = "【战士】获得特殊效果“刚毅”：生命低于30%时，受到伤害减少15%"
    render = Renderer({"【战士】获得特殊效果“刚毅”：生命低于#%时，受到伤害减少#%":
                       '[Warrior] Gains special effect "Fortitude": Damage taken -#% when HP is below #%'},
                      set())
    assert render(zh) == '[Warrior] Gains special effect "Fortitude": When HP is below 30%, damage taken -15%'


needs_data = pytest.mark.skipif(
    not (STOCK / SPLIT / "nobility_level_info.db").is_file() or not CACHE.is_file(),
    reason=".stock or localise/cache.sqlite missing",
)


def _render(render: Renderer, zh: str) -> str:
    # write_db / write_lua leave cells without Chinese untouched.
    if not CJK.search(zh):
        return zh
    en = render(zh)
    assert en is not None, f"no translation for {zh!r}"
    return en


@needs_data
def test_nobility_tip_strings_keep_the_chinese_format_items():
    cache = open_cache(CACHE)
    try:
        render = Renderer(cached(cache, "medium"), set())
    finally:
        cache.close()
    db = sqlite3.connect(f"file:{(STOCK / SPLIT / 'nobility_level_info.db').as_posix()}?mode=ro",
                         uri=True)
    try:
        rows = db.execute("SELECT level, des, des1 FROM nobility_level_info ORDER BY level").fetchall()
    finally:
        db.close()
    assert len(rows) == 41
    bad = []
    for level, *cells in rows:
        for col, zh in zip(("des", "des1"), cells):
            en = _render(render, zh)
            if col == "des1":
                problem = des1_problem(zh, en)
            else:  # des is a %s argument, never a format
                problem = specs(en)[0] != specs(zh)[0]
            if problem:
                bad.append((level, col, zh, en, problem))
    raw = (STOCK / LANG / "Language_cn.lua").read_bytes().decode("utf-8")
    seen = set()
    for key, _, _, zh in lua_string_spans(raw):
        if key not in TIP_KEYS:
            continue
        seen.add(key)
        en = _render(render, zh)
        if specs(en)[0] != specs(zh)[0] or (key in FORMATTED_KEYS and specs(en)[1]):
            bad.append((key, "lua", zh, en))
    assert seen == set(TIP_KEYS)
    assert bad == []
