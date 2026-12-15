"""Patches of client/patches/ui_world.py. Add luajit behaviour tests here."""

import shutil
import subprocess
from pathlib import Path

import pytest

from client.build_assets import apply_patches
from client.patch_type import Patch
from client.patches import ui_world
from tests.test_build_assets import STOCK_SCRIPTS, TOUCHED, lua_path, run_lua

# The English overlay ships its own copy of some files and the patches apply
# on top of it; data/ is gitignored, so this is checked where it exists.
EN_SCRIPTS = Path("data/en/assets/scripts")


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    root = tmp_path / "assets"
    for rel in TOUCHED:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((STOCK_SCRIPTS / rel[len("scripts/"):]).read_bytes())
    return root


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def test_ui_world_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_world.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_world.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_world.PATCHES]
    assert len(anchors) == len(set(anchors))


@pytest.mark.parametrize("patch", ui_world.PATCHES, ids=lambda p: p.relpath.rsplit("/", 1)[-1])
def test_ui_world_anchor_once_in_stock_and_english_overlay(patch: Patch) -> None:
    rel = patch.relpath[len("scripts/"):]
    assert _text(STOCK_SCRIPTS / rel).count(patch.old) == 1
    en = EN_SCRIPTS / rel
    if en.is_file():
        assert _text(en).count(patch.old) == 1


def test_ui_world_patched_files_compile_under_luajit(assets: Path, tmp_path: Path) -> None:
    if shutil.which("luajit") is None:
        pytest.skip("luajit not installed")
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    for rel in sorted({p.relpath for p in ui_world.PATCHES}):
        proc = subprocess.run(["luajit", "-bl", str(assets / rel)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        assert proc.returncode == 0, (rel, proc.stderr)


# W-1: the city's activity buttons, laid out by the patched sortBtnPosHdr on
# scenes of three widths. Buttons are 100 wide (106 apart) in btnSp at x 100;
# the right-hand column covers the last 102 of the scene.
CITY_SIM = r"""
g_class.FunctionType = {OPEN_FUND_TYPE = 70010, SEVEN_LOGIN_TYPE = 10410, Seven_Activity = 10610,
    DISCOUNT_TYPE = 70020, CARD = 90010}
local Panel = loadfile(PANEL)()
for _, width in ipairs({1200, 1280, 1520}) do
    g_gameManager = {winSize = {width = width, height = 720},
        getLeftTopPos = function() return {x = 0, y = 720} end}
    local p = setmetatable({btnAry = {}, btnNameAry = {}, functionAry = {}}, {__index = Panel})
    -- the rich copy's 14 activity buttons; 90010 (Card Master) sorts last
    local ids = {10100, 20100, 10180, 10650, 10050, 90090, 90140, 90270, 90100, 90060, 90010,
        10610, 70010, 90120}
    for i, id in ipairs(ids) do
        local b = {funId = id}
        function b:setPosition(pos) self.x, self.y = pos.x, pos.y end
        p.btnAry[i], p.btnNameAry[i], p.functionAry[i] = b, id, id
    end
    p:sortBtnPosHdr(true)
    local out = {}
    for _, b in ipairs(p.btnAry) do out[#out + 1] = b.funId .. "@" .. b.x .. "," .. b.y end
    io.write(width, " ", table.concat(out, " "), "\n")
end
"""


def _city_layout(assets: Path) -> dict[int, list[tuple[int, int, int]]]:
    rel = "scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua"
    out = run_lua(f'PANEL = "{lua_path(assets / rel)}"\n' + CITY_SIM)
    layout = {}
    for line in out.splitlines():
        width, *buttons = line.split(" ")
        rows = []
        for b in buttons:
            fun, pos = b.split("@")
            x, y = pos.split(",")
            rows.append((int(fun), int(float(x)), int(float(y))))
        layout[int(width)] = rows
    return layout


def test_w1_stock_city_row_runs_under_the_right_column(assets: Path) -> None:
    # stock: 4 in row 1, the other 10 in row 2 up to x 108 + 106 * 9 = 1062
    layout = _city_layout(assets)
    for width in (1200, 1280):
        right_edges = [100 + x + 50 for _, x, _ in layout[width]]
        assert max(right_edges) > width - 102


def test_w1_city_buttons_stay_clear_of_the_right_column(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    layout = _city_layout(assets)
    stock_rows = {1: 720 - 136, 2: 720 - 236}
    for width, buttons in layout.items():
        assert len(buttons) == 14
        # every button ends left of the column, and no two share a slot
        assert all(100 + x + 50 <= width - 102 - 8 for _, x, _ in buttons)
        assert len({(x, y) for _, x, y in buttons}) == 14
        # the first four keep row 1; row 2 keeps its order and spacing
        assert [(x, y) for _, x, y in buttons[:4]] == [(214 + 106 * i, stock_rows[1])
                                                       for i in range(4)]
        row2 = [x for _, x, y in buttons[4:] if y == stock_rows[2]]
        assert row2 == [108 + 106 * i for i in range(len(row2))]
    # Card Master (sorted last) is the one that moves at 1280: right of row 1's four
    assert layout[1280][-1][1:] == (214 + 106 * 4, stock_rows[1])
    assert sum(1 for _, _, y in layout[1280] if y == stock_rows[2]) == 9
    assert sum(1 for _, _, y in layout[1200] if y == stock_rows[2]) == 8
    # 2280 x 1080 (a 1520-wide scene): everything fit, nothing moves
    assert [(x, y) for _, x, y in layout[1520]] == (
        [(214 + 106 * i, stock_rows[1]) for i in range(4)]
        + [(108 + 106 * i, stock_rows[2]) for i in range(10)])


# A label stand-in for the W-2 / W-7 / W-8 layouts: text width = 12 per
# character, anchors and scale recorded.
LABEL_SIM = r"""
Label = {}
Label.__index = Label
function newLabel(text, x)
    return setmetatable({text = text, x = x, ax = 0.5, scale = 1}, Label)
end
function Label:getString() return self.text end
function Label:getContentSize() return {width = 12 * #self.text, height = 30} end
function Label:setAnchorPoint(p) self.ax = p.x end
function Label:setPositionX(x) self.x = x end
function Label:setScale(k) self.scale = k end
function Label:left() return self.x - self.ax * self:getContentSize().width * self.scale end
function Label:right() return self:left() + self:getContentSize().width * self.scale end
"""


def _patched_block(patch: Patch) -> str:
    """The Lua the patch adds after its anchor."""
    assert patch.new.startswith(patch.old)
    return patch.new[len(patch.old):]


def test_w2_arena_labels_end_before_their_values() -> None:
    patch = next(p for p in ui_world.PATCHES if p.relpath == ui_world.ARENA_INFO)
    out = run_lua(LABEL_SIM + r"""
local stc1, stc2, stc3 = newLabel("Rank: ", 251), newLabel("Power:", 251), newLabel("Attempts Left: ", 185)
""" + _patched_block(patch) + r"""
for _, l in ipairs({stc1, stc2, stc3}) do io.write(string.format("%.1f %.1f\n", l:left(), l:right())) end
""")
    (r1, e1), (r2, e2), (r3, e3) = [map(float, line.split()) for line in out.splitlines()]
    # each ends 4 before its value (277, 277, 233) and starts inside its room
    assert (e1, e2, e3) == (273.0, 273.0, 229.0)
    assert r1 >= 214 - 0.01 and r2 >= 214 - 0.01 and r3 >= 80 - 0.01


def test_w2_chinese_labels_keep_the_stock_layout() -> None:
    patch = next(p for p in ui_world.PATCHES if p.relpath == ui_world.ARENA_INFO)
    out = run_lua(LABEL_SIM + 'local stc1, stc2, stc3 = newLabel("排名：", 251), '
                  'newLabel("战力：", 251), newLabel("剩余次数：", 185)\n'
                  + _patched_block(patch)
                  + 'io.write(stc1.x, " ", stc1.ax, " ", stc1.scale, " ", stc3.x, " ", '
                  'stc3.ax, "\\n")\n')
    assert out.split() == ["251", "0.5", "1", "185", "0.5"]


def test_w8_angel_trial_footer_values_follow_their_labels() -> None:
    patch = next(p for p in ui_world.PATCHES if p.relpath == ui_world.ANGEL_TRIAL_RANK)
    out = run_lua(LABEL_SIM + r"""
local rankStc, markStc, starStc = newLabel("My Rank:", 83), newLabel("Points: ", 295), newLabel("Stars:", 457)
local self = {rankTfd = newLabel("1", 206), markTfd = newLabel("0", 360), starTfd = newLabel("0", 524)}
for _, l in ipairs({rankStc, markStc, starStc, self.rankTfd, self.markTfd, self.starTfd}) do l.ax = 0 end
""" + _patched_block(patch) + r"""
for _, l in ipairs({rankStc, self.rankTfd, markStc, self.markTfd, starStc, self.starTfd}) do
    io.write(l:left(), " ", l:right(), "\n")
end
""")
    spans = [tuple(map(float, line.split())) for line in out.splitlines()]
    # left to right, never overlapping, labels no further left than stock
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:]))
    assert spans[0][0] == 83 and spans[2][0] >= 295 and spans[4][0] >= 457
    # the row ends before the Ranking Info button (x 681, about 150 wide)
    assert spans[-1][1] < 681 - 75


def test_w19_card_master_dates_read_day_month_year(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    tools = _text(assets / ui_world.MM_TOOLS)
    start = tools.index("function MMTools:getFullTimeStr(time)")
    body = tools[start:tools.index("\nend\n", start) + 5]
    out = run_lua("MMTools = {}\n"
                  "g_timeManager = {getDate2 = function(_, t) return "
                  "{year = 2026, month = 12, day = 14, hour = 5, min = 0, sec = 0} end}\n"
                  + body + 'io.write(MMTools:getFullTimeStr(0), "\\n")\n')
    assert out.strip() == "14-12-2026 05:00:00"


def test_w24_skip_button_keeps_its_stock_place_on_a_1200_wide_scene() -> None:
    patch = next(p for p in ui_world.PATCHES if p.relpath == ui_world.GUIDE_BATTLE)
    block = patch.new
    out = run_lua(r"""
g_gameManager = {sceneHeight = 720}
local placed
local self = {passBtn = {setPosition = function(_, pos) placed = pos end}}
for _, width in ipairs({1200, 1280, 1520}) do
    local battleUI = {timePanel = {getPositionX = function() return width - 220 end}}
""" + block + r"""
    io.write(placed.x, " ")
end
local battleUI = nil
""" + block + r"""
io.write(placed.x, "\n")
""")
    # stock 1140 on 1200; then the timer's right side; no battle UI: stock
    assert out.split() == ["1140", "1220", "1460", "1140"]


# W-26 / W-27: the wheel ranking's createListView under a fake engine; the
# cell builder is run for the run 38a rows (score 50 after a long bot name).
WHEEL_SIM = r"""
local function node()
    return setmetatable({}, {__index = function() return noop end})
end
g_class.MMCCSNormalLayer = {new = node}
g_class.MMWidget = {new = function()
    local w = node(); w.kids = {}
    w.addNode = function(self, l) self.kids[#self.kids + 1] = l end
    return w
end}
local list = node()
list.setCellSize = function(_, s) list.cell = s end
list.createCellFunc = function(_, f) list.make = f end
g_cocoGUI_creator = {createListView = function() return list end,
    createMMLabel = function(_, text, size)
        local l = {text = tostring(text), scale = 1}
        l.getContentSize = function() return {width = 15 * #l.text, height = 33} end  -- 24 pt glyph plus 2 of stroke
        l.setPosition = function(self, p) self.x = p.x end
        l.setScale = function(self, k) self.scale = k end
        return l
    end}
local Panel = loadfile(PANEL)()
local p = setmetatable({rankingNode = node()}, {__index = Panel})
p:createListView()
io.write(list.cell.height, "\n")
for _, row in ipairs({{rank = 4, nickname = "Cerberus 4", score = 50},
                      {rank = 5, nickname = "Lightwing Seraph 5", score = 50}}) do
    local box = list.make(1, row)
    local name, score = box.kids[2], box.kids[3]
    local nameRight = name.x + name:getContentSize().width * name.scale / 2
    local scoreLeft = score.x - score:getContentSize().width / 2
    io.write(string.format("%.3f %d\n", name.scale, nameRight < scoreLeft and 1 or 0))
end
"""


@pytest.mark.parametrize("wheel", ["luckTurntable", "luckTurntable2"])
def test_w26_w27_wheel_ranking_names_end_before_the_score_and_five_rows_fit(
        assets: Path, wheel: str) -> None:
    rel = f"scripts/app/game/view/ui/{wheel}/LuckyRankingPanel.lua"
    stock = run_lua(f'PANEL = "{lua_path(assets / rel)}"\n' + WHEEL_SIM).split("\n")
    # stock: 40-high rows in the 195-high list, the long name runs into "50"
    assert stock[0] == "40" and stock[2] == "1.000 0"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f'PANEL = "{lua_path(assets / rel)}"\n' + WHEEL_SIM).split("\n")
    assert int(out[0]) * 5 <= 195
    assert out[1] == "1.000 1"            # a short name keeps its size
    scale, clear = out[2].split()
    assert float(scale) < 1 and clear == "1"


def test_w28_cap_width_scales_long_english_labels_and_refits_after_set_string() -> None:
    out = run_lua(ui_world._CAP_WIDTH + r"""
local function label(text)
    local l = {text = text, scale = 1}
    function l:getString() return self.text end
    function l:setString(t) self.text = t end
    function l:getContentSize() return {width = 12 * #self.text, height = 30} end
    function l:setScale(k) self.scale = k end
    return l
end
local a = LOA_capWidth(label("Demon Lord's Catacombs"), 132)   -- 264 wide
local b = LOA_capWidth(label("Medusa 2"), 132)                 -- fits
local c = LOA_capWidth(label("排名"), 10)                       -- Chinese: stock
local d = LOA_capWidth(label("Wide text here"), -5)            -- no room known: stock
io.write(a.scale, " ", b.scale, " ", c.scale, " ", d.scale, "\n")
a:setString("Short")                                             -- refit after a later set
b:setString("Lightwing Seraph 5 of the Long Name")
io.write(a.scale, " ", string.format("%.3f", b.scale), "\n")
""")
    first, second = out.splitlines()
    assert first.split() == ["0.5", "1", "1", "1"]
    assert second.split() == ["1", f"{132 / (12 * 35):.3f}"]


# ---- Final fix wave (fz, 15-12-2026) ----

def _patch(relpath_end: str, tag: str) -> Patch:
    return next(p for p in ui_world.PATCHES
                if p.relpath.endswith(relpath_end) and f"({tag})" in p.new)


# A label for LOA_capWidth: text width = 12 per character, anchor and scale kept.
CAP_LABEL_SIM = ui_world._CAP_WIDTH + LABEL_SIM + r"""
function Label:setString(t) self.text = t end
function Label:setPosition(p) self.x = p.x end
function ccp(x, y) return {x = x, y = y} end
"""


@pytest.mark.parametrize(("path", "tag", "key", "text", "centre", "room"), [
    ("arena/CdPanel.lua", "W-44", "d00100", "Cooldown", 190, (114, 269)),
    ("highArena/CdPanel.lua", "W-45", "f00235", "Challenge on Cooldown", 245, (158, 343)),
])
def test_w44_w45_cooldown_line_stays_left_of_the_first_card(
        path: str, tag: str, key: str, text: str, centre: int, room: tuple[int, int]) -> None:
    block = _patched_block(_patch(path, tag))
    out = run_lua(CAP_LABEL_SIM + f'g_lan = {{getTxt = function() return "{text}" end}}\n'
                  'local self = {stc2 = newLabel("", 136)}\n' + block
                  + f'self.stc2:setString("{text}")\n'
                  'io.write(self.stc2:left(), " ", self.stc2:right())\n')
    left, right = map(float, out.split())
    assert room[0] <= left and right <= room[1]
    assert abs((left + right) / 2 - centre) < 0.01


def test_w44_chinese_cooldown_keeps_the_stock_place() -> None:
    block = _patched_block(_patch("arena/CdPanel.lua", "W-44"))
    out = run_lua(CAP_LABEL_SIM + 'g_lan = {getTxt = function() return "冷却时间" end}\n'
                  'local self = {stc2 = newLabel("", 136)}\nself.stc2.ax = 0\n' + block
                  + 'io.write(self.stc2.x, " ", self.stc2.ax)\n')
    assert out.split() == ["136", "0"]


def test_w46_wonderful_window_puts_the_privilege_card_tab_last(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    ui = _text(assets / "scripts/app/game/view/ui/WonderfulActivityUI2.lua")
    assert "table.insert(data.activitys,rechangeCardData)" in ui
    assert "table.insert(data.activitys,1,rechangeCardData)" not in ui
    tabs = _text(assets / "scripts/app/game/view/ui/wonderfulactivity2/WonderfulActTabPanel.lua")
    start = tabs.index("function WonderfulActTabPanel:isHaveRedPoint")
    body = tabs[start:tabs.index("\nend\n", start) + 5]
    out = run_lua("WonderfulActTabPanel = {}\ntoint = tonumber\n" + body
                  + "io.write(tostring(WonderfulActTabPanel:isHaveRedPoint({}, 99999)), ' ',"
                  " tostring(WonderfulActTabPanel:isHaveRedPoint({{is_convert = false, status = 1}}, 7)))\n")
    # the card tab no longer claims a red dot; a real claimable activity still does
    assert out.split() == ["false", "true"]


BUBBLE_SIM = r"""
FaceType = {RIGHT = 1}
BattleDefine = {side = "side", SideDefender = 2}
function ccp(x, y) return {x = x, y = y} end
local screenW = 1280
CCDirector = {sharedDirector = function() return {getWinSize = function() return {width = screenW} end} end}
local bubble = {}
function bubble:show(parent, message, x, y) self.x, self.y = x, y; return 2 end
function bubble:getPositionX() return self.x end
function bubble:getPositionY() return self.y end
function bubble:setPositionX(x) self.x = x end
bubble.bg = {getContentSize = function() return {width = 230} end}
MMChatBubble = {new = function() return bubble end}
BattleRole = {}
""" + "\n"


def _bubble_world_span(assets: Path, role_x: float, flip: int) -> tuple[float, float, float]:
    rel = "scripts/app/game/view/scenes/battleScene/element/BattleRole.lua"
    src = _text(assets / rel)
    start = src.index("function BattleRole:talk(")
    body = src[start:src.index("\nend\n", start) + 5]
    out = run_lua(BUBBLE_SIM + body + f"""
local role = {{faceType = {1 if flip == 1 else 2}, data = {{getValue = function() return 2 end}}}}
setmetatable(role, {{__index = BattleRole}})
function role:getHeadPos() return 0, 150 end
-- the role's node: at x {role_x}, flipped when facing left
function role:convertToWorldSpace(p) return ccp({role_x} + {flip} * p.x, 300 + p.y) end
local delay = role:talk("I've had enough of playing with you")
local cx = {role_x} + {flip} * bubble.x
io.write(delay, " ", cx - 115, " ", cx + 115)
""")
    d, left, right = map(float, out.split())
    return d, left, right


def test_w73_battle_bubble_stays_on_screen(assets: Path) -> None:
    # stock: a speaker at the right edge pushes its bubble off screen
    _, _, right = _bubble_world_span(assets, 1250, -1)
    assert right > 1280
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    for role_x, flip in ((1250, -1), (1250, 1), (20, 1), (640, -1)):
        delay, left, right = _bubble_world_span(assets, role_x, flip)
        assert delay == 2
        assert left >= 8 - 0.01 and right <= 1280 - 8 + 0.01
    # a bubble with room keeps its stock place (facing left: 30 right of the role)
    _, left, right = _bubble_world_span(assets, 640, -1)
    assert (left + right) / 2 == 670


@pytest.mark.parametrize(("text", "expected"), [
    ("Rewards will be sent by mail", "Coins added to your account"),
    ("奖励将通过邮件发放", "奖励将通过邮件发放"),
])
def test_w74_ancient_arena_best_rank_popup_says_the_coins_are_paid(text: str, expected: str) -> None:
    patch = _patch("highArena/TopArenaNewBestRankPanel.lua", "W-74")
    out = run_lua(f'g_lan = {{getTxt = function() return "{text}" end}}\n'
                  "local shown\nlocal infoStc = {setString = function(_, t) shown = t end}\n"
                  + patch.new + "io.write(shown)\n")
    assert out == expected
    # only this popup's line changes; the shared key d00097 is not patched
    assert not any("d00097 =" in p.new for p in ui_world.PATCHES)


GUIDE_HINT_SIM = r"""
function ccp(x, y) return {x = x, y = y} end
CCDirector = {sharedDirector = function() return {getWinSize = function()
    return {width = 1280, height = 720} end} end}
g_lan = {getTxt = function() return "Please tap as the guide shows" end}
local got = "none"
g_alertManager = {floatMsg = function(_, text, color, pos)
    got = pos and (pos.x .. " " .. pos.y) or "stock" end}
local function run(self)
"""


@pytest.mark.parametrize(("panel_y", "expected"), [
    (None, "stock"),            # no talk panel: floatMsg's own place
    (503, "640 313"),           # t3-10: plate at 373, hint 60 below it
    (150, "640 300"),           # plate at 20: hint above the portrait
    (500, "640 310"),
])
def test_w75_guide_hint_clears_the_speaker_plate(panel_y: int | None, expected: str) -> None:
    patch = _patch("NewGuideManager.lua", "W-75")
    panel = ("nil" if panel_y is None else
             f"{{convertToWorldSpace = function(_, p) return ccp(640 + p.x, {panel_y} + p.y) end}}")
    out = run_lua(GUIDE_HINT_SIM + patch.new + "end\n"
                  f"run({{talkPanel = {panel}}})\nio.write(got)\n")
    assert out == expected


@pytest.mark.parametrize(("lua_text", "expected"), [
    (r'"Re\nward\nEx\nchange"', "Reward|Exchange"),   # x15001 as shipped
    (r'"Sum\nmon"', "Summon"),                         # x15002
    (r'"My\nCa\nrd\ns"', "My|Cards"),                  # x15003
    (r'"Reward\nExchange"', "Reward|Exchange"),        # already whole words: unchanged
    (r'"Summon"', "Summon"),
])
def test_w70_card_master_tab_titles_break_only_between_words(lua_text: str, expected: str) -> None:
    patch = next(p for p in ui_world.PATCHES
                 if p.relpath.endswith("CardUI.lua") and "loaTab:gsub" in p.new)
    line = next(ln for ln in patch.new.splitlines() if "loaTab:gsub" in ln).strip()
    out = run_lua(f"local loaNode = true\nlocal loaTab = {lua_text}\n{line}\n"
                  'io.write((loaTab:gsub(string.char(10), "|")))\n')
    assert out == expected


def test_w76_peak_stage_time_starts_right_of_the_register_button() -> None:
    patch = _patch("CSPVPMineDefence.lua", "W-76")
    # panel 1040 wide (frame `peak`: 125-1165), button 144 wide centred on 520;
    # 12 px per character makes the line 324 wide
    out = run_lua(CAP_LABEL_SIM + "g_colorManager = {}\n"
                  "local self = {panelSize = {width = 1040}, "
                  "timeLabel = newLabel('', 700)}\n"
                  "function self:addChild() end\n"
                  "self.timeLabel.setColor = function() end\n"
                  + patch.new
                  + "self.timeLabel:setString('Group Stage starts at 14:30')\n"
                  "io.write(self.timeLabel:left(), ' ', self.timeLabel:right())\n")
    left, right = map(float, out.split())
    assert left >= 520 + 72 + 8 and right <= 1040 - 30


@pytest.mark.parametrize(("text", "expected"), [
    # run 40: the box is the ~40-high cyan strip, 480 wide (between the names),
    # base size 14 so patch 12 wraps and shrinks into it
    ("Earn Merit from Island Conquest and Academy donations.", "480 40 14 Earn Merit"),
    ("骑士", "none"),          # Chinese: stock label, no box
])
def test_w42_merit_tip_box_is_the_cyan_strip(text: str, expected: str) -> None:
    patch = _patch("sociaty/SociatyBanneretUI.lua", "W-42")
    out = run_lua(
        f'g_lan = {{getTxt = function() return "{text}" end}}\n'
        "function ccp(x, y) return {x = x, y = y} end\n"
        "function CCSize(w, h) return {width = w, height = h} end\n"
        "kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter = 1, 1\n"
        "local box, shown, size = nil, nil, nil\n"
        "local self = {tipBg = {getContentSize = function() return {width = 728, height = 56} end},\n"
        "    tipTxt = {setPosition = function() end,\n"
        "        setDimensions = function(_, s) box = s end,\n"
        "        setFontSize = function(_, n) size = n end,\n"
        "        setHorizontalAlignment = function() end, setVerticalAlignment = function() end,\n"
        "        setString = function(_, t) shown = t end}}\n"
        + patch.new
        + "io.write(box and (box.width .. ' ' .. box.height .. ' ' .. size .. ' ' .. shown:sub(1, 10))"
        " or 'none')\n")
    assert out == expected


def test_w42_every_merit_tip_fits_the_strip_through_patch_12() -> None:
    # patch 12's hook on the fake engine of tests/test_english_text_hook.py
    # (glyph = size / 2 wide, line = size high): each tip takes the
    # multi-line path and its block fits the 40-high strip
    from client.build_assets import ENGLISH_TEXT_HOOK
    from tests.test_english_text_hook import FAKE_ENGINE
    tips = ["Earn Merit from Island Conquest and Academy donations. "
            "Merit is used to raise your Noble Rank.",
            "Raise your rank of nobility for more privileges and generous daily rewards.",
            "The higher your VIP level, the stronger certain Title effects become."]
    patch = _patch("sociaty/SociatyBanneretUI.lua", "W-42")
    for tip in tips:
        lua = (FAKE_ENGINE + ENGLISH_TEXT_HOOK
               + "function CCLabelTTF:setDimensions(d) self.dims = d end\n"
               "function CCLabelTTF:setHorizontalAlignment() end\n"
               "function CCLabelTTF:setVerticalAlignment() end\n"
               "function CCLabelTTF:setPosition() end\n"
               "kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter = 1, 1\n"
               f'g_lan = {{getTxt = function() return "{tip}" end}}\n'
               "local self = {tipBg = {getContentSize = function() return {width = 728, height = 56} end},\n"
               '    tipTxt = CCLabelTTF:create("x", DEFAULT_TEXT_FONT, 22)}\n'
               + patch.new
               + "local s = self.tipTxt:getContentSize()\n"
               "io.write(s.width, ' ', s.height, ' ', self.tipTxt.fs)\n")
        proc = subprocess.run(["luajit", "-"], input=lua, capture_output=True, text=True,
                              encoding="utf-8")
        assert proc.returncode == 0, proc.stderr
        w, h, size = map(float, proc.stdout.split())
        assert w <= 480 and h <= 40 and size >= 12, (tip, w, h, size)


@pytest.mark.parametrize(("title", "status", "chinese"), [
    ("until reset", "Claimable after clearing", False),
    ("后重置", "通关后可领取", True),
])
def test_w78_vault_chest_countdown_ends_before_the_status(title: str, status: str, chinese: bool) -> None:
    patch = _patch("GVEChapterAwardUI.lua", "W-78")
    block = patch.new.split("    self.cdLabel=")[0]
    out = run_lua(
        "DEFAULT_TEXT_FONT = 'f'\n"
        "CCLabelTTF = {create = function(_, s, f, n) return {getContentSize = function()\n"
        "    return {width = #s * n / 2} end} end}\n"
        f'local T = {{x10011 = "{title}", x10014 = "{status}"}}\n'
        "g_lan = {getTxt = function(_, k) return T[k] end}\n"
        "local centerX = 640\n" + block
        + "io.write(loaCdX)\n")
    x = float(out)
    if chinese:
        assert x == 640 - 75
    else:
        title_w = len(title) * 12 + 2 * len(title)
        status_w = len(status) * 11 + 2 * len(status)
        # time ends at x, "until reset" follows, the status (centred on 750) starts 16 later
        assert x + title_w + 16 <= 640 + 110 - status_w / 2 + 0.01


def test_w79_long_peak_captions_wrap_under_their_button() -> None:
    patch = _patch("panelFinals/CSPVPFinals.lua", "W-79")
    out = run_lua(
        "function CCSize(w, h) return {width = w, height = h} end\n"
        "kCCTextAlignmentCenter = 1\n"
        "local function label(t)\n"
        "    local l = {text = t}\n"
        "    function l:getContentSize() return {width = 17 * #self.text} end\n"
        "    function l:setPosition(p) self.y = p.y end\n"
        "    function l:setPositionY(y) self.y = y end\n"
        "    function l:setDimensions(d) self.dims = d end\n"
        "    function l:setHorizontalAlignment() end\n"
        "    function l:setString(s) self.text = s end\n"
        "    function l:setAnchorPoint(p) self.ay = p.y end\n"
        "    return l\n"
        "end\n"
        "local res = {}\n"
        "for _, showName in ipairs({'Chest Preview', 'Shop'}) do\n"
        "    local pos = ccp(830, 560)\n"
        "    local tempLabel = label(showName)\n"
        + patch.new.replace("\t\t", "    ")
        + "    res[#res + 1] = showName .. '=' .. (tempLabel.dims and (tempLabel.dims.width .. 'x'\n"
        "        .. tempLabel.dims.height .. '@' .. tempLabel.y .. '/' .. tempLabel.ay) or ('one@' .. tempLabel.y))\n"
        "end\n"
        "io.write(table.concat(res, ' '))\n")
    assert out == "Chest Preview=146x84@524/1 Shop=one@505"
