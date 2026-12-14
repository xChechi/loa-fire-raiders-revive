# Dev loop — where a build gets tested

Bounded emulator check, Task 9 of plan *Plan A: boot to main city*, plus the Task 9b
follow-up that got a 32-bit-capable AVD. One install attempt and 90 seconds of logcat
per AVD. Neither emulator was debugged beyond reading its output.

## Verdict

**Outcome A — the APK runs on an emulator, so the dev loop is the AVD on this PC.**

Not the AVD the plan assumed. The pre-existing `Medium_Phone_API_36.1` cannot host the
APK at all; a newly created `LOA_API30` can, and the game boots on it.

| AVD | API | `abilist32` | install | result |
|---|---|---|---|---|
| `Medium_Phone_API_36.1` | 36 | *(empty)* | `INSTALL_FAILED_NO_MATCHING_ABIS` | unusable |
| **`LOA_API30`** | **30** | **`x86,armeabi-v7a,armeabi`** | **`Success`** | **game boots** |

## 1. `LOA_API30` — the working AVD (21-10-2026)

| | |
|---|---|
| AVD name | `LOA_API30` |
| System image | `system-images;android-30;google_apis;x86_64` (rev 16) |
| Device profile | `pixel_4` |
| Guest | `sdk_gphone_x86_64`, Android 11, SDK 30 |
| `ro.dalvik.vm.isa.arm` | `x86` |
| `ro.product.cpu.abilist` | `x86_64,x86,arm64-v8a,armeabi-v7a,armeabi` |
| `ro.product.cpu.abilist32` | `x86,armeabi-v7a,armeabi` |
| `ro.zygote` | `zygote64_32` |
| APK | `LOA-private-release.apk`, 340,862,699 bytes, signed, `bg.stefan.loa` / `.GameActivity` |
| Install | `Success`, 24 seconds |

### What happened on launch

The process started and was **still alive at +10 s, +60 s and +90 s** (pid 4766).
`GameActivity` is the resumed activity, state `S (sleeping)`, no ANR.

```
10-21 10:16:09.818 I ndk_translation: Initialized NDK translation (armv7l), version 0.2.2
10-21 10:16:11.117 D Cocos2dxActivity: model=sdk_gphone_x86_64
10-21 10:16:13.926 D cocos2d-x debug info: FTGlypFactory initing, read font ttf
10-21 10:16:13.932 D cocos2d-x debug info: FTGlypFactory init res/font/msyh.ttf
10-21 10:16:14.527 D cocos2d-x debug info: [0.9724] DEFAULT_OPID:  1
10-21 10:16:14.770 D cocos2d-x debug info: [1.2163] [INFO] # device.platform  = android
10-21 10:16:14.785 D cocos2d-x debug info: [1.2317] [INFO] # device.writablePath = /data/user/0/bg.stefan.loa/files/
10-21 10:16:14.828 D cocos2d-x debug info: [1.2748] [INFO] # CONFIG_SCREEN_WIDTH  = 2400.00
10-21 10:16:14.913 D cocos2d-x debug info: [1.3590] g_sdkManager: LuaSuperSDKManager  3  3
10-21 10:16:14.913 D luajc  : CCLuaJavaBridge::callJavaStaticMethod(lua_State *L)
10-21 10:16:14.914 I LOAStub: JavaSuperSDKManager.getPlatformConfigByName
10-21 10:16:14.914 D cocos2d-x debug info: [1.3611] opid >>  1
10-21 10:16:15.620 D cocos2d-x debug info: [2.0664] 开始初始化 sdk.....
10-21 10:16:15.620 D cocos2d-x debug info: [2.0665] 当前的sdk为 >>>   LuaSuperSDKManager
10-21 10:16:15.620 D cocos2d-x debug info: [2.0668] 开始 android   sdk init  .....
10-21 10:16:15.620 D luajc  : CCLuaJavaBridge::callJavaStaticMethod(lua_State *L)
10-21 10:16:15.620 I LOAStub: JavaSuperSDKManager.lua_setCallBack
10-21 10:16:15.621 D luajc  : CCLuaJavaBridge::callJavaStaticMethod(... "lua_setCallBack", args, "(I)V") SUCCESS
```

Everything the brief predicted on success is there: `DEFAULT_OPID: 1`,
`g_sdkManager: LuaSuperSDKManager`, the `LOAStub` lines from the generated stubs.
`libgame.so` loads and runs under `ndk_translation` **armv7l 0.2.2** — 32-bit ARM
translation works. Zero `UnsatisfiedLinkError`, zero `FATAL EXCEPTION`, zero
`AndroidRuntime`, zero `dlopen failed` in the whole 90 s.

### Where it stopped on 21-10-2026, and how that gate was closed

On the first run `lua_setCallBack ... SUCCESS` at **10:16:15.621** was the last line the
app ever logged. For the remaining 86 seconds it stayed alive, foregrounded and
completely silent; the screenshot at +60 s was a plain black 2280x1080 landscape frame.
It never reached the login scene and never opened a socket, so the server address was
not what stopped it. The Lua SDK-init chain registered its callback through the
generated `JavaSuperSDKManager` stub and then waited: on Android the real channel SDK's
Java side is what fires the init/version callbacks, and the generated stub answers the
registration without ever calling back.

**Task 9c closed that gate** (commits `997fdb3`, `094d2ca`, 21-10-2026) with two more
Lua patches in `client/build_assets.py`:

- call `g_sdkManager:checkVersion()` from `upgrade:init()`, right after the
  `comSdk_checkVersionCallback_event` listener is registered, so the boot leaves SDK
  init on its own;
- `lfs.mkdir(wrireUrl .. "/upgrade")` before `MyApp:updateDB()` copies the split `.db`
  files, which otherwise died on a missing directory.

With those in, the **login scene renders in about 4 seconds** (`denglu 成功` at
`[3.8545]`) and zero `LUA ERROR` appears in the capture. Tapping Start game connects to
**`10.0.2.2:8112`** — the emulator's alias for this PC — and sends `194_2001`
(`QuerySrvInfoReq`). `settings.toml` `[net] host` is `10.0.2.2` for emulator builds; a
phone build needs the LAN address put back.

## 2. `Medium_Phone_API_36.1` — why it is unusable

Kept for the record; do not retry this AVD.

| | |
|---|---|
| System image | `system-images/android-36.1/google_apis_playstore/x86_64` |
| Guest | `sdk_gphone64_x86_64`, Android 16, SDK 36 |
| `ro.dalvik.vm.isa.arm` | `x86` |
| `ro.product.cpu.abilist` | `x86_64,arm64-v8a` |
| `ro.product.cpu.abilist32` | *(empty)* |
| `ro.zygote` | `zygote64` |
| `/system/lib/arm` | does not exist |

```
$ adb install -r /c/Users/Stefan.Nasev/Downloads/LOA-private-release.apk
Failure [INSTALL_FAILED_NO_MATCHING_ABIS: Failed to extract native libraries, res=-113]

$ adb shell am start -n bg.stefan.loa/.GameActivity
Error: Activity class {bg.stefan.loa/bg.stefan.loa.GameActivity} does not exist.

10-21 10:02:30.203 I ActivityTaskManager: START u0 {cmp=bg.stefan.loa/.GameActivity}
    ... result code=-92          # START_CLASS_NOT_FOUND
```

`android-36.1` is a 64-bit-only image. `ro.dalvik.vm.isa.arm=x86` is set and
`libndk_translation` is present, but only in `/system/lib64` — it translates
`arm64-v8a`, not `armeabi-v7a`. The APK is `armeabi-v7a`-only, so no ABI matches. The
property alone is not the test; `abilist32` is.

## 3. Toolchain that actually built the APK

Reuse this pair; it is the first pair tried and the fallback was never needed.

| | |
|---|---|
| Gradle | 9.3.1 (`client/android/gradle/wrapper/gradle-wrapper.properties`) |
| Android Gradle Plugin | 9.0.0 (`client/android/build.gradle.kts`) |
| JDK | `C:\Program Files\Java\jdk-21.0.10` (since run 17; Android Studio's `jbr`, used up to run 16, is gone from this PC) |
| compileSdk / targetSdk / minSdk | 36 / 33 / 21 |

## 4. One-time AVD setup

Done on 21-10-2026; repeat only on a fresh machine or if `LOA_API30` is deleted.

**Command-line tools.** `Sdk/cmdline-tools` did not exist and Android Studio does not
install it. Get the current build number from Google's own package list instead of
guessing it:

```bash
SDK="/c/Users/Stefan.Nasev/AppData/Local/Android/Sdk"
curl -sS -o /c/tmp/repo2-3.xml https://dl.google.com/android/repository/repository2-3.xml
grep -oE "commandlinetools-win-[0-9]+_latest\.zip" /c/tmp/repo2-3.xml | sort -u | tail -1
# 21-10-2026: commandlinetools-win-16111833_latest.zip  (rev 23.0, 155 MB)

curl -sS -L -o /c/tmp/cmdline-tools.zip \
    https://dl.google.com/android/repository/commandlinetools-win-16111833_latest.zip
mkdir -p /c/tmp/cltools "$SDK/cmdline-tools"
unzip -q /c/tmp/cmdline-tools.zip -d /c/tmp/cltools
mv /c/tmp/cltools/cmdline-tools "$SDK/cmdline-tools/latest"   # inner folder becomes "latest"

export JAVA_HOME="C:/Program Files/Android/Android Studio/jbr"
"$SDK/cmdline-tools/latest/bin/sdkmanager.bat" --version      # -> 1.0.16625370 (Android CLI)
```

**System image.** `sdkmanager --licenses` is now a no-op ("the --licenses option is no
longer needed"); nothing gates on it.

```bash
export JAVA_HOME="C:/Program Files/Android/Android Studio/jbr"
SDK="/c/Users/Stefan.Nasev/AppData/Local/Android/Sdk"
"$SDK/cmdline-tools/latest/bin/sdkmanager.bat" \
    --sdk_root="C:\\Users\\Stefan.Nasev\\AppData\\Local\\Android\\Sdk" \
    --install "system-images/android-30/google_apis/x86_64"
```

**The slash-vs-semicolon split — the two tools disagree, and one of them lies.**

| tool | package form | what the other form does |
|---|---|---|
| `sdkmanager.bat` (Android CLI shim) | **slashes**: `system-images/android-30/google_apis/x86_64` | the semicolon form prints `Package system-images not found.` / `android-30 not found` / `google_apis not found` / `x86_64 not found` **and still exits rc=0** |
| `avdmanager.bat` | **semicolons**: `system-images;android-30;google_apis;x86_64` | the slash form is not a package id it knows |

So a script that installs an SDK package must use slashes **and must not trust the exit
code** — grep the output for the downloaded zip instead.

**Create the AVD** (semicolon form here):

```bash
export JAVA_HOME="C:/Program Files/Android/Android Studio/jbr"
SDK="/c/Users/Stefan.Nasev/AppData/Local/Android/Sdk"
"$SDK/cmdline-tools/latest/bin/avdmanager.bat" create avd \
    -n LOA_API30 -k "system-images;android-30;google_apis;x86_64" -d pixel_4 --force
"$SDK/emulator/emulator.exe" -list-avds        # -> LOA_API30
```

**Launch it:**

```bash
"$SDK/emulator/emulator.exe" -avd LOA_API30 -no-snapshot-load
```

On Windows run that detached, or it dies with the shell that started it — and note that
a `run_in_background` shell is killed at end of turn, which kills the emulator with it:

```bash
powershell.exe -NoProfile -Command "Start-Process \
  -FilePath 'C:\Users\Stefan.Nasev\AppData\Local\Android\Sdk\emulator\emulator.exe' \
  -ArgumentList '-avd','LOA_API30','-no-snapshot-load' \
  -RedirectStandardOutput 'C:\tmp\loa-emu30-out.txt' \
  -RedirectStandardError 'C:\tmp\loa-emu30-err.txt'"
```

`emulator.exe` then exits and `qemu-system-x86_64.exe` carries the AVD on its own.
Cold boot takes about 20 s; wait for it properly:

```bash
"$SDK/platform-tools/adb.exe" wait-for-device
until [ "$("$SDK/platform-tools/adb.exe" shell getprop sys.boot_completed | tr -d '\r\n')" = "1" ]; do sleep 5; done
```

## 5. The loop

Iterate on `LOA_API30`, on this PC. Nothing needs Stefan or the phone for a routine check.

1. Rebuild and reinstall with the commands in section 6. `adb install -r` takes about
   25 seconds for the 340 MB APK.
2. Run the server on this host and let the client reach it at **`10.0.2.2:8112`**, the
   AVD's built-in alias for the host loopback — that is what `settings.toml` holds and
   it needs no `adb reverse`. Changing the address means editing `settings.toml` and
   re-running `py -3.14 -m client.build_assets`, because it is baked into the assets.
3. Device logcat is available. Clear, launch, capture, then filter on the app's pid plus
   the engine tags:

   ```bash
   SDK="/c/Users/Stefan.Nasev/AppData/Local/Android/Sdk"; A="$SDK/platform-tools/adb.exe"
   "$A" logcat -c
   "$A" shell am start -n bg.stefan.loa/.GameActivity
   sleep 90
   "$A" logcat -d > /c/tmp/loa-logcat.txt
   PID=$("$A" shell pidof bg.stefan.loa | tr -d '\r\n')
   grep -E "(^[0-9-]+ [0-9:.]+ +$PID )|FindClass|UnsatisfiedLink|dlopen|cocos2d|LuaJIT|LOAStub|luajc|FATAL|AndroidRuntime|ndk_translation" \
       /c/tmp/loa-logcat.txt
   ```

   `LUA ERROR` is the one to grep for first after a Lua patch; a clean boot has none.
4. **The phone stays the acceptance gate.** The AVD is an x86 host running ARM
   translation on Android 11; it proves the build boots and lets changes be iterated
   cheaply, it does not prove the build works on Stefan's device. Nothing ships on a
   green AVD alone.

Standing caveat kept from the API 36 round: `adb` over USB to the **phone** has never
been set up or tested. Do not assume a device logcat when the loop moves to the phone;
the server's own logging is the diagnostic channel there.

## 6. Rebuild, reinstall, relaunch — the exact commands

```bash
cd "/c/Users/Stefan.Nasev/Downloads/Claude Cowork/Claude Code/Projects/loa-private-server"
py -3.14 -m localise.images                         # English images into data/en (after images.toml changes)
py -3.14 -m client.build_assets                       # only after settings.toml changes (~1 min)
export JAVA_HOME="C:/Program Files/Java/jdk-21.0.10"   # Android Studio's jbr is gone (run 17)
cd client/android && ./gradlew.bat --no-daemon :app:assembleRelease
cp app/build/outputs/apk/release/app-release.apk /c/Users/Stefan.Nasev/Downloads/LOA-private-release.apk

SDK="/c/Users/Stefan.Nasev/AppData/Local/Android/Sdk"
"$SDK/platform-tools/adb.exe" install -r /c/Users/Stefan.Nasev/Downloads/LOA-private-release.apk
"$SDK/platform-tools/adb.exe" shell am start -n bg.stefan.loa/.GameActivity
```

If the AVD is not already up, boot it with the detached `Start-Process` line in
section 4.

A change to the `PATCHES` list of `client/build_assets.py` — patch 11, the support hero
of the newbie fights, added 26-10-2026 — is a change to the Lua that ships inside the
APK, so it needs both lines above: `py -3.14 -m client.build_assets` and the gradle
rebuild, not only a server restart.

## 7. Milestone 2 acceptance runs (Plan B1), 23-10-2026 to 26-10-2026

Six runs, kept in order. **Run 1 below is history — read "Run 2 and 3" for the current state of
the branch.** The `5_2328` blocker run 1 found was fixed in `c3e6923` and runs 2 and 3 were made
against the fix.

### Run 1, 23-10-2026 — HISTORY (before the `5_2327` handler existed)

Run on `LOA_API30`, cold boot (`-no-snapshot-load`), the APK installed on 21-10-2026 (nothing
under `client/` changed in Plan B1, so no rebuild). Fresh world: `data/player.db` moved aside to
`data/player.db.plan-a-2026-10-21` and a new one created by the run. Server
`py -3.14 -m server`, log `data/server.log`, banner `listening on 0.0.0.0:8112`.

**Outcome as it stood on 23-10-2026 before `c3e6923`: the first half of the milestone passed, the
campaign half was blocked by one missing handler.** The tutorial ran, both summons paid out, guide
progress persisted and a relaunch showed the main city with the guide resumed instead of replayed.
The first campaign fight never started: the client asks `5_2327 QuerySelfTeamReq` after
`LevelIntoRes` and the zero stub of the day answered an empty `5_2328`, which killed
`LineTeam:initByServerTeamBase` in Lua. **That blocker is closed** — see "The 5_2328 blocker"
below and then "Run 2 and 3".

#### The six screenshots

Saved in `C:/tmp/loa-b1/` and in the SDD workspace.

| File | What it proves |
|---|---|
| `b1-01-guide-summon.png` | Tavern UI, guide hand on the single-draw button of banner 1200000. Gold 1,280,000 / diamond 18,888 / energy 60/60 from `QueryMyselfRes`, i.e. the starting kit of Task 6 reached the client. |
| `b1-02-guide-battle.png` | The client-side guide battle mid-fight, guide hand on a skill card, before the result screen. Confirms plan finding 2: the guide battle asks the server for nothing. |
| `b1-03-city-after-tutorial.png` | Main city after `am force-stop` + relaunch. No intro movie, no guide battle; the guide **resumed** with its pointer on 探险. Name `stefan`, VIP 0, gold 1,260,000, diamond 16,888, energy 0/60, both heroes in the hall. This is the milestone's "never replays". |
| `b1-04-campaign-chapter1.png` | Chapter-1 map, opened with **zero** server traffic (plan finding 5). Only stage 1 飞鹰岗哨 is on the map: stage 2 is **not** unlocked, because `last_level` is still 0 (no `LevelOutReq` ever happened). `b1-04a-...-guide-pointer.png` is the same map with the guide hand on stage 1. |
| `b1-05-bag-with-drops.png` | Bag: 圣骑腿甲 x1 (20240, the banner-1200000 draw), 小经验药水 x3 (1100), 符文晶石(小) x2 (1200). Exactly the three `items` rows. **No stage drop**, for the same reason. |
| `b1-06-chapter-chest.png` | Chapter-1 chest 第一章-妖精之乡, stars **0/9**, claim greyed out. The preview is award 600100 read live: 600 diamond, 灵魂石 x6, 60,000 gold, 小经验药水 x12 — the values Task 15 pinned. |

Supporting frames in the same folder: `shot-07-stage1-noenergy.png` (stage panel, 消耗体力 x6 and
可能掉落 x2 — the client's own copy of the energy cost and the visible drop),
`shot-08-challenge-noenergy.png` (the client refuses the fight locally at 0 energy with its own
购买体力 dialog; no `5_2201` leaves the device), `shot-11-after-server-restart.png`.

#### The five assertions (run 1; rows 3 and 4 are superseded by run 2)

| # | Assertion | Outcome | Evidence |
|---|---|---|---|
| 1 | Intro + guide battle play once, `grep -c "saved for player"` at least 1 | **PASS** | 5 saves: guide_id 10037, 10041, 10061, 10081, 10150 (`data/server.log`, 15:58:04 to 15:59:11). |
| 2 | force-stop, relaunch: main city, no intro, no guide battle | **PASS** | `b1-03-city-after-tutorial.png`; server log `login ok, player id 1` with no `created character`. The decisive half of the milestone. |
| 3 | Energy drops by 6 on entering stage 1-1, no relog | **SUPERSEDED — run 2 PASSES.** Then: PASS for one entry, FAIL in aggregate | Each `5_2201` cost exactly 6 and the client saw it live: `energy->changed :>> 54`, then 48, 42, 36. But the client re-sent `5_2201` ten times (the 5_2328 blocker below), so 60 energy went in ten 6-point steps with no fight. **Run 2: one `5_2201` per attempt, no retry storm, 0 energy for a refused entry.** |
| 4 | Stage 2 战斧要塞1 unlocked, stars on 1-1 match the fight | **SUPERSEDED — still not reached in run 2, for a different reason.** Then: FAIL (no fight ran) | No fight ran, so no `5_2203`; `levels` and `chapters` were empty, `last_level` 0, and the map showed stage 1 alone (`b1-04`). **Run 2: the fight runs and `5_2203` arrives, but every fight was lost, so the unlock was never earned.** |
| 5 | Server restart keeps stars, energy, bag, unlocks | **PASS** | DB diffed before and after the restart: identical except `energy` 0 → 1, which is the 360-second regen cycle, not a loss. `shot-11-after-server-restart.png` shows the same city, same balances, guide at the same point. |

#### The 5_2328 blocker — FIXED in `c3e6923`, kept for the Lua trace

**Not current.** `server/modules/team.py` has answered `5_2327` since `c3e6923` and runs 2 and 3
saw zero `LUA ERROR`. What follows is the diagnosis as run 1 recorded it.

`LevelIntoRes` arrives fine. The client then sends `5_2327 QuerySelfTeamReq`
(`FunctionType.lua:1133`) and waits for `5_2328 QuerySelfTeamRes`, which the server does not
handle, so the zero-stub policy answers an empty body:

```
15:59:11 INFO loa.level stage 10000 entered by player 1, 6 energy spent, ...
15:59:12 INFO loa.net   no handler for 5_2327 QuerySelfTeamReq, answering a zero stub
```

```
15:59:11.894 [MMMsgDispatcher:onNetMessage] key=5_2328, msg=table: 0xb0139510, len=0
15:59:11.895 LUA ERROR: [string ".../model/LineTeam.lua"]:34: attempt to index local 'team' (a nil value)
15:59:11.895     [string ".../model/LineTeam.lua"]:34: in function 'initByServerTeamBase'
```

`FunctionType.lua:763-770` branches on `msg.status ~= 0`; status is not a field of
`QuerySelfTeamRes` at all and the native layer supplies 0 from the header (the Plan A finding
again), so the client takes the **success** branch, calls `FightData:initSelfTeam(msg)` with
`msg.team_base` nil and dies at `LineTeam.lua:34`. `openFight` is never reached, the player is
dropped back on the lineup screen, and the retry costs another 6 energy. Four such Lua errors are
in the kept logcat; ten `5_2201` lines are in the server log.

`QuerySelfTeamRes` is `team_base` (`ClientFightTeamBase`: id, source, level, fightAbility, name,
avatar, origin, district, avatar_type, repeated `units` of `ClientFightUnit`), `if_sync`, `refer`,
repeated `urandom`, repeated `buffs`. `FightData:initSelfTeam` also reads `serverSelfTeam.urandom`
and wants 64 values there, so the campaign fight needs its random stream from `5_2328`, not only
from `LevelIntoRes`. That handler is the single thing standing between this build and the campaign
half of milestone 2.

#### Ids the server did not answer in run 1

Verbatim from `grep -E "no handler for|answering a zero stub|sending nothing|Traceback"`, sorted
and de-duplicated. Zero tracebacks, zero `FATAL EXCEPTION`, zero `AndroidRuntime` crashes.

```
no handler for 11_2005 QueryTalkDataReq, answering a zero stub
no handler for 11_2009 QueryHistoryTalkReq, answering a zero stub
no handler for 5_2039 SyncRedPointReq and no paired Res exists, sending nothing
no handler for 5_2145 QueryBuyEnergyReq, answering a zero stub
no handler for 5_2327 QuerySelfTeamReq, answering a zero stub
no handler for 5_2623 LevelReporterQueryReq, answering a zero stub
```

Lua errors seen in the whole run, both harmless apart from the first:

- `LineTeam.lua:34` x4 — the blocker above.
- `ChatRoom...:1163` x1 — the known Plan A chat stub, chat is out of scope.

#### Open questions, as run 1 left them (C, D and E all moved on in run 2)

| | Question | Answer from this run |
|---|---|---|
| **A** | `ClientNotification.flags` byte order | **Settled: little-endian, `notify.FLAGS_BYTE_ORDER = "little"` is correct.** The client logged `energy->changed :>>.................. > 54` after the first stage entry — the exact field and value the brief predicted. The two gacha draws also logged `gold->changed > 1260000` and `diamond->changed > 16888`, so multi-field masks land on the right names too. No patch. |
| **B** | `drop_group.frequency` | **Unchanged, no evidence against ignoring it.** The stage panel's 可能掉落 preview (item 10000 x2) matched the visible roll every time. No payout ran, so "drops too little" could not be judged. |
| **C** | `stage_info.once` and the second entry into a cleared stage | **NOT REACHED.** Nothing was ever cleared, so stage 10010 could not be re-entered. The flag-1 branch was not exercised from the server either: at 0 energy the client refuses locally with its own 购买体力 dialog and never sends `5_2201` (`shot-08-challenge-noenergy.png`). Still open for the re-run after 5_2328. |
| **D** | `ClientHero.spells` | **NOT REACHED.** No campaign battle started, so no hero fired an ultimate from `ClientHero`. The guide battle that did run is entirely client-side with hard-coded units and proves nothing about this. |
| **E** | How far the guide can run | **SUPERSEDED: run 2 reaches and persists 10160, twice.** As run 1 left it: **it stopped at 10150, one step short of the 10160 the plan calls "tutorial completed"** — and for the blocker's reason, not the guide's: 10160 is registered on the battle-result return button, and there is no battle result. Plan Risk 1 (the equip pointer wedging the screen after 10160) **did not happen**: the pointer never got that far, and when the guide ran out of reachable steps it self-terminated and left the city fully usable. |
### Run 2 and 3 (Task 17b, 23-10-2026): after the 5_2327 handler

Same AVD `LOA_API30`, same installed APK, HEAD `c3e6923` (Task 18's `server/modules/team.py`).
No code was changed by these runs. Run-1 energy was below the 6 a stage costs, so `data/player.db`
was **moved** aside to `data/player.db.b1-run1` and a fresh world created; a second fresh world
(`data/player.db.b1-run2`) was started to retry the fight, and a third is the DB in place today.
Server banner `23-10-2026 17:01:24 INFO loa.net listening on 0.0.0.0:8112`.

**Outcome: the blocker is gone. The campaign fight runs end to end with zero Lua errors, one
`5_2201` per attempt, a real `5_2203`/`5_2204` round trip and a result screen. What is still not
proven is a WON stage: three fights across two characters all ended `win = 0`, so the star, the
drop payout, `last_level` and the stage-2 unlock were never exercised. The tutorial half of
milestone 2 is MET; the campaign half is unproven.**

| Assertion | Result | Evidence |
|---|---|---|
| The campaign fight starts at all | **PASS** | `17:06:23 loa.team 5_2327 fight_type 2 for player 1: team of 2 unit(s) [(2, 100000), (5, 108000)]`, then the battlefield renders. **Zero `LUA ERROR` in the whole run** — `LineTeam.lua:34` is gone. |
| Energy decreases by 6 per entry | **PASS** | One `5_2201` per attempt, not ten: 60 → 54, then 54 → 48. A **refused** entry costs nothing (54 → 54, 56 → 56 across two locked refusals), so the unlock is checked before the energy is spent. |
| `levels` has (10000, star > 0) | **FAIL (star 0)** | `levels = (10000, star 0, count 1)`: the loss path. The fight was genuinely lost (`win = 0`). |
| `last_level` = 10000 | **FAIL (still 0)** | Correct for a loss — `last_level` only advances on a win. |
| `items` grew | **FAIL (unchanged)** | `award = {}` in `LevelOutRes`; a loss pays nothing. |
| Stage-2 unlock shows in the campaign UI | **NOT REACHED** | Stage 2 is drawn and its panel opens, but entering is refused: `WARNING loa.level 5_2201 stage 10010 is locked (328193)`, right while `last_level` is 0. |
| Stage 2 fought, then re-entered (`once`) | **NOT REACHED** | Nothing was cleared. The **locked** arm of `flag = 1` was exercised instead and behaved as predicted: `incCurLevel`, `closeAllUI`, campaign UI reopened, no wedge. |
| Force-stop + relaunch after the fight shows the city | **PASS** | Main city, no intro, no guide battle, `login ok, player id 1` with no `created character`. |
| Server restart keeps the state | **PASS** | DB diffed before/after: identical except energy 56 → 57, the 360 s regen. |
| Guide reaches and persists 10160 | **PASS (new vs run 1)** | `16:44:38 INFO loa.guide guide_id 10160 saved for player 1`, and again on the second character at 17:07. The plan's definition of "tutorial completed", reached because the result screen now exists. |

**Why the fight was lost, three times** — not a server fault, and the root cause is worth keeping:

- The tutorial's first gold and diamond single draws are **scripted** by `variables.FIRST_GOLD_GACHA`
  (188000, one row: hero 104000) and `variables.FIRST_DIAMOND_GACHA` (189000, one row: hero 210000).
  The original tutorial team is therefore **100000 + 104000 + 210000** (500 HP / 29 atk), where our
  random rolls gave two heroes (300 / 22) or one (100 / 15). `bc59fec` implements the scripted draws.
- **Ultimates are manual taps only** (`BattleHeroItem:onTouchHeroSkill`; the auto path is commented
  out at `BattleHeroItem.lua:403-406` and auto defaults on only from player level 3). The ultimate
  ids the server sends are right, but `spell:1000000` / `spell:1080000` never fired: rage never
  filled in fights that lasted 5 to 17 seconds.
- **There is no battle timeout** (`timeoutStopBattle` has no callers), and the client fights with our
  `unit` block **verbatim** (`BattleUnit:initByPropertyUnit:4145-4171`, no recompute). Attempt 1 was
  left idle for 2 min 28 s between waves while screenshots were taken; attempt 2 had one level-1
  hero. Both are run-technique, not server, problems.

**New finding — the guide deadlocks after a lost first fight** (reproduced on two independent
characters, not patched). Guide 10160 saves on the result-screen return button, then the guide
advances into the equip chain 10180 → 10190 → 10210 → 10280. Its full-screen touch mask allows only
its own target, which on the chapter map is **stage 2** — refused as locked, and a refusal does not
advance the guide (10280 saved twice with no progress). Stage 1-1 cannot be tapped, nor 抽卡 in the
city after a relaunch. The equip step cannot complete either: the slot wants item **10000**, which
drops only from stage 1-1 (`拥有 0 件`). Circular. It gates, it does not freeze — every panel still
renders. **Winning 1-1 removes it.**

**Ids the server still does not answer** (runs 2 and 3, verbatim; `5_2327` is gone from this list,
`5_2013` is new and caused no visible problem). Zero `Traceback`, zero `LUA ERROR`, zero
`FATAL EXCEPTION` across both runs:

```
no handler for 11_2005 QueryTalkDataReq, answering a zero stub
no handler for 11_2009 QueryHistoryTalkReq, answering a zero stub
no handler for 5_2013 SyncEnergyReq, answering a zero stub
no handler for 5_2039 SyncRedPointReq and no paired Res exists, sending nothing
no handler for 5_2145 QueryBuyEnergyReq, answering a zero stub
no handler for 5_2623 LevelReporterQueryReq, answering a zero stub
```

Screenshots `r2-*` and `r3-*` and the kept logs (`C:/tmp/loa-b1/server-r2-run1.log`, `server-r3.log`,
`logcat-r2.txt`, `logcat-r2b.txt`, `logcat-r3.txt`, `db-r2-before-restart.json`,
`db-r2-after-restart.json`) are listed in full in the Task 17b report in the SDD workspace.

### Runs 4 and 5 (Tasks 17c and 17d, 26-10-2026): after the scripted draws

Both on fresh worlds (`data/player.db.b1-run3`, `.b1-run4a`, `.b1-run4b` kept beside the live DB).
Run 4 drove the fight by hand, run 5 with a script tapping the three hero cards every 0.4 s at two
candidate positions for the whole fight and a screenshot every 4 s.

| Fact | Outcome | Evidence |
|---|---|---|
| Scripted first draws | **PASS**, on three characters | `first gold single draw ... drop id 188000` / `... 189000` in the server log; hero hall 100000 + 104000 + 210000, lineup 战力 3000 |
| Relaunch and server restart keep the world | **PASS** | run 4: DB identical except the 360 s energy regen |
| Guide mask during the fight | **none** | logcat: `新手引导 > scene 清除成功` at the stage entry, every guide check during the fight `引导接不上`; the toasts on the defeat screen come from step 10160's mask on the Continue button |
| Hero ultimates | **fire**: 7 casts in run 5 (`spell:1000000` x2, `spell:1040000` x2, `spell:2100000` x3) | logcat-run5.txt; a card glows exactly when its rage is full |
| Stage 1-1 | **LOST** in every attempt (runs 4 and 5: 89 s, 71 s, 89 s) | `LevelOutRes win = 0`; first `战斗人物退出` 14 s in |
| Our hero `unit` block | equals the client's own computation, field by field | `BattleUnit:initByPropertyUnit` is the same path for heroes and npcs; every value = `npc_info` |

The stock server's answer to this fight is `variables.NEW_FIGHT_HELP_HERO` = 1103009 冰雪女皇
(level 6, 2,098 HP, 222 power, memo: the supporting hero of the newbie fights, stages 1-2). No
client code references it and the campaign factory creates only the local lineup's units, so
the route is a client patch plus a server rule — see `docs/TODO.md`, "Next". Logs and screenshots:
`C:/tmp/loa-b1/logcat-run4*.txt`, `logcat-run5.txt`, `r4-*`, `r4b-*`, `r5-*`, and the Task 17c/17d
reports in the SDD workspace. Ids still unanswered: unchanged (5_2013, 5_2039, 5_2145, 5_2623,
11_2005, 11_2009).

### Run 6 (Task 17e, 26-10-2026): with the support hero — the campaign half is MET

Same AVD `LOA_API30`, warm. HEAD `df4db75` (the Task 19 support-hero rule plus patch 11); no code
was changed by the run. **Step 0 is new here: patch 11 lives inside the APK's assets**, so
`py -3.14 -m client.build_assets` ran first (eleven `patched` lines, the last one
`BattleFactoryBase.lua`) and then `./gradlew.bat --no-daemon :app:assembleRelease`,
**BUILD SUCCESSFUL in 3 m 26 s**. The APK is 340,864,368 bytes — 1,669 bytes more than run 5's
installed build — and `adb install -r` upgraded it **in place**: `firstInstallTime` stays
21-10-2026, `lastUpdateTime` 26-10-2026 12:44, nothing uninstalled, no app data lost. Fresh world:
`data/player.db` **moved** aside to `data/player.db.b1-run5`. Server banner
`26-10-2026 12:45:13 INFO loa.net listening on 0.0.0.0:8112`.

**Outcome: stage 1-1 won with 3 stars in 40 s, stage 1-2 won with 3 stars in 48 s. The campaign
half of milestone 2 is MET, so milestone 2 is MET on both halves.** The support hero is the whole
difference, not the taps: run 5 lost the same stage with seven hero ultimates; run 6 won it with
**two casts of the npc's own `spell:3110001`** plus one knight cast — and stage 1-1 was played with
mis-measured card coordinates, so most of its taps missed.

| # | Assertion | Result | Evidence |
|---|---|---|---|
| 1 | Three heroes after the two guided summons | **PASS** | `12:49:37 first gold single draw ... banner 1200000 ... [(30, 104000, 1)]` and `12:51:12 ... banner 2400000 ... [(30, 210000, 1)]`; lineup 战力 **3000** (`r6-lineup.png`) |
| 2 | The support hero is in the `5_2327` team for stage 10000 | **PASS** | `12:53:48 loa.team stage 10000 is a newbie fight, support hero 1103009 joins at position 1`, then `team of 4 unit(s) [(2, 100000), (4, 210000), (6, 104000), (1, 1103009)]` |
| 3 | Patch 11 ran on the device | **PASS** | logcat `12:53:47.865 ... support unit from server at place` (once, in `getAttackers`, 1.1 s before `LevelIntoRes` reaches the client); the built asset greps 1 for `initByServerFightHero(serverInfo,false)` |
| 4 | A fourth unit is drawn and fights | **PASS (partial)** | `r6-fight-4.png`: four attacker sprites, the ice queen 1103009 among them; `r6-fight-5.png`: four HP/rage bar pairs but only **three portrait cards** — the support NPC has bars and no card. Cosmetic: it fights and casts |
| 5 | Stage 1-1 won with stars | **PASS** | `12:54:28 stage 10000 finished by player 1 with 3 star(s), won=True`, `r6-result.png` |
| 6 | Energy per entry | **PASS** | 6 per entry on both stages |
| 7 | Payout: gold / xp / items / `levels` / `last_level` | **PASS** | +516 gold and 粗布头巾 10000 x2 from stage 1; +516 gold, soul stone 500000 x10 and three gear items from stage 2; every hero +21 xp → **level 2**; `levels` both rows at **star 3**; `last_level` **10010** |
| 8 | Stage 2 unlocked | **PASS** | `b1-04-campaign-chapter1.png`: 飞鹰岗哨 ★★★ and the 战斧要塞 node live on the map |
| 9 | Item 10000 in the bag | **PASS in the DB** | `items` row `(3, 1, 10000, 2)`; the 包裹 button itself is swallowed by guide 10290 (`b1-05-bag-blocked-by-guide.png`), the same mask run 2 hit |
| 10 | Guide past 10160 | **PASS** | 10150 → 10160 → … → **10290**. The run-2/4/5 deadlock at 10160 is gone |
| 11 | Stage 1-2, the support hero joins there too | **PASS** | `13:02:20 stage 10010 is a newbie fight, support hero 1103009 joins at position 1`, `13:03:08 ... 3 star(s), won=True` (48 s), `r6-s2-8.png` |
| 12 | Chapter chest | **NOT REACHED** | Energy was 61/62, so it was affordable; guide 10290 (女神) masks the chapter map and a tap on the 战斧要塞 node did nothing (`r6-45-stage3-panel.png`). `chapters` empty, no energy bought |
| 13 | Relaunch persistence | **PASS** | No intro, no guide battle, main city with the guide resumed at 10290; level 2, 62/62 energy (`b1-03-city-after-tutorial.png`, `r6-44-city-after-relaunch.png`) |
| 14 | Server-restart persistence | **PASS** | `13:52:48 login ok, player id 1` with **no** `created character` (`r6-after-server-restart.png`) |

Rows 1 to 5 are the chain runs 2 to 5 never completed, and they are the reason the campaign half
now counts as met: the team reaches the client, the patch builds the unit, the unit fights, the
stage is won. Row 4 is the one honest partial, row 12 the one thing not reached.

Greps, verbatim: `grep -cE "Traceback|ERROR"` on the server logs → **0**; logcat (43,768 lines)
`LUA ERROR` **0**, `FATAL` **0**, `FATAL EXCEPTION` **0** (`AndroidRuntime` 1,618, all boot noise).
The unanswered ids are identical to runs 2 to 5: 5_2013, 5_2039, 5_2145, 5_2623, 11_2005, 11_2009.

Two things to know before the next fight. The card row **re-centres when the fourth unit joins** —
the measured centres are `667 901 / 901 901 / 1134 901 / 1368 901`, not run 5's three-card row — and
the device's logcat ring buffer dropped the `cocos2d-x debug info` lines of the stage-1-2 fight
before it was captured, so that stage's evidence is the server log plus screenshots, not a cast
list. The guide's equip chain now stops on `需求英雄等级:2` with the heroes still level 1 at that
moment (they reach level 2 from the stage-1-1 result), and the guide no longer wedges there: it
moves on to 10290 by itself.

Open questions after run 6:

| | Question | State |
|---|---|---|
| **C** | `stage_info.once` and the second entry into a cleared stage | **Still open.** Stage 10010 carries `once = 1` and was cleared at star 3, but it was never re-entered (`levels` count 1), so the flag-1 branch is still unexercised from a *cleared* stage. |
| **D** | `ClientHero.spells` | **Answered by run 5:** hero ultimates fire from the server's `spells` list. Run 6 adds the same for a type-3 unit — the server sent `spells` [3110001, 10000000] and `spell:3110001` fired twice. |

Logs and frames kept: `C:/tmp/loa-server-b1-run6.err.log`, `...run6b.err.log` (post-restart),
`C:/tmp/loa-b1/logcat-run6.txt` (the complete stage-1-1 capture), `fight-window6.txt`,
`logcat-run6-full.txt`, `tapper6.sh`, `shooter6.sh`, and the `r6-*` screenshots, listed in full in
the Task 17e report in the SDD workspace.

### Run 7 (Plan B2 ACC-1, 24-11-2026): tutorial path through the angel summon

Same AVD `LOA_API30`, warm, the English APK installed 24-11-2026 11:39 (versionName 1.0.0.5);
no client change in Plan B2, so no rebuild. Branch `plan-b2-wave1`, server HEAD `dcd8a44` (T1-T8
plus the zero-stock fix). Fresh world: `data/player.db` **moved** to `data/player.db.pre-b2-acc1`.
Server banner `24-11-2026 12:31:09 INFO loa.net listening on 0.0.0.0:8112`. Fights were driven
with run 6's `tapper6.sh` (card row `667/901/1134/1368 x 901` plus wave point `1938 530`).

**Outcome: the guide now runs from the first summon through 10160 → 10210 (equip) → 10290 →
10293 (angel summon) → 10297 → angel fielded (10352) → 10310-10313 (Equip All with crafting) →
10380 (quality-up) → 10390, with no wedge. Assertions 1-4, 6 and 7 pass. The chapter chest
(assertion 5) was not reached: the client counts only `once = 0` stages, so it needs the boss
stage 10022, which was lost twice without the support hero.**

| # | Assertion | Result | Evidence |
|---|---|---|---|
| 1 | Hero list shows Lv.2 without a relaunch | **PASS** | After stage 1-1 (won 3 stars in 48 s, `12:37:28`), the hero list shows all three at **2**, Rose Knight's slot 1 marked Equippable (`02-hero-list-lv2-equippable-no-relaunch.jpg`, `03-...`, `05-...`). Run 6's `需求英雄等级:2` stop is gone. |
| 2 | Guide 10180→10210 equips 10000 on Rose Knight slot 1 | **PASS** | `12:38:45 guide_id 10210 saved`, `12:38:45 loa.hero hero 100000 of player 1 equips 10000 in slot 0`; DB copy `heroes(100000).item0 = 10000`, bag 10000 2 → 1 (`04-hood-10000-equipped-slot1.jpg`). |
| 3 | 10290→10293: summon 500000 opens `AngelSummonAlert`; `angels` row; stones 10 → 0 | **PASS** | `12:41:33 guide_id 10293 saved`, `12:41:33 loa.angel angel 500000 summoned by player 1 for 10x 500000`; DB copy `angels = (500000, level 1, exp 0, star 1)`, the 500000 `items` row gone (10 → 0, deleted by `dcd8a44`) (`06-angel-summon-alert.jpg`, `07-...`, `08-angels-collected-1-of-30.jpg`). |
| 4 | Guide 10294→10297→10340→10352 (angel in line-up)→10370 | **PASS** | The angel panel opens and closes (`09-...`), the guide moves to the next stage (`10-...`), the line-up's Angel tab fields Idol Angel (`11-angel-fielded-in-lineup.jpg`). Only some of these steps save server-side, so the evidence is the screens. |
| 5 | Stage 10012 3-starred; chapter-1 chest pays (`star_req0` 9, 5_2209) | **10012 PASS, chest NOT REACHED** | `12:44:24 stage 10012 finished ... 3 star(s), won=True` (`12-...`). The chest showed **6/9** after 10012 and still 6/9 after 10020 (3 stars, `12:47:09`): `LevelManager:getAllGotStar` sums only stages with `once == 0`, i.e. 10000, 10012 and **10022** (10010 and 10020 are `once = 1`). Boss 10022 was lost twice (`12:52:29`, `12:56:09`, 0 stars). `chapters` stays empty; no 5_2209 was sent (`13-...`, `21-...`, `22-...`, `23-...`). |
| 6 | Threads 10310-10313, 10380, 10440-10451 | **10310-10313 PASS, 10380 PASS, 10440-10451 not triggered** | `12:48:21 guide_id 10310`, `12:48:47 10312`, `12:49:00 10313`, `12:49:00 loa.hero hero 100000 ... equips all: slots [1, 2, 3, 4, 5], 1600 gold` — the client's own preview said the same five items, two crafts, **1600 gold** (`16-...`); DB: six slots `10000, 11010, 11120, 11040, 11020, 11170`, gold 1,262,066 → 1,260,466. Then `12:49:13 guide_id 10380`, `raised to quality 20`; the success panel **appeared** (it needs the Res plus exactly one hero notify), green name, "skill awakening" Holy Sword of Light, slots cleared to the quality-20 set (`18-...`, `19-...`, `20-...`); `12:49:56 guide_id 10390`. |
| 7 | Relaunch keeps gear and angel; server restart logs `login ok` with no `created character` | **PASS** | force-stop + relaunch: `12:58:37 login ok`, Idol Angel stands in the city, Mage's pendant 10030 and Ranger's hood stay in their slots, Rose Knight green (`24-...`, `25-...`). Server killed and restarted (`13:07:07` banner): `13:08:04 login ok, player id 1`, no `created character` (`26-...`). DB before/after the restart: `heroes`, `angels`, `items`, `levels`, `chapters` identical; `players` differs only in `energy` 48 → 49 and `energy_at` (the 360 s regen). |
| 8 | `grep -cE "Traceback\|ERROR"` server = 0; logcat `LUA ERROR` = 0 | **server PASS (0); logcat FAIL (3)** | Server, both logs: **0**. Logcat (5 captures, 159,134 lines): `FATAL` 0, `FATAL EXCEPTION` 0, `LUA ERROR` **3**: 2 x the known `ChatRoom:1163` from `11_2006` on main-city login (Plan B2 task B1 fixes it), and 1 x `RoleEquipGetEquipPanel.lua:44 attempt to index field 'itemVo'` during the guided equip at 12:38:43. That listener reads `self.itemVo.entry` on every `INFO_CHANGE_NTF_ITEM` while the guide's panel has no `itemVo`; any server that pushes the bag decrement on equip trips it, so it is a stock-client quirk, not patched (no Lua change in this plan). |
| 9 | Unanswered ids vs run 6 | **unchanged** | `11_2005`, `11_2009`, `5_2013`, `5_2039`, `5_2145`, `5_2623` — identical to runs 2 to 6. |

Findings for the next tasks:

- **Equip All on a shared material.** Jungle Ranger's quality-10 slot 0 wants 10000 and slot 1
  crafts 10120 from 10000 + 10030. With one 10000 in the bag the client's preview offered both
  (it checks each slot against the whole bag), the server equipped the hood and skipped the craft
  (`12:54:23 ... equips all: slots [0], 0 gold`) because it validates the plan against one simulated
  bag. No gold was charged for the skipped craft. Faithful to the bag; noted in case Stefan sees it.
- **The angel in the fight.** `5_2327` still logs `WARNING loa.team ... asks for angel 500000 in the
  angel slot; angels are not in Plan B1, the fight runs without it` (4 times). Plan settled point 7
  says the client builds the angel unit itself; the result screens show the angel with EXP +21/+22.
  The warning text is stale; `team.py` was not touched in this run.
- **Power.** Hero power stays 3000 / 1000 with gear and quality (O1) and the angel shows Power 0 (O2),
  as the plan's defaults say.

Logs and DB copies (not in the repo): `C:/tmp/loa-acc1/server.log`, `server-restart.log`,
`logcat-part1..5.txt`, `db-after-12.db`, `db-after-summon.db`, `db-pre-equipall.db`,
`db-post-equipall.db`, `db-before-restart.db`, `db-after-restart.db`. Frames:
`docs/screens/en-2026-11-24-acc1/01-...` to `27-...` (JPEG q85).

### Run 8 (Plan B2 ACC-2, 24-11-2026): Wave 1 dailies

Same AVD `LOA_API30`, warm, same English APK (versionName 1.0.0.5); server-only changes since run 7,
so no rebuild. Branch `plan-b2-wave1`, server HEAD `cc2c778` (Phase B, W1, E1, and prize categories
51/52). The ACC-1 world continues: `data/player.db` was **copied** to `data/player.db.pre-b2-acc2`
(and `C:/tmp/loa-acc2/db-start.db`). Server banner `24-11-2026 14:48:20 INFO loa.net listening on
0.0.0.0:8112`. Rows 5 and 7 and the login-gift days 3 and 5 ran on **throwaway copies** in
`C:/tmp/loa-acc2/` served by `C:/tmp/loa-acc2/throwaway_server.py <db>`. That wrapper replaces
`Settings.db_path` after `settings.toml` is loaded, so `data/player.db` was never swapped. Its SHA-1
was `837c9693...` before and after the three throwaway runs.

**Outcome: sign-in, the 7-day gift (day 1 on the real world; days 3 and 5 on a copy), the VIP-0
purchase refusals, the 6-minute energy timer, mail, the shop and both persistence checks pass. Boss
stage 10022 was lost twice, so achievement kind 2 / guide 10400 was not reached; sweep is locked
until level 8.**

| # | Assertion | Result | Evidence |
|---|---|---|---|
| 1 | Sign-in opens, day N pays, `checkins` row written | **PASS** | `14:50:20 loa.checkin player 1 signed in day 24, position 1: (20, 30000154, 1)`; the panel turns from "Not Checked In" to "Checked In Today", 累计签到礼包 0/5 → 1/5, reward Top-Up Item 30. DB: `checkins = (1, 202611, 8388608 = bit 23, 0, 0, total_times 1, 0)`, item 30000154 x1 (`02-...`, `03-...`). |
| 2 | 7-day gift day 1 pays; `login_award` bit 9 set | **PASS** | Login logs `player 1 login day 1 of the 7-day gift (2026-11-24)`; `14:51:01 claimed 7-day gift day 1: [(9, 0, 1000), (1, 0, 40000), (20, 100000, 10), (20, 100, 3)]`; HUD gold 1,260,466 → 1,300,466, diamonds 16,888 → 17,888. DB `login_award = 257` (bit 0 claimable + bit 8, the 9th bit, claimed) (`04-...`, `05-...`). |
| 3 | Buy energy / buy gold at VIP 0 refused | **PASS (client-side)** | Both "+" buttons open the client's own "Daily use limit reached (Used Today 0/0)" box with "Raise your VIP level". The client refuses **before** sending anything: no 5_2141/5_2147 reached the server. This is the English client's dialog, not a floated 购买次数不足, so O8 closes as "the client never asks at VIP 0" (`06-...`, `07-...`). |
| 4 | Energy tooltip matches 360 s; 5_2013 gone from the unanswered list | **PASS** | At 53/64 the long-press tooltip reads "Next Stamina in: 00:05:41 / Full Stamina in: 01:05:41 / Stamina Recovery Time: 6 min" (`12-...`). DB `energy_at` 1795525118 is consistent with that countdown. `5_2013` appears 0 times in the "no handler" lines of all five server logs. |
| 5 | Mail on a throwaway copy: one `QA-DELETE-ME` mail, claim, `items`, delete | **PASS** | `throwaway-mail.db`: inserted mail entry 99999, sender/subject/body `QA-DELETE-ME`, attachment `(20, 100, 1)`. The mailbox lists it (Unread 1); opening it shows the template subject "Item Limit Warning" and the body `The item "QA-DELETE-ME" in your Bag ...`; Claim → Rewards: Divination Crystal. DB: item 100 3 → 4, mail `checked 1, claimed 1`; the row was then deleted (0 mails left). The copy was not used again (`16-...` to `18-...`). |
| 6 | Chapter 1 (10022) completes achievement kind 2; guide 10400→10420 | **NOT REACHED** | Two attempts with the three level-3 heroes: `14:54:36 stage 10022 finished ... 0 star(s), won=False` and `14:57:49 ... won=False` (`10-...`, `11-...`). Each cost 6 energy (64 → 52). No balance or DB change was made to force a win. |
| 7 | Shop on a throwaway copy with level 12: store 1 lists 8 slots, one purchase | **PASS** | `throwaway-shop.db`, `players.level = 12`. General Shop lists the soul-stone slots at 280 diamonds; the `stores` row holds **8** slots (`100480, 100450, 100290, 100310, 100230, 100490, 100240, 100250`). `15:14:24 loa.shop player 1 bought merchandise 100480 (store 1 slot 0) for 280 in 9`; diamonds 17,888 → 17,608, slot 0 `buy: 1` and stamped sold, item 304000 x1 (`20-...` to `22-...`). |
| 8 | Sweep (unlock 8) | **NOT REACHED** | Player level 3; the stage panel says "Alliance Level Reached 8 Lv. or VIP reaches 7 Unlock Sweep", and the map shows "Sweep Ticket (0)" (`09-...`). |
| 9 | Relaunch and server-restart persistence | **PASS** | Force-stop + relaunch: `15:00:16 login ok`, same balances, the 7-day panel starts at day 2 ("Claim Tomorrow"), sign-in says "Checked In Today" (`13-...` to `15-...`). Server killed and restarted (`15:01:52` banner): `15:02:43 login ok, player id 1`, no `created character` (`server-restart.log`). DB before/after the restart: **every table identical**. |
| 10 | Both greps = 0; main-city `LUA ERROR` = 0 | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in all five server logs. Logcat (7 captures, 132,954 lines): `LUA ERROR` **0**, `FATAL` **0**. The run-7 `ChatRoom:1163` (`11_2006`) error is gone. |

**Login gift days 3 and 5.** Days 3 and 5 need real calendar days on the real world, so they were
not reachable there. On `throwaway-gift.db` (`login_days = 5`, `login_award = 287`), days 2-5 show
"Claimable" (`23-...`). Results:
- Day 3: `15:16:31 claimed 7-day gift day 3: [(9, 0, 3000), (1, 0, 2000000), (20, 100000, 40),
  (52, 0, 1000)]`, rewards panel "Trial Coins 1000" (`24-...`).
- Day 5: `15:17:02 ... day 5: [..., (20, 202000, 40), (51, 0, 1000)]`, "Arena Coins 1000" (`25-...`).

DB `arena_point = 1000`, `angel_money = 1000`. The client applied both notifies; logcat shows
`angel_money->changed ... > 1000` at 15:16:30 and `arena_point->changed ... > 1000` at 15:17:00.

**Unanswered ids** (all server logs): `5_2039` (every login), `5_2623`, and **new** `5_2149
SellAllGoldStockReq`. Runs 2-7 also listed `11_2005`, `11_2009`, `5_2013` and `5_2145`; none of
them appears now.

Findings for the next tasks:

- **5_2149 sell-all.** Opening the shop pops the client's "The merchant begs you to sell him these
  treasures" box (Cloth x2, 1000 gold). Clearance sends `5_2149`, which gets a zero stub, so nothing
  is sold (item 1050 stays 2, gold unchanged) and the box comes back after every purchase (`19-...`,
  `22-...`).
- **The guide burst after a defeat.** Three seconds after each lost 10022 the client sends 5_2041
  for 10160, 10159, 10290, 10330, 10380, 10500, 10540 and 10580. The server saves the ones that
  have a row, so `guide_id` went 10390 → **10380**. The next relaunch re-saved 10390 (`15:00:43`),
  so the world ended at 10390. The server could refuse a lower guide id; that is a decision for
  Stefan, not a run-8 change.
- **Untranslated / layout.** 累计签到礼包 (sign-in), 已领取 (mail claimed stamp) and 已售 (shop
  sold stamp) are still Chinese. The mailbox row overlaps its texts ("ThemItem Limit Warning",
  "Rema7niDays") and prints the date as `2026-11-24` (client-side layout).

Real-world changes from the normal play rows (start → end): gold 1,260,466 → 1,300,466, diamonds
16,888 → 17,888, energy 49 → 53, `login_award` 0 → 257, `login_days` 0 → 1, `last_login_day`
`2026-11-24`, the two new coin columns 0. Items 30000154 x1, 100000 x10 and 100 x3 were added. One
`checkins` row and 9 `events` rows (achievement progress) were added. The `levels` rows got today's
deadline, and 10022 has count 2. `heroes`, `angels`, `chapters`, `mails` and `stores` are
unchanged; `guide_id` is 10390.

Logs and DB copies (not in the repo): `C:/tmp/loa-acc2/server.log`, `server-restart.log`,
`server-throwaway-{mail,shop,gift}.log`, `logcat-part1..4.txt`,
`logcat-part5-throwaway-mail.txt`, `logcat-part6-throwaway-shop.txt`,
`logcat-part7-throwaway-gift.txt`, `db-start.db`, `db-after-signin.db`, `db-after-loginaward.db`,
`db-after-try1.db`, `db-energy.db`, `db-before-restart.db`, `db-after-restart.db`,
`real-before-throwaway.db`, `throwaway-{mail,shop,gift}.db`. Frames:
`docs/screens/en-2026-11-24-acc2/01-...` to `25-...` (JPEG q85).

### Run 9 (boss 10022 diagnosis, 25-11-2026): why the chapter-1 boss is lost, and what the original does

Same AVD `LOA_API30`, warm, same English APK (versionName 1.0.0.5), no rebuild (no Lua change).
Branch `plan-b2-wave1`, server HEAD `fd1a303` for the diagnosis, `de0d03a` after the one fix.
The ACC-2 world continues: `data/player.db` was **copied** to `data/player.db.pre-boss-diag`
(SHA-1 `837c9693...`, identical before the run). Server banner
`25-11-2026 08:59:22 INFO loa.net listening on 0.0.0.0:8112`, `09:00:40 login ok, player id 1`.
Fights were driven with `C:/tmp/loa-boss/tapper9.sh` over the measured three-card row
`787 895 / 1018 895 / 1250 895`, the angel card `163 895` and the wave point `1938 530`.

**Outcome: 10022 lost twice more (`09:06:29` and `09:11:38`, 0 stars, 12 energy). The loss is
not a server bug. Every stat the server sends is what the client fights with, level growth,
gear and quality all reach the fight, and by the engine's own damage formula three level-3
one-star heroes are about five times too weak for the wave-3 dragon (1,189 HP, 37 attack).
The original expects a new player to grow before this stage; the levers it offers are
Train (hero XP potions), Skill Upgrade, the free daily diamond draw that is scripted to pay a
3-star hero right after the guide, and the 7-day gift hero, and the first three of those do
nothing on our server. One real bug was found on the way and fixed: a prize hero was born at
star 1, level 1 instead of `hero_info.star` / `init_level` (`de0d03a`).**

**1. Do gear, quality and level reach the battle stats? Yes.** The client applies the server's
`unit` block verbatim: `BattleUnit:initByPropertyUnit(unit)` copies the 24 stats one for one
(BattleUnit.lua:4145-4171), and the campaign factory refreshes the local hero from the 5_2327
answer (`BattleFactoryBase:initUnitData` → `ClientHero:refreshFightData(serverInfo)` →
`unit:refresh(data.unit)`, BattleFactoryBase.lua:215-231, ClientHero.lua:232-246). The hero's
Attributes tab shows the same numbers (`04-rose-knight-attributes-match-server-unit.jpg`):

| Rose Knight 100000, q20, L3 (ACC-2 row) | server `unit` | Attributes tab |
|---|---|---|
| max_hp / power / defence / magic_defence | 211 / 31.69 / 15.13 / 14.60 | HP 211 / P.ATK 32 / P.DEF 15 / M.DEF 15 |
| agility / hit / dodge / crit / tenacity / block | 13.28 / 0.66 / 7.84 / 1.10 / 4.36 / 3.74 | 13 / 1 / 7 / 1 / 4 / 3 |

Variants (`server.modules.hero.build_client_hero` on a read-only copy of the ACC-2 DB):

| hero / variant | proto | max_hp | power | defence | spells |
|---|---|---|---|---|---|
| 100000 L1 q10 no gear | 100000 | 100 | 15.0 | 5.0 | [1000000] |
| 100000 L3 q10 no gear | 100000 | 181 | 25.7 | 12.1 | [1000000] |
| 100000 L3 q10 + the six q10 items | 100000 | 466 | 60.7 | 26.1 | [1000000] |
| **100000 L3 q20 no gear (now)** | 100010 | 211 | 31.7 | 15.1 | [1000000, 1001000] |
| 100000 L6 q20 no gear | 100010 | 334 | 47.7 | 25.8 | [1000000, 1001000] |
| 104000 L1 / **L3 + 10030 (now)** | 104000 | 200 / 358 | 7.0 / 22.0 | 2.0 / 7.5 | [1040000] |
| 210000 L1 / **L3 + 10000 (now)** | 210000 | 200 / 269 | 7.0 / 24.6 | 0.0 / 7.3 | [2100000] |

Level growth is additive, `npc_info + (level-1) x hero_growth(hero, star)`, and that matches the
real server's own dump in ClientHero.lua:249-288 (hero 300000, L80, star 5, q43): our formula
gives `hit_base` 85.16 against the dump's 86.24 (the rest is level-80 gear/runes the dump
includes). Nothing is missing, unscaled or double-counted. `Power 1000` is cosmetic: `ability`
is stored (`setValue(BattleDefine.ability)`) and never read by the damage path, which uses
`power`/`magic` against `defence`/`magic_defence` (`BattleUnit:EA/ED`, BattleEngine.lua:486-523).
Note that quality-up **lowered** the knight's working stats for now: q10 with the six q10 items
is 466 HP / 60.7 power, q20 with empty slots is 211 / 31.7 (the q20 set is 20010/20020/10120/
10150/10040/10000, none owned).

**2. The enemy.** `stage_info` 10022 死亡矿洞 (idx 5, `once` 0, `catalog` 3, three groups, energy 6):

| wave | group | units (npc_info: HP / atk / def, skills) |
|---|---|---|
| 1 | 100220 | 骷髅射手 1002007: 152 / 34 / 6, strike 107000 + 1070000 (3 hits) |
| 2 | 100221 | 4 x 骷髅怪 1002001: 37 / 16 / 24; 骷髅王 1002008: 198 / 31 / 7, 3010000 |
| 3 | 100222 | **魔龙 1002009: 1,189 / 37 / 10**, strike 900000 = 2 hits on **all** (target 1999, code 999 = 全体), 龙息 10070000 = 4 hits x (0.75 x dmg + 1.6) on all |

Total 1,687 HP over three waves; stage 10020, won with 3 stars the day before, is 564 HP over
two waves with a 153 / 27 / 7 boss. Enemies come from the client's own tables
(`BattleFactoryLevel:getDefendersByCurIndex` → `npc_group_info` → `npc_info`,
BattleFactoryLevel.lua:195-233); the server never touches them.

**3. The formula and the matchup.** `damage = atk x ATT_PARA(1) - def x DEF_PARA(1)`, floor
`0.1 x atk`, then `x spell_damage_add_scale + spell_damage_add_value` of the strike or the
ultimate (BattleEngine.lua:486-559, variables ATT_PARA/DEF_PARA = 1). Against the dragon our
three normal attacks are 21.7 + 12.0 + 14.6 = **48 per round, 25 rounds** to kill it; the dragon's
two strike hits per round are 44 / 59 / 59 on the knight / mage / ranger, so each dies in **4.5
to 6 rounds** before the breath (another 72-96 each per cast). Observed: waves 1 and 2 cleared
at full HP (`08-`, `09-`), the dragon entered at 02:23 of the wave timer, the Rose Knight was
dead and the other two at ~15 % at 02:06 (`10-fight1-wave3-24s-rose-knight-dead.jpg`), Defeat
at ~02:00. Fight 2 the same (`13-`, `14-`). Two corrections to the "known facts": the stage **has
a 2:30 timer per wave** on the HUD (`07-fight1-wave1-timer-0229.jpg`), and the **angel's rage bar
never moved** from its 50 % start in either fight (initial_energy 250 of 500;
`Battle:onafterround` is meant to add ANGEL_ANGER_ADD_PERROUND 250 per round, Battle.lua:1771-1782),
so her 40-point no-defence judgment and 40-point group heal were never available. That path is
the stock client's and runs the same against the original server; noted, not chased.

**4. What the original does for a new player here.** The Defeat screen itself says it
(`12-defeat-tips-train-aura-skill-upgrade.jpg`): "You can boost your power by: Train, Aura
Upgrade, Skill Upgrade". The stock config behind that, and our state:

| lever | stock evidence | our server |
|---|---|---|
| Skill levels | `spell_level_up`: skill0 may be level 2 at hero level 3, 3 at 5, 4 at 7; the client sends `5_2103 HeroSkillUpReq {hero, index, spell_entry}` with gold `spell_info.upgrade_cost` (500, 1000, ...); the real server sends the levelled entries (`spells = 3000039, 3001026, ...` in ClientHero.lua:253-258) | **no handler**; `spells` is always `npc_info.skill0..4` at level 1 |
| Train (hero XP) | item 1100 小经验药水 = 60 hero XP "used in Train"; `xp_for_level.hero_max_level` 12 at player level 3; stage 10022's invisible drop is 3 x 1100 | `5_2139 train_info` is a stub, no train request handled |
| Free diamond draw after the guide | `gacha_info` 2400000: `free_times 1`, `free_cooldown_cycle 86400`; `variables.FIRST_DIAMOND_GACHA_AFTER_NEWGUIDE` 182000 = "the 3-star hero the first diamond single draw after the newbie guide must drop": pool of ten 2-star heroes (105000, 203000-209000, 211000, 301000) born at level 5 with 372-404 HP / 47-54 attack / 17-22 defence each; then `DIAMOND_SINGLE_GACHA_FIRST_INTERVAL` 1 → the next draw pays a hero from 182100 | the free draw is **charged 2,000 diamonds** and the second diamond draw rolls the normal pool 300000 (146 rows, mostly items); the player owns 17,888 diamonds, so he can still buy draws |
| 7-day gift day 2 | `LOGIN_AWARD` drop 700010: hero 304000 月神祭司 (3-star, init level 5) + 3,000 diamonds + 40 x 202000 + 2,000,000 gold | works (calendar-gated); until `de0d03a` the hero would have arrived at star 1 level 1 |
| Opening gift | `NEW_PLAYER_PRIZE` drop 10003800: 600 diamonds, **200 x 1100 (12,000 hero XP)**, 200,000 gold, 30 x 205000 (= one summon of 闪电幽魂); `NEW_PLAYER_PRIZE2` 90041000: 10 soul stones of six heroes. Memo 开服奖励, no client reference, so the delivery (mail at creation?) is the server's | not granted |
| Support NPC | `NEW_FIGHT_HELP_HERO` memo says stages 1-2 only | as the memo: 10000 and 10010 |
| 4th hero | guide 10399-10450: after the chapter-1 **achievement** pays soul stones, "click here to summon", "a strong ally joins" — i.e. after 10022, not before | n/a |
| Lineup | `LineFrame:startFight` warns below 5 heroes; six hero slots were open on the lineup screen (`06-`) | no cap in `team.py`; the player owns three heroes |

So the original new player who reaches 10022 with the tutorial trio alone loses too; the game
expects at least one of: the post-guide free draw's level-5 2-star hero, a few skill levels,
potions through Train, or a replay grind of the `once = 0` stages (hero XP 20-22 per run).

**5. Fix landed.** `de0d03a fix(item): a prize hero starts at hero_info.star and init_level` —
`grant_prizes` gave every category-30 hero star 1, level 1, while the soul-stone summon already
used `hero_info.star`/`init_level`. Test `test_granted_hero_starts_at_hero_info_star_and_init_level`
(red first: `assert 1 == 3`). It does not change the current trio (all 1-star, init_level 1).

Greps, verbatim: `grep -cE "Traceback|ERROR"` on `C:/tmp/loa-boss/server.err.log` and
`server.out.log` → **0** and **0**; logcat (43,918 lines) `LUA ERROR` **0**, `FATAL EXCEPTION`
**0**. Unanswered ids this run: `5_2039`, `5_2623` (as run 8). Suite after the fix: `py -3.14 -m
pytest -q --basetemp=C:/tmp/pytest-loa-boss` → **605 passed in 110.15s** (604 before).

Real-world changes (start → end): energy 64 → 53 (two entries, one regen tick), `guide_id`
10390 → **10380** (the known post-defeat 5_2041 burst, run 8), `levels` 10022 still `star 0`,
`count` **2** (the count is not raised by a loss). `heroes`, `angels`, `items`, `chapters`, gold
and diamonds unchanged. The third allowed attempt was not spent: no server change can affect
this team, and the two losses reproduce runs 7 and 8 exactly.

Frames: `docs/screens/en-2026-11-25-boss-10022/01-...` to `14-...` (JPEG q85). Logs and
frames kept outside the repo: `C:/tmp/loa-boss/server.err.log`, `server.out.log`,
`logcat-run9.txt`, `f1-*.png`, `f2-*.png`, `tapper9.sh`, `shooter9.sh`, `shots.txt`.

### Run 10 (Plan B2 Wave 2 ACC-W2-1, 25-11-2026): a fresh character wins 10022

Same AVD `LOA_API30`, warm, same English APK (versionName 1.0.0.5), no rebuild (no client change
in this plan). Branch `plan-b2-wave2`, server HEAD `bdfc89c` (A1-A5, suite 667 passed). Fresh
world: `data/player.db` **moved** to `data/player.db.pre-w2-acc1`. Server banner
`25-11-2026 10:13:55 INFO loa.net listening on 0.0.0.0:8112`, `10:14:40 created character
'stefan' as player id 1 with hero 100000, 1280000 gold, 18888 diamonds`. Fights were driven with
a tap loop over the card row and the wave point `1938 530`: the four-card row
`667/901/1134/1368 x 901` for the newbie stages, then the measured rows for 3, 4 and 5 cards
(`784/1016/1248 x 900`; `668/900/1132/1364 x 900`; `552/784/1016/1248/1480 x 900`) plus the angel
card `164 900`.

**Outcome: 10022 won with 3 stars on the first attempt (`11:33:43`, 80 s), with four level-17
heroes, skill0 at Lv.9 on all four and the level-17 angel. The chapter-1 chest paid, the kind-2
achievement was claimed through guide 10400-10410, and guide 10451 summoned the fifth hero.
Relaunch and server restart keep spell levels, `trains` and `diamond_free_day`. Server greps are
0; logcat has 2 `LUA ERROR`s (one known stock quirk, one from the unbuilt `5_2323`).**

| # | Assertion | Result | Evidence |
|---|---|---|---|
| 1 | Tutorial supreme draw: diamonds 18,888, log `k=0 ... free=True` | **PASS** | `10:16:58 loa.gacha supreme single k=0 for player 1: drop 189000, free=True`, pays 210000; HUD 18,888 (`03-...`). Afterwards the supreme card already shows the 2-star tip (`04-...`, see finding 1). |
| 2 | After the guide: 今日首抽免费 + 2-star tip; `k=1 ... drop 182000, free=True`; star-2 level-5 hero, diamonds unchanged | **PASS** | At 10390 the card reads "First Draw Free Today" and 首次单抽 必得二星英雄 (`05-...`, `06-...`). `10:37:04 supreme single k=1 for player 1: drop 182000, free=True`, pays 209000 Astral Hunter; DB `heroes(209000) = star 2, level 5`, diamonds 18,888 (`07-...`, `08-...`, `C:/tmp/loa-accw21/db-after-post-guide-draw.db`). |
| 3 | Two `5_2103` lines; the knight's skill Lv.3, `heroes.spell0_lv = 3`; gold -2,500 | **PASS (on two heroes)** | Guide 11300→11411→11412 (`10:46:42`, `10:47:49`, `10:48:04`) picked the **first card in the hero list**, which is now the 2-star Astral Hunter: `10:47:49 hero 209000 ... skill 0 to level 2 (2090001) for 1000 gold`, `10:48:04 ... to level 3 (2090002) for 1500 gold` (`11-...`). The knight was then raised by hand: `10:48:48 hero 100000 ... skill 0 to level 2 (1000001) for 1000 gold`, `10:48:51 ... level 3 (1000002) for 1500 gold`, Rose Blade Lv.3 (`12-...`); DB `spell0_lv = 3` on both (`db-after-skills.db`). 11413 was never saved; `guide_id` stayed 11412. |
| 4 | Train guide: `5_2119` slot 1 hero, `5_2125 {1100, 1, 1}`, `5_2119` slot 2 angel; level and exp bar | **PASS** | `10:59:06 guide_id 11200`; `11:00:17 places hero 210000 on train slot 1`; `11:00:43 guide_id 11205`, `uses 1x 1100 (of 1 asked) on train slot 1: 60 xp` (bar 3/80 → 63/80); `11:01:19 guide_id 11208`, `places angel 500000 on train slot 2` (`15-...` to `17-...`). Slots 1-3 opened free at quality 1. 11210 was never saved; `guide_id` stayed 11208. |
| 5 | `5_2165` purchases and potions take the line-up to 17 with "exp full" | **PASS** | `11:06:57 buys 176x 1100 for 52800 gold`, `11:23:46 buys 57x 1100 for 17100 gold` (`19-...`). 242 potions used in all: the 9 from the kit and the drops, the 233 bought, 25 of them on the angel. The client stops sending on a full hero, and the last potion of each hero is clipped (`... 6 xp`, `... 26 xp`, `... 30 xp`). All four heroes read Lv17 "EXP Full" (`20-...`, `21-...`); DB `heroes.level 17, xp 899` for all four (`db-trained.db`). |
| 6 | `stage 10022 finished ... won=True` | **PASS** | `11:32:23 stage 10022 entered`, `5_2327 ... team of 4 unit(s) [(2, 100000), (4, 210000), (5, 209000), (6, 104000)]`, `11:33:43 stage 10022 finished by player 1 with 3 star(s), won=True` (`22-...`, `23-...` dragon wave at 02:20, `24-...` Victory, all four "EXP Full"). |
| 7 | Chapter-1 chest pays (`5_2209`, `chapters` award 1) | **PASS** | The chest shows 9/9 (`29-...`). `11:43:58 loa.level chapter 10000 chest paid to player 1: [(9, 0, 600), (20, 104000, 6), (1, 0, 60000), (20, 1100, 12)]` (`30-...`); DB `chapters = (1, 10000, 1)`. The guide mask blocked the chest until 11000 was played (finding 4). |
| 8 | Guide 10399/10400→10420 claims the kind-2 achievement (`5_2241`); 10440→10451 if triggered | **PASS** | "You completed an Achievement" (`25-...`); `11:36:52 guide_id 10400`, `11:37:07 guide_id 10410`, `loa.events player 1 claimed event 10920: [(20, 202000, 30), (1, 0, 300000)]` (`26-...`). Then `11:38:06 guide_id 10451`, `hero 202000 called by player 1 for 30x 202000 and 100000 gold` (`27-...`). 10420 and 10440 were not saved server-side. |
| 9 | Relaunch + server restart: spell levels, `trains`, `diamond_free_day` survive; `login ok`, no `created character` | **PASS** | Force-stop + relaunch: `11:40:09 login ok, player id 1` (`28-...`). Server killed, restarted (`11:45:23` banner), `11:45:57 login ok, player id 1`, `created character` count 0 in `server-restart.err.log`. DB before/after the restart: `heroes` (spell levels 9/6), `diamond_free_day '2026-11-25'` and the three `trains` rows identical; only `energy`/`energy_at` and the passive train settlement (`angels.exp`, `trains.cal_time/addxp`) moved. The tavern shows the free draw used (`33-...`), Train keeps its slots (`32-...`), Rose Knight Lv.9/Lv.6 (`34-...`). |
| 10 | `grep -cE "Traceback\|ERROR"` = 0; logcat `LUA ERROR` = 0 | **server PASS (0); logcat FAIL (2)** | Server: `server.err.log` 0, `server.out.log` 0, `server-restart.err.log` 0, `server-restart.out.log` 0. Logcat (458,220 lines): `FATAL` 0, `LUA ERROR` **2**: `10:21:17 roleUI/roleLe...:44: attempt to index field 'itemVo' (a nil value)` during the guided equip (the known stock quirk from run 7); `10:53:45 angel/AngelSk...:97: attempt to index local 'curAngelInfo' (a nil value)` in `onUpskill`, which is the zero stub answering `5_2323` (guide 12510 at player level 6; task B1 builds it). |
| 11 | Unanswered ids vs run 9 | **one new** | `5_2039` (twice, one per login) and `5_2623` as in run 9, plus **new** `5_2323 UpgradeAngelSpellReq` (once, `10:53:46`, guide 12510 → 12530). |

The grind used stage 10012 only (once = 0, 6 player xp), nine replays from 10:41 to 10:58 at 33-50 s
each with four heroes, all 3 stars. Level 5 at `10:46:18` (guide 11300), level 6 at `10:52:23`
(guide 12510, angel skill), level 8 at `10:58:47` (guide 11200). After training, the skills
went to the hero-level-17 cap: skill0 Lv.9 on all four heroes and the knight's skill1 Lv.6.
Equip All ran again on each hero. The line-up for 10022 was the four heroes plus Idol Angel
(level 17). Imperial Sentinel arrived only after 10022 (guide 10451), so five heroes fought only
in 11000 (won, 3 stars, `11:42:00`), which the guide forced before the chest.

Findings (none blocked the run):

1. **The supreme draw without a ticket.** After the free post-guide draw, the reward screen's
   "Again" sent `5_2123` while the player held no ticket 99. The server charged 2,000 diamonds:
   `10:37:58 supreme single k=2 ... drop 182100, free=False`, 18,888 → 16,888. The guarantee pool
   182100 rolled 209000 again, already owned, so it became 18 soul stones (`09-...`). So the
   "Again" path does not go through the ticket check of settled point 2; the server's
   diamond fallback (O-W2-4) covered it. The supreme card's label also showed "cost 1 ticket"
   right after the tutorial draw (`04-...`), because the client decrements its own `freetimes`
   copy. The next `5_2121` restored "First Draw Free Today".
2. **Train cells do not show passive xp until the screen reopens.** The server settles a tick
   every 60 s (`train slot 1 ... 1 ticks, 80 xp to hero 210000`), but the open Train screen kept
   the values from the last potion. The ranger showed Lv8 43/90 while the DB had level 11, 133 xp
   (`18-...`). Reopening the screen showed the right numbers. Potions apply one per tap: tap the
   potion once to arm it, then tap a slot body for each potion.
3. **Xp past the cap.** After 11000 every trained hero shows `EXP 944/900` at level 17
   (`34-...`): `level_out` banks fight xp past the cap, as the plan's Risk 5 leaves it. Training
   still treats them as full. The angel has no cap in training. Idol Angel went from level 6 to
   19 through passive ticks plus the 25 left-over potions, past the heroes' 17.
4. **The guide burst after a won fight too.** Three seconds after the 10022 **win** the client
   sent 10160, 10159, 10290, 10330, 10380, 10500, 10540 and 10580. Five were refused with a WARNING
   ("has no new_player_guide_info row"), and `guide_id` went 11208 → **10380**. The guide then
   resumed at 10400 and masked the chapter chest until stage 11000 was played. The run ended at
   `guide_id` 10490.
5. **The skill guide's hero.** Guide 11300 points at the first card of the hero list. Once the
   2-star hero is owned, that card is the 2-star hero, not the knight.

Real-world changes (start → end): player level 1 → 8; gold 1,280,000 → 1,320,648; diamonds
18,888 → 17,488 (−2,000 for the second draw, +600 from the chest). Five heroes: 100000, 104000,
210000 and 209000 at 17, and 202000 at 5. Angel level 19. `diamond_single_draws` 3,
`diamond_free_day` `2026-11-25`. Three `trains` rows hold the mage, the angel and the hunter.
`chapters (10000, 1)`, `levels` up to 11000, 12 x 1100 left, `guide_id` 10490.

Logs and DB copies (not in the repo): `C:/tmp/loa-accw21/server.err.log`, `server.out.log`,
`server-restart.err.log`, `server-restart.out.log`, `logcat-part1.txt`, `db-after-tutorial-draw.db`,
`db-after-guide-10390.db`, `db-after-post-guide-draw.db`, `db-after-second-draw.db`,
`db-after-skills.db`, `db-level8.db`, `db-after-train-guide.db`, `db-trained.db`,
`db-pre-10022.db`, `db-after-10022.db`, `db-before-relaunch.db`, `db-before-restart.db`,
`db-after-restart.db`, `db-end.db`, fight frames `f1-*.png`, `tapper.sh`, `cycle.sh`, `pour.sh`,
`shooter.sh`. Frames: `docs/screens/en-2026-11-25-acc-w2-1/01-...` to `34-...` (JPEG q85).

### Run 11 (Plan B2 Wave 2 ACC-W2-2, 25-11-2026): the Wave 2 systems

Same AVD `LOA_API30`, warm (still up from run 10), same English APK (versionName 1.0.0.5,
installed 24-11-2026 18:24). No rebuild: its assets were built at 18:23 and already hold
patch 28 (`CCSize(196, 62)` in `MMAwardDropItem.lua`), the last client commit (`cd54e40`).
Server HEAD `cebf90b` on `master`. The ACC-W2-1 world continues: `data/player.db` was
**copied** to `data/player.db.pre-w2-acc2`. SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049`
before the run and the same after it, because **every row ran on a copy** in
`C:/tmp/loa-accw22/`, served by run 8's `throwaway_server.py <db>`. The level-8 rows (1 and 9)
ran on `world.db`, a plain copy of the world. The raised-level rows ran on throwaway copies,
each built from the previous row's end state with `players.level` raised. First banner
`25-11-2026 15:02:26 INFO loa.net listening on 0.0.0.0:8112`. Fights used the five-card row
`552/784/1016/1248/1480 x 900`, the angel card `164 900` and the wave point `1938 530`.

**Outcome: 8 of 10 rows pass. Row 8 (hero trial) is partial: entry, team, fight and result
work, but the fight was lost twice. Row 10 fails on logcat with 4 client `LUA ERROR`s on a
daily-task claim. The server has 0 `Traceback`/`ERROR` and no new unanswered id; `5_2323` has
left the list.**

| # | Assertion | Result | Evidence |
|---|---|---|---|
| 1 | Angel spell and aura upgrade (level ≥ 6) | **PASS** | `world.db`, level 8. `15:04:29 loa.angel angel 500000 of player 1: spell0 5000000 -> 5000001 for 50 gold`, `15:04:40 ... spell1 5010000 -> 5010001 for 50 gold`, `15:04:57 ... aura0 5020000 -> 5020001 for 50 gold`. The panel shows Lv2 / Lv2 and the aura Lv2 at 100 (`03-...`, `04-...`). DB: `angels (500000, level 27, spell0_lv 2, spell1_lv 2, aura0_lv 2, aura1_lv 1)`, gold 1,320,648 → 1,320,498. Aura 1 (star 2) is blocked by the client, so no request is sent. Angel Power still reads 0. |
| 2 | Elite 110000 opens and clears; item sweep (copy, level 9, item 1300 as `QA-DELETE-ME`, then removed) | **PASS** | `throwaway-elite.db`, level 9. The elite tab shows Eagle Watchpost (Elite) open (`05-...`). `15:08:24 stage 110000 entered ... 12 energy spent`, `5_2327 fight_type 2 ... team of 5`, `15:09:22 stage 110000 finished by player 1 with 3 star(s), won=True` (`06-...`). Then `players.last_elite` = 110000 and Battleaxe Fortress (Elite) opened. Item 1300 x10 was inserted as `items.id 99999` (marker file `QA-DELETE-ME-item1300.txt`). The map reads "Sweep Ticket (10)". Bag → Elite Sweep Ticket → Use opens LevelItemSweep, then Skeleton King (301000) → Eagle Watchpost → Sweep 1x (`10-...`): `15:17:41 stage 110000 item-swept x1 by player 1: 10 tickets, 1036 gold, drops []`. DB: `levels(110000).clean_elite_count 1`, the source reads 8/9, and energy is unchanged. Row 99999 was deleted by the server at 0 left. Every copy checked afterwards has 0 rows with id 99999 or entry 1300 (`11-...`, `12-...`). The stage panel's own "Sweep" is the energy sweep: `15:12:39 ... swept x1 ... 12 energy` (`09-...`). |
| 3 | Daily tasks list, count and claim (level 10) | **PASS** | Same copy. The elite win took it to level 10, which "Unlocks: Daily Quests" (`07-...`), and the item sweep took it to 11. The list shows Hero Level Up (claimable), Deluxe Lunch (claimable after 12:00), Stage Slayer 1/10, Elite Stage Slayer 1/5, World Chat 0/1 and Hero Skill Upgrade 0/1 (`13-...`, `14-...`). Counting: `15:09:22 daily task 10070: 1/10`, `10080: 1/5`, `10100: 1/1`. Single claim: `15:19:13 claimed event 10100: [(11, 0, 50), (1, 0, 18000)]`, to level 12 (`15-...`). Claim-all: `15:20:22 claimed events [10580] of catalog 1`, rewards panel "Stamina 80" (`16-...`). DB `events` rows carry `day '2026-11-25'`: 10100 and 10580 are `done 1, claimed 1`. See finding 2 for the 80 stamina. |
| 4 | The mystery merchant appears after enough energy and sells (copy, level 16) | **PASS** | `throwaway-mystery.db`, level 16, `mystery_energy` preset to **590** (deviation: 600 energy of real play is 50 elite entries). One 12-energy sweep: `15:22:52 loa.mystery mystery merchant appeared for player 1 after 602 energy (stay 3600)`. The merchant's line (`17-...`), the 神秘商人 sign and the stall in the city (`18-...`, `19-...`), and the shop with 12 slots and "Time Left 00:58:19" (`20-...`). `15:24:32 loa.shop player 1 bought merchandise 200020 (store 2 slot 0) for 560 in 9`: diamonds 17,488 → 16,928, `stores(2)` 12 slots with slot 0 `buy 1`, item 100000 +2. `mystery_shown 1`, `mystery_stay 3600`, `energy_use 36`. The stall was still in the city after a relaunch on the next copy. |
| 5 | Angel trials: start, one event, one fight (copy, level 20) | **PASS** | `throwaway-angeltrial.db`, level 20. `15:26:24 8_2501 player 1: opened 0 ...`, `angel trials opened for player 1 on 25-11-2026` (`21-...`, `22-...`). Floor 1: `8_2505 player 1 floor 1 event 2`, mirror of the five heroes (`23-...`). `8_2511 ... difficulty 0`, `5_2327 fight_type 4`, then `15:28:43 8_2513 ... won True with 1 star(s); points 62, stars 1, floor now 2` (`24-...`, `25-...`). Floor 2 buff shop: `8_2505 ... floor 2 event 3`, offers `[9101, 9103, 9104]`, `15:29:49 8_2509 player 1 bought buff 9103 (effect 2) for 1 star(s)`, `AngeltrialsEndBuyBuffRes player 1 moves on to floor 3` (`26-...`, `27-...`). DB `angeltrials (opened 1, level 3, points 62, stars 0, buffs [9103])`. |
| 6 | Gold trial run and prize (copy, level 25) | **PASS (manual); auto pays 0** | `throwaway-goldtrial.db`, level 25 (`28-...`, `29-...`). Manual run: `15:32:23 5_2213 ... stage 1000020`, `5_2327 fight_type 3`, `15:33:57 5_2215 player 1 run 1: damage 6892 (today 6892), gold 18608 + 1488 for 8 stars`. The end screen shows the same numbers, 20,096 (`30-...`), and gold rose by exactly 20,096. Auto run: `15:35:07 WARNING loa.goldtrial 5_2215 auto fight for player 1 sends damage 0; the server does not simulate fights, so it pays on that`, `run 2: damage 0 ... gold 0 + 0` (`32-...`). Prize: the 20,000 rung was not reached (`31-...`), so `gold_trails_best` was preset to 20000 (deviation). `15:37:24 5_2217 player 1 claimed rows [0] for 30000 gold, flags 0x1`, and the row is stamped 已领取. |
| 7 | Rune feed (copy, level 35) | **PASS** | `throwaway-rune.db`, level 35, Rose Knight preset to hero level 30 (rune 1's `unlock_level`; deviation). Bag → Rune Crystal (S) → Use opens the rune circle (`33-...`). Select Hero shows "Rune Level Cap 4" (`34-...`, `35-...`). Two crystals, then Charge: `15:42:16 loa.rune hero 100000 of player 1 rune 0 op 1: level 0 -> 1, rune_val 0, 2000 gold, 0 diamonds`, HP +60 (`36-...`, `37-...`). DB `runes (1, 100000, 0, level 1, 0)`, both 1200 gone, gold −2,000. **No crash**: logcat `LUA ERROR` 0 over the whole rune capture. |
| 8 | Hero trial (copy, level 36) | **PARTIAL** | `throwaway-herotrial.db`. At **36** no stage opens: Difficulty I (1200, marksman, Wednesday) has `herotrials_stage_info.level 40` (`HeroTryTypeLevelItem.lua:159`, `39-...`). Raised to 40 (deviation): Challenges 3/3 (`40-...`, `41-...`). `15:47:23 5_2333 trial 1200 entered`, `5_2327 fight_type 8`, `15:47:52 5_2335 trial 1200 lost by player 1, no run used` (`42-...`). Heroes then preset to level 40 and fought again: `15:51:57 ... lost ..., no run used` (`43-...`). Counters `herotrials_ss 0`, cd 0, energy unchanged (`44-...`). No win, so prizes and the cooldown were not seen. |
| 9 | Relaunch and server-restart persistence | **PASS** | `world.db` again. Relaunch `15:54:26 login ok, player id 1`; the angel panel keeps skills Lv2/Lv2 and aura Lv2 (`45-...`, `46-...`). Server killed and restarted (`15:55:26` banner): `15:56:12 login ok, player id 1`, `created character` count 0 (`47-...`). DB before/after the restart: every table identical except `players.energy_at`, `angels.exp` 848 → 928 and `trains.cal_time`/`addxp` (the passive train settlement). |
| 10 | Both greps = 0; unanswered ids diffed against run 10 | **server PASS (0); logcat FAIL (4); ids: one fewer, none new** | `grep -cE "Traceback\|ERROR"` = **0** in all 18 server logs (`server-{world,elite,mystery,angeltrial,goldtrial,rune,herotrial,world-2,restart}.{err,out}.log`). Logcat (12 captures, 241,439 lines): `FATAL` 0, `LUA ERROR` **4**, all `15:19:13 MMTaskListView.lua:29: attempt to index local 'data' (a nil value)` in `mCellCreateCallBack`, at the single claim of 10100, when the claimed row leaves the list. Unanswered: `5_2039` (9, one per login) and `5_2623` (2). Against run 10 (`5_2039`, `5_2623`, `5_2323`): **`5_2323` gone, nothing new**. |

Findings (none blocked a row; no server code was changed in this run):

1. **Gold-trial auto fight pays 0.** The client's auto fight sends `damage 0`, and
   `goldtrial` pays on the request's damage, so the run costs an attempt and pays nothing. The
   cause is confirmed. The fix needs a damage estimate or a simulation, so it is not a one-liner.
2. **Deluxe Lunch at full energy pays nothing.** `db.add_energy` clamps at `max_energy`
   (`UPDATE players SET energy = MIN(cap, energy + amount)`). The claim at 82/82 left energy at
   82 while the panel said "Stamina 80". Whether the original lets prize energy pass the cap is
   a decision for you.
3. **The guide_id burst follows every fight type.** It came 5 s after the elite win
   (`15:09:27`) and after the angel-trial win (`15:28:45`): 10160, 10159, 10290, 10330, 10380,
   10500, 10540, 10580, and `guide_id` fell to 10380 (as runs 8 and 10).
4. **The angel trains past the hero cap.** At the first login, `train slot 2 ... 195 ticks,
   15648 xp to angel 500000` took Idol Angel from 19 to 27 (29 at the end; "Level Cap 40").
5. **The sweeps do not count for Stage Slayer.** One elite fight plus an energy sweep and an
   item sweep left 10070 at 1/10. Elite achievement kind 3342353 ("完成精英关卡 ... 3次") is not
   counted either (log "not counted in Wave 1").
6. **Hero trial: the plan's level 36 opens the menu, not a stage.** The first stage needs 40.
   Even at hero level 40 the 1-star team lost in 27 s and 44 s. Stages V-VII (level 75-90) were
   not reachable, so the **0 s cooldown question stays open**.
7. **Not exercised:** the draw screen's "Again" ticket check (no gacha in this run), and
   `hero_rune_develop_info` (W3). The rune panel opened, listed, fed and closed with no
   `LUA ERROR`, so the suspected crash did not reproduce on op 1.
8. **Untranslated / layout (client):** 普通/精英 (map tabs), 扫荡完成！, 获取途径, 联盟EXP and
   一键领取 (quests), 神秘商人/神秘商店, 规则/奖励, 未达成/已领取 (gold ladder), 佣兵, 简单/普通/
   困难, 添加英雄, 战士斗场/法师学院/射手丛林. Overlaps: "Idol's PowLv1" and "Upg2Star Unlock"
   (aura), "SweepSweep 2 times", the quest rows' "Completed/Claimable" and progress over the
   desc, the merchant's slot names, the rune and hero-trial "... Lv. to Unlock" rows, and "Total
   Stars / Gold Bonus" on the gold line-up.

Copies and their raised values (all in `C:/tmp/loa-accw22/`, never served from `data/`):
`world.db` (level 8); `throwaway-elite.db` (9; play took it to 12); `throwaway-mystery.db`
(16, `mystery_energy` 590); `throwaway-angeltrial.db` (20); `throwaway-goldtrial.db` (25,
`gold_trails_best` 20000 after the runs); `throwaway-rune.db` (35, hero 100000 level 30);
`throwaway-herotrial.db` (36 → 40, all heroes 40 before the second fight).

Logs and DB copies (not in the repo): `C:/tmp/loa-accw22/server-*.{err,out}.log`,
`logcat-part1-world.txt` to `logcat-part9-restart.txt`, `db-start.db`, `db-after-angel.db`,
`db-after-elite-daily.db`, `db-after-mystery.db`, `db-after-angeltrial.db`,
`db-after-goldtrial.db`, `db-after-rune.db`, `db-after-herotrial.db`, `db-before-restart.db`,
`db-after-restart.db`, the `throwaway-*.db` files, `QA-DELETE-ME-item1300.txt`, and the helpers
`h.sh`, `start.sh`, `stop.sh`, `switch.sh`, `snap.py`, `tapper.sh`, `throwaway_server.py`.
Frames: `docs/screens/en-2026-11-25-acc-w2-2/01-...` to `47-...` (JPEG q85).

### Run 12 (Plan B2 Wave 3 A1, 25-11-2026): the level-up guides at 15-40 against the Wave 2 server

Same AVD `LOA_API30`, warm (still up from run 11), same English APK (versionName 1.0.0.5), no
rebuild. Server code: `master` HEAD **`717b87a`** at the start of the run, exported with
`git archive` to `C:/tmp/loa-w3a1/srv/` (with read-only junctions to `.stock` and `data/en`) so
the parallel Phase A commits could not change the served code mid-run. `master` moved to
`d58d667` during the run (`16377ca`, `818e16a`, `d58d667`); none of those was served.
`data/player.db` was **copied** to `C:/tmp/loa-w3a1/world.db` (level 8, `guide_id` 10490, the
run-11 world). SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` before the run and the same
after it. Each level ran on its own copy `throwaway-L<L>.db` built from `world.db` with
`players.level = L − 1` and `xp` = `xp_for_level(L − 1).player_xp_for_next_level − 6`, so the
6 xp of stage 10012 lands exactly on L. Served with run 8's `throwaway_server.py <db>`; first
banner `25-11-2026 17:29:30 INFO loa.net listening on 0.0.0.0:8112`. Every fight was 10012
(Battleaxe Fortress) with the five-card row, all won with 3 stars.

The guide each level fires is the client's own `functions.db` row (`function.unlock_level` →
`new_player_guide_id`, read by `MMPlayerUpgradePanel.lua:147-175`, which sends `5_2041` through
`setNewFunGuideId`). Chains below are the client's "准备播放引导" lines (every step played); the
server line `guide_id N saved` appears only for rows with `is_save = 1`.

**Outcome: no level locks the city. Five guides (20, 25, 30, 35, 36) run to 99999. Two stop
part-way, at 15 (arena, step 11710) and 40 (guild vault, step 14203), because the next step's
node never exists on our server/client. Both leave a saved `guide_id` whose `jump_id` replays
the guide at every login, and that replay masks the city until the player taps the pointed
button (Arena or Guild) once and backs out. Server `Traceback|ERROR` 0, logcat `LUA ERROR` 0.**

| L | Guide chain (client) | City usable? (Bag, then Hero) | Unanswered ids | `LUA ERROR` | Evidence |
|---|---|---|---|---|---|
| 15 | 11700 → 11710 **(no node)**; stops. `guide_id` 11700 | **Yes** after the guide; **masked at every login** until Arena is tapped (see 1) | `5_2039`, `5_2623`, **`7_3001`**, **`7_3009`** | 0 (31,090 + 16,825 lines) | `L15-01-...` to `L15-13-...` |
| 20 | 11800 → 11810 → 11820 → 99999. `guide_id` 11820 | Yes | `5_2039`, `5_2623` | 0 (25,938) | `L20-01-...` to `L20-92-...` |
| 25 | 11600 → 11630 → 11640 → 99999. `guide_id` 11640 | Yes | `5_2039`, `5_2623` | 0 (25,143) | `L25-01-...` to `L25-92-...` |
| 30 | 13002 → 13003 → 99999. `guide_id` 13003 | Yes | `5_2039`, `5_2623`, **`5_2403`** | 0 (24,562) | `L30-01-...` to `L30-92-...` |
| 35 | 12610 → 12611 → 12620 → 12630 → 12640 → 12650 → 12660 → 12670 → 12680 → 99999. `guide_id` 12680 | Yes | `5_2039`, `5_2623` | 0 (29,737) | `L35-01-...` to `L35-92-...` |
| 36 | 12710 → 12730 → 12740 → 99999. `guide_id` 12740 | Yes | `5_2039`, `5_2623` | 0 (25,548) | `L36-01-...` to `L36-92-...` |
| 40 | 14202 → (14203 never checked); stops. `guide_id` 14202 | **Yes** after the guide; **masked at every login** until Guild is tapped (see 2) | `5_2039`, `5_2623`, **`5_2403`** | 0 (24,496 + 9,232) | `L40-01-...` to `L40-95-...` |

`grep -cE "Traceback|ERROR"` = **0** in all 14 server logs (`server-L<L>.{err,out}.log`). Logcat
`FATAL` 0 in all nine captures. "Unanswered" counts both the silent `5_2039` and the zero-stubbed
ids; `5_2039` and `5_2623` are answered on `master` since `d58d667`, which this run did not serve.

Findings (no server code was changed in this run):

1. **Arena guide, level 15: 11710 has no node.** The Arena button opens the 2x2 arena hub (Arena /
   Ancient Arena / Cross-Server Showdown / Cross-Server Peak Battle). Guide 11710's check point is
   registered only by `TryTypeSelectBasePanel:initGuidePoint` (`TryTypeSelectBasePanel.lua:228`),
   which is the Trial carousel. The arena hub never registers it, so logcat says
   `没有找到对应引导的node 11710` and the chain stops. 11720 (Defense, `TopButtonPanel.lua:90`) is
   registered when the arena opens but is refused, because the guide is still waiting for 11710.
   No server answer can register 11710's node. The exact sequence:
   - `17:32:31 stage 10012 finished ... won=True`;
   - `17:33:19 guide_id 11700 saved` (level-up panel);
   - OK → city, Princess "The Arena is open!", hand on Arena; **Bag is ignored** under this mask;
   - tap Arena → `17:33:48 guide_id 11700 saved`, client `准备播放引导..11710`,
     `没有找到对应引导的node 11710`; the hub opens with no hand;
   - tap Arena (door) → `17:34:21 no handler for 7_3001 ArenaJoinReq, answering a zero stub`:
     Rank 0, Power 0, Attempts 5/5, four empty opponent cards (`L15-06-...`);
   - by hand, Defense (防守) → lineup → Confirm → `17:34:54 no handler for 7_3009
     ArenaAdjustRoleReq, answering a zero stub`; the panel then shows Power 5000 (`L15-07-...`);
   - back ×2 → city free; Bag and Heroes open (`L15-08-...`, `L15-09-...`).

   After a relaunch the saved 11700 jumps to 11701 (`jump_id`), so the client replays
   11701 → 11700 at login. The city is masked again (Bag ignored, `L15-12-...`) until Arena is
   tapped and backed out of (`17:37:53 guide_id 11700 saved`, Bag opens, `L15-13-...`). This
   repeats at every login.
2. **Guild-vault guide, level 40: 14203 is never reached.** 14202 points at Guild, which opens the
   guild list (`18:05:42 no handler for 5_2403 QueryGuildReq, answering a
   zero stub`, "You haven't joined a Guild yet", empty list). 14203's check point is in
   `ConsortiaBuild.lua:37`, the guild scene, which a player without a guild never opens. The
   saved 14202 has `jump_id` 14201, so the relaunch replays "The Guild Vault is open" with the hand
   on Guild and the same mask (`L40-93-...`, `L40-94-...`). Guild → back frees the city
   (`18:08:06 guide_id 14202 saved`, Bag opens, `L40-95-...`). 14201 itself (`is_over 0`,
   `nextid` 14202) is only the login re-entry, not a level-up step.
3. **The guild guide at 30 finishes even with no guild.** 13002 → Guild → `5_2403` zero stub →
   13003 (talk) → 99999. Nothing replays, because 13003's `nextid` is 99999.
4. **The trial guides find their nodes.** The Trial button opens `TryTypeSelectBasePanel`, which
   registers 11810, 11630 and 12730. Angel trial (`8_2501`, `17:42:16 angel trials opened`), gold
   trial and hero trial each open on their card. At 36 the hero-trial guide ends on the menu (Trial
   Grounds 战士斗场/法师学院/射手丛林); no stage opens below level 40 (run 11, finding 6).
5. **The rune guide at 35 performs a real feed.** 12650/12660 point at the first bag item (the
   finger sits on item 2 but points left at item 1; a tap on item 2 does nothing). Two crystals,
   then Charge: `17:57:00 loa.rune hero 209000 of player 1 rune 0 op 1: level 0 -> 1, rune_val 0,
   2000 gold, 0 diamonds`. Daily task 14010 counted 1/1. No `LUA ERROR`.
6. **The post-fight burst fix holds.** After every 10012 win the client sent 10160, 10159, 10290,
   10330, 10380, 10500, 10540 and 10580. The server logged `... is not the next step of 10490, not
   saved` or `has no new_player_guide_info row, refused`, and `guide_id` stayed at 10490 until the
   level-up guide saved its own id (`ff8ce25`, never seen on the emulator before).
7. **The copies' heroes levelled at login.** The world's three `trains` rows settled hours of
   passive ticks at each first login (e.g. `17:30:18 train slot 1 ... 342 ticks, 5445 xp to hero
   104000`), so the trained heroes arrived at 21-33 instead of 17. That came from the copy's age,
   not from the guides.
8. **Untranslated / layout (client):** 规则/奖励 on the arena and trial cards, 防守/商店/排行/战报/
   积分 and 换一批 in the arena, 添加英雄 (rune circle), the gold-trial princess bubbles, the
   hero-trial ground names, the "Lv. to Unlock" overlaps on the rune hero list, and "Max Stamina"
   drawn with a broken digit font on some level-up panels (`L15-03-...`).

**O-W3-2 outcome: no hard wedge.** The arena (15) and guild-vault (40) guides each leave a
login-time mask that one tap on the pointed button clears. Whether that counts as a wedge for
A1b is your decision. A1b's planned `7_3001`/`7_3009` answers would not complete 11700 either,
because the missing step 11710 is a client node the arena hub never creates. The only server
lever is how a saved 11700/14202 is treated at login.

Copies (all in `C:/tmp/loa-w3a1/`, never served from `data/`): `world.db` (the start snapshot),
`throwaway-L{15,20,25,30,35,36,40}.db` (level L − 1, xp 6 short) and their end states
`db-after-L<L>.db`. Logs: `server-L<L>.{err,out}.log`, `logcat-L<L>.txt`,
`logcat-L15-relaunch.txt`, `logcat-L40-relaunch.txt`. Helpers: `h.sh`, `start.sh`, `stop.sh`,
`switch.sh`, `fight.sh`, `citycheck.sh`, `save.sh`, `snap.py`, `tapper.sh`,
`throwaway_server.py`, and `srv/` (the `717b87a` export). Frames:
`docs/screens/en-2026-11-26-w3-a1/L<L>-NN-...` (80 frames, JPEG q85).

### Run 13 (Plan B2 Wave 3 ACC-W3-2, 27-11-2026): the Wave 3 systems

**Why `data/player.db.pre-w3-acc2` is a copy of a restored world.** On 26-11-2026 at 17:41 a
`git worktree remove` followed the worktrees' junctions and emptied `.stock/` and `data/` in this
repo. The coordinator restored them before this run: `.stock` was re-extracted from the APK
(12,296 files); `data/en` was regenerated with `localise.write` and `localise.images`;
`data/player.db` was copied back from `C:/tmp/loa-accw21/db-end.db` (run 10's end state) with SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049`, the value runs 11 and 12 record;
`data/player.db.pre-w2-acc2` and `data/player.db.pre-boss-diag` came back from byte-identical
copies. The other kept worlds (`plan-a-2026-10-21`, `b1-run*`, `pre-b2-acc*`, `pre-w2-acc1`) are
lost. Separately, `~/.android/avd/LOA_API30.ini` and `LOA_API30.avd/config.ini` were missing
when this run started (cause not established; the AVD lives outside the repo). The disk images
were there but the app was not installed, so this run wrote a minimal `config.ini` by hand (`pixel_4`,
1080x2280, 440 dpi, `hw.initialOrientation=landscape`, `disk.dataPartition.size=10G`, image
`android-30/google_apis/x86_64`) plus the pointer `.ini`, then reinstalled
`LOA-private-release.apk` (24-11-2026 18:24 build, versionName 1.0.0.5, SHA-1 `f73f917f…`). With
`Portrait` the game drew in the left 1080 px only; `landscape` gives the full 2280x1080 frame of
the earlier runs.

Server: `master` HEAD **`aa575ee`** (Wave 3 A1-A5, B1-B10, C1 and its fixes; suite 1016 passed),
served from the repo root by a copy of run 8's `throwaway_server.py` (no export, no junctions).
`data/player.db` was **copied** to `data/player.db.pre-w3-acc2`. SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `26-11-2026 18:05` (before the AVD repair; the rows
ran on 27-11-2026 from 11:27 to 13:21) and the same at the end (`27-11-2026 13:21`), because
**every row ran on a copy** in `C:/tmp/loa-w3acc2/`. `world.db` is a plain copy,
and `base.db` is `world.db` migrated by `db.connect`. Each row's `throwaway-rNN-*.db` was built
from the previous row's end state by `mk.py` (raised values below). Items inserted are
`QA-DELETE-ME` rows with ids ≥ 99900, listed in `QA-DELETE-ME-<copy>.txt`, and were deleted from
every copy at the end (0 left). Protocol evidence comes from `probe.py`: a login burst like the
client's, then chosen requests, with every answer and every push decoded and counted. It ran only
while the app was force-stopped. First banner `27-11-2026 11:27:43 INFO loa.net listening on
0.0.0.0:8112`.

**Outcome: 9 of 13 rows pass, 2 are partial, 1 fails, 1 is mixed. Row 1 fails on the sale: the
celestial merchant appears and leaves, but every price reads "inf" because `ClientStore.item` (the
soul stone it takes in payment) is not sent, and its send-away button is hidden. Rows 5 and 10 won
their fights only partly in the client. Demon Onslaught lost twice; in Divine Ruins a one-angel
account cannot field a second team. The wins were completed at protocol level. Server
`Traceback|ERROR` 0 on every served row, and no unanswered id. Logcat has 1 `LUA ERROR` in a
served row and 21 in a discarded session.**

| # | Assertion | Result | Evidence |
|---|---|---|---|
| 1 | Store 7 at level 19 (`legends_energy` 390): appears, sells, is sent away, the stall leaves | **FAIL (sale); appear and leave PASS; send-away protocol only** | `throwaway-r01-store7.db`. Two 6-energy sweeps of 10012: `11:41:08 loa.mystery merchant of store 7 appeared for player 1 after 402 energy (stay 3600)`. Her line (`r01-06-...`), the stall in the city (`r01-07-...`), and the Divine Shop with 6 slots and "Time Left 00:58:48" (`r01-08-...`). **Every price reads "inf"** and the coin counter "x0". A tap floats "Commander, you don't have enough Soul Stones!" and sends nothing (`r01-09-...`, no `5_2135`). The Refresh and "Send away" (h00015) buttons are not drawn. Protocol (`probe-r01-sendaway.txt`): `5_2129 {7, 1}` answers the store with `stay_time 3600` and **no `item`, no `currency_refresh`**; `5_2589` gets an empty Res (`11:44:39 celestial merchant sent away`); the next `5_2129` is refused 329986 with one `5_2022 {store 7}` push (`merchant of store 7 left player 1 ... stay 211`). Relaunch: the stall is gone (`r01-11-...`). |
| 2 | Hero trial at 40: a win sets a 60 s cooldown (O-W3-1) | **PASS** (heroes preset) | `throwaway-r02-herotrial.db`, Friday, so mage stage 1110. Level-40 heroes at quality 53 lost (`11:49:45 ... lost ..., no run used`). With star 6 as well (`throwaway-r02b-herotrial.db`): `11:53:52 5_2335 trial 1110 won ... 3 star(s)`. The DB has `herotrials_fs_cd` = win + 60. A second win at `11:56:12` (2 stars): about 22 s later the panel reads **"Challenges 1/3 (Cooldown: 00:38)"** with the Challenge button greyed (`r02b-05-cd-panel`, `r02b-06-cd-tap`). |
| 3 | Blessing at 45: guide 14210-14215, a slot, a unit, a crystal level | **PASS** | `throwaway-r03-bless.db` (44, xp 6 short); 10012 won and the panel says "Unlocks: Blessing System" (`r03-02-...`). `12:00:16 guide_id 14211 saved`, the Princess "You've unlocked Blessings!", hand on Growth → Blessing → Battle Spirit → Details → the talk, then `12:01:52 guide_id 14215 saved` (`r03-03-...` to `r03-08-...`). Units go in by **drag** from the hero strip: `12:03:17 loa.bless medal 30000 of player 1: 104000 at location 1`, Medal Rating 1200, P.ATK +48 (`r03-12-unit`). Slot: `12:03:51 slot 3 opened for 0 x item 1500 + 5000 diamonds` (`r03-15-slot`). Crystal on `throwaway-r03b-bless.db` (items 1600×20, 2000000/2000010/2000020 ×1 inserted): `12:06:35 crystal 0 -> 1`, Crystal Bonus 6%, P.ATK 50 (`r03b-03-medal`); the inserted rows were consumed. |
| 4 | Hero develop at 46: one roll, preview, confirm, stats rise | **PASS** | `throwaway-r04-develop.db` (item 2000 ×20 inserted; the heroes were already quality 53 ≥ 41). Growth → **Stars**, Power of Aries (`r04-05-...`). `12:10:16 5_2703 hero 100000 constellation 0 ...: method 1 x1, [0.0, 0.0, 0.0, 0.0] -> preview [2.0, 2.0, 20.0, 1.0]`, Cancel/OK shown (`r04-06-preview`). `12:10:30 5_2705 ... confirmed` (`r04-07-...`). Attributes before/after: HP 10023 **+20**, P.DEF 895 **+2**, M.DEF 844 **+2**, Tenacity 196 **+1** (`r04-09-attrs-compare`). |
| 5 | Demon Onslaught at 47: today's chapter, one win, the counter shows 1/2 | **PARTIAL** (win at protocol level) | `throwaway-r05-mojun.db`. Trial page 2 → Demon Onslaught → Pandora (Lv.1, "Female Immunity", Attempts Left 2/2, `r05-04-...`). The client lost twice: `12:15:17` and, after raising the skill levels and angel 47, `12:21:16 5_2731 stage 8050100 lost ..., no run used`. Protocol (`probe-r05b-mojun-win*.txt`): `12:22:07 ... won (first clear, no run used)`, which pays category 86 pet money 100 and answers `state 1, battle_times 0`; `12:22:19 ... won (one run used)`, `battle_times 1`. The client then shows **"Attempts Left: 1/2"** and difficulty Lv.2 (`r05b-02-attempts`). A first clear is free, as the panel's "First clear costs no a[ttempt]" says, so 1/2 needs two wins. |
| 6 | Radiance at 49: one star lit | **PASS** | `throwaway-r06-radiance.db` (item 2800 ×50). Angels → Idol Angel → Holy Gleam: "Tier 0 Lv.0, Next Level ATK +5, Chance 100%, Cost 1 (50)" (`r06-03-...`). `12:26:19 loa.angelglory angel 500000 radiance lit to 0/1 for 1 stones`; the panel reads Tier 0 Lv.1, ATK +5, stones 49 (`r06-04-lit`). |
| 7 | Master dungeon at 52: 9000000 won, a signet drops, equip, level up once | **PASS** | `throwaway-r07-signet.db` (`signet_essence` 500). Map tab 王者 → Eagle Watchpost (Master), signet fights 20/20 (`r07-12-stage`). `12:35:24 stage 9000000 finished ... 2 star(s), won=True`. Two signets 10103011 (visible and invisible drops) are stored with `main_attrs [{attr_type 1, 220.0}]`. Sigils → Blessing → Socket: DB `hero 100000`, part 1 "HP 220" (`r07-20-equipped`). Advance: `12:37:38 signet 1 1 level-up tries (0 diamonds), +0 -> +1`, HP 308, gold −150, essence 500 → 485 (`r07-23-levelled`). |
| 8 | Breakthrough at 54: attempts until a level | **PASS** | `throwaway-r08-breakthrough.db` (item 2100 ×300). Hero → Breakthrough tab; the green button is "Break through all at once" (auto) and the middle one is a single try. 29 single tries `12:42:45`-`12:44:28`, `8x 2100` each, score 8 → 160, then `level 1 score 0 (success)`; "Breakthrough! Power 1000 → 1000" (`r08-04-...`). Breakthrough Lv. +1, Growth Bonus 10 % on HP/P.ATK/P.DEF/M.DEF/Agility (`r08-05-lv1`). DB `breakthrough_level 1, score 0`, 68 stones left. |
| 9 | Rebirth at 55 | **PASS** | `throwaway-r09-rebirth.db`. Train → Rebirth on Mage: "Growth Bonus 0% → 10%, reset to Lv.1, cost 300000" (`r09-02-panel`). `12:47:06 loa.rebirth hero 104000 ... reborn to transmigrate level 1 for 300000 gold: level 7 xp 75`. The cell reads Lv7, 1 Rebirths, Rebirth Req 60 (`r09-03-after`). |
| 10 | Divine ruins at 57: floor 1 won, cooldown shown, chest. Artifact: start kit, equip one (guide 14000-14031) | **PARTIAL** (artifact PASS; floor finished at protocol level; no chest on floor 1) | `throwaway-r10-ruins-artifact.db` (56, xp 6 short): "Unlocks: Divine Ruins / Artifact". **Artifact:** `12:50:34 guide_id 14010`, Growth → Artifact, `12:51:12 guide_id 14020`, `artifact start kit granted` (eight artifacts, 1500100, 2 × 1500001, 50 × 1400, all as items), "Tap here to equip" → `14030` → `12:51:57 equipped artifact 1 (1502000) at position 7`, artifact power 14 (`r10-08-equipped`). The guide goes on: upgrade (`12:52:49 artifact 1 +100 xp ... level 1 -> 2`, `14070`), advance (`14080`, needs Lv.5), smelt (`12:53:59 ... stocks {1500100: 1} for [(61, 0, 250)]`, `14120`) and the shop. **Ruins:** Chapter 1 Magma Inferno, Floor 1 Guard, two teams (Power 14,642 / 29,286), Resets 0/0. Team 0 won in the client (`12:56:41`), then the panel shows **"Cooldown: 04:06"** (`r10-25-floor`). Every unit that fought then rests, and the line-up needs an angel (`LineFrame.lua:670-673`, z00304), so a five-hero, one-angel account cannot field team 1 (`r10-26-team2`). On `throwaway-r10b-ruins.db` (the floor's fight state cleared, as a reset would): team 0 won with two heroes + angel (`13:02:48`); the client refuses to start during the cooldown (logcat `cooling`); team 1 at protocol level with the three free heroes: `13:12:07 ... team 1 won ...: floor cleared, next 5000100, chest 0`, `is_draw 7`. Relaunch: "恭喜您过关! Tap a card", Free / 400 / 1000; `13:13:49 5_2543 ... turned card 0 ... [(20, 1400, 3)]` (`r10b-14-card`), then floor 2 (`r10b-15-floor2`). `5_2547` → 336008 "no chest": floor 1 has none (x07044: chests on floors 3, 6, 10). |
| 11 | Angel advance at 60 | **PASS** | `throwaway-r11-advance.db` (item 1900 ×500, gold 3,000,000). Angels → Advance → Advance All → OK: `13:16:58 loa.angeladvance angel 500000 ...: 76 advance tries, 760000 gold + 152x 1900, level 1 score 0 (success)`, "Advanced! Idol Angel+1, Power 0 → 0" (`r11-03-result`). Advance Lv.1, halos +35 %, next cost ×3 (`r11-04-panel`). |
| 12 | Relaunch and server-restart persistence | **PASS** | Same copy. Relaunch `13:18:12 login ok`. Server killed and restarted (`13:18:39` banner), `13:19:26 login ok, player id 1`, `created character` 0 (`server-restart.err.log`). `dbdiff.py db-before-restart.db db-after-restart.db`: `players`, `angels`, `items`, `hero_develop`, `signets`, `bless`, `artifacts`, `stores`, `events` identical; only the passive train settlement moved (two heroes' xp +120, `trains.cal_time/addxp`). The UI keeps Idol Angel+1 / Advance Lv.1, the worn signet (bag 1/300) and essence 485 (`r12-03-sigils`, `r12-04-advance`). |
| 13 | Both greps = 0; unanswered ids diffed against run 11 (expected: empty) | **server PASS (0); logcat FAIL (1 served + 21 discarded); ids PASS (empty)** | `grep -cE "Traceback\|ERROR"` = **0** in all 40 logs of served rows. The two `server-r05b-badpreset*.err.log` (2 each) are this run's own preset error: skill levels 40 and 25 overran `spell_info` chains (1001000 ends at 1001029, 1002000 at 1002019), so those copies were discarded and rebuilt with `maxspells.py`. Logcat `FATAL` 0 everywhere. `LUA ERROR`: **1** in `logcat-r02b.txt` (`11:56:04 battleSce...:61: attempt to index field 'role'`, mid-fight, `BattleRoleDieAction`/`BattleRoleAngelLoseAction` line 61); **21** in `logcat-r07-polluted.txt`, a session discarded because queued taps drove it (20 × `newtask/TaskB...:211 ... field 'btn'` via `MMTaskListView.lua:29` on a quest claim; 1 × `train/TrainCe...:557 ... local 'qualityVO'`). "no handler" 0 and "zero stub" 0 across all logs. Against run 11 (`5_2039`, `5_2623`): **both gone, nothing new**. |

The four watch points:

1. **The five double-reward switches arrive closed.** `probe-login.txt`: `god_switch`,
   `angel_double_switch`, `hero_double_switch`, `gold_trails_switch` and `memory_double_switch`
   all `s_time 0 e_time 0 times 1.0`; `common/elite/signet_double_switch` absent. Every login of
   the run, and the Divine Ruins screen (`NpcTowerUI.lua:682` reads `god_switch.times`), opened
   with no `LUA ERROR`.
2. **`ClientHero.signets` carries the worn ids by part.** After the equip, hero 100000 logs in
   with `signets [1, 0, 0, 0]` and the others with `[0, 0, 0, 0]`. `QueryMyselfRes.signets`
   = `[(1, 10103011, +1, equip True), (2, 10103011, +0, equip False)]` (`probe-r07-signets.txt`).
3. **`max_level` survives a rebirth.** Hero 104000 after the rebirth: `lv 7 max_level 55
   transmigrate 1` on the wire (`probe-r09-maxlevel.txt`) and `max_level 55` in the DB.
4. **The artifact notify burst.** Each `5_2541` equip sends **7 pushes at once**: 6 ×
   `5_2008` (one item change and the full stats of all five heroes) plus 1 × `5_2558`
   (`probe-r10b-artifact-burst.txt`, two equips, 7 each). The guided equip, upgrade and smelt
   in the client produced the same bursts with **0 `LUA ERROR`** and no visible stall
   (`logcat-r10-part1.txt`, 44,352 lines). The client copes at five heroes. The burst grows
   by one push per hero.

Findings (no server code was changed in this run):

1. **Store 7 cannot sell.** The client prices a store-7 slot as
   `ceil(price / item_diamond_info[store.item].diamond)` soul stones of `store.item`
   (`MysteryItemData.lua:48-54`, `LegendsUI.lua:200-206`). The server's `ClientStore` has no
   `item`, so the divisor is 0 and every price is `inf`. Diagnosis: `shop.client_store` must send
   the soul-stone entry for store 7.
2. **Store 7 has no send-away or refresh button.** `LegendsUI.lua:303-311` shows both only when
   `store.currency_refresh == true`, and the server does not set it. `5_2589` itself works.
3. **A sent-away merchant leaves at every login.** Each later login logs `merchant of store 7
   left player 1 (appeared 1795772468, stay 211)` and queues `5_2022` again, because the stay
   stays expired. Harmless in the client, but the push repeats.
4. **Signet essence is not pushed.** After the level-up the DB holds 485 but the Sigils header
   stays at 500 until the next login.
5. **Demon Onslaught's first clear is free.** `battle_times` stays 0 after the first win, matching
   the panel's "First clear costs no attempt". The plan's "1/2 after one win" needs a second win.
   The client lost both real fights against Pandora (Lv.1, "Female Immunity") with this line-up.
6. **Divine Ruins needs more units than this account has.** The units that beat a team rest
   (server 336009, client "Resting"), every line-up needs an angel, and resets are 0/0, so one
   angel means one team per floor. Not a server bug; this account is too small for the row.
7. **The rebirth panel says "reset to Lv.1", the hero lands at 7.** The server mirrors
   `RoleData:getHeroInfoAfterRebirth` (module docstring), so 7 with 75 xp is intended; the text is
   the panel's own.
8. **Power is constant.** Every hero shows Power 1000 and a line-up 1000 × heroes; the angel
   shows 0 (breakthrough and advance popups "1000 → 1000", "0 → 0"). Same as run 9 (`ability`
   is cosmetic).
9. **Method: a backgrounded tap loop leaves input queued.** After the first master fight the
   queued taps entered 11001, 11002 and elite 110000, claimed two dailies, fed a rune, used a
   train slot and bought 6 × ticket 99 for 12,000 diamonds. That copy became
   `throwaway-r07-polluted.db` and was discarded; row 7 was redone on a fresh copy. Wait for the
   `adb` processes to drain before the next tap.
10. **Untranslated / layout (client):** 法师战力加成 and 护佑突破 (blessing), 魔军难度/技能/情报/首次
    通关奖励 (demon onslaught; "Monster leaves in 16 Hours48 Pts" overlaps), 王者 (map tab),
    神器总战力 and 商店/熔炼/神器/闯关 (artifact), 恭喜您过关! and 已击败 (ruins), 加速训练/购买 (train),
    佣兵, 扫荡完成!, and the overlaps "Breakthrough S300e" and "Break Break ThrouBreakthrough Guid".

Copies and their raised values (all in `C:/tmp/loa-w3acc2/`, never served from `data/`):
`world.db` (level 8); `base.db` (migrated); `probe-login.db` (8); `throwaway-r01-store7.db` (19,
`legends_energy` 390); `throwaway-r02-herotrial.db` (40, heroes 40 at quality 53) and
`-r02b-` (stars 6); `throwaway-r03-bless.db` (44, xp 6 short; heroes 44) and `-r03b-` (crystal
items); `throwaway-r04-develop.db` (46, item 2000 ×20); `throwaway-r05-mojun.db` (47) and `-r05b-`
(angel 47, skill levels at each chain's end via `maxspells.py`); `throwaway-r06-radiance.db` (49,
item 2800 ×50); `throwaway-r07-signet.db` (52, essence 500) and the discarded
`throwaway-r07-polluted.db`; `throwaway-r08-breakthrough.db` (54, item 2100 ×300);
`throwaway-r09-rebirth.db` (55); `throwaway-r10-ruins-artifact.db` (56, xp 6 short) and `-r10b-`
(the floor's fight state cleared); `throwaway-r11-advance.db` (60, item 1900 ×500, gold 3,000,000).

Logs and DB copies (not in the repo): `C:/tmp/loa-w3acc2/server-*.{err,out}.log`, `logcat-*.txt`,
`probe-*.txt`, `db-after-*.db`, `db-before-relaunch.db`, `db-before-restart.db`,
`db-after-restart.db`, the `QA-DELETE-ME-*.txt` markers, and the helpers `h.sh`, `start.sh`,
`stop.sh`, `switch.sh`, `save.sh`, `snap.py`, `tapper.sh`, `throwaway_server.py`, `mk.py`,
`maxspells.py`, `probe.py`, `cfgq.py`, `dbdiff.py`. Frames:
`docs/screens/en-2026-11-27-acc-w3-2/r<NN>-...` (121 frames, JPEG q85; not committed with this
write-up).

### Run 14 (27-11-2026): the run-13 fixes in the client

Same AVD `LOA_API30` (run 13's repaired config, app still installed), same APK. Server code:
`master` HEAD **`9a84450`** at the start (fixes `96b82c6`, `7747458`, `4d54430`, `dbba839`,
`41ee603`, `dbd0e26`, `9a5143b`; tests `273a853`). Rows 1 and 2 (`14:43`-`14:50`) were served
from the repo root; `git status` at `14:54` showed only another agent's uncommitted
`server/modules/godtower.py` and its test, so store, signet and login code were `9a84450`'s.
From `14:56` on every row was served from a fixed export, `git archive 9a84450` into
`C:/tmp/loa-run14/srv/`, whose `settings.toml` points `stock_dir`/`english_dir` at the repo's
`.stock` and `data/en` by absolute path (no junctions). `master` moved to `e05dff5` during the
run (Wave 4 Phase A); none of that was served. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `14:41` and the same at `15:26`; every row ran on a
copy in `C:/tmp/loa-run14/`. Single deliberate taps outside fights. The fight tap loop ran
bounded and the next tap waited for the `adb` queue to drain. No row was lost to stray input.

**Outcome: rows 1-6 pass, with two new store-7 findings (a relaunch during a stay makes the shop
loop, and "Send away" leaves the stall standing until the next query). Row 7 diagnoses the Demon
Onslaught loss: this five-hero account is under-powered against Pandora, and her 60 % female
immunity cuts its damage by about 37 %. A two-man line-up loses faster. Server
`Traceback|ERROR` 0, no unanswered id, logcat 1 `LUA ERROR` (the city background swap at 15:00).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Store 7 appears and sells | **PASS** | `throwaway-r1-store7.db` (19, `legends_energy` 390; items 209000 and 104000 raised to 20 each). Two sweeps: `14:45:07 merchant of store 7 appeared ... after 402 energy (stay 3600)`; she picked `legends_item 104000`. The stall bubble reads "Today I want **Soul Stone (Mage)**. Hand it over!". The shop draws whole prices 10 / 257 / 255 / 10 / 29 / 10 with the Mage stone as icon and counter "x20", plus **Refresh** and **Dismiss Herald**. Buy: "Buy 5 Hela soul stones for 10" → `14:46:46 bought merchandise 700830 (store 7 slot 0) for 10 in 104000`, counter x10, slot "Sold", DB 104000 20 → 10, item 303000 ×5 arrived; the Bag shows the stone at 10. Too few: the client floats "you don't have enough Soul Stones!" and sends nothing. At protocol level `5_2135 {7, index 1}` answers 327942 (`252 x 104000, have 10`), nothing charged. The client's drawn order differs from the server's slot order, but each slot's price matches its item (e.g. Sword Spirit Sigil 70,400 → 252). | `r1-02-city`, `r1-03-shop`, `r1-04-buypanel`, `r1-05-bought`, `r1-06-tooffew`, `r3c-05-bag`, `probe-r1-refusal.txt` |
| 2 | Refresh | **PASS** | "Spend 100 Diamonds to refresh?" (`refresh_cost` step 1, type 9) → `14:47:45 store 7 refreshed (refresh 1 today)`. All six goods changed (700400, 800440, 800160, 700345, 700910, 700980), the stone stays 104000 (counter x10), diamonds 17,488 → 17,388. | `r2-01-refresh-ask`, `r2-02-refreshed` |
| 3 | Send away; next login quiet; a later appearance picks again and sells | **PASS, with finding 2** | `throwaway-r3-sendaway.db` (r1's end, store-7 counters cleared, energy 390). `14:57:43` appeared (stone 104000). Dismiss Herald → "Send the Herald away?" → OK → `14:59:00 celestial merchant sent away`. The bubble goes, but **the stall stays** until the next `5_2129`. A tap on her: `14:59:45 merchant of store 7 left ... (stay 77)`, refused 329986 with `5_2022`, and she walks off. Next login (relaunch): no notice, and the server log still holds that **one** "left" line. Later appearance on `throwaway-r3c-reappear.db` (`legends_shown` 0, energy 390): `15:03:32` appeared, `legends_item` **209000**, "Today I want Soul Stone (Astral Hunter)", counter x20 → `15:04:41 bought merchandise 700660 ... for 10 in 209000`, 20 → 10. | `r3-02-city` to `r3-09-next-login`, `r3c-02-city`, `r3c-03-shop`, `r3c-04-bought` |
| 4 | Signet level-up on a worn signet | **PASS** | `throwaway-r4-signet.db` (run 13's row-7 end: signet 1 worn by 100000 at +1, essence 485). Advance → `15:07:32 signet 1 1 level-up tries ..., +1 -> +2`. Four screencaps right after the tap all show essence **455** (485 − 30), gold 1,311,746, "+2 Blessing (1)-Fine", HP 396 and the new sub-stat Crit 60. No frame shows the old level. The mark reads HP 396 / Crit 60; DB `level 2`, essence 455. `LUA ERROR` 0. | `r4-03-advance-panel`, `r4-04-flick1` to `-4`, `r4-05-slot`, `r4-06-slot-detail` |
| 5 | Signet decompose | **PASS** | The bag signet (+0, HP 220) → Dismantle "to obtain 50" → OK → `15:08:54 decomposed signets [2] for 50 essence, 0 gold`. The first frame after the tap already reads **505** while the Rewards panel opens; DB 505. | `r5-01-detail`, `r5-02`, `r5-03-after1`, `-2` |
| 6 | Regression | **PASS** | Same copy. 10012: `15:10:08 finished ... 3 star(s), won=True`. Relaunch `login ok`; server killed and restarted (`15:11:42` banner), `15:12:28 login ok`, `created character` 0. `dbdiff.py` before/after the restart: `players`, `signets`, `bless`, `hero_develop`, `items` identical; only the passive train settlement moved. `grep -cE "Traceback\|ERROR"` = **0** in all 18 server logs. Logcat (12 captures) `FATAL` 0, `LUA ERROR` **1** (finding 3). "no handler" 0 and "zero stub" 0: the unanswered list is empty, **as in run 13**. | `r6-01-victory`, `r6-02-relaunch`, `r6-03-after-restart`, `server-restart.err.log` |
| 7 | Demon Onslaught diagnosis | **diagnosed (no fix)** | See the paragraph below. All-male rerun: `15:24:10 5_2731 stage 8050100 lost`. | `r7-01-lineup`, `r7-02-allmale`, `r7c-01-pandora`, `r7c-02-lineup`, `r7c-03-result`, `probe-r7-units.txt` |

**Row 7, why Pandora wins.** Stage 8050100 ("Demon Onslaught Week 5 Difficulty 1") is a single
unit, `npc_group_info` 8050100 → npc **80501001 Pandora1**: level 47, star 5, quality 44,
`max_hp` **81,811**, power/magic **1,630**, defence 531, magic defence 500, agility 224, crit 236.
Its skill0 10500000 "Calamity Hellfire" hits all and cuts DEF and Toughness by 30 % for 2 turns.
Its skill3 10503000 carries buff 10503000 "Female Immunity" (`effect_type 19`, args 4/1/0.4/1/2),
which the stock row describes as "Immune to 60% of damage from female Heroes"
(`magic_army_recommand_info` 8050100 desc0). `BattleUnit.lua:1272-1277` lowers damage from a
`GENDER_WOMAN` attacker by the target's `additional[112].scale`; how effect 19 fills slot 112 was
not traced. The recommended heroes are 315000, 206000, 200000, 203000, 101000 and 309000; this
account owns none of them. Run 13's preset copy (`throwaway-r7-mojun.db` = run 13's `r05b`,
heroes 47 at quality 53, star 6, skills at chain end, angel 47) sends these units (probe, `unit`):

| Hero | Gender | max_hp | power = magic | defence | `unit − base_unit` |
|---|---|---|---|---|---|
| 100000 Rose Knight | male | 10,219 | 1,473 | 912 | +20 HP, +2 DEF, +2 MDEF, +1 Tenacity (hero develop) |
| 104000 Mage | female | 10,143 | 1,735 | 642 | +130 HP, +56 ATK/MAG, +50 Agility, +25 Hit/Crit (Demon Blade medal + gear) |
| 210000 Jungle Ranger | female | 10,128 | 1,742 | 627 | gear only |
| 209000 Astral Hunter | male | 10,359 | 1,715 | 613 | gear only |
| 202000 Imperial Sentinel | female | 9,736 | 1,536 | 734 | none |

Every Wave 3 source this copy holds reaches the unit: develop on 100000, the mage medal on the
only mage. No signet, breakthrough, rebirth or artifact rows exist on it, so none is missing.
The angel reads `ability 0`. Five heroes bring 50,585 HP and an attack sum of 8,201, but the three
women lose 60 %, so the effective sum is 1,473 + 1,715 + 0.4 × 5,013 ≈ **5,193 (−37 %)** against
81,811 HP. Meanwhile Pandora's 1,630 hits all five behind 30 % less DEF. That line-up lost in 72 s
and 63 s in run 13. The two-man line-up (Rose Knight + Astral Hunter + Idol Angel, on
`throwaway-r7c-allmale-d1.db` with the Demon Onslaught `levels` row and `mojun_times` cleared)
brings 20,578 HP and 3,188 attack at full damage and **lost in 42 s** (`15:23:28`-`15:24:10`). A
first try on `r7b` met difficulty 2 instead: run 13 had cleared Lv.1 at protocol level, so the
copy faced 8050200, Pandora2 (level 55, 139,702 HP, ATK 3,113, DEF 907), and lost in 31 s. So the
loss is not a server defect: the units carry their bonuses and the enemy is the client's own
table row. The presets are already beyond a realistic level-47 account (quality 53, star 6, max
skills). An honest level-47 roster with these five heroes would be weaker still and lose. Winning
needs the stage's design answer: enough strong **male** heroes, which the recommended list points
to, and this account does not have.

Findings (no server code was changed in this run):

1. **A relaunch during a store-7 stay makes the Divine Shop loop.** After the relaunch at
   `14:48` (r1 copy) one tap on the stall opened and closed LegendsUI **166 times in 36 s**
   (`14:50:08`-`14:50:44`, `logcat-r3-loop.txt`), each cycle sending `5_2129 {7, 1}` twice, and the
   shop was never usable. Cause, read from the client: `g_roleData.legendsStayTime/AppearTime` are
   set only by a `5_2020` push (`RPGGame.lua:901-903`). After a relaunch they are 0, so
   `LegendsUI:updateStayTime` (`LegendsUI.lua:343-361`) sees the stay as over and calls
   `legendsShouldGoCall` (query + close). The server answers with the live store, and the `5_2130`
   listener's `legendsStayTime == 0` branch (`FunctionType.lua:619-627`) opens LegendsUI again.
   Store 2 avoids this because `MysteryUI.lua:272` also takes the stay from `5_2130`. Diagnosis:
   during a live stay the server must re-send `5_2020 {store 7, onEnergyCost false}` at login
   (it sends it only at the appearance).
2. **"Send away" leaves the stall standing.** `5_2589` ends the stay, but no `5_2022` follows, so
   the stall (drawn from the client's `shenIsCome` flag) stays until the next `5_2129` is refused.
   Here that was a tap on her 45 s later. Diagnosis: queue `5_2022 {store 7}` with the empty
   `5_2589` answer.
3. **City background swap at 15:00:** `MainScene...:1040: error in function 'setDisplayFrame'.
   argument #2 is 'string'; 'CCSpriteFrame' expected` in `changeBgHdr`, when the city turned to its
   evening backdrop (`logcat-r3-part1.txt`). Client-side, not tied to a server message; possibly a
   regenerated `data/en` image missing from a sprite sheet (not checked).
4. The "merchant left" log fired once more, on `r4` (`15:06:14`), the first login of run 13's
   copy, whose merchant had been sent away under the old code. That copy's relaunch and restart
   logged none.
5. Stone pick: two appearances on the same account picked 104000, then 209000, among the owned
   stones (the bought Hela 303000 was a third candidate the second time).

Copies (all in `C:/tmp/loa-run14/`, never served from `data/`): `world.db`, `base.db` (run 13's);
`throwaway-r1-store7.db` (19, energy 390, items.id 16 entry 209000 +2 and items.id 40 entry
104000 +14, both raised, not inserted, marker `QA-DELETE-ME-throwaway-r1-store7.txt`;
`r3-sendaway` and `r3c-reappear` inherit them); `throwaway-r3-sendaway.db` and
`throwaway-r3c-reappear.db` (store-7 counters cleared); `throwaway-r4-signet.db` (run 13's
`throwaway-r07-signet.db`); `throwaway-r7-mojun.db` (run 13's `r05b`), `-r7b-allmale` and
`-r7c-allmale-d1` (Demon Onslaught progress cleared). No row was inserted. Logs:
`server-*.{err,out}.log`, `logcat-*.txt`, `probe-*.txt`, `db-after-*.db`,
`db-before/after-restart.db`. Helpers as run 13, plus `findid.py` and the export `srv/`. Frames:
`docs/screens/en-2026-11-27-run14/` (42 frames, JPEG q85).

### Run 15 (27-11-2026): Wave 4 systems in the client

Same AVD `LOA_API30` (cold boot `-no-snapshot-load`, qemu pid 42760, app already installed),
same APK. Server code: `master` HEAD **`662342e`**, served from a fixed export
(`git archive 662342e` into `C:/tmp/loa-run15/srv/`, `settings.toml` pointing at the repo's
`.stock` and `data/en` by absolute path, no junctions) by run 8's `throwaway_server.py`. The one
temporary code change of this run (an explicit empty `5_2169` answer, item B4) was made in that
export's `server/modules/player.py` only, served once (`server-s5-patched`), and reverted by
re-extracting the file from `662342e`; the repo's `git diff --stat` is empty. `data/player.db`
SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `17:43` and the same at `19:01`; every
row ran on a copy in `C:/tmp/loa-run15/`. The rows ran from `17:46` to `19:00`. Single
deliberate taps outside fights; the three fight tap loops ran in the foreground, bounded, so
the `adb` queue was empty before the next tap. No row was lost to stray input. The store rows
start from run 14's `throwaway-r3c-reappear.db`; the Wave 4 rows from run 13's
`throwaway-r11-advance.db` (level 60), migrated by `db.connect` into `base.db`.

**Outcome: 16 of the 17 rows run pass; row 13 (catacombs) is partial, because the client won
the first fight and lost the second, and the rest of floor 1 and floor 2 were won at
protocol level before a real sweep in the client. Every B and C item was seen except the
catacomb early-finish price, which the client never offered. Two new findings matter: a
refused purchase in stores 3 and 11 shows "Purchase successful" and a Sold stamp in the
client, and the chronicles screens hit a `serverGetAlertAry` nil error 5 times because the
server never sends a red-point notify. Server `Traceback|ERROR` 0 in all 11 logs; the only
unanswered id is `5_2169`, which the zero stub already answers with an empty list without a
crash; logcat 6 `LUA ERROR` (1 client race at send-away, 5 in chronicles).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Store 7 sells one slot, is sent away, a later login is quiet | **PASS** | `throwaway-s1-store7.db` (19, `legends_energy` 390, store-7 state cleared). Two sweeps at protocol level with the app stopped: `17:46:28 merchant of store 7 appeared ... (stay 3600)`. Then the client: "Divine Shop", Time Left 00:58:32, stone counter x10, Refresh and Dismiss Herald. Buy "Soul Stone (Guardian) ×5 for 10" → `17:48:23 bought merchandise 700170 (store 7 slot 1) for 10 in 209000`, counter x0, slot Sold. Dismiss Herald → OK → `17:48:45 celestial merchant sent away` and in the same second `merchant of store 7 left ...`. The merchant walks off at once. Relaunch at `17:50`: no second "left" line, no `5_2020`. | `s1-02-shop`, `s1-03-buypanel`, `s1-04-bought`, `s1-06-after-dismiss`, `s1-07-gone`, `s1-08-relaunch`, `server-s1.err.log` |
| 2 | Signet essence header right after a level-up | **PASS** (quick re-check) | `throwaway-r72c-angels.db`. Sigils → Rose Knight → Blessing (1) +1 → Advance → `19:00:24 signet 1 1 level-up tries ..., +1 -> +2`. The header reads 455 (485 − 30) in the first frame, HP 396. | `r02-02`, `r02-04-after` |
| 3 | Four parts of one signet set show the set (A4) | **PASS** | `throwaway-s6-sets.db` (base + three bag signets 10103012/13/14, QA rows 99901-99903). Socketed parts 2, 3, 4 on Rose Knight (part 1 was worn). The Mark panel reads **"Set: Blessing, 4-Piece Set: HP +5%"**, HP 528. DB: the four signets on hero 100000. | `s6-03-detail`, `s6-06-set` |
| 4 | Two artifacts of one set: set line and add popup (A5) | **PASS** | Same copy, items 1513700 and 1513600 (Fire Sprite Necklace and Ring, QA rows). `18:07:34 equipped artifact 4 (1513700) at position 2`, `18:07:49 equipped artifact 5 (1513600) at position 3`. On the second equip the float reads "HP +35, P.ATK +28, Agility +4", and the Set Skill box shows **"Blaze Set+0 [2-Piece]: All heroes ATK +46, plus 0.36% of total ATK"**. Artifact power 44 → 67 → 90. | `s6-07-art-slot`, `s6-08-equip1`, `s6-09-equip2-popup`, `s6-10-set-line` |
| 5 | Hero power | **skipped** (A6 did not run) | | |
| 6 | Profile: avatar, free rename, second rename 1000 diamonds | **PASS** | `throwaway-s4-arena-profile.db` (base). Change Avatar → Rose Knight → close: `18:00:08 changed the head to 100000 (type 2)`. Change Name "First rename is free" → "QAone" → `18:00:55 renamed 'stefan' -> 'QAone' for 0 diamonds`. Second Change Name: **"This rename costs 1000"** (cancelled). After a relaunch (s5) the head is still Rose Knight. | `s4-06-avatar-chosen`, `s4-07-avatar-changed`, `s4-08-rename-panel`, `s4-10-renamed`, `s4-11-second-rename`, `s5-01-patched-panel` |
| 7 | Upgrade soul, one step, stats rise | **PASS** | `throwaway-r72-wave4.db` (72, heroes 72, items below). The panel opens from the **Ascend** button (h20006 升灵 is translated "Ascend", `RoleUpStarPanel.lua:233-260`). Rose Knight holds 0 of its stones ("X1 (0)"); Astral Hunter holds 18: 升级 → `18:24:01 hero 209000 upgrade soul (1, 0) -> (1, 1) for {209000: 1}`, panel Lv.1 "HP +1000", cost counter 18 → 17. The hero's Attributes tab was not opened. | `r07-04-panel`, `r07-05-hunter`, `r07-06-up` |
| 8 | Divine soul: pray, call-up, equip, `god_soul_ability` | **PASS** (ability 0 by design) | Six prays `18:19:47`-`18:20:14` (towers 1→2→1→2→3→1; three souls 3000, 5100, 1200), gold 20,000,000 → 19,928,000. Summon ×1 (one coupon): `18:20:34 called up x1 for 1 coupons: souls [], tower 4`; the panel lights tower 4, Summon greys, **no `LUA ERROR`**. Hero → Jungle Ranger slot 1 → ATK Divine Soul → Equip: `18:21:06 soul 3 on hero 210000 position 1`. 神魂战力 reads **0** (`godsoul.py:135`, A6 skipped). | `r08-02-pray`, `r08-03-prays`, `r08-04-summon`, `r08-05-callup1`, `r08-08-equipped` |
| 9 | Chronicles at 64: guide, one stage, one star, one box | **PASS** (guide ids differ) | `throwaway-r09-memory.db` (63, xp 6 short). A Death Mine sweep levels to 64: "Unlocks: Hero Chronicles / Hero Awakening", `18:10:20 guide_id 14302 saved` (14301 is never saved), the Princess and the hand lead to Trial → Hero Chronicles (`18:10:59 guide_id 14304`). Chapter 1, group 1 Easy, auto: `18:13:36 5_2691 stage 7010100 group 0 won ... prizes [(20, 3000000, 2), (20, 1700, 1)]`. The page reads **"Obtained: ★x1"** and **"Challenges: 4/5"**. Groups 2 and 3 Easy won (`18:15:27`, `18:16:19`), chest bar 3/24, the 3-star box Claim → `18:17:05 opened box 0 of book 1: [(20, 1700, 30), (20, 3000000, 10)]`. 5 `LUA ERROR` (finding 3). | `r09-04-swept` to `r09-07-chron`, `r09-17-result`, `r09-21-chapter`, `r09-22-attempts`, `r09-27-3stars`, `r09-28-chest`, `r09-29-claimed` |
| 10 | Awakening: one step, skill shown, survives a relaunch | **PASS** | Rose Knight (71+, Purple, 3-star): `18:22:20 awakened to idx 1 (100010) ... and 33000 gold`, "Awaken Lv.1 1-Star". On `throwaway-r72b-more.db` (items for idx 1-5 raised) five more steps `18:47:36`-`18:47:55` to idx 6 (100060), "Awaken Lv.2 0-Star". Skills tab in the same session: **"Power of the Rose Lv.1"** (next level at "Awaken Lv.3 0-Star"). After the relaunch to `r72c` (`18:49`) the skill is still Lv.1 (94a8df4). The model is unchanged (first model at idx 18). | `r10-03-awaken`, `r10-04-step1`, `r10-05-idx6`, `r10-07-skills-bottom`, `r10-08-relaunch-skill` |
| 11 | Assistant: gold-trial run logged; hero trials once | **PASS** | Gold trial had no manual run today ("Clear manually first"); an auto fight was refused (`18:34:21 5_2215 auto fight ... refused 330245: no manual run on record`); a manual fight: `18:36:01 run 1: damage 278228`. Assistant → Gold Trial (250405 damage, 442925 gold shown) → Start All: `18:37:44 5_2773 gold trial: 1 run(s) at 250405 damage, 712925 gold (ladder claimed)`. Log tab: "You challenged today's Gold BOSS 1 times, Total dealt 250405 Damage", 712,925 gold. Hero trials (Friday: mage only): on `r72` the day's 3 runs were used ("No attempts left" in the log tab). On `r72b` (`herotrials_fs` 0, cooldown 0): `18:46:39` one win, then the second run refused by the 60 s cooldown (333314) as designed; log tab **"You challenged Mage Academy-Difficulty ... Rewards obtained"** with the four prizes. | `r11-11-gold`, `r11-15-start`, `r11-25-goldend`, `r11-26-goldcfg`, `r11-27-log`, `r11-30-cfg`, `r11-31-log` |
| 12 | Divinity at 66: one star | **PASS** | Growth → Divinity → 添加英雄 → Rose Knight: "Frost Lv.0", Current Stats HP/P.DEF/M.DEF/ATK **+1**, cost 10 crystals (500) and 6000 gold. Star Up → `18:24:59 hero 100000 godhead 0 (0, 0) -> (0, 1) ... 6000 gold, 10x 2300`; first star lit, crystals 490. | `r12-03-hero`, `r12-04-star` |
| 13 | Catacombs: floor 1 (three fights), rewards, sweep after floor 2 | **PARTIAL** | Opponents show their kill buffs (DR +20 % first turns, DMG +9 %, Initial Rage +200 / DR). Fight 1 in the client: `18:39:04 5_2839 stage 10001010 started ..., buffs []`, won `18:39:36`. All five heroes and the one angel then rest ("Resting", "You haven't deployed an Angel yet"). On `r72b`/`r72c` (10 heroes and 2 angels added) fight 2: `buffs [100000007]`, "Damage Blocked 928/956" floats over the heroes, **lost** at `18:53:08` (the added heroes have skill level 1). Fights 2-3 and floor 2 at protocol level (`probe-r13-floor1*.txt`, `probe-r13-floor2.txt`): buffs grow to `[100000007, 100000003]`, `floor 1 cleared (first)`, `floor 2 cleared (first)`. Client: Next Floor 3, Sweep → "Sweep starting from Floor 1" → `18:55:57 5_2831 swept floors 1-2, cooling until ...597`; the Rewards popup comes at once (Gold 4100, Catacombs Token 20, Rune Engraving Stone 4, Divinity Crystal 18), Sweeps Left 0. | `r13-03`, `r13-06`, `r13-13-float`, `r13-14-lineup`, `r13-15-fight2-start`, `r13-16`, `r13-20-cat-floor3`, `r13-22-sweeping`, `r13-23-after-sweep` |
| 14 | Rune engraving: one step, rune values rise by `add_rate` | **PASS** | Rose Knight had no runes, so the HP rune was charged first (`18:29:23 rune 0 op 1: level 0 -> 2, rune_val 10`; HP 120). 刻印 → Engrave: `18:29:42 1 engraving steps, 10x 2400, ... level 0 score 16`. Engrave All: `18:29:56 7 engraving steps, 70x 2400, ... level 1 score 12`; the panel reads "Engrave Lv.1, Rune Stat Bonus **4%**", **HP 120 → 125**. | `r14-03-seal`, `r14-06-charged`, `r14-08-seal-after`, `r14-09-engrave-all` |
| 15 | Star soul: idx 0 levelled, idx 1 unlocked | **PASS** | Astral Hunter: Upgrade ×4 (`18:25:53`-`18:26:20`, idx 0 to level 5 for 2/2/3/3 stones). ATK Star Soul "Cost 10", Unlock → "Each hero may choose only one Star Soul path" → `18:26:42 star soul 1 unlocked for 10x 2700`, counter 490 → 480. Reset: **"Spend 0 Diamonds ... (Each hero can reset for free 1 times)"** → `18:27:02 star souls reset (1), 0 diamonds, 20x 2700 back`, Rewards 20 stones, diamonds 50,000. | `r15-01-starsoul`, `r15-04-before-unlock`, `r15-05-unlocked`, `r15-06-reset-ask`, `r15-07-reset` |
| 16 | Divine beast: activate, one star | **PASS** | Shadow Wolf 60/30 → Activate → `18:27:35 activated beast 1000 for {8010000: 30}`, "You obtained a new Divine Beast", Bonus Power 900. Star Up → `18:27:49 raised beast 1000 to star 1 for {8010000: 20, 3000: 120}`, 升星成功 "战力 900 → 1080". | `r16-01-pet`, `r16-02-activated`, `r16-03-star` |
| 17 | Relaunch and server restart | **PASS** | `r72c`: app stopped, `db-before-restart.db`, server killed and restarted (`18:56:30` banner), relaunch, `db-after-restart.db`. `dbdiff.py`: `god_souls`, `memory_chapters`, `memory_boxes`, `godhood`, `star_souls`, `pets`, `helper_configs`, `helper_logs`, `hero_trial_clears`, `items`, `angels`, `runes`, `signets`, `artifacts` identical; only `players.energy_at` and the passive train settlement moved. The awakened skill survives the relaunch (row 10). | `r17-01-after-restart`, `server-restart.err.log` |
| 18 | Greps, logcat, unanswered ids | **server PASS (0); logcat 6; ids: `5_2169` only** | `grep -cE "Traceback\|ERROR"` = **0** in all 11 server logs. Logcat (17 captures) `FATAL` 0, `LUA ERROR` **6**: 1 in `logcat-s1-part1.txt` (finding 4), 5 in `logcat-r09-end.txt` (finding 3). The `r72` capture starts at `18:19`, after its login (cleared by hand). "no handler" once: `5_2169 QueryAvatarListReq, answering a zero stub` (`server-s4`), the deliberate gap of B4. Against run 13 (empty) the list gains `5_2169` only because this run opened the avatar panel. | the logs above |

**B items.**

1. **e279615, relaunch during a store-7 stay: PASS.** The merchant appeared while the app was
   stopped; the client then logged in (`17:47:16 merchant of store 7 still in town ...: 5_2020
   re-sent`), tapping her opened the Divine Shop with the right time left (00:58:32), and it
   stayed open: no loop. Logcat shows 5 lines mentioning Legends in the whole session against
   run 14's 166 cycles (`s1-01-login`, `s1-02-shop`).
2. **06f4c69, "Send away" answers with one leave notice: PASS.** The `5_2589` and the
   `left player 1` line carry the same second (`17:48:45`); the stall walks off at once
   (run 14: it stood until the next query). After the relaunch the server log still holds one
   "left" line and no new `5_2020` (`s1-06`, `s1-07`, `s1-08`).
3. **`5_2020` at login for a VIP-permanent store 2: PASS.** `throwaway-s2-store2vip.db` (VIP 14,
   `mystery_energy` 600): `17:51:02 merchant of store 2 appeared ... (stay 0)`. At the next
   login `17:51:49 merchant of store 2 still in town ...: 5_2020 re-sent`. The stall stands in
   the city; the shop opens with "Next auto-refresh: Today 21:00" and no time left, after the
   merchant's sell-your-junk offer (`17:52:43 sold all junk [(1050, 12)] for 6000 gold`)
   (`s2-01-city`, `s2-02-shop`, `s2-03-shop-open`).
4. **`5_2169` (avatar list): no crash either way.** Unregistered, the server does not leave it
   unanswered: `18:00 no handler for 5_2169 QueryAvatarListReq, answering a zero stub`, and
   `stub_response` (`server/net/server.py:68-79`) sends an empty `QueryAvatarListRes` (`b''`).
   The panel opens with System, Hero and Angel avatars and no fourth section; `LUA ERROR` 0
   (`s4-04`, `s4-05`). With the temporary handler (export only, `RUN15 patch: 5_2169 answered
   with an empty avatar list`): the same bytes (`b''`, checked in Python), the same panel, and a
   second open from the cached list too; `LUA ERROR` 0 (`s5-01-patched-panel`,
   `s5-02-patched-reopen`). The empty list reaches `GruopInfoCtr.lua:162-181` as an empty
   table with `showNum` 0, and `GroupInfoHeadRenderPanel.lua:51` was not reached.
5. **Stores 3 and 11 refused purchases.** Store 3 (Arena Shop): all 128 merchandise rows ask for
   price type **51** (arena coins). With 0 coins the client refuses by itself ("Arena Coins
   Insufficient", nothing sent, `s3-04`). With `arena_point` 1000 (`throwaway-s4-...`) it sends
   the buy: `17:58:54 merchandise 300180 price_type 51 is not tracked in Wave 1; refused` →
   `BuyMerchandiseRes refused 327681`, and the client shows **"Purchase successful" and a Sold
   stamp**, coins still 1,000 (`s4-02-arena-refused`). Store 11 (Artifact Shop, Growth →
   Artifact → 商店): 716 rows, **618 with price type 61** (the smelt currency, header 250) and
   98 with diamonds (type 9). Buying "Artifact Advance Stone ×20 for 160" (type 61):
   `17:56:19 merchandise 1105590 price_type 61 ... refused 327681`, again "Purchase
   successful" and Sold, the counter still 250 (finding 1;
   `s3-07-artshop`, `s3-08-artbuy`, `s3-09-artrefused`).

**C items.**

- **godsoul:** a single call-up gives no soul, moves to tower 4 and raises no Lua error (row 8).
  The empty repeated fields arrive as nil and the client takes the "tower 4" branch.
- **godhood:** the panel shows the values as plain numbers ("HP: +1", no "%"), the server adds
  them flat (`godhood.py:149-176`). `hero_godhood_info` idx 0 holds 1 for every property up to
  level 8 and 5/1/1/1 at level 9 star 8, so the bonus is negligible on a 10k-HP hero. Whether
  the stock game meant a percentage cannot be told from the client: it only prints the number
  (`GodheadInfoPanel.lua:189-200`).
- **devilpalace:** the buffs reach the fight: the start answer lists the won stages' buffs per
  fielded hero, and in fight 2 the client floats "Damage Blocked" on the heroes (DR +20 % of
  stage 1). **The early-finish price was not seen:** the client shows the sweep's rewards at
  once and never shows a running sweep; the server's cooldown was 2 × `DEVIL_BUY_CLEAN_TIME`
  = 40 s and had run out before the relaunch (`5_2827` type 0; a probe `5_2833` was refused
  338142 "no sweep is cooling"). No diamonds were charged (50,240 before and after).
- **awaken:** the new skill is listed in the same session right after the step, and after a
  relaunch it is still there (row 10).
- **starsoul:** unlocking idx 1 costs 10 stones in the client too; the first reset is free and
  refunds the 20 stones (row 15).
- **memory:** the chapter star count lights per won group (x1, then x3), and the group shows
  "Challenges: 4/5" after one win (row 9).

Findings (no server code was changed in this run):

1. **A refused purchase shows "Purchase successful".** Stores 3 (price type 51) and 11 (type 61)
   are refused with 327681 (`shop.py:355-360`, `SHORT_STATUS` lacks 51 and 61), but the
   `5_2136` listener (`AllShopUI.lua:911-960`) never reads a status: it floats d00171 购买成功
   and stamps the slot Sold. Nothing is charged or granted, so client and server disagree
   until the shop is queried again. Store 3 needs an arena (Wave 5); store 11's type 61 is the
   artifact smelt currency, which the server already tracks (`players.artifact_smelt`), so the
   Artifact Shop could sell now.
2. **`5_2169` is safe to answer empty.** The zero stub already does so without a crash; a
   registered handler would send the same bytes and stop the "no handler" line. Decision for
   the owner (9b409b4 left it open).
3. **Chronicles: `RecallLevelListUI.lua:272` and `RecallAwardList…:79` index
   `serverGetAlertAry` (nil), 5 times** (each win and the box claim). The array is created only
   by `GameBtnDataManager:updateBtnDataHdr` (`GameBtnDataManager.lua:42-54`), which runs when a
   `5_2008` notify with ident 10 (`NOTIFICATION_RED_POINT`, `RoleData.lua:28, 273-277`)
   arrives (`GameToolsBtnPanel.lua:634-644`). The server never sends one (`5_2039` has no Res,
   `player.py:358-366`). The screens kept working (stars, attempts, the box). Suspected fix: one
   red-point notify at login.
4. **Send-away during the merchant's speech bubble: `GameSceneOtherPanel.lua:471` 'chatTxt1'
   nil** (`17:48:55`, ten seconds after the bubble). The bubble's 10 s removal timer
   (`legendsChatHandle`, `:466-480`) is not cancelled by `legendsLeaveChatShow` (`:364-380`),
   which already removed the labels. A stock client race; the server cannot avoid it except by
   timing.
5. **Guide 14301 is never saved:** the level-up to 64 saves 14302 directly, the chronicles
   screen then 14304. The guided path itself (Princess, hand on Trial and Hero Chronicles) ran.
6. **Catacombs need one angel per fight.** Every line-up needs an angel and each fight rests
   its units (a loss rests none), so a one-angel account clears one stage per floor, the same
   rule as Divine Ruins (run 13 finding 6). With added angels the client still lost fight 2,
   on heroes at skill level 1.
7. **The catacomb sweep never shows its timer.** It pays at once and the server's cooldown
   (20 s per floor) is short; the early-finish button (`5_2833`) was not reachable in the
   client. Not a defect as such; the C doubt stays open.
8. **`god_soul_ability` shows 0** (神魂战力: 0) by design while A6 is skipped
   (`godsoul.py:135`).
9. **Old sent-away state:** the first login of each copy built from run 13's world logs one
   `merchant of store 7 left player 1 (appeared 1795772468, stay 211)` (s3, s6), as in run 14
   finding 4. Harmless.
10. **Untranslated / layout (client):** 神秘商店 (store 2 title), 神器总战力, 商店/熔炼/神器/闯关,
    规则, 神魂战力, 我的神魂, 添加英雄 (Divinity and Runes), 刻印, 升级 and 泛泛之交 (upgrade
    soul), 获取途径, 升星成功/战力 (beast), 未达成 (chronicles chest), 已击败, 佣兵,
    战士斗场/法师学院/射手丛林, the gold-trial Princess bubble, 声音设置/推送设置/礼包兑换; the
    assistant's hero-trial "Difficulty" picker shows no number; "Owne0pcs" overlaps in the
    buy panels.

Copies (all in `C:/tmp/loa-run15/`, never served from `data/`; each `prep-*.db` is the
prepared state before the client touched it): `base.db` (run 13's `r11-advance`, migrated);
`throwaway-s1-store7.db` (run 14's `r3c`, store-7 state cleared, energy 120);
`-s2-store2vip.db` (s1's end, VIP 14, `mystery_energy` 600); `-s3-stores.db` (base);
`-s4-arena-profile.db` (base, `arena_point` 1000); `-s5-avatarpatch.db` (s4's end);
`-s6-sets.db` (base + signets 99901-99903 and items 1513700/1513600); `-r09-memory.db` (63,
xp 6 short); `-r72-wave4.db` (r09's end, 72, heroes 72, gold 20 M, diamonds 50 k, items 2500
×20, 2700/2300/2400 ×500, 2600 ×100, 8010000 ×60, 3000 +300, awakening items);
`-r72b-more.db` (r72's end, hero trials cleared, awakening items for idx 1-5, heroes
99950-99959); `-r72c-angels.db` (r72b's end, angels 99960-99961). Inserted and raised rows are
listed in the `QA-DELETE-ME-*.txt` markers and were left in the throwaway copies as evidence.
Logs: `server-*.{err,out}.log`, `logcat-*.txt`, `probe-*.txt`, `db-after-*.db`,
`db-before/after-restart.db`, `sha1-before.txt`. Helpers as run 14 (copied with paths
changed) plus the export `srv/`. Frames: `docs/screens/en-2026-11-27-run15/` (123 frames,
JPEG q85; not committed with this write-up).

### Run 16 (27-11-2026): the run-15 fixes in the client

Same AVD `LOA_API30` (cold boot `-no-snapshot-load`, qemu pid 19296, app already installed),
same APK. Two fixed exports side by side in `C:/tmp/loa-run16/`, both made with `git archive`
(nothing checked out, `settings.toml` copied from run 15): `srv/` = `master` HEAD **`a8f516e`**
(1826b84 red point, bc80cc6 store 11, fc89dde avatar list) and `srv-before/` = **`8c7a8ac`**,
the commit before the three fixes (its `server/` is identical to run 15's `662342e`). Served by
run 8's `throwaway_server.py`. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `19:28` and the same at `19:52`; every row ran
on a copy in `C:/tmp/loa-run16/`. The rows ran from `19:30` to `19:51`. Single deliberate taps,
each followed by a screenshot before the next; no tap loop. No server code was changed. The
copies start from run 15's `db-after-restart.db` (level 72, end of the r72c chain) with two
chronicles rows added (chapters 7010400 and 7010500 Easy cleared, so book 1 holds 5 stars and
no claimable box): `throwaway-c1-before.db` (served by `srv-before`), `throwaway-c2-after.db`
(identical, served by `srv`; rows 1, 2, 3 and 4), `throwaway-c3-nosmelt.db` (the same with
`artifact_smelt` 0; row 3, zero balance).

**Outcome: all four rows pass. With the red-point notify the city loses one button, Card
Master, and gains none; the chronicles red dot appears on Trial while a box is claimable and
clears in the next 5_2039 cycle after the claim; the level list, award list, win and claim
raise 0 Lua errors (run 15: 5). Store 11 sells for smelt currency with the counter, item and
Sold stamp right, and with too little currency the client refuses by itself. The avatar panel
opens on the registered empty `5_2169`. Server `Traceback|ERROR` 0 in all 6 logs, no "no
handler" line, logcat `LUA ERROR` 0 in all 9 captures.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Red-point notify: city buttons before and after | **PASS** (one button gone, none added) | Before (`8c7a8ac`, `19:31`, again at `19:33`): the same city as run 15's `r72-01-city` (run 15, 18:19): top row Ranking, VIP Pack, Sign In, Assistant, Packs; second row Launch Carnival, **Card Master**; left Summon, Mail, Friends, Chat; right Growth, Train, Quests (red dot), Angels, Heroes; bottom Adventure, Trial, Arena, Guild, Bag, Shop, the collapse button. Logcat: no "receive server alert". After (`a8f516e`, login `19:34:50`, second cycle `19:35:47`, frame at `19:36`): the client logs "receive server alert", "Main UI red point:19" and runs `updateServerAlertShow` over slots 1-48 = 0 and 50-52 = 1 ("GM商城显示>>>", "RES_STORE 显示>>>", "SUPER_DISCOUNT 显示>>>"). The city is the same except **Card Master is gone**. No new button, no red dot gained or lost (Quests keeps its dot, Sign In and the activity buttons had none before either). The second cycle changes nothing. | `c1-00-login-before`, `c1-01-city-before-70s`, `c2-00-login-after`, `c2-01-city-after-70s`, `c2-02-city-after-2nd-cycle`, `logcat-c1-before.txt`, `logcat-c2-part1/2.txt` |
| 2 | Chronicles at 72: lists, a star, a box, the red dot | **PASS** | Trial → Hero Chronicles: book list ("Tales of the Castle ★x5"), the book (story page, then the level list with "Obtained ★x5"), 0 `LUA ERROR`. Vampires (7010600) Easy: Challenge does nothing (finding 4). Chapter 1 "A Competent Bodyguard" Normal (2 teams): `19:41:50 5_2691 stage 7010110 group 0 won (mask 1)`, `19:42:33 group 1 won (mask 3, cleared, prizes [(20, 3000000, 3), (20, 1700, 1)])`; the Normal star lights, the book reads **★x6** and the chest gets a red dot. In the city the next cycles (`19:43:47`, `19:44:47`) log `tempId is << 19<<<<1` and **Trial shows a red dot**; inside, Hero Chronicles and book 1 carry it too. Chest → "Chapter Chest 6/24", Claim at 6 → `19:45:35 5_2679 opened box 1 of book 1: [(20, 1700, 30), (20, 3000010, 10)]`, the row reads 已领取. The book list loses its dot at once; the Trial dot stays until the next city cycle `19:46:47` (`tempId is << 19<<<<0`), then it is gone. `LUA ERROR` 0 throughout. | `r2-01-trial` to `r2-04-levellist`, `r2-05-vampires`, `r2-07-normal` to `r2-12-star`, `r2-13-x6-chest-dot`, `r2-15-city-box-claimable`, `r2-16-city-after-cycle`, `r2-17-trial-dot`, `r2-18-booklist-dot`, `r2-19-awardlist`, `r2-20-claimed`, `r2-22-booklist-after-claim`, `r2-23-city-right-after-claim`, `r2-24-city-next-cycle`, `logcat-r2-*.txt` |
| 3 | Store 11 for smelt currency, short and zero balance, one diamond item | **PASS** | Growth → Artifact → 商店, counter **250**. Artifact Advance Stone ×20 for 160 (type 61) → `19:48:03 bought merchandise 1105590 (store 11 slot 2) for 160 in 61`; "Purchase successful", Sold stamp, counter **90**. DB: `artifact_smelt` 250 → 90, the stone 53 → 73, store 11 slot 2 `buy` 1. Fire Sprite Longbow Shard for 125 with 90: the client floats **"Artifact Essence Insufficient"** and sends nothing. Earthguard Armor Shard ×10 for 2100 diamonds → `19:48:48 bought merchandise 1101640 (store 11 slot 0) for 2100 in 9`; Sold, diamonds 50,240 → 48,140, new item 1724200 ×10. On `c3` (counter 0, every type-61 price red): Confirm → the same float, nothing sent, no server line. | `r3-01-artshop`, `r3-02-buypanel`, `r3-03-bought`, `r3-04-short-panel`, `r3-05-short-confirm`, `r3-06-diamond-panel`, `r3-07-diamond-bought`, `r3b-01-artshop-zero`, `r3b-02-zero-refused`, `db-after-r2-end.db` → `db-after-r3-end.db` |
| 4 | Avatar list `5_2169` | **PASS** | Profile → Change Avatar: the client sends `QueryAvatarListReq` and receives `5_2170` with `len=0`; System Avatar, Hero Avatar and Angel Avatar, no fourth section, as in run 15 (`s4-04`, `s4-05`). No "no handler" line. `LUA ERROR` 0. | `r4-01-profile`, `r4-02-avatar-panel`, `r4-03-avatar-scrolled`, `logcat-r4-end.txt` |
| 5 | Greps | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in all 6 server logs (`server-c1-before`, `server-c2-after`, `server-c3-nosmelt`, `.err.log` and `.out.log`). "no handler": none (unanswered ids: empty). Logcat (9 captures) `LUA ERROR` 0, `FATAL` 0. | the logs above |

Findings (no server code was changed in this run):

1. **The red-point notify removes Card Master from the city.** Slot 24 (卡牌大师) arrives as 0,
   so `updateServerAlertShow` calls `removeBtn2(90010)` (`GameToolsBtnPanel.lua:868-876`). The
   button was there only because `regCardActivity` adds it without a blacklist check
   (`GameActivityBtnPanel.lua:464-473`); 90010 is in `BLACKLISTED_FUNCTIONS` and its ids
   2749-2755 are closed (`server/modules/activity.py:42, 55-59`). So the new state matches the
   server's intent. Nothing to fix unless Card Master should come back.
2. **GM Store, Resource Store and Super Discount do not appear** although the client forces slots
   50-52 to 1 (`GameToolsBtnPanel.lua:721-724`) and logs "GM商城显示>>>": `addBtn2` returns
   early for a blacklisted function (`GameActivityBtnPanel.lua:764-767`), and 90380, 90390 and
   90400 are in `BLACKLISTED_FUNCTIONS` (`activity.py:58`). The blacklist is what keeps them
   hidden; a change to that list would make them appear, and their taps go to
   `g_sdkManager:openGMStore` (`FunctionType.lua:1673-1682`).
3. **Every other slot is 0, and that changes nothing visible at this account.** Sign In, Launch
   Carnival, VIP Pack and the rest had no red dot before and have none after; Quests keeps its
   dot (not a server slot). A later feature that should light one of slots 1-48 must add it to
   `memory.py`'s `red_points` answer (or a shared one), since today slot 19 is the only one sent.
4. **A chronicles chapter whose hero you lack does nothing on Challenge.** Vampires (7010600)
   has `hero_req` 204000; without it the client logs "没有查找到英雄信息 204000" and sends no
   `5_2689`, with no message on screen. Client gate, not a server bug; the run used chapter 1
   Normal instead.
5. **The `337006` path is unreachable from the stock client.** `ShopBuyPanel.lua:486-497`
   compares the balance first and floats "<currency> Insufficient" (d00178) without sending;
   only a non-client sender would get the server's refusal.
6. **Store prices keep their colour until redraw.** After the first buy the counter read 90 but
   the 125 price stayed white until the next purchase redrew the slots (`r3-03` vs `r3-07`).
   Client cosmetic; the `artifact_smelt` push itself arrived (the counter moved).
7. **The chronicles dot lags by up to one cycle.** `5_2039` is sent only while the city is
   visible (`GameToolsBtnPanel.lua:107-120`), so the Trial dot appeared at the first cycle after
   returning to the city and cleared one cycle (≤ 60 s) after the claim. As designed.

Copies (all in `C:/tmp/loa-run16/`, never served from `data/`): `prep-c-city.db` and its copies
`throwaway-c1-before.db` and `throwaway-c2-after.db`; `prep-c3-nosmelt.db` and
`throwaway-c3-nosmelt.db`. The two inserted chronicles rows are listed in
`QA-DELETE-ME-prep-c-city.txt`. Logs: `server-c1-before`, `server-c2-after`,
`server-c3-nosmelt` (`.err.log`/`.out.log`), `logcat-*.txt`, `db-after-*.db`,
`sha1-before.txt`, `sha1-after.txt`. Helpers as run 15 with paths changed (`start.sh` and
`switch.sh` take the export folder as a third argument); the exports `srv/` and `srv-before/`.
Frames: `docs/screens/en-2026-11-27-run16/` (40 frames, JPEG q85).

### Run 17a (30-11-2026): can the client replay a server-built arena report? (Plan B2 Wave 5 A1)

Same AVD `LOA_API30` (cold boot `-no-snapshot-load`, qemu pid 45988; it shut itself down at
about `09:00`, after the win, and was cold-booted again as qemu pid 43772), same APK. Server:
`master` HEAD **`88990fc`**, exported with `git archive HEAD` into `C:/tmp/loa-w5a1/srv/`
(`settings.toml` copied from run 16, no junctions), served by run 8's `throwaway_server.py`.
The temporary handlers live in the export only: a new `server/modules/run17a.py` and two
lines in the export's `server/__main__.py` (marked `RUN17A TEMPORARY`), answering `7_3001`
(one enemy, `player_type` 2, five of the player's heroes as `ClientArenaHero`), `7_3007` (the
same heroes; never asked for), `7_3011` (`fight_result 0`, `fight_score 0`, `fight_script` =
a counter from 1), `211_2251` (a `FightReporterRes`, shape below) and `211_2253` (log and
answer `FightSyncRes`). No repo code changed. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `08:37` and the same at `09:11`. The copy:
run 15's `db-after-restart.db` (level 72) as `base.db`, then `prep-a1.db` = base with hero
99959 (300000) set to level 1 (`QA-DELETE-ME-prep-a1.txt`), served as `throwaway-a1.db`.
Both fights ran on one server process (`server-a1`, pid 37404) from `08:57` to `09:10`, with
an app relaunch between them so the client's own 180 s cooldown was gone. Single deliberate
taps, each followed by a screenshot; no tap loop.

Before the first attempt the report was built from the Lua (step 2), so the first attempt
replayed. The fields and why (`.stock/assets/scripts/app/game/…`):

| Field | Value sent | Why |
|---|---|---|
| `teams[0].team` | `ClientFightTeamBase` with the line-up's `team.build_fight_unit` units (type 1, refer = hero entry, position = slot + 1 of the 6-slot `7_3011.heroes`) plus the angel | `FightData:initByReporterData` takes `teams[1]` as the attacker and `teams[2..]` as defenders (`model/FightData.lua:120-130`); `LineTeam:initByServerReporterTeamInfo` uses `team.units` raw (`model/LineTeam.lua:27-61`); slot order from `LineFrame:rightLineInfo` (`view/ui/line/LineFrame.lua:872-887`) |
| angel unit | type 2, refer = `angel_entry`, star, level, position **0**, `spells` = 2 spells then 6 auras, `unit` = every required stat 0 | type 2 looks `angel_info` up by (angel_entry, star) and reads auras from `spells[3..8]` (`view/scenes/battleScene/logic/BattleUnit.lua:4043-4125`); position 0 = `ANGEL_PLACE` (`BattleDefine.lua:159`); the client's own angel gets `initByPropertyUnit({})`, all zeros (`BattleUnit.lua:3790`); `ClientHeroUnit` fields are required, so `fill_required(unit.unit)` is needed |
| `teams[1].team` | five `hero.build_npc_fight_unit` units (type 3), npc 1704001/1704003/1704002/1704003/1704001 (stage 17040, level 51), positions 1-5 | type 3 = npc_info by refer (`BattleUnit.lua:3946-3957`) |
| `fight_type` | 5 | `FightType.ARENA` (`type/FightType.lua:18`); the client logs "战斗类型5" |
| `fight_mode` | 0 | `BattleFactoryArena:createOptions` copies it to `options.mode` (`BattleFactoryArena.lua:118-130`); 0 = `MODE_GLOBAL_AUTO` (`BattleDefine.lua:74`) |
| `op` | empty | `options.commands` (`BattleFactoryArena.lua:124`) |
| `urandom` | **64** integers in [0, 10000) (`level.roll_urandom`) | exactly 64 or none, else "Invalid algorithm urandom size." (`logic/BattleAlthm.lua:175-190`); each value is divided by `SCALE` 10000 (`BattleAlthm.lua:26, 55-63`), so the proto's `uint32` is right and the "[0,1) floats" comment (`FightData.lua:149`) is stale |
| `reporter_id` | the `fight_script` of `7_3011` | `ArenaBattleLine:getBattleRecordsReceiveHdr` drops a report whose id differs (`view/ui/ArenaBattleLine.lua:83-86`) |
| `fight_result`, `fight_score` | 0, 0 | read by `fixResult` and `ArenaCtr:battleOverHdr` |
| `max_tick`, `flag`, `ticks`, `max_score` | 0 | `max_tick` 0 → `MAX_TICK_SIZE` 4500 (`logic/Battle.lua:136-142`); `flag` bit 1 = attacker wins when all die (`FightData.lua:114`, `Battle.lua:150-152`) |

**Outcome: the client replays a server-built arena report (a: PASS), with the background,
both teams, a full fight and the end screen, `LUA ERROR` 0. But a client win against the
server's `fight_result 0` sends nothing (b: FAIL), and it never can: the guard in
`BattleFactoryArena:fixResult` needs `self.data.reporterId`, and no stock Lua sets that
field; the one line that did is commented out (`ArenaBattleLine.lua:118`
`-- fightTable.reporterId=msg.reporter_id;`). A loss sends nothing (c: PASS, trivially). The
end screen always shows the client's own simulation, and the float shows the server's result
(d). By A1's outcome rule, O-W5-1's default ("the client's replay decides through
`211_2253`") cannot work, and the fallback "the server decides by power" goes to the owner.
Server `Traceback|ERROR` 0, no "no handler" line; logcat `LUA ERROR` 0, `FATAL` 0 in all 3
captures.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Arena opens from the server's `7_3001` | **PASS** | City → Arena → the Arena card: `08:58:11 RUN17A temp 7_3001 join: rank 2001, one enemy -1900 (player_type 2)`. The panel reads Rank 2001, Attempts 5/5, one card "Rank: 1900 / QA Bot 1900 / Power 1000" with the hero head and level 72, three empty cards, "换一批 Free". Challenge goes straight to Lineup Settings (no `7_3007`). | `a1-01-arena`, `a1-02-arena-ui`, `a1-03-challenge` |
| 2 | (a) the report replays; strong line-up | **PASS** | Auto Formation (five 72s, angel 502000) → Start Battle: `08:58:56 7_3011 fight: ... heroes [206000, 315000, 0, 210000, 309000, 209000] angel 502000 ... fight_script 1`, `08:58:57 211_2251 reporter 1: attacker [(1, 206000, 1, 72), ..., (2, 502000, 0, 72)], defender [(3, 1704001, 1, 51), ...], urandom 64 ..., 3268 bytes`. Logcat: `id_211_2252`, `"reporter_id" = 1`, `战斗类型5`. The arena stage shows our five heroes and the angel ("ATK +8" auras) against two skeletons, two wolves and a harpy; the timer counts down from 2:00 (4500 ticks); the client wins in about 32 s. `08:59:29 强制纠正错误` (the `fixResult` trace), then `BattleEndScript`. | `a1-05-fight-start`, `a1-06-fight-mid`, `logcat-a1-win-part1.txt` |
| 3 | (b) a client win against `fight_result 0` sends `211_2253` | **FAIL** | The server log holds no `211_2253` line after the win; logcat holds no `id_211_2253` (every send is logged as `id_<svc>_<cmd>`, e.g. `id_7_3011`, `id_211_2251`). Cause above: `self.data.reporterId` is nil, so `BattleFactoryArena.lua:144` is false. | `server-a1.err.log`, `logcat-a1-win-part1.txt` |
| 4 | (d) what the win shows | as read | End screen **"Victory"**, Lv.72, gold 0, every unit "EXP +144" (= `ARENA_UINT_XP` 2 × 72, shown by the client alone: `getStageAddHeroExp` returns it because `isReporter` is not true, `BattleFactoryArena.lua:62-74`). Forward → the arena panel with the float **"Challenge failed. Keep trying!"** (d00091, the server's 0), Rank 2001 unchanged, Attempts 4/5, a local cooldown 01:39 left with "重置 100", a red 2 on 积分 (score 2 from `ArenaFightRes.score`). | `a1-07-fight-end`, `a1-08-after-win`, `a1-09-after-win-b` |
| 5 | (c) a loss sends nothing | **PASS** | Relaunch (`09:05:53` login), Arena (`09:06:44` join). Lineup: the five heroes removed one tap each, the level-1 Death Knight 300000 added, the angel kept; "You have a new Hero available. Start the battle without deploying them?" → OK: `09:09:45 7_3011 ... heroes [0, 300000, 0, 0, 0, 0] angel 502000 ... fight_script 2`, `211_2251 reporter 2: attacker [(1, 300000, 2, 1), (2, 502000, 0, 72)] ...`. `09:10:04 强制纠正错误` (the trace prints for every fight with a result, before the comparison), no `211_2253` anywhere. | `a1-13-lineup-saved` to `a1-20-lvl1-lineup`, `a1-22-loss-fight-start`, `logcat-a1-loss-part1.txt`, `logcat-a1-loss-end.txt` |
| 6 | (d) what the loss shows | as read | **"Defeat"** with the "You can boost your power by" cards (Train, Aura Upgrade, Skill Upgrade); forward → the same float "Challenge failed. Keep trying!", Rank 2001, Attempts 4/5 (the relaunch reset the client's count), cooldown 02:10. | `a1-23-loss-mid`, `a1-24-after-loss`, `a1-25-after-loss-b` |
| 7 | Greps | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in `server-a1.err.log` and `.out.log`; "no handler": none (the arena panel asked for nothing else). Logcat `LUA ERROR` 0, `FATAL` 0 in `logcat-a1-win-part1.txt`, `logcat-a1-loss-part1.txt`, `logcat-a1-loss-end.txt`. | the logs above |

Attempts: one. The first report replayed; no Lua error to fix.

Findings (no repo code was changed in this run):

1. **The stock client never sends `211_2253`.** `BattleFactoryArena:fixResult`
   (`BattleFactoryArena.lua:137-150`) sends it only when `self.data.isReporter ~= true and
   self.data.reporterId`. `self.data` is the `FightData` built by `initByReporterData`, which
   sets `recordId` and `reporter_id` but not `reporterId` (`FightData.lua:100-133`); the
   setter in `ArenaBattleLine.lua:118` is commented out, and grep finds no other writer
   (`BattleTestUI.lua` is the debug UI). So the client's own result never reaches the server,
   and B1's `211_2253` handler would never be called by the stock client.
2. **The replay is a live client simulation, not a playback.** `isReporter` is never set on
   this path, so `options.with_reporter` is false (`BattleFactoryBase.lua:770`), the base
   `fixResult` returns the client's own result (`:1110-1125`), and the end screen shows
   the client's Victory/Defeat and its own xp line whatever `fight_result` says. Only
   `ArenaCtr:battleOverHdr` uses the server's result (float, rank move, `showTopPanel`,
   `ArenaCtr.lua:234-255`). With the same `urandom`, units and `op` the simulation is
   deterministic, but the server has no engine to run it.
3. **Consequence for O-W5-1.** Whatever the server decides, the player sees the client's end
   screen first and the server's float after it. If the server decides by power and the two
   disagree, a "Victory" is followed by "Challenge failed" (as here), or a "Defeat" by
   "挑战成功" and a rank change. A second cosmetic fix is not available from the server side.
4. **`urandom` is 64 integers scaled by 10000.** The proto's `repeated uint32` is right; the
   `FightData.lua:149` comment about [0,1) floats describes the client's own fallback.
5. **The AVD shut itself down once** (`09:00`, emulator log "Wait for emulator ... to
   shutdown gracefully"), right after a foreground tool call that had hung on `adb` was
   stopped. Cold-booted again; the run lost only the post-win logcat dump (the frames and
   the `logcat-a1-win-part1.txt` capture up to the end screen are kept). Helpers since then
   wrap each `adb` call in `timeout` and redirect its output.

Copies (all in `C:/tmp/loa-w5a1/`, never served from `data/`): `base.db`, `prep-a1.db`,
`throwaway-a1.db`, `db-after-a1-end.db` (the temporary handlers write nothing; `dbdiff.py`
against `prep-a1.db` shows only the first login of a new day: login days and award, daily
rows rolled, the train settlement and hero xp, `energy_at`), `QA-DELETE-ME-prep-a1.txt`. Logs: `server-a1.err.log`,
`server-a1.out.log`, `logcat-a1-*.txt`, `sha1-before.txt`, `sha1-after.txt`. Helpers as run 16
with paths changed (`start.sh` serves the one export), plus `run17a.py` in the export.
Frames: `docs/screens/en-2026-11-30-run17a/` (26 frames, JPEG q85).

### Run 17 (30-11-2026): the Wave 5 systems

Plan B2 Wave 5 ACC-W5. Server: `master` HEAD **`e343e17`** (all Wave 5 modules registered),
exported with `git archive HEAD` into `C:/tmp/loa-w5acc/srv/` (`settings.toml` copied from run
17a, no junctions), served by run 8's `throwaway_server.py`. The fixes the other session
committed on `master` during the run (`ba979e8..359bb38`) are **not** in this run. No repo
code changed. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `10:35:02`
and the same at `12:06:17`; every row ran on a copy in `C:/tmp/loa-w5acc/`. The rows ran from
`10:46` to `12:05`. Single deliberate taps, each followed by a screenshot; no tap loop.

**Step 0, patch 29 in the APK.** `py -3.14 -m client.build_assets` (`10:35:56`-`10:37:17`, 38
`patched` lines, the last `scripts/app/MyApp.lua`); the built asset reads
`MAX_CREATE_GUILD_VIP_LEVEL = 0` (stock `.stock/.../MyApp.lua:5` reads 13). The documented JDK
`C:\Program Files\Android\Android Studio\jbr` no longer exists (gradle: "JAVA_HOME is set to an
invalid directory"); `C:/Program Files/Java/jdk-21.0.10` was used instead:
`./gradlew.bat --no-daemon :app:assembleRelease` **BUILD SUCCESSFUL in 6 m 23 s**, APK
364,216,345 bytes (24-11 build: 364,216,327). The APK's own `assets/scripts/app/MyApp.lua`
reads `MAX_CREATE_GUILD_VIP_LEVEL = 0` (read back with `zipfile`). `adb install -r` upgraded it
in place: `firstInstallTime` 27-11-2026 11:25:39, `lastUpdateTime` 30-11-2026 10:45:14. The
assets folder held no junction (checked before the rebuild, which `rmtree`s it).

AVD `LOA_API30`, cold boot `-no-snapshot-load` (qemu pid 32232). It shut itself down once,
about `11:44`, between two rows (emulator log "Wait for emulator (pid 32232) 20 seconds to
shutdown gracefully"), and was cold-booted again (qemu pid 29280); no row lost a frame.

The copies (all start from run 15's `db-after-restart.db`, level 72, VIP 0, 15 heroes at 72):
`prep-a72.db` = base with hero 99959 (300000) at level 1 and `arena_point` 2000
(`QA-DELETE-ME-prep-a72.txt`), served as `throwaway-a72.db` for rows 3-10;
`prep-r72x.db` = the a72 end state with the catacomb sweep still cooling and the guild at level
15 (`QA-DELETE-ME-prep-r72x.txt`, rows 1 and 6); `prep-L15/L30.db` = base at level 14/29, xp 6
short; `prep-L40.db` = the a72 end state (with its guild) at level 39, xp 6 short. A sweep of
the cleared stage 10022 (6 xp) levels each up.

**Outcome: the arena, its store, the guild of one, the guild vault and the ancient arena work
in the client, and the replay's end screen agreed with the server's decision on all four
replayed arena fights (two wins, two losses, the closest at power 31197 against 32063), so the
rout factors 0.3/3.0 need no widening. Patch 29 works: a VIP 0 account creates a guild through
the button. Guide 14202 now runs through 14203 to 14204; guide 11700 still stops at 11710.
Three server defects showed up: a bot can field hero 999000, whose spells the client lacks
(the replay hangs); a bot's detail panel gets fewer than six hero slots; the city leaderboard
asks for bot id 0. Server `Traceback|ERROR` 0 in all 12 logs; logcat `LUA ERROR` 3 distinct;
three ids went unanswered (run 16: none).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Catacomb: sweep, a floor cleared during the cooldown, early-finish price = charge | **PASS** (prepared cooling state) | By hand on a72: Sweep → `11:08:52 5_2831 player 1 swept floors 1-2, cooling until 1796029772` (2 × `DEVIL_BUY_CLEAN_TIME` 20 s = 40 s). Floor 3 needs all three opponents beaten (heroes rest per fight); it fell at `11:17:55 5_2837 floor 3 cleared by player 1 (first)`, nine minutes after the 40 s had run out, so the "during the cooldown" state cannot be reached by hand. On `prep-r72x` (layer 3, `devil_clean_layer` 2, `devil_clean_until` now + 1800): the panel shows "Total Time Left: 25:10" with the finish button; the dialog reads **"Spend 40 Diamonds to finish the Sweep now?"**; OK → `11:50:06 5_2833 player 1 ended the sweep 2 floor(s) early for 40 diamonds`; DB diamonds 50,389 → 50,349, `devil_clean_until` 0. Price shown = charge (A2). | `r1-03` to `r1-05`, `r1-26`, `r1-30-catacomb-cooling`, `r1-31-early-price`, `r1-32-finished`, `server-a72`, `server-r72x`, `db-after-r1-end.db` |
| 2 | Arena at 15: guide 11700 through 11710, four bots, defence saves | **PARTIAL** | `11:57:24` sweep levels 14 → 15, "Unlocks: Arena", `11:57:25 guide_id 11700 saved`; Princess "The Arena is open!", hand on Arena. Arena → `准备播放引导..11710`, `没有找到对应引导的node 11710` (again on the arena door and in the city). The Trial carousel, where 11710's node lives, does not open at 15: the Trial button does nothing (Gold Trial unlocks at 25, `function` 10070); Bag opens. Arena → `11:58:03 player 1 joins the arena at rank 2001`, `7_3001 ... enemies [1900, 1800, 1600, 1400]`: four level-15 bots, power 8778-14233. Defence → Confirm → `11:58:35 7_3009 player 1 defence [202000, 0, 100000, 209000, 210000, 104000] angel 500000` (also at 72, `11:04:28`). | `L15-03` to `L15-08`, `L15-10-trial`, `r2b-02`, `server-L15`, `logcat-L15-end.txt` |
| 3 | Arena fights: end screen agrees with float and rank, a win and a loss | **PARTIAL** (agreement PASS on all 4 replays; 1 replay hung) | No sync is expected (amendment) and none was sent (`id_211_2253` 0 in every capture). Loss: level-1 Death Knight + angel, `10:50:38 7_3011 player 1 (power 2380) vs bot 1900 (power 27753): loss, rank 2001 -> 2001, report 1` → **Defeat**, then "Challenge failed. Keep trying!", Rank 2001, cooldown 02:09. Win: five 72s + angel, `10:53:07 (power 39084) vs bot 1900 (power 27753): win, rank 2001 -> 1900, report 2, 1767 diamonds` → **Victory**, EXP +144 each, then "Challenge Successful", Best Rank 2001 → 1900 (↑101), Rewards 1767; diamonds 50,140 → 51,907; new enemies 1805-1330. Win: `10:55:09 (power 39084) vs bot 1805 (power 28072): win, rank 1900 -> 1805, report 3, 1662 diamonds` → Victory. Close loss: four 72s, `11:03:06 (power 31197) vs bot 1263 (power 32063): loss` (ratio 0.973) → **Defeat**, float "Challenge failed". **Hung replay:** `10:58:43 (power 39084) vs bot 1444 (power 54335): loss, report 4`; the bot fields 101000, 341000, 336000, 109000 and **999000 "Mystery Hero"** (spells 9990000-9993000; from `decrep.py` on report 4). Logcat `!!!ERROR no spell info entry=999000`, `LUA ERROR: ...BattleUnit...:4200: attempt to index local 'mainSkill' (a nil value)` in `initSkillInfo` ← `initByServerFightHero` ← `getDefendersByCurIndex`; the stage stays empty, back does nothing, the app was relaunched. The panel's power numbers and the server's `power` agree (27753, 28072, 32063, 54335). | `r3-02` to `r3-07`, `r3-10` to `r3-15`, `r3-17`, `r3-19`, `r3-23` to `r3-28`, `logcat-r3-loss/win/closeloss.txt`, `logcat-r3-strongloss-part1.txt`, `decrep.py` |
| 4 | Buy, cooldown reset, a score prize, task 10090 after three fights | **PASS** | Reset: "Spend 100 Diamonds to clear the cooldown?" → `10:52:03 7_3017 player 1 resets the cooldown for 100 diamonds` (50,240 → 50,140), again `10:54:43`. Score panel → 可领取 on tier 2 → `10:56:57 7_3019 player 1 claims score tier 2 (drop 2000): [(1, 0, 40000), (51, 0, 10), (20, 1110, 2)]`; gold +40,000, arena coins 2,000 → 2,010. `10:55:09 daily task 10090: 3/3`; Quests shows Arena King "Completed / Claimable". Buy: "Confirm Spending 200 Diamonds to buy 1 challenge attempts?" → `10:57:45 7_3015 player 1 buys fight 1 for 200 diamonds`, Attempts 2/5 → 3/5. | `r4-02`, `r4-09`, `r4-12`, `r4-13-quests` |
| 5 | Store 3 for arena coins, the counter moves | **PASS** | Arena → 商店 (counter 2,010) → Heavy Iron Shield 380 → `11:06:53 bought merchandise 300140 (store 3 slot 4) for 380 in 51`, Sold, counter **1,630**. Temple Medal 6400 → the client floats "Arena Coins Insufficient" and sends nothing. | `r5-01`, `r5-03`, `r5-04-short` |
| 6 | Guild at 30 (13002) and 40 (14202 → 14203): create, scene, a donation, store 9 | **PARTIAL** (create, guides, scene, store PASS; the donation is unreachable on a new guild) | **Create (patch 29):** VIP 0 at 72: Guild → "You haven't joined a Guild yet" → Create Guild → "Spend 3000 Diamonds to create a Guild?" with a name field (no VIP refusal) → `QADELETE` → `11:20:38 player 1 created guild 1 'QADELETE' for 3000 diamonds`; the guild scene opens; diamonds 53,389 → 50,389. At 30 (L30, VIP 0) the same: `12:02:41 created guild 1 'QADEL30'`. **Guide 13002:** `12:01:34 guide_id 13002 saved`, "Guilds are now unlocked. Go join one!" → Guild → 13003 talk → `12:02:07 guide_id 13003 saved`, `准备播放引导..99999`. **Guide 14202 (L40, player in a guild):** `12:04:29 guide_id 14202 saved` → Guild → `准备播放引导..14203`, hand on the Guild Vault in the scene → vault opens, `..14204` talk → `12:05:26 guide_id 14204 saved`, `..99999`. **Donation:** the Academy is drawn grey and a tap does nothing: `guild_building_info` 19000 has `unlock_level` 15 and a guild of one stays at level 1. On `prep-r72x` (guild level 15): Academy → Training Grounds → EXP Bonus → Gold Donation → `11:51:33 player 1 donated 40000 (GUILD_TECH_DONATE_GOLD) to tech (11000, 3): level 1 exp 3, +300 guild_money`, 3/60, Daily Donation 4/5; again `11:52:52` (exp 6). **Store 9:** counter 0 (a72), 300 → 600 after the donations; Power Strike Ring 360 → `11:54:41 bought merchandise 900200 (store 9 slot 2) for 360 in 59`, counter 240. Side notes: the profile still reads "Guild: None" after the create; the Hall of Merit reads 0/300 after two donations. | `r6-02` to `r6-05`, `r6-08-academy`, `r6-09`, `r6-10-profile-guild-none`, `r6-12` to `r6-23`, `L30-03` to `L30-07`, `L40-02` to `L40-06`, `server-a72`, `server-r72x`, `server-L30`, `server-L40` |
| 7 | GVE at 40: a fight, progress, a level prize, store 12 | **PASS** | Guild Vault → `11:22:55 player 1 opens the guild vault at chapter 6010000` → Hidden Village → Village Vanguard → Challenge → `11:23:46 5_2657 ... level 6011001: power 39084 vs stage 103632, damage 338883 of 904272 left, score 3388, progress 0.0000 -> 0.3748, report 6, battle reward [(70, 0, 100)]`. The replay's own counter read "Round Damage 20,698" with 00:55 left; the end screen "Battle Over" shows the server's 338,883 and "Points Earned 3388". Auto Battle twice: `0.3748 -> 0.7764` (363159), `0.7764 -> 1.0000` (202230, reward 200). Claim → `11:28:01 5_2661 player 1 claims level 6011001: [(70, 0, 40)]`; coins 0 → 440. Store 12 → Greenglow Earrings 160 → `11:29:05 bought merchandise 1107960 (store 12 slot 9) for 160 in 70`, counter 280. Chapter 14 %. | `r7-03`, `r7-07` to `r7-09`, `r7-16`, `r7-21-bought` |
| 8 | Ancient arena at 60: three line-ups, a fight with three reports, coins after 360 s | **PASS** | 防守 → Adjust → Auto Formation for teams 1-3 → Save Lineup → Confirm Lineup (`7_3043` ×2, answered `7_3044`; `top_arena.lineups` holds three teams). Challenge 1900 shows the three enemy line-ups (27753, 27031, 27304) → `11:32:17 7_3035 player 1 vs rank 1900: [1, 1, 1], rank 2001 -> 1900, coins 404`; Best Rank panel, Rewards 404. `fight_reports` 9, 10, 11 (type 16), `top_arena_records` reporters `[9, 10, 11]`. Replay of fight 3 (with the level-1 hero) → **Victory**, 0 Lua errors. Coins: 奖励 at `11:40` shows "Rewards accumulated so far: 56" (28 per tick) → Claim → Ancient Arena Token 56; DB `toparena_money` 404 → 460. The header counter kept 404 until the shop was reopened (then 460). | `r8-06` to `r8-13`, `r8-19`, `r8-20`, `r8-22`, `db-after-r8-end.db` |
| 9 | Ranking board and a bot's detail panel (no profile query, line-up shown) | **FAIL** | Arena → 排行 (`7_3025`): bots Rose Knight 1 (43008), Medusa 2 (139488), Will of Frost 3, Cerberus 4 → Details (`7_3007`): line-up drawn (five heroes, one is the "?" of 999000) but "Power: 0" and `LUA ERROR: [string ".../challenge/Cha..."]:42: attempt to index a nil value` in `updatePanelData` (`ChallengeCommonLayout.lua:38-44` loops `for i = 1, 6` over `heros[i]`; the answer has five). City → Ranking: the level tab (`5_2465`) lists only the player (stefan, QADELETE, 72); the arena tab lists the bots; a row tap sends `5_2619` (zero stub), Details sends `5_2033` and `7_3007` with id 0: `11:36:26 7_3007 for player 1 refused 331011: no one on the ladder has id 0 (type 1)`, `5_2033 for player 1 refused 335093: no player 0`; the panel shows "Rose Knight 1", Commoner, Power 0 and **no line-up**. | `r9-01`, `r9-03-details`, `r9-06`, `r9-08-board-detail`, `logcat-r9-detail.txt`, `logcat-r9-board.txt` |
| 10 | Relaunch and server restart, `dbdiff.py` over the new tables | **PASS** | Force-stop, server stopped (pid 20956), restarted (`server-a72b`), relaunch → `11:42:35 login ok` with no `created character`; Arena shows rank 1805, 1,630 coins, Attempts 1/5; Guild opens the guild scene. `dbdiff.py db-before-restart.db db-after-restart.db`: `arena`, `arena_records` (5), `fight_reports` (11), `top_arena`, `top_arena_records`, `guilds`, `guild_techs`, `guild_daily`, `gve`, `gve_levels`, `gve_chapter_prizes` identical; only `players.energy_at` and the `trains` settlement moved. | `r10-02`, `r10-03`, `db-before-restart.db`, `db-after-restart.db` |
| 11 | Greps and the unanswered ids | **FAIL** (ids) | `grep -cE "Traceback\|ERROR"` = **0** in all 12 server logs (`server-{a72,a72b,r72x,L15,L30,L40}.{err,out}.log`). Logcat `FATAL` 0; `LUA ERROR` 3 distinct: row 3 (`mainSkill`, `logcat-r3-strongloss-part1.txt`), row 9 (`ChallengeCommonLayout.lua:42`, `logcat-r9-detail.txt`, again in `logcat-r5-end.txt`, same capture window), Banquet Hall (`.../model/sociaty/sociatyparty...:17: bad argument #1 to 'ipairs'` after `5_2435`, `logcat-r6-end.txt`); every other capture 0. Unanswered (run 16: none): `150_2059 SpardaRedPointReq` ×4 (on opening the arena hub, "sending nothing"), `5_2435 QueryPicnicPriceReq` (Banquet Hall, zero stub), `5_2619 FriendVerifyReq` (leaderboard row tap, zero stub). | the logs above |

Findings (no repo code was changed in this run):

1. **A bot can field hero 999000 "Mystery Hero"** (`Config.stock_heroes` includes it: it has a
   `hero_quality` prototype with an `npc_info` row), whose spells 9990000-9993000 are not in the
   client's spell tables. Its report hangs the replay (`BattleUnit` `initSkillInfo`, `mainSkill`
   nil) and the app must be relaunched. Seen at arena rank 1444 and in the ladder detail of rank 1.
   The pool needs to drop heroes whose spells the client cannot load.
2. **A bot's detail panel needs six hero slots.** `7_3008` answers five heroes;
   `ChallengeCommonLayout.lua:38-44` indexes `heros[1..6]` and raises at the sixth, so the panel
   shows "Power: 0".
3. **The city leaderboard asks for bot id 0.** On its arena tab (`7_3025` rows) Details sends
   `5_2033` and `7_3007` with `player_id` 0, so both are refused (335093, 331011) and the panel is
   empty. The arena panel's own 排行 sends the right id.
4. **The guild of one cannot donate.** The Academy unlocks at guild level 15
   (`guild_building_info` 19000) and the only guild exp source is the daily arena activity (O-W5-7,
   ≤ 500 a day; `guild_daily` stayed empty here, the arena fights came before the guild). With the
   guild set to 15 the donation, the tech exp, the 300 `guild_money` and store 9 all work.
5. **Guide 11700 cannot reach 11710 at level 15**: its node is in the Trial carousel and the Trial
   button stays inert until 25. So C2 keeps 11700 in `REPORTED_AS_FINISHED`. **Guide 14202 reaches
   14203 and finishes at 14204** when the player is in a guild, so C2 can restore it.
6. **The replay agrees with the server at both rout factors.** Two wins (ratios 1.41, 1.39) and two
   losses (0.086, 0.973) each ended with the end screen matching the float, the rank and the
   diamonds. No widening needed on this evidence.
7. **The GVE replay counts its own damage.** During the fight the counter shows the client's
   simulation (20,698 at 00:55); the end screen shows the server's estimate (338,883). Cosmetic,
   O-W5-8 risk 4.
8. **Ancient-arena coins are claimed, not pushed.** They accrue in 360 s ticks from 9:00 and are paid
   by 奖励 → Claim (`7_3045`/`7_3033`); the header counter shows the new balance only after the shop
   is reopened.
9. **Small client-side notes:** the arena header always reads "Power 5000"; the best-rank panel says
   "Rewards will be sent by mail" although the diamonds are credited at once; the profile reads
   "Guild: None" after the create (the name arrives only with the next `QueryMyselfRes`); the Hall of
   Merit stays 0/300 after donations.
10. **Build toolchain:** Android Studio's `jbr` is gone from this PC; JDK 21
    (`C:/Program Files/Java/jdk-21.0.10`) builds the APK with the same Gradle 9.3.1 / AGP 9.0.0.

Copies (all in `C:/tmp/loa-w5acc/`, never served from `data/`): `base.db`, `prep-a72.db` /
`throwaway-a72.db`, `prep-r72x.db` / `throwaway-r72x.db`, `prep-L15.db`, `prep-L30.db`,
`prep-L40.db` and their `throwaway-*` copies, `db-after-*.db`, `db-before-restart.db`,
`db-after-restart.db`, `QA-DELETE-ME-prep-a72.txt`, `QA-DELETE-ME-prep-r72x.txt` (the inserted or
changed values; the guilds `QADELETE` and `QADEL30` were created in the client on throwaway copies).
Logs: `server-*.err.log` / `.out.log`, `logcat-*.txt`, `build-assets.log`, `gradle.log`,
`sha1-before.txt`, `sha1-after.txt`. Helpers as run 17a with paths changed, plus `decrep.py`
(decode a stored report) and `botscan.py` (a bot's heroes and power per rank, on a scratch copy).
Frames: `docs/screens/en-2026-11-30-run17/` (76 frames, JPEG q85).

### Run 18 (30-11-2026): the run-17 fixes in the client

Same AVD `LOA_API30` (cold boot `-no-snapshot-load`, qemu pid 5260), same APK: `git log
7a50e55..HEAD -- client/` printed nothing, so the patch-29 build from run 17 stayed installed
(`lastUpdateTime` 30-11-2026 10:45:14, no rebuild). Server: `master` HEAD **`913ef9b`**, exported
with `git archive HEAD` into `C:/tmp/loa-run18/srv/` (`settings.toml` copied from run 17, no
junctions), served by run 8's `throwaway_server.py`. Under test since run 17's `e343e17`: the
review fixes `ba979e8..359bb38` and the run-17 fixes `3b72b36` (no 999000 in bots), `0729da9`
(bot detail: six slots and the power), `913ef9b` (leaderboard bot objId 2,000,000,000 + rank),
`6e231d5` (150_2059, 5_2435, 5_2619 answered), `9d63760` (14202 runs again). No repo code
changed. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `12:53:45` and the
same at `13:20:42`; every row ran on a copy in `C:/tmp/loa-run18/`. The rows ran from `12:58` to
`13:20`. Single deliberate taps, each followed by a screenshot; no tap loop.

The copies: `prep-c72.db` = run 17's `db-after-restart.db` (level 72, arena rank 1805, guild 1
`QADELETE` level 1 exp 0) with the arena's `daily_count`/`paid_count`/`cd_until` set to 0 and the
ancient arena's `cd_until` 0 (`QA-DELETE-ME-prep-c72.txt`), served as `throwaway-c72.db` for rows
1-6 and 8; `prep-L40.db` = run 17's file unchanged (level 39, xp 6 short, in the guild,
`QA-DELETE-ME-prep-L40.txt`), served as `throwaway-L40.db` for row 7. No row was inserted.

**Outcome: every run-17 fix holds in the client. No bot fields 999000 at any of the 2000 ranks
(run 17's export: 128 of 2000 at the same seed), and the fight against rank 1444 replays to its
end. The bot detail draws six slots with the card's power, the city leaderboard's Details fills,
arena fights add 100 guild activity each, the Banquet Hall opens, and guide 14202 resumes after a
relaunch and finishes at 14204. One new Lua error: the arena panel's own ladder sends
`5_2619 {id = -rank}` from its row popup and the client cannot encode the negative id (twice, rows
4 and 1). Server `Traceback|ERROR` 0 in all 4 logs; the three run-17 unanswered ids are gone, one
new: `5_2613 FriendApplyReq` (the Add Friend button, known).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Bot hero pool: no 999000; the bot that hung replays | **PASS** | `botscan.py` (from run 17) over ranks 1-2000 on a scratch copy of `db-after-restart.db` (`arena_seed` 197742452): **0** rows hold 999000 on `913ef9b`; the same scan on run 17's `e343e17` export: **128** (ranks 1, 10, 11, 12, 51, ...). Rank 1444 now fields `[101000, 341000, 336000, 109000, 312000]` + angel 505000 (run 17: 999000 in place of 312000), power 53871 (card 53871). Arena at rank 1805 → `13:01:23 7_3001 ... enemies [1714, 1624, 1444, 1263]` → Challenge 1444, Auto Formation → `13:04:31 7_3011 player 1 (power 39084) vs bot 1444 (power 53871): loss, rank 1805 -> 1805, report 12, 0 diamonds`. The stage holds both teams, the fight runs and ends on **Defeat**; `decrep.py` on report 12 shows the five heroes with their spells. `LUA ERROR` 0, no "no spell info". | `botscan-all-913ef9b.txt`, `botscan-all-e343e17.txt`, `r1-02-arena`, `r1-06-fight-start`, `r1-07-fight-mid`, `r1-08-fight-end`, `logcat-r1-fight1444.txt` |
| 2 | Arena bot detail: six slots, power, no Lua error | **PASS** (panel) / the row popup raises, see row 6 | Arena → 排行 → row 4 → Details: Cerberus 4, Rank 4, **Power 44348** (ladder 44351), five heroes, the angel and an empty sixth slot; `7_3007`/`7_3008` exchanged, no `ChallengeCommonLayout` error. Row 1 the same: Rose Knight 1, Power 42081 (ladder 42083), no "?" hero. A tap on the head of an arena card does nothing (client). | `r2-03-row`, `r2-04-details-rank4`, `r2-06-details-rank1`, `logcat-r2-end.txt` |
| 3 | City leaderboard → bot row → Details | **PASS** | City → Ranking → 竞技场战力: bots 1-4 ("No Guild"); row 2 → popup (`5_2619` sent, `5_2620` `friend_status` 3) → Details: `5_2033`/`5_2034` and `7_3007`/`7_3008`; the panel reads Medusa 2, Commoner, Guild None, Rank 2, **Power 139486** (row 139488), line-up drawn. No refusal line in the server log (run 17: 331011, 335093). `LUA ERROR` 0. | `r3-02-arena-tab`, `r3-03-row2`, `r3-04-details`, `logcat-r3-rowtap.txt`, `logcat-r3-details.txt` |
| 4 | Arena fights feed the guild | **PASS** | Three arena fights (row 1's and two more) with cooldown resets between (`13:06:23`, `13:08:11 7_3017 ... resets the cooldown for 100 diamonds`). Each: `guild player 1: 2 arena points, +100 guild activity (100/200/300 today); guild 1 level 1 exp 100/200/300` and `daily task 14060: 100/600`, `200/600`, `300/600`. Expected: `ARENA_WIN_SCORE` = `ARENA_FAIL_SCORE` = 2, 2 / 0.02 = 100 each, cap 500. Wins: `13:06:37 ... vs bot 1714 (28091): win, 1805 -> 1714, 1592 diamonds`, `13:08:28 ... vs bot 1199 (33932): win, 1714 -> 1199, 9012 diamonds`. DB: `guilds` exp 0 → 300, `guild_daily.activity` 300; diamonds 50,389 → 60,793 (−100 −100 +1592 +9012). Guild → Lobby: **"Guild Activity 300/500"**, stefan "Daily Activity 300". The arena end screen reads "Alliance EXP +0" (client line, the player's own exp). | `r4-05-fight2-end`, `r4-06-after-win`, `r4-07-panel2`, `r4-12-lobby`, `db-after-r4-fights.db` |
| 5 | Banquet Hall opens with both modes and prices | **PASS** | Guild → Banquet Hall: `5_2435` → `5_2436`, "Host Banquet": Common Banquet (4 participants, **Cost 1000**, Host) and Deluxe Banquet (6 participants, "Unlocks at VIP4 and above" in place of the price: the client hides the price under VIP 4; `guild_picnic_info` mode 2 `price_arg0` 5000). `LUA ERROR` 0 (run 17: `sociatyparty` `ipairs`). | `r5-01-banquet`, `logcat-r5-banquet.txt` |
| 6 | Friend verify (5_2619) and the Add button | **PARTIAL** | City leaderboard row: `5_2619` sent, `5_2620 friend_status = 3`, "Add Friend" bright, `LUA ERROR` 0. Add Friend → `13:12:57 no handler for 5_2613 FriendApplyReq, answering a zero stub`; the popup closes, no float, no error (the 5_2614 listener is commented out, `AddFriendPanel.lua:201-207`). **Arena panel ladder row (row 2 path):** `LUA ERROR: protobuf.lua:248: negative number : -4 passed to unsigned field` in `encode_message` ← `AddFriendPanel.lua:223` (`sendMsg("5_2619", {id = self.data.player_id})`) ← `ArenaRank.lua:203 clickHdr`; the same with -1 for row 1. The popup still shows Details / Add Friend and Details works; 5_2619 never leaves the client. | `r6-01-row-popup`, `r6-02-add-tapped`, `logcat-r6-addfriend.txt`, `logcat-r2-end.txt` |
| 7 | Guide 14202 at 40 with a guild | **PASS** | Adventure → Death Mine → Sweep: `13:17:28 stage 10022 swept x1`, level 40, "Unlocks: Chat, Guild Vault", `guide_id 14202 saved`; Princess "The Guild Vault is open", hand on Guild. **App relaunched here** (force-stop, same server, `13:18:38 login ok`): the guide resumes at `准备播放引导..14202` (before `9d63760` a saved 14202 was reported as 14204 at login). Guild → `14202 saved` again (`13:19:08`), `..14203`, hand on the Guild Vault → vault, `..14204` Princess Lia talk → `13:19:30 guide_id 14204 saved`, `..99999`. DB `guide_id` 14204. `LUA ERROR` 0. | `r7-03-swept`, `r7-04-guide`, `r7-05-relaunch`, `r7-06-guild-scene`, `r7-07-vault`, `r7-08-talk-done`, `logcat-r7-end.txt`, `db-after-r7-end.db` |
| 8 | Ancient arena: paid refresh, buy, a fight, cooldown reset | **PASS** | Rank 1900, Challenges 4/5, Refresh "Free" → new enemies, price 10 (`refresh_count` 1). Refresh → "Spend 10 Diamonds to refresh opponents?" → OK: new enemies, diamonds 60,793 → **60,783**, `refresh_count` 2. + → "Confirm Spending 200 Diamonds to buy 1 challenge attempts?" → 5/5, **60,583**, `paid_count` 1. Challenge 1885 (27430) → three line-ups → `13:14:43 7_3035 player 1 vs rank 1885: [1, 1, 1], rank 1900 -> 1885, coins 60`, Best Rank panel Rewards 60; `toparena_money` 460 → **520**. Cooldown 02:38 with "Reset 100" → "Spend 100 Diamonds to clear the cooldown?" → OK: cooldown gone, **60,483**, `cd_until` 0. The refresh, buy and reset write no server log line on success. | `r8-01-ancient` to `r8-11-reset-done`, `db-after-r8-end.db` |
| 9 | Greps and the unanswered ids | **PASS** (server) / logcat 1 distinct | `grep -cE "Traceback\|ERROR"` = **0** in `server-c72` and `server-L40` (`.err.log`, `.out.log`). Logcat `FATAL` 0 in all 11 captures; `LUA ERROR`: `logcat-r2-end.txt` 2 (the row-6 encode error, -4 and -1; `logcat-r2-detail.txt` is the first part of the same window, 1), every other capture 0. Unanswered: run 17 `150_2059` ×4, `5_2435`, `5_2619` → run 18 only **`5_2613 FriendApplyReq`** ×1 (Add Friend). `150_2059` now logs "no guild war, no red point, sending nothing" from its handler. | the logs above |

Findings (no repo code was changed in this run):

1. **The arena panel's ladder cannot send friend verify for a bot.** `ArenaRank.lua:203` opens
   `AddFriendPanel` with the ladder row's `player_id`, which is -rank for a bot; the panel sends
   `5_2619 {id}` at once (`AddFriendPanel.lua:223`) and `FriendVerifyReq.id` is `uint32`, so the
   client's encoder raises before anything is sent. Non-fatal (Details still works), seen for
   ranks 4 and 1. The city leaderboard does not hit it since `913ef9b` (objId 2,000,000,000 +
   rank). A server fix would have to give the arena panel's bots a non-negative id too, while
   `7_3007` and `7_3011` take that id (both `int32`).
2. **Add Friend sends `5_2613 FriendApplyReq`, unhandled** (zero stub): the popup closes with no
   message. Known; recorded, not fixed.
3. **The Deluxe Banquet shows no price at VIP 0**: the client prints "Unlocks at VIP4 and above"
   in its place. The answer carries 5000; only a VIP 4 account would show it.
4. **14202 survives a relaunch.** The saved 14202 is sent as is at login and the client replays it
   from the city (14202 is saved a second time on the Guild tap), then 14203 and 14204.
5. **Detail power is the client's own sum.** 44348 vs 44351 and 42081 vs 42083 on the ladder,
   139486 vs 139488 on the city board: within 3 points, rounding.
6. The arena end screen's "Alliance EXP +0" is the player's exp line, not guild activity; the
   activity shows in the guild Lobby.

Copies (all in `C:/tmp/loa-run18/`, never served from `data/`): `prep-c72.db` / `throwaway-c72.db`,
`prep-L40.db` / `throwaway-L40.db`, `db-after-*.db`, `db-after-c72-end.db`, plus run 17's
`base.db`, `prep-a72.db`, `prep-r72x.db`, `db-after-restart.db` copied in (unused except as
sources). `QA-DELETE-ME-prep-c72.txt`, `QA-DELETE-ME-prep-L40.txt`. Logs: `server-c72`,
`server-L40` (`.err.log`/`.out.log`), `logcat-*.txt`, `botscan-all-*.txt`, `sha1-before.txt`,
`sha1-after.txt`. Helpers as run 17 with paths changed. Frames:
`docs/screens/en-2026-11-30-run18/` (34 frames, JPEG q85).

### Run 19 (30-11-2026): positive bot ids and add-friend in the client

Same AVD `LOA_API30` (cold boot `-no-snapshot-load`, qemu pid 40888), same APK: `git log
913ef9b..HEAD -- client/` printed nothing, so the patch-29 build stayed installed
(`lastUpdateTime` 30-11-2026 10:45:14, no rebuild). Server: `master` HEAD **`2196ba1`**, exported
with `git archive HEAD` into `C:/tmp/loa-run19/srv/` (`settings.toml` copied from run 18, no
junctions), served by run 8's `throwaway_server.py` (launcher pid 4392, listener pid 21016, stopped
at the end). Under test since run 18's `913ef9b`/`c0ed052`, both server-only: `a2b10a8` (every bot's
`player_id` is `BOT_OBJ_BASE + rank` = 2,000,000,000 + rank in the arena, the ancient arena and the
leaderboards; `bots.bot_rank_of` still reads -rank and 2**32 - rank) and `2196ba1` (`5_2613
FriendApplyReq` answered with an empty `FriendApplyRes` and a WARNING). No repo code changed.
`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `14:55:01` and the same at
`15:14:47`. The rows ran from `14:57` to `15:14` on `throwaway-c72.db`, a copy of run 18's
`prep-c72.db` (level 72, arena rank 1805, ancient rank 1900, guild 1 exp 0; no row inserted). Single
deliberate taps, each followed by a screenshot; no tap loop.

**Outcome: the run-18 encode error is gone. Every bot row now carries `player_id` 2000000000 + rank
in the client (arena ladder, arena cards, ancient arena enemies and its ladder), the arena ladder
row popup sends `5_2619` for rows 4 and 1 with `LUA ERROR` 0, Details still opens, and Add Friend
sends `5_2613`, gets the empty `5_2614` and floats "Player found, waiting for their response...".
Arena and ancient arena fights resolve by power and move the rank. The friends window's search
sends the same `5_2613` and the client floats the same message for a name nobody has. Server
`Traceback|ERROR` 0; one unanswered id, new to the record: `5_2611 FriendQueryReq` (the friends
window's list). One `LUA ERROR`, the known 15:00 city background swap (run 14 finding 3).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Arena ladder → bot row → popup → Details → Add Friend | **PASS** | Arena (`14:58:39 7_3001 player 1: rank 1805, enemies [1714, 1624, 1444, 1263]`) → 排行 → head of row 4: the row's dump reads `"player_id" = 2000000004`, then `id_5_2619` / `FriendVerifyReq` sent and `5_2620` back; popup Details / Add Friend, `LUA ERROR` 0 (run 18: `protobuf.lua:248: negative number : -4`). Details → `7_3007`/`7_3008`: Cerberus 4, Rank 4, **Power 44348**, five heroes + angel + empty sixth slot. Row 1: `"player_id" = 2000000001`, `5_2619` → `5_2620`, Details: Rose Knight 1, Rank 1, Power 42081. Add Friend on row 1 → `15:00:55 WARNING loa.activity 5_2613 FriendApplyReq for 'Rose Knight 1': no friend system (Wave 6); FriendApplyRes has no status, answering it empty`; the client gets `key=5_2614, len=0`, the popup closes and "Player found, waiting for their response..." floats (the panel's own h05010 on send). `LUA ERROR` 0 in the row and add-friend captures. | `r1-03-ladder`, `r1-04-row4-popup`, `r1-05-details-rank4`, `r1-07-row1-popup`, `r1-08-details-rank1`, `r1-10-addfriend-tapped`, `logcat-r1-row4.txt`, `logcat-r1-row1.txt`, `logcat-r1-addfriend.txt` |
| 2 | Ancient arena: list, ladder row, fight, refresh | **PASS** | Rank 1900, Challenges 4/5: `7_3029` → `7_3030` with enemies `player_id` 2000001805, 2000001710, 2000001520, 2000001330 (ranks 1805/1710/1520/1330). 排行 → row 4 (Cerberus 4) → `7_3047` → `7_3048`: team 1 drawn with Power 44351, teams 2 and 3 as "?" (the client's own `TOP_ARENA_TEAM_HIDE_RULE`, `LineUpTip.lua:90-99`), no encode error (run 18 would have sent -4 into the uint32 `ref_id`). Challenge 1805 (28120) → three line-ups (28072/28093/28196) → `15:08:49 7_3035 player 1 vs rank 1805: [1, 1, 1], rank 1900 -> 1805, coins 380`; sent `"player_id" = 2000001805`; Best Rank panel 1900 → 1805 (+95), Rewards 380; `toparena_money` 460 → **840**. Panel: Rank 1805, 3/5, cooldown 02:08; after it ran out, Refresh "Free" → `7_3039`/`7_3040`, enemies 2000001794/1634/1501/1296, price 10, `refresh_count` 0 → 1. | `r2-01-ancient`, `r2-02-rank`, `r2-03-rank4-lineups`, `r2-05-challenge`, `r2-07-result`, `r2-08-after-fight`, `r2-10-refreshed`, `logcat-r2-*.txt`, `db-after-r2-end.db` |
| 3 | Friends window: search and add | **PARTIAL** | City → Friends: `15:12:56 no handler for 5_2611 FriendQueryReq, answering a zero stub`; "No friends yet. Go add some!", Friends 0/50. Add Friend → "Enter the nickname of the friend to add" (up to 6 characters); typed `Medusa` (adb `input text`) → OK → `15:13:53 WARNING ... 5_2613 FriendApplyReq for 'Medusa': ... answering it empty`; client `key=5_2614, len=0`, floats "Player found, waiting for their response....", then re-asks `5_2611` → `5_2612` `len=0`, list still empty. No real second player exists, and no bot is named `Medusa` (the bot is "Medusa 2"), yet the client says the player was found: `FriendFindPanel.lua:186-194` floats h05010 for any 5_2614. `LUA ERROR` 0. | `r3-01-friends`, `r3-02-find-panel`, `r3-05-entered`, `r3-06-ok-tapped`, `r3-07-after`, `logcat-r3-search.txt` |
| 4 | Arena fight against a bot by power | **PASS** | Challenge 1714 (28091), Auto Formation, Start Battle; the client sends `7_3011` with `"playerId" = 2000001714` → `15:01:39 7_3011 player 1 (power 39084) vs bot 1714 (power 28091): win, rank 1805 -> 1714, report 12, 1592 diamonds`; the fight replays to **Victory**, Best Rank 1805 → 1714 (+91), Rewards 1592; diamonds 50,389 → **51,981**; ladder "My Rank:1714"; new enemies 1628/1542/1371/1199. After the 1 min cooldown, Challenge 1628 (51514) → `15:05:08 ... vs bot 1628 (power 51514): loss, rank 1714 -> 1714, report 13, 0 diamonds` → **Defeat**. Each fight `+100 guild activity` (100, 200), guild exp 0 → 200. No `7_3011` result-2 line (the id passed `bot_rank_of`). | `r4-01-lineup`, `r4-03-fight-start`, `r4-04-fight-mid`, `r4-05-fight-end`, `r4-06-after-win`, `r4-08-arena-after`, `r4-10-fight2-end`, `logcat-r4-fight1.txt`, `db-after-r4-fights.db` |
| 5 | Greps and the unanswered ids | **PASS** (server) / logcat 1, known | `grep -cE "Traceback\|ERROR"` = **0** in `server-c72.err.log` (48 lines) and `server-c72.out.log` (empty). Logcat `FATAL` 0 in all 14 captures; `LUA ERROR` 0 in 13, **1** in `logcat-r1-details1.txt`: `15:00:16 MainScene...:1040: error in function 'setDisplayFrame'. argument #2 is 'string'; 'CCSpriteFrame' expected` in `changeBgHdr` ← `MainSceneData checkTimeHdr`, the city's 15:00 background swap (run 14 finding 3), not the arena. Unanswered: run 18 `5_2613` → run 19 only **`5_2611 FriendQueryReq`** ×1 (the friends window; its second ask after the search is not logged again). WARNINGs: the two `5_2613` lines and `5_2041 guide_id 10159/10330/10500/10540/10580 has no new_player_guide_info row` ×2 each (the battle-end burst, as in run 18). | the logs above |

Findings (no repo code was changed in this run):

1. **The run-18 encode error is fixed.** `a2b10a8`'s `BOT_OBJ_BASE + rank` reaches the client on
   every bot list, and the uint32 fields `FriendVerifyReq.id` (5_2619) and
   `QueryTopArenaLineupReq.ref_id` (7_3047) take it; the int32 fields of `7_3007`, `7_3011` and
   `7_3035` take it too (all answered, ranks moved).
2. **Add Friend now gets an answer, and the client claims success.** Both the popup
   (`AddFriendPanel.lua:176-178`, floats on send) and the friends window's search
   (`FriendFindPanel.lua:186-194`, floats on any `5_2614`) show "Player found, waiting for their
   response...", for a bot and for a nickname nobody has. `FriendApplyRes` has no `status`, so the
   server cannot refuse. Proposed: leave it (Wave 6 builds friends), or answer the search's case
   with a `5_2614` the client cannot float, which the Lua does not offer; a client patch that
   floats a "friends are not available" line instead would be the honest fix.
3. **`5_2611 FriendQueryReq` is unanswered** (zero stub): the friends window opens empty ("No
   friends yet"), which is the right state. Proposed: an explicit handler in `activity.py`
   answering the empty `FriendQueryRes` (like `5_2613`), so the id leaves the "no handler" list.
4. The ancient arena's ladder tooltip hides teams 2 and 3 of rank 4 as "?": the client's
   `TOP_ARENA_TEAM_HIDE_RULE` by rank, not a server gap.
5. The 15:00 city background error (run 14 finding 3) fired again while the arena was open; it is
   time-of-day driven and unrelated to the rows.
6. The ancient-arena win at +95 ranks paid 380 coins (run 18: +15 ranks, 60), both 4 coins a rank.

Copies (all in `C:/tmp/loa-run19/`, never served from `data/`): `prep-c72.db` (run 18's, SHA-1
`ddcb915a...`, unchanged) / `throwaway-c72.db`, `db-after-r4-fight1b.db`, `db-after-r4-fights.db`,
`db-after-r2-end.db`, `db-after-r3-end.db`; `QA-DELETE-ME-prep-c72.txt`. Logs: `server-c72`
(`.err.log`/`.out.log`), `logcat-*.txt` (14), `sha1-before.txt`, `sha1-after.txt`, `emu-*.txt`.
Helpers as run 18 with paths changed. Frames: `C:/tmp/loa-run19/frames/` (43 frames, JPEG q85; not
copied into `docs/screens/`).

### Run 20a (01-12-2026): what the client does with a body status and with social pushes (Plan B2 Wave 6 A1)

Same AVD `LOA_API30` (still up from run 19, qemu pid 40888, no reboot), same APK (patch-29 build,
no rebuild). Server: `master` HEAD **`3afa901`**, exported with `git archive HEAD` into
`C:/tmp/loa-w6a1/srv/` (`settings.toml` copied from run 19, no junctions). The launcher is
`srv/probe_a1.py`, run 8's `throwaway_server.py` plus four temporary handlers wrapped over
`build_handlers`, **in the export only**: `7_3017` answers `ArenaResetCdRes {status 331010}` and
changes nothing; `5_2611` answers the empty `5_2612` and, on the session's first ask only, queues a
`5_2008` ident 20 (`refer` 2000000004, flags `0x4` = the `reply` bit, `data [1]`) and a `5_2458`
`TalkSpeakNotify {channel 2}`; `11_2009 {channel 0}` answers one `TalkSpeakNotify` of the player's.
The once-per-session guard on `5_2611` is there because the ident-20 push makes the client re-ask
`5_2611`, which would loop. Two launches: **launch 1** as the plan says (words `"QA-DELETE-ME"`, the
friend line spoken by the player to 2000000004); **launch 2** (`PROBE_VARIANT=xml`) with the words
wrapped the way the client wraps its own (`ChatRoom:getXMLFormatStr`, `ChatRoom.lua:1297-1303`) and
the friend line spoken by bot 2000000004 ("Cerberus 4") to the player. Launch 1 served
`throwaway-c72.db`, launch 2 `throwaway-c72-xml.db`, both copies of run 19's `prep-c72.db` (SHA-1
`ddcb915a...`, level 72, arena rank 1805, guild 1; no row inserted). `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `08:37:19` and the same at `08:48:50`. The rows ran
from `08:40` to `08:48`. Single deliberate taps, each followed by a screenshot.

**Outcome: the "Status" claim holds. `ArenaResetCdRes` arrives with `status = 331010` in its body
and the client floats "Cooldown cleared" (its success text d00088) and clears its own cooldown,
while the server kept the cooldown and the diamonds. The ident-20 push works: the client logs the
`reply` change, lights the friends button (23 → 1) and re-asks `5_2611`. A friend line arrives as
`friend_chat_msg`, but one spoken by the player with no friend open raises a Lua error. The history
line raises a Lua error with plain words and shows in the city strip and the World tab once the
words are wrapped as the client wraps them.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | Arena: one fight, then Reset → a body status | **NO error float** (the success branch runs) | `08:42:04 7_3011 player 1 (power 39084) vs bot 1714 (power 28091): win, rank 1805 -> 1714, report 12, 1592 diamonds`; Victory, Best Rank 1805 → 1714; cooldown 01:43 with "重置 100". Reset → "Spend 100 Diamonds to clear the cooldown?" → OK: `08:43:42 WARNING loa.probe PROBE 7_3017 player 1: answering ArenaResetCdRes status 331010, nothing changed`. Logcat: `id_7_3018` / `ArenaResetCdRes` unpacked as `"status" = 331010`, then `[MMMsgDispatcher:onNetMessage] key=7_3018, ... len=4`. On screen: **"Cooldown cleared"** floats in yellow and the panel drops the cooldown; diamonds stay 51,981 on screen. No 331010 text (没有战斗冷却). The copy after launch 1: `arena.cd_until` 1796107503 (still running), diamonds 51,981 (no 100 taken). `LUA ERROR` 0. | `r1-02-arena`, `r1-06-after`, `r1-07-reset-dialog`, `r1-08-reset-ok`, `r1-09-reset-after`, `logcat-r1-reset.txt`, `db-after-launch1.db` |
| (b) | Friends: the ident-20 push | **PASS** (re-ask and red point) | City → Friends: `08:44:33 PROBE 5_2611 #1 ... queued 5_2008 ident 20 flags 0x4 refer 2000000004 data [1] and 5_2458 ...`, then `PROBE 5_2611 #2 player 1: empty 5_2612 only`, the client's re-ask. Logcat: `key=5_2008 ... len=26`, `好友有变化>>>>`, `reply->changed :>>.................. > 1`, `收到好友变化消息：` (both listeners), `id_5_2611` sent again, `tempId is << 23<<<<1`, `--好友聊天的小红点 1`. The window reads "No friends yet", Friends 0/50. On close `FriendsChatUI:onBackHandler` sets 23 back to 0 (`隐藏小红点`, `--好友聊天的小红点 0`), because the list holds no application and no unread line (`FriendsChatUI.lua:589-600`), so the city button shows no dot after launch 1. Launch 2 (same push plus a bot's line): the dot stays on the city Friends button after close. | `r2-02-friends`, `r2-03-city-after-friends`, `r4-04-city-after-friends-xml`, `logcat-r2-friends.txt`, `logcat-r2-close.txt` |
| (c) | Friends: the `5_2458` friend line | **PARTIAL**: `friend_chat_msg` is dispatched; the player's own line raises | Launch 1 (speaker = the player, target 2000000004): `key=5_2458 ... len=47`, `隐藏小红点`, then `FriendsChatUI.lua:178` runs (the `friend_chat_msg` listener: the speaker is the player, so it calls `addOneMsg` → `选中好友获取数据失败`, and dispatches `update_unread_friendid` with `id = self.curFriendID`, which is nil with no friend open) → **`LUA ERROR: FriendsMsgManager.lua:101: table index is nil`** in `readMsgByFriendID`. Nothing drawn. Launch 2 (speaker bot 2000000004, target the player, XML words): `显示小红点`, `--好友聊天的小红点 1`, `LUA ERROR` 0; nothing drawn (2000000004 is not in the list), the dot stays after close. | `logcat-r2-friends.txt`, `logcat-r4-friends-xml.txt`, `logcat-r4-close-xml.txt` |
| (d) | City chat: one history line on channel 0 | **FAIL** with plain words / **PASS** with the client's XML | Launch 1: `08:40:20 PROBE 11_2009 channel 0 ... 'QA-DELETE-ME'`; logcat `key=11_2010, ... len=46` → **`LUA ERROR: StringLib.lua:647: attempt to perform arithmetic on local 'index' (a nil value)`** in `insert` ← `GameMainChatPanel.lua:282 dealWithTalkSpeakNotify` (it looks for `>` in the words, `:279-282`) ← `dealWithQueryHistoryTalkRes`. City strip empty; Chat → World tab empty. Launch 2: words `<content> <text value='QA-DELETE-ME' color ='16770048' tag='1'/> </content>` → `LUA ERROR` 0, the city strip reads **"stefan: QA-DELETE-ME"** and Chat → World shows the line as the player's own green bubble. | `r0-01-city`, `r3-01-chat`, `r4-01-city-xml`, `r4-02-chat-xml`, `logcat-r0-login.txt`, `logcat-r4-login-xml.txt`, `logcat-r4-chat-xml.txt` |
| greps | Server and logcat | server 0 / logcat 3, all from the probe | `grep -cE "Traceback\|ERROR"` = **0** in `server-c72.err.log` (44 lines), `server-c72-xml.err.log` (28 lines) and both `.out.log`. No "no handler" line. `FATAL` 0 in all 10 captures. `LUA ERROR`: `logcat-r0-login.txt` 1 (the (d) history line), `logcat-r2-friends.txt` 1 (the (c) own line; `logcat-r2-close.txt` is the same window, 1), every other capture 0, launch 2 all 0. | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) does not float**: the "Status" design stands as written. A refusal of a Res that carries
   only `status` is worse than silent: the client runs its success branch (here it floats "Cooldown
   cleared" and drops a cooldown the server still holds). Each refusal must give the client the
   true state in another way (a push, or the next query's answer).
2. **(b) holds**: B1 keeps the ident-20 push; it re-asks `5_2611` and lights button 23. The
   friends window turns the dot off on close unless the fresh list holds an application or an
   unread line, so an `apply` push must come with a list whose `apply_friends` holds the sender.
3. **(d) holds with the client's own markup**: B2 keeps the history, stores and echoes `words`
   exactly as the client sent them (already wrapped by `getXMLFormatStr`), and never sends a bare
   string; a line without `>` raises in `GameMainChatPanel.lua:282`.
4. **(c), for B1's friend talk**: push a `5_2458 {channel 2}` whose `speakerId` is the player only
   in answer to the player's own `5_2609` (a friend is open then); an unsolicited one with the
   player as speaker and no friend open raises `FriendsMsgManager.lua:101`. Lines from the other
   player are safe at any time and light the dot.

Copies (all in `C:/tmp/loa-w6a1/`, never served from `data/`): `prep-c72.db` (run 19's, SHA-1
`ddcb915a...`, unchanged), `throwaway-c72.db`, `throwaway-c72-xml.db`, `db-after-launch1.db`,
`db-after-launch2.db`; `QA-DELETE-ME-prep-c72.txt`. Logs: `server-c72`, `server-c72-xml`
(`.err.log`/`.out.log`), `logcat-*.txt` (10), `sha1-before.txt`, `sha1-after.txt`. Helpers as run
19 with paths changed. Frames: `C:/tmp/loa-w6a1/frames/` (17 frames, JPEG q85; not copied into
`docs/screens/`).

### Run 20 (01-12-2026): Wave 6 social systems

Plan B2 Wave 6 C2 and ACC-W6. Server: `master` HEAD **`d340f6d`** (Wave 6 registered, header-status
refusals `aeb680e`, patches 30-33), exported with `git archive HEAD` into `C:/tmp/loa-w6acc/srv/`
(`settings.toml` copied from run 19, no junctions), served by run 8's `throwaway_server.py`. No repo
code changed. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `10:22:13` and the
same at `11:15:15`; `data/player.db.pre-w6-acc` copied at `10:22`. The rows ran from `10:29` to `11:14`.
Single deliberate taps with a screenshot each, except typing sequences (field, text, keyboard enter,
send) and a few back-navigation chains; no tap loop.

**Step 0 (C2), patches 30-33 in the APK.** The assets folder held no junction (no reparse point under
`client/android/app/src/main/assets`, checked before the rebuild). `py -3.14 -m client.build_assets`
(`10:22:22`-`10:23:42`): **42 `patched` lines**, the new four `scripts/app/MyApp.lua` (30),
`.../friendsChatUI/FriendFindPanel.lua` (31), `scripts/app/game/net/MMMsgDispatcher.lua` (32),
`.../challenge/ChallengeRoleDetailInfo.lua` (33). `JAVA_HOME="C:/Program Files/Java/jdk-21.0.10"
./gradlew.bat --no-daemon :app:assembleRelease` **BUILD SUCCESSFUL in 3 m 30 s**, APK 364,216,820
bytes (SHA-1 `b670bdcc...`), copied to `~/Downloads/LOA-private-release.apk`. `adb install -r`: Success,
`firstInstallTime` 27-11-2026 11:25:39, **`lastUpdateTime` 01-12-2026 10:27:42**. The installed
`base.apk` (pulled back, same SHA-1) reads, with `zipfile` (`apkcheck.py`): `MyApp.lua:4`
`MAX_CHAT_VIP_LEVEL  = 0` and `:5` `MAX_CREATE_GUILD_VIP_LEVEL = 0`; `FriendFindPanel.lua:199`
`getErrorMessage(327960)`; `MMMsgDispatcher.lua:127` and `:139` `self:autoHandleErrMsg(msg["status"])`
(0 `msg[status]` left); `ChallengeRoleDetailInfo.lua:381` `addEventListener("5_2034",
self.getSimplePlayerInfoHdr, self, true);`.

AVD `LOA_API30`, cold boot `-no-snapshot-load` at `10:24:36` (emulator pid 18804), left running.

The copies: `prep-c72.db` = run 19's (SHA-1 `ddcb915a...`, level 72, VIP 0, guild 1 `QADELETE`
level 1, arena rank 1805), served as `throwaway-c72.db` for rows 1-3, 6-9; `prep-c72x.db` = that copy's
end state with `picnics.created` 960 s back and `camp.since` 1860 s back (`QA-DELETE-ME-prep-c72x.txt`),
served as `throwaway-c72x.db` for the banquet end and the callback; `prep-L40.db` = prep-c72 at level
39, xp 6 short (row 4); `prep-L25.db` = prep-c72 at level 24, xp 6 short (rows 12, 13, 5, 10). What the
client changed on each copy is in `QA-DELETE-ME-client-actions.txt`.

**Outcome: friends, friend talk, chat, the spar, the banquet, the camp and the energy share of guild
activity work in the client. Patch 31 floats "Unknown player nickname" for `abc`, patch 30 lets VIP 0
speak, and patch 32's native float works on a header refusal ("Level too low for this mode" for a spar
at 24, no `211_2251`, `LUA ERROR` 0). One new defect: deleting a friend with the window open ends in
"Please wait..." and the c00160 "The network's acting up >_<!" dialog, because the client sends
`5_2611` twice and its send lock (`MMNetManager:cacheSend`) loses track. The Divine Ruins hire tile
opens an empty selector without the x04020 float. Server `Traceback|ERROR` 0 in all 10 logs, logcat
`LUA ERROR` 0 in all 23 captures, no unanswered id (run 19: `5_2611`).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | APK: patched files read back; city with no Lua error | **PASS** | Step 0 above. Login on `throwaway-c72` `10:29:07`, city at level 72, `LUA ERROR` 0 (18,106 lines). | `r1-01-city`, `logcat-r1-city.txt`, `build-assets.log`, `gradle.log`, `install.log`, `apkcheck-installed.txt` |
| 2 | Friends: add from the ladder, list, red point, verify, delete, search `abc` | **PARTIAL** (delete ends in a network dialog) | Arena → 排行 → head of row 4 → Add Friend → `10:33:02 5_2613 player 1: bot 'Cerberus 4' (rank 4, id 2000000004) is a friend now`. Popup again: `5_2620 "friend_status" = 0`, Add Friend grey; tap → **"Already friends"**. City Friends button shows the red point; window: Cerberus 4, **Offline**, Lv 72, "Guild: No Guild", Friends 1/50. Add Friend → `abc` → OK → `10:36:20 WARNING 5_2613 player 1: no player named 'abc', refused 327960`; client `key=5_2614, len=0`, re-ask `5_2612`, float **"Unknown player nickname"** (patch 31, not "Player found"). Delete → "Delete this friend?" → OK → `10:37:37 5_2607 player 1: friend 2000000004 deleted with its talks`; list empty, 0/50, then **"Please wait..."** and after 6 s the dialog **"The network's acting up >_<!"** (c00160); OK closes it, the window stays correct. Cause, from the logcat and `MMNetManager.lua:493-571`: `5_2608` → the window re-asks `5_2611` (cached, arms the 6 s timer); the ident-20 push `5_2008` (`del` bit) → a second `5_2611`; that send finds the cache full ("aaaaaaaaaaaaa  1") and empties it without clearing the timer, so neither `5_2612` unlocks it. | `r2-03` to `r2-18`, `logcat-r2-add.txt`, `logcat-r2-search.txt`, `logcat-r2-delete2.txt`, `db-before-delete.db`, `db-after-r2-end.db` |
| 3 | Friend talk survives close and reopen | **PASS** | Cerberus 4's chat → `QADELETEhi` → send: `5_2609`, push `5_2458` (len 60), the line draws as the player's bubble at 10:34:55. Close the window, reopen, tap the row: `5_2615` → `5_2616` len 22, the line is back. `friend_talks` row `(1, 1, 2000000004, 1, 'QADELETEhi', 1796114096)`. `LUA ERROR` 0 (run 20a's `FriendsMsgManager.lua:101` did not fire). | `r3-01` to `r3-06`, `logcat-r3-talk.txt`, `logcat-r3-reopen.txt` |
| 4 | Chat at 40 (VIP 0): world, city panel, history after relaunch, guild line, ignore level | **PASS** | L40 copy, one sweep: level 40, "Unlocks: Chat, Guild Vault", guide 14202 → 14204 followed. Chat → World "You have 999 messages left" → `QADELETEworld` → `11_2001`/`11_2002`, own bubble, **998 left** (patch 30: no VIP 13 refusal). 公会 tab → `QADELETEguild` → bubble. City strip: "stefan: QADELETEworld" and "(Guild)stefan: QADELETEguild". Settings → 2 → OK: `11_2019`/`11_2020`. `chat_lines` 2 rows, `talk_ignore_level` 2, `world_talks` 1. Force-stop and relaunch: `11_2006` `"ignoreLevel" = 2`, two `11_2010` (len 128), the strip shows both lines again. `LUA ERROR` 0. | `r4-02` to `r4-12`, `logcat-r4-chat.txt`, `logcat-r4-relaunch.txt`, `db-after-r4-chat.db` |
| 5 | Spar at 25 from the ladder detail and a friend's detail: one loss, one win, count, cooldown, rank | **PASS** (no cooldown is shown; the server answers `cd` 0 by design) | L25 copy after rows 12-13, one sweep: level 25, "Unlocks: Gold Trial, Spar" (guide 11600 → 11640 followed). Ladder row 1 → Details (Rose Knight 1, Power 19213) → Spar(10) → OK, line-up cut to one hero (power 7797) → `11:07:43 5_2513 player 1 (power 7797) spars bot 1 (power 19216): loss, report 12, 9 left` → replay ends **Defeat**. Ladder row 4 → Add Friend; Friends → View (Cerberus 4, Power 19508) → **Spar(9)** → Auto Formation → `11:10:55 ... (power 38375) spars bot 4 (power 19511): win, report 13, 8 left` → **Victory**. View again: **Spar(8)**. `PkRes "cd" = 0`, so no cooldown appears. Arena rank 1805 → 1805 (`arena` row unchanged), `spar_used` 2. `LUA ERROR` 0. | `r5-01`, `r5-02`, `r5-05` to `r5-17`, `logcat-r5-spar1.txt`, `logcat-r5-spar2.txt`, `db-after-r5-spar2.db` |
| 6 | Banquet: Common for 1000 diamonds, chest, one cook, grill, end mail 100060 with 23 energy | **PASS** | Guild → Banquet Hall: Common Cost 1000, Deluxe "Unlocks at VIP4". Host → OK → `10:42:00 player 1 opened a mode-1 banquet at grill 2 for 1000 diamonds; treasure [(20, 204000, 1), (1, 0, 120000), (20, 1120, 40)]` (guild exploit [100] not kept); **"Banquet Chest sent to your Bag."** (c00298); diamonds 50,389 → 49,389, gold +120,000; "Effect +20", ends in 14:58. Cook: "Spend 6000 Gold ... Stamina gained will increase by 3" → `10:42:27 cooked banquet 2 (1/5) for 6000 gold`, **Effect +23**. Scene: "stefan's Party" on the grill, 1/4 seats, timer. The bag holds the treasure's contents, no box item: Soul Stone (Vampire Scion) ×1, Large EXP Potion 76 → 116. On `prep-c72x` (`created` 960 s back), Guild → `10:49:35 mail 3 (template 100060) delivered: [[2, 0, 23]]`, grill cleared; Mailbox "Banquet Roast Chicken", 23 energy. | `r6-01` to `r6-15`, `server-c72`, `server-c72x`, `db-after-r8-lobby.db` |
| 7 | Camp: station, income per minute, early callback refused, callback mail 100130, Divine Ruins hire x04020 | **PARTIAL** (x04020 not seen) | Mercenary Camp → slot 1 → Guardian → "Heroes must guard the camp for at least 30 min" → OK → `10:43:22 5_2341 player 1 stationed hero 206000 in camp slot 0`. Total income **44** after about 1 min, **176** after 4 min (44 a minute). Recall at once → **"Heroes can only be recalled after 30 min on duty."**, nothing sent. Guild Mercenaries tab: empty. On `prep-c72x` (`since` 1860 s back): Recall → "Camp Garrison Income 1628, Times Hired 0" → OK → `10:50:05 mail 4 (template 100130) delivered: [[1, 0, 1628]]`, slot empty; Mailbox "Mercenary Recall Notice" 1628 gold. Divine Ruins → Challenge → floor guard → 佣兵 + → `5_2347` → `5_2348` (len 2, only `tech_mercenaries_strengthen_lvl = 0`): an empty "Select Hero" panel, **no x04020 float** in frames at about 0.3 s and 1.2 s (twice). | `r7-01` to `r7-19`, `logcat-r7-camp.txt`, `logcat-r7-hire.txt`, `db-after-r7-end.db` |
| 8 | Guild activity from one 6-energy sweep | **PASS** | Lobby before: 0/500, Daily Activity 0. Death Mine → Sweep: `10:46:24 guild player 1: 6 energy spent, +6 guild activity (6 today, 6 from energy); guild 1 level 1 exp 6`. Lobby: **6/500**, Daily Activity **6**; logcat `"level_activity_val" = 6`; `guild_daily` `(1, '2026-12-01', 0, 0, 6, 0, 6)`. | `r8-01` to `r8-05`, `logcat-r8-lobby.txt`, `db-after-r8-lobby.db` |
| 9 | Wharf locked at guild level 1, nothing sent | **PASS** | Guild scene, left edge: Docks (grey). Tap → float "Warship under construction: Island Clash unlocks whe..." (x04001, cut by the screen), no send in the capture (`send_curID` 0), `LUA ERROR` 0. | `r9-03-scene-left`, `r9-04-docks`, `logcat-r9-docks.txt` |
| 10 | Relaunch and server restart, `dbdiff.py` over the new tables | **PASS** | L25 copy: force-stop, server stopped (pid 27892), `db-before-restart.db`, restarted (`server-L25b`, pid 16416), relaunch → login with no `created character`; Friends shows Cerberus 4. `dbdiff.py`: `friends`, `friend_talks`, `chat_lines`, `picnics`, `picnic_daily`, `camp`, `arena`, `guilds`, `guild_daily`, `mails` identical; moved: `players.energy_at`, `trains.cal_time` (settlement), the level events 10430/41000 progress 24 → 25 (written at login). | `r10-01`, `r10-02`, `db-before-restart.db`, `db-after-restart.db`, `logcat-r10-relaunch.txt` |
| 11 | Greps and the unanswered ids | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in all 10 server logs (`server-{c72,c72x,L40,L25,L25b}.{err,out}.log`). Logcat `LUA ERROR` 0 and `FATAL` 0 in all 23 captures. "no handler" lines: **none** (run 19: `5_2611`). WARNINGs: `5_2513 ... refused 327957: level 24` ×2, `5_2613 ... no player named 'abc', refused 327960` ×1. | the logs above |
| 12 | A plain refusal floats natively, no Lua error after it (patch 32) | **PASS** (through 5_2513, the same refusal as row 13) | 7_3017 Reset is reachable only with a cooldown (the button is hidden without one), and "+" at 5/5 asks to buy, which succeeds. The spar refusal is a header refusal (`aeb680e`): `11:03:54 WARNING 5_2513 for player 1 refused 327957: level 24`, `key=5_2514` (PkRes, no body status), then the yellow float **"Level too low for this mode"** over the line-up, nothing more; `LUA ERROR` 0 (no `protobuf.lua:215` assert). | `r13-11-start2-fast`, `logcat-r13-start2.txt` |
| 13 | Spar below 25: ladder → Details → 切磋 floats 327957, no `211_2251`, no Lua error | **PASS** | L25 copy at level 24: ladder row 4 → Details (Cerberus 4, Lv 24, Power 18981, "Spar(10)"; the client does not pre-check the level) → Spar → "Spar with Cerberus 4 Spar Once" → OK → line-up → Auto Formation → Start Battle → `11:02:31 refused 327957: level 24`. The 1.2 s frame missed the float. A second Start Battle → `11:03:54` same line, float caught at about 0.3 s. `id_211_2251` 0 in both captures, `LUA ERROR` 0, `PkRes {cd 0, fight_result 0, pk_num 10, report_id 0}`. | `r13-02` to `r13-11`, `logcat-r13-start.txt`, `logcat-r13-start2.txt` |
| 14 | Patch 33: a refused player view (5_2034, 335093) closes its panel | **NOT REACHED** | Every player view by normal taps (ladder Details ×4, friend View ×4) answered: no 335093 line in any server log. | the logs above |
| 15 | Open items: 5_2130 merchant timer, 5_2140 train poll | 5_2130 **NOT REACHED** / 5_2140 **no float** | No mystery merchant appeared on any copy (`mystery_appear` and `legends_appear` 0 throughout; the client's `神秘商人来了` at login is a generic trace), so `5_2129`/`5_2130` were never sent. `5_2139 QueryTrainInfoReq` was sent 82 times (about once a minute and on each line-up open); every `5_2140` answer carried `"status" = 0` and no float appeared in any frame. | `logcat-*.txt` |

Findings (no repo code was changed in this run):

1. **Deleting a friend with the window open ends in c00160.** The `5_2608` listener re-asks
   `5_2611`, and the ident-20 push with the `del` bit makes the window re-ask it again (both
   listeners in FriendsChatUI.lua:319-356; logcat `删除好友：>>>>>>>>>>2000000004`, then a second
   `id_5_2611`). `MMNetManager:cacheSend` (MMNetManager.lua:531-571) keeps one pending
   request with a 6 s timer; the second send finds it pending and `sendMsg` empties the cache
   (:493-496) without `clearDelayHandle`, so the answers unlock nothing and the timer shows "Please
   wait..." and then the c00160 alert. Proposed fix (server): `5_2607` does not queue the
   `friends_changed` push. The `5_2608` re-ask already shows the true list, and the `del` bit's
   mark-read has nothing to mark, since the talks go with the row. Rule for the other pushes:
   never answer a request with a push that makes the client send a second request before the
   first one's answer arrives.
2. **The Divine Ruins hire tile shows no x04020.** `5_2348` carries no `rents` and the selector
   opens empty without "No mercenaries available for hire" (`SociatyRentLineUI.lua:150-158` floats
   only when `msg.rents == nil`). Either the decoder hands an empty table, or the listener is
   registered after the answer arrives. The empty selector is the true state. Proposed: leave it,
   or read `SociatyRentLineUI:ctor` for the order of `initListener` and the `5_2347` send before
   any change.
3. **The spar shows no cooldown**, as designed (B3: `cd` 0, the server no longer refuses a
   cooldown). The count moves 10 → 9 → 8 and the replay agrees with the server on a loss (power
   7797 vs 19216) and a win (38375 vs 19511).
4. **Banquet treasure goes straight into the bag.** The c00298 float says "Banquet Chest sent to
   your Bag", but no chest item appears: the server grants its contents (soul stone 204000 ×1,
   120,000 gold, 40 Large EXP Potions). Cosmetic.
5. **The header refusal floats natively** (rows 12 and 13): patch 32 removes the
   `protobuf.lua:215` assert path and the float reads the `language.db` text.
6. Small notes: a friend's detail reads "Rank: None" (the ladder's Details of the same bot reads
   Rank 4); the mercenary module logs as `server.modules.mercenary`, not `loa.mercenary`; the
   ladder prints a bot's power right after its name ("Rose Knight 119216" is "Rose Knight 1" +
   19216); the banquet host dialog overlaps its own text ("Hosting a banquet will1000 Diamonds").

Copies (all in `C:/tmp/loa-w6acc/`, never served from `data/`): `prep-c72.db` (run 19's, unchanged),
`prep-c72x.db`, `prep-L40.db`, `prep-L25.db` and their `throwaway-*` copies, `db-after-*.db`,
`db-before-delete.db`, `db-before-restart.db`, `db-after-restart.db`; `QA-DELETE-ME-prep-c72.txt`,
`QA-DELETE-ME-prep-c72x.txt`, `QA-DELETE-ME-prep-L25.txt`, `QA-DELETE-ME-prep-L40.txt`,
`QA-DELETE-ME-client-actions.txt`. Logs: `server-c72`, `server-c72x`, `server-L40`, `server-L25`,
`server-L25b` (`.err.log`/`.out.log`), `logcat-*.txt` (23), `build-assets.log`, `gradle.log`,
`install.log`, `apkcheck-installed.txt`, `sha1-before.txt`, `sha1-after.txt`, `emu-*.txt`. Helpers as
run 19 with paths changed, plus `mk.py` (run 17) and `apkcheck.py`. Frames: `C:/tmp/loa-w6acc/frames/`
(102 frames, JPEG q85; not copied into `docs/screens/`).

### Run 21 (01-12-2026): friend delete and add without the push

Server: `master` HEAD **`81fc62f`** (`3089d4d` and `068877a`: `5_2607` and `5_2613` queue no
friend-change push), exported with `git archive HEAD` into `C:/tmp/loa-run21/srv/` (`settings.toml`
copied from run 20, no junctions), served by run 8's `throwaway_server.py` on
`C:/tmp/loa-run21/throwaway-r21.db`, a copy of run 20's `prep-c72.db` (SHA-1 `ddcb915a...`, level 72,
no friends). No repo code changed, no APK rebuild (installed `lastUpdateTime` 01-12-2026 10:27:42,
run 20's). `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `12:50:09` and the
same at `13:01:31`. AVD `LOA_API30` still running from run 20 (emulator pid 18804), left running.
Server pid 25904 (`py` 35736), started `12:51:04`, stopped after the rows. Rows ran in the order 3,
1, 2 (row 1 needs a friend). Single deliberate taps with a screenshot each, except the typing
sequence (field, text, keyboard enter).

**Outcome: the delete no longer hangs. With the window open, `5_2607` → `5_2608` → one `5_2611` →
`5_2612`, the cache counter reads `aaaaaaaaaaaaa  0` on both sends (run 20: `1` on the second), no
"Please wait..." and no c00160 at 9 s. The add from the ladder popup works and the city Friends
button stays dark. The search add of a bot cannot be reached: the client refuses any name longer
than 6 characters before sending, and the shortest bot name on the 2000-rank ladder is 7 (`Mage
72`). Server `Traceback|ERROR` 0 in both logs, logcat `LUA ERROR` 0 in all 3 captures.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Friends window open → delete a friend | **PASS** | Friends: Cerberus 4, Offline, 1/50 → menu → Delete → "Delete this friend?" → OK → `12:58:00 INFO loa.friends 5_2607 player 1: friend 2000000004 deleted with its talks`. Logcat: `id_5_2607`, `key=5_2608 len=0`, `删除好友>>>>>>`, **one** `id_5_2611`, `key=5_2612 len=0`; no `5_2008` push. At 1 s and 9 s: list empty, 0/50, "No friends yet. Go add some!", no "Please wait...", no dialog. `friends` table empty after. | `r1-01-friends`, `r1-02-menu`, `r1-03-confirm`, `r1-04-after1s`, `r1-05-after9s`, `logcat-r1-delete.txt`, `db-before-delete.db`, `db-after-r1-delete.db` |
| 2 | Friends search → add a bot by its exact name | **NOT REACHABLE** (client limit) | Add Friend → field → `Medusa 2` (ladder rank 2) → enter → OK → float **"Name cannot exceed 6 characters"** (c00062), nothing sent: no `id_5_2613` in the capture, no server line. `FriendFindPanel.lua:138-141` refuses `get_str_utf8_len > 6` before `sendMsg("5_2613")` (:152). A scan of ranks 1-2000 (`namescan.py`, scratch copy): no bot name of 6 or fewer, shortest `Mage 72`, `Mage 75` (7). Cancel → window unchanged, 0/50. `068877a` is reachable only through the ladder popup (row 3), which uses the same `5_2613` handler. | `r2-01-find`, `r2-03-typed`, `r2-04-entered`, `r2-05-after1s`, `r2-06-after9s`, `r2-07-cancel`, `logcat-r2-search.txt` |
| 3 | Add a bot from another player's view (ladder → bot → Add Friend) | **PASS** | Arena → 排行 → head of row 4 (Cerberus 4) → Add Friend → `12:56:12 INFO loa.friends 5_2613 player 1: bot 'Cerberus 4' (rank 4, id 2000000004) is a friend now`; float "Player found, waiting for their response....". Logcat: `id_5_2613`, `key=5_2614`, `id_5_2619`/`key=5_2620` (the popup's status re-ask), no `5_2611`, no push, `LUA ERROR` 0. City: the Friends button **dot stays dark** (accepted cost of `068877a`). Friends window lists Cerberus 4 (row 1's first frame). | `r3-03-ranking`, `r3-04-view`, `r3-05-added`, `r3-08-city`, `logcat-r3-add.txt` |
| 4 | Greps | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in `server-r21.err.log` and `server-r21.out.log` (out empty). Logcat `LUA ERROR` 0 and `FATAL` 0 in `logcat-r1-delete.txt`, `logcat-r2-search.txt`, `logcat-r3-add.txt`. No WARNING lines. | the logs above |

Findings (no repo code was changed in this run):

1. **Run 20's finding 1 is closed** for the delete: one `5_2611`, so `MMNetManager:cacheSend` never
   sees a second pending request.
2. **The friend search cannot add a bot.** Bot names are `<hero> <rank>`, at least 7 characters,
   and the client's 6-character check (c00062) stops the request. Either shorter bot names, or a
   patch to `FriendFindPanel.lua:140`, if the search add should work; otherwise the ladder popup is
   the only way to add a bot.

Copies (all in `C:/tmp/loa-run21/`, never served from `data/`): `prep-c72.db` (run 20's, unchanged),
`throwaway-r21.db` (Cerberus 4 added 12:56:12, deleted 12:58:00; ends with no friends),
`db-before-delete.db`, `db-after-r1-delete.db`, `scratch-scan.db` (the name scan's copy). Logs:
`server-r21.{err,out}.log`, `logcat-r{1-delete,2-search,3-add}.txt`, `sha1-before.txt`,
`sha1-after.txt`. Helpers as run 20 with paths changed, plus `namescan.py`. Frames:
`C:/tmp/loa-run21/frames/` (16 frames, JPEG q85; not copied into `docs/screens/`).

### Run 22a (01-12-2026): the client error upload, guide 11700 at level 25 and the merchant timer (Plan B2 Wave 7 A1)

Server: `master` HEAD **`e69b5c6`**, exported with `git archive HEAD` into `C:/tmp/loa-run22a/srv/`
(`settings.toml` copied from run 20's `C:/tmp/loa-w6acc/srv/`, no junctions). The launcher is
`srv/probe_22a.py`, run 8's `throwaway_server.py` plus temporary changes **in the export only**:
`activity.BLACKLISTED_FUNCTIONS` + `40020` (`FUN_ERROR_UPLOAD`); a `(134, 2001)` handler that logs
every field of the decoded `BugReportReq` and returns `None`; `5_2611` answers as the real handler
and, on the session's first ask, queues a `5_2458 TalkSpeakNotify {channel 2, speakerId = player,
target 2000000004, words "QA-DELETE-ME"}`; `guide.REPORTED_AS_FINISHED = {}`. All four apply in every
launch. No repo code changed, no APK rebuild (installed `lastUpdateTime` 01-12-2026 10:27:42, run
20's). AVD `LOA_API30` still running from run 20 (emulator pid 18804), left running. `data/player.db`
SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `14:13:46` and the same at `14:31:45`. The rows ran
from `14:17` to `14:31`. Single deliberate taps with a screenshot each; the merchant row adds a
burst of five screenshots (no taps) at the moment the stay ends.

The copies, all from run 20's `prep-c72.db` (SHA-1 `ddcb915a...`, level 72, VIP 0, guild 1, arena
rank 1805): `throwaway-a.db` (row a, unchanged copy); `prep-L25-g.db` = level 25, xp 0, `guide_id`
14304 → 11700, served as `throwaway-L25-g.db` (row b, `QA-DELETE-ME-prep-L25-g.txt`); `prep-c72-m.db`
and `prep-c72-m2.db` = `mystery_appear` now − 3430 / now − 3490, `mystery_stay` 3600, plus a `stores`
row for store 2 drawn by `shop.generate_slots` (`mkmerchant.py`; `QA-DELETE-ME-prep-c72-m.txt`,
`QA-DELETE-ME-prep-c72-m2.txt`), served as `throwaway-c72-m.db` and `throwaway-c72-m2.db` (row c).

**Outcome: (a) FAIL, (b) FAIL, (c) recorded. The client never sends `134_2001`: with 40020
blacklisted it starts the upload after each Lua error and stops inside `ProtocalManager:pack`, so no
frame reaches the server, and the app runs on. Guide 11700 replays from 11701 at level 25, but its
node 11710 is registered by no panel the client opens, so the guide never reaches 11750 and pulls
the player back to the city. When the merchant's stay runs out the client walks him out with the
farewell bubbles; no 329986 float was seen. B2 and B5 are dropped.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | Error upload `134_2001` (gates B2) | **FAIL**: does not arrive | Login on `throwaway-a`: `LoginRes.blacklist` carries `"entry" = 40020` (logcat), city, `LUA ERROR` 0. City → Friends: `14:19:15 WARNING loa.probe PROBE 5_2611 #1 player 1: real answer, then queued 5_2458 channel 2 speakerId 1 target 2000000004 'QA-DELETE-ME'`. Logcat: `key=5_2458 ... len=47`, `选中好友获取数据失败`, **`LUA ERROR: ...FriendsMsgManager.lua:101: table index is nil`** (run 20a row c again), then `错误日志开始上传 >>>`, `ERROR report server ！！！`, `id_134_2001`, `BugReportReq`, `---send_curTable---` and **nothing more**: no `发送的 service 为 = 134 cmd 为 = 2001` line (`MMNetManager.lua:511`, printed for every other send, e.g. `5_2129` in row c), so `protobuf.encode` (`ProtocalManager.lua:137`) raised inside `__G__TRACKBACK__` and the error was swallowed. Server: no `134_2001` line, no "undecodable", no "no handler". The app stays alive (heartbeat `3_2009`/`3_2010` at 14:20:04, pid 9977 unchanged); close Friends → city, 6 s wait, `LUA ERROR` 0, no second error. The same stop after the row (b) error (`RPGGame.lua:751`): upload started, `send_curTable`, no send. Likely cause (read from the client, not seen in the log): `attachments` is `repeated string` and `REPORT_SERVER_ERR` passes `""`, which `_writer:string_repeated` hands to `ipairs` (`protobuf.lua:290-294`). | `r0-01-login`, `r0-02-city`, `r1-01-friends`, `r1-02-after-push`, `r1-03-city-after`, `logcat-r0-login.txt`, `logcat-r1-friends.txt`, `logcat-r1-close.txt`, `server-a.err.log`, `db-after-a.db` |
| (b) | Guide 11700 at level 25 (gates B5) | **FAIL**: stops at 11710, never saved as 11750 | Login on `throwaway-L25-g` (level 25, guide 11700 reported as is): `准备播放引导..11700` ×8 at login (`11701 << self.saveGuideId`, `GuideToMainScene`); the Princess "The Arena is open! Go fight to your heart's content!" with the hand on Arena. Tap Arena → `sendguide 11700`, `14:22:50 INFO loa.guide guide_id 11700 saved for player 1`, `开始检查引导...11710`, `准备播放引导..11710`, **`没有找到对应引导的node 11710`**; the arena hub opens with no hand. Back → city with no prompt. Tap Trial → the carousel registers 14303, 11810, 11630, 12730 (`在模块 TryTypeSelectBasePanel 注册引导点 ...`) and **not** 11710, every check ends in `没有找到对应引导的node 11710`, the guide falls back to 11701 → 11700, `GuideToMainScene` puts the player back in the city with the same Arena prompt, and **`LUA ERROR: RPGGame.lua:751: attempt to index field 'ui' (a nil value)`** in `switchUI` (from `openUIById` of the Trial button). Why, from the client: only `TryTypeSelectBasePanel:init` calls `initGuidePoint` (`TryTypeSelectBasePanel.lua:204, 224-228`); the arena hub `ArenaTypeSelectPanelNew` overrides `init` (`:48`) and never calls it, and the Trial window loads `TryTypeSelectPanelNew` (`TryTypeSelectUINew.lua:14`), a plain `MMEventNode` with `guideIdAry = {14303,11810,11630,12730,0,0,0}` (`:46`). The copy ends with `guide_id` 11700. | `r2-01-city`, `r2-02-arena-tap`, `r2-03-arena-wait`, `r2-04-city-back`, `r2-05-trial`, `logcat-r2-login.txt`, `logcat-r2-arena.txt`, `logcat-r2-trial.txt`, `server-L25g.err.log`, `db-after-L25g.db` |
| (c) | Merchant timer: `5_2129 {type 2}` after the stay | **recorded**: no 329986 float seen; the merchant walks out | Login on `throwaway-c72-m`: `14:26:21 INFO loa.mystery merchant of store 2 still in town for player 1: 5_2020 re-sent`, logcat `key=5_2020 ... len=168`, the stall stands at the right of the city. The merchant was not opened (deviation: the stall was not recognised as the merchant until it left). At the end of the stay: `神秘商人时间到了，给后端发消息要走了`, `id_5_2129` → `14:28:22 merchant of store 2 left player 1`, `QueryOrRefreshStoreInfoRes refused 329986: store 2: gone`, logcat `key=5_2130 ... "status" = 329986 len=4`, then `key=5_2022 {store 2}`, `说拜拜走人咯`, a second `5_2129` → second 329986 (no third). Repeated on `throwaway-c72-m2` with a burst at the end (`14:31:06.992` the timer, `14:31:07.040` `5_2130`, `.076` `5_2022`, `.107` `说拜拜走人咯`, `.139` the second `5_2130`): frames at about +0 s, +2 s, +4 s and +6 s show no floating text; the last shows the heroes' farewell bubbles ("See Ya!", "Saving up.", "Maybe next time...", "Bye~") and the stall gone. `LUA ERROR` 0 in both captures. | `r3-01-city`, `r3-02-swipe`, `r3-03-after-stay`, `r4-01-city`, `r4-02-leave-1` to `r4-06-leave-5`, `logcat-r3-login.txt`, `logcat-r3-stay.txt`, `logcat-r4-stay.txt`, `server-m.err.log`, `server-m2.err.log`, `db-after-m.db`, `db-after-m2.db` |
| greps | Server and logcat | server 0 / logcat 2, both seen above | `grep -cE "Traceback\|ERROR"` = **0** in all 8 server logs (`server-{a,L25g,m,m2}.{err,out}.log`); "undecodable" 0, "no handler" 0, `134_2001` 0. Logcat `FATAL` 0 in all 9 captures; `LUA ERROR` 1 in `logcat-r1-friends.txt` (the probe's `5_2458`), 1 in `logcat-r2-trial.txt` (`RPGGame.lua:751`), 0 in the other 7. Upload starts (`错误日志开始上传`) 2, sends of service 134: 0. | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) does not arrive** → **B2 is dropped** and 40020 stays off. Lua errors stay in logcat only.
   C1 registers nothing for `clientlog`; the Wave 7 total stays **309**.
2. **(b) stops at node 11710** → **B5 is dropped**: `guide.REPORTED_AS_FINISHED = {11700: 11750}`
   stays at every level. Reporting 11700 as is from level 25 would strand the player in the
   11701 → 11700 loop with an Arena prompt that leads nowhere, and a Trial tap raises
   `RPGGame.lua:751`.
3. **(c)**: the leave works (`5_2022` closes the stall, `LUA ERROR` 0); the 329986 header status shows
   no float in the frames. Nothing for Wave 7; a Wave 8 note only if the float matters.

Copies (all in `C:/tmp/loa-run22a/`, never served from `data/`): `prep-c72.db` (run 20's, unchanged),
`prep-L25-g.db`, `prep-c72-m.db`, `prep-c72-m2.db`, `throwaway-{a,L25-g,c72-m,c72-m2}.db`,
`db-after-{a,L25g,m,m2}.db`; `QA-DELETE-ME-prep-L25-g.txt`, `QA-DELETE-ME-prep-c72-m.txt`,
`QA-DELETE-ME-prep-c72-m2.txt`. Logs: `server-{a,L25g,m,m2}.{err,out}.log`, `logcat-*.txt` (9),
`sha1-before.txt`, `sha1-after.txt`. Helpers as run 21 with paths changed, plus `mk.py` (run 17),
`mkmerchant.py` and `srv/probe_22a.py`. Frames: `C:/tmp/loa-run22a/frames/` (19 frames, JPEG q85; not
copied into `docs/screens/`).

### Run 22 (01-12-2026): Wave 7 guild rename, mass mail, search add and the ancient-arena offer

Plan B2 Wave 7 C2 and ACC-W7. Server: `master` HEAD **`5cbfbde`** (A2 `b53f342`, B3 patch 34
`e34a86e`, B4 `a1a07f9`, B1 `d04fe7b`/`bf50e92`, fixes `905b94c` and `5cbfbde`; C1 a no-op, 309
handlers), exported with `git archive HEAD` into `C:/tmp/loa-run22/srv/` (`settings.toml` copied from
run 20's `C:/tmp/loa-w6acc/srv/`, no junctions, no reparse point under `C:/tmp/loa-run22`), served by
run 8's `throwaway_server.py`. No repo code changed. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `15:45:48` and the same at `16:09:44`;
`data/player.db.pre-w7-acc` copied at `15:45` (same SHA-1). The rows ran from `15:54` to `16:09`.
AVD `LOA_API30` still running from run 20 (emulator pid 18804), left running. Single deliberate taps
with a screenshot each, except typing sequences (field, text, keyboard enter) and back-navigation
chains; no tap loop. **B2 (client error upload) and B5 (guide 11700) were dropped after run 22a**, so
the plan's rows 6 and 7 were not run.

**Step 0 (C2), patch 34 in the APK.** No reparse point under `client/android/app/src/main/assets`
(checked before the rebuild). `py -3.14 -m client.build_assets` (`15:46:06`-`15:47:02`): **44
`patched` lines**, `.../friendsChatUI/FriendFindPanel.lua` three times (31, 34a, 34b).
`JAVA_HOME="C:/Program Files/Java/jdk-21.0.10" ./gradlew.bat --no-daemon :app:assembleRelease`
**BUILD SUCCESSFUL in 3 m 40 s**, APK 364,216,834 bytes (SHA-1 `dc67cacc...`), copied to
`~/Downloads/LOA-private-release.apk`. `adb install -r`: Success (`15:51:07`-`15:51:38`),
`firstInstallTime` 27-11-2026 11:25:39, **`lastUpdateTime` 01-12-2026 15:51:33**. The installed
`base.apk` (pulled back, same SHA-1) reads, with `zipfile` (`apkcheck.py`): `FriendFindPanel.lua:88`
`self.inputTfd:setMaxLength(27);`, `:140` `if len > 27 then`, `:141`
`g_alertManager:popupMsg(g_dataManager:getErrorMessage(327964));`, `len > 6` 0 and `setMaxLength(12)` 0
left (`c00062` survives only in the comment at `:139`); patches 30-33 as run 20 (`MyApp.lua:4-5`,
`FriendFindPanel.lua:199`, `MMMsgDispatcher.lua:127, 139`, `ChallengeRoleDetailInfo.lua:381`).

The copy: `prep-c72.db` = run 20's (SHA-1 `ddcb915a...`, level 72, VIP 0, 50,389 diamonds, guild 1
`QADELETE`, ancient-arena rank 1900, no friends, no mails), **unchanged** (nothing raised; the diamonds
cover the rename and the banquet; `QA-DELETE-ME-prep-c72.txt`), served as `throwaway-r22.db` for every
row (server pid 47520, `server-r22`; after the restart pid 8688, `server-r22b`). What the client changed
is in `QA-DELETE-ME-client-actions.txt`.

**Outcome: the Wave 7 changes work in the client. The friends search adds `Medusa 2` with one
`5_2611`, the rename charges 6000 and shows everywhere without relogin (`5_2474`), the mass mail
arrives as "QADELRNGuild Mail", and the ancient arena keeps its offer across refresh, reopen, a fight
and a server restart. One cosmetic gap: a refused (spaces-only) mass mail floats the client's own
"Guild mail sent!" and no refusal float. Server `Traceback|ERROR` 0 in all 4 logs, logcat `LUA ERROR`
0 and `FATAL` 0 in all 17 captures, no unanswered id.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | APK: patch 34 read back; city with no Lua error | **PASS** | Step 0 above. Login on `throwaway-r22` `15:55:32`, city at level 72, 50,389 diamonds, `LUA ERROR` 0 (11,460 lines). | `r0-02-city`, `logcat-r1-city.txt`, `build-assets.log`, `gradle.log`, `install.log`, `apkcheck-installed.txt` |
| 2 | Friends search: add a bot by its full name; `abc` | **PASS** | Friends (0/50) → Add Friend (field placeholder still "Up to 6 characters") → `Medusa 2` → enter → OK → `15:56:59 INFO loa.friends 5_2613 player 1: bot 'Medusa 2' (rank 2, id 2000000002) is a friend now`; float "Player found, waiting for their response....", list: Medusa 2, **Offline**, Lv 72, "Guild : No Guild", Friends 1/50. Logcat: `id_5_2613`, `key=5_2614 len=0`, **one** `id_5_2611`, `key=5_2612 len=34`, cache counter `aaaaaaaaaaaaa  0` on both sends, no `5_2008`; at 9 s no "Please wait...", no dialog (run 21 row 2 was NOT REACHABLE). Add Friend → `abc` → OK → `15:57:43 WARNING ... no player named 'abc', refused 327960`, float **"Unknown player nickname"** (patch 31). | `r2-01` to `r2-08`, `logcat-r2-open.txt`, `logcat-r2-search-add.txt`, `logcat-r2-abc.txt` |
| 3 | Guild rename; the same name again | **PASS** | Guild → Lobby (QADELETE) → Rename → "Spend 6000 Diamonds to rename the Guild?" → `QADELRN` → OK → `15:59:24 INFO loa.guild player 1 renamed guild 1 'QADELETE' -> 'QADELRN' for 6000 diamonds`; logcat `id_5_2699`, `key=5_2700 len=0`, then the push `key=5_2474 len=9`; float **"Guild renamed"** (gh000001), the hall banner reads QADELRN. DB: diamond 50,389 → **44,389**, `guilds` `(1, 'QADELRN')`. Rename → `QADELRN` → OK → `16:00:08 WARNING loa.guild ChangeGuildNameRes refused 333603: name 'QADELRN'`, float **"Guild name already taken"**, diamond still 44,389. After the relaunch and restart (row 9) the hall still reads QADELRN. | `r3-01` to `r3-07`, `r9-03-lobby`, `logcat-r3-rename.txt`, `logcat-r3-same.txt`, `db-after-r3-rename.db`, `db-after-r3-same.db` |
| 3b | Profile panel (所属公会, `MyGroupInfoUI.lua:201`) after the rename, no relogin (`905b94c`) | **PASS** | Before: city avatar → "Guild: QADELETE" (`15:58`). After the rename, back to the city with no relogin → avatar → **"Guild: QADELRN"**, top bar 44,389 diamonds (`16:00`). `LUA ERROR` 0. | `r3b-01-profile-before`, `r3b-02-city`, `r3b-03-profile-after`, `logcat-r3b-profile.txt` |
| 4 | Mass mail; a spaces-only mail | **PASS** (refusal float: none seen) | Lobby → own row → Mass Mail → Compose Mail → `QADELETEmail` → Send → `16:01:58 INFO loa.mail mail 3 (template 101300) delivered to player 1: []`, `INFO loa.guild player 1 mailed guild 1 (1 members): 'QADELETEmail'`; float **"Guild mail sent!"** (h12042). Mailbox: Unread 3, "Subject: **QADELRNGuild Mail**", "From: stefan"; opened: title "QADELRNGuild Mail", "All Members: QADELETEmail", signed stefan. `mails` row `(3, 1, 101300, 'stefan', 'QADELRN', 'QADELETEmail', '[]', ...)`. Mass Mail → three spaces → Send → `16:02:30 WARNING loa.guild PresidentMassMailRes refused 327681: empty content` (`5cbfbde`); logcat `id_5_2817`, `key=5_2818 len=0`. Floats, in order: "Guild mail sent!" at about 0 s and 1 s (the client's own, before the answer), nothing at 3 s; no 327681 "Internal system error" float in any frame. No mail stored (still 3 rows). | `r4-01` to `r4-11`, `logcat-r4-mail.txt`, `logcat-r4-spaces.txt`, `logcat-r4-mailbox.txt`, `db-after-r4-mail.db`, `db-after-r4-spaces.db` |
| 5 | Ancient arena: open, refresh, reopen, fight, reopen | **PASS** | Arena → Ancient Arena, rank 1900: **1805, 1710, 1520, 1330**; `top_arena.offered` `'1805,1710,1520,1330'`. Refresh (Free) → **1744, 1423, 1374, 1351**, `offered` `'1744,1423,1374,1351'`, `refresh_count` 1, next refresh 10 diamonds. Close and reopen: **the same four**. Challenge Dark Knight 1351 → `16:04:50 INFO loa.toparena 7_3035 player 1 vs rank 1351: [1, 1, 1], rank 1900 -> 1351, coins 2196`; "Best Rank" 1351 (↑549), 2196 coins by mail. Back: rank 1351, **1283, 1215, 1080, 945**, challenges 4/5, cooldown 02:27; `offered` `'1283,1215,1080,945'`. Reopen: the same four. After the restart (row 9): the same four. | `r5-01` to `r5-09`, `r9-04-ancient`, `logcat-r5-*.txt` (5), `db-after-r5-open1.db`, `db-after-r5-refresh.db`, `db-after-r5-fight.db` |
| 6 | (B2) Error upload | **DROPPED** | Run 22a row (a): the client never sends `134_2001`. Not run. | — |
| 7 | (B5) Guide 11700 at 25 | **DROPPED** | Run 22a row (b): node 11710 is never registered. Not run. | — |
| 8 | Atomic prizes regression: Common banquet | **PASS** | Guild → Banquet Hall → Common (Cost 1000) → Host → OK → `16:06:39 INFO loa.picnic player 1 opened a mode-1 banquet at grill 2 for 1000 diamonds; treasure [(20, 204000, 2), (1, 0, 120000), (20, 1120, 40)]` (guild exploit [100] not kept); float "Banquet Chest sent to your Bag.", Effect +20, ends in 15:00. `dbdiff.py` before/after: diamond 44,389 → 43,389, gold +120,000, Large EXP Potion 76 → 116, soul stone 204000 ×2 new, `picnics` new row, **`picnic_daily` `(1, '2026-12-01', 1, 0)`** (created_count 1). | `r8-01` to `r8-03`, `logcat-r8-banquet.txt`, `db-before-r8-banquet.db`, `db-after-r8-banquet.db` |
| 9 | Relaunch and server restart | **PASS** | Force-stop, server stopped (pid 47520), `db-before-restart.db`, restarted (`server-r22b`, pid 8688, `16:07:08`), relaunch → login with no `created character`; the hall reads QADELRN, the ancient arena the stored four. `dbdiff.py`: `guilds`, `mails`, `top_arena`, `friends`, `picnics`, `picnic_daily` identical; moved: `players.energy_at` only (regen). | `r9-01` to `r9-04`, `logcat-r9-relaunch.txt`, `db-before-restart.db`, `db-after-r9-relaunch.db` |
| 10 | Greps and the unanswered ids | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in `server-r22.{err,out}.log` and `server-r22b.{err,out}.log`. "no handler" / "undecodable": 0. Logcat `LUA ERROR` 0 and `FATAL` 0 in all 17 captures. WARNINGs: `5_2613 ... 'abc', refused 327960`, `ChangeGuildNameRes refused 333603`, `PresidentMassMailRes refused 327681: empty content`, one each. Unanswered ids: none (run 21: none). | the logs above |

Findings (no repo code was changed in this run):

1. **Run 21's finding 2 is closed**: patch 34 lets a 7-27 character name through, and the search
   add of a bot takes one `5_2611` like the ladder add.
2. **A refused mass mail shows "Guild mail sent!" only.** The client floats h12042 before any answer
   (`SociatyMainEmailDetailedPanel.lua:64-67`) and the 327681 header refusal floated in no frame.
   Nothing is stored, so the only cost is the false float. Reachable only with a whitespace-only
   content (the client refuses an empty one itself, and 70 characters is its own cap).
3. **The Add Friend placeholder still reads "Up to 6 characters"** after patch 34. Cosmetic.
4. The rename float is gh000001 "Guild renamed", the same-name float 333603 "Guild name already
   taken"; the `5_2474` push (len 9) updates the profile panel without a relogin.

Copies (all in `C:/tmp/loa-run22/`, never served from `data/`): `prep-c72.db` (run 20's, unchanged),
`throwaway-r22.db` (ends with guild `QADELRN`, 43,389 diamonds, friend Medusa 2, mail 3 read, an open
banquet at grill 2, ancient-arena rank 1351), `db-after-*.db`, `db-before-r8-banquet.db`,
`db-before-restart.db`; `QA-DELETE-ME-prep-c72.txt`, `QA-DELETE-ME-client-actions.txt`. Logs:
`server-r22`, `server-r22b` (`.err.log`/`.out.log`), `logcat-*.txt` (17), `build-assets.log`,
`gradle.log`, `install.log`, `apkcheck-installed.txt`, `sha1-before.txt`, `sha1-after.txt`;
`base-installed.apk` (the pulled-back APK). Helpers as run 21 with paths changed, plus `apkcheck.py`
(patch 34 checks). Frames: `C:/tmp/loa-run22/frames/` (45 frames, JPEG q85; not copied into
`docs/screens/`).

### Run 23a (01-12-2026): the carnival window, the goddess shop, the city activity buttons and the hire selector (Plan B2 Wave 8 A1)

Server: `master` HEAD **`cad2002`**, exported with `git archive HEAD` into `C:/tmp/loa-run23a/srv/`
(`settings.toml` copied from run 22's `C:/tmp/loa-run22/srv/`, no junctions). The launcher is
`srv/probe_23a.py`, run 8's `throwaway_server.py` plus temporary changes **in the export only**
(`QA-DELETE-ME-probe_23a.txt`): every `ClientPlayer` gets `open_day = 3`; a `(5, 2581)` handler
answering `open_day 3`, `end_time` now + 4 days and all 88 `open_activity_event` rows at `progress 0,
status 0` except 10000 `status 1`, 10100 `progress 1, status 1`, 20170 `progress 1805, status 1` and
10300 `status 1`; a `(5, 2583)` handler that logs the decoded body and answers `prizes [(9, 0, 10)]`;
`shop.CURRENCY_FIELDS[52] = "angel_money"`, `SHORT_STATUS[52] = 327946`; a `(5, 2347)` handler
answering one rent, the strongest hero of arena bot 1804 (`bots.bot`); `5_2327` and `5_2433` log
their decoded bodies and answer as the real handlers; every `activity.CLOSED_IDS` call logs a `PROBE
closed` line. Launch flags (argv 2): `refuse` = the status-less closed ids also set
`session.reply_status = 327974`; `stockcarnival` = `5_2581`/`5_2583` go back to the closed stub;
`hireunit` = `5_2327` adds the hired bot hero's fight unit to `team_base.units` at its
`renter_units` slot (row d2, a deviation, below). No repo code changed, no APK rebuild (installed
`lastUpdateTime` 01-12-2026 15:51:33, run 22's). AVD `LOA_API30` still running (app pid 12686 at the
start; relaunched twice), left running. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `17:28:45` and the same at `17:52:15`. The rows ran
from `17:35` to `17:51`. Single deliberate taps with a screenshot each, except back-navigation
chains (shop → city → Trial → Divine Ruins → Challenge) and one auto-fight button.

The copies, both from run 22's `prep-c72.db` (SHA-1 `ddcb915a...`, level 72, VIP 0, 50,389 diamonds,
guild 1, arena rank 1805): `prep-c72-a.db` = `angel_money` 3000 (`QA-DELETE-ME-prep-c72-a.txt`),
served as `throwaway-a.db` with no flag (server `server-a`, listener pid 29884) for rows (a), (b),
(c), (d); `prep-c72-a0.db` = `angel_money` 0 (`QA-DELETE-ME-prep-c72-a0.txt`), served as
`throwaway-a0.db` with `refuse,stockcarnival,hireunit` (`server-a0`, listener pid 37916) for the
short buy, (c2) and (d2).

**Outcome: (a) PASS, B1 is built. (b) PASS, B2 as planned; the short buy is refused by the client
before sending. (c) no closed id is reachable from the level-72 city except `5_2581`; under the
header refusal it floats 327974 and opens nothing, so B4 has no exception. (d) PASS on the outcome
rule, B5 is built, with one requirement the plan did not have: the fight scene raises
`BattleUnit.lua:3703` unless `QuerySelfTeamRes.team_base.units` holds the hired hero at position 6;
with that unit (d2) the fight runs to Victory and `5_2531` is recorded. Server `Traceback|ERROR` 0 in
all 4 logs, logcat `LUA ERROR` 1 (row d, the missing unit) in 23 captures, `FATAL` 0.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | Launch Carnival window and claim (gates B1) | **PASS** | City → Launch Carnival → `17:35:43 PROBE 5_2581 player 1: open_day 3, 88 events`; logcat `key=5_2582 ... len=1381`. The window **opens on day 3** ("Daily Login Gift (0/1)", Angel Trial, Angel Star Up, Half-Price tabs), red points on days 1 and 2, "Event Time Left: 3 Days 23 Hour 59". Day 1: Daily Login Gift **Claimable** (shown as `0/1`: the cell prints the `progress` the server sends, so a done task must carry `progress = num`). Main Story tab: 10100 "Clear Normal Dungeon: Chapter 1 - Death Mine" **Claimable**, the others "Go". Claim → `17:36:31 PROBE 5_2583 player 1: 3 bytes, body {'event_id': 10100}` (no `arg0`, as the Triage read); `key=5_2584 len=8`; a **Rewards** popup with **Soul Stone (Little Witch) ×5**, i.e. the row's own `drop`, not the answer's `prizes` (`SevenActivityListNode:getRewardBack` builds `MMDropRewardPanel.new(nil, cellData.drop)`, `:128-138`); OK → the row moves to the end of the list marked **已领取**, the tab's red point clears on the next redraw. Half-Price Deal (day 1): Rune Crystal (M) ×25, "Now 5000, Original 10000", **Flash Sale** button live; one tap → `17:37:51 PROBE 5_2583 ... {'event_id': 10300}`, Rewards popup Rune Crystal (M) ×25, the button turns grey. Day 5 → float **"Event not open yet"** (z00412) in the 0.4 s frame. Day 7 → the **"Launch Day 7 Free 3-Star Hero"** preview (Silver Dragon Princess, "Gifts 70 Soul Stones", "Event starts at 2 Days 23 Hour 57 until opening"). Close, back to the city. `LUA ERROR` 0. | `ra-01-carnival` to `ra-13-city`, `logcat-ra-carnival.txt`, `db-after-ra-carnival.db` |
| (b) | Goddess-trial shop, type 52 (gates nothing; B2 is built either way) | **PASS** / short buy: **client refuses first** | `throwaway-a`: Shop → Angel Trial: header coin **3,000**, five soul stones (400-800). Idol Angel ×5 (400) → Confirm Purchase → `17:39:49 INFO loa.shop player 1 bought merchandise 400000 (store 4 slot 4) for 400 in 52`; float **"Purchase successful"**, slot **Sold**, header **2,600**; logcat `"angel_money" = 2600`, `key=5_2136 len=2`, two `5_2008` (len 20, 29); DB `angel_money` 2600, `items (500000, 5)` new. `throwaway-a0` (coins 0): the prices draw red; Idol Angel → Confirm Purchase → float **"Trial Coins Insufficient"** in the 0.4 s frame, **no `5_2135` sent** (capture: only `5_2139`, `3_2009`), no server line. | `rb-01` to `rb-08`, `logcat-rb-buy.txt`, `logcat-rb-open0.txt`, `logcat-rb-short.txt`, `db-after-rb-buy.db` |
| (c) | City activity buttons, stock answers | **recorded**: none reaches a closed id | Top row and second row, one tap each: **Ranking** → Leaderboard (`5_2465`/`5_2466` len 42, the player alone); **VIP Pack** → float **"Feature locked"**, nothing sent (VIP 0); **Sign In** → December Sign-In (`5_2015`/`5_2016` len 641); **Assistant** → Angel Assistant (`5_2769`/`5_2770` len 710); **Packs** → 7-Day Login, nothing sent (client data); **Launch Carnival** = row (a); **Growth** (right column) → the development menu, nothing sent. `PROBE closed` lines in `server-a`: **0**. No Christmas tree, open fund, first recharge or turntable button in the city. `LUA ERROR` 0 in all 7 captures. | `rc-01-ranking` to `rc-06-growth`, `logcat-rc-*.txt` (7) |
| (c2) | The same under the header refusal (`refuse,stockcarnival`) | **PASS**: floats, nothing breaks | Launch Carnival → `17:48:21 PROBE closed 5_2581 OpenActivityQueryReq (statusless True, refuse True)`; logcat `key=5_2582 len=4`; float **"Event not started or already ended"** (327974) in the 0.4 s frame, no window, the city stays usable; `LUA ERROR` 0. The other buttons send no closed id (row c), so they were not re-tapped. | `rc2-01-carnival-fast`, `rc2-02-carnival-2s`, `logcat-rc2-carnival.txt` |
| (d) | Divine Ruins hire of a bot's hero (gates B5) | **PASS** on the rule; the fight **does not start** | Trial → Divine Ruins → Challenge → Floor 2 Guard (power 14643) → line-up (Power 2000, two heroes and the angel) → 佣兵 + → `17:44:29 PROBE 5_2347 player 1: body {'op': 1} -> rent hero 333000 (lv 72 q 53 star 6 power 5724) of bot 2000001804 'Lunar Priestess 1804'`, `key=5_2348 len=61`. **Select Hero** shows the card "Will of Frost", Lv 72, six stars, "Lunar Priestess 1804", "Power: 5724"; tap → check mark; OK → the card joins the line-up marked **R / Mercenary**, Power **7724**. Start Battle → "You have a new Hero available..." → OK → `5_2551` entered, then `17:45:16 PROBE 5_2327 player 1: body {'units': [500000, 0, 0, 0, 209000, 210000, 0], 'renter': 2000001804, 'renter_units': [0, 0, 0, 0, 0, 0, 333000], 'fight_type': 17}` and today's WARNING "hiring is not in Plan B1 and they are left out". The client: `雇佣类型ClientHero place=6 renter=2000001804`, then **`LUA ERROR: BattleUnit.lua:3703: attempt to index local 'heroData' (a number value)`** (`initByHeroData` ← `BattleFactoryBase:initUnitData:241` ← `getAttackers:370`). The battle scene stays empty (frames at 4 s and 9 s); the app was force-stopped. Cause, from the client: `initUnitData` builds a hired unit from `getServerAttackerInfo(side, place)`, the `team_base.units` entry whose `position` equals the place (`BattleFactoryBase.lua:171-186, 206-224`); with none, `info` stays the hero entry number. `5_2433` was not sent (the selector does not open the hero view). | `rd-01-trial` to `rd-11-after5s`, `logcat-rd-05-lineup.txt` to `logcat-rd-10-ok.txt`, `logcat-rd-fight-stuck.txt` |
| (d2) | The same with the hired unit answered (`hireunit`, deviation) | **PASS** | Same path on `throwaway-a0`: the selector shows the same card, the line-up Power 7724. `17:50:29 PROBE 5_2327 hireunit: added bot 2000001804 hero 333000 at position 6 (ability 5724)`, `key=5_2328 len=1060` (row d: 779). The fight starts with **four** attackers (angel, two heroes, the Lunar Priestess with an "R" card), auto, `17:50:51 INFO loa.godtower 5_2531 floor 5000100 team 0 won by player 1`; **Victory**, the mercenary's card on the end screen; back → the guard reads 已击败, cooldown 04:12. The `GodFightReq` table carried `"renter" = 2000001804` and `renter_units` (all 0) and decoded on the server (no "undecodable"), as the plan expected. `LUA ERROR` 0. | `rd2-01-guards` to `rd2-09-back`, `logcat-rd2-hire.txt`, `logcat-rd2-start.txt`, `logcat-rd2-fight.txt`, `db-after-rd2-fight.db` |
| greps | Server and logcat | server 0 / logcat 1 (row d, above) | `grep -cE "Traceback\|ERROR"` = **0** in `server-a.{err,out}.log` and `server-a0.{err,out}.log`; "undecodable" / "no handler" 0. WARNINGs other than `PROBE`: the `5_2327` hired-units line ×2 and, after the d2 Victory, five `5_2041 guide_id 10159/10330/10500/10540/10580 has no new_player_guide_info row, refused` (the client's post-fight guide reports; existing behaviour). Logcat `FATAL` 0 in all 23 captures, `LUA ERROR` 1 in `logcat-rd-10-ok.txt`, 0 in the other 22. | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) passes** → **B1 is built** as O-W8-1..3. Two notes for B1 from this run: the list cell
   prints the `progress` it is sent (a done daily-login task sent with `progress 0` reads `0/1`), so
   a done task carries at least `num`; and the claim popup draws the row's own `drop`, never
   `OpenActivityEventRes.prizes`, so the server must grant exactly the rolled `drop` of that row (a
   different roll would show one thing and grant another; `drops.roll` of a fixed drop is safe).
2. **(b) passes** → B2 as planned. The client checks the balance itself (red prices, "Trial Coins
   Insufficient", no send); the server's 327946 stays as the real check.
3. **(c)**: at level 72, VIP 0, no city button sends a status-less `CLOSED_IDS` id except `5_2581`,
   which under the header refusal floats 327974 with no breakage. **B4's exception list is empty.**
4. **(d) passes** (the rent shows, joins the line-up, `5_2327` carries `renter` 2000001804 and
   `renter_units[6]` = 333000) → **B5 is built** as O-W8-9, **plus**: `5_2327` must add the hired
   hero's `ClientFightUnit` to `team_base.units` with `position` = its index in `renter_units` (6
   here); without it the battle raises `BattleUnit.lua:3703` and never starts (row d). Row d2 shows
   that one unit is enough for the fight to run and end. `5_2433` is not sent by the hire selector.

Copies (all in `C:/tmp/loa-run23a/`, never served from `data/`): `prep-c72.db` (run 22's, unchanged),
`prep-c72-a.db`, `prep-c72-a0.db`, `throwaway-a.db` (ends with `angel_money` 2600, soul stone 500000
×5, carnival claims only in the probe's memory, a Divine Ruins floor entered and never finished),
`throwaway-a0.db` (ends with floor 2 guard 1 beaten), `db-after-{ra-carnival,rb-buy,rd-fight-stuck,rd2-fight}.db`;
`QA-DELETE-ME-prep-c72-a.txt`, `QA-DELETE-ME-prep-c72-a0.txt`, `QA-DELETE-ME-probe_23a.txt`. Logs:
`server-a`, `server-a0` (`.err.log`/`.out.log`), `logcat-*.txt` (23), `sha1-before.txt`,
`sha1-after.txt`. Helpers as run 22a with paths changed, plus `c.sh` (per-tap sent/received ids) and
`srv/probe_23a.py`. Frames: `C:/tmp/loa-run23a/frames/` (46 frames, JPEG q85; not copied into
`docs/screens/`).

### Run 23 (02-12-2026): Wave 8 carnival, goddess-trial coins, closed activities and the client patches

Plan B2 Wave 8 C2 and ACC-W8. Server: `master` HEAD **`63bd04f`** (Wave 8 B1-B5, C1 `5841f5a`, and
`63bd04f` store 7 in one transaction; 309 handlers), exported with `git archive HEAD` into
`C:/tmp/loa-run23/srv/` (`settings.toml` copied from run 22's `C:/tmp/loa-run22/srv/`, no junctions, no
reparse point under `C:/tmp/loa-run23`), served by run 8's `throwaway_server.py`. No repo code changed.
`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `09:39:04` and the same at
`10:14:09`; `data/player.db.pre-w8-acc` copied at `09:39` (same SHA-1). The AVD was not running; it was
booted the section 4 way (`Start-Process` pid 29800, `qemu-system-x86_64` pid 42096) and left running.
The rows ran from `09:49` to `10:13`. Single deliberate taps with a screenshot each, except typing
sequences (field, text, enter) and back-navigation chains; no tap loop.

**Step 0 (C2), patches 35 and 36 in the APK.** No reparse point under
`client/android/app/src/main/assets` (checked before the rebuild). `py -3.14 -m client.build_assets`
(`09:39:18`-`09:40:43`): **46 `patched` lines**, `FriendFindPanel.lua` three times (31, 34, 35) and
`SociatyMainEmailDetailedPanel.lua` twice (36). `JAVA_HOME="C:/Program Files/Java/jdk-21.0.10"
./gradlew.bat --no-daemon :app:assembleRelease` **BUILD SUCCESSFUL in 3 m**, APK 364,217,237 bytes
(SHA-1 `d204377f...`), copied to `~/Downloads/LOA-private-release.apk`. `adb install -r`: Success
(`09:44:04`-`09:44:10`), `firstInstallTime` 27-11-2026 11:25:39, **`lastUpdateTime` 02-12-2026
09:44:09**. The installed `base.apk` (pulled back, same SHA-1) reads, with `zipfile`
(`apkcheck.py`): `FriendFindPanel.lua:84` `createMMTextField(24, g_lan:getTxt("h05009"), ...`, `d00135`
0 left, `:88` `setMaxLength(27)`; `SociatyMainEmailDetailedPanel.lua:64-71` the module table
`mailSent`, `removeEventListener("5_2818", ...)`, `addEventListener("5_2818", function ...
floatMsg2(g_lan:getTxt("h12042")) end, ...)`, then `sendMsg("5_2817", ...)` at `:71`;
`ChangeNamePanel.lua` still holds `d00135` once.

The copies (`mkprep.py`, all from run 22's `prep-c72.db`, SHA-1 `ddcb915a...`, level 72, VIP 0, 50,389
diamonds, guild 1 `QADELETE`, arena rank 1805; each migrated by the export's `db.connect`;
`QA-DELETE-ME-prep-copies.txt`, `QA-DELETE-ME-prep-c72-v.txt`): `prep-c72.db` unchanged, served as
`throwaway-r23.db` for rows 1, 2, 6-10 (`server-r23`, launcher 45192 / listener 25912; after the
restart `server-r23b`, 45316 / 24208); `prep-c72-a.db` `angel_money` 3000 and `prep-c72-a0.db` 0 for
row 4 (`server-a` 22348 / 21608, `server-a0` 30536 / 41588); `prep-c72-t.db` an `angeltrials` row of
01-12-2026 with points 1200, stars 35 for row 5 (`server-t` 26880 / 23656); `prep-c72-c8.db` a
`carnival` row with `day1` 24-11-2026 and `carnival_claims` for the 30 done tasks of kinds 4-14
except 10100 for row 3 (`server-c8` 37060 / 37568); `prep-c72-v.db` VIP 3 for row 2's energy step
(`server-v` 33560 / 31832; deviation, below).

**Outcome: every Wave 8 change works in the client. The carnival opens on day 1, claims and sells
once, keeps its claims across a relaunch and a restart, counts an energy purchase, and mails its one
unclaimed task once after its end; the goddess shop sells for coins; the goddess-trial mail 1160 pays
once at login; the refused mass mail floats only its refusal; the Add Friend field names the friend;
a bot's hero fights in the Divine Ruins to Victory. Row 6 has nothing to show: no closed id is
reachable from the level-72 city (as run 23a). Server `Traceback|ERROR` 0 in all 14 logs, logcat
`LUA ERROR` 0 and `FATAL` 0 in all 47 captures, no unanswered id.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | APK: patches 35 and 36 read back; 46 `patched`; city with no Lua error | **PASS** | Step 0 above. Login on `throwaway-r23` `09:49:53`, city at level 72, 50,389 diamonds, the Launch Carnival button under Ranking; server `angel trials for player 1 reset for 02-12-2026` (the C1 roll, no mail: points 0) and `player 1 starts the Launch Carnival, day 1 = 2026-12-02`. `LUA ERROR` 0. | `r0-01-launch`, `r0-02-city`, `logcat-r1-city.txt`, `build-assets.log`, `gradle.log`, `install.log`, `apkcheck-installed.txt` |
| 2 | (B1) Carnival: day 1, claim 10100, day 5, day 7, half-price once, relaunch, energy +1 | **PASS** | City → Launch Carnival → `5_2581`, `key=5_2582 len=1400`; the window opens on **day 1**, "Event Time Left: 6 Days 19 Hour", Daily Login Gift **(1/1) Claimable**, tabs Daily Rewards / Main Story / Hero Level Up / Half-Price, red points. Main Story: "Clear Normal Dungeon: Chapter 1 - Death Mine" **Claimable** → tap → `09:50:47 INFO loa.carnival 5_2583 player 1 claimed carnival event 10100 (kind 5, 0 diamonds): [(20, 207000, 5)]`; Rewards popup **Soul Stone (Little Witch) 5**; logcat `5_2584 len=10`, two `5_2008`; `dbdiff`: `items` new `(207000, 5)`, `carnival_claims` new `(1, 10100, 1, ...)`. OK → the row moves to the end marked **已领取**. Half-Price: Rune Crystal (M) ×25, Now 5000 / Original 10000 → Flash Sale → `09:51:31 ... claimed carnival event 10300 (kind 1, 5000 diamonds): [(20, 1210, 25)]`; popup Rune Crystal (M) 25, header diamonds 50,389 → **45,389**; `dbdiff`: diamond 50389 → 45389, `items` new `(1210, 25)`. Second tap on the grey Flash Sale → the client's own float **"Already purchased. Come back next time!"**, no `5_2583` sent (capture: `5_2139`, `3_2009` only). A tap between the day 3 and day 4 tabs and then day 5 → **"Event not open yet"** (z00412) in the 0.4 s frames. Day 7 → the **"Launch Day 7 Free 3-Star Hero"** preview (Silver Dragon Princess, 70 soul stones, "5 Days 19 Hour" until opening). Relaunch → carnival: 10100 and 10300 `status 2`, `open_day 1` (logcat dump of `5_2582`); the Main Story and Half-Price red points gone. Energy: at VIP 0 the Buy Stamina dialog reads "Daily use limit reached (Used Today 0/0 times)", so the step ran on `prep-c72-v` (VIP 3): Buy Stamina 250 → 150 → OK → `10:12:44 INFO loa.buy player 1 bought 150 energy for 250 diamonds (1/3 today)`; DB `energy_buys_total` 1, carnival `energy_base` 0; carnival → `5_2582` event 40100 ("Buy Stamina 5 Times", day 4) **`progress 1`**, `status 0` (before: 0 in `logcat-r2-reopen.txt`). `LUA ERROR` 0. | `r2-01-carnival` to `r2-18-carnival-again`, `r2e-01-energy-dialog` to `r2e-03-carnival`, `logcat-r2-*.txt` (8), `logcat-r2e-*.txt` (3), `db-before-r2-claim.db`, `db-after-r2-claim.db`, `db-before-r2-buy.db`, `db-after-r2-buy.db`, `db-after-r2e-energy.db` |
| 3 | (B1) Carnival end: `prep-c72-c8` | **PASS** | Login `10:09:57`: `loa.mail mail 3 (template 100340) delivered to player 1: [[20, 207000, 5]]`, `Launch Carnival of player 1 is over: 1 unclaimed tasks mailed`; the city has **no Launch Carnival button**. Mailbox: "Launch Carnival Reward Notice", From Princess Lia, Soul Stone ×5; opened: "Yesterday you completed the Clear Normal Dungeon: Chapter 1 - Death Mine quest in the Launch ..." with the stone ×5. Relaunch → `template 100340` still once in the log, `mails` 3 rows, `carnival` `(1, '2026-11-24', 0, 0, ended 1)`. | `r3-01-city` to `r3-04-relogin-city`, `logcat-r3-*.txt` (3), `db-after-r3-login.db`, `db-after-r3-relogin.db` |
| 4 | (B2) Goddess shop: buy; 0 coins | **PASS** / short buy: **client refuses first** | `throwaway-a`: Shop → Angel Trial: header **3,000**; Soul Stone (Idol Angel) ×5 for 400 → Confirm Purchase → `10:05:15 INFO loa.shop player 1 bought merchandise 400000 (store 4 slot 3) for 400 in 52`; float **"Purchase successful"**, slot **Sold**, header **2,600**; logcat `5_2136 len=2`, two `5_2008`, `"angel_money" = 2600`; `dbdiff` `angel_money` 3000 → 2600, `items` new `(500000, 5)`. `throwaway-a0` (0 coins): Soul Stone (Frost Goddess) 600 → Confirm Purchase → **"Trial Coins Insufficient"** in the 0.4 s frame, no `5_2135` sent (capture: `3_2009` only), no server line (as run 23a). Store 21 not opened. | `r4-01-shop` to `r4-09-short-1s`, `logcat-r4-*.txt` (7), `db-before-r4-buy.db`, `db-after-r4-buy.db` |
| 5 | (B2) Goddess-trial mail 1160 at login; a second login | **PASS** | Login on `throwaway-t` `10:07:26`: `angel trials for player 1 reset for 02-12-2026`, `mail 3 (template 1160) delivered to player 1: [[20, 1200, 60], [1, 0, 120000], [52, 0, 2100]]`, body `1|35|0`. Mailbox: "Angel Trial Ranking Rewards", From Angel Trial Commander; opened (scrolled): "Yesterday you ranked **No.1** in the Angel Trial. Your **35** remaining Stars were converted into **0** Gold", attachments 60 / 120000 / 2100. `angeltrials` → day 2026-12-02, points 0. Relaunch → `template 1160` once in the log, `mails` (1120, 1110, 1160). | `r5-01-city` to `r5-05-relogin-city`, `logcat-r5-*.txt` (3), `db-after-r5-login.db`, `db-after-r5-relogin.db` |
| 6 | (B4) Closed activities | **NOT REACHABLE** (as run 23a) | Ranking (`5_2465`), VIP Pack ("Feature locked", nothing sent), Sign In (`5_2015`), Assistant (`5_2769`), Packs (7-Day Login, nothing sent), Growth (menu, nothing sent): no id of `activity.CLOSED_IDS` sent; `server-run activity: answering closed` lines 0. With `5_2581`/`5_2583` moved to `carnival`, no city button reaches a closed id at level 72 / VIP 0, so the 327974 header float was not seen in the client; it rests on the B4 test (`test_status_less_closed_answer_carries_327974_in_the_header`) and run 23a row (c2). | `r6-01-ranking` to `r6-06-growth`, `logcat-r6-*.txt` (6) |
| 7 | (B3) Mass mail; a spaces-only mail | **PASS** | Guild → Lobby → own row → Mass Mail → `QADELETEw8mail` → Send → `09:57:03 INFO loa.mail mail 3 (template 101300) delivered`, `player 1 mailed guild 1 (1 members)`; logcat `id_5_2817`, `key=5_2818 len=0`; **"Guild mail sent!"** in the 0.5 s frame. Spaces-only → `09:57:35 WARNING loa.guild PresidentMassMailRes refused 327681: empty content`, `key=5_2818 len=0`; frames: **"Internal system error"** at 0.4 s, nothing at 1 s and 3 s, **no "Guild mail sent!" in any frame**. Mailbox: "QADELETEGuild Mail" From stefan; no second guild mail stored (`mails` 3 rows). | `r7-01-guild` to `r7-14-mailbox`, `logcat-r7-mail.txt`, `logcat-r7-spaces.txt`, `logcat-r7-mailbox.txt`, `db-after-r7-spaces.db` |
| 8 | (B3) Add Friend hint; Profile rename | **PASS** | Friends → Add Friend: the field reads **"Enter the nickname of the friend to add"** (yellow, wider than the field; cosmetic, below). City avatar → Change Name: **"Up to 6 characters"**, "First rename is free". | `r8-01-friends` to `r8-04-rename`, `logcat-r8-*.txt` (2) |
| 9 | (B5) Divine Ruins: hire a bot's hero, fight | **PASS** | Trial → Divine Ruins → Challenge → Floor 2 Guard (14643) → line-up Power 2000 → 佣兵 + → `5_2347`, `key=5_2348 len=346`; **Select Hero** lists six bot heroes (Will of Frost "Lunar Priestess 1804" 5724, Vampire Prince "Skeleton Archer ..." 6134, Amazon Huntress "Mermaid 1802" 5602, Night Watchman, Medusa, Chrono Empress). Will of Frost → check → OK → the card joins marked **R / Mercenary**, Power **7724**. Start Battle → tip → OK → `10:01:14 INFO loa.team 5_2327 hired hero 333000 of bot 2000001804 joins at position 6`, `team of 3 unit(s) [(4, 209000), (5, 210000), (6, 333000)]`, `key=5_2328 len=1060`; the fight shows the Will of Frost with an R card; auto → `10:01:31 INFO loa.godtower 5_2531 floor 5000100 team 0 won by player 1`; **Victory**, the mercenary on the end screen; back → the guard reads 已击败, cooldown 04:11. `LUA ERROR` 0. | `r9-01-trial` to `r9-12-back`, `logcat-r9-*.txt` (8), `db-after-r9-fight.db` |
| 10 | Relaunch and server restart | **PASS** | Force-stop, server stopped (listener 25912), `db-before-restart.db`, restarted (`server-r23b`, listener 24208, `10:03`), relaunch → login, city, Launch Carnival → 10100 and 10300 `status 2`, `open_day 1`. `dbdiff.py`: `carnival`, `carnival_claims` (2 rows), `angeltrials`, `mails` (3 rows) identical; `players`: `energy_at` only (regen). | `r10-01-relaunch-city`, `r10-02-carnival`, `logcat-r10-*.txt` (2), `db-before-restart.db`, `db-after-r10-relaunch.db` |
| 11 | Greps and the unanswered ids | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in all 14 server logs (`server-{r23,r23b,a,a0,t,c8,v}.{err,out}.log`); "undecodable" / "no handler" 0. Logcat `LUA ERROR` 0 and `FATAL` 0 in all 47 captures. WARNINGs: `PresidentMassMailRes refused 327681: empty content` once, and the five post-fight `5_2041 guide_id 10159/10330/10500/10540/10580 ... refused` (as run 23a d2). Sent ids without an answer key: `5_2039` (no Res; answered by the `5_2008` ident-10 push) and `150_2059` (sends nothing, logged), both by design; none new against run 22. | the logs above |

Findings (no repo code was changed in this run):

1. **The mass-mail float now follows the answer** (patch 36): success floats h12042, a refusal floats
   only its header code. This is also the client-side proof of the listener rule now in
   `docs/protocol.md` open question 1: a header refusal floats only for an id with a listener.
2. **Energy purchases need VIP ≥ 1** (client data, "Used Today 0/0" at VIP 0); the carnival's kind-10
   tasks cannot progress on a VIP 0 account. Deviation 1 below.
3. Cosmetic: the Add Friend hint is wider than its field; a bot rent's "From <name> <rank>" line
   overlaps the next card's in the hire selector; the carnival end mail's stock text says "Yesterday".
4. On the level-72 test copy the day-1 stage tasks seen besides 10100 (Elite Chapter 1, Normal and
   Elite Chapter 3, Normal and Elite Chapter 12) read "Go": those stages are not cleared on that copy
   (data, not a defect).

Deviations: (1) the energy sub-step of row 2 ran on a sixth copy, `prep-c72-v` (VIP 3), because VIP 0
cannot buy energy; (2) the first "day 5" tap landed between the day 3 and day 4 tabs (same z00412
float), so a second tap was made on day 5 itself; (3) row 6 could not show the 327974 float, as no
closed id is reachable.

Copies (all in `C:/tmp/loa-run23/`, never served from `data/`): `prep-c72.db` (run 22's, unchanged),
`prep-c72-{a,a0,t,c8,v}.db`, `throwaway-{r23,a,a0,t,c8,v}.db`, `db-before-*.db`, `db-after-*.db`;
`QA-DELETE-ME-prep-copies.txt`, `QA-DELETE-ME-prep-c72-v.txt`. Logs: `server-{r23,r23b,a,a0,t,c8,v}`
(`.err.log`/`.out.log`), `logcat-*.txt` (47), `build-assets.log`, `gradle.log`, `install.log`,
`apkcheck-installed.txt`, `sha1-before.txt`, `sha1-after.txt`; `base-installed.apk`. Helpers as run 23a
with paths changed (`h.sh`, `c.sh`, `save.sh`, `start.sh` on `throwaway_server.py`, `stop.sh`,
`snap.py`, `dbdiff.py`), plus `mkprep.py` and `apkcheck.py` (patches 35 and 36). Frames:
`C:/tmp/loa-run23/frames/` (80 frames, JPEG q85; not copied into `docs/screens/`).

### Run 24a (02-12-2026): the tournament windows, the relay fight, the defence and the cross-server shop tabs (Plan B2 Wave 9 A1)

Server: `master` HEAD **`6f64a6b`**, exported with `git archive HEAD` into `C:/tmp/loa-run24a/srv/`
(`settings.toml` copied from run 23's `C:/tmp/loa-run23/srv/`, no junctions). The launcher is
`srv/probe_24a.py`, run 8's `throwaway_server.py` plus canned handlers **in the export only**
(`QA-DELETE-ME-probe_24a.txt`): `151_2041`/`151_2001` answer the state of the launch flag (`state3`,
`state5`) and an end of now + 1 day; `151_2003` six arena bots at 1500, 1600, 900, 1000, 200, 300 (stars
1, 1, 2, 2, 3, 3; `ability` = the sum of bots r, r+1, r+2), point 120, star 4, rank 812, treasures
[T, F, F], refresh 100, fights 7/10, buys 0/30; `151_2017` the tapped bot's three teams (own id → the
`top_arena` line-ups, rank 120); `151_2015` logs the decoded body, answers `final_result 1` with rounds
W, L, W, W, each a `fightreport.save` report of fight type 22 and O-W9-7 `stats` (winner hp 60/100,
loser 0 and died), plus `point_award 20, money_award 100, now_point 140, now_point_rank 700` (state
3) or `master_rank 114` and four new enemies 108, 102, 91, 80 (state 5); `151_2029` rank 120, refresh
100, enemies 114, 108, 96, 84, `hour_award 70`, `timestamp` now and the login `time_zone_offset`
(7200); `151_2019`/`151_2025` the last probe fight and its detail; `151_2031`/`151_2033` 50 bot rows;
`151_2021` logs the units and answers empty; `151_2037` logs the body and answers `{812, 812, 120}`;
`shop.CURRENCY_FIELDS[72] = "cross_money"`, `SHORT_STATUS[72] = 338033`, and `ClientPlayer.
tounament_point` = `players.cross_money` when the copy has that column (deviation 1). Flag
`refuse2041`: `151_2041` answers with `session.reply_status = 328050`. The handlers were dry-run
offline first (`dry.py`, on a scratch copy since deleted). No repo code changed, no APK rebuild
(installed `lastUpdateTime` 02-12-2026 09:44:09, run 23's). AVD `LOA_API30` was running (left by
run 23) and is left running; the app was force-stopped between rows and at the end. `data/player.db`
SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `12:16:07` and the same at `12:43:49`. The rows ran
from `12:23` to `12:43`. Single deliberate taps with a screenshot each, except frame series after one
tap (fight end float, login) and short back/close chains.

The copies (`mkprep.py`, from run 22's `prep-c72.db`, SHA-1 `ddcb915a...`, migrated by the export's
`db.connect`): `prep-c75.db` = `level` 75 (`QA-DELETE-ME-prep-c75.txt`, SHA-1 `a4abaee8...`);
`prep-c75-s.db` = that plus a temporary `players.cross_money` column (`ALTER TABLE` on this copy only)
at 5000 (`QA-DELETE-ME-prep-c75-s.txt`). Served as `throwaway-a` (state 3, launcher 40064 / listener
27900), `throwaway-b` (state 5, 23072 / 44096), `throwaway-s` from `prep-c75-s` (state 5, 42404 /
28344), `throwaway-d` on the **stock** export with `throwaway_server.py` (30732 / 35464) and
`throwaway-e` (`refuse2041`, 10656 / 40064). Every listener was killed with `stop.sh`; no launcher was
left running.

**Outcome: (a) PASS, B1 is built. (b) PASS, B2 is built and B3 keeps `151_2019`/`151_2025`.
(c) PASS, B4 as planned. (d) as the Lua predicted: an empty window and `CrossServerUI.lua:689` on
close. (e) differs from the plan: no float at login, card 3 is blank (not s00071), and the entry is not
blocked. Server `Traceback|ERROR` 0 in all 10 logs, logcat `LUA ERROR` 3 (all in row d, the stock
close) in 49 captures, `FATAL` 0.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | State 3: card 3, score window, opponent, relay fight, replay, boxes, rank board (gates B1) | **PASS** | Login `12:23:35`, `PROBE 151_2041 player 1: state 3`, `key=151_2042 len=8`. Arena: card 3 **"Cross-Server Showdown / Current Points Stage"** (s00001). Tap → `151_2001`/`151_2003`, `151_2002(8)`, `151_2004(406)`. The window draws **six opponents** (one, one, two, two, three, three stars; names "-Guardian 1500" ... "-Snow Empress 300", the empty `district_name` prints a leading "-"), Power = the sum sent, the star bar **4/10** with box 1 stamped 已领取, **"Points: 120 Rank: 812"**, refresh 100, **"Qualifiers end in 23 Hou[r]..."**, attempts **7/10**. Dark Knight 200 → `151_2017 {player_id {H32 1, L32 2000000200}}`, `151_2018(377)`: three teams with powers 84934/42716/42685, Skip (10 diamonds), Challenge, View, "Remaining 7/10 times". Challenge → stand-to panel (own three teams from the client's saved file, "Power 5000" each, vs the three bot teams); Challenge → `151_2015` **decoded**, 349 bytes (below), `151_2016(504)`. The fight panel plays **Match 1-4** (W, L, W, W), green hp bars on the winners, the beaten side greyed, **我方胜利!**; the end float **"Points Earned: 20    Ranked Match Tokens Earned: 100"** (second fight on Guardian 1500, frame `a-14-fight2-11`; the first fight's float fell between frames). Replay of match 4 → `211_2251`, `211_2252(3567)`, a **fight scene** (both teams), **Victory**; continue → the client re-sends `151_2001`/`151_2003` and reopens the fight panel as a report (Match 1-3 rows with replay buttons). Back → score window: the beaten opponent is a **tombstone**, star bar **5/10**, **Points 140, Rank 700**, attempts **6/10** (all local), the score-coin header still **0** (the fight listener adds nothing, settled 7). Box 1 → "Bronze Chest 5/3", score coins 125 + two items, **Claimed** (no send). Box 2 → "Silver Chest 5/7", Claim → **"Not enough Stars. Keep trying!"**, no `151_2009` sent. 排行 → `151_2031 {index 0}`, `151_2032(2328)`: Rank board, Rose Knight 1 2999 ..., **"My Rank: Outside Top 300  Points: 120"**, "Top 300 advance to the Masters"; behind it the score panel's rank turned back to **812** (the board's `self_rank` rewrites it). Back → city. `LUA ERROR` 0. | `a-01-city` to `a-20-closed`, `logcat-a-*.txt` |
| (b) | State 5: ladder, clock, opponent, challenge, defence, reports (gates B2, B3) | **PASS** | Card 3 **"Current Masters Stage"** (s00002). Enter → `151_2001`, `151_2029`, `151_2030(271)`; `PROBE 151_2029 ... timestamp 1796207472, tz 7200`. The ladder draws **four opponents** "-Elf King 114" ... "-Last of the Vampires 84" with "R[ank] 114" (the number overprints the English label), LV.75 and powers; **"My Rank: 120 th"**, "Climb 20 more ranks to boost your rew[ards]", "Masters 23 Hour 59 ..."; Princess Lia's talk **"So far you've earned 70 Masters Tokens in milestone rewards"** (`hour_award`). Clock: city header 12:30 before entry, **12:33 after leaving at host 12:33:46**; the ladder countdown read 23:59 → 23:58 → 23:57 as minutes passed. Defence (the 防守 button, deviation 2) → `151_2017 {H32 1, L32 1}` → "Defense Lineup" with the three ancient-arena teams, Adjust, Confirm Lineup → `151_2021`, `151_2022(0)`, float **"Lineup Saved"**; logged units **`[502000, 206000, 315000, 0, 210000, 309000, 209000, 501000, 202000, 203000, 201000, 104000, 200000, 0, 500000, 101000, 102000, 100000, 300000, 103000, 0]`** = per team angel then heroes 1-6 (settled 10's order). Elf King 114 → `151_2017`, rank 114: teams 1-2 shown, **team 3 hidden ("?")** (`TOP_ARENA_TEAM_HIDE_RULE`); no Skip in the master match. Challenge → stand-to → Challenge → `151_2015` with **`"defender_rank": 114`**, `151_2016(737)`; Match 4 我方胜利!. Back → ladder **"My Rank: 114 th"**, the four `master_enemys` 108, 102, 91, 80 drawn, attempts 6/10. 战报 → `151_2019`, `151_2020(73)`: **"Battle Report"** row 胜, green ↑**6**, "-Elf King 114", "Just now", magnifier → `151_2025 {report_id 1}`, `151_2026(733)`: the report panel with Match 1-4, both sides' teams and replay buttons. Back to the city: no error. `LUA ERROR` 0. | `b-01-city` to `b-15-city-clock`, `logcat-b-*.txt` |
| (c) | Shop: tournament tabs, store-16 locks, one store-15 buy (gates B4) | **PASS** | `throwaway-s` (cross_money 5000). Shop → tabs scrolled → **"Qualifier Shop"** → `151_2037`, `5_2129` for **store 17** (the tab opens on its "Mystic Soulstone" sub-tab; "Other" is store 15), header **5,000**, "Best Rank: 812". `PROBE 151_2037 player 1: body {'player_id': 1, 'player_district': 1}`. Other → store 15 (artifact shards at 1000) → Frostheart Greaves Shard ×10 → Confirm Purchase → `5_2135`, `5_2136(2)`, two `5_2008`; `12:36:36 INFO loa.shop player 1 bought merchandise 1500190 (store 15 slot 0) for 1000 in 72`; float **"Frostheart Greaves ShardX10 Purchase successful"**, header **4,000**, logcat `"cross_money" = 4000`; `dbdiff` `cross_money` 5000 → 4000, `items` new row (…, 10). **"Masters Shop"** → `151_2037`, store **18** first ("Final Rank: 120", master-coin header 0, prices red, the six rows seen open); Other → store **16**: every row seen (12 of 24, two pages) greyed with "Unlocks at final rank..." (the number cut off), as the client's strict rule gives for `min_rank` 1-100 at rank 120. | `c-01-shop` to `c-10-store16-s4`, `logcat-c-*.txt`, `db-after-c.db` |
| (d) | Stock server of this export, `prep-c75` copy | **recorded** | Login: `151_2042(4)` (season 0/0). Card 3 reads **"Cross-Server Showdown"** with **no status line**. Tap → `12:40:04 INFO loa.net no handler for 151_2001 TounamentQueueReq, answering a zero stub`, `151_2002(4)`: a window with the background, the coin bar, "Tap an opponent to view and challenge" and **no panel**. Back → **`LUA ERROR: CrossServerUI.lua:689: attempt to index field 'aranaPanel' (a nil value)`** ×3 (`onExit` ← `removeFromParent` ← `BaseUI close` ← `RPGGame.lua:660 switchUI`); the selector redraws and stays usable. | `d-01-arena-select`, `d-02-enter`, `d-03-back`, `logcat-d-03-back.txt` |
| (e) | `refuse2041`: 328050 in the header at login | **recorded, not as the plan expected** | `PROBE 151_2041 player 1: refused 328050 in the header`; logcat `151_2042 len=4`, dumped `{season_state = 0, season_state_end_time = 0}`. **No float** in the login frames (+1 s loading screen, +6 s city): the `151_2042` listener is registered with `isRecError = true` (`view/RPGGame.lua:328-332`, 4th argument), which suppresses the dispatcher's float (`net/MMMsgDispatcher.lua:98-116`), and it still caches the answer. Card 3: **blank, as on the stock server**, not s00071: the Res's required `season_state` decodes as 0, so `ArenaTypeRenderNew:getInfoStr` takes the `season_state ~= nil` branch and never reads `status` (`:218-252`); `noEntry` stays false. Tap → `151_2001` sent (the probe still answers it, state 3) → the score window opens. | `e-01-login-1`, `e-01-login-2`, `e-02-arena-select`, `e-03-enter-fast`, `e-03b-enter`, `logcat-e-*.txt` |
| greps | Server and logcat | server 0 / logcat 3 (row d) | `grep -cE "Traceback\|ERROR"` = **0** in `server-{a,b,s,d,e}.{err,out}.log`; "undecodable" 0; "no handler" 1 (row d's `151_2001`, by design). WARNINGs other than `PROBE`: the five post-replay `5_2041 guide_id 10159/10330/10500/10540/10580 ... refused` (as run 23a d2). Logcat `FATAL` 0 in all 49 captures; `LUA ERROR` 3 in `logcat-d-03-back.txt`, 0 elsewhere. | the logs above |

The decoded bodies (server log, verbatim):

- `151_2015`, state 3 (`12:25:18`, 349 bytes): `{"defender_id": {"H32": 1, "L32": 2000000200}, "attacker_teams": [{"heroes": [{"entry": 206000, "level": 72, "star": 6, "quality": 53, "fightAbility": 1000, "position": 1}, {"entry": 315000, ... "position": 2}, {"entry": 0, "level": 0, "star": 0, "quality": 0, "fightAbility": 0, "position": 3}, {"entry": 210000, ... "position": 4}, {"entry": 309000, ... "position": 5}, {"entry": 209000, "level": 74, ... "position": 6}], "angel": {"angelEntry": 502000, "level": 72, "star": 1, "fightAbility": 0}}, {"heroes": [202000, 203000, 201000, 104000 (level 74), 200000, entry 0 at 6], "angel": 501000}, {"heroes": [101000, 102000, 100000, 300000 (level 1), 103000, entry 0 at 6], "angel": {"angelEntry": 500000, "level": 60, ...}}]}`; **no `defender_rank`** (unset).
- `151_2015`, state 5 (`12:32:21`, 351 bytes): the same teams, `defender_id {H32 1, L32 2000000114}`, **`"defender_rank": 114`**.
- `151_2021` (`12:31:40`): 21 units, above.
- `151_2037` (`12:36:01`, again on the Masters tab): `{'player_id': 1, 'player_district': 1}`.

Outcome rules for Phase B (plan A1):

1. **(a) passes** → **B1 is built.** Notes for B1 from the client: `attacker_teams` always holds
   **six** `heroes` per team, empty slots as `entry 0` at their `position`, and an angel; the levels
   and `fightAbility` (1000 per hero, 0 per angel) come from the client's saved line-up file and are
   stale, so O-W9-7's "owned rows only" is required, not optional. The score match sends **no
   `defender_rank`**. After a fight the client marks the opponent beaten, adds its stars, takes one
   attempt and sets point/rank from the answer by itself; after a replay it re-asks `151_2001` and
   `151_2003`, so `151_2003` must already hold the fight's result. A box claim with too few stars is
   refused by the client (no `151_2009`).
2. **(b) passes** → **B2 is built** (`MASTER_PHASE = True`). The `151_2030` timestamp left the
   clock right; `defender_rank` arrives; the defence save sends 21 units in settled 10's order; the
   own info is asked as `{H32 1, L32 <own id>}`.
3. The report list and detail draw → **B3 keeps `151_2019`/`151_2025`** and the boards. Note for B3:
   `151_2032.self_rank` overwrites the score panel's rank, so it must equal `151_2003.rank`.
4. **(c) the buy succeeds** → **B4 as planned.** The client needs `QueryMyselfRes.tounament_point`
   to hold the coins (A2) or it shows 0 and prices red; store 16 locks every row at rank 120 (all
   `min_rank` ≤ 100), consistent with the strict `<`.
5. **(d)** recorded: today's stock server opens an empty window and raises `CrossServerUI.lua:689`
   on close (three `LUA ERROR` lines), as the plan read it.
6. **(e)** recorded: a header refusal on `151_2041` shows **no float** and leaves card 3 **blank**
   with entry allowed, because the cached Res always carries `season_state`. The plan's drop
   fallback ("answer `151_2041` with 328050 if no login float") would not show s00071 or block entry;
   a `season_state` the client does not know is what the card treats as blank. Moot while B1 is built.

Findings (no repo code was changed):

1. Cosmetic: an empty `district_name` prints a leading "-" before every bot name ("-Guardian
   1500"); the ladder's "Rank" label is overprinted by the number ("R114k"); store 16's "Unlocks at
   final rank" runs past the cell and the rank is cut off; the stand-to and defence panels show
   "Power 5000" per own team (the client's own file, five heroes × 1000), not the server's powers.
2. The Qualifier Shop tab opens on store 17, the Masters Shop tab on store 18; stores 15 and 16 are
   their "Other" sub-tabs. `151_2037` is sent on each tab open.

Deviations: (1) the probe sets `ClientPlayer.tounament_point` from the copy's temporary
`cross_money` column, since without it the client shows 0 coins and would refuse the buy before
sending; (2) the defence panel was opened by a tap meant to dismiss the hour-award talk (it landed on
防守); Confirm Lineup saved the shown line-up, the Adjust editor was not opened, so no line-up was
edited; (3) row (a) fought twice (Dark Knight 200, then Guardian 1500) because the first fight's end
float fell between frames; (4) row (e)'s probe still answered `151_2001` with state 3, so the entry
opened the score window (the plan expected a s00072 popup, which needs a cached `status` the client
never reads, see e); (5) store 16: 12 of 24 rows seen, store 18: the first six; (6) `151_2033` (the
ladder's rank board) and the ladder's refresh were not tapped.

Copies (all in `C:/tmp/loa-run24a/`, never served from `data/`): `prep-c72.db` (run 22's,
unchanged), `prep-c75.db`, `prep-c75-s.db`, `throwaway-{a,b,s,d,e}.db`, `db-after-{a,b,c,e}.db`;
`QA-DELETE-ME-prep-c75.txt`, `QA-DELETE-ME-prep-c75-s.txt`, `QA-DELETE-ME-probe_24a.txt`. Logs:
`server-{a,b,s,d,e}` (`.err.log`/`.out.log`), `logcat-*.txt` (49), `sha1-before.txt`,
`sha1-after.txt`, `startpid-*.txt`. Helpers as run 23 with paths changed (`h.sh`, `c.sh`, `save.sh`,
`start.sh`, `stop.sh`, `snap.py`, `dbdiff.py`), plus `mkprep.py`, `dry.py` and `srv/probe_24a.py`.
Frames: `C:/tmp/loa-run24a/frames/` (65 frames, JPEG q85; not copied into `docs/screens/`).

### Run 24 (03-12-2026): Wave 9 cross-server tournament, shops 15-18 and the B5 carry-overs (ACC-W9)

Server: `master` HEAD **`b304af8`** (Wave 9 A2-A3, B1-B5, C1; 325 handlers), exported with `git archive
HEAD` into `C:/tmp/loa-run24/srv/` (`settings.toml` copied from run 24a's export; no reparse point under
`C:/tmp/loa-run24`). No repo code changed, no APK build: installed `lastUpdateTime` 02-12-2026 09:44:09
(run 23's, `firstInstallTime` 27-11-2026 11:25:39). AVD `LOA_API30` was running (left by run 24a) and is
left running; the app was force-stopped between rows and at the end. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `02-12-2026 16:20:43` and the same at `03-12-2026
08:51:08`; `data/player.db.pre-w9-acc` copied first (same SHA-1). The rows ran from `08:16` to `08:51`
host time on 03-12-2026. Single deliberate taps with a screenshot each, except frame pairs after one tap
(floats), typing (field, text, enter), back/close chains and the swipes that scroll a list.

**The clock.** `srv/acc_24.py` (export only, `QA-DELETE-ME-acc_24.txt`) is run 8's
`throwaway_server.py` plus a fixed offset on `time.time` and `time.time_ns`, set **before `server` is
imported**, from a target local time given on the command line. Login's `timestamp` carried it: the city
header clock read the shifted time (11:03, 22:06, 11:21) in every session. Server log timestamps are the
shifted clock; each launcher prints both clocks on its first line:

| Log | Launcher / listener | Host start | Shifted start | Rows |
|---|---|---|---|---|
| `server-a` | 49104 / 13464 | 03-12 08:16:32 | Tue 08-12-2026 11:00 (score, offset A) | 1-4, 9 (point board) |
| `server-a2` | 50036 / 24404 | 03-12 08:28:58 | Tue 08-12-2026 11:13 (restart) | 11 |
| `server-q` | 26780 / 23532 | 03-12 08:30:45 | Thu 10-12-2026 22:05 (score over) | 5, TODO 325 |
| `server-m` | 9860 / 23072 | 03-12 08:34:36 | Sat 12-12-2026 11:00 (master, offset B) | 6, 9 (master board) |
| `server-c` | 41376 / 45308 | 03-12 08:39:53 | Sun 13-12-2026 22:05 (off-season, offset C) | 7 |
| `server-s` | 48656 / 49596 | 03-12 08:42:49 | Sat 12-12-2026 11:00 | 8 |
| `server-s0` | 43016 / 8116 | 03-12 08:47:10 | Sat 12-12-2026 11:05 | 8 (short buy) |
| `server-v` | 40228 / 23112 | 03-12 08:49:12 | Tue 08-12-2026 11:20 | 10 |

Every listener was killed with `stop.sh`; all eight launchers were gone at the end.

The copies (`mkprep.py`, all from run 22's `prep-c72.db`, SHA-1 `ddcb915a...`, unchanged; each migrated
by the export's `db.connect`; `QA-DELETE-ME-prep-copies.txt`): `prep-c75.db` level 75 (served as
`throwaway-r24`); `prep-c75-q.db` + a `tournament` row of season 2026-12-07 with `point` 5000,
`decided` 0 (`throwaway-q`); `prep-c75-m.db` + a row `decided` 1, `master_rank` 150, `coins_at`
Sat 12-12-2026 10:00 (`throwaway-m` for row 6, a fresh `throwaway-c` for row 7); `prep-c75-s.db`
`cross_money` 3000, `cross_rise_money` 5000, `master_rank` 50 (`throwaway-s`); `prep-c75-s0.db` the
same with 0 coins (`throwaway-s0`, row 8's short buy); `prep-c75-v.db` VIP 3 (`throwaway-v`, row 10).

**Outcome: the Wave 9 tournament works in the client end to end except one assertion that the test
account cannot reach. Score window, relay fight won and lost, replay, three-line box, refresh, skips,
attempt purchase, both qualification and settlement mails once each, the master ladder with its hour
coins, refresh, defence edit and save, reports, both boards, the four shops with the client's own rank
lock and short-buy refusal, the VIP energy purchase, relaunch and restart: PASS. Row 6's "a fight won
takes the rank" is UNREACHABLE: the account's three teams hold 112,901 power by the relay's own sum and
every master opponent offered (ranks 105-150, twice) holds 131,010 or more (plan risk 4). Server
`Traceback|ERROR` 0 in all 16 logs, logcat `LUA ERROR` 0 and `FATAL` 0 in all 85 captures, no new
unanswered id.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 325 handlers; city at 75; card 3; `LUA ERROR` 0 | **PASS** | `hcount.py` on the export (scratch copy since deleted): `build_handlers` → **325**, the assert holds; 17 `151_*` ids registered (2001-2041 odd). Variables read: point and master ranges `10:00,22:00`, rank limit 300, treasure `3\|2702000,7\|2701000,10\|2700000`, unlock 75. Login `08-12-2026 11:02:58`: city, level 75, VIP 0, 50,389 diamonds, header clock 11:03; `151_2041` sent, `151_2042(8)`. Arena → card 3 **"Cross-Server Showdown / Current Points Stage"**. `LUA ERROR` 0. | `r1-00-launch`, `r1-01-city`, `r1-02-arena-select`, `logcat-r1-01-city.txt`, `logcat-r1-02-arena.txt`, `hcount.py`, `apk-dates.txt` |
| 2 | (B1) Score window | **PASS** | `151_2001`/`151_2003`, `151_2002(8)`, `151_2004(413)`. **Six opponents** 1, 1, 2, 2, 3, 3 stars (ranks 1391, 1878, 914, 1270, 522, 36, powers 97,330 to 175,079); the star bar **0/10** with boxes at 3, 7, 10; **"Points: Rank: Unranked"** (point 0 draws as nothing after "Points:"); **"Qualifiers end in 2 Days ..."** (Tue 11:00 → Thu 22:00); attempts **10/10**; refresh 100. The `tournament` row was made on this first request (season 2026-12-07, day 2026-12-08). | `r2-01-score`, `r2-02-score-scrolled`, `logcat-r2-01-score.txt` |
| 3 | (B1) 1★ win, replay, 3★ loss | **PASS** | Hela, Death Goddess 1391 (teams 32,598 / 31,841 / 32,886) → `151_2017`, `151_2018(386)`, Skip 500, "Remaining 10/10". Challenge → stand-to → Challenge → `151_2015`, `151_2016(1091)`, `11:04:30 INFO loa.tourpoint player 1 fought point bot 1391: result 1, +10 points`. The panel plays **Match 1-5** (W, L, W, L, W), **我方胜利!**, float **"Points Earned: 10  Ranked Match Tokens Earned: 50"**. Replay of match 5 → `211_2251`, `211_2252(3577)`, the fight scene, **Victory**; continue → `151_2001`/`151_2003` re-sent, the report panel (Match 1-3 with replay buttons), "Points 10 Rank 1934" behind. Back → score window: Hela a **tombstone**, star bar **1/10**, coin header **50**, attempts **9/10**. `dbdiff`: `players.cross_money` 0 → 50; `tournament` `fight_used` 0 → 1, `point` 0 → 10, `star` 0 → 1, enemy 1391 `win` 1, `max_point_rank` 0 → 1934; `tournament_records` +1 (phase 3, defender 2000001391, result 1, 5 rounds); `fight_reports` +5. Bombardier 36 (3★, 43,810 / 44,657 / 43,569, Skip 2000) → Challenge → `11:07:03 ... fought point bot 36: result 0, +0 points`, **我方失败!**; back: attempts **8/10**, coins still 50, Bombardier not beaten. `dbdiff`: `fight_used` 1 → 2 only, `tournament_records` +1 (result 0), `players` unchanged. The plan's "`tournament_records` +2" is the two fights together, one row each. | `r3-01-enemy` to `r3-10-score-after-loss`, `logcat-r3-*.txt` (10), `db-before-r3-fight.db`, `db-after-r3-fight.db`, `db-before-r3-loss.db`, `db-after-r3-loss.db` |
| 4 | (B1) Box, refresh, skip, buy | **PASS** | No 2★ was winnable (deviation 1), so the stars came from skips. Skip Last of the Vampires 1878 (1★): tip "Spend 500 Diamonds and 1 challenge attempt to skip the opponent and claim the victory rewards?" → OK → `151_2013`, `151_2014(9)`, `11:08:27 ... skipped bot 1878 for 500 diamonds: +10 points, +50 coins`; header 49,889, 7/10, 2/10 (the float fell before the 1 s frame). Skip Lord of Death 914 (2★, Skip 1000) → `11:09:00 ... skipped bot 914 for 1000 diamonds: +20 points, +100 coins`; frame: **"Challenge successful! Points Earned: 20 Ranked Match Tokens Earned: 100"**, 4/10, 6/10, "Points: 40 Rank: 1752". Box 1 → "Bronze Chest 4/3", Qualifier Tokens 125, Artifact Essence 50, Divine Beast Soul 20 → Claim → `151_2009`, `151_2010(24)`, `11:09:20 ... claimed the 3-star box (drop 2702000)`; popup **Rewards: Qualifier Tokens 125, Artifact Essence 50, Divine Beast Soul 20**, header 200 → **325**; `dbdiff`: `cross_money` 200 → 325, `artifact_smelt` 250 → 300, `pet_money` 200 → 220, `treasures` '000' → '100'. Refresh → `151_2005`, `151_2006(389)`, no confirm dialog: diamonds 48,889 → **48,789**, new opponents (1599, 1351, 1035, ...), star bar **0/10**; `dbdiff`: `refresh_count` 1, `star` 4 → 0, `treasures` '100' → '000', new `enemies`. Skip Imperial Sentinel 1599 (1★) → `11:09:59 ... skipped bot 1599 for 500 diamonds: +10 points, +50 coins`, float **"Challenge successful! Points Earned: 10 ... Tokens Earned: 50"**. + → "Spend 100 Diamonds to buy 1 challenge attempt?" → OK → `151_2011`, `151_2012(4)`, `11:10:18 INFO loa.tourmaster 151_2011 player 1 paid 100, bought 1`; diamonds 48,289 → 48,189, counter **5/10 → 6/10**; `dbdiff` `buy_count` 0 → 1. Re-entry → `151_2004` `can_fight_times 6`, `buy_times 1`, header **"6/11"** (the plan's "11/11" assumed no attempt used; the client keeps the denominator 10 until the window reopens). | `r4-01-vampires` to `r4-15-reenter`, `logcat-r4-*.txt` (14), `db-before-r4-skip1.db`, `db-after-r4-skip1.db`, `db-before-r4-box.db`, `db-after-r4-box.db`, `db-before-r4-refresh.db`, `db-after-r4-refresh.db`, `db-before-r4-buy.db`, `db-after-r4-buy.db` |
| 5 | (A3/B2) Qualification at Thu 22:05 on `prep-c75-q` | **PASS** | Login `10-12-2026 22:05:48`: `mail 3 (template 100390) delivered to player 1: []`, `tournament 07-12-2026 for player 1: 5000 points, final rank 1, master rank 1` (with the arena's 1120/1110). Mailbox: **"Masters Qualifier Notice"** From Masters Qualifier Notice, 10-12-2026; opened (scrolled): "You stood out in the Cross-Server Solo Qualifiers and earned a spot in the Masters. Initial Masters rankings are based on final Qualifier rankings." Relaunch → login ok twice, `template 100390` **once** in the log, `mails` 3 rows; `dbdiff` relogin: `players.energy_at` only. Row: `decided` 1, `master_rank` 1, `max_point_rank` 1, `coins_at` = Fri 10:00. Arena: card 3 **"Qualifiers over. Waiting for the Masters to begin"** (state 4). | `r5-01-city` to `r5-06-arena-state4`, `logcat-r5-*.txt` (6), `db-after-r5-login.db`, `db-after-r5-relogin.db` |
| 6 | (B2) Master on `prep-c75-m` at Sat 11:00 | **PASS** except the win: **UNREACHABLE** | Card 3 **"Current Masters Stage"**. Enter → `151_2001`, `151_2029`, `151_2030(271)` + `5_2008(20)`; Princess Lia **"Commander! So far you've earned 72 Masters Tokens in milestone rewards. They've been added"** (6 ticks 10:00-11:00 × 12 at rank 150); master-coin header **72**; **"My Rank: 150 th"**, "Climb 50 more ranks ...", "Masters 1 Days 10 Hour 58 ..."; four opponents **142, 135, 120, 105** (171,954 to 227,664). `dbdiff`: `cross_rise_money` 0 → 72, `master_offer` '142,135,120,105', `coins_at` → now. Refresh → `151_2035`, `151_2036(248)`, `11:01:53 ... 151_2035 player 1 paid 100, offer [148, 123, 112, 108]`, diamonds 50,389 → 50,289. Herald of Light 112 → teams 43,571 / 43,028 shown, team 3 hidden ("?"), no Skip → Challenge → `151_2015`, `151_2016(1333)`, `11:02:28 ... fought master rank 112: result 0, rank 150 -> 150`, **我方失败!**; back: rank **150**, attempts **9/10**; `dbdiff`: `fight_used` 1, `tournament_records` +1 (phase 5, `defender_rank` 112, result 0). Own power by the relay's sum (`ownpower.py`, scratch copy): **39,320 / 39,471 / 34,110**; every master opponent offered holds ≥ 131,010, so no master win is reachable on this account (plan risk 4) and "a fight won takes the rank" was not seen. 防守 → `151_2017`, `151_2018(360)`: "Defense Lineup", three own teams; **Adjust** → editor; one tap removes a level-75 hero from team 1 → Save Lineup → "Fewer than 5 defenders. Continue?" → OK → back with team 1 at Power 4000 → **Confirm Lineup** → `151_2021`, `151_2022(0)`, float **"Lineup Saved"** (f00231); `11:04:09 ... saved the defence [{'heros': [206000, 315000, 0, 210000, 309000, 0], 'angel': 502000}, ...]`, the `tournament.defence` column the same (209000 gone from team 1). 战报 → `151_2019`, `151_2020(80)`, `1 reports, master player True`: **Battle Report** row 败, "-Herald of Light 112", "1 min Before"; magnifier → `151_2025`, `151_2026(852)`, `record 1, 5 rounds`: the relay view Match 1-5 with both sides and replay buttons. `LUA ERROR` 0. | `r6-01-arena` to `r6-17-back`, `logcat-r6-*.txt` (15), `db-before-r6.db`, `db-after-r6-enter.db`, `db-before-r6-fight.db`, `db-after-r6-fight.db`, `ownpower.py` |
| 7 | (A3) Settlement at Sun 22:05 on a fresh `prep-c75-m` | **PASS** | Login `13-12-2026 22:05:48`: `mail 3 (template 100370) delivered to player 1: [[73, 0, 6000], [20, 1600, 150], [20, 1700, 150], [86, 0, 1000]]`, `tournament 07-12-2026 for player 1 settled: master rank 150, drop 2508000, leftover 1728` (144 ticks × 12, Sat and Sun 10:00-22:00). Mail **"Cross-Server Solo Masters Rewards"**: "You placed **No.150** in the Cross-Server Solo Masters. Please collect your rewards." / scrolled: "Your **1728** unclaimed hourly rewards since the last payout have also been sent to you." Attachments 6000 / 150 / 150 / 1000. `dbdiff` against the prep copy: `cross_rise_money` 0 → 1728, `mails` +100370 body `150\|1728`, `tournament.settled` 1, `coins_at` = Sun 22:00. Relaunch → `template 100370` **once**, `dbdiff` relogin: `players.energy_at` only. | `r7-01-city` to `r7-05-relogin-city`, `logcat-r7-*.txt` (4), `db-after-r7-login.db`, `db-after-r7-relogin.db` |
| 8 | (B4) Shops on `prep-c75-s`; short buy on `prep-c75-s0` | **PASS** / short buy: **client refuses first** | Shop → tabs scrolled → **Qualifier Shop** → `151_2037`, `151_2038(6)` (`point rank 0, best 0, master rank 50`), `5_2129` store **17**, header **3,000**, "Best Rank: None". Mystic Soulstone (Illusionist) ×10, 1000 → Confirm Purchase → `11:01:55 ... bought merchandise 1700190 (store 17 slot 2) for 1000 in 72`, float **"Mystic Soulstone (Illusionist)X10 Purchase successful"**, header 2,000. Other → store **15** → Frostheart Ring Shard ×10, 1000 → `11:02:20 ... merchandise 1500220 (store 15 slot 0) for 1000 in 72`, header **1,000**. **Masters Shop** → `151_2037`, store **18**, **"Final Rank: 50"**, master header **5,000** → Mystic Soulstone (Headless Horseman), `min_rank` 0, 1000 → `11:02:48 ... merchandise 1800180 (store 18 slot 22) for 1000 in 73`, float "...X10 Purchase", header 4,000. Other → store **16**: six rows open (`min_rank` 60 and 100) → Dragonsun Shard (`min_rank` 100), 1500 → `11:03:16 ... merchandise 1600000 (store 16 slot 4) for 1500 in 73`, float **"Dragonsun ShardX10 Purchase successful"**, header **2,500**. Scrolled right: rows of `min_rank` 1, 3, 6, 10, 20, 40 greyed "Unlocks at final rank"; Titan Bedrock Holy Armor Shard (`min_rank` 40) tapped → the client floats **"Reach Top 40 in Cross-Server Solo Masters to purchase"** and **sends nothing** (capture empty, no server line). `dbdiff`: `cross_money` 3000 → 1000, `cross_rise_money` 5000 → 2500, `items` +4 (6218000, 1734600, 6312000, 1715000 ×10 each). Short buy (`throwaway-s0`, 0 coins): store 15, prices red, Helm of Blazing Fury Shard → Confirm Purchase → **"Qualifier Tokens Insufficient"** in the 0 s frame, **no `5_2135` sent** (capture: `5_2139`, `3_2009`), no shop line in the server log. | `r8-01-shop` to `r8-18-locked-2s`, `r8s0-01-store15` to `r8s0-03-short-1s`, `logcat-r8-*.txt`, `logcat-r8s0-*.txt`, `db-before-r8.db`, `db-after-r8.db` |
| 9 | (B3) Boards | **PASS** | Score window 排行 → `151_2031 {index 0}`, `151_2032(2328)`, `page 0, 50 rows, 50 points, rank 1692`: Rank board Rose Knight 1 329 ..., "My Rank: Outside Top 300 Points: 50", "Top 300 advance to the Masters". Scrolled to the end → **Next Page** → `151_2031`, `151_2032(2371)`, `page 1, 50 rows`: rows **51-54** (Heir of Light 51 ... 321). Tap row 51 → `151_2017`, `151_2018(375)`: the line-up tip "Heir of Light 51 Lv:75", team 1 drawn (Power 45,454), teams 2-3 hidden ("?"). Master ladder 排行 → `151_2033`, `151_2034(2276)`, `page 0, 50 rows, master rank 150`: "Total Power" board Rose Knight 1 232,280 ..., **"My Rank: 150"**, "Climb 50 more ranks ...", Reward Info. | `r9-01-pointboard` to `r9-05-masterboard`, `logcat-r9-*.txt` (6) |
| 10 | (B5) Buy energy on VIP 3 | **PASS** | `throwaway-v`: header + → **Buy Stamina** "Used Today 0/3 times", 250 → 150 → OK → `5_2141`, `5_2142(15)`, `08-12-2026 11:21:16 INFO loa.buy player 1 bought 150 energy for 250 diamonds (1/3 today)`; header 50,389 → **50,139**, energy 200 → **350**/155, the dialog now "1/3". `dbdiff`: `diamond` 50389 → 50139, `energy` 200 → 350, `buy_energy_used` 1, `energy_buys_total` 1, nothing else. | `r10-01-dialog`, `r10-02-bought`, `logcat-r10-*.txt` (4), `db-before-r10.db`, `db-after-r10.db` |
| 11 | Relaunch and server restart | **PASS** | After rows 2-4 and 9 on `throwaway-r24`: force-stop, server stopped (listener 13464), `db-before-restart.db`, restarted (`server-a2`, Tue 11:13), relaunch → login ok (no `created character`), score window: **6/11**, 1/10 stars, Imperial Sentinel a tombstone, coins 375, "Points: 50 Rank: 1693" (one more bot passed 50 points in the 13 shifted minutes). `dbdiff.py`: `tournament`, `tournament_records`, `mails`, `fight_reports` identical; `players`: `energy_at` only (`trains` moved its own tick). | `r11-00`, `r11-02-score`, `logcat-r11-*.txt` (2), `db-before-restart.db`, `db-after-r11-relaunch.db` |
| 12 | Greps and the unanswered ids | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in all 16 server logs (`server-{a,a2,q,m,c,s,s0,v}.{err,out}.log`); "undecodable" 0; "no handler" 0. Logcat `LUA ERROR` 0 and `FATAL` 0 in all 85 captures. WARNINGs: the five post-replay `5_2041 guide_id 10159/10330/10500/10540/10580 ... refused` (as runs 23a-24a) and the friend search's `5_2613 ... no player named 'QADELETEnobody', refused 327960`. Sent ids without an answer key over all captures (43 ids sent): **`150_2059` and `5_2039`**, both by design and the same as run 23; none new. All 17 `151_*` ids sent were answered by their handlers (no zero stub, unlike run 24a row d). | the logs above |

Other checks in the same run:

- **TODO 214 (store-15 short buy):** the client refuses first ("Qualifier Tokens Insufficient", no
  `5_2135`), so a server 338033 never reaches it from this path (row 8).
- **TODO 325 (friends search):** Friends → Add Friend → `QADELETEnobody` → OK → `5_2613`, `5_2614(0)`;
  the client floats **"Unknown player nickname"** (the server's 327960 in the header) and the friends list
  stays empty. The "Player found, waiting for their response...." float for any name is gone (frames
  `r12-01-friends` to `r12-04-ok-1s`, `logcat-r12-*.txt`).

Findings (no repo code was changed in this run):

1. Cosmetic: at 0 points the score panel reads "Points: Rank: Unranked" (no 0 drawn); after an
   attempt purchase the counter shows "6/10" until the window reopens ("6/11"); the bot names keep the
   leading "-" and the ladder's "Rank" label is still overprinted by the number (as run 24a); the shop
   lock label "Unlocks at final rank" overflows its cell.
2. The level-75 test account cannot win a master fight (112,901 against ≥ 131,010); a master-win row
   needs a stronger account or a weaker ladder (plan risk 4).

Deviations: (1) row 4's three stars came from two skips (Last of the Vampires 1878, 1★, 500 diamonds;
Lord of Death 914, 2★, 1000 diamonds), because no 2★ or 3★ opponent was winnable (Bombardier 36 lost,
the 2★ bots hold 154,120 and 175,079); the plan's skip of a 1★ after the refresh was still done
(Imperial Sentinel 1599); (2) row 6's won fight was not reachable (above); a second refresh was not
bought, since its range [105, 149] holds the same top bots; (3) row 7 ran on a fresh copy of
`prep-c75-m` (rank 150, no row-6 changes), so the mail reads No.150 with the full weekend's 1728
coins; (4) row 9's master board was read at its first page (the player's rank 150 shows in the
footer; the page holding row 150 was not opened); (5) row 11 ran on the score copy after rows 2-4 and
9, not at the end of the run, so it covers the score tables; (6) the TODO 325 friend search ran on
`server-q`.

Copies (all in `C:/tmp/loa-run24/`, never served from `data/`): `prep-c72.db` (run 22's, unchanged),
`prep-c75{,-q,-m,-s,-s0,-v}.db`, `throwaway-{r24,q,m,c,s,s0,v}.db`, `db-before-*.db`, `db-after-*.db`;
`QA-DELETE-ME-acc_24.txt`, `QA-DELETE-ME-prep-copies.txt`. Logs: `server-{a,a2,q,m,c,s,s0,v}`
(`.err.log`/`.out.log`), `logcat-*.txt` (85), `sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`,
`apk-dates.txt`. Helpers as run 24a with paths changed (`h.sh`, `c.sh`, `save.sh`, `stop.sh`, `snap.py`;
`dbdiff.py` now cuts long values and skips identical tables; `start.sh` runs `srv/acc_24.py` with a
target time), plus `mkprep.py`, `hcount.py`, `ownpower.py` and `srv/acc_24.py`. Frames:
`C:/tmp/loa-run24/frames/` (111 frames, JPEG q85; not copied into `docs/screens/`).

### Run 25a (03-12-2026): guild levels 15-30, the banquet research, the vault dummy and refusals, and the carnival push (Plan B2 Wave 10 A1)

Server: `master` HEAD **`a224a04`** (after ACC-W9), exported with `git archive HEAD` into
`C:/tmp/loa-run25a/srv/` (`settings.toml` copied from run 24a's export, no junctions). The launcher is
`srv/probe_25a.py`, run 8's `throwaway_server.py` plus canned handlers **in the export only**
(`QA-DELETE-ME-probe_25a.txt`), flags as the plan: `tech18` (`5_2409`/`5_2417` carry
`tech_picnic_small_effect 0`, `_big_effect 1`; `5_2435` answers 970 / 4850), `dummy` (`5_2653` appends
`{6990100, 0, 0}`; `5_2655` for 6990100 the six npcs at full HP; `5_2657` for 6990100 `damage 5000,
score 50`, prizes 100 × category 70 in the Res only, one `fightreport.save` report of fight type 20),
`joinday` (`5_2657` → `session.reply_status = 338008`, empty Res), `car` (`5_2039` → slots `{14: 1,
19: 0}`; after a `5_2581` answer, the next `5_2039` also queues one ident-18 push `{refer 10110, flags
0b10, data [1]}`), and always `5_2669` → `session.reply_status = 338007`, empty Res. Flag `invitee` was
added during row (c) (deviation 1). The handlers were dry-run offline first (`dry.py`, scratch copies
since deleted). No repo code changed, no APK rebuild (installed `lastUpdateTime` 02-12-2026 09:44:09,
run 23's). AVD `LOA_API30` was running and is left running; the app was force-stopped between rows and
at the end. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `03-12-2026 08:56:24`
and the same at `03-12-2026 09:41:22`; `find .stock data -name "*.db" -size 0` prints nothing. The rows
ran from `09:07` to `09:41`.

The copies (`mkprep.py`, all from run 22's `prep-c72.db`, SHA-1 `ddcb915a...`, unchanged; each migrated
by the export's `db.connect`; one `QA-DELETE-ME-prep-<n>.txt` each). `SELECT * FROM guilds` on
`prep-c72` already holds the player's guild (`1, QADELETE, level 1, created 1796030438`), so `prep-g.db`
is that copy migrated, with no client create. `prep-g15.db` level 15 plus a `guild_daily` row of
2026-12-03 with `activity` 10000 (rows a and b); `prep-g22.db`, `prep-g30.db` levels 22 / 30;
`prep-g18.db` level 18, VIP 4; `prep-gve.db` a `gve` row of 2026-12-03 at chapter 6010000, `used` 0, and
the 7 `chapter_levels` at progress 1.0, prize_status 2 (chapter progress 1.0); `prep-car.db` a
`carnival` row with `day1` 2026-12-02 (open_day 2). The undone event is **10110** "Clear Elite Dungeon:
Chapter 1 - Death Mine" (day 1, kind 5, num 1, progress 0), the first undone kind-5/6 event of day 1.

| Log | Copy | Flags | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-g15` | `throwaway-g15` | none | 29256 / 7008 | a (15), b |
| `server-g22` | `throwaway-g22` | none | 48816 / 8848 | a (22) |
| `server-g30` | `throwaway-g30` | none | 43808 / 5256 | a (30) |
| `server-g18` | `throwaway-g18` | `tech18` | 22612 / 41068 | c (first try) |
| `server-g18b` | `throwaway-g18b` | `tech18,invitee` | 15464 / 42188 | c |
| `server-gve` | `throwaway-gve` | `dummy` | 39324 / 48936 | d1, d2 |
| `server-jd` | `throwaway-jd` (from `prep-g`) | `joinday` | 20992 / 8276 | d3 |
| `server-car` | `throwaway-car` | `car` | 28568 / 15896 | e |

Every listener was killed with `stop.sh`; all eight launchers were gone at the end.

**Outcome: (a) PASS, no level cap. (b) PASS. (c) PASS for the display (970 / 4850 shown, the cook
dialog's "Tech Bonus +1", Effect +60 → +66), but a guild of one cannot open a Deluxe banquet in the stock
client while `5_2602` is empty (finding 1). (d1) PASS: 338007 floats, no d00151. (d2) PASS. (d3) PASS.
(e) slot 14 lights the city button; `5_2039` does not poll while the carnival window is open, so the
ident-18 push never reaches the window. Server `Traceback|ERROR` 0 in all 16 logs, logcat `LUA ERROR` 1
(row c first try, the stock invite panel) in 45 captures, `FATAL` 0.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | Stock handlers at guild level 15, 22, 30: scene, Academy, research lists, one gold donation, the wharf, 公会争霸 | **PASS** | **15:** Guild → `5_2409`, `5_2410(311)`; the scene draws Lobby, Guild Vault, Notice Board, Hall of Merit, Mercenary Camp, Banquet Hall, Shop, Training Grounds and **Academy**; Guild Clash stands grey. Academy → `5_2461`, `5_2462(28)`: Training Grounds open, Lobby "unlocks at Guild Lv.17", Mercenary Camp Lv.20, Banquet Hall Lv.18, Docks Lv.22. Training Grounds → EXP Bonus / Rolling in Gold LV.1 → Contribute → Gold Donation 40000 → "Donate 40000 Gold?" → OK → `5_2463`, `5_2464(11)`, `09:09:17 INFO loa.guild player 1 donated 40000 (GUILD_TECH_DONATE_GOLD) to tech (11000, 3): level 1 exp 3, +300 guild_money`; the popup shows EXP **3/60**, Daily Donation **4/5**, gold 21,039,927 → **20,999,927**. `dbdiff`: `gold` −40000, `guild_money` 0 → 300, `guild_techs` new `(1, 11000, 3, 1, 3)`, `guild_daily.gold_donations` 0 → 1. **22:** the **Docks** ship is drawn (far left of the scene). Tap → `150_2001`, `09:14:31 INFO loa.net no handler for 150_2001 SpardaQueueReq, answering a zero stub`, `150_2002(0)`; **nothing opens, no mask, no float** (frames at 2 s, 6 s, then a second tap with 1/10/20/21/23 s); the scene stays usable. The wharf opens `Sociaty_Wharf2` with no data, so `openGuildBattleScene2` builds no wait mask (`guildBattleSceneData` nil, `type/FunctionType.lua:1713-1714`) and only sends `150_2001`; status 0 makes the `150_2002` listener wait for a `150_2004` that never comes (`:909-914`), harmlessly. Academy → `5_2462(132)`: all five lines open (Lobby, Training Grounds, Mercenary Camp, Banquet Hall, Docks); Docks shows Assault/Power LV.1 0/200, 0/240; Banquet Hall shows **Banquet Discount** "reduced by 3%" (next 6%) and **Sauce Upgrade** "Common Banquet +0, Deluxe Banquet +1" (next +1/+1). **30:** **Guild Clash** drawn in colour. Tap → `152_2001`, `152_2003` (zero stubs, `152_2002(8)`, `152_2004(8)`): a crusade map opens (fog, every node "0/0", "Off-season ends in:00:00:00", "This round's Guild War rewards have been sent by mail", 赛程/排行/阵容/培养/战功兑换); back → the guild scene, no error. Academy at 30: the same five lines, Mercenary Camp's two lines draw. `LUA ERROR` 0. | `a15-02-guild-scene` to `a15-10-scene`, `a22-01-scene` to `a22-10-banquet-tech`, `a30-01-left` to `a30-05-merc-tech`, `logcat-a15-*`, `logcat-a22-*`, `logcat-a30-*`, `db-before-a15-donate.db`, `db-after-a15-donate.db` |
| (b) | Lobby box panel at `activity` 10000 on `prep-g15` | **PASS** | Lobby: "QADELETE Level: 15, Players: 1/32", member row "stefan Leader Online **10000**"; the top bar "Guild Activity 0/10000" is the guild exp (exp 0, 10000 to level 16), not `tdy_total_actives` (logcat `"tdy_total_actives" = 10000`). Chest → "Daily Guild Activity Rewards", **"Today's Total Activity: 10000"**, box 10000 **Claim** lit, 20000 and 40000 未达成. Claim → `5_2475`, `5_2476(29)` + three `5_2008`, `09:11:30 INFO loa.guild player 1: guild active reward 0 (10000 activity)`; the **Rewards** float (Common Rune Spirit Stone ×2, Gold 60000, crystal 30), box 1 stamped 已领取, gold 20,999,927 → 21,059,927. `dbdiff`: `gold` +60000, `guild_money` 300 → 330, `items` new `(…, 1230, 2)`, `guild_daily.active_rewards` 0 → 1. | `b-01-lobby`, `b-02-boxes`, `b-03-claim-1s`, `b-03-claim-3s`, `logcat-b-*`, `db-before-b-claim.db`, `db-after-b-claim.db` |
| (c) | `tech18` on `prep-g18`: prices, Deluxe create, one cook, the shown gain | **PASS** (display) / Deluxe host **blocked by the stock client** without deviation 1 | `PROBE 5_2409 player 1: tech_picnic 0/1 (guild level 18)`. Banquet Hall → `5_2435`, `5_2436(22)`, `PROBE 5_2435 ... prices [(1, 970), (2, 4850)]`: **Common Cost 970, Deluxe Cost 4850**. Deluxe Host → "Hosting a banquet will **4850 Diamonds** / Start the banquet?" → OK → the client sends **`5_2601`** (mode 2 always opens the invite panel, `SociatyPartyRenderBox.lua:298-304`), `5_2602(0)`; "Guild Invite, Invites Left: 3/5" → Invite → **`LUA ERROR: ...SociatyPartyInvitationPanel...:154: bad argument #1 to 'pairs' (table expected, got nil)`** (`getSelectedInfo` ← `onClickOkBtn`), no `5_2437`; the panel stays; X closes it. An empty `5_2602` decodes as `msg.invitees` nil, so the panel's ctor skips `updateUI` and `selectedList` is never made (`SociatyPartyInvitationPanel.lua:32-44, 86-94, 151-160`). **Second try** (`server-g18b`, flags `tech18,invitee`, a fresh copy): `5_2602(24)` with one row, "Invites Left: 0/5", Invite → `5_2437`, `5_2438(0)`, `09:25:59 INFO loa.picnic player 1 opened a mode-2 banquet at grill 2 for 5000 diamonds` (the stock create charges 5000; the probe only changed the display), "Banquet Chest sent to your Bag.", "Banquet in Progress", **Effect +60**. Sauce → "Spend 10000 Gold to add ingredients to the banquet? Stamina gained will increase by **6**. **(Tech Bonus +1)**" → OK → `5_2441`, `5_2442(8)`, `09:26:32 ... cooked banquet 2 (1/10) for 10000 gold`; **Effect +66**, Cooking Log "stefan added sauce. Effect + when eaten **6**". `dbdiff`: `diamond` 50389 → 45389, `gold` +300000 (chest) −10000, `items` (chest), `picnics` new `(1, 1, 2, 2, …, 1)`, `picnic_daily` new. | `c-02-banquet` to `c-05-invite-5s`, `logcat-c-05-invite.txt`, `c2-02-invite` to `c2-05-cooked-2s`, `logcat-c2-*`, `db-before-c-create.db`, `db-after-c-invite-error.db`, `db-before-c2-create.db`, `db-after-c2-cook.db` |
| (d1) | `prep-gve`: picker → chapter 6010000 (passed) | **PASS** | Vault: Chapter 1 "Hidden Village" 100% 已通关, Chapter 2 "Not Today's Guild Target". 攻击目标 → "Next Day's Target" with Chapter 1 and Chapter 2 (tick on 2). Tick Chapter 1 → OK → `5_2669`, `5_2670(0)`, `PROBE 5_2669 player 1: chapter 6010000 refused 338007 in the header`; the float **"Chapter already cleared"** (338007), **no d00151**; the picker **stays open** with the tick on Chapter 1 (local), closed with X. | `d1-01-picker`, `d1-03-ok-1s`, `d1-03-ok-3s`, `logcat-d1-03-ok.txt` |
| (d2) | `dummy`: list, item, detail, fight, end, back | **PASS** | Chapter 1 → `5_2653`, `5_2654(160)`, `PROBE 5_2653 ... 8 levels, dummy 6990100 appended`. Scrolled to the end: Village Guard, Village Elite Guard, then an **8th item "Training Dummy"** (badge 简单, the dummy art, **no progress bar**, "Rec. Power 9426", "Points Multiplier x1"). Tap → `5_2655`, `5_2656(164)`, six npcs at 2,000,000,000: **"Training Dummy"** detail, BOSS!, six dummies with full bars, rules "Current stage grants a 1x points bonus", Challenge. Challenge → line-up (Power 5000, the client's file) → Start Battle → `5_2657`, `5_2658(41)`, `PROBE 5_2657 player 1: dummy fight, units [502000, 206000, 315000, 0, 210000, 309000, 209000], report 12`, then `211_2251`, `211_2252(3622)`: the **fight replays** against six dummies for the full 2:30 (the HUD counts the client's own simulation: 161,662 round damage and 1,616 points at 00:53); end screen **"Battle Over", Round Damage 5000 (half under the "1x Points" badge), Points Earned 50, Obtained 100** (the category-70 coin). Continue → `5_2409`, `5_2655`: back on the Training Dummy detail. `LUA ERROR` 0; eight `5_2041` guide refusals after the replay (as runs 23a-24). | `d2-01-levels` to `d2-07-back`, `logcat-d2-*` |
| (d3) | `joinday`: Challenge a level | **PASS** | `throwaway-jd`: the gve row rolled to 2026-12-03, Chapter 1 at 0%. Village Vanguard → detail → Challenge → line-up → Start Battle → `5_2657`, `5_2658(0)`, `PROBE 5_2657 player 1: level 6011001 refused 338008 in the header`; the float **"You can't join the Guild Vault on the day you join a G[uild]"** (338008), no Lua error, **the line-up screen stays open and usable** (no fight, no mask); back → the level detail. `gve.used` stays 0. | `d3-01-levels` to `d3-05-back`, `logcat-d3-*` |
| (e) | `car` on `prep-car`: window, the next poll, close, the city button | **slot 14 PASS / ident 18 not deliverable** | Login: `PROBE 5_2039 player 1: slots {14: 1, 19: 0}` (09:36:41); the city **Launch Carnival button carries a red dot**. Run 25a's g15 login (stock `5_2039`, slot 19 only, a carnival row with done events) shows the same button with **no dot**. Launch Carnival → `5_2581`, `5_2582(1400)` (`PROBE 5_2581 ... open_day 2, event 10110 [(0, 0)]`, 09:37:08); day 1 → Main Story Dungeon: "Clear Elite Dungeon: Chapter 1 - Death Mine (0/…" **Go**. Window open from 09:37:08 to 09:39:19: **no `5_2039` sent** (logcat 09:37:49-09:39:08 holds only `3_2009`/`5_2139`; the panel polls only while `isVisible()`, `GameToolsBtnPanel.lua:105-121`). Closed at 09:39:19 → the next poll at client 09:39:36 (server 09:39:39 `PROBE 5_2039 ... ident-18 push True (window opened True)`), `5_2008(31)` + `5_2008(23)` = ident 10 and **ident 18** (logcat dumps `"ident" = 18`) with the window closed, so no listener; no error, the dot stays. Reopen → the button's own `5_2039` goes out **before** `5_2581` (sent `5_2039 … 5_2581`), so a push on it would also land before the window listens; row 10110 still **Go (0/…)**. | `e-01-city` to `e-08-reopen-dungeon`, `logcat-e-*` |
| greps | Server and logcat | server 0 / logcat 1 | `grep -cE "Traceback\|ERROR"` = **0** in all 16 `server-*.{err,out}.log`; "undecodable" 0; "no handler" 3 (row a: `150_2001` at 22, `152_2001`/`152_2003` at 30, by design). WARNINGs other than `PROBE`: the post-replay `5_2041` guide refusals (10159/10330/10500/10540/10580). Logcat `FATAL` 0 in all 45 captures; `LUA ERROR` 1 in `logcat-c-05-invite.txt` (above), 0 elsewhere. | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) every tap harmless → no cap (O-W10-3 default).** B1 builds `_add_guild_exp` with top
   `GUILD_MAX_LEVEL` and no `MIRROR_LEVEL_CAP`; `test_mirror_stops_at_the_cap` is not written. Noted
   for Wave 12/14: at 22 the Docks tap sends `150_2001` and waits silently on the zero stub; at 30 Guild
   Clash opens an empty off-season crusade map on the `152_2001`/`152_2003` stubs.
2. **(b) and (c) pass → B1 and B2 as planned.** The box panel lights box 1 from `tdy_total_actives`
   and the claim floats the drop. The client shows the server's 970 / 4850 and adds the cook extra from
   `tech_picnic_big_effect` (+1 → 6 per cook, Effect 60 → 66), so B2 and C1's `tech_picnic_*` fill are
   what the client draws. **B2 note:** the Deluxe host path goes through `5_2601`; with today's empty
   `5_2602` a guild of one cannot send `5_2437` mode 2 at all (finding 1), which B2's Deluxe settle
   cannot be seen past in ACC-W10 until that is closed.
3. **(d1) the listener is skipped (no d00151) → B3 commit 3 as planned, B4 dropped** (no patch 37, no C2
   APK build). The picker stays open after the refusal.
4. **(d2) passes → the B3 dummy commit is built.** The dummy item draws without a progress bar and with
   the stage's Rec. Power, the detail draws six full-HP npcs, the report replays and the end screen
   shows the Res's damage, score and prize.
5. **(d3) floats cleanly → header refusal (O-W10-7).** B3 commit 2 sets `session.reply_status` 338008
   with an empty `GuildlevelFightRes`; the client stays on the line-up.
6. **(e) no poll while the window is open → the B5 ident-18 commit is dropped; slot 14 is built** (it
   puts the dot on the city Launch Carnival button). TODO records the ident-18 drop.

Findings (no repo code was changed):

1. **A guild of one cannot host a Deluxe banquet in the stock client.** Mode 2 sends `5_2601`; the
   server's `5_2602` is empty (`picnic.invitees`), the Lua gets `msg.invitees` nil, the invite panel never
   builds `selectedList`, and Invite raises at `SociatyPartyInvitationPanel.lua:154` without sending
   `5_2437`. One invitee row (the player, `can` false) is enough: the panel reads "Invites Left: 0/5"
   and Invite sends `5_2437` with no ids. Common banquets are not affected (mode 1 sends `5_2437`
   directly). Not in any Wave 10 task's file set; recorded for the owner.
2. The vault fight HUD counts the client's own simulation (161,662 damage / 1,616 points against six
   2,000,000,000-HP dummies); only the end screen shows the server's 5000 / 50.
3. Cosmetic: the dummy end screen's "1x Points" badge covers the damage number; the Lobby bar labelled
   "Guild Activity" is the guild exp.

Deviations: (1) row (c): the probe gained a flag `invitee` (`5_2601` answers one invitee, the player
with `can` false) after the first try raised in the stock invite panel; the row was re-run on a fresh
copy (`throwaway-g18b`); the stock create charged 5000, not the displayed 4850, as the probe only
changed the display; (2) `prep-g.db` is `prep-c72` migrated, with no client create (the copy already
holds a guild); (3) (d3) ran on `throwaway-jd` from `prep-g` (the vault day rolled, every level open),
since every level of `prep-gve` is passed and has no Challenge; (4) row (e): the window was closed at
09:39:19 after 2 min 11 s without a poll, and the one ident-18 push went out on the next poll with the
window closed; whether a pushed row turns claimable was therefore not seen; (5) the Docks were tapped
twice (the second time with frames to 23 s, to look for the 20 s timeout float the Lua does not reach).

Copies (all in `C:/tmp/loa-run25a/`, never served from `data/`): `prep-c72.db` (run 22's, unchanged),
`prep-{g,g15,g22,g30,g18,gve,car}.db` (`prep-sha1.txt`), `throwaway-{g15,g22,g30,g18,g18b,gve,jd,car}.db`,
`db-before-*.db`, `db-after-*.db`; `QA-DELETE-ME-probe_25a.txt`, `QA-DELETE-ME-prep-*.txt`. Logs:
`server-{g15,g22,g30,g18,g18b,gve,jd,car}` (`.err.log`/`.out.log`), `logcat-*.txt` (45),
`sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`, `apk-dates.txt`. Helpers as run 24 with paths
changed (`h.sh`, `c.sh`, `save.sh`, `stop.sh`, `snap.py`, `dbdiff.py`; `start.sh` runs `srv/probe_25a.py`
with flags), plus `mkprep.py`, `look25.py`, `dry.py` and `srv/probe_25a.py`. Frames:
`C:/tmp/loa-run25a/frames/` (61 frames, JPEG q85; not copied into `docs/screens/`).

### Run 26a (03-12-2026): the peak cross-server PvP windows, reports, packets, morale and store 22 (Plan B2 Wave 11 A1)

Server: `master` **`030b99c`** (the plan's base; HEAD carried only doc commits), exported with
`git archive 030b99c` into `C:/tmp/loa-run26a/srv/` (`settings.toml` copied from run 25a's export, no
junctions). The launcher is `srv/probe_26a.py`, run 8's `throwaway_server.py` plus canned handlers **in
the export only** (`QA-DELETE-ME-probe_26a.txt`), flags `state<N>` (the `153_2001`/`153_2003`
`match_state`), `champ<N>` (`elimination_final_info.champion`), `push2026` and `push2026late` (deviation
4). Canned answers as the plan: `153_2003` with the `top_arena` line-ups angel first, `prev_join true`, a
32-entrant bracket (bots `bots.bot` ranks 40 + 60 × position, the player at position 3, lower position
wins, the player always wins), the final player1 = own id against position 16; `153_2011` a 16-row
ladder (the player 3rd) and 15 records (round 1 at 52200 = 14:30, rounds 1-2 played, next 3 at 53400);
`153_2013`/`153_2019` 21 + 21 `ClientMagicTeam` (angel `entry` = `angel_info.entry`), played matches with
three `fightreport.save` reports of fight type 32 (bot-vs-bot `reports` 0), an unplayed final `{4, 0}`
refused 338132; `153_2021` morale 10 (+10 per query 2, deviation 3), `morale_diamond 2000`, `morale_max
100`, push `153_2034` after query 2; `153_2023` logs the body, answers `{0, 902100, 1}` and pushes
`153_2032`; store: price type 79 → `magic_money` (short 327942), store-22 slots `discount 20`,
`ClientPlayer.magic_money` from the copy's temporary column (deviation 2). The handlers were dry-run
offline first (`dry.py`, scratch copy since deleted). No repo code changed, no APK rebuild.

**Reinstall (deviation 1).** `LOA_API30` was not running at the start; booted with §4's `Start-Process`
line (`emulator.exe` 23604, `qemu-system-x86_64.exe` 9016, boot 72.8 s). Its user data had been wiped:
`pm list packages -3` empty, `/data` 117 MB used. On the coordinator's instruction the **same run-23
build** was put back: `~/Downloads/LOA-private-release.apk`, 364,217,237 bytes, SHA-1
`d204377fc93365322a9810e140e9d5c3e48d6380` (run 23's `d204377f...`); `adb install -r` Success at
11:00:09-11:00:14; versionName 1.0.0.5, **`firstInstallTime = lastUpdateTime = 2026-12-03 11:00:13`**;
the installed `base.apk` pulled back has the same SHA-1 (`apk-dates.txt`, `install.log`). No first-launch
setup was needed: the login screen's privacy box came ticked, Start Game logged in at once, and the server
serves its `settings.toml` account (`stefan`, player 1) whatever the client sends (`login.py:120-128`).
The AVD is left running, the app force-stopped. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `03-12-2026 10:51:15` and the same at `03-12-2026
11:28:53`; `find .stock data -name "*.db" -size 0` prints nothing. The rows ran from `11:03` to `11:28`.

Copies (`mkprep.py`, from run 22's `prep-c72.db`, SHA-1 `ddcb915a...`, unchanged; migrated by the
export's `db.connect`): `prep-p.db` (level 72, VIP 0, SHA-1 `18efe5ed...`) and `prep-p-s.db` (plus a
temporary `players.magic_money` column at 5000 on that copy only, `e06e50d6...`), one
`QA-DELETE-ME-prep-*.txt` each.

| Log | Copy | Flags | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-g` | `throwaway-g` | stock `throwaway_server.py` | 11800 / 30216 | g |
| `server-a` | `throwaway-a` | `state0` | 11456 / 20220 | a |
| `server-b` | `throwaway-b` | `state2` | 24916 / 32100 | b |
| `server-c` | `throwaway-c` | `state4` | 18048 / 28864 | c |
| `server-d` | `throwaway-d` | `state5,champ0` | 14000 / 30664 | d (state 5) |
| `server-d6` | `throwaway-d6` | `state6,champ1` | 20180 / 16156 | d (state 6) |
| `server-e` | `throwaway-e` | `state99,push2026` | 9488 / 192 | e (first try) |
| `server-e2` | `throwaway-e2` | `state99,push2026late` | 32132 / 19728 | e |
| `server-s` | `throwaway-s` (from `prep-p-s`) | `state4` | 23668 / 25392 | f |

Every listener was killed with `stop.sh`; all nine launchers were gone at the end.

**Outcome: (a) PASS, (b) PASS → B1 built. (c) PASS → B2 and B3 built. (d) the uint64 "self" compare
works (Cheer/Formation shown to player1) and `153_2023 {final true}` arrives decodable → O-W11-6 as
planned, no fallback. (e) the card text changes → B5 commit 1b built. (f) PASS → B4 as planned. (g)
h13087 and s00072 as expected. Server `Traceback|ERROR` 0 in all 18 logs, logcat `LUA ERROR` 0 and
`FATAL` 0 in 52 captures.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | State 0: card, apply panel, editor, save, apply, 上届回顾, both halves, the final, reports | **PASS** | Card 4 **"Sign-up Phase"** (h13080). Enter → `153_2003`, `153_2004(1732)`: tabs **Sign Up / Last Season Recap**; three teams (angel + heroes, "Power: 5000" each, the client's own abilities), "(Not Registered) Sign Up", "Until 14:00". Adjust → the editor (`isLimit` off: all heroes, "Defending" marks on the other teams' heroes); a drag moved team 1's hero into the empty slot (deviation 5) → Confirm Lineup → **`153_2005`, 78 bytes, 21 ints** `[502000, 206000, 315000, 209000, 210000, 309000, 0, 501000, 202000, 203000, 201000, 104000, 200000, 0, 500000, 101000, 102000, 100000, 300000, 103000, 0]` = angel then heroes 1-6 per team; `153_2006(0)`; the panel turns **"Registered"** (grey) with "Group Stage starts at 14:30". Sign Up → float **"Already registered"** (h13005), nothing sent. Last Season Recap → the finals panel: _stefan VS _Herald of Light 1000, **Grand Champion** = stefan, Upper/Lower Bracket buttons, no packets (isOld). The magnifier → `153_2019 {match_index 4}` (`screen_index` 0 omitted), `153_2020(1425)`: clash panel, 胜 stefan **2:1** Herald, three rows (胜/负/胜), angels drawn from `angel_info.entry`, powers 5000 vs 34192/35519/34408. Upper Bracket → 16 members (stefan green at position 3), lines to the champion. The player's pair → `153_2019 {screen_index 1}` (positions 2 v 3), clash panel Herald 1:2 stefan. Lower Bracket → 16 bots, Herald of Light 1000 division champion; pair 1 → `153_2019 {screen_index 8}` (global index, bottom half + 8), `reports [0, 0, 0]`; replay → `211_2251`, float **"Battle report expired"** (331022, O-W11-10). `LUA ERROR` 0. | `a-03-enter`, `a-04-editor` to `a-09-saved-3s`, `a-10-apply`, `a-11-recap`, `a-12-final-report`, `a-14-upper`, `a-15-pair-report`, `a-16-lower`, `a-17-bot-report`, `a-18-bot-replay`, `logcat-a-*.txt` |
| (b) | State 2: group ladder, 我的赛程, a report, a replay, back, detail | **PASS** | Enter → `153_2003`, `153_2011`, `153_2004(3179)`, `153_2012(1447)`: tabs **Group / My Schedule**; ladder rows with crowns 1-3, _stefan 3rd, Points, Ranking Rewards **400/380/360/360/340** (the `MAGIC_GROUP_RANK_PRIZE` drops); footer **"Round 3: 14:50"**. My Schedule → `153_2011` again; rows 1-5 **14:30, 14:40, 14:50, 15:00, 15:10** (seconds of the day read as HH:MM, settled 3), rounds 1-2 **"Win (2 : 1)" 17**, the rest "Upcoming ---". Row 1 → `153_2013 {table_id 1}`, `153_2014(1435)`: three rows with "Points: 8/2/7" vs "0/6/1", "Score: 17", Detailed Stats. Replay bout 1 → `211_2251`, `211_2252(3561)`: the fight plays (02:29 clock), **Victory**; Continue → the window reopens with the clash panel (cached data) and re-asks `153_2011`; eight `5_2041` guide refusals after the replay (as runs 23a-25a). Detailed Stats → per-unit kill counts, **"MVP: Astral Hunter(stefan)"**. Round 3 → `153_2013 {3}` (unplayed): both line-ups, "VS", **"Round 3: 14:50 Begins"**. `LUA ERROR` 0. | `b-02-enter` to `b-08-detail`, `b-10-unplayed`, `logcat-b-*.txt` |
| (c) | State 4: own half, a bot's packet, inspire, 布阵, a round-1 report | **PASS** | Enter → Upper Bracket tab first (the player's half); every bot carries **5/5** packets, the player none; **"Morale: 10/100"**, **Cheer** and **Formation** shown; footer **"Top 8 20:15"** (finding 2). Medusa 40's packet → `153_2023 {owner 2000000040}` (6 bytes, `final` absent = false), `153_2024(10)`, `153_2032(18)`: the **Rewards** float of drop 902100 (**Diamonds 90, Hero Breakthrough Stone 6, Large EXP Flask 6**); the counter **4/5**, greyed. Cheer → `153_2021 {query 1}`, "Cheer Tip: Current Morale: 10", 2000 diamonds; Cheer → `{query 2}`, `153_2022(11)` + `153_2034(10)`: **"Current Morale: 20"**, the panel label **"Morale: 20/100"**, the player's own cell gains a **5/5** packet (greyed). Formation → the editor with **"Only registered Heroes and Angels can be adjusted"** (h13092); drag + Confirm → `153_2005` (21 ints, as row a), `153_2006(0)`. The player's round-1 magnifier → `153_2019 {screen_index 1}`, Herald 1:2 stefan. `LUA ERROR` 0. | `c-02-enter` to `c-09-r1-report`, `logcat-c-*.txt` |
| (d) | State 5, player1, champion 0; state 6, champion 1 | **recorded: both PASS** | **State 5:** the Finals tab opens; "?" champion, **Cheer and Formation shown** with "Morale: 10/100" and "Championship 21:30" (so `player1 == g_roleData.player.id` holds for the uint64 field), no report button; player1's packet hidden (0), player2's **5/5**. Grab → **`153_2023 {owner 2000001000, final true}`, 8 bytes, decoded** (the bot id is below 2³², so the uint64 → uint32 copy is exact), `153_2024`, `153_2032`: the 902100 float, the counter 4/5. **State 6:** "Championship Ended", Cheer/Formation hidden, the champion's avatar with the magnifier → `153_2019 {match_index 4}`, `153_2020(1425)`: final clash panel 2:1. `LUA ERROR` 0. | `d-02-enter`, `d-03-grab-1s`, `d-04-after-grab`, `d6-02-enter`, `d6-03-final-report`, `logcat-d*.txt` |
| (e) | `153_2026 {0}` from the `5_2039` poll with the city visible | **recorded: the text changes** | First try (`push2026`): the **login** poll `5_2039` leaves before `153_2001`'s answer, so the push arrived first (`153_2026(2)`) and `153_2002` (state 99) overwrote it: card **"Off-Season"**. Second try (`push2026late`, a fresh copy): login at 11:23:57, card state 99; city left alone; the 60 s poll at 11:24:58 → `5_2008(31)`, **`153_2026(2)`**; Arena → card 4 **"Sign-up Phase"**; tap → `153_2003` sent (no s00072; the probe answered 99, so no window opened). `LUA ERROR` 0. | `e-01-city`, `e-02-arena-select`, `e2-02-city-after-push`, `e2-03-arena-select`, `e2-04-enter`, `logcat-e*.txt` |
| (f) | Store 22 on `prep-p-s`: badge, price, one buy | **PASS** | From the half panel's Shop → `5_2129`, `5_2130(587)`, `PROBE store 22: 44 slots at discount 20`; the **Peak Shop** tab, header **5,000**, every row **"2.0折"** with **100** where the row costs 500 (300/600 for the 1500/3000 rows). Mystic Soulstone (Mage) ×5 → "Buy 5 pcs 100" → Confirm Purchase → `5_2135`, `5_2136(2)`, two `5_2008`, then the client re-asks **`5_2129`** by itself; `11:28:15 INFO loa.shop player 1 bought merchandise 2300230 (store 22 slot 0) for 500 in 79` (the stock buy charges the full price; the probe changed only the display); float **"Purchase successful"**, "Sold" stamp, header **4,500**. `dbdiff`: `magic_money` 5000 → 4500, `items` new `(…, 6104000, 5)`, store 22 slot 0 bought. | `f-05-window`, `f-06-store22`, `f-07-item`, `f-08-bought-1s`, `f-08-bought-3s`, `db-before-f-buy.db`, `db-after-f-buy.db`, `logcat-f-*.txt` |
| (g) | Stock server of the export on `prep-p` | **recorded as expected** | Login `153_2002(2)`; card 4 **"Off-Season"** (h13087). Tap → float **"No event open on your server"** (s00072), **no `153_2003` sent** (the first tap drew nothing; the second showed the float). | `g-02-arena-select`, `g-04-enter2`, `logcat-g-*.txt` |
| greps | Server and logcat | server 0 / logcat 0 | `grep -cE "Traceback\|ERROR"` = **0** in all 18 `server-*.{err,out}.log`; "undecodable" 0; "no handler" 0. Logcat `FATAL` 0 and `LUA ERROR` 0 in all 52 captures. | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) and (b) pass → B1 built.** The editor's save is itself a sign-up: in state 0 it sends
   `153_2005` and `153_2006` sets `is_join`, after which Sign Up only floats h13005. So B1's `153_2005`
   must treat a first save from either path as the sign-up.
2. **(c) passes → B2 and B3 built.** The packet float shows drop 902100's three groups from
   `prizeEntries[1].refer`; the `153_2032` counter and the `153_2034`/`2022` morale label update
   locally. `screen_index` is global (the bottom half adds 8/4/2/1), as the Triage read it.
3. **(d) → O-W11-6 as planned, no fallback.** `player1/2` as uint64 compares equal to the player's id
   (buttons shown); `153_2023 {owner, final true}` decodes with the bot's id. The state-6 final report
   `{4, 0}` draws.
4. **(e) the card text changes → B5 commit 1b built.** Note for B5: the first `5_2039` of a login leaves
   before the `153_2001` answer, and the later `153_2002` overwrites a state pushed on it; harmless when
   both carry the same state, so the push should fire only on a change since the session's last
   `153_2001`/`2026` answer, as O-W11-11 says.
5. **(f) passes → B4 as planned.** The client shows `floor(price × discount / 100)`, the "2.0折" badge,
   and re-asks `5_2129` after the buy; B4's server must charge the discounted 100, not today's 500.
6. **(g)** recorded: the stock card reads h13087 and the entry floats s00072 without a send.

Findings (no repo code was changed):

1. The AVD's user data had been wiped (app gone, `/data` 117 MB) and the emulator was not running;
   the same run-23 APK was reinstalled (above).
2. The half panel's footer at `next_match_index 1` reads **"Top 8 20:15"**: the client prints
   `matchIndex / 2` (`CSPVPFalfMatch.lua:120-122`), so "Top 8" names the round of 16. Client wording,
   not a server value.
3. Cosmetic: the clash title's "2:1" overprints the names; the tabs "Last Season Recap" / "My Schedule"
   / "Upper Bracket" wrap under their tab; the group footer's "Points: / Group Rank: / Overall Rank"
   labels overprint; after the `153_2034` push the player's own cell shows a packet over its avatar;
   "Power: 5000" per own team is the client's own hero abilities (as run 24a).
4. In the city Shop the scrolls seen did not show the Peak Shop tab; the window's Shop button opens
   the same list with **Peak Shop** selected (not investigated further).

Deviations: (1) the emulator was booted by this run and the run-23 APK reinstalled after the wipe, on
the coordinator's instruction; (2) the probe sets `ClientPlayer.magic_money` from the copy's temporary
column (as run 24a did for `cross_money`), else the client shows 0 coins; (3) morale rises by 10 per
query 2 (10 → 20) so the label change is visible, and the inspire charges nothing; (4) row (e): flag
`push2026late` (skip the login poll) was added after the first try's push was overwritten by
`153_2002`; re-run on a fresh copy `throwaway-e2`; (5) row (a): the line-up change was a drag of team
1's hero into its empty slot (removing and re-adding the same hero, or Auto Formation, left it
unchanged); the save signed up, so the Sign Up button's own `153_2005` (`CSPVPMineDefence.lua:112`)
was not sent; (6) row (f) ran on a state-4 probe and opened store 22 from the window's Shop button;
the stock buy charged 500; (7) row (g) ran first, as the first launch after the reinstall; (8) row (d)'s
state 6 ran on its own copy `throwaway-d6`; the report teams in `153_2019` are the `top_arena`
line-ups, not the line-up saved in the session.

Copies (all in `C:/tmp/loa-run26a/`, never served from `data/`): `prep-c72.db` (run 22's, unchanged),
`prep-p.db`, `prep-p-s.db` (`prep-sha1.txt`), `throwaway-{g,a,b,c,d,d6,e,e2,s}.db`, `db-after-*-end.db`,
`db-before-f-buy.db`, `db-after-f-buy.db`, `base-installed.apk`; `QA-DELETE-ME-probe_26a.txt`,
`QA-DELETE-ME-prep-p.txt`, `QA-DELETE-ME-prep-p-s.txt`. Logs: `server-{g,a,b,c,d,d6,e,e2,s}`
(`.err.log`/`.out.log`), `logcat-*.txt` (52), `sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`,
`apk-dates.txt`, `install.log`. Helpers as run 25a with paths changed (`h.sh`, `c.sh`, `save.sh`,
`start.sh`, `stop.sh`, `snap.py`, `dbdiff.py`), plus `start-stock.sh`, `mkprep.py`, `dry.py` and
`srv/probe_26a.py`. Frames: `C:/tmp/loa-run26a/frames/` (43 frames, JPEG q85; not copied into
`docs/screens/`).

### Run 25 (03-12-2026): Wave 10 guild progression, banquet research, vault dummy and the carnival red point (ACC-W10)

Server: **`030b99c`** (Wave 10 B1-B5 and C1, ending with `030b99c`, the banquet invite list holding
the guild's own member), exported with `git archive 030b99c` into `C:/tmp/loa-run25/srv/`
(`settings.toml` copied from run 26a's export; no reparse point under `C:/tmp/loa-run25`). `master`
HEAD carried later Wave 11 commits, which this run does not test. Served by run 8's
`throwaway_server.py` (stock handlers of the export, no probe). No repo code changed. **No APK build:**
C2 was skipped because B4 was dropped (run 25a d1). The installed APK is run 23's build, reinstalled on
03-12-2026 by run 26a after the AVD's user data was wiped (`firstInstallTime = lastUpdateTime =
2026-12-03 11:00:13`, versionName 1.0.0.5, `apk-dates.txt`). AVD `LOA_API30` was running and is left
running; the app was force-stopped between servers and at the end. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `03-12-2026 11:31:53` and the same at `03-12-2026
12:29:06`; `data/player.db.pre-w10-acc` copied first (same SHA-1); `find .stock data -name "*.db" -size
0` prints nothing. The rows ran from `11:57` to `12:28`.

The copies (`mkprep.py`, migrated by the export's `db.connect`; one `QA-DELETE-ME-prep-<n>.txt` each,
`mkprep.log`): from run 25a's `prep-g.db` (guild `QADELETE` level 1, created 30-11-2026):
`prep-g14.db` guild level 14 exp 6000, **energy 1000** (deviation 1), arena attempts 5/5;
`prep-g18.db` level 18, VIP 4 (50,389 diamonds, 21 M gold); `prep-gnew.db` no guild (`guilds`,
`guild_techs`, `guild_daily`, `picnics` emptied, `guild_id` 0), level 72; `prep-gtoday.db`
`guilds.created` = 11:38 today; `prep-car.db` VIP 3, `carnival.day1` = **today − 3** (open_day 4,
deviation 2), `energy_base` = total − 4, every other done task of days 1-4 pre-claimed except day 4's
login gift (40000) and "Buy Stamina 5 Times" (40100, 4/5). `prep-gve-m.db` is run 25a's `prep-gve.db`
(chapter 6010000 passed, `used` 0, day 2026-12-03) migrated. Row 5 used a fresh copy of run 25a's
`prep-g30.db` (`QA-DELETE-ME-g30.txt`).

| Log | Copy | Launcher / listener | Rows |
|---|---|---|---|
| `server-g14` | `throwaway-g14` | 35224 / 35020 | 1, 2, 3 |
| `server-g14b` | `throwaway-g14` (restart) | 35200 / 26508 | 11 |
| `server-g18` | `throwaway-g18` | 30900 / 7164 | 6 (create, cook) |
| `server-gnew` | `throwaway-gnew` | 1948 / 1892 | 4 |
| `server-gve` | `throwaway-gve` | 13032 / 34908 | 7, 9 |
| `server-gtoday` | `throwaway-gtoday` | 36584 / 13040 | 8 |
| `server-car` | `throwaway-car` | 11324 / 24988 | 10 |
| `server-g18b` | `throwaway-g18` (after 900 s) | 8336 / 29892 | 6 (settle) |
| `server-g30` | `throwaway-g30` | 12848 / 13972 | 5 |

Every listener was killed with `stop.sh`; all nine launchers were gone at the end.

**Outcome: all 12 rows PASS. Empty seats mirror the player into guild exp and the day's total, the
Academy opens at 15, boxes 1-2 pay, the new guild's name reaches the profile at once, a guild of one now
hosts a Deluxe banquet through the stock invite panel with the research discount and cook extra, the
vault dummy, the join-day 338008 and the chapter-pick 338007 work in the client, and the city carnival
dot follows slot 14. Server `Traceback|ERROR` 0 in all 18 logs, logcat `LUA ERROR` 0 and `FATAL` 0 in
all 19 captures, no new unanswered id.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 325 handlers; city | **PASS** | `hcount.py` on the export (scratch copy of `prep-g`, deleted): `build_handlers -> 325`, `assert len(build_handlers(registry, settings)) == 325` holds. APK run 23's (above). Login on `throwaway-g14`: city, level 72, VIP 0, 50,389 diamonds, energy 1000/152, the Launch Carnival button with a dot (a fresh carnival row, day 1). `LUA ERROR` 0. | `r1-00-launch`, `r1-01-city`, `logcat-r1-01-city.txt`, `hcount.py`, `apk-dates.txt` |
| 2 | (B1) Mirror at 14 → 15, Academy, research, donation | **PASS** | Arena → Rose Knight 1714 → Auto Formation → Start Battle → **Victory**; `11:58:04 INFO loa.guild player 1: 2 arena points, +100 guild activity (100 today); guild 1 credited 3100 (x31 seats, 3100 today) level 15 exp 100`. `dbdiff`: `guilds` (14, 6000) → (15, 100); `guild_daily` new `(1, 2026-12-03, 0, 0, 100, 0, 0, 3100)`; task 14060 100/600 (personal). Guild → Lobby **"Level: 15", "Players: 1/32"**, bar 100/10000 (guild exp), member Daily Activity 100. Scene → **Academy** drawn → Training Grounds open (EXP Bonus / Rolling in Gold LV.1, the 11000 lines), Lobby 17, Mercenary Camp 20, Banquet Hall 18, Docks 22 → Contribute → Gold Donation 40000 → OK → `12:01:38 ... donated 40000 (GUILD_TECH_DONATE_GOLD) to tech (11000, 3): level 1 exp 3, +300 guild_money`; EXP **3/60**, Daily Donation **4/5**, gold 21,039,927 → 20,999,927. `dbdiff`: `gold` −40000, `guild_money` 0 → 300, `guild_techs` new `(1, 11000, 3, 1, 3)`, `gold_donations` 0 → 1. | `r2-02-arena` to `r2-16-donated-2s`, `logcat-r2-fight.txt`, `logcat-r2-guild.txt`, `db-before-r2-fight.db`, `db-after-r2-fight.db`, `db-before-r2-donate.db`, `db-after-r2-donate.db` |
| 3 | (B1) Energy to the 800 cap, boxes | **PASS** | Adventure → Death Mine (cost 6) → **Sweep 10 times** ×14: each `60 energy spent, +60 guild activity ... credited 1920 (x32 seats ...)`, at level 17 `x33`, the 14th `+20 ... (900 today, 800 from energy); guild 1 credited 660 (x33 seats, 28780 today) level 17 exp 4280`. `dbdiff`: energy 1000 → 160, `guilds` (15, 100) → (17, 4280), `guild_daily` activity 100 → 900, `energy_activity` 0 → 800, `guild_activity` 3100 → **28780**. Lobby "Level: 17", bar 4280/13000. Chest → **"Today's Total Activity: 28780"**, 10000 and 20000 **Claim**, 40000 **未达成**. Claim 1 → `12:06:16 ... guild active reward 0 (10000 activity)`, **Rewards** (Common Rune Spirit Stone ×2, Gold 60000, 30); Claim 2 → `12:06:30 ... guild active reward 1 (20000 activity)`, **Rewards** (Fine Rune Spirit Stone ×3, Gold 80000, 50); both stamped 已领取, box 3 stays unlit. `dbdiff`: gold +140000, `guild_money` 300 → 380, `items` +2, `active_rewards` 0 → 3. | `r3-01-adventure` to `r3-08-claim2-3s`, `logcat-r3-sweeps.txt`, `logcat-r3-boxes.txt`, `db-before-r3-energy.db`, `db-after-r3-energy.db`, `db-before-r3-claim.db`, `db-after-r3-claim.db` |
| 4 | (B1) Create on `prep-gnew` → profile | **PASS** | Guild → "You haven't joined a Guild yet" → Create Guild → "Spend 3000 Diamonds" → `QADELNEW` → Create → `5_2401`; `5_2402(263)`, `5_2008(29)`, **`5_2474(10)`**, `5_2008(23)`; `12:12:08 INFO loa.guild player 1 created guild 2 'QADELNEW' for 3000 diamonds`. Back → avatar → profile **"Guild: QADELNEW"** with no relogin. `dbdiff`: `diamond` 50389 → 47389, `guild_id` 0 → 2, `guilds` new `(2, 1, 'QADELNEW', 1, 0, ...)`. | `r4-01-guild-list` to `r4-05-profile`, `logcat-r4-04-created.txt`, `db-before-r4-create.db`, `db-after-r4-create.db` |
| 5 | (A1 a) The level-22/30 taps, no cap | **PASS** (recorded harmless) | No `MIRROR_LEVEL_CAP` in the export (run 25a outcome 1). On the 030b99c server with run 25a's guild-level-30 copy: Docks → `150_2001`, `12:27:29 ... no handler for 150_2001 SpardaQueueReq, answering a zero stub`, `150_2002(0)`, nothing opens, no float; Guild Clash → `152_2001`/`152_2003` zero stubs, the empty off-season crusade map ("Off-season ends in:00:00:00"); back → the guild scene. `LUA ERROR` 0. Same as run 25a. | `r5-01-left`, `r5-02-docks-6s`, `r5-03-clash-8s`, `r5-04-back`, `logcat-r5-taps.txt` |
| 6 | (B2, C1) Banquet at 18 through the stock invite panel | **PASS** | Login: `5_2409` carries `tech_picnic_big_effect = 1`, `tech_picnic_small_effect = 0` (logcat, C1). Banquet Hall → **Common Cost 970, Deluxe Cost 4850**. Deluxe Host → "Hosting a banquet will 4850 Diamonds / Start the banquet?" → OK → `5_2601`, **`5_2602(24)`** (stock server, `030b99c`): "Guild Invite", **"Invites Left: 0/5"** → Invite → `5_2437`, `5_2438(0)`, `5_2445`, `5_2446(32)`; `12:09:56 ... opened a mode-2 banquet at grill 2 for 4850 diamonds`; "Banquet Chest sent to your Bag.", "Banquet in Progress", **Effect +60**, no Lua error. Sauce → "Stamina gained will increase by 6. **(Tech Bonus +1)**" → OK twice → `cooked banquet 2 (1/10)`, `(2/10)`; **Effect +72**, Cooking Log "Effect + when eaten 6" ×2. `dbdiff`: diamond 50389 → 45539 (−4850), gold +300000 (chest) −20000, `picnics` new, `picnic_daily` new. After 900 s (`server-g18b`, relogin, Guild): `12:25:47 INFO loa.mail mail 3 (template 100070) delivered to player 1: [[2, 0, 72]]`, `banquet at grill 2 (mode 2, 2 cooks) ended`; Mailbox **"Banquet Roast Pig", 72**. `dbdiff`: `mails` +1 (100070, `[[2, 0, 72]]`), `picnics` row gone, `join_count` 0 → 1. | `r6-01-scene` to `r6-11-mailbox`, `logcat-r6-*.txt`, `db-before-r6-create.db`, `db-after-r6-cook.db`, `db-before-r6-settle.db`, `db-after-r6-settle.db` |
| 7 | (B3) Dummy on `prep-gve` | **PASS** | Vault: attempts 5, coins 280; Chapter 1 100%. Level list scrolled to the end: Village Guard, Village Elite Guard, **Training Dummy** (简单, no progress bar, Rec. Power 9426, x1). Tap → `5_2655`, `5_2656(164)`: six dummies at full bars, BOSS!. Challenge → Auto Formation → Start Battle → `12:14:47 INFO loa.gve 5_2657 player 1 dummy 6990100: power 39084 vs hard level 6013001 (stage 162763), damage 364103, score 3641, report 12, battle reward [(70, 0, 100)]`; the replay plays to 00:00; end **"Battle Over", Points Earned 3641, Obtained 100**. Back: attempts **4**, coins **380**, the dummy still listed. `dbdiff`: `gve_money` 280 → 380, `gve` `used` 0 → 1, best/total 0 → 3641, `fight_reports` +1 (type 20); no `gve_levels` row. | `r7-01-vault` to `r7-09-levels-after`, `logcat-r7-fight.txt`, `db-before-r7-fight.db`, `db-after-r7-fight.db` |
| 8 | (B3) Join day on `prep-gtoday` | **PASS** | The vault rolled to 03-12 (Chapter 1 0%, attempts 5). Village Vanguard → Challenge → Auto Formation → Start Battle → `5_2657`, `5_2658(0)`, `12:19:46 WARNING loa.gve 5_2657 for player 1 refused 338008: guild 1 joined today (1796290457)`; float **"You can't join the Guild Vault on the day you join a G[uild]"**, the line-up stays open. `dbdiff`: identical (attempts unchanged, no report). | `r8-01-vault` to `r8-04-start-8s`, `logcat-r8-start.txt`, `db-before-r8-fight.db`, `db-after-r8-fight.db` |
| 9 | (B3; B4 dropped) Picker | **PASS** | On `throwaway-gve`: 攻击目标 → "Next Day's Target" (tick on Chapter 2) → tick Chapter 1 → OK → `5_2669`, `5_2670(0)`, `12:17:53 WARNING loa.gve 5_2669 for player 1 refused 338007: chapter 6010000 is passed`; float **"Chapter already cleared"**, **no 修改成功 (d00151)**, the picker stays open. | `r9-01-picker` to `r9-03-ok-3s`, `logcat-r9-pick.txt` |
| 10 | (B5) Slot 14 on `prep-car` | **PASS** (slot 14; ident 18 not built) | Login: `5_2039` → `5_2008` ident 10 `data {1, 0}` (slots 14, 19), logcat "Main UI red point:14 / 1"; the **Launch Carnival button carries a dot**. Window → day 4: Daily Login Gift Claimable; Stamina Bonanza "Buy Stamina 5 Times (4/5)" → Go → "Used Today 0/3" → OK → `12:21:41 ... bought 150 energy for 250 diamonds (1/3 today)`; the row stays **4/5** in the open window (no ident 18). Closed and reopened → **5/5 Claimable** → claim (`event 40100 (kind 10 ...): [(2, 0, 100)]`) → Daily Rewards → claim the login gift (`event 40000`), Rewards float. Closed → the **dot is gone**; the next poll at `12:23:43` carries slot 14 = **0** (logcat "Main UI red point:14 / 0") and the city stays without a dot. `dbdiff`: diamond −250, `energy_buys_total` 0 → 1, `carnival_claims` 18 → 20, `items` +2, energy 200 → 152 (finding 1). | `r10-01-city` to `r10-13-city-after-poll`, `logcat-r10-01-city.txt`, `logcat-r10-poll.txt`, `db-before-r10-buy.db`, `db-after-r10.db` |
| 11 | Relaunch and server restart | **PASS** | After rows 2-3 on `throwaway-g14`: force-stop, listener 35020 killed, `db-before-restart.db`, restarted (`server-g14b`), relaunch → `12:07:21 INFO loa.login login ok, player id 1` (no `created character`); Lobby → boxes: "Today's Total Activity: 28780", boxes 1-2 已领取, box 3 未达成. `dbdiff.py`: `guilds`, `guild_daily`, `guild_techs`, `items` identical; `players` `energy_at` only (`trains` moved its own tick). Rows 4, 6, 7, 10 each have their own before/after `dbdiff` over `guilds`, `picnics`, `mails`, `gve`, `carnival_claims`, `players`. | `r11-01-city`, `r11-02-boxes`, `logcat-r11-relaunch.txt`, `db-before-restart.db`, `db-after-r11-relaunch.db` |
| 12 | Greps and the unanswered ids | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in all 18 `server-*.{err,out}.log`; "undecodable" 0; "no handler" 3 (row 5: `150_2001`, `152_2001`, `152_2003`, by design). WARNINGs: the five post-replay `5_2041` guide refusals (10159/10330/10500/10540/10580, as runs 23a-26a), the 338008 and 338007 refusals of rows 8 and 9. Logcat `LUA ERROR` 0 and `FATAL` 0 in all 19 captures. Sent ids without an answer key over all captures (43 ids sent): **`150_2059` and `5_2039`**, the same as run 24; none new (`150_2001`/`152_*` got their zero stubs). | the logs above |

Findings (no repo code was changed):

1. **An energy prize above the level's cap lowers energy to the cap.** Claiming carnival 40100 (+100
   energy) at 350/152 left 152: `db.add_energy` stores `MIN(cap, energy + amount)`
   (`server/db.py:1107-1115`). Not a Wave 10 change; recorded in TODO.
2. **The carnival window keeps the old progress until it is reopened** (row 10, "4/5" after the buy);
   the dropped ident-18 push is what would have refreshed it (run 25a e). Recorded in TODO.
3. The Deluxe banquet now opens through the stock invite panel in a guild of one (`030b99c`), which
   closes run 25a finding 1.

Deviations: (1) `prep-g14` has **energy 1000**, not the plan's 200, since row 3 spends to the 800 cap
(800 energy at `USE_ENERGY_CALC_ACTIVITY` 1); (2) `prep-car` has `day1` = today − 3, not today − 1, because
the kind-10 "Buy Stamina" tasks are day-4 tasks; the four earlier stamina buys come from `energy_base` =
total − 4 and every other done task of days 1-4 was pre-claimed in the copy, so the dot depends on exactly
two claims; (3) row 10's "within 60 s the row reads claimable" applies only with the ident-18 commit,
which was not built; the row turned claimable on reopening the window; (4) row 5 ran on a fresh copy of
run 25a's `prep-g30.db` (level 30), since the run's own copies reached guild level 17 only; (5) row 6's
settle came from a relogin after 900 s (`server-g18b`), with rows 4, 7-10 in between; the mail was
read but not claimed; (6) row 11 ran on the row-2/3 copy right after row 3, not at the end of the run;
(7) the first `start.sh` piped the pid through `tee`, which the server inherited, so it hung; that `tee`
(pid 24012) was killed and `start.sh` now writes the pid to a file.

Copies (all in `C:/tmp/loa-run25/`, never served from `data/`): `prep-g.db`, `prep-gve.db` (run 25a's,
unchanged), `prep-{g14,g18,gnew,gve-m,gtoday,car}.db` (SHA-1 in `mkprep.log`),
`throwaway-{g14,g18,gnew,gve,gtoday,car,g30}.db`, `db-before-*.db`, `db-after-*.db`;
`QA-DELETE-ME-*.txt` (7). Logs: `server-{g14,g14b,g18,g18b,gnew,gve,gtoday,car,g30}`
(`.err.log`/`.out.log`), `logcat-*.txt` (19), `sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`,
`apk-dates.txt`. Helpers as run 26a with paths changed (`h.sh` plus `launch`/`fstop`, `c.sh`, `save.sh`,
`stop.sh`, `snap.py`, `dbdiff.py`; `start.sh` runs `throwaway_server.py`), plus `mkprep.py`, `hcount.py`
and `look.py`. Frames: `C:/tmp/loa-run25/frames/` (75 frames, JPEG q85; not copied into
`docs/screens/`).

### Run 26 (03-12-2026): Wave 11 peak cross-server PvP, store 22 and the energy fix (ACC-W11)

Server: **`f05af6b`** (`master` HEAD: Wave 11 A2, A3 + A3c, B1-B5, C1 `a2a7610`, and the energy fix
`f05af6b`), exported with `git archive f05af6b` into `C:/tmp/loa-run26/srv/` (`settings.toml` copied
from run 26a's export; no reparse point under `C:/tmp/loa-run26`). The launcher is `srv/acc_26.py`
(run 24's `acc_24.py` renamed, export only, `QA-DELETE-ME-acc_26.txt`): `time.time` and `time.time_ns`
are shifted before `server` is imported. Offsets: A Fri 04-12-2026 12:00, B Sat 05-12 15:00, C Sat 18:05,
D Sat 20:20, E Sat 21:10, F Sat 21:45, G Sun 06-12 06:00; row 10 Sat 13:57, row 12 Fri 04-12 09:00. Row
14 ran on run 8's `throwaway_server.py` at the real clock. Stock handlers of the export, no probe, no
repo code changed. **No APK build** (C2: none): the installed APK is run 23's build, reinstalled by run
26a (`firstInstallTime = lastUpdateTime = 2026-12-03 11:00:13`, versionName 1.0.0.5, `apk-dates.txt`).
AVD `LOA_API30` was running and is left running; the app was force-stopped between servers and at the
end. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `03-12-2026 13:22:38` and the
same at `03-12-2026 15:09:13`; `data/player.db.pre-w11-acc` copied first (same SHA-1); `find .stock data
-name "*.db" -size 0` prints nothing. The emulator rows ran from `14:24` to `15:09`.

Copies (`mkprep.py`, from run 22's `prep-c72.db`, SHA-1 `ddcb915a...`, unchanged; migrated by the
export's `db.connect`; SHA-1 in `mkprep.log`): `prep-p.db` (level 72, VIP 0, 50,389 diamonds);
`prep-p-j.db` (a `magic` row for edition 2026-12-05, `joined` 1, run 26a row (a)'s 21-int line-up,
`magic.check_lineup` → `(0, '')`); `prep-p-ko.db` (as `-j`; the diamonds are already 50,389 ≥ 10000);
`prep-p-s.db` (`magic_money` 5000, `discount_left` 3, `discount_pct` 20 = `magic.discount_for(cfg, 1)`,
`discount_until` Sat 12-12-2026 22:00). Added by this run: `prep-p75.db` (`prep-p` at level 75, row 12,
deviation 1), `prep-p-q.db` (`prep-p-ko` with every hero at level 300, deviation 3) and `prep-car.db`
(run 25's, unchanged, row 14), one `QA-DELETE-ME-*.txt` each.

**Offline check before the emulator** (`dry.py` on a scratch copy of `prep-p-ko`, deleted): formation
1624 ms, group rank 12, overall rank 78 at 18:05, **not qualified**, so the plan copy sees a bot-only
bracket (row 5's fallback). `dryq.py` raised the heroes on scratch copies: level 100 qualifies (rank 30)
and loses round 0; level 300 wins the edition (final rank 1). Rows 5-8 and 11 therefore also ran on
`prep-p-q` (deviation 3).

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-x` | `throwaway-x` (`prep-p`) | Fri 04-12 09:00 | 15948 / 35740 | 12 (first try) |
| `server-x2` | `throwaway-x2` (`prep-p75`) | Fri 04-12 09:00 | 24768 / 12848 | 12 |
| `server-a` | `throwaway-a` (`prep-p`) | A | 384 / 33476 | 1, 2 |
| `server-s` | `throwaway-s` (`prep-p-s`) | A | 35820 / 26408 | 9 (first try) |
| `server-s2` | `throwaway-s2` (`prep-p-s`) | D | 36236 / 28624 | 9 |
| `server-t` | `throwaway-t` (`prep-p-j`) | Sat 13:57 | 31752 / 30940 | 10 |
| `server-b` | `throwaway-b` (`prep-p-j`) | B | 32108 / 34272 | 3 |
| `server-c` | `throwaway-b` | C | 31936 / 33160 | 4 |
| `server-c2` | `throwaway-b` (restart) | Sat 18:10 | 32176 / 33268 | 4 (relaunch), 13 |
| `server-k` | `throwaway-k` (`prep-p-ko`) | D | 29644 / 32920 | 5 (plan copy), 6 (grab) |
| `server-q` | `throwaway-q` (`prep-p-q`) | D | 5948 / 11084 | 5, 6, 7 |
| `server-e` | `throwaway-q` | E | 37728 / 37716 | 8 (E) |
| `server-f` | `throwaway-q` | F | 37732 / 2868 | 8 (F) |
| `server-g` | `throwaway-q` | G | 37792 / 14776 | 11 |
| `server-car` | `throwaway-car` (`prep-car`) | real | 37332 / 37144 | 14 |

Every listener was killed with `stop.sh`; all 15 launchers were gone at the end (`tasklist` on each
`startpid-*.txt`), and nothing listens on 8112.

**Outcome: 14 rows; 13 PASS, and row 7's hand-made line-up is recorded as not reachable. The plan copy
does not qualify (overall rank 78); on the level-300 copy the player goes through the knock-out with
morale 20 and wins the final. Server `Traceback|ERROR` 0 in all 30 logs, logcat `LUA ERROR` 0 and
`FATAL` 0 in all 74 captures, the unanswered ids are run 25's two, no `153_*` zero stub.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 334 handlers; card 4 at A | **PASS** | Export `f05af6b31da79eda07c710e2805a74863833b555`. `hcount.py` (scratch copy of `prep-p`, deleted): `build_handlers -> 334`, `assert len(build_handlers(registry, settings)) == 334 holds`; `153_2001`-`2013` in `server.modules.magicgroup`, `2015`-`2019` in `magicko`, `2021`/`2023` in `magicmorale`. APK run 23's (above). Login at A (12:01): `153_2001` → `153_2002(2)`; Arena → card 4 **"Sign-up Phase"** (h13080). `LUA ERROR` 0. | `r1-01-city`, `r1-02-arena-select`, `logcat-r1-*.txt`, `hcount.py`, `apk-dates.txt` |
| 2 | (B1) Sign-up at A on `prep-p` | **PASS** | Enter → `153_2003`, `153_2004(50)`: Sign Up / Last Season Recap, three empty teams, "(Not Registered) Sign Up", "Until 14:00". Sign Up with the empty line-up → float **"Team not full. Please adjust your team before signing up.."** (h13089), nothing sent. Adjust → editor; Auto Formation on team 1 → Confirm Lineup → float **"Team Not Full"** (h13090), nothing sent. Auto Formation on teams 2 and 3 → Confirm → `153_2005`, `153_2006(0)`; `12:02:47 INFO loa.magicgroup 153_2005 player 1 signed up for 2026-12-05: [502000, 206000, 315000, 0, 210000, 309000, 209000, 501000, ...]`; the panel reads **"Registered"** and **"Group Stage starts at 14:30"**, Total Power 15000. `dbdiff`: `magic` new row, **`joined` 1**, `edition` 2026-12-05. | `r2-01-enter` to `r2-08-saved-3s`, `logcat-r2-*.txt`, `db-before-r2.db`, `db-after-r2.db`, `dbdiff-r2.txt` |
| 3 | (B1) Group stage at B on `prep-p-j` | **PASS** | Login at 15:00: `15:00:39 INFO loa.magic magic 05-12-2026 for player 1 formed: 128 entrants, joined True, group rank 12, 2061 ms` (C1's `roll_season`). Card 4 **"Group Stage"**. Enter → `153_2003`, `153_2011`, `153_2004(1511)`, `153_2012(1425)`: the ladder with crowns, **16 rows** (_stefan 14th, 51 points after four rounds), Ranking Rewards 400/380/360/360/340 … 320/300, footer **"Round 5: 15:10"**, Overall Rank 101. My Schedule: **15 rows**; rounds 1-4 **"Loss (1 : 2)" 12, "Loss (0 : 3)" 10, "Loss (1 : 2)" 11, "Win (3 : 0)" 18** at 14:30-15:00; rounds 5-15 "Upcoming ---" at 15:10-16:50. Round 1 → `153_2013`, `153_2014(1585)`: three rows (胜/负/负), "Points: 6/2/4" against "4/8/6", "Score: 12". Bout 1 replay → `211_2251`, `211_2252(3577)` (fight type 32): plays from 02:27 to **Victory**; the arrow goes back to the clash panel (eight `5_2041` guide refusals, as runs 23a-26a). Detailed Stats → per-unit kills, "MVP: Dragonfire Judgment(Oath of Snow 682)". `dbdiff` `prep-p-j` → after: **`magic_editions` +1**, **`fight_reports` 11 → 56 (+45)**, `magic.signed` = the line-up; the `mails` +2 are the arena login mails. | `r3-01-arena-select` to `r3-11-detail`, `logcat-r3-*.txt`, `db-after-r3-end.db`, `dbdiff-r3.txt` |
| 4 | (A3) Group mail at C, once | **PASS** | Same copy, server at 18:05: `18:05:37 INFO loa.mail mail 3 (template 101500) delivered to player 1: [[79, 0, 320]]`. Mailbox → **"Group Stage Reward"**, 320; opened → **"You placed No.12 in the Cross-Server Peak Group Stage"**, 320 peak coins. `dbdiff`: `mails` +1 (101500, body `12`), `magic.group_mailed` 0 → 1. Relaunch after a server restart (`server-c2`, 18:10): **no mail**, the mailbox lists the same three. | `r4-01-city`, `r4-02-mailbox`, `r4-03-mail-open`, `r13-02-mailbox`, `db-before-r4.db`, `db-before-restart.db`, `dbdiff-r4.txt` |
| 5 | (B2) Half panel at D | **PASS** (plan copy not qualified, recorded) | **Plan copy `prep-p-ko`:** formed at login 20:20:39, `2 knock-out rounds`, mail 101500 (rank 12); Group Recap **"Overall Rank 78"**; Upper Bracket all bots, every bot **5/5**, no Cheer or Formation, "Top 4 20:30"; a round-0 magnifier → `153_2019`, `153_2020(1595)`: Spellcaller Spirit 539 1:2 Rose Knight 1696, three rows; its replay → `211_2251`, float **"Battle report expired"** (`refused 331022: no report 0.0`). **`prep-p-q`:** `group rank 1`, mail 101500 `[[79, 0, 400]]`; the Lower Bracket (own half) opens first: _stefan's cell, **"Morale: 0/100"**, **Cheer** and **Formation**, rounds 0-1 played, "Top 4 20:30", no magnifier on the round-2 pair before 20:30. Own round 1 → `153_2019`, stefan **3:0** Count Netherblade 333. The poll does not run in the open window (finding 2): re-entered at 20:31 → `20:31:40 ... 3 knock-out rounds`; the round-2 magnifier → Panda 761 **0:3** stefan; the stored match holds **`morale [0, 20]`** and reports 63-65 (`r5-own-ko.txt`; rounds 0-1 `morale [0, 0]`, before the inspire). Footer "Top 2 20:45". | `r5k-02-enter` to `r5k-05-bot-replay-1s`, `r5-01-enter`, `r5-03-round1-report`, `r5-04-after-2030`, `r5-05-round2-report`, `r5-own-ko.txt`, `logcat-r5*.txt` |
| 6 | (B3) Inspire twice, grab a packet | **PASS** | `prep-p-q` at D: Cheer → `153_2021 {query 1}`, "Current Morale: 0", **2000**; Cheer → `20:21:26 ... paid 2000, morale 10, 5 packets in catalog 1`; Cheer → `20:21:34 ... paid 2000, morale 20, 10 packets in catalog 1`; the panel reads **"Current Morale: 20"** and **2500**, the own cell **10/10**, the label **"Morale: 20/100"**. A bot's packet → `153_2023`, `153_2024(10)`, `153_2032(18)`: **Rewards** Diamonds 90, Hero Breakthrough Stone 6, Large EXP Flask 6; the counter **4/5**, greyed. `dbdiff`: `diamond` 50389 → 46479 (−4000 + 90), `magic` morale 0 → 20, inspires 0 → 2, `grabbed ["1:2000001047"]`, `items` +2. Plan copy: the same grab (`1:2000000539`, +90 diamonds, 4/5); **a second tap on that packet sends nothing** (only `3_2009`). | `r6-01-cheer-panel` to `r6-06-after-grab`, `r5k-07-grab-*`, `r5k-09-grab-again`, `db-before-r6-inspire.db`, `db-after-r6.db`, `dbdiff-r6.txt`, `dbdiff-r6k.txt` |
| 7 | (B1/B2) 布阵 at D | **PASS**; a hand-made outside-set line-up **not reachable** (recorded) | Formation → the editor with **"Only registered Heroes and Angels can be adjusted"** (h13092); a drag moved team 1's hero into its empty slot → Confirm → `153_2005`, `153_2006(0)`; `20:22:27 INFO loa.magicgroup 153_2005 player 1 changed the knock-out line-up: [...]`. `magic.lineup` changed, `signed` kept (`r5-own-ko.txt`). A line-up outside the signed set cannot be built in the client; no hand-made request was sent (deviation 10). | `r7-01-formation`, `r7-02-dragged`, `r7-03-saved-*`, `logcat-r7-*.txt`, `r5-own-ko.txt` |
| 8 | (B2) Finals at E and F, playoff mail once | **PASS** | E (21:10): `4 knock-out rounds, final due`; the **Finals** tab: _Azure Tear 302 (5/5) VS _stefan (10/10), "Morale: 20/100", Cheer and Formation, **"Championship 21:30"**. F (21:45): `21:45:37 ... final played, final rank 1`, `mail 5 (template 101620) delivered to player 1: [[79, 0, 1500]]`; the champion's avatar (stefan) with the magnifier, **"Championship Ended"**; the magnifier → `153_2019`, `153_2020(1586)`: Azure Tear 302 **0:3** stefan. Mailbox → **"Knockout Rewards"** 1500: "You were unrivaled ... crowned Champion!". `dbdiff` D → F: `mails` +2 (101620 and an arena mail), `fight_reports` +6 (round 3 and the final), `magic` `ko_mailed` 1, **`discount_left` 3, `discount_pct` 20, `discount_until` 12-12 22:00**, `final_rank` 1. G mails nothing (row 11). | `r8-01-arena-select-e` to `r8-08-ko-mail`, `logcat-r8*.txt`, `dbdiff-r8.txt` |
| 9 | (B4) Store 22 on `prep-p-s` | **PASS** | At A the city Shop has no Peak Shop tab and the sign-up panel no Shop button (first try, deviation 2). At D (`throwaway-s2`): the half panel's Shop → `5_2129`, `5_2130(587)`: **Peak Shop**, header **5,000**, every row **"2.0折"**, 500 rows at **100**. Jungle Ranger soulstone ×5 → `bought merchandise 2300380 (store 22 slot 0) for 100 in 79`, 4,900, re-listed by `5_2129`; Medusa soulstone (a 3000 row, shown 600) → `... slot 13) for 600`, 4,300; Nightfall Blade → `... slot 2) for 100`, 4,200, and the re-list shows **no badge, full prices** (500, 2000, 480). Goldglow Bangle → `... slot 1) for 500`, **3,700**. `dbdiff`: `magic_money` 5000 → 3700, `discount_left` 3 → 0, `items` +4. | `r9-03-tabs`, `r9-05-enter` to `r9-16-bought4-3s`, `logcat-r9-*.txt`, `db-before-r9-buy.db`, `db-after-r9-buy.db`, `dbdiff-r9.txt` |
| 10 | (B5) 13:59 → 14:00 with the city open | **PASS** | Server at 13:57 on `prep-p-j`; at about 13:58 card 4 reads **"Sign-up Phase"**; back to the city. `14:00:38 INFO loa.magic magic 05-12-2026 for player 1 formed ...` from the poll, and the client got `5_2008(31)`, **`153_2026(2)`** (38 s after 14:00). Arena → card 4 **"Group Stage Prep"**; enter → `153_2003`, `153_2011`, `153_2004(1511)`, `153_2012(1425)`: the group panel, points 0, **"Round 1: 14:30"**. | `r10-01-arena-select`, `r10-03-city-after-push`, `r10-04-arena-select`, `r10-05-enter`, `logcat-r10-*.txt` |
| 11 | At G: next edition, 上届回顾 | **PASS** | `06:00:36 INFO loa.magic magic for player 1: edition 12-12-2026 (prev 05-12-2026, joined 1)`; card 4 **"Sign-up Phase"** (h13080). Enter → `153_2004(1747)`; Last Season Recap: Grand Champion **stefan**, _Azure Tear 302 VS _stefan, Upper/Lower Bracket; Lower Bracket: the finished half, stefan **Division Champion**, every cell with its avatar. `dbdiff` F → G: only `magic` (edition 2026-12-12, joined 0, morale 0, prev_edition 2026-12-05, prev_join 1); no mail. | `r11-01-arena-select` to `r11-04-recap-lower`, `logcat-r11-*.txt`, `dbdiff-r11.txt` |
| 12 | (B5 c2) `151_2011` in tournament state 4 | **PASS** | `fc12.py` (`tools/fake_client.py`'s `Conn`): `tournament.season(Fri 04-12-2026 09:00).state = 4`. Level 72 → status **327957** (function level, deviation 1). Level 75 → **`151_2011 -> 151_2012 TounamentBuyChallengeNumRes status 338057`**, `09:00:12 INFO loa.tourmaster 151_2011 for player 1 refused 338057: score match over`; diamonds 50389 before and after; `tournament.buy_count` 0. | `fc12.log`, `fc12b.log`, `server-x*.err.log` |
| 13 | Relaunch, restart, greps, unanswered ids | **PASS** | After row 4 on `throwaway-b`: force-stop, listener 33160 killed, `db-before-restart.db`, restarted (`server-c2`), relaunch → `login ok, player id 1`; `dbdiff.py`: `magic`, `magic_editions`, `mails`, `fight_reports` identical; `players` `energy_at` and `trains` only. `grep -cE "Traceback\|ERROR"` = **0** in all 30 `server-*.{err,out}.log`; "undecodable" 0; **"no handler" 0**. WARNINGs: the five post-replay `5_2041` guide refusals only. Logcat `LUA ERROR` 0 and `FATAL` 0 in all 74 captures. Sent ids without an answer key over all captures (33 ids sent): **`150_2059` and `5_2039`**, run 25's list; no `153_*` zero stub; the `153_*` ids sent were `2001, 2003, 2005, 2011, 2013, 2019, 2021, 2023`. | `dbdiff-r13.txt`, `unans.py`, the logs above |
| 14 | Energy above the cap is kept (`f05af6b`) | **PASS** | Run 25's `prep-car` on the stock server: energy 200/152 → city "+" → Buy Stamina → `bought 150 energy for 250 diamonds`, **350/152**; Launch Carnival → day 4 → Stamina Bonanza "Buy Stamina 5 Times (5/5)" → Claimable → `claimed carnival event 40100 (kind 10, 0 diamonds): [(2, 0, 100)]`, Rewards float Stamina 100; the header stays **350/152**. DB `(energy, max_energy, diamond, energy_buys_total)` = `(350, 152, 50139, 1)` before and after the claim (run 25: 152). `dbdiff`: `carnival_claims` +1 only. | `r14-01-city` to `r14-07-after-ok`, `r14-energy.txt`, `db-before-r14-claim.db`, `db-after-r14-claim.db`, `dbdiff-r14.txt`, `logcat-r14-*.txt` |

Findings (no repo code was changed):

1. **The plan's ACC copy does not reach the knock-out.** `prep-p-ko` (level 72, three teams of about
   39k power) ends group rank 12, overall rank 78; level 100 qualifies and loses round 0; level 300
   wins. The bot entrants spread over the whole ladder, so a level-72 account sees a bot-only bracket
   and never sees Cheer or Formation.
2. **The `5_2039` poll does not run while the peak window is open** (as with the carnival window, run
   25a e): round 2 (20:30) resolved only when the window was re-entered at 20:31:40, and the open half
   panel kept "Top 4 20:30" until then. B5's online settlement reaches a player in the city, not one
   watching the bracket.
3. **Store 22 is reachable only from the peak window's Shop button**, which the state-0 sign-up panel
   of a player without a previous edition does not show; the city Shop lists no Peak Shop tab (run 26a
   finding 4). The Shop button shows in the half panel, the finals tab and the recap.
4. The finals tab draws the player's own cell with the catalog-1 count (**10/10**) in state 5:
   `_packets_total` returns 5 × inspires for the player in either catalog. Cosmetic; nothing grabbable.
5. The clash panel does not draw `attacker_morale`/`defender_morale`; a match's morale is seen only in
   the stored `ko.matches` (`morale [0, 20]`). Own team "Power: 5000" is the client's own ability (as
   runs 24a-26a), also for level-300 heroes.
6. A mail opened without claiming stays under Unread (rows 4 and 13).

Deviations: (1) row 12 first ran on `prep-p` (level 72) and got 327957 from the tournament's function
level; it was repeated on `prep-p75` (level 75, as run 24's copies); (2) row 9 first ran at A, where the
client has no store-22 entry (finding 3); it was repeated at D on a fresh copy `throwaway-s2`; (3) rows
5-8 and 11 ran on `prep-p-q` (every hero level 300), since the plan copy does not qualify; the plan copy
still ran at D for row 5's recorded rank, the bot-only bracket, the bot report's 331022 and a grab;
(4) row 2 edited the line-up with Auto Formation per team, not a drag; (5) row 3's dbdiff compares
`prep-p-j.db` with the copy after the row, because `roll_season` formed the edition at login, before an
in-game snapshot was possible; (6) row 10's server started at 13:57, not 13:59, to leave time for the
login; (7) row 5's round-2 VS was seen after 20:30 by re-entering (finding 2); before 20:30 the round-2
pair had no magnifier; (8) row 13's restart ran right after row 4 on the same copy, not at the end of
the run; (9) row 14 bought the stamina through the city "+" rather than the carnival's Go, on run 25's
copy at the real clock; (10) row 7's hand-made outside-set line-up was not sent with `fake_client`
(recorded as not reachable in the client; `magic.check_lineup(signed=...)` is covered by the unit
tests only).

Copies (all in `C:/tmp/loa-run26/`, never served from `data/`): `prep-c72.db` (run 22's, unchanged),
`prep-p.db`, `prep-p-j.db`, `prep-p-ko.db`, `prep-p-s.db`, `prep-p75.db`, `prep-p-q.db`, `prep-car.db`,
`throwaway-{x,x2,a,s,s2,t,b,k,q,car}.db`, `db-before-*.db`, `db-after-*.db`; `QA-DELETE-ME-*.txt` (4).
Logs: `server-{x,x2,a,s,s2,t,b,c,c2,k,q,e,f,g,car}` (`.err.log`/`.out.log`), `logcat-*.txt` (74),
`dbdiff-*.txt`, `sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`, `apk-dates.txt`, `mkprep.log`,
`fc12.log`, `fc12b.log`, `r5-own-ko.txt`, `r14-energy.txt`. Helpers as run 25 with paths changed
(`h.sh`, `c.sh`, `save.sh`, `stop.sh`, `snap.py`, `dbdiff.py`; `start.sh` runs `srv/acc_26.py` with a
target time and writes the pid to a file; `start-stock.sh` runs `throwaway_server.py`), plus
`mkprep.py`, `hcount.py`, `dry.py`, `dryq.py`, `fc12.py`, `unans.py` and `srv/acc_26.py`. Frames:
`C:/tmp/loa-run26/frames/` (85 frames, JPEG q85; not copied into `docs/screens/`).

### Run 27a (03-12-2026 and 04-12-2026): the island war map, islands, mines, robbing fights and defence (Plan B2 Wave 12 A1)

Server: `master` **`4b95432`** (the plan's base), exported with `git archive 4b95432` into
`C:/tmp/loa-run27a/srv/` (`settings.toml` copied from run 26a's export, no junctions). The launcher is
`srv/probe_27a.py`, run 8's `throwaway_server.py` plus the plan's canned `150_*` answers **in the export
only** (`QA-DELETE-ME-probe_27a.txt`). Flags `state<N>` (the `150_2004` season_state), `cont`, `win3`,
`rob0` as the plan, read from argv and, per request, from `C:/tmp/loa-run27a/flags-live.txt` so they
could be switched without a restart (deviation 2). Bot guilds as O-W12-2/3 (ranks around the player's
arena rank 1805: guild k = ranks 1784 + 6(k − 1) + 1..6, the leader's nickname as the name), bot mines
with O-W12-4 ids. The handlers were dry-run offline first (`dry.py`, scratch copy since deleted). No repo
code changed, no APK rebuild: installed `bg.stefan.loa` 1.0.0.5, `firstInstallTime = lastUpdateTime =
2026-12-03 11:00:13` (`apk-dates.txt`). AVD `LOA_API30` was running and is left running, the app
force-stopped. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `03-12-2026
17:37:53` and the same at `04-12-2026 08:40:42` (deviation 1 records a write by another process in
between); `find .stock data -name "*.db" -size 0` prints nothing; `.stock` 12296 files. Rows (a), (b),
(e), (f), (g), (j) ran 17:42-18:02 on 03-12; (c), (d), (h) 08:15-08:39 on 04-12.

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the
export's `db.connect`): `prep-i.db` (level 72, VIP 0, guild 1 `QADELETE` level 22, SHA-1 `f4996205...`)
and `prep-i5.db` (`players.vip = 5` on that copy only, `7a280a8f...`), one `QA-DELETE-ME-*.txt` each.

| Log | Copy | Flags (argv / live) | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-a` | `throwaway-a` (`prep-i`) | `state2` | 37276 / 31192 | a, b, e, f, g, j |
| `server-c` | `throwaway-c` (`prep-i5`) | `state2` / `cont` | 34896 (refused, see dev. 1) then 24060 / 22056 | c (first try) |
| `server-c2` | `throwaway-c2` (`prep-i5`) | `state2` / `autofix,rw0.1` + `cont`, `win3`, `rob0` | 38344 / 15632 | c (repeat), d |
| `server-h3`, `-h1`, `-h4` | `throwaway-h` (`prep-i`) | `state3`, `state1`, `state4` | 37460 / 2020, 34748 / 38348, 39208 / 34156 | h |

Every listener was killed with `stop.sh`; no launcher was left at the end.

**Outcome: (a) PASS → B1 built. (b) PASS → B2 built. (c) PASS only with the fallback: at `ROUT_WIN` 0.3
the client's own manual fight is lost; at 0.1 it is won (twice) → B4 built with `ROUT_WIN` 0.1 local to
`spardafight`. (d) PASS → `150_2027` as planned. (e) PASS → B3 built. (f) 333840 floats → O-W12-10 as
planned. (g) both halls draw → no 334088 fallback. (h), (j) recorded. Server `Traceback|ERROR` 0 in all
12 logs; logcat `FATAL` 0 and `LUA ERROR` 2 in 57 captures (c first auto try, j `150_2055`).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | `prep-i`, state 2: scene, map, my-island panel, 70 s | **PASS** | Docks → `150_2001 {guild 1}`, `150_2002(0)`, `150_2004(8)`, `150_2005`, `150_2006(380)`, `150_2029`, `150_2030(131)`, `150_2037`. A six-page lead panel opens first (page 6: "Enter Island Conquest"); then a guide **"Captain, please set up your defense lineup first."** points at 布阵 (the 21 zero `units`), followed as row (e). The map draws all **8 base flags** (QADELETE purple = own base 1 at 13000; Summoner 1785, Heir of Light 1791, Mage 1797, Skeleton Archer 1803, Skeleton King 1809, Summoner 1815, Last of the Vampires 1821), each base's Gold/Potion/Gear/Rune isles, the boss island (waterfall) and decorations. My-island panel → `150_2029`: Gold Isle "Mining Duration 02:4x, Est. Earnings 585.., Plundered 0/1", Rune/Gear/Potion "You haven't mined any resources yet. Tap here to locate an island.", **no VIP row**. 70 s: five `150_2037` → `150_2038(0)`, harmless. `LUA ERROR` 0. | `a-04-scene` to `a-13-myisland-down`, `a-11-sweep-montage`, `logcat-a-*.txt` |
| (b) | Own islands, gather, quick mine, cancel | **PASS** | Gold Isle (10020) → `150_2035 {member {1, 1}, level 1, page 1}`: own box "Lv72 stefan", close button, ability 40421, timer **02:47:55** at 12 min after start (counts down from 03:00:00). Close → "Abandoning mining will yield no rewards. Abandon anyway?" (x06034) → OK → `150_2067 {mineId 1}`, `150_2068(0)`, then **`150_2029` and `150_2035`** re-sent. Potion Isle (10030) → `150_2035 {level 2}` → one empty box "点击开采" → `150_2057 {level 2}`, `150_2058(78)`: Island Mining with **Small/Medium/Large Alchemy Lab, 3/6/12 Hours, x30/x54/x90, merit x68/x126/x210**. Mine (small) → **`150_2009 {island 10030, entry 2}`** (5 bytes), `150_2010(2)`, float **"Start Mining"** (w03002), then `150_2029` and `150_2035 {member, level 2}` (page absent = 0). Mine All → Rune Isle ticked → 3 Hours → **`150_2075 {islands [10010], lasttime 3}`**, `150_2076(127)`, float "Mining new ore..." (h01005). `LUA ERROR` 0. | `b-01-own-gold` to `b-11-quick-1s`, `logcat-b-*.txt` |
| (c) | `prep-i5`: bot island, challenge, session, line, manual fight, re-entry, auto, `win3` | **PASS with fallback** | Skeleton King's Gold Isle → `150_2035 {member {1, 1000000005}, level 1}`: **6 boxes**, red names, shields on the alternate mines, timers 01:57:55. A robbable mine → `150_2015 {mine 1000510001}`, `150_2016(385)`: challenge UI, three teams (angel + 5 heroes, Power 90290/56935/56825), "Plundered Resources x1000 / x68", "Challenges Left: 4/4". Plunder → `150_2017`, `150_2018(660)`: "Challenge Time 00:09:57, Battles: 3", HP bars, angels alive. Team 1 → **`150_2019 {mine}` only, 6 bytes, `IsInitialized False`** (army absent), `150_2020(0)` → the line editor. Auto Formation + Start Battle → **`150_2021 {mine 1000510001, units [502000, 206000, 315000, 0, 210000, 309000, 209000], renter_units [0 ×7]}`** (46 bytes, `auto` and `renter` absent). **First try at ROUT_WIN 0.3:** the routed defender (power 27086 of 90290) wins the client's own fight; the client sends **`150_2023 {fight_result 0, score 1}`** (logcat dump), and the end screen says **Victory** only because `forceResult` takes the server's `fight_result 1`. Repeat on `throwaway-c2` at **0.1** (routed 9028): the client wins, **`150_2023 {fight_result 1, score 3}`**, twice. Continue → `150_2001`, `150_2004`, `150_2005` (state 1, mine), `150_2006(406)`, then the scene sends **`150_2015` and `150_2017` by itself** (no dialog: the fight return carries `result`, rob_success false). Auto Battle → "enemy's Power is higher" alert → OK → **`150_2021 {…, auto true}`** (48 bytes) and **`150_2023 {ops}` at once** (4 bytes, no fight_result). First auto try: `LUA ERROR BattleAutoResult.lua:110` (`result.fight.stats[2]` nil) with the plan's canned `150_2024`; with flag `autofix` (`150_2022.units` = `[angel, hero 1..6]`, `150_2024.fight.stats` = [attacker, defender]) the result panel draws (胜, both line-ups, Rewards float Gold 1000, Battle Report / Keep Plundering); Keep Plundering → `150_2017`. `win3` + manual win → re-entry → **Rewards (Gold 1000) over the reopened Gold Isle** (`150_2035`). Plain re-entry with `cont` (no fight) → **x05021 "You have an unfinished resource raid…"** → OK → `150_2015`, `150_2017`. Give Up → w03017 → **`150_2025 {}`**, `150_2026(0)`, the panel returns to Plunder with "Challenges Left: 3/4". | `c-04-bot-island` to `c-14-auto-result`, `c2-02-line` to `c2-17-gaveup`, `logcat-c-*.txt`, `logcat-c2-*.txt` |
| (d) | `rob0`: buy | **PASS** | `150_2015` rob_times 0 → "Challenges Left: 0/4"; Plunder → "Not enough Plunder attempts. Spend **200** Diamonds to buy 1 Plunder attempt(s)? Purchases Today: 0/3" → OK → **`150_2027 {}`**, `150_2028(3)`, float **"Plunder attempts purchased"** (w03018), **`150_2017` re-sent**, `150_2018(660)`. | `d-01-challenge` to `d-03-bought-4s`, `logcat-d-*.txt` |
| (e) | Defence editor | **PASS** | 布阵 → the mine-defence panel (Total Power 0, three "Tap to Set Defense Lineup") → Adjust → editor ("Heroes or Angels Lv.20 and above can join the defense") → Auto Formation (team 1 only) → Confirm → **`150_2013`, 54 bytes, 21 ints `[502000, 206000, 315000, 0, 210000, 309000, 209000, 0 ×14]`** = angel first, then heroes 1-6; `150_2014(0)`, float **"Defense lineup saved!"** (x05027), Total Power 5000. | `e-01-defence` to `e-05-saved-1s`, `logcat-e-*.txt` |
| (f) | Defense Log | **PASS** | `150_2031` → `150_2032(0)` with 333840 in the header: float **"You have no defense records."**, no panel, no error. | `f-01-records-1s`, `f-02-records-4s`, `logcat-f-records.txt` |
| (g) | Bases | **PASS** | Own base → `150_2011 {guild_id {1, 1}}`, `150_2012(290)`: Lobby "QADELETE Level 22, Rank 1, Players 1/35", stefan Leader, **Rename/Review/Recruit Notice/Leave Guild** shown. Bot base → `150_2011 {1, 1000000001}`, `150_2012(397)`: "Summoner 1785, Level 22, Rank 2, Players 6/35", Leader + Members, **no own-guild buttons**. `LUA ERROR` 0. | `g-02-own-hall`, `g-05-bot-hall`, `logcat-g-*.txt` |
| (h) | States 3, 1, 4 | **recorded** | **3:** `150_2004` → the client sends `150_2053` (zero stub, `150_2054(6)`), "Today's Ranking" opens empty, float **"Island Conquest is on truce today"** (x05047). **1:** nothing opens, no float seen, no error (the missing `x05049` shows nothing). **4:** the same rank window, float **"This Island Conquest season has ended"** (x05046). `LUA ERROR` 0. | `h3-enter-*`, `h1-enter-*`, `h4-enter-*`, `logcat-h*-enter.txt` |
| (j) | Boss island, 战况 | **recorded** | The boss tap floats **x06019 "Demon Lord Invasion opens every Wednesday and Sa[turday]"** and sends **nothing** (`GuildBattleBoss:onOpen`: `bossStartTime2`/`bossEndTime2` are 0). 战况 → `150_2053` zero stub → "Today's Ranking" empty, "My Rank: None, Total Merit: 0"; its 公会排行 tab → `150_2055` zero stub → **`LUA ERROR GuildBattleRankUI.lua:224` (`#tableData`, nil)**, the tab stays empty, back works. | `j-24-boss-tap`, `j-25-situation`, `j-26-guildrank`, `logcat-j-*.txt` |
| greps | Server and logcat | server 0 / logcat 2 | `grep -cE "Traceback\|ERROR"` = **0** in all 12 `server-*.{err,out}.log`; "undecodable" 0; "no handler" only `150_2037` (3), `150_2053` (3), `150_2055` (1). Logcat `FATAL` 0 in 57 captures; `LUA ERROR` in `logcat-c-14-auto.txt` and `logcat-j-26.txt` (above). | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) passes → B1 built.** At 21 zero `units` the scene shows the lead panel and a guide to 布阵.
2. **(b) passes → B2 built.** After `150_2009` IslandsUI re-asks with `page` absent (0); after
   `150_2068` the scene re-asks `150_2029` and IslandsUI `150_2035`.
3. **(c) passes with the fallback → B4 built with `ROUT_WIN` 0.1** (local constant in `spardafight`,
   `bots` unchanged). At 0.3 the client's own fight is lost and reports `{fight_result 0, score 1}`;
   at 0.1 it is won with `{1, 3}`. `ROUT_LOSS` 3.0 was not probed. The auto path needs
   `150_2022.units` as `[angel, hero at 1..6]` (`MMLineUpCell.lua:291-321`) and `150_2024.fight.stats`
   with two teams (`BattleAutoResult.lua:110`); the plan's canned list of 5 hero entries raises.
   **`150_2021.units` is 7 ints: the angel, then heroes at positions 1-6** (0 for an empty slot), the
   same order as `150_2013`; `150_2019` carries `mine` only.
4. **(d) passes → `150_2027` as planned.**
5. **(e) passes → B3 built.**
6. **(f) 333840 floats → O-W12-10 as planned.**
7. **(g) both halls draw → no 334088 fallback**; the own hall shows the own-guild buttons.
8. **(h), (j)** recorded for Wave 13: the `150_2055` zero stub raises in `GuildBattleRankUI`; state 1
   shows nothing; the boss never sends `150_2045` while the boss times are 0.

Findings (no repo code was changed):

1. When run 27a was written up, `master` already carried Wave 12 A2-C1 (`dc245d4..d51b566`). Its
   `spardafight.py` already sends `[angel, hero 1..6]` and two-team `fight.stats`, but keeps
   `ROUT_WIN = bots.ROUT_WIN` (0.3) with the note "Run 27a … not recorded on master when B4 was built";
   row (c) says that value loses the client's own manual fight.
2. The auto path shows the `150_2024` prizes as a Rewards float even when `rob_success` is false
   (the probe sent `[(1, 0, 1000)]` on every answer).
3. Cosmetic: the challenge UI's defender name overprints "Plundered Resources"; the guild-hall member
   names wrap.

Deviations: (1) **`data/player.db` was written at 03-12-2026 17:41:28 by a process other than this
run's launchers** (94208 → 356352 bytes, Wave 11 schema, the level-8 player): the coordinator restored
it from `data/player.db.pre-w11-acc` and kept the touched copy at `C:/tmp/player.db.touched-1741`.
Every Python process of this run ran with cwd `C:/tmp/loa-run27a/srv`, whose relative `data/player.db`
was never created (no `srv/data/` exists), and the first launcher started at 17:42:33; the only Python
runs before it opened `prep-i*.db` and the `data/en` config tables read-only. `probe_27a.py` then gained
a guard that exits unless argv[1] is inside `C:/tmp/loa-run27a/` (its first form escaped wrongly and
refused the first `server-c` start, launcher 34896, before anything was opened). (2) Live flags file
`flags-live.txt` instead of restarts for `cont`/`win3`/`rob0`. (3) Row (c) was repeated on a fresh
`throwaway-c2` with two probe flags added after the first try: `rw<x>` (the rout factor of `150_2022`)
and `autofix` (`150_2022.units` as `[angel, hero 1..6]`, `150_2024.fight.stats` [attacker, defender]).
(4) The x05021 dialog appears on a plain re-entry, not after a fight (the fight return continues by
itself), so it was taken from a Docks re-entry with `cont`. (5) Row (e) ran inside row (a), where the
client's guide led to 布阵 before anything else; a stray swipe opened a VIP-0 bot island once and
another opened own Gear Isle (harmless `150_2035`s). (6) The session spanned the night: rows c, d, h ran
on 04-12-2026; the season (`match` 20261130) was unchanged. (7) Row (h) states 3, 1, 4 ran on one copy
`throwaway-h` with a restart per state.

Copies (all in `C:/tmp/loa-run27a/`, never served from `data/`): `prep-i.db`, `prep-i5.db`
(`prep-sha1.txt`), `throwaway-{a,c,c2,h}.db`, `db-after-{a,c,c2,h}-end.db`; `QA-DELETE-ME-probe_27a.txt`,
`QA-DELETE-ME-prep-i.txt`, `QA-DELETE-ME-prep-i5.txt`, `QA-DELETE-ME-throwaway-{a,c,c2,h}.txt`. Logs:
`server-{a,c,c2,h3,h1,h4}` (`.err.log`/`.out.log`), `logcat-*.txt` (57), `sha1-before.txt`,
`sha1-after.txt`, `startpid-*.txt`, `apk-dates.txt`. Helpers as run 26a with paths changed (`h.sh`,
`c.sh`, `save.sh`, `start.sh`, `stop.sh`, `snap.py`, `dbdiff.py`), plus `mkprep.py`, `dry.py`,
`pair.py`, `enter.sh` and `srv/probe_27a.py`. Frames: `C:/tmp/loa-run27a/frames/` (75 frames, JPEG
q85; not copied into `docs/screens/`).

### Run 27 (04-12-2026): Wave 12 island war map, mines, defence and robbing (ACC-W12)

Server: **`31c7164`** (`master` HEAD: Wave 12 A2, A3a, A3b, B1-B4, C1, the B4 review fixes and `ROUT_WIN`
0.1), exported with `git archive 31c7164` into `C:/tmp/loa-run27/srv/` (`settings.toml` copied from run
27a's export; no reparse point under `C:/tmp/loa-run27`). The launcher is `srv/acc_27.py` (run 26's
`acc_26.py` plus `probe_27a.py`'s guard: it exits unless argv[1] is an existing file inside
`C:/tmp/loa-run27/`; `QA-DELETE-ME-acc_27.txt`); `time.time` and `time.time_ns` are shifted before `server`
is imported. Stock handlers of the export, no probe, no repo code changed. **No APK build**: installed
`bg.stefan.loa` 1.0.0.5, `firstInstallTime = lastUpdateTime = 2026-12-03 11:00:13` (`apk-dates.txt`).
AVD `LOA_API30` was running and is left running, the app force-stopped between servers and at the end.
`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `04-12-2026 09:30:30` and the same at
`04-12-2026 10:13:27`; `data/player.db.pre-w12-acc` copied first (same SHA-1); `find .stock data -name
"*.db" -size 0` prints nothing; `.stock` 12296 files. Every adb, start and stop call ran under
`timeout`, and every server was killed by pid (`stop.sh`). The emulator rows ran 09:34-10:12.

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the
export's `db.connect`; `mkprep.log`): `prep-i.db` (level 72, VIP 0, 50,389 diamonds, guild 1 `QADELETE`
level 22, `07e3c21f...`), `prep-i5.db` (`vip` 5, `ac33d4da...`) and `prep-iq.db` (**`prep-i` at VIP 0**
with every hero at level 300, run 26's `prep-p-q` method, `1217c7ec...`; deviation 1), one
`QA-DELETE-ME-*.txt` each.

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-a` | `throwaway-a` (`prep-i`) | A Tue 08-12 10:00 | 40024 / 36348 | 1, 2, 3, 4, 5, 6, 11 |
| `server-a2` | `throwaway-a` (restart) | Tue 08-12 10:16 | 11304 / 38324 | 14 |
| `server-f` | `throwaway-f` (`prep-i`) | A | 22400 / 38324 (pid reused) | 7, 9, 10 |
| `server-v` | `throwaway-v` (`prep-i5`) | A | 34728 / 37308 | the VIP-5 4/3 check |
| `server-q` | `throwaway-q` (`prep-iq`) | A | 32324 / 34192 | 8 |
| `server-d` | `throwaway-a` | Tue 08-12 13:10 (deviation 2) | 38068 / 34080 | 12 |
| `server-b` | `throwaway-b` (`prep-i`) | B Mon 14-12 05:10 | 39140 / 26100 | 13 |
| `server-c` | `throwaway-c` (`prep-i`) | C Mon 14-12 06:00 | 37176 / 35700 | 13 |

Every listener was killed with `stop.sh`; each launcher exited with its listener (`tasklist` on every
`startpid-*.txt` finds none), and nothing listens on 8112.

**Outcome: 14 rows; 13 PASS and row 13 recorded (the client itself refuses the Docks on Monday
05:00-09:00, so states 3, 4 and 1 are never asked for). Server `Traceback|ERROR` 0 in all 16 logs,
logcat `LUA ERROR` 0 and `FATAL` 0 in all 62 captures; the 18 Wave 12 ids were sent and answered; the
unanswered ids are run 26's two.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 352 handlers | **PASS** | Export `31c71647b4c266fc52a30034ee2b8c75fcfe04d6`. `hcount.py` (scratch copy of `prep-i`, deleted): `build_handlers -> 352`, `assert len(build_handlers(registry, settings)) == 352 holds`; 20 `150_*` ids: the 18 of Wave 12 in `spardaworld` (2001, 2005, 2011, 2035), `spardamine` (2009, 2015, 2029, 2057, 2067, 2075), `spardadefence` (2013, 2019, 2031), `spardafight` (2017, 2021, 2023, 2025, 2027), plus `150_2059` (`activity`) and `150_2071` (`otherplayer`). APK as above. `LUA ERROR` 0 in every capture. | `hcount.log`, `apk-dates.txt`, `logcat-*.txt` |
| 2 | (B1) Docks at A on `prep-i` | **PASS** | Docks → `150_2001`, `150_2002(0)`, `150_2004(8)`, `150_2005`, `150_2006(378)`, `150_2029`, `150_2030(4)`, `150_2037`; `10:02:16 INFO loa.sparda sparda 07-12-2026 for player 1 rolled: arena rank 1805, bot ranks 1785-1826, 1126 ms`, `150_2001 player 1: season 07-12-2026 state 2`. The map, header **4/4**; panned: **8 bases** — QADELETE (purple, own), Summoner 1785, Heir of Light 1791, Mage 1797, Skeleton Archer 1803, Skeleton King 1809, Summoner 1815, Last of the Vampires 1821 — each with Gold/Potion/Gear/Rune isles. My-island panel → `150_2029`: **four "You haven't mined any resources yet" rows, no VIP row**. No lead panel and no 布阵 guide this time (deviation 6). `150_2037` → `150_2038(0)` zero stubs all run, harmless. | `r2-02` to `r2-13-pan-se3`, `logcat-r2-*.txt` |
| 3 | (B3) Defence line-up | **PASS** | 布阵 → "Total Power: 0", three "Tap to Set Defense Lineup" → Adjust → editor ("Heroes or Angels Lv.20 and above can join the defense") → Auto Formation on teams 1, 2, 3 → Confirm → **`150_2013`**, `150_2014(0)`, float **"Defense lineup saved!"** (x05027), Total Power 14000 (5000/5000/4000, the client's own ability). `10:04:50 INFO loa.spardadefence 150_2013 player 1 set the island defence: [502000, 206000, 315000, 0, 210000, 309000, 209000, 501000, ...]`. `dbdiff`: **`sparda.defence` '' → the 21 ints** (and the trains timer). | `r3-01-defence` to `r3-07-saved-4s`, `logcat-r3-*.txt`, `db-before-r3.db`, `db-after-r3.db`, `dbdiff-r3.txt` |
| 4 | (B2) Own islands, three sizes, quick mine, cancel | **PASS** | Own Gold Isle → `150_2035`, the empty box → `150_2057`, `150_2058(88)`: **Small/Medium/Large Gold Mine, 3/6/12 Hours, x80145/x147960/x246600, merit x93/x172/x287** = run 27a's base (merit 68/126/210) × the fix factor **1.37** of defence power **110031**, floored. Small → **`150_2009`**, `150_2010(2)`, float **"Start Mining"** (w03002), `150_2029` + `150_2035` re-sent; the box "Lv72 stefan", 110031, **02:59:57**; the list "Mining Duration 02:…", Est. 801…; Mine All shows Gold Isle 02:59:17. Mine All → Rune + Gear, 3 Hours → **`150_2075`**, `150_2076(371)`, float **"Mining new ore..."** (h01005), `opened 2 mines of 3 h, power 110031`. Gear Isle → close → x06034 "Abandoning mining will yield no rewards" → OK → **`150_2067`**, `150_2068(0)`, `cancelled mine 2, no payout (x06034)`, the box empty again. `dbdiff`: **`sparda_mines` 0 → 3** (10020 entry 1 80145/93; 10000 entry 3 `settled` **2**; 10010 entry 4 27/93), `mails` unchanged. | `r4-01-own-gold` to `r4-12-cancelled`, `logcat-r4-*.txt`, `db-before-r4.db`, `db-after-r4.db`, `dbdiff-r4.txt` |
| 5 | (B1) Halls | **PASS** | Own base → `150_2011`, `150_2012(77)`: Lobby QADELETE Level 22, Rank 1, Players 1/35, stefan Leader, **Rename/Review/Recruit Notice/Leave Guild**. Bot base → `150_2012(446)`: "Last of the Vampires 1821", Level 22, Rank 8, **Players 6/35**, ranks 1821-1826 (leader + 5 members), **no own-guild buttons**. | `r5-01-own-hall`, `r5-02-bot-hall`, `r5-03-bot-hall-down`, `logcat-r5-*.txt` |
| 6 | (B2) Bot island, challenge window at VIP 0 | **PASS** | Summoner 1815's Gold Isle → `150_2035`, `150_2036(952)`: **6 boxes** "Lv72" + red names (1815-1820), powers, stars and timers. A mine → **`150_2015`**, `150_2016(382)`: three teams (28829/28560/27244), loot x33480 / x39, **"Challenges Left: 4/4"**, Plunder active (the O-W12-7 floor at VIP 0). | `r6-01-bot-island`, `r6-02-challenge`, `logcat-r6-*.txt` |
| 7 | (B4) Plunder, team 1, manual fight on `prep-i` (VIP 0) | **PASS (loss)** | Last of the Vampires 1824's mine 1000740003 (125889; teams 48533/49898/27458). Plunder → `150_2017`, `150_2018(428)`, `robs mine 1000740003 (guild 7 member 4), 3 left`; "Challenge Time 00:09:59, Battles: 3". Challenge → `150_2019`, `150_2020(0)` → the line (pre-filled by the client) → Start Battle → **`150_2021 ... team 1: power 39084 vs 48533, loss`**, `150_2022(1715)`; the client's own fight is lost too: **`150_2023 {fight_result 0}`**, **Defeat** screen, no "client says" line (`ROUT_LOSS` 3.0 agrees on this one loss). Arrow → `150_2001`, `2005`, `2029`, then `150_2015` + `150_2017` by themselves: **Battles 2**, defenders full. Challenge → `150_2020(99)`: the line empty, **the five fielded heroes carry skulls** in the list. `sparda.session`: `fights 2`, `dead_heroes [206000, 315000, 210000, 309000, 209000]`, `dead_angels [502000]`. | `r7-01-bot-island` to `r7-10-line-fallen-down`, `logcat-r7-*.txt`, `db-before-r7.db`, `db-after-r7.db`, `dbdiff-r7.txt` |
| 8 | (B4) Full rob on `prep-iq` (VIP 0, level 300) | **PASS** | Same mine. Plunder → `3 left`. Team 1 by Auto Formation + **manual** Start Battle: `power 128435 vs 48533, win`, client `fight_result 1`, Victory; back → "已击败" on team 1, Battles 5, cd extended. Team 2 **Auto Battle** → "enemy's Power is higher" alert → OK → `150_2021 (auto) ... win`, `150_2023` at once (`the client says 0, the server decided 1`, the `ops`-only auto request), result panel 胜, Keep Plundering → `150_2017`. Team 3 auto → **`robbed mine 1000740003: [(1, 0, 38340)], merit 44 banked`**, `army 3`; result panel then **Rewards Gold 38340**; OK → the map, gold **21,078,267**, header 3/4. `dbdiff`: `gold` +38340, **`sparda.robbed` `[1000740003]`**, **`exploit` 0 → 44**, `session` `{}`, items and mails unchanged. The same mine shows the **shield icon**; tap → `150_2015`, Plunder → `150_2017`, `150_2018(4)`, `refused 334114: mine 1000740003 robbed this season`, float **"You've already plundered this resource point. Choose…"**. | `r8-01-challenge` to `r8-18-334114-1s`, `logcat-r8-*.txt`, `db-before-r8.db`, `db-after-r8.db`, `dbdiff-r8.txt` |
| 9 | (B4) Give up a fresh session | **PASS** | Give Up on row 7's session → w03017 "Abandon the raid…" → OK → **`150_2025`**, `150_2026(0)`, "Challenges Left: 3/4". Fresh: Plunder (`2 left`) → Give Up → OK → `150_2025`, **"Challenges Left: 2/4"** (not refunded). `dbdiff`: `robs_used` 1 → 2 only. Out to the city, Guild → Docks: `150_2001`…`2006`, the map with header **2/4, no x05021 dialog**. | `r9-01-giveup-alert` to `r9-08-reentry-4s`, `logcat-r9-*.txt`, `dbdiff-r9.txt` |
| 10 | (B4) Buys on `prep-i` (VIP 0) | **PASS** | Two more plunder + give-up → "0/4". Plunder → **"Spend 200 Diamonds to buy 1 Plunder attempt(s)? Purchases Today: 0/3"** → OK → **`150_2027`**, `150_2028(3)`, float **"Plunder attempts purchased"** (w03018), **`150_2017` re-sent**, `buys robbing attempt 1 of 3 for 200 diamonds`. Buy 2: the alert again says **200** (1/3), the server **`attempt 2 of 3 for 400`**; buy 3 (2/3) **`3 of 3 for 400`**. Buy 4 (alert 3/3) → `150_2027`, `150_2028(2)`, **`refused 334101: 3 of 3 bought`**, float **"Daily limit for buying Plunder attempts reached"**. `dbdiff`: **diamond 50389 → 49389** (−1000 = 200 + 400 + 400), `robs_bought` 0 → 3. `prep-i5` (`server-v`): `150_2006` and `150_2016` carry **`rob_amount 4`, `total_buy 3`**, "Challenges Left: 4/4" (VIP 5 shows the same 4/3). | `r10-01-zero` to `r10-12-buy4-refused-4s`, `v-01-challenge`, `logcat-r10-*.txt`, `logcat-v-*.txt`, `db-before-r10.db`, `db-after-r10.db`, `dbdiff-r10.txt` |
| 11 | (B3) Defense Log | **PASS** | My island → Defense Log → `150_2031`, `150_2032(0)`, `refused 333840: no defence records (O-W12-10)`; float **"You have no defense records."**, no panel. | `r11-01-records-1s`, `r11-02-records-4s`, `logcat-r11-records.txt` |
| 12 | (A3/C1) Mine mails at login | **PASS** | `throwaway-a` at Tue 13:10 (mines end 13:06:35 and 13:07:46): relaunch → login → `mail 3 (template 100280) delivered to player 1: [[1, 0, 80145]]` and `mail 4 (template 100280) ... [[20, 1300000, 27]]`. Mailbox: **"Resource Point Mining Reward"** from "Island Supremacy Notice", 80145 gold and 27 runes; opened: **"Mining at your Resource Point in Gold Isle is complete…"** (not claimed). My-island list → `150_2030(4)`: four empty rows. `dbdiff`: `mails` +2 (bodies `Gold Isle`, `Rune Isle`), **`sparda.exploit` 0 → 186** (93 + 93), mines 1 and 3 `settled` 0 → 1. A second relaunch: **no `loa.mail` line**, still 4 mails. | `r12-01-city` to `r12-06-relaunch2`, `logcat-r12-*.txt`, `db-before-r12.db`, `db-after-r12.db`, `dbdiff-r12.txt`, `r12-relaunch2.txt` |
| 13 | States 3 and 1 at B and C | **recorded** | B (Mon 05:10) and C (Mon 06:00), fresh copies: Docks floats **"Island War not open yet. Opens Monday at 9:00"** (x05085) and **sends nothing** (no `150_*` in either server log but `150_2059`). The client gates the Docks itself: `FunctionType.lua:1495-1507` floats x05085 on Monday from `sparda_schedule` 1002's start (05:00) to 1000's end (09:00), the whole of states 3, 4 and 1 (finding 1). So no x05047, no rank window and no `x05049` float are reachable at the O-W12-1 times. | `r13-b-1s`, `r13-b-4s`, `r13-c-1s`, `r13-c-4s`, `logcat-r13-*.txt` |
| 14 | Relaunch, restart, greps, unanswered ids | **PASS** | After row 6 on `throwaway-a`: force-stop, listener 36348 killed, `db-before-restart.db`, restarted (`server-a2`, Tue 10:16), relaunch → Docks: no roll, `150_2001 ... state 2`; `dbdiff.py`: **`sparda`, `sparda_mines`, `mails` identical**, `players` `energy_at` only (and the trains timer). `grep -cE "Traceback\|ERROR"` = **0** in all 16 `server-*.{err,out}.log`; "undecodable" 0; "no handler" only **`150_2037`** (6). WARNINGs: ten post-fight `5_2041` guide refusals only. Logcat **`LUA ERROR` 0, `FATAL` 0** in all 62 captures. `unans.py`: 40 ids sent; without an answer key **`150_2059` and `5_2039`**, run 26's list; `150_*` sent: the 18 Wave 12 ids plus `2037` (zero stub) and `2059`. `150_2053`/`2055` not sent (row 13 could not open the rank window). | `dbdiff-r14.txt`, `unans.py`, `unans-27.txt`, `unans-26.txt`, the logs above |

Findings (no repo code was changed):

1. **The client keeps the island war closed on Monday 05:00-09:00 by itself** (`FunctionType.lua:1495-1507`,
   `sparda_schedule` rows 1002 start and 1000 end, x05085). Wave 12's states 3, 4 and 1 sit exactly in
   that window, so a player never sees them through the Docks; run 27a's (h) reached them only because
   the probe forced the state on a Thursday. The `150_2053`/`2055` rank window and its Lua error (Wave 13)
   stay reachable through 战况 in state 2.
2. **The buy alert always reads 200** ("Spend 200 Diamonds…") while the server charges 400 for buys 2 and
   3 (`150_2028`'s `buy_rob_cost` = 400 in the logcat dump; diamonds −1000 over three buys). The
   charge is right; the alert's price is not refreshed. Where the alert reads it was not traced.
3. **`ROUT_LOSS` 3.0 agreed on the one loss seen**: row 7's client fight ended Defeat with
   `fight_result 0`, so no mismatch line. One sample only.
4. The auto path's `150_2023` carries no `fight_result`, so every auto fight logs "the client says 0,
   the server decided 1" at INFO (expected, run 27a).
5. No lead panel and no 布阵 guide on this AVD (run 27a finished them; the guide state is client-side).
6. The challenge window of a robbed mine still shows the full loot (x38340), and the list's "Mining
   Duration 02:…" is cut off (cosmetic).

Deviations: (1) `prep-iq` is `prep-i` (VIP 0) with heroes at level 300, not `prep-i5` at 300, and rows 7,
9 and 10 ran on `prep-i` (VIP 0) instead of `prep-i5`, per the owner ruling O-W12-7 and ACC limit 3;
`prep-i5` served only the 4/3 check (`server-v`). (2) Row 12 ran at Tue 13:10, not D 13:05: row 4's
small mine opened at 10:06:35 (ends 13:06:35) and the quick mines at 10:07:46. (3) Row 14's restart
ran after row 6 on `throwaway-a` (Tue 10:16), not at the end; row 12's `server-d` was a second
restart of the same copy. (4) Row 13 recorded no x05047, rank window or `x05049` (finding 1). (5) Row 9
gave up row 7's session first (one fight used), then a fresh one; attempts 3 and 4 were also spent by
plunder + give up to reach row 10. (6) The guide did not force 布阵 (finding 5); row 3 opened it by hand,
and row 11 ran from row 2's my-island panel before row 3. (7) Row 12 mailed twice (Gold Isle and Rune
Isle), because row 4 left two live mines; each mail came once. (8) During the run another session
committed `929789b` (the Wave 13 plan, docs only) on `master`; the export stayed `31c7164`.

Copies (all in `C:/tmp/loa-run27/`, never served from `data/`): `prep-i.db`, `prep-i5.db`, `prep-iq.db`
(`mkprep.log`), `throwaway-{a,f,v,q,b,c}.db`, `db-before-*.db`, `db-after-*.db`; `QA-DELETE-ME-*.txt`
(10). Logs: `server-{a,a2,f,v,q,d,b,c}` (`.err.log`/`.out.log`), `logcat-*.txt` (62), `dbdiff-*.txt`,
`sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`, `apk-dates.txt`, `hcount.log`, `unans-27.txt`,
`unans-26.txt`. Helpers as run 27a with paths changed (`h.sh`, `c.sh`, `save.sh`, `enter.sh`, `snap.py`,
`dbdiff.py`, `pair.py`; `start.sh` runs `srv/acc_27.py` under `timeout`; `stop.sh` kills the listener and
the launcher by pid), plus `mkprep.py`, `hcount.py`, `unans.py` and `srv/acc_27.py`. Frames:
`C:/tmp/loa-run27/frames/` (125 frames, JPEG q85; not copied into `docs/screens/`).

### Run 28a (04-12-2026): the boss, random events, ranks and nobility windows (Plan B2 Wave 13 A1)

Server: `master` **`628c381`** (the plan's pre-flight commit; Wave 12 code, 352 handlers), exported with
`git archive 628c381` into `C:/tmp/loa-run28a/srv/` (`settings.toml` copied from run 27a's export; no
reparse point under `C:/tmp/loa-run28a`). The launcher is `srv/probe_28a.py`, run 8's
`throwaway_server.py` plus the plan's canned Wave 13 answers **in the export only**
(`QA-DELETE-ME-probe_28a.txt`), with run 27a's guard (it exits unless argv[1] is an existing file inside
`C:/tmp/loa-run28a/`). It wraps `player.build_client_player` (nobility from the flags) and the export's
own `150_2001` handler (queue `150_2042 {endTime = now + 3600}` first when flag `boss` is on), and
registers the nine Wave 13 ids (361 keys). Flags from argv and, per request, from
`C:/tmp/loa-run28a/flags-live.txt`. Real clock, no offset (Friday, season 30-11-2026 state 2, outside the
client's Monday 05:00-09:00 block). The handlers were dry-run offline first (`dry.py` on a scratch copy,
deleted). No repo code changed, no APK rebuild: installed `bg.stefan.loa` 1.0.0.5, `firstInstallTime =
lastUpdateTime = 2026-12-03 11:00:13` (`apk-dates.txt`). AVD `LOA_API30` was running and is left running,
the app force-stopped. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `04-12-2026
10:18:32` and the same at `04-12-2026 10:51:13`; `find .stock data -name "*.db" -size 0` prints nothing;
`.stock` 12296 files. Every adb, start and stop call ran under `timeout`; every server was killed by pid.
The emulator rows ran 10:22-10:51.

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the
export's `db.connect`): `prep-m.db` (level 72, VIP 0, 50,389 diamonds, guild 1 `QADELETE` level 22,
`07e3c21f...`) and `prep-m28.db` (the same bytes, served only with flag `n28`), one `QA-DELETE-ME-*.txt`
each.

| Log | Copy | Flags (argv / live) | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-a` | `throwaway-a` (`prep-m`) | — / `boss`, `dmg600000`, `fightstats`, `gr1`, `gr2`, `ev`, `evx` | 40240 / 23504 | a, b, c |
| `server-a2` | `throwaway-a` (restart) | — / `boss`, `pf1` | 20268 / 38124 | d (header, Hall of Merit), c (`pf1`) |
| `server-m28` | `throwaway-m28` (`prep-m28`) | `n28` / — | 30008 / 37276 | d (`n28`) |

Every listener was killed with `stop.sh`; each launcher exited with its listener (`tasklist` on every
`startpid-*.txt` finds none), no process command line names `loa-run28a`, and nothing listens on 8112.

**Outcome: (a) PASS → B2 built; `150_2051` carries `damage` (773113 and 680552), and the end panel
draws without `fight`. (b) PASS → B1 built; `5_2468` opens the advance panel without error, so A3 keeps
the push. (c) PASS → B3 built, with one change: an unset `prize_fix` reaches the Lua as 0, not nil, so
B3 must send `prize_fix = 1.0` (finding 1). (d) PASS → A3/B4 as planned. No scene-level raise. Server
`Traceback|ERROR` 0 in all 6 logs; logcat `LUA ERROR` 0 and `FATAL` 0 in all 38 captures.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| (a) | Boss: push, list, info, ranking, awards, two fights, gr 1/2 | **PASS** | Docks → `150_2001`, `150_2002(0)`, **`150_2042(6)`**, `150_2004(8)`, `150_2006(378)`, `150_2029`, `150_2037`. The boss island shows **"Settles In: 59:22"** (x05055). Tap → **`150_2045 {}`** → `150_2046(16)` → "Demon Lord Invasion", three bosses; at gr 8 only **Blood Warlord (4-8)** has a red Challenge. Challenge → the info window: Attempts Left 3/3, Settles In 58:44, the Blood Warlord line-up. Damage Ranking → **`150_2043`**, `150_2044(18)`: "Lv.72 stefan 0". With `dmg600000` the Reward box → "Total Guild Damage: 600000", tier 500000 Claim, the rest 未达成, each tier Archfiend Chest ×`bonus_times` and Stamina ×10·`bonus_times` (2/20 … 6/60; the last tier 2000000000). Claim → **`150_2047` with an empty body (0 bytes)** → "Rewards" Archfiend Chest 2, Stamina 20 → OK → tier 0 **已领取** and the Claim All button gone. Re-opened (canned `prize 0`) → Claim All → **`150_2047 {get_all: true}`** (2 bytes) → the same Rewards → tier 0 已领取. Challenge → "Lineup Settings" with **x05053** at the bottom → Auto Formation (Power 5000) → Start Battle → **`150_2049 {heroes [206000, 315000, 0, 210000, 309000, 209000], angel 502000}`** (26 bytes) → `150_2050(7)` → the boss fight (Blood Warlord with five catapults, 03:00 timer) → **`150_2051 {heroes [same 6], angel 502000, ops [1 entry, 166 ints], damage 773113}`** (838 bytes) → end panel **"Battle Over", Round Damage 773113, Rewards 122 (icon 59) and 676 (icon 60)** → arrow → `150_2001`, `2042`, `2004`, `2005`, `2029`, `2037`: the scene. Repeat with `fightstats`: `150_2051 {…, ops [1 entry, 144 ints], damage 680552}` (734 bytes), `150_2052(61)` with `fight`: the **same** end panel. gr 1: only Root of All Evil enabled, info with its line-up; gr 2: only Hell Demon. `LUA ERROR` 0. | `a-02-boss-island` to `a-26-info-gr2`, `logcat-a-*.txt` |
| (b) | Random event chest and the nobility push | **PASS** | `ev` → next poll `150_2038(11)`: a chest with a diamond bubble on the sea. Tap → **`150_2039 {id 2026120810}`** (6 bytes) → `150_2040(23)`, `5_2008(29)`, `5_2468(4)`: **"Title Up!" Commoner 0-Star → Knight 1-Star, "Max HP increased for all Heroes HP +200"** over the drop panel; close → "Rewards" Diamonds 60, Mithril Ingot; the header **250/300 → 10/1500**. The next poll still lists the id, so the chest comes back at another random point. `evx` → tap → `150_2040(6)` with 327974: float **"…already ended"**, the chest stays (the trigger also fires on the refusal, so Title Up! opens again). `ev` off → the next poll `150_2038(0)` removes the chest. `LUA ERROR` 0. | `b-01-scene` to `b-09-ev-off`, `logcat-b-*.txt` |
| (c) | 战况: both tabs, help, bot row | **PASS, `prize_fix` finding** | 战况 → **`150_2053 {page_index: 0}`** → `150_2054(2711)`: "Today's Ranking", Summoner 1785 2880, Demonsnare Soul 2812, Angelina 2744 …; **My Rank: 43, Total Merit: 70**; scrolled: 41 Kiss of Blood 168, 42 … 100, **43 stefan QADELETE 70**. Bot row 41 → **`5_2033` QuerySimplePlayerReq + `7_3007` ArenaQueryPlayerReq** (stock handlers) → the player card "Kiss of Blood 1825, Title Commoner, Guild: None, Rank 41, Power 49896", no error. `?` → "Settlement Rules", **Current Rank: 43, Claimable 0 / 0, every band 0 / 0**; logcat `当前的系数为>>> 0`. 公会排行 → **`150_2055 {}`** → `150_2056(271)`: 8 rows, own **8 QADELETE 70** last, **no `GuildBattleRankUI.lua:224` error**; its help: Current Rank 8, 0 / 0. After the restart with `pf1` (`prize_fix` 1.0): player help **185 / 608** (band 41-60), guild help **60 / 195** (rank 8), logcat `当前的系数为>>> 1`. | `c-01-rank` to `c-10-guild-help-pf1`, `logcat-c-*.txt` |
| (d) | Nobility display | **PASS** | Island header **250/300** (row a's first frame). Guild → Hall of Merit → "Title": **Commoner 250/300 → Knight 1-Star** (`server-a2`, nob 0:250). `n28` on `prep-m28`: Hall of Merit **Warlord 2-Star 0/300000** (督军 row lit); Arena → "Attempts Left **6/5**" (the label overprints as "L6f/5"). | `a-01-enter-4s`, `d-03-hall-of-merit`, `d-06-hall-n28`, `d-08-arena-attempts`, `logcat-d-*.txt` |
| greps | Server and logcat | 0 / 0 | `grep -cE "Traceback\|ERROR"` = **0** in all 6 `server-*.{err,out}.log`; "undecodable" 0; "no handler" 0. WARNINGs other than PROBE: only the post-fight `5_2041` guide refusals (8 per fight). Logcat `LUA ERROR` **0**, `FATAL` **0** in all 38 captures. | the logs above |

Outcome rules for Phase B (plan A1):

1. **(a) passes → B2 built as planned.**
   - **`damage` is present** in every `150_2051` and equals the end panel's Round Damage (773113,
     680552): the client sends `param.damage = tonumber(self.totalOutDam or 0)`
     (`BattleFactorySpardaBoss.lua:229`), summed from the attacker side's damage events (`:176-187`).
   - **The end panel needs no `fight`**: it draws the same with `fight` unset and with `fightstats`
     (`fight {1, 3, upload false, stats [2 empty]}`). B2 leaves `fight` unset.
   - **`150_2049.heroes` is 6 ints by line position 1-6 (0 = empty slot), the angel separate**;
     `150_2051` repeats both in the same order, plus one `ClientOp` and `damage`.
   - The single claim arrives with an **empty body**: the client drops `prize_index 0` and `get_all
     false`, so B2 reads the proto defaults. Claim All is hidden by the client when no tier is
     claimable, so the 334104 get-all refusal is a server-side guard only.
   - The list and the info draw at gr 1, 2 and 8; no stop case.
2. **(b) passes → B1 built.** `5_2468` opens `BanneretAdvancePanel` without error → A3 keeps
   `5_2468` and `5_2008`. A chest whose id a later poll still lists comes back, so B1 must stop listing
   opened ids (O-W13-10 as planned).
3. **(c) passes → B3 built, with `prize_fix = 1.0` in both `150_2054` and `150_2056`** (finding 1).
   A bot-row tap does not raise; B3 sends bot rows as planned.
4. **(d) passes → A3/B4 as planned.**

Findings (no repo code was changed):

1. **An unset `prize_fix` is 0 in the Lua, not nil.** `GuildBattleRankUI.lua:192-193` and
   `GuildBattleRankingHelp.lua:97-98` fall back to 1 only on nil; the decoder hands an absent optional
   double over as 0, so the help panel multiplies every band by 0 (logcat `当前的系数为>>> 0`). O-W13-4's
   "`prize_fix` is left unset (the client reads 1)" does not hold; with 1.0 the panel reads the stock
   bands.
2. The client's protobuf encoder omits zero and false fields (`150_2047` single claim: 0 bytes).
3. Cosmetic: the player-rank rows overprint the name onto the guild column; the bot player card reads
   "Guild: None"; the end-panel title is "Battle Over" (the coin-trial image,
   `BattleFactorySpardaBoss:getFightResultEndWinTitleUrl`), not "Victory"; the arena label overprints
   "Attempts Left 6/5".

Deviations: (1) Flag `nob=<level>:<exp>` instead of `nob=<level>,<exp>`, because flags are
comma-separated; only the default 0:250 and `n28` were used. (2) Flag `pf<N>` (sets `prize_fix` in
`150_2054`/`2056`) was added to the launcher after row (c) to test the fix, which needed the restart
`server-a2`. (3) The `150_2001` change wraps the export's registered handler (queue `150_2042`, then the
stock body) instead of patching `spardaworld`'s body. (4) Real clock: the boss and event times are canned
(`now + 3600`), so the Wednesday/Saturday calendar was not exercised. (5) `fightstats` sends two empty
`ClientFightTeamStats` (no unit rows). (6) Get-all ran after re-opening the info (canned `prize 0`
makes tier 0 claimable again), because the client hides Claim All once tier 0 is claimed. (7) The
trigger pushes also follow the `evx` refusal, as the plan's "after any `150_2039`" reads. (8) Logcat
captures are cleared before some taps, so short navigation gaps are not in any capture; the server log
covers every request. (9) During the run another session committed `124eb73`, `d574ea8` and `002fc1c`
(Wave 13 plan rulings, docs only) on `master`; the export stayed `628c381`.

Copies (all in `C:/tmp/loa-run28a/`, never served from `data/`): `prep-m.db`, `prep-m28.db`
(`mkprep.log`), `throwaway-{a,m28}.db`, `db-after-{a,a2,m28}-end.db`; `QA-DELETE-ME-*.txt` (5). Logs:
`server-{a,a2,m28}` (`.err.log`/`.out.log`), `logcat-*.txt` (38), `sha1-before.txt`, `sha1-after.txt`,
`startpid-*.txt`, `apk-dates.txt`. Helpers as run 27 with paths changed (`h.sh`, `c.sh`, `save.sh`,
`enter.sh`, `snap.py`, `dbdiff.py`; `start.sh` runs `srv/probe_28a.py` under `timeout`; `stop.sh` kills
the listener and the launcher by pid), plus `mkprep.py`, `dry.py` and `srv/probe_28a.py`. Frames:
`C:/tmp/loa-run28a/frames/` (52 frames, JPEG q85; not copied into `docs/screens/`).

### Run 28 (07-12-2026): Wave 13 boss, random events, ranks, merit and nobility (ACC-W13)

Server: **`e036904`** (`master` HEAD: Wave 13 A2-A4, B1-B6, C1a/C1b and the Wave 14 plan docs; 361
handlers), exported with `git archive e036904` into `C:/tmp/loa-run28/srv/` (`settings.toml` copied from
run 27's export; no reparse point under `C:/tmp/loa-run28`). The launcher is `srv/acc_28.py` (run 27's
`acc_27.py` with the guard moved to `C:/tmp/loa-run28/`; `QA-DELETE-ME-acc_28.txt`); `time.time` and
`time.time_ns` are shifted before `server` is imported. Stock handlers of the export, no probe, no repo
code changed. **No APK build**: installed `bg.stefan.loa` 1.0.0.5, `firstInstallTime = lastUpdateTime =
2026-12-03 11:00:13` (`apk-dates.txt`). AVD `LOA_API30` was running and is left running, the app
force-stopped between servers and at the end. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `07-12-2026 09:46:44` and the same at `07-12-2026
11:33:04`; `data/player.db.pre-w13-acc` copied first (same SHA-1); `find .stock data -name "*.db" -size 0`
prints nothing; `.stock` 12296 files. Every adb, start and stop call ran under `timeout`, and every server
was killed by pid (`stop.sh`). The emulator rows ran 09:49-11:31.

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the
export's `db.connect`; `sparda.load` at Tue 08-12-2026 09:00 rolled season 2026-12-07, state 2; then
`sparda.defence` = run 27a row (e)'s 21 ints; `mkprep.log`): `prep-k.db` (level 72, VIP 0, guild 1
`QADELETE` level 22, `c2dd8724...`), `prep-kb.db` (`exploit` 500, `a925b4bb...`), `prep-kq.db` (every hero
at level 300, `f56a6ee6...`), `prep-k28.db` (`nobility_level` 28, `be7c92c8...`), one `QA-DELETE-ME-*.txt`
each. `evsched.py` (read-only) gave Tuesday's chest spawns: 05:00:00, 12:50:53, 20:28:45 (one chest each).

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-kb` | `throwaway-kb` (`prep-kb`) | A Tue 08-12 10:00 | 38240 / 24652 | 2 |
| `server-k28` | `throwaway-k28` (`prep-k28`) | A | 5848 / 6804 | 15 |
| `server-g` | `throwaway-g` (`prep-k`) | A | 38768 / 35824 | 13, 14 |
| `server-k` | `throwaway-k` (`prep-k`) | A | 42784 / 34520 | 3 (A), 4 (open) |
| `server-q` | `throwaway-q` (`prep-kq`) | A | 6440 / 9428 | 5 |
| `server-kd` | `throwaway-k` | D Tue 08-12 13:05 | 10400 / 37736 | 3 (D), 4 (mail), 6 |
| `server-kd2` | `throwaway-k` (restart) | Tue 08-12 13:20 | 26512 / 10916 | 16 (restart) |
| `server-ke` | `throwaway-k` | E Wed 09-12 22:30 | 32112 / 38376 | 7, 8 |
| `server-qe` | `throwaway-q` | Wed 09-12 22:45 | 41376 / 40892 | 9, 10 |
| `server-k11` | `throwaway-k11` (`prep-k`) | E | 36008 / 1868 | 11 |
| `server-qf` | `throwaway-q` | F Thu 10-12 22:20 | 40228 / 3384 | 12 |

Every listener was killed with `stop.sh`; each launcher exited with its listener (`tasklist` on every
`startpid-*.txt` finds none), no process command line names `loa-run28` but the checking shell, and
nothing listens on 8112.

**Outcome: 16 rows, all PASS; row 15's seventh fight is refused by the client itself (a buy alert), so
331014 was shown with a hand-made request. Server `Traceback|ERROR` 0 in all 22 logs, logcat `LUA ERROR`
0 and `FATAL` 0 in all 32 captures; the nine Wave 13 ids were sent and answered; the unanswered ids are
run 27's two.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 361 handlers | **PASS** | Export `e0369048a2e53ed37ca9c15e828216e9abd44110`. `hcount.py` (scratch copy of `prep-k`, deleted): `build_handlers -> 361`, `assert len(build_handlers(registry, settings)) == 361 holds`; 29 `150_*` ids: Wave 12's 18, `2037`/`2039` in `spardaevent`, `2043`-`2051` in `spardaboss`, `2053`/`2055` in `spardarank`, `2059` (`activity`), `2071` (`otherplayer`). APK as above. `LUA ERROR` 0 in every capture. | `hcount.log`, `apk-dates.txt`, `logcat-*.txt` |
| 2 | (A4a/A3) Bank payout on `prep-kb` at A | **PASS** | Login: `10:02:08 INFO loa.sparda sparda bank of player 1 paid: 500 merit, nobility {'old': 0, 'level': 1, 'exp': 200}`. `dbdiff`: **`sparda.exploit` 500 → 0**, `players.nobility_level/exp` (0, 0) → **(1, 200)**. Guild → Hall of Merit → "Title": **骑士 1★, 200/1500** (Knight 1-Star → Knight 2-Star). Docks → header **200/1500**. Level 1 advertises all heroes' max HP +200 (`nobility_level_info` 1001: effect_type 1, arg0 200, "Max HP increased for all Heroes"; the Title Up panel of row 13 shows "HP +200"); not applied (O-W13-2). A tap on the 1★ medal opens nothing. | `r2-01-after-login`, `r2-03-hall-of-merit`, `r2-06-island`, `dbdiff-r2.txt`, `r2-level1-effect.txt`, `logcat-r2-*.txt` |
| 3 | (B1) Chest at A and spawn 2 at D | **PASS** (spawn 2 opened by a scan swipe, deviation 3) | A, `prep-k`: the first poll on Docks entry already lists `150_2038(11)` (id 2026120810); the chest with a diamond bubble lies south of Potion Isle. Tap → **`150_2039`**, **`150_2040(34)`**, `5_2008` ×2: "Rewards" **Diamonds 132, Mithril Ingot, Wildfire Shortbow**; the chest is gone and the next polls answer `150_2038(0)`. `10:08:44 INFO loa.spardaevent 150_2039 player 1 opened chest 2026120810 (entry 1000, day 08-12-2026): [(9, 0, 132), (20, 1020, 1), (20, 30020, 1)]`. `dbdiff`: diamond 50389 → 50521, `items` +2, **`sparda.events` `{"day": "2026-12-08", "opened": [2026120810]}`**. D: `150_2038(11)` lists **2026120820** (spawn 12:50:53); the chest is drawn north-east of Heir of Light 1791 (`s-3-2`) and opened: `13:09:45 ... opened chest 2026120820 ...: [(9, 0, 228), (20, 1020, 1)]`, Rewards Diamonds 228, Mithril Ingot (`s-3-3`); `opened` [2026120810, 2026120820]. | `r3-03-chest`, `r3-04-open-2s`, `r3-05-open-5s`, `r3-06-after-poll`, `s-3-2`, `s-3-3`, `dbdiff-r3.txt`, `dbdiff-r3d.txt`, `logcat-r3-*.txt`, `logcat-r3d-*.txt` |
| 4 | (A4a) Small gold mine, mail 100280 with merit | **PASS** | A: own Gold Isle → Island Mining: **Small 3 Hours x60840 / merit x70**, Medium x112320/x131, Large x187200/x218 (fix factor 1.04 at power 39084). Small → `10:04:31 INFO loa.spardamine 150_2009 player 1 opened mine 1 (entry 1) on island 10020, power 39084`. D relaunch: **`13:05:06 INFO loa.mail mail 3 (template 100280) delivered to player 1: [[1, 0, 60840], [60, 0, 70]]`**; `dbdiff`: **`sparda.merit_today` 0 → 70**, mine 1 `settled` 1. Mailbox → "Resource Point Mining Reward": "Mining at your Resource Point in Gold Isle is complete…", **gold 60840 and merit 70**. Claim → `5_2225`, `5_2226(4)`, `5_2008(38)`, **`5_2008(29)`** (nobility); `gold` +60840, **`nobility_exp` 0 → 70**; Docks header **70/300**. | `r4-02-sizes`, `r4-03-mined`, `r4-04-city-d`, `r4-06-mail-open`, `r4-07-claimed`, `r4-08-header-d`, `dbdiff-r4-open.txt`, `dbdiff-r4-login.txt`, `dbdiff-r4-claim.txt`, `logcat-r4-*.txt` |
| 5 | (A4a/Wave 12) Full rob on `prep-kq` at A | **PASS** | Last of the Vampires 1824's mine 1000740003 (x38340, **x44**), "Challenges Left: 4/4" → Plunder → `robs mine 1000740003 (guild 7 member 4), 3 left` → three Auto Formation + Auto Battle waves (`power 128435 vs 48533 / 49898 / 27458, win`, each after the "enemy's Power is higher" alert) → **`10:04:46 ... robbed mine 1000740003: [(1, 0, 38340), (60, 0, 44)], merit 44 paid`** → "Rewards" **Gold 38340, merit 44**. `dbdiff`: `gold` +38340, **`nobility_exp` 0 → 44**, **`merit_today` 0 → 44**, `robs_used` 1, `robbed` [1000740003]; **`exploit` unchanged** (0, not in the diff). | `r5-02-bot-island` to `r5-16-map`, `dbdiff-r5.txt`, `logcat-r5-rob.txt` |
| 6 | (B3) 战况 at D | **PASS** | 战况 → **`150_2053`** → `150_2054(2721)`: "Today's Ranking", Skeleton King 1809 1582, Last of the Vampires 1821 1370 …; scrolled: 41 Demonsnare Soul 344, 42 Kiss of Blood 314, **43 stefan QADELETE 70**; **My Rank: 43, Total Merit: 70**; `13:11:11 INFO loa.spardarank 150_2053 player 1: 43 rows, rank 43, merit 70`. `?` → Current Rank 43, **185 / 608** = `sparda_rank` type 0, ranks 41-60 = `sparda.rank_reward(cfg, 0, 43)` (`rankreward-check.txt`). Bot row 42 → `5_2033` + `7_3007` → card "Kiss of Blood 1825, Commoner, Guild: None, Rank 42, Power 49896". 公会排行 → **`150_2055`** → `150_2056(280)`: 8 rows, **8 QADELETE 70** last; help Current Rank 8, **60 / 195** (type 1 rank 8); **no `GuildBattleRankUI.lua:224` error** (grep 0), `LUA ERROR` 0. | `r6-01-rank` to `r6-06-guildhelp`, `logcat-r6-rank.txt`, `rankreward-check.txt` |
| 7 | (A4a) Rank mails at E, once | **PASS** | `throwaway-k` at Wed 22:30, relaunch: **`mail 5 (template 100300) ... [[59, 0, 185], [60, 0, 608]]`**, **`mail 6 (template 100310) ... [[59, 0, 60], [60, 0, 195]]`**, `sparda merit day 08-12-2026 of player 1 closed: 70 merit, 2 rank mails`. `dbdiff`: bodies `70\|43` and `QADELETE\|70\|8`; `rank_day` 2026-12-08, `rank_merit` 70, `boss` `{"merits": {"2026-12-08": 70}}`, `merit_today` 0 for 09-12. Mails "Solo Daily Ranking Rewards" ("You earned 70 Merit … ranked 43!") and "Guild Daily Merit Ranking Rewards" ("Your Guild QADELETE earned 70 Merit …, ranked 8!"). Claims: `5_2468` Title Up Commoner 0 → Knight 1; `dbdiff`: **`guild_money` 0 → 245**, nobility (0, 70) → **(1, 573)**. Second relaunch: **no `loa.mail` line** (3 before, 3 after). | `r7-01-city` to `r7-11-relaunch2`, `dbdiff-r7-login.txt`, `dbdiff-r7-claim.txt`, `r7-relaunch2.txt`, `logcat-r7-*.txt` |
| 8 | (B2) The boss on `throwaway-k` at E | **PASS** | Docks → `150_2001`, `150_2002(0)`, **`150_2042(6)`**, `150_2004(8)`, `150_2006(392)`, `150_2029`, `150_2037`; the boss island reads **"Settles In: 23:24:52"**. Tap → **`150_2045`** → `150_2046(16)`: Root of All Evil, Hell Demon, **Blood Warlord** ("Guilds ranked 4-8 yesterday"), only its Challenge red; `22:35:22 INFO loa.sparda sparda boss window 09-12-2026 for player 1 opened: joined, guild rank 8`. Challenge → info **Attempts Left 3/3**, Settles In 23:24:24 → Challenge → Lineup Settings (pre-filled, x05053 "each Hero or Angel can fight only once per day") → Start Battle → **`150_2049`** (`fight 1 of 3, stage 3200002`), `150_2050(7)` → the fight → **`150_2051`** `22:39:59 ... damage 458638, window 458638, [(59, 0, 237), (60, 0, 1344)]`, `150_2052(52)`, `5_2468` (Title Up Knight 1 → 2★) → end panel **"Battle Over", Round Damage 458638, Rewards 237 and 1344** → arrow → `150_2001`, `2042`, `2004`, `2005`, `2029`, `2037`: the scene. Info: **Attempts Left 2/3**; the line is empty and the **five fielded heroes sit greyed** at the end of the list. `dbdiff`: **`guild_money` 245 → 482**, nobility (1, 573) → **(2, 417)**, `boss` `{"window": "2026-12-09", "joined": true, "guild_rank": 8, "fights": 1, "damage": 458638, "heroes": [206000, 315000, 210000, 309000, 209000], "angels": [502000], "pending": {}}`. | `r8-01-scene-3s` to `r8-14-greyed-down`, `dbdiff-r8.txt`, `r8-boss-state.txt`, `logcat-r8-*.txt` |
| 9 | (B2) ≥ 500,000 on `prep-kq` at E | **PASS** (finding 1) | `throwaway-q` at Wed 22:45 (its own 100300/100310 mails: 44 merit, the same bands). Fight 1 (Auto Formation, level 300) → `22:52:56 ... damage 1537989, window 1537989, [(59, 0, 391), (60, 0, 2220)]`; Title Up **Commoner 0 → Knight 2★**. Reward → "Reward List", **Total Guild Damage: 1537989**, tiers **500000 and 1000000 Claim**, 2500000 未达成. Claim tier 0 → **`150_2047`** → `22:55:35 ... tiers [0] claimed, [(20, 1340200, 2), (2, 0, 20)]`, "Rewards" **Archfiend Chest 2, Stamina 20**. Damage Ranking → **`150_2043`** → Leaderboard **one row, Lv.72 stefan 1537989**. `dbdiff`: `items` 1340200 ×2, `guild_money` 0 → 391, nobility (0, 44) → (2, 464); **`energy` 200/152 before and after** (finding 1). | `r9-01-list` to `r9-09-damage-rank`, `dbdiff-r9.txt`, `logcat-r9-*.txt` |
| 10 | (B2) Three fights → x05028 | **PASS** | Fights 2 and 3 (`22:56:27 ... fight 2 of 3`, `22:58:12 ... fight 3 of 3`) were left through pause → "Exit battle now?" → OK (finding 2: no `150_2051`). Info **Attempts Left 1/3**, then **0/3** and "You have completed today's challenge"; Challenge → float **"Congratulations! You've completed today's Boss chall…"** (x05028); logcat sends only the `150_2037` poll. | `r10-02-pause`, `r10-04-info-1left`, `r10-08-info-0left`, `r10-09-x05028-1s`, `r10-10-4s`, `logcat-r10-x05028.txt` |
| 11 | (B2) Fresh `prep-k` at E | **PASS** | Login: `merit day 08-12-2026 of player 1 closed: 0 merit, 0 rank mails`. The boss island is drawn; tap → `150_2045` → `150_2046(2)`, **`22:31:19 INFO loa.spardaboss 150_2045 for player 1 refused 334108: no merit on the day before 09-12-2026`**; float **"Your guild did not join Island Conquest yesterday.\nY…"** (a literal `\n`, finding 3), no window. | `r11-01-scene`, `r11-02-tap-1s`, `r11-03-tap-4s`, `logcat-r11-tap.txt` |
| 12 | (A4b) Mail 100250 at F | **PASS** | `throwaway-q` at Thu 22:20: **`mail 7 (template 100250) delivered to player 1: [[20, 1340200, 2], [2, 0, 20]]`**, `pending fight dropped unapplied` (fight 3's), `boss window 09-12-2026 for player 1 settled: damage 1537989, tiers mailed [1]`: tier 1 (1,000,000, reached and left unclaimed); tier 0 was claimed in row 9. "Demon Lord Invasion Reward": "All members of your Guild QADELETE dealt a total of 1537989 damage…", Archfiend Chest 2, Stamina 20 (not claimed). Second relaunch: no new mail (2 `loa.mail` lines before and after). | `r12-01-city` to `r12-04-relaunch2`, `dbdiff-r12.txt`, `r12-relaunch2.txt` |
| 13 | (B6) Academy gold donation | **PASS** | `throwaway-g`: Academy → Training Grounds → EXP Bonus → Contribute → Gold Donation 40000 → OK → `5_2463`, `5_2464(11)`, `5_2008(29)` ×2, **`5_2468(4)`**; `10:06:42 INFO loa.guild player 1 donated 40000 (GUILD_TECH_DONATE_GOLD) to tech (11000, 3): level 1 exp 3, +300 guild_money, +300 nobility exp (nobility 0 -> 1, exp 0)`. **"Title Up!" Commoner 0-Star → Knight 1-Star**, "Max HP increased for all Heroes HP +200"; the popup header 0/300 → **0/1,500**. Hall of Merit: **骑士 1★, 0/1500**. `dbdiff`: `gold` −40000, **`guild_money` 0 → 300**, **`nobility_level` 0 → 1**, `guild_techs` +1, `guild_daily` +1. | `r13-05-academy` to `r13-12-hall`, `dbdiff-r13.txt`, `logcat-r13-*.txt` |
| 14 | (B5) Common banquet | **PASS** | Same copy: Banquet Hall → Common Banquet Host (970) → OK → `5_2437`, `5_2445`; `10:09:05 INFO loa.picnic player 1 opened a mode-1 banquet at grill 2 for 970 diamonds; treasure [(20, 204000, 1), (1, 0, 120000), (20, 1120, 40), (60, 0, 100)]`. `dbdiff`: **`nobility_exp` 0 → 100**, diamond −970, gold +120000, `items`. `grep -c "is not kept"` = **0**. | `r14-02-banquet`, `r14-04-hosted-3s`, `dbdiff-r14.txt`, `logcat-r14-host.txt` |
| 15 | (B4) Arena 6/5 at nobility 28 | **PASS** (seventh by a hand-made request, deviation 2) | `prep-k28`: Arena → **"Attempts L6f/5"** (6/5, the label overprints). Six fights accepted (`7_3011` ×6: wins 1805 → 1714 → 1199 → 839 → 587 → 410, one loss to 287 at power 130978); the label reads 0/5; `arena.daily_count` 0 → 6. The seventh Challenge: the client shows its own **"Spend 200 Diamonds to buy 1 challenge attempts?"** and sends nothing (Cancel). `fc15.py` (`tools/fake_client.py`'s `Conn`, app force-stopped): **`7_3011 -> 7_3012 ArenaFightRes status 331014`**, `10:25:07 INFO loa.arena 7_3011 for player 1 refused 331014: 6 of 6 fights used`. | `r15-02-arena`, `r15-f6-after`, `r15-f7-1s`, `fc15.log`, `dbdiff-r15.txt`, `logcat-r15-*.txt` |
| 16 | Relaunch, restart, greps, unanswered ids | **PASS** | After row 6 on `throwaway-k`: force-stop, listener 37736 killed, `db-before-restart.db`, restarted (`server-kd2`, Tue 13:20), relaunch → Docks: `150_2001 ... state 2`; `dbdiff.py`: **`sparda`, `sparda_mines`, `mails` identical**, `players` `energy_at` only (and the trains timer). `grep -cE "Traceback\|ERROR"` = **0** in all 22 `server-*.{err,out}.log`; "undecodable" 0; "no handler" 0. WARNINGs: 40 post-fight `5_2041` guide refusals only. Logcat **`LUA ERROR` 0, `FATAL` 0** in all 32 captures. `unans.py`: 50 ids sent; without an answer key **`150_2059` and `5_2039`**, run 27's list; the Wave 13 ids `150_2037`, `2039`, `2043`, `2045`, `2047`, `2049`, `2051`, `2053`, `2055` all answered by their handlers. | `dbdiff-r16.txt`, `unans-28.txt`, `/c/tmp/loa-run27/unans-27.txt`, the logs above |

Findings (no repo code was changed):

1. **A boss tier's Stamina 20 is dropped when energy is above the level cap**: `spardaboss.py:202`
   `item.grant_prizes(conn, cfg, pid, prizes, commit=False)` passes no `energy_over_cap`, so
   `db.add_energy` (`db.py:1166-1188`) keeps 200/152 and adds nothing, while the Rewards panel shows
   "Stamina 20" (`22:55:35 ... tiers [0] claimed, [(20, 1340200, 2), (2, 0, 20)]`; `energy` 200 before and
   after). The same holds for the 100250 mail at claim. This is the server's general cap rule (only the
   meal prizes pass `over_cap`); whether boss stamina should pass it is the owner's call.
2. **Leaving a boss fight through pause → "Exit battle now?" sends no `150_2051`**: the fight and its
   heroes are spent by `150_2049`, the scene is shown at once, and the pending fight is dropped at the
   next settle after the grace (`pending fight dropped unapplied`, row 12). No retry dialog.
3. Cosmetic: the 334108 float prints a literal `\n` ("yesterday.\nY…"); the boss-day fight merit (category
   60 from `150_2051`) does not count to `merit_today` (mining and robbing only, `sparda.py:43-44`), so
   Wednesday closed with 0 on `prep-kq`; a single grant can raise two levels at once (Commoner 0 →
   Knight 2★, one `5_2468`); bot cards still read "Guild: None".

Deviations: (1) `prep-kq` ran at Wed 22:45, not 22:30, because it was served after `throwaway-k`'s E
session (clocks only move forward per copy). (2) Row 15's seventh fight cannot be sent from the client
(its own buy alert), so `fc15.py` sent an empty `7_3011` to show 331014. (3) Row 3's spawn-2 chest was
opened by a map-scan swipe that started on it, not by a separate deliberate tap; `s-3-2` shows the chest,
`s-3-3` the Rewards panel, and the server log the open. (4) Rows 13 and 14 ran on their own copy
`throwaway-g` (from `prep-k`) so the donation and the banquet do not move row 4's header. (5) Row 10 ran
on `prep-kq` after row 9; fights 2 and 3 were left through pause to save the 3-minute fights. (6) The
arena replays were skipped through pause → "Skip battle and view results?". (7) Row 16's restart ran
after row 6 on `throwaway-k` (Tue 13:20), not at the end. (8) Row 9 left tier 1 unclaimed on purpose so
row 12 has a tier to mail. (9) Some logcat captures were cleared before a tap, so `150_2015`, `150_2017`
and `150_2057` are in the server logs but in no capture.

Copies (all in `C:/tmp/loa-run28/`, never served from `data/`): `prep-{k,kb,kq,k28}.db` (`mkprep.log`),
`throwaway-{kb,k28,g,k,q,k11}.db`, `db-before-*.db`, `db-after-*.db`; `QA-DELETE-ME-*.txt` (11). Logs:
`server-{kb,k28,g,k,q,kd,kd2,ke,qe,k11,qf}` (`.err.log`/`.out.log`), `logcat-*.txt` (32), `dbdiff-*.txt`,
`sha1-before.txt`, `sha1-after.txt`, `startpid-*.txt`, `apk-dates.txt`, `hcount.log`, `unans-28.txt`,
`fc15.log`, `rankreward-check.txt`. Helpers as run 27 with paths changed (`h.sh`, `c.sh`, `save.sh`,
`enter.sh`, `snap.py`, `dbdiff.py`, `pair.py`, `unans.py`; `start.sh` runs `srv/acc_28.py` under
`timeout`; `stop.sh` kills the listener and the launcher by pid), plus `mkprep.py`, `hcount.py`,
`evsched.py`, `fight.sh`, `scan.sh`, `fc15.py` and `srv/acc_28.py`. Frames: `C:/tmp/loa-run28/frames/`
(88 frames, JPEG q85; not copied into `docs/screens/`).

### Run 29 (07-12-2026): Wave 14 crusade map, teams, fights, training, ranks and store 19 (ACC-W14, with the A1 probe rows)

Server: **`567b7bf`** (`master` HEAD: Wave 14 A2-A3b, B1-B6, C1 merged; 378 handlers), exported with
`git archive 567b7bf` into `C:/tmp/loa-run29/srv/` (`settings.toml` copied from run 28's export; no reparse
point under `C:/tmp/loa-run29`). Launcher `srv/acc_29.py` (run 28's `acc_28.py`, guard moved to
`C:/tmp/loa-run29/`; `QA-DELETE-ME-acc_29.txt`); `time.time`/`time.time_ns` shifted before `server` is
imported. No repo code changed. **No APK build**: `bg.stefan.loa` 1.0.0.5, `firstInstallTime =
lastUpdateTime = 2026-12-03 11:00:13` (`apk-dates.txt`). AVD `LOA_API30` (emulator pid 23604) was running and
is left running, the app force-stopped between servers and at the end. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `07-12-2026 12:13` and the same at `07-12-2026 13:22:27`;
`data/player.db.pre-w14-acc` copied first (same SHA-1); `find .stock data -name "*.db" -size 0` prints
nothing; `.stock` 12296 files. Every adb, start and stop call ran under `timeout`; every listener was killed
by pid (`stop.sh`), nothing listens on 8112 at the end. The emulator rows ran 12:15-13:20.

**The A1 probe (run 29a) was not run on its own**: the B handlers were already built, so every A1 row
(a)-(h) was checked against the real handlers inside this run and is listed as its own line below.

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the export's
`db.connect`, which adds `crusade`, `crusade_teams` and `players.crusade_point`; `guilds.level = 30` on every
copy; `mkprep.log`): `prep-w.db` (level 72, VIP 0, `19e887e5...`), `prep-wq.db` (every hero level 300,
`diamond` 20000, `c59470ae...`), `prep-ws.db` (`crusade_point` 5000, `d8a5b23a...`). Derived throwaways:
`throwaway-w10.db` = `throwaway-w` at D with `crusade_teams` team 3 deleted (stands for a Regist disband,
finding 1), `throwaway-w10s.db` = `throwaway-w10` after the lost fight with `diamond` 500. One
`QA-DELETE-ME-*.txt` each (10). The account holds 14 heroes of quality 53 and 3 goddesses, so no quality
raise was needed (ACC limit 5).

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-wr` | `throwaway-w` | R Tue 08-12 10:00 | 8756 / 30864 | 2, 3, A1 a (state 0) |
| `server-wa` | `throwaway-w` | A Wed 09-12 10:00 | 8156 / 40620 | 4, A1 a (1), b, c; `fc29a` |
| `server-wb` | `throwaway-w` | B Sat 12-12 04:00 | 36296 / 20672 | 5, A1 a (2) |
| `server-wc` | `throwaway-w` | C Sat 12-12 10:00 | 36008 / 21992 | 6, A1 a (3), d; `fc29d` |
| `server-wd` | `throwaway-w` | D Sun 13-12 12:00 | 34096 / 39996 | 10 (crystal), 11, A1 a (4) |
| `server-w10` | `throwaway-w10` | Sun 13-12 12:15 | 30272 / 21200 | 10 (loss, refill), A1 g |
| `server-w10s` | `throwaway-w10s` | Sun 13-12 12:25 | 8648 / 37412 | 10 (327938) |
| `server-wqa` | `throwaway-wq` (`prep-wq`) | A | 20260 / 10612 | 4 on `wq` (two teams, disband) |
| `server-wqb` | `throwaway-wq` | B | 10352 / 12152 | 5 on `wq` |
| `server-wqd` | `throwaway-wq` | D | 36564 / 42972 | 7, 8, 9, A1 e, f, g |
| `server-wqe` | `throwaway-wq` | E Sun 13-12 23:30 | 38524 / 26004 | 12 (E), A1 a (5), h |
| `server-wqf` | `throwaway-wq` | F Mon 14-12 10:00 | 28880 / 24840 | 12 (F), 13, A1 h |
| `server-wqf2` | `throwaway-wq` (restart) | Mon 14-12 10:10 | 13272 / 8172 | 13 (second relaunch), 16 |
| `server-wfc` / `-wfe` / `-wff` | `throwaway-wf` (`prep-w`) | C / E / F | 30348 / 12996, 34520 / 20696, 26712 / 41204 | 15 |
| `server-wsa` | `throwaway-ws` (`prep-ws`) | A | 35892 / 42020 | 14 |
| `server-wf2` | `throwaway-w` | F | 36992 / 22144 | 3 (second day) |

**Outcome: 16 ACC rows and 8 A1 rows. 13 ACC rows PASS, rows 8 and 9 PASS on the bottom road (deviation
2), row 6 PASS with its bot step shown by `fake_client` (client-unreachable); A1 (a)-(h) PASS except the
pre-flight enemy taps in Regist (client-unreachable, server answer shown by `fake_client`) and A1 (f) on a
road where the player owns a team of the same id (finding 1). Server `Traceback|ERROR` 0 in all 36 logs;
logcat `LUA ERROR` 78 in 2 of 93 captures, all `GVGDataHelp.lua:1436` from finding 1, `FATAL` 0; all 17 Wave
14 ids sent and answered; the unanswered ids are run 28's two.**

A1 rows (checked against the real handlers):

| A1 | Result | What I saw | Evidence |
|---|---|---|---|
| (a) map in states 0-5 | **PASS** | 0 休赛 "Off-season ends in 18 h 57" + cloud + 统计 emblem; 1 报名 "Sign-up Ends In 2 Days 16 h", points 0/30, "Teams Signed Up: 0"; 2 匹配 gvg001010; 3 准备 VS bar QADELETE vs Skeleton Archer 1803, enemy points 6/30; 4 战斗 enemy side, points 6/6, arrow on the crystal; 5 结算 gvg001008 + 统计. No `GVGMapBuild.lua:78/91` error, `LUA ERROR` 0 in every map capture. | `r2-02-map-8s`, `a-w-2-8s`, `r5-2-8s`, `r6-2-8s`, `wd-2-8s`, `r12e-2-8s`, `logcat-r2-map.txt`, `logcat-a-w.txt` |
| (a) pre-flight: enemy crystal and enemy 上路据点 in Regist | **UNREACHABLE in the client; server PASS** | In state 1 the client locks the camera to the own half (`GVGMapUI.lua:917-921` `sceneWidth=1200; focusAt(600,0)`); two slow swipes do not scroll. `fc29a.py` (fake_client, app stopped) sent the two requests: `152_2025 {guild_id (1,0)}` → status 0, crystal level 0, `max_hp 560000 hp 560000`, prize gold 200000; `152_2005 {1, (1,0)}` → status 0, `point_info {1, max_teams 30, total 0, rest 0, prizes gold 100000, points 5500}`. No refusal. | `a1a-03-scrolled`, `fc29a.log` |
| (b) timetable, ranking, store, training | **PASS** (store 20 tab not drawn) | `2008` six rows, sign-up current "0/3 teams set" (state 1); `2010` empty → b00055 "No ranking data yet", ranked at D (row 11); store 19 lists in 战功 (row 14); `2037`/`2038` → donation (row 3). No store-20 tab is drawn in the Guild Clash shop (`AllShopUI.lua:375` right tab group not visible); nothing sent. | `a1b-01-timetable-s1`, `a1b-02-rank-empty`, `r14-05-tabs`, `r14-08-tab2` |
| (c) teams in Regist | **PASS** | `2023`/`2024(0)` → stand-by 0/3; Add All → `2019` → "create 1, create 2, create 3", three teams `[g, h×5, 0]`; Adjust → move a hero → Confirm → "edit 1", stored `[502000, 315000, 0, …]`; own top point → `2005`/`2006` → Add Team → `2021` "teams [1, 2] to road 1" → `2044` → 2/30; own goddess → `2027`/`2028` Lv.1 3.5M HP (an accidental tap, the info panel draws). On `wq` a Regist disband → `2019` "dissolve 3", row kept as 7 zeros, the client drops it from the choose list. | `r4-02-addall` to `r4-13-map-1-1`, `a1a-01-enemy-side`, `wqa-03-disbanded`, `dbdiff-r4.txt` |
| (d) enemy point in Ready, a bot → `2023` | **PASS for the panel; bot step UNREACHABLE in the client** | `2005`/`2006(2957)` → Garrison Team (6 Total), six bot rows; a bot row tap sends nothing: `CrossGVGLineUpPanel.lua:271` needs `self.owner`, `owner = data.isOurs` (`:43`). `fc29d.py`: `152_2023 {guid (1, 2000001803)}` → status 0, 3 teams on roads 1-3, 6 units, goddess position 0, `angel_fight_times` 3, `buy_fight_times` 5. | `r6-04-enemy-point`, `r6-05-bot-teams`, `fc29d-c.log` |
| (e) crystal fight, replay, return | **PASS** | Row 7. `2031` target 0 → result 战功 82 / 积分 1000 → 查看战报 → `211_2251` → `211_2252`, `fight_type 28`, Round Damage 7350000, Merit +82, Guild Points +1000 → arrow → `152_2001`/`2003` → map with the crystal broken and `2036`/`2042` applied. | `r7-04-result` to `r7-09-back`, `logcat-r7-replay.txt` |
| (f) point fight with `2029`, `2040` | **PASS on the bottom road; FAIL on a road whose bot team id the player owns** | Row 8. Top/mid on `throwaway-w` (teams 1-3): 72 `LUA ERROR` `GVGDataHelp.lua:1436`, the panel draws no defender (finding 1). Bottom road with own teams 1-2: six defenders, `2029` → compare with the bot's units and HP → `2031` → 胜, `2040` + `2042`; the defender reads 已击败. | `r10-08-mid-fightpanel`, `logcat-r10-mid.txt`, `r8-04-result`, `r8-08-after-win` |
| (g) buy and refill | **PASS** | Buy: "Spend 300 Diamonds…" → `2017`/`2018` → (1 left); second buy of team 1 "Spend 500" (tier 2). Refill: "Team HP Lost 100%, ×1000" → `2045`/`2046` → 50389 → 49389. | `r8-10-buy-confirm`, `r8-15-buy2-confirm`, `r10-16-supply-confirm`, `r10-17-refilled` |
| (h) 统计 in End and Rest | **PASS** | Row 12. | `r12-01-account-e`, `r12-02-account-f` |

ACC rows:

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 378 handlers | **PASS** | Export `567b7bf5980297a061fd7173df06b95b45317507`. `hcount.py` (scratch copy of `prep-w`, removed after the process exited): `build_handlers -> 378`, the assert holds; 17 `152_*` ids: `2001/2003/2005/2007/2025/2027` `crusadeworld`, `2009/2013` `crusaderank`, `2011/2037` `crusadetrain`, `2017/2029/2031/2045` `crusadefight`, `2019/2021/2023` `crusadeteam`. | `hcount.log`, `apk-dates.txt`, `export-sha.txt` |
| 2 | (B1) Map and timetable at R | **PASS** | Guild → Guild Clash → `152_2001` (`round 07-12-2026 state 0`), `152_2002(16)`, `152_2003`, `152_2004(488)`: both camps drawn (0/0), "Off-season ends in 18 Hour 57" = Wed 05:00, `LUA ERROR` 0. 赛程 → `2008(125)`: Truce current, Sign-up 12/9 05:00, Matchmaking 12/12 03:00, Prep 12/12 05:00, Match 12/13 11:00, Results 12/13 23:00. | `r2-02-map-8s`, `r2-03-timetable`, `r2-04-timetable-scrolled`, `logcat-r2-*.txt` |
| 3 | (B4) Donation at R and F | **PASS** (energy capped, finding 5) | 培养 → `2037` "goddess level 0 xp 0" → Contribute → Gold 80000 → OK → `2011`/`2012(5)`: `donated type 2: 80000 gold, +1200 exp (30 x 40 seats), goddess level 0 -> 1 xp 700, energy 200`; Lv.1 700/1000, Daily 1/1. Second tap: client float "You've already donated today" (f00459), nothing sent. `dbdiff`: `gold` −80000, `crusade.angel_level/xp/donate_day` (1, 700, 2026-12-08). F: level 1 → 2, xp 900 (Lv.2 900/1500). | `r3-01-train` to `r3-06-second-1s`, `r3f-02-donated`, `dbdiff-r3.txt` |
| 4 | (B2) Teams at A | **PASS** | See A1 (c); Switch Channel → Mid Lane → `2021` "teams [2] to road 2" → `2044` → top 1/30, mid 1/30. `dbdiff`: `crusade_teams` 0 → 3 rows, roads 1, 2, 0. | `r4-09-dispatched`, `r4-13-map-1-1`, `dbdiff-r4.txt` |
| 5 | (B1) Match at B | **PASS** | Map in 匹配, gvg001010 "Finding a suitable opponent", 58 min. `crusade 07-12-2026 for player 1 matched: bot ranks 1803-1808, crystal level 14, 784 ms`. `dbdiff`: `joined` 1, `number` 1, `matched` 1, `seed` 197742452, `enemy` "Skeleton Archer 1803", 6 members × 3 teams (team k on road k), crystal hp 7350000. | `r5-2-8s`, `dbdiff-r5.txt`, `r5-crusade-row.txt` |
| 6 | (B1/B2) Ready at C | **PASS** (bot step by `fake_client`) | VS bar; enemy top point → six bot rows; bot `2023` as A1 (d); 阵容 → Disband → "Cannot disband teams during the Prep Phase" (gvg000059), nothing sent. | `r6-2-8s`, `r6-04-enemy-point`, `r6-07-disband-1s`, `fc29d-c.log` |
| 7 | (B3) Crystal on `prep-wq` at D | **PASS** | Attack → `2023`/`2024` (two teams, the dissolved third left out) → compare (防御塔, power 1000) → `2031`: `team 1 hits target 0 road 0: 7350000 damage, score 1000, broken`, mail 101000 `[[1, 0, 200000], [20, 1121000, 3]]`, `2036` + `2042` after `2032`; replay and return as A1 (e). The level-72 copy broke it too in three fights (2938172 / 2636966 / 1774862, scores 399 + 358 + 243 = 1000). `dbdiff`: `battle.crystal {hp 0, score 1000}`, `exploit`/`crusade_point` +82 (`w`: 246), `fight_reports` type 28. | `r7-*`, `r10-04-result-3s` to `r10-f3-panel`, `dbdiff-r7-r9.txt`, `dbdiff-r10-crystal.txt` |
| 8 | (B3) A whole point on `prep-wq` | **PASS on 下路** (deviation 2) | Bottom point → six defenders → five wins with two teams of two times plus buys of 300 and 500 (`buys 1`, `buys 2` of team 1): `power 128435 vs 28072 … 90290 … 56935, win`, each `2040` + `2042`, 战功 22/22/22/22/72/45; the sixth `2036`, mail **101030** `[[1, 0, 100000], [20, 1121000, 1]]`, Remaining 0/6, the bottom goddess gets the arrow. `battle.points.3.beaten` 6 entries, score 5500, `kills` 6. | `r8-01-panel` to `r8-17-map-broken`, `dbdiff-r7-r9.txt` |
| 9 | (B3) Goddess | **PASS on 下路** (one fight breaks it) | Bottom goddess Lv.14 1120万 HP, ×160000 → Attack → `team 1 hits target 2 road 3: 11200000 damage, score 500, broken`, mail 101060 `[[1, 0, 160000], [20, 1121000, 2]]`, 战功 82. The "one time, then 购买" step is moot: the target is gone after one fight. `angels.3 {hp 0, order 1, score 500}`. | `r9-01-goddess-info`, `r9-f1-result`, `r9-f1-panel` |
| 10 | (B3) Lost fight, refill, short diamonds | **PASS** (on `throwaway-w10`, deviation 3) | Bottom point → Daenerys 1807 (90289) → `152_2031 … power 39084 vs 90290, loss` → 败 → Keep Challenging → `2023`: team 1 skulls, (1 left) → Supplies → "Team HP Lost 100%, ×1000" → `152_2045 … refills team 1 for 1000 diamonds`, 50389 → 49389, usable. `throwaway-w10s` (500 diamonds): **`152_2045 for player 1 refused 327938: 500 diamonds, 1000 needed`**, "Not enough Diamonds", the team stays dead. | `r10-09-*` to `r10-17-refilled`, `r10s-03-float-1s`, `dbdiff-r10-loss-refill.txt` |
| 11 | (B5) Ranking at D | **PASS** | `152_2009 player 1: state 4, …, rank 1, 战功 246, kills 0` → Leaderboard **1 stefan QADELETE 0 246**. | `r11-01-rank` |
| 12 | (B5) 统计 at E and F | **PASS** | E: 结算 "Tallying battle results…", 统计 → `2014(125)`: 胜利, Golem 1000/1000, Bottom Stronghold 5500/5500, Bottom Goddess 500/500, others 0/5500, 0/500, 0/1000; last hit 2026.12.13 12:10:56; 7000; enemy column 0. F (new round rolled): the same view from `last` (`state 0, round 07-12-2026, guild point 7000, win`). | `r12-01-account-e`, `r12-02-account-f` |
| 13 | (A3a/C1) Settlement at F | **PASS** | Login: `mail 9 (template 101070) … [[74, 0, 1200], [1, 0, 300000]]`, `mail 10 (template 101080) … [[74, 0, 1875]]`, `settled: guild point 7000, win, 2 mails`. Claims: "Your Guild won…" 1200 + 300000; "You placed No.1…" 1875; `dbdiff`: `crusade_point` 369 → 3444, `gold` +300000. Second relaunch after a restart: 0 `loa.mail` lines. Timetable: Round 1, Past Matches, Victory, 12/13 12:10, Opponent Skeleton Arch…. | `r13-01-timetable` to `r13-10-claimed2`, `dbdiff-r13-claim.txt` |
| 14 | (B6) Store 19 at A | **PASS** (store 20: no tab drawn) | 战功兑换 → `5_2129`/`5_2130(135)`: rows priced in 战功, header 5,000; Heavy Iron Shield 380 → Confirm → `5_2135`: `bought merchandise 1900090 (store 19 slot 3) for 380 in 74`, 4,620, Sold. `dbdiff`: `crusade_point` 5000 → 4620, `items`, `stores`. | `r14-01-store19` to `r14-08-tab2`, `dbdiff-r14.txt` |
| 15 | Fresh copy not signed up | **PASS** | C: `matched: not joined`, cloud + "Your Guild isn't taking part…" (gvg001014), no 统计; E: same, no 统计; F: 统计 drawn → `152_2013 … refused 338085: no last round to show` → float "Your Guild is not taking part in this round…". | `r15c-2-8s`, `r15e-2-8s`, `r15-04-tap-1s` |
| 16 | Restart, greps, unanswered ids | **PASS** | `throwaway-wq` restarted at Mon 10:10: `dbdiff.py` → only `players.energy_at` and the hero-training timer; `crusade`, `crusade_teams`, `mails` identical; the round roll had reset roads, times and buys (O-W14-16) and kept `last`/`history`. `grep -cE "Traceback\|ERROR"` = **0** in all 36 logs; "undecodable" 0, "no handler" 0; WARNINGs: 5 post-fight `5_2041` guide refusals. `unans.py`: 42 ids sent; without an answer key **`150_2059`, `5_2039`** (run 28's list); every `152_*` request answered (`2002`…`2046`). | `dbdiff-r16.txt`, `unans-29.txt`, the logs |

Findings (no repo code was changed):

1. **Bot team ids collide with the player's team ids, so the fight panel of a point raises**:
   `crusade.py:561` gives every bot member's teams `"team_id": k + 1` (1-3) and `bot_team_info` sends it as
   `teamId` (`crusade.py:1183`). The client's `GVGDataHelp:getMyFightAbilityByHeroInfo` treats a defender
   team as the player's own when its `teamId` equals one of `getValidMyTeams()` (`GVGDataHelp.lua:1001-1016,
   1107-1115`; every team with units counts) and then looks the bot's goddess up among the player's angels;
   `getAngelFightAbilityByEntry` has an inverted nil check (`:1433`) and raises at `:1436` `attempt to index
   field 'serverInfo'`. In state 4 `GVGFightPanel` then draws no defender (72 `LUA ERROR` on the mid point
   of `throwaway-w`, `logcat-r10-mid.txt`; 6 trailing in `logcat-r11-rank.txt`). A player who owns teams 1-3
   can fight no point at all from the client; the server answered `152_2006` status 0 (no server line).
   Workaround used: copies owning teams 1-2 only (bottom road, bot team id 3). Fix direction: bot `teamId`s
   that never equal a player team id (e.g. 4-6) with `_defender`/`beaten` keyed the same way.
2. Every own team reads **Power 5000**: `team_info` sends `u.ability` (`crusade.py:1167`), which is
   `ClientHero.ability` = the stock npc row's flat 1000 (`hero.py:252`, `team.py:89`), goddess 0. The fight
   uses `bots.power` (128435 / 126488 level 300, 39084 level 72). Cosmetic; the client sorts by it.
3. Defender cards read **"Win to Get X0"** and an empty **"Finisher:"**: `bot_team_info`
   (`crusade.py:1176-1194`) sets no `prizes` and `defence_name ""`, while `GVGFightMemberRender.lua:30,
   105-107` draws `prizes[1].amount`. The 战功 paid is right (22, 72, 45 = `floor(power × 0.0008)`).
4. Cosmetic: the timetable shows "Round 0" before the first joined round (O-W14-19 expected no label).
5. The donation's 体力 (60) is capped at 200/152 (`crusadetrain.py:38, 219`, O-W14-15 "capped as
   everywhere"), as run 28 finding 1.
6. Client behaviour: in Regist the map is locked to the own half (`GVGMapUI.lua:917-921`); a bot row on
   a point sends no `152_2023` (`CrossGVGLineUpPanel.lua:271`, owner only); `openChoosePanel` swallows one
   `152_2024` while `fight_result` is left set from a result left through the replay (`GVGMapUI.lua:661-664,
   785-786`), so the first 挑战 after a replay opens nothing and a second tap does; no store-20 tab is drawn.

Deviations: (1) A1 was folded into this run (B already built), not run as 29a with canned answers.
(2) Rows 8 and 9 ran on 下路, not 上路: with finding 1 only a road whose bot team id the player does not own
draws; `throwaway-wq` disbanded team 3 in Regist through the client for that. (3) Row 10 ran on
`throwaway-w10` (team 3 deleted in the DB, standing for that disband) and `throwaway-w10s` (`diamond` 500);
the level-72 copy first broke the crystal itself (three fights) because points need it dead
(`crusadefight.py:227`). (4) The pre-flight enemy taps in Regist and row 6's bot `2023` are
client-unreachable; `fc29a.py` / `fc29d.py` (fake_client, app stopped) show the server's answers, which
are not refusals. (5) Row 7's crystal fell in one level-300 fight, so "repeat until it breaks" was one
fight; row 9's goddess likewise, so its "then 购买" did not apply (buys shown in row 8). (6) Row 11 ran on
`throwaway-w` (246 战功). (7) Row 16's restart ran at F on `throwaway-wq`, combined with row 13's second
relaunch. (8) A swipe on the map in Regist landed as a tap on the own mid goddess (`152_2027`, A1 c);
another opened Mercenary Camp at R (no request of interest). (9) A store tap meant for tab 2 opened a
merchandise confirm (Necronomicon 1000), cancelled, nothing bought.

Copies (all in `C:/tmp/loa-run29/`, never served from `data/`): `prep-{w,wq,ws}.db` (`mkprep.log`),
`throwaway-{w,w10,w10s,wq,wf,ws}.db`, `db-before-*.db`, `db-after-*.db`; `QA-DELETE-ME-*.txt` (10). Logs:
`server-*.{err,out}.log` (18 servers), `logcat-*.txt` (93), `dbdiff-*.txt`, `sha1-before.txt`,
`sha1-after.txt`, `startpid-*.txt`, `apk-dates.txt`, `hcount.log`, `unans-29.txt`, `fc29a.log`,
`fc29d-c.log`, `r5-crusade-row.txt`. Helpers as run 28 with paths changed (`h.sh`, `c.sh`, `save.sh`,
`enter.sh`, `snap.py`, `dbdiff.py`, `pair.py`, `unans.py`, `start.sh`, `stop.sh`), plus `go.sh` (log in →
Guild → Guild Clash), `crys.sh`, `pf.sh`, `mkprep.py`, `hcount.py`, `fc29a.py`, `fc29d.py` and
`srv/acc_29.py`. Frames: `C:/tmp/loa-run29/frames/` (133 frames, JPEG q85; not copied into `docs/screens/`).

### Run 29b (07-12-2026): re-check of run 29 finding 1, crusade bot team ids 4-6 and the defender cards

Server: **`972a588`** (`master` HEAD: run 29's export plus `75df38c` bot team ids `BOT_TEAM_BASE + road`
= 4-6 and `972a588` the defender card's 战功 prize and finisher; 378 handlers), exported with
`git archive 972a588` into `C:/tmp/loa-run29b/srv/` (`settings.toml` copied from run 29's export; no reparse
point under `C:/tmp/loa-run29b`). Launcher `srv/acc_29b.py` (run 29's `acc_29.py`, guard moved to
`C:/tmp/loa-run29b/`); helpers as run 29 with paths changed, plus `g2.sh` (city → Guild → Guild Clash, because
`go.sh`'s Guild tap twice landed before the city was ready). No repo code changed. **No APK build**:
`bg.stefan.loa` 1.0.0.5, `firstInstallTime = lastUpdateTime = 2026-12-03 11:00:13` (`apk-dates.txt`). AVD
`LOA_API30` (emulator pid 23604) was running and is left running, the app force-stopped between servers and at
the end. `data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `07-12-2026 13:44:50` (the
value run 29 records at its end) and the same at `07-12-2026 15:41:30` (after run 30a); `find .stock data
-name "*.db" -size 0` prints nothing. Every adb, start and stop call ran under `timeout`; every listener was
killed by pid (`stop.sh`), nothing listens on 8112 at the end. The emulator rows ran 13:46-14:07.

Copy (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the export's
`db.connect`; `mkprep.log`): `prep-wq.db` = run 29's level-300 setup (guild level 30, every hero level 300,
`diamond` 20000; `dd95541f...`), served as `throwaway-q.db`. **The player owns all three teams**: unlike
run 29's `throwaway-wq`, team 3 is never disbanded. `hcount.py` on a scratch copy: `build_handlers -> 378`.

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-qa` | `throwaway-q` | A Wed 09-12 10:00 | 27996 / 16580 | Add All, dispatch |
| `server-qb` | `throwaway-q` | B Sat 12-12 04:00 | 32036 / 26992 | the match roll |
| `server-qd` | `throwaway-q` | D Sun 13-12 12:00 | 40840 / 24652 | (a)-(d) |

**Outcome: all four rows PASS. Server `Traceback|ERROR` 0 in all 6 logs; logcat `LUA ERROR` 0 in all 18
captures (`GVGDataHelp.lua:1436` 0), `FATAL` 0; the unanswered ids are run 28's two (`150_2059`, `5_2039`).
Run 29 findings 1 and 3 are fixed.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 0 | Setup at A and B | **PASS** | A: 阵容 → `152_2023`, Add All → `152_2019` `create 1, create 2, create 3` (three teams of six, Teams Owned 3/3); own top point → Add Team → all three ticked → Dispatch → `152_2021` `teams [1, 2, 3] to road 1`. B: `crusade 07-12-2026 for player 1 matched: bot ranks 1803-1808, crystal level 14, 1190 ms`. Read-only query of the stored snapshot: every bot member's teams are **`(4, road 1), (5, road 2), (6, road 3)`**; own teams `(1, 1), (2, 1), (3, 1)`. | `qa-04-addall`, `qa-08-dispatched`, `logcat-qa-teams.txt`, `logcat-qa-dispatch.txt`, `bot-team-ids.txt` |
| a | Enemy 上路, 中路, 下路 with teams 1-3 owned | **PASS** | D (state 4): each point → `152_2005` → `152_2006` (3026 / 3027 / 3028 bytes); each panel draws its defenders ("Remaining: 6/6", Skeleton Archer, Lunar Priestess, Demonsnare Soul, Vampire Prince 1806 on page 1/2, powers 28052-28373). **`LUA ERROR` 0 in each capture**, none at `GVGDataHelp.lua:1436` (run 29: 72 on the mid point). Challenge greyed until the crystal falls. | `a-01-top`, `a-02-mid`, `a-03-bottom`, `logcat-a-top.txt`, `logcat-a-mid.txt`, `logcat-a-bottom.txt` |
| b | A point fight on 上路 and on 中路 | **PASS** | Crystal first (points need it dead): team 1 → `152_2031 player 1 team 1 hits target 0 road 0: 7350000 damage, score 1000, broken`. 上路 → Challenge → team 2 → `152_2029 ... views defender 1803 team 4 on road 1` → `152_2031 player 1 team 2 vs defender 1803 team 4 on road 1: power 126488 vs 28054, win`, Rewards 战功 22, Guild Points 914, `152_2040` + `152_2042`. 中路 → team 3 → `152_2031 ... team 3 vs defender 1803 team 5 on road 2: power 129913 vs 28375, win`. Both roads were unfightable in run 29. | `c-02-choose`, `c-04-result`, `b-01-top-panel`, `b-f1-result`, `b-02-mid-panel`, `b-f2-result`, `logcat-c-fight.txt`, `logcat-b-f1.txt`, `logcat-b-f2.txt` |
| c | Defender card prize and finisher | **PASS** | Every unbeaten card reads **"Win to Get: X22"** (= the 22 战功 the fight paid; run 29 read X0). After each win the beaten card reads **"Finisher: stefan"** and 已击败, Remaining 5/6 on both roads. | `a-01-top`, `b-f1-panel`, `b-f2-panel` |
| d | Server log, greps, DB | **PASS** | `grep -cE "Traceback\|ERROR"` = **0** in `server-q{a,b,d}.{err,out}.log`; no WARNING. `dbdiff.py db-before-qd db-after-qd-end`: `crusade_point` 0 → 126 (82 + 22 + 22), `battle.crystal {hp 0, score 1000}`, `kills` 0 → 2, `fight_reports` +3 (type 28), mail 101000 (crystal break, 300000 gold + item). `unans.py`: 27 ids sent; without an answer key **`150_2059`, `5_2039`**. | `dbdiff-qd.txt`, `unans-29b.txt`, the logs |

Findings (no repo code was changed):

1. Run 29 finding 1 is fixed by `75df38c`: a player owning teams 1-3 sees and fights the defenders of every
   road. Run 29 finding 3 is fixed by `972a588` for `152_2006`.
2. Still open (cosmetic): own teams read **Power 5000**. The client draws that from the login
   `ClientHero.ability` (the stock npc row's flat 1000 per hero, `server/modules/hero.py:252`), not from the
   crusade `team_info`; the real fix is `ClientHero.ability` and would change power displays game-wide (owner
   decision). The `152_2023` bot path (`crusadeteam.py:280`) still sends no prize or finisher; it is
   client-unreachable (run 29 A1 d).

Deviations: none from the brief's rows. `go.sh`'s Guild tap landed before the city was ready on three logins
(the 7-day and mail pop-ups at a new day), so `g2.sh` repeated the Guild → Guild Clash half.

Files (all in `C:/tmp/loa-run29b/`, never served from `data/`): `prep-wq.db`, `throwaway-q.db`,
`db-before-qd.db`, `db-after-qd-end.db`, `QA-DELETE-ME-*.txt` (2); `server-q{a,b,d}.{err,out}.log`,
`logcat-*.txt` (18), `startpid-*.txt`, `sha1-before.txt`, `sha1-after.txt`, `apk-dates.txt`, `export-sha.txt`,
`hcount.log`, `mkprep.log`, `bot-team-ids.txt`, `dbdiff-qd.txt`, `unans-29b.txt`. Frames:
`C:/tmp/loa-run29b/frames/` (16 kept, JPEG q85; not copied into `docs/screens/`).

### Run 30a (07-12-2026): the old island war stays unreachable (Plan B2 Wave 15 A1)

Server: **`972a588`** (`master` HEAD, 378 handlers), exported with `git archive 972a588` into
`C:/tmp/loa-run30a/srv/` (`settings.toml` copied from run 29's export; no reparse point under
`C:/tmp/loa-run30a`). `hcount.py` on a scratch copy: `build_handlers -> 378`, **service-148 keys: []**,
`148_2004` is `GuildwarConfirmedNotify`, `148_2006` `GuildwarQueryMatchRes` (`hcount.log`). The launcher
`srv/probe_30a.py` is run 8's `throwaway_server.py` **in the export only** (`QA-DELETE-ME-probe_30a.txt`) with
run 28a's guard (it exits unless argv[1] is an existing file inside `C:/tmp/loa-run30a/`). Its additions: an
INFO line `PROBE req S_C name` for every request frame, and the flag `door` in
`C:/tmp/loa-run30a/flags-live.txt` (read on each `5_2039`): the next `5_2039` reply queues one
`148_2004 {season_state 2, season_state_end_time now + 3600}` and clears the flag. After row (b) it also
took an optional argv[2] clock (run 29's `acc_29.py` patch, deviation 2). No repo code changed, no APK
rebuild (APK as run 29b). AVD `LOA_API30` (emulator pid 23604) left running, the app force-stopped at the
end. `data/player.db` SHA-1 as run 29b (start 13:44:50 = run 29's end value, end 15:41:30); `find .stock
data -name "*.db" -size 0` prints nothing; `.stock` 12296 files. Every adb, start and stop call ran under
`timeout`; every listener was killed by pid, nothing listens on 8112 at the end. Rows ran 14:02-15:40.

Copies: `prep-x.db` (`mkprep.py`: run 25a's `prep-g22.db` with `guilds.level = 30`; SHA-1 `19e887e5...`,
the same bytes as run 29's `prep-w`), served as `throwaway-x.db`; `throwaway-cr.db` = run 29b's
`db-after-qd-end.db` (crusade round in state 4 at D, level 300) for row (c)'s crusade replay. One
`QA-DELETE-ME-*.txt` each.

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-a` | `throwaway-x` | real, Mon 07-12 14:02 (season 07-12-2026 state 2) | 27868 / 24612 | (a), (b), (c) arena, (d) |
| `server-b` | `throwaway-x` | Thu 10-12 10:00 (boss window 09-12 22:00 - 10-12 22:00) | 35348 / 35192 | (b) boss, chest |
| `server-c` | `throwaway-cr` | Sun 13-12 12:40 (crusade state 4) | 46860 / 30784 | (c) crusade replay |
| `server-e` | `throwaway-x` | real, 15:23 | 43764 / 37584 | (e) the door |
| `server-e2` | `throwaway-x` | real, 15:35 | 38024 / 30352 | (e) relaunch |

**Outcome: rows (a)-(d) PASS. `grep -c "148_"` = 0 in `server-a`, `-b`, `-c` (`.err` and `.out`), no `no
handler for 148_` line; in those rows' logcat captures `148_` occurs only as the client's startup dump of the
six global listeners (`148_2002`, `2004`, `2006`, `2040`, `2042`, `2082`; `logcat-a-login`, `-bb`, `-cc`).
The default of Wave 15 holds: nothing is built, O-R-10 is settled "unreachable". Server `Traceback|ERROR` 0
in all 10 logs; logcat `LUA ERROR` 3 in 2 of 74 captures: 1 the known 15:00 city background swap (run 14
finding 3) and 2 from the door in row (e); `FATAL` 0. Unanswered ids: run 28's two (`150_2059`, `5_2039`).
Row (e) (informational, O-W15-1): the push opens `ConsortiaBattleScene`, see below.**

| Row | Result | What I saw | Evidence |
|---|---|---|---|
| (a) Guild scene, every building at level 30 | **PASS** (0 `148_*`) | Lobby → `5_2417` (member list); Guild Vault → `5_2651`; Notice Board → its text bubble, no request; Hall of Merit → the Title (nobility) window from cached data; Mercenary Camp → `5_2339`; Banquet Hall → `5_2435`; the shop → `5_2129`/`5_2130`; Training Grounds → `5_2411`; Guild Clash → `152_2001`/`2003`; a banquet table on the lot → `5_2435`; **Docks 18000 → `150_2001`, `150_2002(0)`, `150_2004(8)`, `150_2005`, `150_2006(378)`, `150_2029`, `150_2037`** (`sparda 07-12-2026 for player 1 rolled ... bot ranks 1785-1826`, `season 07-12-2026 state 2`). Never `148_2001`. | `a-01-guild-right`, `a-02-lobby` to `a-14-docks`, `logcat-a-*.txt` |
| (b) Inside the new war | **PASS** (0 `148_*`; boss round and Sparda replays not run, deviations 3-4) | Own campsite → `150_2011` → the guild Lobby; own Gold/Gear Isle → `150_2035`; a bot Gold Isle → `150_2035` (six bot mines); a mine → `150_2015`, `150_2016(396)`; Plunder → `150_2017` (`robs mine 1000760000 (guild 7 member 6), 3 left`); Challenge → `150_2019`; Start Battle → `150_2021 ... team 1: power 33724 vs 27458, win` → the `GUILD_SPARDA_MINE` fight (自动) → `150_2023 ... win, army 1, 5 fights left` → Victory → arrow → **`Sociaty_Wharf2`: `150_2001`, `2005`, `2029`, `2037`, `2015`, `2017`** (back in the robbing window); Give Up → `150_2025`. A bot base → its guild Lobby; a bot Potion Isle → `150_2035`; rocks, ships and debris send nothing. 战况 → `150_2053`/`150_2054(2685)`, guild tab `150_2055`/`2056(280)`. 我的岛屿 → `150_2029`; Defense Log → `150_2031` → `150_2032(0)`. Every `150_2038` lists one event, **entry 1000** (type 1, the chest; ids 2026120720, 2026121010); at B the diamond-bubble chest → **`150_2039` → `150_2040(34)`**, `opened chest 2026121010 (entry 1000, day 10-12-2026): [(9, 0, 156), (20, 1020, 1), (20, 20050, 1)]`. At B `150_2001` pushes **`150_2042(6)`**, the boss island reads "Settles In 11:56:32"; tap → **`150_2045`** → `refused 334108: no merit on the day before 09-12-2026` (run 28 row 11). | `b-01-campsite` to `b-12-map`, `b-24-situation` to `b-27-defencelog`, `bb-01-map`, `bb-05-boss`, `bb-10-chest`, `logcat-b-*.txt`, `logcat-bb-*.txt` |
| (c) Other fight returns and replays | **PASS** (0 `148_*`) | Arena → `7_3001`; Rose Knight 1714 → `5_2013` → `7_3011 ... win, rank 1805 -> 1714, report 12` → pause → skip → Victory → arrow → the arena window; 战报 → `7_3013` → the view button → **`211_2251` → `211_2252(3589)`** → skip → arrow → the arena window (the green button is Share to World/Guild Chat, not used). Crusade on `throwaway-cr` (D+40 min): 上路 → Challenge (the first tap opened nothing, the second did) → team 1 → `152_2031 player 1 team 1 vs defender 1804 team 4 on road 1: power 128435 vs 28375, win` → OK → Battle Report → **`211_2251` → `211_2252(3613)`** → skip → arrow → `152_2001`/`2003`/`2005`, the crusade map. | `c-01-arena` to `c-11-returned`, `cc-03-choose` to `cc-09-back`, `logcat-c-*.txt`, `logcat-cc-*.txt` |
| (d) Rankings and Strength | **PASS** (0 `148_*`) | City Ranking → `5_2465` (联盟等级), 竞技场战力 → `7_3025`, 个人总战力 → `5_2465` + `5_2013`, 公会总战力 and 神之遗迹 → `5_2465`. `UI_Strength` is `StrengthUI`, the **Buy Stamina** window (`SystemEventManager.lua:210`; opened only by the `5_2146` listener, `FunctionType.lua:549-557`): stamina "+" → `5_2145`/`5_2146(12)` → "Daily use limit reached (0/0)" → Cancel. The Growth button is a client-only menu (no request); Assistant → `5_2769`. One `LUA ERROR` in `logcat-d-04-strength.txt`: `MainScene.lua:1040 setDisplayFrame` in `changeBgHdr`, the city's 15:00 background swap (run 14 finding 3, not this row). | `d-01-ranking` to `d-06-strengthui`, `logcat-d-*.txt` |
| (e) The door (informational) | **observed** | City, flag `door` → `15:27:18 PROBE door: 5_2039 player 1 queued 148_2004 GuildwarConfirmedNotify {season_state 2, ...}` → the client sends **`148_2005`** (`no handler for 148_2005 GuildwarQueryMatchReq, answering a zero stub`) → `148_2006(0)` → **`ConsortiaBattleScene` opens**: empty sea, header "Control 0%" and merit "0/1500", buttons 我的岛屿, Rules, 战况, 布阵, +. Two `LUA ERROR`s: **`ConsortiaBattleScene.lua:769` `attempt to compare number with nil` in `updateBattleProgress`** (from `onEnter` `:618`) and **`:879` the same in `checkContinueFight`** (from `onShow` `:825` ← `:613`). Then **`148_2033`** (`GuildwarQueryOwnedMinesReq`, zero stub, `148_2034(4)`). The expected `148_2053`/`148_2087` (`:827-831`) and `148_2031` (`:1032`) did not go out; 10 s idle: nothing more. Out: the back arrow → the guild scene (`5_2409`), `LUA ERROR` 0. Relaunch → `login ok` → the city, 0 `148_` lines. `dbdiff-e.txt`: only login day keys and an arena mail (the copy's days moved back from Thursday to Monday), no other table. | `e-01-1s`, `e-02-7s`, `e-04-back`, `e-05-guild`, `e-07-relaunch`, `logcat-e-02.txt`, `server-e.err.log`, `dbdiff-e.txt` |

Findings (no repo code was changed):

1. The static verdict holds on the emulator: in rows (a)-(d) no `148_*` request leaves the client (O-R-10:
   unreachable). Nothing is built; the 34 `sendMsg` ids stay unanswered as "unreachable (O-R-10)".
2. The door works as the plan's Triage predicted (O-W15-1 input): an unprompted `148_2004 {season_state 2}`
   makes the client send `148_2005` and a zero `148_2006` opens `ConsortiaBattleScene`, which raises twice on
   the empty answer (`:769`, `:879`), sends `148_2033` and nothing else, and lets the player out through the
   back arrow. Building it would mean a full `148_2006` (islands, guilds, buffs, mines) and the rest of the
   family (the contingency map).
3. A Sparda fight leaves no replay entry for the player in the reachable UI: the robbing result has no report
   button and the defence log (`150_2032`) lists only defences, which bots never make.
4. Client behaviour: the war map keeps scrolling after a fast swipe (a tap on the sea stops it); the Notice
   Board and Hall of Merit send nothing; the first crusade 挑战 after a fresh login opened nothing, the second
   did (as run 29 finding 6, here without a replay before it).

Deviations: (1) Real clock on a Monday (the plan says any weekday except Monday): 14:02 is after the 09:00 end
of the client's Monday Docks block, season 07-12-2026 state 2, and the Docks opened. (2) Two rows needed
another time: `probe_30a.py` got an optional argv[2] clock (run 29's offset patch) for `server-b` (Thu 10-12
10:00, the boss window, where the chest was also found) and `server-c` (Sun 13-12 12:40, crusade state 4).
(3) No boss round: the copy has no merit on the day before, so `150_2045` refuses 334108 (run 28 row 11
behaviour) and the `GUILD_SPARDA_BOSS` return was not exercised. (4) No replay of a Sparda fight (finding 3).
(5) The crusade replay ran on `throwaway-cr` (run 29b's end copy), because `throwaway-x` has no round in
state 4. (6) "变强" is read as `UI_Strength`, the Buy Stamina window (row d). (7) The robbing window has no
back arrow, so the session was given up (`150_2025`, one attempt not refunded). (8) Accidental taps: a back
tap in the city landed on the avatar (the player panel, closed); an extra back left the war to the guild
scene (re-entered through Docks); the first chest taps hit an island (`150_2035`) while the map scrolled.

Files (all in `C:/tmp/loa-run30a/`, never served from `data/`): `prep-x.db`, `throwaway-x.db`,
`throwaway-cr.db`, `db-after-{a,b,e-06-relaunch,e-07d}.db`, `db-before-e.db`, `QA-DELETE-ME-*.txt` (4);
`server-{a,b,c,e,e2}.{err,out}.log`, `logcat-*.txt` (74), `startpid-*.txt`, `sha1-before.txt`,
`sha1-after.txt`, `apk-dates.txt`, `export-sha.txt`, `hcount.log`, `mkprep.log`, `dbdiff-e.txt`,
`unans-30a.txt`, `flags-live.txt` (empty at the end). Helpers as run 29b plus `srv/probe_30a.py`. Frames:
`C:/tmp/loa-run30a/frames/` (83 kept, JPEG q85; not copied into `docs/screens/`).

### Run 31a (07-12-2026): the client sweep probe (Plan B2 Wave 16 A1)

Server: **`2c9d6fd`** (`master` HEAD: `b3d9790`'s code plus docs; 378 handlers), exported with
`git archive 2c9d6fd` into `C:/tmp/loa-run31a/srv/` (`settings.toml` copied from run 30a's export; no reparse
point under `C:/tmp/loa-run31a`). `hcount.py` on a scratch copy: `build_handlers -> 378`. Launcher
`srv/acc_31a.py` (run 29b's `acc_29b.py`, guard moved to `C:/tmp/loa-run31a/`, with run 30a's optional
argv[2] clock: real clock without it; `QA-DELETE-ME-acc_31a.txt`). Stock handlers of the export, no probe
hook, no repo code changed. **No APK build**: `bg.stefan.loa` 1.0.0.5, `firstInstallTime = lastUpdateTime =
2026-12-03 11:00:13` (run 23's build, `apk-dates.txt`). AVD `LOA_API30` (emulator pid 23604) was running and
is left running, the app force-stopped between servers and at the end. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `07-12-2026 15:53:51` (= run 30a's end value) and the same at
`07-12-2026 16:20:45`; `find .stock data -name "*.db" -size 0` prints nothing; `.stock` 12296 files. Every
adb, start and stop call ran under `timeout`; every listener was killed by pid (`stop.sh`), nothing listens
on 8112 at the end. The emulator rows ran 15:55-16:20 (device clock = real clock, EET).

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the export's
`db.connect`; `mkprep.log`): `prep-w.db` (level 72, VIP 0, 50,389 diamonds, guild 1 `QADELETE` level 30,
`toparena_money` 460, no hero 204000; `19e887e5...`, the same bytes as run 29's `prep-w`). Derived:
`throwaway-a` = `prep-w`; `throwaway-b` = `prep-w` with the celestial merchant in town (`mkmerchant7.py`, run
22a's `mkmerchant.py` for store 7: `legends_appear` now − 60, `legends_stay` 3600, `legends_item` 104000, a
store-7 `stores` row from `shop.generate_slots`); `throwaway-c` = `prep-w`; `throwaway-c2` = `throwaway-c`
after its first login with `memory_chapters` 7010400 and 7010500 Easy cleared (run 16's method; Vampires
needs Glare cleared, deviation 1); `throwaway-f` = `throwaway-c2` at the end of rows (c)-(e) (Sparda rolled
for 07-12-2026) with `sparda.robs_used` 0 → 4, the `rob0` state at VIP 0 (deviation 2). One
`QA-DELETE-ME-*.txt` each (7 with the launcher's).

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-a` | `throwaway-a` | Tue 08-12 14:57 | 21320 / 33908 | (a) |
| `server-b` | `throwaway-b` | real, Mon 07-12 16:00 | 7652 / 36100 | (b) |
| `server-c` | `throwaway-c` | real | 3464 / 38416 | (c) first look (Vampires locked) |
| `server-c2` | `throwaway-c2` | real | 38308 / 14564 | (c), (d), (e), the Sparda roll for (f) |
| `server-f` | `throwaway-f` | real | 41360 / 46712 | (f) |

**Outcome: (a), (b), (d) and (f) reproduce; (c) and (e) do not. Patches 37, 38, 39 and 41 are built as the
plan writes them, patch 35's font drops to 17 (measured), patch 42 is not built, and item 11 (ancient-arena
coin header) is closed stale (B3 is not extended). Server `Traceback|ERROR` 0 in all 10 logs, no WARNING, no
"no handler"; logcat `LUA ERROR` 2 in 2 of 16 captures, exactly the two the probe aimed at (`MainScene:1040`,
`GameSceneOtherPanel:471`), `FATAL` 0; 34 ids sent, unanswered `150_2059`, `5_2039` (run 29b's two).**

| Row | Result | What I saw | Evidence |
|---|---|---|---|
| (a) 15:00 switch | **REPRODUCED; follows the server clock** | Login at server 14:58:25 (device 15:57); the city header reads **14:59**, day backdrop. At device 15:59:17 = server 15:00:16 the city turns to its 15:00 backdrop (header **15:00**) and logcat shows **`MainScene.lua:1040: error in function 'setDisplayFrame'. argument #2 is 'string'; 'CCSpriteFrame' expected`**, traceback `changeBgHdr` ← `:820` listener ← `MainSceneData.lua:64` `checkTimeHdr` ← `:40` the 60 s scheduler. The device hour stayed in the 15-19 band from login to the error, so a device-clock switch could not have happened: the switch follows `ServerTimeManager` (login timestamp + offset, `ServerTimeManager.lua:59-94`). ACC-W16 row 2 can run on a shifted clock. | `a-03-city`, `a-04-after-1500`, `logcat-a-switch.txt`, `server-a.err.log` |
| (b) Merchant bubble race | **REPRODUCED, deterministic** | Login: `merchant of store 7 still in town for player 1: 5_2020 re-sent`. Tap her (the white-haired figure on the stairs) → Divine Shop (Time Left 00:56:45) → Dismiss Herald → "Send the Herald away?" → OK at 132.38 s → `5_2589`, `5_2590(0)`, `5_2022(2)`, `celestial merchant sent away`, `merchant of store 7 left player 1 (appeared 1796651963, stay 214)`; the merchant says "I'm off, bye~" and walks out. At **142.72 s (+10.3 s)**: **`GameSceneOtherPanel.lua:471: attempt to index field 'chatTxt1' (a nil value)`** from the scheduler. Why it is deterministic (read from the client): `LegendsUI:alertOkBtnSend` (`LegendsUI.lua:156-162`) dispatches `legends_update_event` right after `sendMsg("5_2589")`, before the `5_2022` arrives, so `updateLegends` (`GameSceneOtherPanel.lua:266-279`, ShouldGo still false) calls `showLegendsChat` and starts a fresh 10 s `legendsChatHandle`; the `5_2022` then sets ShouldGo and `legendsLeaveChatShow` (`:364-376`) removes and nils the labels without cancelling that timer. No tap inside 10 s is needed: every dismiss raises it. | `b-03-city` to `b-08-after-ok-14s`, `logcat-b-dismiss.txt`, `server-b.err.log` |
| (c) Chronicles without 204000 | **NOT REPRODUCED: the message floats** | `throwaway-c`: Vampires reads "Unlocks after clearing Glare on Easy" (deviation 1). `throwaway-c2`: book 1 ★x5, Vampires Easy, Challenges 5/5, Challenge enabled. Tap → **`dump(self.curChapterInfo)` (`RecallLevelListUI.lua:762`)** with `"entry" = "7010600"`, `"hero_req" = "204000"`, then `-----没有查找到英雄信息--------- 204000` (`RoleData:getHeroByEntry`, called from `:763`), `LUA ERROR` 0, **no request** (only the heartbeat `3_2009` in the 5 s window). The frame ~1 s after the tap shows the float **"Requires "Last of the Vampires" to challenge this Stag"** (x12024 with the hero's name, white, centre of the screen; the last letter is cut, cause not traced); the frame ~3 s after is clean. `floatMsg` (`AlertManager.lua:44-76`) holds the text 2 s, then moves it up for 0.4 s and removes it, so a frame taken later than ~2.4 s after the tap shows nothing; run 16 (finding 4) saw no message, most likely for that reason. Path: `fightBtn` callback (`:723-725`) → `onEnterFight` (`:750`) → `:762` dump → `:763-766` float and return. | `c-07-scrolled`, `c-08-scrolled`, `c-09-vampires`, `c-10-tap-1s`, `c-11-tap-3s`, `logcat-c-challenge.txt` |
| (d) Widths | **Hint wider than its field; rent lines overlap** | Measured on the 2280×1080 frames (`measure.py`, pixel scans). Add Friend: the field's border runs x **823-1326** (503 px); the yellow hint h05009 "Enter the nickname of the friend to add" at font 24 runs x **835-1504 (669 px)**, 178 px past the border. With the same 12 px inset on both sides the hint has 479 px: font 24 × 479 / 669 = **17.2 → 17** (≈ 474 px, ends at ≈ 1309); the default 18 (≈ 502 px) would end at ≈ 1337, 11 px past the border. Hire selector (Divine Ruins → Floor 2 Guard 14643 → 佣兵 + → `5_2347`, `5_2348(346)`): six bot rents, three cards per row; card 1's outer edge x **557-848 (291 px)** for the 224-unit `sociatyRentLine_box_bg.png` (1.30 px per unit), card centres 699 / 1066.5 / 1434 (pitch **367.5 px ≈ 283 units**). The 24-point "From <name> <rank>" lines (`SociatyRentLineRenderBox.lua:54`, centred at x 110 of the card) measure **386 px (≈ 297 units)** for "From Mermaid 1802" (x 1241-1627) and **≈ 593 px (≈ 456 units)** for "From Skeleton Archer 18xx" (left end ≈ 770, centred 1066.5); neighbouring lines overlap by ≈ 226 px (cards 1-2) and ≈ 122 px (cards 2-3) ("Lunar PriestFrom 18Skeleton ArcherFrom Mermaid 1802"), and card 1's "From " is clipped at the list's left edge (x 556). The name (`:51`) and Power (`:57`) lines fit their cards. | `d-02-addfriend`, `d-07-hire`, `logcat-d-friends.txt`, `logcat-d-hire.txt` |
| (e) Ancient-arena coin header | **NOT REPRODUCED: updates at once** | Arena → Ancient Arena (rank 1900) → 商店 → `5_2129`/`5_2130(135)`: header **460**. Back → Challenge 1805 → three line-ups → Challenge → `16:14:58 7_3035 player 1 vs rank 1805: [1, 1, 1], rank 1900 -> 1805, coins 380`, Best Rank panel Rewards 380, and in the same capture **`5_2008(20)` `toparena_money->changed ... > 840`**. OK → back → 商店 (first open after the fight) → header **840** (460 + 380); the Arcane Orb Scroll's 750 price turns white. `dbdiff`: `toparena_money` 460 → 840. | `e-03-shop-before`, `e-06-fight`, `e-08-arena`, `e-09-shop-after`, `logcat-e-fight.txt`, `logcat-e-shop2.txt`, `dbdiff-c2.txt` |
| (f) Robbing buy alert | **REPRODUCED** | `throwaway-f` (0/4): Gold Isle → a Last of the Vampires mine → `150_2015`/`150_2016(394)`, "Challenges Left: 0/4" → Plunder → "Not enough Plunder attempts. Spend **200** Diamonds to buy 1 Plunder attempt(s)? Purchases Today: **0/3**" → OK → `150_2027`, **`150_2028(3)` `"buy_rob_cost" = 400`**, `150_2027 player 1 buys robbing attempt 1 of 3 for 200 diamonds`, `150_2017` re-sent (`robs mine 1000710001 ..., 0 left`), session window → Give Up → OK → `150_2025` → "Challenges Left: 0/4" → Plunder → **"Spend 200 Diamonds … Purchases Today: 1/3"** (the next buy costs 400) → Cancel, nothing sent. `dbdiff`: `diamond` 50389 → 50189, `robs_used` 4 → 5, `robs_bought` 0 → 1. | `f-05-mine`, `f-06-alert1`, `f-07-bought`, `f-09-after-giveup`, `f-10-alert2`, `logcat-f-buy1.txt`, `dbdiff-f.txt` |

Outcome rules for Phase B (plan A1):

1. **(a) and (b) reproduce → patches 37 and 38 as written.** ACC-W16 row 2 may use the launcher's clock
   (the switch follows the server clock); the (b) race needs no timing, any dismiss raises it.
2. **(c): `dump` shows and the x12024 float shows → patch 42 is not built.** Neither of the rule's two
   branches applies (no swallowed float, no early return): `onEnterFight` runs to its `floatMsg`
   (`RecallLevelListUI.lua:765`) and the text is drawn for about 2.4 s. TODO 270 is closed as not reproduced
   (run 16 most likely missed the float); the cut last letter is cosmetic and not a reason for a patch.
3. **(d): hint wider than its field → patch 35 at font 17** (measured, not the default 18). **Rent line
   overlap → patch 41** with the measured card: 224 units wide (291 px), pitch ≈ 283 units; a 24-point line
   runs ≈ 297-456 units for the names seen and up to ≈ 586 units for a 27-character bot name (`"From "` + 27
   = 32 characters at ≈ 23.8 px each), so a single 24-point line cannot fit and the fitter's `MIN_SIZE` 12
   cannot shrink a 456-unit line into 224 units on one line (needs ≈ 11.8): the patch has to give the label a
   width so it wraps (two lines) or both wrap and shrink.
4. **(e): header updates at once → item 11 closed stale.** B3 stays as planned (no B6, `toparena.py`
   untouched).
5. **(f): alert reads 200 after a buy → patch 39 as written** (`150_2028.buy_rob_cost` = 400 arrives; the
   listener does not store it).

Findings (no repo code was changed):

1. The 15:00 error comes from every backdrop change in the non-festival branch (`MainScene.lua:1040-1041`),
   which `MainSceneData:checkTimeHdr` (`MainSceneData.lua:45-67`) raises at 05:00, 09:00, 15:00 and 19:00
   when the band changes while the city is open, not only at 15:00.
2. The Ancient Arena shop's Select list draws a **"Peak Shop"** tab at the top on its first open (`e-03`;
   not tapped, nothing sent for it). Triage row 34 (TODO 621) says the client has no Peak Shop tab; C3
   should re-read that row before closing it.
3. The Best Rank panel says "Rewards will be sent by mail" while the 380 coins arrive at once (stock text).

Deviations: (1) Row (c) needed a second copy: on `prep-w` Vampires reads "Unlocks after clearing Glare on
Easy" (chapters 4-5 not cleared), so `throwaway-c2` added the 7010400 and 7010500 Easy rows (run 16's
method) and `server-c` was restarted as `server-c2`. (2) Row (f)'s `rob0` state is a DB value
(`robs_used` 4 on the rolled row), not run 27a's probe flag (no probe hook in this run). (3) Rows (c), (d),
(e) and the Sparda roll ran in one session on `throwaway-c2`. (4) A "Pixel Launcher isn't responding" dialog
on the login screen of row (a) was answered "Wait" (one tap) before Start Game. (5) Row (d) widths come
from frame pixels (`measure.py`), because patch 12's fitter logs nothing.

Files (all in `C:/tmp/loa-run31a/`, never served from `data/`): `prep-w.db`,
`throwaway-{a,b,c,c2,f}.db`, `db-before-{c,c2,f}.db`, `db-after-{b,c2,f}.db`, `QA-DELETE-ME-*.txt` (7);
`server-{a,b,c,c2,f}.{err,out}.log`, `logcat-*.txt` (16), `startpid-*.txt`, `sha1-before.txt`,
`sha1-after.txt`, `apk-dates.txt`, `export-sha.txt`, `hcount.log`, `mkprep.log`, `mkmerchant7.log`,
`dbdiff-c2.txt`, `dbdiff-f.txt`, `unans-31a.txt`. Helpers as run 29b (`h.sh`, `c.sh`, `save.sh`, `snap.py`,
`start.sh`, `stop.sh`, `dbdiff.py`, `unans.py`, `pair.py`, `hcount.py`, `mkprep.py`) plus `mkmerchant7.py`,
`measure.py` and `srv/acc_31a.py`. Frames: `C:/tmp/loa-run31a/frames/` (24 kept, JPEG q85; not copied into
`docs/screens/`).

### Run 31 (08-12-2026): Wave 16 client sweep, island-war nits and chores (ACC-W16)

Server: **`3ee1654`** (`plan-b2-wave16` HEAD after C1: Wave 16 B1 `70b75bb`, B3 `5a15563`, B4 `9702bd3`, B5
merged; 378 handlers), exported with `git archive 3ee1654` into `C:/tmp/loa-run31/srv/` (`settings.toml`
copied from run 31a's export; no reparse point under `C:/tmp/loa-run31`). The branch moved on to `446de0d`
during the run (C2's inventory document and a `tools/coverage.py` fix); neither touches `server/` or
`client/`. Launcher `srv/acc_31.py` (run 31a's `acc_31a.py`, guard moved to `C:/tmp/loa-run31/`, optional
argv[2] clock; `QA-DELETE-ME-acc_31.txt`). No repo code changed. **APK of C1**: `bg.stefan.loa` 1.0.0.5,
`firstInstallTime 2026-12-03 11:00:13`, **`lastUpdateTime 2026-12-07 17:43:53`** (`apk-dates.txt`);
`build_assets` patched **51** = `len(PATCHES)`. AVD `LOA_API30` (emulator pid 23604) was running and is left
running, the app force-stopped between servers and at the end. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `07-12-2026 17:45:09` (= run 31a's end value) and the same at
`08-12-2026 09:00:04`; `data/player.db.pre-w16-acc` copied first (same SHA-1); `find .stock data -name "*.db"
-size 0` prints nothing; `.stock` 12296 files. Every adb, start and stop call ran under `timeout`; every
listener was killed by pid (`stop.sh`), nothing listens on 8112 at the end. The emulator rows ran 08:22-08:58
host time on 08-12-2026 (device clock = real clock, EET).

Copies (`mkprep.py`, from run 25a's `prep-g22.db`, SHA-1 `a9cac569...`, unchanged; migrated by the export's
`db.connect`; `mkprep.log`): `prep-w.db` (level 72, VIP 0, guild level 30; `19e887e5...`, the same bytes as
runs 29 and 31a), `prep-q.db` (every hero level 300, `7378fa3e...`), `prep-qm.db` (`prep-q` + a `tournament`
row of season 2026-12-07, `decided` 1, `master_rank` 150, `coins_at` Sat 12-12 10:00; run 24's method,
`ce2e7e31...`), `prep-qm75.db` (`prep-qm` at player level 75, deviation 3; `b7273cba...`), `prep-f.db`
(`prep-w` after `sparda.load` at Tue 08-12 09:00, `robs_used` 4 = the `rob0` state at VIP 0, `16769924...`),
`prep-qr.db` (`prep-q` after the same `sparda.load`, `0480b712...`). Served: `throwaway-a` (`prep-w`),
`throwaway-b` (`prep-w` + the celestial merchant, `mkmerchant7.py`, `mkmerchant7.log`), `throwaway-f`,
`throwaway-qr`, `throwaway-qm`, `throwaway-qm75`. One `QA-DELETE-ME-*.txt` each (13 with the launcher's).

| Log | Copy | Clock | Launcher / listener | Rows |
|---|---|---|---|---|
| `server-a` | `throwaway-a` | Tue 08-12 14:58 | 37628 / 9308 | 2, 7, 8, 12, 10 |
| `server-a2` | `throwaway-a` (restart) | Tue 08-12 15:15 | 45308 / 30656 | 14 (restart) |
| `server-a3` | `throwaway-a` | Thu 10-12 10:00 (boss window) | 43764 / 43736 | 6 |
| `server-b` | `throwaway-b` | real, Tue 08-12 08:38 | 46840 / 15304 | 3 |
| `server-f` | `throwaway-f` | Tue 08-12 10:00 | 40272 / 4020 | 4 |
| `server-qr` | `throwaway-qr` | Tue 08-12 10:10 | 21176 / 37120 | 5, 11 |
| `server-m` | `throwaway-qm` | Sat 12-12 11:00 | 46032 / 44440 | (13: card locked at level 72, deviation 3) |
| `server-m75` | `throwaway-qm75` | Sat 12-12 11:00 | 42012 / 23324 | 13 |

**Outcome: all 14 rows PASS (row 9 not built, skipped). Patches 35 and 37-41 work in the client, B1's three
nits and B3's chore hold, the banquet keeps its rolled contents, the ancient-arena coin header updates at
once and a level-300 copy wins a master fight. Server `Traceback|ERROR` 0 in all 16 logs, no WARNING, no
"undecodable" or "no handler"; logcat `LUA ERROR` 0 and `FATAL` 0 in all 30 captures (`MainScene.lua:1040`
0, `GameSceneOtherPanel.lua:471` 0); 41 ids sent, unanswered `150_2059`, `5_2039` (run 31a's two).** Two
side effects of the fixes, both cosmetic and both client-drawn (findings 1-2).

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 378 handlers | **PASS** | Export `3ee1654b2ae210e5a39f438446189c63e42c032a`. `hcount.py` (scratch copy of `prep-w`, removed after the process exited): `build_handlers -> 378`, `assert len(build_handlers(registry, settings)) == 378 holds`. APK `lastUpdateTime 2026-12-07 17:43:53` (C1); `len(PATCHES)` 51 = C1's `patched` count. | `hcount.log`, `apk-dates.txt`, `export-sha.txt` |
| 2 | (37) City across 15:00 on the server clock | **PASS** | Login at server 14:58:55 (device 08:22): header **14:59**, day backdrop. At server 15:00 the city turns to the evening backdrop (header **15:01**); logcat: `getImgTexture` `res/assets/ui/mainScene_bg_R_3.png`, then `mainScene_bg_L_3.png`, then `mainScene_bbg_3.jpg`, **`LUA ERROR` 0, no `MainScene.lua:1040`**. Sides: the left strip (x 20-100) reads mean RGB (23.6, 25.1, 36.1) at 14:59 = stock `mainScene_bg_L_2` (20.5, 20.9, 34.1) and (25.8, 33.8, 39.8) after the switch = `mainScene_bg_L_3` (22.3, 29.8, 37.3), the same as a fresh login at 15:02 that creates the sprites with the stock pairing; the brown `bg_R_*` (31-34, 20-28, 12) is not on the left. The right sprite lies in the black band past x 2150 on this AVD (0, 0, 0 in all three frames). | `a-1-city`, `a-2-after-1500`, `a-relog-2-city`, `sides-colour.txt`, `logcat-a-switch.txt`, `logcat-a-relog.txt` |
| 3 | (38) Merchant sent away | **PASS** | `throwaway-b`: login `merchant of store 7 still in town ... 5_2020 re-sent`; tap her → Divine Shop (Time Left 00:57:27) → Dismiss Herald → OK → `5_2589`, `5_2590(0)`, `5_2022(2)`, `celestial merchant sent away`, `merchant of store 7 left player 1 (appeared 1796711864, stay 177)`; "I'm off, bye~" and she walks out. Frames at +2, +8 and **+15 s** (run 31a raised at +10.3 s): **`LUA ERROR` 0, no `GameSceneOtherPanel.lua:471`**. | `m-3-shop`, `m-4-dismiss`, `m-5-after-ok-2s`, `m-7-after-ok-15s`, `logcat-m-dismiss.txt` |
| 4 | (39, B1) Buy alert at VIP 0, 0 attempts | **PASS** (finding 1) | `throwaway-f` Docks: header 0/4, `150_2006` `"buy_rob_cost" = 200`. Last of the Vampires' mine 1000740003 → "Challenges Left: 0/4" → Plunder → **"Spend 200 … 0/3"** → OK → `150_2027`, `150_2028(3)` `"buy_rob_cost" = 400`, `buys robbing attempt 1 of 3 for 200 diamonds`, `150_2017` re-sent → Give Up → Plunder → **"Spend 400 … 1/3"** (run 31a: 200) → OK → `attempt 2 of 3 for 400`, `150_2028` 400 → Give Up → **"Spend 400 … 2/3"** → OK → `attempt 3 of 3 for 400`, `150_2028` **`"buy_rob_cost" = 0`** → Give Up → Plunder → "Spend **0** Diamonds … 3/3" (finding 1) → OK → `150_2027`, `150_2028(2)`, **`refused 334101: 3 of 3 bought`**, float "Daily limit for buying Plunder attempts reached". Out and back into the Docks: `150_2005` → **`150_2006` `"buy_rob_cost" = 0`**, `buy_rob_times` 3, `total_buy` 3 (B1). `dbdiff`: `diamond` 50389 → 49389 (200 + 400 + 400), `robs_used` 4 → 7, `robs_bought` 0 → 3. | `f-2-docks`, `f-5-alert1`, `f-8-alert2`, `f-10-alert3`, `f-12-buy4-1s`, `f-14-buy4-ok-1s`, `logcat-f-docks.txt`, `logcat-f-buy{1,2,3,4-ok}.txt`, `logcat-f-docks2.txt`, `dbdiff-f.txt` |
| 5 | (B1) A robbed bot mine's window | **PASS** (deviation 1) | `throwaway-qr` (level 300): mine 1000740003 (x38340 / x44) → Plunder (`3 left`) → three Auto Battle wins (`team 1/2/3: win`) → **`robbed mine 1000740003: [(1, 0, 38340), (60, 0, 44)], merit 44 paid`**, Rewards Gold 38340, merit 44 → OK → the mine carries the shield icon. Tap → `150_2015`, `150_2016(392)`: **`"mine_rob" = 0`, `"exploit" = 0`**, the window reads **x0 / x0** (was x38340 / x44). Plunder: the client floats **"This player's lootable resources have reached the limi…"** (w03019) and sends nothing (`IslandsChallengeUI.lua:296-298` refuses `mine_rob <= 0` itself). `fc31.py` (fake_client, app stopped): **`150_2017 {mine 1000740003} -> SpardaMineChallengeRes status 334114`**, `refused 334114: mine 1000740003 robbed this season`. `dbdiff`: `gold` +38340, `nobility_exp` 0 → 44, `robbed` `[1000740003]`, `robs_used` 1. | `r5-03-mine`, `r5-15-result3`, `r5-17-map`, `r5-18-robbed-window`, `r5-19-334114-1s`, `logcat-r5-robbed-window.txt`, `fc31-r5.log`, `dbdiff-r5.txt` |
| 6 | (40) 334108 | **PASS** | `throwaway-a` at Thu 10-12 10:00: Docks → `150_2042(6)`, the boss island "Settles In: 11:58:10" → tap → `150_2045`, `150_2046(2)`, **`refused 334108: no merit on the day before 09-12-2026`**; float on **two lines**: "Your guild did not join Island Conquest yesterday." / "You cannot join today's Demon Lord Invasion." (run 28 row 11: a literal `\n`). | `r6-4-scan1`, `r6-5-tap-1s`, `r6-7-tap-4s`, `logcat-r6-tap.txt` |
| 7 | (35) Add Friend | **PASS** | Friends → Add Friend → `5_2611`, `5_2612(0)`: the hint "Enter the nickname of the friend to add" (font 17) runs x **835-1306**, inside the field's border x **827-1322** (run 31a at 24: 835-1504 in 823-1326). | `d-02-addfriend`, `measure-d02.txt`, `logcat-d-friends.txt` |
| 8 | (41) Hire selector with bot rents | **PASS** | Trial → Divine Ruins → Floor 2 Guard 14643 → 佣兵 + → `5_2347`, `5_2348(346)`: six bot rents. Each "From …" line wraps to two lines inside its card: "From Lunar / Priestess 1804" x **594-805** (card 557-848), "From Skeleton / Archer 1803" x **960-1175** (925-1215), "From Mermaid / 1802" x **1325-1542** (1292-1582); scrolled: "From Nightfall / Blade 1801", "From Demonsnare / Soul 1800" (shrunk), "From Lord of / Death 1799", no overlap (run 31a: one line of ≈ 593 px, 226 px into the next card). | `h-06-hire`, `h-07-hire-scrolled`, `measure-h06.txt`, `logcat-d-hire.txt` |
| 9 | (42) Chronicles hero message | **not built, skipped** | Run 31a row (c): the x12024 float shows; patch 42 was not built. | run 31a |
| 10 | (B2, O-W16-3) Common banquet | **PASS** | Guild → Banquet Hall → `5_2435` → Common Banquet Host (970) → "Start the banquet?" → OK → `5_2437`, `5_2438(0)`, `5_2445`; `opened a mode-1 banquet at grill 2 for 970 diamonds; treasure [(20, 204000, 1), (1, 0, 120000), (20, 1120, 40), (60, 0, 100)]`; float **"Banquet Chest sent to your Bag."** (c00298). `dbdiff`: `gold` +120000, `diamond` −970, item 1120 76 → 116 (+40), item 204000 +1, **`nobility_exp` 0 → 100**, `picnics` +1. | `b-01-banquet`, `b-02-confirm`, `b-03-hosted-1s`, `dbdiff-r10.txt`, `logcat-r10-host.txt` |
| 11 | (B3) `fake_client` login burst | **PASS** | `py -3.14 tools/fake_client.py --port 8112` (the export's, app stopped, `server-qr`): `player 'stefan' level 72`, eleven `answered` lines (`194_2002` … `3_2010`), exit 0; server `Traceback\|ERROR` 0. No client change. | `fc-burst.log`, `server-qr.err.log` |
| 12 | Ancient-arena coin header (TODO 308) | **PASS** | Arena → Ancient Arena → 商店 → `5_2129`/`5_2130(135)`: header **460**. Back → Challenge 1805 → Challenge → `15:08:03 ... 7_3035 player 1 vs rank 1805: [1, 1, 1], rank 1900 -> 1805, coins 380`, `5_2008(20)` `toparena_money->changed ... > 840`; Best Rank panel Rewards 380 → OK → back → 商店 (first open after the fight) → header **840**. | `e-03-shop-before`, `e-06-fight2`, `e-08-shop-after`, `logcat-e-fight.txt` |
| 13 | A master win on a level-300 copy (TODO 557) | **PASS** | `throwaway-qm75` at Sat 12-12 11:00: Arena → Cross-Server Showdown ("Current Masters Stage") → `151_2001`, `151_2029`, `151_2030(271)`; Princess Lia's 72 hour coins; **"My Rank: 150 th"**, offer 142, 135, 120, 105. Netherlord 142 (171,954) → Challenge → stand-to → Challenge → `151_2015`, `151_2016(1124)`, **`11:02:10 INFO loa.tourpoint player 1 fought master rank 142: result 1, rank 150 -> 142`**, 我方胜利!; back: **"My Rank: 142 th"**, "Climb 42 more ranks", 9/10, the new offer 134, 127, 113, 99. Relaunch → the ladder still reads 142. `dbdiff`: `master_rank` 150 → 142, `master_offer` '134,127,113,99', `fight_used` 1, `tournament_records` +1 (result 1). | `r13-04-master`, `r13-06-opp`, `r13-08-fight`, `r13-09-after`, `r13-10-relaunch`, `dbdiff-r13.txt`, `logcat-r13-*.txt` |
| 14 | Relaunch, restart, greps, unanswered ids | **PASS** | `throwaway-a` after rows 2-12: force-stop, listener 9308 killed, `db-before-restart.db`, restarted (`server-a2`, 15:15), relaunch → login ok (no `created character`); `dbdiff.py`: **`players.energy_at` and the hero-training timer only**, `picnics` and `items` identical. `grep -cE "Traceback\|ERROR"` = **0** in all 16 `server-*.{err,out}.log`; no WARNING; "undecodable" 0, "no handler" 0. Logcat **`LUA ERROR` 0, `FATAL` 0** in all 30 captures (deviation 2). `unans.py`: 41 ids sent; without an answer key **`150_2059`, `5_2039`** (no Res, as run 31a). | `dbdiff-r14.txt`, `r14-relaunch-1-city`, `logcat-r14-relaunch.txt`, `unans-31.txt`, the logs |

Findings (no repo code was changed):

1. **The fourth buy alert reads "Spend 0 Diamonds … Purchases Today: 3/3".** `IslandsChallengeUI.lua:405` builds
   w03021 from `self.playerData.cost` whatever the count, and patch 39 now stores `150_2028.buy_rob_cost`,
   which the server sets to 0 when no buy is left (`server/modules/spardafight.py:382`). OK still sends
   `150_2027`, the server refuses 334101 and the client floats the daily-limit text; nothing is spent.
   Cosmetic; not fixed in this run.
2. **A robbed bot mine is refused by the client before the server.** With `mine_rob` 0 (B1), Plunder hits
   `IslandsChallengeUI.lua:296-298` and floats w03019 "This player's lootable resources have reached the
   limit" with no request, so the server's 334114 (run 27 row 8: "You've already plundered this resource
   point") is a backstop the client no longer reaches. The player is refused either way.
3. Hero names wider than the hire card run past its edge (the stock name line
   `SociatyRentLineRenderBox.lua:49`): "Amazon Huntress" x 1270-1606 on the card 1292-1582 (`measure-h06.txt`),
   "Night Watchman" likewise in `h-07-hire-scrolled`; no overlap with the neighbouring name. Patch 41 leaves
   that line stock (run 31a found the name lines fitting for the names then on screen). Cosmetic.

Deviations: (1) Row 5's "Plunder refused 334114" is shown by `fc31.py` (fake_client, app stopped): the client
refuses the 0-loot mine itself first (finding 2). (2) The logcat was cleared without a dump before some
navigation steps (the login segments of `server-a3`, `-b`, `-f`, `-qr`, `-m`, `-m75`, and the Trial → Divine
Ruins, Arena → Ancient Arena and city → Guild chains); the 30 captures cover every row's own taps, not
every second of the run. (3) Row 13 needed `prep-qm75` (player level 75): on `prep-qm` (level 72) the
Cross-Server Showdown card is greyed (unlock 75, run 24), so `server-m` served nothing for the row. (4) The
row 2 side check is by colour against the stock images (the right sprite is off-screen on this AVD).
(5) Row 4's B1 check used the client's `150_2006` dump on re-entry, not a `fake_client` call (the plan
allows either). (6) The `login.sh` second tap opened the Guild scene (or, on `server-m75`'s relaunch, the
player panel) when no pop-up was there; closed with one back tap each. (7) Rows 3 and 5-6, 13 ran on copies
of their own, not on one copy, so every copy's clock only moved forward.

Copies (all in `C:/tmp/loa-run31/`, never served from `data/`): `prep-{w,q,qm,qm75,f,qr}.db`,
`throwaway-{a,b,f,qr,qm,qm75}.db`, `db-before-*.db`, `db-after-*.db`, `QA-DELETE-ME-*.txt` (13); logs:
`server-{a,a2,a3,b,f,qr,m,m75}.{err,out}.log` (16), `logcat-*.txt` (30), `startpid-*.txt`, `sha1-before.txt`,
`sha1-after.txt`, `apk-dates.txt`, `export-sha.txt`, `hcount.log`, `mkprep.log`, `mkmerchant7.log`,
`sides-colour.txt`, `measure-d02.txt`, `measure-h06.txt`, `dbdiff-{f,r5,r10,r13,r14}.txt`, `fc31-r5.log`,
`fc-burst.log`, `unans-31.txt`. Helpers as run 31a with paths changed (`h.sh`, `c.sh`, `save.sh`, `snap.py`,
`start.sh`, `stop.sh`, `dbdiff.py`, `unans.py`, `pair.py`, `hcount.py`, `mkmerchant7.py`, `measure.py`), a new
`mkprep.py`, plus `login.sh`, `fc31.py` and `srv/acc_31.py`. Frames: `C:/tmp/loa-run31/frames/` (59 kept, JPEG
q85; not copied into `docs/screens/`).

### Run 32a (08-12-2026): nobility displays, power, shop, training, gift bag, crusade pushes, Peak Shop, robbing alert and the error-upload encode (Plan B2 Wave 17 A1)

Server: **`2a79fb2`** (Wave 16 closure merge; 378 handlers), exported with `git archive 2a79fb2` into
`C:/tmp/loa-run32a/srv/` (`export-sha.txt`); `.stock` copied with `robocopy /E` into the export (12296 files,
`stock_dir` pointed at the copy; no reparse point under `C:/tmp/loa-run32a`). Launcher `srv/probe_32a.py` (run
31's `acc_31.py`, guard moved to `C:/tmp/loa-run32a/`, optional argv[2] clock, plus run 28a's canned-answer
pattern **in the export only**; every hook behind a flag, listed in `QA-DELETE-ME-probe_32a.txt`): `hp` (b),
`pow` (c), `shop10` (d), `train11` (e), `gift` (f), `tick2100` (g), `crusade` (i), `rob400` (k), `bug` (l). With
the probe's `134_2001` logger the launcher reports 379 handlers. No repo code changed. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at `08-12-2026 11:49:08` (= run 31's end value) and the same at
`08-12-2026 14:46:24`; `find .stock data -name "*.db" -size 0` prints nothing. Every adb, start and stop call ran
under `timeout`; every listener was killed by pid (`stop.sh`), nothing listens on 8112 at the end. AVD
`LOA_API30` (emulator pid 23604) was running and is left running. Rows ran 11:57-14:46.

APKs: run 31's build (`bg.stefan.loa` 1.0.0.5, `lastUpdateTime 2026-12-07 17:43:53`, pulled from the device
as `run31-installed.apk`, SHA-1 `3acb3785...`, the same bytes as `Downloads/LOA-private-release.apk`) for rows
(b)-(k). **Probe APK** (rule 17's exception) for rows (l) and (a): built in the export (`buildprobe.log`,
`build_assets` 52 `patched` = 51 + the probe patch, gradle `BUILD SUCCESSFUL in 14m 57s`, `probe-32a.apk` SHA-1
`4b804029...`), installed `lastUpdateTime 2026-12-08 13:56:13`, never committed. Afterwards run 31's APK was
reinstalled with `adb install -r -d`: **`lastUpdateTime 2026-12-08 14:46:07`** (`apk-dates-end.txt`).

Copies (`mkprep.py`, `mkprep.log`; sources only read: run 31's `prep-w.db` `19e887e5...`, `prep-f.db`
`16769924...`, run 29's `db-before-w-d.db` `95b9ec84...`, all unchanged): `n4`, `n8`, `n12`, `n20`, `n28`,
`n28v12`, `n19`, `n25`, `n26`, `n27` = `prep-w` with `players.nobility_level` set (VIP 0; `n28v12` VIP 12);
`base` = `prep-f` (`rob0` at VIP 0, no store-1 row); `pj` = `prep-w` + a `magic` row of edition 2026-12-12,
joined, run 26a's line-up (`check_lineup` `(0, '')`); `wd` = run 29's crusade copy at the start of its Fight
phase (round 2026-12-07, joined, three teams; deviation 2); `l` = `prep-w`. One `QA-DELETE-ME-*.txt` each (16
with the launcher's and `en-probe`'s).

| Log | Copy | Clock | Flags | Rows |
|---|---|---|---|---|
| `server-base` | `base` | real, Tue 08-12 11:57 | hp, pow, shop10, rob400 | (b), (c), (d), (j) no edition, (k) |
| `server-wd` | `wd` | Sun 13-12 12:00 (Fight) | pow, crusade | (c) crusade team, (i) |
| `server-we` | `wd` | Sun 13-12 23:30 (End) | crusade (inactive outside Fight) | (i) 统计 panel |
| `server-pj0` / `-pj5` | `pj` | real (state 0) / Sat 12-12 21:10 (state 5) | none | (j) |
| `server-n19` | `n19` | real | train11 | (e) |
| `server-n27` | `n27` | real | gift | (f) |
| `server-n25` / `-n26` | `n25` / `n26` | real | tick2100 | (g) |
| `server-l` | `l` | real | bug | (l), probe APK |
| `server-n4`, `-n4b`, `-n8`, `-n12`, `-n12b`, `-n12c`, `-n20`, `-n20b`, `-n28`, `-n28b`, `-n28v12`, `-n28v12b` | `n*` | real | none | (a); `n4` first on run 31's APK, the rest on the probe APK |

**Outcome: every row answers its outcome rule; all 11 rules give "as written" except that (a) needed the probe
APK to be drawn at all (finding 1). Server `Traceback|ERROR` 0 in all 44 logs, no "no handler", no
"undecodable"; logcat `FATAL` 0 in 76 captures, `LUA ERROR` 4 in 3 captures: 3 × `BanneretItemTip.lua:75`
on run 31's APK (finding 1) and 1 × `FriendsMsgManager.lua:101`, the trigger row (l) aims at. 48 ids sent;
without an answer key `134_2001` (by design, no Res), `150_2059`, `5_2039` (run 31's two).**

| Row | Result | What I saw | Evidence |
|---|---|---|---|
| (a) Hall of Merit tips | **matches the tip rule** | On run 31's APK the tip panel **does not open**: `BanneretLevelPanel` builds a tip for every level (`BanneretLevelPanel.lua:51-57`) and level 4's English `des1` `'Discount: Pay %d0%'` makes `string.format` raise `bad argument #3 to 'format' (no value)` at `BanneretItemTip.lua:75` (finding 1). On the probe APK (level 4 `des1` → `'%d0%%'`, deviation 3): at nobility 4 levels 1-4 show line 0 green (Slots +2; Pay 90 %, "Pay 80 % (Requires VIP6)" grey) and every level from 5 on is grey with "(Incomplete)"; at 8 levels 1-8 line 0 green, 9+ grey; at 12 levels 1-10 green (11-12 not captured, deviation 5), 13+ grey; at 20 levels 11, 12, 13, 14, 17-20 line 0 green (19 "+1 Training Slots", 20 "EXP+5%"), 21+ grey; at 28 VIP 0 every line 0 green up to 28 (23 Gold +15 %, 24 Tokens +10 %, 25 Gold +20 %, 26 "Duration +9 sec", 27 Stamina claimed +15, 28 Attempts +1), 29+ grey; at 28 VIP 12 the green line is the last one with `vip<k> ≤ 12`: 3 "+4 (VIP5)", 4 "Pay 80 % (VIP6)", 7 "20 % (VIP4)", 8 "40 % (VIP5)", 11 line 1 (VIP4), 12 "First 4 times (VIP8)", 19 "+2 (VIP6)", 20 "15 % (VIP11)", 23 "30 % (VIP10)", 24 "30 % (VIP12)", 25 "50 % (VIP12)", 26 "+19 sec (VIP10)", 27 "+30 (VIP11)", 28 "+3 (VIP12)". The panel opens at the player's row and is paged with swipes. | `a-n4-L3`, `a-n4-tip1`, `a-n4-p2`, `sheet-*`, `sheetb-*`, `n12c.jpg`, `logcat-a-n4-row1-error.txt`, `logcat-a-n4-row2.txt`, `logcat-a-*-tips*.txt` |
| (b) Hero stats | **panel and battle use `unit`** | Astral Hunter (209000) Attributes: **HP 13475 +5828, Agility 1264 +57**; the export's stock build (`herostat.py`) gives base 13475 and bonus 5628 / 7.0, so +200 / +50 reach the panel's green bonus. Stage 10022 (Death Mine): `5_2328 QuerySelfTeamRes` carries 209000's fight unit with **`max_hp` = 19303** (19103 + 200), the bars start full (`b-09-fight`); won 3 stars. | `b-03-attr`, `b-09-fight`, `logcat-b-fight.txt`, `server-base.err.log` |
| (c) Power | **all five screens read the hook** | Hero panel **Power 7979** (= `bots.power` of 209000 with the hp hook); formation total **40922** = 8654 + 8420 + 7932 + 7979 + 7937 (100000, 104000, 210000, 209000, 309000; the only 5-subset with that sum); arena header **40644** = the stored defence 202000, 100000, 209000, 210000, 104000; arena opponents 28091 / 29040 / 53871 / 32063 (server `bots.power`, unchanged); crusade road-2 own team **Power 39214** = 7734 + 7614 + 7656 + 7835 + 8375 (team 2's heroes on `wd`'s clock). Stock is 1000 per hero. | `c-02-lineup-auto`, `c-04-arena`, `c-06-own-point`, `logcat-c-arena.txt`, `logcat-c-own-point.txt` |
| (d) Shop | **10 cells and the discounted price** | `PROBE shop10: store 1 drew 10 slots`, discounts `[90 ×5, 100 ×5]`. Ten cells in five columns (scrolled); slots 0-4 carry **9.0折** and 9720 / 252 / 8100 / 252 / 252 (= price × 0.9, `d-slots.txt`), slots 5-9 280 / 280 / 9900 / 280 / 280; buy panel of a discounted soul stone reads **252**. Buy slot 9 (Hela) → `5_2135`, **`bought merchandise 100470 (store 1 slot 9) for 280`**, "Sold" stamp; `dbdiff-d.txt`: diamond 50389 → 50109, item 303000 +1. | `d-02-store1`, `d-03-scrolled`, `d-04-buypanel`, `d-07-after`, `logcat-d-buy9.txt`, `dbdiff-d.txt` |
| (e) Training | **slot 11 opens** | `5_2140` slots `[(1,1,104000), (2,1,500000), (3,1,209000), (11,1,0)]`: the first card is "White Training Slot, EXP Granted 8280/hour" with 添加; slots 4-6 "Activate", 7-10 "Locked", slot 12 "Requires VIP 6 / Requires Marquis 3-Star". 添加 → Select Hero → Rose Knight → `5_2119`, **`player 1 places hero 100000 on train slot 11`**. | `e-01-train`, `e-02-scroll1..3`, `e-04-placed`, `logcat-e-place.txt` |
| (f) Gift bag and lunch | **Go button and `5_2241 {20070}`** | Quests: "Warlord Daily Pack … Claimable" (720 diamonds, 720000 gold, x18) and **"Deluxe Lunch … Reward 80 +15(Title Bonus)"** (nobility 0 on `base`: "80" alone, `f-00`). Hall → 每日礼包一览: lower tiers 已达成, the 督军 tier shows **Go**; Go opens the Quests window (sends nothing); its Claimable → **`5_2241`**, `claimed event 20070: [(9,0,720), (1,0,720000), (20,1250,18)]`, `dbdiff-f.txt`. | `f-01-quests`, `f-04-giftbag-warlord`, `f-06-go-4s`, `logcat-f-claim.txt`, `dbdiff-f.txt` |
| (g) Gold trial | **timer follows `fight_tick`** | `n25` and `n26`: Reward List "**Title Bonus: +20%**" and +6000 / +8400 / +10800 under 30000 / 42000 / 54000. `PROBE tick2100: 5_2214 fight_tick 1800 -> 2100`; the timer reads 01:09-01:10 at the start (both copies). On `n25` the fight ran to the end (`5_2215` at 13:50:16, `damage 117132`); its `ops` carry ticks up to **2097** (8 of 62 past 1800). | `g-04-n25-rewardlist`, `g-08-n25-fight-a`, `g-14-n25-fight-g`, `g-20-n26-rewardlist`, `g-21-n26-fight-a`, `logcat-g-n25-fight.txt` |
| (h) Goddess and hero trials | by reading | No probe (plan): the client shows the Res prizes as sent. | plan |
| (i) Crusade bot pushes | **no error, own side drawn as hooked** | `PROBE crusade`: own crystal 6300000 → 3150000, own point_1 rest 1 → 0, own kills 1, enemy point 3; `152_2040`, `152_2036`, `152_2042` after `152_2004`. Map: own road-1 stronghold reads **"-1/1"** (the hook's −1 plus the push's −1), enemy **"Points Earned: 6"** (3 → 6), own road-1 goddess drawn in a different (eyes-closed) pose in every frame; the crystal has no bar on the map and its info panel re-queries `152_2025` (6300000/6300000). `LUA ERROR` 0. 统计 panel (End state, Sun 23:30): `152_2013` → both columns 0 / max on every line, totals 0 / 0. | `i-01-map`, `i-02-map-left`, `i-03-tap-crystal`, `i-06-stats`, `logcat-i-map.txt`, `logcat-i-stats.txt` |
| (j) Peak Shop | **opens store 22 in all three states** | Ancient Arena → 商店 → Select → "Peak Shop": `5_2129` → `5_2130(587)` status 0, `"store" = 22`, 44 slots, discount 100; the grid draws (prices in red, 0 peak coins) and a tap opens the buy panel with Confirm Purchase. Same on `base` (no edition), `pj` at state 0 ("Sign-up Phase") and `pj` at state 5 ("Finals Prep Phase", `formed: 128 entrants`, final rank 0). Confirm with 0 coins sends no `5_2135`. | `j-08`, `j-09`, `j-10`, `j-23`, `j-30`, `j-32`, `j-33`, `logcat-j-peak-*.txt` |
| (k) Robbing alert | **reads 400, OK refused** | `base` (0/4): alerts "Spend 200 … 0/3", "Spend 400 … 1/3", "Spend 400 … 2/3"; `PROBE rob400: third buy, 150_2028 buy_rob_cost 0 -> 400`; Plunder → **"Spend 400 Diamonds … Purchases Today: 3/3"** → OK → `150_2027`, **`refused 334101: 3 of 3 bought`**, float "Daily limit for buying Plunder attempts reached"; `dbdiff-k4.txt`: no `players` change (diamonds 49109 unchanged). | `k-11-alert3`, `k-12-alert4`, `k-16-ok5-a`, `logcat-k-buy*.txt`, `dbdiff-k.txt`, `dbdiff-k4.txt` |
| (l) Error-upload encode | **variant 1 encodes; the frame arrives** | Probe APK, `bug`: `LoginRes.blacklist` carries 40020. Friends → `5_2611` → `5_2458` → `FriendsMsgManager.lua:101` → `REPORT_SERVER_ERR`. Field types: `attachments` string `""`, `category` number 3, `environment` string "3", `reported_on` number **1796731112** (integral), `severity` nil. **Variant 0 (as is): `protobuf.lua:291: bad argument #1 to 'ipairs' (table expected, got string)`; variant 1 (`attachments = {}`): ok, 1410 bytes**; variants 2-4 ok, 1410 bytes. Variant 4 sent: `PROBE 134_2001 player 1: 1410 bytes`, `category '3'`, `environment 3`, `reported_on 1796731112`, `attachments []`, no answer. | `l-01-friends`, `logcat-l-login.txt`, `logcat-l-friends.txt`, `server-l.err.log` |

Outcome rules for Phase B (plan A1):

1. **(a) matches the tip rule → A2 as written** (no other green line was drawn in any copy).
2. **(b) panel and battle use `unit` → B1 as written.**
3. **(c) the screens read the hook → B1 power as written.**
4. **(d) 10 cells and the discounted price → B2 as written** (no cap needed).
5. **(e) slot 11 opens → B4 slots as written.**
6. **(f) Go button and `5_2241 {20070}` → B4 gift bag as written.** The Go button navigates to Quests; the claim is
   that list's Claimable.
7. **(g) timer follows `fight_tick` → B3 duration as written.**
8. **(i) no error and the own side drawn as hooked → B6a pushes allowed.** A push applies on top of the last
   `152_2004` (the client decrements its own copy), so B6a must not also pre-subtract in `152_2004` what it pushes.
9. **(j) the Peak Shop tab opens store 22 → O-W17-13: TODO 668 closes with that path** (any state, also with no
   edition).
10. **(k) alert reads 400 and OK refused → B5 as written.**
11. **(l) the first variant that encodes is variant 1 → patch 42 sets `attachments` to a table only**;
    `reported_on` was integral in that variant, so no `math.floor` (pbc also accepted the number `category` and
    the string `environment`).

Findings (no repo code was changed):

1. **The Hall of Merit tip panel never opens in the English client.** `data/en` level 4 `des1` is
   `'Discount: Pay %d0%'` (stock `'折扣:%d折'`); the trailing `%` makes `BanneretItemTip.lua:75` raise for every
   row, because `BanneretLevelPanel` builds all 40 tips. `'Discount: Pay %d0%%'` draws "Pay 90%". A localisation
   fix (`data/en`), not in Wave 17's file sets.
2. Level 26's tip reads "Duration +9 sec" / "+19 sec" (`300 × 0.0333333` truncated by `%d`), while the effect is
   10 / 20 s. Stock data; cosmetic.
3. The emulator ran the battles at a small fraction of real time while the probe APK was built (a "System UI
   isn't responding" dialog had to be cleared by restarting SystemUI with `am crash com.android.systemui`).

Deviations: (1) Rows (b), (c) (four screens), (d), (j) no-edition and (k) ran in one session on `base` (`prep-f`)
at the real clock, the same day as its Sparda roll. (2) Row (i) and the crusade half of (c) used run 29's
`db-before-w-d.db` (the same account after its crusade join and team set-up) instead of preparing `prep-w`
through four phases; the 统计 panel exists only in End / Rest (`GVGMapUI.lua:882-897`), so it was read on the same
copy at Sun 23:30 with stock data. (3) Row (a) could not be probed on run 31's APK (finding 1): the probe APK
also carries level 4 `des1` `'%d0%%'` from a copy of `data/en` (`C:/tmp/loa-run32a/en-probe`, which the export's
`settings.toml` also served the server from); row (a) ran on the probe APK (`n4` once on each APK). (4) `train11`
inserts a `trains` row 11 on the copy before the stock answer (so the placement is accepted), rather than adding
the slot to the answer only. (5) At nobility 12 the panel paging did not capture levels 11-12 (three tries);
they are covered by `n20` (line 0 green) and `n28v12`. (6) Row (g)'s full 70 s was watched on `n25` only; `n26`
shows the 01:09 start and was stopped. (7) Row (l)'s `134_2001` was received by the probe's logger (run 22a's,
returns nothing) instead of "no handler"; the client got no answer either way. (8) The probe build ran in the
background during rows (e)-(f).

Files (all in `C:/tmp/loa-run32a/`, never served from `data/`): copies listed above, `db-before-*`,
`db-after-*`, `QA-DELETE-ME-*.txt` (16); `server-*.{err,out}.log` (44), `logcat-*.txt` (76), `startpid-*.txt`,
`sha1-before.txt`, `sha1-after.txt`, `apk-dates-{start,probe,end}.txt`, `export-sha.txt`, `mkprep.log`,
`buildprobe.log`, `probe-apk-sha.txt`, `d-slots.txt`, `dbdiff-{d,f,k,k4}.txt`, `unans-32a.txt`; APKs
`run31-installed.apk`, `probe-32a.apk`. Helpers as run 31 with paths changed (`h.sh`, `c.sh`, `save.sh`,
`snap.py`, `stop.sh`, `login.sh`, `dbdiff.py`, `unans.py`, `measure.py`), a new `start.sh` (clock and flags),
`mkprep.py`, `herostat.py`, `buildprobe.sh`, `tips.sh`, `tipsback.sh`, `arow.sh`, `arowback.sh`, `n12c.sh`,
`srv/probe_32a.py`, and the export-only probe patch in `srv/client/build_assets.py`. Frames:
`C:/tmp/loa-run32a/frames/` (61 kept, JPEG q85; not copied into `docs/screens/`).

### Run 32 (08-12-2026 and 09-12-2026): Wave 17 nobility effects, power, bots, stamina and error upload (ACC-W17)

Server: **`b159ce7`** (`plan-b2-wave17` after C1: A2, B1-B10 merged; 379 handlers), exported with `git archive
b159ce7` into `C:/tmp/loa-run32/srv/` (`export-sha.txt` `b159ce711affe844cb9e1f2489c8a7229e22688a`); `.stock`
copied with `robocopy /E` into the export (12296 files; no reparse point under `C:/tmp/loa-run32`).
`settings.toml`: `stock_dir` the copy, `english_dir` the main tree's `data/en` (read-only), `client_log`
`C:/tmp/loa-run32/client-errors.log`. Launcher `srv/acc_32.py` (run 31's `acc_31.py`, guard moved to
`C:/tmp/loa-run32/`, optional argv[2] clock) with one export-only hook for row 15: when `bug-live.txt` holds N,
the next `5_2611` answer is followed by N `5_2458` (run 22a's trigger), and the file is consumed. No repo code
changed. `master` moved to `150ff48` (Wave 18 plan docs on `d7159ff`) during the run; neither touches `server/`
or `client/`.

**C1** (main tree, 08-12-2026): `data/en` backed up with `robocopy` to `C:/tmp/loa-run32/data-en-backup/` (594
files), then `py -3.14 -m localise.write` (`localise-write.log`: "split/*.db: 360890 cells in English, 0 left";
`data/player.db` SHA-1 the same before and after). Only `nobility_level_info.db` differs from the backup: level 4
`des1` `'Discount: Pay %d0%'` → **`'Discount: Pay %d0%%'`**, level 16 `des` "Damage taken -30% when HP is below
15%" → **"When HP is below 30%, damage taken -15%"** (B9, `en-nobility-des1.txt`). `py -3.14 -m
client.build_assets`: **`patched` 54** = `len(PATCHES)` = run 31's 51 + patch 42 (1) + patch 43 (2)
(`build_assets.log`). Gradle (`JAVA_HOME` JDK 21.0.10) `BUILD SUCCESSFUL in 3m 42s`; APK SHA-1 `fbf88db0...`,
copied to `Downloads/LOA-private-release.apk`. The host restarted overnight; `LOA_API30` came back on WHPX
(emulator pid 29116, started by the coordinator); `adb install -r` → **`lastUpdateTime 2026-12-09 11:33:14`**
(`apk-dates.txt`). Suite: the C1 evidence is the run on `44aa125` (940 + 1 skipped / 811 / 964 passed, 0 failed)
and `tests/test_build_assets.py` 48 after B10; two whole-suite runs on `b159ce7` were cut (host restart at 82 %,
stopped at 26 % on the coordinator's order), no F or E in either (`suite-c1-cut.log`, `suite-c1.log`).

`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `08-12-2026 17:25:01` (= run 32a's end value)
and the same at `09-12-2026 14:04:52`; `data/player.db.pre-w17-acc` copied first (same SHA-1); `find .stock data
-name "*.db" -size 0` prints nothing. Every adb, start and stop call ran under `timeout`; every listener was killed
by pid (`stop.sh`), no launcher of `startpid-*.txt` is alive and nothing listens on 8112 at the end. The emulator
rows ran 11:33-14:04 on 09-12-2026.

Copies (`mkprep.py`, `mkprep2.py`, `mkprep3.py`, their `.log`; sources only read: run 31's `prep-w` `19e887e5...`,
`prep-f` `16769924...`, `prep-qr` `0480b712...`, run 29's `db-before-w-d` `95b9ec84...`, all unchanged): `n4`,
`n6`, `n8`, `n20`, `n24`, `n26`, `n27`, `n28`, `n28v10` = `prep-w` with `nobility_level` (and VIP 10); `n1d` =
`prep-w` at nobility 1, exp 1300; `n25d` / `n25dv10` = `prep-w` at nobility 25, exp 74800, VIP 0 / 10; `r4` =
`prep-qr` at nobility 0, exp 280; `r4w` = `r4` after row 4 with energy 200; `base` = `prep-f` without its store-1
row; `wd` = run 29's crusade copy; **`wm` = `wd` with `crusade.matched` 0** (deviation 3); `pj` = `prep-w` + a
`magic` row of edition 2026-12-12 (run 32a's); `l` = `prep-w`. One `QA-DELETE-ME-*.txt` each (20 with the
launcher's).

| Log | Copy | Clock | Launcher | Rows |
|---|---|---|---|---|
| `server-n4` | `n4` | real | 34428 | 5, 18 (level 4, 16, 26 at VIP 0) |
| `server-n6` | `n6` | real | 30156 | 2, 3 (panel, formation, arena) |
| `server-n1d` | `n1d` | real | 31840 | 4 (donation) |
| `server-r4` | `r4` | Tue 08-12 10:10 | 22520 | 4 (rob) |
| `server-n8` / `-n26` / `-n20` / `-n27` | `n8` / `n26` / `n20` / `n27` | real | 33256 / 33520 / 31752 / 30884 | 6 / 8 / 9 / 10 |
| `server-base` | `base` | Tue 08-12 10:00 | 35120 | 11, 16 |
| `server-l`, `-l2` | `l` | real | 6924, 33208 | 15, 17 (restart) |
| `server-n28`, `-n28v10` | `n28`, `n28v10` | real | 4176, 3304 | 18, 19 (tips) |
| `server-n25d`, `-n25dv10` | `n25d`, `n25dv10` | real | 1468, 3156 | 19 (level-up panel) |
| `server-r4w` | `r4w` | Wed 09-12 22:30 | 34640 | 14 (boss, `fc32boss.py`) |
| `server-wm-match`, `-fight`, `-end`, `-settle` | `wm` | Sat 12-12 04:00, Sun 13-12 17:00, Sun 23:30, Mon 14-12 00:30 | 13356, 34348, 23000, 34372 | 3 (crusade), 12, 14 (donation) |
| `server-pj5` | `pj` | Sat 12-12 21:10 | 33892 | 13 |

**Outcome: 16 rows PASS, row 7 not observable on stock data, row 13 FAIL, row 17 PASS on the restart, the server
greps and the unanswered ids, but not on the logcat count (finding 1). Server `Traceback|ERROR` 0 in all 42 logs,
no "no handler", no "undecodable"; logcat `FATAL` 0 in 63 captures, `LUA ERROR` 101 in 4 captures: 52 are row 15's
deliberate `FriendsMsgManager.lua:101`, 49 are in `logcat-r4b-unknown-window.txt` (finding 1). 61 ids sent;
without an answer key `134_2001` (no Res by design), `150_2059`, `5_2039`.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server and APK; 379 handlers | **PASS** | Export `b159ce71...`; `hcount.py` (scratch copy of `l`, removed after the process exited): `build_handlers -> 379`, `assert ... == 379 holds`; APK `lastUpdateTime 2026-12-09 11:33:14`; `patched` 54. | `export-sha.txt`, `hcount.log`, `apk-dates.txt`, `build_assets.log` |
| 2 | (B1) Nobility 6 stats | **PASS** | Astral Hunter (209000) Attributes on `n6`: **HP 13475 +5828, P.ATK +585, P.DEF +400, M.DEF +391, Agility +57**; `herostat.py` on `l` (nobility 0): +5628, +505, +320, +311, +7, so +200 / +80 / +80 / +80 / +50 reach the green bonus. Stage 10022: `5_2327` team (210000, 100000, 104000, 209000, 309000), bars full at the start; `fightunit.py`: 209000's fight unit `max_hp` **19303** (= 13475 + 5828), won 3 stars. | `r2-03-attr`, `r2-13-fight`, `r2-15-end`, `herostat-n6.txt`, `herostat-l.txt`, `fightunit-n6.txt` |
| 3 | (B1) Power | **PASS** | `n6`: hero panel **Power 8139** = `bots.power` of 209000; arena header **41444** = 7819 + 8814 + 8139 + 8092 + 8580 (stored defence); Lineup Settings **41722** = 100000, 104000, 209000, 210000, 309000 (the only 5-subset). `wm` crusade team list: **39214 / 39082 / 34109** = Σ hero ability of teams 2 / 1 / 3 (`herostat-wm.txt`). No 5000 anywhere. | `r2-02-hero`, `r3-02-arena`, `r3-03-defence`, `r3-sums.txt`, `r12-09-attack`, `r3-crusade-teampower.txt` |
| 4 | (B1, O-W17-15) Live push vs relaunch | **PASS** (deviation 4) | `n1d`: Attributes 209000 **Agility +7** → Academy → Lobby → Contribute → Gold Donation → OK: `donated 40000 ... (nobility 1 -> 2, exp 100)`, `5_2468`, **15 × `5_2008(348)`**, the Title Up panel "Knight 2-Star / Agility +50"; the hero panel, without a relaunch, reads **Agility +57**. `r4` (Tue 10:10): rob of mine 1000710004 (three Auto Battle wins) → `robbed ... merit 57 paid`, Title Up **Commoner 0-Star → Knight 1-Star, HP +200**; `fightunit.py` after the rob: 209000 `max_hp` **52068** (`herostat` before: 51868); stage 11001 right after (`5_2327` team incl. 209000) won 3 stars; after a relaunch the panel reads **HP +8807** (8607 + 200). | `r4-03-attr-before`, `r4-10-ok-4s`, `r4-11-attr-after`, `r4b-13-auto3`, `r4b-15-attr-norelaunch`, `dbdiff-r4a.txt`, `dbdiff-r4b.txt`, `herostat-r4-before.txt`, `fightunit-r4-after.txt` |
| 5 | (B2) Store 1 at nobility 4 | **PASS** | Shop → General Shop: every cell **9.0折**; Refresh (free 4 → 3, `store 1 refreshed`) → **10 cells** in five columns; `r5-slots.txt`: 10 slots, discount 90 each. Soul Stone (Valiant Spirit) buy panel **252** (280 × 0.9) → Confirm → `bought merchandise 100320 (store 1 slot 0) for 252`; `dbdiff`: diamond 50389 → **50137**. | `r5-01-shop`, `r5-02-refresh`, `r5-04-scrolled2`, `r5-05-buypanel`, `r5-06-after`, `dbdiff-r5.txt` |
| 6 | (B3) Hero trial at nobility 8 | **PASS** | Marksman trial 1200, Difficulty I, Auto Battle: `prizes [(20, 30020, 2), (20, 31020, 6), (20, 1300, 24), (20, 1120, 22)]`; stock drop 802200: item 1300 ×20, 1120 ×20 (`r6-drop802200.txt`) → **24 (+20 %) and 22 (+10 %)**; Rewards panel the same; bag 76 → 100 and 76 → 98. | `r6-04-diff1`, `r6-06-result`, `r6-drop802200.txt`, `server-n8.err.log` |
| 7 | (B3) Goddess free chest at 24 | **not observable** | `angelfree.py`: all 15 `angel_advance_free_drop` drops of `angeltrials_level_info` can pay only `(20, 1900)`, no gold and no angel coin, so `free_chest_shares` changes nothing on stock data (its docstring says so). Not run in the client. | `r7-angelfree.txt` |
| 8 | (B3) Gold trial at 26 | **PASS** | Fight timer **01:06** four seconds in (stock 01:00); Reward List "Title Bonus: +20%", 30000 **+6000**; Claim row 0 → `claimed rows [0] for 36000 gold`; `dbdiff`: gold +36000. | `r8-02-fight-start`, `r8-04-rewards`, `r8-05-claimed`, `dbdiff-r8.txt` |
| 9 | (B4) Training at 20 | **PASS** | Train: the first card "White Training Slot, EXP Granted 8280/hour" with 添加 → Guardian → `places hero 206000 on train slot 11`; after one tick **288 → 432** (`1 ticks, 144 xp`); `pertick.py`: 138.0 at nobility 0, **144.9** at 20 (+5 %, whole xp settled). | `r9-01-train`, `r9-03-placed`, `r9-05-reopen`, `r9-pertick.txt` |
| 10 | (B4) Lunch and gift at 27 | **PASS** | Quests: "Warlord Daily Pack … Claimable" and "Deluxe Lunch … 80 +15(Title Bonus)"; lunch Claimable → `claimed event 10580: [(2, 0, 80), (2, 0, 15)]`, energy 200 → **295**. Hall → 每日礼包一览 → 督军 **Go** → Quests → Claimable → `5_2241`, `claimed event 20070: [(9, 0, 720), (1, 0, 720000), (20, 1250, 18)]`. | `r10-01-quests`, `r10-02-lunch`, `r10-03-gifttab`, `r10-05-claimed` |
| 11 | (B5) Robbing alert at VIP 0 | **PASS** | `base` (0/4): "Spend 200 … 0/3", buys 1-3 for 200 / 400 / 400; Plunder → **"Spend 400 Diamonds … Purchases Today: 3/3"** → OK → `refused 334101: 3 of 3 bought`, float "Daily limit for buying Plunder attempts reached"; `dbdiff-r11-ok4.txt`: no change; diamond 50389 → 49389 over the three buys. | `r11-03-alert1`, `r11-alert4`, `r11-ok4-1s`, `dbdiff-r11-ok4.txt` |
| 12 | (B6a) Crusade bots | **PASS** (deviation 3, finding 2) | `wm` rolled at Sat 04:00 (`matched: bot ranks 1803-1808`). Sun 17:00, at the first load: bot attack lines (e.g. `bot 1808 attack 2 on target 1 road 3: win, score 5500, broken`); the map: own points **1/1, 0/1, 0/0**, own Guardian Golem Lv.11 **0/630.10K**, enemy "Points Earned: 133xx", own 0; 排行: four bots (110 / 91 / 74 / 50 战功), "My Ranking: None". The player's crusade attack (team 2, `152_2031 ... score 401`) → 战功 82; 排行: **stefan 3rd, 82**. Sun 23:30 统计 (`152_2013` → `152_2014(134)`): 401 vs **19614**, 胜利 on the bot side, last hit 22:29:41; own point 1 now 0/1 (one team, not double-counted). Mon 00:30: `mail 7 (template 101090)`, `mail 8 (template 101080) [[74, 0, 1375]]`, `settled: guild point 401, loss`; the mail reads "Your Guild lost the Guild Clash". `LUA ERROR` 0. | `r12-02-map-fight`, `r12-05-own`, `r12-06-own-crystal`, `r12-07-rank`, `r12-13-rank-after`, `r12-21-stats`, `r12-24-mail-loss`, `r12-schedule*.txt`, `logcat-r12-*.txt` |
| 13 | (B6b) Peak edition on the level-72 copy | **FAIL** (finding 3) | `pj` at Sat 21:10: `formed: 128 entrants, joined True, group rank 7`; Group tab "Overall Rank **59** (Top 32 advance…)"; the Upper Bracket lists no stefan. `magicrank.py`: lead ranks 1000 … 1997 (B6b in effect), player score 227, 32nd place 254; player total power 112411, qualifiers 126094-256218. | `r13-01-peak`, `r13-02-group`, `r13-03-upper`, `r13-magicrank.txt` |
| 14 | (B8) Stamina over the cap | **PASS** (deviation 5) | Boss: `r4w` at Wed 22:30, `fc32boss.py` (app stopped): `150_2045` joined, guild rank 8; `150_2049` fight 1 of 3; `150_2051` damage 1600000; `150_2047` tier 0 → `[(20, 1340200, 2), (2, 0, 20)]`; `dbdiff` energy **200 → 220** (cap 152). Donation: `wm` at Sat 04:00, Guild Clash → 培养 → Contribute → Gold Donation → `donated type 2: 80000 gold ... energy 260`; header **260/152**. | `fc32-r14boss.log`, `r14-13-donated`, `server-r4w.err.log`, `server-wm-match.err.log` |
| 15 | (B7) Error upload | **PASS** | `l`, `bug-live.txt` 1 → Friends: `FriendsMsgManager.lua:101`, `134_2001`; `client-errors.log` **one line** `09-12-2026 12:38:17 player 1 name  build 1.0.0.5 component lua error reason execute lua error | errorEvent: update_unread_friendid\n…`. 50 within the minute (12:39:03): logcat `LUA ERROR` 50, **0 new lines** (identical description, counted). Next report at 12:39:39: one line plus the server log **`client error reports not written in the last minute: player 1: 50 duplicate`**. | `r15-01-friends`, `logcat-r15-{one,fifty,after}.txt`, `client-errors.log`, `server-l.err.log` |
| 16 | Store 22 (A1 j) | **PASS** | `base`: Ancient Arena → 商店 → Select → **Peak Shop** → `5_2129` → `5_2130(587)`, the grid (Mystic Soulstones, Shield of Glory) and a buy panel with Confirm Purchase. | `r16-04-peakshop`, `r16-05-buypanel`, `logcat-r16-peak.txt` |
| 17 | Relaunch, restart, greps, unanswered | **PASS except the logcat count** (finding 1) | `l` after row 15: force-stop, listener killed, restarted (`server-l2`), relaunch: no `created character`; `dbdiff-r17.txt`: **`players.energy_at` and the training timer only**. `Traceback\|ERROR` 0 in 42 logs; `unans.py`: 61 ids, without an answer key `134_2001`, `150_2059`, `5_2039`. | `dbdiff-r17.txt`, `unans-32.txt`, the logs |
| 18 | (B9) Hall of Merit tips | **PASS** | `n4` and `n28`: the tip panel opens and pages 1-28, `LUA ERROR` 0; level 4 **"Discount: Pay 90%"** (green), "Pay 80% (Requires VIP6)"; level 16 **"When HP is below 30%, damage taken -15%"**. | `a-n4-p4`, `a-n4-L15`, `sheet-r18-n28`, `logcat-a-n4-tips.txt`, `logcat-r18-n28*.txt` |
| 19 | (B10) Level 26 | **PASS** | Item tip: `n28` (VIP 0) **"Duration +10 sec"** green, "+20 sec(Requires VIP10)" grey; `n28v10` the 20-sec line green. Level-up panel: `n25d` / `n25dv10` donation `nobility 25 -> 26` → Title Up "General 2-Star": **"Duration +10 sec"** green at VIP 0, **"+20 sec(Requires VIP10)"** green at VIP 10. | `sheet-n4-23-26`, `r18-n28-L26`, `r19-n28v10-L26`, `r19-adv-n25d-4s`, `r19-adv-n25dv10-4s` |

Findings (no repo code was changed):

1. **49 `LUA ERROR` that no row asked for, in one capture of the `r4` session.** Between 10:17:14 and 10:20:24 server
   time (12:04:51-12:08:01 real) the client sent claims, a rune upgrade, carnival claims, angel skill-ups, stage
   11001 and a hero summon (Mermaid) that this run did not tap; the cause of that input is unknown (no other adb
   client was found afterwards, the screen was idle when checked). The capture holds 1 × `RoleSkillRender.lua:240`
   (`checkIsCouldUpHdr` indexes `spell_level_up` by hero level; `r4` heroes are level 300, the stock table has no
   such row: the throwaway's data, not Wave 17) and **48 × `TaskBaseCell.lua:211`** (`addListener` on a nil `btn`:
   `g_roleData:getTaskData(entry)` was nil at `:166-171`) during a burst of `5_2241` claims; `client-errors.log` got
   one line for each, the 47 repeats counted (no summary line: that server was stopped within the minute). Not
   reproduced: a single claim and claim-all on Quests (`r4`), single claims, claim-all on Achievements and a
   triple tap (`n27`) gave `LUA ERROR` 0. The rows' own captures are clean.
2. The 战功 list holds only members with 战功 > 0 (`crusade.py:972-981`): at 17:00 four of the six bots and, before
   its attack, not the player. The plan row's "the player and six bots" is that rule at a later time.
3. **Row 13: a level-72 account does not reach the knock-out.** With the lead ranks at 1000-1997 the copy places
   59th of 128 (TODO 659: 78th); 58 bots are weaker, but the top 32 need ≥ 254 points against its 227. Likely
   `server/modules/magic.py:284-290` (`lead_ranks`, `LEAD_LO`) or the bot power by rank (rank 1000's team totals
   104124, rank 1997's 138441, `magicrank.py`). Not fixed.
4. Crusade own-team power on the server (`crusade.team_power`) is 39217 / 39084 / 34110, the client's Σ hero
   ability 39214 / 39082 / 34109 (one rounding of the summed units against five). Display only.
5. The crusade 排行 rows draw the bot's name over its guild column ("Vampire P…Skeleton Archer 1803"). Cosmetic,
   stock layout with long English names.

Deviations: (1) Row 14's boss half used `fc32boss.py` (fake_client, app stopped): the boss island was not found on
the Docks map in four scan swipes. (2) The suite evidence is the coordinator's `44aa125` run (both own runs cut).
(3) Rows 12, 3 (crusade) and 14 (donation) used `wm` (`wd` with `matched` 0, re-rolled by the export at Sat 04:00):
`wd` was matched before Wave 17, so its battle has no `own` state and its bots never attack
(`crusade.py:744-746, 833-834`). (4) Row 4's rob half: before the relaunch the hero panel already showed HP +8807,
because stage 11001 (inside finding 1's window) re-pushed the fighting heroes; the relaunch shows the same.
(5) Row 7 is answered by data, not by a client run. (6) `n24` was prepared and not served (row 7). (7) The row
13 copy is run 32a's `pj` recipe at a fresh form, not a second edition on the same copy.

Files (all in `C:/tmp/loa-run32/`, never served from `data/`): copies listed above, `db-before-*`, `db-after-*`,
`QA-DELETE-ME-*.txt` (20); `server-*.{err,out}.log` (42), `logcat-*.txt` (63), `startpid-*.txt`, `sha1-before.txt`,
`sha1-after.txt`, `apk-dates.txt`, `apk-sha.txt`, `export-sha.txt`, `hcount.log`, `mkprep{,2,3}.log`,
`localise-write.log`, `en-nobility-des1.txt`, `build_assets.log`, `gradle.log`, `suite-c1{,-cut}.log`,
`dbdiff-{r4a,r4b,r5,r8,r11-ok4,r17}.txt`, `herostat-*.txt`, `fightunit-*.txt`, `r3-*.txt`, `r5-slots.txt`,
`r6-drop802200.txt`, `r7-angelfree.txt`, `r9-pertick.txt`, `r12-schedule*.txt`, `r13-magicrank.txt`,
`fc32-r14boss.log`, `client-errors.log`, `unans-32.txt`; `data-en-backup/`. Helpers as run 32a with paths changed
(`h.sh`, `c.sh`, `save.sh`, `snap.py`, `stop.sh`, `start.sh`, `login.sh`, `tips.sh`, `dbdiff.py`, `unans.py`), new
`adv.sh`, `mkprep{,2,3}.py`, `herostat.py`, `fightunit.py`, `trialdrop.py`, `angelfree.py`, `pertick.py`,
`crsched.py`, `teampower.py`, `magicrank.py`, `srv/fc32boss.py`, `srv/acc_32.py`. Frames:
`C:/tmp/loa-run32/frames/` (63 kept, JPEG q85; not copied into `docs/screens/`).

### Run 33 (09-12-2026): Wave 18 VIP progression, value and weekly packs, launch fund, money cat and flip cards (ACC-W18, probe rows P1-P7 and rows 1-12)

Server: **`4a88777`** (`plan-b2-wave18` after C1: A1, B1-B7 merged; 379 handlers), exported with `git archive
4a88777` into `C:/tmp/loa-run33/srv/` (`export-sha.txt` `4a88777a3dc7978f11c4a40fc96c3dbc98759614`); `.stock`
copied with `robocopy /E` (12296 files; no reparse point under `C:/tmp/loa-run33`). The branch moved to `6c09268`
during the run (the peak ladder fix, `magic.py` and its tests only); it is not in this run. `settings.toml` as run
32 (`english_dir` the main tree's `data/en`, `client_log` `C:/tmp/loa-run33/client-errors.log`). Launcher
`srv/acc_33.py` (run 31's `acc_31.py`, guard `C:/tmp/loa-run33/`, optional clock; no hook). Server-only checks used
`srv/fc33.py` and `srv/fcflip.py` (`tools/fake_client.py`'s `Conn`, app force-stopped). No repo code changed.

**C2** (main tree): no `localise` change since run 32 (`git diff b159ce7..4a88777 -- localise` empty), so
`localise.write` was not run. `py -3.14 -m client.build_assets`: **`patched` 57** = `len(PATCHES)`
(`build_assets.log`). `py -3.14 -m pytest -q tests/test_build_assets.py --basetemp=C:/tmp/pytest-loa-w18-c2`:
**52 passed in 41.73s**, no skip (the English overlay test ran). Gradle `BUILD SUCCESSFUL in 3m 37s`; APK SHA-1
`dfa1d60d...` copied to `Downloads/LOA-private-release.apk`; run 32's APK kept as `run32-installed.apk`
(`fbf88db0...`). `adb install -r` → **`lastUpdateTime 2026-12-09 14:31:23`** (`apk-dates.txt`). `hcount.py`:
`build_handlers -> 379`.

`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `09-12-2026 14:21:28` and the same at
`09-12-2026 15:09:54`; `data/player.db.pre-w18-acc` copied first (same SHA-1; `mkprep.py` read the level-8
character from that copy, never from `data/player.db`); `find .stock data -name "*.db" -size 0` prints nothing.
Every adb, start and stop call ran under `timeout`; every listener was killed by pid (`stop.sh`); no launcher of
`startpid-*.txt` is alive and nothing listens on 8112. AVD `LOA_API30` on WHPX (emulator pid 29116) left running.
Rows ran 14:31-15:09.

Copies (`mkprep.py`, `mkprep2.py`, `.log`; `diamond` written before `vip_xp`, `vip_xp` last): `v0`, `v0x` (VIP 0,
`vip_xp` 12,000), `v1`, `v2`, `v4`, `v11`, `v12` (diamond 200,000), `v0z` (diamond 50) = run 31's `prep-w` (level
72) at the VIP and `vip_xp` = `VIP_EXP[vip-1]`; `l8` = the level-8 character; `l` = `prep-w`. One
`QA-DELETE-ME-*.txt` each (11 with the launcher's). Risk 2 seen in prep: lowering `v0z`'s diamond to 50 put
50,339 into `vip_xp` through the trigger before the prep reset it to 0 (`mkprep2.log`).

| Log | Copy | Rows |
|---|---|---|
| `server-v0` | `v0` | P1, P2, P4, P7, 3, 9a, 12 (Peak Shop path); `fc33.py` 6a, 9a, 10; `fcflip.py` 8 |
| `server-v0x` | `v0x` | P3, 2, 4, 5 (energy), (a) |
| `server-v2` | `v2` | 6 (`fc33.py` buy, claims in the client) |
| `server-v4` | `v4` | 5 (Deluxe banquet) |
| `server-v12` | `v12` | P2, 9b; `fc33.py` P6, 7, 9b second buy |
| `server-v0z`, `-v0z2` | `v0z` | 12, 11 (restart) |
| `server-l8` | `l8` | P1 at level 8 |

**Outcome: P1, P3, P4, P7 and rows 1-5, 9-12 PASS; P2 FAILS (finding 1), so P5 and P6 cannot be opened in the
client and rows 6-8 pass only on the server for the parts the client cannot reach (findings 1, 2). Server
`Traceback|ERROR` 0 in all 16 logs, no "no handler", no "undecodable"; logcat `FATAL` 0 in 37 captures; `LUA ERROR`
0 in every row capture, 1,300 in the four `ta-*` captures of investigation (a) (finding 3). 31 ids sent; without
an answer key `134_2001` (no Res by design), `150_2059`, `5_2039`.**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| P1 | VIP window | **PASS** | `v0`: the badge, "VIP Pack" and "Top Up" each open the privilege pages, no recharge list, no switch button; bar **0/18000**, "Top up 18000 … VIP1". `v0x` after the voucher: **21000/45000**, "Top up 24000 … VIP2" (patch 44). `l8` (level 8): the same window. The window opens on the VIP 12 page, not the player's. | `p1-v0-badge`, `p1-v0-topup2`, `p1-v0-vippack2`, `r4-vip1-page`, `p1-l8-badge` |
| P2 | Icons after login | **FAIL** (finding 1) | `v0`: `5_2046(16)` after QueryMyselfRes; the city shows **two "Launch Fund" icons and no flip icon**; both open the fund window. `v12`: **three "Launch Fund" icons**, no money cat. Same after a relaunch. | `p2-v0-city`, `p2-v0-relaunch-city`, `p2-v12-city`, `p5-icon1`, `p5-icon2` |
| P3 | Voucher crossing 18,000 | **PASS** | `v0x` (12,000): use → `VIP 0 -> 1 at vip_xp 21000`; logcat `vip_xp->changed > 21000`, `"vip" = 1`; the city badge reads **VIP 1** with no relaunch. | `r2-use-1s`, `p3-city-vip1`, `logcat-r2-use.txt` |
| P4 | Fund window | **PASS** (finding 2) | "29 Days 23 Hour 59 Pts left to buy. Permanent once purchased."; six rows Lv.10/25/35/45/55/65 with their drops. The Buy button is not on screen. | `p5-icon2`, `r6-fund-scrolled` |
| P5 | Flip window | **not reachable in the client** | No flip icon (P2). `fc33.py` `5_2895`: 12 `is_get` 0, 12 `show_prize` = six pairs (1210×6, 1120×100, 1130×12, 1220×2, 1600×80, 2500×2). | `fc33-v0-refusals.log` |
| P6 | Money cat window | **not reachable in the client** | No money cat icon (P2). `fc33.py` on `v12`: `times_limit 4`, `time_start` Mon 07-12 05:00, `time_end` Mon 14-12 05:00. | `fc33-v12-moneycat.log` |
| P7 | Weekly pack at VIP 0 | **PASS** | "VIP Weekly" → `5_2559` → `5_2560(8)`: VIP 12 Exclusive Pack (200 energy, 20 × 1130, 2,000,000 gold), "Now 58888", "VIP12+ only", countdown 4 d 14 h to Mon 05:00. | `p7-v0-weekly` |
| 1 | Server, APK | **PASS** | Export `4a88777a...`; 379 handlers; `patched` 57; `lastUpdateTime 2026-12-09 14:31:23`. | `hcount.log`, `build_assets.log`, `apk-dates.txt` |
| 2 | Voucher | **PASS** | Sign In day 9 → `(20, 30000154, 1)`; Bag → Consumables → "Top-Up Item 30" → Use → **"Used Successfully"**; `used 1x voucher 30000154 for 9000 VIP exp`; `dbdiff`: `vip_xp` 12000 → **21000**, voucher row gone, no diamonds. | `r2-signed`, `r2-voucher`, `r2-use-1s`, `dbdiff-r2.txt` |
| 3 | Spend → VIP exp | **PASS** (deviation 1) | `v0` store 1: Soul Stone for **280** at 14:41:20; the city poll at 14:41:46 pushes `vip_xp 280`; `dbdiff`: diamond 50389 → 50109, `vip_xp` 0 → 280. | `r3-bought`, `logcat-r3-poll.txt`, `dbdiff-r3.txt` |
| 4 | Value pack | **PASS** | `v0x` at VIP 1: page 1, Buy (1) → `bought the VIP 1 pack: drop 1601000 for 1 diamonds`; Rewards Blue Gear Chest 20, Large EXP Potion 10, 100000 gold (+ item 1200 ×10), "Sold"; `dbdiff`: gold +100,000, diamond −1, 90020000 +20, 1120 +10, 1200 +10, `vip_xp` +1, `vip_gift_flags2` 2. VIP 2 page → Buy → float **"VIP level too low"**, nothing sent. | `r4-buy-5s`, `r4-vip2-buy-1s`, `dbdiff-r4.txt` |
| 5 | Banquet and energy | **PASS** | `v4`: Host Banquet shows **Deluxe Banquet, Host, 4850**; Host → `5_2601` → Guild Invite (0/5), not sent. `v0x` (VIP 1): "Used Today 0/3"; three buys `1/3`, `2/3` (250 each), `3/3` (500). | `r5b-banquet`, `r5b-hosted`, `r5-energy-1`, `server-v0x.err.log` |
| 6 | Fund | **PASS on the server; the client part partly unreachable** (findings 1, 2) | VIP 0: the Buy button is off screen, so the `f00372` alert was not reached; `fc33.py` `5_2645` → **327951**. `v2`: `fc33.py` buy → `bought the launch fund for 10000 diamonds`, a second buy → 338031; in the client the six Claim buttons pay rows 0-5 exactly (e.g. row 0 `[(9,0,3000), (1,0,200000), (20,802000,10)]`, row 5 `ended True`). After closing, one "Launch Fund" icon goes; the second (finding 1's clone) stays. | `fc33-v0-refusals.log`, `fc33-v2-fundbuy.log`, `r6-claim1`, `r6-claim6`, `r6-city-after`, `server-v2.err.log` |
| 7 | Money cat | **PASS on the server; not reachable in the client** | `fc33.py` on `v12`: spin 1 costs **1888**, pays **2605**; spins 2-4 for 2888 / 5888 / 8888 pay 4418 / 8890 / 11465; the fifth → **327952**; `dbdiff`: `money_cat_times` 4. | `fc33-v12-moneycat.log`, `dbdiff-r7.txt` |
| 8 | Flip cards | **PASS on the server; not reachable in the client** | `fcflip.py` on `v0`: first card `is_get 2`, −600, nothing paid; its pair `is_get 1`, **1210 +6** (×1), `double_next` 1; the next flip's Res `next_double_reward 1`; a mismatch turns both down, nothing paid; the next match pays **1120 +200** (×2) and disarms; a matched card and the pending card → 338160; the pending card survives a new session's query (`is_get` 2); six refreshes at 1000 each, the seventh → **338161**. Every flip adds 600 to `vip_xp`. | `fc33-flip.log` |
| 9 | Weekly pack | **PASS** (deviation 2) | VIP 0: Buy is greyed and sends nothing (no float); `fc33.py` `5_2561` → **327951**. `v12`: "Spend 58888 Diamonds to claim the VIP12 rewards?" → OK → `bought the VIP 12 pack: drop 1600120 for 58888`; Rewards Stamina 200, 20 × 1130, 2,000,000 gold; `dbdiff`: energy 200 → 400 (over the cap), diamond −58,888. The window moves to VIP 13 (greyed); `fc33.py` second VIP 12 buy → **338014**. | `r9-v0-buy-1s`, `r9b-bought`, `r9b-second-1s`, `dbdiff-r9b.txt`, `fc33-v12-moneycat.log` |
| 10 | Closed ids | **PASS** | `fc33.py`: `5_2329`, `5_2643`, `5_2819`, `5_2905`, `5_2945` → **327974**; no Card Master or wheel icon in any city frame. | `fc33-v0-refusals.log`, `p2-v0-city` |
| 11 | Relaunch, restart, greps | **PASS** | `v0z`: force-stop, listener killed, restart (`server-v0z2`), relaunch (no `created character`); `dbdiff-r11.txt`: **`players.energy_at` and the training timer only**. Greps and unanswered ids as above. | `dbdiff-r11.txt`, `unans-33.txt` |
| 12 | Top-up prompt | **PASS** | `v0z` (50 diamonds): Peak Shop → Refresh (free) → Refresh → "Spend 100 Diamonds" → OK → "Commander, you don't have enough Diamonds." **[Top Up]** → the view-only VIP window (0/18000, no recharge list, no switch). | `r12-recharge-alert`, `r12-topup-vipwin` |

Findings (no repo code was changed):

1. **A `5_2046` push of a function that is not yet a button clones the launch-fund icon.** Stock
   `GameActivityBtnPanel:addBtnById` (`mainUI/GameActivityBtnPanel.lua:821-852`) appends the id to `functionAry` and
   `btnNameAry` but not to `btnFileNameAry`, then calls `addBtn()` with no index, which builds the button from the
   **last** `btnFileNameAry` entry (`:738-749`): the image and the `funId` of the launch fund (70010, added at
   `:668-671`). So 90270 (flip) and 90060 (money cat) each add a second "Launch Fund" icon that opens the fund.
   `addFlopFuns` is commented out at `:247`, so the panel never builds the flip button at construction either. The
   plan's P2 fallback (queue 5_2046 from `query_myself`) would hit the same path. A working route needs a client
   patch (for example `addBtnById` calling the stock `addBtn2(funId)`, `:764-782`, which builds from `funId`).
2. **The launch fund's Buy button is off screen** in English: `OpenFundUI.lua:88` places it 100 px right of the
   long `txt1` line ("Total top-up of 30 reached. Spend 10000 Diamonds to buy the Launch…"), past the 2148-px
   viewport. The `f00372` alert (VIP < 2) and the buy itself are unreachable by tap.
3. **(a) `TaskBaseCell.lua:211` reproduced.** On `v0x`, every **single** Claimable tap on an **Achievements** row
   (10270, 10280, 10430) raises `TaskBaseCell.lua:211: attempt to index field 'btn' (a nil value)` and keeps
   raising on every redraw while the window is open (83, 944, 178, 95 errors in `logcat-ta-{burst1,reopen,single,
   single2}.txt`); a daily-quest claim (10580) and claim-all (run 32) raise none. The server answers each with
   `5_2242 {entry, status 0}` after its `5_2008` pushes (`claimed event 10270: [(20, 1110, 3)]`). The client's
   `getTaskRewardReceiveHdr` (`newtask/NewTaskUICtr.lua:290-296`) removes the entry from `g_roleData.events`, then
   the achievement list rebuilds a cell for it (`MMTaskListView.lua:29` → `TaskBaseCell` ctor `:37`):
   `g_roleData:getTaskData(entry)` is nil, so `:166-171` returns before `self.btn` exists ("entry 的任务为空<<10270")
   and `addListener` (`:209-211`) indexes nil. Likely the achievement panel's show list (`TaskBasePanel.lua:238-255`,
   `createShowListData(self.thisKindTable)`) still holds the claimed entry. A client-side defect on the claim path;
   whether the stock server avoided it with a different push order is not known. Not fixed.
4. The VIP window opens on the VIP 12 page for every caller (cosmetic).

Deviations: (1) Row 3 bought a 280-diamond item (no 175 offer in that store-1 roll). (2) Row 9's VIP-0 refusal
and second buy, row 6's buy and VIP-0 refusal, rows 7 and 8 and P5/P6's data ran through `fc33.py` / `fcflip.py`
(findings 1-2). (3) Row 4 and row 5's energy buys used `v0x` (VIP 1 after its voucher), not `v1`; `v1` and `v11`
were prepared and not served. (4) Row 8's "a refresh keeps the buff" was not shown: `double_next` was 0 at the
refreshes. (5) Row 5's Deluxe banquet stopped at the Guild Invite step (no invite sent).

Files (all in `C:/tmp/loa-run33/`): copies, `db-before-*`, `db-after-*`, `QA-DELETE-ME-*.txt` (11);
`server-*.{err,out}.log` (16), `logcat-*.txt` (37), `startpid-*.txt`, `sha1-{before,after}.txt`,
`apk-{dates,sha}.txt`, `export-sha.txt`, `hcount.log`, `mkprep{,2}.log`, `build_assets.log`, `gradle.log`,
`test_build_assets.log`, `dbdiff-{r2,r3,r4,r5,r6-buy,r6-claims,r7,r9b,r11}.txt`, `fc33-*.log`,
`client-errors.log`, `unans-33.txt`; `run32-installed.apk`. Helpers as run 32 with paths changed, new
`mkprep{,2}.py`, `srv/acc_33.py`, `srv/fc33.py`, `srv/fcflip.py`. Frames: `C:/tmp/loa-run33/frames/` (36 kept).

### Run 34 (09-12-2026): the run-33 client fixes (patches 47-49, the fund price line) and the peak ladder (run 32 row 13)

Server: **`d45333a`** (`plan-b2-wave18`: the peak ladder fix, merge `6c09268`, O-W18-14; patches 47-49 `adc9758`,
`ba667d3`, `df30ba2`; the fund line `ff7566f`; 379 handlers), exported with `git archive d45333a` into
`C:/tmp/loa-run34/srv/` (`export-sha.txt` `d45333a3c17038c3fc1e6afa963589693aa70687`), plain `.stock` copy (12296 files,
no reparse point). Launcher `srv/acc_34.py` (run 33's, guard `C:/tmp/loa-run34/`). No repo code changed. No
server-only check was needed: every row ran in the client.

**Build** (main tree): `data/en` backed up to `C:/tmp/loa-run34/data-en-backup/` (594 files); `py -3.14 -m
localise.write` ("split/*.db: 360890 cells in English, 0 left"; `data/player.db` SHA-1 the same before and after):
only `Language_en.lua` differs from the backup, **`f00371 = "Top-up 30: buy for %d Diamonds"`**.
`client.build_assets`: **`patched` 60** (`build_assets.log`). `pytest -q tests/test_build_assets.py
tests/test_localise*.py --basetemp=C:/tmp/pytest-loa-w18-c2b`: **177 passed in 96.35s** (`test_c2b.log`). Gradle
`BUILD SUCCESSFUL in 3m 24s`; APK SHA-1 `39e360f0...`; run 33's APK kept as `run33-installed.apk` (`dfa1d60d...`);
`adb install -r` → **`lastUpdateTime 2026-12-09 15:37:09`**; `hcount.py` 379.

`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `09-12-2026 15:29:46` and the same at
`09-12-2026 16:04:12`; `data/player.db.pre-w18-acc2` copied first (same SHA-1); `find .stock data -name "*.db"
-size 0` prints nothing. Every adb, start and stop call under `timeout`; listeners killed by pid, no launcher of
`startpid-*.txt` alive, nothing on 8112. Emulator pid 29116 left running. Rows ran 15:38-16:04.

Copies (`mkprep.py`, `mkprep.log`; run 33's recipe, sources only read): `v0`, `v0x`, `v1`, `v2`, `v12`, `l8`, `v0z`
(diamond 50, `vip_xp` reset to 0 after), `pj` (run 32's peak copy recipe: `prep-w` + a joined `magic` row of
edition 2026-12-12 with run 26a's line-up). One `QA-DELETE-ME-*.txt` each (12 with the launcher's). Logs:
`server-v0`, `-v12`, `-v2`, `-v0x`, `-v0x-lunch` (Thu 10-12 12:30), `-l8`, `-v1`, `-v0z`, `-v0z2`, `-pj` (Sat 12-12
18:10).

**Outcome: every row PASS. Server `Traceback|ERROR` 0 in all 20 logs, no "no handler", no "undecodable"; logcat
`LUA ERROR` 0 and `FATAL` 0 in all 27 captures; 31 ids sent, without an answer key `150_2059`, `5_2039`.**

| Fix | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 47 | P2 icons | **PASS** | `v0`: one "Launch Fund" icon and an **"Angel Card Flip"** icon; `v12`: plus **"Diamond Slots"** (the money cat). No clone. | `p47-v0-city`, `p47-v12-city` |
| 47 | Flip in the client | **PASS** | Icon → `5_2895` → `5_2896(142)`, 12 face-down cards and the six prizes. A "Flip the card?" confirm on the first tap (ticked "Don't show again this session"). Card 1 face up, nothing paid; card 10 → match ×1, Rewards **Large EXP Potion 100**, "Next reward doubled" lights (Activate) on the next flip; cards 4, 5 → miss, both turn down, the buff stays; 4, 6 → **×2: Rune Crystal (M) 12**, the buff goes out; 2, 3 → match ×1 re-arms; card 7 left pending, the window closed and reopened: **card 7 still face up**, the buff still lit; Refresh (1000) → a new face-down deal, "Attempts Left: 5", **the buff still lit**. Server: `armed 0 -> 1`, `1 -> 1` (miss), `1 -> 0` (×2), `refreshed ... for 1000 diamonds (1/6 today)`; `dbdiff-flip.txt`: diamond 50389 → 43989 (9 flips × 600 + 1000), 1120 +100, 1210 +12, 1130 +12. | `flip-open`, `flip-1-pending`, `flip-2-match1`, `flip-3-pending-buff`, `flip-4-miss-4s`, `flip-5-match2`, `flip-7-reopen`, `flip-9-refreshed`, `dbdiff-flip.txt` |
| 47 | Money cat in the client | **PASS** | "Diamond Slots" → `5_2807` → `5_2808(16)`: Event Time Left 4 Days 13:15, Cost 1888, Up to 6888, Attempts 4/4. Shake → `5_2809`: Rewards **2492 Diamonds**, server `spun the money cat 1/4 for 1888 diamonds: 2492`; header 200000 → 200604; next cost 2888, 3/4. | `cat-open`, `cat-spun` |
| 47 | Fund icon after the last claim | **PASS** | `v2`, after the sixth claim (`ended True`) and closing: the fund icon is gone, "Angel Card Flip" stays, **no clone**. | `fund-city-after` |
| f00371 | Fund window | **PASS** | "Top-up 30: buy for 10000 Diamonds" and a **Buy** button on screen. `v0` (VIP 0): Buy → "Requires a total top-up of 30. Go to Top-Up?" (`f00372`), nothing sent. `v2`: Buy → "Spend 10000 Diamonds to buy the Launch Fund?" → OK → `5_2645`, `bought the launch fund for 10000 diamonds (VIP 2, vip_xp 55000 …)`, "已购买" stamp; Claim row Lv.10 → Rewards 3000 diamonds, 200000 gold, 10 soul stones; then all six. | `fund-v0`, `fund-v0-buy`, `fund-v2-buyask`, `fund-v2-bought`, `fund-claim1` |
| 48 | Achievement claims | **PASS** | `v0x` Achievements, single Claimable taps: 10270 → the row becomes **"Recruitment Drive / Own 6 Heroes"** (10280), the two other rows stay; 10280 → "Own 7 Heroes"; 10430 → "Thriving Growth / Lv. 15". `LUA ERROR` 0 in each capture. Claim-all → `claimed events [10290, 10440, 14050, 21000, 41000]`, Rewards panel, 0 errors. Daily claim at Thu 12:30: Deluxe Lunch → `claimed event 10580`, the row leaves, 0 errors. | `ach-0` … `ach-4-claimall`, `daily-0`, `daily-1`, `logcat-ach-*.txt`, `logcat-daily.txt` |
| 49 | VIP window page | **PASS** | VIP 0 opens on **VIP 1** (`v0` badge, `l8` badge, `v0z` Peak Shop → short of diamonds → Top Up); VIP 1 (`v1`) on VIP 1 (18000/45000); VIP 12 (`v12`) on **VIP 12** (1018888/1170000); the weekly pack window still shows VIP 12. | `p49-v0-badge`, `sheet-p49-l8-v1`, `p49-v0z-topup`, `sheet-p49-v12` |
| O-W18-14 | Peak (run 32 row 13) | **PASS** | `pj` at Sat 12-12 18:10: `formed: 128 entrants, joined True, group rank 2`; the Lower bracket lists **stefan** against Angelina 1087, with **Cheer** and **Formation** buttons, "Top 16 20:00"; Group tab: wins 3:0, 3:0, 3:0, 3:0, 2:1 …, **"Overall Rank 9 (Top 32 advance…)"**. `magicrank.py`: player score **260**, 32nd **247**, 33rd 246, top 275; matchup window shows own teams **39082 / 39214 / 34109** (opponent hidden "?" before the round; stored Angelina 34538 / 40329 / 35078 = 109945 against the player's 112411). Qualifier totals 97569-116725; 125 of 127 bots total less than the player (finding 1). | `peak-01`, `peak-02-group`, `peak-03-match`, `peak-magicrank.txt` |
| — | Regression | **PASS** | `v0z`: force-stop, listener killed, restart, relaunch (no `created character`); `dbdiff-restart.txt`: **`players.energy_at` and the training timer only**. Greps and unanswered ids as above. | `dbdiff-restart.txt`, `unans-34.txt` |

Findings: (1) After O-W18-14 the level-72 copy is stronger than 125 of the 127 bots in total team power and places 9th;
the knock-out is reachable as intended, and the field may now be on the easy side (not a defect; the owner's call).
(2) The flip window asks "Flip the card?" on the first flip of a session (stock confirm, tickable).

Deviations: (1) The daily-claim re-check ran on `v0x` at Thu 10-12 12:30 (`server-v0x-lunch`), because no daily task
was claimable at the real 15:51. (2) The client shows no opponent power before a knock-out round ("?"); the bot team
powers are the stored ones (`peak-magicrank.txt`).

Files (all in `C:/tmp/loa-run34/`): copies, `db-before-*`, `db-after-*`, `QA-DELETE-ME-*.txt` (12),
`server-*.{err,out}.log` (20), `logcat-*.txt` (27), `startpid-*.txt`, `sha1-{before,after}.txt`, `apk-{dates,sha}.txt`,
`export-sha.txt`, `hcount.log`, `mkprep.log`, `localise-write.log`, `build_assets.log`, `gradle.log`, `test_c2b.log`,
`dbdiff-{flip,restart}.txt`, `peak-magicrank.txt`, `unans-34.txt`, `data-en-backup/`, `run33-installed.apk`. Helpers
as run 33, new `flipxy.sh`, `srv/acc_34.py`. Frames: `C:/tmp/loa-run34/frames/` (33 kept).

### Run 35a (09-12-2026): keep the merchant, mystic divination and the weekly bits above VIP 12 (Plan B2 Wave 19 Phase A, P1-P3)

Server: `git archive 9f05a99` into `C:/tmp/loa-run35a/srv/` (`export-sha.txt`), plain `.stock` copy, launcher
`srv/probe_35a.py` (every monkeypatch lives there; no repo code changed). Client: run 34's install unchanged
(`lastUpdateTime 2026-12-09 15:37:09`). Copies by `mkprep.py` from run 31's `prep-w` (read only, SHA-1 `19e887e5…`
before and after): `p1a`/`p1b` VIP 14, diamond 20,000, `mystery_energy` 599, no store-2 row; `p2a` VIP 7; `p2b`
VIP 21 + 3 × item 98; `p3` VIP 13 with weekly bits 12 and 13 set for this week. `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at the start (17:21:24) and the end; no empty `.db`. Rows ran 17:21-17:54.

| # | Probe | Result | What I saw | Evidence |
|---|---|---|---|---|
| P1a | Keep the merchant, no push after the Res | (a) **PASS**, (b) **the shop does not open** | Death Mine sweep ×1 → merchant (stay 120 in the launcher), stay ends un-met, the 神秘商人 sign → PurchasePanel **"congratulations on reaching VIP14 … Cost 6880 Unlock the Mystic Merchant permanently"** → Activate Now → `5_2134` status 0. Tapping the merchant sends `5_2129`, gets a full `5_2130` (stay 0), and the client logs `see then mystery stay<<120`: it keeps the expired stay and opens nothing. LUA ERROR 0. | `p1a-14-purchase-panel`, `p1a-16-activated-8s`, `p1a-20-tap-merchant`, `logcat-p1a-*.txt` |
| P1b | The same with `5_2020 {stay_time 0, onEnergyCost false}` pushed after the Res | **PASS** | The push arrives 0.4 s after `5_2134`; the tap logs `see then mystery stay<<0` and 神秘商店 opens (8 goods, "Next auto-refresh: Today 21:00"). One walk-in, not doubled. Cosmetic: the push snaps the merchant to `MysteryPos[2]` mid-walk, so she and the stall end centre-stage behind the heroes. LUA ERROR 0. | `p1b-7-purchase-panel`, `sheet-p1b-walk`, `p1b-11-tap-merchant`, `logcat-p1b-*.txt` |
| P2a | Divination, stock server, VIP 7 | **card 3 visible, its back crashes** | Card 3 (神秘占卜, 1 × item 98) shows at VIP 7 and flips to an empty back after 1 `LUA ERROR`: `MMHeroItem.lua:223: attempt to index field 'starPanel' (a nil value)` via `TavernCoins.addHeroCoins`, because the stock server sends `todays` empty and `week` 0. No `5_2123` is ever sent. | `p2a-card3-tap`, `logcat-p2a-card3.txt` (line 191) |
| P2b | Divination, wrapped Res, VIP 21 + 3 tickets | **PASS** | `5_2122` with `todays [100000, 200000, 103000]`, `week 300000`: "Today's Highlights" (one hero) and "Today's Hot Picks" (three). A canned six-entry `5_2124` deals **six** cards with Flip All, plays the new-hero reveal and lists all six. LUA ERROR 0. | `p2b-2-card3-back`, `p2b-8-flipped`, `p2b-10-cards`, `logcat-p2b-*.txt` |
| P3 | Weekly pack bits 12 and 13 | **PASS** | VIP 12 and VIP 13 show a greyed "Purchased" on the first open and after close and reopen; VIP 14 shows Buy. No patch 50. | `frames/sheet-p3`, `p3-2-vip13`, `p3-4-reopen13`, `logcat-p3-*.txt` |

Answers for Phase B: build the merchant with the push (variant B); `todays` must carry three hero entry ids and `week`
one, at every VIP; the six-prize `GachaRes` plays as is; no client patch for the weekly bits (O-W19-9 closes the TODO
item, O-W19-11 keeps run 34's APK). Unanswered ids: `134_2001` (one-way), `150_2059`, `5_2039`.

Deviations: (1) the launcher's `mystery.is_permanent` flips from False to True when `5_2133` is answered, so the
post-purchase `5_2129` is not refused as "gone"; (2) one Death Mine sweep instead of a stage; (3) the arrival dialog on
the adventure map was dismissed with a tap at (1700, 900); (4) P1b ran on the same device after P1a, with the
merchant's `CCUserDefault` flags carried over. Not verified: the hero tip popups (no frame caught); P2 below VIP 21
with a ticket in the bag; P1 after a relogin; the real 6,880 charge (the launcher's Res was canned).

Files (all in `C:/tmp/loa-run35a/`): `record-35a.md`, `srv/probe_35a.py`, `mkprep.py` + `.log`, `server-p{1a,1b,2a,2b,3}`
logs, `logcat-*.txt`, frames, `client-errors.log`, `sha1-before.txt`, `export-sha.txt`, `apk-dates.txt`,
`QA-DELETE-ME-*.txt` (6).

### Run 35 (10-12-2026): Wave 19 nobility 6/7, keep the merchant, mystic divination, peak header and the weekly bits (ACC-W19, rows 1-11)

Server: **`9ac3a91`** (`plan-b2-wave19` after C1: B1-B5 merged, `5_2133` registered; 380 handlers), exported with
`git archive 9ac3a91` into `C:/tmp/loa-run35/srv/` (`export-sha.txt` `9ac3a914f25948f629e48ba61e2f78d06e51c190`),
plain `.stock` copy (`robocopy /E`, 493 MB, no reparse point under `C:/tmp/loa-run35`). `settings.toml` as run 34
with paths moved. Launcher `srv/acc_35.py` (run 34's, guard `C:/tmp/loa-run35/`, optional clock, new flag `crit1`
that sets `buy._roll` to +inf so every gold crit is 1). Server-only checks used `srv/fc35.py` (run 34's `fc34.py`,
app force-stopped). No repo code changed.

**No APK** (O-W19-11): `PATCHES` unchanged since run 34 (`git diff d45333a 9ac3a91 -- client/build_assets.py`
empty, `len(PATCHES)` **60**, `patches.txt`); run 34's install stays, **`lastUpdateTime 2026-12-09 15:37:09`**
(`apk-dates.txt`). `hcount.py`: **`build_handlers -> 380`**.

`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `10-12-2026 10:55:00` and the same at
`10-12-2026 12:08:09`; `data/player.db.pre-w19-acc` copied first (same SHA-1); `find .stock data -name "*.db"
-size 0` prints nothing. Every adb, start and stop call under `timeout`; listeners killed by pid, nothing on 8112 at
the end. Emulator pid 29116 left running. Rows ran 11:17-12:08.

Copies (`mkprep.py`, `mkprep2.py`, `.log`; run 31's `prep-w`, SHA-1 `19e887e5…` before and after, only read;
`diamond` written before `vip_xp`): `n11v1`, `n11v4`, `n12v1`, `n12v5` (nobility 11/12 at VIP 1/4/1/5), `v13` (VIP 13,
diamond 200,000, weekly bits 12-13 of week 2026-12-07), `v14m` (VIP 14, diamond 20,000, run 35a's merchant recipe,
`mystery_bought` 0), `v14p` (`v14m` with diamond 100), `v7`, `v7t` (VIP 7 + 1 × item 98, deviation 3), `v21t` (VIP 21,
2 × item 98, diamond 20,000), `v21z` (VIP 21, no ticket), `pj` (run 34's peak recipe), `v0z` (diamond 50), `l`
(hcount scratch source). One `QA-DELETE-ME-*.txt` each (14).

| Log | Copy | Rows |
|---|---|---|
| `server-n11v1`, `-n11v4` | `n11v1`, `n11v4` | 2 |
| `server-n12v1` (flag `crit1`), `-n12v5` | `n12v1`, `n12v5` | 3 (`fc35.py` multi-buy on `n12v5`) |
| `server-v14m`, `-v14m-1240` (Thu 10-12 12:40) | `v14m` | 4; `fc35.py` second `5_2133` |
| `server-v13`, `-v14p` | `v13`, `v14p` | 5 (`fc35.py`), 10 |
| `server-v7`, `-v7t` | `v7`, `v7t` | 6; `fc35.py` draw at VIP 7 |
| `server-v21t`, `-v21z` | `v21t`, `v21z` | 7, 8 |
| `server-pj` (Sat 12-12 18:10), `-pj2` (Sat 12-12 20:05) | `pj` | 9 |
| `server-v0z`, `-v0z2` | `v0z` | 11 |

**Outcome: rows 1-8, 10 and 11 PASS; row 9 FAILS (finding 1). Server `Traceback|ERROR` 0 in all 16 logs, no "no
handler", no "undecodable"; logcat `LUA ERROR` 0 and `FATAL` 0 in all 21 captures; 32 ids sent, without an answer key
`150_2059`, `5_2039` (`unans-35.txt`).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server, APK | **PASS** | Export `9ac3a914…`; 380 handlers; `patched` 60 unchanged; `lastUpdateTime 2026-12-09 15:37:09`. | `export-sha.txt`, `hcount.log`, `patches.txt`, `apk-dates.txt` |
| 2 | Nobility 6, energy | **PASS** | `n11v1`: Buy Stamina "250 → **170**" in green; OK → `bought 170 energy for 250 diamonds (1/3 today)`; the dialog re-renders "Used Today 1/3", **150** in white; `dbdiff`: energy 200 → 370, diamond −250. `n11v4`: float **"Obtained 170 Stamina"**, the second offer 170 green, bought (2/4), the third "500 → 150" white; energy 200 → 540. | `r2-n11v1-ask`, `r2-n11v1-ask2`, `sheet-r2-n11v4`, `r2-n11v4-ask3`, `dbdiff-r2-n11v{1,4}.txt` |
| 3 | Nobility 7, gold | **PASS** (deviation 1) | `n12v1` (crit 1): Midas Touch "50 → **109560**" green; Use → `[109560] crit [1] (1/5)`, header 21,039,927 → 21,149,487; the next preview **83901** white, bought `[83901] crit [1]`; `dbdiff` gold +193,461. `n12v5`: the preview 109560 green, no multi-buy button at VIP 5; `fc35.py` `5_2143 {use_times 4}` → `[109560, 125852, 90989, 192754] crit [1, 1, 1, 2]`; `goldcheck.py`: n 1-2 bonused (+36520, +41951), n 3-4 not, Σ **519155** = `dbdiff` gold +519,155. The client's multi-buy formula gives 422,777 against 422,778 paid at crit 1 (1 gold, O-W19-1). | `sheet-r3-n12v1`, `r3-n12v1-second`, `dbdiff-r3-n12v1.txt`, `fc35-r3-n12v5.log`, `goldcheck-r3.txt`, `dbdiff-r3-n12v5.txt` |
| 4 | Keep the merchant | **PASS** (deviation 2, finding 2) | `v14m`: Death Mine sweep ×1 → `appeared … after 605 energy (stay 3600)`; restart at 12:40 → `left player 1`; the 神秘商人 sign → **"congratulations on reaching VIP14 … Cost 6880 Unlock the Mystic Merchant permanently"** → Activate Now → `bought the mystery merchant for 6880 diamonds (VIP 14 xp 1338880)`, `5_2134` then `5_2020` (167 bytes); `dbdiff`: diamond 20,000 → 13,120, `vip_xp` +6,880, `mystery_bought` 0 → 1, `mystery_appear` set. One walk-in, she ends centre-stage (run 35a's cosmetic); the tap opens 神秘商店 (8 goods). Relaunch: `still in town … 5_2020 re-sent`, she stands at the right, the tap logs `stay<<0` and the shop opens. `fc35.py` second `5_2133` → **329987** ("already bought"), nothing written. | `r4-purchase-panel`, `sheet-r4-walk`, `r4-shop`, `r4-relaunch-1-city`, `r4-relaunch-shop`, `dbdiff-r4-buy.txt`, `fc35-r4-v14m-second.log`, `dbdiff-r4-fc.txt` |
| 5 | Merchant refusals | **PASS** | `fc35.py` `5_2133`: `v13` → **327951** (`VIP 13 < 14`); `v14p` → **327938** (`diamond 100 < 6880`), `dbdiff`: login rollovers only, no diamond or `mystery_bought` change. | `fc35-r5-v13.log`, `fc35-r5-v14p.log`, `dbdiff-r5-v14p.txt` |
| 6 | Divination card at VIP 7 | **PASS** (deviation 3) | `v7`: card 3's back shows "Today's Highlights" (Greatswordsman) and "Today's Hot Picks" (three heroes); a **long press** shows the tip (Greatswordsman, Mermaid; `5_2139` → `5_2140`); Summon with no ticket opens the ticket buy panel. `v7t` (1 ticket): `5_2121` → `5_2122(81)`, Summon → **"Unlocks at VIP21"**, nothing sent; `fc35.py` `5_2123 {3000000}` → **327951** (`VIP 7 < 21`). LUA ERROR 0. | `sheet-r6`, `sheet-r6-v7t`, `logcat-r6-v7t-*.txt`, `fc35-r6-v7t.log` |
| 7 | Draws at VIP 21 | **PASS** | `v21t`: Summon → six cards, Flip All, six prizes listed (2 × Soul Stone (Mermaid), Medium EXP Potion 10, Ruby, Frostwolf Helm, Mithril Ingot); `itemdiff`: 98 −1, 106000 +4, 1110 +10, 40110, 1020, 1030 +1, exactly the logged six; `todays` = `[106000, 100000, 310000]` (Mermaid is slot 1, its soul stone is item 106000). Again → 98 1 → 0, 310000 +3 (slot 3). A third Again sends `5_2123` → `5_2124` **status 327942** (`1 x item 98, has 0`); the server had pushed 98 → 0 in `5_2008` ident 4 before it. No diamond, no `vip_xp`. | `sheet-r7-draw`, `r7-flipped2`, `r7-again2`, `itemdiff-r7-draw{1,2}.txt`, `todays-r7.txt`, `logcat-r7-again3.txt` |
| 8 | Ticket purchase | **PASS** | `v21z`: Summon → "Mystic Divination Ticket, Owned 0 pcs … Buy 1 pcs 5888" → Confirm → `bought 1x 98 for 5888 diamonds`; `itemdiff`: 98 +1, diamond −5,888, **`vip_xp` +5,888**; Summon → six prizes (Soul Stone (Rose Knight) ×3, (Amazon Huntress) ×2, …), 98 −1. | `r8-buypanel`, `r8-bought`, `r8-drawn`, `itemdiff-r8-{buy,draw}.txt` |
| 9 | Peak report header | **FAIL** (finding 1) | `pj` at Sat 18:10: `formed: 128 entrants, joined True, group rank 2`, bracket position 17, stored power `[39084, 39217, 34110]`. Server stopped; hero 300000 (team 3) raised from level 1 to 72 in the copy: live `[39084, 39217, 39619]`. At Sat 20:05: `1 knock-out rounds … final rank 32` (lost 1:2 to Angelina 1087). The match view (`153_2020`) shows stefan's teams **39082 / 39214 / 39618**; team 3's report (`211_2252`) carries **`fightAbility` 34110**. Header ≠ match view for team 3. | `r9-peak`, `r9-match`, `sheet-r9-report`, `peak-header.txt`, `pjpower-{formed,boost}.txt`, `logcat-r9-{matchview,report}.txt` |
| 10 | Weekly bits above 12 | **PASS** | `v13`: VIP Weekly → VIP 12 "Purchased", VIP 13 "Purchased", VIP 14 "Buy" ("VIP14+ only" in red); close and reopen (second `5_2560(9)`) → VIP 13 still "Purchased". | `sheet-r10`, `logcat-r10-v13.txt` |
| 11 | Relaunch, restart, greps | **PASS** | `v0z`: force-stop, listener killed, restart (`server-v0z2`), relaunch (no `created character`); `dbdiff-restart.txt`: **`players.energy_at` and the training timer only**. Greps and unanswered ids as above. | `dbdiff-restart.txt`, `unans-35.txt` |

Findings (no repo code was changed):

1. **Row 9: the knock-out match view and the report header disagree when the line-up got stronger after
   formation.** The report's `fightAbility` is the capped `me["power"][k]` (O-W19-10, `magic.py:564` in
   `save_bouts`), 34110 for team 3. The match view sums the unit rows that `_resolve_ko` stores in `rec["units"]`
   (`_strip(mine)["teams"]`, the live units, uncapped): `peak-header.txt` gives `[39082, 39214, 39618]`, exactly what
   the screen shows. With no change after formation the two agree within rounding (run 34: 39082 against a stored
   39084). Fix sites to choose from: store unit rows scaled to the capped power, or put the live power in the header
   (the plan's alternative for O-W19-10).
2. **Row 4: the first Activate Now tap's `5_2133` was lost.** The client sent it at 11:34:42.393 and logged
   `onDisconnected … 10.0.2.2:8112` 34 ms later, then reconnected and logged in again (server: new connections at
   12:41:21 and 12:41:45 shifted, no `5_2133` line, no error, no "connection closed"). The second tap was answered.
   Both happened on the shifted clock (offset 4023 s); not reproduced, cause unknown.
3. The divination result screen's Again sent `5_2123` with no ticket in the bag, after the server had pushed
   98 → 0; the card's Summon button checks the bag first (`TavernFace.lua:217-237`), the Again path was not traced.
   The server's 327942 is the guard there; no float was caught.
4. Hero tips on card 3 open on a long press, not a tap (answers run 35a's open tip question).

Deviations: (1) Row 3's multi-buy ran through `fc35.py`: the client offers continuous 点金 only from `vip_info` 20000's
first VIP with 1 (VIP 11, `DigUI.lua:198-213`), so `n12v5` (VIP 5) has single buys only. (2) Row 4's stay was the stock
3,600 s; it was ended by restarting the server at Thu 10-12 12:40 (shifted), not by waiting. After the sweep the
adventure-map stage panel did not respond to taps or Back (no error), so the relaunch at 12:40 also cleared it.
(3) Row 6's "VIP21" popup needs a ticket in the bag (`TavernFace.lua:217-247`: no ticket opens the buy panel first),
so `v7t` (VIP 7 + 1 × item 98) was added. `v7`'s card-3 logcat was cleared before it was saved; card 3 was re-captured
on `v7t` (`logcat-r6-v7t-card3.txt`, LUA ERROR 0). (4) Row 5's "`v14m` with 100 diamonds" is a separate copy `v14p`.
(5) Row 9's stronger line-up was made by raising hero 300000's level in the copy between the two server runs.
(6) `login.sh`'s second tap (1600, 990) was dropped: it opened the guild map in this build.

Files (all in `C:/tmp/loa-run35/`): copies, `db-before-*`, `db-after-*`, `db-pj-formed.db`, `QA-DELETE-ME-*.txt`
(14); `server-*.{err,out}.log` (16), `logcat-*.txt` (21), `startpid-*.txt`, `sha1-{before,after}.txt`,
`apk-dates.txt`, `patches.txt`, `export-sha.txt`, `hcount.log`, `mkprep{,2}.log`, `dbdiff-*.txt`, `itemdiff-*.txt`,
`fc35-*.log`, `goldcheck-r3.txt`, `todays-r7.txt`, `pjpower-*.txt`, `peak-header.txt`, `unans-35.txt`. Helpers as run
34 with paths changed, new `mkprep{,2}.py`, `goldcheck.py`, `itemdiff.py`, `pjpower.py`, `peakheader.py`,
`srv/acc_35.py`, `srv/fc35.py`. Frames: `C:/tmp/loa-run35/frames/` (28 kept).

### Run 35b (10-12-2026): run 35 row 9 recheck, peak match view after the unit-row fix

Server: **`6251af1`** (`plan-b2-wave19`: `fix(server): peak report unit rows sum to the power the knock-out was
decided on`; a capped team's stored unit rows are cut in `_resolve_ko` so they sum to `min(live, frozen)`, never
scaled up; bots untouched), exported with `git archive 6251af1` into `C:/tmp/loa-run35b/srv/`
(`export-sha.txt` `6251af19bec9522cb10641e5f0147ed47c3847a1`), plain `.stock` copy (`robocopy /E`, 493 MB, no
reparse point). Launcher `srv/acc_35b.py` (run 35's, guard `C:/tmp/loa-run35b/`); helpers as run 35 with paths
changed. No APK (`lastUpdateTime 2026-12-09 15:37:09`). `data/player.db` SHA-1
`62c197ee07fa3e8c752e02c9ba58218373d1b049` at 13:00:55 and at 14:06:12. Emulator pid 29116 left running, app
force-stopped at the end, listener 29720 killed by pid, nothing on 8112.

Copy: `pj.db` = run 35's `db-pj-formed.db` (SHA-1 `f541ff48…`, read only, `snap.py` backup); `pjpower.py`: stored
`[39084, 39217, 34110]`, live equal; `boost` (hero 300000 level 1 → 72): live `[39084, 39217, 39619]`, capped
`[39084, 39217, 34110]`, as run 35. One server run, `server-pj` at Sat 12-12 20:05 (shifted):
`1 knock-out rounds, final due, final rank 32`.

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 9 | Peak report header | **PASS** | Arena → Cross-Server Peak Battle → the stefan/Angelina 1087 magnifier: `153_2019` → `153_2020(1570)`; lost 1:2 as in run 35. stefan's teams read **39082 / 39214 / 34110** (run 35: 39618 for team 3). Team 3's replay → `211_2251` → `211_2252`; `peak-header.txt`: `rec.power [39084, 39217, 34110]`, unit-row sums **`[39082, 39214, 34110]`**, report 59 `fightAbility` **34110**. Teams 1-2 were not capped and keep run 35's 2-3 point rounding gap (the rows are never scaled up). | `r9-peak`, `r9-match`, `r9-report-4s`, `peak-header.txt`, `pjpower-{formed,boost}.txt`, `logcat-r9-{matchview,report}.txt` |

Server `Traceback|ERROR` 0 in `server-pj.{err,out}.log`; logcat `LUA ERROR` 0 and `FATAL` 0 in both captures.
Run 35 finding 1 is fixed for the capped team. Not changed: the bot side's view and header differ by up to 2
(34536 / 34538, 35076 / 35078), the per-unit rounding of `fit_bots`, present since run 34.

Files (all in `C:/tmp/loa-run35b/`): `pj.db`, `db-before-pj.db`, `QA-DELETE-ME-pj.txt`, `server-pj.{err,out}.log`,
`startpid-server-pj.txt`, `logcat-r9-{matchview,report}.txt`, `sha1-{before,after}.txt`, `apk-dates.txt`,
`export-sha.txt`, `pjpower-{formed,boost}.txt`, `peak-header.txt`. Frames: `C:/tmp/loa-run35b/frames/` (3 kept).

### Run 36a (10-12-2026): the wonderful activity, Card Master, the two wheels and first recharge (Plan B2 Wave 20 Phase A, P1-P4)

- Date: 10-12-2026, 15:36-16:16 local (rows 15:42-16:15). Plan: `docs/superpowers/plans/2026-12-10-plan-b2-wave20.md`
  on branch `plan-b2-wave20` (`986e2e4`), section "P1-P4: probe rows".
- Server: `git archive a836902` in `C:/tmp/loa-run36a/srv/` (`export-sha.txt` `a836902a1e3f479d3fe7ff577d70f2b480e3b172`),
  plain `.stock` copy (robocopy /E, 493.27 MB, 0 reparse points under `C:/tmp/loa-run36a`), `settings.toml` = run 35's
  with paths moved (english_dir = the main tree's `data/en`, read only). Launcher `srv/probe_36a.py` (run 35's
  `acc_35.py`, guard `C:/tmp/loa-run36a/`). All monkeypatches live in the launcher; no repo file was changed, the repo
  working tree (another agent's `plan-b2-wave20`) was not touched.
  Always on: 10100, 90010, 90090, 90360 removed from `activity.BLACKLISTED_FUNCTIONS`; `(10360, 1)` appended to
  `vip.function_states`. Per-row flags `p1`, `p2` (+`cm20`), `p3` (+`end`), `p4` (canned answers, poll slots,
  login fields; see the launcher docstring). Nothing canned is charged, granted or written.
- Client: run 34's install unchanged (`apk-dates.txt`: lastUpdateTime 2026-12-09 15:37:09). AVD LOA_API30 (WHPX),
  emulator-5554, emulator pid 29116 (already running, left running).
- Copies: `mkprep.py` from run 31's `prep-w.db` (read only; SHA-1 `19e887e5…` before and after, `mkprep.log`):
  `p1` VIP 4 + 50 × 1120; `p2`, `p2cm` level 72 (card ticket count from the launcher); `p3`, `p3e` 20 × 1210800 +
  5 × 1210810; `fr0` vip_xp 0; `fr1` vip_xp 9,000 (VIP stays 0: VIP 1 needs 18,000). One `QA-DELETE-ME-*.txt` each (7).
- `data/player.db` SHA-1: start `62c197ee07fa3e8c752e02c9ba58218373d1b049` (10-12-2026 15:36:47, `sha1-before.txt`),
  end the same (10-12-2026 16:15:53, `sha1-after.txt`). `find .stock data -name "*.db" -size 0` (repo, read only) and
  the same over `srv/.stock`: no output.
- Server logs: `Traceback|ERROR` **0** in all 7 (`server-{p1,p2,p2cm,p3,p3e,fr0,fr1}.err.log`), no "no handler", no
  "undecodable". Logcat: 41 captures, `LUA ERROR` **1** (finding 2, `OpenFundUI.lua:31`, not a probed screen),
  FATAL 0. `client-errors.log`: 2 lines, both that `OpenFundUI.lua:31` error (16:01:14, 16:02:14).
- Unanswered ids (`unans-36a.txt`): 28 ids sent; without an answer key `150_2059`, `5_2039` (as every run).
- dbdiff of every copy (`dbdiff-*.txt`): login rollovers only (players day/energy columns, levels, 2 arena mails,
  events, trains, angeltrials, arena, carnival start); `items` unchanged everywhere.

| Row | Obs | Result | What I saw | Evidence |
|---|---|---|---|---|
| P1 | (a) icon after login, no relaunch | **PASS** | "Events" icon (actBtn_10360) in the city at the first frame after login; `5_2046(23)` arrived after the first poll. | `frames/p1-1-city.jpg`, `logcat-p1-login.txt` |
| P1 | (b) privilege tab first, then our two tabs | **PASS** | Tap → `5_2319` (no `where`) → canned `5_2320(342)`. Tabs: the client's "Permanent Privilege Card" (selected, its 68/25 top-up panel), then "Milestones" (icon 10001), then "Refinery" (icon 10002), all with red dots. | `frames/p1-2-open.jpg`, `logcat-p1-open.txt`, `server-p1.err.log` PROBE 15:44:38 |
| P1 | (c) 32264 no time line; activity 1 with times | **PASS** (format note) | Milestones: description only, no time line. Refinery: "12 Month 7 Day 05:00--12 Month 14 Day 05:00" (the stock month/day wording, not "dd/mm"). | `frames/p1-3-milestones.jpg`, `frames/p1-4-refinery.jpg` |
| P1 | (d) claim → prize panel, row "claimed" | **PASS** | Claim on "Reach level 70" → `5_2321 {32264, 1, group 1}` → `5_2322(82)`; "Rewards: 600 Diamonds"; the row reads "Claimed" and moves below L80; the Milestones dot clears. | `frames/p1-5-claim-2s.jpg`, `logcat-p1-claim.txt` |
| P1 | (e) "go" → adventure map | **PASS** | "Go" on L80 (where 10230) opens the adventure map; nothing sent. | `frames/p1-6-go.jpg`, `logcat-p1-go.txt` |
| P1 | (f) max 10; exchange 3 | **PASS** | Reopen → Refinery → Exchange → `5_2595 {1, 11}` → `5_2596 {10}`; a quantity panel (−/+/Max, not a slider): Max → 10, "Spend Large EXP Potion*50(50)". Quantity 3 → Confirm Exchange → `5_2321 {1, 11, convert_amount 3}` → `5_2322(163)`; "Rewards: Large EXP Flask ×3", "Exchanges Left 17/20". | `frames/p1-9-slider.jpg`, `frames/p1-10-max.jpg`, `frames/p1-11-qty3.jpg`, `frames/p1-12-exchanged.jpg`, `logcat-p1-slider.txt`, `logcat-p1-exchange.txt` |
| P1 | LUA ERROR | **0** | All 9 P1 captures. | `logcat-p1-*.txt` |
| P2 | (a) icon across two polls | **PASS** | "Card Master" icon with red dot (slot 27) at login; still there after two more polls (`5_2008(49)` ×2) and for the rest of the run. | `frames/p2-1-city.jpg`, `frames/p2-2-city-poll2.jpg`, `logcat-p2-poll2.txt` |
| P2 | (b) the tabs render | **PASS** | `5_2749` → canned `5_2750(336)`. Reward Exchange: "Event Time: 2026-12-7 5:00:00 to 2026-12-14 5:00:00", two exchanges (named by their prize, "Exchange Diamonds" / "Exchange Large EXP Flask", not by event title), cards 0/1, "Redeemed 0/5". Summon: Current Points 0, boxes at 100 and 300, Common/Deluxe packs, Owned 0. My Cards: the card grid. Cosmetic: "Points per attempt" overlaps the reward list text. | `frames/p2-3-open.jpg`, `frames/p2-4-summon.jpg`, `frames/p2-5-mycards.jpg` |
| P2 | (c) draw shows the canned card (`cm20`) | **PASS** | `p2cm` (flag cm20): Summon shows Owned 20 and a dot on the Summon tab. Summon ×1 → `5_2753 {1, type 1, count 1}` → canned `5_2754(11)`; Spade 7 card face, "Draw Again ×1 / OK". Owned stays 20 (canned, no push). | `frames/p2cm-2-summon.jpg`, `frames/sheet-p2cm-draw.jpg`, `frames/p2cm-3-draw-3s.jpg`, `logcat-p2cm-draw.txt` |
| P2 | (d) buy panel price 100 | **PASS** | `p2` (0 tickets): Summon ×1 sends nothing and opens "Card Master Draw Ticket, Owned 0pcs … Quantity 1/99, Buy 1 pcs 100". Cancelled (no `5_2933`). | `frames/p2-6-buypanel.jpg`, `logcat-p2-buypanel.txt` |
| P2 | LUA ERROR | **0** on the Card Master steps; **1** elsewhere | `logcat-p2cm-end.txt`: `OpenFundUI.lua:31: attempt to index field 'deadTimeTxt'` (finding 2). | `logcat-p2-*.txt`, `logcat-p2cm-*.txt`, `client-errors.log` |
| P3 | (a) both icons | **PASS** | "Lucky Wheel" and "Soul Box Wheel" icons (slots 33/47), still present after later polls. | `frames/p3-1-city.jpg`, `frames/p3-9-city.jpg` |
| P3 | (b) pointer on position 3; ten-spin lists ten | **PASS** | `{query 1}` opens the window ("Remaining: 1 Days 19:59:56" = deadline − 4 h; 20 left). Spin Once → `{query 2}` → position [3]: the pointer stops on the top slot (50 Diamonds = position 3) and the panel shows "50 Diamonds". Spin ×10 → `{query 3}` → ten positions: the panel lists all ten prizes (grouped by kind, not in spin order). | `frames/p3-2-wheel1.jpg`, `frames/sheet-p3-spin1.jpg`, `frames/p3-3-spin1-pointer.jpg`, `frames/p3-4-spin10-14.jpg`, `server-p3.err.log` PROBE 16:04:42, 16:06:13 |
| P3 | (c) box 1 claimed | **PASS** | Tap the 100 chest → "Chest Rewards" (5 × Large EXP Potion) → Claim → `5_2821 {idx 1}` → `5_2822 {idx 1}`; "Rewards" panel, the chest shows open. | `frames/p3-5-box1.jpg`, `frames/p3-6-box1-claimed.jpg`, `frames/p3-7-after-box.jpg`, `logcat-p3-box-claim.txt` |
| P3 | (d) own rank shown; rank-award list | **PASS** (notes) | Ranking: Bot Aria … Bot Elka (top 5) and a highlighted row "10 Me 150" (label "Me", not the nickname). Ranking Rewards: the `show_prize` 1000 diamonds. Details: one row per rank 1, 2, 3, 4, 5, 6 … each "Points Required 500" (ranks 4-10 with the same prize are **not** grouped into one range here). | `frames/p3-2-wheel1.jpg`, `frames/p3-8-details.jpg` |
| P3 | wheel 2 | **PASS** | "Soul Box Wheel" → `5_2947 {query 1}` → `5_2948(597)`; same layout, "5 left" (1210810). Title art reads 幸运轮 in both wheels. | `frames/p3-10-wheel2.jpg`, `logcat-p3-wheel2.txt` |
| P3 | (e) `end`: buttons grey, h14004 | **PASS** | `p3e` (deadline now + 1 h): red "Event has ended", Spin Once / Spin ×10 grey; a tap on Spin Once sends no `5_2819`. | `frames/p3e-2-wheel1.jpg`, `frames/p3e-3-greytap.jpg`, `logcat-p3e-greytap.txt` |
| P3 | LUA ERROR | **0** | All P3 and P3e captures. | `logcat-p3-*.txt`, `logcat-p3e-*.txt` |
| P4 | (a) icon on both | **PASS** | "First Top-Up" on `fr0` (paid_user False) and on `fr1` (paid_user True, with the alert glow). The icon was also present on every other copy (all vip_xp 0 except p1). | `frames/fr0-1-city.jpg`, `frames/fr1-1-city.jpg`, `server-fr{0,1}.err.log` PROBE lines |
| P4 | (b) the four rewards drawn | **PASS** | Both: Soul Stone (Nemesis) 70, energy 500, Soul Stone (Lord of Death) 70, Large EXP Potion 10 (stock Chinese art "首充送女神…"). | `frames/fr0-2-open.jpg`, `frames/fr1-2-open.jpg` |
| P4 | (c) `fr0` → VIP window, no recharge list | **PASS** | `fr0` button 充值 → the view-only VIP window (VIP 0, 0/18000, VIP 1 perks, value pack 1 diamond); no recharge list; nothing sent. | `frames/fr0-3-recharge.jpg`, `logcat-fr0-recharge.txt` |
| P4 | (d) `fr1` claim removes the icon | **PASS** | `fr1` button 领取奖励 → `5_2329` → canned `5_2330(38)`; "Rewards" with the four prizes; the city row closes up without "First Top-Up". | `frames/fr1-3-claim.jpg`, `frames/fr1-4-city-after.jpg`, `logcat-fr1-claim.txt` |
| P4 | LUA ERROR | **0** | All fr0 and fr1 captures. | `logcat-fr0-*.txt`, `logcat-fr1-*.txt` |

No row failed, so no plan default was triggered: P1 → build B3 as read (no extra `5_2046` from the poll needed);
P2 → build B2 as read (Card Master stays open, O-W20-12 not applied); P3 → build B1 as read; P4 → build A1/B4 as read.

Findings (no repo code changed):

1. **Angel Card Flip (90270) disappears on the second and later polls.** Seen on p1, p2, p2cm, p3 (icon present at the
   first city frame, gone a poll later; it came back only on a fresh login). `logcat-p2-poll2.txt:1340-1800`: the poll's
   ident-10 push runs `GameToolsBtnPanel:updateServerAlertShow`, which walks every entry of `serverGetAlertAry`
   (pre-filled with 0 for 48 slots, `GameBtnDataManager.lua:43-49`), and slot 39 = 0 calls
   `removeBtn2(HERO_FLOP)` (`GameToolsBtnPanel.lua:986-991`); 90270 leaves `functionAry` there. At login the
   `5_2046` comes after the first poll and re-adds it; later polls do not re-send `5_2046` (unchanged states).
   Not traced: whether this predates Wave 20 (run 35 frames `r4-settled.jpg` and `r4-relaunch-1-city.jpg` show the
   icon, but their timing relative to a poll is unknown). Candidate fix for C1, which edits the poll's slots anyway:
   send slot 39 = 1 while the flip cards are on.
2. **`OpenFundUI.lua:31 attempt to index field 'deadTimeTxt' (a nil value)`, once a minute** after I opened the
   Launch Fund by mistake on p2cm and closed it with two taps on X (16:01:14 and 16:02:14 in `client-errors.log`;
   `logcat-p2cm-end.txt`). Looks like the fund window's countdown timer outliving the window. Not reproduced; not a
   Wave 20 screen.
3. Wheel rank-award Details shows one row per rank; the plan's research expected consecutive ranks with the same
   prize grouped into a range (`luckTurntable/RewardsInfoPanel.lua:52-75`). The grouping may depend on equal `score`
   or on the list the panel reads; cosmetic for B1.
4. Wheel ranking shows the player as "Me" (not the nickname); the top list shows five rows and then the player's row.
5. The wonderful activity's time line uses the stock "M Month D Day HH:MM" wording; the Card Master header uses
   "2026-12-7 5:00:00". Both come from the client.
6. Card Master exchange rows are titled by their prize name ("Exchange Diamonds"), not by `event.title`.

Deviations: (1) P1 `5_2321` canned answer: for the exchange event (id 11) the launcher answers prizes
`convert_amount × (20, 1130, 1)` and the event with `progress` reduced by the amount (status 0), plus `all_events`;
the plan's text gives one canned answer (600 diamonds, status 2), so the exchange step shows its own prize and the
count. (2) P1 (f): the client shows a quantity panel with −/+/Max, not a slider; "slider max 10" was read as Max = 10.
(3) P2: the 0-ticket copy also got `card_master_gacha 0` and `card_master_points 0` from the launcher (the columns do
not exist at `a836902`); `CardOpenPanel:updateScoreProgress` compares `card_master_points` with numbers, and A1 will
always send both fields. `p2` and `p2cm` are two copies of the same data. (4) P2: two exchanges and two point boxes
(100 and 300 points, both status 0) were my choice of canned content; point-box claim (`5_2755`) was not exercised.
(5) P3 variant `end` ran on a separate identical copy `p3e`. (6) P4: `fr1` at vip_xp 9,000 is still VIP 0
(`VIP_EXP[0]` = 18,000); "paid" follows vip_xp > 0 as the plan says. (7) The canned wheel boxes/prizes/ranking are
mine (9 bots with the plan's BOT_TOP 6000 × 0.8^(r−1) shape, rounded), the player at 150 points (rank 10). (8) An
accidental tap opened the Launch Fund on p2cm (finding 2) and one hit the merchant spot (`5_2129` → `5_2130`); no
effect on the probed screens.

Not verified: the real server paths (charges, grants, ticket purchase via `5_2933` category 77, box claim state
persistence; all Res were canned, the buy panel was cancelled); Card Master point-box claim (`5_2755`) and an exchange
(`5_2751`), draw ×10 and the Deluxe pack; wheel query 4 (the 300 s refresh) and the countdown reaching 0; wonderful
activity `where` ≠ 0 and the slot-7 dot the window sends on close; first recharge after a relogin; whether finding 1
exists without the Wave 20 launcher patches (no control run).

Files (all in `C:/tmp/loa-run36a/`): `record-36a.md`, `srv/probe_36a.py`, `srv/settings.toml`, `mkprep.py` + `.log`,
copies `{p1,p2,p2cm,p3,p3e,fr0,fr1}.db`, `db-before-*.db`, `db-after-*-end.db`, `dbdiff-*.txt` (7),
`QA-DELETE-ME-*.txt` (7), `server-*.{out,err}.log` (7 each), `startpid-server-*.txt`, `logcat-*.txt` (41),
`client-errors.log`, `sha1-{before,after}.txt`, `export-sha.txt`, `apk-dates.txt`, `unans-36a.txt`, helpers
`h.sh c.sh save.sh start.sh stop.sh login.sh dbdiff.py snap.py unans.py`. Frames: `C:/tmp/loa-run36a/frames/`.

### Run 36 (11-12-2026): Wave 20 wheels, Card Master, the wonderful activity, first recharge, gift codes, auto-inspire and the peak unit sums (ACC-W20, rows 1-12 and three added rows)

Server: **`1b16e25`** (`plan-b2-wave20` after C1: A1, B1-B6 merged; 380 handlers, `CLOSED_IDS` 8), exported with
`git archive 1b16e25` into `C:/tmp/loa-run36/srv/` (`export-sha.txt` `1b16e25a04ac0bc764375c5dd2ba7d2b33bdcad9`),
plain `.stock` copy (`robocopy /E`, 493.27 MB, no reparse point under `C:/tmp/loa-run36`). `settings.toml` as run 36a
with paths moved. Launcher `srv/acc_36.py` (run 35's `acc_35.py`, guard `C:/tmp/loa-run36/`, optional clock, no
monkeypatch used). Server-only checks used `srv/fc36.py` (run 35's `fc35.py`, app force-stopped). No repo code
changed.

**C2 (no APK, O-W20-12):** `PATCHES` unchanged (`git diff a836902 1b16e25 -- client/build_assets.py` and the same
from `d45333a`: 0 lines; `len(PATCHES)` **60**, `patches.txt`); run 34's install stays, **`lastUpdateTime 2026-12-09
15:37:09`** (`apk-dates.txt`). `hcount.py`: **`build_handlers -> 380`**. The full suite was not re-run in this run
(deviation 1).

`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `11-12-2026 10:08:58` and the same at
`11-12-2026 11:56:29`; `data/player.db.pre-w20-acc` copied first (same SHA-1); `find .stock data -name "*.db" -size
0` (repo and `srv/.stock`) prints nothing. Every adb, start and stop call under `timeout`; listeners killed by pid,
nothing on 8112 at the end. Emulator pid 29116 left running, app force-stopped. Rows ran 10:35-11:56.

Copies (`mkprep.py` + `.log`; run 31's `prep-w`, SHA-1 `19e887e5…` before and after, only read; `diamond` written
before `vip_xp`): `c0` (VIP 0, `vip_xp` 0, diamond 50,000), `c1` (VIP 1, `vip_xp` 18,000, energy 152 = the level-72
cap), `wc` (VIP 4, 50 × 1110, 50 × 1120), `cm` (`card_master_gacha` 30, one each of 2100100-2100140, 2100230,
2100240, diamond 10,000, `vip_xp` 0), `t` (20 × 1210800, 5 × 1210810, diamond 10,000, `vip_xp` 0), `tend` (`t` plus a
`turntables` row: wheel 1, cycle 2026-11-30, score 3,000, boxes 0), `v16` (run 35's `pj` recipe, VIP 16, diamond
40,000), `v15` (the same at VIP 15), `v0z` (diamond 50, `vip_xp` 0), `l` (hcount scratch). One `QA-DELETE-ME-*.txt`
each (10).

| Log | Copy | Rows |
|---|---|---|
| `server-wc` | `wc` | 2, 13, 15 |
| `server-cm` | `cm` | 3 |
| `server-t`, `-t-mon` (Mon 14-12 02:00) | `t` | 4, 5 |
| `server-tend` | `tend` | 6 |
| `server-c0`, `-c1` | `c0`, `c1` | 7, 8, 11 |
| `server-v16` (Sat 12-12 19:30), `-v16b` (Sat 12-12 20:05), `-v15` (Sat 12-12 19:30) | `v16`, `v15` | 9, 10, 14 |
| `server-v0z`, `-v0z2` | `v0z` | 12 |

**Outcome: rows 1-13 and 15 PASS (15 reproduces run 36a finding 2); row 14 FAILS (finding 1). Server
`Traceback|ERROR` 0 in all 24 logs, no "no handler", no "undecodable"; logcat `FATAL` 0 in all 62 captures and
`LUA ERROR` 0 in 61; `logcat-fund.txt` has 2, both the deliberate row-15 reproduction. 36 ids sent; without an
answer key `5_2039`, `150_2059` and two explained ones (`unans-36.txt`, finding 5).**

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server, APK | **PASS** | Export `1b16e25a…`; 380 handlers; `patched` 60, `build_assets.py` diff empty; `lastUpdateTime 2026-12-09 15:37:09`. | `export-sha.txt`, `hcount.log`, `patches.txt`, `apk-dates.txt` |
| 2 | Wonderful activity (B3, C1) | **PASS** | `wc`: "Events" icon at the first city frame. Tabs: the client's "Permanent Privilege Card", then Milestones (no time line) and Refinery ("12 Month 7 Day 05:00--12 Month 14 Day 05:00"). L20-L70 and VIP 1/2/4 read Claim; claim L70 → "Rewards 600 Diamonds, 500000 Gold", `dbdiff` diamond +600, gold +500,000, one `activity_claims` row (32264, 106). L80 Go opens the adventure map, nothing sent. Refinery 1120→1130 Exchange: Max → **10**, quantity 3 → `took [(1120, 35)], paid [(20, 1130, 3)]`; `itemdiff` 1120 −15, 1130 +3; "Exchanges Left 17/20". | `wc-1-city`, `r2-open`, `r2-milestones`, `r2-claim`, `r2-go`, `r2-refinery`, `r2-max`, `r2-qty3`, `r2-exchanged`, `dbdiff-r2-claim.txt`, `itemdiff-r2-ex.txt` |
| 3 | Card Master (B2, C1) | **PASS** | `cm`: icon with a red dot; Reward Exchange lists five exchanges ("Event Time: 2026-12-7 5:00:00 to 2026-12-14 5:00:00"). Summon ×1 normal → ♠5 (2100130), `card_master_gacha` 30 → 29, points 0 → 10. Deluxe Summon ×10 at 29 tickets: nothing sent, the buy panel opens at 100 each; buy 5 → `bought 5 card tickets for 500 diamonds`, `dbdiff` diamond −500, **`vip_xp` +500**, gacha +5. Exchange 1 (♠2-6) → 1130 +10, 2100100-2100140 −1 each, "Redeemed 1/5". Nine more normal draws (all ♠2-♠9, `draws-r3.txt`) → 100 points, box 100 dotted → claim → box 11 `(20, 1130, 2)`, 1130 10 → 12. | `cm-1-city`, `r3-open`, `r3-list5`, `r3-draw1-5s`, `r3-buypanel`, `r3-bought`, `r3-exchanged`, `r3-100pts`, `r3-boxclaimed`, `itemdiff-r3-*.txt`, `dbdiff-r3-{buy,box}.txt` |
| 4 | Wheels (B1, C1) | **PASS** (deviation 3) | `t`: both icons. Wheel 1: nine bots and "10 Me 0" (ten rows), ten prizes, boxes 500-8000, "Remaining: 2 Days 14:02:11". Spin Once → position [2]: the pointer stops on the ×3 Large EXP Flask and the panel shows it; `itemdiff` 1210800 −1, 1130 +3, score 50. Spin ×10 → `[2, 4, 4, 4, 1, 4, 5, 5, 1, 4]`, ten prizes listed, `itemdiff` equals the ten (1120 +32, 1130 +3, 1600 +100, 2500 +2), score 550. Box 500 → 1130 +2, `boxes` 0 → 1. Details: "1", "2", "3", "4-10". Spin ×10 at 9 tickets: nothing sent, "Lucky Wheel Ticket … Buy 1 pcs 500". Wheel 2 Spin Once → 1210810 −1, 1210 +11, score 50. | `t-1-city`, `r4-wheel1`, `r4-ranking2`, `r4-spin1-3`, `r4-spin10`, `r4-box1-claimed`, `r4-details`, `r4-buypanel`, `r4-wheel2`, `r4-w2-spin`, `itemdiff-r4-*.txt`, `dbdiff-r4-box.txt` |
| 5 | Wheels after the cut-off (B1) | **PASS** | `t` at Mon 14-12 02:00: red "Event has ended", both buttons grey, a tap sends nothing. `fc36.py` `5_2819 {query 2}` and `5_2947 {query 2}` → **327974** (`spins stopped for this cycle`), nothing written. | `r5-wheel1`, `r5-greytap`, `logcat-r5-greytap.txt`, `fc36-r5-tmon.log` |
| 6 | Last week's wheel (B1, C1) | **PASS** (deviation 4, finding 3) | `tend`: the first poll settles cycle 2026-11-30: `closed: 3000 points, rank 5`, mail 101700 `[[20, 1130, 2]]` and mail 101800 `[[20, 1130, 2], [20, 1210, 3], [20, 1220, 1]]` (boxes 1-3). The rank mail reads "Congratulations on placing No.5 on the Lucky Wheel". Wheel 1 opens at "Current Points: 0", 20 left. | `server-tend.err.log` 11:10:05, `r6-mail2`, `r6-mail3`, `r6-rankmail`, `r6-wheel1b`, `dbdiff-tend.txt` |
| 7 | First recharge (A1, B4) | **PASS** | `c0`: icon; the window shows the four drop-900 rewards; 充值 opens the view-only VIP window (0/18000); `fc36.py` `5_2329` → **339171** (`vip_xp 0`). `c1`: 领取奖励 → `5_2330`, "Rewards" with the four; `dbdiff` 800000 +70, 334000 +70, 1120 +10, energy **152 → 652**, `first_recharge_claimed` 1. The icon goes and is still gone after a relaunch; `fc36.py` second `5_2329` → **327967**, nothing written. | `c0-1-city`, `r7-c0-open`, `r7-c0-recharge`, `fc36-r7-c0.log`, `r7-c1-open`, `r7-c1-claim`, `c1re-1-city`, `dbdiff-r7-claim.txt`, `fc36-r7-c1-second.log` |
| 8 | Gift codes (B5) | **PASS** | `c0`: profile → 礼包兑换 → `loa2026` → "Rewards" 500 Diamonds, 200000 Gold, 10 × Large EXP Flask; `dbdiff` diamond +500, gold +200,000, 1130 +10, `gift_codes_used` (1, 'LOA2026'). Again → float "Code has expired" (332546). `XYZ` → float "Code does not exist" (332547). | `r8-prize2`, `r8-again`, `r8-xyz`, `dbdiff-r8.txt`, `server-c0.err.log` 11:23-11:26 |
| 9 | Auto-inspire (B6) | **PASS** (deviation 5) | `v16` at Sat 19:30 (`formed: 128 entrants, joined True, group rank 2`): Cheer shows the Auto Inspire box; tick → h13051 "Enable Auto Inspire?" → OK → `auto-inspire on`, `magic.auto_inspire` 1; reopen shows it ticked and the reopen's load fills: `10 inspires, morale 100, 10000 diamonds left`; `dbdiff` diamond 40,000 → 10,000, `vip_xp` +30,000, morale 0 → 100. Peak screen "Morale:100/100"; the city counter reads 10,000 with no relaunch. Untick → `auto-inspire off`, flag 0. `v15`: no auto box; `fc36.py` `153_2021 {query 3}` → **327951**. | `r9-inspire`, `r9-tick`, `r9-ticked`, `r9-reopen`, `r9-filled`, `r9-city-diamond`, `r9-untick`, `r9-v15-cheer`, `dbdiff-r9-{tick,fill,untick}.txt`, `fc36-r9-v15.log` |
| 10 | Peak unit sums (B6) | **PASS** | `v16` at Sat 20:05: `1 knock-out rounds, final due, final rank 0` (won 3:0 against Angelina 1087). The match view: stefan **39084 / 39217 / 34110**, Angelina **34538 / 40329 / 35078**. `peak-sums.txt` from the stored edition: all 128 entrants' unit rows sum to their stored power (0 mismatches); reports 57-59 carry `fightAbility` 39084/34538, 39217/40329, 34110/35078; equal to the screen for all three teams and the bot. | `r10-match`, `peak-sums.txt`, `db-v16-ko.db`, `logcat-r10-matchview.txt` |
| 11 | Closed ids (C1) | **PASS** | `fc36.py`: `5_2885`, `5_2945`, `5_2167`, `5_2901`, `5_2905`, `5_2907`, `5_2643`, `5_2649` → **327974** each; no bazaar icon on any city frame. | `fc36-r11-closed.log`, `*-1-city` frames |
| 12 | Relaunch, restart, greps | **PASS** | `v0z`: force-stop, listener killed, restart (`server-v0z2`), relaunch (no `created character`); `dbdiff-restart.txt`: **`players.energy_at` and the training timers only**. Greps and unanswered ids as above. | `dbdiff-restart.txt`, `unans-36.txt` |
| 13 | Flip cards after ≥ 2 polls (C1, added) | **PASS** | `wc`: Angel Card Flip at login and still there at 10:45 after seven polls (10:36:23, 10:39:20, then each minute to 10:45:20). | `wc-1-city`, `flip-0`, `flip-1`, `logcat-flip.txt` |
| 14 | Money cat at VIP ≥ 12 after the second poll (C1, added) | **FAIL** (finding 1) | `v15`: "Diamond Slots" (90060) in the row at 11:47:29; the poll at 11:47:51 logs `招财猫隐藏`; at 11:48:06 it is gone and stays gone (again at 11:48:52). `v16`: the same at 11:37:01, city without the button. | `frames/moneycat-v15-before-poll2.jpg`, `frames/moneycat-v15-after-poll2.jpg`, `logcat-v15-login.txt:10548, 14352, 17622`, `logcat-v16-login.txt:10157, 13910`, `v16-1-city` |
| 15 | Launch Fund error (run 36a finding 2, added) | **Reproduced** | `wc`: Launch Fund opened 10:46:59, closed with two quick X taps; `OpenFundUI.lua:31: attempt to index field 'deadTimeTxt' (a nil value)` at 10:48:01 and 10:49:01 (`client-errors.log`). | `fund-open`, `fund-closed`, `logcat-fund.txt`, `client-errors.log` |

Findings (no repo code was changed):

1. **Row 14: the money cat disappears at the second poll for every VIP ≥ 12 player.** The same mechanism as run 36a
   finding 1 for the flip cards: the poll's red-point push walks all slots, and slot 31 (never sent, so 0) runs
   `removeBtn2(MONEY_CAT)` (`GameToolsBtnPanel.lua:927-934`). At login `5_2046` arrives after the first poll and
   re-adds the button; later polls do not re-send `5_2046`. C1 fixed slot 39 only (`memory.py:928-931`); slot 31 is
   the matching fix (money-cat state from `vip.function_states`). Not traced: whether run 34's money-cat frames were
   taken before a second poll.
2. **Row 15: `OpenFundUI.lua:31` is a stock client bug.** `OpenFundUI:updateTime` schedules `updateTimeHandler` every
   60 s (`OpenFundUI.lua:26-36`) and `closeBtnCall` unschedules only `ActionHandle` (`:130-132`), so the timer fires
   on a closed window. Not a server issue; a client patch would unschedule it on close.
3. Row 6: the wheel mails delivered by the poll (11:10:05) were missing from the first mailbox open, though the badge
   counted 4; the second open listed all four (`r6-mail`, `r6-mail2`). The login's mail list (11:09:51) came 14 s
   before the settle; the client keeps it until the mailbox is reopened.
4. **The emulated Android restarted its userspace once** during `tend`'s first login (11:04-11:08: "Pixel is
   starting…", `cmd: Can't find service: activity`; kernel uptime 1 day 23:36 unchanged; `logcat -b crash` empty,
   `logcat-crash-buffer.txt`). The app needed 60-90 s to reach the city after it. Not attributed to the server.
5. Unanswered ids: `134_2001` is the one-way client error upload of row 15 (`clientlog.py:7-8`, no Res);
   `153_2019` was answered: `logcat-r10-matchview.txt:218-226` (`receive_curID id_153_2020`,
   MagicEliminationReportRes) has no dispatcher `onNetMessage` line, which `unans.py` keys on.

Deviations: (1) C2's full suite was not re-run: my run in the export (`timeout 590`) was killed at about 8 % and the
pipeline hid the exit; the counts stand as given for `1b16e25` (3060 passed, 1 skipped). (2) The first `mkprep.py`
build left `cm`, `t`, `tend` at `vip_xp` 40,389 (the trigger counted the lowered diamond); all copies were rebuilt with
`vip_xp` 0 written after `diamond` before any row ran. (3) B1 sends four rank awards keyed 1, 2, 3, 10, so Details
reads "1", "2", "3", "4-10" (not ten rows). (4) Row 6: score 3,000 reaches boxes 1-3, so the box mail carries all
three (the plan names box 1). (5) Row 9: the fill came on the Cheer reopen (`153_2021 {query 1}` runs `magic.load`)
20 s after the tick, not on a poll; the `dbdiff` runs from the pre-tick snapshot (`db-before-r9-tick` →
`db-after-r9-fill`). (6) Row 7's `c0` refusal ran after row 8's gift code on the same copy (`vip_xp` still 0). (7)
Row 5 used the `t` copy after row 4, server restarted on the shifted clock. (8) Row 10's headers come from the stored
reports: the replay scene shows no power line. (9) Rows 13-15 were added by the brief. (10) `login.sh` has no second
tap (run 35); after finding 4 the Start Game tap was repeated by hand on `c1` and `tend`.

Not verified: the full suite at `1b16e25` (deviation 1); Card Master Deluxe draws with enough tickets and point boxes
above 100; wheel 2 boxes, query 4 and the countdown reaching 0; auto-inspire firing from a poll and stopping when the
diamonds run out; whether finding 1 predates Wave 20; finding 2 with a single X tap.

Files (all in `C:/tmp/loa-run36/`): copies, `db-before-*`, `db-after-*`, `db-v16-formed.db`, `db-v16-ko.db`,
`QA-DELETE-ME-*.txt` (10); `server-*.{err,out}.log` (24), `logcat-*.txt` (62), `logcat-crash-buffer.txt`,
`startpid-*.txt`, `sha1-{before,after}.txt`, `apk-dates.txt`, `patches.txt`, `export-sha.txt`, `hcount.log`,
`suite-note.txt`, `mkprep.log`, `dbdiff-*.txt`, `itemdiff-*.txt`, `draws-r3.txt`, `fc36-*.log`, `peak-sums.txt`,
`client-errors.log`, `unans-36.txt`. Helpers as run 36a with paths changed, `mkprep.py`, `itemdiff.py`, `hcount.py`,
`peaksums.py`, `srv/acc_36.py`, `srv/fc36.py`. Frames: `C:/tmp/loa-run36/frames/` (93 kept).

### Run 36b (11-12-2026): run 36 row 14 recheck, the money cat button on every poll

Server: **`d41c690`** (`w20-moneycat`, off `plan-b2-wave20` 7272ba4: `fix(server): the poll keeps the money cat button
(slot 31)`; the ident-10 poll sends slot 31 = `vip.function_states`' 90060 value at the level the same poll's
`vip.sync` settles), exported with `git archive d41c690` into `C:/tmp/loa-run36b/srv/` (`export-sha.txt`
`d41c6907c80149343389e7575d62d36ff3fe622d`), plain `.stock` copy (`robocopy /E`, 521 MB, no reparse point).
Launcher `srv/acc_36b.py` (run 36's, guard `C:/tmp/loa-run36b/`). No APK (`lastUpdateTime 2026-12-09 15:37:09`).
`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at 12:23:09 and at 12:33:33. Emulator pid 29116
left running, app force-stopped, listener 25860 killed by pid, nothing on 8112.

Copy: `v15.db` by `mkprep36b.py` = run 36's v15 recipe (VIP 15, `vip_xp` 1503000, diamond 40000, joined magic row of
edition 2026-12-12); SHA-1 `0dcbac79fab807889f5bd79377649edf63b27b98`, equal to run 36's `v15.db`. One server run,
`server-v15` at Sat 12-12 19:30 (shifted), as run 36.

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 14 | Money cat button on every poll | **PASS** | City at 19:31: Diamond Slots in the second activity row, Angel Card Flip present. 5 polls sent (`id_5_2039` 12:27:37 to 12:31:35 real). The walk logs `tempId is << 31<<<<1` + `招财猫显示` 4 times and `tempId is << 39<<<<1` 4 times; `招财猫隐藏` 0. Frames after poll 4 (19:34) and poll 5 (19:35): both buttons still there (run 36: Diamond Slots gone after poll 2). | `v15-1-city`, `v15-city-poll3`, `v15-city-poll4`, `logcat-v15-login.txt` |

Server `Traceback|ERROR` 0 in `server-v15.{err,out}.log`; logcat `LUA ERROR` 0 and `FATAL` 0; no `client-errors.log`.
The 12:28:35 walk's logcat lines stop after `tempId is << 27` and resume with `5_2140` (no error line; the rest of
that one walk was likely dropped by logcat on the slow emulator); the other 4 walks are complete. Slot sweep: no
other slot in the client poll walk removes a button the server shows. Run 36 row 14 is closed.

Full suite at `1b16e25` (C1): 3060 passed, 1 skipped. The money-cat worktree run gave 3044 passed, 19 skipped,
1 failed (`suite-full.txt`): the skips were untracked `data/` files missing in the worktree; the failure is
`tests/test_gen_luaj_stubs.py` (stub CRLF against LF, only in a fresh worktree: `gen_luaj_stubs.py:139`
`write_text` writes CRLF on Windows while `.gitattributes` says `eol=lf`).

Files (all in `C:/tmp/loa-run36b/`): `v15.db`, `db-before-v15.db`, `db-after-v15-end.db`, `QA-DELETE-ME-v15.txt`,
`mkprep36b.py`, `mkprep.log`, `server-v15.{err,out}.log`, `startpid-server-v15.txt`, `logcat-v15-login.txt`,
`sha1-{before,after}.txt`, `apk-dates.txt`, `export-sha.txt`, `suite-full.txt`. Frames: `C:/tmp/loa-run36b/frames/`
(3 kept).

### Run 37 (11-12-2026): Wave 21 VIP backstops, the peak field at 2.0, the legacy merchant stay and patch 50 (ACC-W21)

Server: **`9a7df94`** (`plan-b2-wave21` after C1: B1-B4 merged, `FIT_RAISE_MAX` 2.0 by the owner's choice; 380
handlers, `CLOSED_IDS` 8), exported with `git archive 9a7df94` into `C:/tmp/loa-run37/srv/` (`export-sha.txt`
`9a7df941ef9dc201bcbcbc2d497d525995cf9572`), plain `.stock` copy (`robocopy /E`, 521 MB, no reparse point under
`C:/tmp/loa-run37`). Launcher `srv/acc_37.py` (run 36's, guard `C:/tmp/loa-run37/`, optional clock, no flag used).
Server-only checks used `srv/fc37.py` (run 36's `fc36.py`, app force-stopped). No repo code changed.

**C2 (one APK, rule 17):** `PATCHES` **61** (`patches.txt`; C2's `build_assets.log` lists 61 `patched` lines,
`scripts/app/game/view/ui/OpenFundUI.lua` among them). APK
`C:/Users/Stefan.Nasev/Downloads/LOA-private-release.apk` SHA-256 `7ab2d2bed4511649849b2e0bd591e3fff804d8198df9c565d5ae5c1fb7fb734d`
(`apk-sha.txt`), installed in place, **`lastUpdateTime 2026-12-11 16:27:37`** (`apk-dates.txt`, `dumpsys` re-read at
16:38). `hcount.py`: **`build_handlers -> 380`**. Full suite at `9a7df94` as given by the brief: 3088 passed, 1
skipped (not re-run here).

`data/player.db` SHA-1 `62c197ee07fa3e8c752e02c9ba58218373d1b049` at `11-12-2026 16:30:36` and the same at
`11-12-2026 17:28:01`; `data/player.db.pre-w21-acc` copied first (same SHA-1); `find .stock data -name "*.db" -size
0` (repo and `srv/.stock`) prints nothing. Every adb, start and stop call under `timeout`; listeners killed by pid,
nothing on 8112 at the end. Emulator pid 29116 left running, app force-stopped. Rows ran 16:38-17:28.

Copies (`mkprep.py` + `.log`; run 31's `prep-w`, SHA-1 `19e887e5…` before and after, only read; `diamond` written
before `vip_xp`): `lm` (VIP 14, `mystery_appear` now − 86,400, `mystery_stay` 0, `mystery_bought` 0, no store-2 row,
diamond 10,000), `v14` (VIP 14, no stay, diamond 10,000), `g10`, `g11` (VIP 10 / 11, diamond 10,000), `s60`,
`s60v4` (level 60, VIP 0 / 4, prep-w's 3-star common stages), `d20`, `d21` (VIP 20 / 21, diamond 20,000), `pk` (run
36's `v16` recipe at diamond 14,000, joined edition 2026-12-12), `v15` (run 36b's, same SHA-1 `0dcbac79…`), `wc`
(as run 36), `v0z`, `l`; `mkprep2.py`: `rs1`-`rs3` (VIP 14, a store-2 stay that ran out an hour ago, deviation 3).
One `QA-DELETE-ME-*.txt` each (16).

| Log | Copy | Rows |
|---|---|---|
| `server-wc` | `wc` | 2, flip cards |
| `server-lm`, `-lm2`, `-rs1`, `-rs2`, `-v14` | `lm`, `rs1`, `rs2`, `v14` | 3 |
| `server-g10`, `-g11`, `-s60`, `-s60v4`, `-d20`, `-d21` | as named | 4 |
| `server-pk` (Sat 12-12 14:00), `-pk2` (16:30), `-pk3` (20:05) | `pk` | 5 |
| `server-v15` | `v15` | money cat |
| `server-v0z`, `-v0z2` | `v0z` | 10 |

**Outcome: rows 1, 3, 4, 5, 10 and the two W20 glances PASS; row 2 FAILS (finding 1: patch 50 does not stop the
timer, the error moves from `OpenFundUI.lua:31` to `:30`). Server `Traceback|ERROR` 0 in all 36 logs, no "no
handler", no "undecodable"; logcat `FATAL` 0 in all 37 captures, `LUA ERROR` 7, all `OpenFundUI.lua:30` from row 2's
three closed windows (`logcat-fund1`, `-fund2`, `-wc2-login`, `-wc-flip`); 0 everywhere else. 28 ids sent; without an
answer key `5_2039`, `150_2059` and `134_2001` (row 2's error upload) (`unans-37.txt`).** Rows 6, 7 and 9 were not
run (deviation 1).

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 1 | Server, APK | **PASS** | Export `9a7df941…`; 380 handlers; `patched` 61 with `OpenFundUI.lua`; APK SHA-256 `7ab2d2be…`, `lastUpdateTime 2026-12-11 16:27:37`. | `export-sha.txt`, `hcount.log`, `patches.txt`, `apk-sha.txt`, `apk-dates.txt` |
| 2 | Launch Fund timer (B4, patch 50) | **FAIL** (finding 1) | `wc`: opened 16:39:44, one X tap 16:39:59; **`LUA ERROR` at 16:40:44 and 16:41:44**: `unscheduleScriptEntry` `argument #2 is 'nil'` from `OpenFundUI.lua:30` (the patch's `scheduler.unscheduleGlobal(self.updateTimeHandler)`); `client-errors.log` gets each upload. Relaunch, two quick X taps 16:44:08 → the same at 16:44:59 and every minute after. Reopen in the same session: the window draws ("29 Days 23 Hour 53") and closes; its own timer then fails the same way (16:46:38). No `134_2001` line in the server log (`clientlog` writes `client-errors.log` only). | `fund-open`, `fund-closed1`, `fund-closed2`, `fund-reopen`, `fund-reclosed`, `logcat-fund1.txt`, `logcat-fund2.txt`, `logcat-wc-flip.txt`, `client-errors.log` |
| 3 | Legacy merchant stay (B3) | **PASS** (deviation 3) | `lm` after the `rs1` reset: the 神秘商人 sign → "congratulations on reaching VIP14 … Cost 6880 Unlock the Mystic Merchant permanently" (stock text) → Activate Now → `5_2133` → `5_2134(0)`, `5_2020(167)`; log `5_2133 player 1: legacy free stay kept, no charge (O-W21-3)`; `dbdiff`: **`mystery_bought` 0 → 1 only**, diamond 10,000 and `vip_xp` unchanged, a new store-2 row. She walks in (stall centre-stage, run 35a's cosmetic); the shop 神秘商店 opens. Relaunch: `still in town … 5_2020 re-sent`, she stands at the right, the tap sends `5_2129` and the shop opens. `fc37.py` second `5_2133` → **329987** (`already bought`), only the fake login's `energy_at` moves. `v14` after the `rs2` reset: the same tap → `bought the mystery merchant for 6880 diamonds (VIP 14 xp 1338880)`; `dbdiff` diamond 10,000 → 3,120, `vip_xp` +6,880, `mystery_bought` 0 → 1. Both first sends answered (run 35 finding 2 not seen). | `rs1-2-city`, `lm2-2-city`, `r3-purchase-panel`, `r3-activated`, `r3-lm-shop`, `r3-relaunch-2-city`, `r3-relaunch-shop`, `dbdiff-r3-lm.txt`, `fc37-r3-lm-second.log`, `dbdiff-r3-fc.txt`, `r3-v14-panel`, `r3-v14-activated`, `dbdiff-r3-v14.txt` |
| 4 | VIP backstops (B1) | **PASS** (deviation 4) | `fc37.py` `g10` `5_2143 {use_times 2}` → **327951** (`VIP 10 < 11`), `dbdiff` empty; `{use_times 1}` → 0, gold +73,040, diamond −50, `buy_gold_used` 1. `g10` 点金 window: Cancel / Use only. `g11` window: Use / Use Repeatedly → amount 6 → OK → `bought gold x6 for 300 diamonds`, `buy_gold_used` 0 → 6; `fc37.py` ×2 → 0 (used 8). `fc37.py` `s60` `5_2205 {10000, times 10}` → `flag 1`, log `refused (327951): level 60, VIP 0: x10`, only the fake login's `energy_at`. `s60` Death Mine panel: Sweep 10 times → "Requires VIP4 or Alliance Lv.70. Top up now?", nothing sent. `s60v4`: Sweep 10 times → `stage 10022 swept x10`: energy 200 → 140, gold +5,180, ten results listed; the panel then answers a ×1 sweep (run 35 row 4's freeze not seen). `d20` card 3 → Summon ×1 → ticket panel → Confirm → the client's float "VIP21 unlocks Mystic Divination …", nothing sent; `fc37.py` `5_2933 {20, 98, 1}` → header **327951**, `refused 327951: VIP 20 < 21, nothing changed`. `d21` → `bought 1x 98 for 5888 diamonds`, `itemdiff` 98 +1, diamond −5,888, `vip_xp` +5,888. | `fc37-r4-*.log`, `dbdiff-r4-*.txt`, `r4-g10-gold`, `r4-g11-gold`, `r4-g11-repeat`, `r4-g11-bought`, `r4-s60-stage`, `r4-s60-tap10`, `r4-s60v4-swept`, `r4-s60v4-sweep1`, `itemdiff-r4-s60v4.txt`, `r4-d20-card3`, `r4-d20-buypanel`, `r4-d20-float1`, `r4-d21-bought`, `itemdiff-r4-d21.txt` |
| 5 | Peak at `FIT_RAISE_MAX` 2.0 (B2) | **PASS** (deviation 2) | `pk` at Sat 14:00: `formed: 128 entrants, joined True, group rank 4`; the Group tab lists the group ("Round 1: 14:30", overall rank 27). `peak-field.txt` from the stored edition: player 112,411 (39,084 / 39,217 / 34,110), bots 90,014-118,046, median 104,044 (player 1.08 × median); **26 bots out-power the player** (field indexes 1-26, 1.00-1.05 × the player). At 16:30: group rank 4, 216 points, overall rank 30. At 20:05: `1 knock-out rounds, final due, final rank 32`; the Upper Bracket shows stefan in the top 32 (qualified) and out in the first knock-out round. | `r5-arena`, `r5-peak`, `r5-peak-1630`, `r5-peak-2005`, `peak-field.txt`, `db-pk-formed.db`, `db-pk-1630.db`, `db-pk-ko.db` |
| 8 | Money cat at VIP 15 (W20 glance) | **PASS** | `v15`: Diamond Slots and Angel Card Flip in the row at 17:23 after 4 polls; `招财猫隐藏` 0, `招财猫显示` 4. | `v15-city-polls`, `logcat-v15-login.txt` |
| 13 | Flip cards after ≥ 2 polls (W20 glance) | **PASS** | `wc`: Angel Card Flip at login (16:39) and at 16:46 after 3 polls of the second login. | `wc-1-city`, `flip-wc` |
| 10 | Relaunch, restart, greps | **PASS** | `v0z`: force-stop, listener killed, restart (`server-v0z2`), relaunch (no `created character`); `dbdiff-restart.txt`: **`players.energy_at` and the training timers only**. Greps and unanswered ids as above. | `dbdiff-restart.txt`, `unans-37.txt` |

Findings (no repo code was changed):

1. **Row 2: patch 50 does not stop the Launch Fund timer.** After the window closes the closure's `self` reads nil
   for both `deadTimeTxt` and `updateTimeHandler` (the patch's guard is entered, so `deadTimeTxt` is gone), so
   `scheduler.unscheduleGlobal(self.updateTimeHandler)` gets nil and raises in `unscheduleScriptEntry`
   (`OpenFundUI.lua:30`). The timer is never removed and fails once a minute per closed window, as before the patch
   (run 36 row 15 at `:31`). Every close path does it (one tap, two taps, a reopened window). The patch's luajit test
   models the handle surviving on `self`; the client loses it. A fix would keep the handle in a local upvalue set
   from `scheduleGlobal`'s return and unschedule that. Not fixed here.
2. Row 3: the client's merchant flags (`isCome`/`isMeet`, `CCUserDefault`, keyed by player id + district) are shared
   by every copy; after run 35 they stood at "came, met", so `lm` showed no sign at its first login (`logcat-lm-login`:
   `com is << true`, `meet is << true`). A login on a copy whose timed stay had run out (`rs1`, `rs2`: `left player 1`,
   `5_2022`) cleared them and the sign showed. The legacy row without a store-2 row is not re-sent at login
   (`WARNING … not re-sent at login: no stores row`), which is what lets its sign show.
3. Row 3: the Purchase panel still reads "Cost 6880" for a legacy stay (stock text, `PurchasePanel.lua`); the server
   charges nothing.
4. `fc37.py` printed `pushed [(5, 2020)]` on the refused second `5_2133`; the server logged the login's `still in town
   … 5_2020 re-sent` just before, and B3's test asserts an empty outbox on 329987, so the push is the fake login's.

Deviations: (1) Rows 6, 7 and 9 of the plan (auto-inspire from a poll, Card Master ×10 and wheel boxes, the mailbox
frame) were not run: the brief named rows B1-B4, the relaunch/restart and greps and the two W20 glances; copies
`cm2`, `t2` and the mailbox copy were not built. (2) Row 5 by the owner's decision after the plan: `FIT_RAISE_MAX` 2.0,
one edition only; no no-fit replay, no ≤ 1.3 × check. (3) Row 3 needed merchant reset logins (`rs1`, `rs2`, finding
2); `lm` has no store-2 row; the `lm` purchase and its `dbdiff` come from `server-lm2` (the first `lm` login showed no
sign). (4) Row 4: the `s60` panel shows both sweep buttons; Sweep 10 times answers with the stock top-up tip and sends
nothing (the plan expected ×1 only); the `fc37.py` check used stage 10000, the client sweeps Death Mine 10022. (5)
`fc37.py` logins move `energy_at` on the copy, so "nothing written" means nothing beyond that. (6) Flip cards and
the money cat ran as glances (rows 13 and 8 numbered as in run 36).

Not verified: rows 6, 7, 9; the ≤ 1.3 × / ≤ 2.0 × raise bound per team (no replay); the qualify rate over seeds; a
fixed patch 50.

Files (all in `C:/tmp/loa-run37/`, beside C2's `build_assets.log`, `gradle.log`, `c2-launch.png`, `apk-sha.txt`,
`apk-dates.txt`): copies, `db-before-*`, `db-after-*`, `db-pk-{formed,1630,ko}.db`, `QA-DELETE-ME-*.txt` (16);
`server-*.{err,out}.log` (36), `logcat-*.txt` (37), `startpid-*.txt`, `sha1-{before,after}.txt`, `patches.txt`,
`export-sha.txt`, `hcount.log`, `mkprep.log`, `mkprep2.log`, `dbdiff-*.txt`, `itemdiff-*.txt`, `fc37-*.log`,
`peak-field.txt`, `client-errors.log`, `unans-37.txt`. Helpers as run 36 with paths changed, `mkprep.py`,
`mkprep2.py`, `peakfield.py`, `srv/acc_37.py`, `srv/fc37.py`. Frames: `C:/tmp/loa-run37/frames/` (37 kept).

### Run 37b (11-12-2026): run 37 row 2 recheck, the Launch Fund timer after patch 50's fix

Server and APK: **`1c70601`** (`plan-b2-wave21` off 3fdf426: `fix(client): patch 50 keeps the Launch Fund timer handle
in a local (run 37 row 2)`; the tick captures `local fundTick` from `scheduleGlobal` and unschedules that,
`self.updateTimeHandler` is no longer set), exported with `git archive 1c70601` into `C:/tmp/loa-run37b/srv/`
(`export-sha.txt` `1c7060187edaf504725bf82a3f4ad3fb73c9c224`), plain `.stock` copy (`robocopy /E`, 521 MB).
`build_assets` printed the same 61 `patched` lines as run 37; the built `OpenFundUI.lua` carries `fundTick`; gradle
`BUILD SUCCESSFUL`. APK SHA-256 `88ac1f963e51802a1c12a817d853fd94af3d2c0ae6d9bdb0b18b92aad487191f`, `adb install -r`,
**`lastUpdateTime 2026-12-11 17:40:01`** (`apk-sha.txt`, `apk-dates.txt`). `data/player.db` SHA-1 `62c197ee…` at 17:40:22
and at 17:52:36. Emulator pid 29116 left running, app force-stopped, listener 37688 killed by pid, nothing on 8112.

Copy: `wc.db` by `mkprep37b.py` = run 37's `wc` recipe; SHA-1 `20a28886c2be7e6f65702e4ff401100bc223ad7f`, equal to run 37's
`wc.db`. One server run, `server-wc`, real clock.

| # | Row | Result | What I saw | Evidence |
|---|---|---|---|---|
| 2 | Launch Fund timer (patch 50, fixed) | **PASS** | Open 17:45:33 ("29 Days 23 Hour 59"); kept open 72 s, then "... 23 Hour 58", so the countdown still ticks while the window is open. Close and reopen three times (single X tap, two quick taps, single tap), city until 17:52:05 (5 min after the first close). Logcat: 3 × `打开ui ... OpenFundUI`, 3 × `新手引导 > OpenFundUI 清除成功`; **`LUA ERROR` 0**, `FATAL` 0, `unscheduleScriptEntry` 0; no `client-errors.log`. (Run 37: `LUA ERROR` at `:30` every minute per closed window.) | `fund-open-a`, `fund-tick-pair`, `fund-closed1`, `fund-reclosed`, `fund-after-wait`, `logcat-fund.txt`, `fund-times.txt` |

Server `Traceback|ERROR` 0 in `server-wc.{err,out}.log`; logcat 32,847 lines, the poll `id_5_2039` sent 6 times over the
wait. Run 37 row 2 is closed.

Files (all in `C:/tmp/loa-run37b/`): `wc.db`, `db-before-wc.db`, `db-after-fund.db`, `QA-DELETE-ME-wc.txt`,
`mkprep37b.py`, `server-wc.{err,out}.log`, `logcat-fund.txt`, `fund-times.txt`, `sha1-{before,after}.txt`,
`apk-sha.txt`, `apk-dates.txt`, `export-sha.txt`, `build_assets.log`, `gradle.log`, `robocopy.log`. Frames:
`C:/tmp/loa-run37b/frames/` (9 kept).

### Pre-launch checklist for the next run

1. **Move `data/player.db` aside, never delete it.** Since the 26-11-2026 junction wipe the worlds
   beside it are `data/player.db.pre-w2-acc2`, `data/player.db.pre-boss-diag` and
   `data/player.db.pre-w3-acc2`; `plan-a-2026-10-21` (Stefan's Plan A character), `b1-run*`,
   `pre-b2-acc*`, `pre-w2-acc1` and `stage3-fresh-char` are lost. Before removing any worktree or
   export folder, unlink its `.stock` / `data` junctions first (`cmd /c rmdir <link>`), because
   `git worktree remove` deletes through them.
2. **Win stage 1-1 with the support hero.** It joins by itself — the server log says
   `stage 10000 is a newbie fight, support hero 1103009 joins at position N` and the logcat says
   `support unit from server at place` — and run 6 won 1-1 and 1-2 with it, where three level-1
   heroes lose even with every ultimate fired (runs 4 and 5). Tap the glowing cards and advance the
   waves promptly; put the wave-advance point `1938 530` in the tap cycle, and use the four-card
   row `667 901 / 901 901 / 1134 901 / 1368 901` (it re-centres when the support unit joins).
3. **Then the restart-persistence pass:** force-stop and relaunch the app, then stop and restart the
   server, and diff the DB before and after (only energy may move, by the 360 s regen).
4. **Both of these must come out zero:** `grep -c Traceback data/server.log` and
   `adb logcat | grep "LUA ERROR"`.
5. **Start a fresh world for real play** (final audit S-501). A used emulator keeps client-side flags
   keyed by player id + district in `CCUserDefault` (merchant `isCome`/`isMeet`/`isShouldGo`, `shen*`,
   `ENTER_NEXT_LEVEL`, `IS_HAVE_NOTICE_DEVIL_TRY_SWEEP`, `First_RedPack*`, line-up keys; run 37
   finding 2, `docs/TODO.md:1084`), and a new `data/player.db` hands out the same player id again, so
   the new world inherits them. With the server stopped: move `data/player.db` into `data/backups/`
   (e.g. `player-before-fresh-world-<yyyy-mm-dd-HHMM>.db`; startup pruning never deletes that name),
   then `adb shell pm clear bg.stefan.loa` before the first launch. `tools/play.ps1 -FreshWorld` does
   both after a typed `YES`. The server copies `data/player.db` to `data/backups/player-<date>.db` at
   every start and logs to `data/logs/server-<date>.log` (settings.toml `[backup]`, `[log]`);
   `docs/PLAYING.md` is the player-facing version.
