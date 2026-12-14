"""Patches of client/patches/ui_items.py. Add luajit behaviour tests here."""

from client.patch_type import Patch
from client.patches import ui_items


def test_ui_items_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_items.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_items.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_items.PATCHES]
    assert len(anchors) == len(set(anchors))
