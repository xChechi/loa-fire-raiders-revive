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
)
