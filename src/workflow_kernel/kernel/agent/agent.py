"""The agent: `create_agent`, built once per process for each kind of chat agent and each cap, with the turn passed in
its runtime context and its record in its state, and no checkpointer: the journal is the case's record (§1.1, G8, §6,
framework §2), and a turn needs no memory beyond its own steps."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langsmith.run_helpers import tracing_context

from .context import Turn
from .port import PortChatModel
from .rules import ActCap, Executor, TurnRules

#: Tool calls one at a time, in reply order (the run's pool of one worker): the journal's order and hash depend on it.
CONCURRENCY: int | None = 1
#: The state message's stand-in in the agent's input: never sent, since every call's first message is the state rendered
#: then (rules.TurnRules).
OPENING = "(the case's state, rendered for each call)"


@dataclass(frozen=True)
class ChatAgent:
    """A chat model and what wires it: its own model-call middleware, outermost first, inside the turn's rules
    (`middleware`, around its retry; `inner`, inside its retry, so each attempt passes through it), its kind (agents
    are built once per kind), a provider's cache point block, and its per-call binder."""

    model: BaseChatModel
    kind: str = "port"
    middleware: tuple[AgentMiddleware, ...] = ()
    inner: tuple[AgentMiddleware, ...] = ()
    cache_point: dict | None = None
    bound: Callable[[Any, float], Any] | None = None
    extra: dict = field(default_factory=dict)


def as_chat_agent(model: Any) -> ChatAgent:
    """A chat agent for any model the turn is given: a chat agent as it is; a model of the kernel's port (a test's
    scripted one, replay's recorded one, the judge's adapter) as the in-memory chat model over it."""
    if isinstance(model, ChatAgent):
        return model
    if isinstance(model, BaseChatModel):
        return ChatAgent(model)
    return ChatAgent(PortChatModel(model), bound=_bound if callable(getattr(model, "with_timeout", None)) else None)


def _bound(chat: PortChatModel, seconds: float) -> PortChatModel:
    """A port's chat model for one call, its port's client bounded by `seconds` (the port's `with_timeout`)."""
    return chat.model_copy(update={"port": chat.port.with_timeout(seconds)})


def streaming(chat: ChatAgent, sink: Callable[[str], None]) -> ChatAgent:
    """This chat agent with its text deltas into `sink` (callbacks.TextDeltas): a chat model's own stream; a port that
    streams (`streaming(on_text)`), live; a port that doesn't, its step's text as one delta as the step ends."""
    model = chat.model
    if isinstance(model, PortChatModel) and callable(getattr(model.port, "streaming", None)):
        model = model.model_copy(update={"streams": True})
    return replace(chat, model=model, extra={**chat.extra, "sink": sink})


def capped(chat: ChatAgent, cap: Any, check: Callable[[], None] | None, passthrough: tuple) -> ChatAgent:
    """This chat agent under an act's cap (context.Cap) and its caller's check, with what each layer raises unchanged."""
    raised = (*chat.extra.get("passthrough", ()), *passthrough)
    return replace(chat, extra={**chat.extra, "cap": cap, "check": check, "passthrough": raised})


_agents: dict[tuple, Any] = {}
_guard = threading.Lock()


def agent_for(chat: ChatAgent, cap: int) -> Any:
    """The agent for this kind of chat agent and this cap, built on first use (the cap is ModelCallLimitMiddleware's,
    set when it is built)."""
    key = (chat.kind, cap, tuple(type(m).__name__ for m in (*chat.middleware, *chat.inner)))
    with _guard:
        if key not in _agents:
            _agents[key] = create_agent(
                model=chat.model,
                tools=[],
                middleware=[
                    TurnRules(),
                    *chat.middleware,
                    ActCap(),
                    *chat.inner,
                    ModelCallLimitMiddleware(run_limit=cap, exit_behavior="end"),  # type: ignore[list-item]
                    Executor(),
                ],
                context_schema=Turn,
                checkpointer=None,
            )
        return _agents[key]


def invoke(agent: Any, turn: Turn, cap: int) -> dict:
    """One turn: one invoke, tool calls one at a time in reply order, tracing off whatever the environment says."""
    from langchain_core.messages import HumanMessage

    with tracing_context(enabled=False):
        return agent.invoke(
            {"messages": [HumanMessage(content=OPENING)]},
            {"max_concurrency": CONCURRENCY, "recursion_limit": 10 * cap + 10, "callbacks": [turn.deltas, turn.inputs]},
            context=turn,
        )
