"""The agent's model on Bedrock through LangChain (adapters.bedrock_chat) against a fake ConverseStream client: no live
call is ever made here. Retries patch `langchain.agents.middleware.model_retry.time.sleep`, the retry's own wait."""

import copy
import json
import logging
import sys
from pathlib import Path

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, EventStreamError, ReadTimeoutError

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))

from helpers import engine_with_case  # noqa: E402

from workflow_kernel.adapters import bedrock_chat  # noqa: E402
from workflow_kernel.adapters.bedrock import BedrockModel, ModelAccessError, ProviderError, from_converse  # noqa: E402
from workflow_kernel.kernel import envelope  # noqa: E402
from workflow_kernel.kernel.turns import run_turn  # noqa: E402

MODEL = "eu.anthropic.claude-sonnet-5-5"
USAGE = {"inputTokens": 100, "outputTokens": 20, "cacheReadInputTokens": 70, "cacheWriteInputTokens": 30}


class Stream:
    """A ConverseStream body: its events, then what it raises (if anything); closed or not."""

    def __init__(self, events, error=None):
        self.events, self.error, self.closed = list(events), error, False

    def __iter__(self):
        yield from copy.deepcopy(self.events)
        if self.error is not None:
            raise self.error

    def close(self):
        self.closed = True


class FakeRuntime:
    """A bedrock-runtime client serving scripted ConverseStream (and Converse) replies; an exception in the script is
    raised by the call itself."""

    def __init__(self, *script, replies=()):
        self.script, self.replies, self.requests, self.streams = list(script), list(replies), [], []
        events = type("Events", (), {"register": staticmethod(lambda *args, **kwargs: None)})()
        self.meta = type("Meta", (), {"region_name": "eu-central-1", "events": events})()

    def converse_stream(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        stream = item if isinstance(item, Stream) else Stream(item)
        self.streams.append(stream)
        return {"stream": stream}

    def converse(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return copy.deepcopy(self.replies.pop(0))


def events_of(content, stop="end_turn", usage=None, latency=120):
    """Converse's content blocks as the ConverseStream events that give them."""
    out = [{"messageStart": {"role": "assistant"}}]
    for i, block in enumerate(content):
        if "reasoningContent" in block:
            reasoning = block["reasoningContent"]
            if "redactedContent" in reasoning:
                out.append(_delta(i, {"reasoningContent": {"redactedContent": reasoning["redactedContent"]}}))
            else:
                text = reasoning.get("reasoningText", {})
                if "text" in text:
                    out.append(_delta(i, {"reasoningContent": {"text": text["text"]}}))
                if "signature" in text:
                    out.append(_delta(i, {"reasoningContent": {"signature": text["signature"]}}))
        elif "text" in block:
            out.append(_delta(i, {"text": block["text"]}))
        else:
            use = block["toolUse"]
            start = {"toolUse": {"toolUseId": use["toolUseId"], "name": use["name"]}}
            out.append({"contentBlockStart": {"contentBlockIndex": i, "start": start}})
            raw = use["input"] if isinstance(use["input"], str) else json.dumps(use["input"])
            out.append(_delta(i, {"toolUse": {"input": raw}}))
        out.append({"contentBlockStop": {"contentBlockIndex": i}})
    out.append({"messageStop": {"stopReason": stop}})
    return out + [{"metadata": {"usage": dict(usage or USAGE), "metrics": {"latencyMs": latency}}}]


def _delta(index, delta):
    return {"contentBlockDelta": {"contentBlockIndex": index, "delta": delta}}


def said(text):
    return events_of([{"text": text}])


def calling(*calls, text=""):
    content = [{"text": text}] if text else []
    content += [{"toolUse": {"toolUseId": f"t{i}", "name": n, "input": a}} for i, (n, a) in enumerate(calls)]
    return events_of(content, stop="tool_use")


def throttled(code="ThrottlingException"):
    return ClientError({"Error": {"Code": code, "Message": "Rate exceeded"}}, "ConverseStream")


def started():
    engine = engine_with_case()
    return engine, engine.post("u1", "go on").value


def turn(client, *, model=MODEL, sink=None, **extra):
    """One turn on the Bedrock chat agent over `client`; its infrastructure events in `events`."""
    events = []
    chat = bedrock_chat.chat_agent(client, model, region="eu-central-1", events=events.append, **extra)
    if sink is not None:
        chat.extra["sink"] = sink
    engine, message = started()
    return engine, events, lambda: run_turn(engine, chat, message)


@pytest.fixture
def slept(monkeypatch):
    import langchain.agents.middleware.model_retry as model_retry

    waits = []
    monkeypatch.setattr(model_retry.time, "sleep", waits.append)
    return waits


# --------------------------------------------------------------------------- the request


def test_each_step_is_one_converse_stream_with_the_kernels_tools_and_system_and_four_cache_points():
    client = FakeRuntime(calling(("focus", {"stage": "m.a"})), said("done"))
    engine, _, run = turn(client)
    result = run()
    assert result.reply == "done" and len(client.requests) == 2
    first = client.requests[0]
    assert first["modelId"] == MODEL and first["inferenceConfig"] == {"maxTokens": 16384}
    assert "temperature" not in json.dumps(first)
    marks = ["POINT" if "cachePoint" in b else "text" for b in first["system"]]
    assert marks == ["text", "text", "POINT", "text", "POINT"]  # the kernel's two, after the map and the stage
    specs = envelope.tools(engine.case)
    tools = first["toolConfig"]["tools"]
    assert [t["toolSpec"] for t in tools[:-1]] == [
        {"name": s.name, "description": s.description, "inputSchema": {"json": s.schema}} for s in specs
    ]
    assert "cachePoint" in tools[-1] and "cachePoint" in first["messages"][-1]["content"][-1]  # the middleware's two


def test_the_evaluations_reasoning_is_sent_and_the_hosts_model_sends_none():
    reasoning = {"thinking": {"type": "adaptive"}}
    client = FakeRuntime(said("done"))
    _, _, run = turn(client, additional=reasoning)
    run()
    assert client.requests[0]["additionalModelRequestFields"] == reasoning
    made = []
    host = bedrock_chat.agent_bounded(
        lambda seconds: made.append(seconds) or FakeRuntime(), MODEL, region="eu-central-1"
    )
    model = host.bound(host.model, 300.0)
    assert made == [300.0] and not model.additional_model_request_fields


# --------------------------------------------------------------------------- retries, as today


def test_a_throttle_is_retried_four_times_waiting_1_2_4_and_8_seconds_each_recorded(slept):
    client = FakeRuntime(*[throttled()] * 4, said("done"))
    _, events, run = turn(client)
    assert run().reply == "done" and len(client.requests) == 5 and slept == [1.0, 2.0, 4.0, 8.0]
    assert [(e["event"], e["code"], e["attempt"], e["wait"]) for e in events] == [
        ("retry", "ThrottlingException", n, 2 ** (n - 1)) for n in (1, 2, 3, 4)
    ]
    assert {e["model"] for e in events} == {MODEL}


def test_a_fifth_throttle_is_the_steps_failure_after_five_attempts(slept):
    client = FakeRuntime(*[throttled()] * 6)
    _, events, run = turn(client)
    with pytest.raises(ProviderError) as info:
        run()
    assert info.value.code == "ThrottlingException" and len(client.requests) == 5 and len(slept) == 4
    assert [(e["event"], e["attempt"]) for e in events][-1] == ("failure", 5)


def test_each_steps_attempts_are_counted_from_its_first(slept):
    client = FakeRuntime(throttled(), calling(("focus", {"stage": "m.a"})), throttled(), said("done"))
    _, events, run = turn(client)
    assert run().reply == "done"
    assert [(e["event"], e["attempt"]) for e in events] == [("retry", 1), ("retry", 1)]


def test_a_throttle_inside_the_event_stream_with_a_lowercase_code_is_retried(slept):
    error = EventStreamError({"Error": {"Code": "throttlingException", "Message": "slow down"}}, "ConverseStream")
    client = FakeRuntime(Stream([{"messageStart": {"role": "assistant"}}], error), said("done"))
    _, events, run = turn(client)
    assert run().reply == "done" and len(client.requests) == 2 and slept == [1.0]
    assert [(e["event"], e["code"]) for e in events] == [("retry", "throttlingException")]


def test_a_timeout_is_never_retried_and_is_one_timeout_event(slept):
    client = FakeRuntime(ReadTimeoutError(endpoint_url="https://bedrock-runtime"), said("never"))
    _, events, run = turn(client)
    with pytest.raises(ProviderError) as info:
        run()
    assert info.value.code == "ReadTimeoutError" and len(client.requests) == 1 and slept == []
    assert [(e["event"], e["attempt"]) for e in events] == [("timeout", 1)]


def test_the_agent_retries_no_connection_failure(slept):
    client = FakeRuntime(EndpointConnectionError(endpoint_url="https://bedrock-runtime"), said("never"))
    _, events, run = turn(client)
    with pytest.raises(ProviderError) as info:
        run()
    assert info.value.code == "EndpointConnectionError" and len(client.requests) == 1 and slept == []
    assert [e["event"] for e in events] == ["failure"]


def test_a_throttle_after_text_has_gone_out_is_never_retried(slept):
    sent = []
    client = FakeRuntime(Stream([_delta(0, {"text": "partial"})], throttled()), said("never"))
    _, events, run = turn(client, sink=sent.append)
    with pytest.raises(ProviderError) as info:
        run()
    assert info.value.code == "ThrottlingException" and len(client.requests) == 1 and slept == []
    assert sent == ["partial"] and [(e["event"], e["attempt"]) for e in events] == [("failure", 1)]


def test_what_the_sink_raises_passes_through_unchanged_with_no_event_and_no_retry(slept):
    class Gone(Exception):
        pass

    def sink(text):
        raise Gone(text)

    client = FakeRuntime(said("first"), said("never"))
    _, events, run = turn(client, sink=sink)
    with pytest.raises(Gone):
        run()
    assert len(client.requests) == 1 and events == [] and slept == []


def test_a_sinks_exception_that_looks_like_a_providers_is_still_raised_unchanged(slept):
    def sink(text):
        raise BrokenPipeError("the caller's socket")  # a ConnectionError, as a gone caller's write may raise

    client = FakeRuntime(said("first"), said("never"))
    _, events, run = turn(client, sink=sink)
    with pytest.raises(BrokenPipeError):
        run()
    assert len(client.requests) == 1 and events == [] and slept == []


def test_a_global_llm_cache_serves_no_bedrock_step():
    from langchain_core.caches import InMemoryCache
    from langchain_core.globals import set_llm_cache
    from langchain_core.messages import HumanMessage

    client = FakeRuntime(said("same"), said("same"))
    model = bedrock_chat.chat_model(client, MODEL, region="eu-central-1")
    set_llm_cache(InMemoryCache())
    try:
        for _ in range(2):  # the same request twice
            model.invoke([HumanMessage("q")])
    finally:
        set_llm_cache(None)
    assert len(client.requests) == 2


def test_a_pass_through_type_is_raised_unchanged_even_when_it_is_a_connection_error(slept):
    class Disconnected(ConnectionError):
        pass

    client = FakeRuntime(Disconnected(), said("never"))
    _, events, run = turn(client, passthrough=(Disconnected,))
    with pytest.raises(Disconnected):
        run()
    assert len(client.requests) == 1 and events == []


# --------------------------------------------------------------------------- what becomes a provider error


def test_an_access_error_is_a_model_access_error():
    denied = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no access"}}, "ConverseStream")
    _, events, run = turn(FakeRuntime(denied))
    with pytest.raises(ModelAccessError):
        run()
    assert [e["event"] for e in events] == ["failure"]


def test_a_stream_that_ends_without_message_stop_is_a_provider_failure():
    cut = [e for e in said("half") if "messageStop" not in e and "metadata" not in e]
    _, events, run = turn(FakeRuntime(cut))
    with pytest.raises(ProviderError):
        run()
    assert [e["event"] for e in events] == ["failure"]


def test_a_fault_that_is_no_providers_failure_propagates_unchanged():
    client = FakeRuntime(said("never"))
    _, events, run = turn(client, model="eu.example.no-cache-model")
    with pytest.raises(ValueError, match="Prompt caching is only supported") as info:
        run()  # the caching middleware refuses a model it can't cache: loudly, never silently uncached
    assert not isinstance(info.value, ProviderError) and client.requests == [] and events == []


# --------------------------------------------------------------------------- building, the manifest, the log


def test_building_the_hosts_agent_makes_no_client_and_its_build_time_client_fails_closed(monkeypatch):
    import boto3

    def no_client(*args, **kwargs):
        raise AssertionError("a client was made at build time")

    monkeypatch.setattr(boto3, "client", no_client)
    monkeypatch.setattr(boto3.session.Session, "client", no_client)
    made = []
    host = bedrock_chat.agent_bounded(lambda seconds: made.append(seconds), MODEL, region="eu-central-1")
    assert made == [] and host.kind == "bedrock" and host.bound is not None
    with pytest.raises(RuntimeError, match="no client is bound"):
        host.model.client.converse_stream(modelId=MODEL)
    with pytest.raises(RuntimeError, match="no client is bound"):
        host.model.bedrock_client.get_inference_profile(inferenceProfileIdentifier=MODEL)


def test_an_application_inference_profile_arn_is_refused_with_its_reason():
    arn = "arn:aws:bedrock:eu-central-1:" + "1" * 12 + ":application-inference-profile/abc"
    assert "application inference profile" in bedrock_chat.refusal(arn) and bedrock_chat.refusal(MODEL) is None
    with pytest.raises(ValueError, match="application inference profile"):
        bedrock_chat.chat_model(FakeRuntime(), arn)


def test_the_manifest_entry_is_computed_without_building_anything(monkeypatch):
    monkeypatch.setattr(bedrock_chat, "init_chat_model", lambda *a, **k: (_ for _ in ()).throw(AssertionError("built")))
    reasoning = {"thinking": {"type": "adaptive"}}
    assert bedrock_chat.parameters(MODEL, {"max_tokens": 8000, "additional": reasoning}) == {
        "model": MODEL,
        "max_tokens": 8000,
        "cache_points": 2,
        "cache_middleware": {"ttl": "5m"},
        "additional": reasoning,
    }
    assert bedrock_chat.parameters(MODEL, {})["max_tokens"] == 16384


def test_langchain_aws_logs_nothing_below_warning_and_its_debug_handler_is_removed(monkeypatch):
    import langchain_aws

    logger = logging.getLogger("langchain_aws")
    assert logger.level == logging.WARNING and logger.handlers == []  # as the adapter's import left it
    monkeypatch.setenv("LANGCHAIN_AWS_DEBUG", "true")
    langchain_aws.setup_logging()
    assert logger.handlers and logger.level == logging.DEBUG
    bedrock_chat._pin_logger()
    assert logger.level == logging.WARNING and logger.handlers == []


# --------------------------------------------------------------------------- response parity, a synthetic corpus


def _signed(text, signature="sig"):
    return {"reasoningContent": {"reasoningText": {"text": text, "signature": signature}}}


CORPUS = {
    "signed": [_signed("weighing the stage"), {"text": "noted"}],
    "signed, empty text": [_signed(""), {"text": "noted"}],
    "redacted": [{"reasoningContent": {"redactedContent": b"\x00opaque"}}, {"text": "noted"}],
    "interleaved": [_signed("first"), {"text": "a"}, _signed("second", "sig2"), {"text": "b"}],
    "text, toolUse, text": [
        {"text": "before "},
        {"toolUse": {"toolUseId": "t1", "name": "focus", "input": {"stage": "m.a"}}},
        {"text": "after"},
    ],
    "two calls": [
        {"toolUse": {"toolUseId": "t1", "name": "focus", "input": {"stage": "m.a"}}},
        {"toolUse": {"toolUseId": "t2", "name": "read", "input": {}}},
    ],
}
#: Section 6, item 8: Claude signs every block. A block with `reasoningText: {}` is dropped as the reply is read; an
#: unsigned one is read as today, and dropped as the next request carries it back.
EMPTY = [{"reasoningContent": {"reasoningText": {}}}, {"text": "noted"}]
UNSIGNED = {"reasoningContent": {"reasoningText": {"text": "loose"}}}


def _usage(details):
    usage = dict(USAGE, totalTokens=220)
    if details:  # the write broken down by its time to live
        usage["cacheDetails"] = [{"ttl": "5m", "inputTokens": 30}]
    return usage


def _read_new(content, usage, latency, streaming):
    from langchain_core.messages import HumanMessage

    from workflow_kernel.kernel.agent.callbacks import RawInput
    from workflow_kernel.kernel.agent.replies import read

    response = {"output": {"message": {"role": "assistant", "content": copy.deepcopy(content)}}, "stopReason": "x"}
    response |= {"usage": usage, "metrics": {"latencyMs": latency}}
    stop = "tool_use" if any("toolUse" in b for b in content) else "end_turn"
    response["stopReason"] = stop
    client = FakeRuntime(Stream(events_of(content, stop, usage, latency)), replies=[response])
    model = bedrock_chat.chat_model(client, MODEL, region="eu-central-1")
    if not streaming:
        model = model.model_copy(update={"streaming": False})
    inputs = RawInput()
    message = model.invoke([HumanMessage("q")], config={"callbacks": [inputs]})
    return read(message, inputs.raw), response


def _today(response):
    return from_converse(response)


def _fields(reply):
    return {
        "text": reply.text,
        "calls": reply.calls,
        "usage": reply.usage,
        "stop": reply.stop,
        "reasoning": reply.reasoning,
        "thinking": reply.thinking,
    }


@pytest.mark.parametrize("details", [False, True], ids=["no cacheDetails", "cacheDetails"])
@pytest.mark.parametrize("streaming", [True, False], ids=["ConverseStream", "Converse"])
@pytest.mark.parametrize("case", list(CORPUS))
def test_each_synthetic_reply_reads_back_as_todays_adapter_reads_it(case, streaming, details):
    new, response = _read_new(CORPUS[case], _usage(details), 345, streaming)
    assert _fields(new) == _fields(_today(response))
    assert len(new.carried) == len(_today(response).carried)


@pytest.mark.parametrize("streaming", [True, False], ids=["ConverseStream", "Converse"])
def test_a_reasoning_block_with_empty_reasoning_text_is_the_one_difference_in_reading(streaming):
    new, response = _read_new(EMPTY, _usage(False), 345, streaming)
    today = _today(response)
    assert {k: v for k, v in _fields(new).items() if k != "reasoning"} == {
        k: v for k, v in _fields(today).items() if k != "reasoning"
    }
    assert (new.reasoning["blocks"], today.reasoning["blocks"], new.carried) == (0, 1, ())


@pytest.mark.parametrize("streaming", [True, False], ids=["ConverseStream", "Converse"])
def test_an_unsigned_reasoning_block_is_read_as_today(streaming):
    new, response = _read_new([UNSIGNED, {"text": "noted"}], _usage(False), 345, streaming)
    assert _fields(new) == _fields(_today(response))


@pytest.mark.parametrize(
    "block",
    [_signed("weighing", "sig-1"), {"reasoningContent": {"redactedContent": b"\x00opaque"}}],
    ids=["signed", "redacted"],
)
def test_reasoning_is_carried_back_in_the_next_request_as_todays_adapter_sends_it(block):
    call = {"toolUse": {"toolUseId": "t0", "name": "focus", "input": {"stage": "m.a"}}}
    client = FakeRuntime(events_of([block, call], "tool_use"), said("done"))
    _, _, run = turn(client)
    run()
    assert client.requests[1]["messages"][1] == {"role": "assistant", "content": [block, call]}


def test_an_unsigned_reasoning_block_is_not_carried_back_the_one_difference_in_sending():
    call = {"toolUse": {"toolUseId": "t0", "name": "focus", "input": {"stage": "m.a"}}}
    client = FakeRuntime(events_of([UNSIGNED, call], "tool_use"), said("done"))
    _, _, run = turn(client)
    run()
    assert client.requests[1]["messages"][1] == {"role": "assistant", "content": [call]}  # today: [UNSIGNED, call]


def test_today_and_the_new_path_agree_on_a_streamed_turns_replies():
    """The same ConverseStream events through today's streaming adapter and through ChatBedrockConverse."""
    script = [calling(("focus", {"stage": "m.a"}), text="looking"), said("done")]
    sent_today, sent_new = [], []
    today = BedrockModel(FakeRuntime(*copy.deepcopy(script)), MODEL).streaming(sent_today.append)
    engine, message = started()
    expected = run_turn(engine, today, message)
    _, _, run = turn(FakeRuntime(*copy.deepcopy(script)), sink=sent_new.append)
    got = run()
    assert (got.reply, got.steps, [o.ok for o in got.outcomes]) == (
        expected.reply,
        expected.steps,
        [o.ok for o in expected.outcomes],
    )
    assert sent_new == sent_today == ["looking", "done"]


# --------------------------------------------------------------------------- a response langchain_aws can't read

UNREADABLE = {
    "a stream event of an unknown type": (
        [{"messageStart": {"role": "assistant"}}, {"weirdEvent": {}}, {"messageStop": {"stopReason": "end_turn"}}],
        ValueError,
        "_parse_stream_event",
    ),
    "a stream delta without its index": (
        [{"messageStart": {"role": "assistant"}}, {"contentBlockDelta": {"delta": {"text": "x"}}}],
        KeyError,
        "_parse_stream_event",
    ),
    "a stream's metadata without its usage": (
        [{"messageStart": {"role": "assistant"}}, _delta(0, {"text": "x"}), {"messageStop": {"stopReason": "end_turn"}}]
        + [{"metadata": {"metrics": {"latencyMs": 1}}}],
        KeyError,
        "_extract_usage_metadata",
    ),
    "a stream delta of an unknown block type": (
        [
            {"messageStart": {"role": "assistant"}},
            _delta(0, {"weird": "x"}),
            {"messageStop": {"stopReason": "end_turn"}},
        ],
        ValueError,
        "_bedrock_to_lc",
    ),
    "a stream event that is no map": (
        [{"messageStart": {"role": "assistant"}}, "no map"],
        AttributeError,
        "_parse_stream_event",
    ),
    "a stream's usage counted in strings": (
        [{"messageStart": {"role": "assistant"}}, _delta(0, {"text": "x"}), {"messageStop": {"stopReason": "end_turn"}}]
        + [{"metadata": {"usage": {"inputTokens": "1", "outputTokens": "2", "totalTokens": "3"}}}],
        TypeError,
        "_extract_usage_metadata",
    ),
}


def _raised_in(error):
    trace, names = error.__traceback__, []
    while trace is not None:
        names.append((trace.tb_frame.f_globals.get("__name__"), trace.tb_frame.f_code.co_name))
        trace = trace.tb_next
    return names


@pytest.mark.parametrize("case", list(UNREADABLE))
def test_langchain_aws_raises_a_response_it_cannot_read_from_its_two_readers(case):
    """The contract the classification rests on, pinned: an upgrade that moves these raises fails here."""
    from langchain_core.messages import HumanMessage

    events, kind, innermost = UNREADABLE[case]
    model = bedrock_chat.chat_model(FakeRuntime(events), MODEL, region="eu-central-1")
    with pytest.raises(kind) as info:
        model.invoke([HumanMessage("q")])
    frames = _raised_in(info.value)
    assert frames[-1] == (bedrock_chat.PARSING_MODULE, innermost)
    assert any(f == (bedrock_chat.PARSING_MODULE, p) for f in frames for p in bedrock_chat.PARSERS)
    assert bedrock_chat.unreadable(info.value)


def test_a_converse_reply_missing_its_output_is_raised_from_the_converse_reader():
    from langchain_core.messages import HumanMessage

    model = bedrock_chat.chat_model(FakeRuntime(replies=[{"stopReason": "end_turn", "usage": USAGE}]), MODEL)
    model = model.model_copy(update={"streaming": False})
    with pytest.raises(ValueError, match="No 'output' key") as info:
        model.invoke([HumanMessage("q")])
    assert _raised_in(info.value)[-1] == (bedrock_chat.PARSING_MODULE, "_parse_response")
    assert bedrock_chat.unreadable(info.value)


def test_a_request_langchain_aws_cannot_convert_is_no_provider_failure():
    from langchain_core.messages import HumanMessage

    model = bedrock_chat.chat_model(FakeRuntime(), MODEL, region="eu-central-1")
    with pytest.raises(ValueError) as info:
        model.invoke([HumanMessage(content=[{"type": "no-such-block"}])])
    assert _raised_in(info.value)[-1] == (bedrock_chat.PARSING_MODULE, "_lc_content_to_bedrock")
    assert not bedrock_chat.unreadable(info.value) and not bedrock_chat.provider(info.value)


@pytest.mark.parametrize("case", list(UNREADABLE))
def test_a_response_langchain_aws_cannot_read_is_a_provider_failure_with_its_event(case, slept):
    events, kind, _ = UNREADABLE[case]
    client = FakeRuntime(events, said("never"))
    _, recorded_events, run = turn(client)
    with pytest.raises(ProviderError) as info:
        run()
    assert info.value.code == kind.__name__ and len(client.requests) == 1 and slept == []  # never retried
    assert [(e["event"], e["code"], e["attempt"]) for e in recorded_events] == [("failure", kind.__name__, 1)]


def test_a_kernel_key_error_during_a_model_call_still_propagates_unchanged(monkeypatch):
    from workflow_kernel.kernel.agent.callbacks import RawInput

    def broken(self, token, *, chunk=None, **kwargs):
        raise KeyError("the kernel's own")

    monkeypatch.setattr(RawInput, "on_llm_new_token", broken)
    _, recorded_events, run = turn(FakeRuntime(said("x")))
    with pytest.raises(KeyError, match="the kernel's own") as info:
        run()
    assert not isinstance(info.value, ProviderError) and recorded_events == []


def test_an_error_raised_outside_the_two_readers_is_no_provider_failure_whatever_its_type():
    """The frame is the boundary: the same AttributeError a reader raises for an event that is no map is, raised in
    langchain_aws's stream loop itself (a messageStop that is no map), no provider failure."""
    from langchain_core.messages import HumanMessage

    model = bedrock_chat.chat_model(FakeRuntime([{"messageStart": {"role": "assistant"}}, {"messageStop": []}]), MODEL)
    with pytest.raises(AttributeError) as info:
        model.invoke([HumanMessage("q")])
    frames = _raised_in(info.value)
    assert frames[-1] == (bedrock_chat.PARSING_MODULE, "_stream")
    assert not any(name in bedrock_chat.PARSERS for _, name in frames)
    assert not bedrock_chat.unreadable(info.value) and not bedrock_chat.provider(info.value)
