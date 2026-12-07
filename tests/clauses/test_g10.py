"""G10 An act runs only in scope, once approved: an act runs only after a member of its approving role approves that exact call."""

import pytest
from helpers import FixtureTarget, engine_with_case, op, opened_case

from workflow_kernel.kernel.guards import g10_journal_problems

clause = pytest.mark.clause


def at_b(target=None):
    engine = engine_with_case(target=target or FixtureTarget({"find": {"found": ["i"]}, "change": {"done": "yes"}}))
    engine.act("focus", {"stage": "m.a"})
    q1, q2 = engine.post("u1", "…").value, engine.post("u2", "p").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    )
    engine.act("complete", {})
    assert engine.confirm("u1", "m.a").ok and engine.case.focus == ("m", "b")
    return engine


@clause("G10")
def test_an_act_is_held_until_approved_and_the_target_sees_nothing_before():
    target = FixtureTarget({"change": {"done": "yes"}})
    engine = at_b(target)
    outcome = engine.act(op("change"), {"to": "h"})
    assert outcome.ok and "held" in outcome.value
    assert target.calls == []


@clause("G10")
def test_approval_by_a_member_of_the_approving_role_runs_that_exact_call():
    target = FixtureTarget({"change": {"done": "yes"}})
    engine = at_b(target)
    held = engine.act(op("change"), {"to": "h"}).value["held"]
    approved = engine.approve("u2", held)
    assert approved.ok, approved.reasons
    assert target.calls == [("change", {"to": "h"})]
    result = engine.case.result(approved.value["result"])
    assert (result.held, result.request, result.response) == (held, {"to": "h"}, {"done": "yes"})


@clause("G10")
def test_approval_from_outside_the_approving_role_or_of_no_held_call_is_refused():
    target = FixtureTarget({"change": {"done": "yes"}})
    engine = at_b(target)
    held = engine.act(op("change"), {"to": "h"}).value["held"]
    assert not engine.approve("u1", held).ok
    assert not engine.approve("u2", "h999").ok
    assert engine.approve("u2", held).ok
    assert not engine.approve("u2", held).ok
    assert len(target.calls) == 1


@clause("G10")
def test_the_record_shows_every_call_scoped_and_every_act_approved():
    engine = at_b()
    engine.act(op("find"), {})
    held = engine.act(op("change"), {"to": "h"}).value["held"]
    engine.approve("u2", held)
    assert g10_journal_problems(engine.journal.events()) == ()


@clause("G10")
def test_the_record_check_finds_an_act_run_without_approval():
    r = opened_case()
    r.add("focus.changed", stage="m.b", by="agent")
    r.add(
        "call.recorded",
        result="r1",
        stage="m.b",
        integration="s",
        operation="change",
        request={"to": "h"},
        response={},
        target="fixture",
        target_version="1",
    )
    assert any("approv" in p for p in g10_journal_problems(r.journal.events()))


@clause("G10")
def test_the_record_check_finds_a_call_outside_the_active_stage():
    r = opened_case()
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "call.recorded",
        result="r1",
        stage="m.a",
        integration="s",
        operation="find",
        request={},
        response={},
        target="fixture",
        target_version="1",
    )
    r.add(
        "call.recorded",
        result="r2",
        stage="m.b",
        integration="k",
        operation="get",
        request={"path": []},
        response={"path": [], "data": {}},
        target="packaged-material",
        target_version="1",
    )
    problems = g10_journal_problems(r.journal.events())
    assert any("seq 6" in p for p in problems) and any("seq 7" in p for p in problems)


@clause("G10")
def test_the_record_check_finds_an_approval_by_the_wrong_member_or_a_changed_request():
    r = opened_case()
    r.add("focus.changed", stage="m.b", by="agent")
    r.add("call.held", call="h6", stage="m.b", integration="s", operation="change", request={"to": "h"}, by="agent")
    r.add("call.approved", call="h6", member="u1")
    r.add(
        "call.recorded",
        result="r8",
        stage="m.b",
        integration="s",
        operation="change",
        request={"to": "o"},
        response={},
        target="fixture",
        target_version="1",
        held="h6",
    )
    problems = g10_journal_problems(r.journal.events())
    assert any("seq 7" in p for p in problems) and any("seq 8" in p for p in problems)
