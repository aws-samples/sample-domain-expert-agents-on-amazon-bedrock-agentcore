"""The event cursor (docs/architecture/host.md, 7): the client polls `{"act": "events", "since": N}` and takes every event
after N in journal order. N is held in memory only. An event at or before N is a duplicate and is dropped; a gap (an
event other than the next seq) is a fault, reported and never skipped, and the cursor does not move past it.
"""

from __future__ import annotations

from collections.abc import Iterable


class EventGap(Exception):
    """The host's events skip a seq: what the client holds would have a hole."""

    def __init__(self, expected: int, found: int):
        super().__init__(f"the events skip from {expected - 1} to {found}: event {expected} is missing")
        self.expected, self.found = expected, found


class EventCursor:
    def __init__(self, since: int = 0):
        if since < 0:
            raise ValueError("a cursor starts at 0 or after an event")
        self.since = since

    def request(self) -> dict:
        return {"act": "events", "since": self.since}

    def take(self, events: Iterable[dict]) -> list[dict]:
        """The new events, in order. EventGap if any is not the next seq; then nothing is taken."""
        fresh, at = [], self.since
        for event in sorted(events, key=lambda e: int(e["seq"])):
            seq = int(event["seq"])
            if seq <= at:
                continue  # a duplicate, or an event already taken
            if seq != at + 1:
                raise EventGap(at + 1, seq)
            fresh.append(event)
            at = seq
        self.since = at
        return fresh
