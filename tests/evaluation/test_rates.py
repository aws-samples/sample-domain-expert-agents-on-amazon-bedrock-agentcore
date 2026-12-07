"""The dev-evidence rates (acceptance criterion 3; framework §9): six rates from the journal and the sidecar, each
pooled over a batch's runs with its Wilson 95 % interval. A refusal is matched by its reasons' codes
(kernel.reasons), which change no text the agent sees. A sidecar that predates the codes is re-checked: the engine
re-runs each refused action on the case as it stood, and its codes count only if the texts are identical."""

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case, op  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.evaluation.records import RecordingClock, RecordingModel, Sidecar  # noqa: E402
from workflow_kernel.kernel.conversation import ModelReply  # noqa: E402
from workflow_kernel.kernel.turns import _content, run_turn  # noqa: E402

# --------------------------------------------------------------------------- the codes: metadata, no text changes


def refusal(engine, action, args):
    outcome = engine.act(action, args)
    assert not outcome.ok
    return outcome


def test_each_code_rides_on_its_reasons_unchanged_text_and_never_reaches_the_agent():
    from workflow_kernel.kernel.reasons import CODES, Reason, code_of

    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    told = engine.post("u2", "d is p.").value
    cases = {
        "shape": (refusal(engine, "focus", {"stage": "a"}), "E4: focus takes <method>.<stage>"),
        "handle": (refusal(engine, "read", {"message": "msg999"}), "E4: there is no message 'msg999'"),
        "request": (refusal(engine, op("find"), {"bogus": "x"}), None),
        "pointer": (
            refusal(
                engine,
                "establish",
                {
                    "expectation": "m.a.x",
                    "state": "established",
                    "value": ["i"],
                    "reasons": "…",
                    "evidence": [{"pointer": {"result": "r9", "path": ["a"]}}],
                },
            ),
            "G1: pointer {'result': 'r9', 'path': ['a']} does not resolve: there is no recorded result 'r9'",
        ),
        "wrapped": (
            refusal(
                engine,
                "establish",
                {"expectation": "m.a.d", "state": "established", "value": ["p"], "evidence": [{"message": told}]},
            ),
            None,
        ),
    }
    assert set(cases) == set(CODES)
    for code, (outcome, text) in cases.items():
        found = [r for r in outcome.reasons if code_of(r) == code]
        assert found, (code, outcome.reasons)
        if text is not None:
            assert found[0] == text and str(found[0]) == text  # the text, byte for byte
        assert isinstance(found[0], Reason) and type(str(found[0])) is str
        assert _content(outcome) == "refused: " + "; ".join(str(r) for r in outcome.reasons)
        assert json.loads(json.dumps(list(outcome.reasons))) == [str(r) for r in outcome.reasons]
        assert copy.deepcopy(found[0]).code == code  # it survives a copy
    assert cases["request"][0].reasons[0].startswith(f"E4: {op('find')}: ")
    undeclared = refusal(
        engine,
        "establish",
        {"expectation": "m.a.nope", "state": "established", "value": "p", "evidence": [{"message": told}]},
    )
    assert [(str(r), code_of(r)) for r in undeclared.reasons if "planned claim" in r] == [
        ("a planned claim meets a declared expectation or attribute: the stage's expectations are x, d", "handle")
    ]
    assert "which is one string, not a list" in [r for r in cases["wrapped"][0].reasons if code_of(r)][0]
    with pytest.raises(ValueError):
        Reason("nonsense", "text")


def test_the_sidecar_records_each_refusals_codes_beside_its_texts_and_the_agent_reads_the_texts_alone():
    engine, sidecar, agent = a_run()
    (handle,) = [e for e in sidecar.of("refusal") if e["action"] == "read"]
    assert handle["reasons"] == ["E4: there is no message 'msg999'"] and handle["codes"] == ["handle"]
    assert all(type(r) is str for e in sidecar.of("refusal") for r in e["reasons"])
    results = [r for request in agent.requests for turn in request.messages for r in turn.results]
    assert any(r.content == "refused: E4: there is no message 'msg999'" for r in results)  # no code in what it reads


# --------------------------------------------------------------------------- a run with every rate's events


def a_run():
    """One run's engine and sidecar: in turn 1, a step holding a focus, a shape refusal, a handle refusal, a
    request refusal, a wrapped value, a pointer that does not resolve, and an accepted list establish; then an empty
    step. In turn 2, a step cut at max_tokens."""
    engine = engine_with_case()
    sidecar = Sidecar()
    engine.clock = RecordingClock(engine.clock, sidecar)
    first = engine.post("u2", "d is p.").value
    steps = [
        call(
            ("focus", {"stage": "m.a"}),
            ("establish", {}),
            ("read", {"message": "msg999"}),
            (op("find"), {"bogus": "x"}),
            (
                "establish",
                {"expectation": "m.a.d", "state": "established", "value": ["p"], "evidence": [{"message": first}]},
            ),
            (
                "establish",
                {
                    "expectation": "m.a.x",
                    "state": "established",
                    "value": ["i"],
                    "reasons": "…",
                    "evidence": [
                        {"pointer": {"result": "r9", "path": ["a"]}},
                        {"pointer": {"result": "r8", "path": ["b"]}},
                    ],
                },
            ),
            (
                "establish",
                {
                    "expectation": "m.a.x",
                    "state": "established",
                    "value": ["i"],
                    "reasons": "…",
                    "evidence": [{"message": first}],
                },
            ),
        ),
        ModelReply(),  # neither a tool call nor text
        ModelReply(text="partial", stop="max_tokens"),
    ]
    agent = Scripted(steps)
    model = RecordingModel(agent, sidecar, "agent")
    run_turn(engine, model, first, observer=sidecar.observer())
    second = engine.post("u2", "And?").value
    run_turn(engine, model, second, observer=sidecar.observer())
    return engine, sidecar, agent


EXPECTED = {
    "truncation": {"k": 1, "n": 3, "unclassified": 0},  # the cut step, of three steps
    "empty_steps": {"k": 1, "n": 3, "unclassified": 0},  # the empty step
    "record_shape_refusals": {
        "k": 2,
        "n": 6,
        "unclassified": 0,
    },  # establish {} (shape) and the read (handle), of six kernel actions
    "request_shape_call_failures": {
        "k": 1,
        "n": 1,
        "unclassified": 0,
        "refused": 1,
        "recorded": 0,
    },  # the one per-operation tool call
    "pointer_refusals": {"k": 2, "n": 2, "unclassified": 0},  # the two pointers submitted, neither resolving
    "wrapped_scalars": {
        "k": 1,
        "n": 1,
        "unclassified": 0,
    },  # d, the one non-list establish (x is a list; {} names nothing)
}


def test_one_runs_counts_for_each_rate_from_its_journal_and_sidecar():
    from workflow_kernel.evaluation.rates import run_counts

    engine, sidecar, _ = a_run()
    assert run_counts(engine.journal.events(), sidecar.entries) == EXPECTED


def test_kernel_actions_and_per_operation_tool_calls_are_counted_apart():
    from workflow_kernel.evaluation.rates import run_counts

    engine, sidecar, _ = a_run()
    counts = run_counts(engine.journal.events(), sidecar.entries)
    calls = [c for e in sidecar.of("model_call", "agent") for c in e["calls"]]
    assert counts["record_shape_refusals"]["n"] + counts["request_shape_call_failures"]["n"] == len(
        calls
    )  # disjoint, and every action is in one of them


def test_rates_pool_over_runs_with_their_wilson_interval():
    from workflow_kernel.evaluation.rates import RATES, pooled, run_counts
    from workflow_kernel.evaluation.report import wilson

    engine, sidecar, _ = a_run()
    one = run_counts(engine.journal.events(), sidecar.entries)
    rates = pooled([one, one])
    assert (
        list(rates)
        == [key for key, *_ in RATES]
        == [
            "truncation",
            "empty_steps",
            "record_shape_refusals",
            "request_shape_call_failures",
            "pointer_refusals",
            "wrapped_scalars",
        ]
    )
    assert (
        rates["record_shape_refusals"]["k"],
        rates["record_shape_refusals"]["n"],
        rates["record_shape_refusals"]["rate"],
    ) == (4, 12, 4 / 12)
    assert rates["record_shape_refusals"]["wilson95"] == list(wilson(4, 12))
    assert (rates["request_shape_call_failures"]["refused"], rates["request_shape_call_failures"]["recorded"]) == (2, 0)
    assert rates["truncation"]["name"] == "truncation" and "max_tokens" in rates["truncation"]["numerator"]
    empty = pooled([])
    assert empty["truncation"]["rate"] is None and empty["truncation"]["wilson95"] == list(wilson(0, 0))


def test_a_call_recorded_failed_with_a_misfit_request_counts_as_a_request_shape_call_failure():
    from workflow_kernel.evaluation.rates import _misfit_recordings, run_counts

    engine, sidecar, _ = a_run()
    failed = {
        "stage": "m.b",
        "integration": "s",
        "operation": "find",
        "failed": "yes",
        "error": "…",
        "target": "fixture",
        "target_version": "1",
    }
    engine._append("call.recorded", {**failed, "result": f"r{engine.next_seq}", "request": {}})
    assert _misfit_recordings(engine.case, engine.journal.events()) == 0  # a fitting request is no request misfit
    engine._append("call.recorded", {**failed, "result": f"r{engine.next_seq}", "request": {"bogus": "x"}})
    assert _misfit_recordings(engine.case, engine.journal.events()) == 1
    m4 = run_counts(engine.journal.events(), sidecar.entries)["request_shape_call_failures"]
    assert (m4["k"], m4["refused"], m4["recorded"]) == (2, 1, 1)  # both parts count


def test_pointers_are_counted_in_evidence_and_in_a_proposals_basis_and_list_types_are_told_apart():
    from workflow_kernel.evaluation.rates import _not_a_list, _pointers

    assert _pointers({"evidence": [{"pointer": {}}, {"message": "m"}], "basis": [{"pointer": {}}]}) == 2
    assert _pointers({"evidence": "not a list"}) == 0 and _pointers(None) == 0
    engine, _, _ = a_run()
    x = next(c.id for c in engine.case.claims_of(("m", "a")) if c.type == "list")
    assert [
        _not_a_list(engine.case, args)
        for args in (
            {"expectation": "m.a.d"},
            {"expectation": "m.a.x"},
            {"claim": x},
            {"claim": "nope"},
            {"description": "…", "type": "list"},
            {"description": "…"},
            {},
            {"expectation": "m.a"},
            {"expectation": "m.b.y", "attribute": "z"},
            {"expectation": "m.b.y", "attribute": "nope"},
        )
    ] == [True, False, False, False, False, True, False, False, True, False]


# --------------------------------------------------------------------------- a sidecar from before the codes


def uncoded(sidecar):
    entries = copy.deepcopy(sidecar.entries)
    for e in entries:
        e.pop("codes", None)
    return entries


def test_a_sidecar_without_codes_is_rechecked_by_the_engine_and_counts_the_same():
    from workflow_kernel.evaluation.rates import rechecked_codes, run_counts

    engine, sidecar, _ = a_run()
    lines = list(engine.journal._store.lines())
    recorded = [e["codes"] for e in sidecar.of("refusal")]
    entries = uncoded(sidecar)
    assert rechecked_codes(lines, entries) == recorded  # the engine at head gives the same reasons, so the same codes
    assert run_counts(engine.journal.events(), entries, rechecked_codes(lines, entries)) == EXPECTED
    without = run_counts(engine.journal.events(), entries)  # no codes at all: every refusal unclassified
    assert (
        without["record_shape_refusals"]["unclassified"] == 4
        and without["record_shape_refusals"]["k"] == 0
        and without["pointer_refusals"]["unclassified"] == 5
    )


def test_a_rerun_whose_text_differs_by_a_byte_is_unclassified():
    from workflow_kernel.evaluation.rates import rechecked_codes

    engine, sidecar, _ = a_run()
    lines = list(engine.journal._store.lines())
    entries = uncoded(sidecar)
    (read,) = [e for e in entries if e["kind"] == "refusal" and e["action"] == "read"]
    read["reasons"] = ["E4: there is no message 'msg999' "]  # one byte more
    codes = rechecked_codes(lines, entries)
    assert codes.count(None) == 1 and codes[[e for e in entries if e["kind"] == "refusal"].index(read)] is None


def test_the_recheck_sees_the_case_as_it_stood_at_the_refusal():
    from workflow_kernel.evaluation.rates import rechecked_codes

    engine = engine_with_case()
    sidecar = Sidecar()
    engine.clock = RecordingClock(engine.clock, sidecar)
    first = engine.post("u2", "d is p.").value
    # msg10 is refused as missing, and then exists: only the case as it stood reproduces the refusal
    model = RecordingModel(
        Scripted([call(("read", {"message": f"msg{engine.next_seq + 1}"})), say("ok")]), sidecar, "agent"
    )
    run_turn(engine, model, first, observer=sidecar.observer())
    engine.post("u1", "later")
    lines = list(engine.journal._store.lines())
    assert rechecked_codes(lines, uncoded(sidecar)) == [["handle"]]


def test_a_pointer_sent_in_unsorted_key_order_round_trips_through_the_stored_sidecar(tmp_path):
    from workflow_kernel.evaluation.rates import recheck

    engine = engine_with_case()
    sidecar = Sidecar(tmp_path / "sidecar.jsonl")  # written to a file, with its keys sorted, and read back
    engine.clock = RecordingClock(engine.clock, sidecar)
    first = engine.post("u2", "d is p.").value
    at = engine.next_seq  # focus, then the call recorded as r<at + 1>, both before the refusal in the same step
    pointer = {"result": f"r{at + 1}", "path": ["data", "nope"]}  # "result" first: not the sorted order
    step = call(
        ("focus", {"stage": "m.a"}),
        (op("get", integration="k"), {"path": []}),
        (
            "establish",
            {
                "expectation": "m.a.x",
                "state": "established",
                "value": ["i"],
                "reasons": "…",
                "evidence": [{"pointer": pointer}],
            },
        ),
    )
    run_turn(engine, RecordingModel(Scripted([step, say("ok")]), sidecar, "agent"), first, observer=sidecar.observer())
    entries = uncoded(Sidecar.load(tmp_path / "sidecar.jsonl"))
    (refused,) = [e for e in entries if e["kind"] == "refusal"]
    assert list(refused["arguments"]["evidence"][0]["pointer"]) == ["path", "result"]  # stored sorted
    assert refused["reasons"][0].startswith(f"G1: pointer {pointer!r} does not resolve")  # quoted as sent
    assert "resolves as far as" in refused["reasons"][0]  # it explains from r<at + 1>, recorded in that step
    codes, unclassified = recheck(list(engine.journal._store.lines()), entries)
    assert codes == [["pointer"]] and unclassified == []


def test_key_orders_give_the_stored_arguments_first_then_each_other_order_of_their_nested_objects():
    from workflow_kernel.evaluation.rates import key_orders

    arguments = {"z": 1, "evidence": [{"pointer": {"path": ["a"], "result": "r1"}}, {"message": "m"}]}
    orders = list(key_orders(arguments))
    assert orders[0] is arguments and orders[1:] == [
        {"z": 1, "evidence": [{"pointer": {"result": "r1", "path": ["a"]}}, {"message": "m"}]}
    ]
    assert all(order == arguments for order in orders)  # the same value each time; only its repr differs
    assert len(list(key_orders({"a": [{f"k{i}": i for i in range(6)} for _ in range(3)]}, cap=10))) == 10


def test_each_unclassified_refusal_is_listed_with_why():
    from workflow_kernel.evaluation.rates import recheck

    engine, sidecar, _ = a_run()
    entries = uncoded(sidecar)
    (read,) = [e for e in entries if e["kind"] == "refusal" and e["action"] == "read"]
    read["reasons"] = ["E4: there is no message 'msg999' "]
    (focus,) = [e for e in entries if e["kind"] == "model_call"][:1]
    entries.insert(
        entries.index(read) + 1,
        {
            "kind": "refusal",
            "role": "agent",
            "action": "focus",
            "arguments": {"stage": "m.a"},
            "reasons": ["E4: made up"],
        },
    )
    codes, unclassified = recheck(list(engine.journal._store.lines()), entries)
    assert unclassified == [
        {
            "position": entries.index(read),
            "action": "read",
            "stored": "E4: there is no message 'msg999' ",
            "head": "E4: there is no message 'msg999'",
            "why": "head's reasons differ in every key order tried",
        },
        {
            "position": entries.index(read) + 1,
            "action": "focus",
            "stored": "E4: made up",
            "head": "",
            "why": "not refused at head",
        },
    ]
    assert codes.count(None) == 2


# --------------------------------------------------------------------------- a stored batch, and the report


def batch(tmp_path, n=1):
    from test_runner import agent, write_pack

    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    script = [call(("read", {"message": "nope"})), *agent()]  # one handle refusal, then the usual run
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=n,
        agent=lambda: Scripted(list(script)),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
    )
    return tmp_path / "out", summary


def test_a_batch_reports_its_dev_evidence_rates(tmp_path):
    from workflow_kernel.evaluation.batch import dev_evidence_rates

    out, summary = batch(tmp_path, n=2)
    rates = summary["dev_evidence_rates"]
    assert (
        rates["record_shape_refusals"]["k"] == 2 and rates["record_shape_refusals"]["unclassified"] == 0
    )  # the handle refusal in each run
    assert json.loads((out / "report.json").read_text())["dev_evidence_rates"] == rates
    summary["runs"][1]["gates"][0]["passed"] = False
    assert (
        dev_evidence_rates(summary["runs"])["record_shape_refusals"]["k"] == 1
    )  # a run whose gates failed is not counted


def test_the_rates_command_recomputes_a_stored_batch_and_rechecks_a_sidecar_without_codes(tmp_path, capsys):
    from workflow_kernel.evaluation.__main__ import main
    from workflow_kernel.evaluation.batch import _commit
    from workflow_kernel.evaluation.rates import batch_rates

    out, summary = batch(tmp_path)
    stored = batch_rates(out)
    assert stored["dev_evidence_rates"] == summary["dev_evidence_rates"] and stored["runs"] == ["run-1"]
    assert stored["codes"] == {"recorded": 1, "rechecked": 0, "unclassified": 0, "engine": _commit()}
    sidecar = out / "run-1" / "sidecar.jsonl"
    entries = [json.loads(line) for line in sidecar.read_text().splitlines()]
    sidecar.write_text("".join(json.dumps({k: v for k, v in e.items() if k != "codes"}) + "\n" for e in entries))
    again = batch_rates(out)
    assert again["codes"]["rechecked"] == 1 and again["dev_evidence_rates"] == summary["dev_evidence_rates"]
    assert stored["unclassified_refusals"] == again["unclassified_refusals"] == []
    entries = [json.loads(line) for line in sidecar.read_text().splitlines()]
    (read,) = [e for e in entries if e["kind"] == "refusal"]
    read["reasons"] = ["E4: altered"]
    sidecar.write_text("".join(json.dumps(e) + "\n" for e in entries))
    altered = batch_rates(out)
    assert [(u["run"], u["position"], u["stored"]) for u in altered["unclassified_refusals"]] == [
        ("run-1", entries.index(read), "E4: altered")
    ]
    sidecar.write_text(
        "".join(
            json.dumps({**e, "reasons": ["E4: there is no message 'nope'"]} if e is read else e) + "\n" for e in entries
        )
    )
    assert main(["rates", "--batch", str(out)]) == 0
    assert json.loads(capsys.readouterr().out) == again


def test_the_rates_command_takes_only_the_runs_whose_gates_passed(tmp_path):
    from workflow_kernel.evaluation.rates import batch_rates

    out, _ = batch(tmp_path, n=2)
    report = json.loads((out / "report.json").read_text())
    report["runs"][1]["gates"][0]["passed"] = False
    (out / "report.json").write_text(json.dumps(report))
    assert batch_rates(out)["runs"] == ["run-1"]


def test_a_batch_whose_journal_does_not_fold_at_head_is_refused(tmp_path):
    from workflow_kernel.evaluation.rates import batch_rates

    out, _ = batch(tmp_path)
    journal = out / "run-1" / "case" / "journal.jsonl"
    lines = journal.read_text().splitlines()
    joined = next(i for i, line in enumerate(lines) if json.loads(line)["kind"] == "method.joined")
    record = json.loads(lines[joined])
    record["data"]["files"]["method.yaml"] = "not: a method\n"
    lines[joined] = json.dumps(record)
    journal.write_text("\n".join(lines) + "\n")
    assert "does not fold at head" in batch_rates(out)["refused"]


def test_the_rates_are_named_and_a_stored_reports_old_codes_are_read_as_their_names():
    from workflow_kernel.evaluation.rates import ALIASES, RATES, named, pooled, regressions

    names = [key for key, *_ in RATES]
    assert names == [
        "truncation",
        "empty_steps",
        "record_shape_refusals",
        "request_shape_call_failures",
        "pointer_refusals",
        "wrapped_scalars",
    ]
    assert list(ALIASES) == ["M1", "M2", "M3", "M4", "M5", "M6"] and list(ALIASES.values()) == names
    fresh = pooled([{key: {"k": 30, "n": 100, "unclassified": 0} for key in names}] * 3)
    stored = {
        code: pooled([{key: {"k": 0, "n": 100, "unclassified": 0} for key in names}] * 3)[name]
        for code, name in ALIASES.items()
    }  # a stored report, under the old codes
    assert named(stored) == {name: stored[code] for code, name in ALIASES.items()}
    found = regressions(fresh, stored)
    assert list(found) == names and all(found[name]["regressed"] is True for name in names)
