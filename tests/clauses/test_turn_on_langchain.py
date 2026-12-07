"""The turn on LangChain (kernel.agent; docs/architecture/components.md, decision 6): `create_agent` built once per kind
and cap with no checkpointer, the turn's static handles in its runtime context and its record in its state; the envelope
set for each call alone; one executor that gives the engine each call's arguments as sent, one at a time in reply order;
the strict reading of a reply's calls (one list, each value as sent); invalid calls refused by the engine; the cut step,
E6 and the cap of 20 as today's turn has them."""

import socket
import threading
import time
import uuid

import pytest
from helpers import engine_with_case

from workflow_kernel.adapters.scripted import Scripted, say
from workflow_kernel.kernel import envelope, turns
from workflow_kernel.kernel.agent import agent as agents
from workflow_kernel.kernel.agent.environment import refused
from workflow_kernel.kernel.conversation import ModelReply, ToolCall
from workflow_kernel.kernel.engine import Engine
from workflow_kernel.kernel.turns import run_turn

clause = pytest.mark.clause


def started():
    engine = engine_with_case()
    return engine, engine.post("u1", "go on").value


def asked():
    """A case whose active stage m.a has a question the speaker u1 (bound to user) owns, still open."""
    engine = engine_with_case()
    assert engine.act("focus", {"stage": "m.a"}).ok
    question = engine.act("ask", {"owner": "user", "about": [{"expectation": "m.a.x"}], "text": "x?"})
    assert question.ok
    return engine, question.value, engine.post("u1", "i").value


def acted(monkeypatch):
    """Every engine.act the turn makes, with its arguments as the engine received them."""
    seen = []
    act = Engine.act

    def recorded(self, action, args):
        seen.append((action, args))
        return act(self, action, args)

    monkeypatch.setattr(Engine, "act", recorded)
    return seen


def reply(*calls, text="", stop=None):
    return ModelReply(text=text, calls=tuple(ToolCall(f"t{i}", n, a) for i, (n, a) in enumerate(calls)), stop=stop)


@clause("§1.5 turns")
def test_a_turn_runs_on_create_agent_built_once_with_no_checkpointer():
    engine, message = started()
    run_turn(engine, Scripted([say("one")]), message)
    built = dict(agents._agents)
    run_turn(engine, Scripted([say("two")]), engine.post("u1", "again").value)
    assert agents._agents == built  # the same agent, the turn passed through its context
    (agent,) = [a for (kind, cap, _), a in built.items() if (kind, cap) == ("port", 20)]
    assert agent.checkpointer is None and type(agent).__name__ == "CompiledStateGraph"


@clause("E4")
def test_tool_calls_run_one_at_a_time_in_reply_order_and_fail_without_max_concurrency_one(monkeypatch):
    log, act = [], Engine.act

    def slow(self, action, args):  # the first call takes longest
        log.append(("start", args["stage"], threading.current_thread().name))
        time.sleep({"m.a": 0.15, "m.b": 0.05, "m.c": 0.0}.get(args["stage"], 0))
        log.append(("end", args["stage"]))
        return act(self, action, args)

    monkeypatch.setattr(Engine, "act", slow)
    script = lambda: Scripted([reply(*[("focus", {"stage": s}) for s in ("m.a", "m.b", "m.c")]), say("done")])  # noqa: E731
    engine, message = started()
    run_turn(engine, script(), message)
    assert [(e[0], e[1]) for e in log] == [(k, s) for s in ("m.a", "m.b", "m.c") for k in ("start", "end")]
    log.clear()
    monkeypatch.setattr(agents, "CONCURRENCY", None)  # without the one-at-a-time setting, LangChain runs them at once
    engine, message = started()
    run_turn(engine, script(), message)
    order = [(e[0], e[1]) for e in log]
    assert order.index(("start", "m.b")) < order.index(("end", "m.a"))  # the second began before the first ended


@clause("§1.5 turns")
def test_a_turn_of_forty_steps_at_a_cap_of_forty_runs_within_its_recursion_limit():
    engine, message = started()
    result = run_turn(engine, Scripted([reply(("read", {"message": message})) for _ in range(45)]), message, cap=40)
    assert (result.steps, result.ended) == (40, "cap")


@clause("§1.5 turns")
def test_each_step_sends_the_freshly_rendered_state_and_this_turns_tail_only():
    engine, message = started()
    agent = Scripted([reply(("focus", {"stage": "m.a"})), say("done"), say("next turn")])
    run_turn(engine, agent, message)
    first, second = agent.requests
    assert first.messages[0].text != second.messages[0].text  # the focus moved: the state is rendered again
    assert [t.role for t in second.messages] == ["user", "assistant", "user"]
    assert first.system[1] == second.system[1]
    run_turn(engine, agent, engine.post("u1", "again").value)
    assert [t.role for t in agent.requests[2].messages] == ["user"]  # no tail from the turn before
    assert agent.requests[2].tools == tuple(envelope.tools(engine.case))


@clause("E6")
def test_the_e6_message_is_the_kernels_text_exactly():
    engine, question, message = asked()
    agent = Scripted([say("noted"), say("still")])
    result = run_turn(engine, agent, message)
    assert result.e6 and agent.requests[1].messages[-1].text == turns.e6_check([question])
    assert turns.e6_check(["q1"]) == (
        "Turn-end check (E6): the speaker's message came after questions they own that are still open: q1. "
        "Record the answer, or say what is missing."
    )


@clause("G10")
def test_every_argument_key_reaches_the_engine_as_sent(monkeypatch):
    seen = acted(monkeypatch)
    engine, message = started()
    sent = {"self": 1, "config": 2, "run_manager": 3, "callbacks": 4, "runtime": 5, "state": 6, "args": 7, "kwargs": 8}
    sent |= {"tool_call_id": 9, "stage": "m.a"}
    run_turn(engine, Scripted([reply(("focus", dict(sent))), say("done")]), message)
    assert seen == [("focus", sent)]


@clause("E4")
def test_a_refusal_reaches_the_next_request_as_the_kernels_text_with_status_error():
    engine, message = started()
    agent = Scripted([reply(("focus", {"stage": "m.b"})), say("done")])
    result = run_turn(engine, agent, message)
    (outcome,) = result.outcomes
    (turn,) = [t for t in agent.requests[1].messages if t.results]
    assert not outcome.ok and turn.results[0].ok is False
    assert turn.results[0].content == "refused: " + "; ".join(outcome.reasons)


@clause("E4")
def test_a_tool_name_the_model_invents_is_refused_by_the_engine(monkeypatch):
    seen = acted(monkeypatch)
    engine, message = started()
    agent = Scripted([reply(("invented", {"x": 1})), say("done")])
    result = run_turn(engine, agent, message)
    assert seen == [("invented", {"x": 1})]
    assert not result.outcomes[0].ok and result.outcomes[0].reasons[0].startswith("E4: there is no action 'invented'")
    (turn,) = [t for t in agent.requests[1].messages if t.results]
    assert turn.results[0].content.startswith("refused: E4: there is no action 'invented'")


@clause("E4")
def test_an_input_that_is_no_object_is_refused_by_the_engine_and_appends_nothing(monkeypatch):
    seen = acted(monkeypatch)
    engine, message = started()
    head = engine.journal.head
    agent = Scripted([reply(("focus", ["m.a"])), say("done")])
    result = run_turn(engine, agent, message)
    assert seen == [("focus", ["m.a"])] and not result.outcomes[0].ok
    assert engine.journal.head == head + 1  # the reply alone: the refused call appended nothing
    (assistant,) = [t for t in agent.requests[1].messages if t.role == "assistant"]
    assert assistant.calls == (ToolCall("t0", "focus", ["m.a"]),)  # what the model sent, sent back as it was


@clause("E4")
def test_a_mixed_reply_keeps_each_input_as_sent_and_refuses_the_invalid_calls_first(monkeypatch):
    seen = acted(monkeypatch)
    engine, message = started()
    calls = (("focus", {"stage": "m.a"}), ("focus", [1, 2]), ("read", None), ("read", {"message": message}))
    agent = Scripted([reply(*calls), say("done")])
    result = run_turn(engine, agent, message)
    assert seen == [("focus", [1, 2]), ("read", None), ("focus", {"stage": "m.a"}), ("read", {"message": message})]
    assert [o.ok for o in result.outcomes] == [False, False, True, True]
    (assistant,) = [t for t in agent.requests[1].messages if t.role == "assistant"]
    assert [(c.id, c.arguments) for c in assistant.calls] == [(f"t{i}", a) for i, (_, a) in enumerate(calls)]


@clause("§1.5 turns")
def test_a_cut_step_whose_only_calls_are_invalid_goes_on_as_a_cut_step_with_calls():
    engine, message = started()
    result = run_turn(engine, Scripted([reply(("focus", "m.a"), stop="max_tokens"), say("done")]), message)
    assert (result.ended, result.truncated, result.steps, result.reply) == ("reply", 1, 2, "done")


@clause("E6")
def test_an_e6_step_that_calls_ends_the_turn_once_its_calls_are_applied():
    engine, _, message = asked()
    agent = Scripted([say("first"), reply(("read", {"message": message})), say("never")])
    result = run_turn(engine, agent, message)
    assert (result.e6, result.ended, result.steps, len(agent.requests)) == (True, "e6", 2, 2)
    assert [o.ok for o in result.outcomes] == [True]


@clause("E6")
def test_e6_due_at_the_twentieth_step_ends_the_turn_at_the_cap():
    engine, _, message = asked()
    script = [reply(("read", {"message": message})) for _ in range(19)] + [say("no calls"), say("never")]
    result = run_turn(engine, Scripted(script), message)
    assert (result.steps, result.e6, result.ended) == (20, True, "cap")


@clause("§1.5 turns")
def test_the_turn_stops_after_exactly_20_steps_with_the_20th_steps_calls_applied(monkeypatch):
    seen = acted(monkeypatch)
    engine, message = started()
    agent = Scripted([reply(("read", {"message": message})) for _ in range(25)])
    result = run_turn(engine, agent, message)
    assert (result.steps, result.ended, len(agent.requests), len(seen)) == (20, "cap", 20, 20)


@clause("G8")
def test_no_call_after_an_engine_fault_is_applied(monkeypatch):
    seen, act = [], Engine.act

    def faulty(self, action, args):
        seen.append(args)
        if args.get("stage") == "boom":
            raise RuntimeError("engine fault")
        return act(self, action, args)

    monkeypatch.setattr(Engine, "act", faulty)
    engine, message = started()
    calls = (("focus", {"stage": "m.a"}), ("focus", {"stage": "boom"}), ("focus", {"stage": "m.b"}))
    with pytest.raises(RuntimeError, match="engine fault"):
        run_turn(engine, Scripted([reply(*calls), say("never")]), message)
    assert [a["stage"] for a in seen] == ["m.a", "boom"]


@clause("§1.5 turns")
def test_each_model_call_starts_with_no_text_sent_and_no_raw_input_of_the_call_before():
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk

    from workflow_kernel.kernel.agent.callbacks import RawInput, TextDeltas

    def streamed(handlers, text, args):
        part = {"name": "focus", "args": args, "id": f"id-{args}", "index": 0, "type": "tool_call_chunk"}
        chunk = ChatGenerationChunk(
            message=AIMessageChunk(content=[{"type": "text", "text": text}], tool_call_chunks=[part])
        )
        for handler in handlers:
            run = uuid.uuid4()
            handler.on_chat_model_start({}, [], run_id=run)
            assert not getattr(handler, "text_sent", False) and not getattr(handler, "raw", {})
            handler.on_llm_new_token("", chunk=chunk, run_id=run)
            handler.on_llm_end(None, run_id=run)

    sent = []
    deltas, inputs = TextDeltas(sent.append), RawInput()
    streamed((deltas, inputs), "a", '{"stage": "m.a"}')
    assert deltas.text_sent and inputs.raw == {'id-{"stage": "m.a"}': '{"stage": "m.a"}'}
    streamed((deltas, inputs), "b", '{"stage": "m.b"}')  # the same index 0, a new call
    assert inputs.raw == {'id-{"stage": "m.b"}': '{"stage": "m.b"}'} and sent == ["a", "b"]


@clause("§1.5 turns")
def test_the_scripted_model_reads_the_request_the_kernel_rendered():
    engine, message = started()
    rendered = envelope.request(engine.case, speaker="u1", message=engine.case.message(message), now="unused")
    agent = Scripted([say("done")])
    run_turn(engine, agent, message)
    (request,) = agent.requests
    assert request.system == rendered.system and request.tools == rendered.tools
    assert request.messages[0].text.split("\n")[2:] == rendered.messages[0].text.split("\n")[2:]  # all but the time


@clause("§1.5 turns")
def test_a_global_llm_cache_serves_no_step():
    from langchain_core.caches import InMemoryCache
    from langchain_core.globals import set_llm_cache

    set_llm_cache(InMemoryCache())
    try:
        agent = Scripted([say("same"), say("same")])
        for _ in range(2):  # two cases in the same state: the same request twice
            engine, message = started()
            run_turn(engine, agent, message)
        assert len(agent.requests) == 2 and agent.requests[0] == agent.requests[1]
    finally:
        set_llm_cache(None)


@clause("§1.5 turns")
def test_tracing_set_in_the_environment_sends_nothing(monkeypatch):
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise OSError("refused by the test")

    from langchain_core.tracers.langchain import wait_for_all_tracers
    from langsmith import utils

    def fresh():  # langsmith reads its environment once and caches it: clear it, so this test's setting is read
        utils.get_env_var.cache_clear()
        utils.get_tracer_project.cache_clear()

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")
    fresh()
    try:
        engine, message = started()
        run_turn(engine, Scripted([reply(("focus", {"stage": "m.a"})), say("done")]), message)
        wait_for_all_tracers()
    finally:
        monkeypatch.undo()
        fresh()
    assert attempts == []


@clause("§1.5 turns")
def test_the_environment_that_breaks_langchain_or_traces_it_is_refused_by_name():
    assert refused({}) == [] and refused({"LANGSMITH_TRACING": "false"}) == []
    reasons = refused({"LANGCHAIN_TRACING": "1", "LANGCHAIN_HANDLER": "x", "LANGSMITH_TRACING": "TRUE"})
    assert [r.split(" ", 1)[0] for r in reasons] == ["LANGCHAIN_TRACING", "LANGCHAIN_HANDLER", "LANGSMITH_TRACING"]
