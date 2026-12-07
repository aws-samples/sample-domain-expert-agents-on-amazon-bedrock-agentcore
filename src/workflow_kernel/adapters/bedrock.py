"""The model port on Amazon Bedrock's Converse API (docs/development/engineering-notes.md).

- Messages alternate strictly, user first, and tool results travel inside a user message.
- The system prompt is its own field, and the tools are the toolConfig.
- Two cache points, after the map block and after the active-stage block. The tools and the preamble are constant
  and sit ahead of both. The kernel renders the stable parts first (kernel.envelope).
- No `temperature` is sent: some models reject it, and the run's spread is the model's own.
- Usage comes back in four components: input, output, cache read, cache write.
- Converse validates a request's shape before any model runs (docs/development/engineering-notes.md): no empty tool list (a
  request without tools omits toolConfig), toolConfig whenever messages hold tool use or results, a user message
  first and roles alternating, and no empty or whitespace-only text block.

- Each reply carries its stopReason and what reasoning came back (blocks, characters, signed, redacted). The
  reasoning blocks are carried back unchanged, signatures and all, in the assistant message the tool results answer
  (the provider's requirement), within the turn only.
- Long calls (docs/development/engineering-notes.md): the live client reads for up to 15 minutes, and botocore retries nothing.
  The adapter itself retries throttling, with backoff, and never a timeout (a retried long call is billed again).
  A model built with `retry_connections` (the judge's) retries a connection-level failure too (SSL, a connection
  closed or reset, the endpoint unreachable), with the same bounded backoff. Every retry, timeout and failure goes to
  the observer as an infrastructure event.

- Streaming (`streaming(on_text)`): a step is made with ConverseStream instead. Each text delta goes to `on_text` as
  it arrives, and the step returns the same reply a Converse call would: its text the deltas joined, its tool calls
  with their input put together from its deltas, its reasoning blocks, usage and stop reason. A throttle is retried
  only before the first delta: once text has gone out, a failure is raised, so no text is ever sent twice. What
  `on_text` raises (the host's stop when its caller has gone) passes through unchanged, and the stream is closed.

The client is injected (a boto3 `bedrock-runtime` client in a live run, a fake one in tests). `from_profile` builds a
live client and is the only place this module touches AWS.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from ..kernel.conversation import ModelReply, ModelRequest, ToolCall

CACHE_POINT = {"cachePoint": {"type": "default"}}

#: The per-step output cap, pinned; the run caps are separate.
MAX_TOKENS = 16384
#: botocore's client configuration: a read timeout for the longest step allowed, and no retries of its own.
CLIENT_CONFIG = {"read_timeout": 900, "connect_timeout": 60, "retries": {"total_max_attempts": 1, "mode": "standard"}}
THROTTLING = ("ThrottlingException",)
TIMEOUTS = ("ReadTimeoutError", "ConnectTimeoutError")
#: Connection-level failures (botocore's and the transport's), retried only with `retry_connections`. A timeout is
#: never one of them: it is classified first, and never retried.
CONNECTION = (
    "SSLError",
    "ConnectionClosedError",
    "EndpointConnectionError",
    "ConnectionResetError",
    "ProtocolError",
    "ConnectionError",
)
ATTEMPTS = 5  # one call and at most four retries, each after a throttle


class ProviderError(Exception):
    """A provider failure. In evaluation the run becomes void, never an engine fault (framework §3)."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


class ModelAccessError(ProviderError):
    """The model is not enabled for the account. An approval is needed, not a fix (docs/development/engineering-notes.md)."""


class _FromSink(Exception):
    """What the text sink raised, carried past the adapter's own error handling and raised again unchanged."""

    def __init__(self, error: BaseException):
        super().__init__(type(error).__name__)
        self.error = error


class BedrockModel:
    def __init__(
        self,
        client: Any,
        model_id: str,
        *,
        max_tokens: int = MAX_TOKENS,
        cache: bool = True,
        additional: dict | None = None,
        observer: Callable[[dict], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        retry_connections: bool = False,
        client_for: Callable[[float], Any] | None = None,
        on_text: Callable[[str], None] | None = None,
    ):
        self.client = client
        #: Where a streamed step's text deltas go; None for a Converse call.
        self.on_text = on_text
        #: Makes a client whose calls time out within the given seconds (the host bounds each call by its act's cap).
        self.client_for = client_for
        self.model_id = model_id
        self.max_tokens = max_tokens
        self.cache = cache
        self.additional = additional  # additionalModelRequestFields, e.g. the pinned reasoning setting
        self.observer = observer
        self.sleep = sleep
        self.retry_connections = retry_connections

    @classmethod
    def from_profile(cls, profile: str, region: str, model_id: str, **options) -> BedrockModel:
        import boto3  # only a live run needs the AWS SDK
        from botocore.config import Config

        session = boto3.Session(profile_name=profile, region_name=region)
        return cls(session.client("bedrock-runtime", config=Config(**CLIENT_CONFIG)), model_id, **options)

    @classmethod
    def bounded(cls, client_for: Callable[[float], Any], model_id: str, **options) -> BedrockModel:
        """A model whose client is made per call by `client_for(seconds)`, through `with_timeout`: none before."""
        return cls(None, model_id, client_for=client_for, **options)

    def with_timeout(self, seconds: float) -> BedrockModel:
        """This model with a client whose calls time out within `seconds` (never beyond the adapter's own limits)."""
        if self.client_for is None:
            return self
        return BedrockModel(
            self.client_for(seconds),
            self.model_id,
            max_tokens=self.max_tokens,
            cache=self.cache,
            additional=self.additional,
            observer=self.observer,
            sleep=self.sleep,
            retry_connections=self.retry_connections,
            client_for=self.client_for,
            on_text=self.on_text,
        )

    def streaming(self, on_text: Callable[[str], None]) -> BedrockModel:
        """This model, each step made with ConverseStream: its text deltas go to `on_text` as they arrive."""
        model = BedrockModel(
            self.client,
            self.model_id,
            max_tokens=self.max_tokens,
            cache=self.cache,
            additional=self.additional,
            observer=self.observer,
            sleep=self.sleep,
            retry_connections=self.retry_connections,
            client_for=self.client_for,
            on_text=on_text,
        )
        return model

    def parameters(self) -> dict:
        """The model's parameters, as the manifest records them."""
        out = {"model": self.model_id, "max_tokens": self.max_tokens, "cache_points": 2 if self.cache else 0}
        if self.additional:
            out["additional"] = self.additional
        return out

    def step(self, request: ModelRequest) -> ModelReply:
        kwargs = to_converse(request, self.model_id, max_tokens=self.max_tokens, cache=self.cache)
        if self.additional:
            kwargs["additionalModelRequestFields"] = self.additional
        for attempt in range(1, ATTEMPTS + 1):
            sent: list[str] = []  # the text deltas this attempt has given out
            try:
                if self.on_text is None:
                    return from_converse(self.client.converse(**kwargs))
                return self._streamed(kwargs, sent)
            except _FromSink as stop:
                raise stop.error from None
            except Exception as error:  # botocore's ClientError, or a transport failure
                failure = _provider_error(error)
                if failure.code in TIMEOUTS:
                    self._event("timeout", failure, attempt)
                    raise failure from error
                retried = failure.code in THROTTLING or (self.retry_connections and failure.code in CONNECTION)
                retried = retried and not sent  # once text has gone out, never again
                if retried and attempt < ATTEMPTS:
                    wait = 2 ** (attempt - 1)
                    self._event("retry", failure, attempt, wait=wait)
                    self.sleep(wait)
                    continue
                self._event("failure", failure, attempt)
                raise failure from error
        raise AssertionError("unreachable")

    def _streamed(self, kwargs: dict, sent: list[str]) -> ModelReply:
        """One ConverseStream call: each text delta to the sink as it arrives, then the reply Converse would give."""
        assert self.on_text is not None
        response = self.client.converse_stream(**kwargs)
        stream = response["stream"]
        blocks: dict[int, dict] = {}
        tool_input: dict[int, list[str]] = {}
        stop, usage, metrics = None, {}, {}
        try:
            for event in stream:
                if "contentBlockStart" in event:
                    start = event["contentBlockStart"]
                    tool = start.get("start", {}).get("toolUse")
                    if tool is not None:
                        index = start.get("contentBlockIndex", len(blocks))
                        blocks[index] = {"toolUse": {"toolUseId": tool["toolUseId"], "name": tool["name"]}}
                        tool_input[index] = []
                elif "contentBlockDelta" in event:
                    index = event["contentBlockDelta"].get("contentBlockIndex", 0)
                    delta = event["contentBlockDelta"].get("delta", {})
                    if "text" in delta:
                        blocks.setdefault(index, {"text": ""})["text"] += delta["text"]
                        sent.append(delta["text"])
                        try:
                            self.on_text(delta["text"])
                        except Exception as error:
                            raise _FromSink(error) from error
                    elif "toolUse" in delta:
                        tool_input.setdefault(index, []).append(delta["toolUse"].get("input", ""))
                    elif "reasoningContent" in delta:
                        _reason(blocks.setdefault(index, {"reasoningContent": {}}), delta["reasoningContent"])
                elif "messageStop" in event:
                    stop = event["messageStop"].get("stopReason")
                elif "metadata" in event:
                    usage = event["metadata"].get("usage", {})
                    metrics = event["metadata"].get("metrics", {})
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        for index, parts in tool_input.items():
            joined = "".join(parts)
            blocks[index]["toolUse"]["input"] = json.loads(joined) if joined.strip() else {}
        content = [blocks[i] for i in sorted(blocks)]
        return from_converse(
            {"output": {"message": {"content": content}}, "stopReason": stop, "usage": usage, "metrics": metrics}
        )

    def _event(self, event: str, failure: ProviderError, attempt: int, **more) -> None:
        if self.observer is not None:
            self.observer(
                {
                    "event": event,
                    "code": failure.code,
                    "message": str(failure),
                    "attempt": attempt,
                    "model": self.model_id,
                    **more,
                }
            )


def to_converse(request: ModelRequest, model_id: str, *, max_tokens: int, cache: bool) -> dict:
    # The agent's envelope has three system blocks: cache after the map and after the active stage. A simulator's or
    # the judge's request has its own blocks: cache after the last one.
    points = {1, 2} if len(request.system) == 3 else {len(request.system) - 1}
    system: list[dict[str, Any]] = []
    for i, block in enumerate(request.system):
        if block.strip():
            system.append({"text": block})
        if cache and i in points and system and "text" in system[-1]:
            system.append(dict(CACHE_POINT))
    tools = [
        {"toolSpec": {"name": t.name, "description": t.description, "inputSchema": {"json": t.schema}}}
        for t in request.tools
    ]
    messages: list[dict]
    messages = []
    for turn in request.messages:
        if messages and messages[-1]["role"] == turn.role:
            raise ValueError("Converse needs strictly alternating user and assistant messages")
        content: list[dict] = list(turn.carried)  # reasoning first, exactly as the provider returned it
        if turn.text.strip():
            content.append({"text": turn.text})
        for call in turn.calls:
            content.append({"toolUse": {"toolUseId": call.id, "name": call.name, "input": call.arguments}})
        for result in turn.results:
            content.append(
                {
                    "toolResult": {
                        "toolUseId": result.id,
                        "content": [{"text": result.content if result.content.strip() else "(empty)"}],
                        "status": "success" if result.ok else "error",
                    }
                }
            )
        messages.append({"role": turn.role, "content": content or [{"text": "(no text)"}]})
    if not messages or messages[0]["role"] != "user":
        raise ValueError("Converse needs the first message to be the user's")
    uses_tools = any("toolUse" in b or "toolResult" in b for m in messages for b in m["content"])
    if uses_tools and not tools:
        raise ValueError("Converse needs the tools declared whenever the messages hold tool use or results")
    request_ = {
        "modelId": model_id,
        "system": system,
        "messages": messages,
        "inferenceConfig": {"maxTokens": max_tokens},
    }
    if tools:  # Converse rejects an empty tool list: a request without tools omits toolConfig
        request_["toolConfig"] = {"tools": tools}
    return request_


def from_converse(response: dict) -> ModelReply:
    content = response.get("output", {}).get("message", {}).get("content", [])
    text = "".join(block["text"] for block in content if "text" in block)
    calls = tuple(
        ToolCall(block["toolUse"]["toolUseId"], block["toolUse"]["name"], block["toolUse"].get("input"))
        for block in content
        if "toolUse" in block
    )
    usage = response.get("usage", {})
    reasoning = tuple(block for block in content if "reasoningContent" in block)
    texts = [b["reasoningContent"].get("reasoningText", {}) for b in reasoning]
    return ModelReply(
        text=text,
        calls=calls,
        usage={
            "input": usage.get("inputTokens", 0),
            "output": usage.get("outputTokens", 0),
            "cache_read": usage.get("cacheReadInputTokens", 0),
            "cache_write": usage.get("cacheWriteInputTokens", 0),
            "latency_ms": response.get("metrics", {}).get("latencyMs"),
        },
        stop=response.get("stopReason"),
        reasoning={
            "blocks": len(reasoning),
            "chars": sum(len(t.get("text", "")) for t in texts),
            "signed": sum(1 for t in texts if t.get("signature")),
            "redacted": sum(1 for b in reasoning if "redactedContent" in b["reasoningContent"]),
        },
        carried=reasoning,
        thinking="\n".join(t.get("text", "") for t in texts if t.get("text")),
    )


def _reason(block: dict, delta: dict) -> None:
    """A reasoning delta into its block, in the shape Converse returns: reasoningText (text and signature), or
    redactedContent."""
    content = block["reasoningContent"]
    if "redactedContent" in delta:
        content["redactedContent"] = content.get("redactedContent", b"") + delta["redactedContent"]
        return
    text = content.setdefault("reasoningText", {})
    if "text" in delta:
        text["text"] = text.get("text", "") + delta["text"]
    if "signature" in delta:
        text["signature"] = text.get("signature", "") + delta["signature"]


def _provider_error(error: Exception) -> ProviderError:
    detail = getattr(error, "response", {}) or {}
    timeout = next((c.__name__ for c in type(error).__mro__ if c.__name__ in TIMEOUTS), None)
    connection = next((c.__name__ for c in type(error).__mro__ if c.__name__ in CONNECTION), None)
    code = timeout or connection or detail.get("Error", {}).get("Code", type(error).__name__)
    message = detail.get("Error", {}).get("Message", str(error))
    if (
        code in ("AccessDeniedException", "UnrecognizedClientException")
        or "access" in message.lower()
        and "model" in message.lower()
    ):
        return ModelAccessError(code, message)
    return ProviderError(code, message)
