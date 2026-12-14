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
)
