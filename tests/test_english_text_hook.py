"""Patch 12: the English text-layout hook, run under luajit with a fake engine.

The fake CCLabelTTF measures 10 px per character at size 20 (scaled by size)
and 20 px line height, so the expected wraps can be worked out by hand.
"""

import shutil
import subprocess

import pytest

from client.build_assets import ENGLISH_TEXT_HOOK, PATCHES

pytestmark = pytest.mark.skipif(shutil.which("luajit") is None, reason="luajit not installed")

FAKE_ENGINE = r"""
DEFAULT_TEXT_FONT = "msyh.ttf"; DEFAULT_TEXT_SIZE = 20
LOA_TEXT_STROKE_PAD = 0
local function size(w, h) return {width = w, height = h} end
CCSize = size
function ccp(x, y) return {x = x, y = y} end
CCLabelTTF = {}
CCLabelTTF.__index = CCLabelTTF
function CCLabelTTF.create(cls, text, font, fs, dims)
    local o = setmetatable({text = text, font = font, fs = fs, dims = dims}, CCLabelTTF)
    return o
end
function CCLabelTTF:getContentSize()
    local longest, lines = 0, 0
    for line in (self.text .. "\n"):gmatch("(.-)\n") do
        lines = lines + 1
        if #line > longest then longest = #line end
    end
    return size(longest * self.fs / 2, lines * self.fs)
end
function CCLabelTTF:getDimensions() return self.dims or size(0, 0) end
function CCLabelTTF:getFontSize() return self.fs end
function CCLabelTTF:getFontName() return self.font end
function CCLabelTTF:setFontSize(s) self.fs = s end
function CCLabelTTF:setString(t) self.text = t end
function CCLabelTTF:setRotation(r) self.rot = r end
function CCLabelTTF:setAnchorPoint(p) self.anchor = p end
Label = {}
Label.__index = Label
function Label.create(cls) return setmetatable({}, Label) end
function Label:setText(t) self.text = t end
function Label:setFontSize(s) self.fs = s end
function Label:setTextAreaSize(s) self.area = s end
"""


def run(lua: str, engine: str = "") -> str:
    script = FAKE_ENGINE + engine + ENGLISH_TEXT_HOOK + lua
    proc = subprocess.run(["luajit", "-"], input=script, capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_patch_12_puts_the_hook_before_the_gui_creator():
    (patch,) = [p for p in PATCHES if p.relpath.endswith("MMGUICreator.lua")]
    assert patch.new == ENGLISH_TEXT_HOOK + patch.old


def test_english_wraps_on_spaces_not_inside_words():
    out = run(
        'local l = CCLabelTTF:create("Tap here to summon an Angel", "f", 20, {width = 120, height = 200})\n'
        "io.write(l.text)"
    )
    # 10 px per char, limit 103.2 px: "Tap here" | "to summon" | "an Angel"
    assert out == "Tap here\nto summon\nan Angel"


def test_chinese_is_left_to_the_engine():
    out = run(
        'local l = CCLabelTTF:create("点击这里召唤女神", "f", 20, {width = 40, height = 200})\n'
        "io.write(l.text, ' ', l.fs)"
    )
    assert out == "点击这里召唤女神 20"


def test_a_word_wider_than_the_area_shrinks_the_font():
    out = run(
        'local l = CCLabelTTF:create("Breakthrough", "f", 24, {width = 100, height = 40})\n'
        "io.write(l.text, ' ', l.fs)"
    )
    # one-line box (40 < 1.8 * 24): 144 px at 24 onto 86 px -> floor(24 * 86 / 144) = 14
    assert out == "Breakthrough 14"


def test_a_tall_narrow_tab_is_turned_sideways():
    out = run(
        'local l = CCLabelTTF:create("Equip", "f", 24, {width = 33, height = 80})\n'
        "l:setAnchorPoint(ccp(1, 0.5))\n"
        "io.write(l.text, ' ', l.fs, ' ', l.rot, ' ', l.dims.width, 'x', l.dims.height,"
        " ' ', l.anchor.x, ',', l.anchor.y)"
    )
    # "Equip" is 60 px at 24 > 33: laid out 80 x 33, turned 90, anchor (1, .5) -> (.5, 1)
    assert out == "Equip 24 90 80x33 0.5,1"


def test_a_tall_tab_whose_word_fits_stays_upright():
    out = run(
        'local l = CCLabelTTF:create("Go", "f", 24, {width = 33, height = 80})\n'
        "io.write(tostring(l.rot))"
    )
    assert out == "nil"


def test_too_many_lines_shrink_until_they_fit_the_height():
    out = run(
        'local l = CCLabelTTF:create("aaaa bbbb cccc dddd", "f", 20, {width = 60, height = 45})\n'
        "io.write(l.fs)"
    )
    # 20: 4 lines * 20 = 80 > 49.5; 19..: still 4 lines until width allows two
    # words per line (9 chars * s/2 <= 57 -> s <= 12) -> 12 is the floor anyway
    assert out == "12"


def test_set_string_rewraps_from_the_original_size():
    out = run(
        'local l = CCLabelTTF:create("x", "f", 20, {width = 120, height = 200})\n'
        'l:setString("Breakthroughs everywhere")\n'
        "local a = l.fs\n"
        'l:setString("Short one")\n'
        "io.write(a, ' ', l.fs, ' ', l.text)"
    )
    # "Breakthroughs" (130 px) > 103.2 px -> 15; the next text starts again from 20
    assert out == "15 20 Short one"


def test_label_widget_wraps_once_the_area_is_known():
    out = run(
        "local l = Label:create()\n"
        'l:setText("Answering the call of the Princess")\n'
        "l:setFontSize(20)\n"
        "l:setTextAreaSize({width = 160, height = 200})\n"
        "io.write(l.text)"
    )
    assert out == "Answering the\ncall of the\nPrincess"


def test_existing_line_breaks_and_indent_are_kept():
    out = run(
        'local l = CCLabelTTF:create("Rules:\\n  i. one two", "f", 20, {width = 300, height = 200})\n'
        "io.write(l.text)"
    )
    assert out == "Rules:\n  i. one two"


# The engine draws a label again only when its text or its box changes: a new
# font size alone is kept for the next drawing. "drawn" is what is on screen.
LAZY_ENGINE = r"""
local function draw(self) self.drawn = {text = self.text, fs = self.fs} end
local create = CCLabelTTF.create
function CCLabelTTF.create(...) local l = create(...); draw(l); return l end
function CCLabelTTF:getString() return self.text end
function CCLabelTTF:setString(t) if t ~= self.text then self.text = t; draw(self) end end
function Label.create(cls) return setmetatable({fs = 20}, Label) end
function Label:setText(t) if t ~= self.text then self.text = t; draw(self) end end
function Label:setTextAreaSize(s) self.area = s; draw(self) end
"""


def test_a_label_refitted_to_a_narrower_box_is_drawn_at_its_new_size():
    # T-154: the mail subject is fitted to the stock 360 box, then patch 25
    # narrows the box to about 298; the engine drew the new box at the old
    # size and broke "Arena Daily Points Rewa|rd" inside the word.
    out = run(
        "local l = Label:create()\n"
        'l:setText("Arena Daily Points Reward")\n'
        "l:setFontSize(28)\n"
        "l:setTextAreaSize({width = 360, height = 40})\n"
        "local first = l.drawn.fs\n"
        "l:setTextAreaSize({width = 298, height = 40})\n"
        "io.write(first, ' ', l.drawn.fs, ' ', l.drawn.text)",
        LAZY_ENGINE,
    )
    # one-line box: 350 px at 28; onto 309.6 -> 24, onto 256.28 -> 20
    assert out == "24 20 Arena Daily Points Reward"


def test_a_ttf_label_whose_size_changes_but_not_its_text_is_drawn_again():
    # G-3 sets the same text again once a label gets its box.
    out = run(
        'local l = CCLabelTTF:create("Arena Daily Points Reward", "f", 28)\n'
        "l.dims = {width = 298, height = 40}\n"
        "l:setString(l:getString())\n"
        "io.write(l.drawn.fs, ' ', l.drawn.text)",
        LAZY_ENGINE,
    )
    assert out == "20 Arena Daily Points Reward"


def test_the_height_of_several_lines_is_measured_as_the_engine_spaces_them():
    # T-141: a multi-line label is spaced wider than one line's height, so
    # n x one line let the last line of the mercenary note fall off its box.
    out = run(
        'local l = CCLabelTTF:create("aaaa bbbb cccc", "f", 20, {width = 100, height = 75})\n'
        "io.write(l.fs, ' ', l.text)",
        r"""
function CCLabelTTF:getContentSize()
    local longest, lines = 0, 0
    for line in (self.text .. "\n"):gmatch("(.-)\n") do
        lines = lines + 1
        if #line > longest then longest = #line end
    end
    return size(longest * self.fs / 2, self.fs + (lines - 1) * 1.5 * self.fs)
end
""",
    )
    # 20: three lines take 80 > 75; 19: "aaaa bbbb" is 85.5 <= 86, two lines 47.5
    assert out == "19 aaaa bbbb\ncccc"


def test_a_one_line_box_whose_text_does_not_fit_even_at_the_minimum_breaks_on_spaces():
    # run 39 `g-merit-tip`: a 75-character tip in a 388 x 46 box is one line
    # at the minimum size 12 and still wider than the box, so the engine broke
    # it inside words ("a/nd"); patch 12 now breaks it on spaces itself.
    out = run(
        'local l = CCLabelTTF:create("aaaa bbbb cccc dddd eeee ffff", "f", 40, {width = 100, height = 40})\n'
        "io.write(l.fs, ' ', l.text)"
    )
    # one line at 40 is 580 wide; floor(40 * 86 / 580) = 5 -> the minimum 12:
    # 174 > 86 -> wrapped within 86 at 12 (6 px a character, 14 characters)
    assert out == "12 aaaa bbbb cccc\ndddd eeee ffff"


def test_a_one_line_box_that_fits_at_a_smaller_size_stays_one_line():
    out = run(
        'local l = CCLabelTTF:create("aaaa bbbb", "f", 40, {width = 200, height = 40})\n'
        "io.write(l.fs, ' ', l.text)"
    )
    # 180 at 40 onto 172 -> floor(40 * 172 / 180) = 38, one line
    assert out == "38 aaaa bbbb"


def test_a_label_given_a_new_font_size_is_drawn_at_it():
    # run 39 `story10`: G-20 lowers the speaker name's size with setFontSize
    # after setText; the engine kept drawing the old size.
    out = run(
        "local l = Label:create()\n"
        'l:setText("Princess")\n'
        "l:setFontSize(32)\n"
        "l:setTextAreaSize({width = 320, height = 56})\n"
        "l:setFontSize(26)\n"
        "io.write(l.drawn.fs, ' ', l.drawn.text)",
        LAZY_ENGINE,
    )
    assert out == "26 Princess"


def test_a_label_without_an_area_is_drawn_at_its_new_size_too():
    out = run(
        "local l = Label:create()\n"
        'l:setText("Princess")\n'
        "l:setFontSize(26)\n"
        "io.write(l.drawn.fs, ' ', l.drawn.text)",
        LAZY_ENGINE,
    )
    assert out == "26 Princess"


def test_the_mail_subject_that_fits_its_box_at_the_minimum_stays_on_one_line():
    # run 40 N40-04, a regression of 21e95b3: "Guild Vault Single-Run Score
    # Ranking" in the mail row's one-line box is wider than the box's 0.86
    # margin at the minimum size 12 but narrower than the box itself, so the
    # engine draws it on one line (run 39); it must not be broken on spaces.
    out = run(
        "local l = Label:create()\n"
        'l:setText("Guild Vault Single-Run Score Ranking")\n'
        "l:setFontSize(32)\n"
        "l:setTextAreaSize({width = 240, height = 56})\n"
        "io.write(l.fs, ' ', l.text)"
    )
    # one-line box (56 < 1.8 x 32); at 12 the 36 characters are 216: over
    # 0.86 x 240 = 206.4, inside 240
    assert out == "12 Guild Vault Single-Run Score Ranking"


def test_a_box_with_room_for_one_line_only_keeps_one_line_at_the_minimum():
    out = run(
        'local l = CCLabelTTF:create("aaaa bbbb cccc dddd eeee ffff", "f", 40, {width = 100, height = 20})\n'
        "io.write(l.fs, ' ', l.text)"
    )
    # 174 at 12 is wider than the box, but two lines (24) do not fit 20
    assert out == "12 aaaa bbbb cccc dddd eeee ffff"


# Run 41 (N41-04): the one-line rule on msyh.ttf's own advances ----------
#
# msyh.ttf advance per character (em fraction, from its hmtx table) and 2 px
# of outline per glyph, as patch 12 measures on the device; a line is 1.32
# of the size high.
MSYH_ENGINE = r"""
LOA_TEXT_STROKE_PAD = 2
local ADV = {
    [32]=0.2959,[33]=0.3125,[34]=0.4355,[35]=0.6382,[36]=0.5864,[37]=0.8896,[38]=0.8701,
    [39]=0.2563,[40]=0.334,[41]=0.334,[42]=0.4551,[43]=0.7417,[44]=0.2407,[45]=0.4326,
    [46]=0.2407,[47]=0.4272,[48]=0.5864,[49]=0.5864,[50]=0.5864,[51]=0.5864,[52]=0.5864,
    [53]=0.5864,[54]=0.5864,[55]=0.5864,[56]=0.5864,[57]=0.5864,[58]=0.2407,[59]=0.2407,
    [60]=0.7417,[61]=0.7417,[62]=0.7417,[63]=0.4829,[64]=1.0312,[65]=0.7036,[66]=0.6274,
    [67]=0.6689,[68]=0.7617,[69]=0.5498,[70]=0.5312,[71]=0.7437,[72]=0.7734,[73]=0.2939,
    [74]=0.396,[75]=0.6348,[76]=0.5132,[77]=0.9771,[78]=0.813,[79]=0.8149,[80]=0.6118,
    [81]=0.8149,[82]=0.6528,[83]=0.5771,[84]=0.5732,[85]=0.7466,[86]=0.6763,[87]=1.0176,
    [88]=0.645,[89]=0.6035,[90]=0.6201,[91]=0.334,[92]=0.416,[93]=0.334,[94]=0.7417,
    [95]=0.4482,[96]=0.2949,[97]=0.5527,[98]=0.6387,[99]=0.5015,[100]=0.6396,[101]=0.5674,
    [102]=0.3467,[103]=0.6396,[104]=0.6157,[105]=0.2661,[106]=0.2671,[107]=0.5444,
    [108]=0.2661,[109]=0.937,[110]=0.6162,[111]=0.6357,[112]=0.6387,[113]=0.6396,
    [114]=0.3818,[115]=0.4629,[116]=0.3726,[117]=0.6162,[118]=0.5249,[119]=0.7896,
    [120]=0.5068,[121]=0.5293,[122]=0.4917,[123]=0.334,[124]=0.269,[125]=0.334,[126]=0.7417,
}
function CCLabelTTF:getContentSize()
    local longest, lines = 0, 0
    for line in (self.text .. "\n"):gmatch("(.-)\n") do
        lines = lines + 1
        local w = 0
        for i = 1, #line do w = w + (ADV[line:byte(i)] or 0.6) * self.fs end
        if w > longest then longest = w end
    end
    return size(longest, lines * 1.32 * self.fs)
end
"""


def test_mail_subject_one_line_and_peak_recap_tab_two_lines():
    out = run(
        # the mail row: Label, 28, patch 25's box ends at x 530 (about 298 wide)
        "local m = Label:create()\n"
        'm:setText("Guild Vault Single-Run Score Ranking")\n'
        "m:setFontSize(28)\n"
        "m:setTextAreaSize({width = 298, height = 56})\n"
        # the peak tab: G-2's 130 x 42 box (the tab's face is about 135)
        'local p = CCLabelTTF:create("Last Season Recap", "f", 28, {width = 130, height = 42})\n'
        # the 150 box of run 41 kept it on one line, past the tab's face
        'local q = CCLabelTTF:create("Last Season Recap", "f", 28, {width = 150, height = 42})\n'
        "io.write(m.fs, '|', m.text, '|', p.fs, '|', p.text, '|', q.text)",
        MSYH_ENGINE,
    )
    assert out == ("12|Guild Vault Single-Run Score Ranking|12|Last Season\nRecap|"
                   "Last Season Recap")
