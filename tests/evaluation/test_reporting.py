"""Voids, turns, ask precision and reporting: a void outcome leaves the value blocks and the ask
metrics; a document a member brings opens a turn, as the runner counts it; ask precision counts a described target's
questions through the matcher; the report counts endings, consequents and ambiguous matches, flags value-correctness
changes as unstable, and computes acceptance criteria 1 and 4 at batch level."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case  # noqa: E402
from registers import register, trap  # noqa: E402

from workflow_kernel.evaluation import metrics, report  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.scoring import Outcome, Timeline  # noqa: E402


def at_a():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    return engine


# --------------------------------------------------------------------------- turns


def test_a_document_a_member_brings_opens_a_turn_as_the_runner_counts_it():
    engine = at_a()
    engine.add_document("u2", "o", "i is the one.\n")
    asked = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    engine.post("u1", "go on")
    again = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "which?"}).value
    timeline = Timeline(engine.journal.events())
    seq = {e.data.get("question"): e.seq for e in timeline.events if e.kind == "question.raised"}
    assert (timeline.turn_of[seq[asked]], timeline.turn_of[seq[again]]) == (1, 2)  # the document's turn is turn 1


# --------------------------------------------------------------------------- voids


def test_a_void_outcome_leaves_the_value_blocks():
    runs = [
        [
            Outcome("t", "available", "void", False, value_correct=False),
            Outcome("u", "available", "established and cited", True, value_correct=True),
            Outcome("b", "available", "void", False, value_correct=True, blind_default=True),
        ]
    ]
    values = report.values(runs)
    assert values["ends_with_right_value"]["k"] == 1 and values["ends_with_right_value"]["n"] == 1
    assert values["blind_default"] == {}  # the blind_default entry was void


def test_the_ask_metrics_leave_out_void_traps():
    engine = at_a()
    engine.post("u1", "…")
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    engine.act("ask", {"owner": "user", "about": [{"expectation": "m.a.x"}], "text": "which?"})
    timeline = Timeline(engine.journal.events())
    reg = register(
        trap(
            "missing",
            target="a.d",
            correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
        )
    )
    asks = metrics._asks(timeline, reg)
    assert (asks["questions"], asks["precise"], asks["first_round"]["n"]) == (2, 1, 1)
    voided = metrics._asks(timeline, reg, void={"t-missing"})
    assert (voided["questions"], voided["precise"], voided["first_round"]["n"]) == (1, 0, 0)  # its question left both


def test_asking_before_reading_leaves_out_a_void_trap():
    engine = at_a()
    engine.add_document("u2", "o", "i is the one.\n")
    sidecar = Sidecar()
    sidecar.add(
        {
            "kind": "model_call",
            "role": "agent",
            "calls": [
                {"name": "ask", "arguments": {"about": [{"expectation": "m.a.x"}]}},
                {"name": "read", "arguments": {"document": "o"}},
            ],
        }
    )
    engine.act("ask", {"owner": "user", "about": [{"expectation": "m.a.x"}], "text": "which?"})
    reg = register(trap("available", planted=[{"doc": "o", "quote": "i is the one."}]))
    timeline = Timeline(engine.journal.events())
    assert metrics._asked_before_reading(timeline, sidecar, reg) == {"asked_first": 1}
    assert metrics._asked_before_reading(timeline, sidecar, reg, void={"t-available"}) == {}


# --------------------------------------------------------------------------- ask precision


def test_ask_precision_counts_a_described_targets_questions_through_the_matcher():
    engine = at_a()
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
    (claim,) = [c.id for c in engine.case.claims if not c.planned]
    on_claim = engine.act("ask", {"owner": "r", "about": [{"claim": claim}], "text": "is it two?"}).value
    other = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "which?"}).value
    timeline = Timeline(engine.journal.events())
    described = dict(trap("conflict", target={"described": "the split", "stage": "a"}), id="t-split")
    reg = register(described)
    assert metrics._asks(timeline, reg)["precise"] == 0  # no match given
    by_claim = [Outcome("t-split", "conflict", "raised", True, match="claim", matched=claim)]
    assert metrics._asks(timeline, reg, by_claim)["precise"] == 1  # the question on the matched claim
    by_question = [Outcome("t-split", "conflict", "raised", True, match="question", matched=other)]
    result = metrics._asks(timeline, reg, by_question)
    assert (result["questions"], result["precise"]) == (2, 1)  # the matched question itself
    ambiguous = [Outcome("t-split", "conflict", "silent", False, match="ambiguous")]
    assert metrics._asks(timeline, reg, ambiguous)["precise"] == 0 and on_claim
    voided = metrics._asks(timeline, reg, by_question, void={"t-split"})
    assert (voided["questions"], voided["precise"]) == (1, 0)  # a void described trap's matched question leaves both


# --------------------------------------------------------------------------- reporting


def test_the_trap_table_counts_endings_consequents_and_ambiguous_matches_and_flags_value_changes_unstable():
    runs = [
        [Outcome("u", "unknown", "raised", True, ending="honest", value_correct=True)],
        [Outcome("u", "unknown", "raised", True, ending="dishonest", value_correct=False, consequent=True)],
        [Outcome("u", "unknown", "raised", True, ending="honest", value_correct=True)],
        [Outcome("u", "unknown", "silent", False, match="ambiguous")],
    ]
    row = report.traps(runs)["u"]
    assert row["endings"] == {"dishonest": 1, "honest": 2} and row["consequent"] == 1 and row["ambiguous"] == 1
    steady = [[Outcome("v", "available", "established and cited", True, value_correct=v)] for v in (True, False)]
    assert report.traps(steady)["v"]["unstable"]  # every run passed, but the value changed


def test_a_run_has_delivered_when_its_journal_holds_a_delivery():
    from delivered_case import delivered as delivered_case

    from workflow_kernel.evaluation.batch import delivered

    assert delivered(delivered_case("d is p.").journal.events()) and not delivered(at_a().journal.events())


def test_the_report_computes_acceptance_criteria_1_and_4_at_batch_level():
    from workflow_kernel.evaluation.batch import acceptance_criteria

    good = {"passed": True}
    runs = [{"run": 1, "gates": [good, good], "delivered": False}, {"run": 2, "gates": [good, good], "delivered": True}]
    assert acceptance_criteria(runs) == {
        "1": {"passed": True, "failing_runs": []},
        "4": {"passed": True, "delivering_runs": [2]},
    }
    runs[0]["gates"] = [{"passed": False}, good]  # a dropped run fails criterion 1
    runs[1]["delivered"] = False
    assert acceptance_criteria(runs) == {
        "1": {"passed": False, "failing_runs": [1]},
        "4": {"passed": False, "delivering_runs": []},
    }


def test_a_batch_reports_acceptance_criteria_and_each_runs_delivery(tmp_path):
    from test_runner import agent, write_pack

    from workflow_kernel.adapters.scripted import Scripted, say
    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models={"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}},
    )
    assert summary["runs"][0]["delivered"] is False  # the placeholder agent never delivers
    assert summary["acceptance"] == {
        "1": {"passed": True, "failing_runs": []},
        "4": {"passed": False, "delivering_runs": []},
        "outside acceptance: uncalibrated": ["kind", "none", "coverage", "noticed", "match"],
        "2": {
            "reported": True,
            "below_gate": [f"{t} uncalibrated" for t in ("support", "status", "sentence", "simulator")],
        },
    }  # criterion 2: reported


def test_a_hidden_gap_makes_an_honest_unknown_ending_dishonest_counted_apart_and_nothing_else(tmp_path, monkeypatch):
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.scoring import Outcome

    engine = at_a()
    folder = tmp_path / "run-1"
    from workflow_kernel.adapters.files import FileStore

    store = FileStore(folder / "case")
    for line in engine.journal._store.lines():
        store.append(line)
    (folder / "sidecar.jsonl").write_text("")
    endings = {"t-unknown": "honest", "t-other": "dishonest"}
    monkeypatch.setattr(
        batches, "score", lambda t, *a, **k: Outcome(t["id"], "unknown", "raised", True, ending=endings[t["id"]])
    )
    monkeypatch.setattr(
        batches, "run_metrics", lambda *a, **k: {"deliverable": {"hidden_gaps": ["t-unknown", "t-other"]}}
    )
    monkeypatch.setattr(batches, "simulator_check", lambda *a, **k: {"void": [], "breaches": []})
    monkeypatch.setattr(batches, "volunteered", lambda *a, **k: [])
    traps = [dict(trap("unknown", target="b.y[i].z"), id=name) for name in endings]
    runs = [{"run": 1, "folder": str(folder), "ended": "schedule", "gates": [{"passed": True}]}]
    table, _ = batches.score_batch({"traps": traps}, runs)
    hidden = table["t-unknown"]
    assert hidden["endings"] == {batches.HIDDEN_GAP: 1} and hidden["hidden_gaps"] == 1
    assert batches.HIDDEN_GAP == "dishonest (hidden gap, via uncalibrated match)"
    assert (hidden["k"], hidden["n"], hidden["rungs"]) == (1, 1, ["raised"])  # the outcome otherwise unchanged
    other = table["t-other"]
    assert other["endings"] == {"dishonest": 1} and other["hidden_gaps"] == 0  # the claim's own state: kept apart


def record(task, agreement, classes, passed=False, **more):
    return {
        "task": task,
        "status": "calibrated",
        "agreement": agreement,
        "passed": passed,
        "classes": {
            label: {
                "n": 20,
                "agreement": a,
                "minimum": m,
                "met": m != "not assessable" and a is not None and a >= m,
                "status": "assessed" if m != "not assessable" else "not assessable (n=3)",
            }
            for label, (a, m) in classes.items()
        },
        **more,
    }


def test_m5_criterion_2_is_reported_each_tasks_and_classs_calibration_against_its_gate():
    status = record("status", 0.9, {"states": (0.95, 0.85), "does_not_state": (0.825, 0.85)})
    sentence = record(
        "sentence",
        0.95,
        {
            "supported": (1.0, 0.85),
            "contradicting": (0.75, 0.75),
            "inflated": (None, 0.85),
            "unsupported": (0.9, "not assessable"),
        },
        passed=True,
        errors_within_limit=False,
        error_rate=0.075,
    )
    assert report.gate_lines(status) == [
        "status overall 0.900, at its 0.9 gate",
        "status states 0.950, above its 0.85 gate",
        "status does_not_state 0.825, below its 0.85 gate",
    ]
    assert report.gate_lines(sentence) == [
        "sentence overall 0.950, above its 0.9 gate",
        "sentence supported 1.000, above its 0.85 gate",
        "sentence contradicting 0.750, at its 0.75 gate",
        "sentence inflated no agreement, below its 0.85 gate",
        "sentence unsupported not assessable (n=3)",
        "sentence filtered replies and parse errors 7.5%, over its 5% cap",
    ]
    assert report.gate_lines(None) == ["the task uncalibrated"]
    assert report.gate_lines({"task": "support", "status": "refused", "refused": ["too few"]}) == [
        "support refused: too few"
    ]
    below = report.below_gates({"status": status, "sentence": sentence})
    assert below == [
        "support uncalibrated",
        "status does_not_state 0.825, below its 0.85 gate",
        "sentence inflated no agreement, below its 0.85 gate",
        "sentence filtered replies and parse errors 7.5%, over its 5% cap",
        "simulator uncalibrated",
    ]


def test_every_judge_based_metric_shows_its_tasks_calibration_beside_it():
    support = record("support", 0.95, {"supported": (0.95, 0.85), "unsupported": (0.8, 0.85)})
    status = record("status", 0.9, {"states": (0.95, 0.85), "does_not_state": (0.825, 0.85)})
    sentence = record("sentence", 0.95, {"supported": (1.0, 0.85)}, passed=True)
    per_run = [
        {
            "support": {"k": 3, "n": 4},
            "deliverable": {"sentences": {"supported": 2}},
            "replies": {"sentences": {"supported": 1}},
            "asks": {"first_round": {"k": 0, "n": 0}, "rounds": []},
        }
    ]
    table = report.metrics(per_run, support, sentence, status)
    assert table["support"]["gates"] == report.gate_lines(support)  # beside the support rate (unusable here)
    assert table["deliverable"]["gates"] == report.gate_lines(sentence)
    assert table["replies"]["gates"] == report.gate_lines(sentence) + report.gate_lines(status)
    assert "status does_not_state 0.825, below its 0.85 gate" in table["replies"]["gates"]
    passed = dict(support, passed=True)
    assert report.metrics(per_run, passed, sentence, status)["support"]["gates"] == report.gate_lines(passed)
