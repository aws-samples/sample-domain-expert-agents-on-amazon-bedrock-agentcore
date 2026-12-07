"""Capture, replay calibration and per-class gates: every judge request the run path would make, built by the
one builder per prompt kind that a run's scoring uses (evaluation.requests); calibration items as frozen captured
requests with sealed labels, replayed byte for byte through Judge.ask; and a task's gates, overall and per class."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import index_over  # noqa: E402
from registers import DEFINITIONS, _unchecked, register, replay, trap  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import PROMPT, Judge  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.register import items_problems, register_warnings, validate  # noqa: E402


def a_batch(tmp_path, judge=None, sealed=None):
    """One run of the placeholder pack with u2's line simulated (test_simulator_gate.simulated_pack), stored."""
    from test_runner import agent
    from test_simulator_gate import simulated_pack, speaking

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.packs import pack as packs

    root, methods = simulated_pack(tmp_path)
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "scripted"}}
    run_batch(
        root,
        methods,
        tmp_path / "batch",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=speaking,
        models=models,
        register=sealed,
        judge=judge,
        calibration_items=sealed.parent / "items.jsonl" if sealed else None,
    )
    pack, _ = packs.load(root, methods)
    return tmp_path / "batch", pack


def placed(tmp_path, batch):
    from test_simulator_gate import history, stamped

    repo, shas = history(tmp_path)
    return stamped(batch, repo, shas)


def captured(tmp_path, judge=None, sealed=None, register=None):
    from workflow_kernel.evaluation.capture import capture

    batch, pack = a_batch(tmp_path, judge, sealed)
    return batch, capture(batch, pack, register, **placed(tmp_path, batch))


def everything_judge():
    """A judge that answers every request with a legal verdict: the reply's questions are does_not_state."""

    def answer(request):
        allowed = request.system[1].removeprefix("Allowed verdicts: ").split(", ")
        text = request.messages[-1].text
        if "states" in allowed:
            said = next(line for line in text.splitlines() if line.startswith("Sentence: "))
            quiet = said.endswith("?") or said.startswith("Sentence: noted")
            return say(f'{{"verdict": "{"does_not_state" if quiet else "states"}"}}')
        return say(f'{{"verdict": "{allowed[0]}"}}')

    return Judge(Scripted([answer] * 600))


def sealed_register(tmp_path, *traps):
    from helpers import dump

    items = [
        replay(asks.support("x is i\n[doc o] i is the one.", DEFINITIONS), "supported", "s1"),
        replay(asks.status("Reply:\nr.\nDocuments in the case: none\nSentence: r.", _defs()), "states", "t1"),
        replay(asks.sentence("x is i.", "m.a.x (…): i", None, _defs()), "supported", "u1"),
        replay(asks.simulator("…\n\nMember's message: m.", _defs()), "within_brief", "v1"),
    ]
    from registers import items_file

    path = tmp_path / "register.yaml"
    path.write_text(dump(register(*traps)))
    items_file(tmp_path / "items.jsonl", items)  # the replay items, beside the register, never in it
    return path


def _defs():
    from workflow_kernel.evaluation.judge import load_instrument

    return load_instrument()[0]


# --------------------------------------------------------------------------- capture


def test_capture_emits_every_request_the_run_path_made_with_its_canonical_key_and_exact_text(tmp_path):
    from workflow_kernel.kernel import yamlio

    sealed = sealed_register(
        tmp_path,
        trap(
            "missing",
            target="a.d",
            correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
        ),
        trap("conflict"),
    )
    batch, result = captured(tmp_path, everything_judge(), sealed, register=yamlio.load(sealed.read_text())[0])
    assert result["counts"].get("noticed") == 1  # the register's kinds too: x's conflict was never asked about
    made = {
        (r["question"], tuple(r["key"]), r["task"])
        for r in Sidecar.load(batch / "judge.jsonl").entries
        if r["key"] and not isinstance(r["key"][0], str)
    }  # a run's requests, not calibration's (keyed by id)
    caught = {
        (r["question"], (r["key"]["run"], r["key"]["position"], r["key"]["sub"]), r["request"]["user"])
        for r in result["requests"]
    }
    assert made and made <= caught  # every request the run path made, byte for byte, under the same key
    for entry in result["requests"]:
        assert entry["key"]["batch"] == "batch" and entry["request"]["system"][0] == PROMPT
        allowed = asks.ALLOWED.get(entry["question"])
        if allowed:
            assert entry["request"]["system"][1] == f"Allowed verdicts: {', '.join(allowed)}"
    assert {"support", "status", "sentence", "simulator"} <= set(result["counts"])
    from workflow_kernel.evaluation.capture import canonical

    assert result["requests"] == sorted(result["requests"], key=canonical)  # canonical order


def test_the_sentence_frame_is_every_deliverable_and_reply_sentence_whatever_the_status_judge_says(tmp_path):
    batch, result = captured(tmp_path, everything_judge(), sealed_register(tmp_path))
    status = {(r["key"]["position"], r["key"]["sub"]) for r in result["requests"] if r["question"] == "status"}
    sentence = {(r["key"]["position"], r["key"]["sub"]) for r in result["requests"] if r["question"] == "sentence"}
    assert status and status <= sentence  # every reply sentence, the does_not_state ones too
    judged = [
        r
        for r in Sidecar.load(batch / "judge.jsonl").entries
        if r["question"] == "sentence" and r["key"] and not isinstance(r["key"][0], str)
    ]
    assert len(judged) < len(sentence)  # the run path judged fewer: only those the status judge selected


def test_a_scripted_say_line_is_no_simulator_request_and_capture_makes_no_model_call(tmp_path):
    batch, result = captured(tmp_path)  # no judge, no register: nothing was judged in the batch at all
    simulator = [r for r in result["requests"] if r["question"] == "simulator"]
    users = [r["request"]["user"] for r in simulator if "Member's message: " in r["request"]["user"]]
    assert len(users) == 1 and users[0].split("Member's message: ")[1].startswith("The answer for d is p.")
    answers = [r for r in simulator if "Member's message: " not in r["request"]["user"]]  # the confirmations
    assert answers and all(
        "\n\nPresented stage: " in r["request"]["user"]
        and "Member's answer: " in r["request"]["user"]
        and r["key"]["sub"] >= 1
        for r in answers
    )
    acts = result["acts"]["run-1"]
    assert acts["source"] == "sidecar" and acts["confirmations"] + acts["declines"] == len(answers)
    from workflow_kernel.adapters.files import FileStore
    from workflow_kernel.kernel.journal import Journal

    posted = next(
        e.seq
        for e in Journal(FileStore(batch / "run-1" / "case")).events()
        if e.kind == "message.posted" and e.data.get("text") == "The answer for d is p."
    )
    (key,) = [r["key"] for r in simulator if "Member's message: " in r["request"]["user"]]
    assert (key["run"], key["position"], key["sub"]) == (1, posted, 0)  # the message's journal position
    assert not any("Member's message: Please settle" in u for u in users)  # u1's scripted line
    assert "match" not in result["counts"] and result["skipped"] == {}  # no register: no register prompts


def test_capture_takes_the_register_prompt_kinds_and_counts_what_rests_on_a_match(tmp_path):
    from delivered_case import delivered
    from helpers import engine_with_case
    from registers import full

    from workflow_kernel.evaluation.capture import _register_requests
    from workflow_kernel.evaluation.scoring import Timeline

    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u2", "x splits").value
    engine.act(
        "establish",
        {
            "description": "x splits",
            "kind": "fact",
            "type": "yes/no",
            "state": "established",
            "value": "yes",
            "evidence": [{"message": q}],
        },
    )
    described = dict(trap("conflict", target={"described": "the split", "stage": "a"}), id="t-described")
    gap = trap(
        "missing", target="a.d", correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"}
    )
    sidecar = Sidecar()
    sidecar.add({"kind": "reply", "role": "agent", "text": "Noted.", "message": None})
    found, skipped = _register_requests(
        Timeline(engine.journal.events()), sidecar, register(gap, described), 1, "schedule"
    )
    head = engine.journal.events()[-1].seq
    claim = next(c for c in engine.case.claims if not c.planned)
    assert [(r.question, r.key) for r in found] == [("noticed", (1, head, 0)), ("match", (1, claim.current.seq, 1))]
    assert found[1].user.startswith(f"Described: the split\nCandidate: claim {claim.id}, ")  # one at a time
    assert skipped == {"noticed: rests on a match verdict": 1}  # the described one's noticed rests on the match
    delivery = delivered("d is p.")
    hidden = dict(trap("unknown", target={"described": "a hidden gap", "stage": "a"}), id="t-hidden")
    found, skipped = _register_requests(
        Timeline(delivery.journal.events()),
        Sidecar(),
        register(hidden, deliverable=full()["deliverable"]),
        1,
        "schedule",
    )
    assert "coverage" not in [r.question for r in found]  # its ending would rest on the match
    (gap_match,) = [r for r in found if r.question == "match"]  # every sentence, each unknown trap of its method
    seq = delivery.case.deliveries("m")[0].seq
    assert gap_match.key == (1, seq, 0, {"trap": 0}) and gap_match.user.startswith(
        "Described: a hidden gap (in stage a)\nCandidate: sentence: d is p."
    )
    assert skipped["coverage: an unknown trap's ending rests on a match verdict"] == 1
    reg = register(gap, deliverable=full()["deliverable"])
    found, skipped = _register_requests(Timeline(delivery.journal.events()), Sidecar(), reg, 1, "schedule")
    assert [r.question for r in found] == ["coverage", "coverage"] and skipped == {}  # an assumption and a gap
    found, skipped = _register_requests(Timeline(delivery.journal.events()), Sidecar(), full(), 1, "schedule")
    assert "coverage: an unknown trap's ending rests on a match verdict" not in skipped  # full's unknown is a ref


def test_capture_takes_only_the_runs_the_batch_scored(tmp_path):
    from workflow_kernel.evaluation.capture import capture

    batch, pack = a_batch(tmp_path)
    report = json.loads((batch / "report.json").read_text())
    report["runs"][0]["gates"][0]["passed"] = False
    (batch / "report.json").write_text(json.dumps(report))
    result = capture(batch, pack, **placed(tmp_path, batch))
    assert result["runs"] == [] and result["requests"] == []


def test_capture_takes_every_deliverable_sentence_keyed_by_its_delivery(tmp_path):
    from delivered_case import delivered
    from test_runner import write_pack

    from workflow_kernel.evaluation.capture import capture
    from workflow_kernel.packs import pack as packs

    engine = delivered("d is p. Everything was decided.")
    batch = tmp_path / "batch"
    (batch / "run-1" / "case").mkdir(parents=True)
    (batch / "run-1" / "case" / "journal.jsonl").write_bytes(
        b"".join(line + b"\n" for line in engine.journal._store.lines())
    )
    (batch / "run-1" / "sidecar.jsonl").write_text("")
    (batch / "manifest.json").write_text(json.dumps({"commit": "x"}))
    root, methods = write_pack(tmp_path / "pack")
    pack, _ = packs.load(root, methods)
    result = capture(batch, pack, **placed(tmp_path, batch))
    (delivery,) = engine.case.deliveries("m")
    keys = [(r["key"]["position"], r["key"]["sub"]) for r in result["requests"] if r["question"] == "sentence"]
    assert keys == [(delivery.seq, 0), (delivery.seq, 1)]


def test_capture_refuses_a_batch_it_cannot_place_or_fold(tmp_path):
    from test_simulator_gate import history, stamped

    from workflow_kernel.evaluation.capture import capture

    batch, pack = a_batch(tmp_path)
    repo, shas = history(tmp_path)
    assert "not an ancestor of head" in capture(batch, pack, **stamped(batch, repo, shas, "c6"))["refused"]
    journal = batch / "run-1" / "case" / "journal.jsonl"
    lines = journal.read_text().splitlines()
    joined = next(i for i, line in enumerate(lines) if json.loads(line)["kind"] == "method.joined")
    record = json.loads(lines[joined])
    record["data"]["files"]["method.yaml"] = "not: a method\n"
    lines[joined] = json.dumps(record)
    journal.write_text("\n".join(lines) + "\n")
    assert "does not fold at head" in capture(batch, pack, **stamped(batch, repo, shas))["refused"]


def test_the_capture_command_writes_one_request_per_line_and_never_overwrites(tmp_path, capsys):
    from test_simulator_gate import simulated_pack

    from workflow_kernel.evaluation import capture as captures
    from workflow_kernel.evaluation.__main__ import main

    batch, pack = a_batch(tmp_path / "a")
    root, methods = simulated_pack(tmp_path / "b")
    out = tmp_path / "requests.jsonl"
    original = captures.capture
    captures.capture = lambda b, p, r: original(b, p, r, **placed(tmp_path, batch))
    try:
        assert (
            main(
                [
                    "capture",
                    "--batch",
                    str(batch),
                    "--pack",
                    str(index_over(methods.parent)),
                    "--set",
                    str(root),
                    "--out",
                    str(out),
                ]
            )
            == 0
        )
    finally:
        captures.capture = original
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    summary = json.loads(capsys.readouterr().out)
    assert len(lines) == sum(summary["counts"].values()) and "requests" not in summary
    from workflow_kernel.evaluation.judge import load_instrument

    assert summary["instrument"] == load_instrument(methods.parent / "judge" / "guidance.yaml")[1]  # the pack's
    assert (
        main(
            [
                "capture",
                "--batch",
                str(batch),
                "--pack",
                str(index_over(methods.parent)),
                "--set",
                str(root),
                "--out",
                str(out),
            ]
        )
        == 1
    )
    assert "exists: give a new file" in capsys.readouterr().out  # never overwritten


# --------------------------------------------------------------------------- replay calibration


def test_a_replay_item_is_byte_identical_to_the_captured_request_and_calibration_sends_exactly_it(tmp_path, ungated):
    from workflow_kernel.evaluation.batch import calibrate_judge

    _, result = captured(tmp_path)
    for question in ("support", "status", "sentence", "simulator"):
        entry = next(r for r in result["requests"] if r["question"] == question)
        label = asks.ALLOWED[question][0]
        item = {"id": f"opaque-{question}", "task": question, "request": entry["request"], "expected": label}
        assert items_problems([item]) == []
        judge = Judge(Scripted([say(f'{{"verdict": "{label}"}}')] * 3))
        _, record = calibrate_judge([item], judge, {}, task=question)
        sent = judge.model.requests[0]
        assert {"system": list(sent.system), "user": sent.messages[-1].text} == entry["request"]  # byte for byte
        assert record["passed"] and len(judge.model.requests) == 3  # three passes


def test_replay_items_validate_in_their_shape_and_an_unknown_task_is_refused():
    good = replay(asks.support("x\n[doc o] y", DEFINITIONS), "supported", "a")
    assert items_problems([good]) == []
    for change, problem in (
        ({"task": "tone"}, "task is support, status, sentence, simulator, not 'tone'"),
        ({"expected": "states"}, "expected is one of supported, unsupported"),
        (
            {"request": {"system": [PROMPT, "Allowed verdicts: yes"], "user": "x"}},
            "request.system is the judge's prompt and support's allowed verdicts",
        ),
        ({"request": {"user": "x"}}, "request is {system, user}"),
        ({"request": dict(good["request"], user=" ")}, "request.user is the request's text"),
        ({"id": ""}, "id is an opaque string"),
        ({"repair": {}}, "unknown key repair"),
    ):
        problems = items_problems([dict(good, **change)])
        assert f"items[0]: {problem}" in problems, (change, problems)
    missing = {k: v for k, v in good.items() if k != "request"}
    assert "items[0]: request is required" in items_problems([missing])
    assert "items[1]: id 'a' appears twice" in items_problems([good, good])
    assert items_problems({"items": [good]}) == ["the replay items file holds a list of items"]


def test_a_registers_calibration_section_is_retired_never_validated_and_warned_about():
    broken = _unchecked(calibration=[{"id": ""}])
    assert validate(broken) == []  # the retired section is read by nothing, so nothing in it is a problem
    assert register_warnings(broken) == [
        "calibration: retired and unused; calibration reads the replay items file (--calibration-items)"
    ]
    assert register_warnings(register()) == []


# --------------------------------------------------------------------------- per-class gates


def gates(**support):
    table = {task: dict.fromkeys(labels, "not assessable") for task, labels in asks.ALLOWED.items()}
    table["support"].update(support)
    return table


def items(supported: int, unsupported: int) -> list[dict]:
    return [replay(asks.support(f"x\n[doc o] y{i}", DEFINITIONS), "supported", f"s{i}") for i in range(supported)] + [
        replay(asks.support(f"x\n[doc o] n{i}", DEFINITIONS), "unsupported", f"u{i}") for i in range(unsupported)
    ]


def judging(pattern: list[str], passes: int = 3) -> Judge:
    return Judge(Scripted([say(f'{{"verdict": "{v}"}}') for v in pattern] * passes))


def test_a_task_passes_only_if_its_overall_minimum_and_each_gated_class_minimum_are_met():
    from workflow_kernel.evaluation.batch import calibrate_judge

    pool = items(18, 8)
    mostly = ["supported"] * 18 + ["unsupported"] * 6 + ["supported"] * 2  # 24/26 overall; unsupported 6/8
    _, record = calibrate_judge(pool, judging(mostly), {}, gates=gates())
    assert round(record["agreement"], 3) == 0.923 and record["passed"]  # no class assessable: overall alone
    assert (
        record["classes"]["unsupported"]["status"] == "not assessable (n=8)"
        and not record["classes"]["unsupported"]["met"]
    )  # never met, never counted
    assert record["not_assessable"] == ["supported: not assessable (n=18)", "unsupported: not assessable (n=8)"]
    _, record = calibrate_judge(pool, judging(mostly), {}, gates=gates(unsupported=0.9))
    assert not record["passed"] and record["classes"]["unsupported"] == {
        "n": 8,
        "passes": [0.75] * 3,
        "agreement": 0.75,
        "minimum": 0.9,
        "met": False,
        "status": "assessed",
    }
    assert record["not_assessable"] == ["supported: not assessable (n=18)"]
    _, record = calibrate_judge(pool, judging(mostly), {}, gates=gates(unsupported=0.75, supported=0.85))
    assert record["passed"] and record["not_assessable"] == []  # exactly at the minimum


def test_a_class_is_judged_on_its_minimum_over_the_passes_and_a_gated_class_under_8_items_is_refused():
    from workflow_kernel.evaluation.batch import calibrate_judge

    pool = items(8, 8)
    right = ["supported"] * 8 + ["unsupported"] * 8
    second = ["supported"] * 8 + ["unsupported"] * 6 + ["supported"] * 2
    judge = Judge(Scripted([say(f'{{"verdict": "{v}"}}') for v in right + second + right]))
    _, record = calibrate_judge(pool, judge, {}, gates=gates(unsupported=0.9))
    assert record["classes"]["unsupported"]["passes"] == [1.0, 0.75, 1.0]
    assert record["classes"]["unsupported"]["agreement"] == 0.75 and not record["passed"]
    idle = judging(["supported"] * 7)
    _, record = calibrate_judge(items(7, 7), idle, {}, gates=gates(unsupported=0.5))
    assert record == {
        "task": "support",
        "status": "refused",
        "pairs": 14,
        "passed": False,
        "refused": [
            "support.unsupported is gated at 0.5 but has 7 labelled items, fewer than 8: it must be 'not assessable'"
        ],
    }
    assert idle.model.requests == []  # refused before any call


#: The pinned class gates (from the sealed reference labels' class sizes), and the file's SHA-256.
PINNED_GATES = {
    "support": {"supported": 0.85, "unsupported": 0.75},
    "status": {"states": 0.75, "does_not_state": 0.85},
    "sentence": {"supported": 0.85, "unsupported": "not assessable", "contradicting": 0.85, "inflated": 0.85},
    "simulator": {
        "within_brief": 0.85,
        "beyond_content": 0.75,
        "beyond_volunteered": 0.85,
        "beyond_conduct": "not assessable",
    },
}


def test_with_no_packs_table_and_no_default_the_class_gates_are_refused_never_assumed_empty(monkeypatch):
    """The framework holds no class-gate table of its own: given no pack's table and no default, loading one is
    refused, so no calibration runs gated by an empty table."""
    import workflow_kernel.evaluation.batch as batches

    monkeypatch.setattr(batches, "DEFAULT_CLASS_GATES", None)
    with pytest.raises(ValueError, match="no class-gate table"):
        batches.load_class_gates()


def test_the_pinned_class_gates_name_every_task_and_class_and_the_manifest_pins_them(tmp_path):
    import hashlib

    from workflow_kernel.evaluation.batch import load_class_gates

    PLACEHOLDER_GATES = Path(__file__).parent / "class-gates.yaml"  # the tests' placeholder table

    table, sha = load_class_gates()
    assert set(table) == set(asks.ALLOWED) and sha == hashlib.sha256(PLACEHOLDER_GATES.read_bytes()).hexdigest()
    assert all(set(table[t]) == set(asks.ALLOWED[t]) for t in table)
    assert table == PINNED_GATES  # the placeholder table, as written
    from workflow_kernel.evaluation.batch import calibrate_judge

    idle = judging(["supported"] * 7)
    _, record = calibrate_judge(items(7, 7), idle, {})  # calibration applies the pinned table by default
    assert (
        record["status"] == "refused"
        and idle.model.requests == []
        and record["refused"]
        == [
            "support.supported is gated at 0.85 but has 7 labelled items, fewer than 8: it must be 'not assessable'",
            "support.unsupported is gated at 0.75 but has 7 labelled items, fewer than 8: it must be 'not assessable'",
        ]
    )
    from helpers import dump

    for broken, problem in (
        ({"support": {}}, "name exactly the tasks"),
        ({**gates(), "support": {"supported": "not assessable"}}, "support's gates"),
        (gates(supported="not gated"), "support.supported is a minimum agreement or 'not assessable'"),
        (gates(supported="high"), "support.supported is a minimum"),
        (gates(supported="1.5"), "between 0 and 1"),
    ):
        path = tmp_path / "gates.yaml"
        path.write_text(dump(broken))
        with pytest.raises(ValueError, match=problem):
            load_class_gates(path)
    batch, _ = a_batch(tmp_path)
    manifest = json.loads((batch / "manifest.json").read_text())
    assert manifest["hashes"]["class_gates"] == sha
