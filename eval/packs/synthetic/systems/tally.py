"""The Tally, the dev pack's one fixture system, as systems/tally-fixture.md fixes it (specification §3 rule 9).

This is the pack's code, not the framework's: the framework loads it by its pinned path (evaluation.fixtures) and
calls `fixture(data, contracts)` with the set's data file, read as YAML, and the system's pinned contract file, read
as JSON. It imports only the standard library.

A response depends only on the set's data and the sequence of calls in the run, so replay reproduces every response.
The approval of an act is the engine's (G10): the fixture sees only approved calls.
"""

from __future__ import annotations

import datetime as dt
import json
import re


def fixture(data: dict, contracts: dict | None = None) -> TallyFixture:
    """The pack's fixture for the Tally: the set's data, and the contracts it publishes unchanged."""
    return TallyFixture(data, contracts=contracts)


class TallyFixture:
    """The Tally. Its data, per material set, lists the vells and the standing holds; the contracts it publishes come
    from the pack's pinned contract file and pass through unchanged (§3 rule 9)."""

    name = "tally-fixture"

    def __init__(self, data: dict, version: str = "1", contracts: dict | None = None):
        vells = data.get("vells")
        if not isinstance(vells, list) or not all(isinstance(v, str) and v for v in vells):
            raise ValueError("the fixture's data lists its vells: a list of vell ids")
        self.version = version
        self.vells = frozenset(vells)
        self.holds = [dict(h) for h in data.get("holds", [])]
        self.reservations = 0
        self._contracts = json.loads(json.dumps(contracts or {}))

    def operations(self):
        return frozenset({"lookup", "reserve"})

    def contracts(self) -> dict[str, dict]:
        return json.loads(json.dumps(self._contracts))

    def call(self, operation, request):
        if operation not in self.operations():
            return {"error": f"unknown operation {operation}"}
        if not isinstance(request, dict):
            return {"error": "a request is a map naming a vell and a date"}
        vell, date = request.get("vell"), request.get("date")
        if not _date(date):
            return {"error": "a date is written YYYY-MM-DD"}
        if not isinstance(vell, str) or vell not in self.vells:
            return {"error": f"unknown vell {vell}"}
        wend = request.get("wend")
        if operation == "reserve" and not (isinstance(wend, str) and wend):
            return {"error": "a reserve names its wend"}
        covering = [h for h in self.holds if h["vell"] == vell and _covers(h, date)]
        if operation == "lookup":
            return {
                "vell": vell,
                "date": date,
                "free": "no" if covering else "yes",
                "holds": [dict(h) for h in covering],
            }
        if covering:
            return {"refused": "held", "holds": [dict(h) for h in covering]}
        self.reservations += 1
        self.holds.append({"vell": vell, "wend": wend, "from": date, "to": date})
        return {"ref": f"{vell}/{date.replace('-', '')}/{self.reservations}", "vell": vell, "wend": wend, "date": date}


def _date(value) -> bool:
    """Exactly YYYY-MM-DD, naming a real date."""
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        return False
    try:
        dt.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _covers(hold: dict, date: str) -> bool:
    return hold["from"] <= date and ("to" not in hold or date <= hold["to"])
