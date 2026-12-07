"""Fixture targets for evaluation (§3 rule 9). A fixture is a pack's code, never the framework's: each system a set
binds is served by the fixture its pack's index declares, loaded here by its pinned path.

A pack's fixture module provides `fixture(data, contracts)`: `data` is the set's data file for the system, read as
YAML, and `contracts` the system's pinned contract file, read as JSON (None without one). It returns a target with
`name`, `version`, `operations()`, `contracts()` and `call(operation, request)`. A response depends only on the set's
data and the sequence of calls in the run, so replay reproduces every response. The approval of an act is the
engine's (G10): a fixture sees only approved calls.

The code run is exactly the bytes whose SHA-256 the pack pins. The pin is required: a call without one, or with a pin
the bytes do not match, is refused before any of the code runs. The bytes are read once, checked, and compiled from
that read, never from a second one.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import types
from pathlib import Path
from typing import Any

from ..kernel import yamlio

#: Each fixture module loaded, by its code's SHA-256: one module per code, however many runs bind it.
_LOADED: dict[str, types.ModuleType] = {}


def load_module(code: Path, sha256: str) -> types.ModuleType:
    """A pack's fixture module, from its code file and its pin, `sha256` (the index's, as the set's hashes carry it):
    the bytes read must hash to it, or the module is refused before any of it runs."""
    if not (isinstance(sha256, str) and re.fullmatch(r"[0-9a-f]{64}", sha256)):
        raise ValueError(f"{code}: fixture code runs only with its SHA-256 pin, not {sha256!r}")
    raw = Path(code).read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != sha256:
        raise ValueError(f"{code}: the fixture code has hash {actual}, not the pinned {sha256}")
    if actual not in _LOADED:
        name = f"workflow_kernel_pack_fixture_{actual[:16]}"
        module = types.ModuleType(name)
        module.__file__ = str(code)
        sys.modules[name] = module
        exec(compile(raw, str(code), "exec"), module.__dict__)
        _LOADED[actual] = module
    return _LOADED[actual]


def bind(code: Path, data: Path, contracts: Path | None, sha256: str) -> Any:
    """The target a set's system is bound to: its pack's fixture, run only as its pinned bytes (load_module), given
    the set's data file and the system's contract file (None without one)."""
    module = load_module(code, sha256)
    loaded, _ = yamlio.load(Path(data).read_text(encoding="utf-8"))
    published = json.loads(Path(contracts).read_text(encoding="utf-8")) if contracts is not None else None
    return module.fixture(loaded or {}, published)
