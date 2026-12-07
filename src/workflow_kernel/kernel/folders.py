"""A method folder, read from disk or from memory (a method embedded in a journal's join event).

A method is a folder holding method.yaml and the files it refers to (§2). Every path is relative to the folder and
must stay inside it.
"""

from __future__ import annotations

import os
import posixpath
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol


class Folder(Protocol):
    def read_bytes(self, rel: str) -> bytes | None:
        """The file's bytes, or None if there is no such file inside the folder."""

    def files(self) -> list[str]:
        """Every file's path relative to the folder, with / separators."""


def inside(rel: str) -> str | None:
    """The normalised relative path, or None if `rel` is absolute or leaves the folder."""
    if not rel or rel.startswith("/") or "\\" in rel or Path(rel).is_absolute():
        return None
    normal = posixpath.normpath(rel)
    if normal == ".." or normal.startswith("../") or normal == ".":
        return None
    return normal


class FsFolder:
    def __init__(self, root: Path):
        self.root = Path(root)

    def read_bytes(self, rel: str) -> bytes | None:
        normal = inside(rel)
        if normal is None:
            return None
        target = (self.root / normal).resolve()
        if not target.is_relative_to(self.root.resolve()) or not target.is_file():
            return None
        return target.read_bytes()

    def files(self) -> list[str]:
        found = []
        for root, _dirs, names in os.walk(self.root):
            for name in names:
                found.append((Path(root) / name).relative_to(self.root).as_posix())
        return found

    def __str__(self) -> str:
        return str(self.root)


class MemoryFolder:
    def __init__(self, files: Mapping[str, str | bytes]):
        self._files = {k: (v.encode("utf-8") if isinstance(v, str) else v) for k, v in files.items()}

    def read_bytes(self, rel: str) -> bytes | None:
        normal = inside(rel)
        return self._files.get(normal) if normal is not None else None

    def files(self) -> list[str]:
        return list(self._files)

    def texts(self) -> dict[str, str]:
        return {k: v.decode("utf-8") for k, v in self._files.items()}
