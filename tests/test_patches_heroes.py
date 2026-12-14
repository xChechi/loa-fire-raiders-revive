"""Patches of client/patches/ui_heroes.py. Add luajit behaviour tests here."""

from client.patch_type import Patch
from client.patches import ui_heroes


def test_ui_heroes_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_heroes.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_heroes.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_heroes.PATCHES]
    assert len(anchors) == len(set(anchors))
