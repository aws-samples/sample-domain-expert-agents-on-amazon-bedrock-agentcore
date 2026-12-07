"""Shared fixtures for the evaluation tests."""

from pathlib import Path

import pytest

#: The framework's tests' own class-gate table: a placeholder, no pack's (a pack's index gives a run its table).
PLACEHOLDER_GATES = Path(__file__).parent / "class-gates.yaml"


@pytest.fixture(autouse=True)
def placeholder_gates(monkeypatch):
    """A judge given no pack's class gates is gated, in these tests, by the placeholder table."""
    import workflow_kernel.evaluation.batch as batches

    monkeypatch.setattr(batches, "DEFAULT_CLASS_GATES", PLACEHOLDER_GATES)


@pytest.fixture
def ungated(monkeypatch):
    """Calibration under a table that gates no class (every class "not assessable"), for the tests of calibration's
    mechanics on a handful of items: the placeholder table gates classes, and a gated class with fewer than 8 items
    refuses calibration. The table's SHA-256 is kept, so manifests still pin it."""
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.requests import ALLOWED

    pinned = batches.load_class_gates

    def load_class_gates(path=None):
        _, sha = pinned(path)
        return {task: dict.fromkeys(labels, batches.NOT_ASSESSABLE) for task, labels in ALLOWED.items()}, sha

    monkeypatch.setattr(batches, "load_class_gates", load_class_gates)
