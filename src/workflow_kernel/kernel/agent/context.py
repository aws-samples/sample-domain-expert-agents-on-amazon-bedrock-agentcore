"""The turn's runtime context (`context_schema`): its static handles, as LangChain documents the context for
("static information like … db connections"). What changes during the turn lives elsewhere: its record in the agent's
state (rules.TurnState), the per-attempt scratch in the invoke's own handlers (callbacks), and the executor's fault
latch in its own handle (`Latch`)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..engine import Engine


@dataclass
class Latch:
    """The executor's fault latch, a handle: the calls of one reply run in one graph step and all read that step's
    state, so a fault in one reaches the next through this alone."""

    fault: BaseException | None = None


@dataclass
class Attempts:
    """The current step's attempts, a handle: reset as a step starts (rules.TurnRules), counted as each attempt starts
    (a provider's attempt middleware, inside its retry). A step that is never retried stays at its first."""

    n: int = 0


@dataclass(frozen=True)
class Cap:
    """An act's wall-clock cap (the host's, host.md 11): its deadline on `clock`, the floor below which no step starts,
    and what is raised when the cap is reached (`reached(why)`, the host's ActCapReached)."""

    deadline: float
    clock: Callable[[], float]
    floor: float
    reached: Callable[[str], BaseException]


@dataclass(frozen=True)
class Turn:
    engine: Engine
    #: The turn's opener (§1.5), resolved by kernel.turns: who speaks, their message, a document's arrival, an answer.
    speaker: str
    message: Any
    arrival: Any
    answer: Any
    notify: Callable[[dict], None]
    #: The chat model for this turn's calls (the agent is built once; each call's model comes from here).
    model: Any
    #: This invoke's callback handlers (callbacks.TextDeltas, callbacks.RawInput): handles; their scratch is theirs.
    deltas: Any
    inputs: Any
    #: After an engine fault, no later call of the turn runs.
    latch: Latch = field(default_factory=Latch)
    attempts: Attempts = field(default_factory=Attempts)
    #: A provider's opaque cache point block, placed after the map and after the active stage; None for none.
    cache_point: dict | None = None
    #: Exception types raised again unchanged by every layer (the host's disconnect and cap).
    passthrough: tuple[type[BaseException], ...] = field(default_factory=tuple)
    #: Each model call's model, bound by what is left of the act's cap: (model, seconds) -> model; None for no cap.
    bound: Callable[[Any, float], Any] | None = None
    #: The act's cap (rules.ActCap); None for no cap.
    cap: Cap | None = None
    #: Raises once a streamed act's caller has gone (the host's Disconnected), checked before each model call; None
    #: for no caller to lose.
    check: Callable[[], None] | None = None
    #: Where each model call's reply is written for the sidecar (the evaluation's), and infrastructure events.
    writer: Callable[[Any], None] | None = None
    events: Callable[[dict], None] | None = None
