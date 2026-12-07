"""The turn: one member's act, the agent's steps on LangChain (kernel.agent), and E6 at the turn's end.

Each step renders the envelope from the current state, so the history is replaced by computed state rather than
resent. A reply's tool calls are applied in order, and a refusal is returned to the agent as a tool result: neither
several calls in one reply nor a call that fails its schema is fatal (docs/development/engineering-notes.md). The agent's replies
are journaled as messages of the case; they and every model call also go to the observer, which the
evaluation turns into its sidecar. This module holds the turn's rules and their texts; kernel.agent runs them on
`create_agent` (docs/architecture/components.md, decision 6; docs/architecture/state-and-memory.md).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .engine import Engine, Outcome
from .ports import Model

#: What a turn does after a step the provider cut at its output cap with no tool calls in it. Any other policy
#: (retry, continue, a larger cap) is a recorded decision; until then the one policy ends the turn with an explicit record.
TRUNCATION_POLICIES = ("end",)
CUT = "max_tokens"
#: The journaled answers that open a turn (§1.5): to a presented stage, or to a held call.
ANSWERS = ("stage.confirmed", "stage.declined", "call.approved", "call.refused")


@dataclass
class TurnResult:
    reply: str
    steps: int
    e6: bool
    ended: str  # "reply", "e6", "cap" or "truncated"
    outcomes: list[Outcome] = field(default_factory=list)
    truncated: int = 0  # steps the provider cut at its output cap
    cut_reply: bool = False  # the reply's text came from a cut step


def run_turn(
    engine: Engine,
    model: Model,
    message_id: str | None = None,
    *,
    document: str | None = None,
    answer: int | None = None,
    cap: int = 20,
    observer: Callable[[dict], None] | None = None,
    on_truncation: str = "end",
) -> TurnResult:
    """A turn opened by one act of a member (§1.5): a message, a document the member brought (its latest version),
    or an answer (`answer`, the journal position of a confirmation, a decline, an approval or a refusal). The member
    who acted is the speaker. E6 follows a message only, as the specification says.

    A step the provider cut at its output cap is never a silent reply. Its completed tool calls are applied and the
    turn goes on; with none, `on_truncation` decides (TRUNCATION_POLICIES). Any text it got out is kept as what the
    agent said, and the reply record says it was cut (its last sentence may be partial). Every cut step goes to the
    observer as a "truncated" record."""
    if on_truncation not in TRUNCATION_POLICIES:
        raise ValueError(f"no truncation policy {on_truncation!r}; the policies are {', '.join(TRUNCATION_POLICIES)}")
    notify = observer or (lambda event: None)
    message = engine.case.message(message_id) if message_id is not None else None
    arrival = given = None
    if answer is not None:
        given = next((e for e in engine.journal.events() if e.seq == answer), None)
        if given is None or given.kind not in ANSWERS:
            raise ValueError(f"event {answer} is no answer: a turn opens on {', '.join(ANSWERS)}")
        speaker = given.data["member"]
    elif document is not None:
        brought = engine.case.document(document)
        assert brought is not None  # the runner opens a turn only on a document the case holds
        latest = brought.latest
        arrival, speaker = (document, latest.version, latest.by), latest.by
    elif message is None:
        raise KeyError(message_id)
    else:
        speaker = message.member
    result = _turn(engine, model, speaker, message, arrival, given, cap, notify)
    posted = engine.reply(result.reply)  # the agent's reply is journaled, a message (none if blank)
    notify(
        {
            "kind": "reply",
            "text": result.reply,
            "steps": result.steps,
            "ended": result.ended,
            "truncated": result.cut_reply,
            "message": posted.value if posted.ok else None,
        }
    )
    return result


#: E6's one extra step (§1.5): the instruction the agent is given, naming the speaker's questions still open.
E6_CHECK = (
    "Turn-end check (E6): the speaker's message came after questions they own that are still open: {ids}. "
    "Record the answer, or say what is missing."
)


def e6_check(pending: list[str]) -> str:
    return E6_CHECK.format(ids=", ".join(pending))


def _turn(engine: Engine, model: Any, speaker, message, arrival, given, cap: int, notify) -> TurnResult:
    """The turn's steps on LangChain's agent (kernel.agent), read back as the turn's result."""
    from .agent.agent import agent_for, as_chat_agent, invoke
    from .agent.callbacks import RawInput, TextDeltas
    from .agent.context import Turn as Context

    chat = as_chat_agent(model)
    context = Context(
        engine=engine,
        speaker=speaker,
        message=message,
        arrival=arrival,
        answer=given,
        notify=notify,
        model=chat.model,
        deltas=TextDeltas(chat.extra.get("sink")),
        inputs=RawInput(),
        cache_point=chat.cache_point,
        passthrough=tuple(chat.extra.get("passthrough", ())),
        bound=chat.bound,
        cap=chat.extra.get("cap"),
        check=chat.extra.get("check"),
        writer=chat.extra.get("writer"),
        events=chat.extra.get("events"),
    )
    out = invoke(agent_for(chat, cap), context, cap)
    return TurnResult(
        out.get("kernel_reply", ""),
        int(out.get("kernel_steps", 0)),
        bool(out.get("kernel_e6", False)),
        out.get("kernel_ended", "cap"),
        list(out.get("kernel_outcomes", [])),
        int(out.get("kernel_truncated", 0)),
        bool(out.get("kernel_cut_reply", False)),
    )


def _owned_open_questions(engine: Engine, message) -> list[str]:
    """E6: questions raised before the message, owned by a role the speaker was bound to when writing, not closed."""
    case = engine.case
    return [
        q.id
        for q in case.questions
        if q.state != "closed" and q.seq < message.seq and case.is_bound(message.member, q.owner, at=message.seq)
    ]


def _content(outcome: Outcome) -> str:
    if not outcome.ok:
        return "refused: " + "; ".join(outcome.reasons)
    return "ok" if outcome.value is None else "ok: " + json.dumps(outcome.value, ensure_ascii=False)
