"""Patches of client/patches/ui_items.py. Add luajit behaviour tests here."""

import shutil
import subprocess
from pathlib import Path

import pytest

from client.build_assets import ENGLISH_TEXT_HOOK, apply_patches
from client.patch_type import Patch
from client.patches import ui_items
from tests.test_build_assets import STOCK_SCRIPTS, assets, lua_path, run_lua  # noqa: F401

ITEM_FILES = tuple(dict.fromkeys(p.relpath for p in ui_items.PATCHES))
OVERLAY = Path("data/en/assets")


def test_ui_items_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_items.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_items.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_items.PATCHES]
    assert len(anchors) == len(set(anchors))


@pytest.mark.parametrize("patch", ui_items.PATCHES, ids=lambda p: p.relpath.split("/")[-1])
def test_item_anchor_occurs_once_in_the_stock_file(patch: Patch) -> None:
    text = (STOCK_SCRIPTS / patch.relpath[len("scripts/"):]).read_bytes().decode("utf-8")
    assert text.replace("\r\n", "\n").count(patch.old) == 1


@pytest.mark.parametrize("patch", ui_items.PATCHES, ids=lambda p: p.relpath.split("/")[-1])
def test_item_anchor_occurs_once_in_the_english_overlay(patch: Patch) -> None:
    # localise.scripts ships its own copy of some of these files (AllShopUI,
    # BagLeftPanel, AngelSkillCell, AngelCircleCell) and the patches apply on
    # top of it; data/ is gitignored, so this skips in a worktree.
    en = OVERLAY / patch.relpath
    if not en.is_file():
        pytest.skip("no English overlay copy of this file")
    assert en.read_bytes().decode("utf-8").replace("\r\n", "\n").count(patch.old) == 1


def patched(root: Path, rel: str) -> str:
    return (root / rel).read_bytes().decode("utf-8").replace("\r\n", "\n")


def test_item_patches_land_and_keep_line_endings(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    for rel in ITEM_FILES:
        raw = (assets / rel).read_bytes()
        stock = (STOCK_SCRIPTS / rel[len("scripts/"):]).read_bytes()
        assert (b"\r\n" in raw) == (b"\r\n" in stock), rel
    for p in ui_items.PATCHES:
        assert p.new in patched(assets, p.relpath), p.relpath
    # the Holy Gleam note no longer gets a box the create hook never saw
    assert "desLabel:setDimensions" not in patched(assets, ui_items.ANGEL_SHENGHUI)


def test_patched_item_files_compile_under_luajit(assets: Path) -> None:  # noqa: F811
    if shutil.which("luajit") is None:
        pytest.skip("luajit not installed")
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    for rel in ITEM_FILES:
        proc = subprocess.run(["luajit", "-bl", str(assets / rel)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        assert proc.returncode == 0, rel + ": " + proc.stderr


# Patch 12's create hook with a measuring label of 0.5 x size per character
# plus 2 of stroke per glyph (what the hook adds), 1.375 x size per line
# (msyh.ttf at 24 is 33 high, patch 28): every box this module adds must give
# lines that fit 0.86 of its width and, together, its height, at a readable
# size, and the one-line boxes must stay one line.
FIT_HARNESS = r"""
DEFAULT_TEXT_FONT, DEFAULT_TEXT_SIZE, LOA_TEXT_STROKE_PAD = "msyh.ttf", 20, 2
CCLabelTTF = {}
CCLabelTTF.__index = CCLabelTTF
function CCSize(w, h) return {width = w, height = h} end
function CCLabelTTF.create(cls, text, font, fs, size)
    return setmetatable({text = text, fs = fs, size = size}, CCLabelTTF)
end
local function widthOf(line, fs) return #line * fs * 0.5 + 2 * #line end
function CCLabelTTF:getContentSize()
    local longest, lines = 0, 0
    for line in (self.text .. "\n"):gmatch("(.-)\n") do
        lines = lines + 1
        longest = math.max(longest, widthOf(line, self.fs) - 2 * #line)
    end
    return {width = longest, height = lines * self.fs * 1.375}
end
CCLabelTTF.setRotation = function() end
"""


def fit_case(text: str, size: int, w: int, h: int) -> tuple[int, int, int]:
    out = run_lua(FIT_HARNESS + ENGLISH_TEXT_HOOK + f"""
local l = CCLabelTTF:create({lua_str(text)}, "msyh.ttf", {size}, CCSize({w}, {h}), 1)
local lines, widest = 0, 0
for line in (l.text .. "\\n"):gmatch("(.-)\\n") do
    lines = lines + 1
    widest = math.max(widest, widthOf(line, l.fs))
end
io.write(l.fs, " ", lines, " ", math.ceil(widest))
""")
    fs, lines, widest = (int(x) for x in out.split())
    return fs, lines, widest


def lua_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


@pytest.mark.parametrize(("text", "size", "w", "h", "min_size", "max_lines"), [
    # I-4 bag tab, one-line box
    ("Consumables", 28, 112, 40, 12, 1),
    # I-5 training slot quality, one-line box
    ("Purple Training Slot", 22, 190, 40, 12, 1),
    # I-7 aura name (the longest angel aura)
    ("Swiftness of the Water God", 22, 234, 58, 16, 2),
    ("Upgrade Cost", 20, 160, 44, 18, 1),
    # I-8 advance hint and the two-sentence footer
    ("This Angel hasn't been Advanced yet. Go Advance it now!", 26, 520, 80, 18, 2),
    ("Advance Points reset every Monday at 5:00\\nThe higher the Advance value, the higher the "
     "Angel's Advance success rate", 26, 490, 80, 14, 4),
    # I-10 summon preview names
    ("Blackrobe Sorcerer", 20, 210, 58, 18, 2),
    ("Soul Stone (Blackrobe Sorcerer)", 20, 210, 58, 13, 3),
    # I-12 shop sign, I-13 merchant title
    ("Divine Beast Shop", 24, 196, 40, 16, 1),
    ('The merchant begs you to sell him these "treasures" at a high price', 22, 510, 62, 18, 2),
    # I-14 / I-15 artifact names, I-16 ribbon, I-17 medal, I-18 sigil type
    ("Windspirit Breastplate +1", 26, 262, 40, 14, 1),
    ("Windspirit Breastplate +1", 24, 236, 40, 13, 1),
    ("Equipped", 20, 80, 28, 13, 1),
    ("Feminine Resilience", 24, 212, 40, 16, 1),
    ("Onslaught", 24, 110, 34, 15, 1),
])
def test_item_boxes_fit_their_text(text: str, size: int, w: int, h: int, min_size: int,
                                   max_lines: int) -> None:
    fs, lines, widest = fit_case(text, size, w, h)
    assert lines <= max_lines
    assert lines * fs * 1.375 <= h + 1
    assert fs >= min_size
    if max_lines == 1:
        # one-line boxes: patch 12 scales the size in one step, which the
        # fixed stroke allowance makes overshoot 0.86 of the width a little;
        # the line stays inside the box, so the engine never breaks it
        assert lines == 1
        assert widest <= w
    else:
        assert widest <= 0.86 * w + 1


# The module tests load a patched file with LUA_PRELUDE's quick stubs and call
# one method on a fake self; labels are recorded with their box and position.
LABELS = r"""
g_require_model, g_require_components = "model.", "components."
DEFAULT_TEXT_FONT = "msyh.ttf"
LABELS = {}
-- 0.5 x size per character, as the fit harness
CCLabelTTF = {create = function(_, s, font, fs)
    return {getContentSize = function() return {width = #tostring(s) * fs * 0.5, height = fs} end}
end}
g_lan = {getTxt = function(_, k) return ({z000018 = "Upgrade to", z000019 = "Star Unlock",
    z000027 = "Upgrade Cost"})[k] or k end}
g_cocoGUI_creator = {add_txt_mm = function(_, fs, text, x, y, parent, size, ha)
    local l = {text = tostring(text), fs = fs, x = x, y = y - fs * 0.5, w = size.width, ha = ha}
    LABELS[#LABELS + 1] = l
    l.setColor = noop
    return l
end}
cc.size = function(w, h) return {width = w, height = h} end
kCCTextAlignmentLeft, kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter = 0, 1, 1
g_colorManager = {}
"""


def test_i7_locked_aura_parts_follow_each_other(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(LABELS + f"""
local Cell = loadfile("{lua_path(assets / ui_items.ANGEL_CIRCLE_CELL)}")()
Cell.addLockTxt({{idx = 2, bg = {{}}}})
for _, l in ipairs(LABELS) do io.write(l.text, "@", l.x - l.w / 2, "; ") end
""")
    # left-aligned 200-wide boxes: each text starts 100 left of its x
    parts = [p.split("@") for p in out.strip("; ").split("; ")]
    assert [t for t, _ in parts] == ["Upgrade to", "2", "Star Unlock"]
    starts = [float(x) for _, x in parts]
    # "Upgrade to" is 10 x 11 + 20 = 130 drawn at 22, "2" is 13
    assert starts == [139, 139 + 130 + 6, 139 + 130 + 6 + 13 + 6]
    # "Star Unlock" (11 x 11 + 22 = 143) ends before the + button at x 464
    assert starts[2] + 143 < 464


def test_i7_stock_locked_aura_parts_overlap() -> None:
    # the stock layout this replaces: "Upgrade to" ran under the count
    out = run_lua(LABELS + f"""
local Cell = loadfile("{lua_path(STOCK_SCRIPTS / ui_items.ANGEL_CIRCLE_CELL[len("scripts/"):])}")()
Cell.addLockTxt({{idx = 2, bg = {{}}}})
for _, l in ipairs(LABELS) do io.write(l.x - l.w / 2, " ") end
""")
    starts = [float(x) for x in out.split()]
    assert starts[1] - starts[0] < 130


def test_i7_aura_row_name_level_cost_and_gold_do_not_overlap(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(LABELS + f"""
RECORDS = {{}}
g_cocoGUI_creator.add_record = function(_, x, y, vx)
    RECORDS[#RECORDS + 1] = x
    return {{setFieldImgScale = noop}}
end
g_roleData = {{player = {{gold = 10}}}}
g_load_ui = ""
local Cell = loadfile("{lua_path(assets / ui_items.ANGEL_CIRCLE_CELL)}")()
local self = {{bg = {{}}}}
Cell.addName(self, {{name = "Swiftness of the Water God"}})
Cell.addLevel(self, {{level = 100}})
Cell.addGoldNum(self, {{level = 5, upgrade_cost = 1000000}}, {{max_level = 100,
    serverInfo = {{level = 50}}}})
local name, cost = LABELS[1], LABELS[2]
io.write(name.x - name.w / 2, " ", name.x + name.w / 2, " ", RECORDS[1], " ",
    cost.x - cost.w / 2, " ", cost.x + cost.w / 2, " ", RECORDS[2])
""")
    name_l, name_r, lv_x, cost_l, cost_r, gold_x = (float(x) for x in out.split())
    # name box from the icon's right (137) to before "Lv." (record x - 100)
    assert name_l == 137 and name_r < lv_x - 100
    # "Lv.100": value box starts at x - 100 + 30; three digits at 26 end before 464
    assert lv_x - 70 + 3 * 13 + 6 < 464
    # "Upgrade Cost" box ends before the gold icon (about 30 wide)
    assert cost_l == 137 and cost_r < gold_x - 15
    # seven digits at 22 from the value box start end before the + button
    assert gold_x - 100 + 128 + 7 * 11 + 14 < 464


def test_i11_shop_header_fits_left_of_the_refresh_button(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    text = patched(assets, ui_items.ALL_SHOP)
    block = text[text.index("    -- LOA private server (I-11)"):]
    block = block[:block.index("    end\n") + len("    end\n")]
    out = run_lua(f"""
local function label(x, w)
    local l = {{x = x, w = w, s = 1, ax = 0}}
    function l:getPositionX() return self.x end
    function l:setPositionX(v) self.x = v end
    function l:getContentSize() return {{width = self.w, height = 30}} end
    function l:setScale(s) self.s = s end
    function l:setAnchorPoint(p) self.ax = p.x end
    return l
end
local self = {{refreshBtn = label(942, 147), refreshTxt = label(250, 330),
    refreshTimeTfd = label(580, 52), freeRefreshTxt = label(630, 295)}}
local function run(self)
{block}
end
run(self)
local a, b, c = self.refreshTxt, self.refreshTimeTfd, self.freeRefreshTxt
io.write(a.x + a.w * a.s, " ", b.x, " ", b.x + b.w * b.s, " ", c.x - c.w * c.s, " ", c.x, " ", c.ax)
""")
    txt_end, time_x, time_end, free_l, free_r, anchor = (float(x) for x in out.split())
    assert time_x == pytest.approx(txt_end)
    assert free_l - time_end > 10
    assert free_r == 942 - 147 / 2 - 8
    assert anchor == 1


def test_i1_gear_crafting_names_fit_their_column(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
g_load_assets = ""
local names = {{["1"] = "Moonlight Armlet", ["2"] = "Staff"}}
g_dataManager = {{getTableData = function(_, t, id) return {{{{name = names[id], icon = "x",
    quality = 1}}}} end}}
local function node()
    local n = {{s = 1}}
    function n:setScale(s) self.s = s end
    function n:getContentSize() return {{width = #(self.text or "") * 12, height = 30}} end
    function n:setString(t) self.text = t end
    n.setColor, n.addChild, n.setContentSize = noop, noop, noop
    return n
end
g_colorManager = {{getQualityColor = noop}}
g_cocoGUI_creator = {{createSprite = function() return node() end,
    createMMLabel = function() return node() end}}
local Item = loadfile("{lua_path(assets / ui_items.BAG_COMBINE_ITEM)}")()
for _, id in ipairs({{"1", "2"}}) do
    local self = {{itemId = id, setMMContentSize = noop, addChild = noop, setContentSize = noop}}
    Item.init(self)
    local t = self.nameTfd
    io.write((#t.text * 12 + 2 * #t.text) * t.s, " ")
end
""")
    long, short = (float(x) for x in out.split())
    assert long == pytest.approx(112)
    assert short == 5 * 14  # a short name keeps its size


def test_i14_upgrade_progress_bar_starts_after_its_label(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    text = patched(assets, ui_items.ARTIFACT_PROMOT)
    block = text[text.index("    -- LOA private server (I-14)"):]
    block = block[:block.index("    self.bg:addChild(self.promotBar);")]
    blink = text[text.index("    self.promotBar:createBlinkNode("):]
    blink = blink[:blink.index("\n") + 1]
    out = run_lua(f"""
g_load_ui = ""
BARS = {{}}
ExpProgressBar = {{new = function(bg, fg, x, y)
    local b = {{x = x}}
    function b:createBlinkNode(png, bx) self.blinkX = bx end
    return b
end}}
local function label(text, size)
    local l = {{text = text, size = size, s = 1}}
    function l:getContentSize() return {{width = #self.text * self.size * 0.5, height = 30}} end
    function l:getString() return self.text end
    function l:getPositionX() return 17 end
    function l:setScale(s) self.s = s end
    return l
end
local function run(promotTxt)
    local self = {{}}
{block}{blink}
    local w = (#promotTxt.text * promotTxt.size * 0.5 + 2 * #promotTxt.text) * promotTxt.s
    io.write(17 + w, " ", self.promotBar.x - 162, " ", self.promotBar.blinkX, " ",
        self.promotBar.x + 164, "; ")
end
run(label("Upgrade Progress:", 24))
run(label("A much longer upgrade progress caption:", 24))
run(label("Lv:", 24))
""")
    rows = [[float(x) for x in r.split()] for r in out.strip("; ").split("; ")]
    for label_end, bar_left, blink_left, bar_right in rows:
        assert label_end <= bar_left - 10 + 0.01
        assert blink_left == pytest.approx(bar_left)
        assert bar_right <= 650
    # a short label leaves the bar where stock put it
    assert rows[2][1] == 144


# N-07 / T-049: boxes with no height. Patch 12 wraps on spaces within 0.86 of
# the width (shrinking only a word that does not fit), and the patch scales
# the block as drawn to its room, so the engine's taller lines cannot push it
# out (the harness: 1.375 x size per line).
@pytest.mark.parametrize(("text", "w", "room", "min_drawn"), [
    ("Absolute Zero Storm", 96, 44, 9),        # N-07, three lines
    ("Iceblade Judgment", 96, 44, 12),         # two lines
    ("Cupid's Arrow", 96, 44, 14),
    ("Note: Inactive auras receive no bonus", 205, 54, 13),   # T-049
])
def test_no_height_boxes_wrap_on_spaces_and_scale_to_the_room(text: str, w: int, room: int,
                                                              min_drawn: float) -> None:
    fs, lines, widest = fit_case(text, 20, w, 0)
    # a word wider than the limit is shrunk in one step, which the fixed
    # stroke allowance makes overshoot 0.86 a little (see the one-line boxes)
    assert widest <= 0.9 * w
    scale = min(1, room / (lines * fs * 1.375))
    assert scale * fs >= min_drawn


def test_n07_t049_t050_angel_patches_land(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    cell = patched(assets, ui_items.ANGEL_SKILL_CELL)
    assert "cc.size(96, 0), kCCTextAlignmentLeft" in cell
    assert "aura_name:setScale(loaH > 44 and 44 / loaH or 1)" in cell
    gleam = patched(assets, ui_items.ANGEL_SHENGHUI)
    assert ("cc.size(205,0))\n    desLabel:setPosition(-12,57)\n"
            "    desLabel:setAnchorPoint(ccp(0,1))\n") in gleam
    assert 'g_lan:getTxt("h30013"), 18);' in gleam
    base = patched(assets, ui_items.ANGEL_BASE)
    assert "getNameAndGLevel(), 40, 12, harm_bg, nil," in base
    assert base.count("setScale(loaW > 148 and 148 / loaW or 1)") == 2


def test_i20_angel_name_is_scaled_after_the_badge() -> None:
    out = run_lua("""
local function label(t, w) return {t = t, w = w, sc = 1,
    getContentSize = function(self) return {width = self.w} end,
    getString = function(self) return self.t end,
    setScale = function(self, k) self.sc = k end} end
""" + "\n".join(f"""
do local angelName = label("{t}", {w}); {ui_items._NAME_FIT.format(l="angelName")}
   io.write(string.format("%.3f ", (angelName.w + 2 * #angelName.t) * angelName.sc)) end"""
                 for t, w in (("Mage", 50), ("Frost Goddess", 170), ("Goddess of Tomorrow+10", 280))))
    short, mid, long = (float(v) for v in out.split())
    assert short == 58 and mid == 148 and long == 148


def test_i21_free_draw_tip_wraps_to_two_lines_at_full_size(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    assert "self.bg, cc.size(230, 0), kCCTextAlignmentCenter" in patched(assets, ui_items.TAVERN_FACE)
    fs, lines, widest = fit_case("First Draw Free Today", 26, 230, 0)
    # at the stock size, on two lines, both well inside the parchment
    assert (fs, lines) == (26, 2) and widest * 1.15 <= 260


def test_i22_training_line_holds_one_size_inside_the_card(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
DEFAULT_TEXT_FONT = "msyh.ttf"
PROBES = 0
-- 0.5 x size per byte, as the fit harness
CCLabelTTF = {{create = function(_, s, font, fs) PROBES = PROBES + 1
    return {{getContentSize = function() return {{width = #s * fs * 0.5}} end}} end}}
g_lan = {{getTxt = function(_, k) return ({{m00330 = "  Training "}})[k] or k end}}
local Cell = loadfile("{lua_path(assets / ui_items.TRAIN_CELL)}")()
local label = {{text = "", sc = 1}}
function label:setText(t) self.text = t end
function label:getString() return self.text end
function label:setScale(k) self.sc = k end
local o = setmetatable({{type = 4, levelLable = label, curLevel = 60, lableIndex = 1,
    lableStr = {{".", "..", "..."}}}}, {{__index = Cell}})
for _ = 1, 4 do
    o:training()
    io.write(string.format("%s|%.4f; ", label.text, label.sc))
end
io.write(PROBES)
""")
    *ticks, probes = out.split("; ")
    texts = [t.split("|")[0] for t in ticks]
    scales = {t.split("|")[1] for t in ticks}
    assert texts == ["Lv60  Training .", "Lv60  Training ..", "Lv60  Training ...",
                     "Lv60  Training ."]
    # "Lv60  Training ..." is 18 bytes: 18 x 11 + 36 = 234 drawn, scaled to 180
    # on every tick, whatever the dot count; one probe for the whole loop
    assert scales == {f"{180 / 234:.4f}"} and probes == "1"


def test_i23_angel_advance_tab_has_no_level_placeholder(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    tab = patched(assets, ui_items.ANGEL_TAB)
    expr = [p for p in ui_items.PATCHES if p.relpath == ui_items.ANGEL_TAB][0].new
    assert expr in tab and 'g_lan:getTxt("h08001"), g_lan' not in tab
    title = expr.split(', g_lan:getTxt("h30006")}')[0]
    out = run_lua(f"""
for _, t in ipairs({{"Advance Lv.$", "进阶$级"}}) do
    g_lan = {{getTxt = function(_, k) return k == "h08001" and t or k end}}
    local v = {{{title}}}
    io.write(v[1], "|", #v, ";")
end
""")
    assert out == "Advance|1;进阶|1;"


def test_i24_train_nobility_requirement_reads_knight_1_star(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
g_dataManager = {{getWholeTable = function() return {{{{level = 3, name = "Knight", star = 1}}}} end}}
g_lan = {{getTxt = function(_, k, a)
    if k == "m00501" then return "-Star" end
    if k == "m00343" then return (string.gsub("Requires %s", "%%s", a[1])) end
    return k end}}
local Cell = loadfile("{lua_path(assets / ui_items.TRAIN_CELL)}")()
io.write(g_lan:getTxt("m00343", {{Cell.getNobilityByLevel({{}}, 3)}}))
""")
    assert out == "Requires Knight 1-Star"


@pytest.mark.parametrize("text", ["Requires Marquis 3-Star", "Requires Knight 1-Star",
                                  "Requires Grand Duke 10-Star"])
def test_i25_nobility_lock_line_wraps_inside_its_card(text: str) -> None:
    # run 40 train3: card face about 195 wide; the line drew about 290
    fs, lines, widest = fit_case(text, 22, 200, 0)
    assert fs >= 18 and lines <= 3 and widest <= 195


def test_i25_train_lock_lines_land(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    cell = patched(assets, ui_items.TRAIN_CELL)
    assert ("createMMLabel(desc,22, ccp(0,14),cc.size(200, 0),kCCTextAlignmentCenter,true,"
            "ccp(0.5,1))") in cell
    assert "tf1:setScale(loaW > 180 and 180 / loaW or 1) -- LOA private server (I-25)" in cell


def test_i26_angel_advance_cost_row_stays_inside_the_panel(assets: Path) -> None:  # noqa: F811
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
local function label(x)
    local l = {{text = "", x = x}}
    function l:setString(t) self.text = t end
    function l:getString() return self.text end
    function l:getPositionX() return self.x end
    function l:setPositionX(v) self.x = v end
    -- 13 per byte at 26 as the label measures it (the stroke is on top)
    function l:getContentSize() return {{width = #self.text * 13}} end
    return l
end
ROW = {{x = -210, sc = 1}}
function ROW:setScale(k) self.sc = k end
function ROW:setPositionX(v) self.x = v end
local Adv = loadfile("{lua_path(assets / ui_items.ANGEL_ADVANCE)}")()
for _, owned in ipairs({{0, 12345, 1234567890123}}) do
    g_lan = {{getTxt = function(_, k, a) return "(Owned: " .. a[1] .. ")" end}}
    g_roleData = {{getItemNum = function() return owned end}}
    local cost, total = label(250), label(0)
    total.getParent = function() return ROW end
    local o = setmetatable({{advanceInfo = {{advance_stone = 2}}, costLabel = cost, totalLabel = total}},
                           {{__index = Adv}})
    o:updateStoneNumber()
    local w = total.x + #total.text * 15
    io.write(string.format("%.2f %.2f %.4f;", ROW.x, ROW.x + w * ROW.sc, ROW.sc))
end
""")
    rows = [[float(v) for v in c.split()] for c in out.strip(";").split(";")]
    for left, right, k in rows:
        assert left >= -262 - 1e-6 and right <= 262 + 1e-6
    assert rows[0][0] == -210 and rows[0][2] == 1      # a row that fits keeps the stock start
    assert rows[2][2] < 1                               # a very long one is scaled
