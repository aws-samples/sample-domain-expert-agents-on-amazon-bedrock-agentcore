"""The provider-neutral shape of a model conversation (the model port's request and reply).

An adapter maps these onto a provider: for example strictly alternating user and assistant messages, with tool
results travelling in a user message (docs/development/engineering-notes.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any


@dataclass(frozen=True)
class ToolResult:
    id: str
    ok: bool
    content: str


@dataclass(frozen=True)
class Turn:
    role: str  # "user" or "assistant"
    text: str = ""
    calls: tuple[ToolCall, ...] = ()
    results: tuple[ToolResult, ...] = ()
    #: Provider blocks an assistant turn must carry back unchanged (signed reasoning), opaque to the kernel.
    carried: tuple[Any, ...] = ()


@dataclass(frozen=True)
class ModelRequest:
    """Stable parts first: the tools, then the system blocks in order, then the messages (the changing tail)."""

    system: tuple[str, ...]
    tools: tuple[ToolSpec, ...]
    messages: tuple[Turn, ...]


@dataclass(frozen=True)
class ModelReply:
    text: str = ""
    calls: tuple[ToolCall, ...] = ()
    usage: dict = field(default_factory=dict)
    #: Why the provider stopped ("end_turn", "tool_use", "max_tokens", ...), as it reports it; None if it reports none.
    stop: str | None = None
    #: What reasoning came back: {blocks, chars, signed, redacted}.
    reasoning: dict = field(default_factory=dict)
    #: The readable text of that reasoning (a thinking summary, where the provider returns one), else "".
    thinking: str = ""
    #: The provider's blocks to carry back unchanged within the turn (kernel.conversation.Turn.carried).
    carried: tuple[Any, ...] = ()
