"""A pack's published scoring material (framework §10): a development set's register and its calibration set, public
pack files under the pack's `scoring/<set>/`, where <set> is the set's name in its pack.yaml:

- `scoring/<set>/register.yaml`, the set's register: used only if its SHA-256 is the one the pack's index pins for the
  set (`sets.<set>.register_sha256`);
- `scoring/<set>/calibration/items.jsonl`, the replay items each judge task is calibrated on, and `keys.jsonl`, their
  key rows, when the pack publishes them.

Only the evaluation tooling reads them. The pack's loader never requires them and the host never reads them, so none
of them is in the index's pins, released files or public inputs. A held-out set publishes nothing: its register and
items are given on the command line, and a path given there always wins."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from ..kernel import yamlio

#: The folder, in a pack's root, of its sets' published scoring material.
SCORING = "scoring"


@dataclass
class Published:
    """What a set publishes: its register and calibration items, each a path or None, with what was found, in
    words (notes), and what refuses (problems)."""

    register: Path | None = None
    items: Path | None = None
    keys: Path | None = None
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def set_name(set_root: Path) -> str | None:
    """A set's name, as its pack.yaml gives it (`set`); None if it gives none."""
    path = Path(set_root) / "pack.yaml"
    data = yamlio.load(path.read_text(encoding="utf-8"))[0] if path.is_file() else None
    return str(data["set"]) if isinstance(data, dict) and data.get("set") else None


def pinned_register(pack_root: Path, name: str) -> str | None:
    """The SHA-256 the pack's index pins for a set's register, if it pins one."""
    path = Path(pack_root) / "index.yaml"
    data = yamlio.load(path.read_text(encoding="utf-8"))[0] if path.is_file() else None
    entry = ((data or {}).get("sets") or {}).get(name) if isinstance(data, dict) else None
    return str(entry["register_sha256"]) if isinstance(entry, dict) and entry.get("register_sha256") else None


def published(pack_root: Path, set_root: Path) -> Published:
    """The set's published scoring material in its pack (the module's layout). A published register that its index
    does not pin, or whose SHA-256 is not the pin, refuses; missing calibration items are said, never guessed."""
    found = Published()
    name = set_name(set_root)
    if name is None:
        return found
    folder = Path(pack_root) / SCORING / name
    register = folder / "register.yaml"
    if register.is_file():
        pin = pinned_register(pack_root, name)
        actual = hashlib.sha256(register.read_bytes()).hexdigest()
        if pin is None:
            found.problems.append(f"published register {register}: the pack's index pins no register for set {name}")
        elif actual != pin:
            found.problems.append(f"published register {register}: its SHA-256 is {actual}, the index pins {pin}")
        else:
            found.register = register
            found.notes.append(f"register: the pack's published register for set {name} ({register}), its pin {pin}")
    else:
        found.notes.append(f"register: set {name} publishes none; nothing is scored without one")
    items = folder / "calibration" / "items.jsonl"
    if items.is_file():
        found.items = items
        keys = items.with_name("keys.jsonl")
        found.keys = keys if keys.is_file() else None
        found.notes.append(f"calibration items: the pack's published calibration set for set {name} ({items})")
    else:
        found.notes.append(
            f"calibration items: set {name} publishes no calibration set ({items} is absent), so no judge task is "
            "calibrated"
        )
    return found


def defaults(args, *, register: str = "register", items: str | None = None) -> tuple[list[str], list[str]]:
    """The command's register and calibration items, defaulted to the set's published ones where the command line
    gives none (`args.<register>`, `args.<items>`): (notes, problems). A path given on the command line always wins,
    and is said."""
    found = published(args.pack, args.set)
    notes, problems = [], list(found.problems)
    if getattr(args, register, None) is not None:
        notes.append(f"register: {getattr(args, register)}, as given")
    elif found.register is not None or not found.problems:
        setattr(args, register, found.register)
        notes += [n for n in found.notes if n.startswith("register:")]
    if items is not None:
        if getattr(args, items, None) is not None:
            notes.append(f"calibration items: {getattr(args, items)}, as given")
        else:
            setattr(args, items, found.items)
            notes += [n for n in found.notes if n.startswith("calibration items:")]
    return notes, problems
