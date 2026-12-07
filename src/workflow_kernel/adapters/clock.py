"""The wall clock, for a host: the time as an ISO-8601 UTC string (the kernel's Clock port)."""

from __future__ import annotations

from datetime import UTC, datetime


class UtcClock:
    def now(self) -> str:
        return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
