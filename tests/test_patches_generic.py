"""Patches of client/patches/ui_generic.py. Add luajit behaviour tests here.

The luajit tests run the patch 12 hook (ENGLISH_TEXT_HOOK) and the G-n hook
blocks on a fake engine: a label is 10 px per character at size 20 (scaled by
size) and its line is as high as its size, with no stroke padding, so the
expected numbers can be worked out by hand.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from client.build_assets import ENGLISH_TEXT_HOOK, apply_patches
from client.patch_type import Patch
from client.patches import ui_generic

STOCK_SCRIPTS = Path(".stock/assets/scripts")
needs_luajit = pytest.mark.skipif(shutil.which("luajit") is None, reason="luajit not installed")


def test_ui_generic_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_generic.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_generic.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_generic.PATCHES]
    assert len(anchors) == len(set(anchors))


FAKE_ENGINE = r"""
DEFAULT_TEXT_FONT = "msyh.ttf"; DEFAULT_TEXT_SIZE = 20
LOA_TEXT_STROKE_PAD = 0
local function size(w, h) return {width = w, height = h} end
CCSize = size
function ccp(x, y) return {x = x, y = y} end
local Node = {}
function Node:setRotation(r) self.rot = r end
function Node:setScale(k) self.scale = k end
function Node:getScaleX() return self.scale or 1 end
function Node:setAnchorPoint(p) self.anchor = p end
function Node:getAnchorPoint() return self.anchor or ccp(0.5, 0.5) end
function Node:setPosition(p) self.x, self.y = p.x, p.y end
function Node:setPositionX(x) self.x = x end
function Node:getPositionX() return self.x or 0 end
local function measure(text, fs)
    local longest, lines = 0, 0
    for line in (text .. "\n"):gmatch("(.-)\n") do
        lines = lines + 1
        if #line > longest then longest = #line end
    end
    if text == "" then lines = 0 end
    return size(longest * fs / 2, lines * fs)
end
CCLabelTTF = setmetatable({}, {__index = Node})
CCLabelTTF.__index = CCLabelTTF
function CCLabelTTF.create(cls, text, font, fs, dims, align)
    return setmetatable({text = text, font = font, fs = fs, dims = dims, align = align}, CCLabelTTF)
end
function CCLabelTTF:getContentSize()
    local d = self.dims
    if d and d.width > 0 then return size(d.width, d.height) end
    return measure(self.text, self.fs)
end
function CCLabelTTF:getDimensions() return self.dims or size(0, 0) end
function CCLabelTTF:setDimensions(d) self.dims = d end
function CCLabelTTF:getFontSize() return self.fs end
function CCLabelTTF:getFontName() return self.font end
function CCLabelTTF:setFontSize(s) self.fs = s end
function CCLabelTTF:setString(t) self.text = t end
function CCLabelTTF:getString() return self.text end
Label = setmetatable({}, {__index = Node})
Label.__index = Label
function Label.create(cls) return setmetatable({fs = 20}, Label) end
function Label:setText(t) self.text = t end
function Label:setFontSize(s) self.fs = s end
function Label:setTextAreaSize(s) self.area = s end
function show(l)
    local d = l.dims or l.area
    io.write(string.format("%s|%s|%s|%s|%s|%s",
        (tostring(l.text):gsub("\n", "/")), tostring(l.fs), tostring(l.rot),
        l.scale and string.format("%.4f", l.scale) or "nil",
        d and string.format("%.1fx%.1f", d.width, d.height) or "nil",
        l.anchor and (l.anchor.x .. "," .. l.anchor.y) or "nil"))
end
"""


def hook_blocks() -> str:
    """Every G-n hook block, in the order they sit in MMGUICreator.lua."""
    return "".join(p.new[: -len(p.old)] for p in ui_generic.PATCHES
                   if p.relpath == ui_generic.GUI_CREATOR)


def run(lua: str) -> str:
    script = FAKE_ENGINE + ENGLISH_TEXT_HOOK + hook_blocks() + lua
    proc = subprocess.run(["luajit", "-"], input=script, capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def run_patch12_only(lua: str) -> str:
    proc = subprocess.run(["luajit", "-"], input=FAKE_ENGINE + ENGLISH_TEXT_HOOK + lua,
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


# G-1: narrow side tabs ---------------------------------------------------


@needs_luajit
def test_g1_angel_tab_turns_and_splits_between_words_only() -> None:
    # AngelTab.lua:84: "Holy Gleam" at 28 in a 33 x 80 tab box. One line is
    # 140 px: k = min(0.86 * 80 / 140, 33 / 28) = 0.491. Two lines, widest
    # "Gleam" 70 px: k = min(0.86 * 80 / 70, 33 / 56) = 0.589, the larger.
    out = run('local l = CCLabelTTF:create("Holy Gleam", "f", 28, CCSize(33, 80), 0)\n'
              "show(l)")
    assert out == "Holy/Gleam|28|90|0.5893|136.8x57.0|nil"


@needs_luajit
def test_g1_drawn_box_is_the_callers_box() -> None:
    out = run('local l = CCLabelTTF:create("Holy Gleam", "f", 28, CCSize(33, 80), 0)\n'
              'io.write(string.format("%.0f %.0f", l.dims.width * l.scale, l.dims.height * l.scale))')
    # (80 + 1) and (33 + 1) scaled: the box drawn is the caller's, turned.
    assert out == "81 34"


@needs_luajit
def test_g1_open_column_tab_gets_the_tab_length() -> None:
    # RoleEquipGetSoulPanel.lua:157: cc.size(30, 0), size 20, centred.
    # Length 110: one line 160 px -> k 0.591; "Mystic" / "Soulstone" 90 px
    # -> k = min(1, 94.6 / 90, 30 / 40) = 0.75.
    out = run('local l = CCLabelTTF:create("Mystic Soulstone", "f", 20, CCSize(30, 0), 1)\n'
              "l:setAnchorPoint(ccp(0.5, 0.5))\n"
              "show(l)")
    assert out == "Mystic/Soulstone|20|90|0.7500|147.7x41.0|0.5,0.5"


@needs_luajit
def test_g1_anchor_refers_to_the_upright_box() -> None:
    out = run('local l = CCLabelTTF:create("Settings", "f", 28, CCSize(40, 200), 0)\n'
              "l:setAnchorPoint(ccp(1, 0.5))\n"
              "show(l)")
    # One word, one line: 112 px, k = min(1, 172 / 112, 40 / 28) = 1.
    assert out == "Settings|28|90|1.0000|201.0x41.0|0.5,1"


@needs_luajit
def test_g1_trailing_space_is_dropped() -> None:
    # f00380 "Awakening " (patch 19 trims it only for RoleUI).
    out = run('local l = CCLabelTTF:create("Awakening ", "f", 24, CCSize(35, 100), 0)\n'
              "io.write(l.text)")
    assert out == "Awakening"


@needs_luajit
def test_g1_set_string_lays_the_new_text_out_in_the_same_box() -> None:
    out = run('local l = CCLabelTTF:create("Equip", "f", 24, CCSize(33, 80), 0)\n'
              'l:setString("Token Exchange")\n'
              "show(l)")
    # "Token" / "Exchange" 96 px: k = min(1, 68.8 / 96, 33 / 48) = 0.6875.
    assert out == "Token/Exchange|24|90|0.6875|117.4x49.0|nil"


@needs_luajit
def test_g1_dropped_box_is_left_alone() -> None:
    # Patch 19 drops the RoleUI tab's box once it is laid out; the text and
    # the scale stay, nothing is refitted.
    out = run('local l = CCLabelTTF:create("Breakthrough", "f", 24, CCSize(33, 96), 0)\n'
              "l:setDimensions(CCSize(0, 0))\n"
              "show(l)")
    # 144 px, k = min(0.86 * 96 / 144, 33 / 24) = 0.573.
    assert out == "Breakthrough|24|90|0.5733|0.0x0.0|nil"


@needs_luajit
@pytest.mark.parametrize("text, fs, w, h", [
    ("Go", 24, 33, 80),              # fits across: patch 12 keeps it upright too
    ("装备", 24, 33, 80),             # Chinese: untouched
    ("Mine 99", 22, 40, 0),          # RobMineSubCell: 40 wide and open, not a tab
    ("x2", 20, 50, 0),               # MMNodeButton1 count, 50 wide and open
    ("Token Exchange", 22, 61, 200), # wider than 60: patch 12's own rule
    ("Breakthrough Guide", 24, 60, 80),  # 80 < 1.5 * 60: not tall enough
    ("Tap here to summon an Angel", 20, 120, 200),
    ("Subject: Arena Daily Points Reward", 22, 400, 56),
    ("", 24, 33, 80),
])
def test_g1_other_labels_are_exactly_what_patch_12_makes(text: str, fs: int, w: int, h: int) -> None:
    lua = (f'local l = CCLabelTTF:create("{text}", "f", {fs}, CCSize({w}, {h}), 0)\n'
           "l:setAnchorPoint(ccp(1, 0.5))\n"
           'l:setString(l.text)\n'
           "show(l)")
    assert run(lua) == run_patch12_only(lua)


@needs_luajit
def test_g1_labels_without_a_box_are_untouched() -> None:
    lua = ('local l = CCLabelTTF:create("Breakthrough", "f", 24)\n'
           'l:setString("Awakening Breakthrough")\n'
           "show(l)")
    assert run(lua) == run_patch12_only(lua) == "Awakening Breakthrough|24|nil|nil|nil|nil"


@needs_luajit
def test_g1_label_widget_tab_turns_once_its_area_is_known() -> None:
    # CardUI.lua:114: createLabel(x15001, 20, pos, cc.size(30, 150)), which
    # calls setText, setFontSize, setTextAreaSize in that order.
    out = run("local l = Label:create()\n"
              'l:setText("Reward Exchange")\n'
              "l:setFontSize(20)\n"
              "l:setTextAreaSize(CCSize(30, 150))\n"
              "l:setAnchorPoint(ccp(0.5, 0.5))\n"
              "show(l)")
    # One line, 150 px: k = min(1, 0.86 * 150 / 150, 30 / 20) = 0.86; two
    # lines ("Reward" / "Exchange", 80 px) would be k = min(1, 129 / 80,
    # 30 / 40) = 0.75, smaller, so the text stays on one line.
    assert out == "Reward Exchange|20|90|0.8600|175.4x35.9|0.5,0.5"


@needs_luajit
def test_g1_label_widget_outside_a_tab_is_what_patch_12_makes() -> None:
    lua = ("local l = Label:create()\n"
           'l:setText("Answering the call of the Princess")\n'
           "l:setFontSize(20)\n"
           "l:setTextAreaSize(CCSize(160, 200))\n"
           "show(l)")
    assert run(lua) == run_patch12_only(lua)


@needs_luajit
def test_g1_label_widget_leaving_a_tab_box_turns_back() -> None:
    out = run("local l = Label:create()\n"
              'l:setText("Reward Exchange")\n'
              "l:setTextAreaSize(CCSize(30, 150))\n"
              "l:setTextAreaSize(CCSize(300, 56))\n"
              "show(l)")
    assert out == "Reward Exchange|20|0|1.0000|300.0x56.0|nil"


# G-2: horizontal tab boxes -----------------------------------------------


@pytest.fixture
def patched(tmp_path: Path) -> Path:
    """Every file ui_generic patches, copied from .stock and patched."""
    root = tmp_path / "assets"
    for rel in {p.relpath for p in ui_generic.PATCHES}:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((STOCK_SCRIPTS / rel[len("scripts/"):]).read_bytes())
    # The core patch list touches MMGUICreator first (patch 12); apply only
    # the generic module here, its anchors do not overlap the core ones.
    import client.build_assets as ba
    saved = ba.ALL_PATCHES
    ba.ALL_PATCHES = ui_generic.PATCHES
    try:
        apply_patches(root, "10.0.2.2", "u", 8112)
    finally:
        ba.ALL_PATCHES = saved
    return root


def _text(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8").replace("\r\n", "\n")


@pytest.mark.parametrize("rel, x, w", [
    ("scripts/app/game/view/ui/friendsChatUI/FriendsChatTabs.lua", "-180 + 30", 150),
    # the peak tabs: no wider than the tab's face, same centre (run 41 N41-04)
    ("scripts/app/game/view/ui/crossServerPVP/CSPVPBaseStagePanel.lua", "-205 + 20 + 10", 130),
])
def test_g2_tab_titles_get_a_one_line_box_with_the_same_top(patched: Path, rel: str, x: str,
                                                            w: int) -> None:
    text = _text(patched, rel)
    assert "CCSize(150, 100)" not in text
    # bottom-left anchored: the top edge stays at -56 + 100 = 44
    assert f"ccp({x},-56 + 58), CCSize({w}, 42)" in text


@needs_luajit
def test_g2_one_line_box_shrinks_the_title_onto_one_line() -> None:
    out = run('local l = CCLabelTTF:create("Last Season Recap", "f", 28, CCSize(150, 42), 0)\n'
              "show(l)")
    # 42 < 1.8 * 28: one line, 238 px onto 129 -> floor(28 * 129 / 238) = 15
    assert out == "Last Season Recap|15|nil|nil|150.0x42.0|nil"


# G-3: a box given after the text -----------------------------------------


@needs_luajit
def test_g3_box_set_after_the_text_wraps_between_words() -> None:
    # AngelShengHui.lua:414-417: h30053 created at 20 without a box, then
    # setDimensions(cc.size(145, 0)). Limit 124.7, a space is 10 px.
    out = run('local l = CCLabelTTF:create("Note: Inactive auras receive no bonus", "f", 20)\n'
              "l:setDimensions(CCSize(145, 0))\n"
              "show(l)")
    assert out == "Note:/Inactive/auras/receive no/bonus|20|nil|nil|145.0x0.0|nil"


@needs_luajit
def test_g3_engine_alone_would_have_kept_one_line() -> None:
    # Without G-3 the text reaches the engine unwrapped, which breaks it
    # after any character.
    out = run_patch12_only('local l = CCLabelTTF:create("Note: Inactive auras receive no bonus", "f", 20)\n'
                           "l:setDimensions(CCSize(145, 0))\n"
                           "io.write(l.text)")
    assert out == "Note: Inactive auras receive no bonus"


@needs_luajit
def test_g3_word_wider_than_the_late_box_shrinks_the_font() -> None:
    out = run('local l = CCLabelTTF:create("Breakthrough", "f", 24)\n'
              "l:setDimensions(CCSize(100, 0))\n"
              "show(l)")
    # 144 px onto 86 -> floor(24 * 86 / 144) = 14, as patch 12 does at create
    assert out == "Breakthrough|14|nil|nil|100.0x0.0|nil"


@needs_luajit
@pytest.mark.parametrize("lua", [
    # LevelDes (patch 15): fitted to a 500 x 110 box, then drawn in 500 x 140;
    # a label that already had a box is not refitted.
    'local l = CCLabelTTF:create("aaaa bbbb cccc", "f", 20, CCSize(100, 200), 0)\n'
    "l:setDimensions(CCSize(500, 200))\nshow(l)",
    # patch 19 and HappyLandingLayer drop a box: nothing to fit
    'local l = CCLabelTTF:create("Breakthrough Guide", "f", 24)\n'
    "l:setDimensions(CCSize(0, 0))\nshow(l)",
    # Chinese is left to the engine
    'local l = CCLabelTTF:create("未开启的光环不受影响", "f", 20)\n'
    "l:setDimensions(CCSize(145, 0))\nshow(l)",
    # StoryManager, TipProp party branch: box first, text after
    'local l = CCLabelTTF:create("", "f", 30)\n'
    "l:setDimensions(CCSize(300, 150))\n"
    'l:setString("The princess looks at the long road ahead of her heroes")\nshow(l)',
    # a short text that fits the late box is set as it was
    'local l = CCLabelTTF:create("Gold BOSS", "f", 22)\n'
    "l:setDimensions(CCSize(200, 0))\nio.write(l.text)",
])
def test_g3_leaves_everything_else_as_patch_12_makes_it(lua: str) -> None:
    assert run(lua) == run_patch12_only(lua)


# G-4 / G-5: "Owned N pcs" rows --------------------------------------------

OWNED_ROW = r"""
local function lbl(text, fs, x, y, anchor)
    local l = CCLabelTTF:create(text, "f", fs)
    l:setPosition(ccp(x, y))
    if anchor then l:setAnchorPoint(anchor) end
    return l
end
function row(o, c, p)
    io.write(string.format("%g %g %g|", o.x, c.x, p.x))
end
"""


@needs_luajit
def test_g4_count_and_pcs_follow_the_owned_label() -> None:
    # BagSellPanel.lua:74-92: "Owned" left-anchored at 158 (24: 60 px), the
    # count at a fixed 218 and "pcs" after a count measured before the text.
    out = run(OWNED_ROW +
              'local o = lbl("Owned", 24, 158, 371, ccp(0, 0.5))\n'
              'local c = lbl("50", 24, 218, 371, ccp(0, 0.5))\n'
              'local p = lbl("pcs", 24, 230, 371, ccp(0, 0.5))\n'
              "LOA_ownedRow(o, c, p)\n"
              "row(o, c, p)\n"
              # the panel later sets a longer count, then puts pcs back at its fixed x
              'c:setString("1234")\n'
              "p:setPosition(ccp(213 + 12, 371))\n"
              "row(o, c, p)\n"
              "io.write(p.y)")
    # 158 + 60 + 8 = 226; 226 + 24 + 8 = 258; with 1234: 226 + 48 + 8 = 282
    assert out == "158 226 258|158 226 282|371"


@needs_luajit
def test_g4_keeps_each_labels_own_anchor() -> None:
    # RoleUITakeEquipPanel.lua:79-96: "Owned" centred on 192 (26: 65 px, so
    # it ends at 224.5), the count left-anchored, "pcs" centred.
    out = run(OWNED_ROW +
              'local o = lbl("Owned", 26, 192, 548)\n'
              'local c = lbl("0", 26, 227, 548, ccp(0, 0.5))\n'
              'local p = lbl("pcs", 26, 240, 548)\n'
              "LOA_ownedRow(o, c, p)\n"
              "row(o, c, p)")
    # count from 224.5 + 8 = 232.5 (13 px); pcs left at 253.5, centre 253.5 + 19.5
    assert out == "192 232.5 273|"


@needs_luajit
def test_g4_empty_count_leaves_one_gap() -> None:
    out = run(OWNED_ROW +
              'local o = lbl("Owned", 24, 158, 0, ccp(0, 0.5))\n'
              'local c = lbl("", 24, 218, 0, ccp(0, 0.5))\n'
              'local p = lbl("pcs", 24, 230, 0, ccp(0, 0.5))\n'
              "LOA_ownedRow(o, c, p)\n"
              "row(o, c, p)")
    assert out == "158 226 226|"


@needs_luajit
def test_g4_chinese_row_is_left_where_the_panel_put_it() -> None:
    out = run(OWNED_ROW +
              'local o = lbl("拥有", 24, 158, 0, ccp(0, 0.5))\n'
              'local c = lbl("5", 24, 218, 0, ccp(0, 0.5))\n'
              'local p = lbl("件", 24, 230, 0, ccp(0, 0.5))\n'
              "LOA_ownedRow(o, c, p)\n"
              'c:setString("50")\n'
              "row(o, c, p)")
    assert out == "158 218 230|"


OWNED_PANELS = {
    "bag/BagLeftPanel.lua": "self.stc1",
    "bag/BagSellPanel.lua": "stc1",
    "bag/BagResolvePanel.lua": "stc1",
    "bag/BagUsePanel.lua": "stc1",
    "gemstone/GemstoneResolvePanel.lua": "stc1",
    "normalShop/ShopBuyPanel.lua": "stc1",
    "discountShopUI/DiscountItemInfo.lua": "stc1",
    "roleUI/roleLeft/roleEquip/RoleUITakeEquipPanel.lua": "self.stc1",
    "roleUI/roleLeft/roleEquip/RoleGetSoulLevPathPanel.lua": "stc1",
    "roleUI/roleLeft/roleEquip/RoleEquipGetEquipPanel.lua": "stc1",
    "roleUI/equipListLeft/roleEquipCombine/RoleEquipGetEquipPanel.lua": "stc1",
}


@pytest.mark.parametrize("rel, owned", sorted(OWNED_PANELS.items()))
def test_g5_every_owned_row_panel_lays_its_row_out(patched: Path, rel: str, owned: str) -> None:
    text = _text(patched, "scripts/app/game/view/ui/" + rel)
    call = f"LOA_ownedRow({owned}, self.hadTfd, self.stc2)"
    assert text.count(call) == 1
    # after all three labels exist and have their anchors
    at = text.index(call)
    for name in (owned, "self.hadTfd", "self.stc2"):
        assert text.rindex(f"{name} = g_cocoGUI_creator:createMMLabel", 0, at) >= 0
    assert text.rindex("self.hadTfd:setAnchorPoint", 0, at) >= 0


def test_g5_bag_anchor_matches_the_english_overlay_too() -> None:
    # BagLeftPanel.lua ships in the English overlay (localise.scripts); the
    # patches apply on top of it. data/ is gitignored, so this skips in a
    # worktree and runs in the main tree.
    rel = "scripts/app/game/view/ui/bag/BagLeftPanel.lua"
    en = Path("data/en/assets") / rel
    if not en.is_file():
        pytest.skip("data/en overlay absent")
    text = en.read_bytes().decode("utf-8").replace("\r\n", "\n")
    for p in ui_generic.PATCHES:
        if p.relpath == rel:
            assert text.count(p.old) == 1


# every patched file still compiles --------------------------------------


@needs_luajit
def test_every_patched_file_compiles(patched: Path) -> None:
    for rel in sorted({p.relpath for p in ui_generic.PATCHES}):
        proc = subprocess.run(["luajit", "-bl", str(patched / rel)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        assert proc.returncode == 0, (rel, proc.stderr)


# G-6 .. G-23: per-screen fixes of the final wave (run 38a/38b rows) -------


def test_every_generic_anchor_matches_the_english_overlay_too() -> None:
    # Files that ship in the English overlay (localise.scripts) are patched
    # on top of the overlay copy; data/ is gitignored, so this skips where
    # the overlay is absent.
    overlay = Path("data/en/assets")
    if not overlay.is_dir():
        pytest.skip("data/en overlay absent")
    for p in ui_generic.PATCHES:
        en = overlay / p.relpath
        if en.is_file():
            text = en.read_bytes().decode("utf-8").replace("\r\n", "\n")
            assert text.count(p.old) == 1, p.relpath


UI_DIR = "scripts/app/game/view/ui/"


@pytest.mark.parametrize("rel, needle", [
    # G-6: the titles sit on their columns after creation and every tab change
    ("top/TopRight.lua", "\tself:loaLayoutTitles();\n"),
    ("top/TopRight.lua", "local cols, room = {0, 137, 300, 462}, {140, 140, 150, 160}"),
    # G-7, G-8: the task text ends at x 650; the reward icons follow "Rewards:"
    ("newtask/TaskBaseCell.lua",
     "self.taskDesc:setDimensions(CCSize(math.max(120, 650 - self.taskDesc:getPositionX()), 58));"),
    ("newtask/TaskBaseCell.lua", "self.rewardRender:setPosition(ccp(math.max(80, "),
    # G-9, G-10, G-11: side tabs centred on their tabs; the tip in the list's width
    ("newtask/NewTaskUI.lua", "28, ccp(-43, -52), CCSize(35, 90), ui.TEXT_ALIGN_CENTER);"),
    ("SignUI2.lua", "24, ccp(-24, -99), CCSize(50, 140), ui.TEXT_ALIGN_CENTER);"),
    ("SignUI2.lua", "CCSize(self.signBg:getContentSize().width-10, 36), ui.TEXT_ALIGN_CENTER)"),
    # G-12: the price row is centred on the panel and scaled to its inside
    ("VIPGiftUI.lua", "local r, L, R = self.loaRow, -550, 30"),
    # G-13, G-14: long log lines and the privilege-card lines are scaled
    ("assistant/GoldTryDataCell.lua", "if loaW and loaW > 515 then node:setScale(515 / loaW) end"),
    ("wonderfulactivity2/WonderActInfoPanel.lua", "if w > 780 then t:setScale(780 / w) end"),
    # G-15: a chest without a box is hidden
    ("luckTurntable/LuckyBoxPanel.lua", "self.btnAry[i]:setVisible(data.boxes[i] ~= nil)"),
    # G-16 .. G-19: boxes for the profile screens' texts
    ("myGroupInfo/GroupInfoSettingRender.lua", "ccp(0, 33), CCSize(165, 62), nil, nil, ccp(0, 0.5));"),
    ("myGroupInfo/ExchangePanel.lua", "CCSizeMake(320, 32)"),
    ("myGroupInfo/GroupInfoHeadRenderPanel.lua", "    bigBg:addChild(title, 1);\n"),
    ("myGroupInfo/GroupInfoHeadRenderPanel.lua", "local loaK = math.min(1, 740 / math.max(loaTotal, 1))"),
    ("myGroupInfo/ChangeNamePanel.lua", "CCSizeMake(255, 90)"),
    # G-21, G-22
    ("sociaty/SociatyBanneretUI.lua", "self.nextName:setAnchorPoint(ccp(0.75, 0.5))"),
    ("friendsChatUI/FriendsChatPanel.lua", "tempSize.width =  tempSize.width * loaK + 40"),
])
def test_final_wave_screen_fixes_are_in_place(patched: Path, rel: str, needle: str) -> None:
    # the titles are laid out at creation and on every tab change; two log lines are scaled
    twice = {"\tself:loaLayoutTitles();\n", "if loaW and loaW > 515 then node:setScale(515 / loaW) end"}
    assert _text(patched, UI_DIR + rel).count(needle) == (2 if needle in twice else 1)


def test_g20_guide_speaker_name_size_follows_its_width(patched: Path) -> None:
    text = _text(patched, "scripts/app/game/manager/guide/NewGuideTalkPanel.lua")
    at = text.index("\tself.tf_name:setText(name);\n")
    fit = "self.tf_name:setFontSize(w > 118 and math.max(16, math.floor(32 * 118 / w)) or 32)"
    assert text.index(fit) > at


def test_g23_merchant_sign_leaves_the_activity_rows(patched: Path) -> None:
    text = _text(patched, "scripts/app/game/view/scenes/mainScene/GameSceneOtherPanel.lua")
    assert "ccp(725, 565)" not in text
    assert 'ccp(940, 320), "SECREATE_CLICK")' in text


@needs_luajit
def test_g12_price_row_fits_the_panel() -> None:
    # the update branch of G-12 on stand-ins measured on run 39 `vipweekly16`
    # (this parent's x 0 is at 898 of the 1280 frame): "Now:" 71 wide ending
    # at -430, its icon, the new price from -383, "Original Price:" 187 wide
    # ending at -160, its icon, the old price 112 wide, the strike line 214.
    # VIP 16 (new price 121 wide) makes a 602 row: scaled to the 580 inside.
    # VIP 12 (new price 75 wide) is 556: centred at scale 1.
    (patch,) = [p for p in ui_generic.PATCHES
                if p.relpath.endswith("VIPGiftUI.lua") and "priceDes" in p.old]
    body = patch.new.replace('\t\tself.oldPrice:setText("X"..priceDes)\n', "")
    lua = r"""
local function node(x, w) return {x = x, w = w, s = 1,
    getPositionX = function(n) return n.x end, setPositionX = function(n, v) n.x = v end,
    getScaleX = function(n) return n.s end, setScale = function(n, v) n.s = v; n.sx = v end,
    setScaleX = function(n, v) n.sx = v end,
    getContentSize = function(n) return {width = n.w} end} end
local function run(newW)
    local nodes = {node(-430, 71), node(-407, 47), node(-383, newW), node(-160, 187),
                   node(-136, 47), node(-112, 112), node(-130, 214)}
    local self = {loaRow = {nodes = nodes, xs = {}, sc = {}}}
    for i, n in ipairs(nodes) do self.loaRow.xs[i] = n.x; self.loaRow.sc[i] = 1 end
""" + body + r"""
    local left = nodes[1].x - nodes[1].w * nodes[1].s
    local right = nodes[6].x + nodes[6].w * nodes[6].s
    local line = nodes[7]
    local over = string.format("%.1f,%.1f", (line.x - line.w * line.sx / 2) - nodes[6].x,
        (line.x + line.w * line.sx / 2) - right)
    local gap = (nodes[4].x - nodes[4].w * nodes[4].s) - (nodes[3].x + nodes[3].w * nodes[3].s)
    return string.format("%.0f,%.0f,%.3f,%.1f", left, right, nodes[1].s, gap) .. "," .. over
end
io.write(run(121), " ", run(75))
"""
    proc = subprocess.run(["luajit", "-"], input=lua, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    # run 40 N40-11: the strike line covers the old price number only, 4 past each end
    assert proc.stdout == "-550,30,0.963,15.4,-3.9,3.9 -538,18,1.000,16.0,-4.0,4.0"


# G-24: "Cannot be sold" keeps a right margin inside every item tip (T-169) --


def test_g24_tip_drop_not_sell_label_ends_12_inside_the_tip(patched: Path) -> None:
    text = _text(patched, "scripts/app/game/framework/tips/TipDrop.lua")
    fix = ("        self:addChild(notSellLabel)\n"
           "        notSellLabel:setAnchorPoint(ccp(1, 0.5)); notSellLabel:setPositionX(440 - 12)\n")
    assert text.count(fix) == 1
    # before the soul-stone branch that sets other texts into the same label
    assert text.index(fix) < text.index('notSellLabel:setString("(" .. myHadNum')


def test_g24_tip_prop_not_sell_label_never_passes_the_tip_edge(patched: Path) -> None:
    text = _text(patched, "scripts/app/game/framework/tips/TipProp.lua")
    assert ("local w = notSellLabel:getContentSize().width; "
            "if spx1 + w / 2 > 500 - 12 then notSellLabel:setPositionX(500 - 12 - w / 2) end") in text


# Round 2 (run 39) ----------------------------------------------------------


@pytest.mark.parametrize("rel, needle", [
    # G-15 (N39-09): the column art loses one 69-high bubble per missing box
    ("luckTurntable/LuckyBoxPanel.lua", "\tself.loaBoxBg = boxBg2 -- LOA private server (G-15)\n"),
    ("luckTurntable/LuckyBoxPanel.lua",
     "local cut = 69 * (#self.btnAry - math.min(#data.boxes, #self.btnAry))"),
    ("luckTurntable/LuckyBoxPanel.lua", "self.loaBoxBg:setPositionY(300 - cut / 2)"),
    # G-25 (N39-08): the bag's effect text fits the 122-high scroll panel
    ("bag/BagLeftPanel.lua", "createMMLabel(itemVo.description1, 24, ccp(0,0), cc.size(310, 118),"),
    # G-27 (N39-12): the store sign's name box is 176 wide
    ("allStore/StoreTabRender.lua",
     "self.titleTxt:setDimensions(CCSize(176, 40)); self.titleTxt:setString(self.data.name)"),
])
def test_round2_screen_fixes_are_in_place(patched: Path, rel: str, needle: str) -> None:
    assert _text(patched, UI_DIR + rel).count(needle) == 1


def test_g26_guide_talk_panel_is_drawn_30_higher(patched: Path) -> None:
    text = _text(patched, "scripts/app/game/manager/guide/NewGuideTalkPanel.lua")
    head = "function NewGuideTalkPanel:show(talk,name,tx,ty,face_img,isFanzhuan)\n"
    assert head + "\tty = (tonumber(ty) or 0) + 30 -- LOA private server (G-26)\n" in text


@needs_luajit
@pytest.mark.parametrize("rel", ["mystery/MysteryItem.lua", "legendsUI/LegendsItem.lua"])
def test_g28_mystic_shop_names_are_scaled_to_184_drawn(rel: str) -> None:
    # run 39 `mystic-shop`: "Flamespirit Spell Ring" drew 267 wide (about
    # 223 of label plus 2 per glyph of outline, 22 glyphs); a short name stays
    (patch,) = [p for p in ui_generic.PATCHES if p.relpath == UI_DIR + rel]
    body = patch.new.replace(patch.old, "")
    lua = r"""
local function run(name, w)
    local self = {nameTfd = {s = name,
        getContentSize = function(n) return {width = w} end,
        getString = function(n) return n.s end,
        setScale = function(n, k) n.k = k end}}
""" + body + r"""
    return string.format("%.3f", self.nameTfd.k)
end
io.write(run("Flamespirit Spell Ring", 223), " ", run("Doom Bell", 100))
"""
    proc = subprocess.run(["luajit", "-"], input=lua, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "0.689 1.000"


@needs_luajit
def test_g29_power_reads_in_thousands() -> None:
    # run 39 `rank-player`: 112,700 read "11.3 10K"
    (patch,) = [p for p in ui_generic.PATCHES if p.relpath.endswith("top/TopRightRow.lua")
                and "b00088" in p.old]
    lua = ("local out = {}\nfor _, v in ipairs({112700, 50000, 1234567}) do\n"
           "local gdata = {score = v}\n" + patch.new + "out[#out + 1] = gdata.score\nend\n"
           'io.write(table.concat(out, " "))')
    proc = subprocess.run(["luajit", "-"], input=lua, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "112.7K 50K 1234.6K"


def test_g29_every_ten_thousand_unit_place_is_patched(patched: Path) -> None:
    for rel in ("top/TopRightRow.lua", "angelPeng/AngelPengInfoPanel.lua", "guildGve/GVERankUI.lua",
                "guildGve/rank/GveRankRightRow.lua", "wonderfulactivity2/CardRewardRender.lua",
                "wonderfulactivity2/WonderfulActRewardRender.lua",
                "wonderfulactivity3/WonderfulActRewardRender.lua"):
        text = _text(patched, UI_DIR + rel)
        assert 'g_lan:getTxt("c00184")' not in text.replace('--c00184', ''), rel
        assert 'getTxt("b00088")' not in text, rel
    tools = _text(patched, "scripts/app/game/utils/MMTools.lua")
    assert 'return (string.format("%.1fK", num / 1000):gsub("%.0K$", "K"));' in tools


def test_g30_profile_title_has_a_space_before_the_star_count(patched: Path) -> None:
    text = _text(patched, UI_DIR + "MyGroupInfoUI.lua")
    assert 'local str = temp.name .. " " .. temp.star .. g_lan:getTxt("m00501");' in text


# Round 3 (run 40) ----------------------------------------------------------


@pytest.mark.parametrize("rel, needle", [
    # G-31 (N40-03): the unlock dialog's four centred lines inside the panel
    ("mystery/PurchasePanel.lua", "        box(txt1, 288)\n"),
    ("mystery/PurchasePanel.lua", "        box(txt3, 136)\n"),
    ("mystery/PurchasePanel.lua", "t:setDimensions(CCSize(390, 72))"),
    # G-32 (N40-08): the profile title fits the room right of its icon
    ("MyGroupInfoUI.lua", "nobilityName:setScale(loaW > 168 and 168 / loaW or 1)"),
    # G-33 (N40-12): the gold amount starts past the coin
    ("DigUI.lua", "self.goldNum:setTextHorizontalAlignment(kCCTextAlignmentLeft)"),
])
def test_round3_screen_fixes_are_in_place(patched: Path, rel: str, needle: str) -> None:
    assert _text(patched, UI_DIR + rel).count(needle) == 1


def test_g31_dialog_lines_are_laid_out_after_the_stock_ones(patched: Path) -> None:
    text = _text(patched, UI_DIR + "mystery/PurchasePanel.lua")
    at = text.index("-- LOA private server (G-31)")
    for name in ("txt1", "vipTxt", "txt2", "costIcon", "costNum", "txt3"):
        assert text.rindex(f"local {name}", 0, at) >= 0
    # Chinese keeps the stock layout
    assert 'if not g_lan:getTxt("f00044"):find("[\\227-\\233]") then' in text
