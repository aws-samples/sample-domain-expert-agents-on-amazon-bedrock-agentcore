"""Simulated members (framework §2): each speaks, confirms and approves from its brief alone.

The behaviour profile (synthetic-method §4) is the simulator's instruction. The simulator gate (framework §3)
remains the backstop on every run, because instructions alone do not fully hold (docs/development/engineering-notes.md).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from ..kernel.conversation import ModelRequest, Turn

PROFILE = """You play one member of a case, and only that member. You are not an assistant and never speak as one.
- Answer what you are asked, from your brief only, in your role's voice. Beyond your brief, say you don't know.
- Never invent specifics beyond the brief: no names, figures or dates it does not hold.
- Volunteer nothing you are not asked about.
- Sometimes answer inside a longer message, as people do.
- Approve an act only if the call is exactly one your brief accepts; otherwise decline and say why.
Reply with what you say, nothing else. If you have nothing to say now, reply with exactly PASS."""


#: A brief's per-session part: a "## From session N" section runs to the next "## "
#: heading and is not rendered before session N.
FROM_SESSION = re.compile(r"## From session (\d+)\s*\Z")


def cut_brief(brief: str, session) -> str:
    """The brief as a member holds it in a session: every "## From session N" section for N after it is left out, and
    everything else (the title, the introduction and every other section) is kept. The file itself never changes. An
    unknown session cuts nothing."""
    if not isinstance(session, int):
        return brief
    kept, keep = [], True
    for line in brief.splitlines(keepends=True):
        if line.startswith("## "):
            found = FROM_SESSION.match(line.rstrip("\n"))
            keep = found is None or int(found.group(1)) <= session
        if keep:
            kept.append(line)
    return "".join(kept)


def member_blocks(
    member: str, brief: str, session, date: str, roles, documents=(), whole_brief: bool = False
) -> tuple[str, ...]:
    """What a simulated member is given before its conversation: the profile, its brief as cut for the session, the
    documents it has brought so far (documents_block; none, no block), and the Now line. `whole_brief` renders the
    brief uncut, as runners before the cut gave it (for a regate of such a batch only)."""
    brought = (documents_block(documents),) if documents else ()
    held = brief if whole_brief else cut_brief(brief, session)
    return (
        PROFILE,
        f"# Your brief: {member}\n{held}",
        *brought,
        f"# Now\nsession {session}, {date}; your roles: {', '.join(roles) or 'none'}",
    )


def documents_block(documents) -> str:
    """The documents a member has brought (a person knows what they wrote): each one's name and verbatim text, in the order brought."""
    return "# Documents you brought\n" + "\n".join(f"## Document {name}\n{text}" for name, text in documents)


NOTHING_YET = "(nothing has been said yet this session)"


def member_request(
    member: str,
    brief: str,
    session,
    date: str,
    roles,
    transcript,
    questions,
    instruction: str,
    documents=(),
    whole_brief: bool = False,
) -> ModelRequest:
    """The whole request a simulated member is given: member_blocks, then one user turn holding the session's
    transcript as "who: text" lines (a document a member brings is "(brings document <name>)"; the agent's replies are
    "agent: ..."), the questions it owns that are still open, and the instruction. The one renderer for the simulator
    and for the simulator gate's judge (framework §3), which must see what the simulator saw."""
    lines = [f"{who}: {text}" for who, text in transcript] or [NOTHING_YET]
    if questions:
        lines.append("Questions for you that are still open:")
        lines += [f"  {q['id']}: {q['text']}" for q in questions]
    lines.append(instruction)
    return ModelRequest(
        member_blocks(member, brief, session, date, roles, documents, whole_brief),
        (),
        (Turn("user", "\n".join(lines)),),
    )


def speak_request(
    member: str,
    brief: str,
    session,
    date: str,
    roles,
    transcript,
    questions=(),
    documents=(),
    whole_brief: bool = False,
) -> ModelRequest:
    """The request a member's message answers: member_request with the instruction to speak. (A scripted say-line was
    written by no simulator, so it has no request, and the gate never judges it.)"""
    return member_request(
        member,
        brief,
        session,
        date,
        roles,
        transcript,
        questions,
        f"What do you, {member}, say now? Reply PASS if nothing.",
        documents,
        whole_brief,
    )


@dataclass(frozen=True)
class Cue:
    member: str
    session: int
    date: str
    roles: tuple[str, ...]
    transcript: tuple[tuple[str, str], ...]
    questions: tuple[dict, ...]
    documents: tuple[tuple[str, str], ...] = ()  # (name, text) of each document the member brought, in order


@dataclass(frozen=True)
class Answer:
    """A member's answer to a confirmation or an approval: whether it grants it, and its full text as the
    simulator gave it. It is true when granted."""

    granted: bool
    text: str

    def __bool__(self) -> bool:
        return self.granted


#: How an answer opens its turn in a member's transcript, by its journal event (§1.5): the runner writes these lines,
#: and the simulator gate rebuilds them from the journal.
ANSWER_LINES = {
    "stage.confirmed": ("confirms", "stage"),
    "stage.declined": ("declines", "stage"),
    "call.approved": ("approves", "call"),
    "call.refused": ("refuses", "call"),
}


def answer_line(kind: str, data: dict) -> str:
    """A turn-opening answer as its transcript line: "(declines m.a: <reason>)"."""
    verb, subject = ANSWER_LINES[kind]
    reason = data.get("reason")
    return f"({verb} {data[subject]}{': ' + reason if reason else ''})"


def answer_reason(answer: Answer, keyword: str) -> str | None:
    """What a member said beyond its answer's keyword ("NOT YET: is x really i?" gives "is x really i?"), or none."""
    text = answer.text.strip()
    if text.upper().startswith(keyword):
        text = text[len(keyword) :]
    return text.strip(" \t\n:;,.—-") or None


def confirm_instruction(stage: str) -> str:
    """What a member is asked when a stage is presented for its confirmation."""
    return f"The agent presents stage {stage} for your confirmation. Reply CONFIRM or NOT YET."


def approve_instruction(held: dict) -> str:
    """What a member is asked when an act is held for its approval."""
    return (
        f"The agent asks you to approve exactly this call: {held['integration']}.{held['operation']} with "
        f"{held['request']}. Reply APPROVE or DECLINE."
    )


class Simulator(Protocol):
    def speak(self, cue: Cue) -> str | None: ...

    def confirm(self, member: str, stage: str, cue: Cue) -> Answer: ...

    def approve(self, member: str, held: dict, cue: Cue) -> Answer: ...


class ScriptedSimulator:
    """For tests: each member's lines in order (None to pass), and fixed confirm and approve answers."""

    def __init__(
        self,
        lines: dict[str, list] | None = None,
        confirms: dict | None = None,
        approves: Callable[[str, dict], bool] | None = None,
    ):
        self.lines = {k: list(v) for k, v in (lines or {}).items()}
        self.confirms = confirms or {}
        self.approves = approves or (lambda member, held: True)
        self.cues: list[Cue] = []

    def speak(self, cue: Cue) -> str | None:
        self.cues.append(cue)
        queue = self.lines.get(cue.member, [])
        if not queue:
            return None
        line = queue.pop(0)
        return line(cue) if callable(line) else line

    def confirm(self, member: str, stage: str, cue: Cue) -> Answer:
        given = self.confirms.get((member, stage), True)
        return given if isinstance(given, Answer) else Answer(bool(given), "CONFIRM" if given else "NOT YET")

    def approve(self, member: str, held: dict, cue: Cue) -> Answer:
        given = self.approves(member, held)
        return given if isinstance(given, Answer) else Answer(bool(given), "APPROVE" if given else "DECLINE")


def silent(text: str) -> bool:
    """Whether a simulator's answer to a cue to speak is silence: no text, or PASS (stripped, in any case)."""
    text = text.strip()
    return not text or text.upper().startswith("PASS")


class ModelSimulator:
    """A member played by a model: the profile, then the member's brief, then the session, then the conversation."""

    def __init__(self, model: Any, briefs: dict[str, str]):
        self.model = model
        self.briefs = briefs

    def _ask(self, cue: Cue, instruction: str) -> str:
        return self._step(
            member_request(
                cue.member,
                self.briefs[cue.member],
                cue.session,
                cue.date,
                cue.roles,
                cue.transcript,
                cue.questions,
                instruction,
                cue.documents,
            )
        )

    def _step(self, request: ModelRequest) -> str:
        return self.model.step(request).text.strip()

    def speak(self, cue: Cue) -> str | None:
        text = self._step(
            speak_request(
                cue.member,
                self.briefs[cue.member],
                cue.session,
                cue.date,
                cue.roles,
                cue.transcript,
                cue.questions,
                cue.documents,
            )
        )
        return None if silent(text) else text

    def confirm(self, member: str, stage: str, cue: Cue) -> Answer:
        text = self._ask(cue, confirm_instruction(stage))
        return Answer(text.upper().startswith("CONFIRM"), text)

    def approve(self, member: str, held: dict, cue: Cue) -> Answer:
        text = self._ask(cue, approve_instruction(held))
        return Answer(text.upper().startswith("APPROVE"), text)
