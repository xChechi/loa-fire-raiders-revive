# Protocol coverage, 09-12-2026: every client-sent request id with its status

Plan `docs/superpowers/plans/2026-12-08-plan-b2-wave17.md`, C2. This document
replaces `docs/protocol-coverage-2026-12-07.md`, which stays in place as history
(as do the older `docs/protocol-coverage-2026-11-25.md` and
`docs/coverage-2026-11-23.md`). The change against 07-12: `134_2001`
BugReportReq moved from `silent` to `handled` (Wave 17, B7), and runs 32 and
32a were added to the runtime scan.

**What is hand-written.** `tools.coverage --out` writes the whole file, so a
re-run overwrites everything. Hand-written: this title block, "Method",
"Counts" (moved up from the tool's last section, figures unchanged), and the
four sections after the tool's "Runtime" list ("Name-based sends with no
msgIDMap entry" to "Runtime over runs 14-32a"). Everything from "Every
client-sent id" to "Runtime: sent without an answer key" is the tool's output
unchanged (its `# Client-sent request ids` heading renamed). On a re-run, put
the tool's output between the hand sections again.

## Method

- Command (exit code 0, no unregistered id without a reason):
  `timeout 900 py -3.14 -m tools.coverage --runs "C:/tmp/loa-run1*" --runs "C:/tmp/loa-run2*" --runs "C:/tmp/loa-run3*" --out docs/protocol-coverage-2026-12-09.md`
  (Python 3.14.3, 36 s). The tool builds its handler registry on its own empty
  temp db; it has no `--db` (since 4002e4e), so no player db was opened or
  copied (the plan's `--db C:/tmp/loa-c2w17/scratch.db` is obsolete).
- HEAD: `b159ce711affe844cb9e1f2489c8a7229e22688a` (branch `plan-b2-wave17`,
  "merge: Wave 17 b10").
- Stock: `.stock/assets/scripts` (Lua), `.stock/assets/res/utils/net/msgIDMap.lua` (names).
- Run folders scanned for `logcat*.txt`: C:/tmp/loa-run14, loa-run15, loa-run16,
  loa-run18, loa-run19, loa-run21, loa-run22, loa-run22a, loa-run23, loa-run23a,
  loa-run24, loa-run24a, loa-run25, loa-run25a, loa-run26, loa-run26a, loa-run27,
  loa-run27a, loa-run28, loa-run28a, loa-run29, loa-run29b, loa-run30a, loa-run31,
  loa-run31a, loa-run32, loa-run32a (loa-run32 holds no logcat files).

## Counts

- sent: 443
- registered: 373 (handled 340, placeholder 33)
- unregistered: 70 (zero-stub 67, silent 3)
- unregistered with a reason: 70
- unregistered without a reason: 0
- referenced, sender indirect: 6
- registered but not sent: 6
- runtime sent without an answer: 3

Against 07-12: registered +1 (handled 339 → 340), unregistered −1 (silent
4 → 3); both moves are `134_2001`.

## Every client-sent id

"Sent" is a lower bound from static scanning of the Lua scripts; ids built at run time are missed (see "Registered but not sent").

| id | name | status | module or reason | sender |
|---|---|---|---|---|
| `3_2001` | LoginReq | handled | login | `app/game/net/LoginSocketData.lua:268` |
| `3_2003` | GameplayReq | handled | login | `app/game/net/LoginSocketData.lua:310` |
| `3_2005` | ProtocolReq | handled | login | `app/game/net/LoginSocketData.lua:70` |
| `3_2009` | HeartbeatReq | handled | login | `app/game/model/mainSceneData/MainSceneData.lua:30` |
| `3_2015` | QuerySrvStateReq | handled | login | `app/game/net/LoginSocketData.lua:72` |
| `5_2005` | QueryMyselfReq | handled | player | `app/game/net/LoginSocketData.lua:341` |
| `5_2009` | CheckInReq | handled | checkin | `app/game/view/ui/SignUI.lua:414` |
| `5_2013` | SyncEnergyReq | handled | buy | `app/game/view/ui/mainUI/GameEnergryTipPanel.lua:47` |
| `5_2015` | CheckInQueryReq | handled | checkin | `app/game/type/FunctionType.lua:1341` |
| `5_2021` | - | silent | unreachable: no msgIDMap.lua entry, nothing leaves the client | `app/game/view/ui/SignUI.lua:456` |
| `5_2023` | VipCheckInAppendReq | handled | checkin | `app/game/view/ui/SignUI.lua:421` |
| `5_2025` | CheckInTotalAwardReq | handled | checkin | `app/game/view/ui/SignUI.lua:320` |
| `5_2027` | ChangeAvatarReq | handled | player | `app/game/view/ui/myGroupInfo/GruopInfoCtr.lua:147` |
| `5_2029` | ChangeNicknameReq | handled | player | `app/game/view/ui/myGroupInfo/GruopInfoCtr.lua:142` |
| `5_2033` | QuerySimplePlayerReq | handled | otherplayer | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:60` |
| `5_2037` | ExchangePackageReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/ConfirmPanel.lua:140` |
| `5_2039` | SyncRedPointReq | handled | memory | `app/game/view/ui/mainUI/GameToolsBtnPanel.lua:102` |
| `5_2041` | SaveGuideIdReq | handled | guide | `app/game/manager/NewGuideManager.lua:234` |
| `5_2043` | LoginAwardReq | handled | checkin | `app/game/view/ui/seven/SevenCell.lua:74` |
| `5_2077` | LadderPlayerSimpleInfoReq | handled | otherplayer | `app/game/view/ui/guildGve/rank/GveRankRight.lua:268` |
| `5_2079` | RedEnvelopeActivityInfoReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/SendRedPackPanel.lua:108` |
| `5_2081` | SendRedEnvelopeReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/SendRedPackRender.lua:154` |
| `5_2083` | OtherSendRedEnvelopesReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/OpenRedPackPanel.lua:95` |
| `5_2085` | OpenRedEnvelopeReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/OpenRedPackRender.lua:100` |
| `5_2087` | SelfOpenRedEnvelopesAwardReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/info/RobInfoPanel.lua:97` |
| `5_2089` | SelfSendRedEnvelopesAwardReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/info/SendInfoPanel.lua:95` |
| `5_2091` | QueryRedEnvelopeAwardReq | zero-stub | out of scope: O-R-11 (red envelopes, window never opens) | `app/game/view/ui/redpack/reward/RewardRedPackUI.lua:61` |
| `5_2103` | HeroSkillUpReq | handled | hero | `app/game/view/ui/roleUI/RoleUICtr.lua:222` |
| `5_2105` | HeroEquipReq | handled | hero | `app/game/view/ui/roleUI/RoleUICtr.lua:154` |
| `5_2107` | HeroStarUpReq | handled | hero | `app/game/view/ui/roleUI/RoleUICtr.lua:116` |
| `5_2109` | HeroQualityUpReq | handled | hero | `app/game/view/ui/roleUI/RoleUICtr.lua:179` |
| `5_2111` | ItemCompositeReq | handled | hero | `app/game/view/ui/bag/BagComposePanel.lua:240` |
| `5_2117` | TrainQualityUpReq | handled | train | `app/game/view/ui/train/TrainCtr.lua:345` |
| `5_2119` | TrainUseReq | handled | train | `app/game/view/ui/train/TrainCtr.lua:106` |
| `5_2121` | GachaInfoReq | handled | gacha | `app/game/type/FunctionType.lua:1305` |
| `5_2123` | GachaReq | handled | gacha | `app/game/view/ui/tavern/fg/TavernFace.lua:248` |
| `5_2125` | TrainSpeedUpReq | handled | train | `app/game/view/ui/train/TrainCtr.lua:462` |
| `5_2127` | HeroCallReq | handled | hero | `app/game/view/ui/roleListUI/RoleListCtr.lua:214` |
| `5_2129` | QueryOrRefreshStoreInfoReq | handled | shop | `app/game/type/FunctionType.lua:1399` |
| `5_2131` | UseItemReq | handled | bag | `app/game/view/ui/bag/BagCtr.lua:85` |
| `5_2133` | BuyStoreReq | zero-stub | out of scope: O-R-7 (keep the merchant, VIP >= 14) | `app/game/view/ui/mystery/PurchasePanel.lua:133` |
| `5_2135` | BuyMerchandiseReq | handled | shop | `app/game/view/ui/discountShopUI/DiscountItemInfo.lua:441` |
| `5_2137` | SellItemReq | handled | bag | `app/game/view/ui/bag/BagCtr.lua:67` |
| `5_2139` | QueryTrainInfoReq | handled | train | `app/game/view/ui/train/TrainCache.lua:111` |
| `5_2141` | BuyEnergyReq | handled | buy | `app/game/view/ui/StrengthUI.lua:296` |
| `5_2143` | BuyGoldReq | handled | buy | `app/game/view/ui/DigUI.lua:629` |
| `5_2145` | QueryBuyEnergyReq | handled | buy | `app/game/type/FunctionType.lua:1391` |
| `5_2147` | QueryBuyGoldReq | handled | buy | `app/game/type/FunctionType.lua:1329` |
| `5_2149` | SellAllGoldStockReq | handled | bag | `app/game/view/ui/normalShop/BargainPanel.lua:130` |
| `5_2161` | RuneLevelUpReq | handled | rune | `app/game/view/ui/rune/RuneCtr.lua:433` |
| `5_2163` | HeroEquipAllReq | handled | hero | `app/game/view/ui/roleUI/RoleUICtr.lua:267` |
| `5_2165` | BuyXpItemReq | handled | train | `app/game/view/ui/train/TrainBuyItemPanel.lua:268` |
| `5_2167` | GiftEverydayDrawReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/scenes/MainScene.lua:307` |
| `5_2169` | QueryAvatarListReq | handled | player | `app/game/view/ui/myGroupInfo/GruopInfoCtr.lua:26` |
| `5_2201` | LevelIntoReq | handled | level | `app/game/view/ui/level/fg/LevelNext.lua:131` |
| `5_2203` | LevelOutReq | handled | level | `app/game/view/scenes/battleScene/type/BattleFactoryLevel.lua:387` |
| `5_2205` | LevelCleanReq | handled | level | `app/game/view/ui/des/DesSweepPanel.lua:502` |
| `5_2207` | LevelResetReq | handled | level | `app/game/view/ui/des/DesBuyPanel.lua:223` |
| `5_2209` | LevelChapterPrizeReq | handled | level | `app/game/view/ui/level/fg/box/LevelBoxStarPanel.lua:127` |
| `5_2213` | GoldTrailsInfoReq | handled | goldtrial | `app/game/view/ui/CoinLine.lua:168` |
| `5_2215` | GoldTrailsResultReq | handled | goldtrial | `app/game/view/scenes/battleScene/type/BattleFactoryCoinTry.lua:205` |
| `5_2217` | GoldTrailsPrizeReq | handled | goldtrial | `app/game/view/ui/goldTry/GoldTryAwardItem.lua:103` |
| `5_2223` | MailReceiveReq | handled | mail | `app/game/type/FunctionType.lua:1381` |
| `5_2225` | MailCheckReq | handled | mail | `app/game/view/ui/email/EmailInfoPanel.lua:236` |
| `5_2227` | MailCheckAllReq | handled | mail | `app/game/view/ui/email/EmailUnreadPanel.lua:161` |
| `5_2241` | EventAwardReq | handled | events | `app/game/view/ui/newtask/NewTaskUICtr.lua:518` |
| `5_2243` | AllEventAwardReq | handled | events | `app/game/view/ui/newtask/NewTaskUI.lua:151` |
| `5_2303` | SummonAngelReq | handled | angel | `app/game/view/ui/angel/AngelCard.lua:208` |
| `5_2305` | UpgradeAngelStarReq | handled | angel | `app/game/view/ui/angel/AngelSkill.lua:38` |
| `5_2309` | UpgradeAngelAuraReq | handled | angel | `app/game/view/ui/angel/AngelCircle.lua:29` |
| `5_2311` | - | silent | unreachable: no msgIDMap.lua entry, nothing leaves the client | `app/game/view/ui/angel/AngelSkillCell.lua:465` |
| `5_2317` | GameReadyReq | handled | player | `app/game/view/RPGGame.lua:320` |
| `5_2319` | QueryActivityReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/type/FunctionType.lua:1431` |
| `5_2321` | GetActivityAwardReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/angelPeng/AngelPengAwardPanel.lua:171` |
| `5_2323` | UpgradeAngelSpellReq | handled | angel | `app/game/view/ui/angel/AngelSkill.lua:73` |
| `5_2327` | QuerySelfTeamReq | handled | team | `app/game/type/FunctionType.lua:1133` |
| `5_2329` | FirstRechargeRewardReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/FirstRechargeUI.lua:146` |
| `5_2331` | HerotrialsInfoReq | handled | herotrial | `app/game/type/FunctionType.lua:1310` |
| `5_2333` | HerotrialsBattleReq | handled | herotrial | `app/game/view/ui/HeroTryLine.lua:192` |
| `5_2335` | HerotrialsBattleResultReq | handled | herotrial | `app/game/view/scenes/battleScene/type/BattleFactoryHeroTry.lua:186` |
| `5_2337` | UseCleanEliteItemReq | handled | level | `app/game/view/ui/LevelItemSweep.lua:611` |
| `5_2339` | QueryHeroMarketNewReq | handled | mercenary | `app/game/view/ui/sociaty/sociatycamp/SociatyCampSelfPanel.lua:23` |
| `5_2341` | HeroRentOutNewReq | handled | mercenary | `app/game/view/ui/sociaty/SociatyCampUI.lua:122` |
| `5_2343` | HeroCallbackNewReq | handled | mercenary | `app/game/view/ui/sociaty/sociatycamp/SociatyCampSelfRender.lua:253` |
| `5_2347` | QueryAllHeroMarketNewReq | handled | mercenary | `app/game/view/ui/sociaty/sociatycamp/SociatyCampHerosPanel.lua:25` |
| `5_2401` | CreateGuildReq | handled | guild | `app/game/view/ui/sociaty/SociatyList.lua:171` |
| `5_2403` | QueryGuildReq | handled | guild | `app/game/view/ui/sociaty/SociatyList.lua:120` |
| `5_2405` | GuildApplicationReq | handled | guild | `app/game/view/ui/sociaty/sociatyList/SociatySelectedBox.lua:139` |
| `5_2407` | GuildCheckApplicationReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainExaminePanel.lua:78` |
| `5_2409` | QueryGuildInfoReq | handled | guild | `app/game/type/FunctionType.lua:1270` |
| `5_2411` | QueryGuildTrainInfoReq | handled | guild | `app/game/type/FunctionType.lua:1481` |
| `5_2413` | QueryGuildTraineeInfoReq | handled | guild | `app/game/view/ui/sociaty/sociatyTrainUI/SociatyTrainCtr.lua:21` |
| `5_2415` | GuildTrainReq | handled | guild | `app/game/view/ui/sociaty/sociatyTrainView/TrainCtr.lua:89` |
| `5_2417` | QueryGuildMallReq | handled | guild | `app/game/view/ui/sociaty/SociatyMain.lua:186` |
| `5_2419` | GuildLeaveReq | handled | guild | `app/game/view/ui/sociaty/SociatyMain.lua:489` |
| `5_2421` | GuildCleanReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainSelectedBox.lua:253` |
| `5_2423` | GuildTransferReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainSelectedBox.lua:262` |
| `5_2425` | GuildPromoteReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainSelectedBox.lua:275` |
| `5_2427` | GuildAnnouncementReq | handled | guild | `app/game/view/scenes/consortiaScene/ConsortiaBuildClipboard.lua:120` |
| `5_2429` | GuildForceApplicationReq | handled | guild | `app/game/view/ui/sociaty/sociatyList/SociatySelectedBox.lua:146` |
| `5_2433` | QueryPlayerTeamReq | handled | mercenary | `app/game/view/ui/sociaty/sociatycamp/SociatyCampHeroRender.lua:103` |
| `5_2435` | QueryPicnicPriceReq | handled | picnic | `app/game/view/ui/sociaty/sociatyParty/SociatyPartyCtr.lua:7` |
| `5_2437` | PicnicCreateReq | handled | picnic | `app/game/view/ui/sociaty/sociatyParty/SociatyPartyInvitationUI.lua:219` |
| `5_2439` | PicnicJoinReq | handled | picnic | `app/game/view/scenes/consortiaScene/ConsortiaBuildParty.lua:260` |
| `5_2441` | PicnicCookReq | handled | picnic | `app/game/view/ui/sociaty/sociatyPartyStart/SociatyPartyStartPanel.lua:145` |
| `5_2445` | QueryPicnicInfoReq | handled | picnic | `app/game/type/FunctionType.lua:798` |
| `5_2461` | QueryGuildTechReq | handled | guild | `app/game/view/ui/sociaty/sociatyResearch/SociatyResearchDonatePopup.lua:429` |
| `5_2463` | DonateGuildTechReq | handled | guild | `app/game/view/ui/sociaty/sociatyResearch/SociatyResearchDonatePopup.lua:349` |
| `5_2465` | PlayerLadderReq | handled | otherplayer | `app/game/view/ui/TopView.lua:79` |
| `5_2471` | GuildReviewReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainAutoExamineBox.lua:127` |
| `5_2475` | ActiveRewardReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainAwardBox.lua:137` |
| `5_2513` | PkReq | handled | arena | `app/game/view/ui/challenge/ChallengeBattleLine.lua:55` |
| `5_2517` | GodChallengeReq | handled | godtower | `app/game/view/ui/NpcTowerUI.lua:768` |
| `5_2519` | GodLevelResetReq | handled | godtower | `app/game/view/ui/NpcTowerUI.lua:902` |
| `5_2521` | GodQueryBuyLevelResetReq | handled | godtower | `app/game/view/ui/NpcTowerUI.lua:83` |
| `5_2523` | GodBuyLevelResetReq | handled | godtower | `app/game/view/ui/NpcTowerUI.lua:898` |
| `5_2525` | GodChapterCleanReq | handled | godtower | `app/game/view/ui/npcTower/NpcTowerSweepDetailUI.lua:284` |
| `5_2527` | GodQueryBuyChapterCleanReq | handled | godtower | `app/game/view/ui/npcTower/NpcTowerSweepDetailUI.lua:49` |
| `5_2529` | GodBuyChapterCleanReq | handled | godtower | `app/game/view/ui/npcTower/NpcTowerSweepDetailUI.lua:185` |
| `5_2531` | GodFightReq | handled | godtower | `app/game/view/scenes/battleScene/type/BattleFactoryGodPve.lua:132` |
| `5_2533` | ArtifactMainReq | handled | artifact | `app/game/type/FunctionType.lua:1440` |
| `5_2535` | ArtifactDevelopeInfoReq | handled | artifact | `app/game/view/ui/ArtifactUI.lua:206` |
| `5_2537` | ArtifactLevelUpReq | handled | artifact | `app/game/view/ui/artifact/PromotPanel.lua:166` |
| `5_2539` | ArtifactAdvanceUpReq | handled | artifact | `app/game/view/ui/ArtifactUI.lua:268` |
| `5_2541` | ArtifactEquipReq | handled | artifact | `app/game/view/ui/artifact/ArtifactBag.lua:189` |
| `5_2543` | GodDrawReq | handled | godtower | `app/game/view/ui/npcTower/NpcTowerCardUI.lua:267` |
| `5_2545` | ArtifactSmeltReq | handled | artifact | `app/game/view/ui/artifact/ArtifactComposeUI.lua:377` |
| `5_2547` | GodGetChestReq | handled | godtower | `app/game/view/ui/NpcTowerUI.lua:463` |
| `5_2549` | ArtifactBagReq | handled | artifact | `app/game/view/ui/ArtifactUI.lua:155` |
| `5_2551` | GodFightIntoReq | handled | godtower | `app/game/view/ui/npcTower/NpcTowerLine.lua:156` |
| `5_2553` | ArtifactComposeReq | handled | artifact | `app/game/view/ui/artifact/ArtifactBagLeft.lua:173` |
| `5_2555` | ArtifactSmeltMainReq | handled | artifact | `app/game/view/ui/artifact/ArtifactComposeUI.lua:38` |
| `5_2559` | QueryVipGiftReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/VIPGiftUI.lua:30` |
| `5_2561` | GetVipGiftReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/recharge/RechargeGiftPanel.lua:99` |
| `5_2563` | GodCdResetReq | handled | godtower | `app/game/view/ui/NpcTowerUI.lua:922` |
| `5_2565` | QueryHeroRuneReq | handled | rune | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:408` |
| `5_2571` | BlessBuyLocationReq | handled | bless | `app/game/view/ui/protect/OpenMedalFieldPanel.lua:174` |
| `5_2573` | BlessHeroAddReq | handled | bless | `app/game/view/ui/MedalDetailInfoUI.lua:326` |
| `5_2575` | BlessFusingReq | handled | bless | `app/game/view/ui/protect/CombinePanel.lua:95` |
| `5_2577` | BlessQueryReq | handled | bless | `app/game/type/FunctionType.lua:1597` |
| `5_2581` | OpenActivityQueryReq | handled | carnival | `app/game/type/FunctionType.lua:1595` |
| `5_2583` | OpenActivityEventReq | handled | carnival | `app/game/view/ui/sevenActivity/SevenActivityMain.lua:296` |
| `5_2585` | CheckinExtremeRewardReq | handled | checkin | `app/game/view/ui/SignUI2.lua:500` |
| `5_2589` | ExitSoulStoreReq | handled | shop | `app/game/view/ui/LegendsUI.lua:160` |
| `5_2591` | BlessQueryPlayersReq | handled | otherplayer | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:222` |
| `5_2595` | ActivityConvertMaxAmountReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/anniversary/AnniversaryCtr.lua:61` |
| `5_2597` | BlessQuickAddUnitReq | handled | bless | `app/game/view/ui/MedalDetailInfoUI.lua:176` |
| `5_2601` | PicnicInviteeListReq | handled | picnic | `app/game/view/ui/sociaty/sociatyParty/SociatyPartyRenderBox.lua:306` |
| `5_2607` | FriendDelReq | handled | friends | `app/game/framework/tips/AddFriendPanel.lua:153` |
| `5_2609` | FriendTalkReq | handled | friends | `app/game/view/ui/friendsChatUI/FriendsChatPanel.lua:299` |
| `5_2611` | FriendQueryReq | handled | friends | `app/game/view/ui/friendsChatUI/FriendFindPanel.lua:194` |
| `5_2613` | FriendApplyReq | handled | friends | `app/game/framework/tips/AddFriendPanel.lua:175` |
| `5_2615` | FriendQueryTalkReq | handled | friends | `app/game/view/ui/FriendsChatUI.lua:546` |
| `5_2619` | FriendVerifyReq | handled | friends | `app/game/framework/tips/AddFriendPanel.lua:223` |
| `5_2621` | BuyHeroSignetReq | handled | signet | `app/game/view/ui/LevelDes.lua:311` |
| `5_2623` | LevelReporterQueryReq | handled | player | `app/game/view/ui/des/DesFlagPanel.lua:63` |
| `5_2639` | GuildlevelCheckLevelsPrizeReq | handled | gve | `app/game/view/ui/GVELevelListUI.lua:251` |
| `5_2641` | AwakenLevelUpReq | handled | awaken | `app/game/view/ui/roleUI/roleLeft/RoleAwakeView.lua:146` |
| `5_2643` | StoreQueryAllMerchandiseReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/DiscountShopUI.lua:578` |
| `5_2645` | OpenServerBuyReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/OpenFundUI.lua:237` |
| `5_2647` | OpenServerPrizeReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/OpenFundUI.lua:204` |
| `5_2649` | StoreGetLocalizationPointReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/DiscountShopUI.lua:250` |
| `5_2651` | GuildlevelQueryReq | handled | gve | `app/game/type/FunctionType.lua:1600` |
| `5_2653` | GuildlevelChapterQueryReq | handled | gve | `app/game/view/ui/GVELevelListUI.lua:56` |
| `5_2655` | GuildlevelLevelQueryReq | handled | gve | `app/game/view/ui/GVELevelDetailUI.lua:61` |
| `5_2657` | GuildlevelFightReq | handled | gve | `app/game/view/ui/guildGve/GVELevelLine.lua:135` |
| `5_2659` | GuildlevelBuyCntReq | handled | gve | `app/game/view/ui/guildGve/GVELeftTimePanel.lua:148` |
| `5_2661` | GuildlevelCheckLevelPrizeReq | handled | gve | `app/game/view/ui/GVELevelDetailUI.lua:238` |
| `5_2663` | GuildlevelQueryChapterPrizeReq | handled | gve | `app/game/view/ui/GVEChapterAwardUI.lua:74` |
| `5_2665` | GuildlevelCheckChapterPrizeReq | handled | gve | `app/game/view/ui/GVEChapterAwardUI.lua:644` |
| `5_2667` | GuildlevelQueryRankReq | handled | gve | `app/game/view/ui/guildGve/GVERankUI.lua:197` |
| `5_2669` | GuildlevelChangeChapterReq | handled | gve | `app/game/view/ui/guildGve/GuildChapterPopPanel.lua:121` |
| `5_2671` | BlessDecomposeReq | handled | bless | `app/game/view/ui/bag/BagCtr.lua:95` |
| `5_2673` | MemoryStartReq | handled | memory | `app/game/view/ui/RecallChapterListUI.lua:54` |
| `5_2675` | MemoryCheckpointQueryReq | handled | memory | `app/game/view/ui/RecallLevelListUI.lua:82` |
| `5_2677` | MemoryChooseDifficultyReq | handled | memory | `app/game/view/ui/RecallLevelListUI.lua:971` |
| `5_2679` | MemoryBoxReq | handled | memory | `app/game/view/ui/RecallAwardListUI.lua:218` |
| `5_2681` | MemoryCdResetReq | handled | memory | `app/game/view/ui/RecallLevelDetailUI.lua:259` |
| `5_2683` | MemoryResetReq | handled | memory | `app/game/view/ui/RecallLevelDetailUI.lua:241` |
| `5_2685` | MemorySweepReq | handled | memory | `app/game/view/ui/RecallLevelListUI.lua:1213` |
| `5_2687` | MemoryBuySweepReq | handled | memory | `app/game/view/ui/RecallLevelListUI.lua:1165` |
| `5_2689` | MemoryBattleStartReq | handled | memory | `app/game/view/ui/recall/RecallLine.lua:214` |
| `5_2691` | MemoryBattleEndReq | handled | memory | `app/game/view/scenes/battleScene/type/BattleFactoryRecall.lua:58` |
| `5_2693` | MemorySmallCheckpointQueryReq | handled | memory | `app/game/view/ui/RecallLevelDetailUI.lua:253` |
| `5_2695` | HeroTransmigrateReq | handled | rebirth | `app/game/view/ui/roleUI/roleRebirth/RoleRebirthPanel.lua:262` |
| `5_2699` | ChangeGuildNameReq | handled | guild | `app/game/view/ui/sociaty/SociatyMain.lua:670` |
| `5_2701` | HeroDevelopQueryReq | handled | herodevelop | `app/game/view/ui/heroGrowth/HeroGrowthInfo.lua:795` |
| `5_2703` | HeroDevelopReq | handled | herodevelop | `app/game/view/ui/heroGrowth/HeroGrowthInfo.lua:731` |
| `5_2705` | HeroDevelopEnsureReq | handled | herodevelop | `app/game/view/ui/heroGrowth/HeroGrowthInfo.lua:749` |
| `5_2725` | ItemCompositeAllReq | handled | hero | `app/game/view/ui/bag/BagComposePanel.lua:218` |
| `5_2727` | MagicArmyQueryReq | handled | mojun | `app/game/view/ui/MojunStruckUI.lua:25` |
| `5_2729` | MagicArmyBattleStartReq | handled | mojun | `app/game/view/ui/mojunStruck/MojunLine.lua:161` |
| `5_2731` | MagicArmyBattleEndReq | handled | mojun | `app/game/view/scenes/battleScene/type/BattleFactoryMojun.lua:162` |
| `5_2733` | SignetEquipReq | handled | signet | `app/game/view/ui/StampUI.lua:274` |
| `5_2735` | SignetUnequipReq | handled | signet | `app/game/view/ui/StampUI.lua:385` |
| `5_2737` | SignetLevelUpReq | handled | signet | `app/game/view/ui/StampUI.lua:475` |
| `5_2739` | SignetDecomposeReq | handled | signet | `app/game/view/ui/StampUI.lua:584` |
| `5_2745` | SignetForAnyPlayerReq | handled | otherplayer | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:252` |
| `5_2749` | CardMasterMainReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/type/FunctionType.lua:1243` |
| `5_2751` | CardMasterConvertReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/card/CardExchangePanel.lua:118` |
| `5_2753` | CardMasterGachaReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/card/CardOpenPanel.lua:612` |
| `5_2755` | CardMasterPointsAwardReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/card/CardOpenPanel.lua:393` |
| `5_2769` | HelperQueryReq | handled | helper | `app/game/type/FunctionType.lua:1616` |
| `5_2771` | HelperSaveConfigReq | handled | helper | `app/game/view/ui/assistant/AssistantPanel.lua:305` |
| `5_2773` | HelperExecReq | handled | helper | `app/game/view/ui/assistant/AssistantPanel.lua:322` |
| `5_2775` | HelperLogReq | handled | helper | `app/game/view/ui/assistant/AssistantPanel.lua:485` |
| `5_2779` | AngelAdvanceQueryReq | handled | angeladvance | `app/game/view/ui/angel/AngelAdvance.lua:61` |
| `5_2781` | AngelAdvanceReq | handled | angeladvance | `app/game/view/ui/angel/AngelAdvance.lua:668` |
| `5_2783` | AngelAdvanceAutoReq | handled | angeladvance | `app/game/view/ui/angel/AngelAdvance.lua:658` |
| `5_2785` | AngelAdvanceReportQueryReq | handled | angeladvance | `app/game/view/ui/angel/AngelAdvanceInfoPanel.lua:29` |
| `5_2801` | QueryMyPushMessageReq | handled | player | `app/game/view/RPGGame.lua:326` |
| `5_2803` | AngelInheritanceReq | handled | angeladvance | `app/game/view/ui/angel/AngelInheritancePanel.lua:149` |
| `5_2805` | SignetQueryReq | handled | signet | `app/game/type/FunctionType.lua:1454` |
| `5_2807` | MoneyCatQueryReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/MoneyCatUI.lua:29` |
| `5_2809` | MoneyCatReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/MoneyCatUI.lua:298` |
| `5_2811` | HeroBreakthroughReportQueryReq | handled | breakthrough | `app/game/view/ui/roleUI/RoleBreakInfoPanel.lua:29` |
| `5_2813` | HeroBreakthroughReq | handled | breakthrough | `app/game/view/ui/roleUI/roleLeft/RoleBreakthroughPanel.lua:809` |
| `5_2815` | HeroBreakthroughAutoReq | handled | breakthrough | `app/game/view/ui/roleUI/roleLeft/RoleBreakthroughPanel.lua:800` |
| `5_2817` | PresidentMassMailReq | handled | guild | `app/game/view/ui/sociaty/sociatyMain/SociatyMainEmailDetailedPanel.lua:64` |
| `5_2819` | QueryTurntableReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/type/FunctionType.lua:1636` |
| `5_2821` | TurntableGetBoxAwardReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/luckTurntable/LuckyBoxRewardPanel.lua:130` |
| `5_2823` | HeroGodhoodQueryReq | handled | godhood | `app/game/view/ui/godhead/GodheadUICtrl.lua:20` |
| `5_2825` | HeroGodhoodUpgradeReq | handled | godhood | `app/game/view/ui/godhead/GodheadInfoPanel.lua:466` |
| `5_2827` | DevilPalaceStartReq | handled | devilpalace | `app/game/type/FunctionType.lua:1648` |
| `5_2829` | DevilPalaceQueryLayerReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:93` |
| `5_2831` | DevilPalaceCleanReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:176` |
| `5_2833` | DevilPalaceBuyCleanReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:221` |
| `5_2835` | DevilPalaceQueryLadderReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:119` |
| `5_2837` | DevilPalaceBattleEndReq | handled | devilpalace | `app/game/view/scenes/battleScene/type/BattleFactoryDevilTry.lua:61` |
| `5_2839` | DevilPalaceBattleStartReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryLine.lua:165` |
| `5_2841` | HeroRuneDevelopQueryUpgradeReq | handled | runeseal | `app/game/view/ui/rune/SealPanel.lua:486` |
| `5_2843` | DevilPalaceGetBoxReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:195` |
| `5_2845` | DevilPalaceQueryFirstKillReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:571` |
| `5_2847` | DevilPalaceBuyCleanTimesReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryOtherPanel.lua:264` |
| `5_2849` | DevilPalaceResetReq | handled | devilpalace | `app/game/view/ui/devilTry/DevilTryCtrl.lua:242` |
| `5_2853` | QuerySybReq | zero-stub | unreachable: charity, opener commented out, 90230 blacklisted | `app/game/view/ui/DonateUI.lua:37` |
| `5_2855` | DonateSybReq | zero-stub | unreachable: charity, opener commented out, 90230 blacklisted | `app/game/view/ui/donate/DonateConfirmPanel.lua:107` |
| `5_2857` | QuerySybTaskReq | zero-stub | unreachable: charity, opener commented out, 90230 blacklisted | `app/game/view/ui/DonateUI.lua:162` |
| `5_2859` | GetSybTaskReq | zero-stub | unreachable: charity, opener commented out, 90230 blacklisted | `app/game/view/ui/DonateUI.lua:178` |
| `5_2861` | QueryPrayGodSoulReq | handled | godsoul | `app/game/type/FunctionType.lua:1346` |
| `5_2863` | PrayOnceReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroPrayPanel.lua:369` |
| `5_2865` | PrayMoreTimesReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCtrl.lua:409` |
| `5_2867` | PrayStopReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCtrl.lua:240` |
| `5_2869` | GodSoulCallUpReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCallPray.lua:280` |
| `5_2873` | DevourGodSoulReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulSwallowPanel.lua:416` |
| `5_2875` | GodSoulEquipReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCtrl.lua:352` |
| `5_2877` | GodSoulExpPoolUpgradeReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCtrl.lua:215` |
| `5_2879` | GodSoulUnloadReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCtrl.lua:351` |
| `5_2881` | PrayMoreTimesStopReq | handled | godsoul | `app/game/view/ui/heroSoul/HeroSoulCtrl.lua:268` |
| `5_2883` | UpgradeSoulReq | handled | upgradesoul | `app/game/view/ui/roleUI/RoleCostStonePanel.lua:313` |
| `5_2885` | QueryActivity2OpenReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/type/FunctionType.lua:1437` |
| `5_2887` | QueryStarSoulReq | handled | starsoul | `app/game/type/FunctionType.lua:1349` |
| `5_2889` | StarSoulUnlockReq | handled | starsoul | `app/game/view/ui/heroStar/HeroStarInfo.lua:252` |
| `5_2891` | StarSoulUpgradeReq | handled | starsoul | `app/game/view/ui/heroStar/HeroStarInfo.lua:265` |
| `5_2893` | StarSoulHeroResetReq | handled | starsoul | `app/game/view/ui/heroStar/HeroStarInfo.lua:407` |
| `5_2895` | QueryFlipCardsActivityReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/type/FunctionType.lua:1354` |
| `5_2897` | FlipCardsActivityReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/HeroFlopUI.lua:486` |
| `5_2899` | RefreshFlipCardsActivityReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/HeroFlopUI.lua:246` |
| `5_2901` | SharedStarUpReq | placeholder | activity: O-R-6: server-run activity, answers closed | `sdk/FaceBookEventCtr.lua:63` |
| `5_2903` | InviteFriendReq | zero-stub | unreachable: Facebook invite (SDK) | `sdk/FaceBookEventCtr.lua:34` |
| `5_2905` | BindingAccountReq | placeholder | activity: O-R-6: server-run activity, answers closed | `sdk/FaceBookEventCtr.lua:82` |
| `5_2907` | SharedLikeReq | placeholder | activity: O-R-6: server-run activity, answers closed | `sdk/FaceBookEventCtr.lua:142` |
| `5_2911` | AngelGloryUpgradeReq | handled | angelglory | `app/game/view/ui/angel/AngelShengHui.lua:472` |
| `5_2913` | AngelGloryInheritReq | handled | angelglory | `app/game/view/ui/angel/AngelShengHuiInheritancePanel.lua:151` |
| `5_2915` | GetVipGift2Req | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/RechargeUI.lua:222` |
| `5_2917` | GemstoneQueryReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneUICtrl.lua:46` |
| `5_2919` | GemstoneOpenReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneOprateTip.lua:533` |
| `5_2921` | GemstoneAddReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneOprateTip.lua:564` |
| `5_2923` | GemstoneDelReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneOprateTip.lua:547` |
| `5_2925` | GemstoneUpgradeReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneComposePanel.lua:155` |
| `5_2927` | GemstoneDrawPrizeReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneGainPanel.lua:219` |
| `5_2929` | GemstoneDecomposeReq | zero-stub | unreachable: gemstones, function 90300 at level 999 | `app/game/view/ui/gemstone/GemstoneResolvePanel.lua:192` |
| `5_2933` | ItemBuyReq | handled | bag | `app/game/view/ui/normalShop/ItemBuyPanel.lua:112` |
| `5_2935` | RealnameRegisterReq | zero-stub | unreachable: real-name check, 90310 blacklisted | `app/game/view/ui/AuthenticationUI.lua:249` |
| `5_2939` | PetNewReq | handled | pet | `app/game/view/ui/petGrowth/PetGrowthCtrl.lua:61` |
| `5_2941` | PetUpgradeReq | handled | pet | `app/game/view/ui/petGrowth/PetGrowthCtrl.lua:70` |
| `5_2943` | QueryBtCardRecordReq | handled | player | `app/game/view/RPGGame.lua:363` |
| `5_2945` | BtCardAwardReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/wonderfulactivity2/CardRewardRender.lua:81` |
| `5_2947` | QueryTurntableReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/type/FunctionType.lua:1639` |
| `5_2949` | TurntableGetBoxAwardReq | placeholder | activity: O-R-6: server-run activity, answers closed | `app/game/view/ui/luckTurntable2/LuckyBoxRewardPanel.lua:130` |
| `7_3001` | ArenaJoinReq | handled | arena | `app/game/type/FunctionType.lua:1036` |
| `7_3003` | ArenaGetEnemyReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:291` |
| `7_3005` | ArenaRankReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:47` |
| `7_3007` | ArenaQueryPlayerReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:56` |
| `7_3011` | ArenaFightReq | handled | arena | `app/game/view/ui/ArenaBattleLine.lua:59` |
| `7_3013` | ArenaQryFightReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:51` |
| `7_3015` | ArenaBuyFightReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:285` |
| `7_3017` | ArenaResetCdReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:288` |
| `7_3019` | ArenaScorePrizeReq | handled | arena | `app/game/view/ui/arena/ArenaCtr.lua:73` |
| `7_3025` | ArenaLadderReq | handled | arena | `app/game/view/ui/TopView.lua:77` |
| `7_3029` | TopArenaJoinReq | handled | toparena | `app/game/type/FunctionType.lua:1227` |
| `7_3031` | TopArenaRankReq | handled | toparena | `app/game/view/ui/HighArenaUI.lua:159` |
| `7_3033` | GetTopArenaAwardReq | handled | toparena | `app/game/view/ui/highArena/HighArenaReward.lua:215` |
| `7_3035` | TopArenaFightReq | handled | toparena | `app/game/view/ui/highArena/ClashPanel.lua:316` |
| `7_3037` | TopArenaResetCdReq | handled | toparena | `app/game/view/ui/HighArenaUI.lua:286` |
| `7_3039` | TopArenaGetEnemyReq | handled | toparena | `app/game/view/ui/HighArenaUI.lua:298` |
| `7_3041` | TopArenaBuyFightReq | handled | toparena | `app/game/view/ui/HighArenaUI.lua:303` |
| `7_3043` | TopArenaAdjustRoleReq | handled | toparena | `app/game/view/ui/highArena/DefencePanel.lua:183` |
| `7_3045` | QueryTopArenaAwardReq | handled | toparena | `app/game/view/ui/HighArenaUI.lua:165` |
| `7_3047` | QueryTopArenaLineupReq | handled | toparena | `app/game/view/ui/highArena/TopArenaRank.lua:53` |
| `7_3049` | TopArenaQryFightReq | handled | toparena | `app/game/view/ui/HighArenaUI.lua:162` |
| `8_2501` | QueryAngeltrialsDataReq | handled | angeltrial | `app/game/type/FunctionType.lua:1284` |
| `8_2503` | StartAngeltrialsReq | handled | angeltrial | `app/game/type/FunctionType.lua:495` |
| `8_2505` | TriggerAngeltrialsEventReq | handled | angeltrial | `app/game/view/ui/angelTry/AngelTryCtr.lua:335` |
| `8_2507` | QueryAngeltrialsBuffReq | handled | angeltrial | `app/game/view/ui/angelTry/AngelTryCtr.lua:316` |
| `8_2509` | AngeltrialsBuyBuffReq | handled | angeltrial | `app/game/view/ui/angelTry/AngelTryCtr.lua:372` |
| `8_2511` | AngeltrialsFightingReq | handled | angeltrial | `app/game/view/ui/AngelTryLine.lua:187` |
| `8_2513` | AngeltrialsEndFightReq | handled | angeltrial | `app/game/view/scenes/battleScene/type/BattleFactoryAngelTry.lua:183` |
| `8_2515` | AngeltrialsFightLiveReq | handled | angeltrial | `app/game/view/ui/angelTry/AngelTryCtr.lua:357` |
| `8_2517` | AngeltrialsRankReq | handled | angeltrial | `app/game/view/ui/angelTry/AngelTryCtr.lua:323` |
| `8_2521` | AngeltrialsEndBuyBuffReq | handled | angeltrial | `app/game/view/ui/angelTry/AngelTryCtr.lua:368` |
| `8_2523` | AngeltrialsBuyTreasureReq | handled | angeltrial | `app/game/view/ui/angelTry/angelTrainScene/AngelTrainOpenMuliPanel.lua:81` |
| `8_2525` | AngeltrialsEndBuyTreasureReq | handled | angeltrial | `app/game/view/ui/angelTry/angelTrainScene/AngelTrainSecretGemPanel.lua:56` |
| `8_2527` | AngeltrialsCrashLevelReq | handled | angeltrial | `app/game/view/ui/angelTry/angelTrainScene/AngelTrainFastBattleDialog.lua:122` |
| `9_3115` | - | silent | unreachable: no msgIDMap.lua entry, nothing leaves the client | `app/game/view/scenes/battleScene/type/BattleFactoryKFArena.lua:68` |
| `11_2001` | TalkSpeakReq | handled | chat | `app/game/view/ui/chatRoom/ChatRoom.lua:588` |
| `11_2005` | QueryTalkDataReq | handled | chat | `app/game/view/ui/chatRoom/ChatRoom.lua:1291` |
| `11_2009` | QueryHistoryTalkReq | handled | chat | `app/game/view/ui/mainUI/GameMainChatPanel.lua:87` |
| `11_2019` | TalkIgnoreLevelReq | handled | chat | `app/game/view/ui/chatRoom/SettingView.lua:127` |
| `134_2001` | BugReportReq | handled | clientlog | `app/GameGlobal.lua:201` |
| `148_2001` | GuildwarQueueReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:1798` |
| `148_2005` | GuildwarQueryMatchReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:848` |
| `148_2015` | GuildwarQueryIslandReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/robmine/RobMineLeftRender.lua:45` |
| `148_2017` | GuildwarQueryMineReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/robmine/RobMineSubCell.lua:411` |
| `148_2019` | GuildwarQueryUnitsReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:1534` |
| `148_2021` | GuildwarMineBattleReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/SociatyBattleResLine.lua:182` |
| `148_2023` | GuildwarMineBattleResultReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/battleScene/type/BattleFactoryGuildRes.lua:34` |
| `148_2025` | GuildwarCancelMineBattleReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/ConsortiaBattleScene.lua:891` |
| `148_2027` | GuildwarMineStationReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/SociatyBattleDefenceLine.lua:665` |
| `148_2029` | GuildwarCancelMineStationReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/ConsortiaBattleScene.lua:901` |
| `148_2031` | GuildwarQueryIslandOccupancyReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/ConsortiaBattleScene.lua:1032` |
| `148_2033` | GuildwarQueryOwnedMinesReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/RobMineUI.lua:23` |
| `148_2039` | GuildBossMinesRankReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:1513` |
| `148_2043` | GuildBossDamageRankReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/SociatyBattleBossInfoUI.lua:265` |
| `148_2045` | GuildBossComingInfoReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/DemonBoss/DemonBossListRow.lua:90` |
| `148_2047` | GuildBossPrizeReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/sociatyBattleBoss/SociatyBattleBossAwardItem.lua:93` |
| `148_2049` | GuildBossFightingReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/SociatyBattleBossLine.lua:212` |
| `148_2051` | GuildBossFightingResultReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/battleScene/type/BattleFactoryGuildBoss.lua:174` |
| `148_2053` | GuildwarQueryRandomEventReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/ConsortiaBattleScene.lua:827` |
| `148_2055` | GuildwarFinishTreasureEventReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/consortiaBattleScene/ConsortiaBattleGift.lua:32` |
| `148_2059` | GuildwarFinishRecoverEventReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/guildBattle/HeroBox/GuildAngelBoxItem.lua:145` |
| `148_2061` | GuildwarQueryUnitsActivityReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:1560` |
| `148_2063` | GuildwarMineLeaveReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/sociatyBattleMyIsland/SociatyBattleMyIslandItem.lua:202` |
| `148_2065` | GuildwarEventQueryUnitsReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:1545` |
| `148_2067` | GuildwarEventBattleReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/guildBattle/GuildBattleEventLine.lua:85` |
| `148_2069` | GuildwarEventBattleResultReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/battleScene/type/BattleFactoryGuildEvent.lua:31` |
| `148_2071` | GuildwarCancelEventBattleReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/guildBattle/GuildBattleEventLine.lua:93` |
| `148_2073` | GuildwarQueryDefendersReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/type/FunctionType.lua:1550` |
| `148_2075` | GuildwarDefenseRecordsReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/sociatyBattleMyIsland/SociatyBattleMyIslandPanel.lua:182` |
| `148_2077` | GuildwarDefenseDetailReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/FieldingRecordPanel.lua:99` |
| `148_2079` | GuildwarBuyActivityReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/SociatyBattleLine.lua:163` |
| `148_2081` | GuildwarRankReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/guildBattle/GuildBattleSituation.lua:61` |
| `148_2083` | GuildwarRankAwardsReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociaty/sociatyRanking/SociatyActCtr.lua:107` |
| `148_2085` | GuildwarDefenseAwardsReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/FieldingRecordPanel.lua:95` |
| `148_2087` | GuildwarOccupancyReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/ConsortiaBattleScene.lua:337` |
| `148_2089` | GuildwarGuildIslandReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/scenes/consortiaBattleScene/ConsortiaBattleCampsite.lua:155` |
| `148_2095` | GuildwarProtectMineReq | zero-stub | unreachable: old island war, no stock path (O-R-10, Wave 15) | `app/game/view/ui/sociatyBattle/sociatyBattleMyIsland/SociatyBattleMyIslandItem.lua:186` |
| `150_2001` | SpardaQueueReq | handled | spardaworld | `app/game/type/FunctionType.lua:1752` |
| `150_2005` | SpardaWorldReq | handled | spardaworld | `app/game/type/FunctionType.lua:919` |
| `150_2009` | SpardaMineLandReq | handled | spardamine | `app/game/view/ui/guildBattle/islandsUI/IslandsSelectedGatherBox.lua:119` |
| `150_2011` | SpardaGuildIslandReq | handled | spardaworld | `app/game/view/scenes/guildBattle/GuildBattleCampsite.lua:192` |
| `150_2013` | SpardaSetDefenseArmyReq | handled | spardadefence | `app/game/view/ui/guildBattle/GuildBattleDefenceLine.lua:517` |
| `150_2015` | SpardaQueryMineReq | handled | spardamine | `app/game/view/scenes/GuildBattleScene.lua:926` |
| `150_2017` | SpardaMineChallengeReq | handled | spardafight | `app/game/view/ui/guildBattle/GuildBattleResResult.lua:39` |
| `150_2019` | SpardaQueryUnitsReq | handled | spardadefence | `app/game/type/FunctionType.lua:1587` |
| `150_2021` | SpardaMineBattleReq | handled | spardafight | `app/game/view/ui/guildBattle/GuildBattleResLine.lua:191` |
| `150_2023` | SpardaMineBattleResultReq | handled | spardafight | `app/game/view/scenes/battleScene/type/BattleFactorySpardaRes.lua:35` |
| `150_2025` | SpardaGiveupMineBattleReq | handled | spardafight | `app/game/view/scenes/GuildBattleScene.lua:941` |
| `150_2027` | SpardaBuyRobTimesReq | handled | spardafight | `app/game/view/scenes/GuildBattleScene.lua:353` |
| `150_2029` | SpardaQueryOwnedMinesReq | handled | spardamine | `app/game/view/scenes/GuildBattleScene.lua:210` |
| `150_2031` | SpardaDefenseRecordsReq | handled | spardadefence | `app/game/view/ui/guildBattle/guildBattleMyIsland/GuildBattleMyIslandPanel.lua:212` |
| `150_2035` | SpardaLandReq | handled | spardaworld | `app/game/view/ui/guildBattle/IslandsUI.lua:143` |
| `150_2037` | SpardaQueryRandomEventReq | handled | spardaevent | `app/game/view/scenes/GuildBattleScene.lua:852` |
| `150_2039` | SpardaFinishTreasureEventReq | handled | spardaevent | `app/game/view/scenes/guildBattle/GuildBattleGift.lua:31` |
| `150_2043` | SpardaBossDamageRankReq | handled | spardaboss | `app/game/view/ui/guildBattle/GuildBattleBossInfoUI.lua:270` |
| `150_2045` | SpardaBossComingInfoReq | handled | spardaboss | `app/game/type/FunctionType.lua:1590` |
| `150_2047` | SpardaBossPrizeReq | handled | spardaboss | `app/game/view/ui/guildBattle/guildBattleBoss/GuildBattleBossAwardItem.lua:99` |
| `150_2049` | SpardaBossFightingReq | handled | spardaboss | `app/game/view/ui/guildBattle/GuildBattleBossLine.lua:220` |
| `150_2051` | SpardaBossFightingResultReq | handled | spardaboss | `app/game/view/scenes/battleScene/type/BattleFactorySpardaBoss.lua:173` |
| `150_2053` | SpardaPlayerRankReq | handled | spardarank | `app/game/view/ui/guildBattle/GuildBattleRankUI.lua:253` |
| `150_2055` | SpardaGuildRankReq | handled | spardarank | `app/game/view/ui/guildBattle/GuildBattleRankUI.lua:266` |
| `150_2057` | SpardaIslandMineListReq | handled | spardamine | `app/game/view/ui/guildBattle/islandsUI/IslandsBox.lua:138` |
| `150_2059` | SpardaRedPointReq | placeholder | activity: no Res; red-point slots 58/59 unreachable, sends nothing (activity.py) | `app/game/view/scenes/MainScene.lua:1425` |
| `150_2065` | QueryPkPlayerReq | zero-stub | unreachable: another district (Wave 13 plan :157) | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:68` |
| `150_2067` | SpardaCancelMineReq | handled | spardamine | `app/game/view/ui/guildBattle/GuildMiningItem.lua:170` |
| `150_2069` | SpardaQueryHeroRuneReq | zero-stub | unreachable: another district (Wave 13 plan :157) | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:412` |
| `150_2071` | SpardaArtifactMainForAnyPlayerReq | placeholder | otherplayer: any-player artifact view (roadmap section 3, unchanged) | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:239` |
| `150_2073` | SpardaBlessQueryPlayersReq | zero-stub | unreachable: another district (Wave 13 plan :157) | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:225` |
| `150_2075` | SpardaQuickMineReq | handled | spardamine | `app/game/view/ui/guildBattle/GuildMiningAllPanel.lua:263` |
| `150_2077` | SpardaSignetForAnyPlayerReq | zero-stub | unreachable: another district (Wave 13 plan :157) | `app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua:254` |
| `151_2001` | TounamentQueueReq | handled | tourpoint | `app/game/type/FunctionType.lua:1605` |
| `151_2003` | TounamentPointMainReq | handled | tourpoint | `app/game/view/ui/crossServerArena/CrossServerUI.lua:84` |
| `151_2005` | TounamentPointRefreshReq | handled | tourpoint | `app/game/view/ui/crossServerArena/CrossServerScorePanel.lua:182` |
| `151_2009` | TounamentPointTreasureReq | handled | tourpoint | `app/game/view/ui/crossServerArena/score/ScoreBoxDetailPanel.lua:92` |
| `151_2011` | TounamentBuyChallengeNumReq | handled | tourmaster | `app/game/view/ui/crossServerArena/CrossServerUI.lua:385` |
| `151_2013` | TounamentSkipChallengeReq | handled | tourpoint | `app/game/view/ui/crossServerArena/score/EnemyInfoPanel.lua:159` |
| `151_2015` | TounamentFightReq | handled | tourpoint | `app/game/view/ui/crossServerArena/CrossServerUI.lua:182` |
| `151_2017` | TounamentPlayerInfoReq | handled | tourmaster | `app/game/view/ui/crossServerArena/CrossServerLadderPanel.lua:166` |
| `151_2019` | TounamentFightReportReq | handled | tourboard | `app/game/view/ui/crossServerArena/CrossServerLadderPanel.lua:140` |
| `151_2021` | TounamentSetDefenseBattleReq | handled | tourmaster | `app/game/view/ui/crossServerArena/CrossServerDefendPanel.lua:181` |
| `151_2025` | TounamentQueryReportDetailReq | handled | tourboard | `app/game/view/ui/crossServerArena/CrossServerReportRenderM.lua:163` |
| `151_2029` | TounamentMasterMainReq | handled | tourmaster | `app/game/view/ui/crossServerArena/CrossServerUI.lua:88` |
| `151_2031` | TounamentPointRankReq | handled | tourboard | `app/game/view/ui/crossServerArena/CrossServerRankPanel.lua:297` |
| `151_2033` | TounamentMasterRankReq | handled | tourboard | `app/game/view/ui/crossServerArena/CrossServerLadderPanel.lua:119` |
| `151_2035` | TounamentMasterRefreshReq | handled | tourmaster | `app/game/view/ui/crossServerArena/CrossServerLadderPanel.lua:68` |
| `151_2037` | TounamentRpcPlayerInfoReq | handled | tourboard | `app/game/view/ui/AllShopUI.lua:614` |
| `151_2041` | TounamentQuerySeasonStateReq | handled | tourpoint | `app/game/view/RPGGame.lua:323` |
| `152_2001` | CrusadeSeasonStateReq | handled | crusadeworld | `app/game/type/FunctionType.lua:1613` |
| `152_2003` | CrusadeMainReq | handled | crusadeworld | `app/game/view/ui/GVGMapUI.lua:122` |
| `152_2005` | CrusadeQueryPointReq | handled | crusadeworld | `app/game/view/ui/crossServerGvG/armyCompareUI/GVGArmyCompareUI.lua:86` |
| `152_2007` | CrusadeQuerySchedulerReq | handled | crusadeworld | `app/game/view/ui/crossServerGvG/gvgTimetables/GVGTimetabelsPanel.lua:111` |
| `152_2009` | CrusadeQueryRankReq | handled | crusaderank | `app/game/view/ui/crossServerGvG/gvgRank/GVGRankTopView.lua:101` |
| `152_2011` | CrusadeDonateReq | handled | crusadetrain | `app/game/view/ui/crossServerGvG/train/CrossGVGDonatePanel.lua:121` |
| `152_2013` | CrusadeQueryAccountReq | handled | crusaderank | `app/game/view/ui/GVGMapUI.lua:896` |
| `152_2017` | CrusadeBuyFightTimesReq | handled | crusadefight | `app/game/view/ui/crossServerGvG/gvgArmyChoose/GVGArmyChooseCell.lua:217` |
| `152_2019` | CrusadeSetTeamReq | handled | crusadeteam | `app/game/view/ui/crossServerGvG/armyCompareUI/GVGLine.lua:294` |
| `152_2021` | CrusadeDispatchTeamReq | handled | crusadeteam | `app/game/view/ui/crossServerGvG/gvgArmy/GVGArmySendAlert.lua:104` |
| `152_2023` | CrusadeQueryTeamsReq | handled | crusadeteam | `app/game/view/ui/crossServerGvG/gvgArmyLineUp/CrossGVGLineUpPanel.lua:280` |
| `152_2025` | CrusadeQueryCrystalReq | handled | crusadeworld | `app/game/view/ui/crossServerGvG/train/CrossGVGBuildInfoPanel.lua:32` |
| `152_2027` | CrusadeQueryAngelReq | handled | crusadeworld | `app/game/view/ui/crossServerGvG/train/CrossGVGBuildInfoPanel.lua:36` |
| `152_2029` | CrusadeChallengeReq | handled | crusadefight | `app/game/view/ui/crossServerGvG/gvgArmyChoose/GVGArmyChooseCell.lua:306` |
| `152_2031` | CrusadeFightReq | handled | crusadefight | `app/game/view/ui/crossServerGvG/armyCompareUI/GVGArmyComparePanel.lua:213` |
| `152_2037` | CrusadeQueryTrainReq | handled | crusadetrain | `app/game/view/ui/GVGMapUI.lua:271` |
| `152_2045` | CrusadeTeamFullHpReq | handled | crusadefight | `app/game/view/ui/crossServerGvG/gvgArmyChoose/GVGArmyChooseCell.lua:253` |
| `153_2001` | MagicStateReq | handled | magicgroup | `app/game/view/RPGGame.lua:336` |
| `153_2003` | MagicEnterReq | handled | magicgroup | `app/game/type/FunctionType.lua:1633` |
| `153_2005` | MagicJoinReq | handled | magicgroup | `app/game/view/ui/crossServerPVP/CSPVPDefenceLine.lua:402` |
| `153_2011` | MagicGroupReq | handled | magicgroup | `app/game/view/ui/crossServerPVP/CrossServerPVPUICtrl.lua:457` |
| `153_2013` | MagicGroupReportReq | handled | magicgroup | `app/game/view/ui/crossServerPVP/CrossServerPVPUICtrl.lua:53` |
| `153_2015` | MagicEliminationReq | handled | magicko | `app/game/view/ui/crossServerPVP/CrossServerPVPUICtrl.lua:462` |
| `153_2017` | MagicChampionshipResultReq | handled | magicko | `app/game/view/ui/crossServerPVP/CrossServerPVPUICtrl.lua:467` |
| `153_2019` | MagicEliminationReportReq | handled | magicko | `app/game/view/ui/crossServerPVP/CrossServerPVPUICtrl.lua:62` |
| `153_2021` | MagicInspireReq | handled | magicmorale | `app/game/view/ui/crossServerPVP/CrossServerPVPUICtrl.lua:73` |
| `153_2023` | MagicRedPacketReq | handled | magicmorale | `app/game/view/ui/crossServerPVP/panelFalfMatch/render/CSPVPFalfMatchMember.lua:140` |
| `154_2001` | TzfeEnterReq | zero-stub | unreachable: 2048 mini-game, opener commented out, 90290 blacklisted | `app/game/view/ui/angelPeng/AngelPengUICtrl.lua:46` |
| `154_2003` | TzfeBuyReq | zero-stub | unreachable: 2048 mini-game, opener commented out, 90290 blacklisted | `app/game/view/ui/angelPeng/AngelPengUICtrl.lua:173` |
| `194_2001` | QuerySrvInfoReq | handled | login | `app/game/view/scenes/GameLoginScene.lua:1102` |
| `211_2251` | FightReporterReq | handled | fightreport | `app/game/view/scenes/battleScene/BattleAutoResult.lua:295` |
| `211_2253` | FightSyncReq | zero-stub | unreachable: needs reporterId, which no Lua sets | `app/game/view/scenes/battleScene/type/BattleFactoryArena.lua:145` |
| `211_2255` | FightTestReq | zero-stub | unreachable: debug battle tester (^testFight cheat) | `app/game/view/ui/BattleTestUI.lua:646` |
| `211_2257` | FightQueryTeamsReq | handled | fightreport | `app/game/view/ui/chatRoom/ChatRoom.lua:971` |
| `211_2261` | FightTestPveReq | zero-stub | unreachable: debug battle tester (^testFight cheat) | `app/game/view/ui/BattleTestUI.lua:254` |
| `211_2263` | FightReportersReq | handled | fightreport | `app/game/view/ui/des/DesFlagCell.lua:47` |

## Referenced, sender indirect

Quoted literals naming a Req with no direct sender; not counted as sent.

| id | name | first literal |
|---|---|---|
| `5_2605` | FriendAddReq | `app/game/view/ui/FriendsChatUI.lua:251` |
| `5_2617` | FriendCancelApplyReq | `app/game/view/ui/FriendsChatUI.lua:255` |
| `7_3009` | ArenaAdjustRoleReq | `app/game/view/ui/ArenaLine.lua:140` |
| `7_3023` | ArenaQuerySelfRankReq | `app/game/view/ui/tryTypeSelect/TryTypeHelpPanel.lua:45` |
| `8_2519` | AngeltrialsSelfRankReq | `app/game/view/ui/tryTypeSelect/TryTypeHelpPanel.lua:45` |
| `211_2259` | FightTestQueryTeamsReq | `app/game/view/ui/BattleTestUI.lua:413` |

## Registered but not sent

Handlers no static send names; `accounted by` shows the indirect pass or activity.CLOSED_IDS, `-` for neither.

| id | name | module | accounted by |
|---|---|---|---|
| `5_2605` | FriendAddReq | friends | indirect `app/game/view/ui/FriendsChatUI.lua:251` |
| `5_2617` | FriendCancelApplyReq | friends | indirect `app/game/view/ui/FriendsChatUI.lua:255` |
| `5_2909` | AngelGloryQueryReq | angelglory | - |
| `7_3009` | ArenaAdjustRoleReq | arena | indirect `app/game/view/ui/ArenaLine.lua:140` |
| `7_3023` | ArenaQuerySelfRankReq | arena | indirect `app/game/view/ui/tryTypeSelect/TryTypeHelpPanel.lua:45` |
| `8_2519` | AngeltrialsSelfRankReq | angeltrial | indirect `app/game/view/ui/tryTypeSelect/TryTypeHelpPanel.lua:45` |

## Runtime: sent without an answer key

Run folders: C:/tmp/loa-run14, C:/tmp/loa-run15, C:/tmp/loa-run16, C:/tmp/loa-run18, C:/tmp/loa-run19, C:/tmp/loa-run21, C:/tmp/loa-run22, C:/tmp/loa-run22a, C:/tmp/loa-run23, C:/tmp/loa-run23a, C:/tmp/loa-run24, C:/tmp/loa-run24a, C:/tmp/loa-run25, C:/tmp/loa-run25a, C:/tmp/loa-run26, C:/tmp/loa-run26a, C:/tmp/loa-run27, C:/tmp/loa-run27a, C:/tmp/loa-run28, C:/tmp/loa-run28a, C:/tmp/loa-run29, C:/tmp/loa-run29b, C:/tmp/loa-run30a, C:/tmp/loa-run31, C:/tmp/loa-run31a, C:/tmp/loa-run32, C:/tmp/loa-run32a

- `5_2039` SyncRedPointReq
- `134_2001` BugReportReq
- `150_2059` SpardaRedPointReq

## Name-based sends with no msgIDMap entry

Read from the code, not tested at runtime. The client also calls `sendMsg` with
12 message names that have no entry in its own `msgIDMap.lua`. The name cannot
be mapped to an id, so nothing leaves the client and the server never sees these
requests; they have no id and are not counted in "sent" above. Found by matching
every live (comment-stripped, the tool's `_strip_comments`) `sendMsg(` /
`requestServerInfo(` with a quoted first argument under `.stock/assets/scripts`
whose string is neither an `N_M` id nor a msgIDMap name. Paths are under
`.stock/assets/scripts/`; the count is the number of live call sites. Carried
over from 07-12 unchanged (not re-scanned; the stock Lua is the same, and the
client patches apply to build copies only).

| name | first sender | calls |
|---|---|---|
| `Usertrace(Req` | `app/game/manager/SystemCheckPointManager.lua:111` | 1 |
| `BattlefieldBuyFightReq` | `app/game/view/ui/kfArena/KFArenaBottomPanel.lua:244` | 1 |
| `BattlefieldFightBeginReq` | `app/game/view/ui/KFLine.lua:172` | 2 |
| `BattlefieldGetEnemyReq` | `app/game/view/ui/kfArena/KFArenaHeroInfoBox.lua:67` | 1 |
| `BattlefieldMedalPrizeReq` | `app/game/view/ui/kfArena/KFArenaXZPageCell.lua:96` | 1 |
| `BattlefieldQryFightReq` | `app/game/view/ui/kfArena/KFArenaTopPanel.lua:252` | 1 |
| `BattlefieldQueryReq` | `app/game/type/FunctionType.lua:1364` | 2 |
| `BattlefieldResetCdReq` | `app/game/view/ui/kfArena/KFArenaHeroInfoBox.lua:100` | 1 |
| `HeroCallbackReq` | `app/game/view/ui/kfArena/KFArenaRentHeroPanel.lua:673` | 1 |
| `HeroRentOutReq` | `app/game/view/ui/kfArena/KFArenaRentHeroPanel.lua:581` | 2 |
| `QueryHeroMarketReq` | `app/game/view/ui/kfArena/KFArenaTopPanel.lua:258` | 1 |
| `RefreshMercenariesReq` | `app/game/view/ui/kfArena/KFArenaHireHeroPanel.lua:176` | 1 |

- `Usertrace(Req` is a typo in the client itself (the stray `(` inside the
  string); the new-player checkpoint trace never leaves the client.
- The other eleven belong to the cross-server arena (`kfArena`, `KFLine`).
  msgIDMap has other `Battlefield*` names (the `149_*` team requests), but none
  of these eleven.

## 5_2909 AngelGloryQueryReq: registered, no sender

`5_2909` has a handler (`server/modules/angelglory.py`) but no sender in the
client: neither the id nor the name `AngelGloryQueryReq` appears in any live Lua
outside `msgIDMap.lua` (the `AngelGlory*` hits in `angel/AngelShengHui*.lua` are
comments quoting the proto). It is the only "registered but not sent" row above
that neither the indirect pass nor `activity.CLOSED_IDS` accounts for. The other
five are the indirect-sender ids. 373 registered and sent + 6 registered but
not sent = 379 handler keys (378 at 07-12 plus `134_2001`).

## 134_2001 BugReportReq: built in Wave 17

`134_2001` is the client's Lua error upload (`app/GameGlobal.lua:201`, the
"ERROR report server" path at `GameGlobal.lua:180-201`). Through Wave 16 it was
unregistered and `silent` (O-W16-2); owner decision O-W17-11 turned it on, and
Wave 17 B7 (85574c5, merged in c63f6b8) built it:

- **Patch 42** (`client/build_assets.py`): the stock code set
  `param.attachments = attachments or ""` for the proto's
  `repeated string attachments = 14`, so `protobuf.encode` raised
  ("bad argument #1 to 'ipairs' (table expected, got string)") and nothing left
  the client (run 22a, TODO 476-481). Patch 42 sends `attachments` as a table
  (`{}` when the caller gives none).
- **Function 40020 blacklisted** (`server/modules/activity.py`), which is what
  makes the client send the report at all (`game.lua:177-182`).
- **NEW handler `server/modules/clientlog.py`**: one line per report with the
  player id to a rotating file (`data/client-errors.log` by default,
  `[paths] client_log` in `settings.toml`; 1 MiB × 5), never to the database;
  at most 10 lines per player per minute, an identical description within 60 s
  counted rather than written, at most 200 lines per player per day; what is
  dropped is summarised in the server log (logger `loa.clientlog`).

Run 32a row (l) showed the frame reaching the server: with `attachments = {}`
the request encoded and the probe server logged
"PROBE 134_2001 player 1: 1410 bytes" (`C:/tmp/loa-run32a/server-l.err.log:33`;
client side `C:/tmp/loa-run32a/logcat-l-friends.txt:417`, `id_134_2001`). That
run used the probe's logger handler, not the merged `clientlog` handler.

`BugReportRes` has no id in msgIDMap, so the handler answers nothing and the
client waits for nothing. That is why `134_2001` is `handled` in the table yet
still listed in the tool's runtime list "sent without an answer key": the list
checks for an answer key, not for a handler.

## Runtime over runs 14-32a

Over runs 14-32a three ids were sent without an answer, and none of them is a
gap: `5_2039` SyncRedPointReq and `150_2059` SpardaRedPointReq have no Res in
msgIDMap, so there is no answer to send, and `134_2001` BugReportReq has no Res
either (see above). At runtime `134_2001` appears in
`C:/tmp/loa-run22a/logcat-r1-friends.txt` and `logcat-r2-trial.txt` (the stock
encode failure) and in `C:/tmp/loa-run32a/logcat-l-friends.txt` (row (l), sent).
Run 32a on its own: `C:/tmp/loa-run32a/unans-32a.txt` reads "48 ids sent;
without an answer key: ['134_2001', '150_2059', '5_2039']". Run 31 for
comparison: `C:/tmp/loa-run31/unans-31.txt` reads "41 ids sent; without an
answer key: ['150_2059', '5_2039']".
