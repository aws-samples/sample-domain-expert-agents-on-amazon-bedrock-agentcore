"""§2 Syntax: reading a method folder into a method tree.

This module checks what a single key can show on its own: rule 1 (unknown keys, value domains, cardinalities), the
placement parts of rules 4 and 8, and that text files exist inside the folder (rule 2). Rules that relate keys to one
another are in `statics`. Parsing is lenient so that validation can report every violation at once (§3): a key that
fails is reported and left out, and the rest of the tree is still built.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from . import yamlio
from .folders import Folder, FsFolder, MemoryFolder, inside

__all__ = ["Folder", "FsFolder", "MemoryFolder", "parse", "folder_hash"]

NAME = re.compile(r"[a-z0-9_]+\Z")
TYPES = ("text", "number", "date", "yes/no", "list")
KINDS = ("fact", "judgement", "decision")

ROOT_KEYS = ("method", "purpose", "uses", "roles", "guidance", "integrations", "stages", "deliver")
INTEGRATION_KEYS = ("system", "read", "act", "approve")
STAGE_KEYS = ("goal", "after", "confirm", "integrations", "establish", "guidance")
ATTRIBUTE_KEYS = (*KINDS, "type", "options", "item_of", "by", "guidance")
EXPECTATION_KEYS = (*ATTRIBUTE_KEYS, "record", "for_each")


# --------------------------------------------------------------------------- the method tree


@dataclass(frozen=True)
class Violation:
    rule: int
    path: str
    message: str
    file: str = "method.yaml"

    def __str__(self) -> str:
        where = f"{self.file}:{self.path}" if self.path else self.file
        return f"{where}: rule {self.rule}: {self.message}"


@dataclass(frozen=True)
class Text:
    value: str
    file: str | None = None


@dataclass(frozen=True)
class Ref:
    method: str | None
    stage: str
    expectation: str

    def __str__(self) -> str:
        return ".".join(p for p in (self.method, self.stage, self.expectation) if p)


@dataclass(frozen=True)
class ItemOf:
    """§2.4 item_of: the value is a member of what that integration holds (G4 checks it through pointers)."""

    integration: str


@dataclass(frozen=True)
class Attribute:
    name: str
    kind: str | None  # None only in a method that fails rule 1
    description: Text | None
    type: str
    options: tuple[str, ...] | None
    item_of: ItemOf | None
    by: str | None
    guidance: Text | None


@dataclass(frozen=True)
class Expectation(Attribute):
    record: tuple[Attribute, ...] | None = None
    for_each: Ref | None = None

    def attribute(self, name: str) -> Attribute | None:
        return next((a for a in self.record or () if a.name == name), None)


@dataclass(frozen=True)
class Stage:
    name: str
    goal: Text | None
    after: tuple[str, ...]
    confirm: str
    integrations: tuple[str, ...]
    establish: tuple[Expectation, ...]
    guidance: Text | None

    def expectation(self, name: str) -> Expectation | None:
        return next((e for e in self.establish if e.name == name), None)


@dataclass(frozen=True)
class Integration:
    name: str
    system: str | None
    read: tuple[str, ...]
    act: tuple[str, ...]
    approve: str | None
    keys: tuple[str, ...]


@dataclass(frozen=True)
class Method:
    name: str | None
    purpose: Text | None
    uses: tuple[str, ...]
    roles: tuple[tuple[str, Text | None], ...]
    guidance: Text | None
    integrations: tuple[Integration, ...]
    stages: tuple[Stage, ...]
    deliver: tuple[tuple[str, Text | None], ...]
    folder: Folder

    def stage(self, name: str) -> Stage | None:
        return next((s for s in self.stages if s.name == name), None)

    def integration(self, name: str) -> Integration | None:
        return next((i for i in self.integrations if i.name == name), None)

    @property
    def role_names(self) -> tuple[str, ...]:
        return tuple(name for name, _ in self.roles)


# --------------------------------------------------------------------------- parsing


def join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def index(path: str, i: int) -> str:
    return f"{path}[{i}]"


class _Parser:
    def __init__(self, folder: Folder):
        self.folder = folder
        self.violations: list[Violation] = []

    def err(self, rule: int, path: str, message: str, file: str = "method.yaml") -> None:
        self.violations.append(Violation(rule, path, message, file))

    # value domains

    def keys(self, value: dict, allowed: tuple[str, ...], path: str, special: dict[str, tuple[int, str]] | None = None):
        special = special or {}
        for key in value:
            if key in special:
                rule, message = special[key]
                self.err(rule, join(path, key), message)
            elif key not in allowed:
                self.err(1, join(path, key), f"unknown key {key!r}")

    def name(self, value: Any, path: str, what: str = "a name") -> str | None:
        if isinstance(value, str) and NAME.match(value):
            return value
        self.err(1, path, f"{what} is lowercase letters, digits and _")
        return None

    def names(self, value: Any, path: str, what: str = "a name") -> tuple[str, ...]:
        if not isinstance(value, list):
            self.err(1, path, "expected a list of names")
            return ()
        found = (self.name(v, index(path, i), what) for i, v in enumerate(value))
        return tuple(n for n in found if n is not None)

    def name_map(self, value: Any, path: str) -> list[tuple[str, Any]]:
        """The entries of a map whose keys are names; entries with a bad key are reported and left out."""
        if not isinstance(value, dict):
            self.err(1, path, "expected a map")
            return []
        return [(k, v) for k, v in value.items() if self.name(k, join(path, k)) is not None]

    def relative_file(self, value: Any, path: str) -> str | None:
        """A relative path inside the method's folder that exists."""
        if not isinstance(value, str) or not value:
            self.err(1, path, "expected a relative path")
            return None
        normal = inside(value)
        if normal is None:
            self.err(1, path, "a file of a method is inside its folder")
            return None
        if self.folder.read_bytes(normal) is None:
            self.err(2, path, f"file not found: {value}")
            return None
        return normal

    def text(self, value: Any, path: str) -> Text | None:
        if isinstance(value, str):
            return Text(value)
        if isinstance(value, dict) and "file" in value:
            self.keys(value, ("file",), path)
            rel = self.relative_file(value["file"], join(path, "file"))
            if rel is None:
                return None
            data = self.folder.read_bytes(rel)
            assert data is not None  # relative_file returned the path of an existing file
            return Text(data.decode("utf-8"), rel)
        self.err(1, path, "text is a string or {file: <relative path>}")
        return None

    def ref(self, value: Any, path: str) -> Ref | None:
        parts = value.split(".") if isinstance(value, str) else []
        if len(parts) in (2, 3) and all(NAME.match(p) for p in parts):
            return Ref(None, *parts) if len(parts) == 2 else Ref(*parts)
        self.err(1, path, "a ref is <stage>.<expectation>, or <method>.<stage>.<expectation>")
        return None

    # constructs

    def method(self, doc: Any) -> Method | None:
        if not isinstance(doc, dict):
            self.err(1, "", "method.yaml is a map")
            return None
        self.keys(doc, ROOT_KEYS, "")
        for key in ("method", "purpose", "stages"):
            if key not in doc:
                self.err(1, key, f"{key} is required")
        name = self.name(doc["method"], "method", "a method name") if "method" in doc else None
        purpose = self.text(doc["purpose"], "purpose") if "purpose" in doc else None
        uses = self.names(doc["uses"], "uses", "a method name") if "uses" in doc else ()
        roles = tuple((k, self.text(v, join("roles", k))) for k, v in self.name_map(doc.get("roles", {}), "roles"))
        guidance = self.text(doc["guidance"], "guidance") if "guidance" in doc else None
        integrations = tuple(
            i
            for k, v in self.name_map(doc.get("integrations", {}), "integrations")
            if (i := self.integration(k, v, join("integrations", k))) is not None
        )
        stages = tuple(
            s
            for k, v in self.name_map(doc.get("stages", {}), "stages")
            if (s := self.stage(k, v, join("stages", k))) is not None
        )
        deliver = tuple(
            (k, self.text(v, join("deliver", k))) for k, v in self.name_map(doc.get("deliver", {}), "deliver")
        )
        return Method(name, purpose, uses, roles, guidance, integrations, stages, deliver, self.folder)

    def integration(self, name: str, value: Any, path: str) -> Integration | None:
        if not isinstance(value, dict):
            self.err(1, path, "an integration is a map")
            return None
        self.keys(value, INTEGRATION_KEYS, path)
        system = self.name(value["system"], join(path, "system"), "a system name") if "system" in value else None
        read = self.names(value["read"], join(path, "read"), "an operation name") if "read" in value else ()
        act = self.names(value["act"], join(path, "act"), "an operation name") if "act" in value else ()
        approve = self.name(value["approve"], join(path, "approve"), "a role") if "approve" in value else None
        keys = tuple(k for k in value if k in INTEGRATION_KEYS)
        return Integration(name, system, read, act, approve, keys)

    def stage(self, name: str, value: Any, path: str) -> Stage | None:
        if not isinstance(value, dict):
            self.err(1, path, "a stage is a map")
            return None
        self.keys(value, STAGE_KEYS, path)
        if "goal" not in value:
            self.err(1, join(path, "goal"), "goal is required")
        goal = self.text(value["goal"], join(path, "goal")) if "goal" in value else None
        after = self.names(value["after"], join(path, "after"), "a stage name") if "after" in value else ()
        confirm = self.name(value["confirm"], join(path, "confirm"), "a role") if "confirm" in value else "user"
        integrations = (
            self.names(value["integrations"], join(path, "integrations"), "an integration name")
            if "integrations" in value
            else ()
        )
        establish = tuple(
            e
            for k, v in self.name_map(value.get("establish", {}), join(path, "establish"))
            if (e := self.expectation(k, v, join(join(path, "establish"), k), attribute=False)) is not None
        )
        guidance = self.text(value["guidance"], join(path, "guidance")) if "guidance" in value else None
        return Stage(name, goal, after, confirm or "user", integrations, establish, guidance)

    def expectation(self, name: str, value: Any, path: str, *, attribute: bool):
        if not isinstance(value, dict):
            self.err(1, path, "an expectation is a map" if not attribute else "an attribute is a map")
            return None
        kinds = [k for k in KINDS if k in value]
        kind = kinds[0] if len(kinds) == 1 else None
        special: dict[str, tuple[int, str]] = {}
        if attribute:
            special = {k: (8, f"an attribute has no {k} (one level)") for k in ("record", "for_each")}
        if kind != "decision" and "by" in value:
            special["by"] = (4, "by only on a decision")
        self.keys(value, ATTRIBUTE_KEYS if attribute else EXPECTATION_KEYS, path, special)
        if kind is None:
            self.err(1, path, "exactly one of fact, judgement or decision")
        description = self.text(value[kind], join(path, kind)) if kind else None

        type_ = value.get("type", "text")
        if type_ not in TYPES:
            self.err(1, join(path, "type"), "type is text, number, date, yes/no or list")
            type_ = None

        options = None
        if "options" in value:
            options = self.options(value["options"], join(path, "options"), type_)

        item_of = self.item_of(value["item_of"], join(path, "item_of")) if "item_of" in value else None
        by = None
        if kind == "decision":
            by = self.name(value["by"], join(path, "by"), "a role") if "by" in value else "user"
        guidance = self.text(value["guidance"], join(path, "guidance")) if "guidance" in value else None
        if attribute:
            return Attribute(name, kind, description, type_, options, item_of, by, guidance)

        record = None
        if "record" in value:
            entries = self.name_map(value["record"], join(path, "record"))
            record = tuple(
                a
                for k, v in entries
                if (a := self.expectation(k, v, join(join(path, "record"), k), attribute=True)) is not None
            )
        for_each = None
        if "for_each" in value:
            if "record" not in value:
                self.err(1, join(path, "for_each"), "for_each appears only on an expectation with record")
            for_each = self.ref(value["for_each"], join(path, "for_each"))
        return Expectation(name, kind, description, type_, options, item_of, by, guidance, record, for_each)

    def options(self, value: Any, path: str, type_: str | None) -> tuple[str, ...] | None:
        if not isinstance(value, list):
            self.err(1, path, "options is a list of strings")
            return None
        good = True
        for i, v in enumerate(value):
            if not isinstance(v, str):
                self.err(1, index(path, i), "an option is a string")
                good = False
        if type_ not in (None, "text", "list"):
            self.err(1, path, "options only on a text or list value")
            good = False
        return tuple(value) if good else None

    def item_of(self, value: Any, path: str) -> ItemOf | None:
        name = self.name(value, path, "item_of, an integration name,")
        return ItemOf(name) if name is not None else None


def as_folder(folder: Path | Folder) -> Folder:
    return FsFolder(folder) if isinstance(folder, (str, Path)) else folder


def parse(folder: Path | Folder) -> tuple[Method | None, list[Violation]]:
    """Read a method folder into a (possibly partial) tree, with every violation this module can see."""
    folder = as_folder(folder)
    parser = _Parser(folder)
    raw = folder.read_bytes("method.yaml")
    if raw is None:
        parser.err(1, "", "a method is a folder holding method.yaml")
        return None, parser.violations
    try:
        doc, duplicates = yamlio.load(raw.decode("utf-8"))
    except yamlio.YamlError as error:
        parser.err(1, "", f"not YAML: {error}")
        return None, parser.violations
    for dup in duplicates:
        parser.err(1, ".".join(dup).replace(".[", "["), "a key appears twice")
    return parser.method(doc), parser.violations


def folder_hash(folder: Path | Folder) -> str:
    """SHA-256 over the sorted manifest of (file hash, folder-relative path) lines, the folder's identity."""
    folder = as_folder(folder)
    manifest = b"".join(
        f"{hashlib.sha256(cast(bytes, folder.read_bytes(p))).hexdigest()}  {p}\n".encode()
        for p in sorted(folder.files(), key=lambda p: p.encode())
    )
    return hashlib.sha256(manifest).hexdigest()
