"""The kernel's conversation (kernel.conversation) as LangChain messages and back.

- A `ModelRequest`'s system blocks become one `SystemMessage` of text blocks; its tools become tool dicts in the
  provider-neutral function form, which LangChain passes to a provider unchanged (no schema rewrite); its first
  message, the state, is a `HumanMessage`.
- Within a turn, the tail is LangChain's own: the model's `AIMessage`s and the tool results. Read back, consecutive
  `ToolMessage`s are one user turn of results, as the kernel groups them.
- A call is read in content order from the standard content blocks: `tool_call` (an object), and `invalid_tool_call`
  or `tool_call_chunk` (input that is no object, or no JSON). One call list, in reply order, each value as sent.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from ..conversation import ModelRequest, ToolCall, ToolResult, ToolSpec, Turn

#: The content block types a call is read from, in reply order.
CALL_BLOCKS = ("tool_call", "invalid_tool_call", "tool_call_chunk")


def tool_dict(spec: ToolSpec) -> dict:
    """A kernel tool as a tool dict in the function form: its name, description and schema, unchanged."""
    return {
        "type": "function",
        "function": {"name": spec.name, "description": spec.description, "parameters": spec.schema},
    }


def tool_spec(tool: Any) -> ToolSpec:
    """A bound tool dict back as the kernel's tool."""
    function = tool["function"]
    return ToolSpec(function["name"], function["description"], function["parameters"])


def system_message(blocks: tuple[str, ...], point: dict | None = None) -> SystemMessage:
    """The envelope's system blocks as text blocks; with a provider's cache point block, one after the map and one
    after the active stage, as the kernel places them (the envelope's three blocks), else after the last block."""
    points = ({1, 2} if len(blocks) == 3 else {len(blocks) - 1}) if point is not None else set()
    content: list[Any] = []
    for i, block in enumerate(blocks):
        if block.strip():
            content.append({"type": "text", "text": block})
        if i in points and content and content[-1].get("type") == "text":
            content.append(dict(point))  # type: ignore[arg-type]
    return SystemMessage(content=content)


def text_of(message: BaseMessage) -> str:
    """A message's text: its string content, or its text blocks joined, exactly as written."""
    if isinstance(message.content, str):
        return message.content
    return "".join(b.get("text", "") for b in message.content if isinstance(b, dict) and b.get("type") == "text")


def calls_of(message: AIMessage, raw: dict[str, str] | None = None) -> tuple[ToolCall, ...]:
    """The reply's calls in reply order, each with its value as sent.

    A call's raw input string, where the stream gave one (`raw`, from `tool_call_chunks`), is parsed strictly
    (`json.loads`): what parses is the value, what doesn't is the raw string itself, so a repaired input is never the
    model's request (G10). Without a raw string, an object call's arguments are its value, and an invalid call's
    arguments are parsed as JSON where they parse, else kept as sent."""
    raw = raw or {}
    blocks = [b for b in (message.content if isinstance(message.content, list) else []) if isinstance(b, dict)]
    ordered = [b for b in blocks if b.get("type") in CALL_BLOCKS and b.get("id")]
    if not ordered:  # a message whose content holds no call blocks: its tool_calls, then its invalid calls
        ordered = [{"type": "tool_call", **c} for c in message.tool_calls]
        ordered += [{"type": "invalid_tool_call", **c} for c in message.invalid_tool_calls]
    seen: set[str] = set()
    out = []
    for block in ordered:
        if block["id"] in seen:
            continue
        seen.add(block["id"])
        name = block.get("name") or next((c["name"] for c in message.tool_calls if c["id"] == block["id"]), "")
        if block["id"] in raw:
            out.append(ToolCall(block["id"], name, _strict(raw[block["id"]])))
        elif block.get("type") == "tool_call":
            out.append(ToolCall(block["id"], name, block.get("args")))
        else:
            out.append(ToolCall(block["id"], name, _strict(block.get("args"))))
    return tuple(out)


def _strict(text: Any) -> Any:
    """A raw input string, parsed strictly: an empty one is an empty object (as Converse gives no input), one that is no
    JSON is kept as sent."""
    if not isinstance(text, str):
        return text
    if not text.strip():
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def is_object(call: ToolCall) -> bool:
    return isinstance(call.arguments, dict)


def turns(messages: list[BaseMessage], replies: dict[str, Any] | None = None) -> tuple[Turn, ...]:
    """LangChain messages back as the kernel's turns: a human message is a user turn of text; an AI message an
    assistant turn (its text, its calls in reply order, the blocks it carries); consecutive tool messages one user
    turn of results. `replies` maps an AI message's id to the kernel's reply read from it, so its calls are the ones
    the turn applied."""
    out: list[Turn] = []
    for message in messages:
        if isinstance(message, ToolMessage):
            result = ToolResult(message.tool_call_id, message.status == "success", text_of(message))
            if out and out[-1].role == "user" and out[-1].results:
                out[-1] = Turn("user", results=out[-1].results + (result,))
            else:
                out.append(Turn("user", results=(result,)))
        elif isinstance(message, AIMessage):
            reply = (replies or {}).get(message.id or "")
            calls = reply.calls if reply is not None else calls_of(message)
            carried = reply.carried if reply is not None else carried_of(message)
            out.append(Turn("assistant", text_of(message), calls, carried=carried))
        else:
            out.append(Turn("user", text_of(message)))
    return tuple(out)


def carried_of(message: AIMessage) -> tuple[Any, ...]:
    """The blocks an assistant turn carries back that are neither its text nor its calls (reasoning), as they are."""
    if isinstance(message.content, str):
        return ()
    return tuple(
        b
        for b in message.content
        if not (isinstance(b, dict) and (b.get("type") == "text" or b.get("type") in CALL_BLOCKS))
    )


def request_of(system: SystemMessage, tools: list[Any], messages: list[BaseMessage], replies=None) -> ModelRequest:
    """The kernel's request a LangChain model call stands for: its system text blocks, its tools, its turns."""
    blocks = tuple(
        b["text"]
        for b in (system.content if isinstance(system.content, list) else [{"type": "text", "text": system.content}])
        if isinstance(b, dict) and b.get("type") == "text"
    )
    return ModelRequest(blocks, tuple(tool_spec(t) for t in tools), turns(messages, replies))


def state_message(text: str) -> HumanMessage:
    return HumanMessage(content=text)
