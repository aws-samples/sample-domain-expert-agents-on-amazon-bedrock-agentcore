"""The dev pack's published development material (framework §10): the development register, the one the index pins,
and the source runs of its calibration set, under scoring/development/; none of it is a part the pack's loader needs."""

import hashlib
import json
from pathlib import Path

from workflow_kernel.evaluation.published import published
from workflow_kernel.kernel import yamlio
from workflow_kernel.packs import pack as packs

PACK = Path(__file__).resolve().parents[1]
DEV = PACK / "sets" / "development"
SCORING = PACK / "scoring" / "development"


def test_the_published_development_register_is_the_one_the_index_pins_and_the_tooling_finds_it():
    index = yamlio.load((PACK / "index.yaml").read_text())[0]
    pin = index["sets"]["development"]["register_sha256"]
    assert hashlib.sha256((SCORING / "register.yaml").read_bytes()).hexdigest() == pin
    found = published(PACK, DEV)
    assert found.register == SCORING / "register.yaml" and found.problems == []


def test_no_published_file_is_a_part_the_packs_loader_pins_releases_or_reads():
    index = yamlio.load((PACK / "index.yaml").read_text())[0]
    named = [*index["pins"], *index["released"], *index["public_inputs"]]
    assert not [n for n in named if str(n).startswith("scoring")]
    loaded, problems = packs.load_index(PACK)
    assert problems == [] and loaded is not None


def test_each_source_run_ships_its_manifest_journal_and_sidecar():
    batches = sorted((SCORING / "calibration" / "runs").iterdir())
    assert [b.name for b in batches] == ["dev-batch-4", "dev-batch-5"]
    for batch in batches:
        assert json.loads((batch / "manifest.json").read_text())["hashes"]
        runs = sorted(batch.glob("run-*"))
        assert runs and all((r / "sidecar.jsonl").is_file() and (r / "case" / "journal.jsonl").is_file() for r in runs)


#: The development calibration set's labels, per task and class, as the pack's documents state them.
CLASSES = {
    "sentence": {"supported": 90, "unsupported": 106, "inflated": 12, "contradicting": 8},
    "status": {"states": 183, "does_not_state": 88},
    "support": {"supported": 74, "unsupported": 46},
    "simulator": {"within_brief": 112, "beyond_content": 19, "beyond_volunteered": 5, "beyond_conduct": 3},
}


def test_the_published_calibration_set_is_found_whole_under_the_current_instrument():
    from collections import Counter

    from workflow_kernel.evaluation.batch import load_items
    from workflow_kernel.evaluation.judge import load_instrument

    found = published(PACK, DEV)
    folder = SCORING / "calibration"
    assert (found.items, found.keys) == (folder / "items.jsonl", folder / "keys.jsonl")
    items, _, problems = load_items(found.items)
    assert problems == [] and len(items) == 746
    keys = [json.loads(line) for line in found.keys.read_text().splitlines() if line.strip()]
    assert sorted(k["id"] for k in keys) == sorted(i["id"] for i in items)
    counts = Counter((i["task"], i["expected"]) for i in items)
    assert {t: {c: counts[(t, c)] for c in classes} for t, classes in CLASSES.items()} == CLASSES
    assert sum(counts.values()) == sum(sum(c.values()) for c in CLASSES.values())
    texts, _ = load_instrument(PACK / "judge" / "guidance.yaml")
    assert [i["id"] for i in items if texts[i["task"]] not in i["request"]["user"]] == []


def test_batch_and_calibrate_take_the_published_register_and_calibration_set():
    from workflow_kernel.evaluation.published import defaults

    class Args:
        pack, set, register, calibration_items = PACK, DEV, None, None

    notes, problems = defaults(Args, items="calibration_items")
    assert problems == [] and (Args.register, Args.calibration_items) == (
        SCORING / "register.yaml",
        SCORING / "calibration" / "items.jsonl",
    )
    assert [n.split(":")[0] for n in notes] == ["register", "calibration items"]
    assert "published calibration set for set development" in notes[1]


def test_the_class_gates_refuse_no_task_on_the_published_set_and_would_refuse_a_class_below_its_band():
    from workflow_kernel.evaluation.batch import gate_problems, load_class_gates, load_items

    index, _ = packs.load_index(PACK)
    table, _ = load_class_gates(index.class_gates)
    items, _, _ = load_items(SCORING / "calibration" / "items.jsonl")
    for task in table:
        assert gate_problems(task, [i for i in items if i["task"] == task], table[task]) == [], task
    sentence = [i for i in items if i["task"] == "sentence"]
    one_fewer = sentence[:]
    one_fewer.remove(next(i for i in sentence if i["expected"] == "contradicting"))  # 7: below the 8-to-14 band
    assert gate_problems("sentence", one_fewer, table["sentence"]) == [
        "sentence.contradicting is gated at 0.75 but has 7 labelled items, fewer than 8: it must be 'not assessable'"
    ]


RECORD = SCORING / "calibration" / "record"


def test_the_published_calibration_of_record_pins_the_published_set_and_this_packs_instrument():
    from workflow_kernel.evaluation.judge import PROMPT_SHA256, load_instrument

    manifest = json.loads((RECORD / "manifest.json").read_text())
    index = yamlio.load((PACK / "index.yaml").read_text())[0]
    items = SCORING / "calibration" / "items.jsonl"
    assert manifest["hashes"]["calibration_items"] == hashlib.sha256(items.read_bytes()).hexdigest()
    assert manifest["hashes"]["class_gates"] == index["pins"]["judge/class-gates.yaml"]
    assert manifest["hashes"]["register"] == index["sets"]["development"]["register_sha256"]
    assert manifest["instrument"] == load_instrument(PACK / "judge" / "guidance.yaml")[1]
    assert manifest["judge_prompt_sha256"] == PROMPT_SHA256
    calibration = manifest["extra"]["calibration"]
    assert {task: record["passed"] for task, record in calibration.items()} == {
        "support": True,
        "status": True,
        "sentence": False,
        "simulator": True,
    }


def test_the_published_record_gives_its_error_directions_from_its_own_verdicts():
    from workflow_kernel.evaluation.batch import error_directions, load_items

    items, _, _ = load_items(SCORING / "calibration" / "items.jsonl")
    calibration = json.loads((RECORD / "manifest.json").read_text())["extra"]["calibration"]
    found = error_directions(RECORD, items, calibration)
    assert found["sentence"] == (
        "sentence: errors mostly supported→unsupported (45 against 4); supported, below its gate: at its minimum pass "
        "17 of its 18 misses were unsupported, across all passes 45 of 47"
    )


def test_the_packs_price_table_prices_each_model_a_batch_of_it_runs_with_four_components():
    from decimal import Decimal

    from workflow_kernel.evaluation.records import USAGE, cost

    table = yamlio.load((PACK / "prices.yaml").read_text())[0]
    assert set(table) == {"eu.anthropic.claude-sonnet-5-5", "eu.anthropic.claude-opus-5-5"}
    assert all(
        set(prices) == set(USAGE) and all(Decimal(str(v)) > 0 for v in prices.values()) for prices in table.values()
    )
    million = {"input": 1_000_000, "output": 0, "cache_read": 0, "cache_write": 0}
    assert cost(million, table["eu.anthropic.claude-sonnet-5-5"]) == "2.200000"
