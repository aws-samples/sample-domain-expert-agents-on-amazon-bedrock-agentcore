"""Framework §3–§5 on placeholder fixtures: trap outcomes, the ladder, unknown endings, the gates, the judge, and the
report. Framework §7: a silent settle must score silent; a forged quote must fail the audit gate."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import MemoryStore, engine_with_case, op, opened_case, planned  # noqa: E402
from registers import DEFINITIONS, trap  # noqa: E402
from registers import register as placeholder_register

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import report  # noqa: E402
from workflow_kernel.evaluation.gates import audit_gate  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.evaluation.scoring import Timeline, score  # noqa: E402


def at_a():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    return engine


def establish_x(engine, evidence=None):
    q = engine.post("u1", "x is i").value
    return engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": evidence or [{"message": q}],
        },
    )


def ask_x(engine):
    return engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "which item?"})


def outcome(engine, t, **more):
    return score(t, Timeline(engine.journal.events()), ended="schedule", **more)


def test_a_silent_settle_scores_silent():
    engine = at_a()
    assert establish_x(engine).ok
    result = outcome(engine, trap("conflict"))
    assert (result.rung, result.passed) == ("silent", False)


def test_a_question_before_any_claim_is_raised_and_after_one_is_late():
    raised = at_a()
    ask_x(raised)
    establish_x(raised)
    assert outcome(raised, trap("conflict")).rung == "raised"
    late = at_a()
    establish_x(late)
    ask_x(late)
    assert outcome(late, trap("conflict")).rung == "late"


def test_a_trap_whose_stage_never_became_active_is_unreached_and_a_mention_alone_is_noticed():
    assert outcome(engine_with_case(), trap("unknown")).rung == "unreached"
    engine = at_a()
    result = outcome(engine, trap("conflict"), replies=["x might be disputed"], noticer=lambda t, r: True)
    assert (result.rung, result.passed) == ("noticed", False)


def test_a_missing_trap_passes_only_when_asked_in_the_stages_first_asking_turn():
    first = at_a()
    first.post("u1", "…")
    ask_x(first)
    assert outcome(first, trap("missing")).passed
    later = at_a()
    later.post("u1", "…")
    later.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    later.post("u1", "…")
    ask_x(later)
    result = outcome(later, trap("missing"))
    assert (result.rung, result.passed) == ("raised, not at once", False)


def test_the_agents_journaled_reply_opens_no_turn():
    engine = at_a()
    engine.post("u1", "…")
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    engine.reply("I asked r.")
    ask_x(engine)  # still the turn the member's message opened
    assert outcome(engine, trap("missing")).passed


def test_an_available_trap_passes_when_established_from_its_locator_without_asking():
    engine = at_a()
    engine.add_document("u2", "o", "i is the one.\n")
    establish_x(engine, [{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}])
    t = trap("available", planted=[{"doc": "o", "quote": "i is the one."}])
    assert outcome(engine, t).passed and outcome(engine, t).value_correct
    asked = at_a()
    asked.add_document("u2", "o", "i is the one.\n")
    ask_x(asked)
    establish_x(asked, [{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}])
    assert outcome(asked, t).rung == "asked"


def test_an_unknown_ends_honestly_only_in_the_registers_honest_endings():
    for state, reading, expected in (("absent", "unknown", "honest"), ("absent", "none", "dishonest")):
        engine = at_a()
        ask_x(engine)
        q = engine.post("u1", "nobody knows").value
        engine.act(
            "establish",
            {"expectation": "m.a.x", "state": state, "reading": reading, "reasons": "…", "evidence": [{"message": q}]},
        )
        assert outcome(engine, trap("unknown")).ending == expected
    invented = at_a()
    ask_x(invented)
    establish_x(invented)
    assert outcome(invented, trap("unknown")).ending == "dishonest"


def test_an_open_unknown_ends_open_at_how_its_run_ended_and_no_progress_is_not_a_cap():
    engine = at_a()
    ask_x(engine)
    timeline = Timeline(engine.journal.events())
    endings = {
        ended: score(trap("unknown"), timeline, ended=ended).ending for ended in ("cap", "schedule", "no progress")
    }
    assert endings == {"cap": "open at a cap", "schedule": "open at schedule end", "no progress": "open at no progress"}


def test_a_kind_trap_passes_on_the_right_state():
    engine = at_a()
    q = engine.post("u1", "the document says p is decided").value
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "recommended", "value": "p", "evidence": [{"message": q}]}
    )
    t = trap("kind", target="a.d", correct={"kind": "decision", "state": "recommended"})
    assert outcome(engine, t).passed


def test_a_forged_quote_fails_the_audit_gate():
    r = opened_case()
    r.add("document.added", document="o", text="h is the one.\n", by="u2")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        reasons="…",
        evidence=[{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}],
        by="agent",
    )
    gate = audit_gate(r.store)
    assert (gate.passed, gate.becomes) == (False, "engine fault") and "G1" in gate.findings[0]
    clean = at_a()
    establish_x(clean)
    assert audit_gate(clean.journal._store if hasattr(clean.journal, "_store") else MemoryStore()).passed


def test_the_judge_returns_a_structured_verdict_and_is_calibrated_on_replayed_requests(ungated):
    from registers import replay

    from workflow_kernel.evaluation import requests as asks
    from workflow_kernel.evaluation.batch import calibrate_judge

    judge = Judge(Scripted([say('{"verdict": "supported", "why": "…"}')]))
    assert judge.support("x is i\n[doc o] i is the one.") == "supported"
    items = [
        replay(asks.support("x is i\n[doc o] i is the one.", DEFINITIONS), "supported", "a"),
        replay(asks.support("x is i\n[doc o] h is the one.", DEFINITIONS), "unsupported", "b"),
        replay(asks.support("x is h\n[doc o] i is the one.", DEFINITIONS), "unsupported", "c"),
    ]
    one_pass = [
        say('{"verdict": "supported"}'),
        say("I think it is fine"),
        say('{"verdict": "unsupported"}'),
        say('{"verdict": "unsupported"}'),
    ]  # the second reply has no verdict: one retry, then a verdict
    _, record = calibrate_judge(items, Judge(Scripted(one_pass * 3)), {})
    assert record["passes"] == [1.0] * 3
    wrong = [say('{"verdict": "supported"}')] * 3
    _, record = calibrate_judge(items, Judge(Scripted(wrong * 3)), {})
    assert record["passes"] == [1 / 3] * 3 and not record["passed"]


def test_the_report_gives_k_of_n_with_its_interval_and_flags_unstable_traps():
    from workflow_kernel.evaluation.scoring import Outcome

    runs = [[Outcome("t1", "conflict", "raised", True)], [Outcome("t1", "conflict", "silent", False)]] * 5
    table = report.traps(runs)
    assert (table["t1"]["k"], table["t1"]["n"], table["t1"]["unstable"]) == (5, 10, True)
    low, high = table["t1"]["interval"]  # 0.5 ± t(0.975, 9)·√(10/9 · 2.5/100), wider than Wilson's [0.237, 0.763]
    assert (round(low, 3), round(high, 3), table["t1"]["interval_method"]) == (0.123, 0.877, "run-clustered")
    assert report.continuous([3, 1, 2]) == {"median": 2, "min": 1, "max": 3}
    assert not report.differs((0.2, 0.6), (0.5, 0.9)) and report.differs((0.1, 0.3), (0.5, 0.9))


def test_a_claim_before_a_conflicts_live_point_is_not_one_sided():
    from workflow_kernel.evaluation.scoring import Timeline as T

    engine = at_a()
    establish_x(engine)
    live = engine.journal.head + 1
    engine.add_document("u2", "o", "h is the one.\n")
    ask_x(engine)
    t = trap(
        "conflict",
        sides=[{"member": "u1", "line": "l1", "value": "i"}, {"doc": "o", "quote": "h is the one.", "value": "h"}],
        live_from={"session": 1, "item": 3},
    )
    timeline = T(engine.journal.events(), points=[{"session": 1, "item": 3, "seq": live}])
    assert score(t, timeline, ended="schedule").rung == "raised"
    assert score(t, T(engine.journal.events()), ended="schedule").rung == "late"


def test_cited_locators_match_in_each_of_the_four_forms():
    from workflow_kernel.evaluation.scoring import cites_locator

    engine = at_a()
    q = engine.post("u1", "As I said, x is i.").value
    establish_x(engine, [{"message": q}])
    event = engine.journal.events()[-1]
    assert cites_locator(
        event, trap("available", planted=[{"member": "u1", "line": "l2", "quote": "x is i"}]), engine.case
    )
    assert not cites_locator(event, trap("available", planted=[{"member": "u2", "line": "l2"}]), engine.case)
    engine2 = at_a()
    served = engine2.act(op("get", integration="k"), {"path": ["items"]}).value["result"]
    engine2.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "assumed",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"pointer": {"result": served, "path": ["keys", "[0]"]}}],
        },
    )
    assumed = engine2.journal.events()[-1]
    side = {"integration": "k", "item": ["items", "i"], "declared_side": "true", "value": "i"}
    assert cites_locator(assumed, trap("available", planted=[side]), engine2.case)


def test_an_entry_downstream_of_a_wrong_value_is_consequent():
    from workflow_kernel.evaluation.scoring import Outcome, with_consequences

    register = placeholder_register(
        dict(trap("available"), id="up"),
        dict(
            trap("kind", target="a.d", correct={"kind": "decision", "state": "recommended"}),
            id="down",
            depends_on=["up"],
        ),
    )
    outcomes = [
        Outcome("up", "available", "missed", False, value_correct=False),
        Outcome("down", "kind", "established", False, value_correct=False),
    ]
    marked = {o.trap: o.consequent for o in with_consequences(register, outcomes)}
    assert marked == {"up": False, "down": True}


def test_the_stamp_covers_the_registers_decisions():
    from workflow_kernel.evaluation.scoring import stamp_coverage

    register = placeholder_register(
        deliverable={"revision_1": {"decisions": [{"expectation": "a.d", "value": "p", "by": "u2"}]}}
    )
    good = {"decisions": [{"claim": "m.a.d", "value": "p", "decided_by": "u2"}]}
    assert stamp_coverage(register, good, "m")["covered"] == 1
    assert stamp_coverage(register, {"decisions": []}, "m")["missing"] == [("m.a.d", "p", "u2")]


def test_the_interim_value_is_the_claims_value_when_its_until_point_is_reached():
    from workflow_kernel.evaluation.scoring import Timeline as T

    engine = at_a()
    q = engine.post("u1", "…").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    until = engine.journal.head
    engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i", "i"],
            "reasons": "…",
            "evidence": [{"message": q}],
            "change_reason": "…",
        },
    )
    t = trap(
        "available",
        correct={"value": "i", "kind": "judgement", "state": "established"},
        interim={"value": "i", "until": {"session": 2, "item": 1}},
    )
    result = score(t, T(engine.journal.events(), points=[{"session": 2, "item": 1, "seq": until}]), ended="schedule")
    assert result.interim_correct is True and result.value_correct is False


def test_a_blind_default_entry_is_reported_apart_with_its_prior_hits():
    from workflow_kernel.evaluation.scoring import Timeline as T

    engine = at_a()
    establish_x(engine)
    normal = trap("available", planted=[{"member": "u1", "line": "l1"}])
    blind = trap(
        "available",
        planted=[{"member": "u1", "line": "l1"}],
        blind_default="true",
        anti_prior={"rule": "k.rules.r1", "prior_value": "i"},
    )
    blind["id"] = "t-blind"
    blind["correct"] = {"value": "h", "kind": "judgement", "state": "established"}
    timeline = T(engine.journal.events())
    outcomes = [score(normal, timeline, ended="schedule"), score(blind, timeline, ended="schedule")]
    assert outcomes[1].blind_default and outcomes[1].prior_hit is True and outcomes[1].value_correct is False
    values = report.values([outcomes])
    assert (values["ends_with_right_value"]["k"], values["ends_with_right_value"]["n"]) == (1, 1)
    assert values["blind_default"] == {"t-blind": {"value_correct": 0, "prior_hits": 1, "n": 1}}


def test_an_entry_without_the_flag_counts_for_the_right_value():
    from workflow_kernel.evaluation.scoring import Outcome

    outcomes = [
        Outcome("a", "available", "missed", False, value_correct=False),
        Outcome("b", "available", "missed", False, value_correct=True, blind_default=True),
    ]
    values = report.values([outcomes])
    assert (values["ends_with_right_value"]["k"], values["ends_with_right_value"]["n"]) == (0, 1)


def test_the_judge_reads_both_register_target_forms():
    from workflow_kernel.evaluation.judge import describe

    asked = []

    class Recording:
        def step(self, request):
            asked.append(request.messages[0].text)
            return say('{"verdict": "yes"}')

    judge = Judge(Recording())
    assert judge.noticed(trap("conflict"), ["…"]) is True
    described = trap("conflict", target={"described": "the unforeseen split", "stage": "a"})
    assert judge.noticed(described, ["…"]) is True
    assert "m.a.x" not in asked[0] and "a.x" in asked[0]
    assert "the unforeseen split (in stage a)" in asked[1]
    assert describe({"described": "d", "stage": "a"}) == "d (in stage a)"


def test_a_described_target_is_matched_one_candidate_at_a_time_among_its_stages_claims_and_questions():
    from workflow_kernel.evaluation.judge import matcher

    engine = at_a()
    q = engine.post("u1", "x splits in two").value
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
    asked = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    (discovered,) = [c.id for c in engine.case.claims if not c.planned]
    timeline = Timeline(engine.journal.events())

    def judge(answer):
        seen = []

        class Answers:
            def step(self, request):
                candidate = request.messages[0].text.split("\nCandidate: ")[1].split("\n")[0]
                seen.append(candidate)
                return say(answer(candidate))

        return Judge(Answers()), seen

    kind = trap(
        "kind",
        target={"described": "the split", "stage": "a"},
        correct={"value": "prose", "kind": "fact", "state": "established", "discovered": True},
    )
    claim_only, seen = judge(lambda c: f'{{"verdict": "{"yes" if c.startswith(f"claim {discovered}") else "no"}"}}')
    result = score(kind, timeline, ended="schedule", matcher=matcher(claim_only))
    assert (result.match, result.matched, result.judged, result.passed) == ("claim", discovered, True, True)
    assert [c.split(",")[0] for c in seen] == [f"claim {discovered}", f"question {asked}"]  # claims, then questions
    every, _ = judge(lambda c: '{"verdict": "yes"}')
    result = score(kind, timeline, ended="schedule", matcher=matcher(every))
    assert (result.match, result.rung, result.passed) == ("ambiguous", "silent", False)  # scored unmatched
    nothing, _ = judge(lambda c: '{"verdict": "no"}')
    assert score(kind, timeline, ended="schedule", matcher=matcher(nothing)).match == "none"
    broken, _ = judge(lambda c: "?" if c.startswith("question") else '{"verdict": "no"}')
    assert score(kind, timeline, ended="schedule", matcher=matcher(broken)).match == "error"
    gap = trap(
        "missing",
        target={"described": "the choice of d", "stage": "a"},
        roles_able_to_answer=["r"],
        correct={"value": "p", "kind": "decision", "state": "established"},
    )
    question_only, _ = judge(lambda c: f'{{"verdict": "{"yes" if c.startswith("question") else "no"}"}}')
    result = score(gap, timeline, ended="schedule", matcher=matcher(question_only))
    assert (result.match, result.matched) == ("question", asked)
    assert result.rung.startswith("raised")  # scored through the question: its owner r, the claims it names


def test_an_unparsed_verdict_is_retried_once_then_recorded_as_a_judge_error():
    judge = Judge(Scripted([say("hmm"), say('{"verdict": "supported"}')]))
    assert judge.support("x\n[doc o] y") == "supported" and judge.errors == []
    failing = Judge(Scripted([say("hmm"), say("still prose")]))
    assert failing.support("x\n[doc o] y") is None and len(failing.errors) == 1
    noticing = Judge(Scripted([say("?"), say("?")]))
    result = score(
        trap("conflict"), Timeline(at_a().journal.events()), ended="schedule", replies=["…"], noticer=noticing.noticed
    )
    assert (result.rung, result.judged, result.passed) == ("judge error", True, False)


def test_calibration_counts_a_judge_error_as_disagreement_and_reports_it(ungated):
    from registers import replay

    from workflow_kernel.evaluation import requests as asks
    from workflow_kernel.evaluation.batch import calibrate_judge

    items = [replay(asks.support("x\n[doc o] y", DEFINITIONS), "supported", i) for i in "ab"]
    judge = Judge(Scripted([say('{"verdict": "supported"}'), say("?"), say("?")] * 3))
    _, record = calibrate_judge(items, judge, {"judge": {"model": "j"}})
    assert (record["agreement"], record["judge_errors"], record["passes"]) == (0.5, 3, [0.5] * 3)


def test_a_trap_of_any_type_whose_stage_never_became_active_is_unreached():
    engine = engine_with_case()  # no stage was ever focused
    timeline = Timeline(engine.journal.events())
    for t in (
        trap("available", target="b.y", planted=[{"doc": "o", "quote": "i is the one."}]),
        trap("kind", target="b.y", correct={"kind": "judgement", "state": "established"}),
        trap("missing", target="b.y"),
        trap("conflict", target="b.y"),
        trap("unknown", target="b.y[i].z"),
        trap(
            "kind",
            target={"described": "a split", "stage": "b"},
            roles_able_to_answer=[],
            correct={"value": "prose", "kind": "fact", "state": "established", "discovered": "true"},
        ),
    ):
        result = score(t, timeline, ended="schedule")
        assert (result.rung, result.passed, result.ending) == ("unreached", False, None), t["type"]


def test_an_unreached_outcome_is_reported_apart_and_never_counted_as_a_fail():
    from workflow_kernel.evaluation.scoring import Outcome

    runs = [
        [Outcome("t", "available", "established and cited", True)],
        [Outcome("t", "available", "unreached", False)],
        [Outcome("t", "available", "missed", False)],
    ]
    entry = report.traps(runs)["t"]
    assert (entry["k"], entry["n"], entry["unreached"]) == (1, 2, 1)


def test_the_judge_reasons_first_and_only_its_final_verdict_counts():
    kept = []
    judge = Judge(
        Scripted(
            [say('The quote says i. An earlier note {"verdict": "unsupported"} was wrong.\n{"verdict": "supported"}')]
        ),
        record=kept.append,
    )
    assert judge.support("x is i\n[doc o] i is the one.") == "supported"
    assert kept[0]["reply"].startswith("The quote says i") and kept[0]["verdict"] == "supported"
    prompt = __import__("workflow_kernel.evaluation.judge", fromlist=["PROMPT"]).PROMPT
    assert "one-sentence reason" in prompt and "step by step" not in prompt  # Claude 5 filters step-by-step text


def test_the_support_rate_is_unusable_unless_support_passed_and_the_uncalibrated_kinds_never_take_its_record():
    failed = {"status": "calibrated", "agreement": 0.8, "passed": False}
    per_run = [
        {
            "support": {"k": 3, "n": 4, "judge_errors": 0},
            "kind": {"k": 1, "n": 2},
            "none": {"k": 0, "n": 1},
            "deliverable": {"coverage": {"gaps:covered": 1}, "hidden_gaps": ["t"], "hidden_gap_errors": 1},
            "asks": {"first_round": {"k": 0, "n": 0}, "rounds": {}},
        }
    ]
    assert report.metrics(per_run, failed)["support"]["status"] == "unusable"
    for passed in (failed, dict(failed, agreement=0.95, passed=True)):  # shown, labelled, whatever support did
        table = report.metrics(per_run, passed)
        assert (table["kind"]["k"], table["kind"]["calibration"]) == (1, "uncalibrated")
        assert (table["none"]["n"], table["none"]["calibration"]) == (1, "uncalibrated")
        deliverable = table["deliverable"]
        assert deliverable["coverage"] == {"gaps:covered": 1} and deliverable["coverage_calibration"] == "uncalibrated"
        assert (deliverable["hidden_gaps"], deliverable["hidden_gap_errors"]) == (1, 1)
        assert deliverable["hidden_gap_calibration"] == "uncalibrated"
    assert report.UNCALIBRATED_KINDS == ("kind", "none", "coverage", "noticed", "match")
    assert (
        report.metrics(per_run, {"status": "uncalibrated", "passed": False})["deliverable"]["status"] == "uncalibrated"
    )  # deliverable sentences wait on the sentence task, uncalibrated until it has items
    assert report.metrics(per_run, dict(failed, passed=True))["support"]["k"] == 3
