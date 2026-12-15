"""Client patches for maps, scenes, events and guild (W-n); see client/patches/__init__.py.

Final audit (run 38a register, C:/tmp/loa-run38a/register.md): text layout on
the city, arena, trial, guild, ranking, VIP and activity screens. Most rows
are a value or an icon placed at a fixed x that fits the short Chinese label
before it. The rule used throughout: when the label's text has no CJK, the
label (or what follows it) is laid out from its measured width, scaled down
only as far as the room the Chinese layout gave it; Chinese text keeps the
stock layout. Widths of text not yet in a label are measured the way patches
12 and 51 do (a bare CCLabelTTF probe plus 2 per glyph for the stroke).
Positions are design units (1200 x 720, or wider: MyApp.lua:160-185 widens
the scene to the screen's aspect, 1280 x 720 on the 720p AVD).
"""

from __future__ import annotations

from client.patch_type import Patch

ACTIVITY_BTNS = "scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua"
ARENA_INFO = "scripts/app/game/view/ui/arena/PlayerInfoPanel.lua"
ARENA_NEW_RANK = "scripts/app/game/view/ui/arena/ArenaNewRankPanel.lua"
HIGH_ARENA_INFO = "scripts/app/game/view/ui/highArena/PlayerInfoPanel.lua"
HIGH_ARENA_TIMES = "scripts/app/game/view/ui/highArena/ChallengeTimesPanel.lua"
ANGEL_TRIAL_SELECT = (
    "scripts/app/game/view/ui/angelTry/angelTrainScene/AngelTrainBattleSelectRender.lua")
ANGEL_TRIAL_RANK = "scripts/app/game/view/ui/angelTry/angelTrainScene/AngelTrainRankPanel.lua"
HERO_TRIAL = "scripts/app/game/view/ui/HeroTryDetailUI.lua"
VIP_HEADER = "scripts/app/game/view/ui/recharge/RechargeUpPanel.lua"
BANQUET_ROW = "scripts/app/game/view/ui/sociaty/sociatyParty/SociatyPartyRenderBox.lua"
MERC_CAMP = "scripts/app/game/view/ui/sociaty/sociatycamp/SociatyCampSelfPanel.lua"
ACADEMY = "scripts/app/game/view/ui/sociaty/sociatyResearch/SociatyResearchDonatePanel.lua"
GUILD_NOTICE = "scripts/app/game/view/scenes/consortiaScene/ConsortiaBuildClipboard.lua"
RANKING = "scripts/app/game/view/ui/TopView.lua"
CARD_MASTER = "scripts/app/game/view/ui/card/CardOpenPanel.lua"
MM_TOOLS = "scripts/app/game/utils/MMTools.lua"
CARD_FLIP = "scripts/app/game/view/ui/HeroFlopUI.lua"
CARD_FLIP_BOTTOM = "scripts/app/game/view/ui/flop/HeroFlopBottonUI.lua"
GUIDE_BATTLE = "scripts/app/game/view/scenes/battleScene/type/BattleFactoryGuide.lua"

# Lua pattern for text that contains a CJK lead byte (patch 12's CJK).
_CJK = '"[\\227-\\233]"'
# Lua expression: the drawn width of string s at size n (patches 12, 51).
_W = "CCLabelTTF:create({s}, DEFAULT_TEXT_FONT, {n}):getContentSize().width + 2 * #{s}"

GUI_CREATOR = "scripts/app/game/utils/MMGUICreator.lua"
UI = "scripts/app/game/view/ui/"

# W-28, labels without a width (run 38a, the rows the generic pass left to
# this module): a label that holds one unbounded English line wider than the
# room its screen gives it. LOA_capWidth(label, maxW) scales such a label
# down to maxW, and again after every later setString / setText (names and
# counts arrive after the label is built). Text with CJK, a label that fits
# and a maxW that is not positive keep scale 1. Meant for labels created
# without a box (for a boxed label the content size is the box).
_CAP_WIDTH = r'''-- LOA private server (W-28): LOA_capWidth, see client/patches/ui_world.py.
do
    local CJK = "[\227-\233]"
    function LOA_capWidth(label, maxW)
        if label == nil or type(maxW) ~= "number" or maxW <= 0 then return label end
        local function fit()
            pcall(function()
                local t
                if label.getString then t = label:getString() else t = label:getStringValue() end
                local k = 1
                if type(t) == "string" and not t:find(CJK) then
                    local w = label:getContentSize().width
                    if w > maxW then k = maxW / w end
                end
                label:setScale(k)
            end)
        end
        for _, name in ipairs({"setString", "setText"}) do
            local f = label[name]
            if f then
                label[name] = function(self, ...)
                    local r = f(self, ...)
                    fit()
                    return r
                end
            end
        end
        fit()
        return label
    end
end

'''


def _cap(path: str, old: str, label: str, max_w: str, tag: str, indent: str = "    ") -> Patch:
    """After `old`, cap `label` at `max_w` (a Lua expression) with LOA_capWidth."""
    return Patch(path, old, old + f"{indent}LOA_capWidth({label}, {max_w}) -- LOA private server ({tag})\n")


PATCHES: tuple[Patch, ...] = (
    # W-1. City activity buttons (N-11, T-245). sortBtnPosHdr puts 4 buttons
    #      in row 1 from x 214 and every other one in row 2 from x 108, 106
    #      apart, in btnSp (x 100), with no right-hand limit. The right-hand
    #      button column is 102 wide at the scene's right edge
    #      (GameRightToolsPanel.lua:113, winSize.width - 51 - OFFX) and spans
    #      both rows' height, so on a 1280- or 1200-wide scene the 10th
    #      button of row 2 (Card Master, x 1162) sat under it; on the
    #      1520-wide 2280 x 1080 scene it fit. A row-2 button whose centre
    #      would pass lastX (its 50 half-width and 8 of margin short of the
    #      column) moves to the next free slot right of row 1's four, then
    #      to further rows below row 2. Nothing moves while everything fits:
    #      row 2 holds 12 at 1520, 9 at 1280, 8 at 1200; row 1 gets 4, 3
    #      spare slots at 1280, 1200. Without a scene size (winSize unset)
    #      nothing moves. OFFX (80) applies only to six iPhone
    #      notch frame sizes, whose scenes are over 1500 wide, so it is left
    #      out. The red-envelope button (btnyear) is stock.
    Patch(ACTIVITY_BTNS,
          "            self.btnAry[i]:setPosition(ccp(x,y));\n        end;\n",
          "            self.btnAry[i]:setPosition(ccp(x,y));\n        end;\n"
          "        -- LOA private server (W-1): no button under the right-hand column.\n"
          "        if g_gameManager.winSize then\n"
          "            local lastX = g_gameManager.winSize.width - 102 - 8 - 50 - 100\n"
          "            local top = g_gameManager:getLeftTopPos().y\n"
          "            local spare = {}\n"
          "            for sx = 214 + 106 * 4, lastX, 106 do spare[#spare + 1] = ccp(sx, top - 136) end\n"
          "            for row = 3, 6 do\n"
          "                for sx = 108, lastX, 106 do spare[#spare + 1] = ccp(sx, top - 36 - 100 * row) end\n"
          "            end\n"
          "            local used = 0\n"
          "            for i = 5, #self.btnAry do\n"
          "                if 108 + 106 * (i - 5) > lastX and spare[used + 1] then\n"
          "                    used = used + 1\n"
          "                    self.btnAry[i]:setPosition(spare[used])\n"
          "                end\n"
          "            end\n"
          "        end\n"),
    # W-2. Arena own panel (T-106): "Rank:", "Power:" and "Attempts Left: "
    #      are centred on x 251 / 251 / 185 and their values start at a
    #      fixed 277 / 277 / 233 ("Powe40419", "Attempts L5f/5"). Each label
    #      now ends 4 left of its value and is scaled down only if it would
    #      start left of the head frame (x 152 + 60) for the top two or of
    #      the banner's edge (x 80) for the attempts line.
    Patch(ARENA_INFO,
          "    self:addChild(stc3);\n",
          "    self:addChild(stc3);\n"
          "    -- LOA private server (W-2): labels end before their values.\n"
          "    for _, p in ipairs({{stc1, 277, 214}, {stc2, 277, 214}, {stc3, 239 - 6, 80}}) do\n"
          f"        if not p[1]:getString():find({_CJK}) then\n"
          "            local w, room = p[1]:getContentSize().width, p[2] - 4 - p[3]\n"
          "            p[1]:setAnchorPoint(ccp(1, 0.5)); p[1]:setPositionX(p[2] - 4)\n"
          "            if w > room then p[1]:setScale(room / w) end\n"
          "        end\n"
          "    end\n"),
    # W-3. Arena Best Rank popup (T-114): the rank numbers start 151 / 215
    #      after their labels' start, the widths of 当前排名： / 历史最高排名：
    #      at 32; "Current Rank: " is wider ("Current R1714"). Each number
    #      starts 10 after its label; the bracket, arrow and gain that
    #      follow are placed from the number (:98-110) and move with it.
    Patch(ARENA_NEW_RANK,
          "    historyRank:setPosition(ccp(215-tempMaxSize/2, 151));\n",
          "    historyRank:setPosition(ccp(215-tempMaxSize/2, 151));\n"
          "    -- LOA private server (W-3): each rank starts after its label.\n"
          f"    if not nowRankStc:getString():find({_CJK}) then\n"
          "        nowRank:setPositionX(math.max(151, nowRankStc:getContentSize().width + 10) - tempMaxSize/2)\n"
          "        historyRank:setPositionX(math.max(215, historyRankStc:getContentSize().width + 10) - tempMaxSize/2)\n"
          "    end\n"),
    # W-4. Ancient Arena own panel (T-115): "Best Ever: No." is centred on
    #      x 199, the rank starts at a fixed 70 after that centre and "Rank"
    #      follows it ("N1900Rank"). The three parts are laid out as one
    #      line centred on the banner (bg x 254), 4 and 6 apart, and scaled
    #      to at most 280 wide (the banner is about 297). updatePanelData
    #      resets the "Rank" position after every refresh, so it runs the
    #      same layout again (W-5).
    Patch(HIGH_ARENA_INFO,
          "    self.stc4:setAnchorPoint(ccp(0,0.5))\n"
          "    self.stc4:setPosition(ccp(self.maxRankNum:getPositionX()"
          "+self.maxRankNum:getContentSize().width,self.maxRankNum:getPositionY()))\n",
          "    self.stc4:setAnchorPoint(ccp(0,0.5))\n"
          "    self.stc4:setPosition(ccp(self.maxRankNum:getPositionX()"
          "+self.maxRankNum:getContentSize().width,self.maxRankNum:getPositionY()))\n"
          "    -- LOA private server (W-4): \"Best Ever: No. N Rank\" as one centred line.\n"
          "    self.loaLayoutBest = function()\n"
          f"        if stc3:getString():find({_CJK}) then return end\n"
          "        local parts, gaps, total = {stc3, self.maxRankNum, self.stc4}, {4, 6, 0}, 0\n"
          "        for i, l in ipairs(parts) do total = total + l:getContentSize().width + gaps[i] end\n"
          "        local k = math.min(1, 280 / total)\n"
          "        local x = 254 - total * k / 2\n"
          "        for i, l in ipairs(parts) do\n"
          "            l:setAnchorPoint(ccp(0, 0.5)); l:setScale(k); l:setPositionX(x)\n"
          "            x = x + (l:getContentSize().width + gaps[i]) * k\n"
          "        end\n"
          "    end\n"
          "    self.loaLayoutBest()\n"),
    # W-5. The refresh half of W-4.
    Patch(HIGH_ARENA_INFO,
          "    self.maxRankNum:setString(self.data.max_rank)\n"
          "    self.stc4:setPosition(ccp(self.maxRankNum:getPositionX()"
          "+self.maxRankNum:getContentSize().width,self.maxRankNum:getPositionY()))\n",
          "    self.maxRankNum:setString(self.data.max_rank)\n"
          "    self.stc4:setPosition(ccp(self.maxRankNum:getPositionX()"
          "+self.maxRankNum:getContentSize().width,self.maxRankNum:getPositionY()))\n"
          "    if self.loaLayoutBest then self.loaLayoutBest() end -- LOA private server (W-5)\n"),
    # W-6. Ancient Arena "Challenges Today:" (T-115) is centred on the
    #      counter panel at 26 and about 260 wide; the first opponent card
    #      starts about 90 right of that centre and covered "...ay:". Scaled
    #      to at most 170 wide.
    Patch(HIGH_ARENA_TIMES,
          "\tself:addChild(self.challengeTxt)\n",
          "\tself:addChild(self.challengeTxt)\n"
          "\t-- LOA private server (W-6): clear of the first opponent card.\n"
          "\tlocal loaW = self.challengeTxt:getContentSize().width\n"
          f"\tif loaW > 170 and not self.challengeTxt:getString():find({_CJK}) then "
          "self.challengeTxt:setScale(170 / loaW) end\n"),
    # W-7. Angel Trial opponent card (T-088): "Base Points:" and "Star
    #      Multiplier:" start at x 74 and the point / star icons sit at a
    #      fixed 194 ("Base Poi[x]", "Star Mul[*]"). The labels end at 178,
    #      left of the icons, and are scaled to start no further left than
    #      50, inside the card.
    Patch(ANGEL_TRIAL_SELECT,
          "    starStc:setAnchorPoint(ccp(0, 0));\n",
          "    starStc:setAnchorPoint(ccp(0, 0));\n"
          "    -- LOA private server (W-7): labels end left of their icons.\n"
          "    for _, l in ipairs({markStc, starStc}) do\n"
          f"        if not l:getString():find({_CJK}) then\n"
          "            local w = l:getContentSize().width\n"
          "            l:setAnchorPoint(ccp(1, 0)); l:setPositionX(178)\n"
          "            if w > 128 then l:setScale(128 / w) end\n"
          "        end\n"
          "    end\n"),
    # W-8. Angel Trial ranking footer (T-084): "My Rank:", "Points: " and
    #      "Stars:" start at 83 / 295 / 457 with their values at a fixed
    #      206 / 360 / 524 ("Poin0:", "Stars0"). Each value starts 6 after
    #      its label and the next label 30 after that value, never left of
    #      its stock x; the row ends well before the Ranking Info button.
    Patch(ANGEL_TRIAL_RANK,
          "    self.starTfd:setString(self.angelTrainViewData.stars);\n",
          "    self.starTfd:setString(self.angelTrainViewData.stars);\n"
          "    -- LOA private server (W-8): each value after its label.\n"
          f"    if not rankStc:getString():find({_CJK}) then\n"
          "        local x = 83\n"
          "        for _, p in ipairs({{rankStc, self.rankTfd, 83}, {markStc, self.markTfd, 295}, "
          "{starStc, self.starTfd, 457}}) do\n"
          "            x = math.max(x, p[3]); p[1]:setPositionX(x)\n"
          "            x = x + p[1]:getContentSize().width + 6; p[2]:setPositionX(x)\n"
          "            x = x + p[2]:getContentSize().width + 30\n"
          "        end\n"
          "    end\n"),
    # W-9. Hero Trial stage (T-098): "Challenges:" and its count are Labels
    #      in 500-wide left-aligned boxes centred on x 850 and 1010, so the
    #      count starts 160 after the title starts; "Challenges:" at 30 is
    #      wider ("Challenge3:/3"). The count box moves so it starts 10 after
    #      the title's measured end.
    Patch(HERO_TRIAL,
          '            self.leftTimeLabel:setText(self.leftTry.."/"..totalTimes)\n',
          '            self.leftTimeLabel:setText(self.leftTry.."/"..totalTimes)\n'
          "            -- LOA private server (W-9): the count starts after the title.\n"
          '            local loaT = g_lan:getTxt("z00215")\n'
          f"            if not loaT:find({_CJK}) then\n"
          "                self.leftTimeLabel:setPositionX(math.max(1010, 860 + "
          + _W.format(s="loaT", n=30) + "))\n"
          "            end\n"),
    # W-10. VIP window header (T-172): "Become" starts at x 235 (a 200 box
    #       centred on 335) and "VIP" at 285 (the record's 200 box centred on
    #       385), 50 apart for 成为; "Become" is wider ("BecoVIP17"). The
    #       label is kept (W-11 places it): it starts 12 after the top-up
    #       amount (from x 126) or at 235, whichever is further left, and
    #       "VIP n" starts 6 after it.
    Patch(VIP_HEADER,
          '        g_cocoGUI_creator:add_txt_node(20, g_lan:getTxt("z00603"), 185 + 150, 30, '
          "vip_bg_2, cc.size(200, 25), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n",
          '        local loaBecome = g_cocoGUI_creator:add_txt_node(20, g_lan:getTxt("z00603"), '
          "185 + 150, 30, vip_bg_2, cc.size(200, 25), kCCTextAlignmentLeft, "
          "kCCVerticalTextAlignmentCenter) -- LOA private server (W-10)\n"),
    # W-11. The placement half of W-10.
    Patch(VIP_HEADER,
          "        txt_vip_value:setColor( g_colorManager.C3_VIP_YELLOW_LIGHT )--\n",
          "        txt_vip_value:setColor( g_colorManager.C3_VIP_YELLOW_LIGHT )--\n"
          "        -- LOA private server (W-11): \"Become\" and \"VIP n\" from measured widths.\n"
          '        local loaB = g_lan:getTxt("z00603")\n'
          f"        if not loaB:find({_CJK}) then\n"
          "            local function loaW(s) s = tostring(s); return "
          + _W.format(s="s", n=20) + " end\n"
          "            local bs = math.min(235, 126 + loaW(self.nextVipCost - "
          "g_roleData.player.vip_xp) + 12)\n"
          "            loaBecome:setPositionX(bs + 100)\n"
          "            txt_vip_value:setPositionX(bs + loaW(loaB) + 6 + 100)\n"
          "        end\n"),
    # W-12. Banquet Hall row (T-145): "Participants: N" is fitted to a
    #       200-wide box, so patch 12 wrapped the number onto a second line.
    #       Nothing else is on that line, so the box is dropped: one line.
    Patch(BANQUET_ROW,
          "   \ttxt_1:setAnchorPoint(ccp(0,0));\n",
          "   \ttxt_1:setAnchorPoint(ccp(0,0));\n"
          "\t-- LOA private server (W-12): \"Participants: N\" on one line.\n"
          f"\tif not txt_1:getString():find({_CJK}) then\n"
          '\t\ttxt_1:setDimensions(CCSize(0, 0)); txt_1:setString(g_lan:getTxt("c00301") .. '
          "self.data.capacity); txt_1:setFontSize(26)\n"
          "\tend\n"),
    # W-13. Banquet Hall row (T-144): "Host Receives:" (y 115) and
    #       "Participants Receive:" (y 65) hang from their bottom edge in
    #       300-wide boxes; the second wrapped to two lines and grew up over
    #       the first. Both are single lines, scaled to at most 200 wide so
    #       they end before the reward icons at x 490.
    Patch(BANQUET_ROW,
          "   \ttxt_3:setAnchorPoint(ccp(0,0));\n",
          "   \ttxt_3:setAnchorPoint(ccp(0,0));\n"
          "\t-- LOA private server (W-13): one line each, clear of the reward icons.\n"
          '\tfor _, p in ipairs({{txt_2, "c00302"}, {txt_3, "c00326"}}) do\n'
          "\t\tlocal l, t = p[1], g_lan:getTxt(p[2])\n"
          f"\t\tif not t:find({_CJK}) then\n"
          "\t\t\tl:setDimensions(CCSize(0, 0)); l:setString(t); l:setFontSize(26)\n"
          "\t\t\tlocal w = l:getContentSize().width\n"
          "\t\t\tif w > 200 then l:setScale(200 / w) end\n"
          "\t\tend\n"
          "\tend\n"),
    # W-14. Mercenary Camp footer (T-142): the hiring note fills a 680 x 100
    #       box centred on (370, -2), three lines down to y -52, and
    #       "Gold from today's hires: N/M" sits at y -40, right-aligned to
    #       800, over the third line. The note now gets the panel's width
    #       (750, x 30-780) and the 66 above that line (y -18 to 48); patch
    #       12 refits it there.
    Patch(MERC_CAMP,
          "\tself.note:setColor(g_colorManager.C3_WHITE);\n",
          "\tself.note:setColor(g_colorManager.C3_WHITE);\n"
          "\t-- LOA private server (W-14): the note ends above the gold line.\n"
          f'\tif not g_lan:getTxt("p00104"):find({_CJK}) then\n'
          "\t\tself.note:setDimensions(CCSizeMake(750, 66)); self.note:setPosition(ccp(405, 15)); "
          'self.note:setString(g_lan:getTxt("p00104"))\n'
          "\tend\n"),
    # W-15. Academy building panel (T-150): the white description and the
    #       orange tips are centred on y 160 and 50 of the 280-high panel
    #       with no height, so six English lines each ran over each other
    #       and below the panel. Each gets its half: the description 140 to
    #       270, the tips 7 to 137; patch 12 fits the text there.
    Patch(ACADEMY,
          "ccp(labelBgSize.width/2, 160), cc.size(labelBgSize.width - 16, 0)",
          "ccp(labelBgSize.width/2, 205), cc.size(labelBgSize.width - 16, 130)"),
    Patch(ACADEMY,
          "ccp(labelBgSize.width/2, 50), cc.size(labelBgSize.width - 16, 0)",
          "ccp(labelBgSize.width/2, 72), cc.size(labelBgSize.width - 16, 130)"),
    # W-16. Leaderboard footer (T-160, T-161): "Total Power: N" / "My Stage:
    #       ..." is centred on the middle and "My Ranking: N" 200 right of
    #       it ("40My1Ranking"). The first now ends 90 right of the middle
    #       and the second starts 110 right of it.
    Patch(RANKING,
          "\tself.bottomTopTxt:setPosition(ccp(bgSize.width/2+200,50));\n",
          "\tself.bottomTopTxt:setPosition(ccp(bgSize.width/2+200,50));\n"
          "\t-- LOA private server (W-16): the two footer texts meet, never overlap.\n"
          "\tself.bottomAmountTxt:setAnchorPoint(ccp(1, 0.5)); "
          "self.bottomAmountTxt:setPositionX(bgSize.width/2 + 90)\n"
          "\tself.bottomTopTxt:setAnchorPoint(ccp(0, 0.5)); "
          "self.bottomTopTxt:setPositionX(bgSize.width/2 + 110)\n"),
    # W-17. Card Master Summon tab (T-189): each pack's description (name,
    #       possible draws) is centred on y 10 with no height and its
    #       "Points per attempt" on y -90; the description wrapped to six
    #       lines and ran into the points line. The description gets y -45
    #       to 105 (below the "Choose a card pack" title at 130) and the
    #       points line y -125 to -55; patch 12 fits both. Run 38b (T-189):
    #       the Deluxe list's last line was still cut at the box's foot, as
    #       patch 15 found for the stage story (patch 12 measures a line at
    #       about 0.88 of what the engine draws). The text is fitted to 128
    #       high and then drawn in the 150-high box (W-61).
    *[Patch(CARD_MASTER, f"ccp({x},10), cc.size(200,0)", f"ccp({x},30), cc.size(200,128)")
      for x in (-405, 225)],
    *[Patch(CARD_MASTER, f"ccp({x},-90), cc.size(200,0)", f"ccp({x},-90), cc.size(200,70)")
      for x in (-405, 225)],
    # W-18. Card Master points header (T-190): "Current Points:" starts at
    #       x -490 and the points bar from -340 covered its end. Scaled to
    #       at most 140 wide (当前积分： is 120).
    Patch(CARD_MASTER,
          "\ttitleLabel:setColor(g_colorManager.C3_YELLOW)\n",
          "\ttitleLabel:setColor(g_colorManager.C3_YELLOW)\n"
          "\tlocal loaW = titleLabel:getContentSize().width -- LOA private server (W-18)\n"
          "\tif loaW > 140 then titleLabel:setScale(140 / loaW) end\n"),
    # W-19. Card Master event dates (T-188): getFullTimeStr, used only by
    #       CardExchangePanel:125-126, wrote "2026-12-14 5:00:00"; the
    #       owner's rule is dd-mm-yyyy HH:MM:SS.
    Patch(MM_TOOLS,
          '    return string.format("%d-%d-%d %d:%02d:%02d",date.year,date.month,date.day,'
          "date.hour,date.min,date.sec);\n",
          '    return string.format("%02d-%02d-%04d %02d:%02d:%02d",date.day,date.month,date.year,'
          "date.hour,date.min,date.sec);\n"),
    # W-20. Angel Card Flip countdown (T-195): "Countdown" starts at x 90 and
    #       the time at a fixed 165 ("Count19\\Hour"). The time starts 8 after
    #       the title and gets a one-line box up to the title plate (x 495),
    #       which patch 12's Label hook shrinks the time into.
    Patch(CARD_FLIP,
          "\tself.cdTime:setPosition(ccp(165,size.height-145))\n",
          "\tself.cdTime:setPosition(ccp(165,size.height-145))\n"
          "\t-- LOA private server (W-20): the time starts after \"Countdown\".\n"
          '\tlocal loaT = g_lan:getTxt("ad2_rightBottom_timedown")\n'
          f"\tif not loaT:find({_CJK}) then\n"
          "\t\tlocal x = math.max(165, 90 + " + _W.format(s="loaT", n=22) + " + 8)\n"
          "\t\tself.cdTime:setPositionX(x); self.cdTime:setTextAreaSize(cc.size(495 - x, 30))\n"
          "\tend\n"),
    # W-21. Angel Card Flip bonus plate (T-196): "Next reward doubled" from
    #       x 180 ran past the gift plate (to about 345) into "Prize
    #       Preview". Scaled to at most 165 wide.
    Patch(CARD_FLIP,
          "\ttitle1:setPosition(ccp(180,105))\n",
          "\ttitle1:setPosition(ccp(180,105))\n"
          "\tlocal loaW = title1:getContentSize().width -- LOA private server (W-21)\n"
          f"\tif loaW > 165 and not title1:getString():find({_CJK}) then title1:setScale(165 / loaW) end\n"),
    # W-22. Angel Card Flip cost row (T-196): "Card Flip Tickets:" from x 230
    #       ran under the ticket icon at a fixed 380 ("Card Flip T[icon]:0").
    #       Scaled to at most 130 wide, so it ends where the icon starts.
    Patch(CARD_FLIP,
          "\ttitle2:setPosition(ccp(230,55))\n",
          "\ttitle2:setPosition(ccp(230,55))\n"
          "\tlocal loaW = title2:getContentSize().width -- LOA private server (W-22)\n"
          f"\tif loaW > 130 and not title2:getString():find({_CJK}) then title2:setScale(130 / loaW) end\n"),
    # W-23. Angel Card Flip prize row (T-196): "Prize Preview:" starts at the
    #       row's x 0 and the first prize icon about 102 right of it covered
    #       "...view:". The label wraps into 100 wide (two lines, hanging from
    #       its top as stock).
    Patch(CARD_FLIP_BOTTOM,
          "\ttitle5:setPosition(ccp(0,60))\n",
          "\ttitle5:setPosition(ccp(0,60))\n"
          f"\tif not title5:getString():find({_CJK}) then -- LOA private server (W-23)\n"
          '\t\ttitle5:setDimensions(CCSize(100, 0)); title5:setString(g_lan:getTxt("h20051"))\n'
          "\tend\n"),
    # W-24. Tutorial battle "Skip>>" (T-235) sits at a fixed x 1140, right of
    #       the timer panel only on a 1200-wide scene (timer at sceneWidth -
    #       220, BattleUI.lua:183-187); on wider scenes the timer moved under
    #       it ("Skip>02:25"). It keeps the stock distance to the timer (160).
    Patch(GUIDE_BATTLE,
          "    self.passBtn:setPosition(ccp(1140,g_gameManager.sceneHeight-40));\n",
          "    -- LOA private server (W-24): right of the timer at any scene width.\n"
          "    local loaX = (battleUI and battleUI.timePanel) and "
          "battleUI.timePanel:getPositionX() + 160 or 1140\n"
          "    self.passBtn:setPosition(ccp(loaX,g_gameManager.sceneHeight-40));\n"),
    # W-25. Guild map notice board (T-123): the bubble shows the notice 300
    #       wide at 26 and grows upwards from the board; the English default
    #       notice (x04021, 97 characters) took six lines and ran off the
    #       top of the screen. Notices longer than 60 bytes use 20.
    Patch(GUILD_NOTICE,
          "\tlist[1]={ type = \"text\",  text = anouncement,width=300, fontSize = 26, "
          "color = g_colorManager.C3_WHITE }\n",
          "\tlist[1]={ type = \"text\",  text = anouncement,width=300, "
          "fontSize = (#anouncement > 60 and 20 or 26), "
          "color = g_colorManager.C3_WHITE } -- LOA private server (W-25)\n"),
    # W-26. Lucky Wheel / Soul Box Wheel points ranking (N-08, T-193): each
    #       row centres rank, name and score on x 30 / 140 / 280 with no
    #       width limit, so a bot name like "Lightwing Seraph 5" (about 230
    #       at 24) ran into its score ("...Seraph 550" for 50) and over the
    #       rank; the server's order was right. A name wider than 170 (x 55
    #       to 225, clear of a five-digit score) is scaled down, still
    #       centred under the "Name" header. Both wheels have the same file.
    *[Patch(f"scripts/app/game/view/ui/{d}/LuckyRankingPanel.lua",
            "      \t\tlabel:setPosition(posAry[i])\n",
            "      \t\tlabel:setPosition(posAry[i])\n"
            "      \t\tif i == 2 then -- LOA private server (W-26): names end before the score.\n"
            "      \t\t\tlocal w = label:getContentSize().width\n"
            "      \t\t\tif w > 170 then label:setScale(170 / w) end\n"
            "      \t\tend\n")
      for d in ("luckTurntable", "luckTurntable2")],
    # W-27. The same ranking list (N-08, T-193) is 195 high with 40-high
    #       rows, so the fifth row was cut in half at the list's bottom edge
    #       (over the player's own "10 Me 0" line). Rows of 39 make five
    #       whole rows fill the list exactly; any further rows scroll in as
    #       stock.
    *[Patch(f"scripts/app/game/view/ui/{d}/LuckyRankingPanel.lua",
            "self.listview:setCellSize(cc.size(345,40));",
            "self.listview:setCellSize(cc.size(345,39)); -- LOA private server (W-27)")
      for d in ("luckTurntable", "luckTurntable2")],
    # W-28. LOA_capWidth (_CAP_WIDTH) for the labels without a width below,
    #       before MMGUICreator:createMMLabel; G-1, G-3 and G-4 sit before
    #       other functions of the same file.
    Patch(GUI_CREATOR,
          "function MMGUICreator:createMMLabel(txt, fontSize, pos, areaSize, align,isStroke, "
          "anchorPoint,strokeCCC3,colorCCC3)\n",
          _CAP_WIDTH + "function MMGUICreator:createMMLabel(txt, fontSize, pos, areaSize, "
          "align,isStroke, anchorPoint,strokeCCC3,colorCCC3)\n"),
    # W-29. Stage sweep note (T-074): z00204 "Earn 3 Stars on this stage to
    #       unlock Sweep" is centred on x -40 of btnBg and ran under the
    #       Challenge button, whose left edge is x 169 there (patch 22).
    #       At most 400 wide, so it ends by x 160. Two stage types share it.
    *[Patch(UI + "des/DesSweepPanel.lua",
            '    g_cocoGUI_creator:add_txt_mm(24, g_lan:getTxt("z00204"),  -40,  0, self.btnBg, nil, '
            "kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter)\n\n"
            f"  elseif self.type == {t} then",
            '    LOA_capWidth(g_cocoGUI_creator:add_txt_mm(24, g_lan:getTxt("z00204"),  -40,  0, '
            "self.btnBg, nil, kCCTextAlignmentCenter, kCCVerticalTextAlignmentCenter), 400) "
            "-- LOA private server (W-29)\n\n"
            f"  elseif self.type == {t} then")
      for t in (2, 7)],
    # W-30. Trial page ribbons (T-099): the trial name is one unbounded line
    #       at 32 on the ribbon ("Demon Lord's Catacombs" past both ends);
    #       the four-glyph Chinese names are 128 wide. At most 190.
    _cap(UI + "tryTypeSelect/TryTypeRender.lua",
         '    local nameTfd = g_cocoGUI_creator:createMMLabel("", 32, ccp(0, -18), cc.size(0, 0), '
         "kCCTextAlignmentCenter,true);\n", "nameTfd", "190", "W-30"),
    # W-31. Arena and Ancient Arena opponent cards (T-105): "<name> <rank>"
    #       is one unbounded line under the card, centred on it; cards are
    #       about 190 apart and 170 wide, so bot names ran into the next
    #       card. At most 165.
    _cap(UI + "arena/PlayerRender.lua",
         '    self.nameTfd = g_cocoGUI_creator:createMMLabel("", 22, ccp(0, -42));\n',
         "self.nameTfd", "165", "W-31"),
    _cap(UI + "highArena/HighPlayerRender.lua",
         '    self.nameTfd = g_cocoGUI_creator:createMMLabel("", 22, ccp(0, -42));\n',
         "self.nameTfd", "165", "W-31"),
    # W-32. Arena ranking rows (T-109): the name starts at x 316 and the
    #       power is centred on 539 ("Will of Frost 342151"). At most 170.
    _cap(UI + "arena/rank/ArenaRankRender.lua",
         "    self.nameTfd:setAnchorPoint(ccp(0, 0.5));\n", "self.nameTfd", "170", "W-32"),
    # W-33. Ancient Arena rewards (T-116): f00247 starts at x 48 of the
    #       panel and ran past its right edge. At most the panel less 68.
    _cap(UI + "highArena/HighArenaReward.lua",
         "\tself.des4:setPosition(ccp(self.des1:getPositionX() , self.des3:getPositionY()-36))\n",
         "self.des4", "self.bg:getContentSize().width - 68", "W-33", indent="\t"),
    # W-34. Arena menu card bubble (T-122): "Claim Reward" starts at x -68
    #       in a bubble sized for 可领奖 (75 wide). At most 140.
    _cap(UI + "arenaTypeSelect/ArenaTypeRenderNew.lua",
         "    self.alertTfd:setAnchorPoint(ccp(0, 0.5))\n", "self.alertTfd", "140", "W-34"),
    # W-35. Guild lobby member list headers (T-125): "Position", "Status"
    #       and "Daily Activity" are centred on x -20, 80 and 200 at 26
    #       ("PositionStatuDaily Activity"). Each fits its 100 / 120 spacing.
    Patch(UI + "sociaty/sociatyMain/SociatyMainSelectedPanel.lua",
          "  self:addChild(txt4)\n",
          "  self:addChild(txt4)\n"
          "  LOA_capWidth(txt2, 96); LOA_capWidth(txt3, 96); LOA_capWidth(txt4, 140) "
          "-- LOA private server (W-35)\n"),
    # W-36. Guild lobby info (T-126): "Rank: N" (y 440) and "Players: N/M"
    #       (y 410) are fitted to 200-wide boxes from x 70, where the
    #       English wrapped to two lines over each other. Both drop the box,
    #       start at x 70 as before and are at most 200 wide (to the Rename
    #       button).
    Patch(UI + "sociaty/SociatyMain.lua",
          "  self:addChild(self.numTxt)\n",
          "  self:addChild(self.numTxt)\n"
          f'  if not g_lan:getTxt("w10024"):find({_CJK}) then -- LOA private server (W-36)\n'
          "    for _, l in ipairs({self.rankTxt, self.numTxt}) do\n"
          "      l:setDimensions(CCSize(0, 0)); l:setAnchorPoint(ccp(0, 0.5)); l:setPositionX(70); "
          "LOA_capWidth(l, 200)\n"
          "    end\n"
          "  end\n"),
    # W-37. Guild review settings / chat conditions dialog (T-130): f00187
    #       is centred on the dialog and wider than it. At most the dialog
    #       less 60.
    _cap(UI + "sociaty/sociatyMain/SociatyMainAutoExamineBox.lua",
         "    imgBg:addNode(txt1);\n", "txt1", "imgBg:getContentSize().width - 60", "W-37"),
    # W-38. Mercenary Camp tabs (T-139): the titles start 20 into a tab
    #       about 143 wide and ran over the slot buttons. At most 115.
    _cap(UI + "sociaty/SociatyCampUI.lua",
         "        tabTfd1:setAnchorPoint(ccp(0, 0.5));\n", "tabTfd1", "115", "W-38",
         indent="        "),
    # W-39. Academy ribbons (T-148, T-151): "Training Grounds" and
    #       "Mercenary Camp" are centred on their ribbons at 26 and wider
    #       than them. At most 0.7 of the ribbon (its ends curl).
    *[_cap(UI + f"sociaty/{f}.lua",
           "\ttitleTxt:setPosition(ccp(titleBg:getContentSize().width/2 , "
           "titleBg:getContentSize().height/2))\n",
           "titleTxt", "titleBg:getContentSize().width * 0.7", "W-39", indent="\t")
      for f in ("SociatyCampUI", "SociatyTrainUI")],
    # W-40. Leaderboard rows (T-160): the name starts at 100 (+ the rank
    #       column's offset) and the guild is centred on 400 ("Rose Knight
    #       1No Guild"). The name is at most 230 less that offset, the guild
    #       at most 110.
    _cap(UI + "top/TopRightRow.lua", "\tself.bg:addChild(playerName);\n",
         "playerName", "230 - ttfPx", "W-40", indent="\t"),
    _cap(UI + "top/TopRightRow.lua", "\tsocityName:setPosition(ccp(400,bgSize.height/2));\n",
         "socityName", "110", "W-40", indent="\t"),
    # W-41. Alchemy and stamina windows (T-232, T-234): f00021 "Higher VIP
    #       levels grant a higher crit multiplier" and f00010 "Raise your VIP
    #       level to get more attempts" are centred and wider than the
    #       dialog (alert_bg). At most the dialog less 40.
    _cap(UI + "DigUI.lua", "  self.bg_rect:addNode(self.tip_txt2)\n",
         "self.tip_txt2", "self.bg_rect:getContentSize().width - 40", "W-41", indent="  "),
    *[_cap(UI + f"{f}.lua", "  bg:addNode(self.FinishTip);\n",
           "self.FinishTip", "self.bg_rect:getContentSize().width - 40", "W-41", indent="  ")
      for f in ("DigUI", "StrengthUI")],
    # W-42. Hall of Merit hint (T-137): f00137 is centred on its tip plate
    #       at 22 and ran past both plate edges over "Commoner" / "Knight
    #       1-Star". Run 38b: capped to the plate it still ran under both
    #       names, which sit on the plate's ends (about 170 in from each).
    #       The hint (and the two tips that rotate through it, f00138 /
    #       f00139) now wraps in a box between the names, the plate less 340,
    #       46 high (two lines; patch 12 fits each tip on setString).
    #       Run 39 (R2-generic-1, T-138): 46 forced patch 12's one-line
    #       squeeze and f00137 needs three lines at about 12 (about 54
    #       with the outline). The box is the plate's own height, 56
    #       (ui/sociaty/tipBg.png is 728 x 56), above the one-line limit at
    #       22, so each tip wraps on spaces at its best size.
    #       Run 40 (W3-2, N40-05, frame `g-merit-tip3`): the plate's visible
    #       cyan strip is only about 40 high (y 205-245 of the frame), and
    #       f00137 took three lines at 13, the third below the strip. The
    #       box is now the strip, 40 high, and as wide as the room between
    #       the names allows (text centred on x 600, "Commoner" ends at 293,
    #       "Knight 1-Star" starts at 851: at most 480), with a base size of
    #       14 so patch 12 wraps (40 is over 1.8 lines at 14) and shrinks
    #       until the block fits 40: f00137 on two lines at 12-13, the
    #       shorter tips on one or two.
    Patch(UI + "sociaty/SociatyBanneretUI.lua",
          "    self.tipTxt:setPosition(ccp(self.tipBg:getContentSize().width/2 , "
          "self.tipBg:getContentSize().height/2))\n",
          "    self.tipTxt:setPosition(ccp(self.tipBg:getContentSize().width/2 , "
          "self.tipBg:getContentSize().height/2))\n"
          f'    if not g_lan:getTxt("f00137"):find({_CJK}) then -- LOA private server (W-42)\n'
          "        self.tipTxt:setDimensions(CCSize(math.max(200, math.min(480, "
          "self.tipBg:getContentSize().width - 248)), 40))\n"
          "        self.tipTxt:setHorizontalAlignment(kCCTextAlignmentCenter)\n"
          "        self.tipTxt:setVerticalAlignment(kCCVerticalTextAlignmentCenter)\n"
          "        self.tipTxt:setFontSize(14)\n"
          '        self.tipTxt:setString(g_lan:getTxt("f00137"))\n'
          "    end\n"),
    # W-43. Event exchange rows (T-181): "Exchanges Left\nN/M" is centred
    #       on the red box at 22, sized for the four-glyph Chinese (88
    #       wide). At most 110; both wonderful-activity versions.
    *[_cap(UI + f"{d}/WonderfulActRewardRender.lua",
           "\tself.progressTfd:setAnchorPoint(ccp(0.5, 0.5));\n", "self.progressTfd", "110",
           "W-43", indent="\t")
      for d in ("wonderfulactivity2", "wonderfulactivity3")],
    # ---- Final fix wave (fz, 15-12-2026): run 38a / 38b rows left open. ----
    # W-44. Arena cooldown panel (run 38b N-08): d00100 "Cooldown" starts at
    #       x 136 and the first opponent card at about 269 cut it to
    #       "Cooldow". It is centred on the timer and the reset button (x 190)
    #       and at most 148 wide, clear of the card.
    Patch(UI + "arena/CdPanel.lua",
          "    self.cdSp:addChild(self.stc2);\n",
          "    self.cdSp:addChild(self.stc2);\n"
          f'    if not g_lan:getTxt("d00100"):find({_CJK}) then -- LOA private server (W-44)\n'
          "        self.stc2:setAnchorPoint(ccp(0.5, 0.5)); self.stc2:setPositionX(190)\n"
          "    end\n"
          "    LOA_capWidth(self.stc2, 148)\n"),
    # W-45. Ancient Arena cooldown panel (run 38b N-09): f00235 "Challenge on
    #       Cooldown" starts at x 173 and ran under the first opponent card
    #       (from about 343). Centred on the timer and the Reset button
    #       (x 245) and at most 170 wide, as W-6 does for "Challenges Today:".
    Patch(UI + "highArena/CdPanel.lua",
          "    self.cdSp:addChild(self.stc2);\n",
          "    self.cdSp:addChild(self.stc2);\n"
          f'    if not g_lan:getTxt("f00235"):find({_CJK}) then -- LOA private server (W-45)\n'
          "        self.stc2:setAnchorPoint(ccp(0.5, 0.5)); self.stc2:setPositionX(245)\n"
          "    end\n"
          "    LOA_capWidth(self.stc2, 170)\n"),
    # W-46. Wonderful activity window (TODO Open (Wave 20), T-178): with
    #       where == 0 the client puts its own privilege-card tab (activity
    #       99999, "top up 68 / 25") first, and isHaveRedPoint always gives
    #       it a red dot, so the window opened on it. The card can never be
    #       activated on this server (build_bt_cards sends both cards
    #       unowned). The tab now goes last and has no forced red dot: the
    #       window opens on the first real activity with a claim, else the
    #       first real one; the card tab stays reachable (and is still the
    #       only tab when the server sends no activity, as stock).
    Patch(UI + "WonderfulActivityUI2.lua",
          "\t\t\ttable.insert(data.activitys,1,rechangeCardData)\n",
          "\t\t\ttable.insert(data.activitys,rechangeCardData) -- LOA private server (W-46)\n"),
    Patch(UI + "wonderfulactivity2/WonderfulActTabPanel.lua",
          "\tif activity_id == 99999 then\n\t\treturn true;\n",
          "\tif activity_id == 99999 then\n\t\treturn false; -- LOA private server (W-46)\n"),
    # W-47. The same window's tab captions (T-178): short_title is one
    #       unbounded line at 24 under a 150-wide tab ("(Perma)nent
    #       Privileg(e)"). At most 140.
    _cap(UI + "wonderfulactivity2/WonderfulActTabRender.lua",
         "\tself.nameTfd = g_cocoGUI_creator:createMMLabel(self.data.short_title, 24, ccp(0, -47));\n",
         "self.nameTfd", "140", "W-47", indent="\t"),
    # W-48. Hero Trial cards (T-095, T-097): the status line under each card
    #       ("Opens Tue, Fri & Sun", "Warrior grants attribute bonuses") is a
    #       Label in a 435 x 33 box on a card about 280 wide, so neighbours
    #       overlapped and descenders were cut. The box is 260 x 40: patch
    #       12's Label hook shrinks any longer English line into it.
    Patch(UI + "heroTry/HeroTryTypeItem.lua",
          '\tself.openLabel=g_cocoGUI_creator:createLabel("",28,nil,\n'
          "        cc.size(435, 33), kCCTextAlignmentCenter,true)\n",
          '\tself.openLabel=g_cocoGUI_creator:createLabel("",28,nil,\n'
          "        cc.size(260, 40), kCCTextAlignmentCenter,true) -- LOA private server (W-48)\n"),
    # W-49. Hero Trial difficulty headers (T-096): "Difficulty II" sits in a
    #       435 x 33 box over a 210-wide item, centred on y 315, where the
    #       sword ornament of the icon below (drawn later) covers the line's
    #       right end and the list edge cuts the left one. A 190 x 36 box
    #       (patch 12 shrinks the line into it) raised to y 336, above the
    #       sword's top (about 323), still inside the 350-high item.
    Patch(UI + "heroTry/HeroTryTypeLevelItem.lua",
          "\tlocal title_label = g_cocoGUI_creator:createLabel(self.data.name,28,nil,\n"
          "        cc.size(435, 33), kCCTextAlignmentCenter,true)\n",
          "\tlocal title_label = g_cocoGUI_creator:createLabel(self.data.name,28,nil,\n"
          "        cc.size(190, 36), kCCTextAlignmentCenter,true) -- LOA private server (W-49)\n"),
    Patch(UI + "heroTry/HeroTryTypeLevelItem.lua",
          "\ttitle_label:setPosition(ccp(width*0.5,315))\n",
          "\ttitle_label:setPosition(ccp(width*0.5,336)) -- LOA private server (W-49)\n"),
    # W-50. Adventure map sweep ticket (T-065): "Sweep Ticket (76)" is
    #       centred under the ticket button at the screen's left edge in a
    #       200-wide box (about 170 drawn), so it started left of the
    #       screen. A 150-wide box 10 to the right: patch 12 shrinks the
    #       line to about 129, from about x 20 of the screen.
    Patch(UI + "level/fg/box/LevelBoxPanel.lua",
          '  self.item_num = g_cocoGUI_creator:createLabel(g_lan:getTxt("x03051").."("..hasPaperNum..")",'
          "24,ccp(0,-35),\n        cc.size(200, 30), kCCTextAlignmentCenter,true)\n",
          '  self.item_num = g_cocoGUI_creator:createLabel(g_lan:getTxt("x03051").."("..hasPaperNum..")",'
          "24,ccp(10,-35),\n        cc.size(150, 30), kCCTextAlignmentCenter,true) "
          "-- LOA private server (W-50)\n"),
    # W-51. Adventure map stage banners (T-066): the stage name is one
    #       unbounded line on a banner 211 to 236 wide ("Battleaxe Fortress"
    #       past its ends). At most the banner less 40; all three banner
    #       kinds (boss, normal / big, elite).
    *[Patch(UI + "level/scene/LevelBuild.lua",
            f"    g_cocoGUI_creator:add_txt_mm({size}, self.levelInfo.name, {pos}, img_tip, nil, "
            "kCCTextAlignmentRight, kCCVerticalTextAlignmentCenter)\n",
            f"    LOA_capWidth(g_cocoGUI_creator:add_txt_mm({size}, self.levelInfo.name, {pos}, img_tip, "
            "nil, kCCTextAlignmentRight, kCCVerticalTextAlignmentCenter), "
            "img_tip:getContentSize().width - 40) -- LOA private server (W-51)\n")
      for size, pos in (("26", "tipTxtOffset.x - 32 + 25, tipTxtOffset.y + 20"),
                        ("22", "tipTxtOffset.x - 13 - 4 - 10 + 50, tipTxtOffset.y - 4 + 12"),
                        ("22", "tipTxtOffset.x - 32 + 25, tipTxtOffset.y + 12"))],
    # W-52. Hero Chronicles chapter rows (T-079): x12012 "Unlocks after
    #       clearing <stage> on Easy" is right-aligned to x 445 of the row
    #       with no width and started left of it. At most 430.
    _cap(UI + "recall/RecallLevelItem.lua",
         '    self.lockDesc=g_cocoGUI_creator:createMMLabel("", 24, ccp(445,25), nil, '
         "kCCTextAlignmentRight,nil,ccp(1,0.5))\n",
         "self.lockDesc", "430", "W-52"),
    # W-53. Hero Chronicles stage rewards (T-080): the drop icons start 25
    #       right of "Rewards" (placed for 奖励：), so they covered "...ards".
    #       Each icon row now starts 45 after the label's measured width,
    #       never left of stock (Chinese keeps x + 60).
    Patch(UI + "RecallLevelListUI.lua",
          "        dropItem:setPosition(ccp(self.awardLabel:getPositionX()+(k-1)*80+60,"
          "self.awardLabel:getPositionY()-40))\n",
          "        dropItem:setPosition(ccp(self.awardLabel:getPositionX()+(k-1)*80+"
          "math.max(60, self.awardLabel:getContentSize().width + 45),"
          "self.awardLabel:getPositionY()-40)) -- LOA private server (W-53)\n"),
    # W-54. Hero Chronicles chapter plates (T-078): the plate grows to the
    #       name plus 50, and items are 305 apart, so long names ("The
    #       Forest's Magic Tribe") made plates overlap. The name is at most
    #       250 and the plate follows its drawn width (at most 300).
    Patch(UI + "recall/RecallChapterItem.lua",
          "    self.chapterBg:setPreferredSize(cc.size(self.chapterName:getContentSize().width+50,66))\n",
          "    LOA_capWidth(self.chapterName, 250) -- LOA private server (W-54)\n"
          "    self.chapterBg:setPreferredSize(cc.size(self.chapterName:getContentSize().width"
          "*self.chapterName:getScale()+50,66))\n"),
    # W-55. Angel Trial bottom bar (T-083): the gold starts at x 306 and the
    #       diamond icon at about 434; "49,981,036" ran into it. At most 124.
    _cap(UI + "angelTry/angelTrainScene/AngelTrainSceneUIPanel.lua",
         "    self.coinTfd:setAnchorPoint(ccp(0, 0));\n", "self.coinTfd", "124", "W-55"),
    # W-56. Gold Trial (T-091) and its reward list (T-093): "Attempts Left:
    #       2/2" at 32 in a 36-high box and "Today's Total Damage: 0" at 30
    #       in a 34-high box lost their descenders. 44 and 42 high.
    Patch(UI + "GoldTryUI.lua",
          "    self.leftTimeLabel=g_cocoGUI_creator:createLabel(\"\",32,ccp(hSceneWidth-30,hSceneHeight-310),\n"
          "        cc.size(500, 36), kCCTextAlignmentRight,true)\n",
          "    self.leftTimeLabel=g_cocoGUI_creator:createLabel(\"\",32,ccp(hSceneWidth-30,hSceneHeight-310),\n"
          "        cc.size(500, 44), kCCTextAlignmentRight,true) -- LOA private server (W-56)\n"),
    Patch(UI + "GoldTryAwardUI.lua",
          '\t\tg_lan:getTxt("x02003")..toint(g_roleData.goldTryDamage),30,nil,\n'
          "        cc.size(500, 34), kCCTextAlignmentCenter)\n",
          '\t\tg_lan:getTxt("x02003")..toint(g_roleData.goldTryDamage),30,nil,\n'
          "        cc.size(500, 42), kCCTextAlignmentCenter) -- LOA private server (W-56)\n"),
    # W-57. Arena menu cards (T-103): the status line ("Sign-up Phase",
    #       "Current Points Stage") sits 45 under the card name at 30, and
    #       on the bottom row it was cut by the screen's lower edge. The name
    #       moves up 4 and the status up 6 (still 30 apart).
    Patch(UI + "arenaTypeSelect/ArenaTypeRenderNew.lua",
          '    local nameTfd = g_cocoGUI_creator:createMMLabel("", 30, ccp(0, -10), cc.size(0, 0), '
          "kCCTextAlignmentCenter,true);\n",
          '    local nameTfd = g_cocoGUI_creator:createMMLabel("", 30, ccp(0, -6), cc.size(0, 0), '
          "kCCTextAlignmentCenter,true); -- LOA private server (W-57)\n"),
    Patch(UI + "arenaTypeSelect/ArenaTypeRenderNew.lua",
          '    local InfoTfd = g_cocoGUI_creator:createMMLabel("", 30, ccp(0, -55), cc.size(0, 0), '
          "kCCTextAlignmentCenter,true)\n",
          '    local InfoTfd = g_cocoGUI_creator:createMMLabel("", 30, ccp(0, -49), cc.size(0, 0), '
          "kCCTextAlignmentCenter,true) -- LOA private server (W-57)\n"),
    # W-58. Divine Ruins (T-100): x07002 "Progress" is centred on x -400 of
    #       the progress bar and ran onto the bar (from about -360). It ends
    #       at -362 and is at most 110 wide, inside the panel.
    Patch(UI + "NpcTowerUI.lua",
          "  progressLabel:setPosition(ccp(-400,15))\n",
          "  progressLabel:setPosition(ccp(-400,15))\n"
          f"  if not progressLabel:getString():find({_CJK}) then -- LOA private server (W-58)\n"
          "    progressLabel:setAnchorPoint(ccp(1, 0.5)); progressLabel:setPositionX(-362)\n"
          "  end\n"
          "  LOA_capWidth(progressLabel, 110)\n"),
    # W-59. VIP Weekly countdown (T-101): the time is a Label in the default
    #       320 x 56 area from about x -125, so "6 Days 12 Hour 48 min 59
    #       sec" ran past the panel's right edge. English gets a 175 x 56
    #       area (two lines), which patch 12 refits on every tick.
    Patch(UI + "VIPGiftUI.lua",
          "    parent:addChild(self.cdTime)\n",
          "    parent:addChild(self.cdTime)\n"
          f'    if not g_lan:getTxt("x09002"):find({_CJK}) then '
          "self.cdTime:setTextAreaSize(cc.size(175, 56)) end -- LOA private server (W-59)\n"),
    # W-60. Arena battle report rows (T-111): the name and "N Days ago"
    #       start at x 412 and the share / replay buttons are centred on y
    #       80 from x about 577, so both lines ran under them. In English
    #       the buttons move down to the date line (y 45), the name gets
    #       the row's width (at most 300) and the date at most 160.
    Patch(UI + "arena/battleReport/BattleReportRender.lua",
          "        self.shereBtn:setPositionX(self.shereBtn:getPositionX() + offsetX);\n",
          "        self.shereBtn:setPositionX(self.shereBtn:getPositionX() + offsetX);\n"
          f'        if not g_lan:getTxt("c00165"):find({_CJK}) then -- LOA private server (W-60)\n'
          "            self.lookBtn:setPositionY(45); self.shereBtn:setPositionY(45)\n"
          "            if self.nameTfd then LOA_capWidth(self.nameTfd, 300) end\n"
          "            if self.timeTfd then LOA_capWidth(self.timeTfd, 160) end\n"
          "        end\n"),
    # W-61. The draw half of W-17 (T-189): each pack description, fitted to
    #       128 high, is drawn in the 150-high box.
    *[Patch(CARD_MASTER, f"\tself:addChild({v})\n",
            f"\tself:addChild({v})\n"
            f"\t{v}:setDimensions(cc.size(200,150)) -- LOA private server (W-61)\n")
      for v in ("coinGetCardLabel", "gemGetCardLabel")],
    # W-62. Guild lobby flipped member row (T-128): the captions "Dungeon
    #       Clears", "Angel Trial", "Arena" are centred 130 apart at 26 and
    #       ran into each other. Each is at most 124.
    _cap(UI + "sociaty/sociatyMain/SociatyMainVigourBarBox.lua",
         "\tlocal txtName = g_cocoGUI_creator:createMMLabel(self.name,26,ccp(0,20))\n",
         "txtName", "124", "W-62", indent="\t"),
    # W-63. Guild lobby review panel (T-129): f00183 "Auto Approve" is
    #       centred on x 170 and its checkbox at 90 sat under its start. In
    #       English it starts at 112, right of the checkbox, at most 140
    #       wide (to the panel's edge).
    Patch(UI + "sociaty/SociatyMain.lua",
          "  self.btnPanel:addChild(self.examineTxt1);\n",
          "  self.btnPanel:addChild(self.examineTxt1);\n"
          f"  if not self.examineTxt1:getString():find({_CJK}) then -- LOA private server (W-63)\n"
          "    self.examineTxt1:setAnchorPoint(ccp(0, 0.5)); self.examineTxt1:setPositionX(112)\n"
          "  end\n"
          "  LOA_capWidth(self.examineTxt1, 140)\n"),
    # W-64. Daily Guild Activity Rewards title (T-131): a 600-wide box with
    #       no height at 36 wrapped "... Rewards" onto a second line above
    #       the panel. One line high: patch 12 shrinks it onto one line.
    Patch(UI + "sociaty/sociatyMain/SociatyMainAwardPanel.lua",
          '\tlocal awardTxt=g_cocoGUI_creator:createMMLabel(g_lan:getTxt("f00190"), 36, ccp(605,595), '
          "cc.size(600,0), kCCTextAlignmentCenter)\n",
          '\tlocal awardTxt=g_cocoGUI_creator:createMMLabel(g_lan:getTxt("f00190"), 36, ccp(605,595), '
          "cc.size(600,44), kCCTextAlignmentCenter) -- LOA private server (W-64)\n"),
    # W-65. Guild Vault chapter cards (T-132): the lock line ("Clear\n<chapter>
    #       to unlock", "Not Today's Guild Target") has no width and ran
    #       into the next card. A 250 x 80 box on the 270-wide card: patch
    #       12 wraps and shrinks it there.
    Patch(UI + "guildGve/selectedui/GuildChapterSelBox.lua",
          "\t\tself.statusLabel = g_cocoGUI_creator:createMMLabel(temStr, 26, ccp(140,60), nil, \n",
          "\t\tself.statusLabel = g_cocoGUI_creator:createMMLabel(temStr, 26, ccp(140,60), "
          "cc.size(250, 80), -- LOA private server (W-65)\n"),
    # W-66. Guild Vault stage cards (T-135): the enemy name is centred on
    #       x 205 of the 270-wide card at 26 and ran under the difficulty
    #       badge (to about 135) and past the card's right edge. Centred on
    #       220 and at most 150.
    Patch(UI + "guildGve/GVELevelSelectItem.lua",
          "    g_cocoGUI_creator:add_txt(26, stageInfo.name, centerX+40, size.height-50 , self,\n"
          "        cc.size(0,0),kCCTextAlignmentCenter)\n",
          "    LOA_capWidth(g_cocoGUI_creator:add_txt(26, stageInfo.name, centerX+55, size.height-50 , self,\n"
          "        cc.size(0,0),kCCTextAlignmentCenter), 150) -- LOA private server (W-66)\n"),
    # W-67. Mercenary Camp slot note (T-141): p00101 .. p00102 fills a 520 x
    #       100 box and its fourth line was cut at the foot ("other
    #       players"), patch 12's measure being short of the drawn lines
    #       (see W-61). Fitted to 84 high, drawn in 110.
    Patch(UI + "sociaty/sociatycamp/SociatyCampSelfRender.lua",
          '\tself.acceleinfoTxt = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("p00101") .. '
          'g_lan:getTxt("p00102"), 24,ccp(475,95),CCSizeMake(520,100),kCCTextAlignmentLeft)\n',
          '\tself.acceleinfoTxt = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("p00101") .. '
          'g_lan:getTxt("p00102"), 24,ccp(475,95),CCSizeMake(520,84),kCCTextAlignmentLeft)\n'
          "\tself.acceleinfoTxt:setDimensions(CCSizeMake(520,110)) -- LOA private server (W-67)\n"),
    # W-68. Guild Mercenaries cards (T-143): "<hero> <owner rank>" starts
    #       where it would be centred on the card, with no width, so long
    #       lines started left of the card and ran into the next one. A line
    #       wider than the card less 16 is scaled to that and starts 8 in.
    Patch(UI + "sociaty/sociatycamp/SociatyCampHeroRender.lua",
          "\theroName:setPosition(ccp(bg:getContentSize().width/2 - heroName:getContentSize().width/2,"
          "bg:getContentSize().height-heroName:getContentSize().height-12))\n",
          "\theroName:setPosition(ccp(bg:getContentSize().width/2 - heroName:getContentSize().width/2,"
          "bg:getContentSize().height-heroName:getContentSize().height-12))\n"
          "\tlocal loaRoom = bg:getContentSize().width - 16 -- LOA private server (W-68)\n"
          "\tif heroName:getContentSize().width > loaRoom and loaRoom > 0 then\n"
          "\t\theroName:setScale(loaRoom / heroName:getContentSize().width); heroName:setPositionX(8)\n"
          "\tend\n"),
    # W-69. Leaderboard rows, Divine Ruins tab (T-161): the score column
    #       ("Chapter 1 - 2") is centred on x 575 and the rank-change
    #       arrow starts at about 642. At most 128.
    _cap(UI + "top/TopRightRow.lua", "\trowField4:setPosition(ccp(575,bgSize.height/2));--\n",
         "rowField4", "128", "W-69", indent="\t"),
    # W-70. Card Master side tabs (T-186): the titles are Label widgets in
    #       30 x 150 boxes. G-1 turns them sideways, but on the Label path
    #       the engine still broke them inside words in run 38b ("Re ward
    #       Ex change", "Sum mon"), while G-1's label path laid out the
    #       vault shop's tabs in whole words (T-061). English titles are
    #       built as that label (createMMLabel, the same box, stroke and
    #       anchor) and added as a node; Chinese keeps the stock Label.
    #       Run 39 (W2-1) showed the same split: the cause is the English
    #       strings, which carry the stock glyph-per-line breaks inside the
    #       words (x15001 "Re\nward\nEx\nchange", x15002 "Sum\nmon", x15003
    #       "My\nCa\nrd\ns"); G-1 turns every break into a space. A break
    #       between a letter and a lower-case letter is a break inside a word
    #       and is dropped ("Reward\nExchange", "Summon", "My\nCards"), so
    #       the tab breaks only between words, whatever the text package
    #       does with these keys.
    Patch(UI + "CardUI.lua",
          "    \tlocal text=g_cocoGUI_creator:createLabel(g_lan:getTxt(tempTabTxtAry[k]),20,"
          "ccp(-35,k==2 and -47 or -22),cc.size(30,150))\n",
          "    \tlocal loaTab = g_lan:getTxt(tempTabTxtAry[k]) -- LOA private server (W-70)\n"
          f"    \tlocal loaNode = not loaTab:find({_CJK})\n"
          '    \tif loaNode then loaTab = (loaTab:gsub("(%a)\\n(%l)", "%1%2")) end\n'
          "    \tlocal text\n"
          "    \tif loaNode then\n"
          "    \t\ttext=g_cocoGUI_creator:createMMLabel(loaTab,20,ccp(-35,k==2 and -47 or -22),"
          "cc.size(30,150),kCCTextAlignmentCenter,true)\n"
          "    \telse\n"
          "    \t\ttext=g_cocoGUI_creator:createLabel(loaTab,20,ccp(-35,k==2 and -47 or -22),"
          "cc.size(30,150))\n"
          "    \tend\n"),
    Patch(UI + "CardUI.lua",
          "    \ttempTab:addChild(text)\n",
          "    \tif loaNode then tempTab:addNode(text) else tempTab:addChild(text) end "
          "-- LOA private server (W-70)\n"),
    # W-71. Card Master exchange list (T-187): each row's name is a 140-wide
    #       box with no height, so "Exchange Divine Soul Summon Ticket"
    #       wrapped to five lines and ran into the next 128-high row. 108
    #       high and centred: patch 12 shrinks it to fit. Run 39 (W2-2):
    #       "Exchange Rune Crystal (M)" took four lines about 28 apart (112
    #       drawn) and lost "(M)" at the box's foot; patch 12 measures lines
    #       short of what the engine draws (see W-61). The text is fitted to
    #       150 x 92 (the room between the icon's right edge and the list's
    #       clip, about x 230-380 of the frame) and drawn in 150 x 120,
    #       centred, inside the 128-high row.
    Patch(UI + "card/CardExchangePanel.lua",
          "    local label=g_cocoGUI_creator:createMMLabel(text,24,nil,cc.size(140,0),kCCTextAlignmentCenter)\n",
          "    local label=g_cocoGUI_creator:createMMLabel(text,24,nil,cc.size(150,92),"
          "kCCTextAlignmentCenter) -- LOA private server (W-71)\n"
          "    label:setVerticalAlignment(kCCVerticalTextAlignmentCenter)\n"
          "    label:setDimensions(cc.size(150,120))\n"),
    # W-72. Angel Card Flip rules (T-197): h20054 is wrapped at 22 into the
    #       150-wide scroll column, two or three words a line. English uses
    #       18; the column still scrolls.
    Patch(UI + "HeroFlopUI.lua",
          '    local label = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h20054"), 22, nil,cc.size(150, 0))\n',
          '    local label = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("h20054"), '
          f'(g_lan:getTxt("h20054"):find({_CJK}) and 22 or 18), nil,cc.size(150, 0)) '
          "-- LOA private server (W-72)\n"),
    # W-73. Battle speech bubbles (T-242): a bubble hangs over its speaker's
    #       head, so a speaker at the screen's edge (the Demon Lord entering
    #       on the right in 1-1) pushed it off screen. After it is shown it
    #       is moved, in the speaker's space, so its box (centred on its
    #       origin) stays 8 inside the screen.
    Patch("scripts/app/game/view/scenes/battleScene/element/BattleRole.lua",
          "    return self.chatBubble:show(self,message,scale*30,heady,-scale,function()\n"
          "            self.chatBubble=nil;\n"
          "        end,delay,color,style)\n",
          "    local loaBubble = self.chatBubble -- LOA private server (W-73)\n"
          "    local loaDelay = self.chatBubble:show(self,message,scale*30,heady,-scale,function()\n"
          "            self.chatBubble=nil;\n"
          "        end,delay,color,style)\n"
          "    pcall(function()\n"
          "        if not (loaBubble and loaBubble.bg) then return end\n"
          "        local x, y = loaBubble:getPositionX(), loaBubble:getPositionY()\n"
          "        local p0 = self:convertToWorldSpace(ccp(x, y))\n"
          "        local dx = self:convertToWorldSpace(ccp(x + 1, y)).x - p0.x\n"
          "        if dx == 0 then return end\n"
          "        local half = loaBubble.bg:getContentSize().width * math.abs(dx) * 0.5\n"
          "        local sw = CCDirector:sharedDirector():getWinSize().width\n"
          "        local shift = 0\n"
          "        if p0.x + half > sw - 8 then shift = sw - 8 - half - p0.x\n"
          "        elseif p0.x - half < 8 then shift = 8 + half - p0.x end\n"
          "        if shift ~= 0 then loaBubble:setPositionX(x + shift / dx) end\n"
          "    end)\n"
          "    return loaDelay\n"),
    # W-74. Ancient Arena best-rank popup (run 38b N-11): it showed d00097
    #       "Rewards will be sent by mail", but the Ancient Arena pays the
    #       coins at once (toparena_money 460 -> 840, no mail). d00097 stays
    #       as it is for the plain Arena, which does mail its reward; this
    #       popup says what happened instead. Chinese keeps the stock key.
    Patch(UI + "highArena/TopArenaNewBestRankPanel.lua",
          '    infoStc:setString(g_lan:getTxt("d00097"));--奖励将通过邮件发放\n',
          f'    infoStc:setString(g_lan:getTxt("d00097"):find({_CJK}) and g_lan:getTxt("d00097") '
          'or "Coins added to your account"); -- LOA private server (W-74)\n'),
    # W-75. Tutorial hint (T-237): a tap outside the guide's target floats
    #       c00247 "Please tap as the guide shows" at the screen's centre,
    #       where the guide speaker's name plate often is ("Princess" drawn
    #       through it in t3-10 and b1-12). Only this call moves: when a
    #       talk panel is shown, the hint goes 60 below its name plate (the
    #       plate sits at (-75, -130) of the panel, the portrait above it),
    #       or, if that is under y 60, 280 above the plate (over the
    #       portrait's top), at most 60 below the screen's top. Without a
    #       talk panel, or on any error, floatMsg keeps its stock place.
    #       The shared floatMsg is unchanged.
    Patch("scripts/app/game/manager/NewGuideManager.lua",
          '\t\tg_alertManager:floatMsg(g_lan:getTxt("c00247"));\n',
          "\t\tlocal loaPos = nil -- LOA private server (W-75)\n"
          "\t\tpcall(function()\n"
          "\t\t\tif self.talkPanel == nil then return end\n"
          "\t\t\tlocal plate = self.talkPanel:convertToWorldSpace(ccp(-75, -130))\n"
          "\t\t\tlocal size = CCDirector:sharedDirector():getWinSize()\n"
          "\t\t\tlocal y = plate.y - 60\n"
          "\t\t\tif y < 60 then y = math.min(plate.y + 280, size.height - 60) end\n"
          "\t\t\tloaPos = ccp(size.width * 0.5, y)\n"
          "\t\tend)\n"
          '\t\tg_alertManager:floatMsg(g_lan:getTxt("c00247"), nil, loaPos);\n'),
    # W-76. Peak sign-up screen (run 39 N39-05): the stage time ("Group
    #       Stage starts at 14:30", about 390 wide) is centred 180 right of
    #       the Register button's centre, so it started about 2 right of
    #       the button's centre and covered "Registered" (frame `peak`:
    #       button 573-717, text from 643). It now starts 85 right of the
    #       centre (13 clear of the 144-wide button) and is at most the half
    #       panel less 100 wide (to about x 1150, inside the 1040-wide
    #       panel), left-aligned.
    Patch(UI + "crossServerPVP/panelMineDefence/CSPVPMineDefence.lua",
          "    self.timeLabel:setColor(g_colorManager.C3_GREEN)\n    self:addChild(self.timeLabel)\n",
          "    self.timeLabel:setColor(g_colorManager.C3_GREEN)\n    self:addChild(self.timeLabel)\n"
          "    self.timeLabel:setAnchorPoint(ccp(0, 0.5)) -- LOA private server (W-76)\n"
          "    self.timeLabel:setPositionX(self.panelSize.width/2 + 85)\n"
          "    LOA_capWidth(self.timeLabel, self.panelSize.width/2 - 100)\n"),
    # W-77. Launch Carnival countdown (run 39 N39-15): the time is wrapped
    #       in a 400-wide box (patch 12 wraps at 344), so "6 Days 17 hr 52
    #       min 51 sec" (about 382 wide at 26, frame `carnival`) left "sec"
    #       alone on a second line. One line high: patch 12 shrinks it onto
    #       one line (about 23) on every tick.
    Patch(UI + "sevenActivity/SevenActivityTopNode.lua",
          '  \tself.timeLabel = g_cocoGUI_creator:createMMLabel("", 26, ccp(835,550), cc.size(400,0), '
          "kCCTextAlignmentLeft)\n",
          '  \tself.timeLabel = g_cocoGUI_creator:createMMLabel("", 26, ccp(835,550), cc.size(400,34), '
          "kCCTextAlignmentLeft) -- LOA private server (W-77)\n"),
    # W-78. Guild Vault Chapter Chest (run 40 N40-01, frame `g-vchest`):
    #       the countdown ends at centerX - 75 with x10011 "until reset"
    #       after it, and the chest status (x10014 "Claimable after
    #       clearing", 22) is centred on centerX + 110; in English the
    #       title ran to x 685 of the frame and the status started at 605.
    #       The countdown now ends where "until reset" plus a 16 gap still
    #       ends before the widest status starts: centerX + 110 - (status
    #       width / 2) - 16 - (title width), measured the way patches 12 and
    #       51 measure (about centerX - 181, so the line reads 347-584 and
    #       the status 600-900). Chinese keeps centerX - 75.
    Patch(UI + "GVEChapterAwardUI.lua",
          '    self.cdLabel=g_cocoGUI_creator:add_txt(24, "00:00:00", centerX-75, centerY+205, \n',
          '    local loaCdX = centerX-75 -- LOA private server (W-78)\n'
          '    local loaT, loaS = g_lan:getTxt("x10011"), g_lan:getTxt("x10014")\n'
          f"    if not loaT:find({_CJK}) then\n"
          "        loaCdX = math.min(loaCdX, centerX + 110 - ("
          + _W.format(s="loaS", n=22) + ") / 2 - 16 - (" + _W.format(s="loaT", n=24) + "))\n"
          "    end\n"
          '    self.cdLabel=g_cocoGUI_creator:add_txt(24, "00:00:00", loaCdX, centerY+205, \n'),
    # W-79. Peak finals / group stage function buttons (run 40 N40-09,
    #       frame `peak-recap`): the captions are one line at 28 under
    #       buttons 155 apart, so "Chest Preview" (773-1000 of the frame)
    #       nearly met "Shop" (1015-1085). A caption wider than 146 wraps
    #       on spaces in a 146-wide box hanging from 36 under the button
    #       (fitted to 70 high, drawn in 84), its first line where the
    #       one-line captions sit; the others are unchanged.
    *[Patch(UI + f"crossServerPVP/{d}.lua",
            "\t\ttempLabel:setPosition(ccp(pos.x,pos.y - 55))\n",
            "\t\ttempLabel:setPosition(ccp(pos.x,pos.y - 55))\n"
            f"\t\tif not showName:find({_CJK}) and tempLabel:getContentSize().width > 146 then "
            "-- LOA private server (W-79)\n"
            "\t\t\ttempLabel:setDimensions(CCSize(146, 70))\n"
            "\t\t\ttempLabel:setHorizontalAlignment(kCCTextAlignmentCenter)\n"
            "\t\t\ttempLabel:setString(showName)\n"
            "\t\t\ttempLabel:setDimensions(CCSize(146, 84))\n"
            "\t\t\ttempLabel:setAnchorPoint(ccp(0.5, 1)); tempLabel:setPositionY(pos.y - 36)\n"
            "\t\tend\n")
      for d in ("panelFinals/CSPVPFinals", "panelFalfMatch/CSPVPFalfMatch")],
)
