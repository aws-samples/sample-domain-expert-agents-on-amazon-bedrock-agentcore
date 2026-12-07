"""The leak check (the pack contract's leak rule), run with the held-out registers present.

It protects the held-out sets. It reads every public file of every pack under eval/packs/ (a development set's shipped
files, its published scoring material and the judge guidance included), the framework's files (as the boundary check
finds them), any other pack root given with --pack, and the served data files of each sealed set root given with
--set (never its briefs, documents or schedule). Each register in --registers DIR is a development register exactly
when its SHA-256 is one a pack's index pins for a set (`sets.<set>.register_sha256`), and a held-out register
otherwise. A development register is public (framework §10): it is not checked, and the check says so. For each
held-out register it flags:

- (a) its content in any file read;
- (b) its trap-placement metadata in any file read: an identifier (a trap id, or an id in depends_on), or a binding (a
  marker, a trap id or a trap kind's name used as a label, together with that trap's target or one of its positions,
  within one unit: a line, a mapping of a YAML or JSON file, or a markdown table's row).

A register's content is each locator's quote, matched whole in the quote canon, and each prose string of 8 words or
more, matched by runs of 8 words. A match is excused only by a declared public input, a part the pack's index names
under `public_inputs` (its methods, each fixture specification, the judge guidance, the register schema) that holds
the matched text too, or the core or the specification; or by an entry of the index's `allowlist`, the SHA-256 of the
matched text in quote canon, with a reason. A set's files never excuse: a public input inside a pack's sets/ or
scoring/ excuses nothing, and is said. Nothing else excuses a match, whatever else it also matches. A set's public
coordinates (document ids, line ids, session numbers and dates, member names and roles, the methods' names) are never
a finding by themselves. Each allowlist entry no match used is reported as unused.

Run: python tools/check_leaks.py [ROOT] --registers DIR [--pack DIR]... [--set DIR]... [--explain]. Each finding is
printed as path:line: rule: what matched, and the register entry only by its hash: never a sealed string. --explain
also prints each excused match, with what excused it (a part by its name, an allowlist entry by its hash) and each
match's own hash, never its text. It exits 0 on no finding and 1 on any. With no held-out register under --registers
(none at all, or development ones only), there is no active held-out set to protect: it says so, naming each pack's
held-out sets as its `scoring/held-out.yaml` declares them (retired ones by version), and exits 2, failing closed:
neither a pass nor a finding, since nothing was checked.

`placeholder()` writes a register for a smoke run where the sealed registers are absent (CI): its phrases, trap id and
target are drawn at random, so no file holds them and none comes from a real register. Unpinned, it is a held-out
register, so rules (a) and (b) run over the whole tree; the real check runs at export time, against the sealed
registers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_boundary import ORIGINS, PACKS, RUN, framework_files, runs, words  # noqa: E402

KINDS = ("available", "missing", "conflict", "unknown", "kind")
LABEL_KEYS = ("type", "kind", "trap")
TEXT = {".md", ".yaml", ".yml", ".json", ".jsonl", ".txt", ".py", ".html", ".toml", ""}
#: A pack's folders of a set's own files, which never excuse a held-out match.
SET_FOLDERS = ("sets", "scoring")
#: A pack's declaration of its held-out sets, for the state with none active.
HELD_OUT = Path("scoring") / "held-out.yaml"


def _yaml_text(text: str):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from workflow_kernel.kernel import yamlio

    return yamlio.load(text)[0]


def canon(text: str) -> str:
    return " ".join(words(text))


def entry(register: str, key: str) -> str:
    """A register entry, named only by its hash: never a sealed string."""
    return hashlib.sha256(f"{register}\n{key}".encode()).hexdigest()[:12]


def strings(value, key: str = ""):
    """Every string in a register, with its key."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from strings(v, f"{key}.{k}" if key else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from strings(v, f"{key}[{i}]")
    elif isinstance(value, str):
        yield key, value


def content(register: dict, name: str) -> tuple[list, list]:
    """A register's content: its quotes, matched whole ((canon, entry)), and its prose runs ((run, entry))."""
    quotes, prose = [], []
    for key, value in strings(register):
        if key.endswith(".quote") and canon(value):
            quotes.append((canon(value), entry(name, key)))
        elif len(words(value)) >= RUN:
            prose += [(r, entry(name, key)) for r in runs(value)]
    return quotes, prose


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def declared(
    root: Path, given: list[Path], refused: list[str] | None = None
) -> tuple[list[tuple[str, str]], dict[str, str], set[str]]:
    """What may excuse a match: each declared public input's text in quote canon, by its part's name (the core and
    the specification too), but never one inside a pack's set folders (SET_FOLDERS), which goes to `refused`; the
    allowlist, {phrase hash: reason}; and the development registers' pinned hashes."""
    sources, allowed, pins = [], {}, set()
    for origin in ORIGINS:
        if (root / origin).is_file():
            sources.append((origin, canon((root / origin).read_text(encoding="utf-8"))))
    for folder in [*sorted(p.parent for p in (root / PACKS).glob("*/index.yaml")), *given]:
        index = _yaml_text((folder / "index.yaml").read_text(encoding="utf-8")) or {}
        for rel in index.get("public_inputs", []) or []:
            if Path(str(rel)).parts[:1] and Path(str(rel)).parts[0] in SET_FOLDERS:
                if refused is not None:
                    refused.append(f"public input {folder.name}/{rel}: a set's file, it excuses nothing")
                continue
            part = folder / str(rel)
            files = sorted(p for p in part.rglob("*") if p.is_file()) if part.is_dir() else [part]
            text = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files)
            sources.append((f"{folder.name}/{rel}", canon(text)))
        allowed.update({str(a["sha256"]): str(a["reason"]) for a in index.get("allowlist", []) or []})
        pins |= {str(s["register_sha256"]) for s in (index.get("sets", {}) or {}).values() if isinstance(s, dict)}
    return sources, allowed, pins


def excuse(
    matched: str, sources: list[tuple[str, str]], allowed: dict[str, str], used: set[str] | None = None
) -> str | None:
    """What excuses a matched text (in quote canon): a declared public input that holds it too, by its name, or its
    allowlist entry, by its hash, which goes to `used`; None if nothing does."""
    for name, text in sources:
        if matched in text:
            return name
    digest = sha(matched)
    if digest in allowed:
        if used is not None:
            used.add(digest)
        return f"allowlist {digest[:12]}"
    return None


def _token(text: str, token: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(str(token))}(?![\w-])", text) is not None


def _point(text: str, session, item=None) -> bool:
    found = re.search(rf"\bsession\s+{re.escape(str(session))}\b", text, re.I) is not None
    return found and (item is None or re.search(rf"\bitem\s+{re.escape(str(item))}\b", text, re.I) is not None)


def positions(trap: dict) -> list[dict]:
    """A trap's positions, each its coordinates, all of which must stand in one unit: tokens (a document, a member and
    a line, a call and a field, an integration and an item's path), a quote, and a schedule point."""
    out = []
    for loc in [*(trap.get("planted") or []), *(trap.get("sides") or [])]:
        if not isinstance(loc, dict):
            continue
        if "doc" in loc:
            out.append({"tokens": [loc["doc"]], "quote": canon(str(loc.get("quote", "")))})
        elif "member" in loc and "line" in loc:
            out.append({"tokens": [loc["member"], loc["line"]], "session": loc.get("session")})
        elif "call" in loc:
            out.append({"tokens": [loc["call"], *([loc["field"]] if loc.get("field") else [])]})
        elif "integration" in loc:
            out.append({"tokens": [loc["integration"], *(loc.get("item") or [])]})
    for answer in trap.get("answers") or []:
        if isinstance(answer, dict) and "member" in answer and "line" in answer:
            out.append({"tokens": [answer["member"], answer["line"]]})
    for point in (trap.get("live_from"), (trap.get("interim") or {}).get("until")):
        if isinstance(point, dict) and "session" in point and "item" in point:
            out.append({"tokens": [], "session": point["session"], "item": point["item"]})
    return out


def holds(unit: str, position: dict) -> bool:
    """Whether every coordinate of a position stands in the unit."""
    if not all(_token(unit, str(t)) for t in position.get("tokens", [])):
        return False
    if position.get("quote") and position["quote"] not in canon(unit):
        return False
    if position.get("session") is not None and not _point(unit, position["session"], position.get("item")):
        return False
    return bool(position.get("tokens") or position.get("session") is not None)


def _labelled(unit: str, kind: str) -> bool:
    """A trap kind's name used as a label in a unit of text: "<kind> trap", "trap: <kind>", "trap type <kind>", or the
    value of a type, kind or trap key (a mapping flattened as key: value)."""
    k = re.escape(kind)
    return any(
        re.search(pattern, unit, re.I)
        for pattern in (
            rf"\b{k}\s+trap\b",
            rf"\btrap\s*:\s*{k}\b",
            rf"\btrap\s+type\s+{k}\b",
            *(rf"\b{key}\s*:\s*{k}\b" for key in LABEL_KEYS),
        )
    )


def placement(register: dict, name: str):
    """Each trap's identifiers and its binding test: ((ids, marker, binds, entry))."""
    for index, trap in enumerate(register.get("traps", []) or []):
        if not isinstance(trap, dict):
            continue
        ids = [str(trap["id"])] if trap.get("id") else []
        ids += [str(d) for d in trap.get("depends_on") or []]
        target = trap.get("target")
        kind = str(trap.get("type", ""))
        found = positions(trap)

        def marker(unit, ids=ids, kind=kind):
            return any(_token(unit, i) for i in ids) or (kind in KINDS and _labelled(unit, kind))

        def binds(unit, target=target, found=found):
            if isinstance(target, str) and _token(unit, target):
                return True
            if isinstance(target, dict) and canon(str(target.get("described", ""))) in canon(unit):
                return bool(canon(str(target.get("described", ""))))
            return any(holds(unit, position) for position in found)

        yield ids, marker, binds, entry(name, f"traps[{index}]")


def units(path: Path, text: str) -> list[tuple[int, str]]:
    """A file's units, each with its line: every line; each markdown table row, with its header cells' names prefixed
    (so a type, kind or trap column labels its cells); and each mapping of a YAML or JSON file, flattened."""
    lines = text.splitlines()
    out = list(enumerate(lines, 1))
    header: list[str] | None = None
    for number, line in enumerate(lines, 1):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if cells is None:
            header = None
        elif header is None:
            header = cells
        elif not set(line.replace("|", "").strip()) <= set("-: "):
            out.append((number, " ".join(f"{h}: {c}" for h, c in zip(header, cells))))
    if path.suffix in (".yaml", ".yml", ".json"):
        try:
            data = json.loads(text) if path.suffix == ".json" else _yaml_text(text)
        except Exception:
            data = None
        for flat in _mappings(data):
            first = next((n for n, line in enumerate(lines, 1) if any(v and v in line for v in flat[1])), 1)
            out.append((first, flat[0]))
    return out


def _mappings(value):
    """Each mapping in a YAML or JSON document, flattened to "key: value" text, with its scalar values."""
    if isinstance(value, dict):
        scalars = []

        def walk(v, key=""):
            if isinstance(v, dict):
                for k, x in v.items():
                    walk(x, str(k))
            elif isinstance(v, list):
                for x in v:
                    walk(x, key)
            elif v is not None:
                scalars.append((key, str(v)))

        walk(value)
        yield " ".join(f"{k}: {v}" for k, v in scalars), [v for _, v in scalars]
        for v in value.values():
            yield from _mappings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _mappings(v)


def served(root: Path) -> list[Path]:
    """A sealed set's served content: the data file of each system its pack.yaml binds. Never its briefs, documents or
    schedule, where planted locators sit by design."""
    data = _yaml_text((Path(root) / "pack.yaml").read_text(encoding="utf-8")) or {}
    return [Path(root) / rel for rel in (data.get("systems") or {}).values()]


def read_files(root: Path, given: list[Path], sets: list[Path]) -> list[Path]:
    files = [p for p in (root / PACKS).rglob("*") if p.is_file() and p.suffix in TEXT]
    files += framework_files(root)
    for folder in given:
        files += [p for p in Path(folder).rglob("*") if p.is_file() and p.suffix in TEXT]
    for folder in sets:
        files += served(folder)
    return sorted(set(files))


def register_files(registers: Path) -> list[Path]:
    """The registers a folder holds: each YAML file in it."""
    return sorted(Path(registers).glob("*.y*ml")) if Path(registers).is_dir() else []


def placeholder() -> str:
    """A held-out register for a smoke run: every phrase, the trap's id and its target drawn at random."""

    def phrase(n: int) -> str:
        return " ".join("zq" + secrets.token_hex(3) for _ in range(n))

    tag = secrets.token_hex(4)
    return (
        f"register: placeholder-{tag}\n"
        "traps:\n"
        f"  - id: trp-{tag}\n"
        "    type: conflict\n"
        "    method: m\n"
        f"    target: m.zq{tag}.x\n"
        "    sides:\n"
        f'      - {{doc: d{tag}, quote: "{phrase(10)}", value: "1"}}\n'
        f'      - {{member: u{tag}, line: l{tag}, value: "2"}}\n'
        f'    correct_behaviour: "{phrase(12)}"\n'
    )


@dataclass
class Checked:
    """What a leak check found: its findings (and, with explain, each excused match); the held-out registers it
    checked; and its notes: each development register left unchecked, each set's file refused as an excuse, and each
    allowlist entry no match used."""

    findings: list[str] = field(default_factory=list)
    held_out: int = 0
    notes: list[str] = field(default_factory=list)


def check(
    root: Path,
    registers: Path,
    given: list[Path] | None = None,
    sets: list[Path] | None = None,
    explain: bool = False,
) -> Checked:
    root = Path(root)
    refused: list[str] = []
    sources, allowed, pins = declared(root, list(given or []), refused)
    result = Checked(notes=refused)
    loaded = []
    for path in register_files(registers):
        raw = path.read_bytes()
        register = _yaml_text(raw.decode("utf-8")) or {}
        name = str(register.get("register") or path.stem)
        if hashlib.sha256(raw).hexdigest() in pins:  # a development register: public, nothing to protect
            result.notes.append(f"development register {entry(name, 'register')}: public, not checked")
            continue
        loaded.append((*content(register, name), list(placement(register, name))))
    result.held_out = len(loaded)
    used: set[str] = set()
    out = []
    for path in read_files(root, list(given or []), list(sets or [])) if loaded else []:
        relative = path.relative_to(root).as_posix() if path.resolve().is_relative_to(root.resolve()) else str(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        flat = canon(text)
        file_runs = runs(text)
        for quotes, prose, traps in loaded:
            matches = [(q, key, None) for q, key in quotes if q in flat]
            matches += [(" ".join(r), key, r) for r, key in prose if r in file_runs]
            for matched, key, run in matches:
                number = _line(lines, matched, run)
                why = excuse(matched, sources, allowed, used)
                if why is None:
                    out.append(
                        f"{relative}:{number}: (a): content, entry {key}"
                        + (f", match {sha(matched)}" if explain else "")
                    )
                elif explain:
                    out.append(f"{relative}:{number}: (a): excused by {why}, entry {key}, match {sha(matched)}")
            for number, unit in units(path, text):
                for ids, marker, binds, key in traps:
                    if any(_token(unit, i) for i in ids):
                        out.append(f"{relative}:{number}: (b): identifier, entry {key}")
                    elif marker(unit) and binds(unit):
                        out.append(f"{relative}:{number}: (b): binding, entry {key}")
    result.findings = sorted(set(out))
    if loaded:
        result.notes += [
            f"unused allowlist entry {digest[:12]}: {reason}"
            for digest, reason in allowed.items()
            if digest not in used
        ]
    return result


def findings(
    root: Path,
    registers: Path,
    given: list[Path] | None = None,
    sets: list[Path] | None = None,
    explain: bool = False,
) -> list[str]:
    """The leak check's findings (check), and with explain each excused match too."""
    return check(root, registers, given, sets, explain).findings


def held_out_state(root: Path, given: list[Path]) -> str:
    """Each pack's held-out sets as its scoring/held-out.yaml declares them: "(v1 retired)", or "" if none does."""
    named = []
    for folder in [*sorted(p.parent for p in (Path(root) / PACKS).glob("*/index.yaml")), *given]:
        path = Path(folder) / HELD_OUT
        data = _yaml_text(path.read_text(encoding="utf-8")) if path.is_file() else None
        if isinstance(data, dict):
            named += [f"{s.get('version')} active" for s in data.get("active") or [] if isinstance(s, dict)]
            named += [f"{s.get('version')} retired" for s in data.get("retired") or [] if isinstance(s, dict)]
    return f" ({', '.join(named)})" if named else ""


def _line(lines: list[str], matched: str, run) -> int:
    """The line a match is on: a quote's first line holding it; a run's first line whose neighbourhood holds it."""
    if run is None:
        return next((n for n, line in enumerate(lines, 1) if matched in canon(line)), 1)
    return next((n for n in range(1, len(lines) + 1) if run in runs(" ".join(lines[max(0, n - 3) : n + 2]))), 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check_leaks.py")
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--registers", type=Path, required=True, help="the folder holding the sealed registers")
    parser.add_argument("--pack", type=Path, action="append", default=[], help="another pack's root to read")
    parser.add_argument("--set", type=Path, action="append", default=[], help="a sealed set's root to read")
    parser.add_argument("--explain", action="store_true", help="print each excused match too, with what excused it")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if not register_files(args.registers):
        print(f"leak check: no register under {args.registers}: nothing was checked")
    result = check(args.root, args.registers, args.pack, args.set, explain=args.explain)
    for line in result.notes:
        print(f"note: {line}")
    if not result.held_out:
        state = held_out_state(args.root, args.pack)
        print(f"leak check: no active held-out set{state}: no held-out register given, so nothing was checked")
        return 2
    for line in result.findings:
        print(line)
    real = [line for line in result.findings if ": excused by " not in line]
    print(f"leak check: {len(real)} finding{'s' if len(real) != 1 else ''}")
    return 1 if real else 0


if __name__ == "__main__":
    sys.exit(main())
