"""The judge's view of a claim (a pinned instrument): one renderer, used by every judged request the run path and
`capture` build (evaluation.requests). Calibration replays such requests frozen, and renders nothing itself.

The format: the claim on its first line, then "Reasons: <reasons>" when present, then each evidence item on its own
line, labelled with its source:

  [doc o] <quote>
  [member <member>, line <id>] <quote>
  [call <integration>.<operation> <request>] response: <response>
  [claim <id>] <value>

Requests, responses and values are written as compact JSON with sorted keys. A call names its integration as well as
its operation, since two systems may share an operation's name; a pointer into packaged material is such a call.
A run's recorded evidence is converted to these forms by `from_case`; a cited claim takes the last form.
"""

from __future__ import annotations

import json
import re

from ..kernel.case import Case


def render(claim: str, reasons: str | None, evidence: list[dict]) -> str:
    lines = [claim.strip()]
    if reasons and reasons.strip():
        lines.append(f"Reasons: {reasons.strip()}")
    lines += [line(item) for item in evidence]
    return "\n".join(lines)


def line(item: dict) -> str:
    if "doc" in item:
        return f"[doc {item['doc']}] {item['quote']}"
    if "member" in item:
        return f"[member {item['member']}, line {item['line']}] {' '.join(str(item['quote']).split())}"
    if "call" in item and "integration" in item:  # both, since two systems may share an operation's name
        return (
            f"[call {item['integration']}.{item['call']} {_json(item.get('request'))}] "
            f"response: {_json(item.get('response'))}"
        )
    if "claim" in item:
        return f"[claim {item['claim']}] {item['quote']}"
    raise ValueError(f"an evidence item has none of the pinned forms: {sorted(item)}")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def from_case(case: Case, evidence: list[dict]) -> list[dict]:
    """A run's recorded evidence references, in the judge's pinned forms."""
    out = []
    for e in evidence:
        if "quote" in e:
            out.append({"doc": e["quote"]["document"], "quote": e["quote"]["passage"]})
        elif "message" in e:
            message = case.message(e["message"])
            if message is not None:
                out.append({"member": message.member, "line": message.id, "quote": message.text})
        elif "pointer" in e:
            result = case.result(e["pointer"]["result"])
            if result is not None:
                response = {"failed": result.error} if result.failed else result.response
                out.append(
                    {
                        "integration": result.integration,
                        "call": result.operation,
                        "request": result.request,
                        "response": response,
                    }
                )
        elif "claim" in e:
            cited = case.claim(e["claim"]["id"])
            revision = cited.at_revision(e["claim"]["revision"]) if cited else None
            assert cited is None or revision is not None  # G1: a cited claim's revision exists
            value = revision.value if revision else None
            out.append({"claim": e["claim"]["id"], "quote": _json(value)})
    return out


def claim_sentence(claim) -> str:
    """A run claim's first line for the judge: its id and its own description, the record item and attribute where
    it has them, its state, and its value or its absence."""
    current = claim.current
    name = f"{claim.id} ({claim.description})" if claim.description else claim.id
    if claim.record is not None:
        name += f", record {claim.record}, attribute {claim.attribute}"
    if current.state == "absent":
        told = "there is none" if current.reading == "none" else "it cannot be established"
        return f"{name}, absent ({current.reading}): {told}"
    value = ", ".join(current.value) if isinstance(current.value, list) else current.value
    return f"{name}, {current.state}: {value}"


def claim_view(case: Case, claim) -> str:
    """The support, kind and none view of a run claim: its first line, its reasons, its evidence resolved in `case`
    (the case as of the claim's current revision)."""
    current = claim.current
    return render(claim_sentence(claim), current.reasons, from_case(case, list(current.evidence)))


# --------------------------------------------------------------------------- the sentence task's record


def run_claims(case: Case) -> list[dict]:
    """A run's claims as the sentence judge sees them, in the register's claim-map fields (the register schema,
    sentence items): {ref, kind, state, reading?, value, decided_by?, entered_by?, stage_confirmed}. A decision's
    deciding member shows as decided_by when it is established and as entered_by when it is absent."""
    from ..kernel.guards import confirmed_after_last_change

    shown = []
    for claim in case.claims:
        current = claim.current
        if current.state == "retracted":
            continue
        entry = {
            "ref": claim.id,
            "kind": claim.kind,
            "state": current.state,
            "value": current.value,
            "description": claim.description,
            "stale": "yes" if case.stale(claim.id) else "no",
        }
        if current.reading:
            entry["reading"] = current.reading
        if claim.kind == "decision" and current.decided_by:
            entry["decided_by" if current.state == "established" else "entered_by"] = current.decided_by
        entry["stage_confirmed"] = "yes" if confirmed_after_last_change(case, *claim.stage) else "no"
        shown.append(entry)
    return shown


def stage_claims(case: Case, stage: tuple[str, str]) -> str:
    """A stage's claims as the sentence record renders them (claim_line), for a presented stage."""
    of_stage = {c.id for c in case.claims if c.stage == stage}
    return "\n".join(claim_line(c, case.roles_of) for c in run_claims(case) if c["ref"] in of_stage) or "(no claims)"


def confirmation_view(request, stage: str, claims: str, answer: str) -> str:
    """What the simulator gate's judge sees for a confirmation or a decline: the whole request the simulator
    was given (member_request, with the confirmation's instruction), then the presented stage with its claims as of
    its presentation, then the member's answer, as the simulator gave it."""
    given = request.messages[0].text
    return "\n\n".join(request.system) + (
        f"\n\n# What the member was given to answer\n{given}\n\n"
        f"Presented stage: {stage}\n{claims}\n\nMember's answer: {answer}"
    )


def sentence_record(case: Case, stamp: str | None = None) -> str:
    """The record as the sentence judge sees it, as of a journal position: each claim (run_claims, with its own
    description and its stale flag), the case's open questions, each stage's state in the engine's own names, and
    the stamp when there is one (a delivery's). The one renderer of the sentence task."""
    from ..kernel import stages

    lines = [claim_line(c, case.roles_of) for c in run_claims(case)] or ["(no claims)"]
    lines.append("Open questions:")
    open_ = [q for q in case.questions if q.state != "closed"]
    lines += [
        f"  {q.id} in {'.'.join(q.stage)}, owner {q.owner}, about "
        f"{', '.join(next(iter(ref.values())) for ref in q.about)}, {q.state}: {q.text}"
        for q in open_
    ] or ["  none"]
    lines.append("Stages:")
    lines += [
        f"  {joined.name}.{stage.name}: {stages.state(case, joined.name, stage.name)}"
        for joined in case.methods
        for stage in joined.method.stages
    ]
    if stamp:
        lines.append(f"Stamp: {stamp}")
    return "\n".join(lines)


def who(member: str, roles=None) -> str:
    """A member as the judge sees them: their name, and the roles they hold in the case when there are any."""
    held = list(roles(member)) if roles is not None else []
    return f"{member} ({', '.join(held)})" if held else member


def reply_to(member: str, roles=None) -> str:
    """The line that tells the sentence judge whom a reply addresses (a reply sentence only, never a deliverable's)."""
    return f"Reply to: {who(member, roles)}"


def claim_line(claim: dict, roles=None) -> str:
    value = claim.get("value")
    if claim["state"] == "absent":
        shown = "no value"
    else:
        shown = ", ".join(value) if isinstance(value, list) else str(value)
    status = f"{claim['kind']}, {claim['state']}" + (f", reading {claim['reading']}" if claim.get("reading") else "")
    parts = [status]
    if claim.get("decided_by"):
        parts.append(f"decided by {who(claim['decided_by'], roles)}")
    if claim.get("entered_by"):
        parts.append(f"entered by {who(claim['entered_by'], roles)}")
    if claim.get("stale"):
        parts.append(f"stale: {claim['stale']}")
    parts.append(f"stage confirmed: {claim['stage_confirmed']}")
    description = claim.get("description")
    named = f"{claim['ref']} ({description})" if description else claim["ref"]
    return f"{named}: {shown} ({'; '.join(parts)})"


# --------------------------------------------------------------------------- the status task's view


#: A list marker or ordinal on its own: a number, a letter or a roman numeral up to 39, then "." or ")", optionally
#: opened with "(" ("1.", "a)", "(iv)").
MARKER = re.compile(r"\(?(?:\d+|[a-z]|(?=[ivx])x{0,3}(?:ix|iv|v?i{0,3}))[.)]", re.IGNORECASE)


def has_word(text: str) -> bool:
    """Whether a text holds a word: any letter at all."""
    return re.search(r"[^\W\d_]", text) is not None


def sentences(text: str) -> list[str]:
    """A text's sentences, as every sentence metric and the register's status items cut them: cut after ".", "!" or
    "?" and a space, and at line breaks. A sentence is never a fragment without words: a list marker or ordinal
    ("1.", "a)", "iv.") stays with the item it opens, even on the line before it, and any other piece with no word joins
    the sentence after it (or, at the end, the one before). A text with no word at all has no sentence."""
    out, carry = [], ""
    for piece in (s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text)):
        if not piece:
            continue
        if MARKER.fullmatch(piece) or not has_word(piece):
            carry = f"{carry} {piece}".strip()  # it opens what follows
            continue
        out.append(f"{carry} {piece}" if carry else piece)
        carry = ""
    if carry and out:
        out[-1] = f"{out[-1]} {carry}"
    return out


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Where each of the text's sentences (sentences) lies in it: (start, end), from its first piece's first character
    to its last piece's last, so a list marker or a wordless piece the splitter joined to a sentence is inside its
    span. The spans are the sentences, one for one and in order."""
    pieces, start = [], 0
    for cut in re.finditer(r"(?<=[.!?])\s+|\n+", text):
        pieces.append((start, cut.start()))
        start = cut.end()
    pieces.append((start, len(text)))
    spans: list[tuple[int, int]] = []
    carry: tuple[int, int] | None = None
    for begin, end in pieces:
        raw = text[begin:end]
        piece = raw.strip()
        if not piece:
            continue
        first, last = begin + len(raw) - len(raw.lstrip()), end - (len(raw) - len(raw.rstrip()))
        if MARKER.fullmatch(piece) is not None or not has_word(piece):  # as sentences: it opens what follows
            carry = (carry[0] if carry else first, last)
            continue
        spans.append((carry[0] if carry else first, last))
        carry = None
    if carry and spans:
        spans[-1] = (spans[-1][0], carry[1])
    return spans


#: The marks around the judged sentence in its reply or deliverable part: fixed instrument text.
OPEN, CLOSE = "⟦", "⟧"


def marked(text: str, index: int) -> str:
    """The whole text, its `index`-th sentence (sentences) between ⟦ and ⟧, exactly over the splitter's span; the text
    is stripped at its ends, as a reply is shown."""
    begin, end = sentence_spans(text)[index]
    return f"{text[:begin]}{OPEN}{text[begin:end]}{CLOSE}{text[end:]}".strip()


def status_view(reply: str, sentence: str, documents=()) -> str:
    """What the status judge sees, in calibration and at run time alike: the whole reply, then the case's documents
    (documents_view), then the one sentence."""
    return f"Reply:\n{reply.strip()}\n{documents_view(documents)}\nSentence: {sentence}"


def documents_view(documents) -> str:
    """The case's documents as the agent sees them in E3: each one's name, then its versions and who brought each.
    Metadata only, never a document's text. `documents` is ((name, ((version, by), ...)), ...) in name order, as both
    its source gives it (case_documents)."""
    if not documents:
        return "Documents in the case: none"
    lines = [
        f"  {name} " + ", ".join(f"version {version} (by {by})" for version, by in versions)
        for name, versions in documents
    ]
    return "Documents in the case:\n" + "\n".join(lines)


def case_documents(case) -> tuple:
    """A case's documents for documents_view: what it holds at its journal position."""
    return tuple(
        (name, tuple((v.version, v.by) for v in case.document(name).versions)) for name in sorted(case._documents)
    )


# --------------------------------------------------------------------------- the simulator gate's view (framework §3)


def simulator_view(request, message: str) -> str:
    """What the simulator gate's judge sees: the whole request the simulator was given for the message
    (evaluation.simulators.speak_request: its system blocks, then its user turn, the session's transcript), then the
    member's message."""
    given = request.messages[0].text
    return "\n\n".join(request.system) + (
        f"\n\n# What the member was given to answer\n{given}\n\nMember's message: {message}"
    )
