"""§4 Dynamic semantics: commands, checked, become events, or are refused with every reason (E4).

Two kinds of command reach the engine:

- **Host acts**, from people through the host: open the case, join a method, bind and unbind members, hand the case
  over, post a message, add a document, confirm a stage.
- **Agent actions** (E4): establish, retract, ask, propose, read, call, complete, focus, deliver.

Each command is checked against the shape rules (§1.2–§1.4), the scope (E5) and the guards built so far (G3, G5,
G6, G10's scope half). The checks collect every reason before refusing. Identifiers derive from the journal position
the event will take, so a replay reproduces them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import actions, stages
from .case import AGENT, Case, apply, claim_id, fold, transition_problems
from .folders import Folder, MemoryFolder
from .guards import claim_problems, deciders, g4_completion_problems, g6_problems, stamp
from .journal import Event, Journal, normalise
from .ports import CallFailed, Clock, Store, Target
from .reasons import coded
from .statics import validate
from .syntax import NAME, folder_hash


@dataclass(frozen=True)
class Outcome:
    ok: bool
    reasons: tuple[str, ...] = ()
    value: Any = None
    events: tuple[Event, ...] = ()


#: G8: the record names the agent "agent" for its acts and replies, so attribution stays unambiguous by construction.
_RESERVED = (
    f"§1.1, G8: {AGENT!r} is the agent's name in the record; no member opens, holds, is bound to or speaks "
    f"in a case under it"
)


def _invoke(target, operation: str, request) -> tuple[dict, str | None]:
    """Call a target and shape what the journal records: {response}, or {failed: "yes", error} when the target
    signals a failed call (§1.1). The second item is a reason the call cannot be recorded at all."""
    try:
        response = target.call(operation, request)
    except CallFailed as failure:
        return {"failed": "yes", "error": str(failure) or "the call failed"}, None
    try:
        normalise(response)
    except TypeError as error:
        return {}, f"§1.1: the target's response cannot be recorded: {error}"
    return {"response": response}, None


def refused(*reasons: str) -> Outcome:
    return Outcome(False, tuple(reasons))


#: E4: the actions, their argument schemas and the check against them live in kernel.actions.
ACTIONS = actions.NAMES


class Engine:
    def __init__(self, store: Store, clock: Clock, targets: Mapping[str, Target] | None = None):
        self.journal = Journal(store)
        self.clock = clock
        self.targets = dict(targets or {})
        self.case: Case = fold(self.journal.events())

    # ------------------------------------------------------------------ plumbing

    @property
    def next_seq(self) -> int:
        return self.journal.head + 1

    def _append(self, kind: str, data: dict) -> Event:
        event = self.journal.append(kind, self.clock.now(), data)
        apply(self.case, event)
        return event

    def _ok(self, kind: str, data: dict, value: Any = None) -> Outcome:
        return Outcome(True, (), value, (self._append(kind, data),))

    def _roles(self) -> set[str]:
        return {"user"} | {r for j in self.case.methods for r in j.method.role_names}

    def _is_admin(self, member: str) -> bool:
        return self.case.admin() == member

    # ------------------------------------------------------------------ host acts

    def open_case(self, member: str) -> Outcome:
        if self.case.admin() is not None:
            return refused("§1.1: the case is already open")
        if member == AGENT:
            return refused(_RESERVED)
        return self._ok("case.opened", {"admin": member})

    def join(self, member: str, folder: Folder) -> Outcome:
        """§1.4: a method joins a case by an act of the case admin, which the journal records."""
        reasons = [] if self._is_admin(member) else [f"§1.4: only the case admin joins methods; {member} is not"]
        files = {rel: (folder.read_bytes(rel) or b"").decode("utf-8") for rel in sorted(folder.files())}
        library = {j.name: j.method for j in self.case.methods}
        result = validate(MemoryFolder(files), uses=library)
        reasons += [f"§3: {v}" for v in result.violations]
        if result.method is not None and self.case.method(result.method.name or "") is not None:
            reasons.append(f"§1.4: method {result.method.name} has already joined the case")
        records = [] if reasons else self._contract_records(result.method, reasons)
        if reasons:
            return refused(*reasons)
        assert result.method is not None  # no violation: validate returned the method
        outcome = self._ok(
            "method.joined",
            {"method": result.method.name, "hash": folder_hash(MemoryFolder(files)), "files": files, "by": member},
        )
        events = [*outcome.events, *(self._append("contract.recorded", data) for data in records)]
        return Outcome(True, (), None, tuple(events))

    def _contract_records(self, method, reasons: list[str]) -> list[dict]:
        """G8: the contracts each bound target of a joining method publishes, recorded with its version, once per
        system and version. They pass unchanged (§3 rule 9), journaled as their JSON text (key order kept, non-ASCII
        escaped), since canon 1 admits no booleans and JSON schemas carry them (additionalProperties: false)."""
        records: list[dict] = []
        for integration in method.integrations:
            target = self.targets.get(integration.system) if integration.system else None
            if (
                target is None
                or self._contract_recorded(integration.system, target)
                or any(r["system"] == integration.system for r in records)
            ):
                continue
            published = target.contracts()
            try:
                text = json.dumps(published, allow_nan=False)
            except (TypeError, ValueError):
                text = None
            if (
                text is None
                or not isinstance(published, dict)
                or not all(isinstance(c, dict) for c in published.values())
            ):
                reasons.append(
                    f"§3 rule 9: the target bound to {integration.system} publishes contracts that are "
                    f"not {{operation: contract}} as JSON"
                )
                continue
            records.append(
                {"system": integration.system, "target": target.name, "version": target.version, "contracts": text}
            )
        return records

    def _contract_recorded(self, system: str, target: Target) -> bool:
        return any(
            e.kind == "contract.recorded"
            and e.data["system"] == system
            and e.data["target"] == target.name
            and e.data["version"] == target.version
            for e in self.journal.events()
        )

    def bind(self, by: str, member: str, role: str) -> Outcome:
        reasons = self._binding_reasons(by, role)
        if member == AGENT:
            reasons.append(_RESERVED)
        if self.case.is_bound(member, role):
            reasons.append(f"§1.1: {member} is already bound to {role}")
        return refused(*reasons) if reasons else self._ok("member.bound", {"member": member, "role": role, "by": by})

    def unbind(self, by: str, member: str, role: str) -> Outcome:
        reasons = self._binding_reasons(by, role)
        if not self.case.is_bound(member, role):
            reasons.append(f"§1.1: {member} is not bound to {role}")
        return refused(*reasons) if reasons else self._ok("member.unbound", {"member": member, "role": role, "by": by})

    def _binding_reasons(self, by: str, role: str) -> list[str]:
        reasons = [] if self._is_admin(by) else [f"§1.1: only the case admin binds members; {by} is not"]
        if role not in self._roles():
            reasons.append(f"§1.1: role {role!r} is no role of the case")
        return reasons

    def hand_over(self, by: str, to: str) -> Outcome:
        if not self._is_admin(by):
            return refused(f"§1.1: only the case admin hands the case over; {by} is not")
        if to == AGENT:
            return refused(_RESERVED)
        return self._ok("case.handed_over", {"to": to, "by": by})

    def reply(self, text: str) -> Outcome:
        """The agent's reply, journaled as a message. It is never a member's message (G1)."""
        if not text.strip():
            return refused("§1.1: an empty reply is not recorded")
        message = f"msg{self.next_seq}"
        return self._ok("message.posted", {"message": message, "agent": "yes", "text": text}, message)

    def post(self, member: str, text: str, *, authenticated: bool = True) -> Outcome:
        if member == AGENT:
            return refused(_RESERVED)
        message = f"msg{self.next_seq}"
        data = {"message": message, "member": member, "text": text}
        if not authenticated:
            data["authenticated"] = "no"
        return self._ok("message.posted", data, message)

    def add_document(self, member: str, name: str, text: str) -> Outcome:
        reasons = []
        if not self.case.roles_of(member):
            reasons.append(f"§1.1: a document is material a member brings; {member} is bound to no role")
        if not name:
            reasons.append("§1.1: a document has a name")
        return (
            refused(*reasons) if reasons else self._ok("document.added", {"document": name, "text": text, "by": member})
        )

    def confirm(self, member: str, stage_ref: str) -> Outcome:
        """The confirmer confirms the presented claim set; this ratifies the stage's proposed answers (§1.3), and
        moves the focus by rule 2 if the stage is the active one."""
        key = _stage_key(stage_ref)
        joined = self.case.method(key[0]) if key else None
        definition = joined.method.stage(key[1]) if joined and key else None
        if key is None or definition is None:
            return refused(f"§1.4: there is no stage {stage_ref}")
        reasons = []
        presented = self.case.presented(key)
        last_change = max((r.seq for c in self.case.claims_of(key) for r in c.revisions), default=0)
        if presented is None:
            reasons.append(f"G6: {stage_ref} has not been presented to its confirmer")
        elif presented < last_change:
            reasons.append(f"G6: {stage_ref} changed after it was presented; complete it again")
        if not self.case.is_bound(member, definition.confirm):
            reasons.append(f"G6: {member} is not bound to {definition.confirm!r}, the role that confirms {stage_ref}")
        reasons += g6_problems(self.case, *key, presenting=True)
        reasons += g4_completion_problems(self.case, *key)
        if reasons:
            return refused(*reasons)
        claims = {c.id: len(c.revisions) for c in self.case.claims_of(key)}
        events = [self._append("stage.confirmed", {"stage": stage_ref, "member": member, "claims": claims})]
        for question in self.case.questions_of(key):
            if question.state == "answer proposed":
                events.append(
                    self._append(
                        "question.closed",
                        {"question": question.id, "basis": {"confirmation": events[0].seq}, "by": "engine"},
                    )
                )
        if self.case.focus == key:
            following = stages.next_open(self.case, key[0])
            events.append(
                self._append("focus.changed", {"stage": f"{key[0]}.{following}" if following else None, "by": "engine"})
            )
        return Outcome(True, (), None, tuple(events))

    def decline(self, member: str, stage_ref: str, reason: str | None = None) -> Outcome:
        """§1.5, G6: the confirmer declines the presented stage, with an optional reason. A decline confirms nothing
        and withdraws the presentation; the agent presents the stage again when it is ready."""
        key = _stage_key(stage_ref)
        joined = self.case.method(key[0]) if key else None
        definition = joined.method.stage(key[1]) if joined and key else None
        if key is None or definition is None:
            return refused(f"§1.4: there is no stage {stage_ref}")
        reasons = []
        if self.case.presented(key) is None:
            reasons.append(f"G6: {stage_ref} has not been presented to its confirmer")
        if not self.case.is_bound(member, definition.confirm):
            reasons.append(f"G6: {member} is not bound to {definition.confirm!r}, the role that confirms {stage_ref}")
        if reason is not None and not (isinstance(reason, str) and reason.strip()):
            reasons.append("§1.5: a decline's reason, when given, is text")
        if reasons:
            return refused(*reasons)
        data = {"stage": stage_ref, "member": member, **({"reason": reason} if reason is not None else {})}
        return Outcome(True, (), None, (self._append("stage.declined", data),))

    def refuse(self, member: str, call: str, reason: str | None = None) -> Outcome:
        """§1.5, G10: a member of the approving role refuses that exact held call, with an optional reason. A
        refused call never runs and is no longer held; asking again is a new call."""
        held = self.case.held(call)
        if held is None:
            return refused(f"G10: there is no held call {call!r}")
        method, _, _ = held.stage.partition(".")
        joined = self.case.method(method)
        assert joined is not None  # a call is held only in a joined method
        integration = joined.method.integration(held.integration)
        assert integration is not None  # and only through one of its integrations
        reasons = []
        if held.approved_by is not None:
            reasons.append(f"G10: call {call} was already approved by {held.approved_by}")
        if integration.approve is None or not self.case.is_bound(member, integration.approve):
            reasons.append(
                f"G10: {member} is not bound to {integration.approve!r}, the role that approves "
                f"{held.integration}.{held.operation}"
            )
        if reason is not None and not (isinstance(reason, str) and reason.strip()):
            reasons.append("§1.5: a refusal's reason, when given, is text")
        if reasons:
            return refused(*reasons)
        data = {"call": call, "member": member, **({"reason": reason} if reason is not None else {})}
        return Outcome(True, (), None, (self._append("call.refused", data),))

    def approve(self, member: str, call: str) -> Outcome:
        """G10: a member of the approving role approves that exact held call; the engine then runs its recorded
        request, unchanged, and records the result against the held call."""
        held = self.case.held(call)
        if held is None:
            return refused(f"G10: there is no held call {call!r}")
        method, _, _ = held.stage.partition(".")
        joined = self.case.method(method)
        assert joined is not None  # a call is held only in a joined method
        integration = joined.method.integration(held.integration)
        assert integration is not None  # and only through one of its integrations
        reasons = []
        if held.approved_by is not None:
            reasons.append(f"G10: call {call} was already approved by {held.approved_by}")
        if integration.approve is None or not self.case.is_bound(member, integration.approve):
            reasons.append(
                f"G10: {member} is not bound to {integration.approve!r}, the role that approves "
                f"{held.integration}.{held.operation}"
            )
        target = self.targets.get(integration.system) if integration.system else None
        if target is None or held.operation not in target.operations():
            reasons.append(f"§3 rule 9: no bound target offers {integration.system}.{held.operation}")
        if reasons or target is None:
            return refused(*reasons)
        events = [self._append("call.approved", {"call": call, "member": member})]
        outcome, problem = _invoke(target, held.operation, held.request)
        if problem:
            return Outcome(False, (problem,), None, tuple(events))
        result = f"r{self.next_seq}"
        events.append(
            self._append(
                "call.recorded",
                {
                    "result": result,
                    "stage": held.stage,
                    "integration": held.integration,
                    "operation": held.operation,
                    "request": held.request,
                    **outcome,
                    "target": target.name,
                    "target_version": target.version,
                    "held": call,
                },
            )
        )
        return Outcome(True, (), {"result": result, **outcome}, tuple(events))

    # ------------------------------------------------------------------ agent actions (E4)

    def act(self, action: str, args: Any) -> Outcome:
        reasons = actions.problems(action, args, self.case)
        if reasons:
            return refused(*reasons)
        try:
            normalise(args)
        except TypeError as error:
            return refused(coded("shape", f"E4: {action}: {error}"))
        operation = actions.operations(self.case).get(action)
        if operation is not None:
            return self._operation(operation, args)
        return getattr(self, f"_{action}")(args)

    def _active(self, reasons: list[str], what: str) -> tuple[str, str] | None:
        if self.case.focus is None:
            reasons.append(f"§1.4 rule 4: {what} only in the active stage, and no stage is active")
        return self.case.focus

    def _establish(self, a: dict) -> Outcome:
        reasons: list[str] = []
        subject, cid = self._subject(a, reasons)
        if subject is None:
            return refused(*reasons)
        stage = (subject["method"], subject["stage"]) if "expectation" in subject else _stage_key(subject["stage"])
        assert stage is not None  # a subject names a stage of the case
        if self.case.focus != stage:
            reasons.append(f"§1.4 rule 4: claim {cid} belongs to {'.'.join(stage)}, which is not the active stage")
        data = {
            "claim": cid,
            "subject": subject,
            "state": a["state"],
            "value": a.get("value"),
            "evidence": a["evidence"],
            "by": "agent",
        }
        for key in ("reading", "reasons", "change_reason"):
            if key in a:
                data[key] = a[key]
        shape = transition_problems(self.case, "claim.established", data)
        reasons += shape
        kind, role = self._kind_and_role(subject)
        if kind == "decision" and a["state"] in ("established", "absent"):
            found = deciders(self.case, role, a["evidence"])
            if found:
                data["decided_by"] = found[-1]
        if not shape:
            reasons += claim_problems(self.case, data)
        return refused(*reasons) if reasons else self._ok("claim.established", data, cid)

    def _subject(self, a: dict, reasons: list[str]) -> tuple[dict | None, str | None]:
        if "expectation" in a:
            parts = a["expectation"].split(".")
            if len(parts) != 3:
                reasons.append(coded("shape", "E4: expectation is <method>.<stage>.<expectation>"))
                return None, None
            subject = dict(zip(("method", "stage", "expectation"), parts))
            if ("record" in a) != ("attribute" in a):
                reasons.append(self._record_shape(a["expectation"], a.get("attribute")))
                return None, None
            if "record" in a:
                subject.update(record=a["record"], attribute=a["attribute"])
            return subject, claim_id(subject)
        if "claim" in a:
            claim = self.case.claim(a["claim"])
            if claim is None:
                reasons.append(coded("handle", f"E4: there is no claim {a['claim']!r}"))
                return None, None
            if claim.planned:
                subject = {
                    "method": claim.stage[0],
                    "stage": claim.stage[1],
                    "expectation": claim.id.split(".")[2].split("[")[0],
                }
                if claim.record is not None:
                    subject.update(record=claim.record, attribute=claim.attribute)
                return subject, claim.id
            return {
                "stage": ".".join(claim.stage),
                "description": claim.description,
                "kind": claim.kind,
                "type": claim.type,
            }, claim.id
        focus = self.case.focus
        if focus is None:
            reasons.append("§1.4 rule 4: a new claim is created only in the active stage, and no stage is active")
            return None, None
        if "record" in a or "attribute" in a:
            stage = self._stage(focus)
            holders = [f"{focus[0]}.{focus[1]}.{e.name}" for e in stage.establish if e.record]
            reasons.append(
                coded(
                    "shape",
                    "E4: a record attribute names its expectation: {expectation: <one of "
                    f"{', '.join(holders) or 'none in this stage'}>, record: <item id>, "
                    f"attribute: <name>}}",
                )
            )
            return None, None
        subject = {
            "stage": ".".join(focus),
            "description": a.get("description"),
            "kind": a.get("kind"),
            "type": a.get("type", "text"),
        }
        return subject, f"c{self.next_seq}"

    def _record_shape(self, ref: str, attribute: str | None) -> str:
        """An actionable refusal for a misaddressed record claim, its names derived from the method being run."""
        method, stage, name = ref.split(".")
        joined = self.case.method(method)
        definition = joined.method.stage(stage) if joined else None
        expectation = definition.expectation(name) if definition else None
        names = ", ".join(a.name for a in expectation.record or ()) if expectation and expectation.record else None
        if names is None:
            return coded("shape", f"E4: {ref} holds no records; name it by expectation alone")
        if attribute is None:
            return coded(
                "shape",
                f"E4: each attribute of a record is its own claim: {{expectation: {ref}, "
                f"record: <item id>, attribute: one of {names}}}",
            )
        return coded(
            "shape",
            f"E4: a record attribute needs its record: {{expectation: {ref}, record: <item id>, "
            f"attribute: {attribute}}}",
        )

    def _kind_and_role(self, subject: dict) -> tuple[str | None, str]:
        if "expectation" in subject:
            joined = self.case.method(subject["method"])
            stage = joined.method.stage(subject["stage"]) if joined else None
            expectation = stage.expectation(subject["expectation"]) if stage else None
            target = expectation.attribute(subject["attribute"]) if expectation and "record" in subject else expectation
            return (target.kind, target.by or "user") if target else (None, "user")
        return subject.get("kind"), "user"

    def _retract(self, a: dict) -> Outcome:
        reasons = list(transition_problems(self.case, "claim.retracted", {**a, "by": "agent"}))
        claim = self.case.claim(a["claim"])
        if claim is not None and self.case.focus != claim.stage:
            reasons.append(
                f"§1.4 rule 4: claim {claim.id} belongs to {'.'.join(claim.stage)}, which is not the active stage"
            )
        return refused(*reasons) if reasons else self._ok("claim.retracted", {**a, "by": "agent"})

    def _ask(self, a: dict) -> Outcome:
        reasons: list[str] = []
        focus = self._active(reasons, "a new question is raised")
        if focus is None:
            return refused(*reasons)
        question = f"q{self.next_seq}"
        data = {
            "question": question,
            "stage": ".".join(focus),
            "owner": a["owner"],
            "about": a["about"],
            "text": a["text"],
            "by": "agent",
        }
        reasons += transition_problems(self.case, "question.raised", data)
        return refused(*reasons) if reasons else self._ok("question.raised", data, question)

    def _propose(self, a: dict) -> Outcome:
        """§1.3: a basis that is a message of a member of the owning role closes the question at once; any other
        basis leaves the answer proposed. Recorded whatever the focus (rule 5)."""
        reasons = list(transition_problems(self.case, "question.proposed", a))
        question = self.case.question(a["question"])
        closing = None
        for evidence in a["basis"]:
            if not (isinstance(evidence, dict) and len(evidence) == 1):
                reasons.append(coded("shape", "E4: each basis item is one evidence reference"))
                continue
            if "message" in evidence:
                message = self.case.message(evidence["message"])
                if message is None:
                    reasons.append(coded("handle", f"E4: there is no message {evidence['message']!r}"))
                elif (
                    question
                    and closing is None
                    and not message.agent
                    and self.case.is_bound(message.member, question.owner, at=message.seq)
                ):
                    closing = message.id
        if not a["basis"]:
            reasons.append("§1.3: an answer is proposed on a basis")
        if reasons:
            return refused(*reasons)
        if closing is not None:
            return self._ok(
                "question.closed",
                {"question": a["question"], "basis": {"message": closing}, "answer": a["answer"], "by": "agent"},
                "closed",
            )
        return self._ok("question.proposed", {**a, "by": "agent"}, "answer proposed")

    def _read(self, a: dict) -> Outcome:
        named = [k for k in ("document", "message", "result") if k in a]
        if len(named) != 1:
            return refused(coded("shape", "E4: read takes exactly one of a document, a message or a recorded result"))
        if "message" in a:  # case material, outside E5
            message = self.case.message(a["message"])
            if message is None:
                return refused(coded("handle", f"E4: there is no message {a['message']!r}"))
            return Outcome(True, (), {"message": message.id, "author": message.member, "text": message.text})
        if "result" in a:
            result = self.case.result(a["result"])
            if result is None:
                return refused(coded("handle", f"E4: there is no recorded result {a['result']!r}"))
            shown = {"failed": "yes", "error": result.error} if result.failed else {"response": result.response}
            return Outcome(
                True,
                (),
                {
                    "result": result.id,
                    "integration": result.integration,
                    "operation": result.operation,
                    "request": result.request,
                    **shown,
                },
            )
        if "document" in a:
            document = self.case.document(a["document"])
            if document is None:
                return refused(coded("handle", f"E4: there is no document {a['document']!r}"))
            version = a.get("version", document.latest.version)
            chosen = next((v for v in document.versions if v.version == version), None)
            if chosen is None:
                return refused(coded("handle", f"E4: document {a['document']!r} has no version {version}"))
            return Outcome(True, (), {"document": document.name, "version": chosen.version, "text": chosen.text})
        raise AssertionError("read names exactly one of a document, a message or a recorded result")

    def _stage(self, key: tuple[str, str]):
        joined = self.case.method(key[0])
        assert joined is not None  # the key is the case's focus, or a held call's stage: its method joined
        return joined.method.stage(key[1])

    def _operation(self, operation: actions.Operation, request: dict) -> Outcome:
        """E4's call of one declared operation (its own tool). The request has already been checked against the
        input schema its target publishes, so a misfit never reaches here, nor the target."""
        reasons: list[str] = []
        focus = self._active(reasons, "an integration is called")
        if focus is None:
            return refused(*reasons)
        stage = self._stage(focus)
        ref = f"{operation.method}.{operation.integration}"
        if operation.method != focus[0] or operation.integration not in stage.integrations:
            reasons.append(f"E5: {ref} is not an integration of the active stage {'.'.join(focus)}")
        joined = self.case.method(operation.method)
        assert joined is not None  # an operation tool is offered only for a joined method
        integration = joined.method.integration(operation.integration)
        assert integration is not None  # and only for one of its integrations
        target = self.targets.get(integration.system) if integration.system else None
        if target is None or operation.operation not in target.operations():
            reasons.append(f"§3 rule 9: no bound target offers {integration.system}.{operation.operation}")
        if reasons or target is None:
            return refused(*reasons)
        if operation.kind == "act":
            held = f"h{self.next_seq}"
            data = {
                "call": held,
                "stage": ".".join(focus),
                "integration": operation.integration,
                "operation": operation.operation,
                "request": request,
                "by": "agent",
            }
            return self._ok("call.held", data, {"held": held, "approve": integration.approve})
        outcome, problem = _invoke(target, operation.operation, request)
        if problem:
            return refused(problem)
        result = f"r{self.next_seq}"
        data = {
            "result": result,
            "stage": ".".join(focus),
            "integration": operation.integration,
            "operation": operation.operation,
            "request": request,
            **outcome,
            "target": target.name,
            "target_version": target.version,
        }
        return self._ok("call.recorded", data, {"result": result, **outcome})

    def _complete(self, a: dict) -> Outcome:
        reasons: list[str] = []
        focus = self._active(reasons, "a stage is completed")
        if focus is None:
            return refused(*reasons)
        reasons += g6_problems(self.case, *focus, presenting=True)
        reasons += g4_completion_problems(self.case, *focus)
        return refused(*reasons) if reasons else self._ok("stage.presented", {"stage": ".".join(focus), "by": "agent"})

    def _focus(self, a: dict) -> Outcome:
        key = _stage_key(a["stage"])
        if key is None:
            return refused(coded("shape", "E4: focus takes <method>.<stage>"))
        problems = stages.focus_problems(self.case, *key)
        return refused(*problems) if problems else self._ok("focus.changed", {"stage": a["stage"], "by": "agent"})

    def _deliver(self, a: dict) -> Outcome:
        method = a.get("method") or (self.case.focus[0] if self.case.focus else None)
        if method is None and len(self.case.methods) == 1:
            method = self.case.methods[0].name
        if method is None or self.case.method(method) is None:
            return refused(coded("shape", "E4: deliver names a method of the case"))
        reasons = list(stages.deliver_problems(self.case, method))
        joined = self.case.method(method)
        assert joined is not None  # checked just above
        declared = [name for name, _ in joined.method.deliver]
        if sorted(a["parts"]) != sorted(declared):
            reasons.append(f"§2.1: the deliverable of {method} has exactly the parts {', '.join(declared) or 'none'}")
        for name, body in a["parts"].items():
            if not (isinstance(body, str) and body.strip()):
                reasons.append(f"§4: the agent writes part {name!r}; it is empty")
        if reasons:
            return refused(*reasons)
        revision = len(self.case.deliveries(method)) + 1
        data = {
            "method": method,
            "revision": revision,
            "parts": a["parts"],
            "stamp": stamp(self.case, method, revision),
            "by": "agent",
        }
        return self._ok("delivery", data, {"revision": revision})


def _stage_key(ref: Any) -> tuple[str, str] | None:
    if not isinstance(ref, str):
        return None
    parts = ref.split(".")
    return (parts[0], parts[1]) if len(parts) == 2 and all(NAME.match(p) for p in parts) else None
