"""Shared fixtures for clause tests, in the specification's placeholder register."""

from __future__ import annotations

import copy

import yaml

#: The specification's §2 example (one integration kind, k a read-only system over packaged material). Its x and
#: z carry no item_of here, so that a test needs no pointer to establish them; item_of tests add it (item_of_example).
EXAMPLE = {
    "method": "m",
    "purpose": "…",
    "roles": {"r": "…"},
    "integrations": {
        "k": {"system": "k", "read": ["get", "outline"]},
        "s": {"system": "s", "read": ["find"], "act": ["change"], "approve": "r"},
    },
    "stages": {
        "a": {
            "goal": "…",
            "integrations": ["k"],
            "establish": {
                "x": {"judgement": "…", "type": "list"},
                "d": {"decision": "…", "by": "r", "options": ["p", "q"]},
            },
        },
        "b": {
            "goal": "…",
            "after": ["a"],
            "confirm": "r",
            "integrations": ["k", "s"],
            "establish": {
                "y": {
                    "judgement": "…",
                    "for_each": "a.x",
                    "record": {"z": {"judgement": "…"}},
                }
            },
        },
    },
    "deliver": {"summary": "…"},
}

#: The packaged material k serves.
MATERIAL = {"items": {"i": {"children": {"j": {}}}}}


def example() -> dict:
    return copy.deepcopy(EXAMPLE)


def item_of_example() -> dict:
    """The example with its §2 item_of constraints: x and z are members of what k holds."""
    doc = example()
    doc["stages"]["a"]["establish"]["x"]["item_of"] = "k"
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["item_of"] = "k"
    return doc


def dump(doc) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def rp(result) -> set[tuple[int, str]]:
    """The (rule, path) pairs of a validation result's violations."""
    return {(v.rule, v.path) for v in result.violations}


def rules(result) -> set[int]:
    return {v.rule for v in result.violations}


# --------------------------------------------------------------------------- journals and cases


class MemoryStore:
    """An in-memory store port: journal lines only."""

    def __init__(self, lines: list[bytes] | None = None):
        self._lines = list(lines or [])

    def append(self, line: bytes) -> None:
        self._lines.append(line)

    def lines(self):
        return iter(list(self._lines))


def method_files(doc=None, material=None) -> dict[str, str]:
    """A method folder as files, for a method join that embeds them, with k's packaged material beside method.yaml."""
    return {
        "method.yaml": dump(doc if doc is not None else EXAMPLE),
        "material/k.yaml": dump(material if material is not None else MATERIAL),
    }


def packaged(material=None):
    """The generic packaged-material target over k's material."""
    from workflow_kernel.adapters.packaged import PackagedMaterial

    return PackagedMaterial.from_data(material if material is not None else MATERIAL)


class Recorder:
    """Appends events to a fresh journal with a ticking clock, and folds it."""

    def __init__(self, store=None):
        from workflow_kernel.kernel.journal import Journal

        self.store = store if store is not None else MemoryStore()
        self.journal = Journal(self.store)
        self.tick = 0

    def add(self, kind: str, **data):
        self.tick += 1
        at = f"2026-11-24T10:{self.tick // 60:02d}:{self.tick % 60:02d}Z"
        return self.journal.append(kind, at, data)

    def case(self):
        from workflow_kernel.kernel.case import fold

        return fold(self.journal.events())


def opened_case(doc=None, material=None) -> Recorder:
    """A case opened by u1, method m joined, u1 bound to user and u2 to r."""
    from workflow_kernel.kernel.syntax import MemoryFolder, folder_hash

    files = method_files(doc, material)
    r = Recorder()
    r.add("case.opened", admin="u1")
    r.add("method.joined", method="m", hash=folder_hash(MemoryFolder(files)), files=files, by="u1")
    r.add("member.bound", member="u1", role="user", by="u1")
    r.add("member.bound", member="u2", role="r", by="u1")
    return r


def planned(stage: str, expectation: str, record: str | None = None, attribute: str | None = None) -> dict:
    subject = {"method": "m", "stage": stage, "expectation": expectation}
    if record is not None:
        subject.update(record=record, attribute=attribute)
    return subject


# --------------------------------------------------------------------------- stages


def stage_a_done(r: Recorder) -> Recorder:
    """Establish stage a's expectations (x from a message, decision d from u2 of role r) and confirm a (by u1, user)."""
    r.add("message.posted", message="q1", member="u1", text="…")
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        evidence=[{"message": "q1"}],
        by="agent",
    )
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q2"}],
        by="agent",
        decided_by="u2",
    )
    r.add("stage.presented", stage="m.a", by="agent")
    r.add("stage.confirmed", stage="m.a", member="u1", claims={"m.a.x": 1, "m.a.d": 1})
    return r


# --------------------------------------------------------------------------- the engine


class TickingClock:
    def __init__(self):
        self.tick = 0

    def now(self) -> str:
        self.tick += 1
        return f"2026-11-24T10:{self.tick // 60:02d}:{self.tick % 60:02d}Z"


#: The contracts the fixture target publishes: each operation's description and input and output schemas.
CONTRACTS = {
    "find": {
        "description": "Finds items matching a query.",
        "input": {"type": "object", "properties": {"q": {"type": "string"}}, "additionalProperties": False},
        "output": {"type": "object", "properties": {"found": {"type": "array", "items": {"type": "string"}}}},
    },
    "change": {
        "description": "Changes an item.",
        "input": {"type": "object", "properties": {"to": {"type": "string"}}, "additionalProperties": False},
        "output": {"type": "object"},
    },
}


def op(name: str, method: str = "m", integration: str = "s") -> str:
    """The native tool of a declared operation (one tool per operation)."""
    return f"{method}__{integration}__{name}"


class FixtureTarget:
    """A deterministic in-process target for the system `s` of the example: read `find`, act `change`."""

    name = "fixture"
    version = "1"

    def __init__(self, responses=None, contracts=CONTRACTS):
        self.calls = []
        self.responses = responses or {"find": {"found": ["i"]}}
        self._contracts = contracts

    def operations(self):
        return frozenset({"find", "change"})

    def contracts(self):
        return copy.deepcopy(self._contracts)  # as published, never reshaped

    def call(self, operation, request):
        self.calls.append((operation, request))
        return self.responses.get(operation, {})


def get(engine, *path) -> str:
    """Call k's get for a part of the packaged material, in the active stage, and return the recorded result's id."""
    outcome = engine.act(op("get", integration="k"), {"path": list(path)})
    assert outcome.ok, outcome.reasons
    return outcome.value["result"]


def pointer(result, *path) -> dict:
    return {"pointer": {"result": result, "path": list(path)}}


def engine_with_case(doc=None, material=None, target=None):
    """An engine over a fresh case: u1 opened it and is bound to user, u2 is bound to r, method m joined."""
    from workflow_kernel.kernel.engine import Engine
    from workflow_kernel.kernel.syntax import MemoryFolder

    engine = Engine(MemoryStore(), TickingClock(), targets={"s": target or FixtureTarget(), "k": packaged(material)})
    assert engine.open_case("u1").ok
    assert engine.join("u1", MemoryFolder(method_files(doc, material))).ok
    assert engine.bind("u1", "u1", "user").ok
    assert engine.bind("u1", "u2", "r").ok
    return engine
