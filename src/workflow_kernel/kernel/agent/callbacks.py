"""The invoke's own callback handlers, each holding the scratch of the current model call alone: a model call starts
(`on_chat_model_start`, once per attempt) with nothing sent and no raw input.

- `TextDeltas` sends each text delta to the turn's sink as it arrives, and marks that text has gone out; what the sink
  raises is kept (`raised`), so each layer can tell it from a provider's failure and raise it again unchanged.
- `RawInput` collects each streamed call's raw input string from `tool_call_chunks`, for the strict parse.

Both set `raise_error`: what the sink raises (the host's stop when its caller has gone) stops the model call at that
delta, and a fault in either is the turn's fault, never a silently repaired input."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler


def _message(chunk: Any) -> Any:
    return getattr(chunk, "message", None)


class TextDeltas(BaseCallbackHandler):
    raise_error = True

    def __init__(self, sink: Callable[[str], None] | None = None):
        self.sink = sink
        self.begin()

    def begin(self) -> None:
        """A new model call, or a new attempt of one: no text sent yet."""
        self.text_sent = False
        self.raised: BaseException | None = None

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        self.begin()

    def on_llm_new_token(self, token: Any, *, chunk: Any = None, **kwargs: Any) -> None:
        content = getattr(_message(chunk), "content", None)
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "text":
                self.text_sent = True  # an empty delta counts, as today's adapter counts it
                if self.sink is not None:
                    try:
                        self.sink(block.get("text", ""))
                    except BaseException as error:
                        self.raised = error
                        raise


class RawInput(BaseCallbackHandler):
    raise_error = True

    def __init__(self) -> None:
        self.begin()

    def begin(self) -> None:
        """A new model call, or a new attempt of one: no raw input yet."""
        self._parts: dict[Any, dict] = {}
        self.raw: dict[str, str] = {}

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        self.begin()

    def on_llm_new_token(self, token: Any, *, chunk: Any = None, **kwargs: Any) -> None:
        for part in getattr(_message(chunk), "tool_call_chunks", None) or []:
            slot = self._parts.setdefault(part.get("index"), {"id": None, "args": ""})
            slot["id"] = part.get("id") or slot["id"]
            slot["args"] += part.get("args") or ""

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        self.raw = {slot["id"]: slot["args"] for slot in self._parts.values() if slot["id"]}
