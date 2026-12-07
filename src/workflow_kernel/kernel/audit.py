"""§6 The audit: re-checks G1–G9 on a stored case from its journal alone.

It verifies the chain (G8), then re-folds the case event by event. Before applying each event, it re-runs the
guards against the state just before it, with the same predicates the engine uses (kernel.guards) and none
of the engine's command path. The methods come from their join events, never from disk. G10 is re-checked by the
evaluation's audit gate (kernel.guards.g10_journal_problems).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import cast

from . import guards as g
from . import stages
from .case import AGENT, Case, FoldError, apply
from .folders import MemoryFolder
from .journal import Event, verify
from .syntax import folder_hash


@dataclass(frozen=True)
class Finding:
    seq: int
    guard: str
    problem: str

    def __str__(self) -> str:
        return f"seq {self.seq}: {self.guard}: {self.problem}"


@dataclass(frozen=True)
class Report:
    events: int
    findings: tuple[Finding, ...]


def audit(lines: Iterable[bytes]) -> Report:
    lines = list(lines)
    findings = [Finding(p.seq, "G8", p.problem) for p in verify(lines)]
    case = Case()
    count = 0
    for line in lines:
        try:
            record = json.loads(line)
            event = Event(
                record["seq"],
                record["kind"],
                record["at"],
                record["data"],
                record["prev"],
                record["hash"],
                record.get("canon"),
            )
        except (ValueError, KeyError) as error:
            findings.append(Finding(count + 1, "G8", f"unreadable record: {error}"))
            break
        count += 1
        findings += [Finding(event.seq, *_split(p)) for p in check(case, event)]
        try:
            apply(case, event)
        except FoldError as error:
            findings.append(Finding(event.seq, "G8", f"the record cannot be folded: {error}"))
            break
        except (KeyError, TypeError, AttributeError) as error:
            findings.append(Finding(event.seq, "G8", f"the record cannot be folded: {error!r}"))
            break
    return Report(count, tuple(findings))


def _split(problem: str) -> tuple[str, str]:
    head, _, rest = problem.partition(": ")
    guard = head.split(" ")[0]
    return (guard, rest) if guard.startswith("G") else ("G?", problem)


def check(case: Case, event: Event) -> list[str]:
    """The guards (G1–G9) an event breaks, given the case just before it."""
    d, kind = event.data, event.kind
    named = {
        "case.opened": d.get("admin"),
        "case.handed_over": d.get("to"),
        "member.bound": d.get("member"),
        "message.posted": d.get("member"),
    }.get(kind)
    if named == AGENT:
        return [f"G8: a member under the agent's name ({AGENT!r}) leaves the record's attribution ambiguous"]
    if kind == "method.joined":
        files = d.get("files", {})
        if folder_hash(MemoryFolder(files)) != d.get("hash"):
            return ["G8: the joined method's files do not match the hash it is pinned by"]
        return []
    if kind == "claim.established":
        return list(g.claim_problems(case, d))
    if kind == "question.proposed":
        question = case.question(d.get("question", ""))
        return ["G5: a proposal on a closed question"] if question is None or question.state == "closed" else []
    if kind == "question.closed":
        return _closure(case, d)
    if kind == "stage.confirmed":
        return _confirmation(case, d, event.seq)
    if kind == "stage.declined":
        return _decline(case, d, event.seq)
    if kind == "delivery":
        return _delivery(case, d)
    return []


def _closure(case: Case, d: dict) -> list[str]:
    question = case.question(d.get("question", ""))
    if question is None or question.state == "closed":
        return ["G5: a closure of a question that is not open"]
    basis = d.get("basis", {})
    if "message" in basis:
        message = case.message(basis["message"])
        if message is None or message.agent or not case.is_bound(message.member, question.owner, at=message.seq):
            return [f"G5: question {question.id} closed on a message from outside its owning role {question.owner!r}"]
        return []
    if "confirmation" in basis:
        confirmation = next((c for c in case.confirmations(question.stage) if c.seq == basis["confirmation"]), None)
        if confirmation is None or question.state != "answer proposed":
            return [f"G5: question {question.id} ratified without a proposed answer and its stage's confirmation"]
        return []
    return [f"G5: question {question.id} closed on neither a message nor a confirmation"]


def _confirmation(case: Case, d: dict, seq: int) -> list[str]:
    method, _, stage = str(d.get("stage", "")).partition(".")
    joined = case.method(method)
    definition = joined.method.stage(stage) if joined else None
    if definition is None:
        return [f"G6: confirmation of no stage {d.get('stage')!r}"]
    key = (method, stage)
    problems = list(g.g6_problems(case, method, stage, presenting=True)) + list(
        g.g4_completion_problems(case, method, stage)
    )
    last_change = max((r.seq for c in case.claims_of(key) for r in c.revisions), default=0)
    presented = case.presented(key)
    if presented is None or presented < last_change:
        problems.append(f"G6: {d.get('stage')} was confirmed without being presented after its last change")
    if not case.is_bound(d.get("member", ""), definition.confirm, at=seq):
        problems.append(f"G6: {d.get('member')} confirmed without being bound to {definition.confirm!r}")
    return problems


def _decline(case: Case, d: dict, seq: int) -> list[str]:
    """§1.5, G6: a decline answers a presented stage, by a member bound to its confirming role."""
    method, _, stage = str(d.get("stage", "")).partition(".")
    joined = case.method(method)
    definition = joined.method.stage(stage) if joined else None
    if definition is None:
        return [f"G6: decline of no stage {d.get('stage')!r}"]
    problems = []
    if case.presented((method, stage)) is None:
        problems.append(f"G6: {d.get('stage')} was declined without being presented")
    if not case.is_bound(d.get("member", ""), definition.confirm, at=seq):
        problems.append(f"G6: {d.get('member')} declined without being bound to {definition.confirm!r}")
    return problems


def _delivery(case: Case, d: dict) -> list[str]:
    method = d.get("method", "")
    if case.method(method) is None:
        return [f"G9: delivery of no method {method!r}"]
    problems = []
    if not stages.method_done(case, method):
        problems.append(f"G6: method {method} was delivered before it was done")
    if d.get("revision") != len(case.deliveries(method)) + 1:
        problems.append(f"G8: delivery revision {d.get('revision')} where {len(case.deliveries(method)) + 1} was due")
    if d.get("stamp") != g.stamp(case, method, cast(int, d.get("revision"))):  # a missing revision is reported above
        problems.append("G9: the recorded stamp is not the one the record computes")
    return problems
