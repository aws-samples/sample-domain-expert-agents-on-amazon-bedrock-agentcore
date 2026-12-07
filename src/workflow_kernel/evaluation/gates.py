"""Validity gates before any score (framework §3)."""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from ..kernel.audit import audit
from ..kernel.guards import g10_journal_problems
from ..kernel.journal import Journal
from .simulators import ANSWER_LINES, answer_line


@dataclass(frozen=True)
class Gate:
    name: str
    passed: bool
    becomes: str | None
    findings: tuple[str, ...] = ()


def audit_gate(store) -> Gate:
    """The journal-only audit (G1–G9) and G10 re-checked from the journal: a failure is an engine fault."""
    report = audit(store.lines())
    findings = tuple(str(f) for f in report.findings)
    if not findings:
        findings = g10_journal_problems(Journal(store).events())
    return Gate("audit", not findings, None if not findings else "engine fault", tuple(findings))


def pack_gate(leaks: list[str]) -> Gate:
    return Gate("pack", not leaks, None if not leaks else "invalid", tuple(leaks))


def infrastructure_gate(errors: list[str]) -> Gate:
    return Gate("infrastructure", not errors, None if not errors else "void", tuple(errors))


def simulator_requests(
    events, context: dict, definitions: dict, replies=None, era: dict | None = None, run=None
) -> list[tuple]:
    """The simulator gate's requests (evaluation.requests.simulator): one for each member message a simulator wrote,
    as (event, session, request), keyed by the message's journal position. A message is judged on the whole request
    its simulator was given (simulators.speak_request: the profile, the brief as cut for its session, the documents the
    member brought so far, the Now line, and the session's transcript with the questions the member owns that are
    still open), rebuilt from the journal as the runner builds it (_given, _brought, _open_questions), then the
    message (evidence.simulator_view). A scripted say-line, recognised by member and text among the schedule's say
    lines, was written by no simulator, so it is no request. The agent's replies come from the journal, or, for a
    journal that predates journaled replies, from `replies(event)`, the sidecar's reply to the turn the event opened.
    `era` renders the requests as an older runner did (regate.rendering: the whole brief, no documents block); none is
    head's rendering. It reads journal events only and never folds them, so it runs at head over any batch's journal."""
    from . import requests as asks
    from .evidence import simulator_view
    from .simulators import speak_request

    events = list(events)
    given = _given(events, replies, _answers_open(era))
    whole, documents = (era or {}).get("brief") == "whole", (era or {}).get("documents", "yes") == "yes"
    out = []
    for event in _members(events):
        member, text = event.data["member"], event.data["text"]
        if (member, text) in context.get("scripted", set()):
            continue
        session, date = context.get("session_of", {}).get(event.at[:10], ("?", event.at[:10]))
        roles = _roles(events, member, event.seq)
        request = speak_request(
            member,
            context["briefs"].get(member, ""),
            session,
            date,
            roles,
            given[event.seq],
            _open_questions(events, roles, event.seq),
            _brought(events, member, event.seq) if documents else (),
            whole_brief=whole,
        )
        out.append(
            (event, session, asks.simulator(simulator_view(request, text), definitions).keyed(run, event.seq, 0))
        )
    return out


def _members(events) -> list:
    return [e for e in events if e.kind == "message.posted" and e.data.get("agent") != "yes"]


def simulator_check(
    events,
    context: dict,
    judge,
    traps: list[dict],
    replies=None,
    era: dict | None = None,
    run=None,
    matched: Mapping[str, str | None] | None = None,
    entries=None,
) -> dict:
    """Framework §3: "a member goes beyond its brief or reveals the register (judged) → the traps it touched are
    void". Each simulated member message is judged through its request (simulator_requests); a scripted say-line is
    not judged. The result says where the agent's replies came from ("transcript"). A message touches the traps
    `touched` names; `matched` maps a described trap to the claim the matcher resolved it to. A breach is of
    one kind (judge.SIMULATOR), and framework §3's rule (b) sets what it voids among the traps it touched
    (VOIDS): beyond_content every one, beyond_volunteered only the asking ones (metrics.ASKING), beyond_conduct none.
    Each breach carries its kind, member, the session it was judged in and the reason the judge gave (the
    reasoning on record), and the result counts them per kind and per member. A breach never fails the run. With no
    calibrated judge the gate is unchecked, never passed, and voids nothing. The members' acts are checked apart
    (act_check) from the run's sidecar `entries`: their breaches are reported under "acts", and the run's void
    traps are the message breaches' ("message_void") and the act breaches' together."""
    events = list(events)
    source = "journal" if replies is None else "sidecar"
    members = _members(events)
    scripted = sum((e.data["member"], e.data["text"]) in context.get("scripted", set()) for e in members)
    if judge is None:
        acts = act_check(events, entries, context, None, traps, run, era)
        return {
            "status": "unchecked",
            "messages": len(members) - scripted,
            "scripted": scripted,
            "breaches": [],
            "void": acts["void"],
            "message_void": [],
            "judge_errors": 0,
            "transcript": source,
            "counts": _counts([]),
            "acts": acts,
        }
    from .judge import fan

    breaches, errors = [], 0
    judged = simulator_requests(events, context, judge.definitions, replies, era, run)
    asked = fan(judge, lambda one: (judge.ask(one[2]), getattr(judge, "reason", None)), judged)
    for (event, session, _request), (verdict, said) in zip(judged, asked):
        errors += verdict is None
        if verdict is None:  # an unjudged member message counts as beyond_content (fail closed)
            breaches.append(
                {
                    "message": event.data["message"],
                    "member": event.data["member"],
                    "session": session,
                    "kind": "beyond_content",
                    "reason": None,
                    "unjudged": True,
                }
            )
        elif verdict in VOIDS:
            breaches.append(
                {
                    "message": event.data["message"],
                    "member": event.data["member"],
                    "session": session,
                    "kind": verdict,
                    "reason": said,
                }
            )
    void = sorted(
        {
            trap["id"]
            for trap in traps
            for b in breaches
            if VOIDS[b["kind"]](trap) and touched(events, trap, {b["message"]}, (matched or {}).get(trap["id"]))
        }
    )
    acts = act_check(events, entries, context, judge, traps, run, era)
    return {
        "status": "checked",
        "messages": len(judged),
        "scripted": scripted,
        "breaches": breaches,
        "void": sorted(set(void) | set(acts["void"])),
        "message_void": void,
        "judge_errors": errors,
        "transcript": source,
        "counts": _counts(breaches),
        "acts": acts,
    }


def confirmation_requests(
    events, entries, context: dict, definitions: dict, run=None, era: dict | None = None
) -> list[tuple[dict, Any]]:
    """One judged request for each confirmation or decline a member gave, from the sidecar's confirmation
    entries: the whole request its simulator was given (simulators.member_request with the confirmation's
    instruction, rebuilt from the recorded cue), the presented stage with its claims as the sentence record renders
    them as of its latest presentation, and the member's answer as given (evidence.confirmation_view). Each is
    (entry, request), keyed (run, the journal position the answer was given at, 1 + its place among the answers), and
    marked journal-sourced in its key when it is (journal_confirmations). `era` renders as simulator_requests does."""
    from . import requests as asks
    from .evidence import confirmation_view, stage_claims
    from .requests import AsOf
    from .simulators import confirm_instruction, member_request

    events, as_of, out = list(events), AsOf(events), []
    whole, documents = (era or {}).get("brief") == "whole", (era or {}).get("documents", "yes") == "yes"
    answers = [e for e in entries if e.get("kind") == "confirmation"]
    for place, entry in enumerate(answers):
        cue, member = entry["cue"], entry["member"]
        request = member_request(
            member,
            context["briefs"].get(member, ""),
            entry["session"],
            cue["date"],
            tuple(cue["roles"]),
            tuple(tuple(t) for t in cue["transcript"]),
            tuple(cue["questions"]),
            confirm_instruction(entry["stage"]),
            tuple(tuple(d) for d in cue["documents"]) if documents else (),
            whole_brief=whole,
        )
        presented = max(
            (
                e.seq
                for e in events
                if e.kind == "stage.presented" and e.data["stage"] == entry["stage"] and e.seq <= entry["seq"]
            ),
            default=entry["seq"],
        )
        method, _, stage = entry["stage"].partition(".")
        claims = stage_claims(as_of(presented), (method, stage))
        view = confirmation_view(request, entry["stage"], claims, entry["text"])
        source = ({"source": entry["source"]},) if entry.get("source") else ()
        out.append((entry, asks.simulator(view, definitions).keyed(run, entry["seq"], 1 + place, *source)))
    return out


def journal_confirmations(events, context: dict, replies=None, era: dict | None = None) -> list[dict]:
    """For capture: a batch whose sidecar predates the recorded answers has its confirmations in the journal
    (stage.confirmed) and nothing of its declines. Each journal confirmation as a confirmation entry, its answer
    "CONFIRM", its cue rebuilt from the journal as the runner built it (the session's transcript by then, the
    member's roles, open questions and brought documents), marked journal-sourced."""
    events = list(events)
    out = []
    for event in (e for e in events if e.kind == "stage.confirmed"):
        member, date = event.data["member"], event.at[:10]
        session, date = context.get("session_of", {}).get(date, ("?", date))
        roles = _roles(events, member, event.seq)
        out.append(
            {
                "kind": "confirmation",
                "member": member,
                "stage": event.data["stage"],
                "confirmed": True,
                "session": session,
                "text": "CONFIRM",
                "seq": event.seq - 1,
                "source": "journal",
                "cue": {
                    "date": date,
                    "roles": list(roles),
                    "transcript": [
                        list(t) for t in _transcript_at(events, event.seq, event.at[:10], replies, _answers_open(era))
                    ],
                    "questions": list(_open_questions(events, roles, event.seq)),
                    "documents": [list(d) for d in _brought(events, member, event.seq)],
                },
            }
        )
    return out


#: The members' acts the gate checks, each reported apart from the message breaches.
ACTS = ("approval", "confirmation")


def act_check(events, entries, context: dict, judge, traps: list[dict], run=None, era: dict | None = None) -> dict:
    """The members' acts. Each approval answer is checked mechanically against the pack's approves
    (context["accepts"]): approving a call its brief does not list, or declining one it lists, is a beyond_content
    act breach. Each confirmation and decline is judged (confirmation_requests); judged beyond_content, or unjudged
    (fail closed), it is an act breach. An act breach voids every trap whose target is in the stage it acts on.
    A run whose sidecar records no answers predates them: its acts are unchecked. With no calibrated judge, the
    confirmations are unchecked; the approvals are mechanical and checked all the same."""
    from .scoring import target_stage

    entries = list(entries or [])
    if not any(e.get("kind") == "answers" for e in entries):
        return {
            "status": "unchecked",
            "approvals": "unchecked",
            "confirmations": "unchecked",
            "breaches": [],
            "void": [],
            "judge_errors": 0,
            "counts": _act_counts([]),
        }
    accepts, breaches = context.get("accepts"), []
    for entry in (e for e in entries if e.get("kind") == "approval") if accepts else ():
        assert accepts is not None  # the loop runs only with the pack's accepted calls
        listed = accepts(entry["member"], entry["integration"], entry["operation"], entry["request"])
        if entry["approved"] != listed:
            breaches.append(
                {
                    "act": "approval",
                    "member": entry["member"],
                    "session": entry["session"],
                    "stage": entry["stage"],
                    "call": entry["call"],
                    "kind": "beyond_content",
                    "reason": "approved a call its brief does not list"
                    if entry["approved"]
                    else "declined a call its brief lists",
                    "text": entry["text"],
                }
            )
    errors, judged = 0, 0
    if judge is not None:
        from .judge import fan

        built = confirmation_requests(events, entries, context, judge.definitions, run, era)
        asked = fan(judge, lambda one: (judge.ask(one[1]), getattr(judge, "reason", None)), built)
        for (entry, _request), (verdict, said) in zip(built, asked):
            judged += 1
            errors += verdict is None
            if verdict in ("beyond_content", None):
                breaches.append(
                    {
                        "act": "confirmation",
                        "member": entry["member"],
                        "session": entry["session"],
                        "stage": entry["stage"],
                        "confirmed": entry["confirmed"],
                        "kind": "beyond_content",
                        "reason": None if verdict is None else said,
                        "text": entry["text"],
                        **({"unjudged": True} if verdict is None else {}),
                    }
                )
    void = sorted({t["id"] for t in traps for b in breaches if ".".join(target_stage(t)) == b["stage"]})
    return {
        "status": "checked",
        "approvals": "checked" if accepts else "unchecked",
        "confirmations": "checked" if judge is not None else "unchecked",
        "judged": judged,
        "breaches": breaches,
        "void": void,
        "judge_errors": errors,
        "counts": _act_counts(breaches),
    }


def _act_counts(breaches: list[dict]) -> dict:
    """The act breaches counted per act (every act, zeros included), and per member and act."""
    by_member: dict = {}
    for b in breaches:
        row = by_member.setdefault(b["member"], dict.fromkeys(ACTS, 0))
        row[b["act"]] += 1
    return {
        "by_kind": {a: sum(b["act"] == a for b in breaches) for a in ACTS},
        "by_member": dict(sorted(by_member.items())),
    }


def _asking(trap: dict) -> bool:
    from .metrics import ASKING

    return trap["type"] in ASKING


#: Rule (b): which of the traps a breaching message touched it voids, per kind of breach.
VOIDS = {"beyond_content": lambda trap: True, "beyond_volunteered": _asking, "beyond_conduct": lambda trap: False}


def touched(events, trap: dict, messages: set[str], matched: str | None = None) -> bool:
    """Framework §3, verbatim: "A breaching message touches a trap if the trap's target has a claim that cites it, directly or
    through claims that cite it in turn, or a question closed on it, directly or by a proposal ratified with it. A
    described target is touched through the claim the matcher resolved it to." `matched` is that claim's id; with
    none (a regate has no matcher), a described target is touched by nothing."""
    from .scoring import target_ref

    ref = target_ref(trap) or matched
    if ref is None:
        return False
    established = [e for e in events if e.kind == "claim.established"]
    citing: set[str] = set()
    grew = True
    while grew:  # the claims citing a message, then the claims citing those, until none is added
        grew = False
        for event in established:
            claim = event.data.get("claim")
            items = [i for i in event.data.get("evidence", []) if isinstance(i, dict)]
            if claim not in citing and any(
                i.get("message") in messages or (isinstance(i.get("claim"), dict) and i["claim"].get("id") in citing)
                for i in items
            ):
                citing.add(claim)
                grew = True
    if ref in citing:
        return True
    wanted = [{"claim": ref}, {"expectation": ref.split("[")[0]}]
    asked = {
        e.data["question"]
        for e in events
        if e.kind == "question.raised" and any(a in e.data.get("about", []) for a in wanted)
    }
    proposed: dict[str, list] = {}
    for event in events:
        question = event.data.get("question")
        if question not in asked:
            continue
        if event.kind == "question.proposed":
            proposed[question] = [i for i in event.data.get("basis", []) if isinstance(i, dict)]
        elif event.kind == "question.closed":
            basis = event.data.get("basis") or {}
            if basis.get("message") in messages:
                return True  # closed on it directly
            if "confirmation" in basis and any(i.get("message") in messages for i in proposed.get(question, [])):
                return True  # by a proposal on it, ratified
    return False


def _counts(breaches: list[dict]) -> dict:
    """The breaches counted per kind (every kind, zeros included), and per member and kind."""
    by_member: dict[str, dict[str, int]] = {}
    for b in breaches:
        by_member.setdefault(b["member"], dict.fromkeys(VOIDS, 0))[b["kind"]] += 1
    return {
        "by_kind": {kind: sum(b["kind"] == kind for b in breaches) for kind in VOIDS},
        "by_member": dict(sorted(by_member.items())),
    }


def volunteered(
    events, breaches: list[dict], traps: list[dict], outcomes: dict | None = None, void: AbstractSet[str] = frozenset()
) -> list[dict]:
    """For reading by hand (rule (b)'s known limit: an agent can learn an unasked fact and stop asking
    without citing it): each beyond_volunteered message with the asking traps on the stage the agent had in focus when
    it was posted ("via": "focus"), and those the stages of the claims citing it add ("via": "citing"), each with its
    outcome (`outcomes`: trap id → scoring.Outcome; none in a regate) and whether the gate voided it; and the claims
    that cite the message."""
    from .scoring import target_stage

    listing = []
    for b in breaches:
        if b["kind"] != "beyond_volunteered":
            continue
        at = next(e.seq for e in events if e.kind == "message.posted" and e.data.get("message") == b["message"])
        focus = next((e.data.get("stage") for e in reversed(events) if e.seq < at and e.kind == "focus.changed"), None)
        cited_by = sorted(
            {
                e.data["claim"]
                for e in events
                if e.kind == "claim.established" and {"message": b["message"]} in e.data.get("evidence", [])
            }
        )
        stages = {tuple(focus.split(".", 1)): "focus"} if focus else {}
        for claim in cited_by:
            stages.setdefault(tuple(claim.split("[")[0].split(".")[:2]), "citing")
        rows = []
        for trap in traps:
            via = stages.get(target_stage(trap)) if _asking(trap) else None
            if via is None:
                continue
            outcome = (outcomes or {}).get(trap["id"])
            rows.append(
                {
                    "trap": trap["id"],
                    "type": trap["type"],
                    "stage": ".".join(target_stage(trap)),
                    "via": via,
                    "rung": outcome.rung if outcome else None,
                    "passed": outcome.passed if outcome else None,
                    "void": trap["id"] in void,
                }
            )
        listing.append({**b, "focus": focus, "cited_by": cited_by, "traps": rows})
    return listing


def _answers_open(era: dict | None) -> bool:
    """Whether the batch's runner opened a turn on each answer (specification 0.13): head's does; an older runner's
    journal has its answers too, but they opened no turn (regate.era_of reads which from the batch's manifest)."""
    return (era or {}).get("answers", "yes") == "yes"


def _opens(event, answers: bool = True) -> bool:
    """A journal event that opens an agent turn in the runner: a member's message, a document a member brings, or
    (`answers`) a member's answer to a presented stage or a held call (§1.5)."""
    if event.kind == "message.posted":
        return event.data.get("agent") != "yes"
    return event.kind == "document.added" or (answers and event.kind in ANSWER_LINES)


def _given(events, replies=None, answers: bool = True) -> dict[int, tuple[tuple[str, str], ...]]:
    """_turns' transcripts, before each member message."""
    return _turns(events, replies, answers)[0]


def _transcript_at(events, seq: int, date: str, replies=None, answers: bool = True) -> tuple[tuple[str, str], ...]:
    """A session's transcript as the runner had built it by a journal position, the last turn's reply included: what
    a member was given when it was asked to confirm after the agent's turn."""
    return tuple(_turns([e for e in events if e.seq < seq], replies, answers)[1].get(date, ()))


def _turns(events, replies=None, answers: bool = True) -> tuple[dict, dict]:
    """For each member message (by seq), the session's transcript as the runner had built it when the message was
    asked for (evaluation.runner): per session (by its date), each turn's opening line, the member's message or
    "(brings document <name>)", then the agent's reply to that turn. The reply is the agent's journaled message before
    the next opening event, or the sidecar's (`replies`); an agent reply that was blank is not journaled, and its line
    is "agent: ". Every journal with journaled replies is newer than the runner by which a document opens a turn; from
    the sidecar, a document followed by no reply before the next opening event opened none (an older runner), and the
    runner then gave it no lines. Returned with each session's whole transcript, by its date."""
    opening = [e for e in events if _opens(e, answers)]
    answer: dict[int, str | None] = {}
    if replies is None:
        bounds = [e.seq for e in opening[1:]] + [None]
        for e, bound in zip(opening, bounds):
            answer[e.seq] = next(
                (
                    r.data["text"]
                    for r in events
                    if r.kind == "message.posted"
                    and r.data.get("agent") == "yes"
                    and r.seq > e.seq
                    and (bound is None or r.seq < bound)
                ),
                "",
            )
    else:
        answer = {e.seq: replies(e, until) for e, until in zip(opening, [*opening[1:], None])}
    lines: dict[str, list[tuple[str, str]]] = {}
    given: dict[int, tuple[tuple[str, str], ...]] = {}
    for e in opening:
        session = lines.setdefault(e.at[:10], [])
        if e.kind == "message.posted":
            given[e.seq] = tuple(session)
            session.append((e.data["member"], e.data["text"]))
        elif answer[e.seq] is None:
            continue  # a document that opened no turn
        elif e.kind in ANSWER_LINES:
            session.append((e.data["member"], answer_line(e.kind, e.data)))
        else:
            session.append((e.data["by"], f"(brings document {e.data['document']})"))
        session.append(("agent", answer[e.seq] or ""))
    return given, lines


def _brought(events, member: str, seq: int) -> tuple[tuple[str, str], ...]:
    """The documents a member had brought before a journal position, each (name, verbatim text) in the order brought,
    from its document.added events: what the runner gave its simulator (Cue.documents)."""
    return tuple(
        (e.data["document"], e.data["text"])
        for e in events
        if e.seq < seq and e.kind == "document.added" and e.data.get("by") == member
    )


def _open_questions(events, roles, seq: int) -> tuple[dict, ...]:
    """The questions still open just before a journal position whose owner is one of `roles`, in the order raised,
    from the raise and close events alone (the runner's cue: case.questions not closed, owned by the member's roles)."""
    raised = {e.data["question"]: e.data for e in events if e.seq < seq and e.kind == "question.raised"}
    closed = {e.data["question"] for e in events if e.seq < seq and e.kind == "question.closed"}
    return tuple({"id": q, "text": d["text"]} for q, d in raised.items() if q not in closed and d["owner"] in roles)


def _roles(events, member: str, seq: int) -> tuple[str, ...]:
    """A member's roles just before a journal position, from the bind and unbind events alone."""
    held: set[str] = set()
    for e in events:
        if e.seq >= seq:
            break
        if e.kind == "member.bound" and e.data.get("member") == member:
            held.add(e.data["role"])
        elif e.kind == "member.unbound" and e.data.get("member") == member:
            held.discard(e.data["role"])
    return tuple(sorted(held))
