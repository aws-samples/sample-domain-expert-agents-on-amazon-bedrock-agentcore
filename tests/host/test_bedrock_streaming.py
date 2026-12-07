"""The Bedrock adapter's streamed steps (adapters/bedrock.py, `streaming`): ConverseStream against a fake client, no live
call. Each text delta goes to the sink as it arrives; the step's reply is the one Converse gives for the same answer;
a throttle is retried only before the first delta; what the sink raises passes through, and the stream is closed."""

import pytest

from workflow_kernel.adapters.bedrock import BedrockModel, ProviderError, from_converse
from workflow_kernel.kernel.conversation import ModelRequest, ToolSpec, Turn

REQUEST = ModelRequest(("system",), (ToolSpec("record", "Record a claim.", {"type": "object"}),), (Turn("user", "hi"),))
USAGE = {"inputTokens": 10, "outputTokens": 2, "cacheReadInputTokens": 7, "cacheWriteInputTokens": 3}
SIGNATURE = "sig-1"


class Throttled(Exception):
    def __init__(self):
        super().__init__("slow down")
        self.response = {"Error": {"Code": "ThrottlingException", "Message": "slow down"}}


class Stream:
    """An EventStream stand-in: its events in turn, an error raised where the script says, and whether it was closed."""

    def __init__(self, events):
        self.events, self.closed = list(events), False

    def __iter__(self):
        for event in self.events:
            if isinstance(event, Exception):
                raise event
            yield event

    def close(self):
        self.closed = True


class Client:
    """converse_stream answers each call with the next script (a list of events, or an exception)."""

    def __init__(self, *scripts):
        self.scripts, self.calls, self.streams = list(scripts), [], []

    def converse_stream(self, **kwargs):
        self.calls.append(kwargs)
        script = self.scripts.pop(0)
        if isinstance(script, Exception):
            raise script
        self.streams.append(Stream(script))
        return {"stream": self.streams[-1]}


def text(index, words):
    return {"contentBlockDelta": {"contentBlockIndex": index, "delta": {"text": words}}}


def answer():
    """A reply in reasoning, text split mid-character, a tool call with its input in pieces, then more text."""
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"reasoningContent": {"text": "Let me "}}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"reasoningContent": {"text": "think."}}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"reasoningContent": {"signature": SIGNATURE}}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        text(1, "The date is "),
        text(1, "**2026-12-24** — "),
        text(1, "café 🙂"),
        {"contentBlockStop": {"contentBlockIndex": 1}},
        {"contentBlockStart": {"contentBlockIndex": 2, "start": {"toolUse": {"toolUseId": "t1", "name": "record"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 2, "delta": {"toolUse": {"input": '{"claim": "m.a'}}}},
        {"contentBlockDelta": {"contentBlockIndex": 2, "delta": {"toolUse": {"input": '.d", "value": 3}'}}}},
        {"contentBlockStop": {"contentBlockIndex": 2}},
        text(3, " Done."),
        {"messageStop": {"stopReason": "tool_use"}},
        {"metadata": {"usage": USAGE, "metrics": {"latencyMs": 120}}},
    ]


def converse_answer():
    """The same answer as Converse gives it whole."""
    return {
        "output": {
            "message": {
                "content": [
                    {"reasoningContent": {"reasoningText": {"text": "Let me think.", "signature": SIGNATURE}}},
                    {"text": "The date is **2026-12-24** — café 🙂"},
                    {"toolUse": {"toolUseId": "t1", "name": "record", "input": {"claim": "m.a.d", "value": 3}}},
                    {"text": " Done."},
                ]
            }
        },
        "stopReason": "tool_use",
        "usage": USAGE,
        "metrics": {"latencyMs": 120},
    }


def test_a_streamed_step_gives_each_delta_as_it_arrives_and_the_reply_converse_gives():
    deltas: list = []
    client = Client(answer())
    reply = BedrockModel(client, "m").streaming(deltas.append).step(REQUEST)
    assert deltas == ["The date is ", "**2026-12-24** — ", "café 🙂", " Done."]
    assert reply == from_converse(converse_answer())
    assert "".join(deltas) == reply.text  # byte for byte
    assert reply.calls[0].arguments == {"claim": "m.a.d", "value": 3} and reply.stop == "tool_use"
    assert reply.usage["cache_read"] == 7 and reply.carried[0]["reasoningContent"]["reasoningText"]["signature"]
    assert client.streams[0].closed
    assert "inferenceConfig" in client.calls[0] and "temperature" not in client.calls[0]["inferenceConfig"]


def test_a_model_without_a_sink_still_calls_converse_and_with_timeout_keeps_the_sink():
    class Both(Client):
        def converse(self, **kwargs):
            self.calls.append(("converse", kwargs))
            return converse_answer()

    plain = Both()
    assert BedrockModel(plain, "m").step(REQUEST) == from_converse(converse_answer())
    assert plain.calls[0][0] == "converse"
    deltas: list = []
    made: list = []
    bounded = BedrockModel.bounded(lambda seconds: made.append(seconds) or Client(answer()), "m")
    reply = bounded.streaming(deltas.append).with_timeout(30).step(REQUEST)
    assert made == [30] and "".join(deltas) == reply.text


def test_a_throttle_before_any_text_is_retried_and_one_after_text_is_raised():
    deltas: list = []
    waits: list = []
    early = Client(Throttled(), [Throttled()], answer())  # refused at the call, then as the stream's first event
    reply = BedrockModel(early, "m", sleep=waits.append).streaming(deltas.append).step(REQUEST)
    assert len(early.calls) == 3 and waits == [1, 2] and "".join(deltas) == reply.text
    deltas.clear()
    late = Client([text(0, "Half a sen"), Throttled()], answer())
    with pytest.raises(ProviderError, match="ThrottlingException"):
        BedrockModel(late, "m", sleep=waits.append).streaming(deltas.append).step(REQUEST)
    assert len(late.calls) == 1 and deltas == ["Half a sen"]  # never sent twice
    assert late.streams[0].closed


def test_what_the_sink_raises_passes_through_unchanged_and_the_stream_is_closed():
    class Gone(Exception):
        pass

    def sink(delta):
        raise Gone("the caller went away")

    client = Client(answer(), answer())
    with pytest.raises(Gone, match="the caller went away"):
        BedrockModel(client, "m", sleep=lambda s: None).streaming(sink).step(REQUEST)
    assert len(client.calls) == 1 and client.streams[0].closed  # not retried, not a provider error


def test_a_redacted_reasoning_block_and_an_empty_tool_input_come_back_as_converse_gives_them():
    events = [
        {
            "contentBlockDelta": {
                "contentBlockIndex": 0,
                "delta": {"reasoningContent": {"redactedContent": b"\x00\x01"}},
            }
        },
        {"contentBlockStart": {"contentBlockIndex": 1, "start": {"toolUse": {"toolUseId": "t2", "name": "record"}}}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]
    reply = BedrockModel(Client(events), "m").streaming(lambda d: None).step(REQUEST)
    whole = {
        "output": {
            "message": {
                "content": [
                    {"reasoningContent": {"redactedContent": b"\x00\x01"}},
                    {"toolUse": {"toolUseId": "t2", "name": "record", "input": {}}},
                ]
            }
        },
        "stopReason": "tool_use",
        "usage": {},
        "metrics": {},
    }
    assert reply == from_converse(whole) and reply.reasoning["redacted"] == 1 and reply.text == ""
