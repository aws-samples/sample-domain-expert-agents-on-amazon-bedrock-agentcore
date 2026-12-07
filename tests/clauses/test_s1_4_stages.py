"""§1.4 Stages and focus: waiting, open, active, done, stale; the focus rules; method done; progress."""

import pytest
from helpers import opened_case, planned, stage_a_done

from workflow_kernel.kernel import stages

clause = pytest.mark.clause


@clause("§1.4 states")
def test_a_stage_without_after_is_open_and_a_stage_after_it_waits():
    case = opened_case().case()
    assert stages.state(case, "m", "a") == "open"
    assert stages.state(case, "m", "b") == "waiting"


@clause("§1.4 states")
def test_the_focused_stage_is_active():
    r = opened_case()
    r.add("focus.changed", stage="m.a", by="agent")
    case = r.case()
    assert stages.focus(case) == ("m", "a")
    assert stages.state(case, "m", "a") == "active"


@clause("§1.4 states")
def test_a_confirmed_stage_is_done_and_the_stage_after_it_opens():
    r = stage_a_done(opened_case())
    r.add("focus.changed", stage="m.b", by="engine")
    case = r.case()
    assert stages.state(case, "m", "a") == "done"
    assert stages.state(case, "m", "b") == "active"


@clause("§1.4 states")
def test_a_done_stage_whose_claim_goes_stale_is_stale():
    r = opened_case()
    r.add("document.added", document="o", text="i is the one.\n", by="u2")
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        evidence=[{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}],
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
    r.add("stage.presented", stage="m.a", by="agent")
    r.add("stage.confirmed", stage="m.a", member="u1", claims={"m.a.x": 1, "m.a.d": 1})
    r.add("focus.changed", stage="m.b", by="engine")
    assert stages.state(r.case(), "m", "a") == "done"
    r.add("document.added", document="o", text="h is the one.\n", by="u2")
    assert stages.state(r.case(), "m", "a") == "stale"


@clause("§1.4 states")
def test_state_precedence_active_done_stale_waiting_open():
    r = opened_case()
    r.add("document.added", document="o", text="i is the one.\n", by="u2")
    r.add("message.posted", message="q2", member="u2", text="p")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        evidence=[{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}],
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
    r.add("stage.confirmed", stage="m.a", member="u1", claims={"m.a.x": 1, "m.a.d": 1})
    r.add("focus.changed", stage="m.b", by="engine")
    r.add("document.added", document="o", text="h is the one.\n", by="u2")
    case = r.case()
    assert stages.state(case, "m", "a") == "stale"
    assert stages.state(case, "m", "b") == "active"


@clause("§1.4 focus")
def test_at_most_one_stage_is_active():
    r = opened_case()
    r.add("focus.changed", stage="m.a", by="agent")
    r.add("focus.changed", stage="m.b", by="agent")
    case = r.case()
    active = [s.name for s in case.method("m").method.stages if stages.state(case, "m", s.name) == "active"]
    assert active == ["b"]


@clause("§1.4 focus")
def test_the_next_open_stage_is_the_first_open_one_of_the_same_method_in_method_order():
    case = stage_a_done(opened_case()).case()
    assert stages.next_open(case, "m") == "b"
    assert stages.next_open(opened_case().case(), "m") == "a"


@clause("§1.4 focus")
def test_focus_is_allowed_on_open_done_or_stale_stages_never_on_a_waiting_one():
    case = opened_case().case()
    assert stages.focus_problems(case, "m", "a") == ()
    assert stages.focus_problems(case, "m", "b")
    assert stages.focus_problems(case, "m", "w")
    done = stage_a_done(opened_case()).case()
    assert stages.focus_problems(done, "m", "a") == ()


@clause("§1.4 method done")
def test_a_method_is_done_when_all_its_stages_are_done():
    case = stage_a_done(opened_case()).case()
    assert stages.method_done(case, "m") is False
    assert stages.deliver_problems(case, "m")


@clause("§1.4 progress")
def test_progress_is_each_stage_state_and_the_roles_it_waits_on():
    r = opened_case()
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "question.raised", question="t1", stage="m.a", owner="r", about=[{"expectation": "m.a.x"}], text="…", by="agent"
    )
    progress = {p.stage: p for p in stages.progress(r.case())}
    assert progress[("m", "a")].state == "active"
    assert progress[("m", "a")].waits_on == ("r",)
    assert progress[("m", "b")].state == "waiting"
