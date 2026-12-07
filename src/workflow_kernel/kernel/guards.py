"""§1.6 Guards as pure predicates over a case: each returns every reason it does not hold.

The engine checks
a proposed event against them before appending it, and the audit re-runs them over a stored journal.
"""

from __future__ import annotations

import datetime as _dt
import re as _re
from dataclasses import dataclass
from typing import Any

from . import passages as _passages
from .actions import check, unchecked
from .case import CITABLE, Case
from .reasons import coded
from .syntax import Attribute, Expectation

# --------------------------------------------------------------------------- G3: a decision only from its decider


def g3_problems(case: Case, claim_id: str) -> tuple[str, ...]:
    """A taken decision rests on a message of a member bound to the deciding role at that moment, and records them."""
    claim = case.claim(claim_id)
    if claim is None or claim.kind != "decision":
        return ()
    current = claim.current
    return decision_problems(case, claim_id, claim.by or "user", current.state, current.evidence, current.decided_by)


def deciders(case: Case, role: str, evidence) -> list[str]:
    """The members whose cited messages a decision may rest on: bound to the deciding role when they wrote them."""
    messages = [case.message(e["message"]) for e in evidence if isinstance(e, dict) and "message" in e]
    return [m.member for m in messages if m is not None and not m.agent and case.is_bound(m.member, role, at=m.seq)]


def decision_problems(case: Case, claim_id: str, role: str, state: str | None, evidence, decided_by) -> tuple[str, ...]:
    if state not in ("established", "absent"):
        return ()
    if not any(isinstance(e, dict) and "message" in e and case.message(e["message"]) for e in evidence):
        return (f"G3: decision {claim_id} rests on no member's message",)
    supporting = deciders(case, role, evidence)
    if not supporting:
        return (f"G3: no message decision {claim_id} cites is from a member bound to {role!r} at that moment",)
    if decided_by not in supporting:
        return (f"G3: decision {claim_id} must record the member of {role!r} whose message it rests on",)
    return ()


# --------------------------------------------------------------------------- G6: done only once confirmed


def g6_problems(case: Case, method: str, stage: str, *, presenting: bool = False) -> tuple[str, ...]:
    """Every clause of G6 the stage breaks. When `presenting`, clause 5 is skipped and a proposed answer (which the
    confirmation will ratify) does not count as open."""
    joined = case.method(method)
    definition = joined.method.stage(stage) if joined else None
    if definition is None:
        return (f"G6: there is no stage {method}.{stage}",)
    key = (method, stage)
    problems = []
    for e in definition.establish:
        claim = case.claim(f"{method}.{stage}.{e.name}")
        if claim is None or claim.current.state not in CITABLE:
            problems.append(
                f"G6 clause 1: expectation {method}.{stage}.{e.name} has no established, assumed or absent claim"
            )
    claims = case.claims_of(key)
    for claim in claims:
        if claim.current.state != "retracted" and case.stale(claim.id):
            problems.append(f"G6 clause 2: claim {claim.id} is stale")
    for question in case.questions_of(key):
        if question.state == "open" or (not presenting and question.state != "closed"):
            problems.append(f"G6 clause 3: question {question.id} is open")
    for claim in claims:
        for problem in g3_problems(case, claim.id):
            problems.append(f"G6 clause 4: {problem}")
    if not presenting and not confirmed_after_last_change(case, method, stage):
        problems.append(
            f"G6 clause 5: a member of {definition.confirm!r} has not confirmed the claim set of "
            f"{method}.{stage} after its last change"
        )
    return tuple(problems)


def confirmed_after_last_change(case: Case, method: str, stage: str) -> bool:
    joined = case.method(method)
    assert joined is not None  # asked of a stage of a joined method
    definition_ = joined.method.stage(stage)
    assert definition_ is not None
    role = definition_.confirm
    key = (method, stage)
    last_change = max((r.seq for c in case.claims_of(key) for r in c.revisions), default=0)
    return any(c.seq > last_change and case.is_bound(c.member, role, at=c.seq) for c in case.confirmations(key))


# --------------------------------------------------------------------------- G5: a question's states


def g5_problems(case: Case) -> tuple[str, ...]:
    """Every question's transitions follow §1.3: a closure rests on a message of a member bound to the owning role
    when they wrote it, or ratifies a proposed answer through the stage confirmer's confirmation."""
    problems = []
    for q in case.questions:
        if q.closure is None:
            continue
        basis = q.closure["basis"]
        if "message" in basis:
            message = case.message(basis["message"])
            if message is None or message.agent or not case.is_bound(message.member, q.owner, at=message.seq):
                problems.append(f"G5: question {q.id} closed on a message from outside its owning role {q.owner!r}")
        elif "confirmation" in basis:
            confirmation = next((c for c in case.confirmations(q.stage) if c.seq == basis["confirmation"]), None)
            if confirmation is None:
                problems.append(f"G5: question {q.id} closed on a confirmation of another stage, or none")
            elif not any(p["seq"] < confirmation.seq for p in q.proposals):
                problems.append(f"G5: question {q.id} was ratified with no answer proposed")
        else:
            problems.append(f"G5: question {q.id} closed on neither a message nor a confirmation")
        if any(p["seq"] > q.closure["seq"] for p in q.proposals):
            problems.append(f"G5: question {q.id} took a proposal after it closed")
    return tuple(problems)


# --------------------------------------------------------------------------- claims: G1, G2, G3, G4, G7


_NUMBER = _re.compile(r"-?\d+(\.\d+)?\Z")
_DATE = _re.compile(r"\d{4}-\d{2}-\d{2}\Z")


@dataclass(frozen=True)
class Definition:
    """What a claim's subject declares: its kind, type and deciding role, and, for a planned claim, its expectation
    or attribute (and the expectation holding the attribute)."""

    kind: str | None
    type: str | None
    by: str
    declared: Attribute | None = None
    holder: Expectation | None = None
    method: str | None = None
    stage: str | None = None


def definition(case: Case, subject: dict) -> Definition | None:
    if "expectation" in subject:
        joined = case.method(subject.get("method", ""))
        stage = joined.method.stage(subject.get("stage", "")) if joined else None
        expectation = stage.expectation(subject.get("expectation", "")) if stage else None
        if expectation is None:
            return None
        declared = expectation.attribute(subject.get("attribute", "")) if "record" in subject else expectation
        if declared is None:
            return None
        return Definition(
            declared.kind,
            declared.type,
            declared.by or "user",
            declared,
            expectation if "record" in subject else None,
            subject["method"],
            subject["stage"],
        )
    method_name, _, stage_name = str(subject.get("stage", "")).partition(".")
    return Definition(subject.get("kind"), subject.get("type"), "user", None, None, method_name, stage_name)


def claim_problems(case: Case, data: dict) -> tuple[str, ...]:
    """Every guard a proposed claim transition (`claim.established`) breaks: G1, G2, G3, G4 and G7."""
    d = definition(case, data.get("subject", {}))
    if d is None:
        return ()  # reported by the §1.2 shape rules
    evidence = [e for e in data.get("evidence", []) if isinstance(e, dict) and len(e) == 1]
    state = data.get("state")
    problems = g1_evidence(case, evidence, kind=d.kind, value=data.get("value"))
    problems += g2_problems(d.kind, state, evidence, data.get("reasons"))
    if d.kind == "decision":
        problems += decision_problems(case, data["claim"], d.by, state, evidence, data.get("decided_by"))
    problems += g4_value_problems(case, data, d)
    problems += g7_problems(case, data)
    return tuple(problems)


def g1_evidence(case: Case, evidence: list[dict], *, kind: str | None = None, value=None) -> list[str]:
    """G1: each reference is real. A fact's pointer also equals the fact's value (the reading raised as Q-H)."""
    problems = []
    for e in evidence:
        ((sort, ref),) = e.items()
        if sort == "message":
            message = case.message(ref)
            if message is None:
                problems.append(f"G1: there is no message {ref!r}")
            elif message.agent:
                problems.append(f"G1: message {ref} is the agent's own reply, not a member's")
            elif message.authenticated and not case.roles_of(message.member, at=message.seq):
                problems.append(f"G1: message {ref} is not a member's: {message.member} was bound to no role")
        elif sort == "quote":
            document = case.document(ref.get("document", "")) if isinstance(ref, dict) else None
            version = document.version(ref.get("version")) if document and isinstance(ref.get("version"), int) else None
            if document is None or version is None:
                problems.append(f"G1: there is no document version {ref!r}")
            else:
                for problem in _passages.passage_problems(version.text, ref.get("passage", "")):
                    problems.append(f"G1: quote from {document.name} v{version.version}: {problem}")
        elif sort == "pointer":
            result = case.result(ref.get("result", "")) if isinstance(ref, dict) else None
            pointed = result.resolve(list(ref.get("path", []))) if result else None
            if result is not None and result.failed:
                problems.append(f"G1: pointer {ref!r} points into a failed call; nothing resolves into it")
            elif pointed is None:
                problems.append(coded("pointer", f"G1: pointer {ref!r} does not resolve{_unresolved(result, ref)}"))
            elif kind == "fact" and not _equals(pointed, value):
                problems.append(f"G1: pointer {ref!r} holds {pointed!r}, not the fact's value {value!r}")
        elif sort == "claim":
            cited = case.claim(ref.get("id", "")) if isinstance(ref, dict) else None
            if cited is None or not case.citable(cited.id):
                problems.append(f"G1: cited claim {ref!r} is not citable")
            elif ref.get("revision") != len(cited.revisions):
                problems.append(
                    f"G1: cited claim {cited.id} is at revision {len(cited.revisions)}, not {ref.get('revision')!r}"
                )
        else:  # a forged record's reference of no §1.1 kind (a knowledge item among them)
            problems.append(f"G1: {sort!r} is no evidence kind; evidence is a message, a quote, a pointer or a claim")
    return problems


def _equals(pointed, value) -> bool:
    pointed = str(pointed) if isinstance(pointed, int) else pointed
    if pointed == value:
        return True
    return isinstance(value, list) and isinstance(pointed, str) and pointed in value


def g2_problems(kind: str | None, state: str | None, evidence: list[dict], reasons) -> list[str]:
    """G2: a fact has evidence; a judgement has reasons and evidence; nothing is established, assumed or absent without
    evidence. No state is tied to a source kind."""
    problems = []
    if not evidence and state != "recommended":
        problems.append(f"G2: a {kind or 'claim'} that is {state} rests on evidence")
    if kind == "judgement" and not (isinstance(reasons, str) and reasons.strip()):
        problems.append("G2: a judgement has reasons")
    return problems


def g4_value_problems(case: Case, data: dict, d: Definition) -> list[str]:
    """G4: type, options and item_of hold (for every element of a list), and a discovered claim keeps its type."""
    problems = []
    cid, state, value = data["claim"], data.get("state"), data.get("value")
    existing = case.claim(cid)
    if existing is not None and not existing.planned and d.type != existing.type:
        problems.append(f"G4: discovered claim {cid} keeps its first type, {existing.type}")
    if state in ("absent", "retracted"):
        return problems
    declared = d.declared
    if declared is not None and getattr(declared, "record", None):
        if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            problems.append(f"G4: {cid} holds records; its value is the list of their keys")
        return problems
    problems += _type_problems(cid, d.type, value)
    if declared is None or problems:
        return problems
    elements = value if isinstance(value, list) else [value]
    if declared.options is not None:
        for v in elements:
            if v not in declared.options:
                problems.append(f"G4: {v!r} is not one of the options of {cid}: {', '.join(declared.options)}")
    if declared.item_of is not None:
        problems += _item_of_problems(case, data, d, elements)
    return problems


def _type_problems(cid: str, type_: str | None, value) -> list[str]:
    ok = {
        "text": isinstance(value, str),
        "number": isinstance(value, str) and bool(_NUMBER.match(value)),
        "date": isinstance(value, str) and bool(_DATE.match(value)) and _real_date(value),
        "yes/no": value in ("yes", "no"),
        "list": isinstance(value, list) and all(isinstance(v, str) for v in value),
    }.get(type_ or "text", False)
    if ok:
        return []
    if (type_ or "text") != "list" and isinstance(value, list):  # the form a union schema invites (engineering notes)
        return [
            coded(
                "wrapped",
                f"G4: {cid} takes a {type_ or 'text'} value, which is one string, not a list: send "
                f"{_FORMS[type_ or 'text']}, not {value!r}",
            )
        ]
    if type_ == "list" and not isinstance(value, list):
        return [f"G4: {cid} takes a list value: a list value is an array of strings, not {value!r}"]
    return [f"G4: {value!r} is not a {type_} value, as {cid} declares"]


_FORMS = {
    "text": "one string",
    "number": 'one string, its decimal string such as "6"',
    "date": 'one string, "YYYY-MM-DD"',
    "yes/no": 'one string, "yes" or "no"',
}


def _real_date(value: str) -> bool:
    try:
        _dt.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _item_of_problems(case: Case, data: dict, d: Definition, elements: list) -> list[str]:
    """§2.4 item_of: each element is held, as G1 checks a fact's pointer, by a pointer among the claim's
    evidence into a recorded response of the named integration of its method. Whether the position pointed to denotes
    a member, or the right one, is not checked."""
    assert d.declared is not None and d.declared.item_of is not None  # called only for an item_of
    integration = d.declared.item_of.integration
    pointed = []
    for e in data.get("evidence") or []:
        ref = e.get("pointer") if isinstance(e, dict) else None
        result = case.result(ref.get("result", "")) if isinstance(ref, dict) else None
        if result is None or result.integration != integration or result.stage.partition(".")[0] != d.method:
            continue
        assert isinstance(ref, dict)  # a result was found by it
        found = result.resolve(list(ref.get("path", [])))
        if found is not None:
            pointed.append(found)
    whole = data.get("value")
    return [
        f"G4: {v!r} is held by no pointer among the evidence into a recorded result of {integration}"
        for v in elements
        if not any(_holds(found, v, whole) for found in pointed)
    ]


def _unresolved(result, ref) -> str:
    """Why a pointer does not resolve, read from the recorded response's own shape. It only explains: the pointer is
    never resolved differently, nor repaired."""
    if result is None:
        return f": there is no recorded result {ref.get('result')!r}" if isinstance(ref, dict) else ""
    path = list(ref.get("path", [])) if isinstance(ref.get("path"), list) else []
    reached: list[Any]
    response, reached = result.response, []
    for step in path:
        found = result.resolve([*reached, step])
        if found is None:
            break
        reached.append(step)
    else:
        return ""
    held = ", ".join(str(k) for k in response) if isinstance(response, dict) else type(response).__name__
    where = (
        f"resolves as far as {reached} and that part has no {path[len(reached)]!r}"
        if reached
        else f"starts with {path[0]!r}, which the response does not hold"
    )
    why = f": the recorded response {result.id} holds {held} at its top level; the path {where}"
    if isinstance(response, dict) and isinstance(response.get("path"), list):
        why += (
            f". This response carries its own path {response['path']}, so a pointer's path starts inside the "
            f"response, at one of its top-level keys, not at the material's root"
        )
    return why


def _holds(found, element, whole) -> bool:
    """A pointer holds an element as G1 holds a fact's value: it is that element, or the whole list."""
    found = str(found) if isinstance(found, int) and not isinstance(found, bool) else found
    return found == element or (isinstance(whole, list) and found == whole)


def g4_completion_problems(case: Case, method: str, stage: str) -> tuple[str, ...]:
    """G4 at completion: every record attribute is established, assumed or absent and not stale, and every item of
    a for_each target has such a record."""
    problems = []
    joined = case.method(method)
    assert joined is not None  # asked at a joined method's stage
    definition_ = joined.method.stage(stage)
    assert definition_ is not None
    for e in definition_.establish:
        if not e.record:
            continue
        holder = case.claim(f"{method}.{stage}.{e.name}")
        keys = list(holder.current.value) if holder and isinstance(holder.current.value, list) else []
        if e.for_each is not None:
            source = e.for_each.method or method
            target = case.claim(f"{source}.{e.for_each.stage}.{e.for_each.expectation}")
            items = target.current.value if target and case.citable(target.id) else []
            for item in items if isinstance(items, list) else []:
                if item not in keys:
                    problems.append(f"G4: item {item!r} of {e.for_each} has no record in {method}.{stage}.{e.name}")
        for key in keys:
            for attribute in e.record:
                cid = f"{method}.{stage}.{e.name}[{key}].{attribute.name}"
                claim = case.claim(cid)
                if claim is None or claim.current.state not in CITABLE or case.stale(cid):
                    problems.append(f"G4: record attribute {cid} is not established, assumed or absent")
    return tuple(problems)


def g7_problems(case: Case, data: dict) -> list[str]:
    """G7: a new value needs a closed question on it, closed after its previous revision, or a stated reason."""
    claim = case.claim(data["claim"])
    if claim is None:
        return []
    previous = next((r for r in reversed(claim.revisions) if r.state != "retracted"), None)
    if previous is None or (previous.value, previous.reading) == (data.get("value"), data.get("reading")):
        return []
    if isinstance(data.get("change_reason"), str) and data["change_reason"].strip():
        return []
    expectation = ".".join(claim.id.split("[")[0].split(".")[:3]) if claim.planned else None
    for q in case.questions:
        if q.closure is None or q.closure["seq"] <= previous.seq:
            continue
        if {"claim": claim.id} in q.about or (expectation and {"expectation": expectation} in q.about):
            return []
    return [f"G7: {claim.id} takes a new value, which needs a closed question on it or a stated reason"]


# --------------------------------------------------------------------------- G10 over a stored journal


def g10_journal_problems(events) -> tuple[str, ...]:
    """G10 re-checked from the journal alone (the evaluation's audit gate): every call lies
    within the integrations of the stage active at that moment; every act is held, approved by a member of its
    approving role at that moment, and run with exactly the held request."""
    from .case import Case, apply

    case = Case()
    problems = []
    for event in events:
        d = event.data
        where = f"G10 (seq {event.seq})"
        if event.kind in ("call.held", "call.recorded") and not d.get("held"):
            stage = tuple(str(d.get("stage", "")).partition(".")[::2])
            joined = case.method(stage[0])
            definition = joined.method.stage(stage[1]) if joined else None
            if case.focus != stage or definition is None or d.get("integration") not in definition.integrations:
                problems.append(f"{where}: {d.get('integration')} was reached outside the active stage's integrations")
            integration = joined.method.integration(d.get("integration", "")) if joined else None
            if event.kind == "call.recorded" and integration is not None and d.get("operation") in integration.act:
                problems.append(f"{where}: act {d.get('operation')} ran without being held for approval")
        if event.kind == "call.held":
            problems += [f"{where}: {p}" for p in _held_request_problems(case, d)]
        if event.kind == "call.approved":
            held = case.held(d.get("call", ""))
            if held is None or held.approved_by is not None:
                problems.append(f"{where}: approval of a call that is not held, or already approved")
            else:
                role = _approving_role(case, held)
                if role is None or not case.is_bound(d.get("member", ""), role, at=event.seq):
                    problems.append(f"{where}: {d.get('member')} approved without being bound to {role!r}")
        if event.kind == "call.refused":
            held = case.held(d.get("call", ""))
            if held is None or held.approved_by is not None:
                problems.append(f"{where}: refusal of a call that is not held, or already approved")
            else:
                role = _approving_role(case, held)
                if role is None or not case.is_bound(d.get("member", ""), role, at=event.seq):
                    problems.append(f"{where}: {d.get('member')} refused without being bound to {role!r}")
        if event.kind == "call.recorded" and d.get("held") and case.refused_call(d["held"]) is not None:
            problems.append(f"{where}: act {d.get('operation')} ran though its call was refused")
        elif event.kind == "call.recorded" and d.get("held"):
            held = case.held(d["held"])
            if held is None or held.approved_by is None:
                problems.append(f"{where}: act {d.get('operation')} ran without its approval")
            elif (held.integration, held.operation, held.request) != (
                d.get("integration"),
                d.get("operation"),
                d.get("request"),
            ):
                problems.append(f"{where}: the act ran with a call other than the one approved")
        apply(case, event)
    return tuple(problems)


def _approving_role(case: Case, held) -> str | None:
    """The role that approves (or refuses) a held call: its integration's `approve`."""
    joined = case.method(held.stage.partition(".")[0])
    assert joined is not None  # a call is held only in a joined method
    integration = joined.method.integration(held.integration)
    assert integration is not None  # and only through one of its integrations
    return integration.approve


# --------------------------------------------------------------------------- G9: the stamp


def _held_request_problems(case: Case, d: dict) -> list[str]:
    """Re-checked from the record alone: a held request fits the input schema its target published, as
    recorded (G8) when it was held."""
    joined = case.method(str(d.get("stage", "")).partition(".")[0])
    integration = joined.method.integration(d.get("integration", "")) if joined else None
    published = (
        case.contract(integration.system).get(d.get("operation"), {}) if integration and integration.system else {}
    )
    schema = published.get("input") if isinstance(published, dict) else None
    if not isinstance(schema, dict):
        return []
    beyond = unchecked(schema)
    if beyond:
        return [
            f"the held request could not have been checked: its target's published input schema uses "
            f"{', '.join(beyond)}"
        ]
    misfits = check(d.get("request"), schema, "request")
    return [f"the held request misfits the input schema its target publishes: {'; '.join(misfits)}"] if misfits else []


def stamp(case: Case, method: str, revision: int) -> dict:
    """G9: the deliverable's status, computed from the record of the method's claims, never from the body."""
    claims = [c for c in case.claims if c.stage[0] == method and c.current.state != "retracted"]
    unauthenticated: dict[str, Any]
    decisions, recommendations, assumptions, gaps, changes, unauthenticated = [], [], [], [], [], {}
    for c in claims:
        current = c.current
        if c.kind == "decision" and current.state == "established":
            message = next(
                (
                    e["message"]
                    for e in current.evidence
                    if "message" in e
                    and (posted := case.message(e["message"])) is not None
                    and posted.member == current.decided_by
                ),
                None,
            )
            decisions.append(
                {"claim": c.id, "value": current.value, "decided_by": current.decided_by, "message": message}
            )
        if c.kind == "decision" and current.state == "recommended":
            recommendations.append({"claim": c.id, "value": current.value})
        if current.state == "assumed":
            assumptions.append({"claim": c.id, "value": current.value, "rest_on_it": _resting_on(case, c.id)})
        if current.state == "absent" and current.reading == "unknown":
            gaps.append({"claim": c.id})
        changes += _changes_without_question(case, c)
        for e in current.evidence:
            message = case.message(e["message"]) if "message" in e else None
            if message is not None and not message.authenticated:
                unauthenticated.setdefault(message.id, {"message": message.id, "member": message.member, "claims": []})[
                    "claims"
                ].append(c.id)
    return {
        "method": method,
        "revision": revision,
        "decisions": decisions,
        "recommendations": recommendations,
        "assumptions": assumptions,
        "gaps": gaps,
        "changes_without_question": changes,
        "unauthenticated": list(unauthenticated.values()),
        "contains_none": "yes" if not decisions and not recommendations else "no",
    }


def _resting_on(case: Case, claim_id: str) -> list[str]:
    """The assumption label propagated: every current claim that rests on this one, transitively."""
    found: list[str] = []
    todo = [claim_id]
    while todo:
        target = todo.pop()
        for c in case.claims:
            if (
                c.id not in found
                and c.current.state != "retracted"
                and any(e.get("claim", {}).get("id") == target for e in c.current.evidence if "claim" in e)
            ):
                found.append(c.id)
                todo.append(c.id)
    return sorted(found)


def _changes_without_question(case: Case, claim) -> list[dict]:
    """Revisions that changed the value or reading on a stated reason, with no closed question on the claim closed
    between the previous revision and this one."""
    out = []
    expectation = ".".join(claim.id.split("[")[0].split(".")[:3]) if claim.planned else None
    previous = None
    for revision in claim.revisions:
        if revision.state == "retracted":
            continue
        if previous is not None and (previous.value, previous.reading) != (revision.value, revision.reading):
            questioned = any(
                q.closure
                and previous.seq < q.closure["seq"] < revision.seq
                and ({"claim": claim.id} in q.about or (expectation and {"expectation": expectation} in q.about))
                for q in case.questions
            )
            if not questioned:
                out.append({"claim": claim.id, "revision": revision.revision, "reason": revision.change_reason})
        previous = revision
    return out
