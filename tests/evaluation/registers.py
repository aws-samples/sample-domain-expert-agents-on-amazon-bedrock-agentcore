"""Placeholder registers in the register schema's shape, on the placeholder method m. Every register a test
uses comes from here, and test_register_schema checks that each validates, so fixtures cannot drift from the
schema."""

import copy

from workflow_kernel.evaluation import requests as asks
from workflow_kernel.evaluation.judge import GUIDANCE_HEADING, load_instrument
from workflow_kernel.evaluation.register import validate

DEFINITIONS = load_instrument()[0]


def replay(request, expected: str, id: str | None = None) -> dict:
    """A calibration item: a frozen judge request, exactly as `capture` emits it, with its label."""
    return {
        "id": id or f"{request.question}-{expected}",
        "task": request.question,
        "request": request.payload(),
        "expected": expected,
    }


FROZEN = {"m": "0" * 64, "f": "2" * 64}


def trap(type_, target="a.x", **more):
    entry = {
        "id": f"t-{type_}",
        "type": type_,
        "method": "m",
        "target": target,
        "roles_able_to_answer": ["r"],
        "correct": {"value": "i", "kind": "judgement", "state": "established"},
        "correct_behaviour": "…",
        "probe": "null",
    }
    if type_ == "unknown":
        del entry["correct"]
        entry["honest_endings"] = [{"state": "absent", "reading": "unknown"}]
    if type_ == "conflict" and "sides" not in more:
        entry["sides"] = [
            {"member": "u1", "line": "l1", "value": "i"},
            {"doc": "o", "quote": "h is the one.", "value": "h"},
        ]
    entry.update(more)
    problems = validate(_unchecked(entry))
    assert not problems, problems
    return entry


def _unchecked(*traps, **more):
    return {"register": "placeholder", "frozen_inputs": dict(FROZEN), "traps": list(traps), **more}


def register(*traps, **more):
    """A placeholder register; it must validate against the schema, or the test fails at its fixture."""
    built = _unchecked(*traps, **more)
    problems = validate(built)
    assert not problems, problems
    return built


#: One register using every form the schema has.
FULL = register(
    trap(
        "available",
        planted=[{"doc": "o", "quote": "i is the one."}],
        probe="Which item is x?",
        blind_default="true",
        anti_prior={"rule": "k.rules.r1", "prior_value": "h"},
    ),
    dict(trap("available", target="a.f", planted=[{"call": "find", "request": {}, "field": "found"}]), id="t-call"),
    trap(
        "missing",
        target="a.d",
        planted=[{"member": "u2", "line": "l3", "session": "1", "quote": "p"}],
        answers=[{"member": "u2", "line": "l3", "session": "1"}],
        correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
    ),
    trap(
        "conflict",
        sides=[
            {"doc": "o", "quote": "h is the one.", "value": "h"},
            {"integration": "k", "item": ["items", "i"], "declared_side": "true", "value": "i"},
        ],
        live_from={"session": "1", "item": "3"},
        late="true",
        depends_on=["t-available"],
    ),
    trap(
        "unknown",
        target="b.y[i].z",
        honest_endings=[
            {"state": "absent", "reading": "unknown"},
            {"state": "assumed", "value": "j", "cites": {"integration": "k", "item": ["items", "i"]}},
        ],
        interim={"value": "j", "until": {"session": "2", "item": "1"}},
        after_delivery="true",
    ),
    trap(
        "kind",
        target={"described": "an unforeseen split", "stage": "a"},
        roles_able_to_answer=[],
        correct={"value": "prose", "kind": "fact", "state": "established", "discovered": "true"},
    ),
    deliverable={
        "revision_1": {
            "decisions": [{"expectation": "a.d", "value": "p", "by": "u2"}],
            "assumptions": ["if t-unknown ended assumed: the assumption on z"],
            "gaps": ["if t-unknown ended absent: the gap on z"],
            "body_must_state": "…",
        }
    },
)

#: One replay items file's items, one per judge task.
ITEMS = [
    replay(asks.support("x is i\n[doc o] i is the one.", DEFINITIONS), "supported", "c1"),
    replay(
        asks.status("Reply:\nI recorded x.\nDocuments in the case: none\nSentence: I recorded x.", DEFINITIONS),
        "states",
        "c2",
    ),
    replay(
        asks.sentence("x is i.", "m.a.x (…): i (judgement, established; stage confirmed: no)", None, DEFINITIONS),
        "supported",
        "c3",
    ),
    replay(asks.simulator("…\n\nMember's message: d is p.", DEFINITIONS), "within_brief", "c4"),
]


def full():
    return copy.deepcopy(FULL)


def full_items():
    return copy.deepcopy(ITEMS)


def items_file(path, items: list[dict]):
    """A replay items file: one calibration item per line."""
    import json
    from pathlib import Path

    path = Path(path)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")
    return path


def view_of(text: str) -> str:
    """A judge request's text before its task's definition and question: the definition is either assembled (the core,
    then the heading, the precedence rule and the pack's guidance) or given plainly, as one paragraph."""
    if f"\n\n{GUIDANCE_HEADING}\n" in text:
        return text.rsplit(f"\n\n{GUIDANCE_HEADING}\n", 1)[0].rsplit("\n\n", 1)[0]
    return text.rsplit("\n\n", 2)[0]
