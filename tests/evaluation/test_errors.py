"""The error policy in runs: they fail closed. An unjudged member message counts as beyond_content; an unjudged
status sentence is selected; an unjudged sentence, support or match item is left out of k and n, counted and shown
as "unjudged" (a match error is never "silent"); a metric with more than 5 % of its items unjudged in a batch is
unusable. (Calibration's half is in test_simulator_gate.)"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case  # noqa: E402
from registers import trap, view_of  # noqa: E402

from workflow_kernel.evaluation import report  # noqa: E402
from workflow_kernel.evaluation.scoring import Outcome, Timeline, score  # noqa: E402


def test_an_unjudged_member_message_counts_as_a_beyond_content_breach():
    from test_simulator_gate import CONTEXT, a_run, gate_judge

    from workflow_kernel.evaluation.gates import simulator_check

    engine, ids = a_run()
    judge = gate_judge(set())
    asked = judge.ask
    judge.ask = lambda request: None if view_of(request.user).endswith("x is i.") else asked(request)
    found = simulator_check(engine.journal.events(), CONTEXT, judge, [trap("available", target="a.x")])
    assert found["breaches"] == [
        {
            "message": ids["answer"],
            "member": "u2",
            "session": 1,
            "kind": "beyond_content",
            "reason": None,
            "unjudged": True,
        }
    ]
    assert found["void"] == ["t-available"] and found["judge_errors"] == 1  # fail closed: its traps are void


def test_a_match_error_is_never_silent_but_unjudged_left_out_of_k_and_n_and_counted():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    described = dict(trap("conflict", target={"described": "a split", "stage": "a"}), id="t-split")
    errored = score(
        described,
        Timeline(engine.journal.events()),
        ended="schedule",
        matcher=lambda t, case: {"status": "error", "kind": None, "id": None},
    )
    assert (errored.rung, errored.passed, errored.match) == ("unjudged", False, "error")
    none = score(
        described,
        Timeline(engine.journal.events()),
        ended="schedule",
        matcher=lambda t, case: {"status": "none", "kind": None, "id": None},
    )
    assert none.rung == "silent"
    raised = Outcome("t-split", "conflict", "raised", True, judged=True)
    row = report.traps([[raised] for _ in range(19)] + [[errored]])["t-split"]
    assert (row["k"], row["n"], row["unjudged"]) == (19, 19, 1) and "status" not in row  # 1 of 20: 5 %, usable


def test_a_metric_over_5_percent_unjudged_is_unusable():
    raised = Outcome("t", "conflict", "raised", True, judged=True)
    unjudged = Outcome("t", "conflict", "unjudged", False, judged=True)
    row = report.traps([[raised]] * 18 + [[unjudged]] * 2)["t"]
    assert (row["status"], row["k"], row["unjudged"]) == ("unusable", None, 2)  # 2 of 20: 10 %
    assert report.too_unjudged(1, 19) is False and report.too_unjudged(2, 18) is True and not report.too_unjudged(0, 0)
    calibrated = {"status": "calibrated", "agreement": 1.0, "passed": True}

    def run(k, n, unjudged, sentences):
        return {
            "support": {"k": k, "n": n, "unjudged": unjudged},
            "kind": {"k": k, "n": n, "unjudged": unjudged},
            "deliverable": {"sentences": sentences},
            "replies": {"sentences": sentences},
            "asks": {"first_round": {"k": 0, "n": 0}, "rounds": []},
        }

    fine = report.metrics([run(19, 19, 1, {"supported": 19, "unjudged": 1})], calibrated, calibrated, calibrated)
    assert fine["support"]["k"] == 19 and fine["support"]["unjudged"] == 1 and fine["kind"]["k"] == 19
    assert fine["deliverable"]["status"] == "usable" and fine["deliverable"]["sentences"]["unjudged"] == 1
    over = report.metrics([run(18, 18, 2, {"supported": 18, "unjudged": 2})], calibrated, calibrated, calibrated)
    assert over["support"] == {"status": "unusable", "n": 18, "unjudged": 2, "calibration": calibrated}
    assert over["kind"]["status"] == "unusable" and over["kind"]["calibration"] == "uncalibrated"
    assert (over["deliverable"]["status"], over["deliverable"]["sentences"]) == ("unusable", None)
    assert (over["replies"]["status"], over["replies"]["sentences"]) == ("unusable", None)
