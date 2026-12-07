"""The roaster, one of the demo's two fixture systems, as systems/roaster-fixture.md fixes it (specification §3 rule 9).

This is the pack's code, not the framework's: the framework loads it by its pinned hash and calls
`fixture(data, contracts)` with the set's data file, read as YAML, and the system's pinned contract file, read as JSON.
It imports only the standard library, and it reads no clock: it serves no calendar date, so a case runs on any day,
and a response depends only on the set's data and the calls made before it, so replay reproduces every response.
The approval of an order is the engine's (G10): the fixture sees only approved calls.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal

DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
BAGS = range(1, 21)


def money(value) -> str:
    """An amount as the record keeps it: a decimal string with two places (the record holds no float)."""
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def fixture(data: dict, contracts: dict | None = None) -> RoasterFixture:
    """The pack's fixture for the roaster: the set's data, and the contracts it publishes unchanged."""
    return RoasterFixture(data, contracts=contracts)


class RoasterFixture:
    """The roaster's trade desk: its lots' batch records, its price list, its delivery schedule, and its orders."""

    name = "roaster-fixture"

    def __init__(self, data: dict, version: str = "1", contracts: dict | None = None):
        lots = data.get("lots")
        if not isinstance(lots, dict) or not lots:
            raise ValueError("the fixture's data maps each lot to its batch record")
        self.version = version
        self.lots = json.loads(json.dumps(lots))
        self.prices = [
            {**p, "bag_kg": int(p["bag_kg"]), "price_per_kg": money(p["price_per_kg"])} for p in data.get("prices", [])
        ]
        self.schedule = json.loads(json.dumps(data.get("schedule", {})))
        self.orders = 0
        self._contracts = json.loads(json.dumps(contracts or {}))

    def operations(self):
        return frozenset({"batch", "prices", "schedule", "order"})

    def contracts(self) -> dict[str, dict]:
        return json.loads(json.dumps(self._contracts))

    def call(self, operation, request):
        if operation not in self.operations():
            return {"error": f"unknown operation {operation}"}
        if not isinstance(request, dict):
            return {"error": "a request is a map"}
        if operation == "batch":
            lot = request.get("lot")
            if lot not in self.lots:
                return {"error": f"unknown lot {lot}"}
            return {"lot": lot, **self.lots[lot]}
        if operation == "prices":
            return {"items": json.loads(json.dumps(self.prices))}
        if operation == "schedule":
            return json.loads(json.dumps(self.schedule))
        lot, bags, delivery = request.get("lot"), request.get("bags"), request.get("delivery")
        price = next((p for p in self.prices if p.get("lot") == lot), None)
        if lot not in self.lots or price is None:
            return {"error": f"unknown lot {lot}"}
        if not isinstance(bags, int) or isinstance(bags, bool) or bags not in BAGS:
            return {"error": "an order is 1 to 20 bags"}
        if not isinstance(delivery, str) or not DATE.match(delivery):
            return {"error": "a delivery date is written YYYY-MM-DD"}
        self.orders += 1
        kg = bags * price["bag_kg"]
        return {
            "order_ref": f"KR-O-{self.orders:04d}",
            "lot": lot,
            "bags": bags,
            "kg": kg,
            "price_per_kg": price["price_per_kg"],
            "total": money(Decimal(kg) * Decimal(price["price_per_kg"])),
            "currency": price.get("currency", "EUR"),
            "delivery": delivery,
        }
