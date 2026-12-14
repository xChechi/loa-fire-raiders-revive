"""Client patches for items, bag and shops (I-n); see client/patches/__init__.py.

Units are the 1200 x 720 design units (MyApp.lua:160-185, ShowAll), so every
width below holds at any screen size. "Boxed" means the label gets an area
size, which patch 12's CCLabelTTF.create / setString hook then fills: a box
under 1.8 line heights of the base size is a one-line box (the text shrinks
onto one line within 0.86 of the width), a taller one wraps on spaces within
0.86 of the width and shrinks until its lines fit the height. "Scaled" means a
label with no box is scaled down to a width, measured as patch 27 does (the
label's own width plus the 2 per glyph of its stroke).
"""

from __future__ import annotations

from client.patch_type import Patch

UI = "scripts/app/game/view/ui/"
BAG_COMBINE_ITEM = UI + "bag/BagCombineItem.lua"
BAG_LEFT = UI + "bag/BagLeftPanel.lua"
BAG_SELL = UI + "bag/BagSellPanel.lua"
BAG_UI = UI + "BagUI.lua"
TRAIN_CELL = UI + "train/TrainCell.lua"
ANGEL_SKILL_CELL = UI + "angel/AngelSkillCell.lua"
ANGEL_CIRCLE_CELL = UI + "angel/AngelCircleCell.lua"
ANGEL_ADVANCE = UI + "angel/AngelAdvance.lua"
ANGEL_SHENGHUI = UI + "angel/AngelShengHui.lua"
TAVERN_PREVIEW = UI + "tavern/TavernPerviewPanel.lua"
ALL_SHOP = UI + "AllShopUI.lua"
STORE_TAB = UI + "allStore/StoreTabRender.lua"
BARGAIN = UI + "normalShop/BargainPanel.lua"

_VCENTER = "setVerticalAlignment(kCCVerticalTextAlignmentCenter)"

PATCHES: tuple[Patch, ...] = (
    # I-1 (T-035). Bag > item > Details, Gear Crafting: BagCombinePanel puts
    #     the craftable items 120 apart (BagCombinePanel.lua:100), and each
    #     name is one unbounded 24-point line centred under its 105 icon
    #     (BagCombineItem.lua:49), so "Blaze Staff" ran into "Abyss...". The
    #     next row's icon starts right under the name, so the name stays on
    #     one line and is scaled to at most 112 wide.
    Patch(BAG_COMBINE_ITEM,
          "    self.nameTfd:setString(tempVo.name);\n",
          "    self.nameTfd:setString(tempVo.name);\n"
          "    self.nameTfd:setScale(math.min(1, 112 / "
          "(self.nameTfd:getContentSize().width + 2 * #tempVo.name)));\n"),
    # I-2 (T-036). Bag info panel: the item name starts at x 153 (anchor 0,0)
    #     and the panel's inner edge is about x 385; "Tome of Darkness Shard"
    #     and "Divine Beast Starstone" ran past it. Scaled to 230 wide.
    Patch(BAG_LEFT,
          "    self.nameTfd:setFontSize(num)\n"
          '    self.nameTfd:setString("");\n'
          "    self.nameTfd:setString(itemVo.name);\n",
          "    self.nameTfd:setFontSize(num)\n"
          '    self.nameTfd:setString("");\n'
          "    self.nameTfd:setString(itemVo.name);\n"
          "    self.nameTfd:setScale(math.min(1, 230 / "
          "(self.nameTfd:getContentSize().width + 2 * #itemVo.name)));\n"),
    # I-3 (T-037). Bag > Sell: "Sell Quantity" / "Sell Price" were centred
    #     on x 84 for 出售数量, and the input boxes start at x 147 (239 wide
    #     at 267), so the input covered "ty" and the label started left of
    #     the dialog. Both now end at x 140, scaled to at most 118 wide.
    Patch(BAG_SELL,
          "    self:addChild(stc3);\n"
          "    self:addChild(stc4);\n",
          "    for _, s in ipairs({stc3, stc4}) do\n"
          "        s:setAnchorPoint(ccp(1, 0.5)); s:setPositionX(140)\n"
          "        s:setScale(math.min(1, 118 / (s:getContentSize().width + 2 * #s:getString())))\n"
          "    end\n"
          "    self:addChild(stc3);\n"
          "    self:addChild(stc4);\n"),
    # I-4 (T-032). Bag side tabs: the label was one unbounded 28-point line
    #     centred at x -65 on a 119-wide tab (anchor 1, 0.5, so x -119..0);
    #     "Consumables" stuck out of both sides. A 112 x 40 one-line box.
    Patch(BAG_UI,
          "        local tabTfd1 = g_cocoGUI_creator:createMMLabel(tagNameAry[k], 28, "
          "ccp(-38 - 27, -2), nil, nil, true);\n",
          "        local tabTfd1 = g_cocoGUI_creator:createMMLabel(tagNameAry[k], 28, "
          "ccp(-38 - 27, -2), CCSize(112, 40), ui.TEXT_ALIGN_CENTER, true); "
          f"tabTfd1:{_VCENTER};\n"),
    # I-5 (train). An unlocked, empty training slot names its quality
    #     ("White Training Slot", m00323-m00327, TrainCell.lua:280-286) in a
    #     22-point unbounded line on a card about 190 wide (the 214 plate's
    #     visible part), 222 apart; it ran into the next card. The lines
    #     above and below (hero button, y 3) leave one line: a 190 x 40
    #     one-line box. setText refits it through patch 12's setString hook.
    Patch(TRAIN_CELL,
          '\t\tlocal tf1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("m00324"),22,'
          "ccp(0,32),nil,nil,true,ccp(0.5,0.5));\n",
          '\t\tlocal tf1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("m00324"),22,'
          "ccp(0,32),CCSize(190, 40),ui.TEXT_ALIGN_CENTER,true,ccp(0.5,0.5)); "
          f"tf1:{_VCENTER};\n"),
)
