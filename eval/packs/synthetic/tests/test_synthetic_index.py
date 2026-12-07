"""The dev pack's index: it loads with every part pinned, its methods' pins are the frozen table's, and it gives the
registers' frozen-input names and the fixture each system is bound to."""

import re
from pathlib import Path

from workflow_kernel.packs import pack as packs

PACK = Path(__file__).resolve().parents[1]


def test_the_dev_packs_index_loads_with_every_part_pinned():
    index, problems = packs.load_index(PACK)
    assert problems == [] and index.name == "synthetic"
    assert set(index.frozen_inputs) == {"settling", "tending", "tally_fixture"}
    assert index.systems["tally"] == packs.System(PACK / "systems" / "tally-fixture.md", PACK / "systems" / "tally.py")
    assert (index.guidance, index.class_gates) == (
        PACK / "judge" / "guidance.yaml",
        PACK / "judge" / "class-gates.yaml",
    )


def test_the_index_pins_the_methods_and_the_fixture_specification_as_the_frozen_table_does():
    table = dict(
        re.findall(r"^\| `([^`]+)` \| `([0-9a-f]{64})` \|$", (PACK / "methods" / "README.md").read_text(), re.M)
    )
    index, _ = packs.load_index(PACK)
    assert table == {
        "settling/": index.pins["methods/settling"],
        "tending/": index.pins["methods/tending"],
        "../systems/tally-fixture.md": index.pins["systems/tally-fixture.md"],
    }


def minimum(n: int) -> float | str:
    """The class-gate rule (framework §4): 0.85 for a class of 15 or more labelled items, 0.75 for 8 to 14, and "not
    assessable" below 8."""
    return 0.85 if n >= 15 else 0.75 if n >= 8 else "not assessable"


def test_the_dev_packs_class_gates_are_the_rule_applied_to_its_published_calibration_set_and_pinned():
    from collections import Counter

    from workflow_kernel.evaluation.batch import load_class_gates, load_items
    from workflow_kernel.evaluation.requests import ALLOWED

    index, _ = packs.load_index(PACK)
    table, sha = load_class_gates(index.class_gates)
    items, _, problems = load_items(PACK / "scoring" / "development" / "calibration" / "items.jsonl")
    assert problems == []
    counts = Counter((i["task"], i["expected"]) for i in items)
    assert table == {
        task: {label: minimum(counts[(task, label)]) for label in labels} for task, labels in ALLOWED.items()
    }
    assert sha == index.pins["judge/class-gates.yaml"]  # the index pins exactly this table
