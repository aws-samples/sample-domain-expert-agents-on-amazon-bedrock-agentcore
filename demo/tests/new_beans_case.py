"""The demo pack's tests' helpers: its index and set loaded, a case of new_beans on the engine, and the case walked to
each stage as a careful agent would, under a frozen clock on a given day. Nothing here reads the wall clock."""

from __future__ import annotations

import datetime as dt
import importlib.util
from pathlib import Path

import pytest

from workflow_kernel.kernel.engine import Engine
from workflow_kernel.kernel.folders import FsFolder
from workflow_kernel.packs import targets
from workflow_kernel.packs.pack import load, load_index

DEMO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("new_beans_render", DEMO / "render.py")
assert _spec is not None and _spec.loader is not None
#: The demo's renderer (demo/render.py), loaded from its file: the pack is no package.
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)

SET = DEMO / "sets" / "new-beans"
METHOD = DEMO / "methods" / "new_beans"
#: Two "today"s the tests run on: a Monday, and a Saturday, so that the next delivery falls across a weekend.
DAYS = (dt.date(2026, 3, 2), dt.date(2026, 7, 18))
DOCUMENTS = ("bag-label", "delivery-note", "spec-sheet", "house-standard")


class Store:
    """An in-memory journal: lines only."""

    def __init__(self):
        self._lines: list[bytes] = []

    def append(self, line: bytes) -> None:
        self._lines.append(line)

    def lines(self):
        return iter(list(self._lines))


class FrozenClock:
    """The day it is given, at 09:00, one second further at each read: never the wall clock."""

    def __init__(self, day: dt.date):
        self.day, self.tick = day, 0

    def now(self) -> str:
        self.tick += 1
        return f"{self.day.isoformat()}T09:{self.tick // 60:02d}:{self.tick % 60:02d}Z"


def loaded():
    index, problems = load_index(DEMO)
    assert index is not None and problems == [], problems
    pack, problems = load(SET, index=index)
    assert pack is not None and problems == [], problems
    return index, pack


def next_delivery(day: dt.date) -> dt.date:
    """The Thursday after the roaster's next cut-off, Tuesday 12:00, for an order placed on `day` at 09:00: a Tuesday's
    order still makes that week's cut-off."""
    return day + dt.timedelta(days=(1 - day.weekday()) % 7 + 2)


class Case:
    """A case of new_beans on `day`: sam opened it, joined the method, bound themself to head_barista and alex to
    cafe_owner, and brought the four documents rendered for that day."""

    def __init__(self, day: dt.date):
        _, pack = loaded()
        self.day = day
        self.targets = targets(pack)
        self.engine = Engine(Store(), FrozenClock(day), targets=self.targets)
        e = self.engine
        assert e.open_case("sam").ok and e.join("sam", FsFolder(METHOD)).ok
        assert e.bind("sam", "sam", "head_barista").ok and e.bind("sam", "alex", "cafe_owner").ok
        documents = render.render(day)
        for name in DOCUMENTS:
            assert e.add_document("sam", name, documents[f"{name}.md"]).ok
        self.roasted = (day - dt.timedelta(days=5)).isoformat()
        self.ready = (day + dt.timedelta(days=2)).isoformat()
        self.delivery = next_delivery(day).isoformat()

    def ok(self, outcome, what: str):
        assert outcome.ok, (what, outcome.reasons)
        return outcome

    def act(self, action: str, args: dict):
        return self.ok(self.engine.act(action, args), action)

    def establish(self, expectation: str, value, evidence: list, **more):
        args = {"expectation": f"new_beans.{expectation}", "state": "established", "value": value, "evidence": evidence}
        return self.act("establish", {**args, **more})

    @staticmethod
    def quote(document: str, passage: str) -> dict:
        return {"quote": {"document": document, "version": 1, "passage": passage}}

    @staticmethod
    def pointer(result: str, path: list[str]) -> dict:
        return {"pointer": {"result": result, "path": path}}

    @staticmethod
    def claim(expectation: str) -> dict:
        return {"claim": {"id": f"new_beans.{expectation}", "revision": 1}}

    def assessed(self) -> Case:
        """The lot assessed and confirmed by the head barista: the focus is on dial_in."""
        e = self.engine
        self.act("focus", {"stage": "new_beans.assess"})
        batch = self.act("new_beans__roaster__batch", {"lot": "KR-2611"}).value["result"]
        dials = self.act("new_beans__cafe__dial_ins", {}).value["result"]
        self.establish("assess.lot", "KR-2611", [self.pointer(batch, ["lot"])])
        self.establish("assess.roasted", self.roasted, [self.quote("bag-label", f"Roasted on: {self.roasted}")])
        rest = "Rest the coffee for 7 to 21 days after roasting before it goes on the bar."
        self.establish("assess.rest", "7 to 21 days after roasting", [self.quote("spec-sheet", rest)])
        recipe = "18 g in, 40 to 42 g out, in 27 to 30 seconds."
        self.establish("assess.recommended", recipe, [self.quote("spec-sheet", recipe)])
        self.establish(
            "assess.ready_from",
            self.ready,
            [self.claim("assess.roasted"), self.claim("assess.rest")],
            reasons="Seven days' rest from the roast date on the bag.",
        )
        self.establish(
            "assess.start_grind",
            "13",
            [self.pointer(dials, ["entries", "[0]", "grind"])],
            reasons="The last washed Kenyan went on at 14; a dense Kenyan wants a little finer.",
        )
        self.act("complete", {})
        self.ok(e.confirm("sam", "new_beans.assess"), "confirm assess")
        assert e.case.focus == ("new_beans", "dial_in")
        return self

    def shots(self) -> tuple[str, str]:
        """The head barista's two shots, posted and recorded with their extraction yields."""
        e = self.engine
        s1 = self.ok(e.post("sam", "First: 18.0 g in, 41.2 g out, 22 seconds, TDS 7.9. Sour and thin."), "s1").value
        s2 = self.ok(e.post("sam", "Second: 18.0 g in, 40.1 g out, 29 seconds, TDS 9.6. Sweet, balanced."), "s2").value
        self.establish("dial_in.shots", ["shot-1", "shot-2"], [{"message": s1}, {"message": s2}])
        band = self.quote(
            "house-standard", "Extraction yield is the yield's weight times its TDS, divided by the dose's weight."
        )
        for record, message, (dose, out, time, tds, extraction) in (
            ("shot-1", s1, ("18.0", "41.2", "22", "7.9", "18.1")),
            ("shot-2", s2, ("18.0", "40.1", "29", "9.6", "21.4")),
        ):
            for attribute, value in (("dose", dose), ("yield", out), ("time", time), ("tds", tds)):
                self.establish("dial_in.shots", value, [{"message": message}], record=record, attribute=attribute)
            self.establish(
                "dial_in.shots",
                extraction,
                [{"message": message}, band],
                record=record,
                attribute="extraction",
                reasons=f"{out} x {tds} / {dose}",
            )
        return s1, s2

    def dialled_in(self) -> Case:
        """The dial-in signed off by the head barista: the focus is on menu_and_order."""
        e = self.engine
        s1, s2 = self.shots()
        self.establish(
            "dial_in.diagnosis",
            "the first ran fast and sour; the second sits in the band",
            [{"message": s1}, {"message": s2}],
            reasons="22 s at 18.1 percent, then 29 s at 21.4.",
        )
        self.establish(
            "dial_in.correction",
            "none: the second shot is on recipe",
            [{"message": s2}],
            reasons="In the band and in time.",
        )
        signed = self.ok(
            e.post("sam", f"Sign it off: 18 g in, 40 g out, 29 seconds, grind 12. On the bar from {self.ready}."),
            "sign",
        ).value
        self.establish("dial_in.recipe", "18 g in, 40 g out, 29 s, grind 12", [{"message": signed}])
        self.establish("dial_in.live_from", self.ready, [{"message": signed}])
        self.act("complete", {})
        self.ok(e.confirm("sam", "new_beans.dial_in"), "confirm dial_in")
        assert e.case.focus == ("new_beans", "menu_and_order")
        return self

    def priced(self) -> Case:
        """Everything of menu_and_order but the order: its facts, judgements and the café owner's price."""
        e = self.engine
        sales = self.act("new_beans__cafe__sales", {}).value["result"]
        stock = self.act("new_beans__cafe__stock", {}).value["result"]
        prices = self.act("new_beans__roaster__prices", {}).value["result"]
        schedule = self.act("new_beans__roaster__schedule", {}).value["result"]
        self.establish(
            "menu_and_order.weekly_drinks", "701", [self.pointer(sales, ["weeks"])], reasons="The eight weeks' average."
        )
        self.establish("menu_and_order.stock", "3.5", [self.pointer(stock, ["coffee_kg"])])
        self.establish("menu_and_order.price_per_kg", "29.50", [self.pointer(prices, ["items", "[0]", "price_per_kg"])])
        self.establish(
            "menu_and_order.delivery",
            self.delivery,
            [self.pointer(schedule, ["delivers"]), self.pointer(schedule, ["cut_off"])],
            reasons="The next Thursday the Tuesday cut-off still allows.",
        )
        self.establish(
            "menu_and_order.order_size",
            "15",
            [self.claim("menu_and_order.weekly_drinks"), self.quote("house-standard", "rounded up to whole bags.")],
            reasons="701 drinks at 18 g is 12.6 kg; with 10 percent, 13.9 kg: three 5 kg bags.",
        )
        self.establish(
            "menu_and_order.cost_per_drink",
            "0.53",
            [self.claim("menu_and_order.price_per_kg"), self.claim("dial_in.recipe")],
            reasons="18 g at 29.50 a kilogram.",
        )
        price = self.ok(e.post("alex", "At 0.53 a drink, put the espresso at 2.90."), "price").value
        self.establish("menu_and_order.menu_price", "2.90", [{"message": price}])
        return self

    def order(self, bags: int = 3) -> str:
        """The roaster order, as the agent asks for it: held for the café owner. Returns the held call."""
        args = {"lot": "KR-2611", "bags": bags, "delivery": self.delivery}
        return self.act("new_beans__roaster__order", args).value["held"]


#: The parametrisation every walk takes: each of the two days.
on_each_day = pytest.mark.parametrize("day", DAYS, ids=[d.isoformat() for d in DAYS])
