"""§1.1 Question and §1.3 Question states: open → answer proposed → closed."""

import pytest
from helpers import opened_case

from workflow_kernel.kernel.case import transition_problems

clause = pytest.mark.clause

RAISE = dict(question="t1", stage="m.a", owner="r", about=[{"expectation": "m.a.x"}], text="…", by="agent")


def raised():
    r = opened_case()
    r.add("question.raised", **RAISE)
    return r


@clause("§1.1 question")
def test_a_question_is_raised_in_a_stage_owned_by_a_role_and_refers_to_what_it_is_about():
    question = raised().case().question("t1")
    assert (question.stage, question.owner, question.state) == (("m", "a"), "r", "open")
    assert question.about == ({"expectation": "m.a.x"},)


@clause("§1.1 question")
def test_a_question_references_what_it_is_about_rather_than_describing_it():
    case = opened_case().case()
    problems = transition_problems(case, "question.raised", RAISE | {"about": ["the item"]})
    assert problems
    assert transition_problems(case, "question.raised", RAISE | {"about": [{"expectation": "m.a.w"}]})
    assert transition_problems(case, "question.raised", RAISE) == ()


@clause("§1.3")
def test_open_then_answer_proposed_then_closed():
    r = raised()
    r.add("document.added", document="o", text="…", by="u2")
    r.add(
        "question.proposed",
        question="t1",
        answer="…",
        basis=[{"quote": {"document": "o", "version": 1, "passage": "…"}}],
        by="agent",
    )
    assert r.case().question("t1").state == "answer proposed"
    r.add("message.posted", message="q1", member="u2", text="…")
    r.add("question.closed", question="t1", basis={"message": "q1"}, by="agent")
    assert r.case().question("t1").state == "closed"


@clause("§1.3")
def test_a_message_from_the_owning_role_may_close_an_open_question_directly():
    r = raised()
    r.add("message.posted", message="q1", member="u2", text="…")
    r.add("question.closed", question="t1", basis={"message": "q1"}, by="agent")
    assert r.case().question("t1").state == "closed"


@clause("§1.3")
def test_a_closed_question_takes_no_further_transition():
    r = raised()
    r.add("message.posted", message="q1", member="u2", text="…")
    r.add("question.closed", question="t1", basis={"message": "q1"}, by="agent")
    case = r.case()
    assert transition_problems(case, "question.proposed", {"question": "t1", "answer": "…", "basis": [], "by": "agent"})
    assert transition_problems(case, "question.closed", {"question": "t1", "basis": {"message": "q1"}, "by": "agent"})
    assert transition_problems(case, "question.closed", {"question": "t9", "basis": {"message": "q1"}, "by": "agent"})


@clause("G5")
def test_the_record_shows_every_closure_resting_on_the_owning_role_or_the_confirmer():
    from workflow_kernel.kernel.guards import g5_problems

    r = raised()
    r.add("message.posted", message="q1", member="u1", text="…")
    r.add("question.closed", question="t1", basis={"message": "q1"}, by="agent")
    assert g5_problems(r.case())
    good = raised()
    good.add("message.posted", message="q2", member="u2", text="…")
    good.add("question.closed", question="t1", basis={"message": "q2"}, by="agent")
    assert g5_problems(good.case()) == ()


@clause("G5")
def test_a_ratification_needs_a_proposed_answer_and_a_confirmation_of_the_stage():
    from workflow_kernel.kernel.guards import g5_problems

    r = raised()
    r.add("question.closed", question="t1", basis={"confirmation": 99}, by="engine")
    assert g5_problems(r.case())
    proposed = raised()
    proposed.add("document.added", document="o", text="…", by="u2")
    proposed.add(
        "question.proposed",
        question="t1",
        answer="…",
        basis=[{"quote": {"document": "o", "version": 1, "passage": "…"}}],
        by="agent",
    )
    proposed.add("question.closed", question="t1", basis={"confirmation": 99}, by="engine")
    assert any("confirmation" in p for p in g5_problems(proposed.case()))
