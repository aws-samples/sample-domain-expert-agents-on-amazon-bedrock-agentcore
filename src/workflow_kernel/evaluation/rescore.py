"""`workflow-kernel-eval score --batch DIR --out NEW`: a stored batch re-scored at head, nothing re-run (framework §5).

The scoring half of run_batch (batch.finish) runs over DIR's runs by the same path the live batch takes. DIR's
manifest gives the pins and the flags: a re-score is refused on any pin head does not share (the judge model and its
reasoning parameters, the judge prompt, the judge definitions, the class gates, the register, the pack's material,
methods and contracts), and it takes DIR's calibration, its calibration of record with the record items, its
report-dont-block, caveats and judge workers, never its own. It writes report.json and its own judge.jsonl into NEW,
a new folder outside DIR, and nothing into DIR. The report says it is a RE-SCORE, with its provenance: head's commit,
DIR's manifest SHA-256, and DIR's earlier scoring attempt, listed as discarded.

Each run's record is the run.json the batch wrote beside its journal. A run without one (its batch predates them) is
rebuilt from its journal and sidecar (rebuild), every field marked reconstructed, and its ending derived from what
those files show (derive_ending), with the evidence: the last schedule item reached against the schedule's last, each
cap's reached value against its pin, and the infrastructure failure events counted. An ending the files do not show is
"unknown", and its open unknown traps read "open at unknown": nobody supplies an ending the files do not show.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..adapters.files import FileStore
from ..kernel import yamlio
from ..kernel.journal import Journal
from ..packs import pack as packs
from .batch import (
    UNKNOWN,
    _burden,
    _commit,
    _cost,
    _meter,
    _sha,
    coverage,
    delivered,
    finish,
    gates_path,
    in_table_order,
    judge_pins,
    judge_record,
    judges_for,
    load_class_gates,
    load_items,
    log_retries,
    pack_problems,
    run_context,
)
from .gates import audit_gate, infrastructure_gate
from .records import Sidecar
from .runner import RunResult
from .scoring import Timeline
from .simulators import silent

#: The adapter's events after which its call raised a provider error (adapters.bedrock): a run's ends it.
RAISED = ("failure", "timeout")
#: DIR's pinned hashes that are not the pack's (each checked on its own, or, for the items, not used).
OWN = ("register", "judge_definitions", "class_gates", "calibration_items")

#: How each field of a run's record is rebuilt when its batch wrote no run.json.
REBUILT = {
    "ended": "derived from the run's journal and sidecar, with the evidence (derive_ending)",
    "cap": "the cap the evidence shows reached, if any",
    "record": "ended and cap, as the runner words them",
    "turns": "the sidecar's agent replies, one per completed turn",
    "steps": "the sum of those replies' steps",
    "truncated": "the sidecar's agent truncation records within completed turns",
    "problems": "those truncations, and the last session's pending item when its last cue round was silent: no "
    "other problem the runner noted is in a stored file",
    "gates": "infrastructure: the agent's and simulators' failure and timeout events; audit: the journal, as at run "
    "time",
    "coverage": "the journal and sidecar, as at run time",
    "cost": "the sidecar's agent calls, as at run time",
    "overhead": "the sidecar's simulator calls, as at run time",
    "burden": "the journal, as at run time",
    "delivered": "the journal, as at run time",
    "voided_attempts": "the run's void-<run>-<attempt> folders",
    "dropped": "the infrastructure gate as rebuilt",
}


def rescore(
    directory: Path,
    out: Path,
    *,
    pack_root: Path,
    methods_root: Path | None,
    judge: Any,
    models: dict,
    fixture_spec: Path | None = None,
    register: Path | None = None,
    record_items: Path | None = None,
    index: packs.PackIndex | None = None,
) -> dict:
    """DIR's runs scored at head into NEW (`out`), by batch.finish. Refused, with nothing written, unless NEW is a new
    folder outside DIR, DIR holds a manifest and every run it counts, and head shares every pin DIR's manifest
    holds; `record_items` is given exactly when DIR joined its calibration of record's verdicts to record items, and
    must be those. `models` holds head's judge parameters."""
    directory, out = Path(directory), Path(out)
    refused = out_problem(directory, out)
    if refused:
        return {"refused": refused}
    if not (directory / "manifest.json").is_file():
        return {"refused": f"{directory} holds no manifest.json: not a batch"}
    raw = (directory / "manifest.json").read_bytes()
    theirs = json.loads(raw)
    pack, problems = packs.load(pack_root, methods_root, fixture_spec, index=index)
    if pack is None:
        return {"invalid": problems}
    problems = [p for p in pack_problems(pack, judge) if not p.startswith("pack: the set binds")]
    if problems:
        return {"invalid": problems}
    extra = theirs.get("extra", {})
    problems = pin_problems(theirs, pack, judge, models, register)
    unpinned = unpinned_pins(theirs, pack)
    calibration = in_table_order(extra.get("calibration"), load_class_gates(gates_path(judge))[0])
    provenance = extra.get("calibration_of_record")
    if register is not None and not calibration:
        problems.append("the batch's manifest holds no calibration: it ended before its calibration was recorded")
    own = theirs.get("hashes", {}).get("calibration_items") if provenance is None else None
    record_dir, record_labels, record_problems = _record_items(provenance, record_items, own, directory)
    problems += record_problems
    runs, run_problems = runs_of(directory, extra.get("n", 0), pack, theirs.get("caps", {}))
    problems += run_problems
    if problems:
        return {"refused": "; ".join(problems), "problems": problems}
    entries = yamlio.load(Path(register).read_text(encoding="utf-8"))[0] if register is not None else None
    discarded = earlier_attempt(directory)
    out.mkdir(parents=True)
    (out / "judge.jsonl").touch()
    judged = Sidecar(out / "judge.jsonl")
    pinned = theirs.get("models", {})
    if judge is not None:
        judge.record = judge_record(judged, "judge", pinned.get("judge", {}).get("model", ""), theirs.get("prices"))
        judge.workers = extra.get("judge_workers", 1)
        log_retries(judge, judged)
    dont_block = bool(extra.get("report_dont_block"))
    judges = judges_for(calibration, judge, every=dont_block) if calibration else None
    about = {
        "head": _commit(),
        "batch": str(directory),
        "batch_commit": theirs.get("commit"),
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "discarded": discarded,
        "unpinned": unpinned,
        "reconstructed": [
            {"run": r["run"], "ended": r["ended"], "cap": r["cap"], "evidence": r["reconstructed"]["evidence"]}
            for r in runs
            if "reconstructed" in r
        ],
    }
    return finish(
        out,
        runs,
        entries=entries,
        pack=pack,
        pack_check=extra.get("pack_gate"),
        calibration=calibration,
        judges=judges,
        judge=judge,
        judged=judged,
        models=pinned,
        report_dont_block=dont_block,
        caveats=extra.get("caveats"),
        calibration_of_record=record_dir,
        record_labels=record_labels,
        manifest=directory / "manifest.json",
        # whether the batch's runner opened a turn on each answer (specification 0.13), as its manifest records
        era={"answers": "yes" if extra.get("answers_open_turns") else "no"},
        extra={"report": "RE-SCORE", "rescore": about},
    )


def out_problem(directory: Path, out: Path) -> str | None:
    """NEW is a new folder, never DIR and never inside it."""
    here, there = directory.resolve(), out.resolve()
    if there == here:
        return f"{out} is the batch's own folder: give a new folder for the re-score"
    if here in there.parents:
        return f"{out} is inside the batch's folder: give a new folder outside it"
    if out.exists():
        return f"{out} exists: give a new folder for the re-score"
    return None


#: The pins the pack contract added (the set's pack.yaml and schedule.yaml, each fixture's specification and code). A
#: batch from before them lacks them: each is reported "unpinned", never refused, so such a batch is no less pinned
#: than it was. One that both sides hold must match.
ADDED = ("set", "schedule")
ADDED_PREFIXES = ("fixture:", "fixture-code:")


def added_pin(key: str) -> bool:
    return key in ADDED or key.startswith(ADDED_PREFIXES)


def unpinned_pins(theirs: dict, pack) -> list[str]:
    """The pack contract's pins head holds and DIR's manifest lacks, each reported, never refused."""
    hashes = theirs.get("hashes", {})
    return sorted(k for k in pack.hashes if added_pin(k) and k not in hashes)


def pin_problems(theirs: dict, pack, judge: Any, models: dict, register: Path | None) -> list[str]:
    """Each pin of DIR's manifest head does not share: the judge's (batch.judge_pins), the register's, and each of the
    pack's hashes (material, methods, contracts, and the contract's set, schedule and fixture pins), either way round;
    a pack-contract pin DIR's manifest lacks is unpinned (unpinned_pins), not a mismatch."""
    hashes = theirs.get("hashes", {})
    keys = sorted(set(pack.hashes) | {k for k in hashes if k not in OWN})
    keys = [k for k in keys if not (added_pin(k) and k not in hashes)]
    pins = {
        **judge_pins(theirs, judge, models),
        "register SHA-256": (hashes.get("register"), _sha(register) if register is not None else None),
        **{f"pack hash {key}": (hashes.get(key), pack.hashes.get(key)) for key in keys},
    }
    return [
        f"{name}: the batch pins {pinned!r}, head has {ours!r}"
        for name, (pinned, ours) in pins.items()
        if pinned != ours
    ]


def _record_items(
    provenance: dict | None, record_items: Path | None, own: str | None = None, directory: Path | None = None
) -> tuple[Path | None, list | None, list[str]]:
    """The calibration of record's folder and record items, as DIR took them: given exactly when DIR did, with the
    SHA-256 it pins, and the record's manifest still the one DIR pins (its judge.jsonl gives the error directions).
    For a DIR that calibrated in-batch (`own`, the SHA-256 of its calibration items), --record-items may be those
    items: DIR itself is then the folder whose judge.jsonl gives the error directions, as the batch gave them."""
    pinned = (provenance or {}).get("record_items")
    if pinned is None and own is not None and record_items is not None:
        labels, sha, problems = load_items(record_items)
        problems = [f"record items: {p}" for p in problems]
        if sha != own:
            problems.append(f"record items: their SHA-256 is {sha}, the batch's calibration items are {own}")
        return directory, labels, problems
    if pinned is None:
        return (
            None,
            None,
            (
                []
                if record_items is None
                else ["--record-items: the batch joined no record items to a calibration of record"]
            ),
        )
    if record_items is None:
        return (
            None,
            None,
            [f"the batch joined record items (SHA-256 {pinned}) to its calibration of record: give --record-items"],
        )
    labels, sha, problems = load_items(record_items)
    problems = [f"record items: {p}" for p in problems]
    if sha != pinned:
        problems.append(f"record items: their SHA-256 is {sha}, the batch pins {pinned}")
    assert provenance is not None  # it pins record items
    record_dir = Path(provenance["dir"])
    manifest = record_dir / "manifest.json"
    if not manifest.is_file():
        problems.append(f"calibration of record: {manifest} is gone")
    elif _sha(manifest) != provenance.get("manifest_sha256"):
        problems.append(f"calibration of record: {manifest} is not the manifest the batch pins")
    return record_dir, labels, problems


def runs_of(directory: Path, n: int, pack, caps: dict) -> tuple[list[dict], list[str]]:
    """DIR's runs 1..n, each its run.json, or rebuilt from its files where the batch wrote none; a missing run is a
    problem (the batch ended before it)."""
    runs, problems = [], []
    for i in range(1, n + 1):
        folder = directory / f"run-{i}"
        if not (folder / "sidecar.jsonl").is_file():
            problems.append(f"run-{i}: no sidecar.jsonl in {folder}, and the batch's manifest counts {n} runs")
            continue
        stored = folder / "run.json"
        if stored.is_file():
            run = json.loads(stored.read_text(encoding="utf-8"))
        else:
            attempts = sorted(
                (p for p in directory.glob(f"void-{i}-*") if p.is_dir()), key=lambda p: int(p.name.rpartition("-")[2])
            )
            run = rebuild(folder, i, pack, caps, [str(p) for p in attempts])
        run["folder"] = str(folder)  # where its files are now
        runs.append(run)
    return runs, problems


def rebuild(folder: Path, number: int, pack, caps: dict, voided: list[str]) -> dict:
    """A run's record from its journal and sidecar, every field marked reconstructed (REBUILT), its ending derived
    from what the files show, with the evidence."""
    sidecar = Sidecar.load(folder / "sidecar.jsonl")
    store = FileStore(folder / "case")
    events = Journal(store).events()
    failures = [e for e in sidecar.of("infrastructure") if e.get("event") in RAISED]
    evidence = ending_evidence(sidecar, events, pack, caps)
    evidence["infrastructure_failures"] = {
        role: sum(e.get("role") == role for e in failures) for role in ("agent", "simulator")
    }
    ended, cap = derive_ending(evidence)
    replies = sidecar.of("reply", "agent")
    truncations = truncation_problems(sidecar, pack)
    final = evidence["last_round"]
    unfired = (
        [
            f"session {final['session']}: item {final['pending']['text']} never fired: nobody spoke to start the "
            "turn it waits for"
        ]
        if ended == "schedule" and final and final["silent"] and final["pending"]
        else []
    )
    gates = [infrastructure_gate([e["message"] for e in failures]), audit_gate(store)]
    return {
        "run": number,
        "ended": ended,
        "cap": cap,
        "record": RunResult(ended, cap=cap).record,
        "coverage": coverage(sidecar, events),
        "turns": len(replies),
        "steps": sum(r["steps"] for r in replies),
        "truncated": len(truncations),
        "problems": truncations + unfired,
        "gates": [asdict(g) for g in gates],
        "folder": str(folder),
        "cost": _cost(sidecar, "agent"),
        "overhead": _cost(sidecar, "simulator"),
        "burden": _burden(store),
        "delivered": delivered(events),
        "voided_attempts": voided,
        "dropped": not gates[0].passed,
        "reconstructed": {"why": "its batch wrote no run.json", "fields": REBUILT, "evidence": evidence},
    }


def ending_evidence(sidecar: Sidecar, events, pack, caps: dict) -> dict:
    """What a run's files show of how it ended: the last schedule item it reached against the schedule's last, its
    last cue round (final_round), and each cap's reached value against its pin. Wall-clock time is in no stored file: the models' recorded latency is
    a lower bound on it. An idle turn (no journal growth) is in none either: a turn whose reply was blank is the
    only kind that can be idle, so the longest run of those is an upper bound on the idle streak."""
    points = sidecar.of("schedule")
    final = pack.sessions[-1] if pack.sessions else None
    replies = sidecar.of("reply", "agent")
    tokens, spent = _meter(sidecar)()
    context = run_context(pack)
    spoken = Counter(
        context["session_of"].get(e.at[:10], ("?",))[0]
        for e in events
        if e.kind == "message.posted"
        and e.data.get("agent") != "yes"
        and (e.data["member"], e.data["text"]) not in context["scripted"]
    )
    streak = longest = 0
    for reply in replies:
        streak = streak + 1 if not reply["text"].strip() else 0
        longest = max(longest, streak)
    return {
        "schedule": {
            "reached": {"session": points[-1]["session"], "item": points[-1]["item"]} if points else None,
            "last": {"session": final.number, "item": len(final.items)} if final else None,
        },
        "last_round": final_round(sidecar, events, pack),
        "caps": {
            "turns": {"reached": len(replies), "pin": caps.get("turns")},
            "steps": {"reached": sum(r["steps"] for r in replies), "pin": caps.get("steps")},
            "tokens": {"reached": tokens, "pin": caps.get("tokens")},
            "cost": {"reached": str(spent), "pin": caps.get("cost")},
            "seconds": {
                "reached": None,
                "pin": caps.get("seconds"),
                "at_least": sum(c.get("latency_ms") or 0 for c in sidecar.of("model_call")) / 1000,
                "note": "wall-clock time is in no stored file: at least the models' recorded latency",
            },
            "rounds_per_session": {"reached": max(spoken.values(), default=0), "pin": caps.get("rounds_per_session")},
            "no_progress": {
                "reached": None,
                "pin": caps.get("no_progress"),
                "at_most": longest,
                "note": "idle turns are in no stored file: at most the longest run of blank replies",
            },
        },
    }


def derive_ending(evidence: dict) -> tuple[str, str | None]:
    """A rebuilt run's ending and cap, from its evidence alone, in the runner's own order: a provider error if a
    model failed; a cap reached (turns, steps, tokens, cost, time by its lower bound, then rounds); the schedule's end
    if the last session's last cue round was silent, after which the runner ends the session and, the last one, the
    run; "unknown" if the idle streak's upper bound reaches its pin (no progress cannot be told apart from an end
    after the last item); the schedule's end if the run reached the schedule's last item; and otherwise "unknown"."""
    if any(evidence["infrastructure_failures"].values()):
        return "provider error", None
    caps = evidence["caps"]
    for name, cap in (
        ("turns", "turns"),
        ("steps", "steps"),
        ("tokens", "tokens"),
        ("cost", "cost"),
        ("seconds", "time"),
        ("rounds_per_session", "rounds"),
    ):
        found = caps[name]
        reached = found["at_least"] if name == "seconds" else found["reached"]
        if found["pin"] is not None and Decimal(str(reached)) >= Decimal(str(found["pin"])):
            return "cap", cap
    if (evidence["last_round"] or {}).get("silent"):  # nobody spoke: the runner's own end of the schedule
        return "schedule", None
    idle = caps["no_progress"]
    if idle["pin"] is not None and idle["at_most"] >= idle["pin"]:
        return UNKNOWN, None
    schedule = evidence["schedule"]
    if schedule["reached"] is not None and schedule["reached"] == schedule["last"]:
        return "schedule", None
    return UNKNOWN, None


def final_round(sidecar: Sidecar, events, pack) -> dict | None:
    """The run's last cue round, as its sidecar shows it, when the run's last schedule point is in the schedule's
    last session (no later session can hold the round): the simulators' answers after the run's last agent turn and
    last schedule point (a call followed by a confirmation or an approval record answered that, not a cue to speak),
    beside the speakers that session cues (those holding a role in the case at the end). It is silent when every one
    of them was cued and none spoke (simulators.silent): the runner then ends the session, and, if an item is still
    pending (`pending`, the next after the last point), notes that it never fired."""
    entries = sidecar.entries
    points = [i for i, e in enumerate(entries) if e["kind"] == "schedule"]
    final = pack.sessions[-1] if pack.sessions else None
    if not points or final is None or entries[points[-1]]["session"] != final.number:
        return None
    turns = [i for i, e in enumerate(entries) if e["kind"] == "reply" and e.get("role") == "agent"]
    start = max(points[-1], turns[-1] if turns else -1)
    answers = [
        e["text"]
        for i, e in enumerate(entries)
        if i > start
        and e["kind"] == "model_call"
        and e.get("role") == "simulator"
        and not (i + 1 < len(entries) and entries[i + 1]["kind"] in ("confirmation", "approval"))
    ]
    case = Timeline(events).case
    cued = [member for member in final.speakers if case.roles_of(member)]
    fired = entries[points[-1]]["item"]
    return {
        "session": final.number,
        "cued": cued,
        "answers": [a[:200] for a in answers],
        "silent": bool(cued) and len(answers) == len(cued) and all(silent(a) for a in answers),
        "pending": {"item": fired + 1, "text": str(final.items[fired])} if fired < len(final.items) else None,
    }


def truncation_problems(sidecar: Sidecar, pack) -> list[str]:
    """The runner's truncation problems, rebuilt: one per agent truncation record within a completed turn, worded as
    the runner words it, the session read from the clock readings' date."""
    session_of = {s.date: s.number for s in reversed(pack.sessions)}
    lines, pending, turns, date = [], 0, 0, None
    for entry in sidecar.entries:
        if entry["kind"] == "clock":
            date = entry["at"][:10]
        elif entry["kind"] == "truncated" and entry.get("role") == "agent":
            pending += 1
        elif entry["kind"] == "reply" and entry.get("role") == "agent":
            turns += 1
            lines += [f"session {session_of.get(date, '?')}, turn {turns}: step truncated at max_tokens"] * pending
            pending = 0
    return lines


def earlier_attempt(directory: Path) -> dict:
    """DIR's earlier scoring attempt, discarded: its judge.jsonl's lines after the last calibration judgement (a
    calibration's are keyed by one item id; a calibration of record makes none), their judgements counted and their
    failure and timeout events listed, and DIR's report.json's SHA-256 if it wrote one. None of it is read into the
    re-score."""
    path, entries, unreadable = directory / "judge.jsonl", [], 0
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    entries.append(json.loads(line))
                except ValueError:  # a line cut short when the batch ended
                    unreadable += 1
    calibrated = [i for i, e in enumerate(entries) if e.get("kind") == "judgement" and len(e.get("key") or []) == 1]
    attempt = entries[calibrated[-1] + 1 :] if calibrated else entries
    report = directory / "report.json"
    return {
        "judge_records": str(path),
        "judgements": sum(e.get("kind") == "judgement" for e in attempt),
        "failures": [
            {k: e.get(k) for k in ("code", "message", "attempt")}
            for e in attempt
            if e.get("kind") == "infrastructure" and e.get("event") in RAISED
        ],
        "unreadable_lines": unreadable,
        "report_sha256": _sha(report) if report.is_file() else None,
    }


__all__ = ["derive_ending", "rebuild", "rescore"]
