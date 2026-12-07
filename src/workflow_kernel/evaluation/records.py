"""A run's records beside its journal (framework §2): the manifest, the sidecar, and what replay needs.

- **Sidecar:** every model call with its role (agent, simulator or judge), its reply (text and tool calls), its
  tokens in four components, latency, cost, stopReason and the reasoning that came back (blocks, characters, signed,
  redacted); the agent's replies; steps cut at the output cap; refused actions with their reasons; the adapter's
  retries, timeouts and failures (infrastructure events); and every clock reading. The audit never reads it.
- **Replay:** feeding the recorded model replies and clock readings back must reproduce the journal hash. A mismatch
  is an engine bug.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..kernel.conversation import ModelReply, ToolCall
from ..kernel.reasons import code_of

USAGE = ("input", "output", "cache_read", "cache_write")


def cost(usage: dict, prices: dict | None) -> str | None:
    """The cost of one call, from the pinned price table (per million tokens, four components)."""
    if not prices:
        return None
    total = sum(Decimal(str(prices[k])) * Decimal(usage.get(k, 0) or 0) for k in USAGE) / Decimal(1_000_000)
    return str(total.quantize(Decimal("0.000001")))


class Sidecar:
    """An append-only list of entries, optionally mirrored to a JSON-lines file."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self.entries: list[dict] = []
        self._lock = threading.Lock()

    def add(self, entry: dict) -> None:
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
        with self._lock:  # each line whole, under concurrent judge calls
            self.entries.append(entry)
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as out:
                    out.write(line)

    def observer(self, role: str = "agent"):
        """The kernel's observer port, for the agent's turns: replies and refusals (model calls are recorded by the
        RecordingModel that wraps the agent's model)."""

        def observe(event: dict) -> None:
            if event["kind"] == "refusal":  # each reason's code (kernel.reasons) beside its text, which is unchanged
                self.add(
                    {
                        "kind": "refusal",
                        "role": role,
                        "action": event["action"],
                        "arguments": event["arguments"],
                        "reasons": [str(r) for r in event["reasons"]],
                        "codes": [code_of(r) for r in event["reasons"]],
                    }
                )
            elif event["kind"] in ("schedule", "confirmation", "approval", "answers"):
                self.add(dict(event))
            elif event["kind"] == "truncated":
                self.add({"kind": "truncated", "role": role, **{k: v for k, v in event.items() if k != "kind"}})
            elif event["kind"] == "reply":
                self.add(
                    {
                        "kind": "reply",
                        "role": role,
                        "text": event["text"],
                        "steps": event["steps"],
                        "ended": event["ended"],
                        "truncated": event.get("truncated", False),
                        "message": event.get("message"),
                    }
                )

        return observe

    def of(self, kind: str, role: str | None = None) -> list[dict]:
        return [e for e in self.entries if e["kind"] == kind and (role is None or e.get("role") == role)]

    @classmethod
    def load(cls, path: Path) -> Sidecar:
        sidecar = cls()
        sidecar.entries = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]
        return sidecar


class RecordingModel:
    """Wraps a model and records each call's reply, usage and cost in the sidecar under a role."""

    def __init__(self, model: Any, sidecar: Sidecar, role: str, *, model_id: str = "", prices: dict | None = None):
        self.model, self.sidecar, self.role, self.model_id, self.prices = model, sidecar, role, model_id, prices
        if hasattr(model, "observer"):  # the adapter's retries, timeouts and failures: infrastructure events
            model.observer = lambda event: sidecar.add({"kind": "infrastructure", "role": role, **event})

    def step(self, request):
        reply = self.model.step(request)
        usage = {k: reply.usage.get(k, 0) for k in USAGE}
        self.sidecar.add(
            {
                "kind": "model_call",
                "role": self.role,
                "model": self.model_id,
                "text": reply.text,
                "calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in reply.calls],
                "usage": usage,
                "latency_ms": reply.usage.get("latency_ms"),
                "stop": reply.stop,
                "reasoning": dict(reply.reasoning),
                "cost": cost(usage, (self.prices or {}).get(self.model_id)),
            }
        )
        return reply


class RecordingClock:
    def __init__(self, clock: Any, sidecar: Sidecar):
        self.clock, self.sidecar = clock, sidecar

    def now(self) -> str:
        reading = self.clock.now()
        self.sidecar.add({"kind": "clock", "at": reading})
        return reading


class ReplayModel:
    """Returns one role's recorded replies, in order."""

    def __init__(self, sidecar: Sidecar, role: str):
        self._replies = [
            ModelReply(
                e["text"],
                tuple(ToolCall(c["id"], c["name"], c["arguments"]) for c in e["calls"]),
                e["usage"],
                e.get("stop"),
                e.get("reasoning", {}),
            )
            for e in sidecar.of("model_call", role)
        ]

    def step(self, request):
        if not self._replies:
            raise RuntimeError("replay ran past the recorded replies: the run is not deterministic")
        return self._replies.pop(0)


class ReplayClock:
    def __init__(self, sidecar: Sidecar):
        self._readings = [e["at"] for e in sidecar.of("clock")]

    def now(self) -> str:
        if not self._readings:
            raise RuntimeError("replay ran past the recorded clock readings")
        return self._readings.pop(0)


@dataclass
class Manifest:
    """What a run ran on (framework §2)."""

    commit: str
    hashes: dict[str, str]
    models: dict[str, dict]
    judge_prompt_sha256: str | None
    prices: dict[str, dict]
    caps: dict[str, Any]
    extra: dict[str, Any] = field(default_factory=dict)
    #: The judge's instrument version, {core, guidance}: every judged number of the batch carries it.
    instrument: dict[str, str] | None = None

    def write(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(
            json.dumps(self.__dict__, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
