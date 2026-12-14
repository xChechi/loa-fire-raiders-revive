"""Patches of client/patches/ui_world.py. Add luajit behaviour tests here."""

from client.patch_type import Patch
from client.patches import ui_world


def test_ui_world_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_world.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_world.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_world.PATCHES]
    assert len(anchors) == len(set(anchors))
