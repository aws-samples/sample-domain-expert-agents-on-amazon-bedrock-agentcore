"""Run-clustered intervals: every pooled rate (the dev-evidence rates and the report's pooled metrics) is reported with the wider
of a run-clustered t interval and Wilson's, and says which; with R = 1 there is no t interval, and the output says so.
Criterion 3's regression test (framework §9) compares those intervals."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from workflow_kernel.evaluation import report  # noqa: E402
from workflow_kernel.evaluation.report import pooled_interval, t975, wilson  # noqa: E402
from workflow_kernel.evaluation.scoring import Outcome  # noqa: E402


def test_the_t_quantile_is_students_at_0_975():
    published = {1: 12.7062, 2: 4.3027, 4: 2.7764, 9: 2.2622, 30: 2.0423, 1000: 1.9623}
    assert {df: round(t975(df), 4) for df in published} == published


def test_a_pooled_rate_takes_the_run_clustered_t_interval_when_it_is_the_wider():
    found = pooled_interval([(0, 10), (5, 10), (1, 10)])
    se = math.sqrt(3 / 2 * ((0 - 2) ** 2 + (5 - 2) ** 2 + (1 - 2) ** 2) / 30**2)  # p = 6/30
    assert found["clustered"] == (0.0, 0.2 + t975(2) * se)  # clipped below at 0
    assert (found["interval"], found["method"], found["runs"]) == (found["clustered"], "run-clustered", 3)
    assert found["wilson"] == wilson(6, 30)


def test_a_pooled_rate_keeps_wilsons_interval_when_it_is_the_wider():
    found = pooled_interval([(2, 10), (2, 10)])  # no spread between the runs: se = 0
    assert found["clustered"] == (0.2, 0.2) and (found["interval"], found["method"]) == (wilson(4, 20), "Wilson")
    high = pooled_interval([(10, 10), (9, 10), (10, 10)])
    assert high["clustered"][1] == 1.0  # clipped above at 1


def test_with_one_run_there_is_no_t_interval_and_the_output_says_so():
    for per_run in ([(2, 10)], [(2, 10), (0, 0)]):  # a run with none of the denominator is no cluster
        found = pooled_interval(per_run)
        assert (found["interval"], found["clustered"], found["runs"]) == (wilson(2, 10), None, 1)
        assert found["method"] == "Wilson only: R = 1, no t interval"
    assert pooled_interval([])["interval"] == wilson(0, 0)


def test_the_reports_pooled_metrics_carry_the_interval_and_its_method():
    runs = [
        [Outcome("t", "available", "established and cited", True, value_correct=True)],
        [Outcome("t", "available", "established and cited", True, value_correct=False)],
    ]
    ends = report.values(runs)["ends_with_right_value"]
    assert (ends["interval"], ends["interval_method"]) == (
        pooled_interval([(1, 1), (0, 1)])["interval"],
        pooled_interval([(1, 1), (0, 1)])["method"],
    )
    row = report.traps(runs)["t"]
    assert (row["interval"], row["interval_method"]) == (wilson(2, 2), "Wilson")  # both passed: no spread
    calibrated = {"status": "calibrated", "agreement": 1.0, "passed": True}
    per_run = [
        {"support": {"k": 0, "n": 4}, "asks": {"first_round": {"k": 1, "n": 1}, "rounds": []}},
        {"support": {"k": 4, "n": 4}, "asks": {"first_round": {"k": 0, "n": 2}, "rounds": []}},
    ]
    table = report.metrics(per_run, calibrated)
    assert (table["support"]["interval"], table["support"]["interval_method"]) == (
        pooled_interval([(0, 4), (4, 4)])["interval"],
        "run-clustered",
    )
    first = table["asks"]["first_round"]
    assert (first["interval"], first["interval_method"]) == (
        pooled_interval([(1, 1), (0, 2)])["interval"],
        pooled_interval([(1, 1), (0, 2)])["method"],
    )


def test_the_dev_evidence_rates_carry_wilson_the_clustered_interval_and_the_reported_one():
    from workflow_kernel.evaluation.rates import RATES, pooled

    def run(k, n):
        return {key: {"k": k, "n": n, "unclassified": 0} for key, *_ in RATES}

    rates = pooled([run(0, 10), run(5, 10), run(1, 10)])
    found = pooled_interval([(0, 10), (5, 10), (1, 10)])
    assert rates["record_shape_refusals"]["wilson95"] == list(wilson(6, 30)) and rates["record_shape_refusals"][
        "clustered95"
    ] == list(found["clustered"])
    assert (rates["record_shape_refusals"]["interval95"], rates["record_shape_refusals"]["interval_method"]) == (
        list(found["interval"]),
        "run-clustered",
    )
    single = pooled([run(1, 10)])
    assert single["truncation"]["clustered95"] is None and single["truncation"]["interval_method"].startswith(
        "Wilson only: R = 1"
    )


def test_a_rate_regresses_only_when_worse_with_intervals_apart():
    from workflow_kernel.evaluation.rates import RATES, pooled, regressions

    def batch(*per_run):
        return pooled([{key: {"k": k, "n": n, "unclassified": 0} for key, *_ in RATES} for k, n in per_run])

    reference = batch((0, 100), (1, 100), (0, 100))
    worse = batch((30, 100), (35, 100), (32, 100))
    assert regressions(worse, reference)["truncation"]["regressed"] is True
    assert regressions(reference, worse)["truncation"]["regressed"] is False  # better is never a regression
    near = batch((1, 100), (2, 100), (0, 100))
    assert regressions(near, reference)["truncation"]["regressed"] is False  # worse, but the intervals overlap
    assert regressions(batch(), reference)["truncation"] == {"regressed": None, "why": "no rate on one side"}
