"""Client patches for shared widgets and everything else (G-n); see client/patches/__init__.py."""

from __future__ import annotations

from client.patch_type import Patch

GUI_CREATOR = "scripts/app/game/utils/MMGUICreator.lua"
UI = "scripts/app/game/view/ui/"

# G-1, narrow side tabs (run 38a T-026, T-044, T-061, T-118, T-176, T-186;
# T-004 on the hero window). A vertical tab's title is a label in a box about
# 30-40 wide and 80-200 tall (or 30 wide and open, cc.size(30, 0)), where
# Chinese stacks one glyph per line. Patch 12 turns such a label sideways
# when its box is at least twice as tall as wide, but it still lays the turned
# text out in the box: a word longer than the box at patch 12's minimum size
# 12 is broken by the engine ("Holy Glea|m", "Prev|ious"). Patch 19 fixed that
# for the hero window only, by dropping the box after the fit. The tab
# titles are built separately in every screen (no shared tab-label code), so
# this is a hook on every label, next to patch 12's:
#   a tab is an English label whose box is at most 60 wide, at least 1.5 times
#   as tall as wide (or open and at most 34 wide), and holds a word wider than
#   the box at 4/5 of the size (patch 12's own test). Every stock call site
#   that matches is a tab: RoleUI, AngelTab, AllShopUI (three stores),
#   CrossServerShop, RoleEquipGetSoulPanel, NormalShop, SignUI2, EmailUI,
#   NewTaskUI, CrossServerReport, AssistantPanel, HighArenaLine, LineTab and
#   CardUI (a Label widget). The 40-wide open RobMineSubCell name and the
#   50-wide open counts in MMNodeButton1 / NpcTowerUI do not match.
# The title is laid along the tab at its own size, on one line or on two
# split at the space that balances them, whichever gives the larger scale,
# in a box long and thick enough that neither patch 12 nor the engine wraps
# it, turned 90 degrees and scaled so the box drawn is exactly the caller's
# (an open column gets a length of 110, the 125 and 152 tall tab images).
# Patch 12's 0.86 measure-to-drawn margin applies to the length. The
# caller's anchor and alignment keep their meaning on the turned box (patch
# 12's mapping). A later setString lays the new text out the same way; a
# caller that drops the box afterwards (patch 19) keeps the text and scale.
_SIDE_TABS = r'''-- LOA private server (G-1): narrow side tabs, see client/patches/ui_generic.py.
do
    local CJK = "[\227-\233]"
    local STROKE_PAD = LOA_TEXT_STROKE_PAD or 2
    local OPEN_LENGTH = 110
    local LIMIT = 0.86
    -- Patch 12's create: with three arguments it is the engine's own.
    local create = CCLabelTTF.create
    local function measure(s, font, size)
        return create(CCLabelTTF, s, font, size):getContentSize()
    end
    local function width(s, font, size)
        if s == "" then return 0 end
        return measure(s, font, size).width + STROKE_PAD * #s
    end

    local function isTab(text, font, size, w, h)
        if type(text) ~= "string" or text == "" or text:find(CJK) then return false end
        if type(w) ~= "number" or type(h) ~= "number" or w <= 0 or w > 60 then return false end
        if h < 1.5 * w and not (h <= 0 and w <= 34) then return false end
        local s = math.floor(size * 0.8)
        for word in text:gmatch("%S+") do
            if width(word, font, s) > w * 0.95 then return true end
        end
        return false
    end

    -- (text, scale, box length, box thickness) for a len x thick tab.
    local function layout(text, font, size, len, thick)
        local one = text:gsub("\\n", " "):gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "")
        local lh = measure("Ag", font, size).height
        local best = one
        local k = math.min(1, LIMIT * len / math.max(width(one, font, size), 1), thick / lh)
        local split, widest
        for i in one:gmatch("() ") do
            local w = math.max(width(one:sub(1, i - 1), font, size), width(one:sub(i + 1), font, size))
            if widest == nil or w < widest then split, widest = i, w end
        end
        if split then
            local k2 = math.min(1, LIMIT * len / widest, thick / (2 * lh))
            if k2 > k then best, k = one:sub(1, split - 1) .. "\n" .. one:sub(split + 1), k2 end
        end
        return best, k, len / k + 1, thick / k + 1
    end

    local tabs = setmetatable({}, {__mode = "k"})

    CCLabelTTF.create = function(cls, ...)
        local n = select("#", ...)
        local a = {...}
        if n >= 4 and a[4] ~= nil then
            local ok, tab = pcall(function()
                local font = (a[2] and a[2] ~= "") and a[2] or DEFAULT_TEXT_FONT
                local size = math.floor(tonumber(a[3]) or DEFAULT_TEXT_SIZE or 20)
                local w, h = a[4].width, a[4].height
                if not isTab(a[1], font, size, w, h) then return nil end
                return {font = font, size = size, len = h > 0 and h or OPEN_LENGTH, thick = w}
            end)
            if ok and tab then
                local t, k, L, T = layout(a[1], tab.font, tab.size, tab.len, tab.thick)
                a[1], a[4] = t, CCSize(L, T)
                local label = create(cls, unpack(a, 1, n))
                if label then
                    tabs[label] = tab
                    label:setRotation(90)
                    label:setScale(k)
                end
                return label
            end
        end
        return create(cls, ...)
    end

    local rawAnchor = CCLabelTTF.setAnchorPoint
    if rawAnchor then
        CCLabelTTF.setAnchorPoint = function(self, p, ...)
            if tabs[self] and p then return rawAnchor(self, ccp(1 - p.y, p.x)) end
            return rawAnchor(self, p, ...)
        end
    end

    local rawSetString = CCLabelTTF.setString
    CCLabelTTF.setString = function(self, text, ...)
        local tab = tabs[self]
        if tab and type(text) == "string" and text ~= "" and not text:find(CJK) then
            local ok, t = pcall(function()
                local d = self:getDimensions()
                if not d or d.width <= 0 then return nil end
                local t2, k, L, T = layout(text, tab.font, tab.size, tab.len, tab.thick)
                self:setDimensions(CCSize(L, T))
                self:setScale(k)
                return t2
            end)
            if ok and t then text = t end
        end
        return rawSetString(self, text, ...)
    end

    if Label and Label.setText and Label.setTextAreaSize and Label.setFontSize then
        local state = setmetatable({}, {__mode = "k"})
        local setText, setArea, setFS = Label.setText, Label.setTextAreaSize, Label.setFontSize
        local setAnchor = Label.setAnchorPoint
        local function get(self)
            local s = state[self]
            if s == nil then s = {}; state[self] = s end
            return s
        end
        -- Lays a tab out and returns true, or turns a former tab back.
        local function apply(self)
            local s = get(self)
            local ok, done = pcall(function()
                local area, font, size = s.area, DEFAULT_TEXT_FONT, s.size or 20
                if not (area and isTab(s.text, font, size, area.width, area.height)) then return false end
                local len = area.height > 0 and area.height or OPEN_LENGTH
                local t, k, L, T = layout(s.text, font, size, len, area.width)
                setArea(self, CCSize(L, T))
                setText(self, t)
                self:setRotation(90)
                self:setScale(k)
                s.turned = true
                return true
            end)
            if ok and done then return true end
            if s.turned then
                s.turned = false
                self:setRotation(0)
                self:setScale(1)
                setArea(self, CCSize(s.area.width, s.area.height))
            end
            return false
        end
        Label.setText = function(self, text)
            local s = get(self)
            s.text = text
            if s.area and apply(self) then return end
            return setText(self, text)
        end
        Label.setFontSize = function(self, size)
            local s = get(self)
            s.size = size
            setFS(self, size)
            if s.turned then apply(self) end
        end
        Label.setTextAreaSize = function(self, size)
            local s = get(self)
            local was = s.turned
            s.area = {width = size.width, height = size.height}
            if apply(self) then return end
            setArea(self, size)
            if was and s.text ~= nil then setText(self, s.text) end
        end
        if setAnchor then
            Label.setAnchorPoint = function(self, p, ...)
                local s = state[self]
                if s and s.turned and p then return setAnchor(self, ccp(1 - p.y, p.x)) end
                return setAnchor(self, p, ...)
            end
        end
    end
end

'''

# G-3, a box given after the text (run 38a T-049 "Inacti|ve auras rec|eive
# no bon|us"). Patch 12 fits English text when the label is created with a
# box or when setString runs on a boxed label. A label created without a box
# and given one later through setDimensions, with its text already set
# (AngelShengHui's note, TipProp's and TipHero's item text, the battle-end and
# guild-boss EXP lines, HeroTryDetailUI, LevelItemSweep), reached the engine
# unwrapped, and the engine breaks the line after any character. Such a label
# now sets its own text again once it has the box, so patch 12 wraps it on
# spaces and shrinks a word that does not fit. Only a first box counts: a
# label that already had one keeps its fit (LevelDes, patch 15, fits to 110
# high and then draws in 140 on purpose), and dropping a box (patch 19,
# HappyLandingLayer) changes nothing. Chinese text and empty labels are left
# alone.
_LATE_BOX = r'''-- LOA private server (G-3): a box given after the text, see client/patches/ui_generic.py.
do
    local CJK = "[\227-\233]"
    local rawSetDimensions = CCLabelTTF.setDimensions
    if rawSetDimensions then
        CCLabelTTF.setDimensions = function(self, size, ...)
            local ok, before = pcall(function() return self:getDimensions().width end)
            local r = rawSetDimensions(self, size, ...)
            if ok and (before or 0) <= 0 and size and (size.width or 0) > 0 then
                pcall(function()
                    local text = self:getString()
                    if type(text) == "string" and text ~= "" and not text:find(CJK) then
                        self:setString(text)
                    end
                end)
            end
            return r
        end
    end
end

'''

# G-4, "Owned N pcs" rows (run 38a T-019 "Owne0 pcs" / "Own50 pcs", T-060,
# T-033 "Owned 4pcs"). The row is three labels, d00035 拥有 "Owned", the
# count and d00036 件 "pcs", copied into every item panel with no shared
# helper and placed at fixed x for the two-glyph 拥有: the wider English
# word runs under the count, and "pcs" follows the count with 0-4 px. Patch
# 14 right-anchored "Owned" in the bag only. LOA_ownedRow(owned, count, pcs)
# places the count GAP after the end of "Owned" and "pcs" GAP after the
# count, each by its own anchor, and keeps "Owned" where the panel put it.
# The panels set the count again (and put "pcs" back at a fixed x) whenever
# the item changes, so the row is laid out again after every setString of
# the three and every setPosition of the count and "pcs". A row whose
# "Owned" is Chinese is left where the panel put it.
_OWNED_ROW = r'''-- LOA private server (G-4): "Owned N pcs" rows, see client/patches/ui_generic.py.
do
    local CJK = "[\227-\233]"
    local GAP = 8
    local function wide(n) return n:getContentSize().width * n:getScaleX() end
    function LOA_ownedRow(owned, count, pcs)
        local function flow()
            pcall(function()
                local t = owned:getString()
                if type(t) ~= "string" or t:find(CJK) then return end
                local x = owned:getPositionX() + (1 - owned:getAnchorPoint().x) * wide(owned) + GAP
                for _, n in ipairs({count, pcs}) do
                    local w = wide(n)
                    n:setPositionX(x + n:getAnchorPoint().x * w)
                    if w > 0 then x = x + w + GAP end
                end
            end)
        end
        pcall(function()
            for _, n in ipairs({owned, count, pcs}) do
                local setString = n.setString
                n.setString = function(self, ...)
                    local r = setString(self, ...)
                    flow()
                    return r
                end
            end
            for _, n in ipairs({count, pcs}) do
                local setPosition = n.setPosition
                n.setPosition = function(self, ...)
                    local r = setPosition(self, ...)
                    flow()
                    return r
                end
            end
        end)
        flow()
    end
end

'''


def _owned_row(path: str, old: str, owned: str) -> Patch:
    return Patch(UI + path, old, old + f"    LOA_ownedRow({owned}, self.hadTfd, self.stc2)\n")


_ADD_ROW = "    {p}:addChild({o});\n    {p}:addChild(self.stc2);\n    {p}:addChild(self.hadTfd);\n"
_GET_PANEL_ROW = "    self.stc2:setAnchorPoint(ccp(0, 0));\n    self:addChild(self.stc2);\n"

PATCHES: tuple[Patch, ...] = (
    # G-1. Narrow side tabs (_SIDE_TABS), after patch 12's hook at the top
    #      of MMGUICreator.lua, so it wraps patch 12's create.
    Patch(GUI_CREATOR,
          "function MMGUICreator:ctor()\n",
          _SIDE_TABS + "function MMGUICreator:ctor()\n"),
    # G-3. A box given after the text (_LATE_BOX), after G-1 in the file.
    Patch(GUI_CREATOR,
          "function MMGUICreator:createImg(url, pos, anchor)\n",
          _LATE_BOX + "function MMGUICreator:createImg(url, pos, anchor)\n"),
    # G-4. LOA_ownedRow (_OWNED_ROW), after G-3 in the file.
    Patch(GUI_CREATOR,
          "function MMGUICreator:createButton(normalUrl, pressUrl, pos, btnName, txt, txtSize, "
          "anchor,selectedUrl,isDisableShadow)\n",
          _OWNED_ROW + "function MMGUICreator:createButton(normalUrl, pressUrl, pos, btnName, "
          "txt, txtSize, anchor,selectedUrl,isDisableShadow)\n"),
    # G-5. Every panel with the "Owned N pcs" row lays it out with
    #      LOA_ownedRow once its three labels exist and have their anchors.
    #      BagComposePanel, EquipListCombinePanel and ArtifactInfoView already
    #      place the count after the measured "Owned" (+30 / +10), so they
    #      are not touched. BagLeftPanel keeps patch 14's right-anchored
    #      "Owned"; its row now flows from there (it ships in the English
    #      overlay, where the anchor is the same text).
    _owned_row("bag/BagLeftPanel.lua", _ADD_ROW.format(p="self", o="self.stc1"), "self.stc1"),
    _owned_row("bag/BagSellPanel.lua", _ADD_ROW.format(p="self", o="stc1"), "stc1"),
    _owned_row("bag/BagResolvePanel.lua", _ADD_ROW.format(p="self", o="stc1"), "stc1"),
    _owned_row("bag/BagUsePanel.lua", _ADD_ROW.format(p="titleNode", o="stc1"), "stc1"),
    _owned_row("gemstone/GemstoneResolvePanel.lua", _ADD_ROW.format(p="itemNode", o="stc1"), "stc1"),
    _owned_row("normalShop/ShopBuyPanel.lua", _ADD_ROW.format(p="rootNode", o="stc1"), "stc1"),
    _owned_row("discountShopUI/DiscountItemInfo.lua", _ADD_ROW.format(p="self", o="stc1"), "stc1"),
    _owned_row("roleUI/roleLeft/roleEquip/RoleUITakeEquipPanel.lua",
               _ADD_ROW.format(p="self", o="self.stc1"), "self.stc1"),
    _owned_row("roleUI/roleLeft/roleEquip/RoleGetSoulLevPathPanel.lua", _GET_PANEL_ROW, "stc1"),
    _owned_row("roleUI/roleLeft/roleEquip/RoleEquipGetEquipPanel.lua", _GET_PANEL_ROW, "stc1"),
    _owned_row("roleUI/equipListLeft/roleEquipCombine/RoleEquipGetEquipPanel.lua",
               _GET_PANEL_ROW, "stc1"),
    # G-2. Horizontal tab titles (T-121 "Last / Season / Recap" over the
    #      header bar, T-152 "Current / Friends" hanging below the tab). The
    #      title is fitted to a 150 x 100 box anchored at its bottom left,
    #      top-aligned, on a tab about 55 tall: the one Chinese line sits at
    #      the top, and English wraps down past the tab. The box is 42 tall
    #      with the same top edge (-56 + 100), under patch 12's one-line
    #      limit (1.8 lines; msyh.ttf at 28 is about 38 high), so the title
    #      shrinks onto that one line. CSPVPBaseStagePanel draws the tabs of
    #      all four peak-battle stage panels. Its box is 130 wide, centred
    #      where the 150 one was (10 further right), because the tab's face
    #      between its rounded ends is only about 135 of the 1280 frame (run
    #      41 N41-04 `peak`): "Last Season Recap" is about 140 at the
    #      minimum size 12, inside a 150 box but past the face, so since
    #      ede13fa kept it on one line it ran into both rounded ends. In 130
    #      it is wider than the box, and patch 12 breaks it on spaces into
    #      "Last Season / Recap" (two lines at 12 fit 42), as in run 40.
    Patch(UI + "friendsChatUI/FriendsChatTabs.lua",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-180 + 30,-56), CCSize(150, 100), "
          "ui.TEXT_ALIGN_LEFT);",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-180 + 30,-56 + 58), CCSize(150, 42), "
          "ui.TEXT_ALIGN_LEFT);"),
    Patch(UI + "crossServerPVP/CSPVPBaseStagePanel.lua",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-205 + 20,-56), CCSize(150, 100), "
          "ui.TEXT_ALIGN_CENTER);",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-205 + 20 + 10,-56 + 58), CCSize(130, 42), "
          "ui.TEXT_ALIGN_CENTER);"),
    # G-6. Leaderboard column headers (T-158 "Allian[Status]el", T-159 "Max
    #      [Status]"). The four titles are strung one after the other by
    #      their own width (mergerButtonItem, gap 75), which for the short
    #      Chinese put them over the row columns, and a tab change only sets
    #      new text; "Status" sits at a fixed x 610. Each title is centred
    #      on its column, where the Chinese ones were (0, 137, 300, 462;
    #      the rows' rank, name, guild and value), and scaled down to its
    #      column's room (140, 140, 150, 160) after every text change.
    Patch(UI + "top/TopRight.lua",
          "\tg_tools:mergerButtonItem(self.titleArray,ccp(0,0),75);\n",
          "\tself:loaLayoutTitles();\n"),
    Patch(UI + "top/TopRight.lua",
          "function TopRight:updateTitle(array_key)\n"
          "\t--self.titleArray\n"
          "\tlocal textAry = self.row_nav_items[array_key];\n"
          "\tlocal i;\n"
          "\tfor i=1,#textAry do\n"
          "\t\tself.titleArray[i]:setString(textAry[i]);\n"
          "\tend;\n",
          "-- LOA private server (G-6): the column titles on their columns, see client/patches/ui_generic.py.\n"
          "function TopRight:loaLayoutTitles()\n"
          "\tlocal cols, room = {0, 137, 300, 462}, {140, 140, 150, 160}\n"
          "\tfor i, t in ipairs(self.titleArray) do\n"
          "\t\tt:setScale(1)\n"
          "\t\tlocal w = t:getContentSize().width\n"
          "\t\tlocal r = room[i] or room[#room]\n"
          "\t\tt:setPosition(ccp(cols[i] or cols[#cols], 0))\n"
          "\t\tt:setScale(w > r and r / w or 1)\n"
          "\tend\n"
          "end\n"
          "\n"
          "function TopRight:updateTitle(array_key)\n"
          "\t--self.titleArray\n"
          "\tlocal textAry = self.row_nav_items[array_key];\n"
          "\tlocal i;\n"
          "\tfor i=1,#textAry do\n"
          "\t\tself.titleArray[i]:setString(textAry[i]);\n"
          "\tend;\n"
          "\tself:loaLayoutTitles();\n"),
    # G-7. Quest and achievement rows (T-162 "Clear 10 Normal or Elite
    #      St[2/10]", T-166 "Own 5 Her[Completed]"). The green task text
    #      starts after the task name with no width and runs under the
    #      yellow progress / "Completed" / "Claimable" label centred at x
    #      740 (the button's column). It gets a box ending at x 650 and 58
    #      high, centred on the name's line, so patch 12 wraps it onto two
    #      lines between the name and the reward bar (its top is near y
    #      101, the row's top near 162) and shrinks it when even two do not
    #      fit. G-3 lays the text out again once the box is set.
    Patch(UI + "newtask/TaskBaseCell.lua",
          "\tself.taskDesc:setColor(g_colorManager.C3_GREEN);\n",
          "\tself.taskDesc:setColor(g_colorManager.C3_GREEN);\n"
          "\tself.taskDesc:setDimensions(CCSize(math.max(120, 650 - self.taskDesc:getPositionX()), 58));\n"
          "\tself.taskDesc:setVerticalAlignment(kCCVerticalTextAlignmentCenter);\n"),
    # G-8. Quest reward bar (T-163 "Rewar" under the first reward icon): the
    #      icons start at a fixed x 80 of the bar, where the two-glyph 奖励：
    #      ended; "Rewards:" is centred to end about 110. The icons now
    #      start 8 after the label, never left of 80.
    Patch(UI + "newtask/TaskBaseCell.lua",
          "    self.rewardRender:setPosition(ccp(80,self.rewardTxt:getPositionY()))\n",
          "    self.rewardRender:setPosition(ccp(math.max(80, self.rewardTxt:getPositionX() + "
          "self.rewardTxt:getContentSize().width / 2 + 8),self.rewardTxt:getPositionY()))\n"),
    # G-9. Quests side tabs (T-164): G-1 turns "Achievements" in its 35 x
    #      100 box, but the turned text starts at the box's top, which sat
    #      about 45 above the tab's centre and under the tab's red count
    #      badge (run 38b `quests`). The box is centred on the tab (y -52,
    #      17 left, inside the tab image) with the text centred along it, 90
    #      long so it stays below the badge.
    Patch(UI + "newtask/NewTaskUI.lua",
          "local tabTfd1 = g_cocoGUI_creator:createMMLabel(tempTabTxtAry[k], 28, ccp(-26, -8), "
          "CCSize(35, 100), ui.TEXT_ALIGN_LEFT);",
          "local tabTfd1 = g_cocoGUI_creator:createMMLabel(tempTabTxtAry[k], 28, ccp(-43, -52), "
          "CCSize(35, 90), ui.TEXT_ALIGN_CENTER);"),
    # G-10. Sign-in side tabs (T-168, T-170 "Daily Check-inSupreme
    #       Check-in" as one line). The 200-long boxes are longer than the
    #       tabs (170 apart, about 150 tall), the turned text starts at the
    #       box top, about 70 above the tab's centre, and so ran into the
    #       next tab's label. Each box is now 140 long, centred on its tab
    #       (run 38b `signin`: the tab centre is about y -99 here) with the
    #       text centred along it, and 50 thick, so G-1 sets "Daily /
    #       Check-in" and "Supreme / Check-in" on two lines (about 0.76 of
    #       24) rather than one line at about half the size.
    Patch(UI + "SignUI2.lua",
          "local tabTfd1 = g_cocoGUI_creator:createMMLabel(tempTabTxtAry[k], 24, ccp(-26, -30), "
          "CCSize(35, 200), ui.TEXT_ALIGN_LEFT);",
          "local tabTfd1 = g_cocoGUI_creator:createMMLabel(tempTabTxtAry[k], 24, ccp(-24, -99), "
          "CCSize(50, 140), ui.TEXT_ALIGN_CENTER);"),
    # G-11. Supreme sign-in tip (T-171): h00018 is one unbounded line at 24
    #       (about 1,016 wide) centred 50 under the reward list, so it ran
    #       past both panel edges and its lower half off the screen. One
    #       line in the list's width (patch 12 shrinks it to fit), centred
    #       vertically 40 under the list.
    Patch(UI + "SignUI2.lua",
          "    local VIPtxt = g_cocoGUI_creator:createMMLabel(VIPstr, 24, ccp(VIPtxtPosX,-50))\n",
          "    local VIPtxt = g_cocoGUI_creator:createMMLabel(VIPstr, 24, ccp(VIPtxtPosX,-40), "
          "CCSize(self.signBg:getContentSize().width-10, 36), ui.TEXT_ALIGN_CENTER)\n"
          "    VIPtxt:setVerticalAlignment(kCCVerticalTextAlignmentCenter)\n"),
    # G-12. VIP weekly pack price row (T-174 "X50[Original Price:]00"): the
    #       "Now:" group ends where its price text ends, and the "Original
    #       Price:" label is right-aligned to end at a fixed x -160, so the
    #       wider English label began left of the end of the new price. The
    #       price Labels, "Now:" and "Original Price:" drop their 320 box so
    #       they measure their own text (each keeps its anchor side). Whenever
    #       the prices are set, the old-price group (label, icon, price,
    #       strike line) starts 16 after the new price, and the whole row is
    #       centred on the panel and scaled down when it is wider than the
    #       panel's inside, x -550 to 30 here (run 39 `vipweekly16`: the panel
    #       runs about 340-940 of 1280 and this parent's x 0 is at 898; at
    #       VIP 16 "X108888 ... X588888" made a row of about 602 that ended
    #       at 1012, past the window frame).
    Patch(UI + "VIPGiftUI.lua",
          '    g_cocoGUI_creator:add_img(g_load_ui.."vip_gift_del_line.png","",'
          "oldPrice:getPositionX()+30,oldPrice:getPositionY()+12, parent)\n",
          '    local loaDelLine = g_cocoGUI_creator:add_img(g_load_ui.."vip_gift_del_line.png","",'
          "oldPrice:getPositionX()+30,oldPrice:getPositionY()+12, parent)\n"
          "    -- LOA private server (G-12): the price row fits the panel.\n"
          "    newPrice:setTextAreaSize(CCSize(0, 0)); oldPrice:setTextAreaSize(CCSize(0, 0)); "
          "self.newPrice:setTextAreaSize(CCSize(0, 0)); self.oldPrice:setTextAreaSize(CCSize(0, 0))\n"
          "    self.loaRow = {nodes = {newPrice, newPriceIcon, self.newPrice, oldPrice, oldPriceIcon, "
          "self.oldPrice, loaDelLine}, xs = {}, sc = {}}\n"
          "    for i, n in ipairs(self.loaRow.nodes) do self.loaRow.xs[i] = n:getPositionX(); "
          "self.loaRow.sc[i] = n:getScaleX() end\n"),
    Patch(UI + "VIPGiftUI.lua",
          '\t\tself.oldPrice:setText("X"..priceDes)\n',
          '\t\tself.oldPrice:setText("X"..priceDes)\n'
          "\t\tif self.loaRow then\n"
          "\t\t\tlocal r, L, R = self.loaRow, -550, 30\n"
          "\t\t\tlocal x = {}\n"
          "\t\t\tfor i, n in ipairs(r.nodes) do n:setScale(r.sc[i]); x[i] = r.xs[i] end\n"
          "\t\t\tlocal function w(i) return r.nodes[i]:getContentSize().width * r.sc[i] end\n"
          "\t\t\tlocal dx = x[3] + w(3) + 16 - (x[4] - w(4))\n"
          "\t\t\tfor i = 4, 7 do x[i] = x[i] + dx end\n"
          "\t\t\tlocal left = x[1] - w(1)\n"
          "\t\t\tlocal right = x[6] + w(6)\n"
          "\t\t\tlocal k = math.min(1, (R - L) / (right - left))\n"
          "\t\t\tlocal mid = (left + right) / 2\n"
          "\t\t\tfor i, n in ipairs(r.nodes) do\n"
          "\t\t\t\tn:setScale(r.sc[i] * k); n:setPositionX((L + R) / 2 + (x[i] - mid) * k)\n"
          "\t\t\tend\n"
          # Run 40 (N40-11): the strike line kept its stock place and length
          # (about 702-907 of the frame) and crossed "ce:" and the icon; it
          # covers the old price number only, 4 past each end.
          "\t\t\tlocal line, num = r.nodes[7], r.nodes[6]\n"
          "\t\t\tline:setScaleX((w(6) + 8) / math.max(line:getContentSize().width, 1) * k)\n"
          "\t\t\tline:setPositionX(num:getPositionX() + w(6) * k / 2)\n"
          "\t\tend\n"),
    # G-13. Angel Assistant gold-trial log (T-177): the last line
    #       "Obtained (incl. cumulative damage rewards):" and the "You
    #       challenged today's Gold BOSS N times" line are content nodes
    #       about 520 wide from x 5 of a 530 cell, cut by the list's edge.
    #       Each is scaled to at most 515.
    Patch(UI + "assistant/GoldTryDataCell.lua",
          "    local node = g_gameUI_Tools:createContentNode(msgTab);\n"
          "    node:setAnchorPoint(ccp(0, 0));\n",
          "    local node, loaW = g_gameUI_Tools:createContentNode(msgTab);\n"
          "    if loaW and loaW > 515 then node:setScale(515 / loaW) end\n"
          "    node:setAnchorPoint(ccp(0, 0));\n"),
    Patch(UI + "assistant/GoldTryDataCell.lua",
          "    posY = node:getPositionY();\n"
          "    node = g_gameUI_Tools:createContentNode(msgTab);\n",
          "    posY = node:getPositionY();\n"
          "    local loaW\n"
          "    node, loaW = g_gameUI_Tools:createContentNode(msgTab);\n"
          "    if loaW and loaW > 515 then node:setScale(515 / loaW) end\n"),
    # G-14. Permanent Privilege Card banner (T-179): the two "Top up ..."
    #       lines are unbounded labels centred on the banner, about 860
    #       wide at 24, past both banner ends. For this page (activity
    #       99999) each is scaled to at most 780; every update starts from
    #       scale 1, so the other events' pages are as stock.
    Patch(UI + "wonderfulactivity2/WonderActInfoPanel.lua",
          "function WonderActInfoPanel:updatePanelData(d)\n",
          "function WonderActInfoPanel:updatePanelData(d)\n"
          "\tself.timeTfd:setScale(1); self.infoTfd:setScale(1)\n"),
    Patch(UI + "wonderfulactivity2/WonderActInfoPanel.lua",
          "\t\tself.infoTfd:setString(strList[2])\n",
          "\t\tself.infoTfd:setString(strList[2])\n"
          "\t\tfor _, t in ipairs({self.timeTfd, self.infoTfd}) do\n"
          "\t\t\tlocal w = t:getContentSize().width\n"
          "\t\t\tif w > 780 then t:setScale(780 / w) end\n"
          "\t\tend\n"),
    # G-15. Lucky Wheel points chests (T-194): the column has six chest
    #       buttons; the server sends five boxes (O-W20-4,
    #       server/modules/turntable.py BOXES), so the sixth showed a chest
    #       with no points and no box behind it. A chest without a box is
    #       hidden with its label.
    Patch(UI + "luckTurntable/LuckyBoxPanel.lua",
          '\t\t__LogR("luckTurntable no box info>>")\n'
          "\t\treturn \n"
          "\tend\n",
          '\t\t__LogR("luckTurntable no box info>>")\n'
          "\t\treturn \n"
          "\tend\n"
          "\tfor i = 1, #self.btnAry do\n"
          "\t\tself.btnAry[i]:setVisible(data.boxes[i] ~= nil)\n"
          "\t\tself.boxScoreAry[i]:setVisible(data.boxes[i] ~= nil)\n"
          "\tend\n"
          # Run 39 (N39-09): the column art box_bg.png (80 x 415) draws six
          # bubbles 69 apart, so the hidden chest left an empty orange bubble
          # on top. The art is cut by 69 per missing box from its top and
          # moved down by half the cut, so the bubbles left stay in place.
          "\tif self.loaBoxBg then\n"
          "\t\tlocal sz = self.loaBoxBg:getTexture():getContentSize()\n"
          "\t\tlocal cut = 69 * (#self.btnAry - math.min(#data.boxes, #self.btnAry))\n"
          "\t\tself.loaBoxBg:setTextureRect(CCRectMake(0, cut, sz.width, sz.height - cut))\n"
          "\t\tself.loaBoxBg:setPositionY(300 - cut / 2)\n"
          "\tend\n"),
    Patch(UI + "luckTurntable/LuckyBoxPanel.lua",
          "\tboxBg2:setPosition(ccp(-15,300))\n",
          "\tboxBg2:setPosition(ccp(-15,300))\n"
          "\tself.loaBoxBg = boxBg2 -- LOA private server (G-15)\n"),
    # G-16. Push settings rows (T-208 "Claim Stamin[On]", "Stamina fully
    #       [On]ore[Tutorial]"): each name is one unbounded label from x 0
    #       and its switch is centred at x 200 (from about 170), the next
    #       column 276 on. The name gets a 165 x 62 box, centred on the
    #       switch's line, so patch 12 wraps a long one onto two lines.
    Patch(UI + "myGroupInfo/GroupInfoSettingRender.lua",
          '    local stc1 = g_cocoGUI_creator:createMMLabel("", 24, ccp(0, 33), nil, nil, nil, '
          "ccp(0, 0.5));\n",
          '    local stc1 = g_cocoGUI_creator:createMMLabel("", 24, ccp(0, 33), CCSize(165, 62), nil, '
          "nil, ccp(0, 0.5));\n"
          "    stc1:setVerticalAlignment(kCCVerticalTextAlignmentCenter);\n"),
    # G-17. Gift Exchange prompt (T-209): d00137 was fitted into 240 x 32,
    #       which squeezed "Enter redemption code:" to about 18. 320 wide
    #       (inside the panel, which ends about 315 right of x 200) keeps
    #       it at 24.
    Patch(UI + "myGroupInfo/ExchangePanel.lua",
          'local nameTfd = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("d00137"), 24, '
          "ccp(200, inputBg:getPositionY() + 55), CCSizeMake(240, 32), nil, nil, ccp(0, 0));",
          'local nameTfd = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("d00137"), 24, '
          "ccp(200, inputBg:getPositionY() + 55), CCSizeMake(320, 32), nil, nil, ccp(0, 0));"),
    # G-18. Change Avatar headings and note (T-211). The heading's line
    #       image is added after the heading and drew over its lower half;
    #       the heading now draws on top. The hero note is three labels
    #       ("( When Hero evolves to", " Purple ", "quality or higher to
    #       unlock )") strung from x 190, about 940 wide on a 795 panel; the
    #       three are centred on the heading and scaled to at most 740.
    Patch(UI + "myGroupInfo/GroupInfoHeadRenderPanel.lua",
          "    bigBg:addChild(title);\n"
          "    title:setColor(g_colorManager.C3_WHITE);\n",
          "    bigBg:addChild(title, 1);\n"
          "    title:setColor(g_colorManager.C3_WHITE);\n"),
    Patch(UI + "myGroupInfo/GroupInfoHeadRenderPanel.lua",
          "        bigBg:addChild(title4);\n"
          "        title4:setColor(g_colorManager.C3_YELLOW);\n",
          "        bigBg:addChild(title4);\n"
          "        title4:setColor(g_colorManager.C3_YELLOW);\n"
          "        local loaParts, loaTotal = {title2, title3, title4}, 0\n"
          "        for _, t in ipairs(loaParts) do loaTotal = loaTotal + t:getContentSize().width end\n"
          "        local loaK = math.min(1, 740 / math.max(loaTotal, 1))\n"
          "        local loaX = title:getPositionX() - loaTotal * loaK / 2\n"
          "        for _, t in ipairs(loaParts) do\n"
          "            t:setScale(loaK); t:setPositionX(loaX); loaX = loaX + t:getContentSize().width * loaK\n"
          "        end\n"),
    # G-19. Rename prompt (T-212): d00134 was fitted into 240 x 62, three
    #       lines at about 15. 255 x 90 (the panel ends about 260 right of x
    #       180; the box grows up from the same bottom) gives about 19.
    Patch(UI + "myGroupInfo/ChangeNamePanel.lua",
          'local nameTfd = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("d00134"), 23, '
          "ccp(180, inputBg:getPositionY() + 50), CCSizeMake(240, 62), nil, nil, ccp(0, 0));",
          'local nameTfd = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("d00134"), 23, '
          "ccp(180, inputBg:getPositionY() + 50), CCSizeMake(255, 90), nil, nil, ccp(0, 0));"),
    # G-20. Guide speaker name (T-236 "Princess" onto the first hero card):
    #       the name is left-aligned in a 320 box, starting about 125 left
    #       of the hero cards. A name wider than 118 at 32 (plain probe plus
    #       patch 12's 2 per glyph of outline) gets a smaller size.
    Patch("scripts/app/game/manager/guide/NewGuideTalkPanel.lua",
          "\tself.tf_name:setText(name);\n",
          "\tself.tf_name:setText(name);\n"
          '\tif type(name) == "string" and name ~= "" then\n'
          "\t\tlocal w = CCLabelTTF:create(name, DEFAULT_TEXT_FONT, 32):getContentSize().width "
          "+ 2 * #name\n"
          "\t\tself.tf_name:setFontSize(w > 118 and math.max(16, math.floor(32 * 118 / w)) or 32)\n"
          "\tend\n"),
    # G-21. Hall of Merit next title (T-138 "Knight 1-Star" at the banner's
    #       right edge): the name is centred on the icon's right edge, close
    #       to the banner's end. It is anchored at three quarters of its
    #       width, a quarter further left.
    Patch(UI + "sociaty/SociatyBanneretUI.lua",
          "\t\tself.nextName:setPosition(ccp(self.nextBannerIcon:getBoundingBox().size.width,-10))\n",
          "\t\tself.nextName:setPosition(ccp(self.nextBannerIcon:getBoundingBox().size.width,-10))\n"
          "\t\tself.nextName:setAnchorPoint(ccp(0.75, 0.5))\n"),
    # G-22. Friends "No friends yet. Go add some!" bubble (T-153): the
    #       bubble is the label's width + 40, centred with it, and ran past
    #       the panel's right edge. The label is scaled to at most 310 and
    #       the bubble sized from the scaled width.
    Patch(UI + "friendsChatUI/FriendsChatPanel.lua",
          "\tlocal tempSize = self.infoLabel:getContentSize()\n"
          "\ttempSize.width =  tempSize.width + 40\n",
          "\tlocal tempSize = self.infoLabel:getContentSize()\n"
          "\tlocal loaK = math.min(1, 310 / math.max(tempSize.width, 1))\n"
          "\tself.infoLabel:setScale(loaK)\n"
          "\ttempSize.width =  tempSize.width * loaK + 40\n"),
    # G-23. The mystery merchant's "Merchant" sign (run 38b N-02) is a
    #       button at a fixed (725, 565), inside the city's activity button
    #       rows: with many events open (VIP 16) it covered Card Master. It
    #       moves to the free stairs right of the princess. Run 39
    #       (`rich-city`, N39-07): at (950, 420) the sign (156 x 131, drawn
    #       about 932-1088 x 235-365 of the frame) still had its top right
    #       under the Launch Fund button, which W-1 now puts at the right end
    #       of row 2 (bottom near 280). At (940, 320) it is drawn about
    #       922-1078 x 335-465, below the button row and right of the
    #       princess (to about 920).
    Patch("scripts/app/game/view/scenes/mainScene/GameSceneOtherPanel.lua",
          '     self.btn = g_cocoGUI_creator:createButton(g_load_ui .. "mysteryisComeIcon.png", nil, '
          'ccp(725, 565), "SECREATE_CLICK")\n',
          '     self.btn = g_cocoGUI_creator:createButton(g_load_ui .. "mysteryisComeIcon.png", nil, '
          'ccp(940, 320), "SECREATE_CLICK")\n'),
    # G-24. "Cannot be sold" in the item tips (T-169, run 38a `signin-tip`).
    #       TipDrop centres all11002 at x 375 of a 440-wide tip, so the
    #       English line (about 180 at 20) ended on the tip's right border;
    #       the same label later takes "(n/m)" or d00030 for soul stones.
    #       It is right-anchored 12 inside the tip, whatever its text.
    #       TipProp (at least 500 wide, centred at x 220 or 240) keeps its
    #       place unless the text would pass 12 inside the 500 edge.
    Patch("scripts/app/game/framework/tips/TipDrop.lua",
          "        self:addChild(notSellLabel)\n",
          "        self:addChild(notSellLabel)\n"
          "        notSellLabel:setAnchorPoint(ccp(1, 0.5)); notSellLabel:setPositionX(440 - 12)\n"),
    Patch("scripts/app/game/framework/tips/TipProp.lua",
          "        self:addChild(notSellLabel)\n",
          "        self:addChild(notSellLabel)\n"
          "        local w = notSellLabel:getContentSize().width; "
          "if spx1 + w / 2 > 500 - 12 then notSellLabel:setPositionX(500 - 12 - w / 2) end\n"),
    # G-25. Bag item effect text (run 39 N39-08, `bag-use`): the green
    #       description is laid out with an open height (310 x 0) in a 320 x
    #       122 scroll panel that shows the top 122 of it. Four English lines
    #       at 24 (about 136) lost the bottom half of the last line ("(stacks
    #       up to 99)"). The label gets a 310 x 118 box, so patch 12 shrinks
    #       the text until its lines fit.
    Patch(UI + "bag/BagLeftPanel.lua",
          "    self.midInfoTfd = g_cocoGUI_creator:createMMLabel(itemVo.description1, 24, ccp(0,0), "
          "cc.size(310, 0),kCCTextAlignmentLeft);\n",
          "    self.midInfoTfd = g_cocoGUI_creator:createMMLabel(itemVo.description1, 24, ccp(0,0), "
          "cc.size(310, 118),kCCTextAlignmentLeft);\n"),
    # G-26. Guide talk panel (run 39 N39-14, `story10`, `story10-right`): the
    #       speaker's name plate (the bar of the portrait art with the name
    #       on it) sat on the top rims of the battle's hero cards, about 540
    #       of the 720 frame with the card tops near 535. The whole panel is
    #       drawn 30 higher than the guide's point, in both facing
    #       directions; the name, the line and the portrait move with it.
    Patch("scripts/app/game/manager/guide/NewGuideTalkPanel.lua",
          "function NewGuideTalkPanel:show(talk,name,tx,ty,face_img,isFanzhuan)\n",
          "function NewGuideTalkPanel:show(talk,name,tx,ty,face_img,isFanzhuan)\n"
          "\tty = (tonumber(ty) or 0) + 30 -- LOA private server (G-26)\n"),
    # G-27. Store list signs (run 39 N39-12, `shop-vault`): I-12 (ui_items)
    #       fits the name into a 196-wide box centred at x -23; drawn,
    #       "Guild Vault Shop" ran about 108-283 of the 1280 frame and the
    #       list's clip at about 110 took its "G". The box is 176 wide (patch
    #       12 refits the name on setString), so the widest name ends about
    #       79 either side of the sign's centre (196 of the frame).
    Patch(UI + "allStore/StoreTabRender.lua",
          "\tself.titleTxt:setPosition(ccp(-23,7))\n",
          "\tself.titleTxt:setPosition(ccp(-23,7))\n"
          "\tif self.titleTxt:getDimensions().width > 0 then -- LOA private server (G-27)\n"
          "\t\tself.titleTxt:setDimensions(CCSize(176, 40)); self.titleTxt:setString(self.data.name)\n"
          "\tend\n"),
    # G-28. Mystic Merchant shop names (run 39 N39-03, high; `mystic-shop`,
    #       `low-merch`): each name is one unbounded 22-point label centred
    #       over its item frame, and the frames are 188 wide, 245 apart
    #       (measured on the 1280 frame: 297-485, 542-730), so "Azure Shade
    #       Robe Scroll" (about 280 drawn) and "Flamespirit Spell Ring"
    #       (748-1015, 267) ran into the next names. Every name is scaled to
    #       at most 184 drawn, measured as the engine draws it: the label's
    #       width plus 2 per glyph of outline. One line stays: the frame's
    #       top band holds no second line above the icon.
    Patch(UI + "mystery/MysteryItem.lua",
          "    self.nameTfd:setString(itemData.itemVo.name);\n",
          "    self.nameTfd:setString(itemData.itemVo.name);\n"
          "    local loaW = self.nameTfd:getContentSize().width + 2 * #self.nameTfd:getString() "
          "-- LOA private server (G-28)\n"
          "    self.nameTfd:setScale(loaW > 184 and 184 / loaW or 1)\n"),
    #       The celestial merchant's shop (LegendsItem) is the same cell: the
    #       same 196 x 204 frame art and the same name label.
    Patch(UI + "legendsUI/LegendsItem.lua",
          "    self.nameTfd:setString(itemData.itemVo.name);\n",
          "    self.nameTfd:setString(itemData.itemVo.name);\n"
          "    local loaW = self.nameTfd:getContentSize().width + 2 * #self.nameTfd:getString() "
          "-- LOA private server (G-28)\n"
          "    self.nameTfd:setScale(loaW > 184 and 184 / loaW or 1)\n"),
    # G-29. Ten-thousand units (fz-text R2-text-1, T2-3, run 39 N39-04
    #       `rank-player`, `rank-guild`): Chinese counts big numbers in 万
    #       (10,000), and these places print value / 10000 followed by b00088
    #       or c00184 万, which English writes " 10K": 112,700 power read
    #       "11.3 10K". English counts in thousands, so each prints value /
    #       1000 with "K" (one decimal, ".0" dropped: "112.7K", "50K"); the
    #       Angel ranking, which switches above 10,000,000, prints millions
    #       ("12.3M"). MMTools:getNum1's spelled-out Chinese numerals
    #       (MMTools.lua:1615-1625) are a different thing and stay.
    Patch(UI + "top/TopRightRow.lua",
          '\t\t\tgdata.score = string.format("%.1f",gdata.score/10000)..g_lan:getTxt("b00088");\n',
          '\t\t\tgdata.score = (string.format("%.1fK", gdata.score / 1000):gsub("%.0K$", "K"));'
          " -- LOA private server (G-29)\n"),
    Patch("scripts/app/game/utils/MMTools.lua",
          '    return (math.floor(num/1000)*0.1)..g_lan:getTxt("c00184");\n',
          '    return (string.format("%.1fK", num / 1000):gsub("%.0K$", "K")); -- LOA private server (G-29)\n'),
    Patch(UI + "angelPeng/AngelPengInfoPanel.lua",
          'strAry[3] = string.format("%.1f" .. g_lan:getTxt("c00184"),data.score/10000)\n',
          'strAry[3] = string.format("%.1fM", data.score / 1000000) -- LOA private server (G-29)\n'),
    Patch(UI + "guildGve/GVERankUI.lua",
          'value = string.format("%.1f", value / 10000)..g_lan:getTxt("c00184")\n',
          'value = (string.format("%.1fK", value / 1000):gsub("%.0K$", "K")) -- LOA private server (G-29)\n'),
    Patch(UI + "guildGve/rank/GveRankRightRow.lua",
          'valStr = string.format("%.1f", toint(gdata.values[1]) / 10000)..g_lan:getTxt("c00184")\n',
          'valStr = (string.format("%.1fK", toint(gdata.values[1]) / 1000):gsub("%.0K$", "K"))'
          " -- LOA private server (G-29)\n"),
    Patch(UI + "wonderfulactivity2/CardRewardRender.lua",
          '\t\ttempRewardItem.numTfd:setString(wan .. g_lan:getTxt("c00184"))\n',
          '\t\ttempRewardItem.numTfd:setString((string.format("%.1fK", tonumber(data.amount) / 1000)'
          ':gsub("%.0K$", "K"))) -- LOA private server (G-29)\n'),
    *[Patch(UI + f"{d}/WonderfulActRewardRender.lua",
            f'\n{tabs}tempRewardItem.numTfd:setString(wan .. g_lan:getTxt("c00184"))\n',
            f'\n{tabs}tempRewardItem.numTfd:setString((string.format("%.1fK", '
            'tempRewardData.amount / 1000):gsub("%.0K$", "K"))) -- LOA private server (G-29)\n')
      for d in ("wonderfulactivity2", "wonderfulactivity3") for tabs in ("\t\t\t\t", "\t\t\t")],
    # G-30. Profile title (fz-text R2-text-2, T2-4, run 39 N39-10
    #       `profile`): the nobility name was glued to its star count
    #       ("Knight1-Star" once m00501 reads "-Star"); a space between them
    #       gives "Knight 1-Star", the Hall of Merit's wording.
    Patch(UI + "MyGroupInfoUI.lua",
          '    local str = temp.name .. temp.star .. g_lan:getTxt("m00501");\n',
          '    local str = temp.name .. " " .. temp.star .. g_lan:getTxt("m00501");\n'),
    # G-31. Mystic Merchant unlock dialog (run 40 N40-03, high,
    #       `merch-dialog`): the two stock lines are strung left to right at 26
    #       and 27 from fixed x, and in English they ran far past the 473-wide
    #       window (alert_bg.png): "Dear player, congratulations on reaching
    #       VIP14" over 318-992 and "Cost [icon] 6880 Unlock the Mystic
    #       Merchant permanently" over 432-1192 of the 1280 frame, against the
    #       inner panel's 433-847 (x 29-443 and y 98-323 of the window). In
    #       English the dialog is laid out as four centred lines inside the
    #       panel: the greeting in a 390 x 72 box (patch 12 wraps it, G-3 on
    #       setDimensions), "VIP14", the cost (label, icon, number) as one
    #       centred row, and the unlock text in a 390 x 72 box.
    Patch(UI + "mystery/PurchasePanel.lua",
          "    txt3:setPosition(ccp(costNum:getPositionX()+txt3:getContentSize().width/2+25,"
          "txt2:getPositionY()));\n",
          "    txt3:setPosition(ccp(costNum:getPositionX()+txt3:getContentSize().width/2+25,"
          "txt2:getPositionY()));\n"
          '    if not g_lan:getTxt("f00044"):find("[\\227-\\233]") then -- LOA private server (G-31)\n'
          "        local cx = bg:getContentSize().width / 2\n"
          "        local function box(t, y)\n"
          "            t:setDimensions(CCSize(390, 72)); t:setHorizontalAlignment(kCCTextAlignmentCenter)\n"
          "            t:setVerticalAlignment(kCCVerticalTextAlignmentCenter)\n"
          "            t:setAnchorPoint(ccp(0.5, 0.5)); t:setPosition(ccp(cx, y))\n"
          "        end\n"
          "        box(txt1, 288)\n"
          "        vipTxt:setPosition(ccp(cx, 236))\n"
          "        local parts, total = {txt2, costIcon, costNum}, 16\n"
          "        for _, n in ipairs(parts) do total = total + n:getContentSize().width end\n"
          "        local x = cx - total / 2\n"
          "        for _, n in ipairs(parts) do\n"
          "            local w = n:getContentSize().width\n"
          "            n:setPosition(ccp(x + w / 2, 192)); x = x + w + 8\n"
          "        end\n"
          "        box(txt3, 136)\n"
          "    end\n"),
    # G-32. Profile title plate (run 40 N40-08, `profile`): the title is
    #       centred at x 220 of the 293-wide plate (group_info_nobility_bg),
    #       and "Knight 1-Star" drew 552-727 of the frame, past the plate's
    #       right end at 712. The room right of the title icon is x 110-284
    #       of the plate (530-704 of the frame), so the name is centred there
    #       (x 197) and scaled to at most 168 drawn (label width plus 2 per
    #       glyph of outline).
    Patch(UI + "MyGroupInfoUI.lua",
          "    bg:addChild(nobilityName);\n",
          "    bg:addChild(nobilityName);\n"
          "    nobilityName:setPositionX(197) -- LOA private server (G-32)\n"
          "    local loaW = nobilityName:getContentSize().width + 2 * #str\n"
          "    nobilityName:setScale(loaW > 168 and 168 / loaW or 1)\n"),
    # G-33. Midas Touch exchange row (run 40 N40-12, `alchemy-multi`): the
    #       gold amount is centred in a 200 box at x 130 of the 408-wide band
    #       (txtbg.png, x -204..204), so a six-digit amount ("549600", about
    #       118 drawn, 75-193) started on the coin (costIcon1 at x 60, the
    #       coin drawn about 44-76). The diamond icon, the diamond amount,
    #       the arrow and the coin move 12 left, and the gold amount is
    #       left-aligned from 6 past the coin's 45-wide icon box: "549600"
    #       then runs about 76-195, 11 clear of the drawn coin and inside the
    #       band.
    Patch(UI + "DigUI.lua",
          '  self.goldNum=g_cocoGUI_creator:add_txt(30, "", 130, 0, bg, cc.size(200, 60),'
          "kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)\n",
          '  self.goldNum=g_cocoGUI_creator:add_txt(30, "", 130, 0, bg, cc.size(200, 60),'
          "kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)\n"
          "  for _, n in ipairs({self.diamondIcon, self.diamondNum, self.changeIcon, self.goldIcon}) do"
          " -- LOA private server (G-33)\n"
          "    n:setPositionX(n:getPositionX() - 12)\n"
          "  end\n"
          "  self.goldNum:setTextHorizontalAlignment(kCCTextAlignmentLeft)\n"
          "  self.goldNum:setPositionX(self.goldIcon:getPositionX() + "
          "self.goldIcon:getContentSize().width / 2 + 6 + 100)\n"),
)
