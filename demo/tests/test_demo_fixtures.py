"""The demo's two fixture systems, as their specifications fix them: every request and response meets the system's
pinned contract; a response depends only on the set's data and the calls before it, and serves no calendar date but
the delivery an order asks for; a bad request is an error result, never a raise; the code runs only as its pinned
bytes; and it imports only the standard library and reads no clock."""

import ast
import json
import re
import shutil
import sys

import pytest
from new_beans_case import DEMO, loaded

from workflow_kernel.kernel.actions import check
from workflow_kernel.packs import fixture_pin, fixtures, targets
from workflow_kernel.packs.pack import load_index

ORDER = {"lot": "KR-2611", "bags": 3, "delivery": "2026-03-05"}
CALLS = {
    "roaster": [("batch", {"lot": "KR-2611"}), ("prices", {}), ("schedule", {}), ("order", ORDER), ("order", ORDER)],
    "cafe": [("sales", {}), ("stock", {}), ("menu", {}), ("dial_ins", {})],
}
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def bound(system: str):
    return targets(loaded()[1])[system]


@pytest.mark.parametrize("system", sorted(CALLS))
def test_every_request_and_response_meets_the_systems_pinned_contract(system):
    _, pack = loaded()
    contract = json.loads(pack.contracts[system].read_text())
    target = bound(system)
    assert set(target.operations()) == set(contract) == {operation for operation, _ in CALLS[system]}
    assert target.contracts() == contract
    for operation, request in CALLS[system]:
        assert check(request, contract[operation]["input"], f"{operation} request") == []
        response = target.call(operation, request)
        assert "error" not in response, response
        assert check(response, contract[operation]["output"], f"{operation} response") == []


@pytest.mark.parametrize("system", sorted(CALLS))
def test_a_response_depends_only_on_the_data_and_the_calls_before_it(system):
    first, second = bound(system), bound(system)
    assert [first.call(*c) for c in CALLS[system]] == [second.call(*c) for c in CALLS[system]]


def test_the_roasters_orders_are_numbered_in_the_order_they_are_placed_and_priced_from_its_list():
    roaster = bound("roaster")
    placed = [roaster.call("order", {**ORDER, "bags": bags}) for bags in (3, 4)]
    assert [(p["order_ref"], p["kg"], p["price_per_kg"], p["total"]) for p in placed] == [
        ("KR-O-0001", 15, "29.50", "442.50"),
        ("KR-O-0002", 20, "29.50", "590.00"),
    ]


@pytest.mark.parametrize("system", sorted(CALLS))
def test_no_read_serves_a_calendar_date(system):
    target = bound(system)
    for operation, request in CALLS[system]:
        if operation != "order":
            assert not DATE.search(json.dumps(target.call(operation, request))), operation


def test_a_bad_request_is_an_error_result_and_places_no_order():
    roaster, cafe = bound("roaster"), bound("cafe")
    assert roaster.call("batch", {"lot": "KR-0000"}) == {"error": "unknown lot KR-0000"}
    for bags in (0, 21, True, "3"):
        assert roaster.call("order", {**ORDER, "bags": bags}) == {"error": "an order is 1 to 20 bags"}
    assert roaster.call("order", {**ORDER, "delivery": "5 March"}) == {"error": "a delivery date is written YYYY-MM-DD"}
    assert roaster.call("order", {**ORDER, "lot": "KR-0000"}) == {"error": "unknown lot KR-0000"}
    assert roaster.call("roast", {}) == {"error": "unknown operation roast"}
    assert cafe.call("sales", []) == {"error": "a request is a map"}
    assert roaster.call("order", ORDER)["order_ref"] == "KR-O-0001"


@pytest.mark.parametrize("system", sorted(CALLS))
def test_the_fixture_code_runs_only_as_its_pinned_bytes(system, tmp_path):
    _, pack = loaded()
    code = pack.fixtures[system].code
    changed = tmp_path / code.name
    changed.write_bytes(code.read_bytes() + b"\n# changed\n")
    with pytest.raises(ValueError, match="not the pinned"):
        fixtures.load_module(changed, fixture_pin(pack, system))


@pytest.mark.parametrize("part", ["roaster-fixture.md", "roaster.py", "cafe-fixture.md", "cafe.py"])
def test_the_index_refuses_a_fixture_whose_specification_or_code_does_not_match_its_pin(part, tmp_path):
    copy = tmp_path / "demo"
    shutil.copytree(DEMO, copy, ignore=shutil.ignore_patterns("__pycache__", "tests"))
    path = copy / "systems" / part
    path.write_text(path.read_text() + "\n")
    index, problems = load_index(copy)
    assert any(f"systems/{part}" in p for p in problems), problems


def imports(tree: ast.AST) -> set[str]:
    named = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    named |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    return {name.split(".")[0] for name in named}


@pytest.mark.parametrize("code", ["roaster.py", "cafe.py"])
def test_the_fixture_code_imports_only_the_standard_library_and_reads_no_clock(code):
    tree = ast.parse((DEMO / "systems" / code).read_text())
    assert imports(tree) <= set(sys.stdlib_module_names)
    assert not imports(tree) & {"datetime", "time", "calendar", "zoneinfo"}
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {"now", "today", "utcnow", "monotonic", "perf_counter"}
