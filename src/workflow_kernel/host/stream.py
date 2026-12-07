"""A streamed act (host design 1): the agent's text as the model writes it, over the SDK's server-sent events.

The entrypoint answers an act that opens the agent's turn (acts.TURNING) with an async generator, which the AgentCore
SDK hands to Starlette as it is and sends as text/event-stream, each value it yields as one `data:` line of JSON. The
act itself runs in a worker thread; the generator awaits what the worker puts on its queue. It is an async generator
because that is the SDK's path on which a caller's disconnect reaches it at once: Starlette cancels the stream, and the
cancel lands where the generator waits. A sync generator would be closed only when the garbage collector frees it.
Every value is typed:

- {"type": "text", "step": n, "delta": "..."}: the agent's text in step n, as the model sends it.
- {"type": "step", "step": n, "calls": k}: step n has ended; with k > 0, its text was a working note before tool calls.
- {"type": "keepalive"}: sent after KEEPALIVE seconds with nothing else to send, so that no intermediary cuts a silent
  stream (the SDK frames every value as data, so an SSE comment is not possible).
- {"type": "done", ...}: the act's end, with exactly the answer a JSON act gives (ok, reasons, events, head, reply,
  cut), each stage's state as the record computes it ("stages"), the step whose text is the reply ("reply_step") and
  the turn's token usage summed over its steps ("usage"). An act the host refuses ends in a done with ok false.
- {"type": "error", "reason": FAULT}: a fault of the host. Its cause goes to the log alone, as on the platform's 424
  path; the generator never lets an exception out, since the SDK would send its message to the caller.

Exactly one done or one error ends every stream: a client never takes a closed connection for the end.

The reply's bytes: the deltas of reply_step, joined, are the done's reply, which is the agent's message the journal
holds. The sink is the turn's (kernel.agent: its text deltas, the chat model's own stream); a model that cannot stream
(a scripted one) gives each step's whole text as one delta when the step ends.

A caller that goes away (Starlette cancels the stream, or the generator is closed) sets the cancel flag at once. The
worker raises Disconnected at the next delta, before the next step or as a step ends, and the act stops as a cut act:
what it committed stands, each event whole, and the case lock is released as the act unwinds. A model call already
under way runs until its next text delta or its end, within its timeout and the act's cap. A consumer that stops
reading but keeps the connection open (a proxy holding it) never holds the act back: the queue is unbounded, so the
act runs to its end, or its cap, and its events stand. The SDK version is pinned, and tests close a real connection
mid-stream through the SDK's own server, and stop reading without closing.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import threading
from collections.abc import AsyncIterator, Callable
from typing import Any

from ..kernel.agent.agent import as_chat_agent, streaming
from .acts import Disconnected, Host

log = logging.getLogger("workflow_kernel.host")

#: Seconds without anything to send before a keep-alive goes out.
KEEPALIVE = 15.0
FAULT = "the host failed during the act; the events it committed stand, and `events` shows them"
USAGE = ("input", "output", "cache_read", "cache_write")


class Live:
    """One streamed act's sink: what the act sends, the caller's cancel flag, and the turn's accounting."""

    def __init__(self) -> None:
        self.queue: queue.Queue[dict] = queue.Queue()
        self.cancelled = threading.Event()
        self.step = 1
        self.reply_step: int | None = None
        self.usage = dict.fromkeys(USAGE, 0)

    def check(self) -> None:
        if self.cancelled.is_set():
            raise Disconnected("the caller has gone")

    def agent(self, model: Any) -> Any:
        """The act's model, its text deltas into this sink: live where it streams, else each step's text at its end."""
        return streaming(as_chat_agent(model), self.text)

    def text(self, delta: str) -> None:
        self.check()
        if delta:
            self.queue.put({"type": "text", "step": self.step, "delta": delta})

    def observe(self, record: dict) -> None:
        """The turn loop's record of each step: its end goes out, its usage is counted, and the reply's step noted."""
        if record.get("kind") != "model_call":
            return
        reply = record["reply"]
        for key in USAGE:
            self.usage[key] += int(reply.usage.get(key) or 0)
        if reply.text.strip():
            self.reply_step = self.step  # the turn's reply is its last step's non-blank text (kernel.turns)
        self.queue.put({"type": "step", "step": self.step, "calls": len(reply.calls)})
        self.step += 1
        self.check()


def stream(
    host: Host,
    identity: Any,
    payload: dict,
    *,
    keepalive: float = KEEPALIVE,
    started: Callable[[threading.Thread], None] | None = None,
) -> AsyncIterator[dict]:
    """The act as an async stream of typed events, ending in exactly one done or one error."""
    live = Live()

    def work() -> None:
        try:
            answer = host.handle(identity, payload, live=live)
            live.queue.put({"type": "done", **answer, "reply_step": live.reply_step, "usage": dict(live.usage)})
        except Exception:  # every fault: its cause to the log alone, the caller a fixed reason
            log.exception("a streamed act failed")
            live.queue.put({"type": "error", "reason": FAULT})

    async def events() -> AsyncIterator[dict]:
        worker = threading.Thread(target=work, name="streamed-act", daemon=True)
        worker.start()
        if started is not None:
            started(worker)
        loop = asyncio.get_running_loop()
        try:
            while True:
                try:
                    event = await loop.run_in_executor(None, live.queue.get, True, keepalive)
                except queue.Empty:
                    yield {"type": "keepalive"}
                    continue
                yield event
                if event["type"] in ("done", "error"):
                    return
        finally:
            live.cancelled.set()  # the caller gone (a cancel, a close), or the stream at its end: nothing more is read
            live.queue.put({"type": "closed"})  # wakes a read still waiting in the executor, so no thread lingers

    return events()
