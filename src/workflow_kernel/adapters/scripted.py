"""A scripted agent for the model port: replies from a script, for clause tests and the framework's own tests."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ..kernel.conversation import ModelReply, ModelRequest, ToolCall


def say(text: str) -> ModelReply:
    return ModelReply(text=text)


def call(*actions: tuple[str, object], text: str = "") -> ModelReply:
    return ModelReply(text=text, calls=tuple(ToolCall(f"t{i}", name, args) for i, (name, args) in enumerate(actions)))


class Scripted:
    """Replies in order. A script entry may be a function of the request, to act on what the envelope shows.
    Once the script is spent, it replies with empty text."""

    def __init__(self, script: Iterable[ModelReply | Callable[[ModelRequest], ModelReply]]):
        self._script = list(script)
        self.requests: list[ModelRequest] = []

    def step(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        if not self._script:
            return ModelReply()
        entry = self._script.pop(0)
        return entry(request) if callable(entry) else entry
