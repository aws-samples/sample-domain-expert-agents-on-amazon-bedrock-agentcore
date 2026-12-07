"""Wiring framework §3 and §5 into every batch: the register validated and the §6 leak check (the pack gate) run at
its start; a run voided by infrastructure rerun up to its pinned limit, then dropped; dropped runs and engine faults
reported apart from the measures."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import dump  # noqa: E402
from placeholder_pack import frozen_of, index_over  # noqa: E402
from registers import DEFINITIONS, _unchecked, items_file, register, replay, trap  # noqa: E402
from test_runner import agent, pack_with_contracts, write_pack  # noqa: E402

from workflow_kernel.adapters.bedrock import ProviderError  # noqa: E402
from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.batch import run_batch  # noqa: E402
from workflow_kernel.evaluation.runner import Caps  # noqa: E402

MODELS = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}


def batch(tmp_path, root, methods, sealed=None, n=1, make_agent=None, caps=None, items=None):
    """A batch of the placeholder set at `root`: with a placeholder pack's index over `methods` when the set binds a
    system (its fixture is the pack's), and against `methods` alone otherwise."""
    from workflow_kernel.packs import pack as packs

    index = None
    if (root / "systems").is_dir():
        index, problems = packs.load_index(index_over(methods.parent))
        assert problems == []
        if sealed is not None:  # the register written against this pack's freeze
            from workflow_kernel.kernel import yamlio

            written = yamlio.load(Path(sealed).read_text())[0]
            Path(sealed).write_text(dump(dict(written, frozen_inputs=frozen_of(index))))
    return run_batch(
        root,
        None if index else methods,
        tmp_path / "out",
        n=n,
        agent=make_agent or (lambda: Scripted(agent())),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=MODELS,
        register=sealed,
        caps=caps,
        calibration_items=items,
        index=index,
    )


def sealed_with(tmp_path, built: dict) -> Path:
    path = tmp_path / "register.yaml"
    path.write_text(dump(built))
    return path


def test_a_batch_validates_its_register_and_its_replay_items_at_its_start_and_refuses_an_unknown_task(tmp_path):
    root, methods = write_pack(tmp_path)
    item = dict(replay(asks.support("x\n[doc o] y", DEFINITIONS), "supported", "a"), task="tone")
    items = items_file(tmp_path / "items.jsonl", [item])
    summary = batch(tmp_path, root, methods, sealed_with(tmp_path, register()), items=items)
    assert summary["invalid"] == [
        "calibration items: items[0]: task is support, status, sentence, simulator, not 'tone'"
    ]
    unknown = dict(trap("available"), type="tone")
    summary = batch(tmp_path, root, methods, sealed_with(tmp_path, _unchecked(unknown)))
    assert summary["invalid"] and all(p.startswith("register: ") for p in summary["invalid"])
    (tmp_path / "items.jsonl").write_text("{not json\n")
    summary = batch(tmp_path, root, methods, items=items)
    assert summary["invalid"][0].startswith("calibration items: the replay items file is no JSON: ")
    assert not (tmp_path / "out").exists()  # nothing ran, nothing was written


def test_a_batch_pins_its_replay_items_and_warns_of_a_registers_retired_calibration_section(tmp_path, ungated):
    from workflow_kernel.evaluation.judge import Judge

    root, methods = write_pack(tmp_path)
    good = replay(asks.support("x\n[doc o] y", DEFINITIONS), "supported", "a")
    items = items_file(tmp_path / "items.jsonl", [good])
    retired = _unchecked(calibration=[dict(good, expected="unsupported")])  # never read: the file's label holds
    judge = Judge(Scripted([say('{"verdict": "supported"}')] * 200))
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=dict(MODELS, judge={"model": "j"}),
        register=sealed_with(tmp_path, retired),
        judge=judge,
        calibration_items=items,
    )
    assert summary["calibration"]["support"]["agreement"] == 1.0 and summary["calibration"]["support"]["pairs"] == 1
    assert summary["register_warnings"] == [
        "calibration: retired and unused; calibration reads the replay items file (--calibration-items)"
    ]
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["hashes"]["calibration_items"] == hashlib.sha256(items.read_bytes()).hexdigest()


def test_the_pack_gate_runs_in_every_batch_and_a_planted_passage_in_served_content_makes_it_invalid(tmp_path):
    root, methods = pack_with_contracts(tmp_path)
    leaking = trap("available", planted=[{"doc": "o", "quote": "i1"}])  # the fixture's data holds "i1"
    summary = batch(tmp_path, root, methods, sealed_with(tmp_path, register(leaking)))
    assert summary["invalid"] == ["pack gate: a planted passage occurs in guidance or in served content"]
    assert list(summary["pack_gate"]["findings"]) == ["s.items.[0]: 'i1'"] and not (tmp_path / "out").exists()
    declared = trap(
        "conflict",
        sides=[
            {"doc": "o", "quote": "i1", "value": "i1"},
            {"integration": "s", "item": ["items"], "declared_side": "true", "value": "i1"},
        ],
    )
    summary = batch(tmp_path, root, methods, sealed_with(tmp_path, register(declared)))
    assert "invalid" not in summary and summary["pack_gate"]["passed"]  # the one exception §6 allows
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["extra"]["pack_gate"]["passed"] is True


def test_a_planted_passage_in_any_guidance_text_makes_the_batch_invalid(tmp_path):
    from helpers import example

    from workflow_kernel.kernel.folders import FsFolder
    from workflow_kernel.kernel.syntax import folder_hash

    root, methods = write_pack(tmp_path)
    doc = example()
    doc["stages"]["a"]["guidance"] = "Weigh the span before anything else."
    (methods / "m" / "method.yaml").write_text(dump(doc))
    from workflow_kernel.kernel import yamlio

    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["methods"][0]["hash"] = folder_hash(FsFolder(methods / "m"))
    (root / "pack.yaml").write_text(dump(manifest))
    leaking = trap("available", planted=[{"doc": "o", "quote": "the span"}])
    summary = batch(tmp_path, root, methods, sealed_with(tmp_path, register(leaking)))
    assert list(summary["pack_gate"]["findings"]) == ["m.a/guidance: 'the span'"]


def test_without_a_register_the_pack_gate_is_unchecked_and_says_so(tmp_path):
    root, methods = write_pack(tmp_path)
    summary = batch(tmp_path, root, methods)
    assert summary["pack_gate"] == {"name": "pack", "passed": None, "becomes": "unchecked: no register"}


def test_without_a_register_nothing_is_scored_and_the_report_says_so(tmp_path):
    root, methods = write_pack(tmp_path)
    summary = batch(tmp_path, root, methods)
    assert summary["scoring"] == "not scored: no register"
    assert not {"traps", "values", "simulator"} & set(summary)  # no trap, value or simulator-gate result
    assert json.loads((tmp_path / "out" / "report.json").read_text())["scoring"] == "not scored: no register"
    assert summary["dev_evidence_rates"] and summary["acceptance"]["1"]["passed"]  # the engine-level results stay
    scored = batch(tmp_path / "with", root, methods, sealed_with(tmp_path, register(trap("available"))))
    assert "scoring" not in scored and "traps" in scored


def failing_first(times: int):
    """An agent factory whose first `times` agents fail at the provider, and the rest run the usual script."""
    made = []

    class Failing:
        def step(self, request):
            raise ProviderError("ThrottlingException", "slow down")

    def make():
        made.append(True)
        return Failing() if len(made) <= times else Scripted(agent())

    return make


def test_an_infrastructure_void_is_rerun_and_its_void_attempt_kept_apart(tmp_path):
    root, methods = write_pack(tmp_path)
    summary = batch(tmp_path, root, methods, make_agent=failing_first(1))
    (run,) = summary["runs"]
    assert run["gates"][0]["passed"] and not run["dropped"] and summary["dropped"] == []
    assert run["voided_attempts"] == [str(tmp_path / "out" / "void-1-1")]
    assert (tmp_path / "out" / "void-1-1" / "sidecar.jsonl").exists()  # the void attempt, kept for the record
    assert summary["measures"]["turns"]["median"] == run["turns"]


def test_a_run_still_void_after_its_reruns_is_dropped_and_left_out_of_the_measures(tmp_path):
    root, methods = write_pack(tmp_path)
    summary = batch(tmp_path, root, methods, n=2, make_agent=failing_first(3), caps=Caps(reruns=2))
    first, second = summary["runs"]
    assert first["dropped"] and len(first["voided_attempts"]) == 2 and summary["dropped"] == [1]
    assert not second["dropped"] and summary["measures"]["turns"]["median"] == second["turns"]  # the second only
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["caps"]["reruns"] == 2  # a pinned input


def test_an_engine_fault_stays_visible_in_its_own_column_and_out_of_the_measures(tmp_path, monkeypatch):
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.gates import Gate

    monkeypatch.setattr(batches, "audit_gate", lambda store: Gate("audit", False, "engine fault", ("G1: …",)))
    root, methods = write_pack(tmp_path)
    summary = batch(tmp_path, root, methods)
    assert summary["engine_faults"] == [1] and summary["dropped"] == []  # not merely dropped
    assert summary["measures"]["turns"]["median"] is None


# --------------------------------------------------------------------------- error counts, apart per phase and task


def test_calibration_and_run_errors_are_counted_apart_per_task_and_every_prompt_kind_reaches_them(ungated):
    from workflow_kernel.evaluation.batch import calibrate_judge
    from workflow_kernel.evaluation.judge import Judge
    from workflow_kernel.kernel.conversation import ModelReply

    items = [replay(asks.support("x\n[doc o] y", DEFINITIONS), "supported", "a")]
    judge = Judge(
        Scripted(
            [say("?"), say("?")]
            + [say('{"verdict": "supported"}')] * 2
            + [say("?"), say("?"), ModelReply(stop="content_filtered"), say("?"), say("?")]
        )
    )
    _, record = calibrate_judge(items, judge, {}, task="support")
    assert record["judge_errors"] == 1 and judge.phase == "run"  # calibration's phase ends with it
    assert judge.match("the split", {"c1": "…"}) is None  # a run's match error
    assert judge.simulator("view") is None  # filtered
    assert judge.noticed({"target": "m.a.x"}, ["…"]) is None  # a run's noticed error
    assert judge.counts() == {
        "parse_errors": {"calibration": {"support": 1}, "run": {"match": 1, "noticed": 1}},
        "filtered": {"calibration": {}, "run": {"simulator": 1}},
    }


def test_a_batch_reports_the_judges_counts_per_phase(tmp_path, ungated):
    from workflow_kernel.evaluation.judge import Judge

    root, methods = write_pack(tmp_path)
    sealed = sealed_with(tmp_path, register())
    items = items_file(tmp_path / "items.jsonl", [replay(asks.support("x\n[doc o] y", DEFINITIONS), "supported", "a")])
    judge = Judge(Scripted([say("?")] * 2 + [say('{"verdict": "supported"}')] * 200))
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=dict(MODELS, judge={"model": "j"}),
        register=sealed,
        judge=judge,
        calibration_items=items,
    )
    assert summary["judge"]["counts"]["parse_errors"]["calibration"] == {"support": 1}
    assert summary["judge"]["counts"]["parse_errors"]["run"] == {}


def test_the_commands_read_the_replay_items_file_and_pass_it_on(tmp_path, monkeypatch, capsys, ungated):
    import workflow_kernel.adapters.bedrock as bedrock
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.__main__ import main

    class Model(Scripted):
        def parameters(self):
            return {"model": "m"}

    monkeypatch.setattr(
        bedrock.BedrockModel,
        "from_profile",
        classmethod(lambda cls, *a, **k: Model([say('{"verdict": "supported"}')] * 10)),
    )
    from workflow_kernel.evaluation.judge import load_instrument

    pack = str(index_over(tmp_path / "index"))
    texts = load_instrument(Path(pack) / "judge" / "guidance.yaml")[0]  # the pack's instrument, which calibrate uses
    good = replay(asks.support("x\n[doc o] y", texts), "supported", "a")
    items = tmp_path / "items.json"
    items.write_text(json.dumps([good]))  # a JSON list reads as one item per line does
    assert batches.load_items(items)[0] == [good]
    assert main(["views", "--items", str(items)]) == 0
    assert json.loads(capsys.readouterr().out)["task_text"] == good["request"]["user"]
    assert main(["calibrate", "--pack", pack, "--items", str(items), "--profile", "x", "--region", "e"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["calibration_items"] == hashlib.sha256(items.read_bytes()).hexdigest()
    assert printed["calibration"]["support"]["agreement"] == 1.0
    seen = {}
    monkeypatch.setattr(batches, "run_batch", lambda *a, **k: seen.update(k) or {"runs": []})
    assert (
        main(
            [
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
                "--calibration-items",
                str(items),
            ]
        )
        == 0
    )
    assert seen["calibration_items"] == items and seen["require_simulator_gate"] is True


def test_a_batch_with_a_register_and_no_replay_items_scores_every_judged_task_as_uncalibrated(tmp_path):
    from workflow_kernel.evaluation.judge import Judge

    root, methods = write_pack(tmp_path)
    judge = Judge(Scripted([say('{"verdict": "no"}')] * 200))
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=dict(MODELS, judge={"model": "j"}),
        register=sealed_with(tmp_path, register(trap("conflict"))),
        judge=judge,
    )
    assert {task: record["status"] for task, record in summary["calibration"].items()} == dict.fromkeys(
        ("support", "sentence", "status", "simulator"), "uncalibrated"
    )  # recorded, never passed, nothing replayed
