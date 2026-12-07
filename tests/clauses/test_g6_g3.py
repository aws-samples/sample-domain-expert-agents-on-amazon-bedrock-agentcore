"""G6 A stage is done only when its confirmer has confirmed it, and G3 A decision is established only from its
decider's message (G6 clause 4 rests on it)."""

import pytest
from helpers import opened_case, planned, stage_a_done

from workflow_kernel.kernel import guards, stages

clause = pytest.mark.clause


def worked_a():
    """Stage a fully worked by the agent, not yet confirmed."""
    r = opened_case()
    r.add("message.posted", message="q1", member="u1", text="…")
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        evidence=[{"message": "q1"}],
        by="agent",
    )
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q2"}],
        by="agent",
        decided_by="u2",
    )
    return r


def confirm(r, member="u1"):
    r.add("stage.confirmed", stage="m.a", member=member, claims={"m.a.x": 1, "m.a.d": 1})


@clause("G6")
def test_a_stage_is_done_when_all_five_clauses_hold():
    case = stage_a_done(opened_case()).case()
    assert guards.g6_problems(case, "m", "a") == ()
    assert stages.done(case, "m", "a")


@clause("G6 clause 1")
def test_every_expectation_needs_an_established_assumed_or_absent_claim():
    r = opened_case()
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q2"}],
        by="agent",
        decided_by="u2",
    )
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="recommended",
        value=["i"],
        evidence=[{"message": "q2"}],
        by="agent",
    )
    confirm(r)
    assert any("m.a.x" in p for p in guards.g6_problems(r.case(), "m", "a"))


@clause("G6 clause 2")
def test_no_claim_of_the_stage_is_stale():
    r = opened_case()
    r.add("document.added", document="o", text="i.\n", by="u2")
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        evidence=[{"quote": {"document": "o", "version": 1, "passage": "i."}}],
        by="agent",
    )
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q2"}],
        by="agent",
        decided_by="u2",
    )
    confirm(r)
    assert guards.g6_problems(r.case(), "m", "a") == ()
    r.add("document.added", document="o", text="h.\n", by="u2")
    assert any("stale" in p for p in guards.g6_problems(r.case(), "m", "a"))


@clause("G6 clause 3")
def test_no_question_of_the_stage_is_open():
    r = worked_a()
    r.add(
        "question.raised", question="t1", stage="m.a", owner="r", about=[{"expectation": "m.a.x"}], text="…", by="agent"
    )
    confirm(r)
    assert any("t1" in p for p in guards.g6_problems(r.case(), "m", "a"))
    r.add("question.closed", question="t1", basis={"message": "q2"}, by="agent")
    confirm(r)
    assert guards.g6_problems(r.case(), "m", "a") == ()


@clause("G6 clause 4")
def test_every_decision_satisfies_g3():
    r = opened_case()
    r.add("message.posted", message="q1", member="u1", text="p")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        evidence=[{"message": "q1"}],
        by="agent",
    )
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q1"}],
        by="agent",
        decided_by="u1",
    )
    confirm(r)
    assert any("G3" in p for p in guards.g6_problems(r.case(), "m", "a"))


@clause("G6 clause 5")
def test_the_confirmer_confirms_the_claim_set_after_its_last_change():
    r = worked_a()
    assert any("confirm" in p for p in guards.g6_problems(r.case(), "m", "a"))
    confirm(r)
    assert guards.g6_problems(r.case(), "m", "a") == ()
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["h"],
        evidence=[{"message": "q1"}],
        by="agent",
        change_reason="…",
    )
    assert any("confirm" in p for p in guards.g6_problems(r.case(), "m", "a"))


@clause("G6 clause 5")
def test_only_a_member_of_the_confirm_role_confirms():
    r = worked_a()
    confirm(r, member="u2")
    assert any("confirm" in p for p in guards.g6_problems(r.case(), "m", "a"))


@clause("G3")
def test_a_decision_rests_on_a_message_of_a_member_bound_to_the_deciding_role():
    case = worked_a().case()
    assert guards.g3_problems(case, "m.a.d") == ()


@clause("G3")
def test_a_decision_from_a_member_outside_the_deciding_role_breaks_g3():
    r = opened_case()
    r.add("message.posted", message="q1", member="u1", text="p")
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q1"}],
        by="agent",
        decided_by="u1",
    )
    assert guards.g3_problems(r.case(), "m.a.d")


@clause("G3")
def test_the_decision_records_the_person_whose_message_it_rests_on():
    r = opened_case()
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q2"}],
        by="agent",
    )
    assert guards.g3_problems(r.case(), "m.a.d")


@clause("G3")
def test_the_binding_counts_at_the_moment_of_the_message():
    r = opened_case()
    r.add("message.posted", message="q3", member="u3", text="p")
    r.add("member.bound", member="u3", role="r", by="u1")
    r.add(
        "claim.established",
        claim="m.a.d",
        subject=planned("a", "d"),
        state="established",
        value="p",
        evidence=[{"message": "q3"}],
        by="agent",
        decided_by="u3",
    )
    assert guards.g3_problems(r.case(), "m.a.d")
