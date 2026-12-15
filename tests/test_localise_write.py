"""localise/write.py: digit re-insertion, Lua and .db writers, round trips.

The last tests compare the real output in data/en against .stock; they skip
when `py -3.14 -m localise.write` has not been run.
"""

import re
import shutil
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from localise.extract import CJK, DIGITS, LUA_FILES, lua_string_spans, mask
from localise.translate import PLACEHOLDER
from localise.write import (
    EN_DIR,
    LANG,
    SPLIT,
    Renderer,
    align_digits,
    cap_status,
    lua_name,
    lua_quote,
    write_db,
    write_lua,
)

STOCK = Path(".stock")


# --- number slots ------------------------------------------------------------------


def test_align_moves_percent_and_turns_to_the_english_order():
    tpl, digits = mask("前2回合提升10%命中率")
    assert align_digits(tpl, "Hit Rate +#% for the first # turns", digits) == ["10", "2"]


def test_align_keeps_order_when_english_keeps_it():
    tpl, digits = mask("造成150%伤害并眩晕2回合")
    assert align_digits(tpl, "Deals #% damage and Stuns for # turns", digits) == ["150", "2"]


def test_align_moves_decimal_slot_as_one():
    tpl, digits = mask("每回合有12.5%概率眩晕3回合")
    en = "Stuns for # turns with a #.#% chance each turn"
    assert align_digits(tpl, en, digits) == ["3", "12", "5"]


def test_align_leaves_counts_and_levels_in_order():
    tpl, digits = mask("拥有5个40级英雄符文")
    assert align_digits(tpl, "Own # Lv.# Hero Runes", digits) == ["5", "40"]
    tpl, digits = mask("可获取10~20级宝石")
    assert align_digits(tpl, "Obtain Lv.#~# Gems", digits) == ["10", "20"]


def test_align_gives_up_on_slot_count_mismatch():
    tpl, digits = mask("第1关")
    assert align_digits(tpl, "Stage # # ", digits) == ["1"]


# --- rendering ------------------------------------------------------------------------


def test_renderer_reinserts_digits_and_counts_missing():
    r = Renderer({"消耗#点体力": "Costs # Stamina"}, set())
    assert r("消耗20点体力") == "Costs 20 Stamina"
    assert r("没有翻译") is None
    assert r.missing == {"没有翻译": 1}


def test_renderer_restores_real_newlines_only_where_the_source_had_them():
    r = Renderer({"第一\\n第二": "First\\nSecond"}, set())
    assert r("第一\n第二") == "First\nSecond"
    assert r("第一\\n第二") == "First\\nSecond"


def test_renderer_capitalises_status_only_in_skill_text():
    tr = {"眩晕#回合": "stun for # turns"}
    assert Renderer(tr, {"眩晕#回合"})("眩晕2回合") == "Stun for 2 turns"
    assert Renderer(tr, set())("眩晕2回合") == "stun for 2 turns"


def test_cap_status_leaves_ing_forms_and_other_words():
    assert cap_status("stuns them, stunning and burning") == "Stuns them, stunning and burning"
    assert cap_status("a silence fell; bleed") == "a Silence fell; Bleed"


def test_lua_quote_escapes_and_keeps_existing_escapes():
    assert lua_quote('Say "hi"\\nnow') == '"Say \\"hi\\"\\nnow"'
    assert lua_quote("two\nlines\\") == '"two\\nlines\\\\"'


# --- writers on miniature inputs -----------------------------------------------------------


def test_write_lua_replaces_only_chinese_literals(tmp_path: Path):
    src = tmp_path / "Language_cn.lua"
    src.write_bytes(
        "Language = {\r\n    a1 =\"生命#\",\r\n    -- c = \"注释\",\r\n"
        "    b2 = \"MAX\",\r\n    c3 = [[规则:\r\n1.第一条]],\r\n};\r\nreturn Language\r\n"
        .replace("生命#", "生命5").encode("utf-8")
    )
    r = Renderer({"生命#": "HP #", "规则:\\n#.第一条": "Rules:\\n#. First"}, set())
    dst = tmp_path / "Language_en.lua"
    assert write_lua(src, dst, r) == (2, 0)
    out = dst.read_bytes().decode("utf-8")
    assert out == (
        "Language = {\r\n    a1 =\"HP 5\",\r\n    -- c = \"注释\",\r\n"
        "    b2 = \"MAX\",\r\n    c3 = \"Rules:\\n1. First\",\r\n};\r\nreturn Language\r\n"
    )


def test_write_db_keeps_rows_and_other_columns(tmp_path: Path):
    src = tmp_path / "t.db"
    db = sqlite3.connect(src)
    db.execute("CREATE TABLE item_info (entry INTEGER PRIMARY KEY, name TEXT, price INTEGER, code TEXT)")
    db.executemany(
        "INSERT INTO item_info VALUES (?,?,?,?)",
        [(1, "圣剑", 10, "A1"), (2, "金币#", 5, "B"), (3, "MAX", 7, "汉")],
    )
    db.commit()
    db.close()
    r = Renderer({"圣剑": "Holy Sword", "汉": "Han"}, set())
    dst = tmp_path / "en" / "t.db"
    assert write_db(src, dst, r) == (2, 1)
    rows = sqlite3.connect(dst).execute("SELECT * FROM item_info ORDER BY entry").fetchall()
    assert rows == [(1, "Holy Sword", 10, "A1"), (2, "金币#", 5, "B"), (3, "MAX", 7, "Han")]
    assert sqlite3.connect(src).execute("SELECT name FROM item_info WHERE entry=1").fetchone() == ("圣剑",)


# --- round trip over the real output ----------------------------------------------------------

needs_output = pytest.mark.skipif(
    not (EN_DIR / SPLIT).is_dir(), reason="run `py -3.14 -m localise.write` first"
)


# Vertical tab titles written one glyph per line in the stock (奖\n励\n兑\n换).
GLYPH_PER_LINE = re.compile(r"^\s*([㐀-鿿]\s*\n\s*)+[㐀-鿿]\s*$")


def _non_digit_placeholders(text: str) -> Counter:
    return Counter(p for p in PLACEHOLDER.findall(mask(text)[0]) if p != "#")


@needs_output
@pytest.mark.parametrize("name", LUA_FILES)
def test_english_lua_has_the_same_keys_in_the_same_order(name):
    cn = lua_string_spans((STOCK / LANG / name).read_bytes().decode("utf-8"))
    en = lua_string_spans((EN_DIR / LANG / lua_name(name)).read_bytes().decode("utf-8"))
    assert [k for k, *_ in cn] == [k for k, *_ in en]
    for (k, _, _, zh), (_, _, _, e) in zip(cn, en):
        if CJK.search(zh):
            assert not CJK.search(e), k
            want, got = _non_digit_placeholders(zh), _non_digit_placeholders(e)
            if GLYPH_PER_LINE.match(zh):
                # one glyph per line: English breaks between words instead
                want.pop("\\n", None)
                got.pop("\\n", None)
                want.pop("\n", None)
                got.pop("\n", None)
            assert want == got, k
            for d in DIGITS.findall(zh):
                assert d in e, (k, d)


@needs_output
@pytest.mark.skipif(shutil.which("luajit") is None, reason="luajit not installed")
@pytest.mark.parametrize("name", LUA_FILES)
def test_luajit_loads_the_english_lua_with_every_key(name):
    # Sorted "path type" lines of every leaf, nested tables included.
    script = (
        "local out = {};"
        " local function walk(t, p) for k, v in pairs(t) do"
        "  local q = p .. '/' .. tostring(k);"
        "  if type(v) == 'table' then walk(v, q) else out[#out + 1] = q .. ' ' .. type(v) end"
        " end end;"
        " walk(dofile(PATH), ''); table.sort(out); io.write(table.concat(out, '\\n'))"
    )

    def leaves(path):
        lua = script.replace("PATH", "'" + Path(path).as_posix() + "'")
        return subprocess.run(["luajit", "-e", lua], capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout

    en = leaves(EN_DIR / LANG / lua_name(name))
    assert en and en == leaves(STOCK / LANG / name)


@needs_output
def test_every_english_db_matches_the_stock_db_except_chinese_text():
    stock_split = STOCK / SPLIT
    names = sorted(p.name for p in stock_split.glob("*.db"))
    assert names == sorted(p.name for p in (EN_DIR / SPLIT).glob("*.db"))
    for name in names:
        a = sqlite3.connect(f"file:{(stock_split / name).as_posix()}?mode=ro", uri=True)
        b = sqlite3.connect(f"file:{(EN_DIR / SPLIT / name).as_posix()}?mode=ro", uri=True)
        tables = [r[0] for r in a.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        assert tables == [r[0] for r in b.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for t in tables:
            ra = a.execute(f"SELECT rowid, * FROM `{t}` ORDER BY rowid").fetchall()
            rb = b.execute(f"SELECT rowid, * FROM `{t}` ORDER BY rowid").fetchall()
            assert len(ra) == len(rb), (name, t)
            for x, y in zip(ra, rb):
                for va, vb in zip(x, y):
                    if isinstance(va, str) and CJK.search(va) and va != vb:
                        assert not CJK.search(vb), (name, t, x[0])
                        assert _non_digit_placeholders(va) == _non_digit_placeholders(vb), (name, t, x[0])
                        for d in DIGITS.findall(va):
                            assert d in vb, (name, t, x[0], d)
                    else:
                        assert va == vb and type(va) is type(vb), (name, t, x[0])


# --- spacing and the script source ---------------------------------------------------------

from localise.write import space_for_concat


def test_renderer_keeps_the_padding_spaces_of_the_source():
    r = Renderer({"等级:   ": "Level:", "等级:": "Level:"}, set())
    assert r("等级:   ") == "Level:   "
    assert r("等级:") == "Level:"


def test_concatenated_keys_get_a_separating_space():
    assert space_for_concat("Level", True, False) == "Level "
    assert space_for_concat("Level Cap", True, False) == "Level Cap "
    assert space_for_concat("Owned: ", True, False) == "Owned: "
    assert space_for_concat("pcs", False, True) == " pcs"
    assert space_for_concat(")", False, True) == ")"
    assert space_for_concat("Level", False, False) == "Level"


@needs_output
@pytest.mark.skipif(shutil.which("luajit") is None, reason="luajit not installed")
def test_every_translated_script_still_compiles():
    files = sorted((EN_DIR / "assets/scripts").rglob("*.lua"))
    assert files
    lua = "for _, p in ipairs(arg) do assert(loadfile(p)) end io.write(#arg)"
    proc = subprocess.run(["luajit", "-", *[f.as_posix() for f in files]], input=lua,
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == str(len(files))


def test_key_overrides_replace_the_translation_for_that_key_only(tmp_path: Path):
    src = tmp_path / "Language_cn.lua"
    src.write_text('L = {\n    z00004 = "已获得女神",\n    x1 = "已获得女神",\n}\n', encoding="utf-8")
    r = Renderer({"已获得女神": "Angels Obtained"}, set())
    write_lua(src, tmp_path / "en.lua", r)
    out = (tmp_path / "en.lua").read_text(encoding="utf-8")
    assert 'z00004 = "Collected"' in out and 'x1 = "Angels Obtained"' in out


def test_rebirth_count_unit_reads_rebirths_after_the_number(tmp_path: Path):
    # h07008 = "转" follows the rebirth count ("0" .. getTxt("h07008")) on the
    # hero detail and the training cells: "0 Rebirths", not "0 Spin".
    src = tmp_path / "Language_cn.lua"
    src.write_bytes('Language = {\n    h07008 = "转",\n};\n'.encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    write_lua(src, dst, Renderer({"转": "Spin"}, set()), (set(), {"h07008"}))
    assert 'h07008 = " Rebirths",' in dst.read_text(encoding="utf-8")


def test_select_server_hint_is_short_enough_to_hide_under_the_login_button():
    # c00140 = "选区" sits at x 220, under the 160 px Log In / Start Game
    # button centred at x 250; "Select Server" stuck out to its left.
    from localise.write import KEY_OVERRIDES

    assert KEY_OVERRIDES["c00140"] == "Select"


def test_mail_subject_label_reads_subject_not_theme():
    # c00042 = "主题：", the label before the subject on a mailbox row.
    from localise.write import KEY_OVERRIDES

    assert KEY_OVERRIDES["c00042"] == "Subject:"


def test_launch_fund_price_line_leaves_room_for_the_buy_button(tmp_path: Path):
    # f00371 = "累计充值30元，花费%d钻购买开服基金" is txt1 of OpenFundUI.lua:69-72,
    # size 20, left-anchored at x 500 of the 1178-wide window; the Buy button
    # (btnBg.png, 188 wide) is centred 100 past the line's end (:88). The
    # cached "Total top-up of 30 reached. Spend %d Diamonds to buy the Launch
    # Fund" (78 characters with 10000) put the line and the button past the
    # screen (run 33 P4, row 6; frame p5-icon2: 66 characters over 816 units,
    # about 12.4 per character).
    from localise.write import KEY_OVERRIDES

    en = KEY_OVERRIDES["f00371"]
    assert en.count("%") == 1 and "%d" in en
    assert "30" in en and "Diamonds" in en and "buy" in en
    shown = en % 10000
    assert 500 + len(shown) * 12.4 + 100 + 188 / 2 <= 1178 - 60
    src = tmp_path / "Language_cn.lua"
    src.write_bytes("Language = {\n    f00371 = [[累计充值30元，花费%d钻购买开服基金]],\n};\n".encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    write_lua(src, dst, Renderer({}, set()))
    assert f'f00371 = "{en}",' in dst.read_text(encoding="utf-8")


def test_countdown_minutes_read_min_not_pts(tmp_path: Path):
    # c00164 / c00172 = "分" (minutes) in every countdown: MMTools.lua:1000,
    # 1028, 1088, 1117, 1149, 1294, 1316, the demon boss "MM:SS" split
    # (DemonBossDescPanel.lua:113), the guild member offline time
    # (SociatyMainSelectedBoxInfo1.lua:127) and SevenActivityHeroNode1.lua.
    # The cache read "Pts" ("19 Hours41 Pts", run 38a T-101/T-184/T-195).
    # c00172 and c00171 小时 are followed by the next number (seconds,
    # minutes), so both end in a space.
    src = tmp_path / "Language_cn.lua"
    src.write_bytes(
        'Language = {\n    c00164 = "分",\n    c00171 = "小时",\n    c00172 = "分",\n};\n'
        .encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    r = Renderer({"分": "Pts", "小时": "Hours"}, set())
    write_lua(src, dst, r, ({"c00164"}, {"c00164", "c00171", "c00172"}))
    out = dst.read_text(encoding="utf-8")
    assert 'c00164 = " min ",' in out
    assert 'c00171 = " Hours ",' in out
    assert 'c00172 = " min ",' in out


def test_minute_keys_are_minutes_in_the_stock():
    path = STOCK / LANG / "Language_cn.lua"
    if not path.exists():
        pytest.skip(".stock missing")
    zh = {k: v for k, _, _, v in lua_string_spans(path.read_bytes().decode("utf-8"))}
    assert zh["c00164"] == zh["c00172"] == "分"
    assert zh["c00171"] == "小时"


# --- run 38a text sweep (14-12-2026) ------------------------------------------------

# Stock Chinese of every key the sweep overrode, so a renumbered key fails here.
SWEEP_KEYS_ZH = {
    "h07011": "您确定要转生吗?", "h07010": "英雄将被重置为$级.", "c00165": "前",
    "x12010": "对手$支队伍", "m00106": "( 每日 %s 重置 )", "c00301": "参与人数: ",
    "d00162": "甩卖", "z00404": "活动剩余时间:", "z00414": "原价:", "d00281": "关",
    "d00282": "开", "h12032": "可拥有更多次数!", "z000034": "完成\n", "z000035": "后解锁",
    "z00222": "联盟等级达成", "z00223": "级或VIP达到", "z00226": "解锁扫荡", "z00301": "一键布阵",
    "f00178": "所属公会:", "d00274": "联盟经验:", "d00275": "英雄数量:", "d00276": "女神数量:",
    "d00277": "英雄等级上限:", "d00278": "女神等级上限:", "f00244": "您在远古斗技场的排名为",
    "f00245": "您在竞技场的排名为", "f00246": "排名较高，将根据对应的排名进行发奖。",
    "h07013": "升级训练位", "h12005": "突破一次", "h12007": "突破参考", "h08014": "进阶参考",
    "p00211": "抢到的红包", "b00048": "发送的红包", "p00210": "发送的红包", "f00036": "立即挽留",
    "f00037": "等待下次", "c00064": "确认购买", "s00007": "刷新对手", "h19032": "吞噬神魂",
    "h19034": "更换神魂", "gvg000021": "换线", "f00167": "3星碾压", "f00420": "侦查魔军",
    "f00102": "加速训练", "x05019": "确定防守", "x05002": "输出排行", "f00242": "确定阵容",
    "c00231": "排行说明", "w10006": "公告招人", "c00103": "更换昵称", "h20021": "重置星魂",
    "f00024": "连续使用", "f00009": "VIP特权", "f00251": "领奖", "w10047": "今日活跃",
    "c00269": "我的佣兵", "c00270": "公会佣兵", "fu00088": "赠送刷新次数时间:",
    "z00204": "关卡达成3星可开启扫荡功能", "d00159": "商人哀求您将这些“珍宝”高价出售给他",
    "b00054": "恭喜你获得如下奖励", "d00120": "该英雄灵魂石由特殊途径掉落",
    "d00189": "该英雄灵魂石由特殊途径掉落", "d00121": "该女神灵魂石由特殊途径掉落",
    "d00190": "该女神灵魂石由特殊途径掉落", "h32022": "该神兽灵魂石由特殊途径掉落",
    "h07009": "属性成长加成影响每次升级时属性的增加量", "h08002": "该女神还没有进阶哦，快去进阶吧.",
    "h08009": "进阶值越高女神进阶成功率越高", "f00042": "成为VIP6，可永久拥有神秘商人",
    "d00037": "装备后会与该英雄绑定",
}

# Button titles shortened so patch 51 needs at most a mild shrink:
# about 14 px a character at size 24-26 on 147 px plates (static audit).
SWEEP_BUTTONS = ("h07013", "h12005", "h12007", "h08014", "p00211", "b00048", "p00210",
                 "f00036", "f00037", "c00064", "s00007", "h19032", "h19034", "f00167",
                 "f00420", "f00102", "x05019", "x05002", "f00242", "c00231", "w10006",
                 "c00103", "h20021", "f00024", "f00009", "f00251", "d00162", "z00301")


def test_sweep_override_keys_hold_the_stock_chinese_they_were_picked_for():
    path = STOCK / LANG / "Language_cn.lua"
    if not path.exists():
        pytest.skip(".stock missing")
    from localise.write import KEY_OVERRIDES

    zh = {k: v for k, _, _, v in lua_string_spans(path.read_bytes().decode("utf-8"))}
    for key, want in SWEEP_KEYS_ZH.items():
        assert key in KEY_OVERRIDES, key
        assert zh[key] == want, key
    for key in ("h32030", "h32028", "x15028", "d00085", "h08024", "h20014"):
        assert key in zh and key in KEY_OVERRIDES


def test_sweep_button_titles_need_at_most_a_mild_shrink():
    from localise.write import KEY_OVERRIDES

    for key in SWEEP_BUTTONS:
        assert len(KEY_OVERRIDES[key]) <= 12, (key, KEY_OVERRIDES[key])


def test_sweep_wording_fixes():
    from localise.write import KEY_OVERRIDES as K

    assert K["d00281"] == "Off" and K["d00282"] == "On"           # T-206, not "Stage"/"Open"
    assert K["c00165"] == "ago"                                    # T-111, "13 Days ago"
    assert K["x12010"] == "Enemy Teams: $"                         # T-081, no "1 Teams"
    assert K["m00106"] == "(Resets daily at %s)"                   # T-156
    assert "  " not in K["d00085"].split("\n", 1)[1]               # T-113, no stock indent
    assert K["d00162"] == "Sell"                                   # T-147
    assert K["z00301"] == "Auto Deploy"                            # T-241, as the tutorial says
    assert K["h07011"].startswith("Rebirth")                       # T-022, not "Reincarnate"
    # T-247: "Alliance Lv.8 or VIP 1 unlocks Sweep" from its five parts.
    assert K["z00222"] + "8" + K["z00223"] + "1" + K["z00226"] == \
        "Alliance Lv.8 or VIP 1 unlocks Sweep"
    # T-199: two labels meeting at x -10 read as one sentence.
    assert "Raise VIP" + K["h12032"] == "Raise VIP to get more attempts!"
    # T-117: "rank is1900" glued; "21 o'clock".
    assert K["f00244"].endswith(": ") and "o'clock" not in K["f00247"]
    # T-191: one name per Card Master pack.
    assert "Common Card Pack" in K["h32028"] and "Deluxe Card Pack" in K["h32028"]
    assert "Normal Pack" not in K["h32028"] and "Standard" not in K["x15028"]
    # T-057: list numbers stand apart from the star counts.
    assert "1.1-Star" not in K["h32030"] and "    1. 1-Star Hero Soulstone" in K["h32030"]
    # T-205: the profile values follow a space.
    for key in ("f00178", "d00274", "d00275", "d00276", "d00277", "d00278"):
        assert K[key].endswith(": "), key


def test_sweep_suffix_keys_get_their_separating_space(tmp_path: Path):
    # c00165 前 and z000035 后解锁 are appended with `..`; z000034 完成\n is
    # followed by the chapter name on the next line.
    src = tmp_path / "Language_cn.lua"
    src.write_bytes('Language = {\n    c00165 = "前",\n    z000034 = "完成\\n",\n'
                    '    z000035 = "后解锁",\n};\n'.encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    write_lua(src, dst, Renderer({}, set()), ({"z000034"}, {"c00165", "z000035"}))
    out = dst.read_text(encoding="utf-8")
    assert 'c00165 = "ago",' in out  # written as is: the key before it ends in a space
    assert 'z000034 = "Clear\\n",' in out
    assert 'z000035 = " to unlock",' in out


def test_tidy_spaces_list_numbers_and_joins_lv():
    from localise.write import tidy

    assert tidy("Rules:\n\n1.Unlocks at Lv.64.\n2.Each chapter") == \
        "Rules:\n\n1. Unlocks at Lv.64.\n2. Each chapter"
    assert tidy("1.The Angel Trial unlocks at Lv. 20.") == "1. The Angel Trial unlocks at Lv.20."
    assert tidy("(Unlocks at Alliance Lv. $)") == "(Unlocks at Alliance Lv.$)"
    # decimals and list numbers before a digit are left alone
    assert tidy("1.5x damage") == "1.5x damage"
    assert tidy("    1.1-Star Hero") == "    1.1-Star Hero"
    assert tidy("Lv. Max") == "Lv. Max"


def test_write_lua_tidies_rule_texts(tmp_path: Path):
    src = tmp_path / "Language_cn.lua"
    src.write_bytes('Language = {\n    x12033 = "规则:\\n1.64级开启",\n};\n'.encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    write_lua(src, dst, Renderer({"规则:\\n#.#级开启": "Rules:\\n#.Unlocks at Lv. #"}, set()))
    assert 'x12033 = "Rules:\\n1. Unlocks at Lv.64"' in dst.read_text(encoding="utf-8")


def test_sweep_game_data_templates():
    # item_info 131 description (T-034); quest texts with a count of 1
    # (T-165) and the two that ran under the progress count (T-162).
    r = Renderer({}, set())
    assert r("黑暗圣经.AVI") == "Some call it the Dark Bible."
    assert r("进行女神试炼1次") == "Complete Angel Trial x1"
    assert r("点金1次") == "Use Alchemy x1"
    assert r("完成任意普通或精英关卡10次") == "Clear 10 Normal or Elite Stages"
    assert r("完成精英关卡5次") == "Clear 5 Elite Stages"


def test_time_ago_lines_have_one_space_before_ago(tmp_path: Path):
    # Run 38b T-111: "14 Days  ago" (c00162 " Days " + " ago"). MMTools.lua
    # getTimeStr2 / getChangeTime / getFieldingTime glue c00165 前 after
    # c00162 天, c00163 时, c00164 分, c00171 小时, c00246 天 or c00254 分钟.
    src = tmp_path / "Language_cn.lua"
    keys = {"c00162": "天", "c00163": "时", "c00164": "分", "c00165": "前",
            "c00171": "小时", "c00246": "天", "c00254": "分钟"}
    lines = "".join(f'    {k} = "{v}",\n' for k, v in keys.items())
    src.write_bytes(("Language = {\n" + lines + "};\n").encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    r = Renderer({"天": "Days", "时": "Hour", "小时": "Hours", "分钟": "min"}, set())
    after = {"c00162", "c00163", "c00164", "c00171", "c00246"}
    before = set(keys)
    write_lua(src, dst, r, (after, before))
    en = {k: v for k, _, _, v in lua_string_spans(dst.read_text(encoding="utf-8"))}
    assert "14" + en["c00162"] + en["c00165"] == "14 Days ago"
    assert "3" + en["c00163"] + en["c00165"] == "3 hr ago"
    assert "5" + en["c00164"] + en["c00165"] == "5 min ago"
    assert "2" + en["c00171"] + "5" + en["c00254"] + en["c00165"] == "2 Hours 5 min ago"
    assert "14" + en["c00246"] + en["c00165"] == "14 Days ago"


def test_final_wave_requests_of_world_and_generic():
    path = STOCK / LANG / "Language_cn.lua"
    if not path.exists():
        pytest.skip(".stock missing")
    from localise.write import KEY_OVERRIDES as K

    zh = {k: v for k, _, _, v in lua_string_spans(path.read_bytes().decode("utf-8"))}
    # the keys hold the Chinese they were picked for
    assert zh["x06017"].replace("\\n", "\n") == "上\n一\n队"
    assert zh["x06018"].replace("\\n", "\n") == "下\n一\n队"
    assert zh["c00163"] == "时" and zh["h00002"] == "至尊签到"
    assert zh["ass000062"] == zh["ass000066"] == zh["ass000069"] == "次"
    # T-118: whole words, one per line
    assert K["x06017"].split("\n") == ["Prev", "Team"]
    assert K["x06018"].split("\n") == ["Next", "Team"]
    # T-101: "1 hr" and "12 hr" both read right, and the next number stands apart
    assert K["c00163"] == " hr "
    assert K["h00002"] == "VIP Check-in"  # T-170
    # T-177: "1 times" after the yellow count node
    assert all(K[k] == " times" for k in ("ass000062", "ass000066", "ass000069"))
    # T-017: the times sign of 消耗突破石* reads as "x" before the count
    assert zh["h12011"] == "消耗突破石*" and K["h12011"] == "Costs Breakthrough Stones x"


def test_nobility_star_suffix_reads_n_star(tmp_path: Path):
    # Run 39 N39-10: MyGroupInfoUI.lua:455 builds name .. star .. m00501;
    # "1 Star" became "1-Star" (f00142 "%s %d-Star"), with no space glued in.
    src = tmp_path / "Language_cn.lua"
    src.write_bytes('Language = {\n    m00501 = [[星]],\n};\n'.encode("utf-8"))
    dst = tmp_path / "Language_en.lua"
    write_lua(src, dst, Renderer({"星": "Star"}, set()), (set(), {"m00501"}))
    assert 'm00501 = "-Star",' in dst.read_text(encoding="utf-8")
    # TrainCell.lua:633 m00343 needs no second "Stars" after that title
    from localise.write import KEY_OVERRIDES as K

    assert K["m00343"] % ("Knight 1" + K["m00501"]) == "Requires Knight 1-Star"


# Run 39 W2-1 / T-186 sweep: vertical tab titles whose English broke inside words.
SWEPT_TAB_TITLES = {
    "x15001": ["Reward", "Exchange"], "x15002": ["Summon"], "x15003": ["My", "Cards"],
    "x06017": ["Prev", "Team"], "x06018": ["Next", "Team"],
    "s00020": ["My", "Battle", "Stats"], "b00095": ["Send", "Red", "Envelope"],
    "b00096": ["Grabbed", "Red", "Envelopes"], "b00097": ["My", "Own", "Rewards"],
}


def test_vertical_tab_titles_break_only_between_words():
    path = STOCK / LANG / "Language_cn.lua"
    if not path.exists():
        pytest.skip(".stock missing")
    from localise.write import KEY_OVERRIDES as K

    zh = {k: v for k, _, _, v in lua_string_spans(path.read_bytes().decode("utf-8"))}
    for key, words in SWEPT_TAB_TITLES.items():
        assert GLYPH_PER_LINE.match(zh[key]), key
        assert [w for w in K[key].strip().split("\n")] == words, key


@needs_output
def test_no_english_key_left_with_a_glyph_break_inside_a_word():
    path = STOCK / LANG / "Language_cn.lua"
    zh = {k: v for k, _, _, v in lua_string_spans(path.read_bytes().decode("utf-8"))}
    en = lua_string_spans((EN_DIR / LANG / "Language_en.lua").read_bytes().decode("utf-8"))
    for k, _, _, e in en:
        if GLYPH_PER_LINE.match(zh.get(k, "")) and k != "f00203":  # f00203 spells R/A/N/K/S on purpose
            assert not re.search(r"\w-?\n[a-z]", e) or k in ("b00098", "s00021"), (k, e)
