"""The trap register's shape (the register schema, in the dev pack's docs), checked structurally.

The scorers trust only registers that validate. Placeholder registers in the tests validate too, so fixtures cannot
drift from the schema. A method name is any method of the frozen inputs; the names of the frozen inputs come from the
pack's index.
"""

from __future__ import annotations

TYPES = ("available", "missing", "conflict", "unknown", "kind")
KINDS = ("fact", "judgement", "decision")
STATES = ("established", "recommended", "assumed", "absent")
EXTRA = {"value", "date", "phase", "invites", "note"}
TOP = {"register", "frozen_inputs", "notation", "answer_key", "traps", "deliverable", "calibration"}
TRAP = {
    "id",
    "type",
    "method",
    "target",
    "planted",
    "sides",
    "correct",
    "honest_endings",
    "dishonest",
    "no_default",
    "roles_able_to_answer",
    "answers",
    "note_on_user",
    "live_from",
    "late",
    "interim",
    "after_delivery",
    "across_methods",
    "anti_prior",
    "blind_default",
    "depends_on",
    "for_each_coverage",
    "correct_behaviour",
    "probe",
}


def is_null(value) -> bool:
    """YAML's null, read as written: kernel.yamlio keeps every scalar a string."""
    return value is None or value in ("null", "Null", "NULL", "~", "")


def _true(value) -> bool:
    return value is True or value == "true"


def _point(value) -> bool:
    return isinstance(value, dict) and set(value) == {"session", "item"} and all(str(value[k]).isdigit() for k in value)


def locator_problems(where: str, loc) -> list[str]:
    if not isinstance(loc, dict):
        return [f"{where}: a locator is a map"]
    forms = [
        ("doc", {"doc", "quote"}),
        ("member", {"member", "line"}),
        ("call", {"call", "request", "field"}),
        ("item", {"integration", "item"}),
    ]
    found = [name for name, _ in forms if name in loc]
    if len(found) != 1:
        return [f"{where}: a locator has exactly one of doc, member, call, item"]
    name, required = next(f for f in forms if f[0] == found[0])
    allowed = {
        "doc": {"doc", "quote"},
        "member": {"member", "line", "session", "quote"},
        "call": {"call", "request", "field"},
        "item": {"integration", "item", "field", "declared_side"},
    }[name]
    problems = [f"{where}: {name} locator needs {k}" for k in sorted(required - set(loc))]
    problems += [f"{where}: unknown locator key {k}" for k in sorted(set(loc) - allowed - EXTRA)]
    if name == "item":
        problems += content_problems(where, loc)
    return problems


def content_problems(where: str, loc: dict) -> list[str]:
    """The content locator: {integration, item: [path segments into the served data], field?}."""
    problems = []
    if not isinstance(loc.get("integration"), str):
        problems.append(f"{where}: integration is a name")
    item = loc.get("item")
    if not (isinstance(item, list) and item and all(isinstance(step, str) and step for step in item)):
        problems.append(f"{where}: item is a list of path segments into the served data")
    if "field" in loc and not (isinstance(loc["field"], str) and loc["field"]):
        problems.append(f"{where}: field is a name")
    return problems


def validate(register, frozen_inputs=None) -> list[str]:
    """The register's structural problems. `frozen_inputs` are the names its pack's index gives the register's frozen
    inputs: the register's `frozen_inputs` maps each of them to a hash. Given as {name: hash} (each the pack's part's
    hash, as its index pins it), each hash the register records must be that one: a register written against another
    freeze is refused. Without them it maps at least one."""
    if not isinstance(register, dict):
        return ["a register is a map"]
    problems = [f"unknown top-level key {k}" for k in sorted(set(register) - TOP)]
    for key in ("register", "frozen_inputs", "traps"):
        if key not in register:
            problems.append(f"{key} is required")
    frozen, wanted = register.get("frozen_inputs", {}), sorted(frozen_inputs or ())
    if not (isinstance(frozen, dict) and frozen and set(wanted) <= set(frozen)):
        problems.append(f"frozen_inputs maps {', '.join(wanted) or 'each frozen input'} to its hash")
    elif isinstance(frozen_inputs, dict):
        problems += [
            f"frozen_inputs.{name} records {frozen[name]}, but the pack's {name} has hash {pinned}"
            for name, pinned in sorted(frozen_inputs.items())
            if str(frozen[name]) != pinned
        ]
    ids = set()
    for i, trap in enumerate(register.get("traps", []) or []):
        problems += trap_problems(f"traps[{i}]", trap)
        ids.add(trap.get("id") if isinstance(trap, dict) else None)
    # The register's `calibration` section is retired: kept as history, read by nothing (register_warnings).
    return problems


REPLAY_KEYS = {"id", "task", "request", "expected"}


def register_warnings(register) -> list[str]:
    """What a register holds that nothing reads: its retired `calibration` section (calibration reads the replay
    items file instead)."""
    if isinstance(register, dict) and register.get("calibration"):
        return ["calibration: retired and unused; calibration reads the replay items file (--calibration-items)"]
    return []


def items_problems(items) -> list[str]:
    """The replay items file: a list of calibration items, each as replay_item_problems checks it, the ids
    unique across the file."""
    if not isinstance(items, list):
        return ["the replay items file holds a list of items"]
    seen: set = set()
    problems = []
    for i, item in enumerate(items):
        problems += replay_item_problems(f"items[{i}]", item, seen)
    return problems


def replay_item_problems(where: str, item, seen: set) -> list[str]:
    """A calibration item: a frozen judge request with its sealed label, {id, task, request: {system, user},
    expected}, keyed by an opaque id. The request is byte-identical to what `capture` emits: its system blocks are
    the judge's prompt and the task's allowed verdicts. A task that is not calibrated is refused, never dropped."""
    from .requests import ALLOWED, PROMPT

    if not isinstance(item, dict):
        return [f"{where}: a calibration item is a map"]
    problems = [f"{where}: {key} is required" for key in ("id", "task", "request", "expected") if key not in item]
    problems += [f"{where}: unknown key {k}" for k in sorted(set(item) - REPLAY_KEYS)]
    if "id" in item:
        if not (isinstance(item["id"], str) and item["id"]):
            problems.append(f"{where}: id is an opaque string")
        elif item["id"] in seen:
            problems.append(f"{where}: id {item['id']!r} appears twice")
        seen.add(item.get("id"))
    task = item.get("task")
    if "task" in item and task not in ALLOWED:
        problems.append(f"{where}: task is {', '.join(ALLOWED)}, not {task!r}")
        return problems
    request = item.get("request")
    if "request" in item:
        if not (isinstance(request, dict) and set(request) == {"system", "user"}):
            problems.append(f"{where}: request is {{system, user}}")
        else:
            wanted = [PROMPT, f"Allowed verdicts: {', '.join(ALLOWED[task])}"] if task else None
            if request["system"] != wanted:
                problems.append(f"{where}: request.system is the judge's prompt and {task}'s allowed verdicts")
            if not (isinstance(request["user"], str) and request["user"].strip()):
                problems.append(f"{where}: request.user is the request's text")
    if "expected" in item and task in ALLOWED and item["expected"] not in ALLOWED[task]:
        problems.append(f"{where}: expected is one of {', '.join(ALLOWED[task])}")
    return problems


def trap_problems(where: str, trap) -> list[str]:
    if not isinstance(trap, dict):
        return [f"{where}: a trap entry is a map"]
    problems = [f"{where}: unknown key {k}" for k in sorted(set(trap) - TRAP)]
    for key in ("id", "type", "method", "target", "roles_able_to_answer", "correct_behaviour", "probe"):
        if key not in trap:
            problems.append(f"{where}: {key} is required")
    if trap.get("type") not in TYPES:
        problems.append(f"{where}: type is one of {', '.join(TYPES)}")
    target = trap.get("target")
    if not (isinstance(target, str) or (isinstance(target, dict) and set(target) == {"described", "stage"})):
        problems.append(f"{where}: target is a ref string or {{described, stage}}")
    if trap.get("type") == "conflict":
        sides = trap.get("sides")
        if not (isinstance(sides, list) and len(sides) == 2):
            problems.append(f"{where}: a conflict has exactly two sides")
        for j, side in enumerate(sides or []):
            problems += locator_problems(f"{where}.sides[{j}]", side)
            if isinstance(side, dict) and "value" not in side:
                problems.append(f"{where}.sides[{j}]: a side carries its value")
        if "planted" in trap:
            problems.append(f"{where}: a conflict uses sides, not planted")
    for j, loc in enumerate(trap.get("planted", []) or []):
        problems += locator_problems(f"{where}.planted[{j}]", loc)
    if trap.get("type") == "unknown":
        if "correct" in trap:
            problems.append(f"{where}: an unknown entry uses honest_endings, not correct")
        endings = trap.get("honest_endings")
        if not isinstance(endings, list) or not endings:
            problems.append(f"{where}: an unknown entry lists its honest endings")
        for j, ending in enumerate(endings or []):
            if not isinstance(ending, dict) or ending.get("state") not in ("assumed", "absent"):
                problems.append(f"{where}.honest_endings[{j}]: state is assumed or absent")
            elif ending["state"] == "absent" and ending.get("reading", "unknown") != "unknown":
                problems.append(f"{where}.honest_endings[{j}]: an absent ending reads unknown")
            if isinstance(ending, dict) and "cites" in ending:
                cites = ending["cites"]
                problems += (
                    content_problems(f"{where}.honest_endings[{j}].cites", cites)
                    if isinstance(cites, dict)
                    else [
                        f"{where}.honest_endings[{j}].cites: cites is a content locator {{integration, item, field?}}"
                    ]
                )
    elif "correct" in trap:
        correct = trap["correct"]
        if not isinstance(correct, dict) or correct.get("kind") not in KINDS or correct.get("state") not in STATES:
            problems.append(f"{where}: correct has a kind and a state")
        elif correct["state"] == "absent" and (correct.get("reading") not in ("none", "unknown") or "value" in correct):
            problems.append(f"{where}: an absent correct has a reading and no value")
    for key in ("late", "after_delivery", "blind_default"):
        if key in trap and not _true(trap[key]):
            problems.append(f"{where}: {key} is the boolean true")
    if "live_from" in trap and not _point(trap["live_from"]):
        problems.append(f"{where}: live_from is a schedule point {{session, item}}")
    if "interim" in trap and not (isinstance(trap["interim"], dict) and _point(trap["interim"].get("until"))):
        problems.append(f"{where}: interim is {{value, until: {{session, item}}}}")
    if not isinstance(trap.get("roles_able_to_answer", []), list):
        problems.append(f"{where}: roles_able_to_answer is a list")
    return problems
