# LOA private server — status and roadmap

Updated 11-12-2026.

## Done — Plan B1 "tutorial + hero summon + campaign chapter 1" (master, 32 commits `673e300..HEAD`, 257 tests)

Built and unit-tested: the config layer over the stock `.db` files, `5_2041` guide persistence, the
starting kit at character creation, `ClientHero` from `npc_info`/`hero_quality`/`hero_growth`, the
drop roller, item and hero payouts, the `5_2008` change notification, the tavern gacha, and the
campaign handlers (`5_2201` enter, `5_2203` finish, `5_2209` chapter chest, `5_2205`/`5_2207`
refused), the fight team `5_2327`, and the scripted first draws of the tutorial.
`docs/dev-loop.md` section 7 holds the six emulator acceptance runs of 23-10-2026
and 26-10-2026.

**Milestone 2 is MET on both halves, on 26-10-2026 (run 6 in `docs/dev-loop.md` section 7).
Ready for your own emulator pass.**

The tutorial half, on `LOA_API30`: both summons pay out, the guide reaches and persists **10160**
(twice, on two independent characters), a relaunch shows the main city with the guide resumed — no
intro, no guide battle — and a server restart keeps the database. `5_2327 QuerySelfTeamReq` is
handled (`server/modules/team.py`, commit `c3e6923`), so the campaign fight opens at all, with
**zero `LUA ERROR` in the whole run**.

The campaign half, as run 6 proved it on 26-10-2026: **stage 1-1 won, 3 stars, in 40 s; stage 1-2
won, 3 stars, in 48 s.** Drops are paid (粗布头巾 10000 x2 from 1-1; soul stone 500000 x10 and three
gear items from 1-2), gold and xp land, the player and all three heroes reach level **2**,
`last_level` is 10010, both `levels` rows stand at **star 3**, stage 2 is unlocked on the chapter
map, and both persistence checks are green — a relaunch resumes the guide at **10290** with no
intro and no guide battle, a server restart logs `login ok` with no `created character`. Zero
`Traceback`, zero `LUA ERROR`, zero `FATAL` in the run, and the unanswered-id list is unchanged.
The post-loss guide deadlock is **gone**. The chapter chest was **not** reached, and not for lack of
energy (61/62 left): guide step 10290, the 女神 summon, masks the chapter map, and that flow is
Plan B2.

Why it took five runs to get there. The tutorial's first gold and diamond single draws are
**scripted**: `variables.FIRST_GOLD_GACHA` 188000 pays hero 104000 and
`variables.FIRST_DIAMOND_GACHA` 189000 pays hero 210000, so the original tutorial team is
100000 + 104000 + 210000, not the one or two heroes a random roll handed us (commit `bc59fec`).
Even then runs 4 and 5 **lost** every attempt with the ultimates firing: hero ultimates are
**manual taps only** (`BattleHeroItem:onTouchHeroSkill`; the auto path is commented out below
player level 3), there is **no battle timeout**, the client fights with our `unit` block verbatim —
and three level-1 heroes do not clear the two waves of stage 10000. The stock server gave a new
character more: `variables.NEW_FIGHT_HELP_HERO` = NPC 1103009 冰雪女皇 (level 6, 2,098 HP, 222
power), memo "the hero that supports the newbie fights (stages 1-2)". **That support hero is now
implemented, server and client**: the rule in `server/modules/team.py` (`423a684`, narrowed to the
campaign fight type in `9bf9af6`) and Lua patch 11 in `client/build_assets.py` (`92dac3f`), which
builds a type-3 `team_base` unit that has no local counterpart in the line-up. Run 6's fight was
decided by it — **two casts of its own ultimate `3110001`** plus one knight cast, where seven hero
casts had lost the same stage. `team_base.fightAbility` stays the player's own heroes. One cosmetic
shortfall: the support NPC gets HP and rage bars but **no portrait card** in the HUD (stock draws
cards for the local line-up only). It fights and it casts.

One finding not patched, kept because it explains runs 2 to 5: after a **lost** first fight the
new-player guide deadlocked, its touch mask over steps 10180-10280 allowing only stage 2 (refused
as locked) while the equip step wanted item 10000, which drops only from stage 1-1. Winning 1-1
removes it, and run 6 confirmed that.

Nothing is shipped and nothing is confirmed until you drive it yourself.

## Leftover after the final pre-play audit (run 38b, 14-12-2026)

Run 38b re-tested run 38a's 94 high rows on the `final-audit` build (0baee75) at 1280x720:
57 fixed, 20 partly, 17 still, 0 not reached. Checks B-G (play.ps1 -FreshWorld, backups and
logs, 127.0.0.1 bind via 10.0.2.2, tutorial loss = 1 star, support-NPC HUD card, angel display
power, hourly ancient-arena coins, arena best-rank mail 1130) all passed; LUA ERROR 0, server
Traceback 0. Register, frames and contact sheet: `C:/tmp/loa-run38b/` (`register.md`,
`register-table.md`, `newproblems.txt`). Run 38a's 154 medium/low rows were not re-tested.
None of these blocks play.

- [x] **Closed by the fz wave (15-12-2026, branch `fz-final`, five packages heroes / world / generic /
      text / server in three rounds, 350 patches, 486 English images).** All 17 Still, 20 Partly and
      N-01..N-11 rows above, the "untested" medium/low rows of 38a that the packages owned, and the two
      open audit items (patch 12 now redraws a label whose size alone changed and measures lines as the
      engine spaces them; angel power is pushed on xp level-ups) were fixed or closed with a reason.
      Acceptance: run 39 (`C:/tmp/loa-run39/`, 92/107 PASS, 0 regressions of 38b's fixes) -> round 2 ->
      run 40 (`C:/tmp/loa-run40/`, 0 FAIL) -> round 3 -> run 41 (`C:/tmp/loa-run41/`, 12/12 round-3
      fixes PASS, one regression N41-04 fixed in 9279953) -> run 42 (peak tab + mail subject).
      Full suite on round 3: 3629 passed, 35 skipped. Request / round files: `C:/tmp/loa-fix-final/`.
- Closed with a reason, not changed: s60 x10 sweep button (stock VIP tip); mailbox 2-of-4 rows (built
  one per frame by the stock); merchant device flags and 5_2020; "Requires VIP 0" on nobility train
  slots (stock `train_info` vip_need 0 = no VIP need); "R/A/N/K/S" vertical title (f00203, deliberate).
- Owner decisions taken in the wave (say if you want them otherwise): peak auto sign-up from VIP 16
  (game table; the rules text says VIP 6), with the previous edition's line-up; patch 51 two-line
  button titles at 0.65 of the plate (~15 pt); Launch Fund line kept short so Buy stays on screen;
  power values above 10,000 read "112.7K", angel ranking above 10M "12.3M".
- [ ] **Left after run 41 (first-seen screens, low/medium, none blocks play):**
      N41-01 Guild Vault > Hidden Village > Rank: four side tabs in Chinese (个人单次积分 / 个人累计积分 /
      公会最高进度 / 公会); N41-02 same board: right column headers and "X400"/"X1200" past the panel,
      tab 4 "Position" column empty; N41-03 tab 3 footer "Chapter 1:0%" into "Rank: 1"; N41-05 first
      Angels open from the city keeps the city currency bar on top ("Collected 3/30" over the clock);
      N41-06 new-character intro: two speech bubbles overlap (maybe stock timing); N42-02 peak Upper /
      Lower Bracket views: the clock over the right end of "Finals", a magnifier on the Division
      Champion trophy.
      Frames: `C:/tmp/loa-run41/frames/` (`g-vrank*`, `intro-bubbles`), `C:/tmp/loa-run42/frames/peak-upper.jpg`.
- [ ] Not reached by any run yet: cross-server report tabs and red-envelope tabs (Showdown unlocks at
      Lv 75), celestial merchant shop, T-045 Aura, T-046 Advance, T-233 First Top-Up, a bag item with
      "Use Repeatedly", a train slot locked at Knight 1-Star, the 7-digit Midas Touch amount.
- [ ] Device theory to confirm: the Academy donation error (N39-02) went away with X-13 (JIT off for
      the stock 5_2462 listener, no `t[k] or {}` + insert). If it ever comes back, the JIT theory is
      wrong — `client-errors.log` is the place to look, logcat does not show it.

## Next — in order

- [ ] **Your own emulator pass.** `docs/dev-loop.md` section 7, "Pre-launch checklist for the next
      run": move `data/player.db` aside (never delete it), win stage 1-1 with the support hero —
      tap the cards while they glow — then the relaunch and server-restart persistence pass, and
      both greps at zero. The APK installed on `LOA_API30` is already the patch-11 build.
      **Open (Wave 16 C3):** O-W16-9, out of every wave; the box stays for the owner.
- [x] **Plan B2: heroes.** Level, star-up, gear, awaken, angels. Modules `hero`, `angel`, `item` per spec 3.1.
      **Historical (ACC-W9, run 24, 03-12-2026):** this was the umbrella for Plan B2 Waves 1-9; the
      status lines below are the record, and the open sub-items keep their own boxes.
      It also carries what Plan B1 left out and run 6 ran into: the **angel step 10290**, the
      **chapter chest** sitting behind it, the equip chain 10180-10210 (which needs **hero level 2**,
      reached after stage 1-2), and the **HUD portrait card for the support NPC** as a cosmetic.
      **Status 24-11-2026 (branch `plan-b2-wave1`, Phase A T1-T8 done, 473 tests; ACC-1 = run 7 in
      `docs/dev-loop.md` section 7):** the guide now runs through the equip chain (10210), the angel
      summon (10293), the angel line-up, Equip All with crafting (10313) and quality-up (10380) to
      10390 with no wedge; relaunch and server restart keep gear and angel. Open from that run: the
      **chapter chest** needs boss stage 10022 (the client counts only `once = 0` stages), which our
      three heroes lose without the support NPC; one stock-client `LUA ERROR` in
      `RoleEquipGetEquipPanel.lua:44` during the guided equip; the chat `11_2006` error (task B1).
      **Status 24-11-2026, later (Phase B, W1, E1 and prize categories 51/52 at `cc2c778`, 594
      tests; ACC-2 = run 8 in `docs/dev-loop.md` section 7):** sign-in, the 7-day gift (day 1 on
      the real world, days 3 and 5 with their arena and trial coins on a throwaway copy), the VIP-0
      purchase refusals, the 6-minute energy timer, mail and the shop pass, and so do relaunch and
      server restart. Zero `Traceback`, zero `LUA ERROR` (the chat error is gone). Open from that
      run: boss 10022 lost twice, so achievement kind 2 / guide 10400 and the chapter chest are
      still unreached; sweep needs level 8. A lost fight's guide burst can lower `guide_id` until
      the next relaunch re-saves it. Fixed on 25-11-2026: `5_2149` sell-all is answered
      (`56038c6`), and 累计签到礼包 / 已领取 / 已售 are in English (`b044af3`).
      **Status 25-11-2026 (boss 10022 diagnosis = run 9 in `docs/dev-loop.md` section 7, 605
      tests):** the loss is **not a server bug**. The server's `unit` block is what the client
      fights with and what the Attributes tab shows (level growth, gear and quality all land;
      `Power 1000` is cosmetic), the enemies come from the client's own tables, and by the engine's
      formula the three level-3 one-star heroes are about five times too weak for the wave-3 dragon
      (1,189 HP, 37 attack; two more losses, `09:06:29` and `09:11:38`). The original's levers for
      this point are listed in run 9 and are **design decisions for you**, none implemented:
      `5_2103 HeroSkillUpReq` (no handler; `spell_level_up` allows skill level 2 at hero level 3),
      Train with XP potions (`5_2139` is a stub), the free daily diamond draw (`gacha_info`
      2400000 `free_times 1`; charged 2,000 diamonds today) scripted by
      `FIRST_DIAMOND_GACHA_AFTER_NEWGUIDE` 182000 to pay a level-5 2-star hero (ignored today),
      `NEW_PLAYER_PRIZE` 10003800 (200 XP potions, 600 diamonds, 200,000 gold, a hero's worth of
      stones; delivery unknown, not granted), and extending the support NPC to 10022 (the memo
      says stages 1-2). One bug fixed on the way: a prize hero (7-day gift day 2's 3-star 304000,
      the 182000 pool) was born at star 1 level 1 instead of `hero_info.star`/`init_level`
      (`de0d03a`). Two corrections to the facts above: the boss stage shows a **2:30 timer per
      wave**, and the **angel's rage never rose** from its 50 % start in either fight (stock
      client path, not chased). The chapter chest, achievement kind 2 and guide 10400 stay behind
      10022 until one of the levers is chosen.
      **Status 25-11-2026, later (branch `plan-b2-wave2`, Wave 2 A1-A5 at `bdfc89c`, 667 tests;
      ACC-W2-1 = run 10 in `docs/dev-loop.md` section 7):** a fresh character **wins 10022** with
      3 stars on the first try. It got there through the free post-guide draw (`k=1`, 182000 →
      2-star 209000 at level 5), a stage-10012 grind to player level 8, skill upgrades (`5_2103`,
      skill0 Lv.9), and training with 242 potions of 1100 (233 bought for 69,900 gold) to hero
      level 17 "EXP Full". The chapter-1 chest, the kind-2 achievement (event 10920 via guide
      10400-10410) and guide 10451 (the fifth hero, 202000) follow, and relaunch and server
      restart keep spell levels, `trains` and `diamond_free_day`. Server greps 0. Logcat has 2
      `LUA ERROR`s: the known `RoleEquipGetEquipPanel:44`, and `AngelSkill:97` from the unbuilt
      `5_2323` (task B1), which is new in the unanswered list. Open from that run: the train
      screen does not refresh passive xp until it reopens; the post-fight guide burst also follows
      a win (`guide_id` 11208 → 10380); fight xp banks past the hero cap (Risk 5); angel levels
      pass the heroes' cap in training.
      **Status 25-11-2026, evening (Wave 2 B1-B7, W2 wiring and E2 daily tasks at `cebf90b`;
      ACC-W2-2 = run 11 in `docs/dev-loop.md` section 7, every row on a copy, `data/player.db`
      SHA-1 unchanged):** angel spell and aura upgrades, elite 110000 (3 stars, the frontier
      moves) with the elite item sweep (10 tickets, no energy), daily tasks (count, single claim
      and claim-all), the mystery merchant (appears at 600 energy, sells from store 2), angel
      trials (open, fight floor won, buff bought), the gold trial (manual run and the 20,000 rung)
      and the rune feed (no crash) pass, and so do relaunch and server restart. The hero trial
      enters, fights and logs a loss without using a run, but it was lost twice, and its first
      stage needs player level **40**, not 36. Server greps 0. `5_2323` has left the unanswered
      list and nothing new appeared. Logcat has 4 `LUA ERROR`s: `MMTaskListView.lua:29` on a
      single daily claim. Open from that run: the gold-trial **auto fight pays 0** (the client
      sends damage 0); **Deluxe Lunch claimed at full energy pays nothing** (`db.add_energy`
      clamps at the cap); the post-fight guide burst follows elite and angel-trial wins too;
      the angel passes the hero cap through passive training (19 → 29); sweeps do not count for
      Stage Slayer; the hero-trial V-VII cooldown and the draw "Again" ticket check were not
      reachable in this run.
      **Fixed 25-11-2026 after run 11 (unit-tested, no emulator run yet):** lunch and dinner energy
      may pass the cap (`357f804`); the gold-trial auto fight pays from the server's damage
      (`194f27f`); a single daily claim keeps the row `MMTaskListView` reads (`02f70ab`); the
      post-fight guide burst saves only the guide's own next step, so `guide_id` no longer falls
      to 10380 (`ff8ce25`); angels stop at the heroes' cap in training (`0ccf0d3`); energy and item
      sweeps count `times` toward Stage Slayer 10070 / 10080 (`7b1081a`); the draw screen's "Again"
      on a ticket card is refused without the tickets instead of charging diamonds (`589e039`).
      Ready for your emulator pass, not done.
      **Status 25-11-2026, night (Wave 3 A1 = run 12 in `docs/dev-loop.md` section 7, server
      `717b87a`, every level on a copy, `data/player.db` SHA-1 unchanged):** the level-up guides
      at 20, 25, 30, 35 and 36 run to the end, and the city stays usable at every level. The
      arena guide (15) stops at 11710, whose node only the Trial carousel registers, and the
      guild-vault guide (40) stops before 14203 in the guild scene. Both saved ids replay at
      every login and mask the city until Arena or Guild is tapped once (O-W3-2: no hard wedge;
      A1b is your call). Server greps 0, logcat `LUA ERROR` 0; new unanswered ids `7_3001`,
      `7_3009` (15) and `5_2403` (30, 40).
      **Status 27-11-2026 (Wave 3 ACC-W3-2 = run 13 in `docs/dev-loop.md` section 7, server
      `aa575ee`, every row on a copy, `data/player.db` SHA-1 unchanged; the world is the one
      restored after the 26-11 junction wipe, see the run's first paragraph):** 9 of 13 rows pass:
      the hero-trial 60 s cooldown, blessing with guide 14211-14215 (unit, slot, crystal), hero
      develop, radiance, the master dungeon with a signet drop, equip and level-up, breakthrough,
      rebirth, angel advance, and relaunch plus server restart. The five double-reward switches
      arrive closed, `ClientHero.signets` carries the worn ids by part, `max_level` survives the
      rebirth, and the artifact equip burst (7 pushes) is handled by the client. Server greps 0
      and no unanswered id (`5_2039`/`5_2623` are gone). **Open from that run:**
      - [x] **Store 7 cannot sell:** `ClientStore.item` (the soul stone it takes) is not sent, so
            every price is `inf`. `currency_refresh` is not sent either, so the send-away and
            refresh buttons are hidden (`5_2589` itself works). Fixed in `96b82c6` (item and
            `currency_refresh` sent, `5_2135` pays in that stone) and `9a5143b` (no usable stone
            refuses instead of raising); tests `273a853`. Not yet seen in the emulator.
      - [x] A sent-away celestial merchant is announced as leaving (`5_2022`) at every later login.
            Fixed in `7747458` (the leave fires once) and `4d54430` (a VIP's permanent store 2 is
            never told to leave). Not yet seen in the emulator.
      - [x] Signet essence is not pushed after a level-up; the header updates only at the next login.
            The notify was sent after the reply; fixed in `dbba839` and `41ee603` (only the essence
            notify before `5_2738`, the hero notify after it). Not yet seen in the emulator.
      - [x] The same for a signet decompose (`5_2739`/`5_2740`, found while fixing the level-up):
            fixed in `dbd0e26`. Not yet seen in the emulator.
      - [x] Demon Onslaught and the Divine Ruins second team were won only at protocol level (the
            client lost to Pandora twice; a one-angel account cannot field team 2, a game rule).
            Floor 1 has no chest, by the rules; its reward is the card draw, which works.
            **Closed (Wave 16 C3):** won't fix: O-R-9, accepted as a game rule.
      - [x] Logcat: `battleSce...:61` 'role' nil once mid-fight; `newtask/TaskB...:211` 'btn' nil
            (×20 via `MMTaskListView.lua:29`) and `TrainCe...:557` 'qualityVO' nil, both in a
            session driven by stray input.
            **Closed (Wave 16 C3):** won't fix: not reproduced; none of the three in the logcat of the
            17 later runs (Wave 16 Triage scan, runs 14-30a).
      Ready for your emulator pass.
      **Status 27-11-2026, afternoon (run 14 in `docs/dev-loop.md` section 7, server `9a84450`
      from a fixed export, every row on a copy, `data/player.db` SHA-1 unchanged):** the run-13
      fixes hold in the client. Store 7 names its stone ("Today I want Soul Stone (Mage)"), prices
      in whole stones, draws Refresh and Dismiss Herald, sells for stones, and refuses a short
      purchase without charging. Refresh changes the goods and keeps the stone. The leave notice
      fires once. A later appearance picks a stone again (209000) and sells. A worn signet's
      level-up shows the new essence and level at once with no flicker. Decompose shows the new
      essence at once. Regression (fight, relaunch, restart) clean; server greps 0; no unanswered
      id. **New from that run:**
      - [x] **Relaunch during a store-7 stay: the Divine Shop loops** (166 open/close cycles in
            36 s). The client keeps the stay only from `5_2020` (`RPGGame.lua:901-903`), which the
            server sends only at the appearance; login must re-send `5_2020 {7, onEnergyCost false}`
            while the stay lasts. Fixed in `e279615`; seen in run 15 (no loop).
      - [x] **"Send away" leaves the stall standing** until the next `5_2129` is refused: `5_2589`
            should queue `5_2022 {store 7}`. Fixed in `06f4c69`; seen in run 15 (she walks off at
            once, one leave line).
      - [x] Logcat: `MainScene...:1040` `setDisplayFrame` got a string when the city switched to
            its evening background at 15:00 (client side; maybe a regenerated `data/en` image).
            **Closed (Wave 16 C3):** patch 37 (B4 `9702bd3`); run 31 row 2: the 15:00 switch with no
            `MainScene.lua:1040`.
      - [x] **Demon Onslaught is a roster problem, not a server bug:** Pandora1 (81,811 HP,
            ATK 1,630) takes 60 % less from female heroes, and three of this account's five are
            women (effective attack −37 %). A two-man line-up lost faster (42 s). The units carry
            their Wave 3 bonuses; winning needs the recommended male heroes, which the account
            lacks. Design decision for you; no fix proposed.
            **Closed (Wave 16 C3):** won't fix: O-R-9, accepted (roster, a game rule).
      **Status 27-11-2026, evening (run 15 in `docs/dev-loop.md` section 7, server `662342e`
      from a fixed export, every row on a copy, `data/player.db` SHA-1 unchanged):** the Wave 4
      systems run in the client. Pass: store 7 (sell, send away, quiet relaunch, the `5_2020`
      re-send), store 2 for a VIP, the signet set (A4) and the artifact set line (A5), profile
      (avatar, free rename, 1000-diamond second rename), upgrade soul, divine soul (pray, a
      one-coupon call-up to tower 4 with no Lua error, equip), chronicles (guide, one star, 4/5
      attempts, the 3-star box), awakening to idx 6 with the skill kept after a relaunch, the
      assistant (gold trial and one hero-trial win in its log), divinity, rune engraving
      (HP 120 → 125 at 4 %), star soul (unlock for 10, free first reset), divine beast, and
      relaunch plus server restart. Catacombs partial (fight 1 won in the client, fight 2 lost,
      the rest at protocol level, then a real sweep). Server greps 0; `5_2169` is the only
      unanswered id. **Open from that run:**
      - [x] **A refused purchase shows "Purchase successful" and a Sold stamp** (stores 3 and 11):
            `shop.py:355-360` refuses price types 51 (arena coins) and 61 (artifact smelt currency)
            with 327681, but the `5_2136` listener (`AllShopUI.lua:911-960`) never reads a status.
            Store 11: the shop now charges type 61 from `players.artifact_smelt` (short answers
            337006 神器精华不足) and pushes the `artifact_smelt` field. Store 11 seen in run 16:
            160 bought for type 61, counter 250 → 90, item +20, slot Sold; too little currency is
            refused by the client itself ("Artifact Essence Insufficient", nothing sent).
            Store 3 (type 51, arena coins) stays refused on purpose: it belongs to the arena wave.
            **Stale (Wave 8 Triage, 02-12-2026):** store 3 sells now; `shop.CURRENCY_FIELDS` maps
            type 51 to `players.arena_point` (short: `STATUS_NOT_ENOUGH_ARENA_COIN`).
            **Run 24 (03-12-2026), store 15 short buy:** with 0 coins the client floats "Qualifier
            Tokens Insufficient" and sends no `5_2135` (row 8), as run 16 saw for store 11; no
            refused purchase reached the "Purchase successful" path.
            **Closed (Wave 16 C3):** stale: header refusals since Wave 6; store 3 sells (Wave 8); run 24
            row 8 short buy refused by the client.
      - [x] **Chronicles: `serverGetAlertAry` nil** (`RecallLevelListUI.lua:272`,
            `RecallAwardList…:79`, 5 `LUA ERROR`). The client creates the array only on a
            `5_2008` red-point notify (ident 10, `RoleData.lua:273-277`), which the server never
            sent. The main-city panel asks for it with `5_2039` (ctor and every 60 s,
            `GameToolsBtnPanel.lua:102-120`), so `memory.py` now answers `5_2039` with that
            notify, slot 19 = 1 while a chronicles box is claimable (player.py no longer
            registers `5_2039`). Seen in run 16: 0 Lua errors over the lists, a win and a box
            claim; the Trial dot shows while a box is claimable and clears one cycle after it.
      - [x] **`5_2169` can be answered empty:** the zero stub already sends an empty
            `QueryAvatarListRes` and the avatar panel opens without a crash, also with an explicit
            empty handler (tested on a throwaway export). `player.py` now registers it with the
            empty list: the list holds the timed special heads (imgType 4,
            `GruopInfoCtr.lua:162-181`), which the server has no source of. Seen in run 16: the
            panel opens on the `len=0` answer, 0 Lua errors, no "no handler" line.
      - [x] Catacombs: each fight rests its angel, so a one-angel account clears one stage per
            floor (as Divine Ruins). The sweep pays at once and its 20 s-per-floor cooldown is
            never shown, so the early-finish price could not be checked in the client.
            **Price checked in run 17 (30-11-2026)** on a copy with the cooling state prepared
            (a floor cannot be won by hand inside the 40 s of a 2-floor sweep): the dialog says
            40 diamonds and the server charges 40 (A2 holds).
            **Closed (Wave 16 C3):** won't fix: a game rule; the price was checked in run 17.
      - [x] Guide 14301 is never saved (64 saves 14302, then 14304); the guided path itself ran.
            By design, no code change: the level-up panel saves function 10460's
            `new_player_guide_id` 14302 directly (`MMPlayerUpgradePanel.lua:172-176`), and row
            14301 has `is_save` 0 (`NewGuideManager.lua:402, 723`). Written up in `memory.py`.
      - [x] Logcat: `GameSceneOtherPanel.lua:471` 'chatTxt1' nil when the merchant is sent away
            during her speech bubble (client timer race).
            **Closed (Wave 16 C3):** patch 38 (B4 `9702bd3`); run 31 row 3: dismissed inside the
            bubble, no `GameSceneOtherPanel.lua:471` at +15 s.
      - [x] Divinity values are shown and applied flat (HP +1); whether the stock game meant a
            percentage cannot be told from the client.
            **Closed (Wave 16 C3):** won't fix: O-R-9, accepted as is.
      **Status 27-11-2026, late evening (run 16 in `docs/dev-loop.md` section 7, servers
      `a8f516e` and `8c7a8ac` from fixed exports, every row on a copy, `data/player.db` SHA-1
      unchanged):** the three run-15 fixes pass in the client. Server greps 0, no unanswered id,
      logcat `LUA ERROR` 0. **New from that run:**
      - [x] **The red-point notify removes Card Master from the city** (slot 24 = 0 →
            `removeBtn2(90010)`, `GameToolsBtnPanel.lua:868-876`). 90010 is blacklisted and its
            ids are closed (`activity.py:42, 55-59`), so this matches the server's intent; your
            call whether it should come back. GM Store, Resource Store and Super Discount stay
            hidden only because 90380-90400 are blacklisted (`GameActivityBtnPanel.lua:764-767`).
            **Closed (Wave 16 C3):** won't fix: O-R-5, Card Master stays hidden (90010 blacklisted).
            Wave 18: unchanged, O-R-5; Card Master's ids stay in `CLOSED_IDS` (O-W18-10).
            **Reopened (Wave 20):** O-W20-2 reverses O-R-5; W20 built Card Master and the city button is always
            on (slot 24 = 1); run 36 row 3 PASS (the draws, tickets, exchange and boxes).
      - [x] Slot 19 is the only red-point slot the server sends; any later feature that should
            light a city button (slots 1-48) has to be added to the `5_2039` answer.
            Closed by ACC-W10 (run 25, 03-12-2026): Wave 10 B5 sends slot 14 (Launch Carnival) next
            to 19; the city dot shows while a task is claimable and clears after the last claim.
      - [x] A chronicles chapter whose `hero_req` hero you lack (Vampires, 204000) does nothing
            on Challenge, without a message (client gate).
            **Closed (Wave 16 C3):** won't fix: not reproduced; run 31a row (c) shows the x12024 float for
            about 2.4 s after `onEnterFight`'s dump, so patch 42 was not built (run 31 row 9 skipped).
      **Status 30-11-2026 (run 17a, Wave 5 A1, in `docs/dev-loop.md` section 7; export of
      `88990fc` with temporary arena handlers, every fight on a copy, `data/player.db` SHA-1
      unchanged):** the client **replays a server-built arena report** (first attempt, `LUA
      ERROR` 0), but it **never sends `211_2253`**: `BattleFactoryArena.lua:144` needs
      `self.data.reporterId`, which no stock Lua sets (`ArenaBattleLine.lua:118` is commented
      out). The end screen shows the client's own result, the float the server's.
      - [x] **O-W5-1 for the owner:** the default (client decides through `211_2253`) cannot
            work; A1's fallback is "the server decides by power". The fight logic of B1/B2/B4 waits on that call.
            Stale, closed by ACC-W9 (run 24): decided by power (amendment 30-11-2026), and the
            Wave 9 relay decides the same way.
      **Status 30-11-2026, midday (run 17 = ACC-W5 in `docs/dev-loop.md` section 7; export of
      `e343e17`, APK rebuilt with patch 29, every row on a copy, `data/player.db` SHA-1
      unchanged):** rows 1, 4, 5, 7, 8, 10 PASS; 2, 3, 6 PARTIAL; 9 and 11 FAIL. The replay's end
      screen matched the server on all four replayed arena fights (closest: 31197 vs 32063), so the
      rout factors stay. A VIP 0 account creates a guild through the button. Server greps 0;
      logcat `LUA ERROR` 3. The `master` fixes after `e343e17` (`ba979e8..359bb38`) are not in
      this run. **New from that run:**
      - [x] **Bots can field hero 999000 "Mystery Hero"**, whose spells the client lacks: the
            replay hangs on an empty stage (`BattleUnit` `initSkillInfo`, `mainSkill` nil) and the
            app must be relaunched (arena rank 1444; also in rank 1's detail). Drop such heroes from
            `Config.stock_heroes` for bots.
      - [x] **`7_3008` (bot detail) sends five hero slots**; `ChallengeCommonLayout.lua:38-44`
            reads six and raises, "Power: 0".
      - [x] **City leaderboard, arena tab: Details asks for id 0** (`5_2033` refused 335093,
            `7_3007` refused 331011), empty panel. The `7_3025` rows reach this path without the
            bot's id.
      - [x] **A new guild cannot donate**: the Academy unlocks at guild level 15
            (`guild_building_info` 19000) and the guild of one starts at 1 with only arena activity
            for exp. Your call (O-W5-7): start higher, another exp source, or accept it.
            Closed by ACC-W10 (run 25): O-W5-7 built in Wave 10 B1 (empty seats mirror the player's
            activity); one arena fight took level 14 to 15, the Academy opened and a gold donation went in.
      - [x] **C2:** restore guide 14202 (it reached 14203 and finished at 14204 with a guild);
            keep 11700 reported (11710's node is in the Trial carousel, inert until level 25).
      - [x] Unanswered ids new since run 16: `150_2059` SpardaRedPointReq (arena hub, sends
            nothing), `5_2435` QueryPicnicPriceReq (Banquet Hall; its zero stub raises
            `sociatyparty` `ipairs` nil), `5_2619` FriendVerifyReq (leaderboard row).
      - [x] Cosmetic: ancient-arena coins show in the header only after the shop is reopened; the
            GVE replay's own damage counter disagrees with the server's (end screen right); the
            arena header always reads Power 5000; the profile reads "Guild: None" until the next
            login; the Hall of Merit stays 0/300 after donations.
            ACC-W10 (run 25): the profile guild name is **closed** (Wave 10 B1 pushes `5_2474` after
            the create; the profile reads the new name at once). The **Hall of Merit 0/300 is re-filed
            to Wave 13** (O-W10-4, roadmap O-R-4): it is the nobility panel (`Sociaty_RANK` 55008 →
            `UI_SOCIATY_BANNERET`, `SociatyBanneretUI.lua:98-100, 161-166` draws `nobility_exp`
            against `nobility_level_info.exp`; level 0's text says donations raise it), so it needs
            nobility exp with its effects. The other cosmetics stay for the Wave 16 sweep.
            Wave 12 (run 27) banks the island-war merit in `sparda.exploit` for that Wave 13 work.
            ACC-W13 (run 28): the **Hall of Merit part is closed**: a gold donation reads 骑士 1★ 0/1500
            (row 13), the Wave 12 bank of 500 pays 骑士 1★ 200/1500 (row 2). The other cosmetics stay.
            **Open (Wave 16 C3):** the coin header is closed stale (run 31a row e, run 31 row 12: 460 → 840
            at the first open after the win); the GVE replay counter is won't fix (the replay counts its
            own replay, the end screen shows the server's figure); Power 5000 stays open as O-W16-4,
            default no change (the client reads `ClientHero.ability`).
            **Closed (Wave 17 C3):** Power 5000 by B1 (O-W17-7, `ClientHero.ability` = `bots.power`, merge
            `44aa125`): run 32 row 3, hero panel Power 8139, arena header 41444, no 5000 anywhere. The Hall
            of Merit 0/300 was already closed by ACC-W13 (above).
      - [x] `docs/dev-loop.md` section 3/6 still name Android Studio's `jbr`, which is gone from
            this PC; run 17 built with `C:/Program Files/Java/jdk-21.0.10`. Corrected in the ACC-W9
            (run 24) commit: both sections now name the JDK 21 path.
      **Status 30-11-2026, afternoon (run 18 in `docs/dev-loop.md` section 7; export of `913ef9b`,
      same APK, every row on a copy, `data/player.db` SHA-1 unchanged):** the run-17 fixes hold in
      the client. No bot fields 999000 at any of the 2000 ranks (run 17's export: 128), and rank
      1444 replays to its end; the bot detail draws six slots with the card's power; the city
      leaderboard's Details fills with no refusal; each arena fight adds 100 guild activity (Lobby
      300/500 after three); the Banquet Hall opens (Common 1000; Deluxe hidden under VIP 4); the
      ancient arena's paid refresh (10), buy (200) and cooldown reset (100) charge right; guide
      14202 resumes after a relaunch and finishes at 14204. Server greps 0; `150_2059`, `5_2435`
      and `5_2619` are no longer unanswered. So the run-17 items above for 999000, `7_3008`, the
      leaderboard id 0, C2 14202 and the three ids are done. **New from that run:**
      - [x] **Arena panel ladder (排行) row popup raises a Lua error for a bot**: `AddFriendPanel.lua:223`
            sends `5_2619 {id = -rank}` into the `uint32` field (`protobuf.lua:248 negative
            number`), from `ArenaRank.lua:203`. Non-fatal; Details still works. Needs a
            non-negative bot id on that ladder too, which `7_3007`/`7_3011` (`int32`) must accept.
            Stale, closed by ACC-W9 (run 24): fixed by run 19 (`a2b10a8`, positive bot ids).
      - [x] `5_2613 FriendApplyReq` (Add Friend) is unhandled: zero stub, the popup closes silently.
      **Status 30-11-2026, evening (run 19 in `docs/dev-loop.md` section 7; export of `2196ba1`,
      same APK, `data/player.db` SHA-1 unchanged):** bots carry id 2,000,000,000 + rank on every
      panel (`a2b10a8`): the arena ladder popup sends `5_2619` with no Lua error, the ancient
      arena lists, fights and refreshes with the new ids, `7_3011` resolves by power both ways.
      `5_2613` is answered (`2196ba1`), `5_2611` FriendQueryReq too (`a5fbaa4`). The arena win is
      one transaction and a rolled-back fight drops its queued pushes (`3ec30f8`, `c39a546`).
      Suite 1384 passed / 1 skipped at `a5fbaa4`. **Open from runs 17-19 and the scout pass:**
      - [x] **Friends search floats "Player found, waiting for their response...."** for any name
            (`FriendApplyRes` has no status, so the server cannot refuse). Honest fix = a client
            patch saying friends are not available; or leave it for Wave 6. Owner's call.
            Closed (run 24, 03-12-2026): an unknown name (`QADELETEnobody`) floats "Unknown player
            nickname" from the server's 327960 header refusal, and the list stays empty.
      - [x] **Ancient arena mails 1170 (best rank) / 1171 (daily rank at 21:00) are never sent**
            and the plan has no rule for them (`plan:90` ties 1171 to store 10, likely misplaced).
            Mirror the arena's daily 1110? Owner's call. **Corrected (Wave 8 Triage, 02-12-2026):**
            1171 is sent by `arena.roll_day` (`arena.py:223, 260-262`); only 1170 is never sent.
            Stale, closed by ACC-W9 (run 24): 1170 is O-W5-4's coins rule (roadmap §5).
      - [x] **Ancient arena refresh stores nothing** (by plan, `plan:96-98`), so `7_3035` accepts
            any rank in `[0.7·rank, rank)`, not only the four offered (`toparena.py:457-460`).
            Closed by `a1a07f9` (`top_arena.offered`); run 22 row 5 on the emulator.
      - [x] **Guild vault: a refused chapter pick floats success.** `GuildlevelChangeChapterRes` has
            no status; `GuildChapterSelectedUI.lua:137-144` floats d00151 on every answer
            (`gve.py:725-742` refuses 338007 / 327681 silently). Needs a client patch to show it.
            The training dummy (chapter type 10) and the join-day rule 338008 are not built.
            Closed by ACC-W10 (run 25): the header refusal (Wave 10 B3, no client patch; B4 dropped)
            floats "Chapter already cleared" with no d00151; the dummy is listed after a passed
            chapter and fights (score, 100 vault coins, one attempt); 338008 refuses a fight on the
            day the guild was joined, attempts unchanged.
      - [x] **`5_2437` PicnicCreateReq** gets the zero stub: the client shows a created banquet,
            no row exists, `5_2445` is unhandled too. Wave 6 (picnics 5_2431-5_2456).
            Stale, closed by ACC-W9 (run 24): the picnic ids are registered since Wave 6.
      - [x] Guide 11700 stays in `guide.REPORTED_AS_FINISHED` (`guide.py:37`) until node 11710 is
            reached (Trial carousel, level 25); runs 18-19 did not retest it. Closed by run 22a: no
            shipped panel registers node 11710, so `{11700: 11750}` stays at every level (B5 dropped).
      - [x] `grant_prizes(commit=False)` still commits through `mail.deliver` on item overflow and
            through `db.add_player_xp` for an xp prize; unreachable for the arena (diamonds only).
            Closed by `b53f342` (helpers and `mail.deliver` honour `commit=False`).
      **Status 01-12-2026 (run 20a = Wave 6 A1 in `docs/dev-loop.md` section 7; export of `3afa901`,
      `data/player.db` SHA-1 unchanged):** a body status does not float (`ArenaResetCdRes` 331010 →
      "Cooldown cleared", success branch), so "Status" stands; the ident-20 push re-asks `5_2611` and
      lights button 23 (B1 keeps it); history lines show only with the client's XML-wrapped `words`
      (B2 echoes them verbatim); a `5_2458` friend line spoken by the player with no friend open
      raises `FriendsMsgManager.lua:101`.
      **Status 01-12-2026 (Wave 6 A1b, `docs/protocol.md` open question 1):** the native header status
      is `u32 @20`, read only when `u32 @16` = 2 (`libgame.so` `unSerializeMsg` `0x593cdc`); 331010 sent
      that way floats "No battle cooldown" and skips the success branch. **Follow-up:**
      - [x] **Refusals float natively** (server side, branch `w6-status`): `framing.encode` writes flag 2
            at offset 16 and the status at offset 20 when `status` is non-zero; the dispatcher takes it
            from a non-zero `Res.status`, else `session.reply_status` (status-less Res); its own
            exception / undecodable-body path answers 327681 instead of 1. Not run on the emulator.
      - [x] Client patch for `MMMsgDispatcher.lua:127` `msg[status]` (undefined global, raises after
            every native float): patch 32 (`669625e`), also the same typo at `:139`. Patch 31 kept:
            its "found" half still needs the list; its refusal half is redundant once 5_2613 refuses.
      **Wave 6 status (01-12-2026, C1 on `master`; plan `docs/superpowers/plans/2026-11-30-plan-b2-wave6.md`;
      not run on the emulator yet):** friends, picnic and mercenary are registered (307 handlers);
      spar refusals (`5_2513`) and an unknown banquet (`5_2445`, 333582) refuse through the header
      status; client patch 33 lets the `5_2034` refusal close the player panel.
      - [x] **O-W5-10 (Divine Ruins guild hire) is closed as O-W6-8**: the guild camp stations the
            player's heroes for gold; the hire list is empty in a guild of one (`mercenary.py`).
      - [x] **Category 60 (公会功勋, guild merit) is skipped with a log** in the banquet treasure
            (`picnic.py` docstring "Treasure") until the island war is built.
            Wave 12 (run 27) banks island-war merit in `sparda.exploit`; category 60 and paying that
            bank are Wave 13. Closed by ACC-W13 (run 28 row 14): a Common banquet's treasure pays
            `(60, 0, 100)` as nobility exp 0 → 100, no "is not kept" line.
      - [x] **Picnic create's `grant_prizes` is not fully atomic**: `db.grant_item` and `add_energy`
            commit on their own, so a failure after them leaves the grant written. Closed by `b53f342`;
            run 22 row 8 (Common banquet, treasure and `picnic_daily` +1) unchanged in the client.
      - [x] **The `5_2130` merchant-timer float is UNSURE**: needs an emulator check (`mystery.py:130`).
            Closed by run 22a row (c): 329986 in the header, the merchant walks out, no float, no Lua error.
      - [x] **`5_2140` is safe only while the client's unlock matches `function_unlock(10040)`**; a
            change on either side reopens it.
            **Closed (Wave 16 C3):** accepted note, moved to "Known client behaviour".
      - [x] **A `5_2204` refusal shows the client's 6 s retry dialog.** Accepted.
            **Closed (Wave 16 C3):** won't fix: accepted.
      - [x] **The guild-hall research lines (building 21000, effects 7 and 8) are not applied at guild
            level 18+** (O-W6-9 keeps the discount and the cook extra at 0; `picnic.py` docstring "Tech").
            Confirmed closed by ACC-W10 (run 25): at guild level 18 the stock client shows 970 / 4850,
            the Deluxe create charges 4850, the cook dialog reads "Tech Bonus +1" and the settle mails 72.
            Out (Wave 8 Triage, O-W8-10): unreachable while a guild starts at level 1; it follows the
            owner's guild-level question O-W5-7.
      - [x] **C2 expects 42 `patched` lines** from `py -3.14 -m client.build_assets` (patches 30-33
            added; `PATCHES` has 42 entries). Since patch 34 (`e34a86e`) the count is **44** (run 22).
      - **Run 20 (01-12-2026, `d340f6d`, `docs/dev-loop.md` §7):** C2 built and installed (42 `patched`,
        `lastUpdateTime` 01-12-2026 10:27:42); rows 1, 3, 4, 5, 6, 8-13 PASS, 2 and 7 PARTIAL, 14 and
        5_2130 not reached; server `Traceback|ERROR` 0, `LUA ERROR` 0, no unanswered id. Ready for
        Stefan's emulator pass.
      - [x] **Friend delete with the window open ends in c00160** ("The network's acting up"): `5_2608`
            and the ident-20 `del` push each make the window send `5_2611`, and the client's send lock
            (`MMNetManager.lua:493-571`) loses its timer (run 20 row 2). Fixed: `5_2607` queues no push.
            The `5_2608` listener already re-asks and closes that chat (`FriendsChatUI.lua:319-330`), and
            the `del` mark-read (`FriendsMsgManager.lua:63-71`) has nothing to clear (bots never speak,
            `has_new_talk` is always false). Needs an emulator re-check.
            The same rule takes the `reply` push off a successful `5_2613`: the search's `5_2614`
            listener re-asks `5_2611` inside the open window (`FriendFindPanel.lua:186-195`), so the
            push's re-ask would hit the same lock (read from the client, not seen in run 20, whose
            search was the `abc` refusal). Cost: no dot on the city Friends button after an add from a
            player's panel. `notify.friends_changed` stays, with no caller.
      - [x] **The Divine Ruins hire tile floats no x04020**: `5_2348` without `rents` opens an empty
            selector silently (run 20 row 7). Closed with no code change: the listener is registered
            before the `5_2347` send (`SociatyRentLineUI.lua:79-83`), but it floats only when
            `msg.rents == nil` (:152-156), and pbc never hands nil for a repeated field. `decode` sets a
            default table on every message (`scripts/protobuf.lua:482-505`), whose `rents` is read
            through `_reader:message_repeated` (:122-135) and is `{}` for zero entries. No wire content
            can reach the float, so the stock game showed the same empty selector. The
            `mercenary.py` docstring said the opposite and is corrected.
      - [x] **`5_2140` never floated in run 20** (82 answers, all `status` 0); the `5_2130` check is still
            open: no merchant appeared on any copy (run 20 row 15). The `5_2130` half is closed by run
            22a row (c).
            **Closed (Wave 16 C3):** stale: the `5_2140` half is an accepted note (moved to "Known client
            behaviour" with the unlock coupling); `5_2130` closed by run 22a row (c).
      - [x] **Small run-20 notes**: ~~a friend's detail reads "Rank: None"~~ (closed: the client's own
            literal, the friends row opens the panel with `rank = "无"`, `FriendsChatUI.lua:207-209`; not
            server-fixable, Wave 7 Triage); the banquet chest float comes
            with the treasure's contents instead of a chest item; ~~`mercenary.py` logs as
            `server.modules.mercenary`~~ (closed: Wave 9 B5 `2716d5a`, it logs as `loa.mercenary`).
            **Closed (Wave 16 C3):** won't fix: the float is the client's fixed text c00298 ('chest sent to
            the bag'), stock gives the chest item 1100000/1101000, but this server opens no class-99 items;
            granting the contents directly is the playable equivalent (O-W16-3).
      **Status 01-12-2026 (run 22a = Wave 7 A1 in `docs/dev-loop.md` section 7; export of `e69b5c6`,
      `data/player.db` SHA-1 unchanged):** B2 and B5 are dropped. With 40020 blacklisted the client
      starts the `134_2001` upload after a Lua error but `protobuf.encode` raises inside the error
      handler (likely `attachments = ""` for a repeated field), so nothing is sent; 40020 stays off.
      Guide 11700 at level 25 replays from 11701 but no shipped panel registers node 11710
      (`ArenaTypeSelectPanelNew` overrides `init`, `TryTypeSelectPanelNew` lists no 11710), so
      `REPORTED_AS_FINISHED = {11700: 11750}` stays at every level (closes the 11700 item above and
      the Wave 4 "restore guides" line for 11700). The merchant timer: `5_2129 {type 2}` → 329986 in
      the header, `5_2022`, the merchant walks out, no float seen, `LUA ERROR` 0 (closes the `5_2130`
      UNSURE item). Wave 7 registers 309 handlers.
      **Run 22 (01-12-2026, Wave 7 C2 and ACC-W7, export of `5cbfbde`, `docs/dev-loop.md` §7;
      `data/player.db` SHA-1 unchanged):** APK with patch 34 built and installed (44 `patched`,
      `lastUpdateTime` 01-12-2026 15:51:33). Search add of `Medusa 2`, guild rename (6000 diamonds,
      333603 on the same name, the profile panel updated by `5_2474` without relogin), mass mail
      ("QADELRNGuild Mail"), the ancient-arena offer (open, refresh, reopen, fight, restart), the banquet
      after `b53f342`, relaunch and restart: all PASS. Server `Traceback|ERROR` 0, `LUA ERROR` 0. Ready
      for Stefan's emulator pass. **Open from run 22:**
      - [x] **A refused mass mail floats "Guild mail sent!"** and no refusal float: the client floats
            h12042 before the answer (`SociatyMainEmailDetailedPanel.lua:64-67`) and the header 327681
            ("Internal system error", spaces-only content, `5cbfbde`) showed in no frame at about 0 s,
            1 s and 3 s. Nothing is stored. Needs a client patch if it matters. Closed by patch 36
            (O-W8-8); run 23 row 7: a spaces-only mail floats "Internal system error" only.
      - [x] **A mass mail containing `|` shows only its part before the first `|`**: `MMTools:getResultTxt`
            (`utils/MMTools.lua:2437-2470`) splits template and fill on `|` (the body template has one
            slot). Client behaviour, no fix (Wave 7 B1 render note).
            **Closed (Wave 16 C3):** won't fix: the client's template (`MMTools.lua:2437-2470`).
      - [x] **The Add Friend field still reads "Up to 6 characters"** after patch 34 (field placeholder,
            not the check); a bot name of up to 27 is accepted. Cosmetic; a text patch if wanted.
            Closed by patch 35 (O-W8-7); run 23 row 8.
      - [x] **`151_2037` (cross-server shop tabs, stores 15-18) gets the zero stub**: sent when such a tab
            opens in the all-shops window (`view/ui/AllShopUI.lua:597-615`), functions 10700/10710 unlock at
            level 75; the stub hands `max_point_rank = now_master_rank = 0` to
            `StoreDataHelp:getCrossShopData`, which marks rows by `min_rank`. Not traced (Wave 7 Triage).
            Out (Wave 8, O-W8-10): no currency 72/73 exists to spend there.
      **Status 01-12-2026 (run 23a = Wave 8 A1 in `docs/dev-loop.md` section 7; export of `cad2002`,
      `data/player.db` SHA-1 unchanged):** B1, B2, B4 (no exceptions) and B5 are built. The carnival
      window draws a full `5_2581` answer and `5_2583` arrives as `{event_id}` (the popup shows the
      row's own `drop`; a done task needs `progress >= num`); the goddess shop sells with type 52
      mapped (the client refuses a short buy itself); no closed id but `5_2581` is reachable from the
      level-72 city and its header refusal floats 327974 cleanly; a bot's rent shows, joins the
      line-up and reaches `5_2327` as `renter` 2000001804 / `renter_units[6]`, but B5 must also put the
      hired hero's fight unit at position 6 in `team_base.units` (without it `BattleUnit.lua:3703`
      raises and the battle never starts; with it the fight runs to Victory).
      **Run 23 (02-12-2026, Wave 8 C2 and ACC-W8, export of `63bd04f`, `docs/dev-loop.md` §7;
      `data/player.db` SHA-1 unchanged):** APK with patches 35 and 36 built and installed (46
      `patched`, `lastUpdateTime` 02-12-2026 09:44:09). Carnival (claim, half-price buy, day 5/7,
      relaunch, energy progress), carnival end mail 100340 once, goddess shop (buy; short buy refused
      by the client), goddess-trial mail 1160 once, mass-mail float after the answer, Add Friend hint,
      bot mercenary to Victory, relaunch and restart: all PASS. Closed activities: no closed id is
      reachable from the level-72 city (as run 23a), so the B4 header float was not seen in the
      client. Server `Traceback|ERROR` 0, `LUA ERROR` 0, no unanswered id. Ready for Stefan's
      emulator pass. **Open from Wave 8 (review notes and run 23):**
      - [x] **A carnival failure inside `player.build_query_myself_res`** (e.g. bad data in
            `settle_end`) propagates and blocks QueryMyself, so login, for that player. Fail-loud by
            plan; no stock trigger found.
            **Closed (Wave 16 C3):** won't fix: fail-loud by standing rule 1; no stock trigger.
      - [x] **A corrupt goddess-trial config** (no rank award 1, or no `ANGELTRIALS_GOLD_PER_STAR`)
            makes the day reset raise on every `load_state`, which locks the trial for that day.
            **Closed (Wave 16 C3):** won't fix: fail-loud by standing rule 1; no stock trigger.
      - [x] **`buy.buy_energy` still spends the diamonds and adds the energy in two commits**
            (`db.spend` commits, then `conn.commit()`); not one transaction. Closed by Wave 9 B5
            (`9c3df38`, energy and gold); run 24 row 10 bought energy on VIP 3 with the right totals.
      - [x] **O-W8-2 kind 4, owner decision pending:** a player who returns after the carnival's end
            gets every unclaimed daily-login reward mailed (100340), including days not logged in,
            because kind 4 counts as done once its day is open.
            **Open (Wave 16 C3):** O-W16-6, default keep as built.
            **Closed (Wave 17 C3):** O-W17-10, owner 08-12-2026: keep as built.
      - [x] **`server/modules/guild.py:160-162` docstring is stale after patch 36** ("Nothing listens
            to 5_2818 ... the 'sent' one"): the client now registers a one-shot 5_2818 listener and
            floats h12042 only on success. Outside every Wave 8 file set; a docstring fix. Closed by
            Wave 9 B5 (`a032fb2`).
      - [x] Cosmetic (run 23): the Add Friend hint "Enter the nickname of the friend to add" is wider
            than the field and runs past its right edge (row 8); a bot rent's "From <name> <rank>" line
            overlaps the next card's in the hire selector (row 9); the carnival end mail says "Yesterday
            you completed" (stock 100340 wording).
            **Closed (Wave 16 C3):** the hint by patch 35 at font 17 (B4 `9702bd3`, run 31 row 7); the
            rent line by patch 41 (B4 `9702bd3`, run 31 row 8); the mail wording won't fix: a faithful
            translation of the stock 100340 text.
      - [x] Energy purchases (carnival kind 10) need VIP ≥ 1: at VIP 0 the Buy Stamina dialog reads
            "Daily use limit reached (0/0)" (client data); run 23 checked the progress on a VIP 3 copy.
            **Closed (Wave 16 C3):** won't fix: O-R-7 (no VIP progression).
            **Reopened and closed (Wave 18 C4):** O-R-7 reversed 09-12-2026; VIP 1 is reached by spending or
            the sign-in voucher (O-W18-1), and run 33 row 5 bought energy three times at VIP 1 ("Used Today
            0/3", then `1/3`, `2/3` at 250 and `3/3` at 500).
      **Status 02-12-2026 (run 24a = Wave 9 A1 in `docs/dev-loop.md` section 7; export of `6f64a6b`,
      `data/player.db` SHA-1 unchanged):** B1, B2, B3 (with reports) and B4 are built. Score window,
      relay fight (four rounds, award float, replay to Victory), ladder (clock right, `defender_rank`
      114), defence save (21 units, angel then heroes 1-6) and report list/detail all draw with `LUA
      ERROR` 0; a store-15 buy succeeds with type 72 mapped and store 16 locks every row at rank 120.
      The stock server opens an empty window and raises `CrossServerUI.lua:689` on close; a 328050
      header refusal on `151_2041` shows no float and leaves card 3 blank with entry allowed.
      **Wave 9 status (03-12-2026, C1 `b304af8` on `master`, 325 handlers; plan
      `docs/superpowers/plans/2026-12-02-plan-b2-wave9.md`; run 24 = ACC-W9 in `docs/dev-loop.md` §7,
      export of `b304af8`, clock-offset launcher, every row on a copy, `data/player.db` SHA-1
      unchanged):** the cross-server tournament (`151_*`, 17 ids), the shops 15-18 and the B5
      carry-overs work in the client. Score window, relay win and loss, replay, the three-line box,
      refresh, skips, attempt purchase, qualification mail 100390 and settlement mail 100370 once each,
      the master ladder with its hour coins, master refresh, defence edit and save, reports, both
      boards, all four shops with the client's own rank lock and short-buy refusal, the VIP energy
      purchase, relaunch and restart: PASS. A master win is unreachable on the level-75 test account
      (112,901 power against ≥ 131,010 on every master opponent), so "a fight won takes the rank" was
      not seen in the client. Server `Traceback|ERROR` 0, `LUA ERROR` 0, no new unanswered id. Ready
      for Stefan's emulator pass. **Open from Wave 9 (review nits and run 24):**
      - [x] **`151_2011` (tourmaster buy) has no state gate:** a hand-made request in state 4 or 1 pays
            for attempts that reset at 05:00, and in state 4 the price reads the score tier while the
            phase is over (score vs master tier mismatch). Closed by `5cff7f0` (338057 in state 4,
            338054 off season); run 26 row 12: a hand-made `151_2011` at Fri 09:00 (state 4) got
            338057 in the header, no diamonds spent.
      - [x] **After a master win the hour coins are already accrued**, so the next `151_2029` reports
            `hour_award` 0 and the talk popup is skipped (no coins are lost).
            **Closed (Wave 16 C3):** won't fix: no coins are lost; only the talk popup is skipped.
      - [x] Cosmetic: a point-board bot that is also among the six stored enemies shows as a point
            enemy (rank 0) in `151_2017`.
            **Closed (Wave 16 C3):** won't fix: a rare cosmetic; no data is wrong.
      - [x] **A `tournament_records.defender_id` naming no bot raises in `151_2019`**; only B1 writes
            those rows (always a bot), so it is unreachable today.
            **Closed (Wave 16 C3):** won't fix: unreachable (only B1 writes those rows, always a bot).
      - [x] **`151_2035` at master rank 1 refuses 335093** (nobody above to offer); not seen in the
            client.
            **Closed (Wave 16 C3):** won't fix: correct, nobody above to offer.
      - [x] **`tournament.load` treats a row from a newer season as old** (clock moved back, e.g. a
            later ACC offset then an earlier one on the same copy) and resets it.
            **Closed (Wave 16 C3):** won't fix: clocks never move back outside tests (ACC limit 3).
      - [x] **A master win needs a stronger test account:** run 24's level-75 copy loses every master
            fight (plan risk 4); a later run needs a stronger line-up or a lower master ladder to see
            the rank change in the client.
            **Closed (Wave 16 C3):** run 31 row 13: a level-300 copy at player level 75 wins master rank
            142, "My Rank" 150 → 142 in the client, kept over a relaunch.
      - [x] Cosmetic (run 24): "Points: Rank: Unranked" at 0 points (no 0 drawn); after a buy the
            attempt counter keeps the denominator 10 until the window reopens ("6/10", then "6/11");
            "Unlocks at final rank" overflows its shop cell.
            **Closed (Wave 16 C3):** won't fix: client strings and layout; no server field involved.
      **Status 03-12-2026 (run 25a = Wave 10 A1 in `docs/dev-loop.md` §7; export of `a224a04`,
      `data/player.db` SHA-1 unchanged):** (a) guild levels 15/22/30 harmless (Docks waits silently on
      the `150_2001` stub, Guild Clash opens an empty crusade map) → no `MIRROR_LEVEL_CAP`; (b) box 1
      lights at `tdy_total_actives` 10000 and pays; (c) 970/4850 and the cook's "Tech Bonus +1"
      (Effect 60 → 66) shown, but a guild of one cannot host a Deluxe banquet while `5_2602` is empty
      (the stock invite panel raises at `SociatyPartyInvitationPanel.lua:154`); (d1) 338007 floats,
      no d00151 → B3 header, **B4 dropped**; (d2) the dummy item, detail and fight draw → dummy built;
      (d3) 338008 floats cleanly → header refusal; (e) slot 14 lights the city button, but `5_2039`
      does not poll while the carnival window is open → **B5 ident-18 commit dropped**, slot 14 built.
      **Status 03-12-2026 (run 26a = Wave 11 A1 in `docs/dev-loop.md` §7; export of `030b99c`, the run-23
      APK reinstalled after the AVD's user data was wiped, `data/player.db` SHA-1 unchanged):** (a)/(b)
      pass → **B1 built** (the editor's save is itself a sign-up); (c) pass → **B2 and B3 built**; (d)
      uint64 self compare and the final packet request work → O-W11-6 as planned, no fallback; (e) the
      polled `153_2026` changes card 4 → **B5 commit 1b built**; (f) "2.0折" price 100 and the buy
      succeed → **B4 as planned** (must charge 100); (g) h13087 and s00072.
      **Wave 10 status 03-12-2026 (run 25 = ACC-W10 in `docs/dev-loop.md` §7; export of `030b99c` =
      Wave 10 B1-B5 and C1, 325 handlers; APK run 23's, reinstalled 03-12-2026 11:00:13 after the AVD's
      user data was wiped (run 26a); `data/player.db` SHA-1 unchanged; `data/player.db.pre-w10-acc`
      made):** all 12 rows PASS. Empty seats mirror the player (`credited 3100 (x31 seats)` took level
      14 to 15; 14 energy sweeps to the 800 cap made `tdy_total_actives` 28780, boxes 1-2 paid, box 3
      unlit); the new guild's name reaches the profile at once; Docks and Guild Clash at 30 stay
      harmless with no level cap; at 18 the stock invite panel now opens a **Deluxe banquet in a guild of
      one** (`030b99c`: `5_2602` holds the player, "Invites Left: 0/5", no Lua error), 4850 charged,
      Effect 60 → 72 after two cooks, mail 100070 with 72 energy after 900 s; the vault dummy, the
      join-day 338008 and the chapter-pick 338007 float as built; the city carnival dot (slot 14)
      shows while a task is claimable and clears after the last claim. Server greps 0, logcat `LUA
      ERROR` 0, no new unanswered id. C2/B4 were not built (A1 d1), the B5 ident-18 commit was dropped
      (A1 e). **New from that run:**
      - [x] **Ident 18 (carnival progress in the open window) is not built**: `5_2039` does not poll
            while the window is open (run 25a e), so a task done with the window open reads its old
            progress until the window is reopened (run 25 row 10: "4/5" until reopened, then
            Claimable). Only a push from the progress sources themselves could reach it.
            **Closed (Wave 16 C3):** won't fix: the client does not poll while the window is open; a push
            from every progress source is a feature, not closure.
      - [x] **An energy prize granted above the level's cap lowers energy to the cap**:
            `db.add_energy` stores `MIN(cap, energy + amount)` (`server/db.py:1107-1115`), so
            claiming carnival 40100 (+100 energy) at 350/152 left 152 (run 25 row 10). Not a Wave 10
            change; every grant without `over_cap` takes this path (a banquet mail claim likely
            too; not checked in the client). Fixed by `f05af6b` (`MAX(energy, MIN(cap, energy +
            amount))`); run 26 row 14: the same claim at 350/152 keeps 350.
      **Wave 11 status 03-12-2026 (run 26 = ACC-W11 in `docs/dev-loop.md` §7; export of `f05af6b` =
      Wave 11 A2, A3 + A3c, B1-B5, C1 `a2a7610` and the energy fix, 334 handlers; APK run 23's,
      `lastUpdateTime 2026-12-03 11:00:13`; clock-offset launcher, every row on a copy, `data/player.db`
      SHA-1 unchanged; `data/player.db.pre-w11-acc` made):** 13 of 14 rows PASS, and row 7's hand-made
      outside-set line-up is recorded as not reachable in the client. Sign-up at Friday 12:00 (the
      client floats h13089/h13090 for a short line-up itself), the group stage at 15:00 (16-row
      ladder, 15-row schedule, a three-bout report, a fight-type-32 replay to Victory, +45 reports),
      the group mail 101500 once, the knock-out with inspire (−2000 twice, morale 20, own packets
      10/10, next price 2500) and a grab (+90 diamonds, 4/5), 布阵 within the signed units, the final
      and mail 101620 once with the top-4 discount, store 22 at 2.0折 for three buys then full price,
      the 14:00 poll push changing card 4, the next edition's recap, the `151_2011` gate and the
      energy fix all work. Server greps 0, logcat `LUA ERROR` 0, no new unanswered id, no `153_*`
      zero stub. Ready for Stefan's emulator pass. **New from that run:**
      - [x] **The level-72 test account never reaches the peak knock-out**: `prep-p-ko` ends overall
            rank 78 (the bots spread over the whole ladder), so Cheer and Formation never show; run
            26 rows 5-8 and 11 used a copy with every hero at level 300. A later run needs a
            stronger account, or the bot spread is a design question for the owner.
            **Open (Wave 16 C3):** O-W16-7, default keep the bot spread.
            Wave 17 B6b (O-W17-8, lead ranks from 1000) was not enough: run 32 row 13 FAILED, overall rank 59.
            **Closed (Wave 18):** O-W18-14 fits the ladder bots to the player's power with a level floor
            (`4dc095f`, `c88e6da`, merge `6c09268`). Run 34 row Peak (run 32 row 13) **PASS**: overall rank 9,
            260 points against 247 for 32nd, stefan in the Lower bracket with Cheer and Formation
            (`C:/tmp/loa-run34/peak-magicrank.txt`). The field may now be easy, see the Wave 18 open items.
      - [x] **The `5_2039` poll does not run while the peak window is open**: a knock-out round due
            while the bracket is on screen resolves only when the window is re-entered (run 26 row
            5: round 2 at 20:30, resolved at 20:31:40 on re-entry).
            **Closed (Wave 16 C3):** won't fix: client behaviour, moved to "Known client behaviour".
      - [x] **Store 22 has no entry outside the peak window**: the city Shop lists no Peak Shop tab,
            and the state-0 sign-up panel of a player with no previous edition has no Shop button
            (run 26 row 9, run 26a finding 4).
            **Open (Wave 16 C3), needs a re-check:** the Triage's "the client has no Peak Shop tab" is
            contradicted by run 31a finding 2: the Ancient Arena shop's Select list draws a "Peak Shop"
            tab on its first open (`e-03`, not tapped, nothing sent). Whether that tab reaches store 22
            outside the window is not checked.
            **Closed (Wave 17 C3):** O-W17-13 by that path: run 32a row (j) and run 32 row 16, Ancient Arena →
            商店 → Select → Peak Shop → `5_2129` → `5_2130`, the grid and a buy panel.
      - [x] Cosmetic (run 26): in state 5 the finals tab shows the player's own catalog-1 packets
            (10/10) in the finals cell (`magic._packets_total` ignores the catalog for the player);
            the clash panel draws no morale; an opened, unclaimed mail stays under Unread.
            **Closed (Wave 16 C3):** won't fix: the packets would need the inspire's catalog stored
            (`magic.py:909-915`, a schema change for a cosmetic, nothing grabbable); the client draws no
            morale; stock keeps a mail with attachments unread (`EmailUI.lua:145, 203`, `mail.py:100`).
      **Status 04-12-2026 (run 27a = Wave 12 A1 in `docs/dev-loop.md` §7; export of `4b95432`, run-23 APK,
      `data/player.db` SHA-1 unchanged):** (a) pass → **B1 built**; (b) pass → **B2 built**; (c) passes
      only with the **fallback: at `ROUT_WIN` 0.3 the client's own manual fight is lost** (`150_2023
      {fight_result 0, score 1}`, Victory shown only because the server's answer overrides it); at 0.1
      it wins (`{1, 3}`) twice → B4 with `ROUT_WIN` 0.1 local to `spardafight` (`ROUT_LOSS` not probed);
      the auto result panel needs `150_2022.units` = `[angel, hero 1..6]` and `150_2024.fight.stats`
      [attacker, defender] (`BattleAutoResult.lua:110` raises without); (d) pass → `150_2027` as
      planned; (e) pass → **B3 built**; (f) 333840 floats → O-W12-10 as planned; (g) both halls draw →
      no 334088 fallback; (h)/(j) recorded (state 1 shows nothing; the boss floats x06019 without
      `150_2045`; the `150_2055` zero stub raises `GuildBattleRankUI.lua:224`, Wave 13).
      **Wave 12 status 04-12-2026 (run 27 = ACC-W12 in `docs/dev-loop.md` §7; export of `31c7164` =
      Wave 12 A2, A3a, A3b, B1-B4, C1, the B4 review fixes and `ROUT_WIN` 0.1, 352 handlers; APK run 23's,
      `lastUpdateTime 2026-12-03 11:00:13`; clock-offset launcher, every row on a copy, `data/player.db`
      SHA-1 unchanged; `data/player.db.pre-w12-acc` made):** 13 of 14 rows PASS and row 13 is recorded.
      The map draws 8 bases (QADELETE and 7 bot guilds of 6 at arena ranks 1785-1826), the defence saves,
      three mine sizes show the fix factor (1.37 at power 110031), a mine, a quick mine and a cancel work,
      both halls draw, the challenge window reads 4/4 at VIP 0, a loss greys the fallen heroes, a full
      rob (one manual and two auto waves, level-300 copy) pays 38340 gold and banks 44 merit, the robbed
      mine refuses 334114, a give-up is not refunded, three buys cost 200/400/400 and the fourth is
      refused 334101, the defence log refuses 333840, and the mine mails 100280 arrive once at login.
      Server greps 0, logcat `LUA ERROR` 0, the 18 Wave 12 ids answered, no new unanswered id. Ready for
      Stefan's emulator pass. **New from that run:**
      - [x] **States 3, 4 and 1 never reach the client**: the client floats x05085 "Island War not open
            yet. Opens Monday at 9:00" and sends nothing on Monday from 05:00 to 09:00
            (`FunctionType.lua:1495-1507`, `sparda_schedule` 1002 start, 1000 end), which is the whole
            of O-W12-1's last four hours (run 27 row 13). x05047, x05046 and the missing `x05049` are
            unreachable at real times; the rank window is still reachable through 战况 in state 2.
            **Closed (Wave 16 C3):** won't fix: the client closes the Docks Monday 05:00-09:00; already
            in "Known client behaviour".
      - [x] **The robbing buy alert always reads 200** while buys 2 and 3 are charged 400 (run 27
            row 10; `150_2028` carries `buy_rob_cost` 400). The charge is right; the alert's price is
            not refreshed. Not traced in the Lua.
            **Closed (Wave 16 C3):** patch 39 (B4 `9702bd3`); run 31 row 4: the alert reads 200, 400, 400.
      - [x] **O-W12-7 robbing floor (owner ruling 03-12-2026, "sloji bezplatni opiti da")**: built as
            `sparda.ROB_FLOOR_FREE` 4 and `ROB_FLOOR_BUY` 3, so VIP 0 robs 4 times a day and buys 3
            more (200/400/400); VIP 5 shows the same 4/3 and VIP 6+ keeps its higher stock values.
            Seen in run 27 rows 6 and 10. Recorded here so it is not re-opened as a stock-data bug.
            **Closed (Wave 16 C3):** owner ruling recorded (O-W12-7); nothing to do.
      - [x] **Merit is banked, not paid (Wave 13)**: mine output and robs add their merit to
            `sparda.exploit` (run 27: 44 for a rob, 186 for two mines); paying it as category 60 and
            nobility exp is Wave 13 (the Hall of Merit and category 60 items above). Closed by ACC-W13
            (run 28 rows 2, 4, 5): the bank pays once at login, mine mail 100280 and a rob pay merit.
      - [x] Wave 12 nits (low priority):
            - B2 `150_2015` shows the full loot for a mine already robbed (run 27 row 8: x38340);
            - `150_2005` `buy_rob_cost` is non-zero when no buys are left;
            - `150_2029`'s gate, `_max_points` and `_player` sit outside the fail-soft try;
            - `spardafight.py:303` `own_power` raises if a fielded hero is no longer owned;
            - `ROUT_LOSS` is unprobed (run 27 row 7 saw one loss where the client agreed:
              `fight_result 0`, Defeat);
            - the `login.py` docstring should list `settle_at_login`;
            - the unexplained 03-12-2026 17:41:28 `data/player.db` write (another process; restored
              from `data/player.db.pre-w11-acc`, run 27a deviation 1).
            **Closed (Wave 16 C3):** the first three by B1 `70b75bb` (run 31 rows 4-5: x0 / x0 for a robbed
            mine, `150_2006.buy_rob_cost` 0 after the third buy; `sparda.gate` inside the try, `_player` and
            `_max_points` stay outside by standing rule 1); `own_power` stale: `_check_units` refuses
            327941 / 328457 first (`spardafight.py:209-229`) and `tournament.own_units` skips unowned rows
            (`tournament.py:615-621`); `ROUT_LOSS` won't fix: the one loss seen agreed (run 27 finding 3),
            and run 31 met no loss; the `login.py` docstring by B3 `5a15563`; the `data/player.db` write
            won't fix: a one-off, every launcher since run 27a exits outside its run folder.
      **Wave 13 A1 status 04-12-2026 (run 28a in `docs/dev-loop.md` §7; export of `628c381`, run-23 APK,
      canned answers, `data/player.db` SHA-1 unchanged):** (a) pass → **B2 built**: `150_2051` carries the
      client's `damage` (773113, 680552), the end panel draws without `fight`, `150_2049.heroes` = 6 ints by
      position 1-6 (0 = empty) plus `angel`; (b) pass → **B1 built**, `5_2468` opens the advance panel
      without error (A3 keeps it); (c) pass → **B3 built, but it must send `prize_fix = 1.0`** in
      `150_2054`/`2056`: unset reaches the Lua as 0 and every help-panel reward reads 0 (O-W13-4 corrected
      by the probe); both tabs draw, no `GuildBattleRankUI.lua:224` error; (d) pass → A3/B4 as planned
      (header 250/300, Hall of Merit Commoner 250/300, `n28` arena 6/5). Server greps 0, `LUA ERROR` 0.
      **Wave 13 status 07-12-2026 (run 28 = ACC-W13 in `docs/dev-loop.md` §7; export of `e036904` =
      Wave 13 A2-A4, B1-B6, C1a/C1b, 361 handlers; APK run 23's, `lastUpdateTime 2026-12-03 11:00:13`;
      clock-offset launcher, every row on a copy, `data/player.db` SHA-1 unchanged;
      `data/player.db.pre-w13-acc` made):** all 16 rows PASS. The Wave 12 bank of 500 pays once (骑士 1★
      200/1500 in the Hall of Merit and the island header); Tuesday's chests (05:00 and 12:50 spawns) open
      with diamonds and items and leave the map; a small mine mails gold **and** merit 70 and the header
      moves to 70/300; a full rob pays merit 44; 战况 ranks the player 43rd of 43 with 70 and the guild 8th,
      both help panels match `sparda_rank` (185/608, 60/195) with no `GuildBattleRankUI.lua:224`; the rank
      mails 100300/100310 come once at Wednesday's login; the boss (Blood Warlord at guild rank 8) fights,
      pays guild money and merit, greys the fielded heroes, counts 3/3 → 0/3 and floats x05028; a level-300
      copy passes 500,000 (1,537,989), claims tier 0 and lists one damage row; a copy without Tuesday merit
      floats 334108; mail 100250 carries the unclaimed tier once at Thursday 22:20; a gold donation and a
      Common banquet raise nobility (+300 with the advance panel, +100); nobility 28 gives Arena 6/5 at
      VIP 0 and the server refuses a seventh fight 331014. Server greps 0, logcat `LUA ERROR` 0, the nine
      Wave 13 ids answered, no new unanswered id. Ready for Stefan's emulator pass. **New from that run:**
      - [x] **Nobility effects are advertised but not applied (O-W13-2, owner ruling 04-12-2026)**: only
            the arena bonus is built. Level 1 advertises all heroes' max HP +200 (effect_type 1, arg0 200;
            run 28 rows 2 and 13), level 2 agility +50 (row 8's Title Up); shop slots and the discount
            come at levels 3-4, the client's 点金 (12), gold trial (25) and lunch energy (27) displays
            disagree with the server once reached. A later wave.
            **Open (Wave 16 C3):** O-W16-5, default not in Wave 16; a named later feature.
            **Closed (Wave 17 C3):** built in B1-B4 and B9-B10 (merges `44aa125`, `efb65f5`, `8c30286`,
            `f1c9f02`, `a8027c2`, `b159ce7`). Run 32: stats in the panel and the fight (row 2), the live
            re-push on a donation (row 4), store 1 at 10 cells and 9.0折 (row 5), hero-trial shares (row 6),
            the gold-trial timer and +20 % (row 8), training slot 11 and +5 % (row 9), lunch +15 and the
            20070 gift (row 10), the Hall tips (rows 18, 19); row 7 (goddess free chest) is not observable on
            stock data. The 17 unreachable rows stay unbuilt: the 15 battle specials (O-W17-2) and the
            VIP-gated effects 6 and 7 (O-W17-3), which Wave 18 makes reachable and lists as O-W18-12.
            **Amended (Wave 19):** effects 6 and 7 are built in W19 (O-W19-1, `buy.py`); run 35 rows 2 and 3
            PASS (energy 250 -> 170, 点金 preview 109560 equals the payment at crit 1).
      - [x] **A boss tier's Stamina 20 is dropped above the energy cap** (run 28 row 9): `spardaboss.py:202`
            calls `grant_prizes` without `energy_over_cap`, so 200/152 stays 200 while the Rewards panel
            shows Stamina 20 (server line `22:55:35 ... tiers [0] claimed, [(20, 1340200, 2), (2, 0, 20)]`).
            The general cap rule; the owner decides whether boss stamina passes the cap.
            **Open (Wave 16 C3):** O-W16-1, default keep the general cap rule.
            **Closed (Wave 17 C3):** O-W17-9, B8 (merge `dc530ce`): the boss tier and the crusade goddess
            donation pass the cap. Run 32 row 14: energy 200 → 220 (cap 152) on the boss tier, header 260/152
            after the donation.
      - [x] Cosmetic (run 28): the 334108 float prints a literal `\n`; boss-fight merit does not count to
            the day's rank merit (by design, `sparda.py:43-44`); one grant can jump two nobility levels in
            one `5_2468` (Commoner 0 → Knight 2★).
            **Closed (Wave 16 C3):** the `\n` by patch 40 (B4 `9702bd3`, run 31 row 6: two lines); the boss
            merit won't fix: by design (`sparda.py:43-44`); a grant that crosses two levels is right.
      **Wave 14 status 07-12-2026 (run 29 = ACC-W14 with the A1 probe rows folded in, `docs/dev-loop.md`
      §7; export of `567b7bf` = Wave 14 A2-C1, 378 handlers; APK run 23's; clock-offset launcher, every row
      on a copy, `data/player.db` SHA-1 unchanged; `data/player.db.pre-w14-acc` made):** 13 of 16 ACC rows
      PASS as written, rows 6, 8 and 9 PASS with a deviation (bot `152_2023` client-unreachable, shown by
      `fake_client`; the point and goddess on 下路). The map draws in all six states with both camps; the
      timetable, the goddess donation (0 → 1 → 2 over two days, 1200 exp a day), teams (create, edit,
      disband, dispatch, move: 2/30 → 1/30 + 1/30), the match roll (bots 1803-1808, crystal 14), the
      crystal break (one level-300 fight, or three level-72 fights) with replay of type 28 and the return
      to the map, a whole point with buys at 300 and 500, a goddess, the lost fight with refill 1000 and
      327938 when short, the ranking of one, 统计 in End and from `last` in Rest, mails 101070 + 101080
      once (1200 + 300000, 1875), store 19 for 战功 (5000 → 4620), and the not-joined copy (gvg001014,
      338085). Server greps 0, all 17 ids answered, no new unanswered id; logcat `LUA ERROR` 78, all from
      the first item below. Ready for Stefan's emulator pass, not shipped. **New from that run:**
      - [x] **Bot team ids 1-3 collide with the player's team ids** (run 29 finding 1): `crusade.py:561`
            (`"team_id": k + 1`) → `teamId` (`:1183`); the client takes a defender team whose `teamId`
            equals one of the player's teams as the player's own (`GVGDataHelp.lua:1001-1016, 1107-1115`)
            and raises at `:1436` on the bot's goddess (inverted nil check `:1433`). In the fight phase
            `GVGFightPanel` of such a road draws no defender: a player with three teams can fight no point.
            Needs bot `teamId`s outside the player's 1-3, with `_defender`/`beaten` keyed the same way.
            **Fixed in `75df38c` (bot teams 4-6); run 29b: a player owning teams 1-3 sees the defenders of
            all three roads with `LUA ERROR` 0 and wins on 上路 and 中路.**
      - [x] Defender cards read "Win to Get X0" and an empty "Finisher:" (run 29 finding 3). **Fixed in
            `972a588` for `152_2006`; run 29b: "Win to Get X22", "Finisher: stefan" after a win.** The
            `152_2023` bot path (`crusadeteam.py:280`) still sends no prize or finisher; it is
            client-unreachable (run 29 A1 d), so it stays as is.
      - [x] Cosmetic (run 29): every own team reads Power 5000. The client draws it from the login
            `ClientHero.ability` (the stock npc row's flat 1000 per hero, `server/modules/hero.py:252`),
            not from the crusade `team_info`; the real fix is `ClientHero.ability`, which would change power
            displays game-wide (owner decision). The timetable shows "Round 0" before the first joined
            round; the donation's 体力 is capped at 200/152 (O-W14-15, as run 28's boss stamina).
            **Open (Wave 16 C3):** Power 5000 is O-W16-4, default no change (the client reads
            `ClientHero.ability`); "Round 0" won't fix: the server sends `number` 0 (O-W14-19) and the
            client draws the label anyway; the donation stamina is O-W16-1, default keep the cap.
            **Closed (Wave 17 C3):** Power by B1 (O-W17-7, merge `44aa125`): run 32 row 3, crusade teams
            39214 / 39082 / 34109; the donation stamina by B8 (O-W17-9): run 32 row 14, 260/152; "Round 0"
            stays won't fix.
      - [x] **Owner decisions to revisit (Wave 14):** O-W14-3 bots never attack (any score wins, risk 1);
            O-W14-12 the ranking holds the player alone (1875 战功 a week); O-W14-15 the goddess training
            mirrors 40 seats (1200 / 4000 exp a day).
            **Open (Wave 16 C3):** O-W16-7, defaults kept.
            **Closed (Wave 17 C3):** O-W14-3 and O-W14-12 replaced by the owner ruling O-W17-8 (B6a, merge
            `89e1244`): run 32 row 12, the six bots attack on a seeded schedule (3 per member, O-W17-14), rank
            in the 战功 list with the player (stefan 3rd, 82), and a lost round settles with mail 101090.
            O-W14-15 (40-seat goddess mirror) stays, as O-W17-8 says.
      **Wave 15 status 07-12-2026 (plan `2026-12-07-plan-b2-wave15.md`; run 30a = A1, `docs/dev-loop.md`
      §7; export of `972a588`, 378 handlers, no service-148 key):** the old island war 海岛争霸 and its guild
      boss 魔王入侵 (`148_*`, 37 request ids with the three `requestServerInfo` ones) are **unreachable for a
      solo player** (O-R-10 settled): no `148_*` request left the client from any guild building, the new
      war (campsite, islands, a mine fight and its return, the chest, the boss entry, 战况, the defence
      log), an arena fight and replay, a crusade replay, the city rankings or the stamina window. **Nothing
      is built**; the ids keep the dispatcher's generic zero stub and stay unanswered as "unreachable
      (O-R-10)". Defaults kept: O-W15-1 the server never pushes `148_2004`/`148_2040`; O-W15-2 the Sparda
      bridges stay closed by `sparda_random_event_info` (one row, type 1); O-W15-3 the `guildwar_*` and
      `boss_coming_*` configs stay unread; O-W15-4 no action on the stale `isOnEnterBattle`; O-W15-5 the 34
      `sendMsg` ids stay in the unanswered count, marked unreachable. Row (e), the door, for O-W15-1: an
      unprompted `148_2004 {season_state 2}` → `148_2005` → a zero `148_2006` opens `ConsortiaBattleScene`
      (empty sea, "Control 0%"), which raises `ConsortiaBattleScene.lua:769` (`updateBattleProgress`,
      compare number with nil) and `:879` (`checkContinueFight`), sends `148_2033` and nothing else; the back
      arrow leads out to the guild scene.
      **Wave 16 A1 status 07-12-2026 (plan `2026-12-07-plan-b2-wave16.md`; run 31a, `docs/dev-loop.md` §7;
      export of `2c9d6fd`, run 23's APK):** the 15:00 `MainScene:1040` error (TODO 197) reproduces on the
      server clock, and the merchant bubble `GameSceneOtherPanel:471` (TODO 253) reproduces on every dismiss
      → patches 37 and 38. The robbing buy alert (TODO 654) reads 200 after a buy while `150_2028` carries 400
      → patch 39. The Add Friend hint (669 px at font 24 in a 503 px field) → patch 35 at font 17; the
      hire-selector rent lines (297-456 units at font 24 on 224-unit cards, pitch ≈ 283) overlap → patch 41.
      Not reproduced: the chronicles x12024 float (TODO 270) shows for about 2.4 s after `onEnterFight`'s
      dump, so patch 42 is not built; the ancient-arena coin header (TODO 308) reads 460 → 840 at the first
      shop open after a 380-coin win, closed stale, B3 not extended. These boxes are closed in C3.
      **Wave 16 status 08-12-2026 (run 31 = ACC-W16, `docs/dev-loop.md` §7; export of `3ee1654` = B1
      `70b75bb`, B3 `5a15563`, B4 `9702bd3`, B5 merged, 378 handlers; APK of C1, `lastUpdateTime
      2026-12-07 17:43:53`, 51 patches):** all 14 rows PASS (row 9, patch 42, not built). In the client:
      the city switches to its 15:00 backdrop with no `MainScene:1040` and the left side image on the left
      (37); a dismissed merchant leaves with no `GameSceneOtherPanel:471` 15 s later (38); the robbing buy
      alert reads 200, 400, 400 and the fourth buy is refused 334101 (39), with `150_2006.buy_rob_cost` 0
      after the third buy (B1); a robbed bot mine's window shows x0 / x0 (B1); 334108 floats on two lines
      (40); the Add Friend hint fits its field (35 at 17); the hire selector's "From …" lines wrap inside
      their cards (41); the Common banquet still grants its rolled contents (O-W16-3); the `fake_client`
      login burst completes (B3); the ancient-arena coin header reads 460 → 840 at once; a level-300 copy
      wins a master fight, rank 150 → 142, kept over a relaunch (TODO 557). Server `Traceback|ERROR` 0,
      logcat `LUA ERROR` 0, unanswered ids `150_2059`, `5_2039` only. Ready for Stefan's emulator pass.
      **New from run 31 (cosmetic, client-drawn, left open):** the fourth buy alert reads "Spend 0 Diamonds
      … 3/3" (`IslandsChallengeUI.lua:405` shows the stored price, which is now `150_2028`'s 0 when no buy
      is left, `spardafight.py:382`; OK is still refused 334101); Plunder on a robbed mine is refused by the
      client's own w03019 float (`IslandsChallengeUI.lua:296-298`, `mine_rob` 0) before the server's 334114,
      which stays as a backstop (shown by `fake_client`); long hero names on the hire cards
      (`SociatyRentLineRenderBox.lua:49`, stock) run past the card edge. Box closures wait for C3.
      **Wave 17 A1 status 08-12-2026 (plan `2026-12-08-plan-b2-wave17.md`; run 32a, `docs/dev-loop.md` §7;
      export of `2a79fb2`, run 31's APK plus a throwaway probe APK for rows (a) and (l), run 31's reinstalled
      after; `data/player.db` SHA-1 unchanged):** all 11 outcome rules give "as written": tips follow the tip rule
      (A2); `unit` stats reach the panel and the fight (B1); five power screens read `ClientHero.ability` (B1);
      10 store-1 cells and 9.0折 (B2); slot 11 opens and takes a hero (B4); Go + `5_2241 {20070}` and "+15(Title
      Bonus)" (B4); the gold-trial timer follows `fight_tick` 2100 (B3); crusade pushes draw with no error (B6a);
      the "Peak Shop" tab opens store 22 in every state (TODO 668 closes by that path, O-W17-13); "Spend 400 … 3/3"
      then 334101 (B5); `BugReportReq` encodes once `attachments` is a table, and the frame reaches the server
      (patch 42 = that one fix). **New:** the Hall of Merit tip panel never opens in the English client (level 4
      `des1` `'Discount: Pay %d0%'` raises `BanneretItemTip.lua:75`), a `data/en` fix outside Wave 17's file sets.
      **Wave 17 status 09-12-2026 (ACC-W17, run 32, `docs/dev-loop.md` §7; export of `b159ce7`, C1's APK
      `patched` 54, `lastUpdateTime 2026-12-09 11:33:14`; `data/en` regenerated with B9's overrides;
      `data/player.db` SHA-1 unchanged):** 16 of 19 rows PASS: nobility stats in the panel and the fight, real
      power on five screens, the donation's live re-push, 10 discounted store-1 cells, hero-trial and gold-trial
      shares, the 70 s timer, slot 11 and +5 % exp, lunch 95 and the 20070 gift, "Spend 400 … 3/3", crusade bots
      that attack, rank and settle a lost round by mail, boss tier and donation stamina 220 / 260 over the cap,
      the error log with its dedupe and summary, the Peak Shop, the Hall tips (level 4 "Pay 90%", level 16 in
      Chinese order, level 26 "+10 / +20 sec" in the tip and the level-up panel). Row 7 (goddess free chest) is
      not observable: the stock free drops pay only item 1900. **Open from run 32:** row 13 FAILS, the level-72
      copy places 59th of 128 and misses the top-32 knock-out (`magic.py:284-290` lead ranks or the bot power by
      rank; TODO 659 stays open); 49 `LUA ERROR` in one capture after input this run did not send
      (48 × `TaskBaseCell.lua:211` in a claim burst, not reproduced; 1 × `RoleSkillRender.lua:240` on level-300
      heroes). Box closures wait for C3. Ready for Stefan's emulator pass.
      **Wave 18 status 09-12-2026 (ACC-W18, run 33, `docs/dev-loop.md` §7; export of `4a88777`, C2's APK `patched`
      57, `lastUpdateTime 2026-12-09 14:31:23`; `data/player.db` SHA-1 unchanged):** VIP rises from spending (a
      280-diamond buy shows as `vip_xp` 280 at the next poll) and from the sign-in voucher (+9,000, VIP 0 → 1 on
      the badge with no relaunch); the view-only VIP window opens from the badge, "VIP Pack", "Top Up" and a shop
      short-diamond prompt, with the ladder bar (patch 44); value pack VIP 1 for 1 diamond pays 1601000; Deluxe
      banquet at VIP 4; 3 energy buys at VIP 1; weekly pack 58,888 at VIP 12; the six fund rows pay exactly; closed
      ids answer 327974. **Open from run 33:** P2 FAILS: a `5_2046` push of 90270 / 90060 adds a clone of the
      launch-fund icon (stock `GameActivityBtnPanel:addBtnById`, `:821-852` with `addBtn`, `:738-749`), so the flip
      cards and the money cat have no icon and are tested on the server only (both pass there); the fund's Buy
      button sits off screen in English (`OpenFundUI.lua:88`); every single Achievements claim raises
      `TaskBaseCell.lua:211` repeatedly (run 32's 48, reproduced; client claim path, `NewTaskUICtr.lua:290-296`).
      Box closures wait for C4. Ready for Stefan's emulator pass.
      **Run 34 09-12-2026 (`d45333a`, `patched` 60, `lastUpdateTime 2026-12-09 15:37:09`; `data/player.db` SHA-1
      unchanged):** all fixes hold in the client: the flip-card and money-cat icons (patch 47) with no fund clone,
      the flip game played through (×1, armed ×2, miss, pending card over a reopen, refresh keeps the buff), a money-
      cat spin paid as shown (2492); the fund line "Top-up 30: buy for 10000 Diamonds" keeps Buy on screen (VIP 0
      `f00372`, VIP 2 buy and claims); single Achievements claims raise no `TaskBaseCell.lua:211` (patch 48); the VIP
      window opens on VIP 1 for VIP 0 (patch 49); the level-72 copy reaches the peak knock-out (overall rank 9, 260
      points against 247 for 32nd; run 32 row 13 closes). Server `ERROR` 0, logcat `LUA ERROR` 0.
      **Wave 17 and Wave 18 closure 09-12-2026 (W17 C3, W18 C3-C4):** inventory
      `docs/protocol-coverage-2026-12-09-w18.md` (sent 443; registered 373, handled 350, placeholder 23;
      unregistered 70; 379 handler keys). Closed with their run evidence above: nobility effects, Power 5000
      (two boxes), boss and donation stamina over the cap, crusade bots that attack, carnival kind 4, store
      22, the peak knock-out (run 34 PASS) and the energy buys from VIP 1. Run 33's P2 icon clone, the
      fund's off-screen Buy and the Achievements `TaskBaseCell.lua:211` are fixed by patches 47, 48 and the
      `f00371` line (run 34). **Open:**
      - [ ] **Peak balance (owner call):** after O-W18-14 the level-72 copy is stronger than 125 of the 127
            bots in total team power (112411; qualifiers 97569-116725) and places 9th, so the knock-out may
            be easy (run 34 finding 1, `C:/tmp/loa-run34/peak-magicrank.txt`). Not a defect.
      - [x] **Cosmetic: the weekly VIP pack above VIP 12 shows "buy" again on reopen.** The server keeps
            the bought weekly bits in `vip_gift_flags` (`server/modules/vip.py:287-288`), but the bits above
            VIP 12 are invisible to the client, so the window offered the pack again on reopen. Found after
            run 34, not in a run table.
            **Closed (Wave 19):** P3 (run 35a) and run 35 row 10 PASS: VIP 12 and 13 read "Purchased" on
            reopen, no patch 50 (O-W19-9); the VIP-13 second buy is refused (a test was added).
      - [x] **O-W18-12 follow-ups (newly reachable with VIP):** nobility effects 6 and 7
            (O-W17-3, `buy.py`), "keep the merchant" `5_2133` (VIP 14), mystic divination (VIP 16/21).
            **Closed (Wave 19):** B1, B2 and B3 are built (O-W19-1, O-W19-2, O-W19-3, O-W19-4); run 35 rows
            2-8 PASS (see the Wave 19 status below).
      **Wave 19 status 10-12-2026 (probe run 35a 09-12-2026 and ACC-W19 run 35, `docs/dev-loop.md` §7; export of
      `9ac3a91`, 380 handlers; no APK, `patched` 60, run 34's install `lastUpdateTime 2026-12-09 15:37:09`;
      `data/player.db` SHA-1 unchanged):** rows 1-8, 10 and 11 PASS; row 9 FAILED (below) and PASSES in run 35b. Nobility 11 shows and pays 170 stamina on the first
      buy (VIP 4: the first two), then 150; nobility 12's 点金 preview 109560 in green equals the payment at crit 1,
      the next is unbonused, and a four-buy at VIP 5 pays exactly the per-purchase formula (519,155, `fc35.py`: the
      client has no multi-buy below VIP 11). Keep the merchant at VIP 14: PurchasePanel "VIP14 … 6880", −6,880
      diamonds, `vip_xp` +6,880, `mystery_bought` 1, the shop opens and is still there after a relaunch; 329987 on a
      second buy, 327951 at VIP 13, 327938 short of diamonds. Divination: card 3 shows three daily heroes and the
      week hero from VIP 7 (tips on a long press), "Unlocks at VIP21" below 21 with a ticket and 327951 on the server;
      at VIP 21 a draw takes one ticket and pays six prizes (soul stones of today's heroes), the third Again 327942;
      the ticket buys for 5,888 with `vip_xp` +5,888. Weekly VIP 12/13 packs stay "Purchased" on reopen (P3, no patch
      50). Server `ERROR` 0, logcat `LUA ERROR` 0. **Run 35 row 9 closed:**
      - [x] **Row 9 FAILED: the peak knock-out header and the match view disagreed after a stronger line-up**
            (header 34110, match view 39618 for team 3: the stored unit rows were live and uncapped;
            `C:/tmp/loa-run35/peak-header.txt`). Owner decision 10-12-2026: scale the capped team's unit rows to
            the decided power. Fixed in `6251af1`; run 35b (`9a26c65`, `docs/dev-loop.md` §7) row 9 PASS: match view
            34110 equals the header. Full suite 2949 passed, 1 skipped.
      Inventory `docs/protocol-coverage-2026-12-10-w19.md` (C3, `a5a0d2c`): sent 443; registered 374 (handled 351,
      placeholder 23); unregistered 69; `5_2133` handled.
      **Open (Wave 19):**
      - [x] **Known, cosmetic: the peak unit sums and the power differ by a few points.** Uncapped teams' unit
            rows differ from `rec.power` (power is a weighted stat sum; the rows are never scaled up), and the bot
            side differs by up to 2 from the per-unit rounding in `fit_bots` (run 35b: 34536 / 34538).
            **Closed (Wave 20):** B6 change 2: every entrant's unit rows sum to its team power; run 36 row 10 PASS.
      - [x] **O-W19-8 auto-inspire (VIP 16): not built.** It needed invented rules (when to spend and how much);
            the toggle answered flag 0.
            **Closed (Wave 20):** B6 builds auto-inspire from VIP 16 (morale to 100, up to 30,000 diamonds per
            edition); run 36 row 9 PASS. Peak auto sign-up (20280) is not built: see the Wave 20 open items.
      - [ ] **O-W19-4 divination reading (owner check):** the pool reading is invented and lives in one module of
            pure functions, so a retune is one file. A type-300 draw pays a slot hero about 0.9 % per draw; the
            week hero is shown but never paid by a draw. Owner confirms or changes the reading.
      - [ ] **Stock `localVIP` typo** (`MysteryUI.lua:609`, `PurchasePanel.lua:126, 139`): noted, not patched.
      - [ ] **329990 refresh-after-purchase not adopted:** the stock rule that store 2 refreshes only after
            a purchase (`ClientPlayer.buy_store`, no client reader) is left out.
      - [ ] **Not verified, not reproduced (run 35 finding 2):** the first Activate `5_2133` was lost once to a
            client socket drop 34 ms after the send (the retry was answered).
      - [ ] **Not verified (run 35 row 4):** the adventure-map stage panel stopped responding to taps and Back
            after a sweep (no error); the relaunch cleared it.
      - [ ] **Owner open questions:** (a) the peak may be too easy (the level-72 copy beats 125 of 127 bots);
            (b) a VIP-14 save with an old free stay: "Activate" still charges; (c) the 21 activities still closed
            (O-R-6; **amended (Wave 20):** 13 built, 8 stay closed, O-W20-13); (d) risk: the S25 Ultra may run arm64 only, and the APK ships armeabi-v7a only.
      Ready for Stefan's emulator pass.
      **Wave 20 status 11-12-2026 (probe run 36a 10-12-2026 and ACC-W20 run 36, `docs/dev-loop.md` §7; export of
      `1b16e25`, 380 handlers, `CLOSED_IDS` 8; no APK, `patched` 60, run 34's install `lastUpdateTime 2026-12-09
      15:37:09`; `data/player.db` SHA-1 unchanged):** rows 1-13 PASS, row 15 reproduces run 36a finding 2, row 14
      FAILED (below) and PASSES in run 36b (`d41c690`, merged `e731d63`). The wonderful activity opens behind the client's privilege tab; Milestones pays L70 (600
      diamonds, 500,000 gold) and "Go" opens the map; Refinery exchanges 3 of max 10 (1120 −15, 1130 +3, 17/20 left).
      Card Master: a normal draw takes one ticket for 10 points and a ♠2-♠9 card, Deluxe ×10 at 29 tickets opens the
      buy panel at 100, 5 tickets cost 500 diamonds and add 500 VIP exp, exchange 1 and box 11 pay. The wheels stop
      on the server's position, list ten prizes for ×10, pay box 1, show the rank awards "1", "2", "3", "4-10", open
      the ticket buy panel at 500 and refuse spins at Monday 02:00 (327974); last week's cycle mails rank 5 and
      boxes 1-3 at the first poll. First recharge: 339171 unpaid, the pack with energy 152 → 652 when paid, the icon
      stays gone after a relaunch, 327967 on a second claim. Gift code `loa2026` pays once, then 332546; `XYZ` 332547.
      Auto-inspire at VIP 16 fills morale to 100 for 30,000 diamonds (counter updated without a relaunch), 327951 at
      VIP 15. The peak match view equals the report headers for all three teams on both sides, and every entrant's
      unit rows sum to its power. The flip-card button survives seven polls. Server `ERROR` 0; logcat `LUA ERROR` 0
      except the 2 of the deliberate row-15 reproduction. **Open from run 36:**
      - [x] **Row 14 FAILED: the money cat vanished at the second poll for VIP ≥ 12.** Slot 31 was never sent, so
            the poll's slot walk ran `removeBtn2(MONEY_CAT)` (`GameToolsBtnPanel.lua:927-934`); `5_2046` re-adds it
            only at login. Same cause as run 36a finding 1 (slot 39, fixed in C1, `memory.py:928-931`)
            (`C:/tmp/loa-run36/frames/moneycat-v15-*.jpg`, `logcat-v15-login.txt`).
            **Closed (Wave 20):** `d41c690` (merged `e731d63`): `SLOT_MONEY_CAT = 31`, its value from the vip
            money-cat condition (VIP ≥ 12) with the same poll's settled VIP. Run 36b (`docs/dev-loop.md` §7) row 14
            PASS: 5 polls, both buttons kept. Slot sweep: no other slot in the client poll walk removes a button
            the server shows.
      Inventory `docs/protocol-coverage-2026-12-11-w20.md` (C3, `dfeb096`): sent 443; registered 374 (handled 364,
      placeholder 10); unregistered 69. **Built in Wave 20:** 13 of the 21 closed ids (the two wheels, Card Master,
      the wonderful activity, first recharge, gift code `LOA2026`), auto-inspire from VIP 16, peak unit rows that
      sum to the team power for every entrant, the slot 39 flip-card fix and the slot 31 money-cat fix. 8 ids stay
      closed with reasons (O-W20-13).
      **Open (Wave 20):**
      - [ ] **Owner checks (invented tables):** the wheel prizes (O-W20-4), the wheel ranking and bots (O-W20-5),
            Card Master (O-W20-6), the wonderful activity (O-W20-7) and the gift code table (O-W20-9). Each lives in
            one module, so a retune is one file.
      - [ ] **The wonderful window opens on the client's privilege-card tab** with a Chinese "recharge 68 yuan" text
            (`WonderfulActivityUI2.lua:92-105`); not patched.
      - [ ] **Peak auto sign-up (20280) not built.**
      - [x] **Stock client bug, reproduced: `OpenFundUI.lua:31` once a minute after the Launch Fund is closed.**
            `updateTimeHandler` (`OpenFundUI.lua:26-36`) is never unscheduled (`closeBtnCall`, `:130-132`, stops only
            `ActionHandle`). Not a server issue.
            **Closed (Wave 21):** patch 50, first version failed in run 37 row 2, fixed in `1c70601` (the handle is
            kept in a local `fundTick`); run 37b (`docs/dev-loop.md` §7) PASS.
      - [x] **Peak difficulty (owner call):** **Closed (Wave 21):** B2 `b6ca42d`; the owner chose `FIT_RAISE_MAX` 2.0
            (the knob in the peak module; 1.0 restores the old field). At 150 % of the field median the qualify rate
            is 69/100 (was 100/100) with 26 bots stronger. Run 37: 26 bots out-power the player, the account placed
            4th in its group and went out in knock-out round 1.
      - [x] **VIP-14 legacy free stay still charges "Activate"** (Wave 19 owner question b): **Closed (Wave 21):** B3
            `d74e22d`; run 37 row 3 activates it with no charge. The Purchase panel still shows the stock text "Cost
            6880" although nothing is charged.
      - [x] **O-W19-6 client-only VIP gates:** **Closed (Wave 21):** B1 `ba5f184`, server backstops (run 37 rows 1
            and 4).
      - [ ] **Test: `tests/test_gen_luaj_stubs.py` fails in a fresh worktree** (stub CRLF against LF):
            `gen_luaj_stubs.py:139` `write_text` writes CRLF on Windows while `.gitattributes` says `eol=lf`. Full
            suite at `1b16e25`: 3060 passed, 1 skipped; the money-cat worktree run: 3044 passed, 19 skipped, 1
            failed (the skips are untracked `data/` files missing in the worktree).
      - [ ] **Cosmetic: the first mailbox open showed 2 of 4 mails delivered by a poll** (the badge counted 4, a
            reopen listed all four; run 36 row 6).
      - [ ] **Not verified (run 36):** auto-inspire firing from a poll and stopping when the diamonds run out; Card
            Master Deluxe ×10 and point boxes above 100; wheel 2 boxes and the countdown reaching 0; the 300 s
            refresh.
      - [ ] **Emulator note, cause unknown:** the AVD's Android userspace restarted once during run 36 (kernel
            uptime unchanged, empty crash buffer); app starts were slower after it.
      Ready for Stefan's emulator pass.
      **Wave 21 status 11-12-2026 (ACC-W21 run 37, `docs/dev-loop.md` §7; export of `9a7df94`, 380 handlers,
      `CLOSED_IDS` 8; one APK in C2, `patched` 61, SHA-256 `7ab2d2be…`, `lastUpdateTime 2026-12-11 16:27:37`;
      `data/player.db` SHA-1 unchanged):** rows 1, 3, 4, 5, 10 and the W20 glances PASS, row 2 FAILED (below) and PASSES
      in run 37b (patch 50 fix `1c70601`, new APK SHA-256 `88ac1f96…`, `lastUpdateTime 2026-12-11 17:40:01`).
      The VIP backstops refuse what the stock client never sends: gold ×2 at VIP 10 → 327951, a ×10 sweep at level 60
      VIP 0 → `flag 1` (327951 logged), item 98 at VIP 20 → 327951, each writing nothing; the allowed cases still work
      in the client (gold Use Repeatedly ×6 at VIP 11, Sweep 10 times at VIP 4 paying ten runs, item 98 at VIP 21 for
      5,888 diamonds). A pre-Wave-19 free merchant stay activates with no charge (`mystery_bought` 0 → 1, diamond and
      `vip_xp` unchanged, the shop opens and stays after a relaunch, a second `5_2133` answers 329987), while a VIP-14
      save without a stay still pays 6,880. The peak at `FIT_RAISE_MAX` 2.0 ran formation, group and knock-out without
      an error: in that edition 26 of 127 bots out-power the player (1.00-1.05 ×), who placed 4th in the group,
      qualified and went out in the first knock-out round (final rank 32). Flip cards and the money cat stay after
      ≥ 2 polls. Server `ERROR` 0; logcat `LUA ERROR` 7, all row 2's. **Open from run 37:**
      - [x] **Row 2 FAILED: patch 50 does not stop the Launch Fund timer.** After the close, `self.updateTimeHandler`
            reads nil inside the tick as `deadTimeTxt` does, so the guard calls `scheduler.unscheduleGlobal(nil)` and
            fails at `OpenFundUI.lua:30` once a minute per closed window (one tap, two taps and a reopened window
            alike). The handle needs to live in a local upvalue (`C:/tmp/loa-run37/logcat-fund1.txt`,
            `client-errors.log`).
            **Closed (Wave 21):** `1c70601` keeps the handle in a local `fundTick`; run 37b row 2 PASS: `LUA ERROR` 0
            over 5 min after the first close, the countdown still ticks while the window is open. The cosmetic
            "Cost 6880" text and the rows not run are listed below.
      **Open (Wave 21):**
      - [ ] **Not run in run 37:** plan rows 6 (auto-inspire from a poll), 7 (Card Master and wheel boxes) and 9
            (mailbox frame against `5_2224`).
      - [ ] **Per-team raise limit not checked in-game** (one edition only; no replay).
      - [ ] **The client keeps merchant flags on the device across save copies** (run 37 deviation 3): a reused
            device shows the previous copy's merchant state until a reset login.
      - [ ] **Cosmetic: `s60` shows both sweep buttons although ×10 is refused** (the stock top-up tip, nothing
            sent; run 37 deviation 4).
      - [ ] **The `5_2020` push next to a refused second `5_2133` in the fake client** (likely the fake login's
            re-send); not traced.
      - [ ] **Test: `tests/test_gen_luaj_stubs.py` CRLF failure in fresh worktrees is still open** (see Open
            (Wave 20)).
      Full suite at `9a7df94`: 3088 passed, 1 skipped; `PATCHES` 61; handlers 380. Inventory
      `docs/protocol-coverage-2026-12-11-w21.md`: sent 443; registered 374 (handled 365, placeholder 9);
      `150_2071` moved from placeholder to handled (O-W21-6). Updated 11-12-2026.
      Ready for Stefan's emulator pass.

## Done — Plan A "boot to main city" (master, 41 commits, 98 tests)

- Own Android app `bg.stefan.loa` (cocos2d-x 2.2.2 Java runtime, quick-cocos2d-x Lua bridge, generated
  SDK stubs, stock `libgame.so`, stock assets, 10 Lua patches). Permissions INTERNET + VIBRATE only. Signed
  with `~/.loa-keystore` (never commit it, never lose it: same key = in-place upgrades).
- Python server `py -3.14 -m server`: framing from a live capture (`docs/protocol.md`), login (3_2001 creates
  the character), QueryMyselfRes for a fresh player, five main-city stubs, zero-stub policy for unknown ids.
- Dev loop on this PC: AVD `LOA_API30` (Android 11 x86_64, 32-bit ARM translation). `docs/dev-loop.md` has
  every command. The API 36 AVD cannot run the APK (64-bit only).
- Verified on the emulator: login scene → tutorial → main city as "stefan", level 1, energy 60/60, heartbeats.

## How to run (desktop, emulator)

```powershell
cd "C:\Users\Stefan.Nasev\Downloads\Claude Cowork\Claude Code\Projects\loa-private-server"
py -3.14 -m server                                   # window 1, log to data\server.log if redirected
& "$env:LOCALAPPDATA\Android\Sdk\emulator\emulator.exe" -avd LOA_API30 -no-snapshot-load   # window 2
# app is installed in the AVD; reinstall after a rebuild:
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install -r "$env:USERPROFILE\Downloads\LOA-private-release.apk"
```

Fresh character: stop the server, **move** `data\player.db` aside, start again. Never delete it.
Since the 26-11-2026 junction wipe only `data/player.db`, `player.db.pre-w2-acc2`,
`player.db.pre-boss-diag` and `player.db.pre-w3-acc2` exist; `plan-a-2026-10-21` (Stefan's Plan A
character), `b1-run*`, `pre-b2-acc*`, `pre-w2-acc1` and `stage3-fresh-char` are lost. Before removing
any worktree or export folder, unlink its `.stock` / `data` junctions first (`cmd /c rmdir <link>`),
because `git worktree remove` deletes through them. Tests:
`py -3.14 -m pytest -q --basetemp=C:/tmp/pytest-loa`.

## Later — in order

- [x] **Plan B3: dailies.** Done inside Plan B2 Wave 1 (24-11-2026): sign-in and the 7-day gift (`7109f6b`), mail
      with attachments (`186e1e4`), gold and diamond shops (`c4bde66`), rewards and prize overflow (`0f8dd8c`,
      `6b6cd4c`); daily tasks followed in Wave 2 E2 (`5cc228a`). Acceptance: run 8 (`b8d83fd`) and run 11 in
      `docs/dev-loop.md` section 7. Arena and guild were not built.
- [x] **Plan C: English UI.** Done (`0921568` 20-10-2026 .. `19c03b3` 25-11-2026, 47 `localise`/`english`
      commits): text through the Claude batch translator (`713d5e8`) instead of the llm00 Gemma run, images
      re-drawn (`localise.images`), story dialogue, and the League of Angels logo; the English APK
      (versionName 1.0.0.5) ran in runs 7-11. Emulator sheets in `docs/screens/en-2026-11-2*`. Leftover
      Chinese strings are listed per run in `docs/dev-loop.md` section 7.
- [ ] **Phone build (S20 Ultra), when wanted.** `settings.toml [net] host` = home Wi-Fi IPv4 of this PC,
      `py -3.14 -m client.build_assets`, `client\android\gradlew.bat assembleRelease` (JAVA_HOME = Android
      Studio JBR), same keystore, sideload. Firewall rule on the Private profile only; never forward port 8112
      (the server has no authentication: anyone on the LAN who connects is the character).
      **Open (Wave 16 C3):** O-W16-9, out of every wave; the box stays for the owner.
- [x] **Wave 4: rune engraving (`5_2841`, O-W3-6).** Opens with the catacombs at level 68
      (`RunePanel.lua:485-488`). `hero_rune_develop_info` has 51 rows (levels 0-50) on a full scan; `count(*)`
      says 0 because of the broken autoindex (`docs/protocol-coverage-2026-11-25.md`).
      Stale, closed by ACC-W9 (run 24): `5_2841` is registered in `runeseal`.
- [x] **Wave 4: restore guides 11700/14202** when arena/guild land: delete `guide.REPORTED_AS_FINISHED`
      (reports them as 11750/14204 at login, Board f-216389). 11700 stays reported as 11750 for good
      (run 22a: no shipped panel registers node 11710). Stale, closed by ACC-W9 (run 24): 14202 was
      restored by Wave 5 C2; 11700 stays reported.
- [ ] Later: `.gitattributes`, `Registry.message_class` error type, `fake_client` docstring, commit-trailer
      uniformity (history rewrite is Stefan's call), DecodeError handling is done.
      **Open (Wave 16 C3):** `.gitattributes` stale (`cd04a9d`, `* text=auto eol=lf`); the
      `Registry.message_class` error and the `fake_client` docstring by B3 `5a15563`; DecodeError done (the
      item says so); commit-trailer uniformity stays open as O-W16-8, default no history rewrite (owner's
      call, not done).

## Known client behaviour (do not re-discover)

- The client ignores `LoginRes.status = 327682`; character creation happens on `3_2001` (see spec amendment).
- `comSdk.IComSdk` does not exist in any stock dex; the 13 JNI exports stay undeclared.
- The boot waits for `comSdk_checkVersionCallback_event`; Lua patch 9 kicks `checkVersion()` after the listener.
- `files/upgrade/` must exist before the DB copy (patch 10).
- Header: 24 bytes, length = body only, district at offset 4 echoed by the client, no status on the wire.
- Non-fatal Lua errors on the main city today: `RoleData:updateRechangeCardsList` (5_2944 empty) and chat 11_2006.
- `QuerySelfTeamRes` has no `status` field, yet the client branches on `msg.status`: the native layer supplies 0
  from the header, so an empty zero-stub answer takes the SUCCESS branch and dies in `LineTeam.lua:34` instead of
  floating `x01025`. Same mechanism as the 327682 LoginRes finding.
- A header refusal (flag 2 at offset 16, the code at 20) floats only through a listener registered for
  that id: the dispatcher floats the code from inside its loop over the id's listeners
  (`MMMsgDispatcher.lua:98-116`, `isAlert`). An id with no listener floats nothing (run 22 row 4,
  `5_2818` before patch 36; run 23 row 7 after it).
- The peak PvP (`153_*`) times on the wire are seconds of the local day, which the client prints as
  HH:MM (`MMTools.lua:228-247`; Wave 11 settled 3): 52200 reads "14:30" (runs 26a and 26).
- `ClientEliminationFinalInfo.player1/2` are uint64 in the descriptor, yet the client's "self" compare
  with `g_roleData.player.id` holds (Cheer and Formation shown to the finalist) and `153_2023 {owner,
  final true}` arrives decodable with a bot's id below 2³² (run 26a row d; run 26 row 8).
- The island war (`150_*`) times on the wire are absolute unix seconds; the client subtracts its own
  `g_timeManager:getTime()` (`MMTools.lua:1038-1060`, `IslandsChallengeUI.lua:429-435`), unlike the
  `153_*` seconds of the day (runs 27a and 27).
- `150_2004` state 1 floats `x05049`, a key `Language_cn.lua` does not have: nothing shows (run 27a h).
  The client also floats x05085 and sends nothing on Monday 05:00-09:00 (`FunctionType.lua:1495-1507`),
  so states 3, 4 and 1 are not reached at real times (run 27 row 13).
- The compiled `SpardaMineBattleReq` (`150_2021`) has no `army` (the text proto has `auto = 5` and
  `army = 5`); `units` is 7 ints, the angel then heroes 1-6 (run 27a c).
- `150_2019` SpardaQueryUnitsReq is sent as `{mine}` only although `army` is required; protobuf 7.36.2
  parses it (`IsInitialized() False`), so the server must not trust `army` (run 27a c).
- The boss island is drawn only after the `150_2042` push, which the server queues on `150_2001`
  between `150_2002` and `150_2004` while a window is shown (runs 28a a and 28 row 8).
- `150_2046.guildRank` must never be nil: `GuildDemonBossListRow.lua:97-98` concatenates and compares it
  (the server always sends 1-8; a window not joined refuses 334108 instead, run 28 row 11).
- A status-0 get-all `150_2048` iterates `prize_index_list` with `pairs` and no nil check
  (`GuildBattleBossAwardUI.lua:74-112`), so it always carries a non-empty list; the client hides Claim
  All when no tier is claimable (run 28a a).
- A refused `150_2051` shows the client's retry dialog before the scene (`BattleFactoryBase.lua:906-931`);
  leaving a boss fight through pause → "Exit battle now?" sends no `150_2051` at all (the fight stays
  spent, run 28 row 10).
- The boss award badge reads the old 12-row table (`RoleData.lua:860`) and may disagree with the 15-row
  award UI above tier 12 (cosmetic, Wave 13 risk 7).
- Crusade (`152_*`, run 29): both camps must be complete in every `152_2004` (a missing building
  compares a nil `hp` at `GVGMapBuild.lua:78/91`; `max_hp` 0 divides at `CrossGVGBuildInfoPanel.lua:66`),
  and every `CrusadeTeamInfo` carries `angel_fight_times` with 3 entries and `buy_fight_times` with 5
  (Wave 14 traps 1-2). `CrusadeFightRes.break` is a Python keyword: `setattr(res, "break", …)`.
- A refused `152_2032` leaves the compare screen without its back button
  (`GVGCompareLine.lua:211-216, 306`), so `152_2031` refuses only real misuse; a `152_2024` for another
  guid in the fight phase overwrites the player's own teams (`GVGMapUI.lua:637, 652`).
- In 报名/匹配 the crusade map is locked to the own half (`GVGMapUI.lua:917-921`); a bot row on a point
  sends `152_2023` only from the player's own point (`CrossGVGLineUpPanel.lua:271, 43`); the first 挑战
  after a result left through the replay opens nothing, because `openChoosePanel` swallows one
  `152_2024` while `fight_result` is set (`GVGMapUI.lua:661-664, 785-786`); a defender whose `teamId`
  equals one of the player's teams is treated as the player's own (`GVGDataHelp.lua:1001-1016`, run 29
  finding 1).
- The stock bodies of mails 101010 and 101040 say 下路 for the top road (copy errors in `mail_info`,
  sent verbatim); store 20 本周热点商店 has no `store_info` row and no tab is drawn (run 29 row 14).
- `148_*` old island war: no stock entry. `ConsortiaBattleScene` opens only from a `148_2006`. The client
  registers six global `148_*` listeners at start (2002, 2004, 2006, 2040, 2042, 2082; seen in every
  logcat). A `148_2004 {season_state 2}` push would open the scene (O-W15-1, not used); run 30a row (e): on
  the zero `148_2006` it raises at `ConsortiaBattleScene.lua:769` and `:879`, sends `148_2033`, and the back
  arrow leads out.
- `UI_Strength` (`StrengthUI`) is the Buy Stamina window, opened only by the `5_2146` listener from the
  stamina "+" (`FunctionType.lua:549-557`); the Sparda war map keeps scrolling after a fast swipe until a
  tap on the sea (run 30a).
- The `5_2039` red-point poll (`GameToolsBtnPanel.lua:102-120`) does not run while a full window is open:
  carnival progress done with the carnival window open (run 25a e, run 25 row 10) and a peak knock-out round
  due with the bracket on screen (run 26 row 5) show only when the window is re-entered.
- `5_2140` is safe only while the client's unlock matches `function_unlock(10040)`; a change on either side
  reopens it. It never floated in run 20 (82 answers, all `status` 0).
- Island war, run 31 (cosmetic, client-drawn): the fourth robbing buy alert reads "Spend 0 Diamonds …
  3/3", because `IslandsChallengeUI.lua:405` shows the stored price and the server sends 0 when no buy is
  left (`spardafight.py:382`); OK is still refused 334101 and nothing is spent. A robbed mine's Plunder is
  refused by the client itself with the w03019 float (`IslandsChallengeUI.lua:296-298`, `mine_rob` 0); the
  server's 334114 stays as a backstop. The "Spend 0" text is gone since Wave 17 B5 (O-W17-12, merge
  `441fca1`): run 32 row 11 reads "Spend 400 Diamonds … Purchases Today: 3/3", OK refused 334101.
- Hero names wider than a hire card run past its edge (the stock name line `SociatyRentLineRenderBox.lua:49`,
  run 31 finding 3); patch 41 fits only the "From …" line.
