"""Assemble client/android/app/src/main/assets from .stock, patching the Lua.

Run from the repo root:  py -3.14 -m client.build_assets
(the -m form is required: it puts the repo root on sys.path so
`from server.settings import load` resolves.)
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from client.patch_type import Patch
from client.patches import EXTRA_PATCHES
from server.settings import load as load_settings

SCENE = "scripts/app/game/view/scenes/GameLoginScene.lua"
SDK = "scripts/sdk/LuaSuperSDKManager.lua"
BATTLE_FACTORY = "scripts/app/game/view/scenes/battleScene/type/BattleFactoryBase.lua"


class PatchNotFound(RuntimeError):
    def __init__(self, relpath: str, old: str, count: int) -> None:
        super().__init__(
            f"{relpath}: expected exactly one occurrence of {old[:70]!r}, found {count}"
        )
        self.relpath = relpath
        self.old = old
        self.count = count


_HOME_SERVER_LIST = (
    "    self:showServerList({\n"
    "        {\n"
    '            server        = "s1",\n'
    '            name          = "Home",\n'
    "            status        = 1,\n"
    '            server_id     = "1",\n'
    "            socket_port   = __LOA_SERVER_PORT__,\n"
    '            socket_domain = "__LOA_SERVER_IP__"\n'
    "        }\n"
    "    });\n"
)

# The two halves of the stock tail of BattleFactoryBase:getAttackers: the end
# of the loop that builds one unit per entry of the local line-up, and the
# line that publishes the finished team.
_ATTACKER_LOOP_END = (
    '            attackers.units[roleData:getIntValue(BattleDefine.place)]=roleData;\n'
    '            self.fullAttackers.units[roleData:getIntValue(BattleDefine.place)]=roleData;\n'
    '        end\n'
)

_ATTACKER_TEAM_PUBLISH = (
    '        -- end\n'
    '        self.attackers=attackers;\n'
)

_SUPPORT_UNIT_BLOCK = (
    '        -- LOA private server (patch 11): a team_base unit of type 3 (npc) with\n'
    "        -- no local counterpart is the server's support hero for the newbie\n"
    '        -- fights (variables.NEW_FIGHT_HELP_HERO). Stock creates units only for\n'
    '        -- the local lineup, so it is built here, mirroring the\n'
    '        -- UNIT_SERVER_FIGHT branch of initUnitData. initUnitData itself is not\n'
    '        -- used: it would call info:refreshFightData on the raw server table.\n'
    '        if self.attackerTeamInfo and self.attackerTeamInfo.units then\n'
    '            for _,serverInfo in pairs(self.attackerTeamInfo.units) do\n'
    '                local place=toint(serverInfo.position);\n'
    '                if toint(serverInfo.type)==3 and attackers.units[place]==nil then\n'
    '                    local roleData=BattleUnit.new(self.scene.battleEngine,nil)\n'
    '                    roleData:lock();\n'
    '                    roleData:setValue(BattleDefine.serverType,3)\n'
    '                    roleData:initByServerFightHero(serverInfo,false)\n'
    '                    roleData:setValue(BattleDefine.Type,BattleDefine.FIGHT_UNIT_TYPE_HERO)\n'
    '                    roleData:setValue(BattleDefine.place,place)\n'
    '                    self:setInitialEnergy(roleData,nil)\n'
    '                    roleData:setValue(BattleDefine.side,BattleDefine.SideAttacker);\n'
    '                    roleData:unlock();\n'
    '                    attackers.units[place]=roleData;\n'
    '                    self.fullAttackers.units[place]=roleData;\n'
    '                    trace("support unit from server at place",place,serverInfo.refer)\n'
    '                end\n'
    '            end\n'
    '        end\n'
)

GUI_CREATOR = "scripts/app/game/utils/MMGUICreator.lua"
ROLE_INFO = "scripts/app/game/view/ui/roleUI/RoleUIInfoPanel.lua"
BAG_LEFT = "scripts/app/game/view/ui/bag/BagLeftPanel.lua"
LEVEL_DES = "scripts/app/game/view/ui/LevelDes.lua"
GUIDE_TALK = "scripts/app/game/manager/guide/NewGuideTalkPanel.lua"
EMAIL_ROW = "scripts/app/game/view/ui/email/EmailRenderBox.lua"

# Patch 12, English text layout. The engine draws every label with its own
# FreeType code (FTLabelManager in libgame.so), which may break a line after
# any character: right for Chinese, wrong for English ("summ|on"). For text
# without CJK this breaks lines on spaces before the text reaches the engine,
# and shrinks the font when the longest word or the lines do not fit the
# label's area (the narrow side tabs, "Angel Obtained"). Text with CJK goes
# through untouched. MMGUICreator is required by GameGlobal before any UI is
# built, so the overrides are in place for every label.
ENGLISH_TEXT_HOOK = r'''-- LOA private server (patch 12): English text layout, see client/build_assets.py.
do
    local CJK = "[\227-\233]"
    local MIN_SIZE = 12
    -- enableStrokeEx draws a 2 px outline round every glyph, which a bare
    -- measuring label does not have.
    local STROKE_PAD = LOA_TEXT_STROKE_PAD or 2
    local rawCreate = CCLabelTTF.create
    local widthCache, heightCache, blockCache = {}, {}, {}

    local function probe(s, font, size)
        return rawCreate(CCLabelTTF, s, font, size):getContentSize()
    end
    local function width(s, font, size)
        if s == "" then return 0 end
        local key = font .. "\1" .. size .. "\1" .. s
        local w = widthCache[key]
        if w == nil then w = probe(s, font, size).width + STROKE_PAD * #s; widthCache[key] = w end
        return w
    end
    local function lineHeight(font, size)
        local key = font .. "\1" .. size
        local h = heightCache[key]
        if h == nil then h = probe("Ag", font, size).height; heightCache[key] = h end
        return h
    end
    -- n lines as the engine spaces them, which is wider than n x one line
    -- (T-141: the mercenary note's fourth line fell off its 100-high box),
    -- plus the outline above the first line and below the last.
    local function blockHeight(font, size, n)
        local key = font .. "\1" .. size .. "\1" .. n
        local h = blockCache[key]
        if h == nil then
            h = probe(("Ag\n"):rep(n - 1) .. "Ag", font, size).height + 2 * STROKE_PAD
            blockCache[key] = h
        end
        return h
    end

    local function wrap(text, font, size, maxw)
        local out, n = {}, 0
        local space = width("a a", font, size) - width("aa", font, size)
        for line in (text .. "\n"):gmatch("(.-)\n") do
            local indent = line:match("^ *")
            local cur, curw = nil, 0
            for word in line:gmatch("%S+") do
                local ww = width(word, font, size)
                if cur == nil then
                    cur, curw = indent .. word, width(indent, font, size) + ww
                elseif curw + space + ww <= maxw then
                    cur, curw = cur .. " " .. word, curw + space + ww
                else
                    n = n + 1; out[n] = cur
                    cur, curw = word, ww
                end
            end
            n = n + 1; out[n] = cur or indent
        end
        return table.concat(out, "\n"), n
    end

    -- (text, size) that fit maxw x maxh, or nil to leave the text alone.
    local function fit(text, font, size, maxw, maxh)
        if type(text) ~= "string" or text == "" or text:find(CJK) or not maxw or maxw <= 0 then
            return nil
        end
        text = text:gsub("\\n", "\n")
        font = (font and font ~= "") and font or DEFAULT_TEXT_FONT
        size = math.floor(tonumber(size) or DEFAULT_TEXT_SIZE or 20)
        -- The engine's own line breaking kicks in a little before our
        -- measurement says the line is full (stroke, kerning): on the AVD a
        -- line measured at 95% was broken again inside "her|oes".
        local limit = maxw * 0.86
        local s = size
        -- A box only one line tall: shrink the whole text onto one line.
        if maxh and maxh > 0 and maxh < 1.8 * lineHeight(font, s) and not text:find("\n") then
            local w = width(text, font, s)
            if w > limit then s = math.max(MIN_SIZE, math.floor(s * limit / w)) end
            -- Wider than the box itself at the minimum size: the engine would
            -- break the line anywhere ("a|nd", run 39 g-merit-tip), so break
            -- it on spaces here, when the box has room for a second line.
            -- Within the box (only past the 0.86 margin) the engine draws
            -- one line, as for the mail subject "Guild Vault Single-Run Score
            -- Ranking" (run 40 N40-04), so that stays one line.
            if s == MIN_SIZE and width(text, font, s) > maxw
                    and blockHeight(font, s, 2) <= maxh then
                return (wrap(text, font, s, limit)), s
            end
            return text, s
        end
        local longest = 0
        for word in text:gmatch("%S+") do
            local ww = width(word, font, s)
            if ww > longest then longest = ww end
        end
        if longest > limit then s = math.max(MIN_SIZE, math.floor(s * limit / longest)) end
        local out, lines = wrap(text, font, s, limit)
        if maxh and maxh > 0 then
            while s > MIN_SIZE and blockHeight(font, s, lines) > maxh do
                s = s - 1
                out, lines = wrap(text, font, s, limit)
            end
        end
        return out, s
    end

    local baseSize = setmetatable({}, {__mode = "k"})
    local rotated = setmetatable({}, {__mode = "k"})

    -- A tall narrow area (the side tabs, "装\n备" style) whose English word
    -- does not fit across at 4/5 of the size: lay the text along the long
    -- side and turn the label 90 degrees clockwise.
    local function turnSideways(text, font, size, w, h)
        if type(text) ~= "string" or text:find(CJK) or not w or w <= 0 or h < 2 * w then
            return false
        end
        font = (font and font ~= "") and font or DEFAULT_TEXT_FONT
        local s = math.floor((tonumber(size) or 20) * 0.8)
        for word in text:gmatch("%S+") do
            if width(word, font, s) > w * 0.95 then return true end
        end
        return false
    end

    CCLabelTTF.create = function(cls, ...)
        local n = select("#", ...)
        local a = {...}
        local base = a[3]
        local turn = false
        if n >= 4 and type(a[1]) == "string" and a[4] ~= nil then
            local w, h = a[4].width, a[4].height
            local ok, t = pcall(turnSideways, a[1], a[2], a[3], w, h)
            if ok and t then
                turn = true
                a[4] = CCSize(h, w)
                w, h = h, w
            end
            local ok2, t2, s2 = pcall(fit, a[1], a[2], a[3], w, h)
            if ok2 and t2 then a[1], a[3] = t2, s2 end
        end
        local label = rawCreate(cls, unpack(a, 1, n))
        if label and n >= 4 and base then baseSize[label] = base end
        if label and turn then
            rotated[label] = true
            label:setRotation(90)
        end
        return label
    end

    -- For a turned label the caller's anchor refers to the upright box;
    -- (ax, ay) there is (1 - ay, ax) on the turned one.
    local rawAnchor = CCLabelTTF.setAnchorPoint
    if rawAnchor then
        CCLabelTTF.setAnchorPoint = function(self, p, ...)
            if rotated[self] and p then
                return rawAnchor(self, ccp(1 - p.y, p.x))
            end
            return rawAnchor(self, p, ...)
        end
    end

    local rawSetString = CCLabelTTF.setString
    CCLabelTTF.setString = function(self, text, ...)
        if type(text) == "string" and text ~= "" then
            local ok, t, s = pcall(function()
                local d = self:getDimensions()
                if not d or d.width <= 0 then return nil end
                local base = baseSize[self] or self:getFontSize()
                baseSize[self] = base
                local t2, s2 = fit(text, self:getFontName(), base, d.width, d.height)
                if t2 == nil then return nil, base end
                return t2, s2
            end)
            if ok then
                local resized = s and s ~= self:getFontSize()
                if resized then self:setFontSize(s) end
                if t then text = t end
                -- The engine draws a new size only with a new text (T-154).
                if resized then rawSetString(self, "") end
            end
        end
        return rawSetString(self, text, ...)
    end

    if Label and Label.setText and Label.setTextAreaSize and Label.setFontSize then
        local info = setmetatable({}, {__mode = "k"})
        local rawSetText, rawSetArea, rawSetFS = Label.setText, Label.setTextAreaSize, Label.setFontSize
        local function get(self)
            local i = info[self]
            if i == nil then i = {}; info[self] = i end
            return i
        end
        local function apply(self)
            local i = get(self)
            local t, s
            if i.w and i.w > 0 then
                local ok
                ok, t, s = pcall(fit, i.text, DEFAULT_TEXT_FONT, i.size or 20, i.w, i.h)
                if not ok then t, s = nil, nil end
            end
            local size = s or i.size
            if size and size ~= i.cur then
                rawSetFS(self, size); i.cur = size
                -- A size change alone is not drawn until the text changes:
                -- the mail subject fitted to the stock 360 box kept that
                -- size in patch 25's narrower box, and the engine broke it
                -- inside a word (T-154). Blank first, so the text is new.
                if type(i.text) == "string" then rawSetText(self, "") end
            end
            return rawSetText(self, t or i.text)
        end
        Label.setText = function(self, text)
            local i = get(self)
            i.text = text
            if type(text) ~= "string" then return rawSetText(self, text) end
            return apply(self)
        end
        Label.setTextAreaSize = function(self, size)
            rawSetArea(self, size)
            local i = get(self)
            i.w, i.h = size.width, size.height
            if type(i.text) == "string" then apply(self) end
        end
        Label.setFontSize = function(self, size)
            local i = get(self)
            i.size = size
            -- As in apply: a size change alone is not drawn (run 39 story10,
            -- the guide speaker name), so the text is drawn again.
            if type(i.text) == "string" and i.w then i.cur = nil; return apply(self) end
            i.cur = size
            rawSetFS(self, size)
            if type(i.text) == "string" and i.text ~= "" then
                rawSetText(self, ""); rawSetText(self, i.text)
            end
        end
    end
end
'''

MMS_BUTTON = "scripts/app/game/framework/components/button/MMSButton.lua"

# Patch 51, button titles (S-101). A button's title is handed to the engine
# through setTitleText and drawn by its own title renderer, so patch 12 never
# measures it: h07013 "Upgrade Training Slot" is about 292 px at 24 on a 147
# px plate and ran past both ends. MMSButton (every createButton, and its
# subclass MMSBtnWithNum through class()) now measures the title the way patch
# 12 does (a bare probe label plus 2 px of stroke per glyph) and, when it is
# wider than 0.85 of the button, lowers the font size: on one line, or on two
# lines split at the space that balances them when that gives the larger size
# and both lines fit 0.65 of the button's height (the texture's height: its
# drawn plate inside the rim is about 0.63 of it on common_big1.png, 53 of 84,
# and 0.71 on btn_green.png, 47 of 66; at 0.9 "Summon / x1" and "Change /
# Avatar" sat on the rim, N-01). Below patch 12's minimum size
# 12 the title renderer is scaled down as a last resort. The size the caller
# asked for is kept, so a later setTitleFontSize, loadTextureNormal (tabs,
# changeDisplay) or setSize refits from it. Titles that fit and titles with
# CJK are set exactly as stock. quick's class() copies these methods into
# each instance's peer, which shadows the engine's methods there, so the
# engine's own are read off a plain XButton.
_BUTTON_TITLE_FIT = r'''-- LOA private server (patch 51): button titles fit the button, see client/build_assets.py.
do
    local CJK = "[\227-\233]"
    local MIN_SIZE = 12
    local STROKE_PAD = LOA_TEXT_STROKE_PAD or 2
    local engine, widthCache = {}, {}

    local function raw(name)
        local f = engine[name]
        if f == nil then f = XButton:create()[name]; engine[name] = f end
        return f
    end
    local function lineWidth(line, font, size)
        if line == "" then return 0 end
        local key = font .. "\1" .. size .. "\1" .. line
        local w = widthCache[key]
        if w == nil then
            w = CCLabelTTF:create(line, font, size):getContentSize().width + STROKE_PAD * #line
            widthCache[key] = w
        end
        return w
    end
    local function widest(lines, font, size)
        local w = 0
        for _, line in ipairs(lines) do w = math.max(w, lineWidth(line, font, size)) end
        return w
    end
    -- The largest size up to base at which every line fits limit, MIN_SIZE at worst.
    local function shrink(lines, font, base, limit)
        local w = widest(lines, font, base)
        if w <= limit then return base end
        local s = math.max(MIN_SIZE, math.floor(base * limit / w))
        while s > MIN_SIZE and widest(lines, font, s) > limit do s = s - 1 end
        return s
    end
    -- (text, size, scale) for a w x h button.
    local function fit(text, font, base, w, h)
        local limit = w * 0.85
        local lines = {}
        for line in (text .. "\n"):gmatch("(.-)\n") do lines[#lines + 1] = line end
        local s = shrink(lines, font, base, limit)
        if s == base then return text, base, 1 end
        if #lines == 1 and h and h > 0 then
            local best
            for i in text:gmatch("() ") do
                local a, b = text:sub(1, i - 1), text:sub(i + 1)
                if a:find("%S") and b:find("%S") then
                    local m = widest({a, b}, font, base)
                    if best == nil or m < best[1] then best = {m, a, b} end
                end
            end
            if best then
                local two = {best[2], best[3]}
                local s2 = shrink(two, font, base, limit)
                local function tall(sz)
                    return CCLabelTTF:create("Ag\nAg", font, sz):getContentSize().height > 0.65 * h
                end
                while s2 > MIN_SIZE and tall(s2) do s2 = s2 - 1 end
                if s2 > s and not tall(s2) then return best[2] .. "\n" .. best[3], s2, 1 end
            end
        end
        local drawn = widest(lines, font, s)
        return text, s, drawn > limit and limit / drawn or 1
    end

    local function apply(self)
        local text, base = self._loaTitle, self._loaTitleSize
        local t, s, scale = text, base, 1
        if type(text) == "string" and text ~= "" and not text:find(CJK) then
            local ok, t2, s2, k2 = pcall(function()
                local r = self:getTitleRenderer()
                if base == nil then base = r:getFontSize(); self._loaTitleSize = base end
                local size = self:getContentSize()
                if not size or size.width <= 0 then return nil end
                return fit(text, r:getFontName() or DEFAULT_TEXT_FONT, base, size.width, size.height)
            end)
            if ok and t2 then t, s, scale = t2, s2, k2 end
        end
        if s ~= nil then raw("setTitleFontSize")(self, s) end
        if text ~= nil then raw("setTitleText")(self, t) end
        if scale ~= 1 or self._loaTitleScaled then
            pcall(function() self:getTitleRenderer():setScale(scale) end)
            self._loaTitleScaled = scale ~= 1
        end
    end

    function MMSButton:setTitleText(text)
        self._loaTitle = text
        return apply(self)
    end
    function MMSButton:setTitleFontSize(size)
        self._loaTitleSize = size
        return apply(self)
    end
    function MMSButton:loadTextureNormal(...)
        raw("loadTextureNormal")(self, ...)
        if self._loaTitle ~= nil then apply(self) end
    end
    function MMSButton:setSize(...)
        raw("setSize")(self, ...)
        if self._loaTitle ~= nil then apply(self) end
    end
end

'''

PATCHES: tuple[Patch, ...] = (
    # 1. main.lua: development mode, so the client skips the version string
    #    match and the DB MD5 check in LoginSocketData:checkServerVersion.
    Patch("scripts/main.lua",
          "        CONFIG_DEVELOP = 0;\n",
          "        CONFIG_DEVELOP = 1;\n"),
    # 2. main.lua: UpgradeScene:onEnterScene returns straight to the game.
    Patch("scripts/main.lua",
          "        CONFIG_UPGRADE_PROCESS = 1;\n",
          "        CONFIG_UPGRADE_PROCESS = 0;\n"),
    # 3. MyApp:getGmActivity: do not wait on the dead patch CDN for the
    #    festival id; open the login scene on the next scheduler tick so the
    #    rest of initGame (initSocket) still runs first.
    Patch("scripts/app/MyApp.lua",
          "    callHttpRequestGet(url,function(event)\n",
          "    g_roleData.festivalId = 0;\n"
          "    scheduler.performWithDelayGlobal(function() self:initLogin(); end, 0.1);\n"
          "    do return end\n"
          "    callHttpRequestGet(url,function(event)\n"),
    # 4. GameLoginScene:showLogin: one static server, no recommend/serverList HTTP.
    Patch(SCENE,
          "    self:getRecommendServerIds();\n",
          _HOME_SERVER_LIST),
    # 5. GameLoginScene:showServerList: skip the login-notice HTTP.
    Patch(SCENE,
          "            self:checkNotice();\n",
          "            self:startLogin();\n"),
    # 6. GameLoginScene: privacy checkbox starts ticked. The two-line anchor is
    #    needed because the one-line form also appears in the toggle handler.
    Patch(SCENE,
          "    self.privacyCheckBtnSelected = false\n"
          '    self.privacyCheckBtn = g_cocoGUI_creator:createButton(g_load_ui.."btn/ui_checkBox_bg.png")\n',
          "    self.privacyCheckBtnSelected = true\n"
          '    self.privacyCheckBtn = g_cocoGUI_creator:createButton(g_load_ui.."btn/ui_checkBox_bg1.png")\n'),
    # 7. LuaSuperSDKManager:checkVersion: fire the event upgrade.lua waits for.
    Patch(SDK,
          '\t\tluaj.callStaticMethod(self.javaSDKClass, "checkVersion", {}, "()V");\n',
          '\t\tuf_eventManager:dispatchEvent("comSdk_checkVersionCallback_event",nil,true,self, {""} )\n'),
    # 8. LuaSuperSDKManager:showLogin: local account instead of the channel SDK.
    Patch(SDK,
          '\t\tluaj.callStaticMethod(self.javaSDKClass, "login", {}, "()V");\n',
          '\t\tuf_eventManager:dispatchEvent("comSdk_loginCallback_event",nil,false,self,'
          ' {{userinfo = {uid = "__LOA_USERNAME__"}, accessToken = "local"}} )\n'),
    # 9. upgrade:init: on Android nothing in the stock Lua ever calls
    #    checkVersion. The channel SDK's Java side fires the init / version
    #    callbacks through the handler lua_setCallBack registers, and our stub
    #    never calls back, so the boot stops right after lua_setCallBack. Kick
    #    checkVersion here, i.e. after the comSdk_checkVersionCallback_event
    #    listener three lines above exists, and patch 7 turns it into that
    #    event, which replaces the scene with UpgradeScene.
    Patch("scripts/upgrade/upgrade.lua",
          "\tg_sdkManager:onInitLogin();\n",
          "\tg_sdkManager:onInitLogin();\n"
          "\tg_sdkManager:checkVersion();\n"),
    # 10. MyApp:updateDB copies the split .db files into files/upgrade/ and
    #     never checks the io.open handle. That directory is created by
    #     MMUpdater:setVersion inside the hot-update path, which patch 2 skips,
    #     so the copy died with "attempt to index local 'pfp' (a nil value)".
    #     SqlManager:openDB reads the same directory, so make it, don't move
    #     the files elsewhere.
    Patch("scripts/app/MyApp.lua",
          "        local dbList = g_SqlManager.dbList;\n",
          "        local dbList = g_SqlManager.dbList;\n"
          '        lfs.mkdir(wrireUrl .. "/upgrade");\n'),
    # 11. BattleFactoryBase:getAttackers creates a unit for each entry of the
    #     local line-up (self.data.attacker) and nothing else, and initUnitData
    #     only refreshes such a unit from the matching team_base entry. The
    #     support hero of the newbie fights (variables.NEW_FIGHT_HELP_HERO) is a
    #     server-side unit with no local counterpart, so without this block it
    #     never reaches the field. BattleUnit and BattleDefine are already
    #     required at the top of the file (lines 14 and 20) and getAttackers
    #     itself uses both.
    Patch(BATTLE_FACTORY,
          _ATTACKER_LOOP_END + _ATTACKER_TEAM_PUBLISH,
          _ATTACKER_LOOP_END + _SUPPORT_UNIT_BLOCK + _ATTACKER_TEAM_PUBLISH),
    # 12. English text layout: wrap on spaces, shrink to fit (ENGLISH_TEXT_HOOK).
    Patch(GUI_CREATOR,
          'local MMGUICreator = class("MMGUICreator");\n',
          ENGLISH_TEXT_HOOK + 'local MMGUICreator = class("MMGUICreator");\n'),
    # 13. RoleUIInfoPanel: the level, EXP and rebirth values sit at fixed x
    #     (420 / 475) that fit the Chinese labels; English labels are wider
    #     ("Rebirth L0Spin"), so each value starts after its label, never left
    #     of where it was. descLabel[1..4] are the rebirth requirement, rebirth
    #     level, EXP and level labels, at y 360, 400, 440, 480.
    *[Patch(ROLE_INFO, f"createMMLabel({txt}, {size}, ccp({x}, {y}), nil, nil, true)",
            f"createMMLabel({txt}, {size}, ccp(math.max({x}, 364 + "
            f"self.descLabel[{i}]:getContentSize().width), {y}), nil, nil, true)")
      for txt, size, x, y, i in (('"0"', 22, 420, 480, 4), ('"0"', 20, 420, 440, 3))],
    *[Patch(ROLE_INFO, f'createMMLabel(" ", 22, ccp({x},{y}), nil, nil, true)',
            f'createMMLabel(" ", 22, ccp(math.max({x}, 364 + '
            f'self.descLabel[{i}]:getContentSize().width),{y}), nil, nil, true)')
      for x, y, i in ((475, 400, 2), (475, 360, 1))],
    # 14. BagLeftPanel: "Owned" is centred on x 180 and the count starts at a
    #     fixed 213; anchor the label's right edge at 206, where the centred
    #     Chinese 拥有 ends, so a wider word grows to the left.
    Patch(BAG_LEFT,
          "    self.stc1:setColor(g_colorManager.C3_WHITE);\n",
          "    self.stc1:setColor(g_colorManager.C3_WHITE);\n"
          "    self.stc1:setAnchorPoint(ccp(1, 0.5)); self.stc1:setPositionX(206);\n"),
    # 15. LevelDes: the stage story is centred in a 500 x 300 box that reaches
    #     down behind the stamina / drops panel; three Chinese lines never got
    #     there, six English ones do. Centred on y 280 - 13 and fitted to 110
    #     high, then drawn in a 140-high box. Patch 12 measures a line at
    #     about 0.88 of the advance the engine draws, and the label clips to
    #     its box: fitted to 170 or 140, five lines at size 26 passed and
    #     Death Mine ran into the drops panel on the AVD; fitted and drawn at
    #     85 the fourth line was cut off.
    Patch(LEVEL_DES,
          "  g_cocoGUI_creator:add_txt_mm(26, self.levelInfo.description, 163 - 15, 200, "
          "self.widgetBg, cc.size(500, 300), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n",
          "  local desc = g_cocoGUI_creator:add_txt_mm(26, self.levelInfo.description, 163 - 15, 280, "
          "self.widgetBg, cc.size(500, 110), kCCTextAlignmentLeft, kCCVerticalTextAlignmentCenter)\n"
          "  desc:setDimensions(cc.size(500, 140))\n"),
    # 16. GameLoginScene: the consent line is centred on x -15 and the green
    #     "Privacy Policy" button starts at x 55, where the Chinese line ends;
    #     right-align the line to end at x 50 so a longer English one grows left.
    #     The checkbox (x -200) then sits under the start of the English
    #     line, so it moves to just left of wherever the line starts.
    #     On the AVD (24-11-2026) the drawn line still ran about one glyph
    #     past x 50 into "Privacy Policy"; it ends at x 30.
    Patch(SCENE,
          "    txt1:setColor(g_colorManager.C3_WHITE);\n",
          "    txt1:setColor(g_colorManager.C3_WHITE);\n"
          "    txt1:setTextHorizontalAlignment(kCCTextAlignmentRight);"
          " txt1:setAnchorPoint(ccp(1, 0.5)); txt1:setPositionX(30);\n"
          "    self.privacyCheckBtn:setPositionX(30 - txt1:getContentSize().width - 22);\n"),
    # 17. RoleUIInfoPanel:updateReBirthInfo puts the rebirth requirement
    #     ("Lv.55") back at x 475 on every refresh, which undoes patch 13 and
    #     covers "Rebirth Req:"; same rule as patch 13 there.
    Patch(ROLE_INFO,
          "self.nextReBirthLvTfd:setPosition(ccp(475,360))",
          "self.nextReBirthLvTfd:setPosition(ccp(math.max(475, 364 + "
          "self.descLabel[1]:getContentSize().width),360))"),
    # 18. MMPlayerUpgradePanel: each row's label starts at x 120 and its old
    #     value sits at a fixed x 320 (300 without a new value); "Alliance
    #     Level:" and "Max Stamina:" at size 36 run past it. Scale a label
    #     wider than 170 down so it ends by x 290. Every row's label takes
    #     the scale of the widest of the five row names (T-248: scaled one
    #     by one, "Stamina:" stayed full size between two shrunk rows),
    #     measured as patch 12 does (probe plus 2 per glyph of outline).
    Patch("scripts/app/game/framework/MMPlayerUpgradePanel.lua",
          "\tbox:addNode(txt1);\n",
          "\tbox:addNode(txt1);\n"
          '\tlocal w = 0; for _, k in ipairs({"d00273", "c00155", "c00156", "c00157", "c00158"}) do '
          "local s = g_lan:getTxt(k); w = math.max(w, CCLabelTTF:create(s, txt1:getFontName(), 36)"
          ":getContentSize().width + 2 * #s) end; "
          "if w > 170 then txt1:setScale(170 / w) end\n"),
    # 19. RoleUI side tabs: the label box is 33 x 80, which patch 12 turns
    #     sideways; "Breakthrough" does not fit 80 even at the minimum size,
    #     so the engine breaks it ("Breakthro|ugh"), and f00380 "Awakening "
    #     carries a trailing space that wraps too. 96 long (the tabs are 110
    #     apart) and trimmed. On the AVD the engine still broke "Breakthrou|gh"
    #     (the stroke makes the line wider than measured) and the left-aligned
    #     "Skills" sat at the box end, under the selected Equip tab. Once the
    #     fit has picked the size, the box is dropped: one line, never wrapped,
    #     centred on the tab by its anchor, 12 lower than the stock centre so
    #     the selected tab above does not cover its first letter.
    Patch("scripts/app/game/view/ui/RoleUI.lua",
          "createMMLabel(tempTabTxtAry[k], 24, ccp(-19, -3), CCSize(33, 80), ui.TEXT_ALIGN_LEFT, true);",
          'createMMLabel((tempTabTxtAry[k]:gsub("%s+$", "")), 24, ccp(-19, -15), '
          "CCSize(33, 96), ui.TEXT_ALIGN_LEFT, true); "
          "tabTfd1:setDimensions(CCSize(0, 0));"),
    # 20. NewGuideTalkPanel: the princess's line is fitted to a 300 x 120 box,
    #     but the engine's own wrap adds a line, and the vertically centred
    #     text then runs below the bubble. Fit to 100 high instead, centred on
    #     the same line (bottom 10 higher in both facing directions). At 100 a
    #     four-line text still put its last line on the bubble's bottom
    #     border (T-240, run 38a `tut10`): 90 high, the top kept where the
    #     stock box's was (bottom 30 higher, centre at -77).
    Patch(GUIDE_TALK,
          'createMMLabel("", 28, ccp(-50,-107), CCSizeMake(300, 120),nil,false);',
          'createMMLabel("", 28, ccp(-50,-107), CCSizeMake(300, 90),nil,false);'),
    Patch(GUIDE_TALK, "self.tf:setPosition(ccp(-50,-92));", "self.tf:setPosition(ccp(-50,-77));"),
    Patch(GUIDE_TALK, "self.tf:setPosition(ccp(-245,-92));", "self.tf:setPosition(ccp(-245,-77));"),
    # 21. RoleUIInfoPanel: the rebirth count ("0 Rebirths") starts after
    #     "Rebirth Lv:" (patch 13) and runs under the side-tab column, which
    #     begins near x 618 in the panel (measured on the AVD: one panel unit
    #     is about 1.5 px of the 2280 px screen, "Level:" at x 364 is 131 px
    #     wide); scale it down to end by x 610.
    Patch(ROLE_INFO,
          '    self.reBirthLvTfd:setString(tostring(rebirthLv) .. g_lan:getTxt("h07008"))\n',
          '    self.reBirthLvTfd:setString(tostring(rebirthLv) .. g_lan:getTxt("h07008"))\n'
          "    local room = 610 - self.reBirthLvTfd:getPositionX(); "
          "local w = self.reBirthLvTfd:getContentSize().width; "
          "self.reBirthLvTfd:setScale(w > room and room / w or 1)\n"),
    # 22. DesSweepPanel:addUnlockTxt: the five-part "Alliance Level Reached 8
    #     Lv. or VIP 1 Unlock Sweep" line starts at x -278 of btnBg and the
    #     Challenge button's left edge is at x 169 there (405 - 80 - 156);
    #     scale the line down to 430 wide so it ends before the button.
    Patch("scripts/app/game/view/ui/des/DesSweepPanel.lua",
          "  local txt_node = g_gameUI_Tools:createContentNode(txtTable)\n"
          "  txt_node:setPosition(ccp(-228 - 50, 0))\n",
          "  local txt_node, txt_w = g_gameUI_Tools:createContentNode(txtTable)\n"
          "  txt_node:setPosition(ccp(-228 - 50, 0))\n"
          "  if txt_w and txt_w > 430 then txt_node:setScale(430 / txt_w) end\n"),
    # 23. RoleListRoleRender: the hero name is centred 35 right of the centre
    #     of the 248-wide class strip, whose badge ends 38 left of it;
    #     "Earthshaker Colossus" ran over the badge. Scale a name wider than
    #     142 down, so it stays clear of the badge on the left.
    Patch("scripts/app/game/view/ui/roleListUI/RoleListRoleRender.lua",
          "    self.nameTfd:setString(tempHeroName);\n",
          "    self.nameTfd:setString(tempHeroName);\n"
          "    local w = self.nameTfd:getContentSize().width; "
          "self.nameTfd:setScale(w > 142 and 142 / w or 1)\n"),
    # 24. AngelPreviewDes: the name is right-aligned to end at x 178 and the
    #     "Locked" / "Lv.N" label on the same line is right-aligned to end at
    #     250; the English label is wider than 未召唤 and ran into the name
    #     ("Idol Angel" + "Locked"). The name box moves 24 left.
    Patch("scripts/app/game/view/ui/angel/AngelPreviewDes.lua",
          "self.angelInfo.name, 12 - 34, 60 + 30, self.bgImg",
          "self.angelInfo.name, 12 - 34 - 24, 60 + 30, self.bgImg"),
    # 25. EmailRenderBox: every text of a mailbox row is a Label centred in a
    #     fixed box (320 wide unless given), placed for the short Chinese:
    #     "Subject:" from x 100 with the subject from x 180, so the subject
    #     ran over the label ("ThemItem"), and "Remaining" / the day count /
    #     "Days" from x 540 / 610 / 640 ("Rema7niDays"). The labels drop
    #     their box so they measure their own text: the subject starts 8
    #     after "Subject:" and is fitted (patch 12) to end by x 530; the
    #     date and "Remaining N Days" end at x 705, the right end of the
    #     Chinese date, each part placed left of the one after it. A boxed
    #     Label draws its text at the top of its 56-high box, so every label
    #     here hangs from that top edge (y + 28) and the row stays in line.
    Patch(EMAIL_ROW,
          "tf_title1:setColor(g_colorManager.C3_GREEN);\n",
          "tf_title1:setColor(g_colorManager.C3_GREEN);\n"
          "    tf_title:setTextAreaSize(CCSize(0, 0)); tf_title:setAnchorPoint(ccp(0, 1)); "
          "tf_title:setPosition(ccp(100, 80 + 28))\n"
          "    local sx = 100 + tf_title:getContentSize().width + 8; "
          "tf_title1:setAnchorPoint(ccp(0, 1)); tf_title1:setPosition(ccp(sx, 80 + 28)); "
          "tf_title1:setTextAreaSize(CCSize(530 - sx, 56))\n"),
    Patch(EMAIL_ROW,
          "tf_2:setColor(g_colorManager.C3_WHITE);\n",
          "tf_2:setColor(g_colorManager.C3_WHITE);\n"
          "    tf_2:setTextAreaSize(CCSize(0, 0)); "
          "tf_2:setAnchorPoint(ccp(1, 1)); tf_2:setPosition(ccp(705, 80 + 28))\n"),
    Patch(EMAIL_ROW,
          "tf_5:setColor(g_colorManager.C3_WHITE)",
          "tf_5:setColor(g_colorManager.C3_WHITE)\n"
          "        local x = 705\n"
          "        for _, t in ipairs({tf_5, tf_4, tf_3}) do\n"
          "            t:setTextAreaSize(CCSize(0, 0)); t:setAnchorPoint(ccp(1, 1)); "
          "t:setPosition(ccp(x, 20 + 28))\n"
          "            x = x - t:getContentSize().width - (t == tf_4 and 8 or 0)\n"
          "        end"),
    Patch(EMAIL_ROW, "tf_2:setPosition(ccp(700, 20))", "tf_2:setPositionY(20 + 28)"),
    # 26. MMTools:getDateStr (the mail date, the friend chat time) wrote
    #     year-month-day unpadded ("2026-5-3"); the owner's rule is dd-mm-yyyy.
    Patch("scripts/app/game/utils/MMTools.lua",
          'timeStr = timeTab.year .. "-" .. timeTab.month .. "-"..timeTab.day;',
          'timeStr = string.format("%02d-%02d-%04d", timeTab.day, timeTab.month, '
          "timeTab.year);"),
    # 27. NormalShopRender: the item name under a 210-wide shop slot is one
    #     unbounded line; "Soul Stone (Lunar Priestess)" ran into the next
    #     slot's name. A 216 x 56 box, centred both ways: patch 12 wraps it
    #     onto two lines (size 16-20) no wider than 186 (its 0.86 of 216).
    #     The store's clip edge sits about 88 left of the first column's
    #     slot centre (it cut "ul Stone" in stock), so the widest drawn line,
    #     measured with a plain probe label plus the 2 per glyph of its
    #     stroke (as patch 12 counts it), is scaled to at most 168; a 200
    #     box instead put long names on three tiny lines. Patch 12 squeezes a
    #     box under 1.8 line heights onto one line, and msyh.ttf at 22 is 30
    #     high: a 46-high box ran the name onto one line at the minimum size
    #     and the engine broke it mid-word ("Knig|ht") on the AVD. Two lines
    #     at 20 (about 27 each, 1.37 of the size) did not fit under the slot:
    #     measured on the AVD
    #     the price plate ends near y -79, the next row's slot starts near
    #     -131 and the scroll view clips the bottom row near -122. The name
    #     moves up to -100 and is scaled so its lines take at most 40.
    #     Their height is measured on a probe of the same lines plus 4 of
    #     outline (T-059: 1.37 of the size per line under-counted the
    #     engine's line spacing and the bottom row's second line was cut).
    #     Run 39 (1280 x 720, `shop-gen`): there the list clips the first
    #     column's names about 64 left of the slot centre (x 339 against a
    #     centre of 403), not 88, and "(Blackrobe Sorcerer)" lost its "(B";
    #     the widest line is scaled to at most 126.
    Patch("scripts/app/game/view/ui/normalShop/NormalShopRender.lua",
          'self.nameTfd = g_cocoGUI_creator:createMMLabel("", 22, ccp(102, -105));',
          'self.nameTfd = g_cocoGUI_creator:createMMLabel("", 22, ccp(102, -100), '
          "CCSize(216, 56), ui.TEXT_ALIGN_CENTER); "
          "self.nameTfd:setVerticalAlignment(kCCVerticalTextAlignmentCenter);"),
    Patch("scripts/app/game/view/ui/normalShop/NormalShopRender.lua",
          "    self.nameTfd:setString(itemData.itemVo.name);\n",
          "    self.nameTfd:setString(itemData.itemVo.name);\n"
          '    local lines, widest = 0, 0; '
          'for line in (self.nameTfd:getString() .. "\\n"):gmatch("(.-)\\n") do '
          "lines = lines + 1; widest = math.max(widest, CCLabelTTF:create(line, "
          "self.nameTfd:getFontName(), self.nameTfd:getFontSize()):getContentSize().width + 2 * #line) end; "
          "local h = CCLabelTTF:create(self.nameTfd:getString(), self.nameTfd:getFontName(), "
          "self.nameTfd:getFontSize()):getContentSize().height + 4; "
          "self.nameTfd:setScale(math.min(1, 40 / h, 126 / math.max(widest, 1)))\n"),
    # 28. MMAwardDropItem: the reward popup puts the items 200 apart, each
    #     name one unbounded line under its icon ("Soul Stone (Rose Knight)"
    #     over "Divination Crystal"). A 196 x 62 box, centred, top-aligned so
    #     a one-line name stays where it was; showItemEffect places the label
    #     by its height, which is now the box's. 62 is above patch 12's
    #     one-line limit (1.8 lines; msyh.ttf at 24 is 33 high), where 56
    #     put "Soul Stone (Imperial Se|ntinel)" on one line, and below three
    #     lines at 20: at 66 patch 12 kept three ("...(Imperial / Sentinel)",
    #     "Supreme Divination / Ticket") and the popup's scroll view cut the
    #     third on the AVD. At 62 such names shrink until they take two.
    Patch("scripts/app/game/framework/MMAwardDropItem.lua",
          'self.itemInfo=g_cocoGUI_creator:createMMLabel("",24)',
          'self.itemInfo=g_cocoGUI_creator:createMMLabel("",24,nil,'
          "CCSize(196, 62),ui.TEXT_ALIGN_CENTER)"),
    # 29. Guild creation: SociatyList's create button refuses below
    #     MAX_CREATE_GUILD_VIP_LEVEL (13) and never sends 5_2401; the owner
    #     decided on 30-11-2026 that everyone can create a guild. The server's
    #     5_2401 handler has no VIP check. The constant is read nowhere else.
    Patch("scripts/app/MyApp.lua",
          "MAX_CREATE_GUILD_VIP_LEVEL = 13\n",
          "MAX_CREATE_GUILD_VIP_LEVEL = 0\n"),
    # 30. Chat: ChatRoom's send refuses below MAX_CHAT_VIP_LEVEL (13) with
    #     "世界频道需要VIP13才能发言" and never sends 11_2001
    #     (ChatRoom.lua:578-581); the owner decided on 01-12-2026 (O-W6-3)
    #     that chat needs no VIP. The server checks the level (40) only. The
    #     constant is read nowhere else. The stock line has two spaces before =.
    Patch("scripts/app/MyApp.lua",
          "MAX_CHAT_VIP_LEVEL  = 13\n",
          "MAX_CHAT_VIP_LEVEL  = 0\n"),
    # 31. Friends search: FriendFindPanel's 5_2614 listener floated h05010
    #     "已找到玩家，正在等待对方回复...." on any answer, and FriendApplyRes
    #     has no status, so a name nobody has also read "found" (O-W6-2,
    #     01-12-2026). The fresh friend list tells the truth: the listener
    #     still closes the panel and re-asks 5_2611 (FriendFindPanel.lua:194),
    #     and the next 5_2612 floats h05010 only when the searched name is in
    #     `friends`, else 327960 未知的玩家昵称 the way MMMsgDispatcher.lua:112-113
    #     floats an error. closePanel removes the panel (FriendsChatUI.lua:
    #     263-266, 555-559) and MMNode:onExit drops every socket listener whose
    #     target is the panel (MMNode.lua:136-151), so the one-shot 5_2612
    #     listener is bound to a table of its own and removes itself, as
    #     BattleFactoryBase:clearListen does (BattleFactoryBase.lua:852-858).
    Patch("scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua",
          '    local txt = g_lan:getTxt("h05010")\n'
          "    g_alertManager:floatMsg2(txt)\n"
          "    self:closePanel()\n",
          "    local name = string.trim(tostring(self.inputTfd:getStringValue()))\n"
          "    local once = {}\n"
          '    g_socketListener:addEventListener("5_2612", function(target, event, list)\n'
          '        g_socketListener:removeEventListener("5_2612", once)\n'
          "        for _, f in pairs(list.friends or {}) do\n"
          "            if f.name == name then\n"
          '                g_alertManager:floatMsg2(g_lan:getTxt("h05010"))\n'
          "                return\n"
          "            end\n"
          "        end\n"
          "        g_alertManager:floatMsg(g_dataManager:getErrorMessage(327960), "
          "g_colorManager.C3_YELLOW)\n"
          "    end, once)\n"
          "    self:closePanel()\n"),
    # 32. MMMsgDispatcher:onNetMessage: with a non-zero native status (header
    #     flag 2 at offset 16, status at offset 20; docs/protocol.md open
    #     question 1, A1b 01-12-2026) the error is floated once (:107-115) and a
    #     listener without isRecError skips its success branch, calling
    #     autoHandleErrMsg(msg[status]) instead (:127, :139). `status` is an
    #     undefined global, so that indexes the protobuf message with nil and
    #     asserts (protobuf.lua:215 `assert(_reader[t],key)`), which also
    #     stops the loop over that id's other listeners. The intent is the
    #     message's own field; autoHandleErrMsg itself does nothing (:154-158).
    #     One anchor spans both identical lines so the patch stays one entry.
    Patch("scripts/app/game/net/MMMsgDispatcher.lua",
          "                            self:autoHandleErrMsg(msg[status])\n"
          "                        end\n"
          "                    else\n"
          "                        fun(target, socketEvent, msg)\n"
          "                    end\n"
          "\n"
          "                elseif fun ~= nil then\n"
          "                    \n"
          '                    if toint(msg["status"])~=0 then\n'
          "                        if isRecError == true then\n"
          "                            fun(socketEvent, msg)\n"
          "                        else\n"
          "                            self:autoHandleErrMsg(msg[status])\n",
          '                            self:autoHandleErrMsg(msg["status"])\n'
          "                        end\n"
          "                    else\n"
          "                        fun(target, socketEvent, msg)\n"
          "                    end\n"
          "\n"
          "                elseif fun ~= nil then\n"
          "                    \n"
          '                    if toint(msg["status"])~=0 then\n'
          "                        if isRecError == true then\n"
          "                            fun(socketEvent, msg)\n"
          "                        else\n"
          '                            self:autoHandleErrMsg(msg["status"])\n'),
    # 33. ChallengeRoleDetailInfo: the 5_2034 listener closes the panel and
    #     goes back to the challenge UI on a non-zero status (:557-568, else
    #     branch :563-566). Since the header status (patch 32's flag 2 at
    #     offset 16), the server's 335093 目标对手不存在 refusal reaches the
    #     dispatcher natively, which skips a listener without isRecError, so
    #     that branch never ran and the panel stayed half open (Wave 6 C1).
    #     Registered with isRecError = true, the listener runs on the refusal
    #     and closes the panel itself; the dispatcher then floats nothing for
    #     it (MMMsgDispatcher.lua:107-115).
    Patch("scripts/app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua",
          'g_socketListener:addEventListener("5_2034", self.getSimplePlayerInfoHdr, self);',
          'g_socketListener:addEventListener("5_2034", self.getSimplePlayerInfoHdr, self, true);'),
    # 34. Friends search: FriendFindPanel capped the text field at 12
    #     (:87-88) and its OK handler popped c00062 名字不能超过6个字 above 6
    #     UTF-8 characters (:138-143) before sendMsg("5_2613") (:152), so a
    #     bot's name ("<npc name> <rank>", server/modules/bots.py:259) never
    #     reached the server, which matches a bot by its exact name since
    #     O-W6-1 (run 21 row 2; O-W7-1, 01-12-2026). BOT_NAME_MAX = 27, the
    #     longest bot name in the English config: 22 for "Silver Dragon
    #     Princess" (cfg.stock_heroes() x hero_qualities() -> npc(), data/en,
    #     01-12-2026) plus " 2000". The popup now reads 327964 名字过长, the
    #     lookup MMMsgDispatcher.lua:112 and patch 31 use; c00062's "6" would
    #     be wrong at the new limit. Player nicknames stay at 6
    #     (server/modules/player.py:43).
    Patch("scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua",
          "    self.inputTfd:setMaxLength(12);\n",
          "    self.inputTfd:setMaxLength(27);\n"),
    Patch("scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua",
          "        if len > 6 then\n"
          '            g_alertManager:popupMsg(g_lan:getTxt("c00062"));\n',
          "        if len > 27 then\n"
          "            g_alertManager:popupMsg(g_dataManager:getErrorMessage(327964));\n"),
    # 35. Friends search: the text field's placeholder was d00135 "Up to 6
    #     characters" (六个汉字以内, FriendFindPanel.lua:84), which contradicts
    #     patch 34's 27-character limit (run 22 finding 3). d00135 is shared
    #     with the nickname field (ChangeNamePanel.lua:82), where 6 is right,
    #     so the key stays and this field uses h05009 "Enter the nickname of
    #     the friend to add" (输入需要添加的小伙伴昵称, Language_en.lua:2602;
    #     O-W8-7, 01-12-2026). ChangeNamePanel.lua is untouched.
    #     Font 17, not 24 (run 31a row d, 07-12-2026): the field's border is
    #     503 px wide and h05009 at 24 ran 669 px, 178 px past it; with the
    #     12 px inset on both sides 479 px are usable, 24 x 479 / 669 = 17.2.
    #     createMMTextField's first argument (MMGUICreator.lua:440) is the
    #     field's own font size, so the name the player types shrinks to 17
    #     as well, not only the hint.
    Patch("scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua",
          'self.inputTfd = g_cocoGUI_creator:createMMTextField(24, g_lan:getTxt("d00135"),',
          'self.inputTfd = g_cocoGUI_creator:createMMTextField(17, g_lan:getTxt("h05009"),'),
    # 36. Guild mass mail: sendEmail floated h12042 "公会邮件已发送！" right
    #     after sendMsg("5_2817") (SociatyMainEmailDetailedPanel.lua:64-67),
    #     before any answer, and no Lua listens to 5_2818, so the server's
    #     327681 refusal of a spaces-only mail (5cbfbde) floated nothing and
    #     the player read "sent" (run 22 finding 2, row 4). The dispatcher
    #     floats a native header refusal only from inside its loop over the
    #     id's listeners and skips a listener without isRecError
    #     (MMMsgDispatcher.lua:98-127; standing rule 2), so a listener makes
    #     the refusal float and h12042 now floats only on success (O-W8-8,
    #     01-12-2026). As in patch 31, the one-shot listener is bound to a
    #     table of its own, which MMNode:onExit's sweep of the panel's
    #     listeners does not drop, and removes itself; a leftover from a send
    #     whose answer never came is removed before the next registration.
    Patch("scripts/app/game/view/ui/sociaty/sociatyMain/SociatyMainEmailDetailedPanel.lua",
          '    g_socketListener:sendMsg("5_2817",{content = content})\n'
          "\n"
          '    -- h12042 = "公会邮件已发送！",\n'
          '    g_alertManager:floatMsg2(g_lan:getTxt("h12042"))\n',
          "    SociatyMainEmailDetailedPanel.mailSent = "
          "SociatyMainEmailDetailedPanel.mailSent or {}\n"
          '    g_socketListener:removeEventListener("5_2818", '
          "SociatyMainEmailDetailedPanel.mailSent)\n"
          '    g_socketListener:addEventListener("5_2818", function(target, event, msg)\n'
          '        g_socketListener:removeEventListener("5_2818", '
          "SociatyMainEmailDetailedPanel.mailSent)\n"
          '        -- h12042 = "公会邮件已发送！",\n'
          '        g_alertManager:floatMsg2(g_lan:getTxt("h12042"))\n'
          "    end, SociatyMainEmailDetailedPanel.mailSent)\n"
          '    g_socketListener:sendMsg("5_2817",{content = content})\n'),
    # 37. MainScene:changeBgHdr, the city's backdrop change at 05:00, 09:00,
    #     15:00 and 19:00 (MainSceneData:checkTimeHdr, :45-67): the two side
    #     sprites got a path string where setDisplayFrame wants a
    #     CCSpriteFrame (runs 14, 19 and 31a row a: "MainScene.lua:1040:
    #     argument #2 is 'string'; 'CCSpriteFrame' expected"; the switch
    #     follows the server clock). The next line does it right for _backBg
    #     through g_tools:getImgTexture (MMTools.lua:807-816). The stock lines
    #     also gave bg_L to the right sprite and bg_R to the left one, the
    #     reverse of their creation (:629-641, LBG = bg_L, RBG = bg_R); the
    #     pairing is part of the same two lines. The side sprites exist only
    #     when differenceWidth > 0 (:629-641), so both lines sit in one guard.
    Patch("scripts/app/game/view/scenes/MainScene.lua",
          '    self._differenceRBG:setDisplayFrame(g_load_assets.."ui/mainScene_bg_L_" .. '
          'g_roleData.mainSceneData.mainCityImgId .. ".png");\n'
          '    self._differenceLBG:setDisplayFrame(g_load_assets.."ui/mainScene_bg_R_" .. '
          'g_roleData.mainSceneData.mainCityImgId .. ".png");\n',
          "    if self._differenceRBG then\n"
          "        self._differenceRBG:setDisplayFrame(g_tools:getImgTexture("
          'g_load_assets.."ui/mainScene_bg_R_" .. '
          'g_roleData.mainSceneData.mainCityImgId .. ".png"));\n'
          "        self._differenceLBG:setDisplayFrame(g_tools:getImgTexture("
          'g_load_assets.."ui/mainScene_bg_L_" .. '
          'g_roleData.mainSceneData.mainCityImgId .. ".png"));\n'
          "    end\n"),
    # 38. GameSceneOtherPanel:showLegendsChat: the merchant's speech bubble
    #     is removed by a 10 s timer (:470-481). Sending her away calls
    #     legendsLeaveChatShow (:364-376), which removes and nils the labels
    #     but leaves the timer, so the timer indexed a nil chatTxt1 (run 15;
    #     run 31a row b: "GameSceneOtherPanel.lua:471: attempt to index field
    #     'chatTxt1'", on every dismiss: LegendsUI dispatches
    #     legends_update_event before 5_2022 arrives, which restarts the
    #     timer). Each removal is guarded the way legendsLeaveChatShow does.
    Patch("scripts/app/game/view/scenes/mainScene/GameSceneOtherPanel.lua",
          "          self.chatTxt1:removeFromParent();\n"
          "          self.chatTxt2:removeFromParent();\n"
          "          self.chatTxt3:removeFromParent();\n"
          "          self.legendschatBg:removeFromParent();\n",
          "          if self.chatTxt1 then self.chatTxt1:removeFromParent(); end\n"
          "          if self.chatTxt2 then self.chatTxt2:removeFromParent(); end\n"
          "          if self.chatTxt3 then self.chatTxt3:removeFromParent(); end\n"
          "          if self.legendschatBg then self.legendschatBg:removeFromParent(); end\n"),
    # 39. IslandsChallengeUI: the buy alert for a robbing attempt reads
    #     self.playerData.cost (:405), set once from 150_2016; the 150_2028
    #     listener (:272-283) updated the counts only, so the alert kept
    #     reading 200 after a buy (run 31a row f: 150_2028 carried
    #     buy_rob_cost = 400). SpardaBuyRobTimesRes.buy_rob_cost is the next
    #     price (server/modules/spardafight.py; 0 when no buy is left).
    Patch("scripts/app/game/view/ui/guildBattle/IslandsChallengeUI.lua",
          "        self.playerData.buy_times = self.playerData.buy_times + 1;\n"
          "        self.playerData.rob_times = self.playerData.rob_times + 1;\n",
          "        self.playerData.buy_times = self.playerData.buy_times + 1;\n"
          "        self.playerData.rob_times = self.playerData.rob_times + 1;\n"
          "        self.playerData.cost = msg.buy_rob_cost;\n"),
    # 40. DataManager:getErrorMessage: language 334108 holds a literal
    #     backslash-n in the stock Chinese and the English text (the only row
    #     with it, 07-12-2026), and every header refusal floats through here
    #     (MMMsgDispatcher.lua:108-111), so the float printed "\n". The stock
    #     text's line break is meant; no other text changes. The parentheses
    #     keep gsub's first return value only, so desc stays the second.
    Patch("scripts/app/game/manager/DataManager.lua",
          "        return mes.content,mes.desc;\n",
          '        return (string.gsub(mes.content, "\\\\n", "\\n")),mes.desc;\n'),
    # 41. SociatyRentLineRenderBox: the hire selector's "From <name> <rank>"
    #     line (c00308) was one 24-point line with no width (:54), so it ran
    #     into the next card (run 31a row d: "From Skeleton Archer 18xx" about
    #     456 units against a 224 card in a 245 cell; "Lunar PriestFrom 18
    #     Skeleton Archer"). A 27-character bot name is about 586 units at
    #     24, which even patch 12's minimum size 12 cannot put on one line in
    #     the card, so the label gets a 220 x 56 box (inside the 224 card)
    #     and patch 12's CCLabelTTF.create hook wraps it on spaces within 189
    #     (0.86 of 220) and shrinks it until its lines fit 56. The base size
    #     is 20 (MMLabel's floor, MMLabel.lua:14): at 24 two lines are 66
    #     high (msyh.ttf 33 per line, patch 28), over 56, and patch 12 then
    #     squeezes everything onto one line (box under 1.8 lines); at 20 two
    #     lines are about 55 and 56 stays above 1.8 lines (about 49). The
    #     card's room between the hero's stars (about y 97) and the Power
    #     glyphs (about y 51) is about 45, and two drawn lines at 20 take
    #     about 43, so the label is scaled to 0.9 (about 18 points, 39 high)
    #     and centred both ways at y 74, the middle of that room. The name
    #     (:49) and Power (:57) lines fit and stay stock.
    Patch("scripts/app/game/view/ui/sociaty/sociatyRentLine/SociatyRentLineRenderBox.lua",
          '\tlocal txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("c00308").. '
          "self.data.renter_name , 24, ccp(110,70));\n",
          '\tlocal txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("c00308").. '
          "self.data.renter_name , 20, ccp(110,74), CCSize(220, 56), "
          "ui.TEXT_ALIGN_CENTER); "
          "txt1:setVerticalAlignment(kCCVerticalTextAlignmentCenter); "
          "txt1:setScale(0.9);\n"),
    # 42. REPORT_SERVER_ERR (GameGlobal.lua:180-201), the Lua error upload
    #     134_2001 sent when function 40020 is blacklisted (game.lua:177-182,
    #     server/modules/activity.py): param.attachments was "" for
    #     `repeated string attachments = 14`, so protobuf.encode raised
    #     "protobuf.lua:291: bad argument #1 to 'ipairs' (table expected, got
    #     string)" and nothing was sent (run 22a, TODO 476-481). Run 32a row
    #     (l): with attachments = {} only, the request encoded (1410 bytes)
    #     and reached the server; category, environment and reported_on
    #     encoded as they are, so they stay stock.
    Patch("scripts/app/GameGlobal.lua",
          '    param.attachments =attachments or "";\n',
          '    param.attachments = (type(attachments) == "table" and attachments) or {};\n'),
    # 43. Nobility tips (BanneretItemTip:65-75, BanneretAdvancePanel:224-232)
    #     print arg * show_ratio through des1's %d, which truncates: level 26
    #     is 300 x 0.0333333 = 9.99999 and 600 x 0.0333333 = 19.99998, so the
    #     tip read "Duration +9 sec" / "+19 sec" for a 10 / 20 s effect. The
    #     value is rounded to nearest first. Of the 45 values the 41 rows show
    #     (arg0, plus arg1-3 where vip1-3 is set, des1 with %d; stock and
    #     English DB alike) only those two change; the rest are whole numbers.
    *[Patch(f"scripts/app/game/view/ui/sociaty/sociatyBanneret/{name}.lua",
            f'\t\t\tlocal specialNum = {row}["arg"..(i-1)]*{row}.show_ratio\n',
            f'\t\t\tlocal specialNum = math.floor({row}["arg"..(i-1)]*{row}.show_ratio + 0.5)\n')
      for name, row in (("BanneretItemTip", "self.data"), ("BanneretAdvancePanel", "laterInfo"))],
    # 44. DataManager:getVipExp (:808-817) reads vip_info row 10090, which is
    #     0 for VIP 0-7 in stock, so the VIP page's "Top up: N" and its bar
    #     (RechargeUpPanel.lua:62, getVipExp(vip + 1)) read 0. The server's
    #     ladder is O-W18-2, server.modules.vip.VIP_EXP (9,000 x sign-in day);
    #     w18[n] is the exp VIP n needs, written from those literal values
    #     (tests/test_build_assets.py checks they match). VIP 0 and anything
    #     past VIP 23 fall through to the stock row. Run 33 checks the page.
    Patch("scripts/app/game/manager/DataManager.lua",
          '  return tonumber( vipInfo["vip" .. vipLevel] )\n',
          "  local w18 = {18000, 45000, 81000, 144000, 216000, 297000, 387000, "
          "495000, 612000, 738000, 873000, 1017000, 1170000, 1332000, 1503000, "
          "1683000, 1872000, 2070000, 2277000, 2493000, 2718000, 2952000, 3195000}\n"
          '  return w18[toint(vipLevel)] or tonumber( vipInfo["vip" .. vipLevel] )\n'),
    # 45. RechargeUI: the VIP window is view-only (O-W18-5): there is no
    #     payment, so the recharge list (addList, the g_sdkManager:pay
    #     buttons, :309-311) is never built and every opener gets the
    #     privilege pages. A caller's data.isView still overrides (:138-140);
    #     the stock openers pass true or nothing. Run 33 checks the window.
    Patch("scripts/app/game/view/ui/RechargeUI.lua",
          "    self.isView = false\n",
          "    self.isView = true\n"),
    # 46. RechargeUpPanel: the "Privileges" button (z00601) switches between
    #     the privilege pages and the recharge list (RechargeUI.lua:552-564);
    #     with no list to show (O-W18-5, patch 45) it is hidden. Run 33.
    Patch("scripts/app/game/view/ui/recharge/RechargeUpPanel.lua",
          "    self.btn_chakan:setVisible(true)\n",
          "    self.btn_chakan:setVisible(false)\n"),
    # 47. GameActivityBtnPanel:addBtnById (:821-852), the 5_2046 show path,
    #     appends the id to functionAry and btnNameAry but not btnFileNameAry,
    #     and addBtn() (:738-749) builds the button from the last
    #     btnFileNameAry entry, the launch fund 70010 (:667-671). So 90270
    #     (flip cards) and 90060 (money cat) came out as fund clones that
    #     opened the fund, and the fund's end removed one fund icon only (run
    #     33 P2, row 6). The id now goes into btnFileNameAry as on every other
    #     add path (addBtn2 :781-783, regDiscount_Store :588-590), so the
    #     button carries its own image and funId and btnClickHdr opens its own
    #     window. The wonderful-activity branch (:830-833) appends its own.
    Patch("scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua",
          "            table.insert(self.functionAry,funId);\n"
          "            table.insert(self.btnNameAry,funId);\n",
          "            table.insert(self.functionAry,funId);\n"
          "            table.insert(self.btnNameAry,funId);\n"
          "            table.insert(self.btnFileNameAry,funId);\n"),
    # 48. TaskBasePanel:removeTaskCellHdr (:222-236), the single claim's row
    #     removal. The claim's task notifies (5_2008, sent before 5_2242 since
    #     run 11, server/modules/events.py) reload the list one cell a frame
    #     (NewTaskUI.lua:50-57 -> :98-127, MMListView.lua:160-193) while the
    #     claimed row is still in g_roleData.events. When 5_2242 drops it
    #     (NewTaskUICtr.lua:290-296) before the loader reaches its cell,
    #     TaskBaseCell:init returns without a button (:166-171), addListener
    #     raises at :211 and the loader retries that cell every frame, so the
    #     rows after it never appear (run 33 (a): 83-944 errors per capture).
    #     While a framed load runs, the panel now stops it and reloads from
    #     g_roleData.events, which no longer holds the claimed row, so its
    #     next achievement takes its place. With no load running the stock
    #     flash and replace path runs unchanged. Stopping first matters when
    #     the reload is empty: reloadByData returns before resetting the
    #     loader (:111-113), which would then hand nil to the cell callback.
    Patch("scripts/app/game/view/ui/newtask/TaskBasePanel.lua",
          "function TaskBasePanel:removeTaskCellHdr(removeEntry, index)\n",
          "function TaskBasePanel:removeTaskCellHdr(removeEntry, index)\n"
          "\tif self.taskListView.schedulerHandle then\n"
          "\t\tself.taskListView:stopScheduler();\n"
          "\t\tself:updatePanelData();\n"
          "\t\treturn;\n"
          "\tend\n"),
    # 49. RechargePage:resetCurPage (:93-110) opens the VIP window on the
    #     player's VIP page (page i is VIP i + 1), but sends VIP 0 to
    #     min_vip_level (MyApp.lua:7, 12), so every VIP-0 opener landed on
    #     the VIP 12 page (run 33 P1). VIP 0 has no page; it now opens on VIP
    #     1, the level it works towards. VIP 1+ is unchanged, and VIPGiftUI
    #     keeps min_vip_level for the VIP 12 weekly pack.
    Patch("scripts/app/game/view/ui/recharge/RechargePage.lua",
          "  local curVip = (g_roleData.player.vip) == 0 and min_vip_level or g_roleData.player.vip\n",
          "  local curVip = (g_roleData.player.vip) == 0 and 1 or g_roleData.player.vip\n"),
    # 50. OpenFundUI:updateTime (:26-36) schedules updateTimeHandler every 60 s
    #     and closeBtnCall (:130-138) stops only ActionHandle, so after a close
    #     the tick indexed the freed label (OpenFundUI.lua:31, run 36 row 15).
    #     The tick now stops itself once its label is gone, whichever path
    #     closed the window (O-W21-5). The handle lives in a local the closure
    #     captures: by the first tick after a close self.updateTimeHandler is
    #     nil too, so unscheduleGlobal(self.updateTimeHandler) raised at :30
    #     and the timer never stopped (run 37 row 2). Nothing else reads
    #     updateTimeHandler, so the field is no longer set.
    Patch("scripts/app/game/view/ui/OpenFundUI.lua",
          "\tself.updateTimeHandler = scheduler.scheduleGlobal(function()\n",
          "\tlocal fundTick\n"
          "\tfundTick = scheduler.scheduleGlobal(function()\n"
          "\t\tif self.deadTimeTxt == nil or tolua.isnull(self.deadTimeTxt) then\n"
          "\t\t\tscheduler.unscheduleGlobal(fundTick)\n"
          "\t\t\treturn\n"
          "\t\tend\n"),
    # 51. Button titles fit their button (S-101, _BUTTON_TITLE_FIT), before
    #     the constructor, which sets its text argument through setTitleText.
    Patch(MMS_BUTTON,
          "function MMSButton:ctor(png,x,y,text,selectedPng,isDisableShadow)\n",
          _BUTTON_TITLE_FIT
          + "function MMSButton:ctor(png,x,y,text,selectedPng,isDisableShadow)\n"),
    # 52. MMTools:getTimeStr7 (:1324-1340), the event start and end times
    #     (MMActivityTips, the anniversary and wonderful-activity pages, the
    #     red-pack note, LoginSocketData's notice), glued c00173 月 / c00174 日
    #     onto the numbers, which in English read "12 Month 7 Day 05:00"
    #     (S-104). The owner's rule is dd-mm-yyyy; these short ranges show
    #     dd-mm HH:MM, as patch 26 does for the full date.
    Patch("scripts/app/game/utils/MMTools.lua",
          '    local reMsg = tempMonth .. g_lan:getTxt("c00173") .. tempDay .. '
          'g_lan:getTxt("c00174") .. tempHour .. ":" .. tempMin;\n',
          '    local reMsg = string.format("%02d-%02d", toint(tempDay), toint(tempMonth)) .. " " .. '
          'tempHour .. ":" .. tempMin;\n'),
    # 53. BattleHeroItem:initDisplay (:183-194) hands MMHeroItem
    #     {entry, star, quality, model}, and MMHeroItem:init draws a card only
    #     when hero_quality has a prototype for (entry, quality)
    #     (MMHeroItem.lua:97-102). Patch 11's support unit is npc_info 1103009,
    #     which no hero_quality row names, so initByServerFightHero leaves
    #     entry = refer (BattleUnit.lua:3951-3956) and the HUD showed its bars
    #     over an empty card. Such a type-3 unit now gets the card by its
    #     npc_info id, the branch stock already uses for isNpc units, so the
    #     head icon, quality and star come from that row. The tap listener on
    #     the card's container (:201-204) is stock and sized to the drawn
    #     card. Every unit stock could draw keeps its card.
    Patch("scripts/app/game/view/scenes/battleScene/BattleHeroItem.lua",
          "    if data.isNpc==true then\n"
          "        heroInfo=tostring(data:getValue(BattleDefine.entry))\n",
          "    if data.isNpc==true then\n"
          "        heroInfo=tostring(data:getValue(BattleDefine.entry))\n"
          "    elseif data:getIntValue(BattleDefine.serverType)==3 and\n"
          "        g_dataManager:getHeroPrototypeByHeroAndQuality(\n"
          "            data:getValue(BattleDefine.entry),data:getValue(BattleDefine.quality))==nil then\n"
          "        -- LOA private server (patch 53): the newbie support hero's card.\n"
          "        heroInfo=tostring(data:getValue(BattleDefine.hero_entry))\n"),
)

# What apply_patches applies: the core list above, then the per-area modules
# of client/patches in their fixed order (see client/patches/__init__.py).
ALL_PATCHES: tuple[Patch, ...] = PATCHES + EXTRA_PATCHES

COPY_DIRS = ("res", "scripts", "fonts")
COPY_FILES = ("debug.txt",)


def apply_patches(
    assets_root: Path, server_ip: str, username: str, port: int
) -> list[str]:
    changed: list[str] = []
    for patch in ALL_PATCHES:
        path = assets_root / patch.relpath
        raw = path.read_bytes()
        # The anchors are written with "\n", so match against normalised text;
        # three of the four stock files are CRLF, so write back with the
        # convention the file arrived with. Only the patched lines then differ
        # from .stock, and the diff stays readable.
        newline = "\r\n" if b"\r\n" in raw else ""
        text = raw.decode("utf-8").replace("\r\n", "\n")
        count = text.count(patch.old)
        if count != 1:
            raise PatchNotFound(patch.relpath, patch.old, count)
        new = patch.new.replace("__LOA_SERVER_IP__", server_ip)
        new = new.replace("__LOA_USERNAME__", username)
        new = new.replace("__LOA_SERVER_PORT__", str(port))
        path.write_text(text.replace(patch.old, new, 1), encoding="utf-8", newline=newline)
        changed.append(patch.relpath)
    return changed


def overlay_english(english: Path, dest_assets: Path) -> int:
    """Put the localise.write and localise.images output over the copied assets;
    returns files copied.

    The English Lua goes in under the Chinese file names. The client loads
    `language.Language_` .. CONFIG_LANAGUE, and CONFIG_LANAGUE = "cn" in
    main.lua also selects the SDK branch, IS_FACEBOOK and the opid table, so
    renaming the language would change behaviour; substituting the files
    changes only the text.
    """
    src = Path(english) / "assets/res"
    if not (src / "language/Language_en.lua").is_file():
        raise FileNotFoundError(
            f"{src / 'language/Language_en.lua'} missing; run `py -3.14 -m localise.write`"
        )
    n = 0
    for en_name in ("Language_en.lua", "Language_start_en.lua"):
        shutil.copy2(src / "language" / en_name,
                     dest_assets / "res/language" / en_name.replace("_en.lua", "_cn.lua"))
        n += 1
    for db in sorted((src / "data/split").glob("*.db")):
        shutil.copy2(db, dest_assets / "res/data/split" / db.name)
        n += 1
    # Lua files whose hard-coded Chinese UI text was translated
    # (localise.scripts); the PATCHES apply on top of these copies.
    scripts = Path(english) / "assets/scripts"
    for lua in sorted(scripts.rglob("*.lua")) if scripts.is_dir() else []:
        dst = dest_assets / "scripts" / lua.relative_to(scripts)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(lua, dst)
        n += 1
    # Images whose baked-in Chinese text was re-drawn (localise.images) and
    # the story scripts with English dialogue (localise.story), same relative
    # path as the stock file they replace.
    images = Path(english) / "assets/res/assets"
    for pattern in ("*.png", "*.lua"):
        for f in sorted(images.rglob(pattern)) if images.is_dir() else []:
            dst = dest_assets / "res/assets" / f.relative_to(images)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            n += 1
    return n


def build(
    stock: Path,
    dest_assets: Path,
    dest_jnilibs: Path,
    server_ip: str,
    username: str,
    port: int,
    english: Path | None = None,
) -> None:
    src_assets = stock / "assets"
    if dest_assets.exists():
        shutil.rmtree(dest_assets)
    dest_assets.mkdir(parents=True)
    for name in COPY_DIRS:
        print(f"copying {name} ...", flush=True)
        shutil.copytree(src_assets / name, dest_assets / name)
    for name in COPY_FILES:
        src = src_assets / name
        if src.exists():
            shutil.copy2(src, dest_assets / name)

    if english is not None:
        n = overlay_english(english, dest_assets)
        print(f"English text: {n} files from {english}")

    changed = apply_patches(dest_assets, server_ip, username, port)
    for rel in changed:
        print(f"patched {rel}")

    (dest_jnilibs / "armeabi-v7a").mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        stock / "lib/armeabi/libgame.so",
        dest_jnilibs / "armeabi-v7a/libgame.so",
    )
    print("copied libgame.so")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=Path("settings.toml"))
    parser.add_argument(
        "--assets",
        type=Path,
        default=Path("client/android/app/src/main/assets"),
    )
    parser.add_argument(
        "--jnilibs",
        type=Path,
        default=Path("client/android/app/src/main/jniLibs"),
    )
    args = parser.parse_args(argv)

    s = load_settings(args.settings)
    build(s.stock_dir, args.assets, args.jnilibs, s.host, s.username, s.port,
          s.english_dir)
    print(f"assets ready, server list points at {s.host}:{s.port}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
