"""The proof's own tools (tools/request_parity.py, tools/replay.py): the reference loop matches its pinned text; the lockstep
finds a request or a journal that differs and excludes what it can't run twice; the fork holds the case as the engine
holds it in memory; the semantic diff takes out the listed differences and names any other; and a recorded reply,
rebuilt as Converse, reads back as it was recorded."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests" / "clauses"))

import replay  # noqa: E402
import request_parity  # noqa: E402
from helpers import engine_with_case  # noqa: E402

from workflow_kernel.adapters.bedrock import from_converse  # noqa: E402
from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.kernel import turns  # noqa: E402


def started():
    engine = engine_with_case()
    return engine, engine.post("u1", "go on").value


def test_the_reference_loop_matches_its_pinned_text_and_a_changed_copy_does_not(monkeypatch):
    """The reference loop is the kernel's turn loop from before the agent moved to LangChain, pinned by the SHA-256 of
    its text: the embedded copy matches the pin with no git history, and any change to it does not."""
    found = request_parity.verbatim()
    assert found == {"verbatim": True, "sha256": request_parity.REFERENCE_SHA256}
    changed = request_parity.reference_source().replace("cap: int = 20", "cap: int = 21", 1)
    monkeypatch.setattr(request_parity, "reference_source", lambda: changed)
    assert request_parity.verbatim()["verbatim"] is False


def test_the_lockstep_passes_the_same_turn_and_counts_its_steps():
    lockstep = request_parity.Lockstep(turns.run_turn, request_parity.scripted_reference)
    engine, message = started()
    lockstep.run_turn(engine, Scripted([call(("focus", {"stage": "m.a"})), say("done")]), message)
    assert lockstep.summary() == {"turns": 1, "steps": 2, "failures": [], "excluded": {}}


def test_the_lockstep_finds_a_request_that_differs():
    def other(engine, model, message_id=None, **options):  # a loop whose second step's request differs
        notify = options["observer"]

        def observer(event):
            if event["kind"] == "model_call" and event["step"] == 2:
                event = {**event, "request": type(event["request"])(("changed",), (), ())}
            notify(event)

        return turns.run_turn(engine, model, message_id, **{**options, "observer": observer})

    lockstep = request_parity.Lockstep(other, request_parity.scripted_reference)
    engine, message = started()
    lockstep.run_turn(engine, Scripted([call(("focus", {"stage": "m.a"})), say("done")]), message)
    assert lockstep.summary()["failures"] == ["-: step 2's request differs (2 vs 2)"]


def test_the_lockstep_finds_a_journal_that_differs():
    def other(engine, model, message_id=None, **options):
        result = turns.run_turn(engine, model, message_id, **options)
        assert engine.post("u1", "one more").ok  # one more event than today's loop appends
        return result

    lockstep = request_parity.Lockstep(other, request_parity.scripted_reference)
    engine, message = started()
    lockstep.run_turn(engine, Scripted([call(("focus", {"stage": "m.a"})), say("done")]), message)
    assert lockstep.summary()["failures"] == ["-: the journal differs after the turn"]


def test_the_lockstep_excludes_a_model_it_cannot_run_twice_and_names_why():
    class Counting:
        def step(self, request):
            return say("x")

    lockstep = request_parity.Lockstep(turns.run_turn, request_parity.scripted_reference)
    engine, message = started()
    lockstep.run_turn(engine, Counting(), message)
    assert lockstep.summary()["excluded"] == {"-: model Counting": 1} and lockstep.turns == 0


def test_the_fork_holds_the_case_and_events_as_the_engine_holds_them_and_its_own_store():
    engine, _ = started()
    twin = request_parity.fork(engine)
    assert twin.case is not engine.case and twin.journal._events == engine.journal._events
    in_order = [list(e.data) for e in engine.journal._events]
    assert [list(e.data) for e in twin.journal._events] == in_order  # as written, not as the stored lines sort them
    assert in_order != [sorted(keys) for keys in in_order]  # the case has data whose written order is not sorted
    twin.act("focus", {"stage": "m.a"})
    assert engine.journal.head == twin.journal.head - 1  # the fork's events stay its own


def test_the_semantic_diff_takes_out_the_listed_points_and_names_any_other_difference():
    today = {"modelId": "m", "messages": [{"role": "user", "content": [{"text": "hi"}]}], "toolConfig": {"tools": [1]}}
    sent = json.loads(json.dumps(today))
    sent["toolConfig"]["tools"].append(request_parity.POINT)
    sent["messages"][-1]["content"].append(request_parity.POINT)
    listed, others = request_parity.semantic_diff(sent, today)
    assert dict(listed) == {"cache point after the tools": 1, "cache point on the last message": 1} and others == []
    sent["inferenceConfig"] = {"temperature": 1}
    assert request_parity.semantic_diff(sent, today)[1] == ["inferenceConfig"]


def test_a_signed_block_that_streamed_no_text_sent_back_with_empty_text_is_the_listed_third_shape():
    block = {"reasoningContent": {"reasoningText": {"text": "", "signature": "s"}}}
    today = {
        "messages": [{"role": "assistant", "content": [{"reasoningContent": {"reasoningText": {"signature": "s"}}}]}]
    }
    sent = {"messages": [{"role": "assistant", "content": [block]}]}
    listed, others = request_parity.semantic_diff(sent, today)
    assert dict(listed) == {"empty reasoning text": 1} and others == []
    sent["messages"][0]["content"][0]["reasoningContent"]["reasoningText"]["text"] = "other"
    assert request_parity.semantic_diff(sent, today)[1] == ["messages"]


def test_a_recorded_reply_rebuilt_as_converse_reads_back_as_recorded():
    entry = {
        "text": "noted",
        "calls": [{"id": "t1", "name": "focus", "arguments": {"stage": "m.a"}}],
        "usage": {"input": 5, "output": 2, "cache_read": 7, "cache_write": 3},
        "latency_ms": 812,
        "stop": "tool_use",
        "reasoning": {"blocks": 2, "chars": 0, "signed": 2, "redacted": 0},
    }
    reply = from_converse(replay.response_of(entry))
    assert (reply.text, [(c.id, c.name, c.arguments) for c in reply.calls], reply.stop) == (
        "noted",
        [("t1", "focus", {"stage": "m.a"})],
        "tool_use",
    )
    assert reply.usage == {**entry["usage"], "latency_ms": 812} and reply.reasoning == entry["reasoning"]


def test_a_cut_input_is_served_on_the_stream_as_it_was_sent():
    response = replay.response_of(
        {
            "text": "",
            "calls": [{"id": "t0", "name": "focus", "arguments": '{"stage": "m.a'}],
            "usage": {},
            "stop": "tool_use",
        }
    )
    (raw,) = [
        e["contentBlockDelta"]["delta"]["toolUse"]["input"]
        for e in replay.stream_of(response)
        if "toolUse" in e.get("contentBlockDelta", {}).get("delta", {})
    ]
    assert raw == '{"stage": "m.a'
