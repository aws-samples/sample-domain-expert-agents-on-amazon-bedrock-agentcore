"""A pack's fixture code (packs.fixtures) runs only with its SHA-256 pin, and only as the bytes that pin names: a call
without the pin, or with one the bytes do not match, is refused before any of the code runs."""

import hashlib

import pytest

from workflow_kernel.packs import fixtures


def code_that_marks(tmp_path):
    """Fixture code whose very import leaves a mark: so a refusal is seen to come before anything runs."""
    marker = tmp_path / "ran"
    code = tmp_path / "fixture.py"
    code.write_text(
        f"from pathlib import Path\n\nPath({str(marker)!r}).write_text('ran')\n\n\n"
        "def fixture(data, contracts=None):\n    return data\n"
    )
    return code, marker, hashlib.sha256(code.read_bytes()).hexdigest()


def test_fixture_code_without_its_pin_or_with_another_is_refused_before_it_runs(tmp_path):
    code, marker, pin = code_that_marks(tmp_path)
    data = tmp_path / "data.yaml"
    data.write_text("items: [i1]\n")
    with pytest.raises(TypeError):
        fixtures.load_module(code)  # no pin given
    with pytest.raises(TypeError):
        fixtures.bind(code, data)  # nor to the binding
    for wrong, refusal in (
        (None, "runs only with its SHA-256 pin"),  # no pin
        ("", "runs only with its SHA-256 pin"),
        (pin.upper(), "runs only with its SHA-256 pin"),  # not a pin as the index writes one
        ("0" * 64, "not the pinned"),  # a pin the bytes do not match
    ):
        with pytest.raises(ValueError, match=refusal):
            fixtures.load_module(code, wrong)
        with pytest.raises(ValueError, match=refusal):
            fixtures.bind(code, data, None, wrong)
    assert not marker.exists()  # nothing of the code ran
    assert fixtures.bind(code, data, None, pin) == {"items": ["i1"]} and marker.exists()
