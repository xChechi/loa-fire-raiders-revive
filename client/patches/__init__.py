"""Client Lua patches split by UI area, so several agents can add patches in
parallel without editing the same file.

How to add patches here:

- One area module per agent: ui_heroes.py (heroes), ui_items.py (items, bag,
  shops), ui_world.py (maps, scenes, events, guild), ui_generic.py (shared
  widgets and anything else). Edit only your own module and its test file.
- Number the comment above each patch with the area prefix, H-1, H-2 ... in
  ui_heroes, I-n in ui_items, W-n in ui_world, G-n in ui_generic. The global
  numbers (1-53) belong to the core list in client/build_assets.py and
  would collide between agents.
- Import Patch from client.patch_type, never from client.build_assets (that
  module imports this package, so the import would be circular). Define the
  path constants you need locally.
- Every (relpath, old) anchor must be unique across the core list and all
  area modules, and each `old` must occur exactly once in the file it
  patches at the moment it is applied. The area modules apply after the core
  list, in the order of _AREAS below, so an anchor in a file the core list
  already patches must match the text after the core patches ran.
- The tests pick new files up on their own: tests/test_build_assets.py
  derives its fixture file list (TOUCHED) from every patch, and checks the
  anchors and the total count. Add a luajit behaviour test for the patch
  where feasible in tests/test_patches_<area>.py (heroes, items, world,
  generic), the way tests/test_build_assets.py runs patches 51 and 53.
"""

from __future__ import annotations

from client.patch_type import Patch
from client.patches import ui_generic, ui_growth, ui_heroes, ui_items, ui_world

# Fixed application order; do not reorder.
_AREAS = (ui_heroes, ui_items, ui_world, ui_generic, ui_growth)

EXTRA_PATCHES: tuple[Patch, ...] = tuple(p for area in _AREAS for p in area.PATCHES)
