# Roadmap: from Wave 9 to a complete single-player game with bots

> Written against `master` **`2009d08`** (02-12-2026, Wave 8 done and pushed, full suite 1619 passed / 0 failed as reported for that commit). Docs only; no code changes with it. Each wave below gets its own detailed plan in the Wave 8 format when it starts; the first, Wave 9, is `docs/superpowers/plans/2026-12-02-plan-b2-wave9.md`.

**Goal.** Finish the game for its one real player: every screen a solo player can reach answers with honest data, every currency has something to spend it on, and every multiplayer mode the stock client ships works against bots. Bots take the other side, as the arena (`bots.py`), the ancient arena (`toparena.py`) and the Divine Ruins mercenaries (Wave 8 B5) already do. There is never a server-to-server link. The waves below cover the 133 client-sent ids that have no handler, the Wave 8 plan's "Wave 9+" list (`2026-12-01-plan-b2-wave8.md:373-375`) and the open items of `docs/TODO.md`. They are ordered by what the player meets next and by what each one unlocks. Each wave is sized like Wave 8 (five or six parallel Phase B tasks with disjoint files).

---

## Assumptions and open questions

- The player is the level-72, VIP-0 account of runs 20-23 in a guild of one at guild level 1 (arena rank 1805). Player max level is 105 (`xp_for_level` max `lvl`).
- **Rule: never block on the owner.** Every owner question has a default the plans build. The owner may overrule before a task starts.
- **Stock data first.** A number the client or the config ships is used verbatim, and a missing one raises (standing rule 1 of every wave). Only the defaults named O-W*/O-R* below are invented, each as a named constant with its number in the comment.
- Later waves' gates were checked against the config and the senders here (file:line below). Their detailed Lua reads happen in each wave's own Triage, never in this roadmap.

### Owner questions (each with the default the plans use)

| Id | Question | Default used | Wave |
|---|---|---|---|
| **O-W5-7** (built in W10; ACC-W10 run 25, 03-12-2026) | A guild of one never reaches guild level 15 (Academy, donations), 22 (wharf, island war) or 30 (crusade). Today's activity sources give at most ~1,300 exp a day against 57,500 to level 15 (`guild_level_info`, `server/modules/guild.py:274-363`). | **Bot members mirror the player.** Every point of guild activity the player earns also counts once for each empty member slot (`guild_level_info.member_max` of the current level − 1). It counts toward guild exp and `tdy_total_actives`; the member list stays the player alone. At ~1,300/day × 25-40 that is level 15 in ~2 days, 22 in ~5 and 30 in ~10. Alternatives: start at a fixed level (15/22/30); accept. | W10 |
| **O-W8-2** (pending, TODO line 474) | Carnival kind 4 (daily login) counts a day as done once it is open, so a returning player is mailed every unclaimed login day. | **Keep as built** (no code). Alternative: record login days and count only those (a `carnival_logins` table). | — |
| O-R-1 | When the tournament (`151_*`) runs. | Weekly: score match Mon 10:00 - Thu 22:00, master Fri 10:00 - Sun 22:00 (Wave 9 O-W9-1). | W9 |
| O-R-2 | When the peak cross-server PvP (`153_*`) runs. | Built in W11, weekly Saturday (sign-up from Sunday 05:00, groups 14:30, knock-out 20:00, final 21:30; the stock phase strings h13080-h13087); run 26 accepted it. | W11 |
| O-R-3 | Who the other guilds are in the island wars (`150_*`, `148_*`) and the crusade (`152_*`). | Bot guilds built from arena bots. A room holds `GUILDWAR_ROOM_LIMIT` 8 guilds (`variables.db`), so 7 are bots. A bot guild's members are arena bots at consecutive ranks; bots never attack. **Built in W12, 7 bot guilds of 6 around the arena rank** (O-W12-2/3; run 27: ranks 1785-1826 around 1805). **Built in W14: one bot guild of 6 per crusade round** (O-W14-3; run 29: ranks 1803-1808, crystal level 14). | W12-W15 |
| O-R-4 | Where nobility (`nobility_level_info`, always 0 today, `server/modules/player.py:86-87`) comes from. | Re-scoped by O-W10-4 (Wave 10 plan): nobility exp from the guild-donation 功勋 (level 0's `des1` "赶紧到公会捐献升级爵位吧！"; a donation pays 300, `GUILD_TECH_DONATE_GOLD` / `_DIAMOND`) **plus** island-war merit as the stock client shows it (`view/scenes/GuildBattleScene.lua:699-706`), built **with** the level effects (hero stats, shop, trial potions, arena attempts, `arena.py:78-80`). This also closes the Hall of Merit 0/300 (the nobility panel, `SociatyBanneretUI.lua:98-100, 161-166`). **Built in W13: merit and donation 功勋 → nobility; arena bonus; other effects open** (O-W13-2; run 28: the Hall of Merit reads 骑士 1★, Arena 6/5 at level 28). | W13 |
| O-R-5 | Card Master leaves the city when the red-point push sends slot 24 = 0 (TODO line 256). | Stays hidden (function 90010 blacklisted, `server/modules/activity.py:69-74`). **Reversed by O-W20-2: W20 built Card Master** (the button is always on, slot 24 = 1; run 36 row 3). | W20 |
| O-R-6 | The 31 server-run activities in `activity.CLOSED_IDS` (`server/modules/activity.py:63-75` since W18). | **Stay closed.** The client ships none of their numbers. Only `money_cat_info` and `open_server_prize` exist, and both functions are blacklisted. Alternative: a wave of invented-number activities. **Reversed 09-12-2026; W18 built the VIP packs, launch fund, money cat and flip cards (10 ids); 21 closed (O-W18-10).** Runs 33-34, `docs/protocol-coverage-2026-12-09-w18.md`. **W20 built the wheels, Card Master, the wonderful activity, first recharge and gift codes (13 ids); 8 closed (O-W20-13).** Runs 36a, 36, 36b. | W18; W20 |
| O-R-7 | VIP never rises (no payment path). | **No VIP progression.** VIP-gated content stays locked: mystic divination card 3, VIP Pack, energy purchases at VIP 0 (TODO line 484). **Reversed 09-12-2026; W18: VIP exp from spending plus sign-in vouchers, ladder O-W18-2.** Mystic divination and "keep the merchant" stay unbuilt (O-W18-12). **W19 built keep the merchant and mystic divination** (O-W19-2, O-W19-4; run 35). **W21 added server backstops for the client's VIP gates (O-W21-2; B1 `ba5f184`) and the free legacy merchant stay at VIP 14 (B3 `d74e22d`).** | W18; W19; W21 |
| O-R-8 | Client Lua error upload `134_2001` (dropped by run 22a: `protobuf.encode` raises in the error handler). | **Off.** Alternative: a client patch that fixes the encode (`attachments` sent as `""` for a repeated field), then Wave 7's O-W7-2. **Settled in W16 (O-W16-2, default, 08-12-2026): off.** No patch, `134_2001` unregistered, 378 handlers; it stays in the inventory as out of scope (`docs/protocol-coverage-2026-12-07.md`). **Built in W17 (O-W17-11):** patch 42, function 40020 blacklisted, `server/modules/clientlog.py` (B7, merge `c63f6b8`), 379 handlers; run 32 row 15 (`docs/protocol-coverage-2026-12-09.md`). | W16: off; W17: built |
| O-R-9 | Demon Onslaught roster (TODO 197), divinity applied flat (TODO 250). | Accept as is. | — |
| O-R-10 | The old island war and guild boss (`148_*`). Wave 6 settled 6: reachable only from a `GUILD_BATTLE_RES` return into `Sociaty_Wharf` (55006). | Probe first; build only the sub-flows a solo player reaches. **Settled in W15 (run 30a, 07-12-2026): unreachable.** The scene opens only from a `148_2006` (`FunctionType.lua:875-879`), the loop closes through `Sociaty_Wharf` 55006 and fight types 9/10/11 (`:289-306`), no stock row names 55006. Nothing built; the server-push door is not used (O-W15-1). | W15 |
| O-R-11 | Red envelopes (`5_2079`-`5_2091`). | Not built (O-W7-8: the window never opens, no config). | — |

---

## Inventory (02-12-2026, `2009d08`)

**Method** (reproducible; `$S` is a scratch folder, run from the repo root):

```
cd .stock/assets/scripts
grep -rnE "sendMsg\(\s*[\"'][0-9]+_[0-9]+[\"']" --include=*.lua . > $S/sends_lines.txt   # 760 lines
grep -vE ":[0-9]+:.*--.*sendMsg" $S/sends_lines.txt > $S/sends_live.txt                    # 665 lines
grep -oE "sendMsg\(\s*[\"'][0-9]+_[0-9]+" $S/sends_live.txt | grep -oE "[0-9]+_[0-9]+" | sort -u > $S/sent.txt   # 419 ids
# registered: dump sorted(build_handlers(Registry.load(Path(".stock")), Settings(..., db_path=<scratch>.db,
#             english_dir=Path("data/en")))) -> 309 keys -> $S/reg_ids.txt
comm -23 $S/sent.txt $S/reg_ids.txt   # 133
```

**133 sent ids have no handler** (Wave 8's Triage counted 135 at `7ff8ac4`; Wave 7 B1 registered `5_2699` and `5_2817` since). 104 are in the multiplayer families. The other 29 are Wave 7's 28 "unreachable solo" ids plus `134_2001`, which stayed unregistered after run 22a dropped Wave 7 B2.

### 1. Multiplayer families (104 ids)

| Family | Ids (count) | Entry and gate (verified) | Config shipped | Wave |
|---|---|---|---|---|
| `151_*` cross-server tournament 跨服争霸 | 2001, 2003, 2005, 2009, 2011, 2013, 2015, 2017, 2019, 2021, 2025, 2029, 2031, 2033, 2035, 2037 (16) | Arena selector card 3 (`view/ui/arenaTypeSelect/ArenaTypeSelectPanelNew.lua:29-37`), function 80000, **level 75** (`functions.db`); entry sends `151_2001` (`type/FunctionType.lua:1601-1606`). Shops 10700/10710 at 75. **Reachable today at 75 and hollow:** `151_2041` answers season state 0 (`server/modules/player.py:388-391`), so the card lets the player in (`ArenaTypeRenderNew.lua:218-252`). `151_2001`'s zero stub then opens a window with no panel (`CrossServerUI.lua:77-93`). From the Lua, closing it should raise at `CrossServerUI.lua:689` (`self.aranaPanel` nil); not yet seen on the emulator (Wave 9 run 24a row d). | 20 `TOUNAMENT_*` variables, stores 15-18 (`store_info`, 99 rows in `merchandise_info`), drops 2700000-2702000 and 2500000-2509000, mails 100370/100390 | **W9** |
| `153_*` peak cross-server PvP 巅峰跨服赛 | 2003, 2005, 2011, 2013, 2015, 2017, 2019, 2021, 2023 (9) | Card 4 of the same selector, function 90080, level 60, not blacklisted. Today `153_2001` answers off-season 99 (`player.py:383-386`), so the card reads h13087 and entry pops s00072 (`ArenaTypeRenderNew.lua:255-279`; `type/FunctionType.lua:1628-1634`). **Visible today, cleanly closed.** | store 22 (57 rows, type 79 `magic_money`), `MAGIC_STORE_DISCOUNT`, `MAGIC_DISCOUNT_LIMIT_TIMES`, mails 101500-101620, fight type 32 | W11 |
| `150_*` new island war (Sparda) and its boss 魔王入侵 | 2001-2057 (26 ids), 2065, 2067, 2069, 2073, 2075, 2077 (30 in total) | Guild building 18000 码头 at **guild level 22** (`guild_building_info`) → `Sociaty_Wharf2` 20080 (`view/scenes/consortiaScene/ConsortiaBuild.lua:240`) → `150_2001` (`type/FunctionType.lua:1752`). Boss via `Sociaty_Battle_Boss2` 57004 (`view/scenes/guildBattle/GuildBattleBoss.lua:242`, `FunctionType.lua:1588-1590`). The four player-panel ids 2065/2069/2073/2077 go out only for another district (Wave 7 Triage), so they stay unreachable. | `sparda_*` (9 tables), `guild_war_rank`, `nobility_level_info`, `GUILDWAR_*` variables | W12, W13 (after W10) |
| `152_*` crusade GVG 公会争霸 | 2001-2013, 2017-2023, 2029, 2031, 2037, 2045 (15) | Guild building 23000 at **guild level 30**; function 60030 level 60, guild 30 (`functions.db`); `152_2001` (`FunctionType.lua:1610-1613`) | `crusade_building_info`, `crusade_npc_level_info`, `CRUSADE_*`, store 19 (`GVG随机商店`), currency 74 `crusade_point`, mails 101070-101100 | W14 (after W10) |
| `148_*` old island war and guild boss | 34 ids (2001-2095) | `Sociaty_Wharf` 55006, `ConsortiaBattleScene`; Wave 6 settled 6: reached only from a `GUILD_BATTLE_RES` return; guild boss `148_2039` from `view/scenes/consortiaBattleScene/ConsortiaBattleBoss.lua:241` inside that scene; 37 request ids with the three `requestServerInfo` ones | `guildwar_*` (8 tables), `boss_coming_*` | W15: unreachable (O-R-10), not built |

### 2. The other 29 ids (dispositions; no wave builds them unless noted)

| Ids | Why | Disposition |
|---|---|---|
| `134_2001` | Client error upload; the encode raises inside the error handler (run 22a) | O-R-8: off; optional client patch in W16; **built in W17** (O-W17-11, `clientlog`) |
| `211_2253` | Needs `reporterId`, which no Lua sets (Wave 7 Triage, run 17a) | unreachable |
| `211_2255`, `211_2261` | Debug battle tester (`^testFight` cheat) | unreachable in play |
| `5_2021`, `5_2311` | No `msgIDMap.lua` entry, so nothing leaves the client | unreachable |
| `5_2079`-`5_2091` (7) | Red envelopes; the window never opens | O-R-11 / O-W7-8: not built |
| `5_2133` | "Keep the merchant": VIP ≥ 14 | O-R-7: built in W19 (O-W19-2; run 35 rows 4-5) |
| `5_2853`-`5_2859` (4) | Charity; opener commented out, 90230 blacklisted | unreachable |
| `5_2903` | Facebook invite (SDK) | unreachable |
| `5_2917`-`5_2929` (7) | Gemstones, function 90300 at level 999 | unreachable |
| `5_2935` | Real-name check, 90310 blacklisted | unreachable |
| `154_2001`, `154_2003` | 2048 mini-game, opener commented out, 90290 blacklisted | unreachable |

The seven `Battlefield*Req` name sends (`149_*`) have no `msgIDMap.lua` entry and never leave the client (Wave 7 Triage); out.

### 3. Registered but placeholder

- `activity.CLOSED_IDS` (8 ids since W20, 21 after W18, `server/modules/activity.py:63-75`): O-R-6 reversed 09-12-2026; W18 built 10 of the 31 (VIP packs, launch fund, money cat, flip cards), 21 stay closed (O-W18-10). `150_2059` stays "no red point" until W13.
- `151_2041` (season state 0, `player.py:388-391`): replaced in W9 (moved to the tournament).
- `153_2001` (off-season 99, `player.py:383-386`): replaced in W11.
- `150_2071` (otherplayer, any-player artifact view): unchanged.

### 4. Wave 8 "Wave 9+" list (`2026-12-01-plan-b2-wave8.md:373-375`) → wave

| Item | Wave |
|---|---|
| Tournament `151_*` and its shops 15-18 (currency 72/73) | W9 |
| Guild start level (O-W5-7): Academy, donations, research lines 18+ | W10 |
| Carnival ident-18 progress push and its city red point (`model/RoleData.lua:346-347`, `view/ui/mainUI/GameToolsBtnPanel.lua:823`) | W10 |
| Island war and guild boss `150_*`; category 60 guild merit (TODO 369); nobility | W12, W13 |
| Crusade `152_*` | W14 |
| `148_*` | W15 (probe) |
| Cross-server `153_*` | W11 |
| Red envelopes (O-W7-8); battlefield `149_*` | not built (O-R-11; no `msgIDMap` entries) |
| Mystic divination daily/weekly souls if VIP rises | built in W19 (O-W19-4; run 35 rows 6-8; the reading is invented, an owner check) |

### 5. Open items of `docs/TODO.md` → disposition

| TODO line | Item | Disposition |
|---|---|---|
| 62 | The owner's own emulator pass | owner, out of every wave |
| 66 | "Plan B2: heroes" umbrella | docs: W9 ACC marks it historical |
| 172, 197 | Demon Onslaught won only at protocol level; roster problem | O-R-9 accept |
| 175, 195, 248 | Logcat client errors (`battleSce...:61`, `MainScene:1040`, `GameSceneOtherPanel:471`) | W16 client sweep: reproduce, patch only what reproduces |
| 214 | Refused purchase shows "Purchase successful" (stores 3, 11) | **Likely stale** since the Wave 6 header status (a refused `5_2136` floats and skips the listener). W9 ACC row checks a short store-15 buy |
| 238 | Catacombs rest the angel | game rule, accept |
| 250 | Divinity flat | O-R-9 accept |
| 256 | Card Master hidden | O-R-5 (reversed by O-W20-2, built in W20) |
| 261 | Slot 19 is the only red-point slot sent | W10 (carnival red point is the first second caller) |
| 263 | Chronicles chapter without its hero: no message | W16 optional client patch |
| 271 | O-W5-1 | **stale** (decided by power, amendment 30-11-2026); W9 ACC closes it |
| 289 | A new guild cannot donate | W10 (O-W5-7) |
| 297-300 | Cosmetics: ancient-arena coins header, GVE replay counter, arena header Power 5000, profile "Guild: None" until relogin, Hall of Merit 0/300 | W10 (Hall of Merit, guild name), W16 (rest) |
| 301 | `docs/dev-loop.md` §3/§6 name the gone `jbr` | W9 ACC docs edit |
| 313 | Arena ladder popup Lua error for a bot | **stale** (closed by run 19, `a2b10a8`); W9 ACC closes it |
| 325 | Friends search floats "Player found..." for any name | verify in W9 ACC (likely closed by Wave 6's header refusal plus patch 31) |
| 328 | Ancient-arena mails 1170/1171 | **stale** (1171 sent by `arena.roll_day`; 1170 is O-W5-4's coins rule); W9 ACC closes it |
| 335 | Guild vault: a refused chapter pick floats success; training dummy (chapter type 10) and 338008 not built | W10 |
| 339 | `5_2437` zero stub | **stale** (picnic registered in Wave 6); W9 ACC closes it |
| 369 | Category 60 guild merit skipped | W13 |
| 376, 378, 408 | `5_2140` unlock note; `5_2204` retry dialog accepted; `5_2140` never floated | accepted notes, no work |
| 411 | Banquet chest float shows the contents; `mercenary.py` logs as `server.modules.mercenary` | logger: **W9 B5**; chest float: W16 |
| 438 | Mass mail with `|` truncates | client behaviour, no fix |
| 467, 470 | Carnival failure blocks login; corrupt goddess-trial config locks the trial | accepted (fail-loud by plan); no stock trigger |
| 472 | `buy.buy_energy` spends in two commits (`buy_gold` has the same shape) | **W9 B5** |
| 474 | O-W8-2 kind 4 | default kept (table above) |
| 477 | `guild.py:158-162` docstring stale after patch 36 | **W9 B5** |
| 480 | Cosmetics: Add Friend hint width, rent "From" line overlap, carnival "Yesterday" wording | W16 client sweep |
| 484 | Energy purchases need VIP ≥ 1 | O-R-7; **W18**: VIP 1 is reachable, run 33 row 5 bought three at VIP 1 |
| 527 | Phone build | owner, out |
| 531 | "Wave 4: rune engraving" | **stale** (`5_2841` registered in `runeseal`); W9 ACC closes it |
| 534 | "Restore guides 11700/14202" | **stale** (14202 restored by Wave 5 C2; 11700 stays reported, run 22a); W9 ACC closes it |
| 537 | `.gitattributes` and small repo chores | W16 |

---

## The waves

Order: by what the player meets next, then by what a wave unlocks. The player is level 72; the next new unlock is level 75, the tournament, which today opens a hollow window. Guild-level content needs W10 first. The peak PvP is visible today but closes cleanly, so it waits.

### Wave 9: cross-server tournament against bots (detailed plan: `2026-12-02-plan-b2-wave9.md`)

- **Ids:** the 16 `151_*` above, with `151_2041` moved from `player.py`. 309 → 325 handlers; 133 → 117 unanswered.
- **Tasks:** A1 probe (run 24a), A2 schema and coins 72/73, A3 tournament core. In parallel: B1 point match, B2 master ladder and shared player panels, B3 reports and boards, B4 shops 15-18, B5 carry-overs (`buy.py` transactions, `guild.py` docstring, mercenary logger). Then C1 wiring and run 24.
- **Unlocks:** spending for currencies 72/73 (closes Wave 8's `151_2037` "out" row).

### Wave 10: guild progression (O-W5-7) and the guild's own loose ends

- **Ids:** none new; changes in registered guild, picnic, gve and carnival handlers.
- **B tasks, disjoint:**
  - B1 `guild.py`: O-W5-7 bot-member mirror in `_add_guild_exp` / the activity paths (`guild.py:274-363`), level 30 in ~10 days; the profile guild name (TODO 297-300). The Hall of Merit 0/300 moved to W13 (O-W10-4, O-R-4).
  - B2 `picnic.py`: research effects 7 and 8 at guild level 18+ (O-W6-9 kept them at 0).
  - B3 `gve.py`: training dummy (chapter type 10) and the join-day rule 338008.
  - B4 `client/build_assets.py`: patch so a refused chapter pick floats its refusal (`GuildChapterSelectedUI.lua:137-144`, TODO 335).
  - B5 `carnival.py` + `memory.py`: carnival ident-18 progress push and the city red point (second caller of the red-point slots, TODO 261).
- **Probe:** A1 checks the Academy at 15 and the wharf building at 22 on a copy raised by the new rule.
- **Unlocks:** W12-W14.

### Wave 11: peak cross-server PvP 巅峰跨服赛 (`153_*`, 9 ids)

- **Design:** a bot-simulated season (sign-up, group stage, knock-out, final) on O-R-2's calendar; `153_2001` and `153_2026` carry the real state. Fight type 32. Prize category 79 (`magic_money`) in A2. Store 22 with its discount rules. Mails 101500-101620.
- **B tasks:** core module (A3), group stage (`153_2005`, `2011`, `2013`), knock-out and final (`2015`, `2017`, `2019`), inspire and red packets (`2021`, `2023`), store 22 in `shop.py`, carry-overs.
- **Probe:** every window, as run 24a does for W9.
- **Status 03-12-2026:** built (plan `2026-12-03-plan-b2-wave11.md`, C1 `a2a7610`, 334 handlers); run 26 (ACC-W11, `docs/dev-loop.md` §7) passed 13 of 14 rows, the 14th (a hand-made outside-set line-up) not reachable in the client. Open: the level-72 test account does not qualify for the knock-out, the poll does not settle while the window is open, store 22 has no entry outside the window (`docs/TODO.md`).

### Wave 12: island war I (`150_*`, map, islands, mines, defence, battles)

- **Needs:** W10 (guild level 22) and O-R-3 bot guilds.
- **Design:** `sparda_schedule`, `sparda_island_info`, `sparda_efficiency(_fix)`; `GUILDWAR_*` timing, activity and protection variables.
- **B tasks:** core (A3: schedule, bot guilds, mine output); queue/world/land/guild island (`150_2001`, `2005`, `2035`, `2011`); mines (`2009`, `2015`, `2029`, `2057`, `2067`, `2075`); defence (`2013`, `2019`); battles (`2017`, `2021`, `2023`, `2025`, `2027`); records (`2031`).
- **Status 04-12-2026:** built (plan `2026-12-03-plan-b2-wave12.md`, C1 plus the B4 review fixes and `ROUT_WIN` 0.1 at `31c7164`, 352 handlers; O-W12-7 owner ruling: VIP 0 robs 4 a day and buys 3); run 27 (ACC-W12, `docs/dev-loop.md` §7) passed 13 of 14 rows, and row 13 is recorded: the client itself keeps the Docks closed on Monday 05:00-09:00, so states 3, 4 and 1 are not reached at real times. Merit is banked in `sparda.exploit` for Wave 13. Open: the buy alert always reads 200, and the Wave 12 nits (`docs/TODO.md`).

### Wave 13: island war II, merit and nobility

- **Ids:** boss 魔王入侵 (`150_2043`-`2049`, `sparda_boss_coming_*`), random events (`2037`, `2039`), ranks (`2053`, `2055`).
- **Merit and nobility:** category 60 guild merit (closes TODO 369; `picnic.py` treasure stops skipping it); nobility from merit (O-R-4; `player.py:86-87` sends real values; arena counts gain the nobility bonus, `arena.py:78-80`); `150_2059` red point.
- `2065/2069/2073/2077` stay unreachable (another district).
- **Status 07-12-2026:** built (plan `2026-12-04-plan-b2-wave13.md`, C1a/C1b at `5b92fb1`, 361 handlers); run 28 (ACC-W13, `docs/dev-loop.md` §7) passed all 16 rows: bank payout, chests, mine and rob merit, 战况 ranks and their mails, the boss (fights, tiers, 334108, mail 100250), donation and banquet nobility, Arena 6/5 at nobility 28. Open: the unapplied nobility effects (O-W13-2), boss stamina above the energy cap, cosmetics (`docs/TODO.md`).

### Wave 14: crusade GVG (`152_*`, 15 ids)

- **Needs:** W10 (guild level 30).
- **Design:** bot guilds on the crusade map (`crusade_building_info`, `crusade_npc_level_info`, `CRUSADE_POINT_*`); prize category 74 (`crusade_point`) and store 19; mails 101070-101100.
- **Status 07-12-2026:** built (plan `2026-12-07-plan-b2-wave14.md`, C1 merged at `567b7bf`, 17 ids, 378 handlers; the A1 probe was folded into the acceptance run); run 29 (ACC-W14, `docs/dev-loop.md` §7): 13 of 16 rows PASS as written, rows 6, 8 and 9 PASS with a deviation: the map in all six states, teams and sign-up, the match roll, crystal, a whole point with buys, a goddess, refill and 327938, the ranking, 统计 in End and Rest, mails 101070/101080 once, store 19 for 战功, the not-joined copy (338085). Fixed after run 29 and confirmed by run 29b: bot team ids 4-6 (`75df38c`, finding 1) and the defender cards' prize and finisher (`972a588`). Open: cosmetics (Power 5000, "Round 0"); owner decisions O-W14-3/12/15 to revisit.

### Wave 15: old island war and guild boss (`148_*`, 34 ids), probe first

- **Probe (A1):** can a solo player reach `ConsortiaBattleScene` at all (O-R-10)?
- **If not:** nothing is built and the zero stubs stay (no listener breaks today, because nothing is sent). **If so:** only the reachable sub-flows are built, reusing W12-W13's core.
- **Status 07-12-2026:** plan `2026-12-07-plan-b2-wave15.md`; run 30a (`docs/dev-loop.md` §7) confirmed zero `148_*` requests from the guild scene, the new war (mine fight and return, chest, boss entry, ranks, defence log), an arena and a crusade replay, the city rankings and the stamina window; 378 handlers unchanged; the 34 ids stay unanswered as "unreachable (O-R-10)". Row (e), the server-push door (O-W15-1, not used): an unprompted `148_2004` opens `ConsortiaBattleScene` with two Lua errors on the zero answer.

### Wave 16: closure

- Client sweep: the logcat errors that reproduce (TODO 175, 195, 248), the cosmetics (TODO 297-300 remainder, 480, banquet chest float), optional patches (chronicles hero message, O-R-8's error upload).
- TODO hygiene; repo chores (TODO 537).
- A last full inventory run that lists every still-unanswered id with its reason.
- **Status 08-12-2026:** built (plan `2026-12-07-plan-b2-wave16.md`, `50f3899` with pre-flight `399e7ee`; probe run 31a `4a4e083`). B1 island-war nits `70b75bb` (merge `89a7055`); B2 docs-only (O-W16-3: the banquet host keeps the rolled contents); B3 chores `5a15563` (merge `e0105e1`); B4 client patches 37-41 and patch 35 at font 17 `9702bd3` (merge `baf80ad`; patch 42 not built, run 31a showed the x12024 float for about 2.4 s); B5 `tools/coverage.py` `e8b558c`, `4002e4e`, `446de0d` (merge `3ee1654`); 378 handlers. Run 31 (ACC-W16, `docs/dev-loop.md` §7, `88112e8`): all 14 rows PASS, row 9 (patch 42) not built; server greps 0, logcat `LUA ERROR` 0, unanswered `150_2059` and `5_2039` only. The final inventory is `docs/protocol-coverage-2026-12-07.md` (C2, `02bbc78`). TODO hygiene (C3): every open box has its disposition; still open are the owner decisions O-W16-1, 4, 5, 6, 7, 8 and 9 on their defaults (O-W16-2 settled off, O-R-8 above; O-W16-3 closed with TODO 446) and the store-22 entry, which needs a re-check after run 31a saw a "Peak Shop" tab in the Ancient Arena shop. Ready for the owner's emulator pass, not shipped.

### Wave 17: nobility effects, real hero power, crusade bots, stamina over the cap, client error upload

- **Status 09-12-2026:** built (plan `2026-12-08-plan-b2-wave17.md`; merges A2 `a1a03da`, B1 `44aa125`, B2 `efb65f5`, B3 `8c30286`, B4 `f1c9f02`, B5 `441fca1`, B6a `89e1244`, B6b `7ebd2b5`, B7 `c63f6b8`, B8 `dc530ce`, B9 `a8027c2`, B10 `b159ce7`; into `master` at `d7159ff`); 379 handlers (`134_2001` added, O-R-8 built). Probe run 32a and run 32 (ACC-W17, `docs/dev-loop.md` §7, `b159ce7`): 16 of 19 rows PASS; row 7 (goddess free chest) not observable on stock data; row 13 (peak knock-out) FAILED and passed in run 34 after O-W18-14; row 17 PASS except a logcat count from input the run did not send (the `TaskBaseCell.lua:211` part fixed by patch 48 in W18). Inventory `docs/protocol-coverage-2026-12-09.md` (C2, `2a898a4`). Not built on purpose: the nobility battle specials (O-W17-2) and effects 6 and 7 (O-W17-3, now O-W18-12). Ready for the owner's emulator pass, not shipped.

### Wave 18: VIP progression without payment and five server-run activities

- **Status 09-12-2026:** built (plan `2026-12-09-plan-b2-wave18.md`; merges B7 `ad7e31b`, B1 `7ea6593`, B2 `2c029e6`, B3 `021d5a3`, B4 `f533980`, B5 `803fbc2`, B6 `b3e31dc`, C1 `4a88777`; the peak ladder fit `6c09268` (O-W18-14); client fixes `d45333a`); 379 handlers. O-R-6 and O-R-7 reversed: VIP exp from every diamond spent plus sign-in vouchers on the O-W18-2 ladder, a view-only VIP window, value and weekly VIP packs, the launch fund, the money cat and the flip cards (10 ids out of `CLOSED_IDS`, 21 stay closed). Run 33 (ACC-W18, `4a88777`): P1, P3, P4, P7 and rows 1-5, 9-12 PASS, P2 FAILED (icon clone), so the money cat and flip cards passed on the server only. Run 34 (`d45333a`, patches 47-49 and the fund price line): every row PASS, the flip cards and money cat in the client, and the level-72 copy reaches the peak knock-out (run 32 row 13). Inventory `docs/protocol-coverage-2026-12-09-w18.md` (handled 350, placeholder 23). Open: the peak field may be easy now (owner balance call), weekly-pack bits above VIP 12 not shown by the client, the O-W18-12 follow-ups. Ready for the owner's emulator pass, not shipped.

### Wave 19: nobility effects 6 and 7, keep the merchant, mystic divination, peak header

- **Status 10-12-2026:** built (plan `2026-12-09-plan-b2-wave19.md`; branch `plan-b2-wave19`, not merged to `master` yet); 380 handlers. Nobility effects 6 and 7 (O-W19-1), keep the merchant `5_2133` at VIP 14 for 6,880 diamonds (O-W19-2), mystic divination with the VIP 21 gate (O-W19-3, O-W19-4), the weekly bits above VIP 12 (run 35a: no patch). Run 35a (09-12-2026) and run 35 (ACC-W19, 10-12-2026): rows 1-8, 10 and 11 PASS, row 9 FAILED (peak report header 34110 against match view 39618). Owner decision 10-12-2026: scale the capped team's unit rows to the decided power; fixed in `6251af1`, run 35b (`9a26c65`) row 9 PASS; suite 2949 passed, 1 skipped. Inventory `docs/protocol-coverage-2026-12-10-w19.md` (`a5a0d2c`; registered 374, handled 351, placeholder 23, unregistered 69). Open: auto-inspire (O-W19-8), the divination reading as an owner check (O-W19-4), the stock `localVIP` typo, 329990 not adopted, a peak that may be too easy, a VIP-14 save with an old free stay (Activate still charges), the 21 closed activities, the S25 Ultra arm64 risk (APK armeabi-v7a only); known cosmetic: unit sums differ from the power by a few points. Ready for the owner's emulator pass, not shipped.

### Wave 20: wheels, Card Master, the wonderful activity, first recharge, gift codes, auto-inspire, peak unit sums

- **Status 11-12-2026:** built (plan `2026-12-10-plan-b2-wave20.md`; branch `plan-b2-wave20`, head `e731d63`, not merged to `master` yet); 380 handlers. O-R-5 and O-R-6 reversed: 13 of the 21 closed ids (the two wheels, Card Master, the wonderful activity, first recharge, gift code `LOA2026`), 8 stay closed (O-W20-13); auto-inspire from VIP 16 (O-W19-8); every peak entrant's unit rows sum to its team power; the slot 39 flip-card and slot 31 money-cat fixes (`d41c690`). Probe run 36a (P1-P4 PASS), run 36 (ACC-W20, `7272ba4`): 13 of 15 PASS, row 14 FAILED (money cat vanished at the second poll), row 15 reproduced the stock Launch Fund timer error; run 36b (`d41c690`) row 14 PASS. Suite 3060 passed, 1 skipped at `1b16e25`. Inventory `docs/protocol-coverage-2026-12-11-w20.md` (`dfeb096`; registered 374, handled 364, placeholder 10, unregistered 69). Open: the invented tables as owner checks (O-W20-4/5/6/7/9), the privilege-card tab of the wonderful window, peak auto sign-up (20280), the Launch Fund stock timer (Wave 21 patch 50), peak difficulty (Wave 21, limit 2.0), the VIP-14 free stay (Wave 21 B3), the client-only VIP gates (O-W19-6, Wave 21 B1), the `gen_luaj_stubs` line-ending test in fresh worktrees. Ready for the owner's emulator pass, not shipped.

### Wave 21: VIP backstops, the peak field at 2.0, the legacy merchant stay, Launch Fund timer

- **Status 11-12-2026:** built (plan `2026-12-11-plan-b2-wave21.md`; branch `plan-b2-wave21`, head `1c70601`, not merged to `master` yet); 380 handlers, `PATCHES` 61. Closed: the client-only VIP gates now have server backstops (O-W19-6, B1 `ba5f184`), the peak limit is raised to 2.0 by the owner's choice (B2 `b6ca42d`), the VIP-14 legacy free merchant stay no longer charges (B3 `d74e22d`), and the Launch Fund timer error is gone (patch 50, fixed in `1c70601`). Run 37 (ACC-W21, `9a7df94`): rows 1, 3, 4, 5, 10 PASS, row 2 FAILED; run 37b (`1c70601`) row 2 PASS. Suite 3088 passed, 1 skipped at `9a7df94`. Inventory `docs/protocol-coverage-2026-12-11-w21.md` (registered 374, handled 365, placeholder 9, unregistered 69; `150_2071` placeholder to handled). Open: plan rows 6, 7 and 9 not run (auto-inspire from a poll, Card Master and wheel boxes, mailbox frame), the per-team raise limit not checked in-game, the owner checks of the invented tables, the week hero and `20280` not built (O-W21-8), the `test_gen_luaj_stubs.py` CRLF test in fresh worktrees. Ready for the owner's emulator pass, not shipped.

---

## Risks

1. **Invented numbers.** Every wave from W9 on needs values the client never shipped (calendars, free attempts, points per win, bot guild sizes). Each is a named O-W/O-R constant, so the owner can tune it without a code hunt.
2. **Bot strength at the top.** Master ladders and island rooms field the arena's strongest bots (ranks 1-300, scale up to 1.3, `bots.py:60-64, 119`). A level-72 to 80 account may rarely win there. That is the elite tier by design; it is not a bug. **W21:** the peak field now follows the player (O-W21-4, `FIT_RAISE_MAX` 2.0, B2 `b6ca42d`); at 150 % of the field median 69 of 100 seeds qualify, and 26 bots out-power the player in run 37.
3. **Import cycles grow with every module that imports `bots`/`team`** (`bots`→`signet`→`player`, `team`→`level`→`player`, `arena`→`player`/`shop`; Wave 8 risk 1). Every wave keeps the fresh-interpreter import test.
4. **Guild-level dependency.** W12-W14 all hang on O-W5-7. If the owner overrules the default with "accept", those waves become unreachable and drop to "not built".
5. **Junctions and the other session on `master`:** as every wave (standing rule 4, Wave 7 risk 8).

## Out of scope (for the whole roadmap)

- Anything server-to-server, real other players, payments, the server-run activities without data (O-R-6: the 8 left closed after W20), red envelopes and battlefield (O-R-11). VIP progression (O-R-7) left this list on 09-12-2026: W18 built it without payment.
- The owner's own emulator pass and the phone build (TODO 62, 527).
- `git push` (never by an agent).
