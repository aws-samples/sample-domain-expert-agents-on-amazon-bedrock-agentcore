"""A generic read-only target for packaged material (§2.2: any source of information is a system, including curated
material packaged with a method). The installation binds a system name to it over one data file.

What such a source is: a tree of named parts, that is, collections of items, items with fields, and collections nested
inside items. A read-only source of a tree offers two things:

- `get`: any part, at any granularity, in one call: all of it, a whole collection with its content, one item, a nested
  collection, or one field. Item-by-item is only its finest grain.
- `outline`: the structure of a part (which parts exist, and the kind of each value) without its content.

Nothing more is needed: a whole collection comes in one call, and the agent filters it itself.

**How a response embeds the data** (for a recorded result's pointers):

- `get {path}` → `{path, data}`, and, when the part is a map, `{keys}`: its keys as values, in order. A pointer
  `["data", s1, s2, ...]` designates the data path `path + [s1, s2, ...]`. A pointer `["keys", "[n]"]` holds the id of
  the item at `path + [keys[n]]`, as a value, so an id can be cited.
- `outline {path}` → `{path, outline}`: each map becomes its keys mapped to their outlines, and every other value
  becomes the name of its kind. It carries no content.

A path that names no part fails the call (kernel.ports.CallFailed), and the engine records it as failed (§1.1).
Paths are lists of map keys, and `[n]` for a list position, as in a pointer. The contract below is the target's own:
generic, written once with the tool, and published unchanged (§3 rule 9).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from ..kernel import yamlio
from ..kernel.ports import CallFailed

PATH = {
    "type": "array",
    "items": {"type": "string"},
    "description": 'the part\'s path: map keys, and "[n]" for a list position; [] for all of the material',
}

CONTRACTS = {
    "get": {
        "description": "Returns any part of the packaged material, with all its content, in one call: [] for all of "
        "it, [<collection>] for a whole collection with every item's content, [<collection>, <item>] "
        "for one item, and longer paths for nested parts or single fields. When the part is a map, "
        'the response also lists its keys as values under "keys": an item\'s id is cited by pointing '
        'at its element of "keys", and a value inside a part by pointing into "data". A path that '
        "names no part fails.",
        "input": {"type": "object", "properties": {"path": PATH}, "required": ["path"], "additionalProperties": False},
        "output": {
            "type": "object",
            "properties": {
                "path": {"type": "array", "items": {"type": "string"}},
                "data": {"description": "the part at the path, as the material holds it"},
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "present when the part is a map: its keys, in order",
                },
            },
            "required": ["path", "data"],
        },
    },
    "outline": {
        "description": "Returns the structure of a part of the packaged material, without its content: each map "
        "becomes its keys mapped to their outlines, and every other value the name of its kind "
        "(text, list). [] outlines all of it. A path that names no part fails.",
        "input": {"type": "object", "properties": {"path": PATH}, "additionalProperties": False},
        "output": {
            "type": "object",
            "properties": {
                "path": {"type": "array", "items": {"type": "string"}},
                "outline": {"description": "the part's shape: maps of keys, with the kind of each value"},
            },
            "required": ["path", "outline"],
        },
    },
}


class PackagedMaterial:
    """The target: read only, its version the SHA-256 of the material it serves."""

    name = "packaged-material"

    def __init__(self, data: Any, version: str):
        self.data, self.version = data, version

    @classmethod
    def from_file(cls, path: Path) -> PackagedMaterial:
        raw = Path(path).read_bytes()
        data, duplicates = yamlio.load(raw.decode("utf-8"))
        if duplicates:
            raise ValueError(f"{path}: a key appears twice at {'.'.join(duplicates[0])}")
        return cls(data, hashlib.sha256(raw).hexdigest())

    @classmethod
    def from_data(cls, data: Any) -> PackagedMaterial:
        text = json.dumps(data, ensure_ascii=False, sort_keys=True)
        return cls(copy.deepcopy(data), hashlib.sha256(text.encode("utf-8")).hexdigest())

    def operations(self) -> frozenset[str]:
        return frozenset(CONTRACTS)

    def contracts(self) -> dict[str, dict]:
        return copy.deepcopy(CONTRACTS)

    def call(self, operation: str, request: Any) -> dict:
        if operation not in CONTRACTS:
            raise CallFailed(f"no operation {operation!r}")
        path = request.get("path", []) if isinstance(request, dict) else None
        if not isinstance(path, list) or not all(isinstance(step, str) for step in path):
            raise CallFailed("a path is a list of strings")
        part = at(self.data, path)
        if part is _NOTHING:
            raise CallFailed(f"no part at {path}")
        if operation == "outline":
            return {"path": list(path), "outline": outline(part)}
        response = {"path": list(path), "data": copy.deepcopy(part)}
        if isinstance(part, dict):
            response["keys"] = list(part)
        return response


_NOTHING = object()


def at(data: Any, path: list[str]) -> Any:
    """The part at a path, or _NOTHING."""
    current = data
    for step in path:
        if isinstance(current, list) and step.startswith("[") and step.endswith("]") and step[1:-1].isdigit():
            position = int(step[1:-1])
            if position >= len(current):
                return _NOTHING
            current = current[position]
        elif isinstance(current, dict) and step in current:
            current = current[step]
        else:
            return _NOTHING
    return current


def outline(part: Any) -> Any:
    if isinstance(part, dict):
        return {key: outline(value) for key, value in part.items()}
    return "list" if isinstance(part, list) else "text"


# --------------------------------------------------------------------------- for a scorer: data paths of a result


def designates(response: Any, pointer: list[str]) -> tuple[list[str], str] | None:
    """What a pointer into a recorded get response designates in the material: (data path, "part") for a pointer
    into `data`, or (data path of the item, "id") for a pointer at one element of `keys`. Anything else designates
    nothing (an outline, `keys` as a whole, a malformed pointer)."""
    if not (isinstance(response, dict) and isinstance(response.get("path"), list) and "data" in response):
        return None
    if pointer[:1] == ["data"]:
        return [*response["path"], *pointer[1:]], "part"
    keys = response.get("keys")
    if len(pointer) == 2 and pointer[0] == "keys" and isinstance(keys, list):
        step = pointer[1]
        if step.startswith("[") and step.endswith("]") and step[1:-1].isdigit() and int(step[1:-1]) < len(keys):
            return [*response["path"], keys[int(step[1:-1])]], "id"
    return None


def contains(response: Any, path: list[str]) -> bool:
    """Whether a recorded get response carries the part at a data path, content included."""
    if not (isinstance(response, dict) and isinstance(response.get("path"), list) and "data" in response):
        return False
    prefix = response["path"]
    return path[: len(prefix)] == prefix and at(response["data"], path[len(prefix) :]) is not _NOTHING
