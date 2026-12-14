"""Patches of client/patches/ui_heroes.py. Add luajit behaviour tests here."""

from pathlib import Path

import pytest

from client.build_assets import apply_patches
from client.patch_type import Patch
from client.patches import ui_heroes
from tests.test_build_assets import TOUCHED, lua_path, run_lua

STOCK = Path(".stock/assets")


def test_ui_heroes_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_heroes.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_heroes.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_heroes.PATCHES]
    assert len(anchors) == len(set(anchors))


@pytest.mark.parametrize("patch", ui_heroes.PATCHES, ids=lambda p: p.relpath.rsplit("/", 1)[-1])
def test_every_hero_anchor_occurs_exactly_once_in_the_stock_file(patch: Patch) -> None:
    text = (STOCK / patch.relpath).read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert text.count(patch.old) == 1, patch.old[:80]


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    """Every file any patch touches, patched the way the build patches them."""
    root = tmp_path / "assets"
    for rel in TOUCHED:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((STOCK / rel).read_bytes())
    apply_patches(root, server_ip="10.0.2.2", username="stefan", port=8112)
    return root


def patched(assets: Path, rel: str) -> str:
    raw = (assets / rel).read_bytes()
    stock = (STOCK / rel).read_bytes()
    # each file keeps the line ending it arrived with
    assert (b"\r\n" in raw) == (b"\r\n" in stock)
    return raw.decode("utf-8").replace("\r\n", "\n")


def test_every_hero_patch_lands_in_its_file(assets: Path) -> None:
    for p in ui_heroes.PATCHES:
        assert p.new in patched(assets, p.relpath), p.relpath + " :: " + p.new[:60]


# A measuring label for the fake engine: 10 units per byte at size 20 (the
# full-width colon is 3 bytes, so 30), 1.3 x size per line.
LABEL = r"""
LBL = {}
LBL.__index = LBL
function newLabel(text, size)
    return setmetatable({text = text or "", size = size or 20, x = 0, y = 0, sc = 1,
                         ax = 0.5, ay = 0.5, visible = true}, LBL)
end
function LBL:getContentSize()
    return {width = #tostring(self.text) * self.size / 2, height = self.size * 1.3}
end
function LBL:setString(t) self.text = tostring(t) end
function LBL:getString() return self.text end
function LBL:setPosition(p, y)
    if type(p) == "table" then self.x, self.y = p.x, p.y else self.x, self.y = p, y end
end
function LBL:setPositionX(x) self.x = x end
function LBL:getPositionX() return self.x end
function LBL:getPositionY() return self.y end
function LBL:getPosition() return self.x, self.y end
function LBL:setScale(s) self.sc = s end
function LBL:setAnchorPoint(p) self.ax, self.ay = p.x, p.y end
function LBL:isVisible() return self.visible end
LBL.setColor, LBL.addChild, LBL.setZOrder = noop, noop, noop
-- left and right edge of a label as drawn
function edges(l)
    local w = l:getContentSize().width * l.sc
    return l.x - l.ax * w, l.x + (1 - l.ax) * w
end
g_colorManager = setmetatable({}, {__index = function() return 0 end})
g_require_type, g_require_components = "type.", "components."
"""


def test_h3_attribute_values_clear_an_ascii_colon(assets: Path) -> None:
    out = run_lua(LABEL + f"""
local R = loadfile("{lua_path(assets / ui_heroes.ATTR_ROW)}")()
local function row(name)
    local o = {{nameTfd = newLabel(), attrTfd1 = newLabel(), attrTfd2 = newLabel()}}
    R.setData(o, name, 5, 100)
    io.write(o.attrTfd1.x, " ")
end
row("HP:")             -- English, 30 wide: value 6 after the colon
row("\\231\\148\\159\\229\\145\\189\\239\\188\\154")  -- 生命： (9 bytes, 90): stock -10
""")
    assert out == "36 80 "


def test_h9_breakthrough_resource_row_does_not_overlap(assets: Path) -> None:
    out = run_lua(LABEL + f"""
g_load_ui = ""
g_lan = {{getTxt = function(_, k)
    return ({{h12003 = "Breakthrough Stone ", h12004 = "Breakthrough Cost: "}})[k] or k
end}}
local function node()
    local n = newLabel("", 20)
    n.addWidget, n.registerBtnClickEventWithSound, n.setZOrder = noop, noop, noop
    return n
end
g_class.MMCCSNormalLayer = {{new = node}}
BTN, LABELS = nil, {{}}
g_cocoGUI_creator = {{
    createMMLabel = function(_, t, s) local l = newLabel(t, s); LABELS[#LABELS + 1] = l; return l end,
    createSprite = function() local s = newLabel("", 20); s.getContentSize = function()
        return {{width = 30, height = 30}} end; return s end,
    createButton = function() BTN = newLabel("", 20); BTN.getContentSize = function()
        return {{width = 47, height = 47}} end; return BTN end,
}}
local P = loadfile("{lua_path(assets / ui_heroes.BREAK)}")()
local o = setmetatable({{}}, {{__index = P}})
P.createResPanel(o, node())
o.stoneNumLabel:setString("999")
o.costLabel:setString("X 105")
-- left to right: "Breakthrough Stone :", "999", + button, "Breakthrough Cost: ", "X 105"
for _, l in ipairs({{LABELS[1], o.stoneNumLabel}}) do
    local a, b = edges(l); io.write(a, " ", b, " ")
end
io.write(BTN.x - 23.5, " ", BTN.x + 23.5, " ")
for _, l in ipairs({{LABELS[3], o.costLabel}}) do
    local a, b = edges(l); io.write(a, " ", b, " ")
end
""")
    xs = [float(v) for v in out.split()]
    assert xs[0] >= -280
    # every part ends before the next starts: no "S0one", nothing under the +
    assert all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)), xs
    assert xs[-1] <= 280               # the row ends inside the panel, before the tabs


def test_h12_guide_sentence_scales_to_the_dialog(assets: Path) -> None:
    text = patched(assets, ui_heroes.BREAK_GUIDE)
    assert "  local tempNode, loaW = g_gameUI_Tools:createContentNode(msgTab);\n" in text
    assert "if loaW and loaW > 740 then tempNode:setScale(740 / loaW) end" in text
    # createContentNode returns the width it laid out
    tools = (STOCK / "scripts/app/game/utils/MMGameUITools.lua").read_text(encoding="utf-8")
    assert "    return node,w;\n" in tools
