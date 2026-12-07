"""A turn's events, condensed for the screen (docs/architecture/host.md, 7): one summary line per stage the events
touch, and the events shown in full.

Condensing is mechanical. It keys only on what the engine defines for every method: the event kinds and their standard
fields. It counts events by kind, keeps the journal's order and cuts each item to ITEM_WIDTH characters. It never
judges which event matters, never re-words the record and calls nothing. Every line says how many events it stands
for, and so does each of its parts. What needs a person's action, and every member's refusal or decline, is never
condensed: it is shown in full (FULL).

An event's stage is its own `stage` field, its claim's subject's method and stage, or, for the kinds that carry only
an id (a claim retracted, a question's answer, a call's approval), the stage of the event that introduced that id. An
event with no stage goes on the case's line (CASE).
"""

from __future__ import annotations

from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import Any

from .render import shown

#: The longest an item of a summary line is shown, in characters, after it is made inert.
ITEM_WIDTH = 40
#: The most items a part of a summary line lists; it says how many more there are.
LIST_MAX = 5
#: The line of the events that belong to no stage.
CASE = "case"
#: The kinds always shown in full, never condensed: a question for a role, a stage put up for confirmation, a call held
#: for approval, a member's decline or refusal, a delivery and its stamp. A member's message is shown in full too,
#: unless it is the one this terminal has just posted (the caller says which).
FULL = ("question.raised", "stage.presented", "call.held", "stage.declined", "call.refused", "delivery")

#: Each condensed kind: its noun (one, many), and the order of its part in a line.
PARTS: dict[str, tuple[str, str]] = {
    "claim.established": ("value recorded", "values recorded"),
    "claim.retracted": ("claim retracted", "claims retracted"),
    "question.proposed": ("answer proposed", "answers proposed"),
    "question.closed": ("question closed", "questions closed"),
    "call.recorded": ("call recorded", "calls recorded"),
    "call.approved": ("call approved", "calls approved"),
    "stage.confirmed": ("confirmation", "confirmations"),
    "message.posted": ("message", "messages"),
    "case.opened": ("case opened", "cases opened"),
    "method.joined": ("method joined", "methods joined"),
    "member.bound": ("member bound", "members bound"),
    "member.unbound": ("member unbound", "members unbound"),
    "case.handed_over": ("hand-over", "hand-overs"),
    "document.added": ("document brought", "documents brought"),
    "contract.recorded": ("contract recorded", "contracts recorded"),
}
OTHER = ("other event", "other events")


def cut(words: str, width: int = ITEM_WIDTH) -> str:
    """At most `width` characters: a longer text is cut, and ends in an ellipsis."""
    return words if len(words) <= width else words[: width - 1] + "…"


@dataclass
class Index:
    """What the events seen so far say of the ids the later ones carry: each claim's, question's and call's stage, and
    each message's member."""

    claims: dict[str, str] = field(default_factory=dict)
    questions: dict[str, str] = field(default_factory=dict)
    calls: dict[str, str] = field(default_factory=dict)
    members: dict[str, str] = field(default_factory=dict)

    @classmethod
    def of(cls, events: Iterable[dict]) -> Index:
        index = cls()
        for event in events:
            kind, d = event.get("kind"), event.get("data") or {}
            if kind == "claim.established" and stage_of(event, index) != CASE:
                index.claims[shown(d.get("claim"))] = stage_of(event, index)
            elif kind == "question.raised":
                index.questions[shown(d.get("question"))] = shown(d.get("stage"))
            elif kind == "call.held":
                index.calls[shown(d.get("call"))] = shown(d.get("stage"))
            elif kind == "message.posted" and d.get("member") is not None:
                index.members[shown(d.get("message"))] = shown(d.get("member"))
        return index


def subject_stage(subject: Any) -> str | None:
    if not isinstance(subject, dict):
        return None
    if subject.get("method") is not None and subject.get("stage") is not None:
        return f"{shown(subject['method'])}.{shown(subject['stage'])}"
    return shown(subject["stage"]) if subject.get("stage") is not None else None


def stage_of(event: dict, index: Index) -> str:
    """The stage an event belongs to, from its standard fields; CASE if none."""
    kind, d = event.get("kind"), event.get("data") or {}
    if kind == "claim.established":
        return subject_stage(d.get("subject")) or CASE
    if kind == "claim.retracted":
        return index.claims.get(shown(d.get("claim")), CASE)
    if kind in ("question.proposed", "question.closed"):
        return index.questions.get(shown(d.get("question")), CASE)
    if kind in ("call.approved", "call.refused"):
        return index.calls.get(shown(d.get("call")), CASE)
    if kind in ("focus.changed", "stage.presented", "stage.confirmed", "stage.declined", "call.held", "call.recorded"):
        return shown(d["stage"]) if d.get("stage") is not None else CASE
    if kind == "question.raised":
        return shown(d.get("stage")) if d.get("stage") is not None else CASE
    return CASE


def claim_name(d: dict) -> str:
    """A claim as its expectation names it, with a record attribute's record and attribute; else its id."""
    found = d.get("subject")
    subject: dict = found if isinstance(found, dict) else {}
    if subject.get("expectation") is None:
        return shown(d.get("claim"))
    name = shown(subject["expectation"])
    if subject.get("record") is not None:
        name += f"[{shown(subject['record'])}].{shown(subject.get('attribute'))}"
    return name


def item(event: dict) -> str:
    """One event as an item of its part, before it is cut: the standard fields that name it."""
    kind, d = event.get("kind"), event.get("data") or {}
    if kind == "claim.established":
        words = claim_name(d)
        if d.get("value") is not None:
            words += f" {shown(d['value'])}"
        if d.get("state") != "established":
            words += f" ({shown(d.get('state'))})"
        return words
    if kind == "claim.retracted":
        return shown(d.get("claim"))
    if kind in ("question.proposed", "question.closed"):
        return shown(d.get("question"))
    if kind == "call.recorded":
        failed = " failed" if d.get("failed") == "yes" else ""
        return f"{shown(d.get('integration'))}.{shown(d.get('operation'))} → {shown(d.get('result'))}{failed}"
    if kind == "call.approved":
        return f"{shown(d.get('call'))} by {shown(d.get('member'))}"
    if kind == "stage.confirmed":
        return f"by {shown(d.get('member'))}"
    if kind == "message.posted":
        return f"by {shown(d.get('member'))}"
    if kind == "case.opened":
        return f"by {shown(d.get('admin'))}"
    if kind == "method.joined":
        return shown(d.get("method"))
    if kind in ("member.bound", "member.unbound"):
        return f"{shown(d.get('member'))} {shown(d.get('role'))}"
    if kind == "case.handed_over":
        return f"to {shown(d.get('to'))}"
    if kind == "document.added":
        return f"{shown(d.get('document'))} by {shown(d.get('by'))}"
    if kind == "contract.recorded":
        return shown(d.get("system"))
    return shown(kind)


@dataclass
class Line:
    """A stage's summary line: the events it stands for, in journal order."""

    stage: str
    events: list[dict] = field(default_factory=list)

    def parts(self) -> list[str]:
        """Each part of the line: the stage in focus, then each kind's count and items, in PARTS's order."""
        out = []
        focus = [e for e in self.events if e.get("kind") == "focus.changed"]
        if focus and self.stage != CASE:
            out.append("in focus")
        elif focus:
            out.append(f"{len(focus)} focus {'change' if len(focus) == 1 else 'changes'}: no stage in focus")
        groups: dict[str, list[dict]] = {}
        for event in self.events:
            kind = shown(event.get("kind"))
            if kind != "focus.changed":
                groups.setdefault(kind if kind in PARTS else "", []).append(event)
        for kind in [*PARTS, ""]:
            found = groups.get(kind)
            if not found:
                continue
            one, many = PARTS.get(kind, OTHER)
            items = [cut(item(e)) for e in found[:LIST_MAX]]
            more = [f"+{len(found) - LIST_MAX} more"] if len(found) > LIST_MAX else []
            out.append(f"{len(found)} {one if len(found) == 1 else many}: " + " · ".join([*items, *more]))
        return out

    def tail(self) -> str:
        """The line past its stage: how many events it stands for, then its parts."""
        count = len(self.events)
        return " · ".join([f"{count} {'event' if count == 1 else 'events'}", *self.parts()])

    def words(self) -> str:
        return f"{self.stage} · {self.tail()}"


def condense(fresh: list[dict], seen: list[dict], own: AbstractSet[int] = frozenset()) -> tuple[list[Line], list[dict]]:
    """A turn's events as summary lines, one per stage in the order of its first event and the case's line last, and
    the events shown in full, in journal order. `seen` is every event so far, the fresh ones included, so that an id
    resolves to the stage that introduced it. `own` holds the seqs of the messages this terminal has just posted: they
    are on screen as typed, so they are counted, not shown again. The agent's own message is its reply, shown as such:
    it is in neither."""
    index = Index.of(seen)
    lines: dict[str, Line] = {}
    full: list[dict] = []
    for event in fresh:
        kind, d = event.get("kind"), event.get("data") or {}
        if kind == "message.posted" and d.get("agent") == "yes":
            continue
        if kind in FULL or (kind == "message.posted" and event.get("seq") not in own):
            full.append(event)
            continue
        stage = stage_of(event, index)
        lines.setdefault(stage, Line(stage)).events.append(event)
    ordered = [line for stage, line in lines.items() if stage != CASE]
    if CASE in lines:
        ordered.append(lines[CASE])
    return ordered, full


#: What answers a stage put up for confirmation, and a call held for approval: the field that names it, and the kinds.
ANSWERS = {
    "stage.presented": ("stage", ("stage.confirmed", "stage.declined")),
    "call.held": ("call", ("call.approved", "call.refused")),
}


def answered(events: list[dict]) -> set[int]:
    """The seqs of the stages put up and the calls held that a later event of the same batch answers: no longer
    awaiting anyone, so shown without the review table or the hints that ask for an answer."""
    out = set()
    for i, event in enumerate(events):
        kind, d = event.get("kind"), event.get("data") or {}
        if kind not in ANSWERS:
            continue
        key, answers = ANSWERS[kind]
        if any(
            later.get("kind") in answers and shown((later.get("data") or {}).get(key)) == shown(d.get(key))
            for later in events[i + 1 :]
        ):
            out.add(int(event.get("seq", 0)))
    return out


@dataclass
class Row:
    """A row of a stage's review table: a claim's latest establishment."""

    name: str
    state: str
    value: str
    cites: list[str]


def cites(evidence: Any, index: Index, decided_by: Any = None) -> list[str]:
    """What a claim cites, each reference by its kind and its standard fields; a quote's passage cut to ITEM_WIDTH."""
    out = []
    for e in evidence if isinstance(evidence, list) else []:
        if not (isinstance(e, dict) and len(e) == 1):
            out.append(shown(e))
            continue
        ((kind, ref),) = e.items()
        if kind == "message":
            member = index.members.get(shown(ref))
            out.append(f"message {shown(ref)}" + (f" ({member})" if member else ""))
        elif kind == "quote" and isinstance(ref, dict):
            passage = cut(shown(ref.get("passage", "")))
            out.append(f"quote {shown(ref.get('document'))} v{shown(ref.get('version'))} '{passage}'")
        elif kind == "pointer" and isinstance(ref, dict):
            path = ".".join(shown(p) for p in ref.get("path", [])) if isinstance(ref.get("path"), list) else ""
            out.append(f"pointer {shown(ref.get('result'))} {path}".rstrip())
        elif kind == "claim" and isinstance(ref, dict):
            out.append(f"claim {shown(ref.get('id'))} rev {shown(ref.get('revision'))}")
        else:
            out.append(f"{shown(kind)} {shown(ref)}")
    if decided_by is not None:
        out.append(f"decided by {shown(decided_by)}")
    return out


def review(stage: str, seen: list[dict]) -> list[Row]:
    """The stage's claims as the events have them: each claim's latest establishment, in the order of its first, and
    none retracted since. Values whole."""
    index = Index.of(seen)
    latest: dict[str, dict] = {}
    for event in seen:
        kind, d = event.get("kind"), event.get("data") or {}
        if kind == "claim.established" and stage_of(event, index) == stage:
            latest[shown(d.get("claim"))] = d
        elif kind == "claim.retracted":
            latest.pop(shown(d.get("claim")), None)
    rows = []
    for d in latest.values():
        state = shown(d.get("state")) + (f" ({shown(d['reading'])})" if d.get("reading") else "")
        value = "" if d.get("value") is None else shown(d["value"])
        rows.append(Row(claim_name(d), state, value, cites(d.get("evidence"), index, d.get("decided_by"))))
    return rows
