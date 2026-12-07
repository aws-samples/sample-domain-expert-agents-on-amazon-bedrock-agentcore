"""A streamed act (host/stream.py): typed events ending in exactly one done or one error; the same journal as the JSON
act; the reply's bytes; keep-alives in silence; a fault's cause in the log alone; the cap; and a caller that goes."""

import asyncio
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))

import pytest  # noqa: E402
from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.host.acts import OPENERS, Host, disconnect_reason  # noqa: E402
from workflow_kernel.host.identity import Identity  # noqa: E402
from workflow_kernel.host.stream import FAULT, stream  # noqa: E402
from workflow_kernel.kernel.audit import audit  # noqa: E402
from workflow_kernel.kernel.conversation import ModelReply  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

CASE = "case-00000000-0000-4000-8000-000000000001"
ADMIN = Identity("sub-u1", "u1", frozenset({OPENERS}))
REPLY = "The date is **2026-12-24** — café 🙂\n\n- one\n- two"


def turn():
    """Two steps: a working note with a tool call, then the reply."""
    return [call(("focus", {"stage": "m.a"}), text="Let me look."), ModelReply(text=REPLY, usage={"input": 5})]


class Drive:
    """An async generator driven from a test, one item at a time, on a loop of its own: `close` is the caller's
    going away."""

    def __init__(self, stream):
        self.stream, self.loop = stream, asyncio.new_event_loop()

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return self.loop.run_until_complete(self.stream.__anext__())
        except StopAsyncIteration:
            self.loop.close()
            raise StopIteration from None

    def close(self):
        if not self.loop.is_closed():
            self.loop.run_until_complete(self.stream.aclose())
            self.loop.close()


def streamed(*args, **kwargs):
    return Drive(stream(*args, **kwargs))


def host(agent, stores, **options):
    return Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
        **options,
    )


def opened(h):
    for act in ({"act": "open", "methods": ["m"]}, {"act": "bind", "member": "u1", "role": "user"}):
        assert h.handle(ADMIN, {**act, "case": CASE})["ok"]


def post(text="Please settle d."):
    return {"act": "post", "text": text, "case": CASE}


def lines(stores):
    return list(stores[CASE].lines())


def test_a_streamed_act_has_the_json_acts_journal_and_ends_in_one_done_with_its_answer():
    json_stores, streamed_stores = {}, {}
    plain = host(lambda: Scripted(turn()), json_stores)
    live = host(lambda: Scripted(turn()), streamed_stores)
    opened(plain)
    opened(live)
    answer = plain.handle(ADMIN, post())
    events = list(streamed(live, ADMIN, post()))
    assert lines(streamed_stores) == lines(json_stores)  # the journal line for line
    assert [e["type"] for e in events] == ["text", "step", "text", "step", "done"]
    assert events[:4] == [
        {"type": "text", "step": 1, "delta": "Let me look."},
        {"type": "step", "step": 1, "calls": 1},
        {"type": "text", "step": 2, "delta": REPLY},
        {"type": "step", "step": 2, "calls": 0},
    ]
    done = events[-1]
    assert {k: done[k] for k in answer} == answer  # exactly the JSON act's answer
    assert done["reply"] == REPLY and done["reply_step"] == 2 and done["usage"]["input"] == 5
    assert done["stages"]["m.a"] == {"state": "active", "waits_on": done["stages"]["m.a"]["waits_on"]}
    assert set(done) - set(answer) == {"type", "stages", "reply_step", "usage"}


class Writer:
    """A model that streams: its reply's text given to the sink in the deltas it is told, gated if asked."""

    def __init__(self, deltas, gate=None, calls=()):
        self.deltas, self.gate, self.calls, self.on_text = list(deltas), gate, calls, None
        self.stopped = threading.Event()

    def streaming(self, on_text):
        self.on_text = on_text
        return self

    def step(self, request):
        try:
            for i, delta in enumerate(self.deltas):
                if self.gate is not None and i:
                    self.gate(i)
                self.on_text(delta)
        except BaseException:
            self.stopped.set()
            raise
        return ModelReply(text="".join(self.deltas), calls=self.calls)


def test_the_reply_is_the_deltas_of_its_step_byte_for_byte_and_the_journals_message():
    data = REPLY.encode()
    for cut in range(1, len(REPLY)):
        deltas = [REPLY[:cut], REPLY[cut:]]
        stores = {}
        h = host(lambda deltas=deltas: Writer(deltas), stores)
        opened(h)
        events = list(streamed(h, ADMIN, post()))
        done = events[-1]
        joined = "".join(e["delta"] for e in events if e["type"] == "text" and e["step"] == done["reply_step"])
        assert joined == done["reply"] == REPLY and joined.encode() == data
        journaled = h.handle(ADMIN, {"act": "events", "since": 0, "case": CASE})["events"]
        (message,) = [e for e in journaled if e["kind"] == "message.posted" and e["data"].get("agent") == "yes"]
        assert message["data"]["text"] == REPLY  # the journal's message, the same bytes


def test_a_silent_act_sends_keep_alives_until_its_done():
    pause = threading.Event()

    class Slow:
        def step(self, request):
            pause.wait(0.5)
            return say("at last")

    h = host(Slow, {})
    opened(h)
    events = list(streamed(h, ADMIN, post(), keepalive=0.05))
    assert [e["type"] for e in events].count("keepalive") >= 3
    assert events[-1]["type"] == "done" and events[-1]["reply"] == "at last"


def test_a_fault_ends_the_stream_in_one_typed_error_its_cause_in_the_log_alone(caplog):
    class Broken:
        def step(self, request):
            raise RuntimeError("the model client broke: SECRET-detail")

    h = host(Broken, {})
    opened(h)
    events = list(streamed(h, ADMIN, post()))
    assert events == [{"type": "error", "reason": FAULT}]
    assert any("SECRET" in str(r.exc_info) for r in caplog.records)


def test_an_act_the_host_refuses_ends_in_a_done_with_ok_false():
    h = host(lambda: Scripted([say("never")]), {})
    opened(h)
    stranger = Identity("sub-u9", "u9", frozenset())
    (done,) = list(streamed(h, stranger, post()))
    assert done["type"] == "done" and done["ok"] is False and done["reasons"] == ["the member is not bound in the case"]
    assert done["reply_step"] is None and done["usage"] == {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}


def test_the_acts_cap_still_cuts_a_streamed_act():
    clock = [0.0]

    class Long:
        def step(self, request):
            clock[0] += 400.0
            return call(("focus", {"stage": "m.a"}), text="working")

    h = host(Long, {}, act_seconds=600, monotonic=lambda: clock[0])
    opened(h)
    done = list(streamed(h, ADMIN, post()))[-1]
    assert done["type"] == "done" and done["cut"] is True and "600-second cap" in done["reasons"][-1]


def caller_goes(after, deltas=("one ", "two ", "three ", "four "), calls=()):
    """A streamed act whose caller goes once it has read `after` events: the act stops, its lock is freed."""
    stores, workers = {}, []
    gate = threading.Event()
    writer = Writer(list(deltas), gate=lambda i: gate.wait(5), calls=calls)
    h = host(lambda: writer, stores)
    opened(h)
    events = streamed(h, ADMIN, post(), started=workers.append)
    read = [next(events) for _ in range(after)]
    events.close()  # the caller has gone: the SDK closes the generator
    gate.set()
    (worker,) = workers
    worker.join(timeout=5)
    assert not worker.is_alive()  # the act has ended
    assert not audit(lines(stores)).findings  # every event it committed is whole
    journaled = h.handle(ADMIN, {"act": "events", "since": 0, "case": CASE})["events"]
    replies = [e for e in journaled if e["kind"] == "message.posted" and e["data"].get("agent") == "yes"]
    return read, writer, replies, h, stores


def test_a_caller_that_goes_mid_reply_stops_the_act_at_its_next_delta_and_frees_the_lock():
    read, writer, replies, h, stores = caller_goes(after=1)
    assert read == [{"type": "text", "step": 1, "delta": "one "}]
    assert writer.stopped.is_set() and replies == []  # stopped at a delta: no reply journaled
    again = host(lambda: Scripted([say("back")]), stores)
    assert again.handle(ADMIN, post("and now?"))["reply"] == "back"  # the lock was released


def test_a_caller_that_goes_between_steps_stops_the_act_at_its_next_check():
    class Two:
        def __init__(self):
            self.steps = 0

        def step(self, request):
            self.steps += 1
            time.sleep(0.2)
            return call(("focus", {"stage": "m.a"}), text="first") if self.steps == 1 else say("second")

    stores, workers = {}, []
    two = Two()
    h = host(lambda: two, stores)
    opened(h)
    events = streamed(h, ADMIN, post(), started=workers.append)
    assert [next(events)["type"] for _ in range(2)] == ["text", "step"]
    events.close()
    workers[0].join(timeout=5)
    assert not workers[0].is_alive() and two.steps <= 2  # stopped at its next check, wherever the close met it
    assert not audit(lines(stores)).findings
    journaled = h.handle(ADMIN, {"act": "events", "since": 0, "case": CASE})["events"]
    assert not [e for e in journaled if e["kind"] == "message.posted" and e["data"].get("agent") == "yes"]


def test_a_gone_caller_is_checked_before_each_step_starts():
    from types import SimpleNamespace

    from workflow_kernel.host.acts import ActCap, ActCapReached, Disconnected
    from workflow_kernel.kernel.agent.context import Attempts, Cap

    started = []

    class Model:
        def step(self, request):
            started.append(request)
            return say("x")

    def gone():
        raise Disconnected("the caller has gone")

    turn = SimpleNamespace(check=gone, cap=Cap(1e9, lambda: 0.0, 60.0, ActCapReached), bound=None, attempts=Attempts())
    request = SimpleNamespace(runtime=SimpleNamespace(context=turn), model=Model(), override=lambda model: request)
    with pytest.raises(Disconnected):
        ActCap().wrap_model_call(request, lambda request: request.model.step("request"))
    assert started == []  # no model call began


def test_a_caller_that_goes_before_any_text_stops_the_act_and_the_reason_says_so():
    stores, workers, answers = {}, [], []

    class Waits:
        def step(self, request):
            time.sleep(0.3)
            return say("too late")

    h = host(Waits, stores)
    opened(h)
    original = h.handle

    def handle(identity, payload, live=None):
        answers.append(original(identity, payload, live=live))
        return answers[-1]

    h.handle = handle
    events = streamed(h, ADMIN, post(), keepalive=0.05, started=workers.append)
    assert next(events) == {"type": "keepalive"}
    events.close()
    workers[0].join(timeout=5)
    assert answers[-1]["cut"] is True and answers[-1]["reasons"][-1] == disconnect_reason()


@pytest.mark.parametrize("act", ["read", "events", "open", "join", "bind", "unbind"])
def test_only_the_acts_that_open_a_turn_stream(act):
    from workflow_kernel.host.app import handler

    h = host(lambda: Scripted([]), {})
    answer = handler(h, lambda authorization: ADMIN)({"act": act, "case": CASE}, None)
    assert isinstance(answer, dict)
    turned = handler(h, lambda authorization: ADMIN)(post(), None)
    assert hasattr(turned, "__anext__") and hasattr(turned, "aclose")  # an async generator: the SDK's direct path
    asyncio.run(turned.aclose())
