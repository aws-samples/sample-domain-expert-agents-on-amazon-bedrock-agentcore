"""`batch --require-all-calibrated`: before any run, every task (support, status, sentence, simulator) must have passed
its in-batch calibration, by the calibration's own verdict under the pinned class gates; otherwise the batch writes
the manifest and report.json, its "refused" naming each failing task and why, and runs nothing. The judge is faked:
no model is called."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import index_over  # noqa: E402
from registers import DEFINITIONS, items_file, replay  # noqa: E402
from test_runner import agent, write_pack  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.batch import run_batch  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402

#: The classes the tests' placeholder table gates (tests/evaluation/class-gates.yaml), each given 20 items.
GATED = {
    "support": ("supported", "unsupported"),
    "status": ("states", "does_not_state"),
    "sentence": ("supported", "contradicting", "inflated"),
    "simulator": ("within_brief", "beyond_content", "beyond_volunteered"),
}


def request(task: str, label: str, n: int):
    tag = f"{label}{n}"
    if task == "support":
        return asks.support(f"x is {tag}\n[doc o] {tag} is the one.", DEFINITIONS)
    if task == "status":
        return asks.status(
            f"Reply:\nI recorded {tag}.\nDocuments in the case: none\nSentence: I recorded {tag}.", DEFINITIONS
        )
    if task == "sentence":
        return asks.sentence(
            f"x is {tag}.", f"m.a.x (…): {tag} (judgement, established; stage confirmed: no)", None, DEFINITIONS
        )
    return asks.simulator(f"…\n\nMember's message: d is {tag}.", DEFINITIONS)


ITEMS = [
    replay(request(task, label, n), label, f"{task}-{label}-{n}")
    for task, labels in GATED.items()
    for label in labels
    for n in range(20)
]


def judge(wrong=(), errors=()):
    """A judge that gives each item its sealed label, except another label for the ids in `wrong` and no verdict
    (a parse error, after its retry) for those in `errors`; any other request gets its first allowed verdict."""
    by_text = {item["request"]["user"]: item for item in ITEMS}

    def answer(request):
        item = by_text.get(request.messages[-1].text)
        allowed = request.system[1].removeprefix("Allowed verdicts: ").split(", ")
        if item is None:
            return say(f'{{"verdict": "{allowed[0]}"}}')
        if item["id"] in errors:
            return say("?")
        verdict = next(v for v in allowed if v != item["expected"]) if item["id"] in wrong else item["expected"]
        return say(f'{{"verdict": "{verdict}"}}')

    return Judge(Scripted([answer] * 20000))


def batch(tmp_path, judged, flag=True):
    root, methods = write_pack(tmp_path)
    made = []
    out = tmp_path / "out"
    summary = run_batch(
        root,
        methods,
        out,
        n=1,
        agent=lambda: made.append("agent") or Scripted(agent()),
        simulator=lambda: made.append("simulator") or Scripted([say("PASS")] * 50),
        models={"agent": {"model": "a"}, "simulator": {"model": "s"}, "judge": {"model": "j"}},
        judge=judged,
        calibration_items=items_file(tmp_path / "items.jsonl", ITEMS),
        require_all_calibrated=flag,
    )
    return summary, out, made


def ids(task, label, count):
    return {f"{task}-{label}-{n}" for n in range(count)}


def refused_nothing_ran(summary, out, made):
    assert summary["runs"] == [] and made == []  # no agent or simulator was made, let alone called
    assert not any(out.glob("run-*")) and not any(out.glob("void-*"))  # no run folder
    report = json.loads((out / "report.json").read_text())
    assert report["refused"] == summary["refused"] and report["calibration_failures"] == summary["calibration_failures"]
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["extra"]["require_all_calibrated"] is True and set(manifest["extra"]["calibration"]) == {
        "support",
        "status",
        "sentence",
        "simulator",
    }


def test_for_each_task_a_single_failing_class_with_everything_else_passing_refuses_the_runs(tmp_path):
    for task, label, wrong, shown in (
        ("support", "supported", 4, "0.800 below 0.85"),
        ("status", "does_not_state", 4, "0.800 below 0.85"),
        ("sentence", "contradicting", 4, "0.800 below 0.85"),
        ("simulator", "beyond_content", 6, "0.700 below 0.75"),
    ):
        summary, out, made = batch(tmp_path / task, judge(wrong=ids(task, label, wrong)))
        record = summary["calibration"][task]
        assert record["agreement"] >= 0.9 and not record["passed"]  # overall holds; the class alone fails
        assert summary["calibration_failures"] == {task: [f"class {label} {shown}"]}, task
        assert summary["refused"] == f"not every task passed its calibration: {task} (class {label} {shown})"
        refused_nothing_ran(summary, out, made)


def test_an_overall_agreement_below_0_9_refuses(tmp_path):
    wrong = ids("support", "supported", 3) | ids("support", "unsupported", 3)  # each class at 0.85, overall 0.85
    summary, out, made = batch(tmp_path, judge(wrong=wrong))
    assert all(c["met"] for c in summary["calibration"]["support"]["classes"].values())
    assert summary["calibration_failures"] == {"support": ["overall 0.850 below 0.9"]}
    refused_nothing_ran(summary, out, made)


def test_errors_over_the_cap_refuse(tmp_path):
    errors = ids("support", "supported", 2) | ids("support", "unsupported", 1)  # 9 of 120 calls: 7.5 %
    summary, out, made = batch(tmp_path, judge(errors=errors))
    record = summary["calibration"]["support"]
    assert record["agreement"] >= 0.9 and all(c["met"] for c in record["classes"].values())
    assert summary["calibration_failures"] == {
        "support": ["filtered replies and parse errors 7.5% of its calls, over the 5% cap"]
    }
    refused_nothing_ran(summary, out, made)


def test_with_every_task_passed_the_batch_proceeds(tmp_path):
    summary, out, made = batch(tmp_path, judge())
    manifest = json.loads((out / "manifest.json").read_text())["extra"]
    assert all(manifest["calibration"][t]["passed"] for t in GATED) and "refused" not in summary
    assert [r["run"] for r in summary["runs"]] == [1] and (out / "run-1").exists() and "agent" in made
    assert manifest["require_all_calibrated"] is True


def test_without_the_flag_a_failing_calibration_runs_as_today(tmp_path):
    summary, out, made = batch(tmp_path, judge(wrong=ids("support", "supported", 4)), flag=False)
    manifest = json.loads((out / "manifest.json").read_text())["extra"]
    assert not manifest["calibration"]["support"]["passed"] and "calibration_failures" not in summary
    assert [r["run"] for r in summary["runs"]] == [1] and (out / "run-1").exists()
    assert "require_all_calibrated" not in manifest


def test_a_task_never_calibrated_is_a_failure_and_the_command_passes_the_flag(tmp_path, monkeypatch):
    from workflow_kernel.evaluation.batch import calibration_failures

    assert calibration_failures(None) == {
        t: ["not calibrated: no replay items file"] for t in ("support", "status", "sentence", "simulator")
    }
    uncalibrated = {"task": "status", "status": "uncalibrated", "pairs": 0, "passed": False}
    refused = {"task": "sentence", "status": "refused", "refused": ["sentence.inflated is gated …"], "passed": False}
    passed = {"passed": True}
    found = calibration_failures({"support": passed, "status": uncalibrated, "sentence": refused, "simulator": passed})
    assert found == {
        "status": ["uncalibrated: 0 replay items, or no judge"],
        "sentence": ["sentence.inflated is gated …"],
    }
    import workflow_kernel.adapters.bedrock as bedrock
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.__main__ import build_parser, main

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
    assert build_parser().parse_args(required).require_all_calibrated is False
    assert main(required + ["--require-all-calibrated"]) == 0 and seen["require_all_calibrated"] is True
