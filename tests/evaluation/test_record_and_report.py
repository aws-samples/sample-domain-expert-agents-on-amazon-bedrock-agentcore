"""`batch --calibration-of-record DIR` (an earlier batch's calibration, no calibration call, refused on any pin
mismatch) and `batch --report-dont-block` (every task's judge used whatever its calibration; beside each metric its
gates, the error direction of a task that failed one or carries a caveat, and the caveats). The judge is faked."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import index_over  # noqa: E402
from registers import items_file, register  # noqa: E402
from test_judge_pool import Fake  # noqa: E402
from test_sentence_task import SUPPORT, sentence_item, status_item  # noqa: E402
from test_simulator_gate import simulated_pack, simulator_item, speaking  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation.batch import run_batch  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402

ITEMS = [
    SUPPORT,
    sentence_item(),
    status_item(),
    status_item("Is d p?", "does_not_state"),
    simulator_item("The answer for d is p.", "within_brief"),
]
MODELS = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "fake"}}


def first_allowed(request):
    return request.system[1].removeprefix("Allowed verdicts: ").split(", ")


def failing(request):
    """DIR's judge: status always "states" (does_not_state is missed), the simulator always "beyond_content"."""
    allowed = first_allowed(request)
    if "states" in allowed:
        return say('{"verdict": "states"}')
    if "within_brief" in allowed:
        return say('{"verdict": "beyond_content"}')
    return say(f'{{"verdict": "{allowed[0]}"}}')


def fair(request):
    """The batch's judge: a question is does_not_state, everything within the brief."""
    allowed = first_allowed(request)
    if "states" in allowed:
        sentence = next(line for line in request.messages[-1].text.splitlines() if line.startswith("Sentence: "))
        return say(f'{{"verdict": "{"does_not_state" if sentence.rstrip().endswith("?") else "states"}"}}')
    return say(f'{{"verdict": "{"within_brief" if "within_brief" in allowed else allowed[0]}"}}')


def batch(tmp_path, name, answer, **flags):
    from helpers import dump
    from test_runner import agent

    root, methods = simulated_pack(tmp_path / f"{name}-pack")
    sealed = tmp_path / f"{name}-register.yaml"
    sealed.write_text(dump(register()))
    judge = Judge(Fake(answer, sleep=0))
    summary = run_batch(
        root,
        methods,
        tmp_path / name,
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=speaking,
        models=MODELS,
        register=sealed,
        judge=judge,
        **flags,
    )
    return summary, judge


def record_dir(tmp_path):
    summary, _ = batch(tmp_path, "record", failing, calibration_items=items_file(tmp_path / "items.jsonl", ITEMS))
    assert not summary["calibration"]["status"]["passed"] and not summary["calibration"]["simulator"]["passed"]
    assert summary["calibration"]["support"]["passed"] and summary["calibration"]["sentence"]["passed"]
    return tmp_path / "record", tmp_path / "items.jsonl"


def test_a_calibration_of_record_is_this_batchs_with_no_calibration_call_and_its_provenance_recorded(tmp_path, ungated):
    directory, items = record_dir(tmp_path)
    summary, judge = batch(tmp_path, "b", fair, calibration_of_record=directory)
    of_record = json.loads((directory / "manifest.json").read_text())
    summary["calibration"]["support"].pop("scoring_judge_errors")  # scoring's own count, added to the record
    assert summary["calibration"] == of_record["extra"]["calibration"]
    calls = [r for r in judge.model.requests if any(i["request"]["user"] == r.messages[-1].text for i in ITEMS)]
    assert calls == []  # no calibration call: no replay item was sent
    entries = [json.loads(line) for line in (tmp_path / "b" / "judge.jsonl").read_text().splitlines()]
    assert not [e for e in entries if len(e.get("key") or []) == 1]  # and none recorded
    extra = json.loads((tmp_path / "b" / "manifest.json").read_text())["extra"]
    assert extra["calibration_of_record"] == {
        "dir": str(directory),
        "manifest_sha256": hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest(),
        "calibration_items": of_record["hashes"]["calibration_items"],
    }
    assert "report_dont_block" not in extra
    replies = summary["values"]["metrics"]["replies"]
    assert replies["status"] == "uncalibrated" and replies["selected"] == 0  # status failed: unused, as today


def test_a_calibration_of_record_is_refused_on_each_pin_mismatch_and_beside_calibration_items(tmp_path, ungated):
    directory, items = record_dir(tmp_path)
    of_record = json.loads((directory / "manifest.json").read_text())
    for name, change, problem in (
        ("model", lambda m: m["models"].update(judge={"model": "other"}), "judge model and reasoning parameters"),
        ("prompt", lambda m: m.update(judge_prompt_sha256="0" * 64), "judge prompt SHA-256"),
        ("instrument", lambda m: m["instrument"].update(guidance="0" * 64), "instrument"),
        (
            "pre-split",
            lambda m: m.update(instrument=None, hashes={**m["hashes"], "judge_definitions": "0" * 64}),
            "instrument",
        ),
        ("gates", lambda m: m["hashes"].update(class_gates="0" * 64), "class-gates SHA-256"),
    ):
        other = tmp_path / f"record-{name}"
        shutil.copytree(directory, other)
        changed = json.loads(json.dumps(of_record))
        change(changed)
        (other / "manifest.json").write_text(json.dumps(changed))
        summary, _ = batch(tmp_path, f"b-{name}", fair, calibration_of_record=other)
        assert len(summary["invalid"]) == 1 and f"calibration of record: its {problem} is" in summary["invalid"][0]
        assert not (tmp_path / f"b-{name}").exists()  # refused before anything is written
    both, _ = batch(tmp_path, "b-both", fair, calibration_of_record=directory, calibration_items=items)
    assert "exclusive" in both["invalid"][0]
    alone, _ = batch(tmp_path, "b-alone", fair, record_items=items)
    assert "give --calibration-of-record" in alone["invalid"][0]
    wrong = items_file(tmp_path / "other.jsonl", ITEMS[:2])
    mismatched, _ = batch(tmp_path, "b-items", fair, calibration_of_record=directory, record_items=wrong)
    assert any("record items: their SHA-256 is" in p for p in mismatched["invalid"])


def test_report_dont_block_uses_every_judge_and_annotates_each_metric_from_the_record(tmp_path, ungated):
    directory, items = record_dir(tmp_path)
    summary, _ = batch(
        tmp_path,
        "b",
        fair,
        calibration_of_record=directory,
        record_items=items,
        report_dont_block=True,
        caveats={"support": ["dev items only"], "status": ["see note 4"]},
    )
    metrics = summary["values"]["metrics"]
    replies = metrics["replies"]
    assert replies["selected"] > 0 and replies["status"] == "reported" and replies["sentences"]  # status used
    assert summary["runs"][0]["simulator"]["status"] == "checked"  # the simulator gate too, though it failed
    assert "status overall 0.500, below its 0.9 gate" in replies["gates"]  # the status task beside it
    assert replies["error_direction"] == ["status: errors mostly does_not_state→states (3 against 0)"]
    assert replies["caveats"] == ["see note 4"]
    assert metrics["support"]["caveats"] == ["dev items only"]
    assert metrics["support"]["error_direction"] == ["support: no calibration errors"]  # a caveat, though it passed
    assert "error_direction" in metrics["deliverable"] and metrics["deliverable"]["error_direction"] == []
    assert summary["simulator"]["error_direction"] == [
        "simulator: errors mostly within_brief→beyond_content (3 against 0)"
    ]
    extra = json.loads((tmp_path / "b" / "manifest.json").read_text())["extra"]
    assert extra["report_dont_block"] is True and extra["caveats"] == {
        "support": ["dev items only"],
        "status": ["see note 4"],
    }
    assert extra["calibration_of_record"]["record_items"] == hashlib.sha256(items.read_bytes()).hexdigest()
    assert summary["acceptance"]["2"]["reported"] and any(
        line.startswith("status ") for line in summary["acceptance"]["2"]["below_gate"]
    )


def test_without_record_items_the_error_direction_says_so(tmp_path, ungated):
    directory, _ = record_dir(tmp_path)
    summary, _ = batch(tmp_path, "b", fair, calibration_of_record=directory, report_dont_block=True)
    assert summary["values"]["metrics"]["replies"]["error_direction"] == [
        "status: error direction unavailable: no record items"
    ]


def test_an_in_batch_calibration_gives_its_error_directions_from_its_own_items(tmp_path, ungated):
    items = items_file(tmp_path / "items.jsonl", ITEMS)
    summary, _ = batch(tmp_path, "b", failing, calibration_items=items, report_dont_block=True)
    metrics = summary["values"]["metrics"]
    assert metrics["replies"]["error_direction"] == ["status: errors mostly does_not_state→states (3 against 0)"]
    assert summary["simulator"]["error_direction"] == [
        "simulator: errors mostly within_brief→beyond_content (3 against 0)"
    ]


def test_a_failed_class_gets_its_own_error_direction_at_its_minimum_pass_and_across_passes(tmp_path):
    from workflow_kernel.evaluation.batch import error_directions

    items = [{"id": f"s{n}", "task": "sentence", "expected": "supported"} for n in range(3)]
    items += [{"id": "u0", "task": "sentence", "expected": "unsupported"}]
    passes = [  # each item's verdict in pass 1, then in pass 2
        {"s0": "unsupported", "s1": "supported", "s2": "supported", "u0": "supported"},
        {"s0": "unsupported", "s1": "unsupported", "s2": "inflated", "u0": "unsupported"},
    ]
    lines = [{"kind": "judgement", "key": [i], "verdict": v} for verdicts in passes for i, v in verdicts.items()]
    lines.insert(1, {"kind": "judgement", "key": ["s1"], "verdict": None, "attempt": 1})  # retried: not a pass
    (tmp_path / "judge.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    calibration = {
        "sentence": {
            "classes": {
                "supported": {"status": "assessed", "met": False, "agreement": 0.0, "minimum": 0.85},
                "unsupported": {"status": "assessed", "met": True, "agreement": 1.0, "minimum": 0.85},
            }
        }
    }
    found = error_directions(tmp_path, items, calibration)
    assert found["sentence"] == (
        "sentence: errors mostly supported→unsupported (3 against 1); supported, below its gate: at its minimum pass "
        "2 of its 3 misses were unsupported, across all passes 3 of 4"
    )
    assert (
        error_directions(tmp_path, items)["sentence"] == "sentence: errors mostly supported→unsupported (3 against 1)"
    )


def test_the_command_passes_the_flags_and_refuses_a_malformed_caveat(tmp_path, monkeypatch, capsys):
    import workflow_kernel.adapters.bedrock as bedrock
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.__main__ import main

    class Model(Scripted):
        def parameters(self):
            return {"model": "m"}

    monkeypatch.setattr(bedrock.BedrockModel, "from_profile", classmethod(lambda cls, *a, **k: Model([])))
    seen = {}
    monkeypatch.setattr(batches, "run_batch", lambda *a, **k: seen.update(k) or {"runs": []})
    required = [
        "batch",
        "--pack",
        str(index_over(tmp_path / "index")),
        "--set",
        "p",
        "--out",
        "o",
        "--profile",
        "x",
        "--region",
        "r",
        "--agent-model",
        "a",
        "--simulator-model",
        "s",
    ]
    assert main(required) == 0
    assert (seen["calibration_of_record"], seen["report_dont_block"], seen["caveats"]) == (None, False, {})
    assert (
        main(
            required
            + [
                "--calibration-of-record",
                "d",
                "--record-items",
                "i",
                "--report-dont-block",
                "--caveat",
                "status=see note 4",
                "--caveat",
                "status=and 5",
            ]
        )
        == 0
    )
    assert (seen["calibration_of_record"], seen["record_items"]) == (Path("d"), Path("i"))
    assert seen["report_dont_block"] is True and seen["caveats"] == {"status": ["see note 4", "and 5"]}
    assert main(required + ["--caveat", "tone=x"]) == 1 and "is TASK=TEXT" in capsys.readouterr().out


def test_the_live_entry_point_refuses_a_failed_simulator_unless_report_dont_block(tmp_path, ungated):
    directory, _ = record_dir(tmp_path)
    refused, _ = batch(tmp_path, "live", fair, calibration_of_record=directory, require_simulator_gate=True)
    assert refused["runs"] == [] and "simulator task has not passed" in refused["refused"]
    ran, _ = batch(
        tmp_path,
        "live-reported",
        fair,
        calibration_of_record=directory,
        require_simulator_gate=True,
        report_dont_block=True,
    )
    assert [r["run"] for r in ran["runs"]] == [1]  # simulated members run whatever the simulator task's result


def test_the_error_direction_counts_each_asks_final_verdict_and_leaves_filtered_replies_out(tmp_path):
    from registers import DEFINITIONS, replay

    from workflow_kernel.evaluation import requests as asks
    from workflow_kernel.evaluation.batch import error_directions

    items = [
        replay(asks.status(f"Reply:\nr\nSentence: s{n}", DEFINITIONS), label, f"s{n}")
        for n, label in enumerate(("states", "does_not_state", "does_not_state", "states"), 1)
    ]
    items.append(SUPPORT)

    def entry(id, verdict, attempt=1, filtered=False):
        return {
            "kind": "judgement",
            "question": "status",
            "key": [id],
            "verdict": verdict,
            "attempt": attempt,
            "filtered": filtered,
        }

    lines = [entry("s1", "does_not_state")]  # states→does_not_state, once
    lines += [entry("s2", "states")] * 3  # does_not_state→states, three times
    for _ in range(5):  # a parse error, then the retry right: the ask's final verdict is the retry's
        lines += [entry("s3", None), entry("s3", "does_not_state", attempt=2)]
    for _ in range(6):  # a parse error, then a filtered retry: the ask leaves the count
        lines += [entry("s4", None), entry("s4", None, attempt=2, filtered=True)]
    lines.append({"kind": "judgement", "question": "support", "key": ["c1"], "verdict": "supported", "attempt": 1})
    lines.append({"kind": "judgement", "question": "status", "key": [1, 5, 0], "verdict": "states", "attempt": 1})
    (tmp_path / "judge.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    found = error_directions(tmp_path, items)
    assert found["status"] == "status: errors mostly does_not_state→states (3 against 1)"
    assert found["support"] == "support: no calibration errors" and found["sentence"] == (
        "sentence: no calibration errors"
    )


def test_under_report_dont_block_a_failed_support_rate_is_shown_marked_reported():
    from workflow_kernel.evaluation import report

    failed = {"task": "support", "status": "calibrated", "agreement": 0.8, "passed": False, "classes": {}}
    per_run = [{"support": {"k": 3, "n": 4}, "asks": {"first_round": {"k": 0, "n": 0}, "rounds": []}}]
    assert report.metrics(per_run, failed)["support"]["status"] == "unusable"  # as today, without the flag
    shown = report.metrics(per_run, failed, dont_block=True)["support"]
    assert (shown["k"], shown["n"]) == (3, 4) and shown["gates"] == ["support overall 0.800, below its 0.9 gate"]
    assert shown["status"] == "reported"
    passed = report.metrics(per_run, dict(failed, passed=True), dont_block=True)["support"]
    assert "status" not in passed  # a passed task is shown as ever
