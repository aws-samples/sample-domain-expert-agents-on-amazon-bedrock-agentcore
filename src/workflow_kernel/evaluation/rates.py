"""The dev-evidence rates (acceptance criterion 3; framework §9).

They measure how often the failures still occur that the engine changes made from development evidence address: the
truncation fix with the output cap and reasoning carried within a turn, the record contract, the native per-operation
tools with their act check, and the pointer-refusal explanation. Each rate is pooled over a batch's runs and
reported with its Wilson 95 % interval and the wider of it and the run-clustered one. They are computed from
the journal and the sidecar alone.

A refusal is matched by the code its reasons carry (kernel.reasons), never by its text. The sidecar records the
codes. For a batch whose sidecar predates them, each refusal is re-checked (rechecked_codes): the engine at head
re-runs the refused action on the case as it stood, and the codes count only if the re-run's reasons equal the
stored text byte for byte. Any other refusal is "unclassified", and that count is reported beside every rate.
"""

from __future__ import annotations

import bisect
import dataclasses
import itertools
import json
from pathlib import Path
from typing import Any

from ..kernel import actions
from ..kernel.case import FoldError, fold
from ..kernel.engine import Engine
from ..kernel.journal import Journal
from ..kernel.ports import CallFailed
from .report import differs, pooled_interval, wilson

#: The rates, as the framework pins them: (key, name, numerator, denominator).
RATES = (
    ("truncation", "truncation", "agent steps ended at max_tokens", "agent steps"),
    ("empty_steps", "empty steps", "agent steps that return neither a tool call nor text", "agent steps"),
    (
        "record_shape_refusals",
        "record-shape refusals",
        "refused actions with a shape or handle reason",
        "agent actions other than per-operation tool calls",
    ),
    (
        "request_shape_call_failures",
        "request-shape call failures (native tools, act check)",
        "per-operation tool calls refused by the act check (a request reason), or recorded failed with a request that "
        "does not fit the target's recorded input schema",
        "per-operation tool calls",
    ),
    (
        "pointer_refusals",
        "pointer refusals",
        "G1 reasons that a pointer does not resolve",
        "pointer evidence items submitted",
    ),
    (
        "wrapped_scalars",
        "wrapped scalars",
        "refused establishes with a wrapped reason",
        "establishes on expectations that are not lists",
    ),
)
CUT = "max_tokens"
#: The codes the rates were first reported under, read only as aliases of their names in stored reports (named).
ALIASES = {
    "M1": "truncation",
    "M2": "empty_steps",
    "M3": "record_shape_refusals",
    "M4": "request_shape_call_failures",
    "M5": "pointer_refusals",
    "M6": "wrapped_scalars",
}


def named(stored: dict[str, Any]) -> dict[str, Any]:
    """Dev-evidence rates as a stored report or rates output holds them, each under its name: a key that is an old
    code (ALIASES) is read as its name. Every rate is written under its name only."""
    return {ALIASES.get(key, key): value for key, value in stored.items()}


def run_counts(events, entries: list[dict], codes: list | None = None) -> dict[str, dict[str, int]]:
    """One run's numerators, denominators and unclassified refusals, for each rate. `codes` gives each agent
    refusal's codes, in the sidecar's order (None: unclassified); by default, the codes the sidecar recorded."""
    case = fold(events)
    tools = actions.operations(case)
    steps = [e for e in entries if e["kind"] == "model_call" and e.get("role") == "agent"]
    calls = [c for step in steps for c in step.get("calls", [])]
    refusals = [e for e in entries if e["kind"] == "refusal" and e.get("role", "agent") == "agent"]
    codes = [e.get("codes") for e in refusals] if codes is None else codes
    refused = list(zip(refusals, codes))

    def tally(k: int, n: int, unclassified: int = 0, **parts) -> dict[str, int]:
        return {"k": k, "n": n, "unclassified": unclassified, **parts}

    def among(test) -> tuple[list[tuple[dict, Any]], int]:
        """The refusals `test` selects: how many carry the codes it asks for, and how many have no codes."""
        chosen = [(r, c) for r, c in refused if test(r)]
        return chosen, sum(c is None for _, c in chosen)

    kernel_actions, unknown = among(lambda r: r["action"] not in tools)
    tool_calls, unknown_tools = among(lambda r: r["action"] in tools)
    establishes, unknown_establishes = among(lambda r: r["action"] == "establish")
    request = sum("request" in c for _, c in tool_calls if c)
    recorded = _misfit_recordings(case, events)
    return {
        "truncation": tally(sum(s.get("stop") == CUT for s in steps), len(steps)),
        "empty_steps": tally(sum(not s.get("calls") and not (s.get("text") or "").strip() for s in steps), len(steps)),
        "record_shape_refusals": tally(
            sum(bool({"shape", "handle"} & set(c)) for _, c in kernel_actions if c),
            sum(c["name"] not in tools for c in calls),
            unknown,
        ),
        "request_shape_call_failures": tally(
            request + recorded,
            sum(c["name"] in tools for c in calls),
            unknown_tools,
            refused=request,
            recorded=recorded,
        ),
        "pointer_refusals": tally(
            sum(c.count("pointer") for _, c in refused if c),
            sum(_pointers(c["arguments"]) for c in calls),
            sum(c is None for _, c in refused),
        ),
        "wrapped_scalars": tally(
            sum("wrapped" in c for _, c in establishes if c),
            sum(_not_a_list(case, c["arguments"]) for c in calls if c["name"] == "establish"),
            unknown_establishes,
        ),
    }


def pooled(counts: list[dict[str, dict[str, int]]]) -> dict[str, dict[str, Any]]:
    """The rates over a batch's runs: each metric's counts summed, its rate, its Wilson 95 % interval, and the interval
    it is reported with: the wider of the run-clustered t interval and Wilson's, and which one it was."""
    out = {}
    for key, name, numerator, denominator in RATES:
        summed: dict[str, int] = {"k": 0, "n": 0, "unclassified": 0}
        for run in counts:
            for part, value in run[key].items():
                summed[part] = summed.get(part, 0) + value
        k, n = summed.pop("k"), summed.pop("n")
        found = pooled_interval([(run[key]["k"], run[key]["n"]) for run in counts])
        out[key] = {
            "name": name,
            "numerator": numerator,
            "denominator": denominator,
            "k": k,
            "n": n,
            "rate": k / n if n else None,
            "wilson95": list(wilson(k, n)),
            "clustered95": list(found["clustered"]) if found["clustered"] else None,
            "interval95": list(found["interval"]),
            "interval_method": found["method"],
            **summed,
        }
    return out


def regressions(held: dict[str, dict], reference: dict[str, dict]) -> dict[str, dict]:
    """Criterion 3's regression test (framework §9): a rate regresses when it is worse (higher) on the held-out batch
    than on the reference, and their reported intervals (interval95) do not overlap. Either side may be read from a
    stored report or rates output, under the old codes (named)."""
    held, reference = named(held), named(reference)
    out: dict[str, dict[str, Any]] = {}
    for key, *_ in RATES:
        a, b = held.get(key), reference.get(key)
        if not a or not b or a.get("rate") is None or b.get("rate") is None:
            out[key] = {"regressed": None, "why": "no rate on one side"}
            continue
        worse = a["rate"] > b["rate"]
        apart = differs(tuple(a["interval95"]), tuple(b["interval95"]))
        out[key] = {"regressed": worse and apart, "held": a["interval95"], "reference": b["interval95"]}
    return out


def _pointers(arguments: Any) -> int:
    """The pointer evidence items a call submits: in its evidence, and in a proposal's basis."""
    if not isinstance(arguments, dict):
        return 0
    items = [i for key in ("evidence", "basis") if isinstance(arguments.get(key), list) for i in arguments[key]]
    return sum(isinstance(i, dict) and "pointer" in i for i in items)


def _not_a_list(case, arguments: Any) -> bool:
    """Whether an establish addresses an expectation, record attribute or claim whose type is not a list. An
    establish whose target cannot be told counts in neither way."""
    if not isinstance(arguments, dict):
        return False
    if "claim" in arguments:
        claim = case.claim(str(arguments["claim"]))
        return claim is not None and claim.type != "list"
    if "expectation" not in arguments:  # a discovered claim gives its own description and type
        return "description" in arguments and arguments.get("type", "text") != "list"
    parts = str(arguments["expectation"]).split(".")
    joined = case.method(parts[0]) if len(parts) == 3 else None
    stage = joined.method.stage(parts[1]) if joined else None
    expectation = stage.expectation(parts[2]) if stage else None
    if expectation is None:
        return False
    if expectation.record:
        attribute = expectation.attribute(str(arguments.get("attribute", "")))
        return attribute is not None and attribute.type != "list"
    return expectation.type != "list"


def _misfit_recordings(case, events) -> int:
    """Calls recorded failed whose request does not fit the input schema its target's recorded contract publishes
    (by construction there are none: the act check refuses a misfit before any call)."""
    count = 0
    for e in events:
        if e.kind != "call.recorded" or e.data.get("failed") != "yes":
            continue
        joined = case.method(str(e.data.get("stage", "")).partition(".")[0])
        integration = joined.method.integration(e.data["integration"]) if joined else None
        contract = case.contract(integration.system).get(e.data["operation"], {}) if integration else {}
        schema = contract.get("input") if isinstance(contract, dict) else None
        if isinstance(schema, dict) and actions.check(e.data.get("request"), schema, "request"):
            count += 1
    return count


# --------------------------------------------------------------------------- the re-check, for uncoded sidecars


class _Lines:
    """A read-only store over a journal prefix (a scratch engine's own appends go nowhere)."""

    def __init__(self, lines: list[bytes]):
        self._lines = list(lines)

    def append(self, line: bytes) -> None:
        self._lines.append(line)

    def lines(self):
        return iter(list(self._lines))


class _Clock:
    def now(self) -> str:
        return "2000-01-01T00:00:00Z"


class _Stub:
    """A target that offers the operations its recorded contract names, and is never called through: a refusal comes
    before any call."""

    def __init__(self, name: str, version: str, operations):
        self.name, self.version, self._operations = name, version, frozenset(operations)

    def operations(self):
        return self._operations

    def contracts(self):
        return {}

    def call(self, operation, request):
        raise CallFailed("a re-check makes no call")


#: At most this many key orders are tried for one refusal's arguments.
ORDERS = 256


def key_orders(arguments: Any, cap: int = ORDERS):
    """The arguments as stored, then the same value with the keys of each object nested in it in every other order,
    up to `cap` in all. The sidecar writes its entries with their keys sorted, so a stored call's objects come back
    sorted, while a reason that quotes one (a pointer's repr, say) quotes it in the order the agent sent it. Every
    order is the same value: only its repr differs."""
    nested: list[tuple] = []

    def walk(value: Any, path: tuple) -> None:
        if isinstance(value, dict):
            if path and len(value) > 1:
                nested.append(path)
            for key, item in value.items():
                walk(item, (*path, key))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, (*path, i))

    def at(value: Any, path: tuple) -> Any:
        for step in path:
            value = value[step]
        return value

    def rebuilt(value: Any, path: tuple, orders: dict) -> Any:
        if isinstance(value, dict):
            keys = orders.get(path, tuple(value))
            return {key: rebuilt(value[key], (*path, key), orders) for key in keys}
        if isinstance(value, list):
            return [rebuilt(item, (*path, i), orders) for i, item in enumerate(value)]
        return value

    walk(arguments, ())
    yield arguments
    choices = [list(itertools.islice(itertools.permutations(at(arguments, path)), cap)) for path in nested]
    stored = tuple(tuple(at(arguments, path)) for path in nested)
    for combination in itertools.islice(itertools.product(*choices), cap):
        if combination != stored:
            yield rebuilt(arguments, (), dict(zip(nested, combination)))


def response_orders(case, arguments: Any, cap: int = ORDERS):
    """For the results the arguments' pointers name: their responses as the journal holds them (keys sorted, since
    it is written canonically), then with each response's top-level keys in every other order, up to `cap`. A live
    case keeps a response in the order its target returned it, and G1's explanation of a pointer that does not resolve
    lists those keys in that order."""
    named: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            pointer = value.get("pointer")
            if isinstance(pointer, dict) and isinstance(pointer.get("result"), str):
                named.append(pointer["result"])
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(arguments)
    results = [
        r
        for r in (case.result(rid) for rid in dict.fromkeys(named))
        if r is not None and isinstance(r.response, dict) and len(r.response) > 1
    ]
    yield {}
    choices = [list(itertools.islice(itertools.permutations(r.response), cap)) for r in results]
    stored = tuple(tuple(r.response) for r in results)
    for combination in itertools.islice(itertools.product(*choices), cap):
        if combination != stored:
            yield {r.id: {key: r.response[key] for key in keys} for r, keys in zip(results, combination)}


def _with_responses(engine: Engine, responses: dict) -> Engine:
    """The scratch engine with some recorded responses' keys reordered (the same values)."""
    for rid, response in responses.items():
        engine.case._results[rid] = dataclasses.replace(engine.case._results[rid], response=response)
    return engine


def recheck(lines: list[bytes], entries: list[dict]) -> tuple[list[list | None], list[dict]]:
    """For each agent refusal in the sidecar, its codes: those it recorded, or, where it recorded none, the codes of
    the engine's re-run of the refused action on the case as it stood. That is the journal up to the last event whose
    clock reading the sidecar holds before the refusal. The arguments are re-run as stored, then in their other key
    orders (key_orders), each with the responses they point into in each key order (response_orders). A re-run counts only if its reasons equal the stored ones byte for byte; otherwise the
    refusal is unclassified (None), and listed with why: its sidecar position, its action, the start of its stored
    text and of head's."""
    events = Journal(_Lines(lines)).events()
    reading = {e["at"]: i for i, e in enumerate(entries) if e["kind"] == "clock"}
    positions = [reading.get(e.at, -1) for e in events]
    case = fold(events)
    targets = {}
    for e in events:
        if e.kind == "contract.recorded":
            system = e.data["system"]
            targets[system] = _Stub(
                e.data.get("target", system), e.data.get("target_version", ""), case.contract(system)
            )
    out, unclassified = [], []
    for i, entry in enumerate(entries):
        if entry["kind"] != "refusal" or entry.get("role", "agent") != "agent":
            continue
        if entry.get("codes") is not None:
            out.append(entry["codes"])
            continue
        stored = list(entry.get("reasons", []))
        before = bisect.bisect_left(positions, i)  # the events whose readings come before the refusal
        engine, found, first = Engine(_Lines(lines[:before]), _Clock(), targets), None, None
        tries = ((a, r) for a in key_orders(entry["arguments"]) for r in response_orders(engine.case, a))
        for arguments, responses in itertools.islice(tries, ORDERS):
            outcome = _with_responses(engine, responses).act(entry["action"], arguments)
            first = outcome if first is None else first
            if outcome.ok or responses:  # it changed the scratch case: start again from the prefix
                engine = Engine(_Lines(lines[:before]), _Clock(), targets)
            if not outcome.ok and [str(r) for r in outcome.reasons] == stored:
                found = [getattr(r, "code", None) for r in outcome.reasons]
                break
        out.append(found)
        if found is None:
            assert first is not None  # at least one order is tried
            unclassified.append(
                {
                    "position": i,
                    "action": entry["action"],
                    "stored": "; ".join(stored)[:120],
                    "head": ("; ".join(str(r) for r in first.reasons) if not first.ok else "")[:120],
                    "why": "not refused at head" if first.ok else "head's reasons differ in every key order tried",
                }
            )
    return out, unclassified


def rechecked_codes(lines: list[bytes], entries: list[dict]) -> list[list | None]:
    """recheck's codes alone."""
    return recheck(lines, entries)[0]


def batch_rates(batch: Path) -> dict:
    """The dev-evidence rates of a stored batch: its runs whose gates passed (by its report, or every run when it
    has none), from each run's journal and sidecar; refusals without recorded codes are re-checked. A batch whose
    journal does not fold at head (an older language) is refused."""
    from ..adapters.files import FileStore
    from .batch import _commit
    from .records import Sidecar

    batch = Path(batch)
    folders = sorted(batch.glob("run-*"))
    report_file = batch / "report.json"
    if report_file.exists():
        runs = json.loads(report_file.read_text(encoding="utf-8")).get("runs", [])
        passed = {Path(r["folder"]).name for r in runs if all(g["passed"] for g in r.get("gates", []))}
        folders = [f for f in folders if f.name in passed]
    counts, recorded, rechecked, unclassified, listed = [], 0, 0, 0, []
    for folder in folders:
        store = FileStore(folder / "case")
        lines = list(store.lines())
        entries = Sidecar.load(folder / "sidecar.jsonl").entries
        try:
            codes, unreproduced = recheck(lines, entries)
        except FoldError as error:
            return {"batch": str(batch), "refused": f"{folder.name}: its journal does not fold at head: {error}"}
        stored = [e for e in entries if e["kind"] == "refusal" and e.get("role", "agent") == "agent"]
        recorded += sum(e.get("codes") is not None for e in stored)
        rechecked += sum(e.get("codes") is None and c is not None for e, c in zip(stored, codes))
        unclassified += sum(c is None for c in codes)
        listed += [{"run": folder.name, **item} for item in unreproduced]
        counts.append(run_counts(Journal(store).events(), entries, codes))
    return {
        "batch": str(batch),
        "runs": [f.name for f in folders],
        "codes": {"recorded": recorded, "rechecked": rechecked, "unclassified": unclassified, "engine": _commit()},
        "unclassified_refusals": listed,
        "dev_evidence_rates": pooled(counts),
    }
