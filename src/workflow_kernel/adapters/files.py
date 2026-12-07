"""A store on disk: a case is a folder holding journal.jsonl, one canonical record per line."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path


class FileStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / "journal.jsonl"

    def append(self, line: bytes) -> None:
        if b"\n" in line:
            raise ValueError("a journal line holds no newline")
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.path, "ab") as journal:
            journal.write(line + b"\n")
            journal.flush()
            os.fsync(journal.fileno())

    def lines(self) -> Iterator[bytes]:
        if not self.path.exists():
            return iter(())
        with open(self.path, "rb") as journal:
            return iter([line.rstrip(b"\n") for line in journal if line.strip()])
