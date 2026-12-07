"""The turn's rules, as LangChain middleware over the kernel (§1.5, kernel.turns).

- `TurnRules.wrap_model_call`: each step renders the envelope from the case (one clock read, as today), sets the
  system message, the state message and the tools for that call alone (a transient override), and after the model
  call reads its reply: the strict parse of each call's raw input, one call list in reply order, each value as sent.
  The step is recorded from that list: the reply (the last non-blank text of any step), a cut step, the observer's
  `model_call` and `truncated` records, and the sidecar's entry.
- `TurnRules.after_model`: the list's invalid calls (input that is no object, or no JSON) answered by the engine, which
  refuses them with its reason; then the cut step (one without calls ends the turn); then E6, once.
- `TurnRules.before_model`: once the E6 step's calls are applied, the turn ends (kernel.turns' rule).
- `ActCap.wrap_model_call`, inside a provider's retry, so it sees every attempt: a gone caller is checked before each
  model call; with an act's cap, no step starts below its floor (checked on a step's first attempt), and every attempt's
  model is bound by what is left of the cap. A call that runs into the cap is the cap, not a failure.
- `Executor.wrap_tool_call`: every call the tool node runs goes to the engine with its arguments as sent, and comes
  back as a tool message (an error one for a refusal); after an engine fault no later call of the turn runs.

The turn's record is the agent's state (`TurnState`); the context holds static handles alone (context.Turn).
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, NotRequired

from langchain.agents.middleware import AgentMiddleware, AgentState, ExtendedModelResponse, hook_config
from langchain.agents.middleware.types import OmitFromInput
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.types import Command

from .. import envelope, turns
from .messages import is_object, request_of, state_message, system_message, tool_dict
from .replies import read


class TurnState(AgentState):
    """The turn's record, one step at a time. Never sent to the model; read back by kernel.turns from the output."""

    kernel_steps: NotRequired[Annotated[int, OmitFromInput]]
    kernel_reply: NotRequired[Annotated[str, OmitFromInput]]
    kernel_cut_reply: NotRequired[Annotated[bool, OmitFromInput]]
    kernel_truncated: NotRequired[Annotated[int, OmitFromInput]]
    kernel_e6: NotRequired[Annotated[bool, OmitFromInput]]
    kernel_e6_called: NotRequired[Annotated[bool, OmitFromInput]]
    kernel_ended: NotRequired[Annotated[str, OmitFromInput]]
    kernel_calls: NotRequired[Annotated[list, OmitFromInput]]  # the last step's one call list
    kernel_replies: NotRequired[Annotated[dict, OmitFromInput]]  # each step's reply, by its message's id
    kernel_outcomes: NotRequired[Annotated[list, OmitFromInput, operator.add]]


class TurnRules(AgentMiddleware):
    state_schema = TurnState

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        turn = request.runtime.context
        state = request.state
        case = turn.engine.case
        rendered = envelope.request(
            case,
            speaker=turn.speaker,
            message=turn.message,
            now=turn.engine.clock.now(),
            arrival=turn.arrival,
            answer=turn.answer,
        )
        tail = list(request.messages[1:])
        messages = [state_message(rendered.messages[0].text), *tail]
        system = system_message(rendered.system, turn.cache_point)
        tools = [tool_dict(t) for t in rendered.tools]
        turn.attempts.n = 0  # a new step: its first attempt comes next
        response = handler(request.override(model=turn.model, system_message=system, messages=messages, tools=tools))
        message = response.result[-1]
        reply = read(message, turn.inputs.raw)
        replies = {**(state.get("kernel_replies") or {}), (message.id or ""): reply}
        steps = int(state.get("kernel_steps") or 0) + 1
        cut = reply.stop == turns.CUT
        update: dict[str, Any] = {"kernel_steps": steps, "kernel_calls": list(reply.calls), "kernel_replies": replies}
        if turn.writer is not None:  # the sidecar's entry first, as a recorded port's model writes it in its step
            turn.writer(reply)
        stand_in = request_of(system_message(rendered.system), tools, messages, replies)
        turn.notify({"kind": "model_call", "step": steps, "request": stand_in, "reply": reply})
        if cut:
            update["kernel_truncated"] = int(state.get("kernel_truncated") or 0) + 1
            turn.notify(
                {
                    "kind": "truncated",
                    "step": steps,
                    "stop": reply.stop,
                    "text": reply.text,
                    "calls": len(reply.calls),
                    "reasoning": dict(reply.reasoning),
                }
            )
        if reply.text.strip():
            update["kernel_reply"], update["kernel_cut_reply"] = reply.text, cut
        return ExtendedModelResponse(model_response=response, command=Command(update=update))

    @hook_config(can_jump_to=["model", "end"])
    def after_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        turn = runtime.context
        calls = state.get("kernel_calls") or []
        answers, outcomes = [], []
        for call in calls:
            if is_object(call):
                continue
            outcome = turn.engine.act(call.name, call.arguments)
            outcomes.append(outcome)
            if not outcome.ok:
                turn.notify(
                    {"kind": "refusal", "action": call.name, "arguments": call.arguments, "reasons": outcome.reasons}
                )
            answers.append(_answer(call.id, call.name, outcome))
        update: dict[str, Any] = {"messages": answers, "kernel_outcomes": outcomes} if answers else {}
        e6 = bool(state.get("kernel_e6"))
        if calls:
            if e6:
                update["kernel_e6_called"] = True
            if any(is_object(c) for c in calls):
                return update or None  # the tool node runs the rest; an E6 step's turn ends after them
            if e6:
                return {**update, "kernel_ended": "e6", "jump_to": "end"}
            return {**update, "jump_to": "model"}
        message = state["messages"][-1]
        if (message.response_metadata or {}).get("stopReason") == turns.CUT:  # the one policy, "end"
            return {"kernel_ended": "truncated", "jump_to": "end"}
        pending = turns._owned_open_questions(turn.engine, turn.message) if turn.message is not None else []
        if pending and not e6:
            return {"kernel_e6": True, "messages": [HumanMessage(content=turns.e6_check(pending))], "jump_to": "model"}
        return {"kernel_ended": "e6" if e6 else "reply", "jump_to": "end"}

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        if state.get("kernel_e6") and state.get("kernel_e6_called"):
            return {"kernel_ended": "e6", "jump_to": "end"}
        return None


class ActCap(AgentMiddleware):
    """The act's cap (host.md 11) and a gone caller, for every model call of the turn."""

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        turn = request.runtime.context
        if turn.check is not None:
            turn.check()  # no model call starts once a streamed act's caller has gone
        cap = turn.cap
        if cap is None:
            return handler(request)
        remaining = cap.deadline - cap.clock()
        if remaining < cap.floor and (turn.attempts.n == 0 or remaining <= 0):
            raise cap.reached(
                f"{remaining:.0f} s left"
            )  # the floor on a step's first attempt; a retry, while any is left
        model = turn.bound(request.model, remaining) if turn.bound is not None else request.model
        try:
            return handler(request.override(model=model))
        except Exception:
            if cap.deadline - cap.clock() <= 0:  # the call ran into the cap: its timeout, or the cap itself
                raise cap.reached("the cap ran out during a model call") from None
            raise


class Executor(AgentMiddleware):
    """The one executor of every call the tool node runs (LangChain's runtime tool registration): the engine acts on
    the call with its arguments as the strict parse read them, and its outcome is the tool message."""

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        turn = request.runtime.context
        if turn.latch.fault is not None:
            raise turn.latch.fault  # after an engine fault, no later call of the turn runs
        call = request.tool_call
        listed = {c.id: c for c in (request.state.get("kernel_calls") or [])}
        arguments = listed[call["id"]].arguments if call["id"] in listed else call["args"]
        try:
            outcome = turn.engine.act(call["name"], arguments)
        except Exception as error:
            turn.latch.fault = error
            raise
        if not outcome.ok:
            turn.notify({"kind": "refusal", "action": call["name"], "arguments": arguments, "reasons": outcome.reasons})
        return Command(update={"messages": [_answer(call["id"], call["name"], outcome)], "kernel_outcomes": [outcome]})


def _answer(call_id: str, name: str, outcome: Any) -> ToolMessage:
    return ToolMessage(
        turns._content(outcome), tool_call_id=call_id, name=name, status="success" if outcome.ok else "error"
    )
