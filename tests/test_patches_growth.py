"""Patches of client/patches/ui_growth.py (Growth screens, X-n)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from client.build_assets import apply_patches
from client.patch_type import Patch
from client.patches import ui_growth
from tests.test_build_assets import TOUCHED, lua_path, run_lua

STOCK = Path(".stock/assets")
# The English overlay ships its own copy of some files and the patches apply
# on top of it. data/ is gitignored; a worktree reads the main tree's copy.
EN_SCRIPTS = next((p for p in (Path("data/en/assets/scripts"),
                               Path("../loa-private-server/data/en/assets/scripts"))
                   if p.is_dir()), None)


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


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


def test_ui_growth_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_growth.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_growth.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_growth.PATCHES]
    assert len(anchors) == len(set(anchors))


@pytest.mark.parametrize("patch", ui_growth.PATCHES, ids=lambda p: p.relpath.rsplit("/", 1)[-1])
def test_growth_anchor_once_in_stock_and_english_overlay(patch: Patch) -> None:
    assert _text(STOCK / patch.relpath).count(patch.old) == 1, patch.old[:80]
    if EN_SCRIPTS is not None:
        en = EN_SCRIPTS / patch.relpath[len("scripts/"):]
        if en.is_file():
            assert _text(en).count(patch.old) == 1, patch.old[:80]


def test_no_growth_file_is_shipped_by_the_english_overlay() -> None:
    if EN_SCRIPTS is None:
        pytest.skip("no data/en overlay here")
    for rel in {p.relpath for p in ui_growth.PATCHES}:
        assert not (EN_SCRIPTS / rel[len("scripts/"):]).is_file(), rel


def test_every_growth_patch_lands_in_its_file(assets: Path) -> None:
    for p in ui_growth.PATCHES:
        raw = (assets / p.relpath).read_bytes()
        # each file keeps the line ending it arrived with (all five are CRLF)
        assert b"\r\n" in raw
        assert p.new in raw.decode("utf-8").replace("\r\n", "\n"), p.new[:60]


def test_growth_patched_files_compile_under_luajit(assets: Path) -> None:
    if shutil.which("luajit") is None:
        pytest.skip("luajit not installed")
    for rel in sorted({p.relpath for p in ui_growth.PATCHES}):
        proc = subprocess.run(["luajit", "-bl", str(assets / rel)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        assert proc.returncode == 0, (rel, proc.stderr)


# Fake labels and nodes: a label is 0.6 x size per byte wide (CJK bytes too,
# which only matters for the stock-layout cases), anchors and scale recorded.
SIM = r"""
LBL = {}
LBL.__index = LBL
function newLabel(text, size, x)
    return setmetatable({text = tostring(text or ""), size = size or 24, x = x or 0, y = 0,
                         sc = 1, ax = 0.5, ay = 0.5}, LBL)
end
function LBL:getString() return self.text end
function LBL:setString(t) self.text = tostring(t) end
function LBL:getContentSize() return {width = 0.6 * self.size * #self.text, height = 1.3 * self.size} end
function LBL:setFontSize(s) self.size = s end
function LBL:setAnchorPoint(p) self.ax, self.ay = p.x, p.y end
function LBL:setPositionX(x) self.x = x end
function LBL:getPositionX() return self.x end
function LBL:setPosition(p) self.x, self.y = p.x, p.y end
function LBL:setScale(k) self.sc = k end
function LBL:getScaleX() return self.sc end
function LBL:left() return self.x - self.ax * self:getContentSize().width * self.sc end
function LBL:right() return self:left() + self:getContentSize().width * self.sc end
function newNode(x, w)
    local n = {x = x or 0, sc = 1, w = w or 0}
    function n:setPositionX(v) self.x = v end
    function n:getPositionX() return self.x end
    function n:setScale(k) self.sc = k end
    function n:getScaleX() return self.sc end
    function n:getContentSize() return {width = self.w, height = 46} end
    return n
end
"""


def _added(patch: Patch) -> str:
    """The Lua a patch adds after its anchor."""
    assert patch.new.startswith(patch.old)
    return patch.new[len(patch.old):]


def _patch(relpath: str, needle: str) -> Patch:
    return next(p for p in ui_growth.PATCHES if p.relpath == relpath and needle in p.new)


RADIO_SIM = SIM + r"""
local strLabel = newLabel(STR, 24, 30); strLabel.ax = 0
local node = newNode(80)
local loaRadios = {}
for i, cap in ipairs(CAPS) do
    local lab = newLabel(cap, 24)
    loaRadios[i] = {root = newNode(i * 170), btn = newNode(0, 46),
                    width = lab:getContentSize().width + 46 + 10}
end
local choseTypePanel = newNode(-349)
local self = {growthNodeSize = {width = 698, height = 625}}
""" + "BLOCK" + r"""
io.write(choseTypePanel.sc, " ", choseTypePanel.x, " ", node.x, " ", strLabel:right(), "\n")
for _, r in ipairs(loaRadios) do
    local left = node.x + r.root.x - 23
    io.write(left, " ", left + r.width, "\n")
end
"""


def _radio_row(label: str, caps: list[str]) -> tuple[float, float, float, float, list]:
    block = _added(_patch(ui_growth.GROWTH_INFO, "(X-1)"))
    caps_lua = "{" + ", ".join(f'"{c}"' for c in caps) + "}"
    out = run_lua(f'STR = "{label}"\nCAPS = {caps_lua}\n' + RADIO_SIM.replace("BLOCK", block))
    first, *rest = out.splitlines()
    k, px, nx, label_end = map(float, first.split())
    return k, px, nx, label_end, [tuple(map(float, line.split())) for line in rest]


def test_x1_radios_follow_the_training_mode_label_inside_the_panel() -> None:
    for caps in (["Basic Training", "Diamond Training"],
                 ["Basic Training", "Diamond Training", "Special Training"]):
        k, px, _, label_end, radios = _radio_row("Training Mode:", caps)
        # left to right, 16 apart, starting after the label (panel-local, before scale)
        spans = [(30.0, label_end)] + radios
        assert all(abs(b[0] - a[1] - 16) < 1e-6 for a, b in zip(spans, spans[1:]))
        # scaled about x 30 of the panel: the start stays, the end is inside x 668
        assert k < 1
        to_panel = lambda x: (px + 349) + k * x  # noqa: E731
        assert abs(to_panel(30) - 30) < 1e-6
        assert to_panel(radios[-1][1]) <= 668 + 1e-6


def test_x1_chinese_radio_row_keeps_the_stock_layout() -> None:
    k, px, nx, _, radios = _radio_row("培养方式:", ["普通培养", "钻石培养"])
    assert (k, px, nx) == (1, -349, 80)
    assert [r[0] for r in radios] == [80 + 170 - 23, 80 + 340 - 23]


RES_SIM = SIM + r"""
local txtLabel1 = newLabel("Training Stone :", 24, -260)
local txtLabel2 = newLabel(COUNT, 24, -200); txtLabel2.ax = 0
local add_btn = newNode(-90, 56)
local txtLabel3 = newLabel(LABEL3, 24, 30)
local self = {}
""" + "BLOCK" + r"""
local function report()
    local cost = self.costInfoPanel
    io.write(string.format("%.3f %.3f %.3f %.3f %.3f %.3f %.3f %.3f %.3f\n",
        txtLabel1:left(), txtLabel1:right(), txtLabel2:left(), txtLabel2:right(),
        add_btn.x - 28, add_btn.x + 28, txtLabel3:left(), txtLabel3:right(),
        cost and cost.x or 0))
end
report()
self.costInfoPanel = newNode(110, COSTW)
self.loaResRow()
report()
io.write(self.costInfoPanel.x + COSTW, " ", txtLabel1.sc, "\n")
"""


def _res_row(count: str, cost_w: int, label3: str = "Cost per Use :") -> list[list[float]]:
    block = _added(_patch(ui_growth.GROWTH_INFO, "(X-2): the resource row"))
    out = run_lua(f'COUNT = "{count}"\nCOSTW = {cost_w}\nLABEL3 = "{label3}"\n'
                  + RES_SIM.replace("BLOCK", block))
    return [list(map(float, line.split())) for line in out.splitlines()]


def test_x2_resource_row_flows_from_its_labels_inside_the_cost_bar() -> None:
    for count, cost_w, scaled in (("0", 90, False), ("123456", 220, True)):
        first, after, (cost_end, k) = _res_row(count, cost_w)
        # before the cost exists, the labels already sit left to right
        assert first[0] >= -332 and first[1] < first[2] < first[3] < first[4]
        # with the cost: label, count, button, label, cost, in order, no overlap
        edges = after[:8]
        assert all(a <= b + 1e-6 for a, b in zip(edges, edges[1:]))
        assert after[0] == -320 and after[8] > after[7]
        # the row ends inside the 664-wide bar (x 332), the labels scaled only when needed
        assert cost_end <= 320 + 1e-6
        assert (k < 1) == scaled


def test_x2_chinese_resource_row_keeps_the_stock_layout() -> None:
    block = _added(_patch(ui_growth.GROWTH_INFO, "(X-2): the resource row"))
    out = run_lua('COUNT = "0"\nCOSTW = 90\nLABEL3 = "单次消耗:"\n'
                  + RES_SIM.replace("BLOCK", block)
                  .replace('"Training Stone :"', '"培养石:"'))
    lines = [list(map(float, line.split())) for line in out.splitlines()]
    # "培养石:" stays centred on -260, the count at -200, the cost at 110
    after = lines[1]
    assert after[2] == -200 and after[8] == 110
    assert abs((after[0] + after[1]) / 2 + 260) < 1e-6


def test_x2_hook_runs_after_every_cost_rebuild(assets: Path) -> None:
    text = _text(assets / ui_growth.GROWTH_INFO)
    rebuild = text.index("function HeroGrowthInfo:updateCostInfoPanel()")
    assigned = text.index("self.costInfoPanel = tempNode", rebuild)
    hook = text.index("if self.loaResRow then self.loaResRow() end", rebuild)
    assert assigned < hook < text.index("\nfunction ", rebuild)


def test_x3_star_soul_footer_fits_the_list_panel() -> None:
    patch = next(p for p in ui_growth.PATCHES if p.relpath == ui_growth.STAR_LIST)
    out = run_lua(SIM + r"""
local infoLabel = newLabel("Hero unlocks Star Soul at Purple quality", 22)
local self = {bg = {getContentSize = function() return {width = 437, height = 600} end}}
""" + _added(patch) + 'io.write(infoLabel:getContentSize().width * infoLabel.sc, "\\n")\n')
    assert abs(float(out) - (437 - 20)) < 1e-6


SLOT_SIM = SIM + r"""
local heroItem = {lockTxt = newLabel("", 24)}
function heroItem:getScaleX() return 70 / 116 end
""" + "BLOCK" + r"""
for _, t in ipairs({"Opens at Lv.75", "Unlockable", "Lv", "解锁"}) do
    heroItem.lockTxt:setString(t)
    local l = heroItem.lockTxt
    io.write(t, "|", l.sc, "|", l:getContentSize().width * l.sc * heroItem:getScaleX(), "\n")
end
"""


def test_x4_slot_captions_fit_their_slot_in_the_popup() -> None:
    patch = next(p for p in ui_growth.PATCHES if p.relpath == ui_growth.MEDAL_INFO)
    out = run_lua(SLOT_SIM.replace("BLOCK", _added(patch)))
    rows = {t: (float(k), float(w)) for t, k, w in (line.split("|") for line in out.splitlines())}
    # the long English captions are drawn at most 74 wide (the slots are 80 apart)
    assert abs(rows["Opens at Lv.75"][1] - 74) < 1e-6
    assert abs(rows["Unlockable"][1] - 74) < 1e-6
    # short English and Chinese keep scale 1
    assert rows["Lv"][0] == 1 and rows["解锁"][0] == 1


NUMBERS_SIM = SIM + r"""
local medalTxt = newLabel(T1, 24, 20); medalTxt.ax = 0
local self = {medalNum = newLabel("0", 24), jewelPecenNum = newLabel("0%", 24)}
self.medalNum.x = 20 + medalTxt:getContentSize().width
local jewelTxt = newLabel(T2, 24, 20); jewelTxt.ax = 0
self.jewelPecenNum.x = 20 + jewelTxt:getContentSize().width
local attriTxt = newLabel(T3, 24, 20); attriTxt.ax = 0
""" + "BLOCK" + r"""
for _, p in ipairs({{medalTxt, self.medalNum}, {jewelTxt, self.jewelPecenNum}, {attriTxt}}) do
    io.write(p[1]:getString(), "|", p[2] and (p[2].x - p[1]:right()) or "", "\n")
end
"""


def _numbers(t1: str, t2: str, t3: str) -> list[list[str]]:
    patch = next(p for p in ui_growth.PATCHES if p.relpath == ui_growth.MEDAL_NUMBERS)
    out = run_lua(f'T1, T2, T3 = "{t1}", "{t2}", "{t3}"\n'
                  + NUMBERS_SIM.replace("BLOCK", _added(patch)))
    return [line.split("|") for line in out.splitlines()]


def test_x5_english_number_labels_end_in_a_plain_colon() -> None:
    rows = _numbers("Medal Rating ：", "Crystal Bonus ：", "Attribute Bonus ：")
    assert [r[0] for r in rows] == ["Medal Rating: ", "Crystal Bonus: ", "Attribute Bonus: "]
    # each value starts where its shorter label now ends
    assert rows[0][1] == "0" and rows[1][1] == "0" and rows[2][1] == ""


def test_x5_chinese_number_labels_keep_the_full_width_colon() -> None:
    rows = _numbers("勋章评分：", "水晶加成：", "属性加成：")
    assert [r[0] for r in rows] == ["勋章评分：", "水晶加成：", "属性加成："]


ATTR_SIM = SIM + r"""
g_class = {MMWidget = {ctor = noop, addNode = noop, ignoreContentAdaptWithSize = noop, setSize = noop}}
g_colorManager = {C3_WHITE1 = 1, C3_GREEN = 2}
function LBL:setColor() end
g_cocoGUI_creator = {createMMLabel = function(_, text, size, pos)
    local l = newLabel(text, size); if pos then l:setPosition(pos) end; return l
end}
local Item = loadfile(PATH)()
for _, d in ipairs({{"Defense:", 3000}, {"ATK:", 480}, {"防御:", 3000}}) do
    local item = Item.new({attrName = d[1], value = d[2]})
    item:updateValue({attrName = d[1], value = d[2] * 10}, false)
    local n, v = item.attrNameTfd, item.attrTfd
    io.write(d[1], "|", n.size, "|", v.size, "|", n:getContentSize().width, "|", v:left(), "|", v:right(), "\n")
end
"""


def test_x6_stat_cell_value_follows_the_name_within_the_cell(assets: Path) -> None:
    out = run_lua(f'PATH = "{lua_path(assets / ui_growth.ATTR_ITEM)}"\n' + ATTR_SIM)
    rows = {r[0]: list(map(float, r[1:])) for r in (line.split("|") for line in out.splitlines())}
    n_size, v_size, name_w, v_left, v_right = rows["Defense:"]
    # "Defense: +30000" shrinks (both labels alike) to end inside the 180 cell
    assert n_size == v_size < 26
    assert abs(v_left - (name_w + 8)) < 1e-6 and v_right <= 180
    # a short English row keeps 26 and its value 8 after the name
    n_size, v_size, name_w, v_left, _ = rows["ATK:"]
    assert n_size == v_size == 26 and abs(v_left - (name_w + 8)) < 1e-6
    # Chinese: stock, the value centred 45 after the name at 26
    n_size, v_size, name_w, v_left, v_right = rows["防御:"]
    assert n_size == v_size == 26 and abs((v_left + v_right) / 2 - (name_w + 45)) < 1e-6


# A measuring label for the Academy texts: 0.5 x size per byte, lines of
# 1.375 x size, wrapped at the box width when the box has one.
ACADEMY_LABEL = r"""
function noop() end
cc.size = function(w, h) return {width = w, height = h} end
LBL = {}
LBL.__index = LBL
function newLabel(size) return setmetatable({text = "", size = size, w = 0, sc = 1, y = 0}, LBL) end
function LBL:setDimensions(d) self.w = d.width end
function LBL:setString(t) self.text = t end
function LBL:getContentSize()
    local lines = math.ceil(#self.text * self.size * 0.5 / self.w)
    return {width = self.w, height = lines * self.size * 1.375}
end
function LBL:setScale(k) self.sc = k end
function LBL:setPositionY(y) self.y = y end
vardump = noop
"""


def test_x7_academy_texts_fit_their_room_below_the_banner(assets: Path) -> None:
    out = run_lua(ACADEMY_LABEL + f"""
g_colorManager = {{C3_WHITE = "white"}}
function ccc3(r, g, b) return r == 0xff and "orange" or "stroke" end
function ccp(x, y) return {{x = x, y = y}} end
MADE, PARENT = {{}}, {{addChild = noop}}
function LBL:setVisible(v) self.visible = v end
function LBL:getParent() return PARENT end
function LBL:removeFromParent() self.removed = true end
function LBL:setPosition(p) self.y = p.y; self.x = p.x end
ui = {{TEXT_ALIGN_LEFT = 0}}
DEFAULT_TEXT_FONT = "msyh.ttf"
CCLabelTTF = {{create = function(_, t, font, s, box)
    local l = newLabel(s); l.w = box.width; l.text = t; MADE[#MADE + 1] = l; return l end}}
function LBL:enableStrokeEx() end
function LBL:setColor(c) self.color = c end
function LBL:setAnchorPoint(a) self.ay = a.y end
local P = loadfile("{lua_path(assets / ui_growth.ACADEMY)}")()
local function open(key, desc, tips)
    g_lan = {{getTxt = function(_, k) return ({{[key .. "_desc"] = desc, [key .. "_tips"] = tips}})[k] or k end}}
    local item = {{setData = noop}}
    local o = setmetatable({{labelDesc = newLabel(22), labelTip = newLabel(22),
        research = {{setItemId = noop}}, scroll = {{getContentSize = function() return {{}} end}},
        items = {{item}}}}, {{__index = P}})
    o:setData({{techs = {{{{building = tonumber(key:sub(5)), effect_type = 1}}}}}})
    local d, t = o.loaAcademy[1], o.loaAcademy[2]
    io.write(string.format("%s %s %.1f %.1f %.1f %.1f %.3f %.3f %s %s %s %d %d|", d.color, t.color,
        d.y, d.y - d:getContentSize().height * d.sc, t.y, t.y - t:getContentSize().height * t.sc,
        d.sc, t.sc, d.text:sub(1, 3), tostring(o.labelDesc.visible), tostring(o.labelTip.visible),
        d.size, t.size))
end
open("ad0_11000", "    At the Training Grounds, members can speed up each other's training.",
     "Upgrading tech improves training efficiency and the rewards for helping others.")
open("ad0_12000", "Members can set sail from the Docks aboard warships, enter embattled waters, "
     .. "and fight warriors from other Guilds.", "Upgrading tech effectively boosts your stats in sea battles.")
""")
    for case in out.split("|")[:2]:
        dc, tc, d_top, d_bot, t_top, t_bot, dk, tk, first, dv, tv, ds, ts_ = case.split()
        assert (dc, tc, dv, tv) == ("white", "orange", "false", "false")
        # one size for both, the description first and clear of the banner
        assert dk == tk and ds == ts_ and float(d_top) == 234 and first != "   "
        assert float(t_top) <= float(d_bot) - 8 + 0.01 and float(t_bot) >= 14 - 0.01
    sizes = [int(c.split()[11]) * float(c.split()[6]) for c in out.split("|")[:2]]
    # Training Grounds at 22 or close; the Docks pair (the harness counts 11 per
    # byte at 22 and lines of 1.375 x size, wider than the game) still at 15 or more
    assert sizes[0] >= 19 and sizes[1] >= 15


# The research card with fake engine classes: labels 0.5 x size per byte
# (plus 2 of stroke per glyph, as measured), 1.375 x size per line.
RESEARCH_CARD = r"""
function noop() end
cc.size = function(w, h) return {width = w, height = h} end
function ccc3(r, g, b) return {r = r, g = g, b = b} end
DEFAULT_TEXT_FONT = "msyh.ttf"
WORDS = {}
LBL = {}
LBL.__index = LBL
CCLabelTTF = {create = function(_, s, font, size)
    return setmetatable({text = s, size = size, w = 0, sc = 1, x = 0, y = 0}, LBL) end}
function LBL:getContentSize()
    if self.w > 0 then
        local lines = math.ceil(#self.text * self.size * 0.5 / (self.w * 0.86))
        return {width = self.w, height = lines * self.size * 1.375}
    end
    return {width = #self.text * self.size * 0.5, height = self.size * 1.375}
end
function LBL:setString(t) self.text = t end
function LBL:getString() return self.text end
function LBL:setDimensions(d) self.w = d.width end
function LBL:setScale(k) self.sc = k end
function LBL:setColor(c) self.color = c end
function LBL:setPosition(p) self.x, self.y = p.x, p.y end
LBL.enableStrokeEx, LBL.setAnchorPoint, LBL.setHorizontalAlignment = noop, noop, noop
display = {newNode = function()
    local n = {kids = {}}
    function n:addChild(l) self.kids[#self.kids + 1] = l; WORDS[#WORDS + 1] = l end
    return n end}
local function rich()
    local r = {visible = true}
    function r:setVisible(v) self.visible = v end
    r.setFontSize, r.setFontName, r.setShowTextFromTop, r.setAnchorPoint = noop, noop, noop, noop
    r.setPosition, r.appendXmlContent, r.reloadData, r.removeFromParent = noop, noop, noop, noop
    return r
end
CCSRichText = {create = rich}
g_tools = {getImgTexture = noop}
g_load_ui = ""
function DES(level)
    return '<text value="When speeding up training, EXP given to others increased by " '
        .. 'color="16777215" tag="-1"/><text value="' .. (level * 5) .. '%" color="65280" tag="-1"/>'
end
g_SqlManager = {getRecords1 = function(_, _, _, key, out)
    out[1] = {name = NAME, exp = 60, des = DES(key[3])}
end}
"""


def test_x8_research_texts_wrap_on_spaces_inside_their_room(assets: Path) -> None:
    out = run_lua(RESEARCH_CARD + f"""
NAME = "EXP Bonus"
local Box = loadfile("{lua_path(assets / ui_growth.RESEARCH_CARD)}")()
local o = setmetatable({{labelTitle = CCLabelTTF:create("", nil, 22), labelLv = CCLabelTTF:create("", nil, 24),
    labelExp = CCLabelTTF:create("", nil, 22), bar = {{setPercent = noop}},
    labelTopLv = {{setVisible = noop}}, icon = {{setDisplayFrame = noop}},
    addChild = noop, addNode = noop}}, {{__index = Box}})
o:setData({{building = 11000, effect_type = 1, level = 1, exp = 0}})
local first = #WORDS
for i, w in ipairs(WORDS) do
    local right = w.x + (#w.text * w.size * 0.5 + 2 * #w.text)
    io.write(string.format("%s@%.1f@%.1f@%.1f@%d@%d;", w.text, w.x, right, w.y, w.size, w.color.g))
end
io.write("|", tostring(o.labelCurLvInfo.visible), " ", tostring(o.labelNextLvInfo.visible), " ", first)
""")
    words_part, flags = out.split("|")
    words = [w.split("@") for w in words_part.strip(";").split(";")]
    assert flags.split()[:2] == ["false", "false"]
    texts = [w[0] for w in words]
    # whole words only, in order, both texts; the value keeps its green
    sentence = "When speeding up training, EXP given to others increased by".split()
    assert texts == sentence + ["5%"] + sentence + ["10%"]
    assert words[len(sentence)][5] == "255" and words[0][5] == "255"
    assert int(words[len(sentence)][4]) >= 14
    cur, nxt = words[:len(sentence) + 1], words[len(sentence) + 1:]
    for block, top, bottom in ((cur, 305, 221), (nxt, 194, 94)):
        assert all(float(w[1]) >= 19 and float(w[2]) <= 19 + 186 for w in block)
        size = int(block[0][4])
        lowest = min(float(w[3]) for w in block) - size * 1.375
        assert float(block[0][3]) == top and lowest >= bottom - 0.01


def test_x8_research_name_fits_its_banner(assets: Path) -> None:
    out = run_lua(RESEARCH_CARD + f"""
local Box = loadfile("{lua_path(assets / ui_growth.RESEARCH_CARD)}")()
for _, name in ipairs({{"Speed", "EXP Bonus", "Rolling in Gold"}}) do
    NAME = name
    local o = setmetatable({{labelTitle = CCLabelTTF:create("", nil, 22), labelLv = CCLabelTTF:create("", nil, 24),
        labelExp = CCLabelTTF:create("", nil, 22), bar = {{setPercent = noop}},
        labelTopLv = {{setVisible = noop}}, icon = {{setDisplayFrame = noop}},
        addChild = noop, addNode = noop}}, {{__index = Box}})
    o:setData({{building = 11000, effect_type = 1, level = 1, exp = 0}})
    local l = o.labelTitle
    local s = l:getContentSize()
    local w = l.w > 0 and s.width or s.width + 2 * #name
    io.write(string.format("%.2f %.2f %d;", w * l.sc, s.height * l.sc, l.w))
end
""")
    speed, exp, gold = ([float(v) for v in c.split()] for c in out.strip(";").split(";"))
    assert speed[2] == 0 and speed[0] < 94                 # fits as it is
    assert exp[2] == 0 and abs(exp[0] - 94) < 0.01         # one line, scaled to the room
    assert gold[2] == 108 and gold[1] <= 42.01             # wrapped, scaled to the banner


def test_x9_assistant_names_end_before_the_checkbox(assets: Path) -> None:
    out = run_lua(f"""
function noop() end
cc.size = function(w, h) return {{width = w, height = h}} end
g_load_ui, g_require_components = "", "components."
LBL = {{}}
LBL.__index = LBL
function LBL:getContentSize() return {{width = #self.text * self.size * 0.5}} end
function LBL:setAnchorPoint(p) self.ax = p.x end
function LBL:setPosition(p) self.x = p.x end
function LBL:setPositionX(x) self.x = x end
function LBL:setScale(k) self.sc = k end
LBL.setVisible, LBL.setSelected = noop, noop
g_cocoGUI_creator = {{
    createMMLabel = function(_, t, s) return setmetatable({{text = t, size = s, sc = 1}}, LBL) end,
    createSprite = function() return setmetatable({{text = "", size = 0}}, LBL) end,
}}
LOADED["MMCheckBox"] = {{new = function() return setmetatable({{text = "", size = 0}}, LBL) end}}
local Cell = loadfile("{lua_path(assets / ui_growth.ASSIST_CELL)}")()
for _, case in ipairs({{{{"Hero Trial", true}}, {{"Demon Onslaught", true}}, {{"Demon Onslaught", false}}}}) do
    local o = setmetatable({{data = case[1], flag = case[2], ignoreContentAdaptWithSize = noop,
        setAnchorPoint = noop, setSize = noop, setMMContentSize = noop, setTouchEnabled = noop,
        addNode = noop}}, {{__index = Cell}})
    Cell.init(o)
    local half = (#case[1] * 14 + 2 * #case[1]) * o.name.sc / 2
    io.write(string.format("%.1f %.1f %.3f;", o.name.x - half, o.name.x + half, o.name.sc))
end
""")
    short, long_box, long_free = ([float(v) for v in c.split()] for c in out.strip(";").split(";"))
    assert short[2] == 1 and short[1] <= 174           # 10 x 14 + 20 = 160: unchanged
    assert long_box[0] >= 10 - 0.01 and long_box[1] <= 174 + 0.01
    assert long_free[0] >= 115 - 109 - 0.01 and long_free[1] <= 115 + 109 + 0.01


def test_x10_assistant_log_dash_only_with_a_name(assets: Path) -> None:
    patches = [p for p in ui_growth.PATCHES if "(X-10)" in p.new]
    assert len(patches) == 4
    for p in patches:
        assert p.new in _text(assets / p.relpath) and '.. "-" .. name,' not in p.new
    expr = 'g_lan:getTxt("m") .. (name and name ~= "" and "-" .. name or "")'
    out = run_lua(f"""
g_lan = {{getTxt = function() return "Warrior Arena" end}}
for _, name in ipairs({{"", "Hard"}}) do io.write({expr}, ";") end
""")
    assert out == "Warrior Arena;Warrior Arena-Hard;"
    assert all(expr.split(" .. ", 1)[1] in p.new for p in patches)


def test_x11_academy_building_names_fit_the_ribbon(assets: Path) -> None:
    text = _text(assets / ui_growth.ACADEMY_BOX)
    patch = [p for p in ui_growth.PATCHES if p.relpath == ui_growth.ACADEMY_BOX][0]
    assert patch.new in text
    body = patch.new.split("table.insert(grayCtrls, label)\n", 1)[1]
    out = run_lua("""
local function newLabel(t)
    local l = {text = t, sc = 1}
    function l:getString() return self.text end
    function l:setString(s) self.text = s end
    -- 15 per byte of the longest line; drawn with 2 of stroke per glyph: 17
    function l:getContentSize()
        local w = 0
        for line in (self.text .. "\\n"):gmatch("(.-)\\n") do w = math.max(w, #line * 15) end
        return {width = w}
    end
    function l:setScale(k) self.sc = k end
    return l
end
local label = newLabel("Training Grounds")
""" + body + """
local function drawn(l)
    local w, n = 0, 0
    for line in (l.text .. "\\n"):gmatch("(.-)\\n") do
        if #line * 17 > w then w, n = #line * 17, #line end
    end
    return w * l.sc
end
io.write(string.format("%.2f;", drawn(label)))
label:setString("Lobby")
io.write(string.format("%.2f %.2f;", drawn(label), label.sc))
label:setString("3 Tech unlocks\\nat Guild Lv.12")
io.write(string.format("%.2f;", drawn(label)))
""")
    grounds, lobby, locked = out.strip(";").split(";")
    # run 39: "Training Grounds" drew 275 px on a ribbon whose face is ~196 px
    assert float(grounds) == 200.0
    assert lobby.split() == ["85.00", "1.00"]       # a name that fits keeps its size
    assert float(locked) <= 200.0                    # longest line of the locked text


def test_x12_assistant_side_titles_sit_on_their_tab(assets: Path) -> None:
    out = run_lua(f"""
function noop() end
g_require_components, g_require_utils, g_require_ui = "components.", "utils.", "ui."
DEFAULT_TEXT_FONT = "msyh.ttf"
g_load_assets = ""
ui = {{TEXT_ALIGN_LEFT = 0}}
function CCSize(w, h) return {{width = w, height = h}} end
g_colorManager = {{C3_WHITE = "white", C3_BLACK2 = "black2"}}
g_lan = {{getTxt = function(_, k) return ({{ass000002 = "Settings", ass000003 = "Log"}})[k] end}}
local function node()
    local n = {{sc = 1, visible = true}}
    function n:setAnchorPoint(a) self.a = a end
    function n:setPosition(p) self.x, self.y = p.x, p.y end
    function n:setColor() end
    function n:setVisible(v) self.visible = v end
    function n:addNode() end
    return n
end
TITLES, STOCK = {{}}, {{}}
CCLabelTTF = {{create = function(_, t, font, s)
    local l = node(); l.text = t
    function l:getContentSize() return {{width = #self.text * 14}} end
    function l:enableStrokeEx() end
    function l:setRotation(r) self.rot = r end
    function l:setScale(k) self.sc = k end
    TITLES[#TITLES + 1] = l; return l end}}
g_cocoGUI_creator = {{createMMLabel = function() local l = node(); STOCK[#STOCK + 1] = l; return l end}}
LOADED["MMSTabGroup"] = {{new = function()
    local g = node(); g.kids = {{}}
    function g:addWidgetTab(tab, name, x, y) tab.x, tab.y = x, y end
    function g:addChild(c, z) self.kids[#self.kids + 1] = {{c, z}} end
    g.setSelectIndex = noop
    return g end}}
LOADED["MMSBtnWithNum"] = {{new = function() return node() end}}
local P = loadfile("{lua_path(assets / ui_growth.ASSIST_PANEL)}")()
local o = setmetatable({{bg = {{addChild = noop}}}}, {{__index = P}})
P.initTabGroup(o)
for i, l in ipairs(TITLES) do
    io.write(string.format("%s %.0f %.0f %d %.2f %s %s;", l.text, l.x, l.y, l.rot,
        (#l.text * 14 + 2 * #l.text) * l.sc, tostring(STOCK[i].visible), tostring(o.tabGroup.kids[i][2])))
end
""")
    rows = [c.split() for c in out.strip(";").split(";")]
    # centred on each tab's body (right-middle anchor at (0, 390 - k * 150))
    assert [r[:4] for r in rows] == [["Settings", "-32", "240", "90"], ["Log", "-32", "90", "90"]]
    assert all(float(r[4]) <= 100.01 for r in rows) and float(rows[0][4]) == 100.0
    assert all(r[5] == "false" and r[6] == "1000" for r in rows)


def test_x13_research_grid_listener_takes_the_answer_without_the_insert_idiom(assets: Path) -> None:
    text = _text(assets / ui_growth.RESEARCH_PANEL)
    listener = text.split("function SociatyResearchPanel:onReceive(evt, rs)")[1].split("\nend\n")[0]
    assert "table.insert" not in listener and "or {}\n" not in listener.replace("rs.techs or {}", "")
    assert "if jit and jit.off then jit.off(SociatyResearchPanel.onReceive) end" in text
    out = run_lua(f"""
g_class.MMEventNode = nil
local P = loadfile("{lua_path(assets / ui_growth.RESEARCH_PANEL)}")()
local got = {{}}
local function card(id)
    return {{setData = function(_, techs, gold, diamond, cd)
        got[id] = (techs and #techs or 0) .. "/" .. tostring(gold) end}}
end
-- the grid's cards, keyed by building as the constructor keys them; 15000 has no card
local o = setmetatable({{itemsId = {{"11000", "12000", "13000"}},
    items = {{["11000"] = card("11000"), ["12000"] = card("12000")}}}}, {{__index = P}})
-- the answer after a gold donation to (11000, 3): every unlocked line, 200 times (hot)
local rs = {{gold_donate_times = 1, diamond_donate_times = 0, donate_cooldown = 0, techs = {{
    {{building = 11000, effect_type = 1, level = 0, exp = 0}},
    {{building = 11000, effect_type = 3, level = 1, exp = 3}},
    {{building = 12000, effect_type = 1, level = 0, exp = 0}},
    {{building = 15000, effect_type = 1, level = 0, exp = 0}}}}}}
for _ = 1, 200 do o:onReceive("5_2462", rs) end
io.write(got["11000"], " ", got["12000"], " ", tostring(got["13000"]), ";")
-- no techs at all, and a building listed with no card: no error
o:onReceive("5_2462", {{gold_donate_times = 2}})
io.write(got["11000"], " ", got["12000"])
""")
    assert out == "2/1 1/1 nil;0/2 0/2"


def test_x14_guild_training_counters_end_inside_their_box(assets: Path) -> None:
    patch = [p for p in ui_growth.PATCHES if p.relpath == ui_growth.GUILD_TRAIN][0]
    assert patch.new in _text(assets / ui_growth.GUILD_TRAIN)
    body = patch.new.split("\tself.myacceleNumTxt:setPosition(ccp(10,22))\n", 1)[1]
    out = run_lua("""
local function label(t)
    local l = {text = t, sc = 1}
    function l:getString() return self.text end
    function l:setString(s) self.text = s end
    function l:setText(s) self:setString(s) end      -- MMLabel:setText
    -- 12 per byte at 24 as the label measures it; drawn 14 with the stroke
    function l:getContentSize() return {width = #self.text * 12} end
    function l:setScale(k) self.sc = k end
    return l
end
local self = {acceleNumTxt = label("Speed-ups Left Today: 0"),
              myacceleNumTxt = label("Times You Can Be Sped Up Today: 0")}
""" + body + """
local function drawn(l) return #l.text * 14 * l.sc end
io.write(string.format("%.2f %.2f;", drawn(self.acceleNumTxt), drawn(self.myacceleNumTxt)))
self.myacceleNumTxt:setText("Times You Can Be Sped Up Today: 10")
self.acceleNumTxt:setText("Left: 1")
io.write(string.format("%.2f %.2f %.2f", drawn(self.acceleNumTxt), drawn(self.myacceleNumTxt),
    self.acceleNumTxt.sc))
""")
    first, second = out.split(";")
    a, b = (float(v) for v in first.split())
    c, d, k = (float(v) for v in second.split())
    # 23 x 14 = 322 and 33 x 14 = 462 drawn: both down to 274; after setText
    # the longer count refits, a short line goes back to scale 1
    assert a == 274.0 and b == 274.0 and d == 274.0 and c == 98.0 and k == 1.0
