"""§1.1 Journal: the append-only, hash-chained log of every event (G8).

Each event is stored as one line, a record in canonical form:
`{seq, kind, at, data, prev, hash}`, and the genesis event also carries `canon`. `hash` is the SHA-256 of the
canonical form of the record without `hash`, so every event commits to its predecessor and to the canonical form.

**Canonical form "canon 1".** The genesis event names it, so a later form can coexist with re-verifying old chains.
- JSON, UTF-8, keys sorted by code point, no insignificant whitespace, no trailing newline in the hashed bytes.
- Every string is normalised to NFC.
- Values are strings, integers, lists, maps with string keys, and null. Floats and booleans are refused: numbers
  travel as their decimal strings, and yes/no as the strings "yes" and "no".
- `at` is the time the clock port supplied, as an ISO-8601 UTC string. The core never reads a clock itself.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .ports import Store

CANON = "1"
GENESIS = "0" * 64
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?Z\Z")


def normalise(value: Any) -> Any:
    """The value in canonical shape: NFC strings, and only the allowed types (TypeError otherwise)."""
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(f"{type(value).__name__} is not allowed in the canonical form")
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if value is None or isinstance(value, int):
        return value
    if isinstance(value, (list, tuple)):
        return [normalise(v) for v in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise TypeError("a map key must be a string")
            out[unicodedata.normalize("NFC", k)] = normalise(v)
        return out
    raise TypeError(f"{type(value).__name__} is not allowed in the canonical form")


def canonical(value: Any) -> bytes:
    """The canonical bytes of a value (canon 1)."""
    return json.dumps(normalise(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True)
class Event:
    seq: int
    kind: str
    at: str
    data: dict[str, Any]
    prev: str
    hash: str
    canon: str | None = None

    def record(self) -> dict[str, Any]:
        record = {
            "seq": self.seq,
            "kind": self.kind,
            "at": self.at,
            "data": self.data,
            "prev": self.prev,
            "hash": self.hash,
        }
        if self.canon is not None:
            record["canon"] = self.canon
        return record


def _hash(record: dict[str, Any]) -> str:
    return hashlib.sha256(canonical({k: v for k, v in record.items() if k != "hash"})).hexdigest()


class Journal:
    """Appends events to a store and reads them back. There is no update and no delete."""

    def __init__(self, store: Store):
        self._store = store
        self._events: list[Event] = []
        for line in store.lines():
            self._events.append(_event(json.loads(line)))

    def append(self, kind: str, at: str, data: dict[str, Any]) -> Event:
        if not TIME.match(at):
            raise ValueError(f"`at` must be an ISO-8601 UTC time, not {at!r}")
        seq = len(self._events) + 1
        record: dict[str, Any] = {
            "seq": seq,
            "kind": kind,
            "at": at,
            "data": normalise(data),
            "prev": self._events[-1].hash if self._events else GENESIS,
        }
        if seq == 1:
            record["canon"] = CANON
        record["hash"] = _hash(record)
        self._store.append(canonical(record))
        event = _event(record)
        self._events.append(event)
        return event

    def events(self) -> tuple[Event, ...]:
        return tuple(self._events)

    @property
    def head(self) -> int:
        return len(self._events)


def _event(record: dict[str, Any]) -> Event:
    return Event(
        record["seq"], record["kind"], record["at"], record["data"], record["prev"], record["hash"], record.get("canon")
    )


@dataclass(frozen=True)
class ChainProblem:
    seq: int
    problem: str


def verify(lines: Iterable[bytes]) -> tuple[ChainProblem, ...]:
    """Re-check a stored journal: canonical lines, consecutive sequence numbers, each hash, each link."""
    problems = []
    prev = GENESIS
    for position, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            problems.append(ChainProblem(position, "not a canonical record"))
            break
        seq = record.get("seq", position)
        if position == 1 and record.get("canon") != CANON:
            problems.append(ChainProblem(seq, f"the genesis event must name canon {CANON}"))
        try:
            if canonical(record) != line:
                problems.append(ChainProblem(seq, "the line is not in canonical form"))
        except TypeError as error:
            problems.append(ChainProblem(seq, f"not canonical: {error}"))
        if seq != position:
            problems.append(ChainProblem(seq, f"sequence number {seq} where {position} was expected"))
        if record.get("prev") != prev:
            problems.append(ChainProblem(seq, "prev does not match the predecessor's hash"))
        if record.get("hash") != _hash(record):
            problems.append(ChainProblem(seq, "hash does not match the record"))
        prev = record.get("hash")
    return tuple(problems)
