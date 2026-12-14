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
    #      all four peak-battle stage panels.
    Patch(UI + "friendsChatUI/FriendsChatTabs.lua",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-180 + 30,-56), CCSize(150, 100), "
          "ui.TEXT_ALIGN_LEFT);",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-180 + 30,-56 + 58), CCSize(150, 42), "
          "ui.TEXT_ALIGN_LEFT);"),
    Patch(UI + "crossServerPVP/CSPVPBaseStagePanel.lua",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-205 + 20,-56), CCSize(150, 100), "
          "ui.TEXT_ALIGN_CENTER);",
          "createMMLabel(tempTabTxtAry[k], 28, ccp(-205 + 20,-56 + 58), CCSize(150, 42), "
          "ui.TEXT_ALIGN_CENTER);"),
)
