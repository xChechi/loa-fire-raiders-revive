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
)
