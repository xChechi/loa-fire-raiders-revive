import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from client.build_assets import ALL_PATCHES, PATCHES, PatchNotFound, apply_patches, main
from client.patches import ui_generic, ui_growth, ui_heroes, ui_items, ui_world

STOCK_SCRIPTS = Path(".stock/assets/scripts")
BATTLE_FACTORY = "scripts/app/game/view/scenes/battleScene/type/BattleFactoryBase.lua"
TOUCHED = (
    "scripts/main.lua",
    "scripts/app/MyApp.lua",
    "scripts/app/game/view/scenes/GameLoginScene.lua",
    "scripts/sdk/LuaSuperSDKManager.lua",
    "scripts/upgrade/upgrade.lua",
    BATTLE_FACTORY,
    "scripts/app/game/utils/MMGUICreator.lua",
    "scripts/app/game/view/ui/roleUI/RoleUIInfoPanel.lua",
    "scripts/app/game/view/ui/bag/BagLeftPanel.lua",
    "scripts/app/game/view/ui/LevelDes.lua",
    "scripts/app/game/framework/MMPlayerUpgradePanel.lua",
    "scripts/app/game/view/ui/RoleUI.lua",
    "scripts/app/game/manager/guide/NewGuideTalkPanel.lua",
    "scripts/app/game/view/ui/des/DesSweepPanel.lua",
    "scripts/app/game/view/ui/roleListUI/RoleListRoleRender.lua",
    "scripts/app/game/view/ui/angel/AngelPreviewDes.lua",
    "scripts/app/game/view/ui/email/EmailRenderBox.lua",
    "scripts/app/game/utils/MMTools.lua",
    "scripts/app/game/view/ui/normalShop/NormalShopRender.lua",
    "scripts/app/game/framework/MMAwardDropItem.lua",
    "scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua",
    "scripts/app/game/net/MMMsgDispatcher.lua",
    "scripts/app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua",
    "scripts/app/game/view/ui/sociaty/sociatyMain/SociatyMainEmailDetailedPanel.lua",
    "scripts/app/game/view/scenes/MainScene.lua",
    "scripts/app/game/view/scenes/mainScene/GameSceneOtherPanel.lua",
    "scripts/app/game/view/ui/guildBattle/IslandsChallengeUI.lua",
    "scripts/app/game/manager/DataManager.lua",
    "scripts/app/game/view/ui/sociaty/sociatyRentLine/SociatyRentLineRenderBox.lua",
    "scripts/app/GameGlobal.lua",
    "scripts/app/game/view/ui/sociaty/sociatyBanneret/BanneretItemTip.lua",
    "scripts/app/game/view/ui/sociaty/sociatyBanneret/BanneretAdvancePanel.lua",
    "scripts/app/game/view/ui/RechargeUI.lua",
    "scripts/app/game/view/ui/recharge/RechargeUpPanel.lua",
    "scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua",
    "scripts/app/game/view/ui/newtask/TaskBasePanel.lua",
    "scripts/app/game/view/ui/recharge/RechargePage.lua",
    "scripts/app/game/view/ui/OpenFundUI.lua",
    "scripts/app/game/framework/components/button/MMSButton.lua",
    "scripts/app/game/view/scenes/battleScene/BattleHeroItem.lua",
)
# Files the per-area modules (client/patches) patch join the fixture on their
# own, so an area agent never has to edit this list.
TOUCHED = tuple(dict.fromkeys(TOUCHED + tuple(p.relpath for p in ALL_PATCHES)))


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    """A fixture copy of only the Lua files the patches touch."""
    root = tmp_path / "assets"
    for rel in TOUCHED:
        src = STOCK_SCRIPTS / rel[len("scripts/") :]
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
    return root


def test_every_old_string_occurs_exactly_once_in_the_stock_file(assets: Path) -> None:
    for patch in ALL_PATCHES:
        text = (assets / patch.relpath).read_text(encoding="utf-8")
        assert text.count(patch.old) == 1, patch.relpath + " :: " + patch.old[:60]


def test_apply_patches_rewrites_every_touched_file(assets: Path) -> None:
    changed = apply_patches(assets, server_ip="192.168.1.50", username="stefan", port=8112)
    assert sorted(set(changed)) == sorted(TOUCHED)

    main_lua = (assets / "scripts/main.lua").read_text(encoding="utf-8")
    assert "        CONFIG_DEVELOP = 1;\n" in main_lua
    assert "        CONFIG_UPGRADE_PROCESS = 0;\n" in main_lua

    scene = (assets / "scripts/app/game/view/scenes/GameLoginScene.lua").read_text(
        encoding="utf-8"
    )
    assert 'socket_domain = "192.168.1.50"' in scene
    assert "self:getRecommendServerIds();" not in scene
    assert "self:checkNotice();" not in scene
    assert "    self.privacyCheckBtnSelected = true\n" in scene

    sdk = (assets / "scripts/sdk/LuaSuperSDKManager.lua").read_text(encoding="utf-8")
    assert "comSdk_checkVersionCallback_event" in sdk
    assert 'uid = "stefan"' in sdk
    assert 'luaj.callStaticMethod(self.javaSDKClass, "login", {}, "()V");' not in sdk

    app = (assets / "scripts/app/MyApp.lua").read_text(encoding="utf-8")
    assert "scheduler.performWithDelayGlobal(function() self:initLogin(); end, 0.1);" in app

    assert '        lfs.mkdir(wrireUrl .. "/upgrade");\n' in app

    upgrade = (assets / "scripts/upgrade/upgrade.lua").read_text(encoding="utf-8")
    assert "\tg_sdkManager:checkVersion();\n" in upgrade


def test_upgrade_calls_checkversion_after_the_listener_is_registered(
    assets: Path,
) -> None:
    """Nothing in the stock Lua ever calls checkVersion on Android.

    The channel SDK's Java side fires the init/version callbacks through the
    handler registered by lua_setCallBack; our stub never does. upgrade:init
    therefore has to kick checkVersion itself, and the kick has to come after
    its own comSdk_checkVersionCallback_event listener exists, or the event
    patch 7 dispatches has nobody to deliver to.
    """
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    upgrade = (assets / "scripts/upgrade/upgrade.lua").read_text(encoding="utf-8")

    listener = upgrade.index('addEventListener("comSdk_checkVersionCallback_event"')
    kick = upgrade.index("g_sdkManager:checkVersion();")
    assert listener < kick

    # And the event that kick produces is the local dispatch, not a Java call.
    sdk = (assets / "scripts/sdk/LuaSuperSDKManager.lua").read_text(encoding="utf-8")
    assert 'luaj.callStaticMethod(self.javaSDKClass, "checkVersion", {}, "()V");' not in sdk
    assert 'dispatchEvent("comSdk_checkVersionCallback_event"' in sdk


def test_the_db_copy_creates_its_target_directory(assets: Path) -> None:
    """files/upgrade/ is made by MMUpdater:setVersion, which patch 2 skips.

    MyApp:updateDB io.opens files/upgrade/<name>.db for writing and never
    checks the handle, so a missing directory is a nil-index Lua error that
    kills the boot one frame before the login scene. Make the directory.
    """
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    app = (assets / "scripts/app/MyApp.lua").read_text(encoding="utf-8")

    mkdir = app.index('lfs.mkdir(wrireUrl .. "/upgrade")')
    write = app.index('pfp = io.open(wrireUrl  .."/upgrade/" .. key ..".db", "wb")')
    assert mkdir < write


def test_no_placeholder_survives(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.0.1", username="stefan", port=8112)
    for rel in TOUCHED:
        text = (assets / rel).read_text(encoding="utf-8")
        assert "__LOA_SERVER_IP__" not in text
        assert "__LOA_USERNAME__" not in text
        assert "__LOA_SERVER_PORT__" not in text


def test_applying_twice_raises_instead_of_double_patching(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.0.1", username="stefan", port=8112)
    with pytest.raises(PatchNotFound):
        apply_patches(assets, server_ip="10.0.0.1", username="stefan", port=8112)


@pytest.mark.parametrize("eol", ["\r\n", "\n"])
def test_apply_patches_keeps_each_file_line_ending(tmp_path: Path, eol: str) -> None:
    """A CRLF file stays CRLF, an LF file stays LF: only the patched lines differ."""
    root = tmp_path / "assets"
    for rel in TOUCHED:
        src = STOCK_SCRIPTS / rel[len("scripts/") :]
        text = src.read_text(encoding="utf-8")  # universal newlines -> "\n"
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(text.replace("\n", eol).encode("utf-8"))

    apply_patches(root, server_ip="10.0.0.1", username="stefan", port=8112)

    for rel in TOUCHED:
        raw = (root / rel).read_bytes()
        assert raw.count(b"\n") > 0, rel
        if eol == "\r\n":
            assert raw.count(b"\r\n") == raw.count(b"\n"), rel + " lost CRLF"
        else:
            assert b"\r" not in raw, rel + " gained CR"

    scene = (root / "scripts/app/game/view/scenes/GameLoginScene.lua").read_bytes()
    assert b'socket_domain = "10.0.0.1"' in scene
    main_lua = (root / "scripts/main.lua").read_bytes()
    assert b"CONFIG_DEVELOP = 1;" in main_lua


def test_the_settings_port_lands_in_the_generated_lua(tmp_path: Path) -> None:
    """The server list's socket_port comes from settings.toml, not from a literal.

    main() prints `{s.host}:{s.port}`, so a port that is only true in the banner
    and not in the Lua would send the client to the wrong socket.
    """
    stock = tmp_path / "stock"
    for rel in TOUCHED:
        src = STOCK_SCRIPTS / rel[len("scripts/") :]
        dst = stock / "assets" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
    (stock / "assets/res").mkdir(parents=True)
    (stock / "assets/fonts").mkdir(parents=True)
    (stock / "lib/armeabi").mkdir(parents=True)
    (stock / "lib/armeabi/libgame.so").write_bytes(b"\x7fELF fake")

    settings = tmp_path / "settings.toml"
    settings.write_text(
        "[paths]\n"
        f'stock_dir = "{stock.as_posix()}"\n'
        'db_path = "data/player.db"\n'
        "[net]\n"
        'host = "10.0.0.7"\n'
        "port = 8113\n"
        "[account]\n"
        'username = "stefan"\n'
        "[player]\n"
        "guide_id = 0\n",
        encoding="utf-8",
    )
    dest_assets = tmp_path / "out/assets"

    assert main([
        "--settings", str(settings),
        "--assets", str(dest_assets),
        "--jnilibs", str(tmp_path / "out/jniLibs"),
    ]) == 0

    scene = (dest_assets / "scripts/app/game/view/scenes/GameLoginScene.lua").read_text(
        encoding="utf-8"
    )
    assert "socket_port   = 8113," in scene
    # the patched block's own spacing; the stock sample list writes
    # "socket_port =   8112," and those four entries are untouched
    assert "socket_port   = 8112," not in scene
    assert 'socket_domain = "10.0.0.7"' in scene


def test_documented_entry_point_builds_a_miniature_tree(tmp_path: Path) -> None:
    """`py -3.14 -m client.build_assets` is the documented invocation; drive it."""
    stock = tmp_path / "stock"
    (stock / "assets/res").mkdir(parents=True)
    (stock / "assets/fonts").mkdir(parents=True)
    (stock / "assets/res/marker.txt").write_text("res", encoding="utf-8")
    (stock / "assets/fonts/marker.txt").write_text("font", encoding="utf-8")
    (stock / "assets/debug.txt").write_text("debug", encoding="utf-8")
    for rel in TOUCHED:
        src = STOCK_SCRIPTS / rel[len("scripts/") :]
        dst = stock / "assets" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
    (stock / "lib/armeabi").mkdir(parents=True)
    (stock / "lib/armeabi/libgame.so").write_bytes(b"\x7fELF fake")

    settings = tmp_path / "settings.toml"
    settings.write_text(
        "[paths]\n"
        f'stock_dir = "{stock.as_posix()}"\n'
        'db_path = "data/player.db"\n'
        "[net]\n"
        'host = "10.0.0.7"\n'
        "port = 8112\n"
        "[account]\n"
        'username = "stefan"\n'
        "[player]\n"
        "guide_id = 0\n",
        encoding="utf-8",
    )
    dest_assets = tmp_path / "out/assets"
    dest_jnilibs = tmp_path / "out/jniLibs"

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "client.build_assets",
            "--settings", str(settings),
            "--assets", str(dest_assets),
            "--jnilibs", str(dest_jnilibs),
        ],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("patched ") == len(ALL_PATCHES)
    assert "copied libgame.so" in proc.stdout

    scene = (dest_assets / "scripts/app/game/view/scenes/GameLoginScene.lua").read_text(
        encoding="utf-8"
    )
    assert 'socket_domain = "10.0.0.7"' in scene
    assert (dest_assets / "res/marker.txt").exists()
    assert (dest_assets / "fonts/marker.txt").exists()
    assert (dest_assets / "debug.txt").exists()
    assert (dest_jnilibs / "armeabi-v7a/libgame.so").read_bytes() == b"\x7fELF fake"


def test_patch_11_builds_the_servers_support_unit_in_the_attacker_team(
    assets: Path,
) -> None:
    """getAttackers creates a unit per entry of the local line-up only.

    The support hero of the newbie fights (variables.NEW_FIGHT_HELP_HERO, Task
    19) exists in team_base.units and nowhere on the client, so without this
    patch it is never built and never fights. The inserted block mirrors the
    UNIT_SERVER_FIGHT branch of initUnitData for info.type 3 and has to run
    before the stock line that freezes the team into self.attackers.
    """
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    lua = (assets / BATTLE_FACTORY).read_text(encoding="utf-8")

    assert lua.count("roleData:initByServerFightHero(serverInfo,false)") == 1
    built = lua.index("roleData:initByServerFightHero(serverInfo,false)")
    # The stock loop over self.data.attacker still runs first, and the stock
    # line that publishes the team still runs last.
    assert lua.index("for k,v in pairs(self.data.attacker) do") < built
    assert built < lua.index("        self.attackers=attackers;")
    # Only a server unit with no local counterpart is added.
    assert "attackers.units[place]==nil" in lua


def test_english_overlay_replaces_the_chinese_language_files_and_dbs(tmp_path: Path) -> None:
    from client.build_assets import overlay_english

    assets = tmp_path / "assets"
    (assets / "res/language").mkdir(parents=True)
    (assets / "res/data/split").mkdir(parents=True)
    (assets / "res/language/Language_cn.lua").write_text("cn", encoding="utf-8")
    (assets / "res/language/Language_start_cn.lua").write_text("cn start", encoding="utf-8")
    (assets / "res/data/split/item_info.db").write_bytes(b"cn db")
    (assets / "res/data/split/only_stock.db").write_bytes(b"stock")
    en = tmp_path / "en"
    (en / "assets/res/language").mkdir(parents=True)
    (en / "assets/res/data/split").mkdir(parents=True)
    (en / "assets/res/language/Language_en.lua").write_text("en", encoding="utf-8")
    (en / "assets/res/language/Language_start_en.lua").write_text("en start", encoding="utf-8")
    (en / "assets/res/data/split/item_info.db").write_bytes(b"en db")
    (assets / "scripts/app").mkdir(parents=True)
    (assets / "scripts/app/Scene.lua").write_text("cn lua", encoding="utf-8")
    (assets / "scripts/app/Other.lua").write_text("untouched", encoding="utf-8")
    (en / "assets/scripts/app").mkdir(parents=True)
    (en / "assets/scripts/app/Scene.lua").write_text("en lua", encoding="utf-8")

    assert overlay_english(en, assets) == 4
    assert (assets / "scripts/app/Scene.lua").read_text(encoding="utf-8") == "en lua"
    assert (assets / "scripts/app/Other.lua").read_text(encoding="utf-8") == "untouched"

    assert (assets / "res/language/Language_cn.lua").read_text(encoding="utf-8") == "en"
    assert (assets / "res/language/Language_start_cn.lua").read_text(encoding="utf-8") == "en start"
    assert (assets / "res/data/split/item_info.db").read_bytes() == b"en db"
    assert (assets / "res/data/split/only_stock.db").read_bytes() == b"stock"
    assert not (assets / "res/language/Language_en.lua").exists()


def test_english_overlay_ships_the_redrawn_images_over_the_stock_ones(tmp_path: Path) -> None:
    from client.build_assets import overlay_english

    assets = tmp_path / "assets"
    (assets / "res/language").mkdir(parents=True)
    (assets / "res/data/split").mkdir(parents=True)
    (assets / "res/assets/ui/mainSceneImg").mkdir(parents=True)
    (assets / "res/assets/ui/mainSceneImg/mainBtnRank.png").write_bytes(b"cn png")
    (assets / "res/assets/ui/other.png").write_bytes(b"stock png")
    en = tmp_path / "en"
    (en / "assets/res/language").mkdir(parents=True)
    (en / "assets/res/data/split").mkdir(parents=True)
    (en / "assets/res/language/Language_en.lua").write_text("en", encoding="utf-8")
    (en / "assets/res/language/Language_start_en.lua").write_text("en", encoding="utf-8")
    (en / "assets/res/assets/ui/mainSceneImg").mkdir(parents=True)
    (en / "assets/res/assets/ui/mainSceneImg/mainBtnRank.png").write_bytes(b"en png")

    assert overlay_english(en, assets) == 3
    assert (assets / "res/assets/ui/mainSceneImg/mainBtnRank.png").read_bytes() == b"en png"
    assert (assets / "res/assets/ui/other.png").read_bytes() == b"stock png"


def test_english_overlay_ships_the_english_story_scripts(tmp_path: Path) -> None:
    from client.build_assets import overlay_english

    assets = tmp_path / "assets"
    (assets / "res/language").mkdir(parents=True)
    (assets / "res/data/split").mkdir(parents=True)
    (assets / "res/assets/story").mkdir(parents=True)
    (assets / "res/assets/story/Story_1001.lua").write_text("cn story", encoding="utf-8")
    (assets / "res/assets/story/Story_2001.lua").write_bytes(b"gbk story")
    en = tmp_path / "en"
    (en / "assets/res/language").mkdir(parents=True)
    (en / "assets/res/data/split").mkdir(parents=True)
    (en / "assets/res/language/Language_en.lua").write_text("en", encoding="utf-8")
    (en / "assets/res/language/Language_start_en.lua").write_text("en", encoding="utf-8")
    (en / "assets/res/assets/story").mkdir(parents=True)
    (en / "assets/res/assets/story/Story_1001.lua").write_text("en story", encoding="utf-8")

    assert overlay_english(en, assets) == 3
    assert (assets / "res/assets/story/Story_1001.lua").read_text(encoding="utf-8") == "en story"
    assert (assets / "res/assets/story/Story_2001.lua").read_bytes() == b"gbk story"


def test_english_overlay_without_writer_output_fails_loudly(tmp_path: Path) -> None:
    from client.build_assets import overlay_english

    with pytest.raises(FileNotFoundError, match="localise.write"):
        overlay_english(tmp_path / "missing", tmp_path / "assets")


def test_patch_13_places_hero_values_after_their_labels(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / "scripts/app/game/view/ui/roleUI/RoleUIInfoPanel.lua").read_text(
        encoding="utf-8"
    )
    for x, y, i in ((420, 480, 4), (420, 440, 3), (475, 400, 2), (475, 360, 1)):
        assert f"math.max({x}, 364 + self.descLabel[{i}]:getContentSize().width)" in panel
    # the labels exist before the values that measure them
    assert panel.index("self.descLabel[i] = stcTfd") < panel.index("math.max(420")


def test_patch_14_right_anchors_the_bag_owned_label(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    bag = (assets / "scripts/app/game/view/ui/bag/BagLeftPanel.lua").read_text(encoding="utf-8")
    assert "self.stc1:setAnchorPoint(ccp(1, 0.5)); self.stc1:setPositionX(206);" in bag


def test_patch_15_keeps_the_stage_story_above_the_drops_panel(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    des = (assets / "scripts/app/game/view/ui/LevelDes.lua").read_text(encoding="utf-8")
    # Fitted to 110 in patch 12's line measure, drawn in 140 (the label clips
    # to its box and the engine's lines are taller than the measure).
    assert ("local desc = g_cocoGUI_creator:add_txt_mm(26, self.levelInfo.description, "
            "163 - 15, 280, self.widgetBg, cc.size(500, 110),") in des
    assert des.index("cc.size(500, 110),") < des.index("desc:setDimensions(cc.size(500, 140))")


def test_patch_23_shrinks_long_hero_list_names_to_end_before_the_class_badge(
    assets: Path,
) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    render = (assets / "scripts/app/game/view/ui/roleListUI/RoleListRoleRender.lua").read_text(
        encoding="utf-8"
    )
    fit = ("local w = self.nameTfd:getContentSize().width; "
           "self.nameTfd:setScale(w > 142 and 142 / w or 1)")
    assert render.count(fit) == 1
    assert render.index("self.nameTfd:setString(tempHeroName);") < render.index(fit)


def test_patch_24_moves_the_angel_name_left_of_the_locked_and_level_label(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    des = (assets / "scripts/app/game/view/ui/angel/AngelPreviewDes.lua").read_text(
        encoding="utf-8"
    )
    assert "self.angelInfo.name, 12 - 34 - 24, 60 + 30, self.bgImg" in des


def test_patch_16_right_aligns_the_consent_line(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    scene = (assets / "scripts/app/game/view/scenes/GameLoginScene.lua").read_text(encoding="utf-8")
    assert "txt1:setAnchorPoint(ccp(1, 0.5)); txt1:setPositionX(30);" in scene


def test_patch_17_keeps_the_rebirth_requirement_after_its_label(assets: Path) -> None:
    # updateReBirthInfo moves the "Lv.55" value back to x 475 on every
    # refresh, over the wider English label; patch 13 alone is undone there.
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / "scripts/app/game/view/ui/roleUI/RoleUIInfoPanel.lua").read_text(
        encoding="utf-8"
    )
    assert "self.nextReBirthLvTfd:setPosition(ccp(475,360))" not in panel
    assert ("self.nextReBirthLvTfd:setPosition(ccp(math.max(475, 364 + "
            "self.descLabel[1]:getContentSize().width),360))") in panel


def test_patch_16_moves_the_consent_checkbox_left_of_the_longer_line(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    scene = (assets / "scripts/app/game/view/scenes/GameLoginScene.lua").read_text(encoding="utf-8")
    moved = "self.privacyCheckBtn:setPositionX(30 - txt1:getContentSize().width - 22);"
    assert moved in scene
    # after both the checkbox and the consent line exist
    assert scene.index("self.privacyCheckBtn:setPosition(ccp(-200,110))") < scene.index(moved)
    assert scene.index('createLabel("我已详细阅读并同意"') < scene.index(moved)


def test_patch_18_shrinks_long_level_up_labels_to_end_before_the_value(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / "scripts/app/game/framework/MMPlayerUpgradePanel.lua").read_text(
        encoding="utf-8"
    )
    # one scale for every row: the widest of the five row names (T-248)
    fit = ('local w = 0; for _, k in ipairs({"d00273", "c00155", "c00156", "c00157", "c00158"}) do '
           "local s = g_lan:getTxt(k); w = math.max(w, CCLabelTTF:create(s, txt1:getFontName(), 36)"
           ":getContentSize().width + 2 * #s) end; "
           "if w > 170 then txt1:setScale(170 / w) end")
    assert fit in panel
    assert panel.index("box:addNode(txt1);") < panel.index(fit) < panel.index("local txt2")


def test_patch_19_gives_the_hero_side_tabs_a_longer_trimmed_label(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    ui = (assets / "scripts/app/game/view/ui/RoleUI.lua").read_text(encoding="utf-8")
    assert "CCSize(33, 80)" not in ui
    assert ('createMMLabel((tempTabTxtAry[k]:gsub("%s+$", "")), 24, ccp(-19, -15), '
            "CCSize(33, 96), ui.TEXT_ALIGN_LEFT, true); "
            "tabTfd1:setDimensions(CCSize(0, 0));") in ui


def test_patch_20_keeps_the_guide_talk_inside_its_bubble(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    talk = (assets / "scripts/app/game/manager/guide/NewGuideTalkPanel.lua").read_text(
        encoding="utf-8"
    )
    assert 'createMMLabel("", 28, ccp(-50,-107), CCSizeMake(300, 90),nil,false);' in talk
    # the stock 120-high box's top kept: bottom 30 higher (T-240: at 100 a
    # fourth line sat on the bubble's bottom border)
    assert "self.tf:setPosition(ccp(-50,-77));" in talk
    assert "self.tf:setPosition(ccp(-245,-77));" in talk
    assert ",-92)" not in talk


def test_patch_21_shrinks_the_rebirth_count_to_end_before_the_side_tabs(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    info = (assets / "scripts/app/game/view/ui/roleUI/RoleUIInfoPanel.lua").read_text(
        encoding="utf-8"
    )
    fit = ("local room = 610 - self.reBirthLvTfd:getPositionX(); "
           "local w = self.reBirthLvTfd:getContentSize().width; "
           "self.reBirthLvTfd:setScale(w > room and room / w or 1)")
    assert info.count(fit) == 1
    assert info.index("self.reBirthLvTfd:setString(tostring(rebirthLv)") < info.index(fit)


def test_patch_22_shrinks_the_sweep_unlock_line_to_end_before_the_challenge_button(
    assets: Path,
) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    sweep = (assets / "scripts/app/game/view/ui/des/DesSweepPanel.lua").read_text(
        encoding="utf-8"
    )
    assert "local txt_node, txt_w = g_gameUI_Tools:createContentNode(txtTable)" in sweep
    assert "if txt_w and txt_w > 430 then txt_node:setScale(430 / txt_w) end" in sweep


def test_patch_25_lays_the_mailbox_row_out_from_its_measured_labels(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    box = (assets / "scripts/app/game/view/ui/email/EmailRenderBox.lua").read_text(
        encoding="utf-8"
    )
    # the subject starts after the measured "Subject:" label and ends by x 530
    subject = ("local sx = 100 + tf_title:getContentSize().width + 8; "
               "tf_title1:setAnchorPoint(ccp(0, 1)); tf_title1:setPosition(ccp(sx, 80 + 28)); "
               "tf_title1:setTextAreaSize(CCSize(530 - sx, 56))")
    assert box.count(subject) == 1
    assert box.index("tf_title1:setColor(g_colorManager.C3_GREEN);") < box.index(subject)
    # the date and "Remaining N Days" end at x 705, each part after the last
    assert "tf_2:setAnchorPoint(ccp(1, 1)); tf_2:setPosition(ccp(705, 80 + 28))" in box
    assert "tf_2:setPosition(ccp(700, 20))" not in box
    assert "tf_2:setPositionY(20 + 28)" in box
    days = "for _, t in ipairs({tf_5, tf_4, tf_3}) do"
    assert box.count(days) == 1
    assert box.index("tf_5:setColor(g_colorManager.C3_WHITE)") < box.index(days)


def test_patch_26_dates_read_day_month_year(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    tools = (assets / "scripts/app/game/utils/MMTools.lua").read_text(encoding="utf-8")
    assert ('timeStr = string.format("%02d-%02d-%04d", timeTab.day, timeTab.month, '
            "timeTab.year);") in tools
    assert 'timeTab.year .. "-" .. timeTab.month' not in tools


def test_patch_27_wraps_shop_slot_names_to_the_slot_width(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    render = (assets / "scripts/app/game/view/ui/normalShop/NormalShopRender.lua").read_text(
        encoding="utf-8"
    )
    assert ('self.nameTfd = g_cocoGUI_creator:createMMLabel("", 22, ccp(102, -100), '
            "CCSize(216, 56), ui.TEXT_ALIGN_CENTER); "
            "self.nameTfd:setVerticalAlignment(kCCVerticalTextAlignmentCenter);") in render
    # the wrapped lines are scaled to the 40 between the price plate and the
    # clip below, and the widest line to the 126 inside the store's clip edge (run 39)
    scale = ('for line in (self.nameTfd:getString() .. "\\n"):gmatch("(.-)\\n") do '
             "lines = lines + 1; widest = math.max(widest, CCLabelTTF:create(line, "
             "self.nameTfd:getFontName(), self.nameTfd:getFontSize()):getContentSize().width + 2 * #line) end; "
             "local h = CCLabelTTF:create(self.nameTfd:getString(), self.nameTfd:getFontName(), "
             "self.nameTfd:getFontSize()):getContentSize().height + 4; "
             "self.nameTfd:setScale(math.min(1, 40 / h, 126 / math.max(widest, 1)))")
    assert render.count(scale) == 1
    assert render.index("self.nameTfd:setString(itemData.itemVo.name);") < render.index(scale)


def test_patch_28_wraps_reward_names_to_the_reward_spacing(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    item = (assets / "scripts/app/game/framework/MMAwardDropItem.lua").read_text(
        encoding="utf-8"
    )
    assert ('self.itemInfo=g_cocoGUI_creator:createMMLabel("",24,nil,'
            "CCSize(196, 62),ui.TEXT_ALIGN_CENTER)") in item


def test_patch_29_lets_every_vip_level_create_a_guild(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    app = (assets / "scripts/app/MyApp.lua").read_text(encoding="utf-8")
    assert "MAX_CREATE_GUILD_VIP_LEVEL = 0\n" in app
    assert "MAX_CREATE_GUILD_VIP_LEVEL = 13" not in app


def test_patch30_lifts_the_chat_vip_gate(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    app = (assets / "scripts/app/MyApp.lua").read_text(encoding="utf-8")
    assert "MAX_CHAT_VIP_LEVEL  = 0\n" in app
    assert "MAX_CHAT_VIP_LEVEL  = 13" not in app
    # the guild gate on the line below keeps patch 29's value
    assert "MAX_CREATE_GUILD_VIP_LEVEL = 0\n" in app


def test_patch31_search_float_waits_for_the_list(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua"
    patch31 = [p for p in PATCHES
               if p.relpath == rel and 'local txt = g_lan:getTxt("h05010")' in p.old]
    assert len(patch31) == 1
    stock = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert stock.count(patch31[0].old) == 1
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # the 5_2614 listener no longer floats h05010 on any answer ...
    assert 'local txt = g_lan:getTxt("h05010")' not in panel
    # ... it binds a one-shot 5_2612 listener to a table of its own (which
    # removeEventTargetAll(panel) at closePanel does not drop), then closes
    # the panel and re-asks 5_2611 as stock did
    listen = panel.index(
        'g_socketListener:addEventListener("5_2612", function(target, event, list)')
    assert (listen < panel.index("    self:closePanel()\n")
            < panel.index('g_socketListener:sendMsg("5_2611",{})'))
    assert 'g_socketListener:removeEventListener("5_2612", once)' in panel
    assert "if f.name == name then" in panel
    assert 'g_alertManager:floatMsg2(g_lan:getTxt("h05010"))' in panel
    assert ("g_alertManager:floatMsg(g_dataManager:getErrorMessage(327960), "
            "g_colorManager.C3_YELLOW)") in panel


def test_patch34_search_takes_27_characters(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # the text field and the OK check both take the longest bot name,
    # "Silver Dragon Princess 2000" (27 characters)
    assert "self.inputTfd:setMaxLength(27);" in panel
    assert "setMaxLength(12)" not in panel
    assert ("        if len > 27 then\n"
            "            g_alertManager:popupMsg(g_dataManager:getErrorMessage(327964));\n"
            ) in panel
    assert "len > 6" not in panel
    assert 'g_lan:getTxt("c00062")' not in panel
    # patch 31's listener on the same file is still applied
    assert 'g_socketListener:addEventListener("5_2612", function(target, event, list)' in panel


def test_patch32_native_error_float_does_not_raise(assets: Path) -> None:
    rel = "scripts/app/game/net/MMMsgDispatcher.lua"
    stock = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert stock.count("self:autoHandleErrMsg(msg[status])") == 2
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    disp = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # msg[status] indexed the protobuf table with the undefined global (nil)
    # and asserted in protobuf.lua; both error branches now pass the code
    assert "msg[status]" not in disp
    assert disp.count('self:autoHandleErrMsg(msg["status"])') == 2
    # the float itself and the skipped success branch stay stock
    assert disp.count("g_alertManager:floatMsg(errMsg, g_colorManager.C3_YELLOW);") == 1
    assert disp.count("fun(target, socketEvent, msg)") == 2


def test_patch33_simple_player_refusal_closes_the_panel(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/challenge/ChallengeRoleDetailInfo.lua"
    patch33 = [p for p in PATCHES if p.relpath == rel]
    assert len(patch33) == 1
    stock = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert stock.count(patch33[0].old) == 1
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    info = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # the 5_2034 listener now runs on a native refusal too (isRecError), so
    # its else branch closes the panel and goes back (:563-566)
    assert ('g_socketListener:addEventListener("5_2034", self.getSimplePlayerInfoHdr, '
            "self, true);") in info
    assert 'addEventListener("5_2034", self.getSimplePlayerInfoHdr, self);' not in info
    assert "g_class.FunctionType:backChallengeUI();" in info


def test_patch35_friend_field_hint_names_the_friend(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/friendsChatUI/FriendFindPanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # d00135 "Up to 6 characters" contradicted patch 34's 27-character limit
    assert 'g_lan:getTxt("h05009"), ccp(inputBg' in panel
    assert "d00135" not in panel
    # at 24 the hint ran 178 px past the field's border (run 31a row d);
    # 17 is the measured size that fits
    assert 'createMMTextField(17, g_lan:getTxt("h05009"),' in panel
    assert "createMMTextField(24," not in panel
    # the nickname field shares d00135 and keeps it (6 is right there); no
    # patch touches ChangeNamePanel.lua, so it ships as stock
    assert all(not p.relpath.endswith("/ChangeNamePanel.lua") for p in PATCHES)
    names = STOCK_SCRIPTS / "app/game/view/ui/myGroupInfo/ChangeNamePanel.lua"
    assert 'g_lan:getTxt("d00135")' in names.read_text(encoding="utf-8")


def test_patch36_mail_float_waits_for_the_answer(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/sociaty/sociatyMain/SociatyMainEmailDetailedPanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    float_ = 'g_alertManager:floatMsg2(g_lan:getTxt("h12042"))'
    assert panel.count(float_) == 1
    listen = panel.index('g_socketListener:addEventListener("5_2818"')
    send = panel.index('g_socketListener:sendMsg("5_2817",{content = content})')
    # the float sits inside the 5_2818 listener, registered before the send,
    # and no send follows it
    assert listen < panel.index(float_) < send
    assert 'sendMsg("5_2817"' not in panel[panel.index(float_):send]
    assert panel.count('sendMsg("5_2817"') == 1
    # a one-shot listener on a table of its own, a leftover removed first
    once = "SociatyMainEmailDetailedPanel.mailSent"
    assert panel.count(f'g_socketListener:removeEventListener("5_2818", {once})') == 2
    assert panel.index(f'removeEventListener("5_2818", {once})') < listen
    assert f"end, {once})" in panel


def test_patch37_evening_switch_uses_sprite_frames(assets: Path) -> None:
    rel = "scripts/app/game/view/scenes/MainScene.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    scene = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # the stock lines handed a path string to setDisplayFrame (runs 14, 19,
    # 31a: "argument #2 is 'string'; 'CCSpriteFrame' expected") ...
    assert 'setDisplayFrame(g_load_assets.."ui/mainScene_bg_' not in scene
    # ... and paired bg_L with the right sprite and bg_R with the left one
    right = ('self._differenceRBG:setDisplayFrame(g_tools:getImgTexture('
             'g_load_assets.."ui/mainScene_bg_R_" .. '
             'g_roleData.mainSceneData.mainCityImgId .. ".png"));')
    left = ('self._differenceLBG:setDisplayFrame(g_tools:getImgTexture('
            'g_load_assets.."ui/mainScene_bg_L_" .. '
            'g_roleData.mainSceneData.mainCityImgId .. ".png"));')
    assert scene.count(right) == 1 and scene.count(left) == 1
    # the side sprites exist only when differenceWidth > 0 (:629-641)
    guard = scene.index("    if self._differenceRBG then\n")
    assert guard < scene.index(right) < scene.index(left)
    after = scene[scene.index(left) + len(left):]
    assert after.startswith("\n    end\n")
    # the back backdrop's line, already right in stock, follows unchanged
    assert after.index("self._backBg:setDisplayFrame(g_tools:getImgTexture(") < 40


def test_patch38_bubble_timer_guards_each_label(assets: Path) -> None:
    rel = "scripts/app/game/view/scenes/mainScene/GameSceneOtherPanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    timer = panel.index("self.legendsChatHandle = scheduler.performWithDelayGlobal(function()")
    body = panel[timer:panel.index("end,10.0)", timer)]
    # legendsLeaveChatShow (:364-376) already removed and nil'ed the labels
    # when the merchant is sent away (run 31a row b: :471 indexes nil chatTxt1)
    for field in ("chatTxt1", "chatTxt2", "chatTxt3", "legendschatBg"):
        assert (f"          if self.{field} then self.{field}:removeFromParent(); end\n"
                in body), field
        assert f"\n          self.{field}:removeFromParent();" not in body
        assert f"self.{field}=nil;" in body


def test_patch39_buy_alert_reads_the_next_price(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/guildBattle/IslandsChallengeUI.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    ui = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # the 150_2028 listener stores 150_2028.buy_rob_cost, which the buy alert
    # (:405, self.playerData.cost) reads; it kept 150_2016's 200 (run 31a f)
    listen = ui.index('g_socketListener:addEventListener("150_2028"')
    store = ui.index("        self.playerData.cost = msg.buy_rob_cost;\n")
    assert (listen < ui.index("self.playerData.rob_times = self.playerData.rob_times + 1;")
            < store < ui.index('g_socketManager:sendMsg( "150_2017"'))
    assert ui.count("self.playerData.cost = msg.buy_rob_cost;") == 1


def test_patch40_error_text_turns_backslash_n_into_newline(assets: Path) -> None:
    rel = "scripts/app/game/manager/DataManager.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    dm = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # 334108 holds a literal backslash-n; the parentheses keep gsub's first
    # return value only, so desc stays the second value
    assert '        return (string.gsub(mes.content, "\\\\n", "\\n")),mes.desc;\n' in dm
    assert "return mes.content,mes.desc;" not in dm
    assert 'return "no errcode "..errCode,"0"' in dm


def test_patch41_rent_line_fits_its_card(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/sociaty/sociatyRentLine/SociatyRentLineRenderBox.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    box = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # the "From <name>" line had no width and ran into the next card (run 31a
    # row d); a box no wider than the 224 card lets patch 12 wrap and shrink it
    line = ('\tlocal txt1 = g_cocoGUI_creator:createMMLabel(g_lan:getTxt("c00308").. '
            "self.data.renter_name , 20, ccp(110,74), CCSize(220, 56), "
            "ui.TEXT_ALIGN_CENTER); "
            "txt1:setVerticalAlignment(kCCVerticalTextAlignmentCenter); "
            "txt1:setScale(0.9);\n")
    assert line in box
    assert "self.data.renter_name , 24, ccp(110,70));" not in box
    # the name and Power lines stay as stock
    assert "createMMLabel(self.heroVO.name, 24, ccp(110,235));" in box
    assert 'createMMLabel(g_lan:getTxt("c00309").. self.data.hero_ability , 24, ccp(110,40));' in box


def test_patch42_error_report_encodes(assets: Path) -> None:
    rel = "scripts/app/GameGlobal.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    text = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # repeated string attachments = 14 needs a table: the stock "" made
    # protobuf.encode raise in ipairs (run 32a row l, variant 0); the
    # attachments-only variant encoded (1410 bytes) and reached the server
    assert '    param.attachments = (type(attachments) == "table" and attachments) or {};\n' in text
    assert 'param.attachments =attachments or "";' not in text
    # run 32a row l: every other field encoded as stock, so they stay stock
    assert "    param.category=category or 0;\n" in text
    assert ("    param.environment = tostring(CCApplication:sharedApplication()"
            ':getTargetPlatform() or "");\n') in text
    assert "    param.reported_on = g_timeManager:getTime();\n" in text


@pytest.mark.parametrize("rel, row", [
    ("scripts/app/game/view/ui/sociaty/sociatyBanneret/BanneretItemTip.lua", "self.data"),
    ("scripts/app/game/view/ui/sociaty/sociatyBanneret/BanneretAdvancePanel.lua", "laterInfo"),
])
def test_patch43_nobility_tip_rounds_the_shown_value(assets: Path, rel: str, row: str) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    text = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # level 26: 300 x 0.0333333 = 9.99999 and %d truncated it to "+9 sec"
    # (600 -> "+19 sec"); rounding to nearest reads 10 / 20, and every other
    # shown value of nobility_level_info is already a whole number
    assert (f'\t\t\tlocal specialNum = math.floor({row}["arg"..(i-1)]*{row}.show_ratio + 0.5)\n'
            in text)
    assert f'local specialNum = {row}["arg"..(i-1)]*{row}.show_ratio\n' not in text
    # the value still goes through des1's own %d
    assert f"vipItemTxt = string.format({row}.des1,specialNum)" in text


def test_patch44_ladder_equals_vip_module(assets: Path) -> None:
    import re

    from server.modules.vip import VIP_EXP

    rel = "scripts/app/game/manager/DataManager.lua"
    anchor = '  return tonumber( vipInfo["vip" .. vipLevel] )\n'
    patch44 = [p for p in PATCHES if p.relpath == rel and p.old == anchor]
    assert len(patch44) == 1
    # the Lua table the VIP page reads is the server's O-W18-2 ladder:
    # w18[n] is the exp VIP n needs (RechargeUpPanel.lua:62 asks for vip + 1)
    table = re.search(r"local w18 = \{([^}]*)\}", patch44[0].new)
    assert table is not None
    assert tuple(int(v) for v in table.group(1).split(",")) == VIP_EXP
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    dm = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    # VIP 0 (and anything past the ladder) falls through to stock row 10090
    assert ('  return w18[toint(vipLevel)] or tonumber( vipInfo["vip" .. vipLevel] )\n'
            in dm)
    assert dm.count("local w18 = {") == 1


def test_patch45_46_view_only(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    ui = (assets / "scripts/app/game/view/ui/RechargeUI.lua").read_text(
        encoding="utf-8").replace("\r\n", "\n")
    # every opener gets the privilege pages; addList (the g_sdkManager:pay
    # list) is built only when isView is false
    assert "    self.isView = true\n" in ui
    assert "    self.isView = false\n" not in ui
    assert "    if self.isView == false then\n      self:addList()\n" in ui
    # a caller's data.isView still overrides, as stock
    assert "      self.isView = data.isView\n" in ui
    up = (assets / "scripts/app/game/view/ui/recharge/RechargeUpPanel.lua").read_text(
        encoding="utf-8").replace("\r\n", "\n")
    # no switch from the privilege pages to the recharge list
    assert "    self.btn_chakan:setVisible(false)\n" in up
    assert "self.btn_chakan:setVisible(true)" not in up


def test_patch45_anchor_once_in_the_english_overlay() -> None:
    # The English overlay ships its own RechargeUI.lua (CRLF), and the
    # patches apply on top of it; data/ is gitignored, so this skips in a
    # worktree and runs in the main tree.
    en = Path("data/en/assets/scripts/app/game/view/ui/RechargeUI.lua")
    if not en.is_file():
        pytest.skip("data/en overlay absent")
    text = en.read_bytes().decode("utf-8").replace("\r\n", "\n")
    patch45 = [p for p in PATCHES if p.relpath == "scripts/app/game/view/ui/RechargeUI.lua"]
    assert len(patch45) == 1
    assert text.count(patch45[0].old) == 1


# Patches 47-49 are also run under luajit with a fake engine: just enough of
# quick's class() and the cocos objects the patched methods touch.
LUA_PRELUDE = r"""
print = function() end
function noop() end
function toint(v) return tonumber(v) or 0 end
function ccp(x, y) return {x = x, y = y} end
cc = {size = function(w, h) return {width = w, height = h} end, PACKAGE_NAME = "framework"}
dump, MMDump, trace, __Log, __LogI, __LogR, __LogE = noop, noop, noop, noop, noop, noop, noop
g_class = {MMEventNode = {}}
g_require_framework, g_require_utils, g_require_ui = "framework.", "utils.", "ui."
LOADED = {}
function requireN(path)
    for name, mod in pairs(LOADED) do
        if path:sub(-#name) == name then return mod end
    end
    return {}
end
function class(name, super)
    local cls = {__cname = name}
    if type(super) == "function" then
        cls.__create, cls.super = super, {ctor = noop}
    elseif type(super) == "table" then
        setmetatable(cls, {__index = super})
        cls.super, cls.__create = super, super.__create
    else
        cls.super = {ctor = noop}
    end
    cls.__index = cls
    function cls.new(...)
        local o = cls.__create and cls.__create(...) or {}
        local base = getmetatable(o)
        setmetatable(o, {__index = function(_, k)
            local v = cls[k]
            if v == nil and base and base.__index then v = base.__index[k] end
            return v
        end})
        if o.ctor then o:ctor(...) end
        return o
    end
    return cls
end
"""


def run_lua(script: str) -> str:
    if shutil.which("luajit") is None:
        pytest.skip("luajit not installed")
    proc = subprocess.run(["luajit", "-"], input=LUA_PRELUDE + script, capture_output=True,
                          text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def lua_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def test_patch47_pushed_activity_button_is_built_from_its_own_id(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
g_class.FunctionType = {{OPEN_FUND_TYPE = 70010, SEVEN_LOGIN_TYPE = 10410, Seven_Activity = 10610,
    DISCOUNT_TYPE = 70020, CARD = 90010, WONDERFUL_ACTIVITY = 10360, Chinese_New_Year = 3}}
g_roleData = {{isFunctionBlack = function() return false end}}
g_gameManager = {{getLeftTopPos = function() return {{x = 0, y = 640}} end}}
LOADED["components.MMNodeButton1"] = {{new = function(url)
    return {{url = url, removeFromParent = noop, setPosition = noop}}
end}}
local Panel = loadfile("{lua_path(assets / rel)}")()
local p = setmetatable({{btnNameAry = {{}}, btnFileNameAry = {{}}, functionAry = {{}}, btnAry = {{}},
    btnSp = {{addChild = noop}}}}, {{__index = Panel}})
p:regCoint_OpenFund()          -- the panel's own launch fund button (:287-289)
p:createBtn()
p:addBtnById(90270)            -- 5_2046 status 1 (:93-103)
p:addBtnById(90060)
local function show()
    local s = {{}}
    for _, b in ipairs(p.btnAry) do s[#s + 1] = b.funId .. "=" .. b.url:match("actBtn_(%d+)") end
    return table.concat(s, ",")
end
io.write(show(), "\\n")
p:removeBtnById(70010)         -- the fund ends (:139-144)
io.write(show(), "\\n")
p:removeBtnById(90270)         -- 5_2046 status 0
io.write(show(), "\\n")
""")
    # run 33 P2: both came out as 70010 clones; each is now its own button,
    # sorted ahead of the fund (sortBtnPosHdr :882-928)
    assert out.splitlines() == [
        "90270=90270,90060=90060,70010=70010",
        "90270=90270,90060=90060",
        "90060=90060",
    ]


def test_patch47_anchor_and_click_mapping(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert panel.count("table.insert(self.btnFileNameAry,funId);") == 2  # addBtn2 and addBtnById
    # btnClickHdr opens btn.funId; FunctionType sends 5_2895 for 90270 (its
    # 5_2896 answer opens HeroFlopUI) and opens MoneyCatUI for 90060
    ft = (STOCK_SCRIPTS / "app/game/type/FunctionType.lua").read_text(encoding="utf-8")
    assert "FunctionType.HERO_FLOP = 90270;" in ft and "FunctionType.MONEY_CAT = 90060;" in ft
    assert ('    elseif functionId==self.HERO_FLOP then\n        --print("yangjie 2895")\n'
            '        g_socketManager:sendMsg( "5_2895",  {});') in ft
    assert ('    elseif functionId == self.MONEY_CAT then\n'
            '        g_systemEventManager:openUI(g_systemEventManager.UI_MONEY_CAT, {},"moneyCat")') in ft
    for img in ("90270", "90060"):
        assert Path(f".stock/assets/res/assets/ui/mainSceneImg/activityBtn/actBtn_{img}.png").is_file()


TASK_LIST_SIM = r"""
-- engine: a ScrollView that keeps its children, a frame scheduler
ScrollView = {}
function ScrollView:create() return setmetatable({kids = {}}, {__index = ScrollView}) end
function ScrollView:getContentSize() return cc.size(1030, 485) end
function ScrollView:removeAllChildren() self.kids = {} end
function ScrollView:addChild(v) self.kids[#self.kids + 1] = v end
ScrollView.setBounceEnabled, ScrollView.setInnerContainerSize = noop, noop
ScrollView.addNode, ScrollView.registerScriptHandler = noop, noop
CCRectShape = {create = function() return setmetatable({}, {__index = function() return noop end}) end}
ccc4f = noop
TIMERS, NEXT = {}, 0
LOADED["framework.scheduler"] = {
    scheduleUpdateGlobal = function(f) NEXT = NEXT + 1; TIMERS[NEXT] = f; return NEXT end,
    unscheduleGlobal = function(h) TIMERS[h] = nil end,
}
ERRORS = {}
function tick()
    for _, f in pairs(TIMERS) do
        local ok, err = pcall(f, 1 / 60)
        if not ok then ERRORS[#ERRORS + 1] = err end
    end
end
transition = {scaleTo = noop}
g_mediaManager = {playEffect = noop}
g_dataManager = {getTableData = function() return {} end}
local function widget()
    return setmetatable({}, {__index = function() return noop end})
end
g_class.MMWidget = {new = widget}
-- TaskBaseCell:init returns early when the entry is no longer in
-- g_roleData.events (:166-171) and addListener then indexes the missing
-- button (:211), the run 33 traceback
LOADED["newtask.TaskBaseCell"] = {new = function(entry, type, data, index)
    if g_roleData:getTaskData(entry) == nil then
        error("TaskBaseCell.lua:211: attempt to index field 'btn' (a nil value)")
    end
    local c = widget()
    c.entry, c.index, c.eventInfo_ = entry, index, false
    c.setCellClickEnabled = function(self, e) self.clickable = e end
    return c
end}
g_roleData = {events = {}}
function g_roleData:getTaskData(entry)
    for _, e in ipairs(self.events) do if e.entry == entry then return e end end
end
for _, entry in ipairs({10260, 10270, 10280, 10290, 10300}) do
    g_roleData.events[#g_roleData.events + 1] = {entry = entry, done = 1, isShow = true,
        vo = {entry = tostring(entry), catalog = "0", parent = "0", sort = "1", kind = tostring(entry)}}
end
LOADED["utils.MMListView"] = loadfile(LISTVIEW)()
LOADED["utils.MMTaskListView"] = loadfile(TASKLISTVIEW)()
local Panel = loadfile(PANEL)()
local p = setmetatable({taskType = 0, finishAchiveIcon = widget()}, {__index = Panel})
p.taskListView = LOADED["utils.MMTaskListView"].new()
p:createItems()
-- a task notify before the claim's EventAwardRes reloads the list, one cell a frame
p:updatePanelData()
tick()
-- the 5_2242 handler (NewTaskUICtr.lua:290-296, 318): 10280 leaves
-- g_roleData.events, then the panel is told to remove its row
local kept = {}
for _, e in ipairs(g_roleData.events) do if e.entry ~= 10280 then kept[#kept + 1] = e end end
g_roleData.events = kept
p:removeTaskCellHdr(10280, 3)
for _ = 1, 20 do tick() end
local shown = {}
for _, box in ipairs(p.taskListView:getCells()) do shown[#shown + 1] = box.itemObject.entry end
io.write(#ERRORS, " ", table.concat(shown, ","), " ", tostring(next(TIMERS) == nil), "\n")
"""


def test_patch48_claim_during_a_framed_reload_rebuilds_the_list(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/newtask/TaskBasePanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    utils = (STOCK_SCRIPTS / "app/game/utils").resolve()
    out = run_lua(f'LISTVIEW = "{lua_path(utils / "MMListView.lua")}"\n'
                  f'TASKLISTVIEW = "{lua_path(utils / "MMTaskListView.lua")}"\n'
                  f'PANEL = "{lua_path(assets / rel)}"\n' + TASK_LIST_SIM)
    # stock: the loader reached 10280 after it left g_roleData.events and
    # raised every frame (run 33 (a), 83-944 errors); now no error, the
    # claimed row is gone, the other four are shown and the loader stopped
    assert out == "0 10260,10270,10290,10300 true\n"


def test_patch48_keeps_the_stock_flash_when_no_load_runs(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/newtask/TaskBasePanel.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    panel = (assets / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
    body = panel[panel.index("function TaskBasePanel:removeTaskCellHdr"):
                 panel.index("function TaskBasePanel:removeTaskCellAnimation")]
    guard = body.index("\tif self.taskListView.schedulerHandle then\n")
    assert guard < body.index("\tlocal itemObj, tempCell = self.taskListView:getCellByIndex(index);\n")
    assert ("\t\tself.taskListView:stopScheduler();\n\t\tself:updatePanelData();\n\t\treturn;\n"
            in body)
    assert "self:showFlash(removeEntry, index, pt);" in body


def test_patch49_vip_window_opens_on_the_players_page(assets: Path) -> None:
    rel = "scripts/app/game/view/ui/recharge/RechargePage.lua"
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
max_vip_level, min_vip_level = 23, 12      -- MyApp.lua:6-7
LOADED["recharge.RechargePageCell"] = {{}}
uf_eventManager = {{dispatchEvent = function(_, _, _, _, _, data) TURN = data.idx end}}
local Page = loadfile("{lua_path(assets / rel)}")()
for _, vip in ipairs({{0, 1, 5, 23, 30}}) do
    g_roleData = {{player = {{vip = vip}}}}
    local p = setmetatable({{cells = {{}}, setCurPage = function(_, i) PAGE = i end}}, {{__index = Page}})
    p:resetCurPage()
    io.write(vip, ":", PAGE, ":", TURN, " ")
end
""")
    # pages 0..22 are VIP 1..23; stock sent VIP 0 to min_vip_level, the VIP 12
    # page (run 33 P1: logcat "当前的vip值为 ... 12" for every VIP-0 opener).
    # VIP 0 has no page, so it opens on VIP 1, the next level; VIP n opens on
    # its own page as stock, capped at max_vip_level
    assert out == "0:0:1 1:0:1 5:4:5 23:22:23 30:22:23 "
    text = (assets / rel).read_text(encoding="utf-8")
    assert "min_vip_level" not in text
    # VIPGiftUI keeps min_vip_level for the VIP 12 weekly pack
    gift = (STOCK_SCRIPTS / "app/game/view/ui/VIPGiftUI.lua").read_text(encoding="utf-8")
    assert "self.curVip=math.max(min_vip_level,math.min(max_vip_level,vip));" in gift


FUND_UI = "scripts/app/game/view/ui/OpenFundUI.lua"
FUND_GUARD = ("\tlocal fundTick\n"
              "\tfundTick = scheduler.scheduleGlobal(function()\n"
              "\t\tif self.deadTimeTxt == nil or tolua.isnull(self.deadTimeTxt) then\n"
              "\t\t\tscheduler.unscheduleGlobal(fundTick)\n"
              "\t\t\treturn\n"
              "\t\tend\n"
              "\t\tlocal remaindNum = g_roleData.player.open_server_deadline-g_timeManager:getTime()\n")


def test_patch50_guard_stops_the_fund_timer_text(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    raw = (assets / FUND_UI).read_bytes()
    # the stock file is CRLF and stays CRLF: no bare "\n" after the patch
    assert raw.count(b"\n") == raw.count(b"\r\n")
    text = raw.decode("utf-8").replace("\r\n", "\n")
    assert text.count(FUND_GUARD) == 1
    assert text.count("scheduler.scheduleGlobal(") == 1
    # tolua.isnull comes from the stock framework, so the guard calls a real function
    ext = (STOCK_SCRIPTS / "framework/cocos2dx/CCNodeExtend.lua").read_text(encoding="utf-8")
    assert "tolua.isnull" in ext


def test_patch50_fund_timer_stops_after_close(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
TIMERS, NEXT = {{}}, 0
LOADED["framework.scheduler"] = {{
    scheduleGlobal = function(f, interval) NEXT = NEXT + 1; TIMERS[NEXT] = f; return NEXT end,
    -- the real one passes the handle to sharedScheduler:unscheduleScriptEntry,
    -- which raises on nil (OpenFundUI.lua:30, run 37 row 2)
    unscheduleGlobal = function(h)
        if h == nil then error("argument #2 is 'nil'") end
        TIMERS[h] = nil
    end,
}}
ERRORS = {{}}
function tick()
    for _, f in pairs(TIMERS) do
        local ok, err = pcall(f)
        if not ok then ERRORS[#ERRORS + 1] = err end
    end
end
tolua = {{isnull = function(o) return o.freed == true end}}
g_roleData = {{player = {{open_server_deadline = 1000}}}}
g_timeManager = {{getTime = function() return 400 end}}
g_tools = {{getDiffTimeStrForOpenFundRemaind = function(_, n) return tostring(n) end}}
g_lan = {{getTxt = function() return "left %s" end}}
local UI = loadfile("{lua_path(assets / FUND_UI)}")()
local label = {{setString = function(self, s) self.text = s end, setVisible = noop}}
local w = setmetatable({{deadTimeTxt = label}}, {{__index = UI}})
w:updateTime()
local handle = NEXT
tick()
io.write(tostring(label.text), " ")
-- the window closed (X, back, close_all_about_open_fund_ui_event): by the next
-- tick both the label and the handle field are gone (run 37 row 2)
w.deadTimeTxt = nil
w.updateTimeHandler = nil
tick()
tick()
io.write(#ERRORS, " ", tostring(TIMERS[handle] == nil), " ")
-- every field of self wiped
local w3 = setmetatable({{deadTimeTxt = {{setString = noop, setVisible = noop}}}}, {{__index = UI}})
w3:updateTime()
local handle3 = NEXT
for k in pairs(w3) do w3[k] = nil end
tick()
io.write(#ERRORS, " ", tostring(TIMERS[handle3] == nil), " ")
-- a freed label that is still referenced also stops the timer
local label2 = {{setString = noop, setVisible = noop}}
local w2 = setmetatable({{deadTimeTxt = label2}}, {{__index = UI}})
w2:updateTime()
local handle2 = NEXT
label2.freed = true
w2.updateTimeHandler = nil
tick()
io.write(#ERRORS, " ", tostring(TIMERS[handle2] == nil), " ", tostring(next(TIMERS)), " ")
for _, e in ipairs(ERRORS) do io.write("[", tostring(e), "]") end
io.write("\\n")
""")
    # stock: every tick after a close raised OpenFundUI.lua:31 (run 36 row 15);
    # the first patch 50 raised at :30 on unscheduleGlobal(nil) (run 37 row 2)
    assert out == "left 600 0 true 0 true 0 true nil \n"


MMS_BUTTON = "scripts/app/game/framework/components/button/MMSButton.lua"


def test_patch51_hook_sits_before_the_button_constructor(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    raw = (assets / MMS_BUTTON).read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n")
    text = raw.decode("utf-8").replace("\r\n", "\n")
    hook = text.index("-- LOA private server (patch 51)")
    assert text.index('local MMSButton=class("MMSButton"') < hook
    assert hook < text.index("function MMSButton:ctor(png,x,y,text,selectedPng,isDisableShadow)")
    for name in ("setTitleText", "setTitleFontSize", "loadTextureNormal", "setSize"):
        assert text.count(f"function MMSButton:{name}(") == 1
    # the stock constructor still sets its title through self:setTitleText
    assert "        self:setTitleText(text);\n" in text


def test_patch51_button_titles_fit_the_button(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
LOA_TEXT_STROKE_PAD = 0
DEFAULT_TEXT_FONT = "msyh.ttf"
UI_TEX_TYPE_LOCAL, UI_TEX_TYPE_PLIST = 0, 1
g_colorManager = {{C3_BLACK2 = 0}}
-- a measuring label: 0.58 x size per character, 1.4 x size per line, so
-- "Upgrade Training Slot" (21 characters) is 292 wide at 24 (S-101, h07013)
CCLabelTTF = {{}}
CCLabelTTF.__index = CCLabelTTF
function CCLabelTTF.create(cls, text, font, fs)
    return setmetatable({{text = text, font = font, fs = fs}}, CCLabelTTF)
end
function CCLabelTTF:getContentSize()
    local longest, lines = 0, 0
    for line in (self.text .. "\\n"):gmatch("(.-)\\n") do
        lines = lines + 1
        longest = math.max(longest, #line)
    end
    return {{width = longest * self.fs * 0.58, height = lines * self.fs * 1.4}}
end
function CCLabelTTF:getFontSize() return self.fs end
function CCLabelTTF:getFontName() return self.font end
function CCLabelTTF:setScale(s) self.scale = s end
CCLabelTTF.enableStrokeEx = noop
-- the engine button: its title renderer is drawn by C++ and never measured
PLATES = {{["plate.png"] = {{147, 60}}, ["wide.png"] = {{400, 60}}, ["small.png"] = {{80, 30}},
          ["big.png"] = {{186, 90}}}}
XButton = {{}}
XButton.__index = XButton
function XButton.create(cls)
    return setmetatable({{w = 0, h = 0, title = CCLabelTTF:create("", "msyh.ttf", 24)}}, XButton)
end
function XButton:loadTextureNormal(png) self.w, self.h = PLATES[png][1], PLATES[png][2] end
function XButton:setSize(s) self.w, self.h = s.width, s.height end
function XButton:getContentSize() return {{width = self.w, height = self.h}} end
function XButton:getTitleRenderer() return self.title end
function XButton:setTitleText(t) self.title.text = t end
function XButton:setTitleFontSize(s) self.title.fs = s end
XButton.setCoolTime, XButton.setPosition, XButton.setTitleFontName = noop, noop, noop
local MMSButton = loadfile("{lua_path(assets / MMS_BUTTON)}")()
local function show(b)
    local t = b.title
    local drawn = CCLabelTTF.getContentSize(t).width * (t.scale or 1)
    io.write(t.text:gsub("\\n", "|"), " ", t.fs, " ", tostring(t.scale), " ",
             drawn <= 0.85 * b.w and "fits" or "OVER", "; ")
end
-- the constructor's text argument
show(MMSButton.new("plate.png", 0, 0, "Upgrade Training Slot"))
-- createButton's order: title, then font size
local b = MMSButton.new("plate.png")
b:setTitleText("Upgrade Training Slot")
b:setTitleFontSize(20)
show(b)
-- a short title stays as it is
show(MMSButton.new("plate.png", 0, 0, "OK"))
local s = MMSButton.new("plate.png")
s:setTitleText("Train")
s:setTitleFontSize(20)
show(s)
-- one long word shrinks on one line
show(MMSButton.new("plate.png", 0, 0, "Breakthroughs"))
-- below the minimum size the title is scaled down
show(MMSButton.new("small.png", 0, 0, "Supercalifragilistic"))
-- a wider plate (tab style, changeDisplay) refits from the base size
local w = MMSButton.new("plate.png", 0, 0, "Upgrade Training Slot")
w:loadTextureNormal("wide.png")
show(w)
-- setSize as well
local z = MMSButton.new("wide.png", 0, 0, "Upgrade Training Slot")
z:setSize({{width = 147, height = 60}})
show(z)
-- N-01: two lines only when they fit 0.65 of the texture; "Summon x10" at 30
-- is one line at 27, two lines would be 28 at 0.9 (the rim) but 20 at 0.65
local n = MMSButton.new("big.png")
n:setTitleText("Summon x10")
n:setTitleFontSize(30)
show(n)
-- Chinese is left to the engine
show(MMSButton.new("plate.png", 0, 0, "升级训练位升级训练位升级训练位"))
""")
    assert out == (
        # two lines at 13 (2.8 x 13 = 36.4 <= 0.65 x 60 = 39) beat one line at 12
        "Upgrade|Training Slot 13 nil fits; "
        "Upgrade|Training Slot 13 nil fits; "
        "OK 24 nil fits; "
        "Train 20 nil fits; "
        "Breakthroughs 16 nil fits; "
        "Supercalifragilistic 12 0.48850574712644 fits; "
        "Upgrade Training Slot 24 nil fits; "
        "Upgrade|Training Slot 13 nil fits; "
        "Summon x10 27 nil fits; "
        "升级训练位升级训练位升级训练位 24 nil OVER; "
    )


TOOLS = "scripts/app/game/utils/MMTools.lua"


def test_patch52_event_dates_read_day_month(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    text = (assets / TOOLS).read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert ('    local reMsg = string.format("%02d-%02d", toint(tempDay), toint(tempMonth))'
            ' .. " " .. tempHour .. ":" .. tempMin;\n') in text
    assert 'g_lan:getTxt("c00173")' not in text
    out = run_lua(f"""
-- c00173 / c00174 are 月 / 日 in stock and "Month" / "Day" in English
g_lan = {{getTxt = function(_, k) return ({{c00173 = " Month ", c00174 = " Day "}})[k] end}}
g_timeManager = {{getDateBySec = function(_, s) return os.date("!*t", s) end}}
local MMTools = loadfile("{lua_path(assets / TOOLS)}")()
local t = MMTools.new()
-- 07-12-2026 05:00 UTC, 25-01-2027 19:30 UTC, 01-03-2026 00:05 UTC
for _, sec in ipairs({{1796619600, 1800905400, 1772323500}}) do io.write(t:getTimeStr7(sec), "; ") end
""")
    assert out == "07-12 05:00; 25-01 19:30; 01-03 00:05; "


HERO_ITEM = "scripts/app/game/view/scenes/battleScene/BattleHeroItem.lua"
SUPPORT_CARD = (
    "    elseif data:getIntValue(BattleDefine.serverType)==3 and\n"
    "        g_dataManager:getHeroPrototypeByHeroAndQuality(\n"
    "            data:getValue(BattleDefine.entry),data:getValue(BattleDefine.quality))==nil then\n"
)


def test_patch53_support_unit_card_branch_sits_after_the_stock_npc_branch(
    assets: Path,
) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    raw = (assets / HERO_ITEM).read_bytes()
    # the stock file is CRLF and stays CRLF
    assert raw.count(b"\n") == raw.count(b"\r\n")
    text = raw.decode("utf-8").replace("\r\n", "\n")
    assert text.count(SUPPORT_CARD) == 1
    branch = text.index(SUPPORT_CARD)
    assert text.index("    if data.isNpc==true then\n") < branch
    assert branch < text.index("    self.item=MMHeroItem.new(heroInfo)\n")
    assert "heroInfo=tostring(data:getValue(BattleDefine.hero_entry))\n" in text[branch:]
    # every name the branch reads exists in stock
    define = (STOCK_SCRIPTS / "app/game/view/scenes/battleScene/logic/BattleDefine.lua").read_text(
        encoding="utf-8")
    assert 'BattleDefine.serverType                   ="serverType"' in define
    assert 'BattleDefine.hero_entry                   ="base_entry"' in define
    dm = (STOCK_SCRIPTS / "app/game/manager/DataManager.lua").read_text(encoding="utf-8")
    assert "function DataManager:getHeroPrototypeByHeroAndQuality(hero,quality)" in dm


def test_patch53_support_unit_gets_its_npc_card_and_taps_cast(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    out = run_lua(f"""
g_require_scene, g_require_components, g_require_type = "scene.", "components.", "type."
g_load_assets, kCCTouchesAllAtOnce = "", 0
function handler(o, f) return function(...) return f(o, ...) end end
local function obj() return setmetatable({{}}, {{__index = function() return noop end}}) end
display = {{newNode = function()
    local n = obj()
    n.mmAddTouchEventListener = function(self, f) self.touch = f end
    return n
end}}
CCSprite = {{create = function() return obj() end}}
local bar = {{new = function()
    local b = obj(); b.getContentSize = function() return {{width = 100, height = 10}} end; return b
end}}
CARDS = {{}}
LOADED["MMHeroItem"] = {{new = function(info)
    CARDS[#CARDS + 1] = info
    local i = obj(); i.getContentSize = function() return {{width = 120, height = 120}} end; return i
end}}
LOADED["MMProcessBar2"] = bar
LOADED["MMPropertyNode"] = setmetatable({{}}, {{__index = function() return noop end}})
LOADED["BattleDefine"] = {{entry = "entry", star = "star", quality = "quality", model = "model",
    hire = "hire", serverType = "serverType", hero_entry = "base_entry",
    UNIT_ATTR_ENERGY = "energy"}}
-- hero_quality: hero 100000 at quality 10 has a prototype; npc 1103009 is no hero's
g_dataManager = {{getHeroPrototypeByHeroAndQuality = function(_, hero, quality)
    if toint(hero) == 100000 and toint(quality) == 10 then return 1100000 end
    return nil
end}}
CASTS = {{}}
local scene = {{isFighting = true,
    typeFactory = {{canManual = function() return true end}},
    battleEngine = {{battle = {{done = false,
        manualSi = function(_, unit, si) CASTS[#CASTS + 1] = unit.name .. ":" .. si.entry end}}}}}}
local function unit(name, vals, isNpc)
    local u = {{name = name, isNpc = isNpc, keyValueList = vals,
        spells = {{{{entry = vals.spell, energy = 1000}}}}}}
    u.getValue = function(self, k) return self.keyValueList[k] end
    u.getIntValue = function(self, k) return toint(self.keyValueList[k]) end
    u.getValueByType = function(self, k) return self.keyValueList[k] end
    u.died = function() return false end
    u.IsControlled = function() return false end
    u.IsConfused = function() return false end
    return u
end
local Item = loadfile("{lua_path(assets / HERO_ITEM)}")()
-- patch 11's support unit: type 3, refer and entry 1103009, star/quality from the server
local support = Item.new(unit("support", {{serverType = 3, entry = 1103009, base_entry = 1103009,
    star = 1, quality = 10, model = 0, energy = 1000, spell = 3110001}}), scene)
-- a line-up hero (server type 0) and a type-3 unit stock already draws
Item.new(unit("knight", {{serverType = 0, entry = 100000, base_entry = 1100000,
    star = 1, quality = 10, model = 0, energy = 1000, spell = 1000001}}), scene)
Item.new(unit("drawn3", {{serverType = 3, entry = 100000, base_entry = 1100000,
    star = 2, quality = 10, model = 0, energy = 0, spell = 1000001}}), scene)
-- stock's own npc branch
Item.new(unit("npc", {{entry = 2000001, base_entry = 2000001, energy = 0, spell = 1}}, true), scene)
for _, c in ipairs(CARDS) do
    if type(c) == "table" then io.write("{{", c.entry, ",", c.star, ",", c.quality, "}} ")
    else io.write(type(c), ":", c, " ") end
end
-- tapping the support card queues its own ultimate, like a line-up card
support.container.touch("ended")
io.write(table.concat(CASTS, ","))
""")
    # stock built {1103009,1,10} for the support unit, which MMHeroItem cannot
    # find in hero_quality, so it drew nothing
    assert out == ("string:1103009 {100000,1,10} {100000,2,10} string:2000001 "
                   "support:3110001")


def test_patch_count_is_64() -> None:
    assert len(PATCHES) == 64


def test_all_patches_are_the_core_64_plus_every_area_module() -> None:
    areas = (ui_heroes, ui_items, ui_world, ui_generic, ui_growth)
    assert len(ALL_PATCHES) == 64 + sum(len(a.PATCHES) for a in areas)
    assert ALL_PATCHES[:64] == PATCHES


def test_no_two_patches_share_an_anchor_across_core_and_area_modules() -> None:
    anchors = [(p.relpath, p.old) for p in ALL_PATCHES]
    dupes = {a for a in anchors if anchors.count(a) > 1}
    assert not dupes, sorted((rel, old[:60]) for rel, old in dupes)
