"""Packs (framework §10): a world's input, its index and its sets (packs.pack), the fixture code a pack holds for its
systems (packs.fixtures), and the targets a loaded set's systems are bound to (targets), one binding path for every
caller that runs a pack's set.

It imports only the kernel and the adapters; the kernel never imports it.
"""

from __future__ import annotations

from typing import Any

from ..adapters.packaged import PackagedMaterial
from . import fixtures


def fixture_pin(pack, system: str) -> str:
    """The SHA-256 the set's hashes pin for a system's fixture code: the code run must be exactly those bytes."""
    return pack.hashes[f"fixture-code:{system}"]


def targets(pack) -> dict[str, Any]:
    """The target each system of a loaded set is bound to: its pack's fixture, given the set's data file and the
    system's pinned contract file, run only as the pinned bytes; and the generic packaged-material target for each
    packaged system."""
    bound: dict[str, Any] = {
        name: fixtures.bind(pack.fixtures[name].code, path, pack.contracts.get(name), fixture_pin(pack, name))
        for name, path in pack.systems.items()
    }
    bound.update({name: PackagedMaterial.from_file(path) for name, path in pack.packaged.items()})
    return bound
