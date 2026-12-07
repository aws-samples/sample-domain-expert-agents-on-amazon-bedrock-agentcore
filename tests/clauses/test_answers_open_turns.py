"""Specification 0.13, the turn rule (§1.5): a member's answer to a presented stage (a confirmation or a decline) or to
a held call (an approval or a refusal) is an act on the case, journaled, and opens the agent's next turn, the member
who answered its speaker (E3). A decline or a refusal may carry a reason. A decline confirms nothing and withdraws the
stage's presentation (G6); a refused call never runs and is no longer held (G10). E6 runs only on a message's turn."""

import pytest
from helpers import FixtureTarget, engine_with_case, op, opened_case, planned

from workflow_kernel.adapters.files import FileStore
from workflow_kernel.adapters.scripted import Scripted, say
from workflow_kernel.kernel.audit import audit
from workflow_kernel.kernel.guards import g10_journal_problems
from workflow_kernel.kernel.turns import run_turn

clause = pytest.mark.clause


def presented(engine=None):
    """Stage a worked and presented to its confirmer (user, bound to u1); u2 holds r."""
    engine = engine or engine_with_case(target=FixtureTarget({"find": {"found": ["i"]}, "change": {"done": "yes"}}))
    engine.act("focus", {"stage": "m.a"})
    q1, q2 = engine.post("u1", "…").value, engine.post("u2", "p").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    )
    assert engine.act("complete", {}).ok
    return engine


def held(target=None):
    """Stage a confirmed, the focus on b, and an act call held for its approving role (r, bound to u2)."""
    target = target or FixtureTarget({"find": {"found": ["i"]}, "change": {"done": "yes"}})
    engine = presented(engine_with_case(target=target))
    assert engine.confirm("u1", "m.a").ok and engine.case.focus == ("m", "b")
    call = engine.act(op("change"), {"to": "h"}).value["held"]
    return engine, call, target


def last(engine):
    return engine.journal.events()[-1]


def state_of(request) -> str:
    return request.messages[-1].text


# --------------------------------------------------------------------------- §1.5: an answer opens a turn


@clause("§1.5 turn")
def test_a_confirmation_opens_a_turn_whose_speaker_is_the_confirmer():
    engine = presented()
    confirmed = engine.confirm("u1", "m.a")
    assert confirmed.ok
    answer = confirmed.events[0].seq  # the confirmation, before the engine moves the focus on
    agent = Scripted([say("noted: a is done")])
    result = run_turn(engine, agent, answer=answer)
    assert result.reply == "noted: a is done" and result.steps == 1
    shown = state_of(agent.requests[0])
    assert "speaking: u1 (user)" in shown and "answer by u1: confirmed m.a" in shown  # E3: the answer, in full


@clause("§1.5 turn")
def test_a_decline_is_journaled_with_its_reason_and_opens_a_turn_that_shows_it():
    engine = presented()
    declined = engine.decline("u1", "m.a", reason="x is not the one")
    assert declined.ok, declined.reasons
    event = last(engine)
    assert (event.kind, event.data) == (
        "stage.declined",
        {"stage": "m.a", "member": "u1", "reason": "x is not the one"},
    )
    agent = Scripted([say("I will look at x again")])
    run_turn(engine, agent, answer=event.seq)
    shown = state_of(agent.requests[0])
    assert "speaking: u1 (user)" in shown and 'answer by u1: declined m.a, with the reason "x is not the one"' in shown


@clause("§1.5 turn")
def test_a_decline_or_a_refusal_may_come_without_a_reason():
    engine = presented()
    assert engine.decline("u1", "m.a").ok
    assert last(engine).data == {"stage": "m.a", "member": "u1"}  # no reason: none is recorded, none is required
    engine, call, _ = held()
    assert engine.refuse("u2", call).ok
    assert last(engine).data == {"call": call, "member": "u2"}


@clause("§1.5 turn")
def test_an_approval_and_a_refusal_each_open_a_turn_whose_speaker_is_the_approver():
    engine, call, target = held()
    assert engine.approve("u2", call).ok
    approval = next(e for e in engine.journal.events() if e.kind == "call.approved")
    agent = Scripted([say("the change is made")])
    run_turn(engine, agent, answer=approval.seq)
    assert "speaking: u2 (r)" in state_of(agent.requests[0])
    assert f"answer by u2: approved {call}" in state_of(agent.requests[0])
    engine, call, target = held()
    assert engine.refuse("u2", call, reason="not before Friday").ok
    agent = Scripted([say("understood")])
    run_turn(engine, agent, answer=last(engine).seq)
    assert f'answer by u2: refused {call}, with the reason "not before Friday"' in state_of(agent.requests[0])


@clause("§1.5 turn")
def test_only_an_answer_opens_an_answer_turn():
    engine = presented()
    message = engine.post("u1", "hello").value
    seq = next(e.seq for e in engine.journal.events() if e.data.get("message") == message)
    with pytest.raises(ValueError):
        run_turn(engine, Scripted([say("hi")]), answer=seq)  # a message opens its turn as a message


# --------------------------------------------------------------------------- E6: a message's check only


@clause("E6")
def test_no_turn_end_check_on_an_answers_turn_even_for_a_speaker_who_owns_an_open_question():
    engine, call, _ = held()
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.b.y"}], "text": "which items?"})
    assert engine.refuse("u2", call).ok  # u2 holds r, which owns the open question
    result = run_turn(engine, Scripted([say("noted"), say("never asked")]), answer=last(engine).seq)
    assert not result.e6 and result.steps == 1


# --------------------------------------------------------------------------- G6: a decline


@clause("G6")
def test_only_a_member_of_the_confirming_role_declines_a_presented_stage():
    engine = engine_with_case()
    assert not engine.decline("u1", "m.a").ok  # not presented
    presented(engine)
    refused = engine.decline("u2", "m.a")  # u2 is not bound to user
    assert not refused.ok and any("G6" in r for r in refused.reasons)
    assert not engine.decline("u1", "m.z").ok  # no such stage
    assert engine.decline("u1", "m.a").ok


@clause("G6")
def test_a_decline_confirms_nothing_and_withdraws_the_presentation():
    engine = presented()
    assert engine.decline("u1", "m.a").ok
    assert engine.case.presented(("m", "a")) is None and engine.case.confirmations(("m", "a")) == ()
    assert engine.case.focus == ("m", "a")  # the stage is still the active one, unconfirmed
    assert not engine.confirm("u1", "m.a").ok  # nothing is presented now
    assert not engine.decline("u1", "m.a").ok  # nor declined twice
    assert engine.act("complete", {}).ok  # the agent presents it again when ready
    assert engine.confirm("u1", "m.a").ok


# --------------------------------------------------------------------------- G10: a refusal


@clause("G10")
def test_only_a_member_of_the_approving_role_refuses_a_held_call():
    engine, call, target = held()
    refused = engine.refuse("u1", call)  # u1 does not hold r
    assert not refused.ok and any("G10" in r for r in refused.reasons)
    assert not engine.refuse("u2", "h999").ok  # no such call
    assert engine.refuse("u2", call).ok


@clause("G10")
def test_a_refused_call_never_runs_and_is_no_longer_held():
    engine, call, target = held()
    assert engine.refuse("u2", call).ok
    assert engine.case.held(call) is None and engine.case.held_calls == ()
    assert not engine.approve("u2", call).ok and target.calls == []  # never runs
    assert not engine.refuse("u2", call).ok  # nor refused twice
    again = engine.act(op("change"), {"to": "h"})  # asking again is a new call
    assert again.ok and again.value["held"] != call


@clause("G10")
def test_an_approved_call_cannot_be_refused():
    engine, call, target = held()
    assert engine.approve("u2", call).ok
    assert not engine.refuse("u2", call).ok


# --------------------------------------------------------------------------- §6: the audit over answers


@clause("§6 audit")
def test_the_audit_holds_over_a_case_with_a_decline_and_a_refusal(tmp_path):
    target = FixtureTarget({"find": {"found": ["i"]}, "change": {"done": "yes"}})
    from helpers import TickingClock, method_files, packaged

    from workflow_kernel.kernel.engine import Engine
    from workflow_kernel.kernel.syntax import MemoryFolder

    engine = Engine(FileStore(tmp_path / "case"), TickingClock(), targets={"s": target, "k": packaged()})
    engine.open_case("u1")
    engine.join("u1", MemoryFolder(method_files()))
    engine.bind("u1", "u1", "user")
    engine.bind("u1", "u2", "r")
    presented(engine)
    assert engine.decline("u1", "m.a", reason="again").ok
    assert engine.act("complete", {}).ok and engine.confirm("u1", "m.a").ok
    call = engine.act(op("change"), {"to": "h"}).value["held"]
    assert engine.refuse("u2", call, reason="no").ok
    report = audit(FileStore(tmp_path / "case").lines())
    assert report.findings == ()
    assert g10_journal_problems(engine.journal.events()) == ()


@clause("§6 audit")
def test_the_audit_finds_a_decline_from_outside_the_confirming_role_or_of_no_presented_stage():
    r = opened_case()
    r.add("stage.declined", stage="m.a", member="u1")  # nothing is presented
    r.add("message.posted", message="q1", member="u1", text="…")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add(
        "claim.established",
        claim="m.a.x",
        subject=planned("a", "x"),
        state="established",
        value=["i"],
        reasons="…",
        evidence=[{"message": "q1"}],
        by="agent",
    )
    findings = audit(r.store.lines()).findings
    assert [(f.guard, f.seq) for f in findings] == [("G6", 5)]
    r2 = opened_case()
    r2.add("focus.changed", stage="m.a", by="agent")
    r2.add("stage.presented", stage="m.a", by="agent")
    r2.add("stage.declined", stage="m.a", member="u2")  # u2 does not hold user
    assert [(f.guard, f.seq) for f in audit(r2.store.lines()).findings] == [("G6", 7)]


@clause("G10")
def test_the_journal_check_finds_a_refusal_from_outside_the_approving_role_and_a_refused_call_run():
    engine, call, target = held()
    events = list(engine.journal.events())
    from workflow_kernel.kernel.journal import Event

    def forged(kind, data):
        return Event(events[-1].seq + 1, kind, events[-1].at, data, "", "")

    wrong = [*events, forged("call.refused", {"call": call, "member": "u1"})]
    assert any("refused without being bound" in p for p in g10_journal_problems(wrong))
    refused = [*events, forged("call.refused", {"call": call, "member": "u2"})]
    run = [
        *refused,
        Event(
            refused[-1].seq + 1,
            "call.recorded",
            events[-1].at,
            {
                "result": "r99",
                "stage": "m.b",
                "integration": "s",
                "operation": "change",
                "request": {"to": "h"},
                "response": {"done": "yes"},
                "held": call,
                "target": "s",
                "target_version": "1",
            },
            "",
            "",
        ),
    ]
    assert any("refused" in p and "ran" in p for p in g10_journal_problems(run))
