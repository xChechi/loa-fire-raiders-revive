"""Patches of client/patches/ui_world.py. Add luajit behaviour tests here."""

import shutil
import subprocess
from pathlib import Path

import pytest

from client.build_assets import apply_patches
from client.patch_type import Patch
from client.patches import ui_world
from tests.test_build_assets import STOCK_SCRIPTS, TOUCHED, lua_path, run_lua

# The English overlay ships its own copy of some files and the patches apply
# on top of it; data/ is gitignored, so this is checked where it exists.
EN_SCRIPTS = Path("data/en/assets/scripts")


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    root = tmp_path / "assets"
    for rel in TOUCHED:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((STOCK_SCRIPTS / rel[len("scripts/"):]).read_bytes())
    return root


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def test_ui_world_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_world.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_world.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_world.PATCHES]
    assert len(anchors) == len(set(anchors))


@pytest.mark.parametrize("patch", ui_world.PATCHES, ids=lambda p: p.relpath.rsplit("/", 1)[-1])
def test_ui_world_anchor_once_in_stock_and_english_overlay(patch: Patch) -> None:
    rel = patch.relpath[len("scripts/"):]
    assert _text(STOCK_SCRIPTS / rel).count(patch.old) == 1
    en = EN_SCRIPTS / rel
    if en.is_file():
        assert _text(en).count(patch.old) == 1


def test_ui_world_patched_files_compile_under_luajit(assets: Path, tmp_path: Path) -> None:
    if shutil.which("luajit") is None:
        pytest.skip("luajit not installed")
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    for rel in sorted({p.relpath for p in ui_world.PATCHES}):
        proc = subprocess.run(["luajit", "-bl", str(assets / rel)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        assert proc.returncode == 0, (rel, proc.stderr)


# W-1: the city's activity buttons, laid out by the patched sortBtnPosHdr on
# scenes of three widths. Buttons are 100 wide (106 apart) in btnSp at x 100;
# the right-hand column covers the last 102 of the scene.
CITY_SIM = r"""
g_class.FunctionType = {OPEN_FUND_TYPE = 70010, SEVEN_LOGIN_TYPE = 10410, Seven_Activity = 10610,
    DISCOUNT_TYPE = 70020, CARD = 90010}
local Panel = loadfile(PANEL)()
for _, width in ipairs({1200, 1280, 1520}) do
    g_gameManager = {winSize = {width = width, height = 720},
        getLeftTopPos = function() return {x = 0, y = 720} end}
    local p = setmetatable({btnAry = {}, btnNameAry = {}, functionAry = {}}, {__index = Panel})
    -- the rich copy's 14 activity buttons; 90010 (Card Master) sorts last
    local ids = {10100, 20100, 10180, 10650, 10050, 90090, 90140, 90270, 90100, 90060, 90010,
        10610, 70010, 90120}
    for i, id in ipairs(ids) do
        local b = {funId = id}
        function b:setPosition(pos) self.x, self.y = pos.x, pos.y end
        p.btnAry[i], p.btnNameAry[i], p.functionAry[i] = b, id, id
    end
    p:sortBtnPosHdr(true)
    local out = {}
    for _, b in ipairs(p.btnAry) do out[#out + 1] = b.funId .. "@" .. b.x .. "," .. b.y end
    io.write(width, " ", table.concat(out, " "), "\n")
end
"""


def _city_layout(assets: Path) -> dict[int, list[tuple[int, int, int]]]:
    rel = "scripts/app/game/view/ui/mainUI/GameActivityBtnPanel.lua"
    out = run_lua(f'PANEL = "{lua_path(assets / rel)}"\n' + CITY_SIM)
    layout = {}
    for line in out.splitlines():
        width, *buttons = line.split(" ")
        rows = []
        for b in buttons:
            fun, pos = b.split("@")
            x, y = pos.split(",")
            rows.append((int(fun), int(float(x)), int(float(y))))
        layout[int(width)] = rows
    return layout


def test_w1_stock_city_row_runs_under_the_right_column(assets: Path) -> None:
    # stock: 4 in row 1, the other 10 in row 2 up to x 108 + 106 * 9 = 1062
    layout = _city_layout(assets)
    for width in (1200, 1280):
        right_edges = [100 + x + 50 for _, x, _ in layout[width]]
        assert max(right_edges) > width - 102


def test_w1_city_buttons_stay_clear_of_the_right_column(assets: Path) -> None:
    apply_patches(assets, server_ip="10.0.2.2", username="stefan", port=8112)
    layout = _city_layout(assets)
    stock_rows = {1: 720 - 136, 2: 720 - 236}
    for width, buttons in layout.items():
        assert len(buttons) == 14
        # every button ends left of the column, and no two share a slot
        assert all(100 + x + 50 <= width - 102 - 8 for _, x, _ in buttons)
        assert len({(x, y) for _, x, y in buttons}) == 14
        # the first four keep row 1; row 2 keeps its order and spacing
        assert [(x, y) for _, x, y in buttons[:4]] == [(214 + 106 * i, stock_rows[1])
                                                       for i in range(4)]
        row2 = [x for _, x, y in buttons[4:] if y == stock_rows[2]]
        assert row2 == [108 + 106 * i for i in range(len(row2))]
    # Card Master (sorted last) is the one that moves at 1280: right of row 1's four
    assert layout[1280][-1][1:] == (214 + 106 * 4, stock_rows[1])
    assert sum(1 for _, _, y in layout[1280] if y == stock_rows[2]) == 9
    assert sum(1 for _, _, y in layout[1200] if y == stock_rows[2]) == 8
    # 2280 x 1080 (a 1520-wide scene): everything fit, nothing moves
    assert [(x, y) for _, x, y in layout[1520]] == (
        [(214 + 106 * i, stock_rows[1]) for i in range(4)]
        + [(108 + 106 * i, stock_rows[2]) for i in range(10)])
