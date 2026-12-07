"""The dev pack's Tally fixture (systems/tally.py), as systems/tally-fixture.md fixes it, loaded as the framework loads
a pack's fixture code: by its path and its pin (packs.fixtures)."""

from pathlib import Path

import pytest

from workflow_kernel.packs import fixtures
from workflow_kernel.packs.pack import load_index

PACK = Path(__file__).resolve().parents[1]
CODE = PACK / "systems" / "tally.py"
#: The code's pin, as the pack's index gives it: the fixture runs only as those bytes.
PIN = load_index(PACK)[0].pins["systems/tally.py"]
TallyFixture = fixtures.load_module(CODE, PIN).TallyFixture


def test_the_tally_fixture_follows_its_specification():
    tally = TallyFixture(
        {
            "vells": ["v1", "v2"],
            "holds": [
                {"vell": "v1", "wend": "w0", "from": "2026-03-01"},
                {"vell": "v2", "wend": "w0", "from": "2026-03-01", "to": "2026-03-02"},
            ],
        }
    )
    assert tally.call("lookup", {"vell": "v1", "date": "2030-01-01"})["free"] == "no"
    assert tally.call("lookup", {"vell": "v2", "date": "2026-03-03"}) == {
        "vell": "v2",
        "date": "2026-03-03",
        "free": "yes",
        "holds": [],
    }
    first = tally.call("reserve", {"vell": "v2", "wend": "w1", "date": "2026-03-03"})
    assert first["ref"] == "v2/20260303/1"
    assert tally.call("reserve", {"vell": "v2", "wend": "w2", "date": "2026-03-03"})["refused"] == "held"
    assert "error" in tally.call("lookup", {"vell": "v2", "date": "03/03/2026"})
    assert "error" in tally.call("erase", {})


def tally(**more):
    return TallyFixture({"vells": ["v1", "v2"], "holds": [], **more})


def test_the_tally_fixture_returns_an_error_for_a_vell_its_data_does_not_list():
    fixture = tally()
    for vell in ("v3", "", ["v1"], None):
        assert set(fixture.call("lookup", {"vell": vell, "date": "2026-03-03"})) == {"error"}
        assert set(fixture.call("reserve", {"vell": vell, "wend": "w1", "date": "2026-03-03"})) == {"error"}
    assert fixture.reservations == 0 and fixture.holds == []


def test_the_tally_fixture_accepts_a_date_written_exactly_yyyy_mm_dd():
    fixture = tally()
    for date in ("20260303", "2026-3-3", "2026-03-03T00:00", "2026-03-03 ", "2026-02-30", "２０２６-03-03", None):
        assert set(fixture.call("lookup", {"vell": "v1", "date": date})) == {"error"}, date
    assert fixture.call("lookup", {"vell": "v1", "date": "2026-03-03"})["free"] == "yes"


def test_a_reserve_without_its_wend_is_an_error_and_holds_nothing():
    fixture = tally()
    for request in (
        {"vell": "v1", "date": "2026-03-03"},
        {"vell": "v1", "wend": "", "date": "2026-03-03"},
        {"vell": "v1", "wend": ["w1"], "date": "2026-03-03"},
    ):
        assert set(fixture.call("reserve", request)) == {"error"}
    assert fixture.holds == [] and fixture.reservations == 0
    assert fixture.call("reserve", {"vell": "v1", "wend": "w1", "date": "2026-03-03"})["ref"] == "v1/20260303/1"


def test_the_tally_fixture_refuses_data_that_lists_no_vells():
    for data in ({"holds": []}, {"vells": "v1"}, {"vells": ["v1", ""]}):
        with pytest.raises(ValueError):
            TallyFixture(data)


CONTRACT = {
    "lookup": {
        "description": "Looks up a vell on a date.",
        "input": {
            "type": "object",
            "properties": {"vell": {"type": "string"}, "date": {"type": "string"}},
            "required": ["vell", "date"],
            "additionalProperties": False,
        },
    }
}


def test_the_tally_fixture_publishes_its_contract_file_unchanged(tmp_path):
    import json

    (tmp_path / "data.yaml").write_text(json.dumps({"vells": ["v1"]}))
    (tmp_path / "contract.json").write_text(json.dumps(CONTRACT))
    published = fixtures.bind(CODE, tmp_path / "data.yaml", tmp_path / "contract.json", PIN).contracts()
    assert published == CONTRACT and published["lookup"]["input"]["additionalProperties"] is False
    assert fixtures.bind(CODE, tmp_path / "data.yaml", None, PIN).contracts() == {}
