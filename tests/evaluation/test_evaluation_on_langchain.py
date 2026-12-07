"""The evaluation's agent on LangChain (adapters.bedrock_chat.agent_from_profile): the batch command builds it, records
its manifest entry without building anything, and refuses at start what would break or trace it; each run's sidecar
records the chat agent's steps and infrastructure events as RecordingModel records a port's, entry for entry. No live
call is made here."""

import copy
import sys
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))

from helpers import engine_with_case  # noqa: E402
from placeholder_pack import index_over  # noqa: E402

from workflow_kernel.adapters import bedrock_chat  # noqa: E402
from workflow_kernel.adapters.bedrock import BedrockModel  # noqa: E402
from workflow_kernel.evaluation.batch import recorded  # noqa: E402
from workflow_kernel.evaluation.records import RecordingModel, Sidecar  # noqa: E402
from workflow_kernel.kernel.turns import run_turn  # noqa: E402

MODEL = "eu.anthropic.claude-sonnet-5-5"
PRICES = {MODEL: {"input": 3.0, "output": 15.0, "cache_read": 0.3, "cache_write": 3.75}}
USAGE = {"inputTokens": 120, "outputTokens": 30, "cacheReadInputTokens": 900, "cacheWriteInputTokens": 40}
SIGNED = {"reasoningContent": {"reasoningText": {"text": "", "signature": "sig"}}}


def throttle():
    return ClientError({"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}}, "Converse")


def replies():
    """Two steps as Converse gives them: reasoning, a note and a call; then the reply."""
    call = {"toolUse": {"toolUseId": "t0", "name": "focus", "input": {"stage": "m.a"}}}
    first = {"content": [SIGNED, {"text": "Looking."}, call], "stop": "tool_use"}
    second = {"content": [SIGNED, {"text": "Done."}], "stop": "end_turn"}
    return [
        {
            "output": {"message": {"role": "assistant", "content": r["content"]}},
            "stopReason": r["stop"],
            "usage": dict(USAGE),
            "metrics": {"latencyMs": 400 + i},
        }
        for i, r in enumerate((first, second))
    ]


def stream_of(response):
    """A Converse response as the ConverseStream events that give it."""
    events = [{"messageStart": {"role": "assistant"}}]
    for i, block in enumerate(response["output"]["message"]["content"]):
        if "reasoningContent" in block:
            delta = {"reasoningContent": {"signature": block["reasoningContent"]["reasoningText"]["signature"]}}
            events.append({"contentBlockDelta": {"contentBlockIndex": i, "delta": delta}})
        elif "text" in block:
            events.append({"contentBlockDelta": {"contentBlockIndex": i, "delta": {"text": block["text"]}}})
        else:
            use = block["toolUse"]
            start = {"toolUse": {"toolUseId": use["toolUseId"], "name": use["name"]}}
            events.append({"contentBlockStart": {"contentBlockIndex": i, "start": start}})
            raw = {"toolUse": {"input": __import__("json").dumps(use["input"])}}
            events.append({"contentBlockDelta": {"contentBlockIndex": i, "delta": raw}})
        events.append({"contentBlockStop": {"contentBlockIndex": i}})
    events.append({"messageStop": {"stopReason": response["stopReason"]}})
    return events + [{"metadata": {"usage": response["usage"], "metrics": response["metrics"]}}]


class Client:
    """A bedrock-runtime client serving a script of Converse responses, or the same as ConverseStream; an exception in
    the script is raised by the call."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        events = type("Events", (), {"register": staticmethod(lambda *args, **kwargs: None)})()
        self.meta = type("Meta", (), {"region_name": "eu-central-1", "events": events})()

    def _next(self, kwargs):
        self.requests.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return copy.deepcopy(item)

    def converse(self, **kwargs):
        return self._next(kwargs)

    def converse_stream(self, **kwargs):
        return {"stream": iter(stream_of(self._next(kwargs)))}


def turn_recorded(agent, path):
    sidecar = Sidecar(path)
    engine = engine_with_case()
    run_turn(engine, agent(sidecar), engine.post("u1", "go on").value)
    return [e for e in sidecar.entries]


def test_a_chat_agents_steps_and_retries_are_recorded_as_recording_model_records_a_port(tmp_path, monkeypatch):
    import langchain.agents.middleware.model_retry as model_retry

    monkeypatch.setattr(model_retry.time, "sleep", lambda seconds: None)
    script = [throttle(), *replies()]
    port = turn_recorded(
        lambda sidecar: RecordingModel(
            BedrockModel(Client(script), MODEL, sleep=lambda seconds: None),
            sidecar,
            "agent",
            model_id=MODEL,
            prices=PRICES,
        ),
        tmp_path / "port.jsonl",
    )
    chat = turn_recorded(
        lambda sidecar: recorded(
            bedrock_chat.chat_agent(Client(script), MODEL, region="eu-central-1"), sidecar, MODEL, PRICES
        ),
        tmp_path / "chat.jsonl",
    )
    assert [e["kind"] for e in chat] == ["infrastructure", "model_call", "model_call"]
    assert chat == port  # entry for entry: the retry's event, each step's text, calls, usage, cost, latency, reasoning
    assert (tmp_path / "chat.jsonl").read_text() == (tmp_path / "port.jsonl").read_text()


def test_a_raw_port_agent_keeps_recording_model_around_it():
    from workflow_kernel.adapters.scripted import Scripted, say

    port = Scripted([say("x")])
    wrapped = recorded(port, Sidecar(), "scripted", None)
    assert isinstance(wrapped, RecordingModel) and wrapped.model is port


def _batch(tmp_path, monkeypatch, agent_model=MODEL):
    """The batch command up to run_batch, its models and agent factory captured; the judge's and the simulator's
    models as today's adapter's, stubbed."""
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.adapters.scripted import Scripted
    from workflow_kernel.evaluation.__main__ import main

    class Model(Scripted):
        def parameters(self):
            return {"model": "m"}

    monkeypatch.setattr(BedrockModel, "from_profile", classmethod(lambda cls, *a, **k: Model([])))
    built = []
    monkeypatch.setattr(bedrock_chat, "agent_from_profile", lambda *a, **k: built.append((a, k)) or "the agent")
    seen = {}
    monkeypatch.setattr(batches, "run_batch", lambda *a, **k: seen.update(k) or {"runs": []})
    args = ["batch", "--pack", str(index_over(tmp_path / "index")), "--set", "p", "--out", "o"]
    args += ["--profile", "x", "--region", "r", "--agent-model", agent_model, "--simulator-model", "s"]
    return main(args), seen, built


def test_the_batch_commands_agent_is_the_chat_agent_and_its_manifest_entry_is_computed(tmp_path, monkeypatch):
    from workflow_kernel.evaluation.__main__ import AGENT_REASONING

    for name in ("LANGCHAIN_TRACING", "LANGCHAIN_HANDLER", "LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.delenv(name, raising=False)
    code, seen, built = _batch(tmp_path, monkeypatch)
    assert code == 0 and built == []  # nothing built to record the manifest
    assert seen["models"]["agent"] == bedrock_chat.parameters(
        MODEL, {"max_tokens": 16384, "additional": AGENT_REASONING}
    )
    assert seen["models"]["agent"]["cache_middleware"] == {"ttl": "5m"}
    assert seen["agent"]() == "the agent"
    assert built == [(("x", "r", MODEL), {"max_tokens": 16384, "additional": AGENT_REASONING})]


@pytest.mark.parametrize(
    "variable, value, reason",
    [
        ("LANGCHAIN_TRACING", "1", "LANGCHAIN_TRACING is set"),
        ("LANGSMITH_TRACING", "true", "LANGSMITH_TRACING is set"),
        (None, None, "application inference profile"),
    ],
)
def test_the_batch_command_refuses_at_start_what_would_break_or_trace_the_agent(
    tmp_path, monkeypatch, capsys, variable, value, reason
):
    for name in ("LANGCHAIN_TRACING", "LANGCHAIN_HANDLER", "LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.delenv(name, raising=False)
    if variable is not None:
        monkeypatch.setenv(variable, value)
    model = MODEL if variable else "arn:aws:bedrock:eu-central-1:" + "1" * 12 + ":application-inference-profile/x"
    code, seen, built = _batch(tmp_path, monkeypatch, model)
    assert code == 1 and seen == {} and built == []  # refused before anything is built or run
    assert reason in capsys.readouterr().out
