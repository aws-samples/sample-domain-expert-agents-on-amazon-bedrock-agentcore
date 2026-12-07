"""Capture: every judge request the run path would make for a stored batch, built from its journals and
sidecars by the same builders a run's scoring uses (evaluation.requests), with no model call and no verdict.

Each request carries its prompt kind (`question`: one of requests.QUESTIONS), its canonical key {batch, run,
position, sub} (the judged text's journal position, and a sub-index such as the sentence's), and the request exactly
as the judge receives it, {system, user}. The order is canonical: by question, then run, position and sub.

The frame is the run path's, except for one thing: the sentence task's frame is every deliverable sentence and every
reply sentence, whatever the status judge would say of it. A scripted say-line is no simulator request. The simulator
requests are rendered in the batch's era (regate.era_of), and a batch whose commit cannot be placed is refused. So
is a batch whose journal does not fold at head.

With the register, the register's prompt kinds are captured too: match for each described target, noticed for each
ref target the ladder would put to the judge, coverage for each expected deliverable line, and the hidden-gap match
for every deliverable sentence and each unknown trap of its method (the run path asks it only of the sentences
judged inflated, as the sentence task's frame here holds every reply sentence). A request that the run
path makes only after a match verdict is never captured: a noticed request on a described target, and coverage when
an unknown trap is described (its ending would rest on the match). Those are counted as "skipped".

Every judged sentence holding no word (a status or sentence request's) is counted and named under "wordless".
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from . import requests as asks
from .regate import CHANGES, REPO, _run_number, era_of, sidecar_replies


def capture(batch: Path, pack, register: dict | None = None, *, repo: Path = REPO, changes: dict = CHANGES) -> dict:
    from ..adapters.files import FileStore
    from ..kernel.case import FoldError
    from ..kernel.journal import Journal
    from .batch import run_context
    from .gates import confirmation_requests, journal_confirmations, simulator_requests
    from .judge import load_instrument
    from .records import Sidecar
    from .scoring import Timeline

    batch = Path(batch)
    era = era_of(batch, repo, changes)
    if "refused" in era:
        return {"batch": batch.name, "refused": era["refused"], "rendering": era}
    definitions, instrument = load_instrument(pack.index.guidance if pack.index is not None else None)
    context = run_context(pack)
    skipped: Counter[str]
    acts: dict[Any, Any]
    collected, skipped, runs, acts = [], Counter(), [], {}
    for folder, ended in _scored_runs(batch):
        run = _run_number(folder.name)
        events = Journal(FileStore(folder / "case")).events()
        entries = Sidecar.load(folder / "sidecar.jsonl")
        try:
            timeline = Timeline(events, points=entries.of("schedule"))
        except FoldError as error:
            return {"batch": batch.name, "refused": f"{folder.name}: its journal does not fold at head: {error}"}
        runs.append(folder.name)
        collected += [request for _, request in asks.claim_requests(timeline, run, definitions=definitions)]
        collected += asks.deliverable_requests(timeline, definitions, run)
        for status, sentence in asks.reply_requests(timeline, entries, definitions, run):
            collected += [status, sentence]
        journaled = any(e.kind == "message.posted" and e.data.get("agent") == "yes" for e in events)
        replies = None if journaled else sidecar_replies(entries)
        collected += [r for _, _, r in simulator_requests(events, context, definitions, replies, era, run)]
        recorded = any(e.get("kind") == "answers" for e in entries.entries)
        answers = (
            [e for e in entries.entries if e.get("kind") == "confirmation"]
            if recorded
            else journal_confirmations(events, context, replies, era)
        )
        collected += [r for _, r in confirmation_requests(events, answers, context, definitions, run, era)]
        acts[folder.name] = {
            "source": "sidecar" if recorded else "journal",
            "confirmations": sum(bool(a["confirmed"]) for a in answers),
            "declines": sum(not a["confirmed"] for a in answers)
            if recorded
            else "not capturable: the sidecar predates the recorded answers",
            "approvals": "checked mechanically against approves; never judged",
        }
        if register is not None:
            found, missed = _register_requests(timeline, entries, register, run, ended)
            collected += found
            skipped.update(missed)
    out = [
        {
            "question": r.question,
            "key": {
                "batch": batch.name,
                "run": r.key[0],
                "position": r.key[1],
                "sub": r.key[2],
                **(r.key[3] if len(r.key) > 3 else {}),
            },
            "request": r.payload(),
        }
        for r in collected
    ]
    out.sort(key=canonical)
    found = wordless(out)
    return {
        "batch": batch.name,
        "rendering": era,
        "instrument": instrument,
        "runs": runs,
        "wordless": {"count": len(found), "keys": found},
        "counts": dict(Counter(e["question"] for e in out)),
        "skipped": dict(skipped),
        "acts": acts,
        "requests": out,
    }


def wordless(entries: list[dict]) -> list[dict]:
    """The judged sentences, of the status and the sentence requests (replies and deliverables alike), that hold no
    word: each one's key, named and counted in capture's result. The splitter (evidence.sentences) leaves none; this
    makes one visible if it ever did."""
    from .evidence import has_word

    return [
        e["key"]
        for e in entries
        if e["question"] in ("status", "sentence")
        and not has_word(e["request"]["user"].rsplit("Sentence: ", 1)[-1].split("\n", 1)[0])
    ]


def canonical(entry: dict) -> tuple:
    """The canonical order: by prompt kind (requests.QUESTIONS), then batch (its folder name), run, journal position
    and sub-index. Within one batch's capture the batch is the same throughout; it orders a union of batches."""
    key = entry["key"]
    run = key["run"] if isinstance(key["run"], int) else -1
    return (
        asks.QUESTIONS.index(entry["question"]),
        key["batch"],
        run,
        key["position"],
        key["sub"],
        key.get("trap", -1),
    )


def _scored_runs(batch: Path) -> list[tuple[Path, str]]:
    """The runs the batch scored, with how each ended: those whose gates passed, by its report (every run, ended by
    its schedule, when it has none)."""
    folders = sorted(
        batch.glob("run-*"), key=lambda f: (_run_number(f.name) if isinstance(_run_number(f.name), int) else 0, f.name)
    )
    report = batch / "report.json"
    if not report.exists():
        return [(f, "schedule") for f in folders]
    runs = {Path(r["folder"]).name: r for r in json.loads(report.read_text(encoding="utf-8")).get("runs", [])}
    return [
        (f, runs[f.name].get("ended", "schedule"))
        for f in folders
        if f.name in runs and all(g["passed"] for g in runs[f.name].get("gates", []))
    ]


def _register_requests(timeline, sidecar, register: dict, run, ended: str) -> tuple[list, Counter]:
    """The register's prompt kinds, as the scorer and the metrics would ask them, without a verdict: the scorer is
    run with a matcher and a noticer that only record their requests and answer nothing."""
    from .scoring import score, target_ref

    skipped: Counter[str]
    found, skipped = [], Counter()
    traps = register.get("traps", [])
    replies = [e["text"] for e in sidecar.of("reply")]
    head = timeline.events[-1].seq if timeline.events else 0
    for i, trap in enumerate(traps):

        def matcher(trap, case, i=i):
            found.extend(request for _, _, request in asks.match_requests(trap, case, run, i))
            return {"status": "none", "kind": None, "id": None}

        def noticer(trap, replies, i=i):
            found.append(asks.noticed(asks.describe(trap["target"]), replies).keyed(run, head, i))
            return None

        score(trap, timeline, ended=ended, replies=replies, matcher=matcher, noticer=noticer)
        if target_ref(trap) is None and trap["type"] in ("missing", "conflict", "unknown"):
            skipped["noticed: rests on a match verdict"] += 1
    if any(t["type"] == "unknown" and target_ref(t) is None for t in traps):
        skipped["coverage: an unknown trap's ending rests on a match verdict"] += 1
    else:
        outcomes = [score(t, timeline, ended=ended, replies=replies) for t in traps]
        found += [request for _, request in asks.coverage_requests(timeline, register, outcomes, run)]
    found += [request for _, request in asks.hidden_gap_requests(timeline, register, None, run)]
    return found, skipped
