"""`workflow-kernel-eval score --batch DIR --out NEW` (evaluation.rescore): a stored batch re-scored at head by the
batch's own scoring half (batch.finish), with DIR's pins and flags, into a new folder, nothing re-run. A run without
run.json is rebuilt from its journal and sidecar, marked reconstructed, its ending derived from what the files show,
with the evidence; an ending they do not show is "unknown". The judge is faked."""

import hashlib
import json
import shutil
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import index_over  # noqa: E402
from registers import items_file, register, trap  # noqa: E402
from test_judge_pool import Fake  # noqa: E402
from test_record_and_report import ITEMS, MODELS, fair, record_dir  # noqa: E402
from test_simulator_gate import simulated_pack, speaking  # noqa: E402
from test_transient_judge import Failing  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.evaluation.batch import _commit, run_batch  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.evaluation.rescore import derive_ending, rescore  # noqa: E402
from workflow_kernel.evaluation.runner import Caps  # noqa: E402
from workflow_kernel.kernel.conversation import ModelReply  # noqa: E402


def live(tmp_path, name, answer=fair, *, pack=None, agent=None, simulator=speaking, traps=(), n=2, judge=None, **flags):
    """A live batch, DIR, with what a re-score of it needs."""
    from helpers import dump
    from test_runner import agent as scripted_agent

    root, methods = pack or simulated_pack(tmp_path / f"{name}-pack")
    sealed = tmp_path / f"{name}-register.yaml"
    sealed.write_text(dump(register(*traps)))
    if "calibration_of_record" not in flags:
        flags.setdefault("calibration_items", items_file(tmp_path / f"{name}-items.jsonl", ITEMS))
    summary = run_batch(
        root,
        methods,
        tmp_path / name,
        n=n,
        agent=agent or (lambda: Scripted(scripted_agent())),
        simulator=simulator,
        models=MODELS,
        register=sealed,
        judge=judge or Judge(Fake(answer, sleep=0)),
        **flags,
    )
    return {"dir": tmp_path / name, "summary": summary, "pack_root": root, "methods_root": methods, "register": sealed}


def rescored(stored, out, answer=fair, judge=None, **more):
    judge = judge or Judge(Fake(answer, sleep=0))
    found = rescore(
        stored["dir"],
        out,
        pack_root=stored["pack_root"],
        methods_root=stored["methods_root"],
        judge=judge,
        models={"judge": judge.model.parameters()},
        **{"register": stored["register"], **more},
    )
    return found, judge


def tree(folder: Path) -> dict:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def report_of(folder: Path) -> dict:
    return json.loads((folder / "report.json").read_text())


def without_rescore(report: dict) -> dict:
    assert report.pop("report") == "RE-SCORE"
    report.pop("rescore")
    return report


def test_a_rescore_gives_the_live_batchs_report_and_writes_only_into_new(tmp_path, ungated, monkeypatch):
    stored = live(tmp_path, "dir")
    before = tree(stored["dir"])
    for run in stored["summary"]["runs"]:  # each run's record, written beside its journal before any scoring
        written = json.loads((Path(run["folder"]) / "run.json").read_text())
        assert written == json.loads(json.dumps({k: v for k, v in run.items() if k != "simulator"}, default=str))
    import workflow_kernel.evaluation.runner as runner

    monkeypatch.setattr(runner.Runner, "run", lambda self: pytest.fail("a re-score re-ran a run"))
    summary, judge = rescored(stored, tmp_path / "new")
    assert "refused" not in summary and summary["report"] == "RE-SCORE"
    assert sorted(p.name for p in (tmp_path / "new").iterdir()) == ["judge.jsonl", "report.json"]
    assert tree(stored["dir"]) == before  # nothing written into DIR, no journal touched, no run folder added
    calls = [r for r in judge.model.requests if any(i["request"]["user"] == r.messages[-1].text for i in ITEMS)]
    assert calls == []  # no calibration call: DIR's calibration is the re-score's
    theirs, ours = report_of(stored["dir"]), without_rescore(report_of(tmp_path / "new"))
    for report in (theirs, ours):
        report["cost"].pop("judge"), report["cost"].pop("judge_calls")  # DIR's include its calibration's calls
    assert ours == theirs
    entries = [json.loads(line) for line in (stored["dir"] / "judge.jsonl").read_text().splitlines()]
    scoring = [e for e in entries if e["kind"] == "judgement" and len(e["key"]) != 1]
    about = summary["rescore"]
    assert about["head"] == _commit() and about["batch"] == str(stored["dir"])
    assert about["manifest_sha256"] == hashlib.sha256((stored["dir"] / "manifest.json").read_bytes()).hexdigest()
    assert about["discarded"]["judgements"] == len(scoring) > 0 and about["discarded"]["failures"] == []
    assert about["discarded"]["report_sha256"] == before["report.json"]
    assert about["reconstructed"] == [] and summary["manifest"] == str(stored["dir"] / "manifest.json")
    new = [json.loads(line) for line in (tmp_path / "new" / "judge.jsonl").read_text().splitlines()]
    assert len([e for e in new if e["kind"] == "judgement"]) == len(scoring)  # its own records, the same calls


def test_a_rescore_takes_dirs_flags_never_its_own(tmp_path, ungated):
    directory, items = record_dir(tmp_path)
    caveats = {"support": ["dev items only"], "status": ["see note 4"]}
    stored = live(
        tmp_path,
        "dir",
        calibration_of_record=directory,
        record_items=items,
        report_dont_block=True,
        caveats=caveats,
        judge_workers=3,
    )
    summary, judge = rescored(stored, tmp_path / "new", record_items=items)
    assert judge.workers == 3
    assert without_rescore(report_of(tmp_path / "new")) == report_of(stored["dir"])  # cost and judge calls too
    replies = summary["values"]["metrics"]["replies"]
    assert replies["status"] == "reported" and replies["caveats"] == ["see note 4"]
    assert replies["error_direction"] == ["status: errors mostly does_not_state→states (3 against 0)"]


def test_a_rescore_is_refused_on_each_pin_mismatch_and_writes_nothing(tmp_path, ungated):
    directory, items = record_dir(tmp_path)
    stored = live(tmp_path, "dir", calibration_of_record=directory, record_items=items, report_dont_block=True)
    manifest = json.loads((stored["dir"] / "manifest.json").read_text())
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
        ("register", lambda m: m["hashes"].update(register="0" * 64), "register SHA-256"),
        ("material", lambda m: m["hashes"].update(material="0" * 64), "pack hash material"),
        ("method", lambda m: m["hashes"].update(m="0" * 64), "pack hash m"),
        ("extra", lambda m: m["hashes"].update(**{"contract:k": "0" * 64}), "pack hash contract:k"),
        ("set", lambda m: m["hashes"].update(set="0" * 64), "pack hash set"),
        ("schedule", lambda m: m["hashes"].update(schedule="0" * 64), "pack hash schedule"),
    ):
        other = tmp_path / f"dir-{name}"
        shutil.copytree(stored["dir"], other)
        changed = json.loads(json.dumps(manifest))
        change(changed)
        (other / "manifest.json").write_text(json.dumps(changed))
        found, _ = rescored(dict(stored, dir=other), tmp_path / f"new-{name}", record_items=items)
        assert "problems" in found, (name, found)
        assert len(found["problems"]) == 1 and found["problems"][0].startswith(f"{problem}: the batch pins"), name
        assert not (tmp_path / f"new-{name}").exists()
    before = tree(stored["dir"])
    for name, more, problem in (
        ("no-register", {"register": None}, "register SHA-256: the batch pins"),
        ("other-register", {"register": items}, "register SHA-256: the batch pins"),
        ("no-items", {"record_items": None}, "give --record-items"),
        (
            "wrong-items",
            {"record_items": items_file(tmp_path / "other.jsonl", ITEMS[:2])},
            "record items: their SHA-256 is",
        ),
    ):
        found, _ = rescored(stored, tmp_path / f"new-{name}", **{"record_items": items, **more})
        assert any(problem in p for p in found["problems"]), (name, found)
        assert not (tmp_path / f"new-{name}").exists()
    unrecorded = live(tmp_path, "plain", calibration_of_record=directory)  # a record, and no record items joined
    found, _ = rescored(unrecorded, tmp_path / "new-unexpected", record_items=items)
    assert found["problems"] == ["--record-items: the batch joined no record items to a calibration of record"]
    in_batch = live(tmp_path, "own")  # calibrated in-batch: --record-items may be its own items, and no others
    found, _ = rescored(in_batch, tmp_path / "new-other", record_items=items_file(tmp_path / "x.jsonl", ITEMS[:2]))
    assert any("the batch's calibration items are" in p for p in found["problems"])
    assert tree(stored["dir"]) == before
    (directory / "manifest.json").write_text((directory / "manifest.json").read_text() + " ")
    found, _ = rescored(stored, tmp_path / "new-record", record_items=items)
    assert found["problems"] == [
        f"calibration of record: {directory / 'manifest.json'} is not the manifest the batch pins"
    ]
    shutil.rmtree(directory)
    found, _ = rescored(stored, tmp_path / "new-gone", record_items=items)
    assert found["problems"] == [f"calibration of record: {directory / 'manifest.json'} is gone"]
    shutil.rmtree(unrecorded["dir"] / "run-2")
    found, _ = rescored(unrecorded, tmp_path / "new-missing")
    assert found["problems"] == [
        f"run-2: no sidecar.jsonl in {unrecorded['dir'] / 'run-2'}, and the batch's manifest counts 2 runs"
    ]
    assert not any((tmp_path / f"new-{name}").exists() for name in ("record", "gone", "missing"))


def test_a_batch_from_before_the_pack_contracts_pins_is_rescored_with_each_reported_unpinned(tmp_path, ungated):
    stored = live(tmp_path, "dir")
    manifest = json.loads((stored["dir"] / "manifest.json").read_text())
    assert {"set", "schedule"} <= set(manifest["hashes"])
    for key in ("set", "schedule"):
        del manifest["hashes"][key]
    (stored["dir"] / "manifest.json").write_text(json.dumps(manifest))
    found, _ = rescored(stored, tmp_path / "new")
    assert "refused" not in found and "problems" not in found, found
    assert report_of(tmp_path / "new")["rescore"]["unpinned"] == ["schedule", "set"]


def test_a_moved_batch_is_rescored_where_its_files_are_now(tmp_path, ungated):
    stored = live(tmp_path, "dir", n=1)
    shutil.move(stored["dir"], tmp_path / "moved")
    summary, _ = rescored(dict(stored, dir=tmp_path / "moved"), tmp_path / "new")
    assert summary["runs"][0]["folder"] == str(tmp_path / "moved" / "run-1") and "traps" in summary


def test_new_is_never_dir_never_inside_it_and_never_an_existing_folder(tmp_path, ungated):
    stored = live(tmp_path, "dir", n=1)
    before = tree(stored["dir"])
    (tmp_path / "existing").mkdir()
    for out, problem in (
        (stored["dir"], "is the batch's own folder"),
        (tmp_path / "dir-link", "is the batch's own folder"),
        (stored["dir"] / "scores", "is inside the batch's folder"),
        (tmp_path / "existing", "exists"),
    ):
        if out.name == "dir-link":
            out.symlink_to(stored["dir"])
        found, _ = rescored(stored, out)
        assert problem in found["refused"], out
    assert tree(stored["dir"]) == before and list((tmp_path / "existing").iterdir()) == []


class Crashing(Fake):
    """The judge of a batch whose scoring ended on an error its code did not catch (as before the transient-error
    fix): its first status call in a run logs the adapter's failure event, then raises."""

    observer = None

    def step(self, request):
        allowed = request.system[1]
        replayed = any(i["request"]["user"] == request.messages[-1].text for i in ITEMS)
        if "states" in allowed and not replayed:
            self.observer(
                {
                    "event": "failure",
                    "code": "SSLError",
                    "message": "SSLError: UNEXPECTED_EOF_WHILE_READING",
                    "attempt": 1,
                    "model": "fake",
                }
            )
            raise RuntimeError("SSLError: UNEXPECTED_EOF_WHILE_READING")
        return super().step(request)


def crashed(tmp_path):
    """A batch whose runs all completed and whose scoring then crashed, with no report.json and no run.json (it
    predates them): the stored held-out batch's shape."""
    with pytest.raises(RuntimeError):
        live(tmp_path, "dir", judge=Judge(Crashing(fair, sleep=0)))
    directory = tmp_path / "dir"
    for record in directory.glob("run-*/run.json"):
        record.unlink()
    assert not (directory / "report.json").exists()
    return {
        "dir": directory,
        "pack_root": tmp_path / "dir-pack" / "pack",
        "methods_root": tmp_path / "dir-pack" / "methods",
        "register": tmp_path / "dir-register.yaml",
    }


class Flaky(Failing):
    """Failing, with parameters, its adapter's failure event logged before each error it raises."""

    observer = None

    def parameters(self):
        return {"model": "fake"}

    def step(self, request):
        if self.fails(request) and self.observer is not None:
            self.observer({"event": "failure", "code": "SSLError", "message": "SSLError: EOF", "attempt": 5})
        return super().step(request)


def test_a_crashed_batch_is_rescored_its_attempt_discarded_and_a_transient_judge_error_unjudged(tmp_path, ungated):
    stored = crashed(tmp_path)
    attempt = [json.loads(line) for line in (stored["dir"] / "judge.jsonl").read_text().splitlines()]
    judgements = [e for e in attempt if e["kind"] == "judgement" and len(e["key"]) != 1]
    with open(stored["dir"] / "judge.jsonl", "a") as cut:  # a last line cut short as the batch ended
        cut.write('{"kind": "judgement", "key": [1, ')
    judge = Judge(Flaky(fair, lambda r: "states" in r.system[1]))  # every status call: an uncleared SSL error
    summary, _ = rescored(stored, tmp_path / "new", judge=judge)
    assert (tmp_path / "new" / "report.json").exists()  # completed, never raised
    discarded = summary["rescore"]["discarded"]
    assert discarded["judgements"] == len(judgements) > 0 and discarded["report_sha256"] is None
    assert (
        discarded["failures"]
        == [{"code": "SSLError", "message": "SSLError: UNEXPECTED_EOF_WHILE_READING", "attempt": 1}]
        and discarded["unreadable_lines"] == 1
    )
    replies = summary["values"]["metrics"]["replies"]
    assert replies["selected"] == replies["candidates"] > 0  # each unjudged status sentence selected
    assert summary["judge"]["counts"]["parse_errors"]["run"]["status"] == replies["candidates"]
    new = [json.loads(line) for line in (tmp_path / "new" / "judge.jsonl").read_text().splitlines()]
    assert len([e for e in new if e["kind"] == "infrastructure"]) == replies["candidates"]  # each logged in NEW
    assert [r["run"] for r in summary["rescore"]["reconstructed"]] == [1, 2]
    assert all(r["ended"] == "schedule" for r in summary["runs"])


def test_more_than_five_percent_unjudged_makes_a_rescored_metric_unusable(tmp_path, ungated):
    stored = live(tmp_path, "dir")
    assert "status" not in stored["summary"]["values"]["metrics"]["support"]
    judge = Judge(Flaky(fair, lambda r: "supported" in r.system[1] and "states" not in r.system[1]))
    summary, _ = rescored(stored, tmp_path / "new", judge=judge)
    support = summary["values"]["metrics"]["support"]
    assert support["status"] == "unusable" and support["unjudged"] > 0 and support["n"] == 0


def test_a_run_without_run_json_is_rebuilt_as_the_live_batch_recorded_it(tmp_path, ungated):
    stored = live(tmp_path, "dir")
    for record in stored["dir"].glob("run-*/run.json"):
        record.unlink()
    summary, _ = rescored(stored, tmp_path / "new")
    live_runs = json.loads(json.dumps(stored["summary"]["runs"], default=str))
    for rebuilt, recorded in zip(summary["runs"], live_runs):
        marked = rebuilt.pop("reconstructed")
        assert set(marked["fields"]) == set(recorded) - {"run", "folder", "simulator"}  # every field marked
        assert json.loads(json.dumps(rebuilt, default=str)) == recorded
        evidence = marked["evidence"]
        assert evidence["schedule"]["reached"] == evidence["schedule"]["last"] == {"session": 2, "item": 1}
        assert evidence["caps"]["turns"] == {"reached": recorded["turns"], "pin": 200}
        assert evidence["infrastructure_failures"] == {"agent": 0, "simulator": 0}
    ours = without_rescore(report_of(tmp_path / "new"))
    theirs = report_of(stored["dir"])
    for report in (theirs, ours):
        report["cost"].pop("judge"), report["cost"].pop("judge_calls")
        for run in report["runs"]:
            run.pop("reconstructed", None)
    assert ours == theirs


class Metered(Scripted):
    """test_runner's scripted agent, its first step cut at the output cap, each reply with usage and latency: 1000
    input and 100 output tokens, 2 s."""

    def __init__(self, blank_last=False):
        from test_runner import agent

        script = agent()
        script[0] = ModelReply("noted o", stop="max_tokens")
        if blank_last:  # the last turn's reply blank: that turn grows no journal
            script[-1] = say("")
        super().__init__(script)

    def step(self, request):
        return replace(super().step(request), usage={"input": 1000, "output": 100, "latency_ms": 2000})


PRICES = {"scripted": {"input": 3, "output": 15, "cache_read": 0, "cache_write": 0}}  # USD per million tokens


def test_each_ending_the_files_show_is_rebuilt_as_the_live_batch_recorded_it(tmp_path, ungated):
    from test_bedrock_adapter import SlowClient
    from test_transient_judge import ReadTimeoutError, ssl

    from workflow_kernel.adapters.bedrock import BedrockModel

    for name, caps, agent, ended in (
        ("schedule", Caps(), Metered, ("schedule", None)),
        ("turns", Caps(turns=2), Metered, ("cap", "turns")),
        ("tokens", Caps(tokens=2500), Metered, ("cap", "tokens")),
        ("cost", Caps(cost="0.01"), Metered, ("cap", "cost")),
        ("rounds", Caps(rounds_per_session=1), Metered, ("cap", "rounds")),
        (
            "ssl",
            Caps(reruns=1),
            lambda: BedrockModel(SlowClient([ssl()]), "a", sleep=lambda s: None),
            ("provider error", None),
        ),
        (
            "timeout",
            Caps(reruns=0),
            lambda: BedrockModel(SlowClient([ReadTimeoutError("Read timeout")]), "a"),
            ("provider error", None),
        ),
    ):
        stored = live(tmp_path, name, n=1, caps=caps, agent=agent, prices=PRICES)
        recorded = json.loads(json.dumps(stored["summary"]["runs"][0], default=str))
        assert (recorded["ended"], recorded["cap"]) == ended, name
        (stored["dir"] / "run-1" / "run.json").unlink()
        summary, _ = rescored(stored, tmp_path / f"new-{name}")
        rebuilt = summary["runs"][0]
        marked = rebuilt.pop("reconstructed")
        assert json.loads(json.dumps(rebuilt, default=str)) == recorded, name
        evidence = marked["evidence"]
        if agent is Metered:
            calls = len(
                [
                    line
                    for line in (stored["dir"] / "run-1" / "sidecar.jsonl").read_text().splitlines()
                    if '"kind": "model_call"' in line and '"role": "agent"' in line
                ]
            )
            assert recorded["problems"][0] == "session 1, turn 1: step truncated at max_tokens"
            assert evidence["caps"]["tokens"]["reached"] == 1100 * calls
            assert evidence["caps"]["cost"]["reached"] == recorded["cost"]
            assert Decimal(recorded["cost"]) == Decimal("0.0045") * calls
            assert evidence["caps"]["seconds"]["at_least"] == 2.0 * calls
            assert evidence["caps"]["steps"]["reached"] == recorded["steps"]
        if name == "schedule":  # u2's one simulated message; the scripted lines and the agent's replies are no rounds
            assert evidence["caps"]["rounds_per_session"] == {"reached": 1, "pin": 60}
    assert evidence["infrastructure_failures"] == {"agent": 1, "simulator": 0}
    assert rebuilt["dropped"] and rebuilt["voided_attempts"] == []
    failed = json.loads((tmp_path / "new-ssl" / "report.json").read_text())["runs"][0]
    assert failed["dropped"] and failed["voided_attempts"] == [str(tmp_path / "ssl" / "void-1-1")]


def test_a_no_progress_end_cannot_be_told_from_the_files_and_reads_unknown(tmp_path, ungated):
    stored = live(tmp_path, "dir", n=1, caps=Caps(no_progress=1), agent=lambda: Metered(blank_last=True))
    assert stored["summary"]["runs"][0]["ended"] == "no progress"
    (stored["dir"] / "run-1" / "run.json").unlink()
    summary, _ = rescored(stored, tmp_path / "new")
    run = summary["runs"][0]
    evidence = run["reconstructed"]["evidence"]
    assert run["ended"] == "unknown" and evidence["schedule"]["reached"] == evidence["schedule"]["last"]
    assert evidence["caps"]["no_progress"] == {
        "reached": None,
        "pin": 1,
        "at_most": 1,
        "note": evidence["caps"]["no_progress"]["note"],
    }


def unfinished_pack(tmp_path):
    """write_pack's pack with a last item that never fires (it waits on a document that never arrives): the run
    stops at item 1 of session 2's 2, and the live runner records "schedule"."""
    from helpers import dump
    from test_runner import write_pack

    from workflow_kernel.kernel import yamlio
    from workflow_kernel.packs import pack as packs

    root, methods = write_pack(tmp_path)
    schedule, _ = yamlio.load((root / "schedule.yaml").read_text())
    schedule["sessions"][1]["items"].append(
        {"say": {"member": "u1", "text": "One last thing.", "when": {"after_turn_with": "never"}}}
    )
    (root / "schedule.yaml").write_text(dump(schedule))
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["material_hash"] = packs.material_hash(root)
    (root / "pack.yaml").write_text(dump(manifest))
    return root, methods


def asking_agent():
    """Settles x and asks r for d, and never records d: the question on d stays open."""

    def first(request):
        return call(
            ("focus", {"stage": "m.a"}),
            (
                "establish",
                {
                    "expectation": "m.a.x",
                    "state": "established",
                    "value": ["i"],
                    "reasons": "…",
                    "evidence": [{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}],
                },
            ),
            ("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}),
        )

    return Scripted([say("noted o"), first, say("asked r"), say("thanks"), say("nothing more")])


def unfinished(tmp_path):
    """A stored run that stops at item 1 of its last session's 2: its last cue round (u1's PASS) is silent, so the
    runner ends the session, noting the pending item, and the run, "schedule". The question on d stays open."""
    stored = live(
        tmp_path,
        "dir",
        n=1,
        pack=unfinished_pack(tmp_path / "pack"),
        agent=asking_agent,
        simulator=lambda: Scripted([say("PASS")] * 50),
        traps=[trap("unknown", target="a.d")],
    )
    (stored["dir"] / "run-1" / "run.json").unlink()
    return stored


NEVER_FIRED = (
    "session 2: item {'say': {'member': 'u1', 'text': 'One last thing.', 'when': {'after_turn_with': "
    "'never'}}} never fired: nobody spoke to start the turn it waits for"
)


def test_a_silent_last_cue_round_with_an_item_pending_is_the_schedules_end_with_the_runners_problem(tmp_path, ungated):
    stored = unfinished(tmp_path)
    recorded = json.loads(json.dumps(stored["summary"]["runs"][0], default=str))
    assert recorded["ended"] == "schedule" and recorded["problems"] == [NEVER_FIRED]
    summary, _ = rescored(stored, tmp_path / "new")
    run = summary["runs"][0]
    evidence = run.pop("reconstructed")["evidence"]
    assert json.loads(json.dumps(run, default=str)) == recorded  # "schedule", and the runner's problem word for word
    assert evidence["schedule"] == {"reached": {"session": 2, "item": 1}, "last": {"session": 2, "item": 2}}
    assert evidence["last_round"] == {
        "session": 2,
        "cued": ["u1"],
        "answers": ["PASS"],
        "silent": True,
        "pending": {"item": 2, "text": NEVER_FIRED.split("item ", 1)[1].split(" never fired")[0]},
    }
    assert summary["traps"]["t-unknown"]["endings"] == {"open at schedule end": 1}


def test_a_run_whose_files_show_no_end_reads_unknown_and_its_open_unknowns_read_open_at_unknown(tmp_path, ungated):
    stored = unfinished(tmp_path)
    sidecar = stored["dir"] / "run-1" / "sidecar.jsonl"
    lines = sidecar.read_text().splitlines(keepends=True)
    last_turn = max(i for i, line in enumerate(lines) if json.loads(line)["kind"] == "reply")
    sidecar.write_text("".join(lines[: last_turn + 1]))  # the files of a run cut off before its last cue round
    summary, _ = rescored(stored, tmp_path / "new")
    run = summary["runs"][0]
    assert (run["ended"], run["cap"], run["record"]) == ("unknown", None, "ended: unknown")
    assert not any("never fired" in p for p in run["problems"])
    evidence = run["reconstructed"]["evidence"]
    assert evidence["schedule"] == {"reached": {"session": 2, "item": 1}, "last": {"session": 2, "item": 2}}
    assert evidence["last_round"]["answers"] == [] and not evidence["last_round"]["silent"]
    assert summary["traps"]["t-unknown"]["endings"] == {"open at unknown": 1}  # apart from the three named
    assert summary["open_at_unknown"] == [{"run": 1, "traps": ["t-unknown"]}]  # and the run listed
    assert summary["rescore"]["reconstructed"] == [{"run": 1, "ended": "unknown", "cap": None, "evidence": evidence}]
    assert "open_at_unknown" not in stored["summary"]  # a live run's ending is always known


def test_the_last_cue_round_is_read_after_the_last_turn_and_point_and_in_the_last_session_only(tmp_path, ungated):
    from workflow_kernel.adapters.files import FileStore
    from workflow_kernel.evaluation.records import Sidecar
    from workflow_kernel.evaluation.rescore import final_round
    from workflow_kernel.kernel.journal import Journal
    from workflow_kernel.packs import pack as packs

    stored = unfinished(tmp_path)
    pack, _ = packs.load(stored["pack_root"], stored["methods_root"])
    events = Journal(FileStore(stored["dir"] / "run-1" / "case")).events()  # u1 holds a role: the session cues u1

    def read(*entries, journal=events):
        sidecar = Sidecar()
        for entry in entries:
            sidecar.add(entry)
        return final_round(sidecar, journal, pack)

    point, turn = (
        {"kind": "schedule", "session": 2, "item": 1, "seq": 9},
        {"kind": "reply", "role": "agent", "text": "x", "steps": 1},
    )

    def answer(text):  # noqa: E306
        return {"kind": "model_call", "role": "simulator", "text": text}

    confirmation = {"kind": "confirmation", "member": "u1"}
    assert read(point, turn, answer("CONFIRM"), confirmation, answer("pass"))["answers"] == ["pass"]  # a cue's only
    assert read(point, turn, answer("APPROVE"), {"kind": "approval"}, answer(" pass\n"))["silent"] is True
    assert read(turn, answer("PASS"), point)["silent"] is False  # before the last point: an earlier round's
    assert read(point, turn, journal=[])["silent"] is False  # no speaker cued: no round to show
    assert read(point, turn, answer("PASS"), journal=[])["silent"] is False  # u1 holds no role: never cued
    assert read(point, turn, answer(" PASS "), answer("PASS"))["silent"] is False  # two answers, one speaker cued
    assert read(point, answer("PASS"), turn)["silent"] is False  # an agent turn after it
    assert read(turn, point, answer(""))["silent"] is True  # after the last point too
    assert read(point, turn, answer("Hello"))["silent"] is False
    assert read(dict(point, session=1, item=6), turn, answer("PASS")) is None  # a later session could hide it
    assert read(dict(point, item=2), turn, answer("PASS"))["pending"] is None


def test_the_idle_bound_is_the_longest_run_of_blank_replies_and_no_schedule_point_is_none(tmp_path):
    from test_runner import write_pack

    from workflow_kernel.evaluation.records import Sidecar
    from workflow_kernel.evaluation.rescore import ending_evidence
    from workflow_kernel.packs import pack as packs

    pack, _ = packs.load(*write_pack(tmp_path))
    sidecar = Sidecar()
    for text in ("", " ", "x", "", "y"):
        sidecar.add({"kind": "reply", "role": "agent", "text": text, "steps": 1})
    found = ending_evidence(sidecar, [], pack, {"no_progress": 8})
    assert found["caps"]["no_progress"]["at_most"] == 2 and found["schedule"]["reached"] is None
    assert found["schedule"]["last"] == {"session": 2, "item": 1}


def evidence(**changes):
    caps = {
        "turns": {"reached": 3, "pin": 200},
        "steps": {"reached": 9, "pin": 1500},
        "tokens": {"reached": 100, "pin": None},
        "cost": {"reached": "0.5", "pin": "15"},
        "seconds": {"reached": None, "pin": 3600, "at_least": 12.5},
        "rounds_per_session": {"reached": 4, "pin": 60},
        "no_progress": {"reached": None, "pin": 8, "at_most": 1},
    }
    found = {
        "schedule": {"reached": {"session": 2, "item": 3}, "last": {"session": 2, "item": 3}},
        "caps": caps,
        "last_round": None,
        "infrastructure_failures": {"agent": 0, "simulator": 0},
    }
    for key, value in changes.items():
        if key in caps:
            caps[key].update(value)
        else:
            found[key] = value
    return found


def test_the_ending_is_derived_from_the_evidence_in_the_runners_order():
    assert derive_ending(evidence()) == ("schedule", None)
    assert derive_ending(
        evidence(schedule={"reached": {"session": 2, "item": 2}, "last": {"session": 2, "item": 3}})
    ) == ("unknown", None)
    assert derive_ending(evidence(schedule={"reached": None, "last": {"session": 1, "item": 1}})) == ("unknown", None)
    assert derive_ending(evidence(infrastructure_failures={"agent": 0, "simulator": 1}, turns={"reached": 200})) == (
        "provider error",
        None,
    )
    for name, reached, cap in (
        ("turns", 200, "turns"),
        ("steps", 1500, "steps"),
        ("cost", "15.0", "cost"),
        ("rounds_per_session", 60, "rounds"),
    ):
        assert derive_ending(evidence(**{name: {"reached": reached}})) == ("cap", cap), name
    assert derive_ending(evidence(tokens={"reached": 10, "pin": 10})) == ("cap", "tokens")
    assert derive_ending(evidence(tokens={"reached": 10**9})) == ("schedule", None)  # no pin, never reached
    assert derive_ending(evidence(seconds={"at_least": 3600})) == ("cap", "time")  # its lower bound reached the pin
    assert derive_ending(evidence(turns={"reached": 199}, steps={"reached": 1499})) == ("schedule", None)
    assert derive_ending(evidence(turns={"reached": 200}, steps={"reached": 1500})) == ("cap", "turns")
    assert derive_ending(evidence(no_progress={"at_most": 8})) == ("unknown", None)  # cannot be told apart
    assert derive_ending(evidence(no_progress={"at_most": 7})) == ("schedule", None)
    short = {"reached": {"session": 2, "item": 2}, "last": {"session": 2, "item": 3}}
    quiet = {"session": 2, "silent": True}
    assert derive_ending(evidence(schedule=short, last_round=quiet)) == ("schedule", None)  # nobody spoke
    assert derive_ending(evidence(schedule=short, last_round=dict(quiet, silent=False))) == ("unknown", None)
    assert derive_ending(evidence(no_progress={"at_most": 8}, last_round=quiet)) == ("schedule", None)  # rules it out
    assert derive_ending(evidence(turns={"reached": 200}, last_round=quiet)) == ("cap", "turns")  # caps first


def test_the_command_builds_the_judge_alone_and_passes_the_batch_and_its_files(tmp_path, monkeypatch, capsys):
    import workflow_kernel.adapters.bedrock as bedrock
    import workflow_kernel.evaluation.rescore as rescores
    from workflow_kernel.evaluation.__main__ import main

    class Model(Scripted):
        def parameters(self):
            return {"model": "m"}

    built = []
    monkeypatch.setattr(
        bedrock.BedrockModel, "from_profile", classmethod(lambda cls, *a, **k: built.append((a, k)) or Model([]))
    )
    seen = {}
    monkeypatch.setattr(rescores, "rescore", lambda *a, **k: seen.update(k, args=a) or {"runs": []})
    assert (
        main(
            [
                "score",
                "--batch",
                "d",
                "--out",
                "n",
                "--pack",
                str(index_over(tmp_path / "index")),
                "--set",
                "p",
                "--profile",
                "x",
                "--region",
                "r",
                "--register",
                "s",
                "--record-items",
                "i",
            ]
        )
        == 0
    )
    assert seen["args"] == (Path("d"), Path("n")) and (seen["register"], seen["record_items"]) == (Path("s"), Path("i"))
    assert seen["models"] == {"judge": {"model": "m"}} and seen["pack_root"] == Path("p")
    ((model_args, options),) = built  # the judge's model alone: no agent, no simulator
    assert model_args[2] == "eu.anthropic.claude-opus-5-5" and options["retry_connections"] is True
    monkeypatch.setattr(rescores, "rescore", lambda *a, **k: {"refused": "no"})
    assert (
        main(
            [
                "score",
                "--batch",
                "d",
                "--out",
                "n",
                "--pack",
                str(index_over(tmp_path / "index")),
                "--set",
                "p",
                "--profile",
                "x",
                "--region",
                "r",
            ]
        )
        == 1
    )


def thanking():
    """u2 says the answer for d once, and u1 thanks the agent once the confirmation's turn is in its transcript."""
    said = []

    def answer(request):
        member = request.system[1].splitlines()[0].removeprefix("# Your brief: ")
        text = request.messages[0].text
        if "Reply CONFIRM or NOT YET" in text:
            return say("CONFIRM")
        if "say now?" not in text:
            return say("PASS")
        if member == "u2" and "u2" not in said:
            said.append("u2")
            return say("The answer for d is p.")
        if member == "u1" and "(confirms m.a)" in text and "u1" not in said:
            said.append("u1")
            return say("Thanks, that settles a.")
        return say("PASS")

    return Scripted([answer] * 80)


def test_a_rescore_rebuilds_each_turn_as_its_batchs_runner_opened_it(tmp_path, ungated):
    stored = live(tmp_path, "dir", n=1, simulator=thanking)
    assert json.loads((stored["dir"] / "manifest.json").read_text())["extra"]["answers_open_turns"] is True
    older = tmp_path / "older"
    shutil.copytree(stored["dir"], older)
    manifest = json.loads((older / "manifest.json").read_text())
    del manifest["extra"]["answers_open_turns"]  # a batch from a runner before the turn rule
    (older / "manifest.json").write_text(json.dumps(manifest))

    def thanks_request(folder):
        lines = [json.loads(line) for line in (folder / "judge.jsonl").read_text().splitlines()]
        return next(
            e["task"] for e in lines if e.get("question") == "simulator" and "Thanks, that settles a." in e["task"]
        )

    rescored(stored, tmp_path / "new")
    rescored(dict(stored, dir=older), tmp_path / "new-older")
    assert "(confirms m.a)" in thanks_request(tmp_path / "new")
    assert "(confirms m.a)" not in thanks_request(tmp_path / "new-older")


def test_a_rescore_of_an_in_batch_calibration_gives_its_error_directions_from_its_own_items(tmp_path, ungated):
    from test_record_and_report import failing

    items = items_file(tmp_path / "own-items.jsonl", ITEMS)
    stored = live(tmp_path, "own", failing, calibration_items=items, report_dont_block=True)
    theirs = stored["summary"]["values"]["metrics"]["replies"]["error_direction"]
    assert theirs == ["status: errors mostly does_not_state→states (3 against 0)"]  # the batch's own, in-batch
    summary, _ = rescored(stored, tmp_path / "new", failing, record_items=items)
    assert summary["values"]["metrics"]["replies"]["error_direction"] == theirs
    summary, _ = rescored(stored, tmp_path / "new-without", failing)
    assert summary["values"]["metrics"]["replies"]["error_direction"] == [
        "status: error direction unavailable: no record items"
    ]
