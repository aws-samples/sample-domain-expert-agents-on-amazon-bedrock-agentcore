"""The café's back office, the demo's other fixture system, as systems/cafe-fixture.md fixes it (specification §3
rule 9).

This is the pack's code, not the framework's: the framework loads it by its pinned hash and calls
`fixture(data, contracts)` with the set's data file, read as YAML, and the system's pinned contract file, read as JSON.
It imports only the standard library, reads no clock and serves no calendar date: its sales go by weeks ago. Every
operation is a read, so its responses depend only on the set's data.
"""

from __future__ import annotations

import json


def decimal(value) -> str:
    """A quantity or an amount as the record keeps it: a decimal string, as the set's data writes it (the record holds
    no float)."""
    text = str(value)
    float(text)  # a number, or the data is refused
    return text


def fixture(data: dict, contracts: dict | None = None) -> CafeFixture:
    """The pack's fixture for the café: the set's data, and the contracts it publishes unchanged."""
    return CafeFixture(data, contracts=contracts)


class CafeFixture:
    """The café's till and stock book: its weekly sales, its stock, its menu, and its dial-in log."""

    name = "cafe-fixture"

    def __init__(self, data: dict, version: str = "1", contracts: dict | None = None):
        sales = data.get("sales")
        if not isinstance(sales, list) or not sales:
            raise ValueError("the fixture's data lists the weekly sales, the latest week first")
        self.version = version
        self.data = json.loads(json.dumps(data))
        self.data["sales"] = [{**w, "espresso_drinks": int(w["espresso_drinks"])} for w in self.data["sales"]]
        stock = self.data.get("stock", {})
        if stock:
            stock["coffee_kg"] = decimal(stock["coffee_kg"])
            stock["bags"] = [{**b, "kg": decimal(b["kg"])} for b in stock.get("bags", [])]
        self.data["menu"] = [{**m, "price": decimal(m["price"])} for m in self.data.get("menu", [])]
        self._contracts = json.loads(json.dumps(contracts or {}))

    def operations(self):
        return frozenset({"sales", "stock", "menu", "dial_ins"})

    def contracts(self) -> dict[str, dict]:
        return json.loads(json.dumps(self._contracts))

    def call(self, operation, request):
        if operation not in self.operations():
            return {"error": f"unknown operation {operation}"}
        if not isinstance(request, dict):
            return {"error": "a request is a map"}
        if operation == "sales":
            return {"weeks": [{"weeks_ago": i, **week} for i, week in enumerate(self.data["sales"], 1)]}
        if operation == "stock":
            return json.loads(json.dumps(self.data.get("stock", {})))
        if operation == "menu":
            return {"items": json.loads(json.dumps(self.data.get("menu", [])))}
        return {"entries": json.loads(json.dumps(self.data.get("dial_ins", [])))}
