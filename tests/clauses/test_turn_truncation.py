"""A step the provider cut at its output cap (stopReason max_tokens) is never a silent reply.
Its completed tool calls are applied; a cut step with no calls ends the turn, by the one policy switch whose default
ends it with an explicit truncation record. Text it got out is kept as what the agent said, marked as cut."""

import pytest
from helpers import engine_with_case

from workflow_kernel.adapters.scripted import Scripted, call, say
from workflow_kernel.kernel.conversation import ModelReply
from workflow_kernel.kernel.turns import TRUNCATION_POLICIES, run_turn

clause = pytest.mark.clause

CUT = ModelReply(stop="max_tokens", reasoning={"blocks": 1, "chars": 9000, "signed": 1, "redacted": 0})


def started():
    engine = engine_with_case()
    return engine, engine.post("u1", "go on").value


@clause("§1.5 turns")
def test_an_empty_step_cut_at_max_tokens_ends_the_turn_as_truncated_never_as_its_reply():
    engine, message = started()
    seen = []
    head = engine.journal.head
    result = run_turn(engine, Scripted([CUT, say("never reached")]), message, observer=seen.append)
    assert (result.ended, result.truncated, result.steps, result.reply) == ("truncated", 1, 1, "")
    assert engine.journal.head == head  # no reply journaled, the cut step said nothing
    (record,) = [e for e in seen if e["kind"] == "truncated"]
    assert record["step"] == 1 and record["stop"] == "max_tokens" and record["reasoning"]["chars"] == 9000
    assert [(e["ended"], e["truncated"]) for e in seen if e["kind"] == "reply"] == [("truncated", False)]


@clause("§1.5 turns")
def test_a_cut_step_after_real_work_keeps_that_work_and_still_ends_truncated():
    engine, message = started()
    script = [call(("focus", {"stage": "m.a"}), text="Focusing a."), CUT]
    result = run_turn(engine, Scripted(script), message)
    assert engine.case.focus == ("m", "a") and (result.ended, result.truncated) == ("truncated", 1)
    assert engine.journal.events()[-1].data.get("text") == "Focusing a."  # what it did say is its reply


@clause("§1.5 turns")
def test_a_step_that_stops_normally_with_nothing_is_still_the_turns_reply():
    engine, message = started()
    assert run_turn(engine, Scripted([ModelReply(stop="end_turn")]), message).ended == "reply"


@clause("§1.5 turns")
def test_a_cut_step_applies_its_completed_calls_and_is_counted_and_the_turn_goes_on():
    engine, message = started()
    cut_with_call = ModelReply(text="Focus", calls=call(("focus", {"stage": "m.a"})).calls, stop="max_tokens")
    result = run_turn(engine, Scripted([cut_with_call, say("done")]), message)
    assert engine.case.focus == ("m", "a") and (result.ended, result.truncated, result.reply) == ("reply", 1, "done")
    assert result.cut_reply is False  # the reply came from a step that ended normally


@clause("§1.5 turns")
def test_a_cut_steps_partial_text_is_kept_as_what_the_agent_said_and_its_reply_record_says_it_was_cut():
    engine, message = started()
    seen = []
    result = run_turn(
        engine, Scripted([ModelReply(text="I have x. I have recor", stop="max_tokens")]), message, observer=seen.append
    )
    assert (result.ended, result.truncated, result.reply) == ("truncated", 1, "I have x. I have recor")
    (record,) = [e for e in seen if e["kind"] == "reply"]
    assert record["truncated"] is True and engine.case.message(record["message"]).text == "I have x. I have recor"


@clause("§1.5 turns")
def test_the_truncation_policy_is_one_switch_whose_default_ends_the_turn():
    engine, message = started()
    assert TRUNCATION_POLICIES == ("end",)
    with pytest.raises(ValueError):
        run_turn(engine, Scripted([CUT]), message, on_truncation="retry")


@clause("§1.5 turns")
def test_reasoning_blocks_are_carried_back_unchanged_within_the_turn_and_never_into_the_next():
    engine, message = started()
    blocks = ({"opaque": "signed reasoning"},)
    first = ModelReply(calls=call(("focus", {"stage": "m.a"})).calls, carried=blocks)
    agent = Scripted([first, say("done"), say("next turn")])
    run_turn(engine, agent, message)
    (assistant,) = [t for t in agent.requests[1].messages if t.role == "assistant"]
    assert assistant.carried == blocks and assistant.calls == first.calls
    run_turn(engine, agent, engine.post("u1", "again").value)
    assert not any(t.carried for t in agent.requests[2].messages)
