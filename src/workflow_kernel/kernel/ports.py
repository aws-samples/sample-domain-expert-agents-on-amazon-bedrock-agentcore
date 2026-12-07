"""The kernel's ports (docs/architecture/components.md). The core defines them and contains no adapter."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Protocol, runtime_checkable


class CallFailed(Exception):
    """A target's signal that a call failed (§1.1): the engine records the call as failed, with this reason, and no
    pointer resolves into it. An MCP tool result marked isError maps to it."""


@runtime_checkable
class Target(Protocol):
    """A callable target that an installation binds a `system` name to (§3, rule 9). The engine invokes it, records
    every call with the target's name and version (§1.1 Integration result), and records the contracts it publishes
    with that version (G8). The binding passes the contracts unchanged and authors none."""

    name: str
    version: str

    def operations(self) -> frozenset[str]: ...

    def call(self, operation: str, request: Any) -> Any:
        """The target's response; CallFailed when the call fails (§1.1)."""
        ...

    def contracts(self) -> dict[str, dict]:
        """The contract the target publishes for each operation, as {operation: {description, input,
        output}} with JSON schemas, passed through unchanged. A target that publishes none returns {}."""
        ...


class Clock(Protocol):
    """The time, as an ISO-8601 UTC string. The core never reads a clock itself."""

    def now(self) -> str: ...


class Store(Protocol):
    """Where a case's journal lives: one canonical record per line, appended, never rewritten."""

    def append(self, line: bytes) -> None: ...

    def lines(self) -> Iterator[bytes]: ...


class Model(Protocol):
    """One model step: a request in, a reply out (kernel.conversation)."""

    def step(self, request: Any) -> Any: ...
