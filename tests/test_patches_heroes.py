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


def test_h21_item_listener_waits_for_the_panel_item(assets: Path) -> None:
    out = run_lua(LABEL + f"""
g_class.MMEvent = {{INFO_CHANGE_NTF_ITEM = "item"}}
local listener
uf_eventManager = {{addEventListener = function(_, ev, f) listener = f end}}
g_roleData = {{getItemNum = function(_, entry) return entry == 7 and 3 or nil end}}
local P = loadfile("{lua_path(assets / ui_heroes.GET_EQUIP)}")()
local o = setmetatable({{hadTfd = newLabel(), stc2 = newLabel()}}, {{__index = P}})
P.initListener(o)
-- the tutorial: an item notification before updatePanelData set itemVo
listener(o, nil, {{}})
io.write("[", o.hadTfd.text, "] ")
o.itemVo = {{entry = 7}}
listener(o, nil, {{}})
io.write("[", o.hadTfd.text, "]")
""")
    assert out == "[] [3]"


def test_h15_rebirth_line_is_one_centred_row_inside_the_dialog(assets: Path) -> None:
    out = run_lua(LABEL + f"""
local P = loadfile("{lua_path(assets / ui_heroes.REBIRTH)}")()
local function line(a, b, c)
    local o = setmetatable({{}}, {{__index = P}})
    o.loaRebirthLine = {{newLabel(a, 24), newLabel(b, 24), newLabel(c, 24)}}
    o:loaFitRebirthLine()
    local l = o.loaRebirthLine
    local left = edges(l[1])
    local _, right = edges(l[3])
    local gaps = true
    for i = 1, 2 do
        local _, r = edges(l[i]); local nl = edges(l[i + 1])
        gaps = gaps and nl > r
    end
    io.write(string.format("%.0f %.0f %s %s %.3f; ", left, right, tostring(gaps),
             tostring(l[1].y == 245), l[1].sc))
end
-- "After Rebirth" + "Hero will be reset to Lv.68." + "Reincarnate?" (12 x 1-28-12 bytes)
line("After Rebirth", "Hero will be reset to Lv.68.", "Reincarnate?")
line("A", "B", "C")
-- nothing to lay out before init built the line
setmetatable({{}}, {{__index = P}}):loaFitRebirthLine()
""")
    # 53 bytes x 12 + 12 of gaps = 648 > 590: scaled into 19..609 of the
    # 628-wide dialog; a short line keeps its size, centred on x 314
    assert out == "19 609 true true 0.910; 290 338 true true 1.000; "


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


def test_h18_both_soulstone_panels_keep_their_lines_inside_the_background(assets: Path) -> None:
    for rel, key in ((ui_heroes.SOUL_TIP, "f00411"), (ui_heroes.BEST_SOUL, "f00410")):
        text = patched(assets, rel)
        assert (f'createMMLabel(g_lan:getTxt("{key}"), 22, '
                "ccp(165-15,self.soulNumTfd:getPositionY()-38), cc.size(225, 56));") in text
        assert text.count("self.nameTfd:setScale(w > 255 and 255 / w or 1)") == 2


def test_h12_guide_sentence_scales_to_the_dialog(assets: Path) -> None:
    text = patched(assets, ui_heroes.BREAK_GUIDE)
    assert "  local tempNode, loaW = g_gameUI_Tools:createContentNode(msgTab);\n" in text
    assert "if loaW and loaW > 740 then tempNode:setScale(740 / loaW) end" in text
    # createContentNode returns the width it laid out
    tools = (STOCK / "scripts/app/game/utils/MMGameUITools.lua").read_text(encoding="utf-8")
    assert "    return node,w;\n" in tools


def test_h20_unlock_status_clears_the_chapter_line(assets: Path) -> None:
    out = run_lua(LABEL + f"""
g_load_assets = ""
g_lan = {{getTxt = function(_, k)
    return ({{d00193 = "Unlocks after clearing", d00191 = "Tap to enter"}})[k] or k
end}}
g_roleData = {{player = {{level = 80}}}}
g_levelManager = {{getLevelStatus = function() return 3, nil end}}
g_class.MMWidget = nil
LOADED["MMNumPerNumLabel"] = {{new = function() return newLabel("", 22) end}}
local function container()
    local n = newLabel("", 20)
    n.removeAllChildren, n.removeAllNodes, n.addNode = noop, noop, noop
    return n
end
STATUS = nil
g_cocoGUI_creator = {{createMMLabel = function(_, t, s, pos)
    local l = newLabel(t, s); if pos then l:setPosition(pos) end; STATUS = l; return l end}}
local R = loadfile("{lua_path(assets / ui_heroes.PATH_ROW)}")()
local function row(stageY)
    local o = setmetatable({{otherSp = container()}}, {{__index = R}})
    o.loaStageTfd = newLabel("Chapter 12", 22)
    o.loaStageTfd:setAnchorPoint({{x = 1, y = 0}})
    o.loaStageTfd:setPosition(155, stageY)
    R.init(o, {{stageVo = {{entry = 1, unlock_level = 1, maxcount = 0}}}}, 1)
    local statusLeft, statusRight = edges(STATUS)
    local chapterLeft, chapterRight = edges(o.loaStageTfd)
    io.write(string.format("%.2f %.2f %.2f %.2f %.4f %s; ", statusLeft, statusRight, chapterLeft,
        chapterRight, STATUS.sc, STATUS.text))
end
row(-35)   -- chapter on the status line (type 2)
row(4)     -- chapter on the name line: stock centring kept
""")
    first, second = out.split("; ")[:2]
    s_left, s_right, c_left, c_right, k = (float(v) for v in first.split()[:5])
    # clear of the chapter picture (x -157 to -31), one scale for both texts,
    # an 8 gap (scaled) between them, the line ending at 155
    assert s_left == -25 and c_right == 155
    assert s_right + 8 * k <= c_left + 1e-6
    # drawn widths (stroke counted) plus the gap fill exactly 180
    assert abs(k - 180 / (22 * 11 + 44 + 8 + 10 * 11 + 20)) < 1e-4
    assert second.split()[1] == "142.00"  # centred at 21, 242 wide: stock place


def test_h26_one_rebirth_is_singular(assets: Path) -> None:
    expr = ui_heroes._rebirths("n")
    out = run_lua(f"""
local function say(word)
    g_lan = {{getTxt = function(_, k) return k == "h07008" and word or k end}}
    for _, n in ipairs({{0, 1, "1", 2, 11}}) do io.write(n, {expr}, "|") end
end
say(" Rebirths")
say("转")  -- the stock Chinese has no plural to drop
""")
    assert out == ("0 Rebirths|1 Rebirth|1 Rebirth|2 Rebirths|11 Rebirths|"
                   "0转|1转|1转|2转|11转|")
    # all four places that write the count use it
    for rel, count in ((ui_heroes.ROLE_INFO, "rebirthLv"),
                       (ui_heroes.REBIRTH, "self.curRebirthLv + 1"),
                       (ui_heroes.TRAIN_CELL, "self.transmigrate_level")):
        text = patched(assets, rel)
        assert 'g_lan:getTxt("h07008"))' not in text.replace(ui_heroes._rebirths(count), "")
    assert patched(assets, ui_heroes.TRAIN_CELL).count(
        ui_heroes._rebirths("self.transmigrate_level")) == 2


def test_h27_hero_side_tab_titles_sit_21_lower(assets: Path) -> None:
    text = patched(assets, ui_heroes.ROLE_UI)
    # patch 19's label, then the move, before the label joins the tab
    i19 = text.index("ccp(-19, -15), CCSize(33, 96), ui.TEXT_ALIGN_LEFT, true);")
    move = text.index("        tabTfd1:setPositionY(-36);\n")
    assert i19 < move < text.index("        tepmTab:addNode(tabTfd1, 100);\n")


def test_h30_divine_beast_cost_pair_fits_its_cell(assets: Path) -> None:
    out = run_lua(LABEL + f"""
g_lan = {{getTxt = function(_, k, a) return k == "h08005" and "(Owned: " .. a[1] .. ")" or k end}}
g_roleData = {{player = {{ITEM_TYPE = 1}}, getItemNum = function() return 1200 end}}
LOADED["MMDropItem"] = {{new = function()
    local d = newLabel("", 20); d.updateData = noop; return d end}}
PAIRS = {{}}
g_cocoGUI_creator = {{createMMLabel = function(_, t, s)
    local l = newLabel(t, s); PAIRS[#PAIRS + 1] = l; return l end}}
local P = loadfile("{lua_path(assets / ui_heroes.PET_INFO)}")()
local panel = newLabel("", 20)
panel.setVisible, panel.removeChild = noop, noop
local o = setmetatable({{costInfoPanel = panel, panelRectSize = {{width = 480, height = 616}}}},
                       {{__index = P}})
o:_showUpgradeRes({{{{entry = 1, num = 30}}, {{entry = 2, num = 240}}}})
for i = 1, #PAIRS, 2 do
    local cl = edges(PAIRS[i]); local _, cr = edges(PAIRS[i])
    local hl, hr = edges(PAIRS[i + 1])
    io.write(string.format("%.0f %.0f %.0f %.0f; ", cl, cr, hl, hr))
end
""")
    cells = [[float(v) for v in c.split()] for c in out.split("; ") if c.strip()]
    assert len(cells) == 2
    for i, (cl, cr, hl, hr) in enumerate(cells):
        start = 20 + 200 * i + 60
        assert cl == start and abs(hl - cr) < 1e-6   # "(Owned: N)" right after the amount
        assert hr <= start + 132                     # 8 before the next icon at +200
    assert cells[1][3] <= 480                        # inside the panel


def test_h28_h29_labels_are_scaled_to_their_room(assets: Path) -> None:
    assert ("infoLabel:setScale(w > (self.bg:getContentSize().width - 20) and "
            "(self.bg:getContentSize().width - 20) / w or 1)") in patched(assets, ui_heroes.GROWTH_LIST)
    cell = patched(assets, ui_heroes.GODHEAD_CELL)
    assert "name:setScale(w > 140 and 140 / w or 1)" in cell
    assert "label:setScale(w > 370 and 370 / w or 1)" in cell


def test_h31_rune_select_hero_name_clears_the_class_badge(assets: Path) -> None:
    text = patched(assets, ui_heroes.RUNE_HERO_CELL)
    line = "    local name = g_cocoGUI_creator:add_txt_mm(22,tempHeroName,30,10,img_type);\n"
    fit = ("    local loaW = name:getContentSize().width + 2 * #tempHeroName; "
           "name:setScale(loaW > 136 and 136 / loaW or 1)")
    assert text.index(line) < text.index(fit) < text.index("    name:setColor(color);")
    out = run_lua(LABEL + """
for _, t in ipairs({"Mage+3", "Dark Ringwraith+3"}) do
    local name, tempHeroName = newLabel(t, 22), t
""" + fit + """
    local a, b = edges(name)
    io.write(string.format("%.1f %.1f; ", (b - a) + 2 * #t * name.sc, 30 - (b - a) / 2))
end
""")
    short, long = ([float(v) for v in c.split()] for c in out.split("; ")[:2])
    assert short[0] < 136                 # a short name keeps its size
    assert abs(long[0] - 136) < 1e-6      # drawn width, stroke included
    assert long[1] >= 30 - 68             # starts 5 after the badge (73 left of centre)


def test_h32_breakthrough_hero_name_fits_its_plate(assets: Path) -> None:
    text = patched(assets, ui_heroes.BREAK)
    fit = ("\t\tlocal loaW = self.heroName:getContentSize().width + 2 * #tempHeroName\n"
           "\t\tself.loaNameScale = loaW > 190 and 190 / loaW or 1\n"
           "\t\tself.heroName:setScale(self.loaNameScale)\n")
    assert "setFontSize" not in text.split("function RoleBreakthroughPanel:updateUI")[1][:1500]
    # after the name is set, before the bounce, which now ends at that scale
    assert (text.index("\t\tself.heroName:setString(tempHeroName)") < text.index(fit)
            < text.index("CCScaleTo:create(0.2, loaK * 1.5), CCScaleTo:create(0.05, loaK)")
            < text.index("\t\t\tself.heroName:runAction(tempSquece)\n"))
    # run 39 hero-brk: "Astral Hunter+3" drew 243 wide (837 to 1080) on a plate
    # whose room, centred at 957, is 190 (845 to the X at 1052); its label
    # width is the drawn width less 2 per glyph of stroke
    out = run_lua(f"""
local self, tempHeroName = {{}}, "Astral Hunter+3"
self.heroName = {{getContentSize = function() return {{width = 243 - 2 * 15}} end,
    setScale = function(_, k) self.k = k end}}
{fit}
io.write(string.format("%.2f", 243 * self.k))
""")
    assert float(out) == 190.0


def test_h33_growth_bonus_rows_end_inside_the_cell(assets: Path) -> None:
    out = run_lua(LABEL + f"""
g_tools = {{rateToPercent = function(_, v) return string.format("%.1f%%", v * 100) end}}
g_cocoGUI_creator = {{createMMLabel = function(_, t, s, pos)
    local l = newLabel(t, s); if pos then l:setPosition(pos) end; return l end}}
ACTIONS = {{}}
transition = {{sequence = function(t) return t end}}
CCScaleTo = {{create = function(_, d, k) return k end}}
CCCallFunc = {{create = function(_, f) return f end}}
LBL.runAction = function(self, seq) ACTIONS[#ACTIONS + 1] = {{self, seq}} end
local Item = loadfile("{lua_path(assets / ui_heroes.BREAK_ITEM)}")()
local function row(name, value, add, later)
    local o = setmetatable({{addNode = noop, ignoreContentAdaptWithSize = noop, setSize = noop}},
                           {{__index = Item}})
    o:init({{attrName = name, value = value, addValue = add}})
    if later then o:updateValue(later, true) end
    local drawn = 0
    for _, l in ipairs({{o.attrNameTfd, o.attrTfd, o.attrTfd1}}) do
        drawn = drawn + (l:getContentSize().width + 2 * #l.text) * l.sc
    end
    local _, nr = edges(o.attrNameTfd)
    local vl, vr = edges(o.attrTfd)
    local al = edges(o.attrTfd1)
    io.write(string.format("%.2f %.2f %.2f %.2f %.4f %.2f %s; ", nr, vl, vr, al, o.loaK,
        drawn + 13 * o.loaK, tostring(o.attrPos2.x == o.attrTfd1.x and o.attrPos1.x == o.attrTfd.x)))
end
row("HP:", 0, 0.1)            -- short: scale 1
row("Agility:", 0, 0.1)       -- wider than 205 as drawn: scaled
row("Resistance:", 0, 0.1)    -- scaled further
row("Agility:", 0, 0.1, {{attrName = "Agility:", value = 0.3, addValue = 0.1}})
-- the bounces of the update end at the row's scale
for _, a in ipairs(ACTIONS) do a[2][3](); io.write(string.format("%.4f,", a[1].sc)) end
""")
    *rows, bounces = out.split("; ")
    rows = [r.split() for r in rows]
    for nr, vl, vr, al, k, total, pos in rows:
        k = float(k)
        assert abs(float(nr) + 8 * k - float(vl)) < 0.01 and abs(float(vr) + 5 * k - float(al)) < 0.01
        assert float(total) <= 205 + 0.01 and pos == "true"
    # drawn = 12 per byte at 20 (10 + 2 of stroke), "0.0%" and "+10.0%" after the name
    assert [float(r[4]) for r in rows[:3]] == [round(min(1, 205 / (12 * n + 8 + 48 + 5 + 72)), 4)
                                               for n in (3, 8, 11)]
    bounces = bounces.strip(",").split(",")
    assert len(bounces) == 2 and all(float(b) == float(rows[3][4]) for b in bounces)
    # run 39 hero-brk: the Agility row drew 217 (855 to 1072) and lost its "%"
    # at the panel's inner edge; at 205 / 217 it ends by 1060
    assert 855 + 217 * (205 / 217) <= 1060


def test_h34_hero_name_and_break_through_words_have_a_gap(assets: Path) -> None:
    out = run_lua(f"""
g_colorManager = setmetatable({{}}, {{__index = function() return 0 end}})
g_lan = {{getTxt = function(_, k) return ({{h12010 = "Player", h12011 = "Costs Breakthrough Stone*",
    h12012 = ", will", h12013 = "Break Through To", h12007 = "Guide"}})[k] or k end}}
g_dataManager = {{getTableData = function() return {{{{name = "Astral Hunter"}}}} end}}
-- createContentNode: a run, then a space where offsetPos.x leaves a gap
g_gameUI_Tools = {{createContentNode = function(_, tab)
    local s = ""
    for _, v in ipairs(tab) do s = s .. v.text .. ((v.offsetPos and v.offsetPos.x > 0) and " " or "") end
    io.write(s, "|")
    return {{setPosition = noop, setScale = noop}}, 0
end}}
local P = loadfile("{lua_path(assets / ui_heroes.BREAK_GUIDE)}")()
local o = setmetatable({{rootNode = {{addChild = noop}}}}, {{__index = P}})
P.getShowContent(o, {{entry = 1, nickname = "Bob", stone_amount = 105, breakthrough_level = 1}})
P.showInfoDes(o, {{max_stone = 105, hero_name = "Astral Hunter", break_level = 1}})
""")
    record, guide = out.split("|")[:2]
    assert "Astral Hunter Break Through To + 1" in record
    assert "Astral Hunter Break Through To + 1" in guide


@pytest.mark.parametrize("text", ["(Hero 6-Star Upgrade Materials)",
                                  "(Hero 1-Star to 5-Star Upgrade Materials)"])
def test_h18_materials_line_wraps_on_spaces_in_its_box(text: str) -> None:
    from tests.test_patches_items import fit_case
    fs, lines, widest = fit_case(text, 22, 225, 56)
    # a two-line box: patch 12 breaks on spaces within 0.86 of the width,
    # so the engine has nothing left to break mid-word
    assert lines == 2 and widest <= 0.86 * 225 + 1 and fs >= 13
    assert lines * fs * 1.375 <= 56 + 1


def test_h16_ascension_note_wraps_and_fits_above_the_screen_edge(assets: Path) -> None:
    from tests.test_patches_items import fit_case
    text = patched(assets, ui_heroes.ASCEND)
    assert "cc.size(900, 0),kCCTextAlignmentCenter)\n" in text
    assert "bottomLabel:setScale(loaH > 44 and 44 / loaH or 1)" in text
    # no height: patch 12 wraps on spaces at 20, the scale then fits 44
    fs, lines, widest = fit_case("Get Ascension Stones from Mystic Divination, Arena points and "
                                 "the Arena and Points Match Shops", 20, 900, 0)
    assert (fs, lines) == (20, 2) and widest <= 0.86 * 900
    scale = min(1, 44 / (lines * fs * 1.375))
    assert scale * fs >= 15       # about 16 as drawn


def test_h24_h25_divine_soul_button_and_captions(assets: Path) -> None:
    assert "\tbtnPanel:setPosition(ccp(290,105))\n" in patched(assets, ui_heroes.PRAY)
    fit = ("local loaW = self.soul_name:getContentSize().width + 2 * #name; "
           "self.soul_name:setScale(loaW > self.cellSize.width - 12 and "
           "(self.cellSize.width - 12) / loaW or 1)")
    assert fit in patched(assets, ui_heroes.SOUL_ITEM)
    out = run_lua(LABEL + """
local self = {cellSize = {width = 115, height = 115}}
for _, name in ipairs({"EXP Pool", "M.DEF Soul", "Hit"}) do
    self.soul_name = newLabel(name, 24)
""" + fit + """
    local a, b = edges(self.soul_name)
    io.write(string.format("%.2f ", (b - a) + 2 * #name * self.soul_name.sc))
end
""")
    widths = [float(v) for v in out.split()]
    # drawn widths, stroke included: 6 free on each side of the 115 cell
    assert widths[0] <= 103.01 and widths[1] <= 103.01 and widths[2] < 103


def test_h35_h36_soul_source_names_fit_their_card_and_panel(assets: Path) -> None:
    card = patched(assets, ui_heroes.SOUL_FUNC_PATH)
    for lbl in ("playerName", "getInTfd", "opeLvTfd"):
        assert (f"{lbl}:setPositionX(284); {lbl}:setScale(loaW > 172 and 172 / loaW or 1)") in card
    inner = patched(assets, ui_heroes.UI + "roleUI/roleLeft/roleEquip/RoleGetSoulLevPathPanel.lua")
    assert "self.nameTfd:setScale(loaW > 236 and 236 / loaW or 1)" in inner
    out = run_lua(LABEL + """
for _, t in ipairs({"Cross-Server Showdown", "75 Lv. to Unlock", "Arena"}) do
    local playerName = newLabel(t, 24)
""" + ui_heroes.PATCHES[-4].new.split("self:addChild(playerName);\n")[1] + """
    local a, b = edges(playerName)
    io.write(string.format("%.2f %.2f;", a - 2 * #t * playerName.sc / 2, b + 2 * #t * playerName.sc / 2))
end
""")
    for case in out.strip(";").split(";"):
        left, right = (float(v) for v in case.split())
        assert left >= 192 - 0.01 and right <= 376 + 0.01   # between the icon and the card's end
