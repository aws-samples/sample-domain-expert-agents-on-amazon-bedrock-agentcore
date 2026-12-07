"""§1.1–§1.3: a case's state, as a pure fold of its journal.

The fold applies events. It does not judge them: the engine checks each command against the guards before
appending, and the audit re-checks the guards over a stored journal. `transition_problems` holds
only the shape rules of the claim and question state machines (§1.2, §1.3), which the engine composes with the
guards.

Event kinds folded so far, with their data:

- `case.opened` {admin}, and `case.handed_over` {to, by}
- `method.joined` {method, hash, files, by}: the method's files are embedded, so the case reads from its journal
  alone. They are validated (§3) when folded.
- `member.bound` and `member.unbound` {member, role, by}
- `message.posted` {message, member, text, authenticated?: "no"}, or an agent's reply {message, agent: "yes", text}
- `contract.recorded` {system, target, version, contracts}: a bound target's published contracts (G8)
- `document.added` {document, text, by}: each addition is the next version.
- `call.recorded` {result, stage, integration, operation, request, response, target, target_version}
- `claim.established` {claim, subject, state, value, reading?, evidence, reasons?, change_reason?, by, decided_by?}
  and `claim.retracted` {claim, reason, by}
- `question.raised` {question, stage, owner, about, text, by}, `question.proposed` {question, answer, basis, by},
  and `question.closed` {question, basis, by}
- `focus.changed` {stage: "<method>.<stage>" or null, by}
- `stage.presented` {stage, by}, `stage.confirmed` {stage, member, claims: {claim id: revision}}, and
  `stage.declined` {stage, member, reason?}: a decline confirms nothing and withdraws the presentation
- `delivery` {method, revision, parts, stamp, by}: the agent writes the parts, the engine computes the stamp (G9)
- `call.held` {call, stage, integration, operation, request, by}, `call.approved` {call, member} and `call.refused`
  {call, member, reason?}: a refused call never runs and is no longer held; the recorded
  result of an approved act names the held call: `call.recorded` {…, held}. A failed call is recorded with
  {failed: "yes", error} in place of its response, and no pointer resolves into it (§1.1).

A planned claim's subject is {method, stage, expectation[, record, attribute]}. A discovered claim's subject is
{stage: "<method>.<stage>", description, kind, type}. Evidence is a list of references, each one of {message},
{quote: {document, version, passage}}, {pointer: {result, path}} or {claim: {id, revision}}.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, cast

from . import passages
from .folders import MemoryFolder
from .journal import Event
from .reasons import coded
from .statics import validate
from .syntax import KINDS, TYPES, Method

CLAIM_STATES = ("established", "recommended", "assumed", "absent")
CITABLE = ("established", "assumed", "absent")
READINGS = ("none", "unknown")
EVIDENCE_KINDS = ("message", "quote", "pointer", "claim")


#: The agent's name in the record: it authors the agent's acts and replies, so no member holds it (G8).
AGENT = "agent"


class FoldError(Exception):
    """The journal holds an event the fold cannot apply."""


# --------------------------------------------------------------------------- entities


@dataclass(frozen=True)
class Joined:
    name: str
    hash: str
    method: Method
    seq: int


@dataclass(frozen=True)
class Message:
    id: str
    member: str
    text: str
    seq: int
    authenticated: bool
    agent: bool = False
    at: str = ""


@dataclass(frozen=True)
class Version:
    version: int
    text: str
    sha256: str
    by: str
    seq: int


@dataclass
class Document:
    name: str
    versions: list[Version] = field(default_factory=list)

    @property
    def latest(self) -> Version:
        return self.versions[-1]

    def occurs(self, passage: str, version: int | None = None) -> bool:
        """Whether the passage occurs in the given version (the latest by default)."""
        chosen = self.version(version)
        return chosen is not None and passages.occurs(chosen.text, passage)

    def version(self, version: int | None = None) -> Version | None:
        """The given version, or the latest."""
        return self.latest if version is None else next((v for v in self.versions if v.version == version), None)


@dataclass(frozen=True)
class Result:
    id: str
    stage: str
    integration: str
    operation: str
    request: Any
    response: Any
    target: str
    target_version: str
    seq: int
    held: str | None = None
    failed: bool = False  # §1.1: a failed call is recorded as failed
    error: str | None = None

    def resolve(self, path: list[str]) -> Any:
        """The value at `path` in the recorded response: map keys, and `[n]` for list positions. Nothing resolves into
        a failed call (§1.1)."""
        if self.failed:
            return None
        current = self.response
        for step in path:
            if isinstance(current, list) and step.startswith("[") and step.endswith("]") and step[1:-1].isdigit():
                position = int(step[1:-1])
                if position >= len(current):
                    return None
                current = current[position]
            elif isinstance(current, dict) and step in current:
                current = current[step]
            else:
                return None
        return current


@dataclass(frozen=True)
class Revision:
    revision: int
    seq: int
    state: str
    value: Any
    reading: str | None
    evidence: tuple[dict, ...]
    reasons: str | None
    change_reason: str | None
    reason: str | None
    by: str
    decided_by: str | None


@dataclass
class Claim:
    id: str
    planned: bool
    kind: str
    type: str
    stage: tuple[str, str]
    description: str | None
    record: str | None
    attribute: str | None
    by: str | None = None
    revisions: list[Revision] = field(default_factory=list)

    @property
    def current(self) -> Revision:
        return self.revisions[-1]

    def at_revision(self, revision: int) -> Revision | None:
        return self.revisions[revision - 1] if 1 <= revision <= len(self.revisions) else None


@dataclass
class Question:
    id: str
    stage: tuple[str, str]
    owner: str
    about: tuple[dict, ...]
    text: str
    seq: int
    state: str = "open"
    proposals: list[dict] = field(default_factory=list)
    closure: dict | None = None


@dataclass
class Held:
    id: str
    stage: str
    integration: str
    operation: str
    request: Any
    seq: int
    approved_by: str | None = None
    approved_seq: int | None = None
    result: str | None = None
    refused_by: str | None = None
    refused_seq: int | None = None
    reason: str | None = None  # a refusal's, when given


@dataclass(frozen=True)
class Delivery:
    method: str
    revision: int
    parts: dict
    stamp: dict
    seq: int


@dataclass(frozen=True)
class Confirmation:
    seq: int
    member: str
    claims: dict


@dataclass(frozen=True)
class Decline:
    seq: int
    member: str
    reason: str | None


def claim_id(subject: dict) -> str:
    """The id of a planned claim: <method>.<stage>.<expectation>, and [<record>].<attribute> for an attribute."""
    base = f"{subject['method']}.{subject['stage']}.{subject['expectation']}"
    return f"{base}[{subject['record']}].{subject['attribute']}" if "record" in subject else base


# --------------------------------------------------------------------------- the case


class Case:
    def __init__(self) -> None:
        self.seq = 0
        self._admins: list[tuple[int, str]] = []
        self._methods: dict[str, Joined] = {}
        self._bindings: dict[tuple[str, str], list[list[int | None]]] = {}
        self._messages: dict[str, Message] = {}
        self._documents: dict[str, Document] = {}
        self._results: dict[str, Result] = {}
        self._claims: dict[str, Claim] = {}
        self._questions: dict[str, Question] = {}
        self._focus: tuple[str, str] | None = None
        self._presented: dict[tuple[str, str], int] = {}
        self._confirmations: dict[tuple[str, str], list[Confirmation]] = {}
        self._declines: dict[tuple[str, str], list[Decline]] = {}
        self._held: dict[str, Held] = {}
        self._deliveries: dict[str, list[Delivery]] = {}
        self._contracts: dict[str, list[tuple[int, str, str, str]]] = {}  # (seq, target, version, JSON text)
        self.at = ""
        self._stale: set[str] | None = None

    # members and admin

    def admin(self, at: int | None = None) -> str | None:
        at = self.seq if at is None else at
        current = None
        for seq, member in self._admins:
            if seq <= at:
                current = member
        return current

    def is_bound(self, member: str, role: str, at: int | None = None) -> bool:
        at = self.seq if at is None else at
        return any(
            cast(int, start) <= at and (end is None or at < end)
            for start, end in self._bindings.get((member, role), [])
        )

    def members_of(self, role: str, at: int | None = None) -> tuple[str, ...]:
        return tuple(sorted(m for (m, r) in self._bindings if r == role and self.is_bound(m, r, at)))

    def roles_of(self, member: str, at: int | None = None) -> tuple[str, ...]:
        return tuple(sorted(r for (m, r) in self._bindings if m == member and self.is_bound(m, r, at)))

    # entities

    def method(self, name: str) -> Joined | None:
        return self._methods.get(name)

    @property
    def methods(self) -> tuple[Joined, ...]:
        return tuple(self._methods.values())

    def message(self, id: str) -> Message | None:
        return self._messages.get(id)

    def document(self, name: str) -> Document | None:
        return self._documents.get(name)

    def result(self, id: str) -> Result | None:
        return self._results.get(id)

    def claim(self, id: str) -> Claim | None:
        return self._claims.get(id)

    @property
    def claims(self) -> tuple[Claim, ...]:
        return tuple(self._claims.values())

    def question(self, id: str) -> Question | None:
        return self._questions.get(id)

    # §1.4: focus, presentation, confirmation

    @property
    def focus(self) -> tuple[str, str] | None:
        return self._focus

    def presented(self, stage: tuple[str, str]) -> int | None:
        """The position of the stage's latest presentation to its confirmer, if any."""
        return self._presented.get(stage)

    def confirmations(self, stage: tuple[str, str]) -> tuple[Confirmation, ...]:
        return tuple(self._confirmations.get(stage, ()))

    def declines(self, stage: tuple[str, str]) -> tuple[Decline, ...]:
        """The stage's declines, each of which withdrew a presentation (§1.5)."""
        return tuple(self._declines.get(stage, ()))

    def claims_of(self, stage: tuple[str, str]) -> tuple[Claim, ...]:
        return tuple(c for c in self._claims.values() if c.stage == stage)

    def questions_of(self, stage: tuple[str, str]) -> tuple[Question, ...]:
        return tuple(q for q in self._questions.values() if q.stage == stage)

    def deliveries(self, method: str) -> tuple[Delivery, ...]:
        return tuple(self._deliveries.get(method, ()))

    def delivery_outdated(self, method: str) -> bool:
        """G8: whether the method changed after its latest delivery, so that the next one opens a new revision."""
        delivered = self._deliveries.get(method)
        if not delivered:
            return False
        after = delivered[-1].seq
        changed = any(r.seq > after for c in self._claims.values() if c.stage[0] == method for r in c.revisions)
        closed = any(q.closure and q.closure["seq"] > after for q in self._questions.values() if q.stage[0] == method)
        return changed or closed

    def contract(self, system: str, at: int | None = None) -> dict:
        """The contracts recorded for a system's target, as in force at a journal position (G8)."""
        at = self.seq if at is None else at
        found = [c for seq, _, _, c in self._contracts.get(system, []) if seq <= at]
        return json.loads(found[-1]) if found else {}

    @property
    def messages(self) -> tuple[Message, ...]:
        return tuple(self._messages.values())

    @property
    def results(self) -> tuple[Result, ...]:
        return tuple(self._results.values())

    @property
    def held_calls(self) -> tuple[Held, ...]:
        return tuple(h for h in self._held.values() if h.refused_by is None)

    def held(self, id: str) -> Held | None:
        """An act call held for approval (G10); a refused call is no longer held."""
        found = self._held.get(id)
        return found if found is not None and found.refused_by is None else None

    def refused_call(self, id: str) -> Held | None:
        """A call its approving role refused (G10): it never runs."""
        found = self._held.get(id)
        return found if found is not None and found.refused_by is not None else None

    @property
    def questions(self) -> tuple[Question, ...]:
        return tuple(self._questions.values())

    # §1.2: citability and staleness

    def stale(self, id: str) -> bool:
        if self._stale is None:
            self._stale = self._compute_stale()
        return id in self._stale

    def citable(self, id: str) -> bool:
        claim = self._claims.get(id)
        return claim is not None and claim.current.state in CITABLE and not self.stale(id)

    def _compute_stale(self) -> set[str]:
        """A claim is stale when anything it rests on has changed or is no longer citable, transitively.

        A cited claim has changed when its value, state or reading differs from the revision cited. A quote's
        passage has changed when it no longer occurs in the document's latest version. Messages and recorded
        results never change. Staleness spreads to every claim whose current evidence cites a stale
        claim, up to a fixed point.
        """
        stale: set[str] = set()
        citers: dict[str, set[str]] = {}
        for claim in self._claims.values():
            for evidence in claim.current.evidence:
                if "claim" in evidence:
                    citers.setdefault(evidence["claim"]["id"], set()).add(claim.id)
                if self._directly_stale(evidence):
                    stale.add(claim.id)
        todo = list(stale)
        while todo:
            for citer in citers.get(todo.pop(), ()):
                if citer not in stale:
                    stale.add(citer)
                    todo.append(citer)
        return stale

    def _directly_stale(self, evidence: dict) -> bool:
        if "claim" in evidence:
            cited = self._claims.get(evidence["claim"]["id"])
            then = cited.at_revision(evidence["claim"]["revision"]) if cited else None
            if cited is None or then is None:
                return True
            now = cited.current
            return now.state not in CITABLE or (now.value, now.state, now.reading) != (
                then.value,
                then.state,
                then.reading,
            )
        if "quote" in evidence:
            quote = evidence["quote"]
            document = self._documents.get(quote["document"])
            return document is None or not document.occurs(quote["passage"])
        return False

    # a canonical view of the whole state, for comparing folds

    def snapshot(self) -> dict:
        return {
            "seq": self.seq,
            "admins": [[s, m] for s, m in self._admins],
            "methods": {n: j.hash for n, j in self._methods.items()},
            "bindings": {f"{m}/{r}": [list(i) for i in spans] for (m, r), spans in sorted(self._bindings.items())},
            "messages": {k: [v.member, v.text, v.authenticated, v.agent] for k, v in self._messages.items()},
            "documents": {k: [v.sha256 for v in d.versions] for k, d in self._documents.items()},
            "results": sorted(self._results),
            "claims": {
                k: {"revisions": [r.__dict__ for r in c.revisions], "stale": self.stale(k)}
                for k, c in self._claims.items()
            },
            "questions": {k: [q.state, q.closure] for k, q in self._questions.items()},
            "focus": list(self._focus) if self._focus else None,
            "presented": {".".join(k): v for k, v in self._presented.items()},
            "confirmations": {".".join(k): [c.__dict__ for c in v] for k, v in self._confirmations.items()},
            "declines": {".".join(k): [d.__dict__ for d in v] for k, v in self._declines.items()},
            "refused": sorted(k for k, h in self._held.items() if h.refused_by is not None),
        }


# --------------------------------------------------------------------------- the fold


def fold(events: Iterable[Event]) -> Case:
    case = Case()
    for event in events:
        apply(case, event)
    return case


def apply(case: Case, event: Event) -> None:
    """Apply one event to a case, in journal order."""
    handler = _HANDLERS.get(event.kind)
    if handler is None:
        raise FoldError(f"event {event.seq}: unknown kind {event.kind!r}")
    case.seq = event.seq
    case.at = event.at
    handler(case, event.data, event.seq)
    case._stale = None


def _opened(case: Case, d: dict, seq: int) -> None:
    case._admins.append((seq, d["admin"]))


def _handed_over(case: Case, d: dict, seq: int) -> None:
    case._admins.append((seq, d["to"]))


def _joined(case: Case, d: dict, seq: int) -> None:
    library = {j.name: j.method for j in case._methods.values()}
    result = validate(MemoryFolder(d["files"]), uses=library)
    if result.method is None:
        problems = "; ".join(str(v) for v in result.violations)
        raise FoldError(f"event {seq}: method {d['method']!r} does not validate: {problems}")
    if result.method.name != d["method"]:
        raise FoldError(f"event {seq}: the joined files hold method {result.method.name!r}, not {d['method']!r}")
    case._methods[d["method"]] = Joined(d["method"], d["hash"], result.method, seq)


def _bound(case: Case, d: dict, seq: int) -> None:
    spans = case._bindings.setdefault((d["member"], d["role"]), [])
    if not spans or spans[-1][1] is not None:
        spans.append([seq, None])


def _unbound(case: Case, d: dict, seq: int) -> None:
    spans = case._bindings.get((d["member"], d["role"]), [])
    if spans and spans[-1][1] is None:
        spans[-1][1] = seq


def _message(case: Case, d: dict, seq: int) -> None:
    agent = d.get("agent") == "yes"
    case._messages[d["message"]] = Message(
        d["message"], AGENT if agent else d["member"], d["text"], seq, d.get("authenticated") != "no", agent, case.at
    )


def _document(case: Case, d: dict, seq: int) -> None:
    document = case._documents.setdefault(d["document"], Document(d["document"]))
    sha = hashlib.sha256(d["text"].encode("utf-8")).hexdigest()
    document.versions.append(Version(len(document.versions) + 1, d["text"], sha, d["by"], seq))


def _call(case: Case, d: dict, seq: int) -> None:
    failed = d.get("failed") == "yes"
    case._results[d["result"]] = Result(
        d["result"],
        d["stage"],
        d["integration"],
        d["operation"],
        d["request"],
        None if failed else d["response"],
        d["target"],
        d["target_version"],
        seq,
        d.get("held"),
        failed,
        d.get("error") if failed else None,
    )
    if d.get("held") in case._held:
        case._held[d["held"]].result = d["result"]


def _held(case: Case, d: dict, seq: int) -> None:
    case._held[d["call"]] = Held(d["call"], d["stage"], d["integration"], d["operation"], d["request"], seq)


def _contract(case: Case, d: dict, seq: int) -> None:
    try:
        published = json.loads(d["contracts"]) if isinstance(d["contracts"], str) else None
    except ValueError:
        published = None
    if not isinstance(published, dict) or not all(isinstance(c, dict) for c in published.values()):
        raise FoldError("a target's contracts are the JSON text of {operation: contract}")
    case._contracts.setdefault(d["system"], []).append((seq, d["target"], d["version"], d["contracts"]))


def _delivered(case: Case, d: dict, seq: int) -> None:
    case._deliveries.setdefault(d["method"], []).append(
        Delivery(d["method"], d["revision"], d["parts"], d["stamp"], seq)
    )


def _approved(case: Case, d: dict, seq: int) -> None:
    held = case._held[d["call"]]
    held.approved_by, held.approved_seq = d["member"], seq


def _refused(case: Case, d: dict, seq: int) -> None:
    held = case._held[d["call"]]
    held.refused_by, held.refused_seq, held.reason = d["member"], seq, d.get("reason")


def _established(case: Case, d: dict, seq: int) -> None:
    claim = case._claims.get(d["claim"])
    if claim is None:
        claim = _new_claim(case, d, seq)
        case._claims[claim.id] = claim
    claim.revisions.append(
        Revision(
            len(claim.revisions) + 1,
            seq,
            d["state"],
            d.get("value"),
            d.get("reading"),
            tuple(d["evidence"]),
            d.get("reasons"),
            d.get("change_reason"),
            None,
            d["by"],
            d.get("decided_by"),
        )
    )


def _new_claim(case: Case, d: dict, seq: int) -> Claim:
    subject = d["subject"]
    if "expectation" in subject:
        joined = case._methods.get(subject["method"])
        stage = joined.method.stage(subject["stage"]) if joined else None
        expectation = stage.expectation(subject["expectation"]) if stage else None
        target = expectation.attribute(subject["attribute"]) if expectation and "record" in subject else expectation
        if target is None or claim_id(subject) != d["claim"]:
            raise FoldError(f"event {seq}: claim {d['claim']!r} meets no expectation")
        assert target.kind is not None  # a joined method passed rule 1: every expectation has its kind
        return Claim(
            d["claim"],
            True,
            target.kind,
            target.type,
            (subject["method"], subject["stage"]),
            target.description.value if target.description else None,
            subject.get("record"),
            subject.get("attribute"),
            target.by,
        )
    method, _, stage = subject["stage"].partition(".")
    by = "user" if subject["kind"] == "decision" else None  # a discovered decision: §2.4's default deciding role
    return Claim(
        d["claim"], False, subject["kind"], subject["type"], (method, stage), subject["description"], None, None, by
    )


def _retracted(case: Case, d: dict, seq: int) -> None:
    claim = case._claims.get(d["claim"])
    if claim is None:
        raise FoldError(f"event {seq}: no claim {d['claim']!r} to retract")
    last = claim.current
    claim.revisions.append(
        Revision(
            len(claim.revisions) + 1, seq, "retracted", last.value, None, (), None, None, d["reason"], d["by"], None
        )
    )


def _raised(case: Case, d: dict, seq: int) -> None:
    method, _, stage = d["stage"].partition(".")
    case._questions[d["question"]] = Question(
        d["question"], (method, stage), d["owner"], tuple(d["about"]), d["text"], seq
    )


def _proposed(case: Case, d: dict, seq: int) -> None:
    question = case._questions[d["question"]]
    question.proposals.append({"answer": d["answer"], "basis": d["basis"], "seq": seq})
    question.state = "answer proposed"


def _closed(case: Case, d: dict, seq: int) -> None:
    question = case._questions[d["question"]]
    question.closure = {"basis": d["basis"], "seq": seq, "answer": d.get("answer")}
    question.state = "closed"


def _stage_ref(ref: str | None) -> tuple[str, str] | None:
    if ref is None:
        return None
    method, _, stage = ref.partition(".")
    return (method, stage)


def _focused(case: Case, d: dict, seq: int) -> None:
    case._focus = _stage_ref(d["stage"])


def _presented(case: Case, d: dict, seq: int) -> None:
    case._presented[_journaled_stage(d)] = seq


def _confirmed(case: Case, d: dict, seq: int) -> None:
    case._confirmations.setdefault(_journaled_stage(d), []).append(Confirmation(seq, d["member"], d["claims"]))


def _declined(case: Case, d: dict, seq: int) -> None:
    stage = _journaled_stage(d)
    case._declines.setdefault(stage, []).append(Decline(seq, d["member"], d.get("reason")))
    case._presented.pop(stage, None)  # a decline withdraws the presentation (§1.5)


def _journaled_stage(d: dict) -> tuple[str, str]:
    stage = _stage_ref(d["stage"])
    assert stage is not None  # a presentation, confirmation or decline names its stage (shape-checked before folding)
    return stage


_HANDLERS = {
    "case.opened": _opened,
    "case.handed_over": _handed_over,
    "method.joined": _joined,
    "member.bound": _bound,
    "member.unbound": _unbound,
    "message.posted": _message,
    "document.added": _document,
    "call.recorded": _call,
    "claim.established": _established,
    "claim.retracted": _retracted,
    "question.raised": _raised,
    "question.proposed": _proposed,
    "question.closed": _closed,
    "focus.changed": _focused,
    "stage.presented": _presented,
    "stage.confirmed": _confirmed,
    "stage.declined": _declined,
    "call.held": _held,
    "call.approved": _approved,
    "call.refused": _refused,
    "delivery": _delivered,
    "contract.recorded": _contract,
}


# --------------------------------------------------------------------------- state-machine shape (§1.2, §1.3)


def transition_problems(case: Case, kind: str, d: dict) -> tuple[str, ...]:
    """The §1.2 and §1.3 shape rules a proposed event breaks, before any guard is checked."""
    check = _SHAPES.get(kind)
    return tuple(check(case, d)) if check else ()


def _claim_shape(case: Case, d: dict) -> list[str]:
    problems = []
    state = d.get("state")
    if state not in CLAIM_STATES:
        problems.append(f"a claim is established as one of {', '.join(CLAIM_STATES)}")
    kind = _subject_kind(case, d.get("subject", {}), problems)
    if state == "recommended" and kind is not None and kind != "decision":
        problems.append("recommended is for decisions only")
    if state == "absent" and d.get("reading") not in READINGS:
        problems.append("an absent claim has a reading: none or unknown")
    if state != "absent" and "reading" in d:
        problems.append("only an absent claim has a reading")
    for evidence in d.get("evidence", []):
        if not (isinstance(evidence, dict) and len(evidence) == 1 and next(iter(evidence)) in EVIDENCE_KINDS):
            problems.append(f"evidence is one of {', '.join(EVIDENCE_KINDS)}")
    return problems


def _subject_kind(case: Case, subject: dict, problems: list[str]) -> str | None:
    if "expectation" in subject:
        joined = case.method(subject.get("method", ""))
        stage = joined.method.stage(subject.get("stage", "")) if joined else None
        expectation = stage.expectation(subject.get("expectation", "")) if stage else None
        target = (
            expectation.attribute(subject.get("attribute", "")) if expectation and "record" in subject else expectation
        )
        if target is None:
            problems.append(_planned_problem(stage, expectation, subject))
            return None
        return target.kind
    if not _stage_exists(case, subject.get("stage", "")):
        problems.append("a claim belongs to a stage of a joined method")
    if subject.get("kind") not in KINDS or subject.get("type") not in TYPES or not subject.get("description"):
        problems.append("a discovered claim carries its own description, kind and type")
    return subject.get("kind")


def _planned_problem(stage, expectation, subject: dict) -> str:
    """What a planned claim may name instead, derived from the method being run."""
    if stage is None:
        return coded("handle", "a planned claim meets a declared expectation or attribute: there is no such stage")
    if expectation is None:
        names = ", ".join(e.name for e in stage.establish) or "none"
        return coded(
            "handle", f"a planned claim meets a declared expectation or attribute: the stage's expectations are {names}"
        )
    names = ", ".join(a.name for a in expectation.record or ()) or "none: it holds no records"
    return coded(
        "handle",
        f"a planned claim meets a declared expectation or attribute: its record's attributes are one of {names}",
    )


def _retract_shape(case: Case, d: dict) -> list[str]:
    problems: list[str] = []
    claim = case.claim(d.get("claim", ""))
    if claim is None:
        problems.append(coded("handle", "there is no such claim"))
    elif claim.current.state == "retracted":
        problems.append("the claim is already retracted")
    if not d.get("reason"):
        problems.append("a retraction has a reason")
    return problems


def _stage_exists(case: Case, ref: str) -> bool:
    method, _, stage = ref.partition(".")
    joined = case.method(method)
    return joined is not None and joined.method.stage(stage) is not None


def _raise_shape(case: Case, d: dict) -> list[str]:
    problems = []
    if not _stage_exists(case, d.get("stage", "")):
        problems.append("a question is raised in a stage of a joined method")
        return problems
    method, _, stage = d["stage"].partition(".")
    joined = case.method(method)
    assert joined is not None  # _stage_exists found it
    if d.get("owner") not in (*joined.method.role_names, "user"):
        problems.append("a question is owned by an existing role")
    about = d.get("about")
    if not isinstance(about, list) or not about:
        problems.append("a question is about at least one claim or expectation")
        return problems
    for ref in about:
        if isinstance(ref, dict) and set(ref) == {"expectation"}:
            m, _, rest = str(ref["expectation"]).partition(".")
            s, _, e = rest.partition(".")
            named = joined.method.stage(s)
            if (m, s) != (method, stage) or named is None or named.expectation(e) is None:
                problems.append(f"{ref['expectation']!r} is not an expectation of stage {d['stage']}")
        elif isinstance(ref, dict) and set(ref) == {"claim"}:
            claim = case.claim(str(ref["claim"]))
            if claim is None or claim.stage != (method, stage):
                problems.append(f"{ref['claim']!r} is not a claim of stage {d['stage']}")
        else:
            problems.append("a question references what it is about: {expectation: ref} or {claim: id}")
    return problems


def _question_open(case: Case, d: dict) -> list[str]:
    question = case.question(d.get("question", ""))
    if question is None:
        return [coded("handle", "there is no such question")]
    if question.state == "closed":
        return ["the question is closed"]
    return []


def _close_shape(case: Case, d: dict) -> list[str]:
    problems = _question_open(case, d)
    basis = d.get("basis")
    if not (isinstance(basis, dict) and len(basis) == 1 and next(iter(basis)) in ("message", "confirmation")):
        problems.append("a question closes on a message or a confirmation")
    elif "message" in basis and case.message(basis["message"]) is None:
        problems.append(coded("handle", "there is no such message"))
    return problems


_SHAPES = {
    "claim.established": _claim_shape,
    "claim.retracted": _retract_shape,
    "question.raised": _raise_shape,
    "question.proposed": _question_open,
    "question.closed": _close_shape,
}
