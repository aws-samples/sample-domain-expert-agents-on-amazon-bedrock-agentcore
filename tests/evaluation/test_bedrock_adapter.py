"""The Bedrock Converse adapter against a fake client: no live call is ever made here."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from registers import register as placeholder_register  # noqa: E402
from registers import trap

from workflow_kernel.adapters.bedrock import BedrockModel, ModelAccessError, ProviderError, from_converse, to_converse
from workflow_kernel.kernel import envelope
from workflow_kernel.kernel.case import Case
from workflow_kernel.kernel.conversation import ModelRequest, ToolCall, ToolResult, Turn


def validate_converse(kwargs):
    """The request-shape rules Converse enforces before any model runs (docs/development/engineering-notes.md)."""
    problems = []
    tools = kwargs.get("toolConfig", {}).get("tools") if "toolConfig" in kwargs else None
    if tools is not None and len(tools) < 1:
        problems.append("toolConfig.tools: valid min length: 1")
    names = [t["toolSpec"]["name"] for t in tools or []]
    if any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", n) for n in names) or len(names) != len(set(names)):
        problems.append("toolConfig.tools.toolSpec.name: [a-zA-Z0-9_-]+, at most 64 characters, unique")
    messages = kwargs.get("messages", [])
    if any("toolUse" in b or "toolResult" in b for m in messages for b in m["content"]) and "toolConfig" not in kwargs:
        problems.append("toolConfig is required when messages hold toolUse or toolResult")
    if not messages or messages[0]["role"] != "user":
        problems.append("the conversation starts with a user message")
    if any(a["role"] == b["role"] for a, b in zip(messages, messages[1:])):
        problems.append("roles alternate")
    texts = [b["text"] for b in kwargs.get("system", []) if "text" in b]
    for m in messages:
        for block in m["content"]:
            if "text" in block:
                texts.append(block["text"])
            if "toolResult" in block:
                texts += [c["text"] for c in block["toolResult"]["content"] if "text" in c]
    if any(not t.strip() for t in texts):
        problems.append("a text block is empty or whitespace-only")
    return problems


class ParamValidationError(Exception):
    pass


class FakeClient:
    """Accepts only requests Converse would accept, so the suite catches request-shape bugs."""

    def __init__(self, response=None, error=None):
        self.requests = []
        self.response = response or {
            "output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
            "usage": {"inputTokens": 10, "outputTokens": 2, "cacheReadInputTokens": 7, "cacheWriteInputTokens": 3},
            "metrics": {"latencyMs": 120},
            "stopReason": "end_turn",
        }
        self.error = error

    def converse(self, **kwargs):
        self.requests.append(kwargs)
        problems = validate_converse(kwargs)
        if problems:
            raise ParamValidationError("Parameter validation failed: " + "; ".join(problems))
        if self.error:
            raise self.error
        return self.response


def request(*turns):
    base = envelope.request(Case(), speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    return ModelRequest(base.system, base.tools, base.messages + tuple(turns))


def test_operation_tool_names_pass_converse_validation_when_long_or_colliding():
    sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
    from helpers import engine_with_case, example

    doc = example()
    doc["integrations"]["s"]["read"] = ["find", "x__y", "o" * 70]
    doc["integrations"]["s__x"] = {"system": "s", "read": ["y"]}
    doc["stages"]["b"]["integrations"] = ["k", "s", "s__x"]
    engine = engine_with_case(doc=doc)
    built = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    assert validate_converse(to_converse(built, "m-1", max_tokens=4096, cache=True)) == []
    clashing = ModelRequest(built.system, built.tools + built.tools[-1:], built.messages)
    assert validate_converse(to_converse(clashing, "m-1", max_tokens=4096, cache=True))  # the fake enforces it


def test_the_request_has_two_cache_points_after_the_map_and_the_active_stage_and_no_temperature():
    kwargs = to_converse(request(), "m-1", max_tokens=4096, cache=True)
    system = kwargs["system"]
    assert [list(b)[0] for b in system] == ["text", "text", "cachePoint", "text", "cachePoint"]
    assert kwargs["inferenceConfig"] == {"maxTokens": 4096}
    assert "temperature" not in str(kwargs)
    assert [t["toolSpec"]["name"] for t in kwargs["toolConfig"]["tools"]][0] == "establish"


def test_tool_results_travel_inside_a_user_message_and_roles_alternate():
    call = ToolCall("t0", "focus", {"stage": "m.a"})
    kwargs = to_converse(
        request(Turn("assistant", "", (call,)), Turn("user", results=(ToolResult("t0", False, "no"),))),
        "m-1",
        max_tokens=4096,
        cache=False,
    )
    roles = [m["role"] for m in kwargs["messages"]]
    assert roles == ["user", "assistant", "user"]
    assert kwargs["messages"][1]["content"] == [
        {"toolUse": {"toolUseId": "t0", "name": "focus", "input": {"stage": "m.a"}}}
    ]
    assert kwargs["messages"][2]["content"][0]["toolResult"]["status"] == "error"
    with pytest.raises(ValueError):
        to_converse(request(Turn("user", "again")), "m-1", max_tokens=1, cache=False)


def test_the_reply_carries_text_tool_calls_and_four_usage_components():
    reply = from_converse(
        {
            "output": {
                "message": {
                    "content": [{"text": "a"}, {"toolUse": {"toolUseId": "x1", "name": "ask", "input": {"owner": "r"}}}]
                }
            },
            "usage": {"inputTokens": 5, "outputTokens": 6, "cacheReadInputTokens": 7, "cacheWriteInputTokens": 8},
        }
    )
    assert reply.text == "a" and reply.calls == (ToolCall("x1", "ask", {"owner": "r"}),)
    assert {k: reply.usage[k] for k in ("input", "output", "cache_read", "cache_write")} == {
        "input": 5,
        "output": 6,
        "cache_read": 7,
        "cache_write": 8,
    }


def test_the_reply_carries_its_stop_reason_and_what_reasoning_came_back():
    reply = from_converse(
        {
            "output": {
                "message": {
                    "content": [
                        {"reasoningContent": {"reasoningText": {"text": "abcd", "signature": "sig"}}},
                        {"reasoningContent": {"redactedContent": b"xx"}},
                        {"toolUse": {"toolUseId": "x1", "name": "ask", "input": {"owner": "r"}}},
                    ]
                }
            },
            "usage": {"inputTokens": 5, "outputTokens": 4096},
            "stopReason": "max_tokens",
        }
    )
    assert (reply.text, reply.stop) == ("", "max_tokens") and len(reply.calls) == 1
    assert reply.reasoning == {"blocks": 2, "chars": 4, "signed": 1, "redacted": 1}
    plain = from_converse({"output": {"message": {"content": [{"text": "a"}]}}, "stopReason": "end_turn"})
    assert (plain.stop, plain.reasoning) == ("end_turn", {"blocks": 0, "chars": 0, "signed": 0, "redacted": 0})


def test_a_model_step_goes_through_the_client():
    client = FakeClient()
    model = BedrockModel(client, "eu.example", max_tokens=4096)
    reply = model.step(request())
    assert reply.text == "ok" and client.requests[0]["modelId"] == "eu.example"
    assert model.parameters() == {"model": "eu.example", "max_tokens": 4096, "cache_points": 2}


def test_an_access_error_is_reported_as_an_approval_matter_and_other_errors_as_provider_errors():
    class ClientError(Exception):
        def __init__(self, code, message):
            super().__init__(message)
            self.response = {"Error": {"Code": code, "Message": message}}

    access = BedrockModel(
        FakeClient(error=ClientError("AccessDeniedException", "You don't have access to the model")), "eu.example"
    )
    with pytest.raises(ModelAccessError):
        access.step(request())
    throttled = BedrockModel(
        FakeClient(error=ClientError("ThrottlingException", "slow down")), "eu.example", sleep=lambda seconds: None
    )  # throttling is retried with backoff first
    with pytest.raises(ProviderError) as info:
        throttled.step(request())
    assert not isinstance(info.value, ModelAccessError) and info.value.code == "ThrottlingException"


def test_a_request_without_tools_omits_tool_config_as_probes_simulators_and_judges_send():
    from workflow_kernel.evaluation.judge import Judge
    from workflow_kernel.evaluation.probe import probe
    from workflow_kernel.evaluation.simulators import Cue, ModelSimulator

    client = FakeClient(
        response={"output": {"message": {"content": [{"text": '{"verdict": "supported"}'}]}}, "usage": {}}
    )
    model = BedrockModel(client, "eu.example")
    probe(model, placeholder_register(dict(trap("available", probe="Which?"), id="t")), repeats=1)
    ModelSimulator(model, {"u1": "…"}).speak(Cue("u1", 1, "2026-03-01", (), (), ()))
    Judge(model).support("x\n[doc o] y")
    assert all("toolConfig" not in r for r in client.requests) and len(client.requests) == 3


def test_the_fake_client_refuses_what_converse_refuses():
    bad = [
        {"messages": [{"role": "user", "content": [{"text": "a"}]}], "toolConfig": {"tools": []}},
        {
            "messages": [
                {"role": "user", "content": [{"text": "a"}]},
                {"role": "assistant", "content": [{"toolUse": {"toolUseId": "t", "name": "x", "input": {}}}]},
            ]
        },
        {"messages": [{"role": "assistant", "content": [{"text": "a"}]}]},
        {"messages": [{"role": "user", "content": [{"text": "a"}]}, {"role": "user", "content": [{"text": "b"}]}]},
        {"messages": [{"role": "user", "content": [{"text": "  "}]}]},
    ]
    assert all(validate_converse(kwargs) for kwargs in bad)


def test_an_agent_turn_through_the_adapter_passes_converse_validation():
    sys_path = __import__("sys").path
    sys_path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent / "clauses"))
    from helpers import engine_with_case

    from workflow_kernel.kernel.turns import run_turn

    replies = iter(
        [
            {
                "output": {
                    "message": {
                        "content": [{"toolUse": {"toolUseId": "t0", "name": "focus", "input": {"stage": "m.a"}}}]
                    }
                },
                "usage": {},
            },
            {"output": {"message": {"content": [{"text": " "}]}}, "usage": {}},
            {"output": {"message": {"content": [{"text": "done"}]}}, "usage": {}},
        ]
    )

    class Sequenced(FakeClient):
        def converse(self, **kwargs):
            self.response = next(replies)
            return super().converse(**kwargs)

    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "which?"})
    message = engine.post("u2", "i").value
    client = Sequenced()
    result = run_turn(engine, BedrockModel(client, "eu.example"), message)
    assert result.e6 and result.reply == "done" and len(client.requests) == 3
    assert client.requests[2]["messages"][3] == {"role": "assistant", "content": [{"text": "(no text)"}]}


# --------------------------------------------------------------------------- the output cap, the reasoning setting and the client timeout


def test_the_per_step_output_cap_defaults_to_16384_and_the_manifest_records_it():
    from workflow_kernel.evaluation.__main__ import build_parser

    assert BedrockModel(FakeClient(), "eu.example").parameters()["max_tokens"] == 16384
    args = build_parser().parse_args(
        [
            "batch",
            "--pack",
            "p",
            "--set",
            "s",
            "--out",
            "o",
            "--profile",
            "x",
            "--region",
            "r",
            "--agent-model",
            "a",
            "--simulator-model",
            "s",
        ]
    )
    assert args.max_tokens == 16384


def test_reasoning_blocks_are_carried_back_unchanged_in_the_assistant_message_the_results_answer():
    signed = {"reasoningContent": {"reasoningText": {"text": "think", "signature": "c2ln"}}}
    redacted = {"reasoningContent": {"redactedContent": b"\x00\x01"}}
    reply = from_converse(
        {
            "output": {
                "message": {
                    "content": [
                        signed,
                        redacted,
                        {"toolUse": {"toolUseId": "x1", "name": "focus", "input": {"stage": "m.a"}}},
                    ]
                }
            },
            "stopReason": "tool_use",
        }
    )
    assert reply.carried == (signed, redacted)
    assistant = Turn("assistant", reply.text, reply.calls, carried=reply.carried)
    kwargs = to_converse(
        request(assistant, Turn("user", results=(ToolResult("x1", True, "ok"),))), "m-1", max_tokens=1, cache=False
    )
    content = kwargs["messages"][1]["content"]
    assert content[0] is signed and content[1] is redacted and "toolUse" in content[2]
    assert validate_converse(kwargs) == []


def test_the_agents_and_the_judges_reasoning_settings_are_pinned_sent_and_recorded():
    from workflow_kernel.evaluation.__main__ import AGENT_REASONING, JUDGE_REASONING, build_parser, model_options

    assert AGENT_REASONING == {"thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}}
    assert JUDGE_REASONING == {
        "thinking": {"type": "adaptive", "display": "summarized"},
        "output_config": {"effort": "high"},
    }
    args = build_parser().parse_args(
        [
            "batch",
            "--pack",
            "p",
            "--set",
            "s",
            "--out",
            "o",
            "--profile",
            "x",
            "--region",
            "r",
            "--agent-model",
            "a",
            "--simulator-model",
            "s",
        ]
    )
    assert model_options("agent", args) == {"max_tokens": 16384, "additional": AGENT_REASONING}
    assert model_options("judge", args) == {
        "max_tokens": 16384,
        "additional": JUDGE_REASONING,
        "retry_connections": True,
    }  # the judge's model alone
    assert model_options("simulator", args) == {"max_tokens": 16384}
    client = FakeClient()
    model = BedrockModel(client, "eu.example", **model_options("agent", args))
    model.step(request())
    assert client.requests[0]["additionalModelRequestFields"] == AGENT_REASONING
    assert model.parameters()["additional"] == AGENT_REASONING
    plain = BedrockModel(FakeClient(), "eu.example")
    plain.step(request())
    assert "additionalModelRequestFields" not in plain.client.requests[0] and "additional" not in plain.parameters()


class ReadTimeoutError(Exception):
    """botocore's read timeout, as the fake raises it after a slow response."""


class SlowClient(FakeClient):
    def __init__(self, failures):
        super().__init__()
        self.failures = list(failures)

    def converse(self, **kwargs):
        self.requests.append(kwargs)
        if self.failures:
            raise self.failures.pop(0)
        return self.response


def throttled():
    error = Exception("Rate exceeded")
    error.response = {"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}}
    return error


def test_a_read_timeout_is_never_retried_and_is_recorded_as_an_infrastructure_event():
    events, slept = [], []
    client = SlowClient([ReadTimeoutError("Read timeout on endpoint URL")])
    model = BedrockModel(client, "eu.example", observer=events.append, sleep=slept.append)
    with pytest.raises(ProviderError):
        model.step(request())
    assert len(client.requests) == 1 and slept == []
    assert [(e["event"], e["code"]) for e in events] == [("timeout", "ReadTimeoutError")]


class SlowFakeClient(FakeClient):
    """Answers after `delay` seconds; past its read timeout it raises the timeout, as botocore does."""

    def __init__(self, delay, read_timeout):
        super().__init__()
        self.delay, self.read_timeout = delay, read_timeout

    def converse(self, **kwargs):
        import time

        self.requests.append(kwargs)
        if self.delay > self.read_timeout:
            time.sleep(self.read_timeout)
            raise ReadTimeoutError(f"Read timeout on endpoint URL after {self.read_timeout} s")
        time.sleep(self.delay)
        return self.response


def test_a_slow_response_past_the_read_timeout_is_one_call_never_retried_and_voids_the_step():
    import time

    events = []
    client = SlowFakeClient(delay=0.3, read_timeout=0.1)
    model = BedrockModel(client, "eu.example", observer=events.append, sleep=lambda seconds: None)
    started = time.monotonic()
    with pytest.raises(ProviderError) as info:
        model.step(request())
    assert time.monotonic() - started < 0.25 and len(client.requests) == 1  # one timeout, not one per retry
    assert info.value.code == "ReadTimeoutError" and [e["event"] for e in events] == ["timeout"]
    assert BedrockModel(SlowFakeClient(delay=0.05, read_timeout=0.1), "eu.example").step(request()).text == "ok"


def test_a_subclass_of_the_sdks_timeout_is_a_timeout_too():
    class ReadTimeoutOnEndpoint(ReadTimeoutError):
        pass

    events = []
    client = SlowClient([ReadTimeoutOnEndpoint("Read timeout")])
    with pytest.raises(ProviderError) as info:
        BedrockModel(client, "eu.example", observer=events.append, sleep=lambda seconds: None).step(request())
    assert info.value.code == "ReadTimeoutError" and len(client.requests) == 1 and events[0]["event"] == "timeout"


def test_throttling_is_retried_with_backoff_and_each_retry_is_recorded():
    events, slept = [], []
    client = SlowClient([throttled(), throttled()])
    model = BedrockModel(client, "eu.example", observer=events.append, sleep=slept.append)
    assert model.step(request()).text == "ok"
    assert len(client.requests) == 3 and slept == [1, 2]
    assert [(e["event"], e["code"], e["attempt"]) for e in events] == [
        ("retry", "ThrottlingException", 1),
        ("retry", "ThrottlingException", 2),
    ]
    exhausted = BedrockModel(SlowClient([throttled()] * 9), "eu.example", observer=events.append, sleep=slept.append)
    with pytest.raises(ProviderError):
        exhausted.step(request())
    assert len(exhausted.client.requests) == 5


def test_the_live_client_reads_for_15_minutes_and_botocore_retries_nothing(monkeypatch):
    import types

    built = {}

    class Config:
        def __init__(self, **options):
            built["config"] = options

    class Session:
        def __init__(self, **options):
            built["session"] = options

        def client(self, name, config=None):
            built["client"] = (name, config)
            return FakeClient()

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(Session=Session))
    monkeypatch.setitem(sys.modules, "botocore", types.ModuleType("botocore"))
    monkeypatch.setitem(sys.modules, "botocore.config", types.SimpleNamespace(Config=Config))
    BedrockModel.from_profile("x", "eu-central-1", "eu.example")
    assert built["config"]["read_timeout"] >= 900
    assert built["config"]["retries"] == {"total_max_attempts": 1, "mode": "standard"}
    assert built["client"][0] == "bedrock-runtime" and isinstance(built["client"][1], Config)


def test_a_recorded_model_puts_the_adapters_infrastructure_events_in_the_sidecar():
    from workflow_kernel.evaluation.records import RecordingModel, Sidecar

    sidecar = Sidecar()
    model = BedrockModel(SlowClient([throttled()]), "eu.example", sleep=lambda s: None)
    RecordingModel(model, sidecar, "agent").step(request())
    (event,) = sidecar.of("infrastructure", "agent")
    assert (event["event"], event["code"]) == ("retry", "ThrottlingException")


def test_a_summarized_thinking_text_comes_back_readable():
    reply = from_converse(
        {
            "output": {
                "message": {
                    "content": [
                        {"reasoningContent": {"reasoningText": {"text": "Weighing the quote.", "signature": "s"}}},
                        {"text": 'It holds.\n{"verdict": "supported"}'},
                    ]
                }
            },
            "stopReason": "end_turn",
        }
    )
    assert reply.thinking == "Weighing the quote." and reply.reasoning["chars"] == len("Weighing the quote.")
    assert from_converse({"output": {"message": {"content": [{"text": "a"}]}}}).thinking == ""
