"""The host's agent on Bedrock through LangChain (adapters.bedrock_chat.agent_bounded), end to end: a streamed act over
a stub `client_for` that serves ConverseStream events. Each model call's client is made for it, bounded by what is left
of the act's cap, each retry's too; the text goes out as it arrives; no retry once text has gone out; a caller that
goes stops the act, and the stream is closed; and the host does not start on what would break the agent."""

import asyncio
import copy
import json
import sys
import threading
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402

from workflow_kernel.adapters.bedrock_chat import agent_bounded  # noqa: E402
from workflow_kernel.host import app as host_app  # noqa: E402
from workflow_kernel.host.acts import OPENERS, Host, disconnect_reason  # noqa: E402
from workflow_kernel.host.identity import Identity  # noqa: E402
from workflow_kernel.host.stream import stream  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

MODEL = "eu.anthropic.claude-sonnet-5-5"
CASE = "case-00000000-0000-4000-8000-0000000000b1"
ADMIN = Identity("sub-u1", "u1", frozenset({OPENERS}))
USAGE = {"inputTokens": 10, "outputTokens": 2, "cacheReadInputTokens": 0, "cacheWriteInputTokens": 0}


class Stream:
    """A ConverseStream body: its events (a callable among them runs as it is reached), closed or not."""

    def __init__(self, events, error=None):
        self.events, self.error, self.closed = events, error, False

    def __iter__(self):
        for event in self.events:
            if callable(event):
                event()
                continue
            yield copy.deepcopy(event)
        if self.error is not None:
            raise self.error

    def close(self):
        self.closed = True


class Runtime:
    """The bedrock-runtime client `client_for` makes: each call's bound recorded, each call served from the script."""

    def __init__(self, *script):
        self.script, self.bounds, self.requests, self.streams = list(script), [], [], []
        events = type("Events", (), {"register": staticmethod(lambda *args, **kwargs: None)})()
        self.meta = type("Meta", (), {"region_name": "eu-central-1", "events": events})()

    def client_for(self, seconds):
        self.bounds.append(seconds)
        return self

    def converse_stream(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        body = item if isinstance(item, Stream) else Stream(item)
        self.streams.append(body)
        return {"stream": body}


def delta(index, text):
    return {"contentBlockDelta": {"contentBlockIndex": index, "delta": {"text": text}}}


def step(*parts, calls=(), stop=None):
    """A step's events: its text in the parts given, then its tool calls (name, raw input string)."""
    out = [{"messageStart": {"role": "assistant"}}, *[delta(0, p) for p in parts]]
    for i, (name, raw) in enumerate(calls, start=1):
        start = {"toolUse": {"toolUseId": f"t{i}", "name": name}}
        out.append({"contentBlockStart": {"contentBlockIndex": i, "start": start}})
        out.append({"contentBlockDelta": {"contentBlockIndex": i, "delta": {"toolUse": {"input": raw}}}})
        out.append({"contentBlockStop": {"contentBlockIndex": i}})
    out.append({"messageStop": {"stopReason": stop or ("tool_use" if calls else "end_turn")}})
    return out + [{"metadata": {"usage": dict(USAGE), "metrics": {"latencyMs": 50}}}]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def host(runtime, stores, clock=None):
    return Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=lambda: agent_bounded(runtime.client_for, MODEL, region="eu-central-1"),
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
        monotonic=clock or Clock(),
    )


def opened(h):
    for act in ({"act": "open", "methods": ["m"]}, {"act": "bind", "member": "u1", "role": "user"}):
        assert h.handle(ADMIN, {**act, "case": CASE})["ok"]


def post():
    return {"act": "post", "text": "Please settle d.", "case": CASE}


def events_of(h, *, close_after=None):
    """The streamed act's events; with `close_after`, the caller goes once that many have been read."""

    async def read():
        got, events = [], stream(h, ADMIN, post())
        async for event in events:
            got.append(event)
            if close_after is not None and len(got) == close_after:
                await events.aclose()
                break
        return got

    return asyncio.run(read())


@pytest.fixture
def slept(monkeypatch):
    import langchain.agents.middleware.model_retry as model_retry

    waits = []
    monkeypatch.setattr(model_retry.time, "sleep", waits.append)
    return waits


def test_a_streamed_act_on_bedrock_sends_each_delta_as_it_arrives_and_ends_in_its_reply():
    runtime, stores = Runtime(step("Let me ", "look.", calls=[("focus", '{"stage": "m.a"}')]), step("Do", "ne.")), {}
    h = host(runtime, stores)
    opened(h)
    events = events_of(h)
    assert [(e["type"], e.get("delta")) for e in events] == [
        ("text", "Let me "),
        ("text", "look."),
        ("step", None),
        ("text", "Do"),
        ("text", "ne."),
        ("step", None),
        ("done", None),
    ]
    done = events[-1]
    assert done["ok"] and done["reply"] == "Done." and done["reply_step"] == 2 and done["usage"]["input"] == 20
    assert runtime.bounds == [720.0, 720.0]  # each call's client made for it, bounded by what is left of the cap


def test_each_model_call_and_each_retry_gets_a_client_bounded_by_what_is_left(monkeypatch):
    import langchain.agents.middleware.model_retry as model_retry

    clock, slept_for = Clock(), []

    def wait(seconds):  # the retry's wait passes on the act's clock
        slept_for.append(seconds)
        clock.now += seconds

    monkeypatch.setattr(model_retry.time, "sleep", wait)
    throttle = ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow"}}, "ConverseStream")
    runtime, stores = Runtime(throttle, throttle, step("ok")), {}
    h = host(runtime, stores, clock)
    opened(h)
    assert h.handle(ADMIN, post())["reply"] == "ok"
    assert slept_for == [1.0, 2.0] and runtime.bounds == [720.0, 719.0, 717.0]  # each attempt bounded again


def test_a_throttle_after_text_has_gone_out_ends_the_act_in_an_error_after_one_call(slept):
    throttle = ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow"}}, "ConverseStream")
    runtime, stores = Runtime(Stream([{"messageStart": {"role": "assistant"}}, delta(0, "partial")], throttle)), {}
    h = host(runtime, stores)
    opened(h)
    events = events_of(h)
    assert [(e["type"], e.get("delta")) for e in events] == [("text", "partial"), ("error", None)]
    assert len(runtime.requests) == 1 and slept == []


def test_a_caller_that_goes_mid_stream_stops_the_act_at_the_next_delta_and_the_stream_is_closed():
    gone = threading.Event()
    body = Stream([{"messageStart": {"role": "assistant"}}, delta(0, "first"), lambda: gone.wait(5), delta(0, "never")])
    runtime, stores = Runtime(body, step("never")), {}
    h = host(runtime, stores)
    opened(h)
    answers = []
    original = h.handle

    def handle(*args, **kwargs):
        answers.append(original(*args, **kwargs))
        return answers[-1]

    h.handle = handle
    workers = []
    events = []

    async def read():
        source = stream(h, ADMIN, post(), started=workers.append)
        async for event in source:
            events.append(event)
            break
        await source.aclose()
        gone.set()

    asyncio.run(read())
    workers[0].join(timeout=5)
    assert not workers[0].is_alive() and events == [{"type": "text", "step": 1, "delta": "first"}]
    assert answers[0]["cut"] is True and disconnect_reason() in answers[0]["reasons"]
    assert len(runtime.requests) == 1 and body.closed


def test_an_empty_tool_input_reaches_the_engine_as_an_empty_object_and_a_redacted_block_goes_back_unchanged():
    redacted = {"reasoningContent": {"redactedContent": b"\x00opaque"}}
    first = [{"messageStart": {"role": "assistant"}}]
    first.append(
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"reasoningContent": redacted["reasoningContent"]}}}
    )
    first += step(calls=[("read", "")])[1:]
    runtime, stores = Runtime(first, step("done")), {}
    h = host(runtime, stores)
    opened(h)
    answer = h.handle(ADMIN, post())
    assert answer["reply"] == "done"
    assistant = runtime.requests[1]["messages"][1]
    assert assistant["content"][0] == redacted and assistant["content"][1]["toolUse"]["input"] == {}
    (result,) = [b for b in runtime.requests[1]["messages"][2]["content"] if "toolResult" in b]
    assert result["toolResult"]["status"] == "error"  # the engine's answer to `read` with no message: a refusal


@pytest.mark.parametrize(
    "variable, value, reason",
    [
        ("LANGCHAIN_TRACING", "1", "LANGCHAIN_TRACING is set"),
        ("LANGSMITH_TRACING", "true", "LANGSMITH_TRACING is set"),
        (
            "WORKFLOW_KERNEL_MODEL",
            "arn:aws:bedrock:eu-central-1:" + "1" * 12 + ":application-inference-profile/x",
            "ARN",
        ),
    ],
)
def test_the_host_does_not_start_on_what_would_break_or_trace_the_agent(monkeypatch, variable, value, reason):
    for name in host_app.REQUIRED:
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("WORKFLOW_KERNEL_MODEL", MODEL)
    monkeypatch.setenv(variable, value)
    monkeypatch.setattr(host_app, "app_for", lambda settings: (_ for _ in ()).throw(AssertionError("built")))
    with pytest.raises(SystemExit, match=reason):
        host_app.main()


def test_a_tool_call_streamed_in_parts_reaches_the_engine_as_one_input():
    parts = step(calls=[("focus", '{"stage": "m.a"}')])
    index = next(i for i, e in enumerate(parts) if "toolUse" in e.get("contentBlockDelta", {}).get("delta", {}))
    raw = parts[index]["contentBlockDelta"]["delta"]["toolUse"]["input"]
    split = [json.loads(json.dumps(parts[index])) for _ in range(2)]
    split[0]["contentBlockDelta"]["delta"]["toolUse"]["input"] = raw[:7]
    split[1]["contentBlockDelta"]["delta"]["toolUse"]["input"] = raw[7:]
    runtime, stores = Runtime(parts[:index] + split + parts[index + 1 :], step("done")), {}
    h = host(runtime, stores)
    opened(h)
    answer = h.handle(ADMIN, post())
    assert answer["reply"] == "done" and any(e["kind"] == "focus.changed" for e in answer["events"])


def test_the_built_hosts_agent_is_bedrock_on_langchain_and_makes_a_client_only_for_a_bounded_call(tmp_path):
    from test_build import Sessions, settings

    sessions = Sessions()
    built, _ = host_app.build(settings(tmp_path), sessions=sessions)
    chat = built.agent()
    assert chat.kind == "bedrock" and chat.model.model_id == "provider.model-v1"
    assert "bedrock-runtime" not in sessions.clients  # the act's session, and no client until a call is bounded
    model = chat.bound(chat.model, 300.0)
    assert sessions.clients[-1] == "bedrock-runtime" and model.model_id == "provider.model-v1"
    assert not model.additional_model_request_fields  # the host sends no reasoning fields


def test_a_retry_with_nothing_left_of_the_cap_is_the_cap(monkeypatch):
    import langchain.agents.middleware.model_retry as model_retry

    clock = Clock()
    monkeypatch.setattr(model_retry.time, "sleep", lambda seconds: setattr(clock, "now", clock.now + 400))
    throttle = ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow"}}, "ConverseStream")
    runtime, stores = Runtime(throttle, throttle, step("never")), {}
    h = host(runtime, stores, clock)
    opened(h)
    answer = h.handle(ADMIN, post())
    assert answer["cut"] is True and runtime.bounds == [720.0, 320.0]  # a third attempt, at -80 s, never starts


def test_a_port_that_bounds_its_timeouts_gets_each_call_bounded_on_the_hosts_path():
    from workflow_kernel.adapters.scripted import say

    bounds = []

    class Bounded:
        def with_timeout(self, seconds):
            bounds.append(seconds)
            return self

        def step(self, request):
            return say("ok")

    stores = {}
    h = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=Bounded,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
        monotonic=Clock(),
    )
    opened(h)
    assert h.handle(ADMIN, post())["reply"] == "ok" and bounds == [720.0]


def test_a_caller_that_goes_while_a_tool_call_runs_stops_the_act_before_the_next_step(monkeypatch):
    from workflow_kernel.adapters.scripted import Scripted, call, say
    from workflow_kernel.host.stream import Live
    from workflow_kernel.kernel.engine import Engine

    live, act = Live(), Engine.act

    def acting(self, action, args):
        if action == "focus":
            live.cancelled.set()  # the caller goes after the step's end was sent, while its call runs
        return act(self, action, args)

    agent = Scripted([call(("focus", {"stage": "m.a"})), say("never")])
    stores = {}
    h = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=lambda: agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
        monotonic=Clock(),
    )
    opened(h)
    monkeypatch.setattr(Engine, "act", acting)
    answer = h.handle(ADMIN, post(), live=live)
    assert answer["cut"] is True and disconnect_reason() in answer["reasons"]
    assert len(agent.requests) == 1  # the next step never started
