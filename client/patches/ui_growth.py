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

# X-7 (T-150 remainder). Guild > Academy, the building panel (labelBg, 260 x
# 280, origin bottom-left): W-15 (ui_world) gave the white description and
# the orange tips each a 244 x 130 box, but in run 38b both were cut by
# their box (the engine's lines are taller than patch 12's measure, and a
# box clips what overflows it) and the description's top lines sat under
# the building's name banner, which covers the panel down to about y 238.
# In English each text loses its box height (244 wide, no height), so patch
# 12 wraps it on spaces at the stock 22 and nothing is clipped, loses the
# description's leading indent, and the block as drawn is scaled to its
# room and centred there: the description 128 to 232, the tips 6 to 122.
_ACADEMY_TEXTS = r'''    -- LOA private server (X-7): the two texts fit their room, see client/patches/ui_growth.py.
    pcall(function()
        local key = "ad0_"..techs[1].building
        for _, p in ipairs({{self.labelDesc, key.."_desc", 128, 232}, {self.labelTip, key.."_tips", 6, 122}}) do
            local l, t = p[1], g_lan:getTxt(p[2])
            if type(t) == "string" and t ~= "" and not t:find("[\227-\233]") then
                l:setDimensions(cc.size(244, 0))
                l:setString((t:gsub("^%s+", "")))
                local h, room = l:getContentSize().height, p[4] - p[3]
                l:setScale(h > room and room / h or 1)
                l:setPositionY((p[3] + p[4]) / 2)
            end
        end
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
)
