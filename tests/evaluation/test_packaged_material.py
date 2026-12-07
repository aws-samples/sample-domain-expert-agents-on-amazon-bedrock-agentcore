"""The generic packaged-material target (adapters.packaged): a read-only system over material packaged with a method
(§2.2), serving any part at any granularity, its version the hash of what it serves, its contract its own."""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))

from helpers import dump  # noqa: E402

from workflow_kernel.adapters.packaged import CONTRACTS, PackagedMaterial, contains, designates  # noqa: E402
from workflow_kernel.kernel.actions import unchecked  # noqa: E402
from workflow_kernel.kernel.ports import CallFailed  # noqa: E402

MATERIAL = {
    "items": {"i": {"note": "seven", "children": {"j": {"w": "3"}, "l": {}}}, "h": {"children": {}}},
    "tags": ["a", "b"],
}


def served(tmp_path, material=MATERIAL, name="k.yaml"):
    path = tmp_path / name
    path.write_text(material if isinstance(material, str) else dump(material))
    return path, PackagedMaterial.from_file(path)


def test_the_targets_version_is_the_sha256_of_the_material_it_serves(tmp_path):
    path, target = served(tmp_path)
    assert target.version == hashlib.sha256(path.read_bytes()).hexdigest() and target.name == "packaged-material"


def test_changed_material_is_a_new_version(tmp_path):
    _, first = served(tmp_path)
    _, second = served(tmp_path, {"items": {"i": {"children": {"h": {}}}}}, name="k2.yaml")
    assert first.version != second.version


def test_get_returns_any_part_at_any_granularity_with_its_content(tmp_path):
    _, target = served(tmp_path)
    assert target.call("get", {"path": []})["data"] == MATERIAL
    whole = target.call("get", {"path": ["items"]})
    assert whole == {"path": ["items"], "data": MATERIAL["items"], "keys": ["i", "h"]}  # a collection in one call
    assert "keys" not in target.call("get", {"path": ["tags"]})  # only a map lists its keys
    assert target.call("get", {"path": ["items", "i", "children"]})["keys"] == ["j", "l"]
    assert target.call("get", {"path": ["items", "i", "note"]}) == {"path": ["items", "i", "note"], "data": "seven"}


def test_outline_gives_the_structure_without_the_content(tmp_path):
    _, target = served(tmp_path)
    assert target.call("outline", {"path": ["items", "i"]}) == {
        "path": ["items", "i"],
        "outline": {"note": "text", "children": {"j": {"w": "text"}, "l": {}}},
    }
    assert target.call("outline", {}) == {
        "path": [],
        "outline": {
            "items": {"i": {"note": "text", "children": {"j": {"w": "text"}, "l": {}}}, "h": {"children": {}}},
            "tags": "list",
        },
    }
    assert target.call("get", {"path": ["tags", "[1]"]})["data"] == "b"


def test_a_path_that_names_no_part_fails_the_call(tmp_path):
    _, target = served(tmp_path)
    for request in ({"path": ["items", "q"]}, {"path": ["items", "i", "note", "x"]}, {"path": "items"}):
        with pytest.raises(CallFailed):
            target.call("get", request)
    with pytest.raises(CallFailed):
        target.call("outline", {"path": ["nothing"]})


def test_served_scalars_are_kept_as_written(tmp_path):
    _, target = served(tmp_path, "items:\n  i: {flag: yes, on: 2026-01-01, n: 3}\n")
    assert target.call("get", {"path": ["items", "i"]})["data"] == {"flag": "yes", "on": "2026-01-01", "n": "3"}


def test_the_contract_is_the_targets_own_and_within_what_the_act_check_asserts():
    target = PackagedMaterial.from_data(MATERIAL)
    assert target.contracts() == CONTRACTS and set(CONTRACTS) == set(target.operations()) == {"get", "outline"}
    assert all(not unchecked(c["input"]) for c in CONTRACTS.values())
    assert "keys" in CONTRACTS["get"]["description"] and "data" in CONTRACTS["get"]["description"]


def test_a_pointer_designates_a_part_of_the_material_or_an_items_id():
    response = PackagedMaterial.from_data(MATERIAL).call("get", {"path": ["items"]})
    assert designates(response, ["data"]) == (["items"], "part")
    assert designates(response, ["data", "i", "note"]) == (["items", "i", "note"], "part")
    assert designates(response, ["keys", "[1]"]) == (["items", "h"], "id")
    assert designates(response, ["keys"]) is None and designates(response, ["keys", "[9]"]) is None
    assert designates({"path": [], "outline": {}}, ["outline"]) is None
    assert contains(response, ["items", "i", "children", "j"]) and not contains(response, ["items", "q"])
    assert not contains(response, ["other", "i"])  # only parts under the response's own path
    assert not contains({"path": [], "outline": MATERIAL}, ["items"])
