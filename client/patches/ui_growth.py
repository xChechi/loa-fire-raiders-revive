"""Client patches for the Growth screens (X-n); see client/patches/__init__.py.

Final audit (run 38a register, C:/tmp/loa-run38a/register.md): text layout on
Growth > Stars, Star Soul, Blessing and Divine Beast / Divinity. Same rule as
ui_world: when a label's text has no CJK it is laid out from its measured
width, scaled down only as far as the room the Chinese layout gave it;
Chinese text keeps the stock layout. Positions are design units (1200 x 720).
Rows of these screens fixed elsewhere: T-202, T-225..T-228 and the T-231 cost
row (ui_heroes), T-214..T-217 and T-221 (ui_items), the images (images.toml)
and T-230's button wording (localise/write.py). T-222's tab titles are
MMSButton titles, which patch 51 fits to the 178-wide tab.

The final fix wave (15-12-2026) adds the Guild Academy research screens
(T-149, T-150) and the Angel Assistant list (T-175) here, the other two
"grow your account" screens of the row list this module's owner was given.
"""

from __future__ import annotations

from client.patch_type import Patch

UI = "scripts/app/game/view/ui/"
GROWTH_INFO = UI + "heroGrowth/HeroGrowthInfo.lua"
STAR_LIST = UI + "heroStar/HeroStarListView.lua"
MEDAL_INFO = UI + "protect/MedalInfoView.lua"
MEDAL_NUMBERS = UI + "protect/NumericInfoPanel.lua"
ATTR_ITEM = UI + "godhead/GodHeadHeroItem.lua"
ACADEMY = UI + "sociaty/sociatyResearch/SociatyResearchDonatePanel.lua"
RESEARCH_CARD = UI + "sociaty/sociatyResearch/SociatyResearchDonateBox.lua"
ASSIST_CELL = UI + "assistant/FunctionCell.lua"
ACADEMY_BOX = UI + "sociaty/sociatyResearch/SociatyResearchBox.lua"
ASSIST_PANEL = UI + "assistant/AssistantPanel.lua"
RESEARCH_PANEL = UI + "sociaty/sociatyResearch/SociatyResearchPanel.lua"
GUILD_TRAIN = UI + "sociaty/SociatyTrainUI.lua"

# X-1 (T-223). Stars, "Training Mode: [ ] Basic Training [ ] Diamond
# Training": the label starts at x 30 of the 698-wide panel and the radios
# sit 170 apart from x 80 + 170 (from 30 + 170 with the third, Special
# Training, option), each a 46-wide button with its caption 10 after it. The
# English captions are wider than 170, so the second button covered the
# first caption. In English every radio starts 16 after the previous item
# ends; if the row would end past x 668 (the panel less 30, where the
# three-option Chinese row ends) the whole row is scaled about its start.
_RADIO_ROW = (
    "\tchoseTypePanel:addChild(node)\n"
    "\tnode:setPosition(tempPos)\n"
)
_RADIO_ROW_NEW = _RADIO_ROW + (
    "\t-- LOA private server (X-1): radios after the measured label, see client/patches/ui_growth.py.\n"
    "\tpcall(function()\n"
    "\t\tif strLabel:getString():find(\"[\\227-\\233]\") then return end\n"
    "\t\tlocal x = 30 + strLabel:getContentSize().width + 16\n"
    "\t\tnode:setPositionX(0)\n"
    "\t\tfor _, r in ipairs(loaRadios) do\n"
    "\t\t\tr.root:setPositionX(x + r.btn:getContentSize().width / 2)\n"
    "\t\t\tx = x + r.width + 16\n"
    "\t\tend\n"
    "\t\tlocal room, right = self.growthNodeSize.width - 30, x - 16\n"
    "\t\tif right > room then\n"
    "\t\t\tlocal k = (room - 30) / (right - 30)\n"
    "\t\t\tchoseTypePanel:setScale(k)\n"
    "\t\t\tchoseTypePanel:setPositionX(-self.growthNodeSize.width/2 + 30 * (1 - k))\n"
    "\t\tend\n"
    "\tend)\n"
)

# X-2 (T-224). Stars resource row, on the 664-wide cost_bg centred at x 0:
# "Training Stone :" centred on x -260 with its count at a fixed -200 and
# the + button at -90, then "Cost per Use :" centred on 30 and the cost
# (icon and amount, rebuilt by updateCostInfoPanel) from x 110. The English
# label is about 210 wide, so it started outside the panel and the count
# sat inside it ("Training Sto0e :"); "Cost per Use :" ran under the cost
# icon. In English the row flows from x -320: label, count 6 after it, the
# button 12 after that, "Cost per Use :" 12 after the button, the cost 12
# after it; the three labels are scaled only if the row would pass x 320.
# It is laid out again whenever the cost is rebuilt (after every count
# change, updateStoneNum calls updateCostInfoPanel).
_RES_ROW = (
    "    txtLabel3:setPosition(ccp(30,0))\n"
    "    resPanel:addChild(txtLabel3)\n"
)
_RES_ROW_NEW = _RES_ROW + (
    "    -- LOA private server (X-2): the resource row flows from its measured labels.\n"
    "    self.loaResRow = function()\n"
    "        pcall(function()\n"
    "            if txtLabel1:getString():find(\"[\\227-\\233]\") then return end\n"
    "            local cost, costW = self.costInfoPanel, 0\n"
    "            if cost then\n"
    "                local ok, w = pcall(function() return cost:getContentSize().width end)\n"
    "                if ok and type(w) == \"number\" then costW = w end\n"
    "            end\n"
    "            local btnW = add_btn:getContentSize().width\n"
    "            local texts = txtLabel1:getContentSize().width + txtLabel2:getContentSize().width\n"
    "                + txtLabel3:getContentSize().width\n"
    "            local k = math.min(1, (640 - (6 + 12 + btnW + 12 + 12 + costW)) / texts)\n"
    "            local x = -320\n"
    "            txtLabel1:setAnchorPoint(ccp(0, 0.5)); txtLabel1:setScale(k); txtLabel1:setPositionX(x)\n"
    "            x = x + txtLabel1:getContentSize().width * k + 6\n"
    "            txtLabel2:setScale(k); txtLabel2:setPositionX(x)\n"
    "            x = x + txtLabel2:getContentSize().width * k + 12\n"
    "            add_btn:setPositionX(x + btnW / 2)\n"
    "            x = x + btnW + 12\n"
    "            txtLabel3:setAnchorPoint(ccp(0, 0.5)); txtLabel3:setScale(k); txtLabel3:setPositionX(x)\n"
    "            x = x + txtLabel3:getContentSize().width * k + 12\n"
    "            if cost then cost:setPositionX(x) end\n"
    "        end)\n"
    "    end\n"
    "    self.loaResRow()\n"
)

# X-4 (T-218). Blessing, the slot popup: the six slots are HeroItems 80
# apart, each scaled to 70 wide (about 0.6), and a locked slot's caption
# ("Unlockable", "Opens at Lv.75") is a 24 label under the lock with no box;
# the English captions are wider than 80 and ran into each other
# ("UnlockableUnlockabOpens at Lv.75"). In this popup a caption is scaled to
# at most 74 wide as drawn, after every setString. The Details window
# (MedalDetailInfoUI) puts the same items 240 apart and is not touched.
_SLOT_CAPTION = r'''			-- LOA private server (X-4): slot captions fit their 80 slot, see client/patches/ui_growth.py.
			pcall(function()
				local item, lockTxt = heroItem, heroItem.lockTxt
				local setString = lockTxt.setString
				lockTxt.setString = function(label, ...)
					local r = setString(label, ...)
					pcall(function()
						local t, k = label:getString(), 1
						if type(t) == "string" and not t:find("[\227-\233]") then
							local w = label:getContentSize().width * item:getScaleX()
							if w > 74 then k = 74 / w end
						end
						label:setScale(k)
					end)
					return r
				end
			end)
'''

# X-5 (T-220, the colons). Blessing Details numbers: "Medal Rating ",
# "Crystal Bonus " and "Attribute Bonus " get a full-width ： appended, which
# after the key's trailing space read "Medal Rating  :". In English the
# space and ： become ": " and the value moves to the label's new end, as
# stock places it.
_NUMBER_COLONS = r'''	-- LOA private server (X-5): English labels end in ": ", see client/patches/ui_growth.py.
	pcall(function()
		for _, p in ipairs({{medalTxt, self.medalNum}, {jewelTxt, self.jewelPecenNum}, {attriTxt}}) do
			local s = p[1]:getString()
			if not s:find("[\227-\233]") then
				p[1]:setString((s:gsub("%s*：$", "")) .. ": ")
				if p[2] then p[2]:setPositionX(p[1]:getPositionX() + p[1]:getContentSize().width) end
			end
		end
	end)
'''

# X-6 (T-231, the stat cells). Divine Beast "Hero Stat Bonus" (also the
# Divinity panel and the beast preview): GodHeadHeroItem draws the stat name
# at 26 from x 0 and centres the value 45 after the name's end; the cells
# are 200 wide in a 400-wide list, the item starts 20 in, so a cell holds
# 180. "Defense: +3000" is about 210 and the list cut it ("Defense: +3(").
# In English the value starts 8 after the name and both shrink (font size,
# so the value's bounce animation, which sets its scale, is unaffected) to
# end by 180. Laid out at creation and on every update.
_ATTR_FIT = r'''-- LOA private server (X-6): name and value fit the 180 of a stat cell, see client/patches/ui_growth.py.
local function loaFitAttr(self)
    pcall(function()
        local name, value = self.attrNameTfd, self.attrTfd
        local t = name:getString()
        if type(t) ~= "string" or t:find("[\227-\233]") then return end
        local size = 26 -- GodHeadHeroItem:init's default size
        name:setFontSize(size); value:setFontSize(size)
        local total = name:getContentSize().width + 8 + value:getContentSize().width
        if total > 180 then
            size = math.max(12, math.floor(size * 180 / total))
            name:setFontSize(size); value:setFontSize(size)
        end
        value:setPositionX(name:getContentSize().width + 8 + value:getContentSize().width / 2)
    end)
end

'''

# X-7 (T-150 remainder, H2-3). Guild > Academy, the building panel (labelBg,
# 260 x 280, origin bottom-left): W-15 (ui_world) gave the white description
# and the orange tips each a 244 x 130 box, but in run 38b both were cut by
# their box and the description's top lines sat under the building's name
# banner, which covers the panel down to about y 238. The first fix reset
# the box height and set the text again on the same labels; run 39 showed
# it wrapped for 22 but drew at the size the earlier fit had shrunk the
# label to (Docks: about 8 px, lines a third of the width, g-docks).
# In English the two stock labels are now hidden and two new labels are
# created with the text (CCLabelTTF directly, as MMLabel never goes below
# 20; the create hook wraps on spaces, 244 wide, no height), white and
# orange with the panel's dark stroke, one font size for both: 22, or one
# point smaller at a time (14 at least) until, stacked from y 234 down with
# 8 between, they end by y 14; a pair still too tall at 14 is scaled to fit.
# Re-wrapping at the smaller size uses the width, where scaling would not
# (Docks, the longest pair: about 18, as large as the tip was in run 39).
_ACADEMY_TEXTS = r'''    -- LOA private server (X-7): the two texts fit their room, see client/patches/ui_growth.py.
    pcall(function()
        local key = "ad0_"..techs[1].building
        local desc, tips = g_lan:getTxt(key.."_desc"), g_lan:getTxt(key.."_tips")
        if type(desc) ~= "string" or type(tips) ~= "string" then return end
        if (desc .. tips):find("[\227-\233]") then return end
        for _, l in ipairs(self.loaAcademy or {}) do l:removeFromParent() end
        self.loaAcademy = nil
        self.labelDesc:setVisible(false)
        self.labelTip:setVisible(false)
        local parent, specs = self.labelDesc:getParent(),
            {{(desc:gsub("^%s+", "")), g_colorManager.C3_WHITE}, {(tips:gsub("^%s+", "")), ccc3(0xff, 0xa8, 0x05)}}
        local made, h1, h2
        for size = 22, 14, -1 do
            made = {}
            for i, spec in ipairs(specs) do
                local l = CCLabelTTF:create(spec[1], DEFAULT_TEXT_FONT, size, cc.size(244, 0), ui.TEXT_ALIGN_LEFT)
                l:enableStrokeEx(ccc3(0x34, 0x20, 0x12), 2)
                l:setColor(spec[2])
                l:setAnchorPoint(ccp(0.5, 1))
                made[i] = l
            end
            h1, h2 = made[1]:getContentSize().height, made[2]:getContentSize().height
            if h1 + h2 <= 234 - 14 - 8 then break end
        end
        parent:addChild(made[1]); parent:addChild(made[2])
        local k = math.min(1, (234 - 14 - 8) / (h1 + h2))
        made[1]:setScale(k); made[1]:setPosition(ccp(130, 234))
        made[2]:setScale(k); made[2]:setPosition(ccp(130, 234 - h1 * k - 8))
        self.loaAcademy = made
    end)
'''

# X-8 (T-149). Guild > Academy, the research cards (SociatyResearchDonateBox,
# 233 x 492, the next card 10 after it): the current- and next-level effect
# texts are CCSRichText boxes 200 x 200 at x 19, top 309 and 200, which the
# engine breaks after any character ("EXP g|iven", "speeding u" cut at the
# card's edge), and the current text ran down over "Next Level:" (y 206).
# In English the rich text's own runs (<text value=".." color=".."/>) are
# laid out word by word instead, each word a label in its run's colour with
# the card's dark stroke, wrapped at spaces within 186 (x 19 to 205), at 22,
# one size smaller at a time (14 at least) until the block fits its room:
# the current text from y 305 down to 221 (above "Next Level:"), the next
# one from 194 down to 94 (above the Contribute button). The rich text stays
# hidden; the words are rebuilt on every setData.
_RICH_FLOW = r'''-- LOA private server (X-8): research effect texts wrap on spaces, see client/patches/ui_growth.py.
local function loaFlowRich(parent, xml, top, maxH)
    local runs, all = {}, ""
    for attrs in xml:gmatch("<text(.-)/>") do
        local v = attrs:match('value="(.-)"')
        if v then
            v = v:gsub("&quot;", '"'):gsub("&lt;", "<"):gsub("&gt;", ">"):gsub("&amp;", "&")
            runs[#runs + 1] = {v, tonumber(attrs:match('color="(%d+)"')) or 16777215}
            all = all .. v
        end
    end
    if #runs == 0 or all:find("[\227-\233]") then return nil end
    -- each word with its colour and whether a space comes before it
    local words, spaceBefore = {}, false
    for _, r in ipairs(runs) do
        local first = true
        for sp, w in r[1]:gmatch("(%s*)(%S+)") do
            words[#words + 1] = {w, r[2], sp ~= "" or (first and spaceBefore)}
            first = false
        end
        if r[1]:find("%s$") then spaceBefore = true elseif r[1]:find("%S") then spaceBefore = false end
    end
    local function width(s, size)
        return CCLabelTTF:create(s, DEFAULT_TEXT_FONT, size):getContentSize().width + 2 * #s
    end
    local function layout(size)
        local space = width("a a", size) - width("aa", size)
        local lh = CCLabelTTF:create("Ag", DEFAULT_TEXT_FONT, size):getContentSize().height
        local x, line, at = 0, 0, {}
        for i, w in ipairs(words) do
            local ww = width(w[1], size)
            local gap = (w[3] and x > 0) and space or 0
            if gap > 0 and x + gap + ww > 186 then line, x, gap = line + 1, 0, 0 end
            at[i] = {x + gap, line}
            x = x + gap + ww
        end
        return (line + 1) * lh, at, lh
    end
    local size = 22
    local h, at, lh = layout(size)
    while h > maxH and size > 14 do
        size = size - 1
        h, at, lh = layout(size)
    end
    local node = display.newNode()
    for i, w in ipairs(words) do
        local l = CCLabelTTF:create(w[1], DEFAULT_TEXT_FONT, size)
        l:enableStrokeEx(ccc3(0x34, 0x20, 0x12), 2)
        local c = w[2]
        l:setColor(ccc3(math.floor(c / 65536) % 256, math.floor(c / 256) % 256, c % 256))
        l:setAnchorPoint(ccp(0, 1))
        l:setPosition(ccp(19 + at[i][1], top - at[i][2] * lh))
        node:addChild(l)
    end
    parent:addNode(node)
    return node
end

local function loaDropNode(parent, node)
    if node == nil then return end
    pcall(function()
        if parent.removeNode then parent:removeNode(node) else node:removeFromParent() end
    end)
end

'''

# X-8 (T-149), the research name on its banner: it starts at x 120 of the
# card (after the icon) as one unbounded 22-point line, and the next card
# covered what passed the card's edge ("EXP Bonu|s", "Assault Po|wer"); the
# room is 94. An English name that fits stays as it is; one that fits at 0.7
# or more is scaled onto its line; a longer one wraps on spaces in a box 108
# wide (patch 12) and the block is scaled to the banner's 42 height.
_RESEARCH_TITLE = r'''    pcall(function() -- LOA private server (X-8): the name fits its banner
        local l, name = self.labelTitle, resultTable[1].name
        if type(name) ~= "string" or name:find("[\227-\233]") then return end
        l:setScale(1)
        l:setDimensions(cc.size(0, 0))
        l:setString(name)
        local w = l:getContentSize().width + 2 * #name
        if w <= 94 then return end
        if 94 / w >= 0.7 then l:setScale(94 / w); return end
        l:setHorizontalAlignment(kCCTextAlignmentLeft)
        l:setDimensions(cc.size(108, 0))
        l:setString(name)
        local h = l:getContentSize().height
        l:setScale(math.min(1, 42 / h))
    end)
'''

PATCHES: tuple[Patch, ...] = (
    # X-1 (T-223), the radio list's items, which stock drops.
    Patch(GROWTH_INFO,
          "\tlocal node = self:createRadioButtonlist(txtAry,function (index)\n",
          "\tlocal node, loaRadios = self:createRadioButtonlist(txtAry,function (index)\n"),
    # X-1 (T-223), the layout (_RADIO_ROW_NEW).
    Patch(GROWTH_INFO, _RADIO_ROW, _RADIO_ROW_NEW),
    # X-2 (T-224), the layout (_RES_ROW_NEW).
    Patch(GROWTH_INFO, _RES_ROW, _RES_ROW_NEW),
    # X-2 (T-224), again after the cost is rebuilt.
    Patch(GROWTH_INFO,
          "    self.costInfoPanel = tempNode\n",
          "    self.costInfoPanel = tempNode\n"
          "    if self.loaResRow then self.loaResRow() end -- LOA private server (X-2)\n"),
    # X-3 (T-230, the footer). HeroStarListView (Growth > Star Soul, the hero
    #     list): "Hero unlocks Star Soul at Purple quality" is centred under
    #     the list with no box and ran past the panel; scaled to the panel
    #     width less 20, as H-28 does for the Stars list.
    Patch(STAR_LIST,
          '\tlocal infoLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h20026"),22)\n'
          "\tself.bg:addChild(infoLabel,200)\n"
          "\tinfoLabel:setColor(g_colorManager.C3_YELLOW)\n"
          "\tinfoLabel:setPosition(ccp(self.bg:getContentSize().width/2,30))\n",
          '\tlocal infoLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h20026"),22)\n'
          "\tself.bg:addChild(infoLabel,200)\n"
          "\tinfoLabel:setColor(g_colorManager.C3_YELLOW)\n"
          "\tinfoLabel:setPosition(ccp(self.bg:getContentSize().width/2,30))\n"
          "\tlocal loaW, loaRoom = infoLabel:getContentSize().width, self.bg:getContentSize().width - 20"
          " -- LOA private server (X-3)\n"
          "\tif loaW > loaRoom then infoLabel:setScale(loaRoom / loaW) end\n"),
    # X-4 (T-218), _SLOT_CAPTION.
    Patch(MEDAL_INFO,
          "\t\t\tself.fieldItems[#self.fieldItems+1] = heroItem\n"
          "\t\t\theroItem:setToucheEnable(false)\n",
          "\t\t\tself.fieldItems[#self.fieldItems+1] = heroItem\n"
          "\t\t\theroItem:setToucheEnable(false)\n" + _SLOT_CAPTION),
    # X-5 (T-220), _NUMBER_COLONS.
    Patch(MEDAL_NUMBERS,
          "\tattriTxt:setPosition(ccp(jewelTxt:getPositionX(),jewelTxt:getPositionY()-40))\n",
          "\tattriTxt:setPosition(ccp(jewelTxt:getPositionX(),jewelTxt:getPositionY()-40))\n"
          + _NUMBER_COLONS),
    # X-6 (T-231), loaFitAttr (_ATTR_FIT) before init, then called after
    #     init's layout and after each update.
    Patch(ATTR_ITEM,
          "function GodHeadHeroItem:init(data, size)\n",
          _ATTR_FIT + "function GodHeadHeroItem:init(data, size)\n"),
    Patch(ATTR_ITEM,
          "    self.attrTfd = attrTfd\n",
          "    self.attrTfd = attrTfd\n    loaFitAttr(self) -- LOA private server (X-6)\n"),
    Patch(ATTR_ITEM,
          '        self.attrTfd:setString("+" ..  data.value)\n',
          '        self.attrTfd:setString("+" ..  data.value)\n'
          "        loaFitAttr(self) -- LOA private server (X-6)\n"),
    # X-7 (T-150), _ACADEMY_TEXTS after setData has set both texts.
    Patch(ACADEMY,
          '    local txt = g_lan:getTxt("ad0_"..techs[1].building.."_tips")\n'
          "    self.labelTip:setString(txt)\n",
          '    local txt = g_lan:getTxt("ad0_"..techs[1].building.."_tips")\n'
          "    self.labelTip:setString(txt)\n" + _ACADEMY_TEXTS),
    # X-8 (T-149): loaFlowRich and loaDropNode (_RICH_FLOW) before setData.
    Patch(RESEARCH_CARD,
          "function SociatyResearchDonateBox:setData(data, gold_donate_times,\n",
          _RICH_FLOW + "function SociatyResearchDonateBox:setData(data, gold_donate_times,\n"),
    # X-8 (T-149): the name on its banner (_RESEARCH_TITLE).
    Patch(RESEARCH_CARD,
          "    self.labelTitle:setString(resultTable[1].name)\n",
          "    self.labelTitle:setString(resultTable[1].name)\n" + _RESEARCH_TITLE),
    # X-8 (T-149): the current-level text, from y 305 down to 221.
    Patch(RESEARCH_CARD,
          "    self.labelCurLvInfo:reloadData()\n",
          "    self.labelCurLvInfo:reloadData()\n"
          "    loaDropNode(self, self.loaCurNode); self.loaCurNode = nil -- LOA private server (X-8)\n"
          "    local loaOk, loaNode = pcall(loaFlowRich, self, txt, 305, 84)\n"
          "    if loaOk and loaNode then self.loaCurNode = loaNode; "
          "self.labelCurLvInfo:setVisible(false) end\n"),
    # X-8 (T-149): the next-level text, from y 194 down to 94; the old words
    #     go first, also when the research is at its top level.
    Patch(RESEARCH_CARD,
          "    self.labelTopLv:setVisible(topLv)\n",
          "    self.labelTopLv:setVisible(topLv)\n"
          "    loaDropNode(self, self.loaNextNode); self.loaNextNode = nil -- LOA private server (X-8)\n"),
    Patch(RESEARCH_CARD,
          "        self.labelNextLvInfo:reloadData()\n",
          "        self.labelNextLvInfo:reloadData()\n"
          "        local loaOk, loaNode = pcall(loaFlowRich, self, txt, 194, 100) -- LOA private server (X-8)\n"
          "        if loaOk and loaNode then self.loaNextNode = loaNode; "
          "self.labelNextLvInfo:setVisible(false) end\n"),
    # X-9 (T-175). Angel Assistant, the list on the left (FunctionCell, 256 x
    #     77 rows): the name is one unbounded 28-point line centred at x 95
    #     when the row has its checkbox (46 wide, centred at x 200, so from
    #     177) and at 115 when it has none; "Divine Ruins" and "Demon
    #     Onslaught" ran under the checkbox and past the plank's left end.
    #     With a checkbox the name is centred at 92 and scaled, stroke
    #     included, to at most 164 (x 10 to 174); without one it keeps x 115
    #     and gets at most 218.
    Patch(ASSIST_CELL,
          "    self.name:setPosition(ccp(posX, 30))\n"
          "    self:addNode(self.name);\n",
          "    self.name:setPosition(ccp(posX, 30))\n"
          "    self:addNode(self.name);\n"
          "    -- LOA private server (X-9): the name ends before the checkbox.\n"
          "    if self.flag then self.name:setPositionX(92) end\n"
          "    local loaW = self.name:getContentSize().width + 2 * #tostring(self.data)\n"
          "    local loaRoom = self.flag and 164 or 218\n"
          "    self.name:setScale(loaW > loaRoom and loaRoom / loaW or 1)\n"),
    # X-10 (REQ-text-5, T-177 remainder). Angel Assistant logs: each line is
    #     the mode's text, "-" and the difficulty name, but the name is ""
    #     when the logged level matches no stage (nothing challenged), so the
    #     line read "Warrior Arena-" before the count. The dash now comes only
    #     with a name, in the four places that build such a line.
    *[Patch(UI + "assistant/" + cell, f"{head} .. \"-\" .. name, fontSize = 22}},\n",
            f"{head} .. (name and name ~= \"\" and \"-\" .. name or \"\"), fontSize = 22}},"
            " -- LOA private server (X-10)\n")
      for cell, head in (
          ("HeroTryDataCell.lua",
           '                {type = "text", text = g_lan:getTxt("ass000065", {v.name})'),
          ("HeroTryDataCell.lua",
           '            {type = "text", text = g_lan:getTxt("ass000065", {titleNames[title_index]})'),
          ("DevilDataCell.lua",
           '        {type = "text", text = g_lan:getTxt("ass000068", {chapterName})'),
          ("GodTombDataCell.lua",
           '        {type = "text", text = g_lan:getTxt("ass000068", {g_lan:getTxt("ass000007")})'))],
    # X-11 (H2-4, N39-16). Guild > Academy, the building boxes
    #     (SociatyResearchBox, also the big box on each building's panel):
    #     the name is an unbounded 30-point line centred on the purple ribbon
    #     (research_labelBg, 267 wide with its tails). Run 39 g-acad: the
    #     ribbon draws about 252 px wide, its flat face about 196 (Lobby:
    #     272 to 468), and "Training Grounds" drew 275 (513 to 788), touching
    #     "Mercenary Camp". The name is scaled, stroke included (2 per glyph
    #     of its longest line), to at most 200 ribbon units (about 189 px),
    #     on creation and after every later setString (setItemId, setData,
    #     the locked text); a name that fits keeps scale 1.
    Patch(ACADEMY_BOX,
          "    self.labelTitle = label\n"
          "    table.insert(grayCtrls, label)\n",
          "    self.labelTitle = label\n"
          "    table.insert(grayCtrls, label)\n"
          "    -- LOA private server (X-11): the name fits the ribbon's face.\n"
          "    pcall(function()\n"
          "        local function loaFit(l)\n"
          "            local longest = 0\n"
          "            for line in (tostring(l:getString()) .. \"\\n\"):gmatch(\"(.-)\\n\") do\n"
          "                longest = math.max(longest, #line)\n"
          "            end\n"
          "            local w = l:getContentSize().width + 2 * longest\n"
          "            l:setScale(w > 200 and 200 / w or 1)\n"
          "        end\n"
          "        local loaRaw = label.setString\n"
          "        label.setString = function(l, ...)\n"
          "            local r = loaRaw(l, ...)\n"
          "            pcall(loaFit, l)\n"
          "            return r\n"
          "        end\n"
          "        loaFit(label)\n"
          "    end)\n"),
    # X-12 (H2-5, N39-17). Angel Assistant side tabs (AssistantPanel): each
    #     title is a 28-point label in a 40 x 200 box hung off the tab at
    #     (-21, -65), a box taller than the 125-high tab, where Chinese
    #     stacks its two glyphs at the box's top. In English the side-tab
    #     hook (G-1) turns the title and fills that box, so on screen (run 39
    #     assist) "Settings" ran from y 70 to 190 above the selected tab
    #     (145 to 258) and "Log" hid behind the first tab, its "g" showing.
    #     In English the stock label is hidden and the title is a plain
    #     label (no box, so neither patch 12 nor G-1 touches it) turned 90
    #     degrees, added to the tab group in the same space as the tabs
    #     themselves, centred on the tab's body: the tab is anchored at its
    #     right-middle at (0, 390 - k * 150) and its body is the right 65 of
    #     the image, so the centre is (-32, 390 - k * 150). Scaled, stroke
    #     included, to at most 100 long (the body is about 113 high).
    Patch(ASSIST_PANEL,
          "        tepmTab:addNode(tabTfd1, 200);\n",
          "        tepmTab:addNode(tabTfd1, 200);\n"
          "        -- LOA private server (X-12): an English title sits on its tab.\n"
          "        pcall(function()\n"
          "            local t = tempTabTxtAry[k]\n"
          "            if type(t) ~= \"string\" or t:find(\"[\\227-\\233]\") then return end\n"
          "            tabTfd1:setVisible(false)\n"
          "            local l = CCLabelTTF:create(t, DEFAULT_TEXT_FONT, 28)\n"
          "            l:enableStrokeEx(g_colorManager.C3_BLACK2, 2)\n"
          "            l:setColor(g_colorManager.C3_WHITE)\n"
          "            l:setAnchorPoint(ccp(0.5, 0.5))\n"
          "            l:setRotation(90)\n"
          "            local w = l:getContentSize().width + 2 * #t\n"
          "            l:setScale(w > 100 and 100 / w or 1)\n"
          "            l:setPosition(ccp(-32, 390 - k * 150))\n"
          "            self.tabGroup:addChild(l, 1000)\n"
          "        end)\n"),
    # X-13 (N39-02, REQ2-server-1). Guild > Academy, SociatyResearchPanel:
    #     onReceive (the 5_2462 listener of the building grid): run 39
    #     uploaded "sociaty/socia...:67: bad argument #1 to 'insert' (table
    #     expected, got nil)" after a gold donation, and the card stayed 0/60
    #     even after reopening, since the error stops the dispatcher's pass
    #     before the open donate panel gets the answer. Checked: line 67 is
    #     this function's `table.insert(techs[key], v)` both in stock and as
    #     our patches ship it (no patch of ours touches this file, `techs` or
    #     the 5_2462 listeners' code, and no other sociaty file has an insert
    #     on line 67 by Lua's line count); the server's answer has the shape
    #     the listener reads (fz-server). By Lua rules techs[key] cannot be
    #     nil right after `techs[key] = techs[key] or {}`, so the likely cause
    #     is the device's old LuaJIT compiling that hot loop wrongly. The loop
    #     now keeps the list in a local (no "t[k] or {}" + insert), takes a
    #     missing rs.techs as empty, skips a building without a card, and the
    #     JIT is switched off for this one listener.
    Patch(RESEARCH_PANEL,
          "    for _, v in ipairs(rs.techs) do\n"
          "        local key = tostring(v.building)\n"
          "        techs[key] = techs[key] or {}\n"
          "        table.insert(techs[key], v)\n"
          "    end\n"
          "    for _, v in ipairs(itemsId) do\n"
          "        self.items[v]:setData(techs[v], rs.gold_donate_times,\n"
          "            rs.diamond_donate_times, rs.donate_cooldown)\n"
          "    end\n"
          "end\n",
          "    -- LOA private server (X-13): see client/patches/ui_growth.py.\n"
          "    for _, v in ipairs(rs.techs or {}) do\n"
          "        local key = tostring(v.building)\n"
          "        local list = techs[key]\n"
          "        if list == nil then\n"
          "            list = {}\n"
          "            techs[key] = list\n"
          "        end\n"
          "        list[#list + 1] = v\n"
          "    end\n"
          "    for _, v in ipairs(itemsId) do\n"
          "        if self.items[v] then\n"
          "            self.items[v]:setData(techs[v], rs.gold_donate_times,\n"
          "                rs.diamond_donate_times, rs.donate_cooldown)\n"
          "        end\n"
          "    end\n"
          "end\n"
          "if jit and jit.off then jit.off(SociatyResearchPanel.onReceive) end -- LOA private server (X-13)\n"),
    # X-14 (H3-2, N40-06). Guild > Training Grounds (SociatyTrainUI): the two
    #     counters "Speed-ups Left Today: N" (green) and "Times You Can Be
    #     Sped Up Today: N" (yellow) are unbounded 24-point lines from x 10 of
    #     a 298 x 84 box; run 40 g-train: the box draws from x 205 to 492 and
    #     the lines from 212 to 528 and to 685, the second under the right
    #     panel. Each is scaled, stroke counted (2 per glyph), to at most 274
    #     (to 6 before the box's edge), on creation and after every later
    #     setText (updateAllInfo); a line that fits keeps its size.
    Patch(GUILD_TRAIN,
          "\tself.myacceleNumTxt:setPosition(ccp(10,22))\n",
          "\tself.myacceleNumTxt:setPosition(ccp(10,22))\n"
          "\t-- LOA private server (X-14): both counters end inside their box.\n"
          "\tfor _, l in ipairs({self.acceleNumTxt, self.myacceleNumTxt}) do\n"
          "\t\tpcall(function()\n"
          "\t\t\tlocal function loaFit(lbl)\n"
          "\t\t\t\tlocal w = lbl:getContentSize().width + 2 * #lbl:getString()\n"
          "\t\t\t\tlbl:setScale(w > 274 and 274 / w or 1)\n"
          "\t\t\tend\n"
          "\t\t\tlocal loaRaw = l.setString\n"
          "\t\t\tl.setString = function(lbl, ...)\n"
          "\t\t\t\tlocal r = loaRaw(lbl, ...)\n"
          "\t\t\t\tpcall(loaFit, lbl)\n"
          "\t\t\t\treturn r\n"
          "\t\t\tend\n"
          "\t\t\tloaFit(l)\n"
          "\t\tend)\n"
          "\tend\n"),
)
