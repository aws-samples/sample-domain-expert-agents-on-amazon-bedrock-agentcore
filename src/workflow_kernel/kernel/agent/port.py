"""A model of the kernel's port (`step(ModelRequest) -> ModelReply`: a test's scripted model, replay's recorded one)
as a LangChain chat model, the documented in-memory fake: it rebuilds the kernel's request from the messages and the
bound tools, calls the port, and returns its reply as an `AIMessage` on the documented fields.

Its text reaches the invoke's callbacks as the documented `on_llm_new_token` deltas: a port that streams
(`streaming(on_text)`, asked for with `streams`) gives its deltas live; any other gives its step's text as one delta as
the step ends, as today's host has it."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import ConfigDict

from ..conversation import ModelReply
from .messages import is_object, request_of

#: Where the port's reply rides on the message, for the reading back (replies.read): its own fields the documented
#: ones can't hold (the reasoning counts, the readable thinking).
PORT = "kernel_port"


class PortChatModel(BaseChatModel):
    """A kernel port as a chat model. `cache` is off, so no step is ever served from a global LLM cache."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    port: Any = None
    bound: list = []
    #: Whether the port's own stream is used (`port.streaming(on_text)`): its deltas live, each as it is written.
    streams: bool = False

    def __init__(self, port: Any = None, **kwargs: Any):
        super().__init__(port=port, cache=False, **kwargs)  # type: ignore[call-arg]

    @property
    def _llm_type(self) -> str:
        return "kernel-port"

    def bind_tools(self, tools: Any, **kwargs: Any) -> PortChatModel:
        return self.model_copy(update={"bound": list(tools)})

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        system = next((m for m in messages if isinstance(m, SystemMessage)), SystemMessage(content=[]))
        rest = [m for m in messages if not isinstance(m, SystemMessage)]
        request = request_of(system, self.bound, rest)

        def delta(text: str) -> None:
            if run_manager is not None:
                chunk = ChatGenerationChunk(message=AIMessageChunk(content=[{"type": "text", "text": text}]))
                run_manager.on_llm_new_token(text, chunk=chunk)

        if self.streams:
            reply = self.port.streaming(delta).step(request)
        else:
            reply = self.port.step(request)
            if reply.text:
                delta(reply.text)  # a port that doesn't stream: the step's whole text, as one delta
        return ChatResult(generations=[ChatGeneration(message=message_of(reply))])


def message_of(reply: ModelReply) -> AIMessage:
    """A kernel reply as an `AIMessage`: its carried blocks, its text and its calls as content in reply order (a call
    whose argument is no object as an invalid call, at its place); its usage on `usage_metadata`; its stop and latency
    on `response_metadata`, with the reasoning counts and the thinking the documented fields can't hold."""
    content: list[Any] = list(reply.carried)
    content.append({"type": "text", "text": reply.text})
    valid, invalid = [], []
    for call in reply.calls:
        if is_object(call):
            block = {"type": "tool_call", "id": call.id, "name": call.name, "args": call.arguments}
            valid.append({"id": call.id, "name": call.name, "args": call.arguments})
        else:
            args = json.dumps(call.arguments, ensure_ascii=False)
            block = {"type": "invalid_tool_call", "id": call.id, "name": call.name, "args": args, "error": None}
            invalid.append({"id": call.id, "name": call.name, "args": args, "error": None})
        content.append(block)
    usage = reply.usage or {}
    read, write = int(usage.get("cache_read") or 0), int(usage.get("cache_write") or 0)
    tokens_in = int(usage.get("input") or 0) + read + write
    tokens_out = int(usage.get("output") or 0)
    return AIMessage(
        content=content,
        tool_calls=valid,
        invalid_tool_calls=invalid,
        usage_metadata={
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "total_tokens": tokens_in + tokens_out,
            "input_token_details": {"cache_read": read, "cache_creation": write},
        },
        response_metadata={
            "stopReason": reply.stop,
            "metrics": {"latencyMs": usage.get("latency_ms")},
            PORT: {"reasoning": dict(reply.reasoning), "thinking": reply.thinking, "carried": len(reply.carried)},
        },
    )
