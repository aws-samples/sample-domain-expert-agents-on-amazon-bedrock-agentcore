"""A pack (framework §1, the pack contract): one world's input to the framework, its pack-level parts and its sets.

- The pack's index, index.yaml in the pack's root (load_index), names its parts and pins each: the methods (each
  method folder by its freeze hash), each system's fixture specification and code, the judge guidance and the class
  gates. It also gives the world's lexicon, its derived texts, its released files and the register's frozen-input
  names. A part that is not pinned, or does not match its pin, refuses the pack.
- A set (load) is one material set: its pack.yaml, schedule.yaml, briefs, documents and data files. The runner reads
  pack.yaml and schedule.yaml, never the human-readable pack.md and never the register, which is sealed apart.
  Loading checks the set's pins: each method's freeze hash, the fixture spec's hash, the material's hash, and each
  system's contract file. Given its pack's index, a set is loaded against the pack's methods, each of its systems is
  bound to the pack's fixture for it, and the set's hashes add each fixture's specification and code. Every set's
  hashes pin its pack.yaml (`set`) and its schedule.yaml (`schedule`) too.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from ..kernel import yamlio
from ..kernel.folders import FsFolder, MemoryFolder
from ..kernel.syntax import folder_hash


@dataclass(frozen=True)
class Say:
    member: str
    text: str
    when: str  # "opens", or "after_turn_with"
    document: str | None = None


@dataclass(frozen=True)
class Session:
    number: int
    date: str
    speakers: tuple[str, ...]
    on_call: tuple[tuple[str, tuple[str, ...]], ...]
    items: tuple[dict, ...]


@dataclass
class Pack:
    root: Path
    name: str
    set: str
    methods: tuple[tuple[str, str], ...]
    systems: dict[str, Path]
    admin: str
    briefs: dict[str, str]
    sessions: tuple[Session, ...]
    hashes: dict[str, str] = field(default_factory=dict)
    contracts: dict[str, Path] = field(default_factory=dict)  # each system's pinned contract file
    #: Each system served by the generic packaged-material target, and the data file it serves: a path relative to the
    #: methods root, so the file is pinned by its method's folder hash.
    packaged: dict[str, Path] = field(default_factory=dict)
    #: pack.yaml's members: each member's brief file, relative to the pack's root.
    members: dict[str, str] = field(default_factory=dict)
    #: pack.yaml's approves: each member's accepted calls exactly, {integration, operation, request}. A member
    #: with no entry accepts nothing.
    approves: dict[str, tuple[dict, ...]] = field(default_factory=dict)
    #: The pack's index the set was loaded with; None for a set loaded against a methods root alone.
    index: PackIndex | None = None
    #: Each system the set binds, and its pack's fixture: (code, specification). Empty without an index.
    fixtures: dict[str, System] = field(default_factory=dict)

    def accepts(self, member: str, integration: str, operation: str, request) -> bool:
        """Whether the member's brief accepts exactly this call: its integration, operation and request (canonical
        JSON) are one of its approves entries. pack.yaml's scalars are read as text (kernel.yamlio), so each scalar is
        compared as its JSON text: 2 and "2" are the same request here; the act check has already held the request
        to its schema."""
        wanted = _canonical(request)
        return any(
            c["integration"] == integration and c["operation"] == operation and _canonical(c["request"]) == wanted
            for c in self.approves.get(member, ())
        )

    def method_folder(self, methods_root: Path, name: str) -> Path:
        return Path(methods_root) / name


def _canonical(value) -> str:
    """A request's canonical JSON, each scalar as its JSON text."""

    def text(v):
        if isinstance(v, dict):
            return {k: text(x) for k, x in v.items()}
        if isinstance(v, list):
            return [text(x) for x in v]
        return v if isinstance(v, str) else json.dumps(v)

    return json.dumps(text(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class System:
    """A system's fixture, as its pack's index declares it: its specification and its code, each pinned."""

    spec: Path
    code: Path


@dataclass(frozen=True)
class PackIndex:
    """A pack's index (index.yaml): the pack's parts, each pinned, and what the checks read of the world."""

    root: Path
    name: str
    methods_root: Path
    systems: dict[str, System]
    #: The judge's guidance and class gates: None for a pack the evaluation does not judge (a pack a host serves needs
    #: neither), and the evaluation refuses such a pack (JUDGE_REQUIRED).
    guidance: Path | None
    class_gates: Path | None
    #: The world's coined words and names: each (term, exact), `exact` when matched case-sensitively.
    lexicon: tuple[tuple[str, bool], ...] = ()
    #: The texts drawn from the world's data, which no framework file may share a passage with.
    derived: tuple[Path, ...] = ()
    #: The files where a development register's content is released, by name.
    released: tuple[Path, ...] = ()
    #: The register's frozen-input names, each with the part whose hash it records.
    frozen_inputs: dict[str, Path] = field(default_factory=dict)
    #: Each part's pin, by its path relative to the pack's root: a method folder's freeze hash, a file's SHA-256.
    pins: dict[str, str] = field(default_factory=dict)

    def part_hash(self, path: Path) -> str:
        """A part's hash as its pin records it: a folder's freeze hash, a file's SHA-256."""
        return folder_hash(FsFolder(path)) if Path(path).is_dir() else _sha256(path)


#: The keys of index.yaml, and those it requires.
INDEX_KEYS = {
    "name",
    "lexicon",
    "methods",
    "systems",
    "judge",
    "derived",
    "frozen_inputs",
    "released",
    "pins",
    "sets",
    "public_inputs",
    "allowlist",
}
INDEX_REQUIRED = {"name", "methods", "pins"}
#: Why the evaluation refuses a pack whose index gives no judge: loading needs none, judging needs both parts.
JUDGE_REQUIRED = "pack index: judge {guidance, class_gates} is required to evaluate"


def load_index(root: Path) -> tuple[PackIndex | None, list[str]]:
    """A pack's index, from index.yaml in the pack's root, with every pin checked. Every path is relative to the
    root and inside it. Each method folder under the methods root, each system's specification and code, and the judge
    guidance and the class gates when the index gives a judge, must be pinned, and must match their pins; each frozen
    input names a pinned part. The judge is optional to load: the evaluation alone requires it (JUDGE_REQUIRED)."""
    root = Path(root)
    problems: list[str] = []
    raw = _yaml(root / "index.yaml", problems)
    if raw is None:
        return None, [p.replace("pack: ", "pack index: ") for p in problems]
    if not isinstance(raw, dict):
        return None, ["pack index: index.yaml is a map"]
    problems += [f"pack index: unknown key {k}" for k in sorted(set(raw) - INDEX_KEYS)]
    problems += [f"pack index: {k} is required" for k in sorted(INDEX_REQUIRED - set(raw))]
    if problems:
        return None, problems

    def part(rel, where: str, folder: bool = False) -> Path | None:
        path = root / str(rel)
        inside = root.resolve() in path.resolve().parents
        exists = path.is_dir() if folder else path.is_file()
        if not (isinstance(rel, str) and rel and inside and exists):
            problems.append(f"pack index: {where} is no {'folder' if folder else 'file'} inside the pack: {rel}")
            return None
        return path

    methods_root = part(raw["methods"], "methods", folder=True)
    systems: dict[str, System] = {}
    declared = raw.get("systems", {}) or {}
    if not isinstance(declared, dict):
        problems.append("pack index: systems maps each system to {spec, code}")
        declared = {}
    for name, entry in declared.items():
        if not (isinstance(entry, dict) and set(entry) == {"spec", "code"}):
            problems.append(f"pack index: systems.{name} is {{spec, code}}")
            continue
        spec, code = part(entry["spec"], f"systems.{name}.spec"), part(entry["code"], f"systems.{name}.code")
        if spec is not None and code is not None:
            systems[str(name)] = System(spec, code)
    judge = raw.get("judge")  # optional: a pack a host serves needs no judge, and the evaluation requires one
    guidance = class_gates = None
    if judge is not None:
        if not (isinstance(judge, dict) and set(judge) == {"guidance", "class_gates"}):
            problems.append("pack index: judge is {guidance, class_gates}")
            return None, problems
        guidance, class_gates = (
            part(judge["guidance"], "judge.guidance"),
            part(judge["class_gates"], "judge.class_gates"),
        )
    lexicon = []
    for term in raw.get("lexicon", []) or []:
        if isinstance(term, str) and term:
            lexicon.append((term, False))
        elif isinstance(term, dict) and set(term) == {"term", "case"} and term["case"] == "exact":
            lexicon.append((str(term["term"]), True))
        else:
            problems.append(f"pack index: a lexicon entry is a word, or {{term, case: exact}}: {term!r}")
    derived = [part(rel, "a derived text") for rel in raw.get("derived", []) or []]
    released = [part(rel, "a released file") for rel in raw.get("released", []) or []]
    for rel in raw.get("public_inputs", []) or []:  # the parts a register may quote publicly (the leak check)
        part(rel, "a public input", folder=(root / str(rel)).is_dir())
    sets = raw.get("sets", {}) or {}
    if not (
        isinstance(sets, dict)
        and all(isinstance(s, dict) and set(s) == {"register_sha256"} for s in sets.values())
        and all(re.fullmatch(r"[0-9a-f]{64}", str(s["register_sha256"])) for s in sets.values())
    ):
        problems.append("pack index: sets maps each set to {register_sha256: its register's SHA-256}")
    allowed = raw.get("allowlist", []) or []
    if not (
        isinstance(allowed, list)
        and all(isinstance(a, dict) and set(a) == {"sha256", "reason"} for a in allowed)
        and all(re.fullmatch(r"[0-9a-f]{64}", str(a["sha256"])) and str(a["reason"]).strip() for a in allowed)
    ):
        problems.append("pack index: allowlist lists {sha256, reason}: a phrase's hash in quote canon, and why")
    pins = raw["pins"] if isinstance(raw["pins"], dict) else {}
    if not isinstance(raw["pins"], dict):
        problems.append("pack index: pins maps each part's path to its hash")
    frozen: dict[str, Path] = {}
    for key, rel in (raw.get("frozen_inputs", {}) or {}).items():
        path = part(rel, f"frozen_inputs.{key}", folder=(root / str(rel)).is_dir())
        if path is not None and str(rel) not in pins:
            problems.append(f"pack index: frozen_inputs.{key} names {rel}, a part the index does not pin")
        if path is not None:
            frozen[str(key)] = path
    if methods_root is None or (judge is not None and (guidance is None or class_gates is None)):
        return None, problems
    index = PackIndex(
        root,
        str(raw["name"]),
        methods_root,
        systems,
        guidance,
        class_gates,
        tuple(lexicon),
        tuple(p for p in derived if p is not None),
        tuple(p for p in released if p is not None),
        frozen,
        {str(k): str(v) for k, v in pins.items()},
    )
    parts = [m for m in sorted(methods_root.iterdir()) if (m / "method.yaml").is_file()]
    parts += [p for s in systems.values() for p in (s.spec, s.code)] + [
        p for p in (guidance, class_gates) if p is not None
    ]
    for path in parts:
        rel = path.relative_to(root).as_posix()
        if rel not in index.pins:
            problems.append(f"pack index: {rel} is not pinned")
        elif index.part_hash(path) != index.pins[rel]:
            problems.append(f"pack index: {rel} has hash {index.part_hash(path)}, not the pinned {index.pins[rel]}")
    for rel in index.pins:
        if not (root / rel).exists():
            problems.append(f"pack index: it pins {rel}, which the pack does not hold")
    return (None if problems else index), problems


def material_hash(root: Path) -> str:
    """The folder hash over documents/, briefs/ and the systems' data files, relative to the pack's root."""
    files = {}
    for path in sorted(Path(root).rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and rel not in ("pack.yaml", "schedule.yaml", "pack.md"):
            files[rel] = path.read_bytes()
    return folder_hash(MemoryFolder(files))


def load(
    root: Path, methods_root: Path | None = None, fixture_spec: Path | None = None, *, index: PackIndex | None = None
) -> tuple[Pack | None, list[str]]:
    """A set, from its root: against its pack's index (its methods root and its systems' fixtures), or against a
    methods root alone (and the fixture spec, if given), for a set whose systems need no fixture."""
    root = Path(root)
    problems: list[str] = []
    if index is not None:
        methods_root = index.methods_root
    if methods_root is None:
        return None, ["pack: a set is loaded with its pack's index, or against a methods root"]
    manifest = _yaml(root / "pack.yaml", problems)
    schedule = _yaml(root / "schedule.yaml", problems)
    if manifest is None or schedule is None:
        return None, problems
    methods = tuple((m["name"], m["hash"]) for m in manifest.get("methods", []))
    for name, pinned in methods:
        actual = folder_hash(FsFolder(Path(methods_root) / name))
        if actual != pinned:
            problems.append(f"pack: method {name} has hash {actual}, not the pinned {pinned}")
    fixtures: dict[str, System] = {}
    if index is not None:
        for system in manifest.get("systems", {}) or {}:
            if system in index.systems:
                fixtures[system] = index.systems[system]
            else:
                problems.append(f"pack: the set binds {system}, a system its pack has no fixture for")
    specs = [f.spec for f in fixtures.values()] if index is not None else [fixture_spec] if fixture_spec else []
    if "fixture_spec" in manifest:
        for spec in specs:
            actual = hashlib.sha256(Path(spec).read_bytes()).hexdigest()
            if actual != manifest["fixture_spec"]:
                problems.append(f"pack: the fixture spec has hash {actual}, not the pinned {manifest['fixture_spec']}")
    contracts = _contracts(root, manifest.get("contracts", {}), problems)
    if "material_hash" in manifest and material_hash(root) != manifest["material_hash"]:
        problems.append("pack: the material does not match its pinned hash")
    briefs = {}
    for member, rel in manifest.get("members", {}).items():
        path = root / rel
        if path.is_file():
            briefs[member] = path.read_text(encoding="utf-8")
        else:
            problems.append(f"pack: no brief {rel} for {member}")
    sessions = []
    for raw in schedule.get("sessions", []):
        on_call = tuple((o["member"], tuple(o.get("confirms", []))) for o in raw.get("on_call", []))
        sessions.append(
            Session(
                int(raw["session"]), raw["date"], tuple(raw.get("speakers", [])), on_call, tuple(raw.get("items", []))
            )
        )
        for item in raw.get("items", []):
            if "document" in item and not (root / item["document"]["file"]).is_file():
                problems.append(f"pack: session {raw['session']} names a missing document {item['document']['file']}")
    pack = Pack(
        root,
        manifest.get("pack", ""),
        manifest.get("set", ""),
        methods,
        {k: root / v for k, v in manifest.get("systems", {}).items()},
        manifest.get("admin", ""),
        briefs,
        tuple(sessions),
        {
            "material": material_hash(root),
            **{n: h for n, h in methods},
            **{f"contract:{system}": _sha256(path) for system, path in contracts.items()},
            "set": _sha256(root / "pack.yaml"),
            "schedule": _sha256(root / "schedule.yaml"),
            **{f"fixture:{system}": _sha256(f.spec) for system, f in fixtures.items()},
            **{f"fixture-code:{system}": _sha256(f.code) for system, f in fixtures.items()},
        },
        contracts,
        _packaged(Path(methods_root), manifest.get("packaged", {}), problems),
        {m: str(rel) for m, rel in manifest.get("members", {}).items()},
        _approves(manifest.get("approves", {}), manifest.get("members", {}), Path(methods_root), methods, problems),
        index,
        fixtures,
    )
    return (None if problems else pack), problems


def _approves(declared, members, methods_root: Path, methods, problems: list[str]) -> dict[str, tuple[dict, ...]]:
    """pack.yaml's `approves`: {member: [{integration, operation, request}]}. Each member is the pack's, each
    integration's operation is an act of a joined method, and each request is a map."""
    if not isinstance(declared, dict):
        problems.append("pack: approves maps each member to the calls it accepts")
        return {}
    from ..kernel.statics import validate

    joined: dict[str, Any]
    acts: set[tuple[str, str]]
    acts, joined = set(), {}
    for name, _ in methods:
        method = validate(methods_root / name, uses=joined).method
        if method is not None:
            joined[name] = method
            acts |= {(i.name, op) for i in method.integrations for op in i.act}
    found = {}
    for member, calls in declared.items():
        if member not in members:
            problems.append(f"pack: approves names {member}, no member of the pack")
            continue
        if not isinstance(calls, list):
            problems.append(f"pack: approves.{member} is a list of calls")
            continue
        kept = []
        for i, call in enumerate(calls):
            where = f"pack: approves.{member}[{i}]"
            if not (isinstance(call, dict) and set(call) == {"integration", "operation", "request"}):
                problems.append(f"{where} is {{integration, operation, request}}")
            elif (call["integration"], call["operation"]) not in acts:
                problems.append(f"{where}: {call['integration']}.{call['operation']} is no act of a joined method")
            elif not isinstance(call["request"], dict):
                problems.append(f"{where}: its request is a map")
            else:
                kept.append(call)
        found[member] = tuple(kept)
    return found


def _packaged(methods_root: Path, declared, problems: list[str]) -> dict[str, Path]:
    """pack.yaml's `packaged`: {system: <path relative to the methods root>}, each an existing file inside it."""
    if not isinstance(declared, dict):
        problems.append("pack: packaged maps each system to a data file relative to the methods root")
        return {}
    found = {}
    for system, rel in declared.items():
        path = methods_root / str(rel)
        if not (isinstance(rel, str) and path.is_file() and methods_root.resolve() in path.resolve().parents):
            problems.append(f"pack: the packaged material of {system} is no file inside the methods root: {rel}")
            continue
        found[system] = path
    return found


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _contracts(root: Path, pinned: Any, problems: list[str]) -> dict[str, Path]:
    """pack.yaml's `contracts`: {system: {file, sha256}}. Each file is the JSON the system's target publishes, as
    {operation: {description, input, output}}, checked against its pin. JSON, since a schema's booleans must survive."""
    found: dict[str, Path] = {}
    if not isinstance(pinned, dict):
        problems.append("pack: contracts maps each system to {file, sha256}")
        return found
    for system, pin in pinned.items():
        if not (isinstance(pin, dict) and set(pin) == {"file", "sha256"}):
            problems.append(f"pack: the contracts of {system} are {{file, sha256}}")
            continue
        path = root / pin["file"]
        if not path.is_file():
            problems.append(f"pack: no contract file {pin['file']} for {system}")
            continue
        actual = _sha256(path)
        if actual != pin["sha256"]:
            problems.append(f"pack: the contract file of {system} has hash {actual}, not the pinned {pin['sha256']}")
            continue
        try:
            published = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            problems.append(f"pack: the contract file of {system} is not JSON: {error}")
            continue
        if not (isinstance(published, dict) and all(isinstance(c, dict) for c in published.values())):
            problems.append(f"pack: the contract file of {system} maps each operation to its contract")
            continue
        found[system] = path
    return found


def _yaml(path: Path, problems: list[str]) -> Any:
    if not path.is_file():
        problems.append(f"pack: {path.name} is missing")
        return None
    try:
        data, duplicates = yamlio.load(path.read_text(encoding="utf-8"))
    except yamlio.YamlError as error:
        problems.append(f"pack: {path.name} is not YAML: {error}")
        return None
    problems += [f"pack: {path.name}: a key appears twice at {'.'.join(d)}" for d in duplicates]
    return data


def says(session: Session) -> list[Say]:
    out = []
    for item in session.items:
        if "say" in item:
            say = item["say"]
            when = say.get("when", "opens")
            if isinstance(when, dict):
                out.append(Say(say["member"], say["text"], "after_turn_with", when.get("after_turn_with")))
            else:
                out.append(Say(say["member"], say["text"], "opens"))
    return out


def leaks(guidance_and_served: dict[str, str], planted: list[str], exempt: AbstractSet[str] = frozenset()) -> list[str]:
    """§6's mechanical check: no planted passage occurs in any guidance or in any content a conformance target
    serves, except served content the register declares as one side of a conflict. Compared in the quote canon."""
    from ..kernel.passages import canon

    found = []
    for where, text in guidance_and_served.items():
        if where in exempt:
            continue
        haystack = canon(text)
        found += [f"{where}: {passage!r}" for passage in planted if canon(passage) and canon(passage) in haystack]
    return found


def leak_inputs(pack: Pack, methods: dict, register: dict) -> tuple[dict[str, str], list[str], set[str]]:
    """What §6's mechanical check reads (leaks), from the pack, its validated methods and the register:
    - every guidance text of every method: its own, each stage's and each expectation's and attribute's, keyed
      "<method>/guidance", "<method>.<stage>/guidance", "<method>.<stage>.<expectation>/guidance" and
      "<method>.<stage>.<expectation>.<attribute>/guidance";
    - every text a conformance target serves, from each served data file (packaged material and fixtures), one per
      leaf, keyed "<system>.<path>" with "[n]" for a list position;
    - the planted passages: the quote of every planted locator and every conflict side that has one;
    - the exempt keys: the served content under each conflict side the register declares (declared_side), the one
      exception §6 allows."""
    from ..kernel import yamlio

    texts: dict[str, str] = {}
    for name, method in methods.items():
        _guidance(texts, f"{name}/guidance", method.guidance)
        for stage in method.stages:
            _guidance(texts, f"{name}.{stage.name}/guidance", stage.guidance)
            for e in stage.establish:
                _guidance(texts, f"{name}.{stage.name}.{e.name}/guidance", e.guidance)
                for a in e.record or ():
                    _guidance(texts, f"{name}.{stage.name}.{e.name}.{a.name}/guidance", a.guidance)
    for system, path in {**pack.systems, **pack.packaged}.items():
        data, _ = yamlio.load(Path(path).read_text(encoding="utf-8"))
        _leaves(texts, system, data)
    planted, exempt = [], set()
    systems = {i.name: i.system for m in methods.values() for i in m.integrations}
    for trap in register.get("traps", []) or []:
        for loc in [*(trap.get("planted") or []), *(trap.get("sides") or [])]:
            if isinstance(loc, dict) and isinstance(loc.get("quote"), str):
                planted.append(loc["quote"])
            if (
                isinstance(loc, dict)
                and str(loc.get("declared_side", "")).lower() in ("true", "yes")
                and isinstance(loc.get("item"), list)
            ):
                prefix = ".".join(
                    [
                        cast(str, systems.get(loc.get("integration"), loc.get("integration"))),
                        *loc["item"],
                        *([loc["field"]] if loc.get("field") else []),
                    ]
                )
                exempt |= {key for key in texts if key == prefix or key.startswith(prefix + ".")}
    return texts, planted, exempt


def _guidance(texts: dict, key: str, text) -> None:
    if text is not None and getattr(text, "value", None):
        texts[key] = text.value


def _leaves(texts: dict, key: str, value) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _leaves(texts, f"{key}.{k}", v)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _leaves(texts, f"{key}.[{i}]", v)
    elif value is not None:
        texts[key] = str(value)
