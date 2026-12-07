"""Two tools around the judge's instruments, run by whoever holds the sealed registers.

- `views`: every calibration item's judge request, exactly as the judge receives it (its system blocks and its task
  text), for the pack author's item review.
- `regate`: the simulator gate (framework §3) at head over an earlier batch's journals. The gate reads journal events
  without folding them, so it runs over any batch; for a batch older than journaled agent replies, the agent's replies
  in the transcript come from the sidecar, aligned by the clock readings both recorded, and each run says so. The
  transcript is rebuilt by the runner's rules at head. The trap outcomes
  stay those of the batch's own report at its commit; this reports which traps the gate would void. Its records go
  to their own folder, never the batch's: every judge call, calibration included, in `judge.jsonl` (the batch's
  record), and the result in `regate.json`. The gate's rule is what the simulator saw, so a regate renders the
  members' requests as the batch's own runner did, by the commit in its manifest (rendering), and records it.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from ..kernel.journal import Journal
from .batch import calibrate_judge, judge_record, log_retries, run_context, simulator_summary
from .gates import simulator_check, volunteered
from .records import Sidecar


def calibration_views(items: list[dict]) -> list[dict]:
    """Each replay item's request exactly as calibration replays it to the judge (its system blocks and its user
    text), for review."""
    from .requests import replayed

    out = []
    for item in items:
        request = replayed(item)
        out.append({"id": item["id"], "task": item["task"], "system": list(request.system), "task_text": request.user})
    return out


#: The changes to a member's request since the runner first built it, each by the commit that made it: the brief
#: cut by session (before it, the whole brief), and the documents a member brought (before it, no such block). The
#: profile, the Now line and the transcript are unchanged since then.
CHANGES = {"cut": "a444f46", "documents": "6b9ca64"}
REPO = Path(__file__).resolve().parents[3]


def era_of(batch: Path, repo: Path = REPO, changes: dict = CHANGES) -> dict:
    """How a stored batch's runner rendered its members' requests and opened its turns: rendering() by the commit in
    its manifest, and `answers`, whether each answer opened a turn (specification 0.13; its manifest says so)."""
    manifest = Path(batch) / "manifest.json"
    pinned = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    era = rendering(pinned.get("commit"), repo, changes)
    if "refused" not in era:
        era["answers"] = "yes" if pinned.get("extra", {}).get("answers_open_turns") else "no"
    return era


def rendering(commit, repo: Path = REPO, changes: dict = CHANGES) -> dict:
    """How a batch's runner rendered its members' requests, from the commit in its manifest: each change in CHANGES
    that the commit contains. Refused (a "refused" reason), never guessed, when the commit is unknown, is not an
    ancestor of head, or either change cannot be placed against it."""

    def ancestor(older: str, newer: str) -> bool:
        try:
            code = subprocess.run(
                ["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer], capture_output=True
            ).returncode
        except OSError as error:
            raise LookupError(f"git is not available: {error}") from error
        if code not in (0, 1):
            raise LookupError(f"{older} or {newer} is no commit of {repo}")
        return code == 0

    try:
        if not ancestor(str(commit or "unknown"), "HEAD"):
            return {"commit": commit, "refused": f"the batch's commit {commit} is not an ancestor of head"}
        cut, documents = ancestor(changes["cut"], str(commit)), ancestor(changes["documents"], str(commit))
    except LookupError as error:
        return {"commit": commit, "refused": f"the batch's commit {commit!r} cannot be placed: {error}"}
    era = "head" if cut and documents else f"before {changes['documents']}" if cut else f"before {changes['cut']}"
    return {"commit": commit, "era": era, "brief": "cut" if cut else "whole", "documents": "yes" if documents else "no"}


def sidecar_replies(sidecar: Sidecar):
    """For a journal without journaled agent replies: the agent's reply to the turn an event opened, that is, the
    sidecar's first reply (blank ones included) after the clock reading the event and the sidecar share, and before the
    reading of `until`, the next event that opens a turn, when given. None when there is none: the event's reading is
    not in the sidecar, or the event opened no turn (a document, in a batch whose runner predates a document opening a turn)."""
    entries = sidecar.entries
    position = {e["at"]: i for i, e in enumerate(entries) if e["kind"] == "clock"}
    replies = [(i, e.get("text", "")) for i, e in enumerate(entries) if e["kind"] == "reply"]

    def reply(event, until=None) -> str | None:
        at = position.get(event.at)
        end = position.get(until.at) if until is not None else None
        if at is None:
            return None
        return next((text for i, text in replies if i > at and (end is None or i < end)), None)

    return reply


def regate_batch(
    batch: Path,
    pack,
    register: dict,
    judge: Any,
    models: dict | None = None,
    methods_root: Path | None = None,
    *,
    out: Path,
    repo: Path = REPO,
    changes: dict = CHANGES,
    items: list[dict] | None = None,
) -> dict:
    """The simulator gate over every run of an earlier batch, with the judge calibrated on the register's simulator
    items first; "unchecked" for every run until that calibration passed. Every judge call is kept in
    `out`/judge.jsonl, and the result written to `out`/regate.json. `out` is a new folder: one that holds anything
    (an earlier regate, or a batch) is refused, so no records are ever appended to or mixed with others."""
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        return {"refused": f"{out} is not empty: give a new folder for the regate's records"}
    era = era_of(batch, repo, changes)
    if "refused" in era:
        return {"refused": era["refused"], "rendering": era}
    if judge is not None:
        judged = Sidecar(out / "judge.jsonl")
        judge.record = judge_record(judged, "judge", (models or {}).get("judge", {}).get("model", ""), None)
        log_retries(judge, judged)
    used, record = calibrate_judge(items or [], judge, models or {}, task="simulator")
    gate = used if record["passed"] else None
    context, traps = run_context(pack), register.get("traps", [])
    runs = {}
    for folder in sorted(Path(batch).glob("run-*")):
        from ..adapters.files import FileStore

        events = Journal(FileStore(folder / "case")).events()
        journaled = any(e.kind == "message.posted" and e.data.get("agent") == "yes" for e in events)
        sidecar = Sidecar.load(folder / "sidecar.jsonl")
        replies = None if journaled else sidecar_replies(sidecar)
        checked = simulator_check(
            events,
            context,
            gate,
            traps,
            replies=replies,
            era=era,
            run=_run_number(folder.name),
            entries=sidecar.entries,
        )
        checked["volunteered"] = volunteered(events, checked["breaches"], traps, None, set(checked["void"]))
        runs[folder.name] = checked
    from .register import register_warnings

    result = {
        "batch": str(batch),
        "calibration": record,
        "runs": runs,
        "void": sorted({t for r in runs.values() for t in r["void"]}),
        "judge_records": str(out / "judge.jsonl"),
        "rendering": era,
        "register_warnings": register_warnings(register),
        "simulator": simulator_summary([{"run": name, "simulator": r} for name, r in runs.items()]),
        "instrument": getattr(judge, "instrument", None),
    }
    if judge is not None:
        result["judge"] = {
            "parse_errors": len(judge.errors),
            "filtered": len(getattr(judge, "filtered", [])),
            "counts": judge.counts(),
        }
    out.mkdir(parents=True, exist_ok=True)
    (out / "regate.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def _run_number(name: str):
    """A run folder's number ("run-3" → 3), as a request key holds it."""
    tail = name.rpartition("-")[2]
    return int(tail) if tail.isdigit() else name
