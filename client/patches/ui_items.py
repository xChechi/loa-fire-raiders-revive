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
ANGEL_BASE = UI + "angel/AngelBasePanel.lua"
TAVERN_PREVIEW = UI + "tavern/TavernPerviewPanel.lua"
TAVERN_FACE = UI + "tavern/fg/TavernFace.lua"
ANGEL_TAB = UI + "angel/AngelTab.lua"
ALL_SHOP = UI + "AllShopUI.lua"
STORE_TAB = UI + "allStore/StoreTabRender.lua"
BARGAIN = UI + "normalShop/BargainPanel.lua"
ARTIFACT_INFO = UI + "artifact/ArtifactInfoView.lua"
ARTIFACT_PROMOT = UI + "artifact/PromotPanel.lua"
ARTIFACT_ADVANCE = UI + "artifact/AdvancePanel.lua"
ARTIFACT_COMPOSE_ITEM = UI + "artifact/ArtifactComposeItem.lua"
MEDAL_ITEM = UI + "protect/MedalItem.lua"
STAMP_TAB = UI + "stamp/TabRender.lua"

_VCENTER = "setVerticalAlignment(kCCVerticalTextAlignmentCenter)"
# I-20: scale label {l} to at most 148 wide as drawn (2 of stroke per glyph).
_NAME_FIT = ("local loaW = {l}:getContentSize().width + 2 * #{l}:getString(); "
             "{l}:setScale(loaW > 148 and 148 / loaW or 1)")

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
    # I-6 (T-043). Angel > Skills: the skill name is a 200 x 50 box from
    #     x -26 (centred at 74), but the green + sprite (79 wide at 105; its
    #     drawn button starts near x 75) covers everything right of it, so
    #     "Cupid's Arrow" read "Cupid's A..". The name now gets the room
    #     left of the button, 96 x 52 from x -26, base 20 (52 is above 1.8
    #     lines at 20, so patch 12 wraps it instead of squeezing one line),
    #     centred 15 higher so a second line stays above "Lv.N".
    #     (N-07) Run 38b: a three-line name ("Absolute / Zero / Storm") drew
    #     its last line on "Lv1": the engine's lines are taller than patch
    #     12's measure, and the box reached down to y 5 while "Lv1" (26)
    #     reaches up to about 13. The box now has no height: patch 12 wraps
    #     the name on spaces within the 96 width, and the block as drawn is
    #     scaled to the 44 between "Lv1" and the panel's top rim (y 17 to
    #     61), left edge kept at x -26.
    Patch(ANGEL_SKILL_CELL,
          "    local aura_name = g_cocoGUI_creator:add_txt_mm(22, curAuraInfo.name, 80 - 6, 27, "
          "self.bg, cc.size(200, 50), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n",
          "    local aura_name = g_cocoGUI_creator:add_txt_mm(20, curAuraInfo.name, 22, 49, "
          "self.bg, cc.size(96, 0), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n"
          "    aura_name:setAnchorPoint(ccp(0, 0.5)); aura_name:setPositionX(-26)\n"
          "    local loaH = aura_name:getContentSize().height; "
          "aura_name:setScale(loaH > 44 and 44 / loaH or 1) -- LOA private server (N-07)\n"),
    # I-7 (T-045). Angel > Aura rows (568 x 122, origin bottom-left; + button
    #     from x 464): the name's 200 x 50 box starts at x 137 and "Lv.N"
    #     starts at x 263, so a name wider than 126 ran under the level
    #     ("Power of Cu|Lv1"). Level moves to start at x 380 (value at 410,
    #     "Lv.100" ends before 464), the name gets 137..371, 234 x 58 (two
    #     lines allowed at base 22), centred at y 75.
    Patch(ANGEL_CIRCLE_CELL,
          "  g_cocoGUI_creator:add_txt_mm(22, curAuraInfo.name, 80 + 160 - 3, 27 + 62 - 12, "
          "self.bg, cc.size(200, 50), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n",
          "  g_cocoGUI_creator:add_txt_mm(22, curAuraInfo.name, 137 + 117, 75 + 11, "
          "self.bg, cc.size(234, 58), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n"),
    Patch(ANGEL_CIRCLE_CELL,
          "  g_cocoGUI_creator:add_record(80 + 160 - 3 + 106 + 20, 27 + 62 - 10 , 30, 0, \"Lv.\", ",
          "  g_cocoGUI_creator:add_record(480, 27 + 62 - 10 , 30, 0, \"Lv.\", "),
    #     The cost row: "Upgrade Cost" was centred at x 179 (box 200) and the
    #     gold icon sits at 255, so the icon covered "st". The label now
    #     starts at x 137 in a 160 x 44 one-line box (ends by 297) and the
    #     gold record moves to 315 (value from 343; seven digits end before
    #     the + button at 464).
    Patch(ANGEL_CIRCLE_CELL,
          '        local txt_cost = g_cocoGUI_creator:add_txt_mm(20, g_lan:getTxt("z000027"), '
          "245 - 66, 45 + offsetY, self.bg, cc.size(200, 44), kCCTextAlignmentCenter, "
          "kCCVerticalTextAlignmentCenter)\n",
          '        local txt_cost = g_cocoGUI_creator:add_txt_mm(20, g_lan:getTxt("z000027"), '
          "137 + 80, 45 + offsetY, self.bg, cc.size(160, 44), kCCTextAlignmentLeft, "
          "kCCVerticalTextAlignmentCenter)\n"),
    Patch(ANGEL_CIRCLE_CELL,
          "        local goldRecord = g_cocoGUI_creator:add_record(60 + 195, 45 + offsetY, 128, -2, ",
          "        local goldRecord = g_cocoGUI_creator:add_record(315, 45 + offsetY, 128, -2, "),
    #     Locked rows: "Upgrade to", the star count and "Star Unlock" were
    #     three boxes at fixed x 239 / 284 / 297 (texts from 139 / 184 /
    #     197), sized for 升至 / 2 / 星解锁, so they drew over each other
    #     ("Upg2Star Unlock"). Each part now starts 6 after the drawn end of
    #     the one before (probe width plus 2 per glyph of stroke).
    Patch(ANGEL_CIRCLE_CELL,
          '    g_cocoGUI_creator:add_txt_mm(22, g_lan:getTxt("z000018"), 82 + txtOffset.x, '
          "-25 + txtOffset.y, self.bg, cc.size(200, 50), kCCTextAlignmentLeft, "
          "kCCVerticalTextAlignmentCenter)\n"
          "    local upLevelTxt = g_cocoGUI_creator:add_txt_mm(22, self.idx, 82 + 45 + txtOffset.x, "
          "-25 + txtOffset.y, self.bg, cc.size(200, 50), kCCTextAlignmentLeft, "
          "kCCVerticalTextAlignmentCenter)\n",
          "    -- LOA private server (I-7): each part starts after the one before.\n"
          "    local function drawnWidth(s)\n"
          "        s = tostring(s)\n"
          "        return CCLabelTTF:create(s, DEFAULT_TEXT_FONT, 22):getContentSize().width + 2 * #s\n"
          "    end\n"
          '    local lockX1 = 82 + txtOffset.x\n'
          '    local lockX2 = lockX1 + drawnWidth(g_lan:getTxt("z000018")) + 6\n'
          "    local lockX3 = lockX2 + drawnWidth(self.idx) + 6\n"
          '    g_cocoGUI_creator:add_txt_mm(22, g_lan:getTxt("z000018"), lockX1, '
          "-25 + txtOffset.y, self.bg, cc.size(200, 50), kCCTextAlignmentLeft, "
          "kCCVerticalTextAlignmentCenter)\n"
          "    local upLevelTxt = g_cocoGUI_creator:add_txt_mm(22, self.idx, lockX2, "
          "-25 + txtOffset.y, self.bg, cc.size(200, 50), kCCTextAlignmentLeft, "
          "kCCVerticalTextAlignmentCenter)\n"),
    Patch(ANGEL_CIRCLE_CELL,
          '    g_cocoGUI_creator:add_txt_mm(22, g_lan:getTxt("z000019"), 82 + 58 + txtOffset.x, ',
          '    g_cocoGUI_creator:add_txt_mm(22, g_lan:getTxt("z000019"), lockX3, '),
    # I-8 (T-047). Angel > Advance, not advanced yet: "This Angel hasn't been
    #     Advanced yet. Go Advance it now!" was one unbounded 26-point line in
    #     the 560 x 190 attribute panel and ran past both sides. A 520 x 80
    #     box, centred, two lines.
    Patch(ANGEL_ADVANCE,
          '    local infoLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h08002"),26)\n',
          '    local infoLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h08002"),26,nil,'
          f"CCSize(520, 80),ui.TEXT_ALIGN_CENTER); infoLabel:{_VCENTER}\n"),
    #     (T-048, and the footer at the screen edge at 720p). The two footer
    #     lines h08008 / h08009 were unbounded 26-point lines at y +-15, the
    #     second about 1100 wide in a panel about 590 wide, over the angel
    #     card and off the screen. They become one 490 x 80 box from x -285
    #     to 205, which ends before the round Inherit button (centred at
    #     x 250 on the same row), wrapped and shrunk by patch 12. label2
    #     stays an empty label so the code after it is unchanged.
    Patch(ANGEL_ADVANCE,
          '    local label1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h08008"),26,ccp(0,15))\n'
          '    local label2 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h08009"),26,ccp(0,-15))\n',
          '    local label1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h08008") .. "\\n" .. '
          'g_lan:getTxt("h08009"),26,ccp(-40,0),CCSize(490, 80),ui.TEXT_ALIGN_CENTER); '
          f"label1:{_VCENTER}\n"
          '    local label2 = g_cocoGUI_creator:createMMLabel("",26,ccp(0,-15))\n'),
    # I-9 (T-049). Angel > Holy Gleam: the note was created without a box and
    #     got setDimensions(145, 0) afterwards, which patch 12 never sees, so
    #     the engine broke it anywhere ("Inacti|ve auras rec|eive"); it also
    #     ran below the panel. It is created with a 190 x 64 box (ends before
    #     the Light Up button at x 196), whose top stays under the cost bar,
    #     and patch 12 wraps it on spaces.
    #     (T-049 remainder) Run 38b: three lines, the last ("bonus") half
    #     under the panel's bottom rim; the engine's lines are taller than
    #     patch 12's measure, so a box of the room's height still overflows.
    #     The box now has no height and starts 12 further left (205 wide,
    #     still ending before Light Up): patch 12 wraps on spaces, and the
    #     block as drawn hangs from y 57 (under the cost bar) and is scaled
    #     to the 54 above the rim.
    Patch(ANGEL_SHENGHUI,
          '    local desLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h30053"),20)\n'
          "    desLabel:setPosition(0,20)\n"
          "    desLabel:setAnchorPoint(ccp(0,0.5))\n"
          "    desLabel:setDimensions(cc.size(145,0))\n",
          '    local desLabel = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h30053"),20,nil,'
          "cc.size(205,0))\n"
          "    desLabel:setPosition(-12,57)\n"
          "    desLabel:setAnchorPoint(ccp(0,1))\n"
          "    local loaH = desLabel:getContentSize().height; "
          "desLabel:setScale(loaH > 54 and 54 / loaH or 1) -- LOA private server (T-049)\n"),
    # I-19 (T-050). Holy Gleam, the round Inherit button: its title at 22 is
    #     measured by patch 51 against the 120-wide texture, but the drawn
    #     circle is 90 wide (pixels 13..103), so "Inherit" filled it edge to
    #     edge. The button asks for 18: patch 51 fits any title from there.
    Patch(ANGEL_SHENGHUI,
          '\tlocal btn_chuan = g_cocoGUI_creator:add_btn(g_load_ui .. "angelAdvance/btn_ok.png", '
          '"btn_chuan", 500, 20,\n'
          '    \tnil, g_lan:getTxt("h30013"), 22);\n',
          '\tlocal btn_chuan = g_cocoGUI_creator:add_btn(g_load_ui .. "angelAdvance/btn_ok.png", '
          '"btn_chuan", 500, 20,\n'
          '    \tnil, g_lan:getTxt("h30013"), 18); -- LOA private server (I-19)\n'),
    # I-20 (N-07, the header). AngelBasePanel: the angel's name is a 200 x 50
    #     one-line box centred 35 into the type bar (angel_type_bar_N), whose
    #     badge ("Control") ends 40 left of that centre's origin and whose
    #     bar ends at 120 (run 38b angel-frost); "Frost Goddess" started on
    #     the badge. The name now has no box and is centred at x 40 between
    #     the two, 10 higher (the box drew its one line at the box's top),
    #     and scaled, stroke included, to at most 148 wide; again when an
    #     advance changes it ("Goddess of Tomorrow+10" stays on one line,
    #     where a one-line box would hit patch 12's minimum size and let the
    #     engine break it).
    Patch(ANGEL_BASE,
          "  local angelName = g_cocoGUI_creator:add_txt_mm(25, "
          "g_roleData.angelManager:curAngelInfo():getNameAndGLevel(), 35, 2, harm_bg, "
          "cc.size(200, 50), kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)\n",
          "  local angelName = g_cocoGUI_creator:add_txt_mm(25, "
          "g_roleData.angelManager:curAngelInfo():getNameAndGLevel(), 40, 12, harm_bg, "
          "nil, kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)\n"
          f"  {_NAME_FIT.format(l='angelName')} -- LOA private server (I-20)\n"),
    Patch(ANGEL_BASE,
          "          self.angelName:setString(g_roleData.angelManager:curAngelInfo():getNameAndGLevel())\n",
          "          self.angelName:setString(g_roleData.angelManager:curAngelInfo():getNameAndGLevel())\n"
          f"          {_NAME_FIT.format(l='self.angelName')} -- LOA private server (I-20)\n"),
    # I-10 (T-054, T-056). Summon > card > ? (pool preview): each name was
    #     one unbounded 24-point line under a 204-wide card, 258 apart, and
    #     the scroll view clips the left column at x 10; "Soul Stone
    #     (Blackrobe Sorcerer)" ran into both neighbours. A 210 x 58 box
    #     (x 10..220 in the first column), base 20, centred both ways at y 40,
    #     between the icon (bottom near y 66) and the card's lower edge.
    Patch(TAVERN_PREVIEW,
          "    local nameTfd = g_cocoGUI_creator:createMMLabel(nameStr, 24)\n"
          "    node:addNode(nameTfd)\n"
          "    nameTfd:setPosition(ccp(cellSize.width/2, cellSize.height/2-55))\n",
          "    local nameTfd = g_cocoGUI_creator:createMMLabel(nameStr, 20, nil, CCSize(210, 58), "
          f"ui.TEXT_ALIGN_CENTER); nameTfd:{_VCENTER}\n"
          "    node:addNode(nameTfd)\n"
          "    nameTfd:setPosition(ccp(cellSize.width/2, 40))\n"),
    # I-11 (T-058). Shop header: "Free Refresh Granted At:" from x 250, the
    #     time right after it, and "Free Refreshes: n/m" from a fixed x 630,
    #     with the Refresh button (147 wide) centred at x 942: the English
    #     ran into each other and the count's max hid under the button. The
    #     count now ends 8 before the button, and the three labels are
    #     scaled by one factor so the row fits from x 250 to there.
    Patch(ALL_SHOP,
          '    self.freeRefreshTxt:setString(g_lan:getTxt("fu00091")..self.shopData.store.remaindFreeNum'
          '.."/"..self.storeInfoVo.free_refresh)\n',
          '    self.freeRefreshTxt:setString(g_lan:getTxt("fu00091")..self.shopData.store.remaindFreeNum'
          '.."/"..self.storeInfoVo.free_refresh)\n'
          "    -- LOA private server (I-11): the header row fits left of the Refresh button.\n"
          "    do\n"
          "        local right = self.refreshBtn:getPositionX() - "
          "self.refreshBtn:getContentSize().width / 2 - 8\n"
          "        local x0 = self.refreshTxt:getPositionX()\n"
          "        local w1 = self.refreshTxt:getContentSize().width\n"
          "        local w2 = self.refreshTimeTfd:getContentSize().width\n"
          "        local w3 = self.freeRefreshTxt:getContentSize().width\n"
          "        local k = math.min(1, (right - x0) / math.max(w1 + w2 + 16 + w3, 1))\n"
          "        self.refreshTxt:setScale(k)\n"
          "        self.refreshTimeTfd:setScale(k)\n"
          "        self.refreshTimeTfd:setPositionX(x0 + w1 * k)\n"
          "        self.freeRefreshTxt:setScale(k)\n"
          "        self.freeRefreshTxt:setAnchorPoint(ccp(1, 0.5))\n"
          "        self.freeRefreshTxt:setPositionX(right)\n"
          "    end\n"),
    # I-12 (T-062, T-063). Shop list signs: the name was one unbounded
    #     24-point line centred at x -23 of a 246-wide sign whose plank ends
    #     about 100 either side; "Guild Vault Shop", "Catacombs Shop" and
    #     "Divine Beast Shop" started outside it and the list view cut them.
    #     The name and the "unlocks at" line get 196 x 40 one-line boxes.
    Patch(STORE_TAB,
          "\tself.titleTxt = g_cocoGUI_creator:createMMLabel(self.data.name,24)\n",
          "\tself.titleTxt = g_cocoGUI_creator:createMMLabel(self.data.name,24,nil,"
          f"CCSize(196, 40),ui.TEXT_ALIGN_CENTER); self.titleTxt:{_VCENTER}\n"),
    Patch(STORE_TAB,
          '\tself.lockTxt = g_cocoGUI_creator:createMMLabel("",24)\n',
          '\tself.lockTxt = g_cocoGUI_creator:createMMLabel("",24,nil,'
          f"CCSize(196, 40),ui.TEXT_ALIGN_CENTER); self.lockTxt:{_VCENTER}\n"),
    # I-13 (T-146). Merchant sell popup: "The merchant begs you to sell him
    #     these "treasures" at a high price" was one unbounded 27-point line,
    #     about 1040 wide with its stroke in a 550-wide popup; even patch 12's
    #     minimum size 12 does not put it on one line there. A 510 x 62 box
    #     at base 22 (62 is under 1.8 lines at 27, which patch 12 would squeeze
    #     onto one line) gives two lines of about 21 points. Its centre was
    #     one label height plus 10 under the popup's top, which with the
    #     taller box would sink it; the box now hangs 10 under the top. The item rows, the sell bar and
    #     the Clearance button are laid out from the title's position and
    #     height (BargainPanel.lua:57, :91, :120) and the button already sits
    #     at the popup's bottom edge, so itemStartY keeps the stock value,
    #     computed from the one-line height of a 27-point label.
    Patch(BARGAIN,
          "    local itemStartY=txtTitle:getPositionY()-txtTitle:getContentSize().height"
          "-toint(#itemData/2-1)*55+(toint(#itemData/2)-3)*55\n",
          '    local stockTitleH = CCLabelTTF:create("Ag", DEFAULT_TEXT_FONT, 27):getContentSize().height\n'
          "    local itemStartY=(blackBg:getPositionY()+blackBg:getContentSize().height/2-stockTitleH-10)"
          "-stockTitleH-toint(#itemData/2-1)*55+(toint(#itemData/2)-3)*55\n"),
    Patch(BARGAIN,
          '    local txtTitle=g_cocoGUI_creator:createMMLabel(g_lan:getTxt("d00159"),27)\n'
          "    txtTitle:setPosition(ccp(0,blackBg:getPositionY()+blackBg:getContentSize().height/2"
          "-txtTitle:getContentSize().height-10))\n",
          '    local txtTitle=g_cocoGUI_creator:createMMLabel(g_lan:getTxt("d00159"),22,nil,'
          f"CCSize(510, 62),ui.TEXT_ALIGN_CENTER); txtTitle:{_VCENTER}\n"
          "    txtTitle:setPosition(ccp(0,blackBg:getPositionY()+blackBg:getContentSize().height/2"
          "-txtTitle:getContentSize().height/2-10))\n"),
    # I-14 (T-214). Artifact > piece, left panel: the name starts after the
    #     icon (about x 181 of the 460-wide panel) as one unbounded 26-point
    #     line; "Windspirit Breastplate" ran into the right panel. A 262 x 40
    #     one-line box, still left-anchored where the panel puts it (:95).
    Patch(ARTIFACT_INFO,
          '\tself.artifactName = g_cocoGUI_creator:createMMLabel("",26)\n',
          '\tself.artifactName = g_cocoGUI_creator:createMMLabel("",26,nil,CCSize(262, 40),'
          f"ui.TEXT_ALIGN_LEFT); self.artifactName:{_VCENTER}\n"),
    #     Upgrade tab: "Upgrade Progress:" starts at x 17 and the progress bar
    #     (328 wide, centred at 306, its blink layer from 144) covered it from
    #     x 144 ("Upgrade P..."). The bar and its blink layer move right to
    #     start 10 after the label, by at most 180 (the bar then ends at 650,
    #     inside the 663-wide panel); a label still wider is scaled down.
    Patch(ARTIFACT_PROMOT,
          '    self.promotBar = ExpProgressBar.new(g_load_ui .. "rune_exp_progress_bg.png", '
          'g_load_ui .. "rune_exp_progress_fg.png",146+ 160, 500);\n',
          "    -- LOA private server (I-14): the bar starts after its label.\n"
          "    local promotW = promotTxt:getContentSize().width + 2 * #promotTxt:getString()\n"
          "    local promotDx = math.min(180, math.max(0, promotTxt:getPositionX() + promotW + 10 - 144))\n"
          "    promotTxt:setScale(math.min(1, (144 + promotDx - 10 - promotTxt:getPositionX()) / "
          "math.max(promotW, 1)))\n"
          '    self.promotBar = ExpProgressBar.new(g_load_ui .. "rune_exp_progress_bg.png", '
          'g_load_ui .. "rune_exp_progress_fg.png",146+ 160 + promotDx, 500);\n'),
    Patch(ARTIFACT_PROMOT,
          '    self.promotBar:createBlinkNode(g_load_ui .. "rune_exp_progress_fg.png",146- 2,500,328,30);\n',
          '    self.promotBar:createBlinkNode(g_load_ui .. "rune_exp_progress_fg.png",146- 2 + promotDx,'
          "500,328,30);\n"),
    # I-15 (T-215). Artifact > piece > Advance: the current and next names sit
    #     over their icons 386 apart in a 627-wide frame (centres near x 120
    #     and 507), each one unbounded 24-point line; "Windspirit Breastpl"
    #     ran into "Windspirit Breastplate +1", which ran past the frame. Each
    #     gets a 236 x 40 one-line box.
    Patch(ARTIFACT_ADVANCE,
          '\tself.curItemName = g_cocoGUI_creator:createMMLabel("", 24)\n',
          '\tself.curItemName = g_cocoGUI_creator:createMMLabel("", 24, nil, CCSize(236, 40), '
          f"ui.TEXT_ALIGN_CENTER); self.curItemName:{_VCENTER}\n"),
    Patch(ARTIFACT_ADVANCE,
          '\tself.nextItemName = g_cocoGUI_creator:createMMLabel("", 24)\n',
          '\tself.nextItemName = g_cocoGUI_creator:createMMLabel("", 24, nil, CCSize(236, 40), '
          f"ui.TEXT_ALIGN_CENTER); self.nextItemName:{_VCENTER}\n"),
    # I-16 (T-216). Artifact > Smelting: "Equipped" on the corner ribbon is a
    #     Label in createLabel's default 320 x 56 area, so patch 12 never
    #     shrinks it, and the next piece covered "d" ("Equippe"). The area
    #     becomes 80 x 28 (the ribbon's visible run), a one-line box.
    Patch(ARTIFACT_COMPOSE_ITEM,
          "        rectTxt:disableStroke(true);\n",
          "        rectTxt:disableStroke(true);\n"
          "        rectTxt:setTextAreaSize(cc.size(80, 28));\n"),
    # I-17 (T-217). Blessing medals: the ten medals are 220 apart and each
    #     name was one unbounded 24-point line ("Skypiercer ArrowMasculine
    #     Valor"). A 212 x 40 one-line box; setString refits it.
    Patch(MEDAL_ITEM,
          '\tself.medalName = g_cocoGUI_creator:createMMLabel("", 24)\n',
          '\tself.medalName = g_cocoGUI_creator:createMMLabel("", 24, nil, CCSize(212, 40), '
          f"ui.TEXT_ALIGN_CENTER); self.medalName:{_VCENTER}\n"),
    # I-18 (T-221). Sigils, type list: the type slots are 115 apart and each
    #     caption was one unbounded 24-point line ("Onslaugh|Blessing"). A
    #     110 x 34 one-line box. "Lif(e)" at the right is the list's own
    #     scroll edge, not a layout fault.
    Patch(STAMP_TAB,
          "\tlocal renderName = g_cocoGUI_creator:createMMLabel(self.data.name , 24)\n",
          "\tlocal renderName = g_cocoGUI_creator:createMMLabel(self.data.name , 24, nil, "
          f"CCSize(110, 34), ui.TEXT_ALIGN_CENTER); renderName:{_VCENTER}\n"),
    # I-21 (T-052). Summon card, "First Draw Free Today" (TavernFace:88, the
    #     card's parchment at y -148 and the card back above the Summon
    #     button at y 87): a 200 x 31 one-line box, so patch 12 shrank the
    #     whole line to about 15 on a parchment about 260 wide. The box is
    #     230 wide with no height: patch 12 wraps on spaces at 26 ("First
    #     Draw / Free Today"), two lines that both places have room for; the
    #     1.15 pulse stays inside the parchment.
    Patch(TAVERN_FACE,
          '\tlocal txt_free_tip = g_cocoGUI_creator:add_txt_mm(26,g_lan:getTxt("z00511"), x, y, '
          "self.bg, cc.size(200, 31), kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)\n",
          '\tlocal txt_free_tip = g_cocoGUI_creator:add_txt_mm(26,g_lan:getTxt("z00511"), x, y, '
          "self.bg, cc.size(230, 0), kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)"
          " -- LOA private server (I-21)\n"),
    # I-22 (T-040). Train, a hero or angel in training: "Lv60  Training"
    #     plus an animated ".", "..", "..." is one unbounded 22-point line
    #     centred on a card about 190 wide; at "..." it ran past the card's
    #     edge. The line is scaled to at most 180 wide as drawn (2 of stroke
    #     per glyph), measured with "..." whichever dot count is showing, so
    #     the size holds still while the dots move: when it is built and
    #     after each of the three places that set it.
    Patch(TRAIN_CELL,
          "function TrainCell:training()\n",
          "-- LOA private server (I-22): the training line fits the card, see client/patches/ui_items.py.\n"
          "local loaLevelW = {}\n"
          "function TrainCell:loaFitLevel()\n"
          "\tlocal l = self.levelLable\n"
          "\tif l == nil then return end\n"
          "\tpcall(function()\n"
          "\t\tlocal s = (l:getString():gsub(\"%.+$\", \"\")) .. \"...\"\n"
          "\t\tlocal w = loaLevelW[s]\n"
          "\t\tif w == nil then\n"
          "\t\t\tw = CCLabelTTF:create(s, DEFAULT_TEXT_FONT, 22):getContentSize().width + 2 * #s\n"
          "\t\t\tloaLevelW[s] = w\n"
          "\t\tend\n"
          "\t\tl:setScale(w > 180 and 180 / w or 1)\n"
          "\tend)\n"
          "end\n"
          "\n"
          "function TrainCell:training()\n"),
    Patch(TRAIN_CELL,
          "\t\t\tself.levelLable = tf2;\n"
          "\t\t\tself:startScheduler(1);\n",
          "\t\t\tself.levelLable = tf2;\n"
          "\t\t\tself:loaFitLevel() -- LOA private server (I-22)\n"
          "\t\t\tself:startScheduler(1);\n"),
    Patch(TRAIN_CELL,
          "\t\t\t\tself.levelLable:setText(tf2Str);\n"
          "\t\t\t\tself:startScheduler(1);\n",
          "\t\t\t\tself.levelLable:setText(tf2Str);\n"
          "\t\t\t\tself:loaFitLevel() -- LOA private server (I-22)\n"
          "\t\t\t\tself:startScheduler(1);\n"),
    Patch(TRAIN_CELL,
          "\t\tself.levelLable:setText(tf2Str);\n"
          "\n"
          "\t\tself:updateRebirthInfo()\n",
          "\t\tself.levelLable:setText(tf2Str);\n"
          "\t\tself:loaFitLevel() -- LOA private server (I-22)\n"
          "\n"
          "\t\tself:updateRebirthInfo()\n"),
    Patch(TRAIN_CELL,
          "\t\tself.levelLable:setText(tf2Str);\n"
          "\t\tself.lableIndex = self.lableIndex +1\n",
          "\t\tself.levelLable:setText(tf2Str);\n"
          "\t\tself:loaFitLevel() -- LOA private server (I-22)\n"
          "\t\tself.lableIndex = self.lableIndex +1\n"),
    # I-23 (NEW-advance-lv). AngelTab: the third side tab's title is
    #     h08001 with no argument, but h08001 is the level template 进阶$级 /
    #     "Advance Lv.$" (filled with the level in AngelAdvance and
    #     AngelInheritancePanel), so the tab read "Advance Lv.$" (and 进阶$级
    #     in Chinese). The tab now says "Advance" in English, and the Chinese
    #     template without its "$级" (进阶) when the language is Chinese.
    Patch(ANGEL_TAB,
          'g_lan:getTxt("h08001"), g_lan:getTxt("h30006")}',
          r'((g_lan:getTxt("h08001"):find("[\227-\233]") and g_lan:getTxt("h08001"):gsub("%$级", "")) '
          r'or "Advance"), g_lan:getTxt("h30006")}'),
    # I-24 (fz-generic note, requests2-generic.md). Train, a slot locked
    #     behind a nobility title: getNobilityByLevel glued the title and the
    #     star count ("Knight" .. "1") into m00343 "Requires %s Stars", which
    #     read "Requires Knight1 Stars". The title now gets a space and the
    #     star word m00501, as MyGroupInfoUI:455 builds it; with fz-text's
    #     m00343 "Requires %s" and m00501 "-Star" it reads "Requires Knight
    #     1-Star".
    Patch(TRAIN_CELL,
          "\tlocal str = temp.name .. temp.star;\n",
          '\tlocal str = temp.name .. " " .. temp.star .. g_lan:getTxt("m00501"); '
          "-- LOA private server (I-24)\n"),
    # I-25 (H3-1, N40-02). Train, the slots locked by nobility (train_type 2,
    #     TrainCell:createUnLockType): "Requires VIP N" at y 27 and the red
    #     "Requires Marquis 3-Star" at y 3 are unbounded 22-point lines on a
    #     card whose face is about 195 wide (run 40 train3: 570 to 765). The
    #     nobility line drew about 290 (520 to ~810), over the next card,
    #     and the last card's was clipped ("3-S"); "Requires VIP 18" drew 193.
    #     The nobility line now hangs from y 14 in a 200-wide box with no
    #     height, centred: patch 12 wraps it on spaces (limit 172), so
    #     "Requires / Marquis / 3-Star" stacks on the empty card below the VIP
    #     line. The VIP line is scaled, stroke counted, to at most 180.
    #     "Requires VIP 0" on the same slots is stock data, not a fault of
    #     ours: train_info slot 11 has vip_need 0 with unlock_nobility_level
    #     19 (slot 12 has 6 and 19), and the stock code prints the VIP line
    #     for every train_type 2 slot; 0 means no VIP requirement. Left as is.
    Patch(TRAIN_CELL,
          '\t\tlocal tf1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("m00321").. self.data.vip_need,22, '
          "ccp(0,27),nil,nil,true,ccp(0.5,0.5))\n"
          "\t\tself.bg:addNode(tf1);\n"
          "\t\ttf1:setColor(needColor);\n",
          '\t\tlocal tf1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("m00321").. self.data.vip_need,22, '
          "ccp(0,27),nil,nil,true,ccp(0.5,0.5))\n"
          "\t\tself.bg:addNode(tf1);\n"
          "\t\ttf1:setColor(needColor);\n"
          "\t\tlocal loaW = tf1:getContentSize().width + 2 * #tf1:getString(); "
          "tf1:setScale(loaW > 180 and 180 / loaW or 1) -- LOA private server (I-25)\n"),
    Patch(TRAIN_CELL,
          "\t\tlocal tf1 = g_cocoGUI_creator:createMMLabel(desc,22, ccp(0,3),nil,nil,true,ccp(0.5,0.5))\n",
          "\t\tlocal tf1 = g_cocoGUI_creator:createMMLabel(desc,22, ccp(0,14),cc.size(200, 0),"
          "kCCTextAlignmentCenter,true,ccp(0.5,1)) -- LOA private server (I-25)\n"),
    # I-26 (H3-3, N40-07). Angel > Advance, the cost row: "Advance Cost:",
    #     the stone, "X N" and the green "(Owned: N)" are laid end to end
    #     from x -210 of a 560-wide panel (-280 to 280); run 40 angel-adv:
    #     the row drew 493 (552 to 1045 on the panel's 485 to 1033), so the
    #     "(Owned: 0)" crossed the inner edge, and a larger count runs
    #     further. After each update the row's drawn width W (to the end of
    #     "(Owned: N)", its stroke counted) is measured: the row keeps x -210
    #     while it ends by x 262, else it moves left to end there (not past
    #     x -262), and a row wider than 524 is also scaled to 524.
    Patch(ANGEL_ADVANCE,
          "\t\tself.totalLabel:setPositionX(posX)\n",
          "\t\tself.totalLabel:setPositionX(posX)\n"
          "\t\t-- LOA private server (I-26): the cost row stays inside the panel.\n"
          "\t\tpcall(function()\n"
          "\t\t\tlocal row, t = self.totalLabel:getParent(), self.totalLabel\n"
          "\t\t\tlocal w = posX + t:getContentSize().width + 2 * #t:getString()\n"
          "\t\t\tlocal k = w > 524 and 524 / w or 1\n"
          "\t\t\trow:setScale(k)\n"
          "\t\t\trow:setPositionX(math.max(-262, math.min(-210, 262 - w * k)))\n"
          "\t\tend)\n"),
)
