"""§1.5 The agent envelope: exactly E1–E6, rendered from the case's state.

**Rendering order, an invariant the tests pin.** Stable parts come first, so a provider's prefix cache holds:

1. the tools (E4): the base actions and one tool per declared operation, constant per case (they change only when a
   method joins);
2. system block 0: the preamble, a constant;
3. system block 1: the map of every joined method (E1: purpose, guidance, roles, stage goals). It changes only when a
   method joins;
4. system block 2: the active stage in full (E2): each integration's operations with its target's contract. It
   changes only when the focus moves;
5. the messages: the changing tail. The first holds the state (E3, together with E1's stage states as progress)
   and the speaker's message.

No clock appears before the tail. The tail renders the time to the minute.
"""

from __future__ import annotations

import json

from . import actions, stages
from .case import Case, Message
from .conversation import ModelRequest, ToolSpec, Turn

PREAMBLE = """You carry out a method with the members of a case. The method map and the active stage follow; the
case's state comes with each message. You act only through the tools. The engine checks every action and refuses it,
with every reason, if it would break one of the engine's rules (its guards).

Evidence is a list of references, each one of:
  {"message": <message id>}
  {"quote": {"document": <name>, "version": <n>, "passage": <exact text>}}
  {"pointer": {"result": <result id>, "path": [<key or [n]>, ...]}}
  {"claim": {"id": <claim id>, "revision": <n>}}"""

DESCRIPTIONS = {
    "establish": "Establish a claim as established, recommended, assumed, or absent with its reading (none or "
    "unknown). Name a planned claim by expectation (<method>.<stage>.<expectation>), an existing claim "
    "by claim, or describe a discovered claim with description, kind and type. An expectation with a "
    "record: each attribute of a record is its own claim, named by expectation, record (the id of the "
    "item the record covers) and attribute, with its own evidence and state; the expectation itself is "
    "established with the list of its record keys as its value. A value takes its type's form: text "
    'a string; number its decimal string, e.g. "6", never a JSON number; date "YYYY-MM-DD"; yes/no '
    '"yes" or "no"; list an array of strings.',
    "retract": "Retract a claim, with a reason.",
    "ask": "Ask a question of a role, about claims or expectations of the active stage: about is a list of "
    '{"expectation": <ref>} or {"claim": <id>}.',
    "propose": "Propose an answer to a question, on a basis of evidence.",
    "read": "Read exactly one of: a document (by name, and optionally version); a message by its id; or a recorded "
    "integration result by its id, giving its response. The state lists the documents, the messages and the "
    "recorded results.",
    "complete": "Complete the active stage, presenting it to its confirmer.",
    "focus": "Focus a stage: <method>.<stage>.",
    "deliver": "Deliver a method's deliverable once the method is done: parts maps each declared part to the body "
    "you write. The engine adds the stamp.",
}

#: Verbatim from E2: on every operation tool, and on every contract E2 shows.
GOVERNS = "where it and the method's guidance differ, the guidance governs"


def tools(case: Case | None = None) -> tuple[ToolSpec, ...]:
    """E4's tools, with the argument schemas the engine itself checks (kernel.actions). They change only when a method
    joins (deliver's parts are its declared parts)."""
    schemas = actions.schemas(case)
    base = tuple(ToolSpec(name, DESCRIPTIONS[name], _describe(name, schemas[name])) for name in actions.NAMES)
    return base + tuple(
        ToolSpec(name, _operation_description(operation), schemas[name])
        for name, operation in actions.operations(case).items()
    )


def _describe(name: str, schema: dict) -> dict:
    if name == "establish":
        schema["properties"]["record"]["description"] = "the record's key: the id of the item the record covers"
        schema["properties"]["attribute"]["description"] = "the record's attribute this claim is"
    return schema


def _operation_description(operation: actions.Operation) -> str:
    """E4's call of one declared operation: its arguments are the request itself. The target's own description is
    quoted unchanged and marked as the target's."""
    ref = f"{operation.method}.{operation.integration}.{operation.operation}"
    effect = (
        "its result is recorded and listed in the state"
        if operation.kind == "read"
        else f"an act: it is held until {operation.approve} approves it, and its result is then recorded"
    )
    own = operation.contract.get("description")
    quoted = (
        f" Quoted unchanged, the target's own description: {own}"
        if isinstance(own, str) and own
        else " The target publishes no description."
    )
    return (
        f"Call {ref}, an operation of the system integration {operation.integration} of method "
        f"{operation.method}, while a stage that lists {operation.integration} is active; {effect}. The "
        f"arguments are the request.{quoted} Its contract is the target's own; {GOVERNS}."
    )


def request(case: Case, *, speaker: str, message: Message | None, now: str, arrival=None, answer=None) -> ModelRequest:
    return ModelRequest(
        system=(PREAMBLE, render_map(case), render_active(case)),
        tools=tools(case),
        messages=(
            Turn("user", render_state(case, speaker=speaker, message=message, now=now, arrival=arrival, answer=answer)),
        ),
    )


# --------------------------------------------------------------------------- E1 and E2


def render_map(case: Case) -> str:
    lines = ["# Map"]
    for joined in case.methods:
        m = joined.method
        lines.append(f"method {m.name}")
        lines.append(f"purpose: {m.purpose.value if m.purpose else ''}")
        if m.guidance:
            lines.append(f"guidance: {m.guidance.value}")
        if m.uses:
            lines.append(f"uses: {', '.join(m.uses)}")
        lines.append("roles:")
        lines.append("  role user")
        for role, text in m.roles:
            lines.append(f"  role {role}: {text.value if text else ''}")
        lines.append("stages, in method order:")
        for stage in m.stages:
            after = f"after {', '.join(stage.after)}; " if stage.after else ""
            lines.append(f"  stage {m.name}.{stage.name} ({after}confirm {stage.confirm}) goal: {_text(stage.goal)}")
        for part, text in m.deliver:
            lines.append(f"deliver {part}: {_text(text)}")
    return "\n".join(lines)


def render_active(case: Case) -> str:
    if case.focus is None:
        return "# Active stage\nno stage is active"
    joined = case.method(case.focus[0])
    assert joined is not None  # the focus is a stage of a joined method
    m, stage = joined.method, joined.method.stage(case.focus[1])
    assert stage is not None
    lines = [f"# Active stage\nactive stage {m.name}.{stage.name}", f"goal: {_text(stage.goal)}"]
    if stage.guidance:
        lines.append(f"guidance: {stage.guidance.value}")
    lines.append("integrations: " + (", ".join(_integration(m, name) for name in stage.integrations) or "none"))
    for name in stage.integrations:
        lines += _operations(case, m, name)
    lines.append("establish:")
    for e in stage.establish:
        lines.append(f"  {m.name}.{stage.name}.{_expectation(e)}")
        for a in e.record or ():
            lines.append(f"    attribute {_expectation(a)}")
    return "\n".join(lines)


def _integration(method, name: str) -> str:
    i = method.integration(name)
    parts = []
    if i.read:
        parts.append(f"read {', '.join(i.read)}")
    if i.act:
        parts.append(f"act {', '.join(i.act)}, approved by {i.approve}")
    return f"{name} (system: {'; '.join(parts)})"


def _operations(case: Case, method, name: str) -> list[str]:
    """E2: each declared operation of a system integration, with its target's published contract shown
    unchanged and marked as the target's own; the method's guidance governs where they differ."""
    integration = method.integration(name)
    if integration is None or integration.system is None:
        return []
    contracts = case.contract(integration.system)
    tools = {(o.method, o.integration, o.operation): o.name for o in actions.operations(case).values()}
    lines = []
    for kind, names in (("read", integration.read), ("act", integration.act)):
        for operation in names:
            tool = tools[(method.name, name, operation)]
            lines.append(f"  operation {method.name}.{name}.{operation} ({kind}; tool {tool})")
            contract = contracts.get(operation)
            if not isinstance(contract, dict):
                lines.append("    its target publishes no contract")
                continue
            lines.append(f"    (the target's own contract, unchanged; {GOVERNS})")
            if "description" in contract:
                lines.append(f"    description: {contract['description']}")
            for part in ("input", "output"):
                if part in contract:
                    lines.append(f"    {part}: {json.dumps(contract[part], ensure_ascii=False)}")
    return lines


def _expectation(e) -> str:
    constraints = [f"type {e.type}"]
    if e.options:
        constraints.append(f"options {', '.join(e.options)}")
    if e.item_of:
        constraints.append(
            f"item_of {e.item_of.integration}: each element held by a pointer among the evidence into "
            f"a recorded result of {e.item_of.integration}"
        )
    if getattr(e, "for_each", None):
        constraints.append(f"for_each {e.for_each}")
    if e.by:
        constraints.append(f"by {e.by}")
    if getattr(e, "record", None):
        scope = f"one record per item of {e.for_each}" if e.for_each else "records keyed as you choose"
        constraints.append(
            f"{scope}: each attribute is its own claim {{record: <item id>, attribute: <name>}}; "
            f"the value is the list of record keys"
        )
    line = f"{e.name}: {e.kind} {_text(e.description)} ({'; '.join(constraints)})"
    if e.guidance:
        line += f" guidance: {e.guidance.value}"
    return line


def _text(text) -> str:
    return text.value if text else ""


# --------------------------------------------------------------------------- E3 (the tail)


def render_state(case: Case, *, speaker: str, message: Message | None, now: str, arrival=None, answer=None) -> str:
    roles = ", ".join(case.roles_of(speaker)) or "no role"
    lines = ["# State", f"time: {now[:16]}Z", f"speaking: {speaker} ({roles})"]
    if message is not None:
        lines.append(f"message {message.id} from {message.member}: {message.text}")
    if arrival is not None:
        name, version, member = arrival
        lines.append(f"document {name} v{version} brought by {member}")
    if answer is not None:
        lines.append(_answer(answer))
    lines.append("progress:")
    for p in stages.progress(case):
        waits = f" waits on {', '.join(p.waits_on)}" if p.waits_on else ""
        lines.append(f"  {'.'.join(p.stage)}: {p.state}{waits}")
    if case.focus is not None:
        lines.append(f"claims of the active stage {'.'.join(case.focus)}:")
        for claim in case.claims_of(case.focus):
            lines.append(f"  {_claim(case, claim)}")
    lines.append("citable claims of the case:")
    for claim in case.claims:
        if case.citable(claim.id):
            lines.append(
                f"  {claim.id} revision {len(claim.revisions)} = {_value(claim.current.value)} "
                f"({claim.current.state}{', ' + claim.current.reading if claim.current.reading else ''})"
            )
    lines.append("open questions:")
    for q in case.questions:
        if q.state != "closed":
            about = ", ".join(next(iter(ref.values())) for ref in q.about)
            lines.append(f"  {q.id} in {'.'.join(q.stage)}, owner {q.owner}, about {about}, {q.state}: {q.text}")
    lines.append("documents:")
    for name in sorted(case._documents):
        document = case.document(name)
        assert document is not None  # one the case holds
        versions = ", ".join(f"version {v.version} (by {v.by})" for v in document.versions)
        lines.append(f"  {name} {versions}")
    lines += _messages(case)
    lines.append("recorded integration results: (read one for its response)")
    for result in case.results:
        failed = f" (failed: {result.error})" if result.failed else ""
        lines.append(f"  {result.id}: {result.integration}.{result.operation} {_value(result.request)}{failed}")
    lines.append("calls held for approval:")
    for held in case.held_calls:
        if held.approved_by is None:
            lines.append(
                f"  {held.id}: {held.integration}.{held.operation} {_value(held.request)}, approved by "
                f"{_approver(case, held)}"
            )
    return "\n".join(lines)


def _messages(case: Case) -> list[str]:
    """E3: every message by id, author and time; the speaker's message is in full above, and the agent's
    last reply in full here. Any other message is read through read."""
    lines = ["messages: (read one for its text)"]
    for message in case.messages:
        author = "agent" if message.agent else message.member
        lines.append(f"  {message.id} by {author} at {message.at[:16]}Z")
    replies = [m for m in case.messages if m.agent]
    if replies:
        lines.append(f"your last reply {replies[-1].id}: {replies[-1].text}")
    return lines


def _answer(event) -> str:
    """E3: the speaker's answer, in full: what it answered, and its reason when given (§1.5)."""
    verb, subject = {
        "stage.confirmed": ("confirmed", "stage"),
        "stage.declined": ("declined", "stage"),
        "call.approved": ("approved", "call"),
        "call.refused": ("refused", "call"),
    }[event.kind]
    reason = event.data.get("reason")
    said = f', with the reason "{reason}"' if reason else ""
    return f"answer by {event.data['member']}: {verb} {event.data[subject]}{said}"


def _approver(case: Case, held) -> str | None:
    joined = case.method(held.stage.partition(".")[0])
    integration = joined.method.integration(held.integration) if joined else None
    return integration.approve if integration else "?"


def _claim(case: Case, claim) -> str:
    current = claim.current
    flags = " stale" if case.stale(claim.id) else ""
    kind = claim.kind if claim.planned else f"discovered {claim.kind} ({claim.type}): {claim.description}"
    reading = f" {current.reading}" if current.reading else ""
    return (
        f"{claim.id} revision {len(claim.revisions)} {kind} {current.state}{reading}{flags} = "
        f"{_value(current.value)}; "
        f"evidence {json.dumps(list(current.evidence), ensure_ascii=False)}"
    )


def _value(value) -> str:
    return json.dumps(value, ensure_ascii=False)
