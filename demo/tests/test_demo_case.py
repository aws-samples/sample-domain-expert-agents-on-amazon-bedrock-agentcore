"""The demo's case walks to its delivery on the engine, on each of two days: the lot assessed from the documents
rendered for that day, the dial-in signed off by the head barista, the price set by the café owner, the roaster order
held until the café owner approves it, and the card and the order delivered."""

from new_beans_case import Case, on_each_day


@on_each_day
def test_the_case_walks_to_its_delivery(day):
    case = Case(day).assessed().dialled_in().priced()
    e = case.engine
    held = case.order()
    approved = case.ok(e.approve("alex", held), "approve")
    result = e.case.result(approved.value["result"])
    assert result is not None and result.response == {
        "order_ref": "KR-O-0001",
        "lot": "KR-2611",
        "bags": 3,
        "kg": 15,
        "price_per_kg": "29.50",
        "total": "442.50",
        "currency": "EUR",
        "delivery": case.delivery,
    }
    case.establish("menu_and_order.order_ref", "KR-O-0001", [case.pointer(result.id, ["order_ref"])])
    case.act("complete", {})
    case.ok(e.confirm("alex", "new_beans.menu_and_order"), "confirm menu_and_order")
    parts = {
        "card": f"KR-2611 goes on the bar on {case.ready}: 18 g in, 40 g out, 29 s, at 2.90.",
        "order": f"Three 5 kg bags of KR-2611 for {case.delivery}, 442.50 EUR: a week's coffee.",
    }
    assert case.act("deliver", {"parts": parts}).ok


@on_each_day
def test_the_dates_the_case_works_with_follow_the_day(day):
    case = Case(day)
    documents = {name: case.engine.case.document(name).latest.text for name in ("bag-label", "delivery-note")}
    assert f"Roasted on: {case.roasted}" in documents["bag-label"]
    assert case.roasted < day.isoformat() < case.ready < case.delivery
