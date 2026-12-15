"""Client patches for heroes (H-n); see client/patches/__init__.py.

Layout facts used below: the game lays out in design units (1200 x 720,
ShowAll), so one unit is 1.5 px on the 2280 x 1080 frames of run 38a and the
fixes hold at any screen size. Widths were read off those frames
(C:/tmp/loa-run38a/frames) and the stock coordinates. Patch 12 (the English
text hook in MMGUICreator) wraps and shrinks a label only when it has a box;
the labels here had none, so each fix either gives the label a box, scales
it to the room it has, or lays the row out from the measured widths.
"""

from __future__ import annotations

from client.patch_type import Patch

UI = "scripts/app/game/view/ui/"
ROLE_INFO = UI + "roleUI/RoleUIInfoPanel.lua"
ROLE_LIST = UI + "RoleListUI.lua"
ATTR_ROW = UI + "roleUI/roleLeft/RoleAttrItemScrollRender.lua"
ATTR_PANEL = UI + "roleUI/roleLeft/RoleAttrPanel.lua"
BREAK = UI + "roleUI/roleLeft/RoleBreakthroughPanel.lua"
BREAK_ITEM = UI + "roleUI/roleLeft/roleBreak/RoleBreakInfoItem.lua"
BREAK_GUIDE = UI + "roleUI/RoleBreakInfoPanel.lua"
TAKE_EQUIP = UI + "roleUI/roleLeft/roleEquip/RoleUITakeEquipPanel.lua"
GET_EQUIP = UI + "roleUI/roleLeft/roleEquip/RoleEquipGetEquipPanel.lua"
REBIRTH = UI + "roleUI/roleRebirth/RoleRebirthPanel.lua"
ASCEND = UI + "roleUI/RoleCostStonePanel.lua"
SOUL_TIP = UI + "roleUI/roleLeft/roleEquip/RoleEquipGetSoulPanel.lua"
BEST_SOUL = UI + "roleUI/roleLeft/roleEquip/RoleGetBestSoulPanel.lua"
PATH_ROW = UI + "roleUI/roleLeft/roleEquip/RoleUIEquipGetPathRender.lua"
RUNE_CHARGE = UI + "rune/EnchantingPanel.lua"
PRAY = UI + "heroSoul/HeroPrayPanel.lua"
SOUL_ITEM = UI + "heroSoul/HeroUnEquippedSoulItem.lua"
TRAIN_CELL = UI + "train/TrainCell.lua"
ROLE_UI = UI + "RoleUI.lua"
GROWTH_LIST = UI + "heroGrowth/HeroGrowthListView.lua"
GODHEAD_CELL = UI + "godhead/GodHeadHeroCell.lua"
PET_INFO = UI + "petGrowth/PetInfoPanel.lua"
RUNE_HERO_CELL = UI + "rune/HeroCell.lua"
SOUL_FUNC_PATH = UI + "roleUI/roleLeft/roleEquip/RoleEquipGetSoulPathPanel2.lua"

# h07008 (" Rebirths", stock 转) after a count, singular for 1: the English
# word loses its final "s"; the Chinese has none, so it is unchanged.
def _rebirths(count: str) -> str:
    return (f'(toint({count}) == 1 and (g_lan:getTxt("h07008"):gsub("s$", "")) '
            f'or g_lan:getTxt("h07008"))')


# Scale a label (by its Lua expression) so it is at most `room` wide.
def _fit(label: str, room: str) -> str:
    return (f"local w = {label}:getContentSize().width; "
            f"{label}:setScale(w > {room} and {room} / w or 1)")


PATCHES: tuple[Patch, ...] = (
    # H-1 (T-003). RoleUIInfoPanel: the hero name sits on the same class
    #     strip as the hero list's (centred at x 159 of the 248 strip), with
    #     no box; "Astral Hunter+3" ran over the class badge and its "+3"
    #     under the side tabs. Same rule as patch 23 on the list: a name
    #     wider than 142 is scaled down.
    Patch(ROLE_INFO,
          "    self.heroNameTfd:setString(tempHeroName);\n",
          "    self.heroNameTfd:setString(tempHeroName);\n"
          "    " + _fit("self.heroNameTfd", "142") + "\n"),
    # H-2 (T-006). RoleUIInfoPanel: the EXP value starts after "EXP:"
    #     (patch 13) and "252287/252000" ran under the side-tab column, which
    #     starts near x 618; scaled to end by x 610, as patch 21 does for the
    #     rebirth count.
    Patch(ROLE_INFO,
          '        self.expTfd:setString(data.xp .. "/" .. tempAry1[1].hero_xp_for_next_level);\n'
          "    end\n",
          '        self.expTfd:setString(data.xp .. "/" .. tempAry1[1].hero_xp_for_next_level);\n'
          "    end\n"
          "    local room = 610 - self.expTfd:getPositionX(); "
          + _fit("self.expTfd", "room") + "\n"),
    # H-3 (T-007). RoleAttrItemScrollRender: the value starts 10 left of the
    #     name's end, which hid the full-width Chinese colon; the English
    #     names end in an ASCII colon ("HP:"), so the value covered it
    #     ("HP13475"). Only a name ending in the full-width colon keeps -10;
    #     any other gets a 6-unit gap.
    Patch(ATTR_ROW,
          "    self.attrTfd1:setPosition(ccp(self.nameTfd:getContentSize().width-10, 0));\n",
          "    local loaGap = tostring(nameStr):find(\"\\239\\188\\154$\") and -10 or 6\n"
          "    self.attrTfd1:setPosition(ccp(self.nameTfd:getContentSize().width + loaGap, 0));\n"),
    # H-4 (T-010). RoleAttrPanel: the name runs in a 195-wide marquee box
    #     that scrolls whatever is wider, so "Astral Hunter+3" (a few units
    #     too wide) scrolled with its "+3" cut. A name up to 1.5 times the
    #     box gets a smaller font so it fits and stays still; longer names
    #     still scroll. The marquee's own setString wrapper restarts the
    #     scroll and recentres a name that fits.
    Patch(ATTR_PANEL,
          "    self.nameTfd:setString(tempHeroName);\n",
          "    self.nameTfd:setFontSize(24)\n"
          "    self.nameTfd:setString(tempHeroName);\n"
          "    local loaW = self.nameTfd:getContentSize().width\n"
          "    if loaW > 190 and loaW < 190 * 1.5 then\n"
          "        self.nameTfd:setFontSize(math.floor(24 * 190 / loaW))\n"
          "        self.nameTfd:setString(tempHeroName)\n"
          "    end\n"),
    # H-5 (T-001). RoleListUI: the class tab labels are right-aligned to end
    #     at x -38 of a tab whose plate spans about -113..0; "Marksman" at 28
    #     started left of the plate. Centred on the plate at -56 and scaled to
    #     at most 100 wide.
    Patch(ROLE_LIST,
          "        local tabTfd1 = g_cocoGUI_creator:createMMLabel(tempTabTxtAry[k], 28, ccp(-38, -2), nil, nil, true);\n"
          "        tabTfd1:setColor(g_colorManager.C3_WHITE);\n"
          "        tabTfd1:setAnchorPoint(ccp(1, 0.5));\n",
          "        local tabTfd1 = g_cocoGUI_creator:createMMLabel(tempTabTxtAry[k], 28, ccp(-56, -2), nil, nil, true);\n"
          "        tabTfd1:setColor(g_colorManager.C3_WHITE);\n"
          "        tabTfd1:setAnchorPoint(ccp(0.5, 0.5));\n"
          "        " + _fit("tabTfd1", "100") + "\n"),
    # H-6 (T-243). RoleListUI: the "Show Awakenable Heroes" checkbox sits at
    #     x 920 and its label runs to about x 1263, past the 1200-wide design;
    #     the 1184-px game view at 1280x720 cut it. The label now ends at x
    #     1085 (the tab column's right edge, 1093) and the checkbox moves to
    #     just left of where the label starts.
    Patch(ROLE_LIST,
          "    txt:setPosition(ccp(self.onlyAwakeBtn:getPositionX()+20,self.onlyAwakeBtn:getPositionY()))\n",
          "    txt:setPosition(ccp(self.onlyAwakeBtn:getPositionX()+20,self.onlyAwakeBtn:getPositionY()))\n"
          "    txt:setAnchorPoint(ccp(1, 0.5)); txt:setPosition(ccp(1085, -15))\n"
          "    self.onlyAwakeBtn:setPosition(ccp(1085 - txt:getContentSize().width - 20, -15))\n"),
    # H-7 (T-013). RoleBreakthroughPanel: the "Breakthrough Lv. +N" header
    #     (centred at x -110 of the panel) ran into the hero name box on its
    #     right; scaled to at most 270 wide, at creation and on each refresh.
    Patch(BREAK,
          "\tself.subTitle = subTitle\n",
          "\tself.subTitle = subTitle\n"
          "\t" + _fit("subTitle", "270") + "\n"),
    Patch(BREAK,
          '\t\tself.subTitle:setString(g_lan:getTxt("h12001",{self.curBreakLevel}))\n',
          '\t\tself.subTitle:setString(g_lan:getTxt("h12001",{self.curBreakLevel}))\n'
          "\t\t" + _fit("self.subTitle", "270") + "\n"),
    # H-8 (T-014). RoleBreakthroughPanel: "Breakthrough Points" at 32 is
    #     about 347 wide on a 227-wide orb and reached the Growth Bonus box;
    #     scaled to at most 230.
    Patch(BREAK,
          "    desLabel1:setColor(g_colorManager.C3_YELLOW)\n"
          "    self.topLeftNode:addChild(desLabel1)\n",
          "    desLabel1:setColor(g_colorManager.C3_YELLOW)\n"
          "    self.topLeftNode:addChild(desLabel1)\n"
          "    " + _fit("desLabel1", "230") + "\n"),
    # H-9 (T-012). RoleBreakthroughPanel resource row: "Breakthrough Stone :"
    #     was centred at x -210 for three Chinese glyphs, its count drawn at a
    #     fixed -150 (over the "t", "S0one"), the + button at -50 and "Breakthrough
    #     Cost:" centred at 100, running under the side tabs. The row is now
    #     laid out left to right from -280 using the measured widths: label,
    #     count (56 reserved), + button, cost label, stone icon, cost count
#     (about 70 reserved);
    #     both labels share one scale so the row ends by about x 280.
    Patch(BREAK,
          "    txtLabel4:setPosition(ccp(posX + 35,0))\n"
          "    resPanel:addChild(txtLabel4)\n"
          "    self.costLabel = txtLabel4\n",
          "    txtLabel4:setPosition(ccp(posX + 35,0))\n"
          "    resPanel:addChild(txtLabel4)\n"
          "    self.costLabel = txtLabel4\n"
          "    -- LOA private server (H-9): the row laid out from the measured widths.\n"
          "    do\n"
          "        local w1 = txtLabel1:getContentSize().width\n"
          "        local w3 = txtLabel3:getContentSize().width\n"
          "        local bw = add_btn:getContentSize().width\n"
          "        local s = math.min(1, (560 - 200 - bw) / (w1 + w3))\n"
          "        local x = -280\n"
          "        txtLabel1:setAnchorPoint(ccp(0, 0.5)); txtLabel1:setScale(s); txtLabel1:setPosition(ccp(x, 0))\n"
          "        x = x + w1 * s + 6\n"
          "        txtLabel2:setPosition(ccp(x, 0))\n"
          "        x = x + 56 + 6\n"
          "        add_btn:setPosition(ccp(x + bw / 2, 0))\n"
          "        x = x + bw + 16\n"
          "        txtLabel3:setAnchorPoint(ccp(0, 0.5)); txtLabel3:setScale(s); txtLabel3:setPosition(ccp(x, 0))\n"
          "        x = x + w3 * s + 10\n"
          "        stoneImg:setPosition(ccp(x + 15, 0))\n"
          "        txtLabel4:setPosition(ccp(x + 35, 0))\n"
          "    end\n"),
    # H-10 (T-016). RoleBreakthroughPanel footer: two lines with no box, the
    #     second about 900 wide, ran over the hero card and under the side
    #     tabs (at 720p also off the screen). Now in a 580 x 72 box, centred:
    #     patch 12 wraps and shrinks it to three lines inside the panel, 8
    #     higher so the extra line stays above the panel's bottom edge.
    Patch(BREAK,
          "\tlocal desLabel = g_cocoGUI_creator:createMMLabel(desStr,20)\n"
          "\tdesLabel:setPosition(ccp(0,40))\n",
          "\tlocal desLabel = g_cocoGUI_creator:createMMLabel(desStr,20,nil,cc.size(580,72),kCCTextAlignmentCenter)\n"
          "\tdesLabel:setPosition(ccp(0,48))\n"),
    # H-11 (T-015). RoleBreakInfoItem: the growth value is centred at the
    #     name's width + 15, so its left half covered the name's colon
    #     ("HP0.0%"). It is set first and then placed so its left edge starts
    #     8 after the name (6 more to absorb one more digit later); the green
    #     "+N%" keeps its stock offset from the value's right edge.
    Patch(BREAK_ITEM,
          "    attrTfd:setPosition(ccp(attrNameTfd:getContentSize().width + 15, 15))\n"
          "    attrTfd:setString(g_tools:rateToPercent(data.value))\n",
          "    attrTfd:setString(g_tools:rateToPercent(data.value))\n"
          "    attrTfd:setPosition(ccp(attrNameTfd:getContentSize().width + 14 + "
          "attrTfd:getContentSize().width / 2, 15))\n"),
    # H-12 (T-017). RoleBreakInfoPanel: the guide sentence is one line of 8
    #     parts at 28 starting at x -370 of an 850-wide dialog and ran off the
    #     screen. Scaled to at most 740 wide so it ends by x 370 (patch 22's
    #     way).
    Patch(BREAK_GUIDE,
          "  local tempNode = g_gameUI_Tools:createContentNode(msgTab);\n",
          "  local tempNode, loaW = g_gameUI_Tools:createContentNode(msgTab);\n"
          "  if loaW and loaW > 740 then tempNode:setScale(740 / loaW) end\n"),
    # H-13 (T-018). RoleBreakInfoPanel: "You can get Breakthrough Stones from
    #     Hero Trial. Good luck!" was placed 50 below the dialog, over the
    #     panel footer behind it. Now inside the dialog's bottom (y -195 of a
    #     450-high dialog) and scaled to at most 760 wide.
    Patch(BREAK_GUIDE,
          "    infoLabel:setPosition(ccp(0,self.winSize.height/(-2)-50))\n",
          "    infoLabel:setPosition(ccp(0,self.winSize.height/(-2)+30))\n"
          "    " + _fit("infoLabel", "760") + "\n"),
    # H-14 (T-020). RoleUITakeEquipPanel: "Once equipped, it will be bound to
    #     this Hero" (about 597 wide at 24) ran past both edges of the
    #     393-wide tip. Given a 370-wide centred box at 22, so patch 12 wraps
    #     it to two lines; centred 4 lower and the red level requirement 11
    #     lower so the two lines clear it.
    Patch(TAKE_EQUIP,
          "    self.infoStc = g_cocoGUI_creator:createMMLabel(\"\", 24, ccp(207, 164), nil, nil, true);\n"
          "    self.infoStc:setColor(g_colorManager.C3_WHITE1);\n"
          "    \n"
          "    self.infoStc1 = g_cocoGUI_creator:createMMLabel(\"\", 24, ccp(207, 131));\n",
          "    self.infoStc = g_cocoGUI_creator:createMMLabel(\"\", 22, ccp(207, 160), "
          "CCSize(370, 0), kCCTextAlignmentCenter, true);\n"
          "    self.infoStc:setColor(g_colorManager.C3_WHITE1);\n"
          "    \n"
          "    self.infoStc1 = g_cocoGUI_creator:createMMLabel(\"\", 24, ccp(207, 120));\n"),
    # H-15 (T-021, layout part of T-022). RoleRebirthPanel: the Growth Bonus
    #     note (about 940 wide) ran past both edges of the 628-wide dialog:
    #     now in a 590-wide centred box, wrapped by patch 12, 3 higher. The
    #     line under it, "After Rebirth" + red "Hero will be reset to Lv.N." +
    #     "Reincarnate?", was three labels placed for Chinese widths: glued
    #     together and past the right edge. They are laid out in a row with
    #     6-unit gaps, centred, at y 245 (below the wrapped note), scaled
    #     together to at most 590; again whenever the level text changes.
    Patch(REBIRTH,
          "    local descLabel1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt(\"h07009\"), 24)\n"
          "    descLabel1:setPosition(ccp(panelSize.width/2,295))\n",
          "    local descLabel1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt(\"h07009\"), 24, nil, "
          "cc.size(590, 0), kCCTextAlignmentCenter)\n"
          "    descLabel1:setPosition(ccp(panelSize.width/2,298))\n"),
    Patch(REBIRTH,
          "    descLabel4:setPosition(tempPos4)\n"
          "    self.normalLayer:addChild(descLabel4)\n",
          "    descLabel4:setPosition(tempPos4)\n"
          "    self.normalLayer:addChild(descLabel4)\n"
          "    self.loaRebirthLine = {descLabel2, descLabel3, descLabel4}\n"
          "    self:loaFitRebirthLine()\n"),
    Patch(REBIRTH,
          "function RoleRebirthPanel:init()\n",
          "-- LOA private server (H-15): the three parts of the rebirth line in a\n"
          "-- row, centred on the 628-wide dialog, at most 590 wide.\n"
          "function RoleRebirthPanel:loaFitRebirthLine()\n"
          "    local l = self.loaRebirthLine\n"
          "    if l == nil then return end\n"
          "    local w, total = {}, 12\n"
          "    for i = 1, 3 do w[i] = l[i]:getContentSize().width; total = total + w[i] end\n"
          "    local s = total > 590 and 590 / total or 1\n"
          "    local x = 314 - total * s / 2\n"
          "    for i = 1, 3 do\n"
          "        l[i]:setAnchorPoint(ccp(0, 0.5)); l[i]:setScale(s); l[i]:setPosition(ccp(x, 245))\n"
          "        x = x + (w[i] + 6) * s\n"
          "    end\n"
          "end\n"
          "\n"
          "function RoleRebirthPanel:init()\n"),
    Patch(REBIRTH,
          "    self.RebirthLevel:setString(g_lan:getTxt(\"h07010\",{numlevel}))\n",
          "    self.RebirthLevel:setString(g_lan:getTxt(\"h07010\",{numlevel}))\n"
          "    self:loaFitRebirthLine()\n"),
    # H-16 (T-025). RoleCostStonePanel: the Ascension Stones note is one line
    #     of about 1600 units at 24 under a 920-wide panel, cut at the
    #     screen's right and bottom edges. Scaling it to 900 wide (the first
    #     fix) left it cut in run 38b: the engine itself breaks a line that
    #     long and the second line fell below the screen. It now gets a
    #     900-wide box with no height at 20, which patch 12 wraps on spaces
    #     (two lines), and the block is scaled to the 44 between the circle
    #     and the screen's bottom edge, centred 8 higher (y -292).
    Patch(ASCEND,
          '    local  bottomLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h20014"),24)\n'
          "    bottomLabel:setColor(g_colorManager.C3_YELLOW)\n"
          "    bottomLabel:setPosition(0,-300)\n",
          '    local  bottomLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h20014"),20,nil,'
          "cc.size(900, 0),kCCTextAlignmentCenter)\n"
          "    bottomLabel:setColor(g_colorManager.C3_YELLOW)\n"
          "    bottomLabel:setPosition(0,-292)\n"
          "    local loaH = bottomLabel:getContentSize().height; "
          "bottomLabel:setScale(loaH > 44 and 44 / loaH or 1) -- LOA private server (H-16)\n"),
    # H-17 withdrawn: T-026 (soulstone side tabs) is handled by the generic
    #     side-tab hook G-1 in ui_generic.py.
    # H-18 (T-027, T-031). The soulstone tip is two panels stacked: on the
    #     Mystic Soulstone tab RoleGetBestSoulPanel (z 100, same 420 x 648
    #     background) covers RoleEquipGetSoulPanel. Each draws its own name
    #     and its own "(Hero ... Upgrade Materials)" line at x 150 with no
    #     box; in English both run past the 420-wide background, so the
    #     covered panel's line and name showed beyond its edge ("...erials)
    #     Materials)", the purple "(Hunter)" ghost) and the side tab covered
    #     the visible line. In both panels the name is scaled to at most 255
    #     (it ends by x 405) and the materials line gets a 225 x 56 box (it
    #     ends before the tab at x 380), wrapped and shrunk by patch 12, its
    #     top 10 under the count line; so the covered panel's copy stays
    #     behind the cover. 56 is above 1.8 lines at 22, so patch 12 wraps
    #     on spaces: a 48-high box was a one-line box, which shrank the line
    #     to size 12 and the engine still broke it ("Mater|ials", run 38b).
    Patch(SOUL_TIP,
          "    self.nameTfd:setString(self.itemVo.name);\n"
          "    self.nameTfd:setColor(g_colorManager:getQualityColor(self.itemVo.quality));\n"
          "    self.nameTfd:setAnchorPoint(ccp(0, 0));\n",
          "    self.nameTfd:setString(self.itemVo.name);\n"
          "    self.nameTfd:setColor(g_colorManager:getQualityColor(self.itemVo.quality));\n"
          "    self.nameTfd:setAnchorPoint(ccp(0, 0));\n"
          "    " + _fit("self.nameTfd", "255") + "\n"),
    Patch(SOUL_TIP,
          "    self.nameTfd:setString(self.itemVo.name)\n",
          "    self.nameTfd:setString(self.itemVo.name)\n"
          "    " + _fit("self.nameTfd", "255") + "\n"),
    Patch(SOUL_TIP,
          "        self.txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt(\"f00411\"), 22, "
          "ccp(165-15,self.soulNumTfd:getPositionY()-32));\n",
          "        self.txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt(\"f00411\"), 22, "
          "ccp(165-15,self.soulNumTfd:getPositionY()-38), cc.size(225, 56));\n"),
    *[Patch(BEST_SOUL,
            "    self.nameTfd:setString(\"\");\n"
            "    self.nameTfd:setString(self.itemVo.name);\n" + after,
            "    self.nameTfd:setString(\"\");\n"
            "    self.nameTfd:setString(self.itemVo.name);\n"
            "    " + _fit("self.nameTfd", "255") + "\n" + after)
      # updateItemVo (tab change) and init
      for after in ("\n\n    self:removeChildByTag(6545)\n", "\n    self.soulNumTfd = ")],
    Patch(BEST_SOUL,
          "        self.txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt(\"f00410\"), 22, "
          "ccp(165-15,self.soulNumTfd:getPositionY()-32));\n",
          "        self.txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt(\"f00410\"), 22, "
          "ccp(165-15,self.soulNumTfd:getPositionY()-38), cc.size(225, 56));\n"),
    # H-19 (T-029). RoleUIEquipGetPathRender: the stage name starts at x -25
    #     of a 330-wide row whose text area ends at 155, with no box;
    #     "Cross-Server Showdown" ran out of the row and was clipped. Scaled
    #     to the room left on its line: 180, less the chapter text when that
    #     shares the line (type other than 2 and 11), never below 90.
    Patch(PATH_ROW,
          "    if toint(data.chapterVo.type) == 2 then\n"
          "        tempStageTfd:setPosition(ccp(155, -35));\n"
          "    end\n",
          "    if toint(data.chapterVo.type) == 2 then\n"
          "        tempStageTfd:setPosition(ccp(155, -35));\n"
          "    end\n"
          "    -- LOA private server (H-19): the stage name fits its line.\n"
          "    local loaRoom = 180\n"
          "    if toint(data.chapterVo.type) ~= 2 and toint(data.chapterVo.type) ~= 11 then\n"
          "        loaRoom = math.max(90, 180 - tempStageTfd:getContentSize().width - 8)\n"
          "    end\n"
          "    " + _fit("self.battleName", "loaRoom") + "\n"
          "    self.loaStageTfd = tempStageTfd\n"),
    # H-20 (T-030). RoleUIEquipGetPathRender: on rows whose chapter line
    #     ("Chapter 9") is the second line, right-aligned to end at x 155, the
    #     red "Unlocks after clearing" status was centred at x 21 on the same
    #     line, and the two were drawn over each other. On those rows the
    #     status now starts at x -150 (over the lower edge of the chapter
    #     picture) and is scaled to end 8 before the chapter text.
    #     (T-030 remainder) Run 38b: readable, but the red text lay over the
    #     picture (x -157 to -31). The status now starts at x -25, under the
    #     stage name and clear of the picture, and the status, an 8 gap and
    #     the chapter text share one scale so the line fits -25 to 155;
    #     widths count the stroke (2 per glyph). The status sits on the
    #     chapter text's baseline (anchor bottom-left at y -35).
    Patch(PATH_ROW,
          "            tempTfd1:setString(g_lan:getTxt(\"d00193\"));--关卡未开启\n"
          "            tempTfd1:setColor(g_colorManager.C3_RED);\n"
          "            if self.leftNumTfd then\n"
          "                self.leftNumTfd:setVisible(false);\n"
          "            end\n"
          "        end\n",
          "            tempTfd1:setString(g_lan:getTxt(\"d00193\"));--关卡未开启\n"
          "            tempTfd1:setColor(g_colorManager.C3_RED);\n"
          "            if self.leftNumTfd then\n"
          "                self.leftNumTfd:setVisible(false);\n"
          "            end\n"
          "        end\n"
          "        -- LOA private server (H-20): the status clears the chapter line.\n"
          "        local loaSt = self.loaStageTfd\n"
          "        if loaSt and loaSt:isVisible() and loaSt:getPositionY() < 0 then\n"
          "            local ws = tempTfd1:getContentSize().width + 2 * #tempTfd1:getString()\n"
          "            local wc = loaSt:getContentSize().width + 2 * #loaSt:getString()\n"
          "            local k = math.min(1, 180 / (ws + 8 + wc))\n"
          "            tempTfd1:setAnchorPoint(ccp(0, 0)); tempTfd1:setPosition(ccp(-25, -35)); "
          "tempTfd1:setScale(k)\n"
          "            loaSt:setScale(k)\n"
          "        end\n"),
    # H-21 (N-12). RoleEquipGetEquipPanel: the item-change listener is
    #     registered in the constructor and reads self.itemVo, which only
    #     updatePanelData sets; an item notification in between (the tutorial
    #     equip) raised "attempt to index field 'itemVo' (a nil value)" at
    #     :44. The listener now waits for the panel's item.
    Patch(GET_EQUIP,
          "    uf_eventManager:addEventListener(g_class.MMEvent.INFO_CHANGE_NTF_ITEM, function( selfNode, target, data )\n"
          "        local hadNum = g_roleData:getItemNum(self.itemVo.entry);\n",
          "    uf_eventManager:addEventListener(g_class.MMEvent.INFO_CHANGE_NTF_ITEM, function( selfNode, target, data )\n"
          "        if self.itemVo == nil then return end -- LOA private server (H-21)\n"
          "        local hadNum = g_roleData:getItemNum(self.itemVo.entry);\n"),
    # H-22 (T-202). EnchantingPanel: "Rune Energy:" at 28 starts at x 310
    #     and the energy bar at 438, so the bar covered "rgy:". The label is
    #     right-aligned to end at 428 (it grows left, toward the rune icon
    #     that ends near 165) and scaled if it is ever wider than 250.
    Patch(RUNE_CHARGE,
          "    label:setPosition(ccp(310,50));\n"
          "    label:setAnchorPoint(ccp(0,0.5));\n",
          "    label:setPosition(ccp(428,50));\n"
          "    label:setAnchorPoint(ccp(1,0.5));\n"
          "    " + _fit("label", "250") + "\n"),
    # H-23 (T-227). HeroPrayPanel: "Cost per Use:" is right-aligned to end at
    #     x -30, between the Pray Once button (right edge about -146) and the
    #     coin; the English label started under the button. Scaled to at
    #     most 112 wide.
    Patch(PRAY,
          "\tdecLable:setPosition(ccp(-30,0))\n",
          "\tdecLable:setPosition(ccp(-30,0))\n"
          "\t" + _fit("decLable", "112") + "\n"),
    # H-24 (T-228). HeroPrayPanel: the small Summon button sits at (290, 40)
    #     of the tower row, the height of the fifth tower's name (tower at x
    #     405, name 80 below it); the English name ("... God's Blessing",
    #     about 325 wide) reaches x 242, under the button. The button moves
    #     50 up, between the fourth and fifth towers, clear of the name. Run
    #     38b still showed the button's corner touching the start of the red
    #     name; it goes 15 higher (y 105), a 30-unit gap above the name.
    Patch(PRAY,
          "\tbtnPanel:setPosition(ccp(290,40))\n",
          "\tbtnPanel:setPosition(ccp(290,105))\n"),
    # H-25 (T-228). HeroUnEquippedSoulItem: the soul captions under the
    #     icons have no box and ran into each other ("EXP PoolHit SoulM.DEF
    #     Soul"). Scaled to the 115 cell less 12, counting the stroke (2 per
    #     glyph, which the label's own width leaves out): at "cell less 4"
    #     without it, run 38b still showed "EXP Pool" and "Hit Soul" glued.
    Patch(SOUL_ITEM,
          "\t\tself.soul_name:setString(name)\n",
          "\t\tself.soul_name:setString(name)\n"
          "\t\tlocal loaW = self.soul_name:getContentSize().width + 2 * #name; "
          "self.soul_name:setScale(loaW > self.cellSize.width - 12 and "
          "(self.cellSize.width - 12) / loaW or 1) -- LOA private server (H-25)\n"),
    # H-26 (T-041, T-022 "1 Rebirths"). The rebirth count is written as the
    #     number followed by h07008 (" Rebirths"), one key for every count, so
    #     the wording cannot give "1 Rebirth". A count of 1 now takes the word
    #     without its final "s" in the four places that build it: the hero
    #     info panel (RoleUIInfoPanel:194, the line patch 21 already
    #     follows), the rebirth dialog's "after" title (RoleRebirthPanel:236)
    #     and the training cell (TrainCell:361 and :547; a train screen, kept
    #     here so the fix stays in one place).
    Patch(ROLE_INFO,
          'self.reBirthLvTfd:setString(tostring(rebirthLv) .. g_lan:getTxt("h07008"))',
          "self.reBirthLvTfd:setString(tostring(rebirthLv) .. " + _rebirths("rebirthLv") + ")"),
    Patch(REBIRTH,
          '\tself.nextTitleLabel:setString((self.curRebirthLv + 1) .. g_lan:getTxt("h07008"))\n',
          "\tself.nextTitleLabel:setString((self.curRebirthLv + 1) .. "
          + _rebirths("self.curRebirthLv + 1") + ")\n"),
    Patch(TRAIN_CELL,
          '\trebirthLabel:setString(self.transmigrate_level .. g_lan:getTxt("h07008"))\n',
          "\trebirthLabel:setString(self.transmigrate_level .. "
          + _rebirths("self.transmigrate_level") + ")\n"),
    Patch(TRAIN_CELL,
          'self.rebirthLabel:setString(self.transmigrate_level .. g_lan:getTxt("h07008"))\n',
          "self.rebirthLabel:setString(self.transmigrate_level .. "
          + _rebirths("self.transmigrate_level") + ")\n"),
    # H-27 (T-009). RoleUI side tabs: each title (patch 19, laid out by G-1)
    #     is centred about 21 units above its tab's art (run 38a frames:
    #     Equip 23, Skills 21, Attributes 29), so the selected tab's art,
    #     which is drawn lower, left the title on its top edge and the
    #     Attributes title looked missing. The title moves 21 down (y -15 to
    #     -36), centred on its own tab; its 96 length stays inside the tab.
    Patch(ROLE_UI,
          "        tabTfd1:setAnchorPoint(ccp(1, 0.5));\n"
          "        tepmTab:addNode(tabTfd1, 100);\n",
          "        tabTfd1:setAnchorPoint(ccp(1, 0.5));\n"
          "        tabTfd1:setPositionY(-36);\n"
          "        tepmTab:addNode(tabTfd1, 100);\n"),
    # H-28 (T-225). HeroGrowthListView (Growth > Stars, the hero list): the
    #     footer "Hero unlocks Stars at Purple +1 quality" is centred under
    #     the list with no box and ran past the panel's right edge; scaled to
    #     the panel width less 20.
    Patch(GROWTH_LIST,
          "\tinfoLabel:setPosition(ccp(self.bg:getContentSize().width/2,30))\n",
          "\tinfoLabel:setPosition(ccp(self.bg:getContentSize().width/2,30))\n"
          "\t" + _fit("infoLabel", "(self.bg:getContentSize().width - 20)") + "\n"),
    # H-29 (T-226). GodHeadHeroCell (Divinity > Select Hero): the hero name
    #     sits 30 right of the class strip's centre like the hero list's
    #     (patch 23), and ran over the badge and into the note after it;
    #     scaled to at most 140. The note "Max a Divinity to unlock the next"
    #     starts at x 25 and ran past the row, whose plank ends near x 400;
    #     scaled to at most 370.
    Patch(GODHEAD_CELL,
          "    local name = g_cocoGUI_creator:add_txt_mm(22,tempHeroName,30,10,img_type);\n",
          "    local name = g_cocoGUI_creator:add_txt_mm(22,tempHeroName,30,10,img_type);\n"
          "    " + _fit("name", "140") + "\n"),
    Patch(GODHEAD_CELL,
          "    label:setAnchorPoint(ccp(0,0.5))\n"
          "    self.bg:addNode(label);\n",
          "    label:setAnchorPoint(ccp(0,0.5))\n"
          "    self.bg:addNode(label);\n"
          "    " + _fit("label", "370") + "\n"),
    # H-30 (T-231, the cost row). PetInfoPanel (Growth > Divine Beast): each
    #     cost item gets a 200-wide cell, the amount starting 60 after the
    #     icon and "(Owned: N)" after it; in English the pair ran into the
    #     next icon and past the panel. The two are scaled together to at
    #     most 132 wide, so they end 8 before the next cell.
    Patch(PET_INFO,
          "\t\thaveLabel:setPosition(ccp(posX,posY+30))\n"
          "\t\tself.costInfoPanel:addChild(haveLabel)\n",
          "\t\thaveLabel:setPosition(ccp(posX,posY+30))\n"
          "\t\tself.costInfoPanel:addChild(haveLabel)\n"
          "\t\tlocal loaS = math.min(1, 132 / (costLabel:getContentSize().width + "
          "haveLabel:getContentSize().width))\n"
          "\t\tcostLabel:setScale(loaS); haveLabel:setScale(loaS)\n"
          "\t\thaveLabel:setPosition(ccp(costLabel:getPositionX() + "
          "costLabel:getContentSize().width * loaS, posY+30))\n"),
    # H-31 (T-003, the runes2 location). rune/HeroCell (Runes > Add Hero >
    #     Select Hero): the hero name is centred 30 right of the class strip's
    #     centre, as in GodHeadHeroCell (H-29), and the badge ends about 73
    #     left of the name's centre (run 38b runes2: badge to x 442, name
    #     centre 515 at 1280 x 720); "Dark Ringwraith+3" ran over the badge.
    #     Scaled, stroke included (2 per glyph), to at most 136 wide, so it
    #     starts 5 after the badge.
    Patch(RUNE_HERO_CELL,
          "    local name = g_cocoGUI_creator:add_txt_mm(22,tempHeroName,30,10,img_type);\n",
          "    local name = g_cocoGUI_creator:add_txt_mm(22,tempHeroName,30,10,img_type);\n"
          "    local loaW = name:getContentSize().width + 2 * #tempHeroName; "
          "name:setScale(loaW > 136 and 136 / loaW or 1) -- LOA private server (H-31)\n"),
    # H-32 (N-04, H2-1). RoleBreakthroughPanel: the hero name is centred on
    #     the name plate at 28 with no box; "Astral Hunter+3" ran past the
    #     plate's right end under the window's X. Run 39 (hero-brk,
    #     hero-brk-after) showed the first fix, a smaller font size, changed
    #     nothing on screen: this engine's labels do not redraw on
    #     setFontSize, and the measure left out the stroke. Measured there,
    #     the plate runs from x 845 to the X button at about 1052 with the
    #     name centred at 957, so the name may be 190 wide as drawn; the
    #     drawn "Astral Hunter+3" is 243 (837 to 1080), its label width
    #     plus 2 per glyph of stroke. The name is now scaled to 190 as
    #     drawn, and the level-up bounce, which scales it up to 1.5 and back
    #     to 1, goes to 1.5 times that scale and back to it.
    Patch(BREAK,
          "\t\tself.heroName:setString(tempHeroName)\t\t\t\n",
          "\t\tself.heroName:setString(tempHeroName)\t\t\t\n"
          "\t\t-- LOA private server (H-32): the name fits its plate.\n"
          "\t\tlocal loaW = self.heroName:getContentSize().width + 2 * #tempHeroName\n"
          "\t\tself.loaNameScale = loaW > 190 and 190 / loaW or 1\n"
          "\t\tself.heroName:setScale(self.loaNameScale)\n"),
    Patch(BREAK,
          "\t\t\tself.heroName:runAction(tempSquece)\n",
          "\t\t\tlocal loaK = self.loaNameScale or 1 -- LOA private server (H-32)\n"
          "\t\t\ttempSquece = transition.sequence({CCScaleTo:create(0.2, loaK * 1.5), "
          "CCScaleTo:create(0.05, loaK)})\n"
          "\t\t\tself.heroName:runAction(tempSquece)\n"),
    # H-33 (N-04, H2-2). RoleBreakInfoItem (the Growth Bonus rows, 220-wide
    #     cells from x 5, clipped by the list): name, value and the green
    #     "+10%" ran past the panel's inner edge, and the list cut the "%"
    #     on the longer rows. The first fix shrank the font when the row
    #     passed 205 by the labels' own widths; run 39 still lost the "%" on
    #     M.DEF and Agility: the stroke (2 per glyph) was not counted, so the
    #     Agility row measured about 185 while it drew 217 (x 855 to 1072,
    #     the panel's inner edge at about 1060), and setFontSize does not
    #     redraw these labels anyway. The row (value 8 after the name, "+N%"
    #     5 after the value) is now scaled as a whole to at most 205 as
    #     drawn, stroke counted, at creation and after each update; the two
    #     positions the update animation moves between follow, and the
    #     bounce of the value and of "+N%" ends at the row's scale.
    Patch(BREAK_ITEM,
          "function RoleBreakInfoItem:ctor(data, size)\n",
          "-- LOA private server (H-33): the row fits its cell, see client/patches/ui_heroes.py.\n"
          "local function loaFitBreakRow(self)\n"
          "    pcall(function()\n"
          "        local n, v, a = self.attrNameTfd, self.attrTfd, self.attrTfd1\n"
          "        local function drawn(l) return l:getContentSize().width + 2 * #l:getString() end\n"
          "        local total = drawn(n) + 8 + drawn(v) + 5 + drawn(a)\n"
          "        local k = total > 205 and 205 / total or 1\n"
          "        self.loaK = k\n"
          "        n:setScale(k); v:setScale(k); a:setScale(k)\n"
          "        local nw, vw, aw = n:getContentSize().width * k, v:getContentSize().width * k,\n"
          "            a:getContentSize().width * k\n"
          "        v:setPositionX(nw + 8 * k + vw / 2)\n"
          "        a:setPositionX(v:getPositionX() + vw / 2 + 5 * k + aw / 2)\n"
          "        self.attrPos1 = ccp(v:getPosition())\n"
          "        self.attrPos2 = ccp(a:getPosition())\n"
          "    end)\n"
          "end\n"
          "\n"
          "-- a bounce from the row's scale k up to 1.25 k and back, ending at the\n"
          "-- scale the row has when it ends\n"
          "local function loaBounce(self, label)\n"
          "    local k = self.loaK or 1\n"
          "    return transition.sequence({CCScaleTo:create(0.2, k * 1.25), CCScaleTo:create(0.05, k),\n"
          "        CCCallFunc:create(function() label:setScale(self.loaK or 1) end)})\n"
          "end\n"
          "\n"
          "function RoleBreakInfoItem:ctor(data, size)\n"),
    Patch(BREAK_ITEM,
          "    self:ignoreContentAdaptWithSize(false);\n"
          "    self:setSize(cc.size(100, 30));\n",
          "    loaFitBreakRow(self) -- LOA private server (H-33)\n"
          "    self:ignoreContentAdaptWithSize(false);\n"
          "    self:setSize(cc.size(100, 30));\n"),
    Patch(BREAK_ITEM,
          "            self.attrTfd1:setString(\"\")\n"
          "        end\n",
          "            self.attrTfd1:setString(\"\")\n"
          "        end\n"
          "        loaFitBreakRow(self) -- LOA private server (H-33)\n"),
    *[Patch(BREAK_ITEM,
            f"            self.{lbl}:runAction(tempSquece)\n",
            f"            tempSquece = loaBounce(self, self.{lbl}) -- LOA private server (H-33)\n"
            f"            self.{lbl}:runAction(tempSquece)\n")
      for lbl in ("attrTfd", "attrTfd1")],
    # H-34 (T-017 remainder). RoleBreakInfoPanel: the guide sentence and each
    #     player record are runs laid end to end, a run's offsetPos.x being
    #     the gap after it; the hero name and h12013 had none, so English
    #     read "Astral HunterBreak Through To+ 1". Both get the 10 the other
    #     words have (Chinese gets the same small gap). The "*" after "Stone"
    #     is the wording of h12011 (a request to localise/write.py).
    *[Patch(BREAK_GUIDE,
            f"{ind}{{type = \"text\", text = {name},fontSize = {fs},color = g_colorManager.C3_GREEN}},\n"
            "\n"
            f"{ind}{{type = \"text\", text = g_lan:getTxt(\"h12013\"),fontSize = {fs}}},\n",
            f"{ind}{{type = \"text\", text = {name},fontSize = {fs},color = g_colorManager.C3_GREEN,"
            "offsetPos = ccp(10,0)},\n"
            "\n"
            f"{ind}{{type = \"text\", text = g_lan:getTxt(\"h12013\"),fontSize = {fs},"
            "offsetPos = ccp(10,0)},\n")
      # the guide sentence (showInfoDes) and a player record (getShowContent)
      for ind, name, fs in (("      ", "data.hero_name", 28), ("\t    ", "name", 24))],
    # H-35 (T-029, reopened: run 38a's source guess was the stage rows, which
    #     H-19 fixed, but the clipped "Cross-Server Showdo(wn)" is the
    #     function card of the Mystic Soulstone tab). RoleEquipGetSoulPathPanel2:
    #     the card (roleUISoulGetPlayBg1, 349 wide, centred at 210.5, so x 36
    #     to 385) has its icon from x 64 to 184; the function name and the
    #     "Tap to enter" / "75 Lv. to Unlock" line under it are unbounded
    #     24-point lines centred at x 290, and both ran past the card and
    #     under the side tab (run 38b hero-plus). Each is centred at 284,
    #     between the icon and the card's right end (192 to 376), and scaled,
    #     stroke included, to at most 172.
    *[Patch(SOUL_FUNC_PATH, old, old + f"{ind}local loaW = {lbl}:getContentSize().width + 2 * "
            f"#{lbl}:getString(); {lbl}:setPositionX(284); "
            f"{lbl}:setScale(loaW > 172 and 172 / loaW or 1) -- LOA private server (H-35)\n")
      for ind, lbl, old in (
          ("    ", "playerName",
           "    playerName:setColor(g_colorManager.C3_ORANGE);\n    self:addChild(playerName);\n"),
          ("        ", "getInTfd",
           "        getInTfd:setColor(g_colorManager.C3_GREEN);\n        self:addChild(getInTfd);\n"),
          ("        ", "opeLvTfd", "        self:addChild(opeLvTfd);\n"))],
    # H-36 (T-031, reopened). RoleGetSoulLevPathPanel (the inner panel of the
    #     Soul Stone tab): the item name starts at x 140 (anchor bottom-left)
    #     with no box, and the inner background ends at x 387; "Soul Stone
    #     (Astral Hunter)" ran under the side tab ("Soul Stone (Astral Hun",
    #     run 38b hero-plus2). Scaled, stroke included, to at most 236 on
    #     each update. H-18 fixed the same name in the two outer panels.
    Patch(UI + "roleUI/roleLeft/roleEquip/RoleGetSoulLevPathPanel.lua",
          "    self.nameTfd:setString(itemVo.name);\n",
          "    self.nameTfd:setString(itemVo.name);\n"
          "    local loaW = self.nameTfd:getContentSize().width + 2 * #itemVo.name; "
          "self.nameTfd:setScale(loaW > 236 and 236 / loaW or 1) -- LOA private server (H-36)\n"),
)
