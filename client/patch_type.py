"""The Patch record, on its own so client.patches can import it without
importing client.build_assets (which imports client.patches)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Patch:
    relpath: str
    old: str
    new: str
