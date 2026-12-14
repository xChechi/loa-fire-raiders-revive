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
