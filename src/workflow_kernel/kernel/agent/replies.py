"""An `AIMessage` read as the kernel's reply (kernel.conversation.ModelReply), from the documented fields alone: its
text, its calls in reply order with each value as sent (messages.calls_of: the strict parse of the raw input), its four
usage components un-summed from `usage_metadata`, its stop and latency from `response_metadata`, and its reasoning."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage

from ..conversation import ModelReply
from .messages import calls_of, carried_of, text_of
from .port import PORT


def read(message: AIMessage, raw: dict[str, str] | None = None) -> ModelReply:
    meta = message.response_metadata or {}
    usage: dict[str, Any] = dict(message.usage_metadata or {})
    details: dict[str, Any] = dict(usage.get("input_token_details") or {})
    read_ = int(details.get("cache_read") or 0)
    write = sum(
        int(details.get(k) or 0) for k in ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
    )
    latency = (meta.get("metrics") or {}).get("latencyMs")
    if isinstance(latency, list):  # Converse wraps it in a list
        latency = latency[0] if latency else None
    port = meta.get(PORT)
    carried = carried_of(message)
    if port is not None:
        reasoning, thinking = dict(port["reasoning"]), port["thinking"]
        carried = carried[: port["carried"]]
    else:
        reasoning, thinking = _reasoning(message)
    return ModelReply(
        text=text_of(message),
        calls=calls_of(message, raw),
        usage={
            "input": int(usage.get("input_tokens") or 0) - read_ - write,
            "output": int(usage.get("output_tokens") or 0),
            "cache_read": read_,
            "cache_write": write,
            "latency_ms": latency,
        },
        stop=meta.get("stopReason"),
        reasoning=reasoning,
        thinking=thinking,
        carried=carried,
    )


def _reasoning(message: AIMessage) -> tuple[dict, str]:
    """What reasoning came back, from the standard reasoning blocks: blocks, characters, signed, redacted; and the
    readable thinking."""
    blocks = [b for b in message.content_blocks if b.get("type") == "reasoning"]
    texts = [str(b.get("reasoning") or "") for b in blocks]
    extras: list[dict[str, Any]] = [dict(b.get("extras") or {}) for b in blocks]  # type: ignore[call-overload]
    return (
        {
            "blocks": len(blocks),
            "chars": sum(len(t) for t in texts),
            "signed": sum(1 for e in extras if e.get("signature")),
            "redacted": sum(1 for e in extras if "redacted_content" in e),
        },
        "\n".join(t for t in texts if t),
    )
