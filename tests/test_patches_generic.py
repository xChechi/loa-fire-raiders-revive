"""Patches of client/patches/ui_generic.py. Add luajit behaviour tests here."""

from client.patch_type import Patch
from client.patches import ui_generic


def test_ui_generic_patches_are_patch_records_with_unique_anchors() -> None:
    assert isinstance(ui_generic.PATCHES, tuple)
    assert all(isinstance(p, Patch) for p in ui_generic.PATCHES)
    anchors = [(p.relpath, p.old) for p in ui_generic.PATCHES]
    assert len(anchors) == len(set(anchors))
