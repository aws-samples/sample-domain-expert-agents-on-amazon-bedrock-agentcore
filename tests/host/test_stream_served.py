"""A streamed act served for real: the SDK's own app on uvicorn, behind the platform model (tools/session_pins.py), read
by the client's transport over loopback. The text arrives as it is written, in many chunks, before the act ends; a
caller that closes its connection mid-stream stops the act through the SDK's teardown; nothing is sent twice."""

import http.client
import json
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest
import uvicorn
from host_keys import CLIENT, ISSUER, MappingDirectory, Pool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402
from session_pins import platform as in_front  # noqa: E402

from workflow_kernel.client.transport import LocalTransport, new_session_id  # noqa: E402
from workflow_kernel.host.acts import Host  # noqa: E402
from workflow_kernel.host.app import make_app  # noqa: E402
from workflow_kernel.host.identity import Verifier, identify  # noqa: E402
from workflow_kernel.kernel.audit import audit  # noqa: E402
from workflow_kernel.kernel.conversation import ModelReply  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

DELTAS = [f"part {i} — é🙂 " for i in range(40)]


class Gated:
    """A streaming model: each delta waits for its turn (`release`), so a test controls when text is written. It notes
    when the sink stops it."""

    def __init__(self):
        self.allowed = threading.Semaphore(0)
        self.written = 0
        self.stopped = threading.Event()

    def streaming(self, on_text):
        self.on_text = on_text
        return self

    def release(self, n=1):
        for _ in range(n):
            self.allowed.release()

    def step(self, request):
        try:
            for delta in DELTAS:
                if not self.allowed.acquire(timeout=10):
                    raise TimeoutError("never released")
                self.on_text(delta)
                self.written += 1
        except BaseException:
            self.stopped.set()
            raise
        return ModelReply(text="".join(DELTAS))


@pytest.fixture
def served():
    pool = Pool()
    verifier = Verifier(ISSUER, CLIENT, fetch=pool.fetch)
    stores: dict = {}
    model = Gated()
    host = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=lambda: model,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    directory = MappingDirectory({"sub-u1": "u1"})
    app = in_front(make_app(host, lambda a: identify(verifier, directory, a)), lambda a: verifier.verify(a)["sub"])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    case = f"case-{uuid.uuid4()}"
    token = pool.token(sub="sub-u1", **{"cognito:groups": ["case-openers"]}).removeprefix("Bearer ")
    transport = LocalTransport(port=port)
    session = new_session_id()
    for act in ({"act": "open", "methods": ["m"]}, {"act": "bind", "member": "u1", "role": "user"}):
        assert transport.invoke(session, {**act, "case": case}, token).body["ok"]
    yield {"port": port, "case": case, "token": token, "session": session, "model": model, "stores": stores}
    server.should_exit = True
    thread.join(timeout=10)


def test_the_text_arrives_as_it_is_written_in_many_chunks_before_the_act_ends(served):
    model = served["model"]
    transport = LocalTransport(port=served["port"])
    reply = transport.invoke(served["session"], {"act": "post", "text": "go", "case": served["case"]}, served["token"])
    assert reply.status == 200 and reply.events is not None
    model.release()
    first = next(reply.events)
    assert first == {"type": "text", "step": 1, "delta": DELTAS[0]}
    assert model.written == 1  # the rest is not written yet: nothing was held back until the end
    model.release(len(DELTAS) - 1)
    rest = list(reply.events)
    texts = [first] + [e for e in rest if e["type"] == "text"]
    assert [e["delta"] for e in texts] == DELTAS and rest[-1]["type"] == "done"
    assert rest[-1]["reply"] == "".join(DELTAS)


def test_a_caller_that_closes_its_connection_mid_stream_stops_the_act_through_the_sdk(served):
    model = served["model"]
    body = json.dumps({"act": "post", "text": "go", "case": served["case"]})
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {served['token']}",
        "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": served["session"],
    }
    connection = http.client.HTTPConnection("127.0.0.1", served["port"], timeout=10)
    connection.request("POST", "/invocations", body=body, headers=headers)
    response = connection.getresponse()
    assert response.status == 200 and response.headers["Content-Type"].startswith("text/event-stream")
    model.release(2)
    assert b"part 0" in response.read1(65536)
    connection.sock.close()  # the caller goes, mid-reply
    connection.close()
    closed = time.monotonic()
    for _ in range(len(DELTAS)):  # the model goes on writing, a delta every 50 ms, until the act stops it
        model.release()
        if model.stopped.wait(0.05):
            break
    assert model.stopped.is_set(), "the act did not stop after its caller went"
    assert time.monotonic() - closed < 2 and model.written <= 4  # at the in-flight delta, not on a timer
    deadline = time.monotonic() + 10  # the case lock is released as the act unwinds: the next act is served
    while True:
        answer = LocalTransport(port=served["port"]).invoke(
            served["session"], {"act": "events", "since": 0, "case": served["case"]}, served["token"]
        )
        if answer.body.get("ok") or time.monotonic() > deadline:
            break
        time.sleep(0.05)
    assert answer.body["ok"]
    assert not audit(list(served["stores"][served["case"]].lines())).findings
    assert not [e for e in answer.body["events"] if e["kind"] == "message.posted" and e["data"].get("agent") == "yes"]


def test_a_streamed_act_is_sent_once_even_when_its_stream_is_cut(served):
    """The client never sends an act again: one POST, whatever becomes of its stream."""
    import urllib.request

    sent = []
    transport = LocalTransport(port=served["port"])
    send = transport.send

    def counted(request: urllib.request.Request, timeout: float):
        sent.append(json.loads(request.data)["act"])
        return send(request, timeout)

    transport.send = counted
    reply = transport.invoke(served["session"], {"act": "post", "text": "go", "case": served["case"]}, served["token"])
    served["model"].release()
    assert next(reply.events)["type"] == "text"
    reply.events.close()  # the reader stops: the stream is cut
    assert sent == ["post"]


def test_a_consumer_that_stops_reading_without_closing_never_holds_the_act_back(served):
    """On the platform a proxy holds the socket: a reader that stops but keeps the connection open. The act is not held
    by it: the queue is unbounded, so the act runs to its end (within its cap), and its events and reply stand."""
    model = served["model"]
    body = json.dumps({"act": "post", "text": "go", "case": served["case"]})
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {served['token']}",
        "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": served["session"],
    }
    connection = http.client.HTTPConnection("127.0.0.1", served["port"], timeout=10)
    connection.request("POST", "/invocations", body=body, headers=headers)
    response = connection.getresponse()
    model.release()
    assert b"part 0" in response.read1(65536)  # then it reads no more, and keeps the connection open
    started = time.monotonic()
    model.release(len(DELTAS))
    deadline = started + 10
    while model.written < len(DELTAS) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert model.written == len(DELTAS) and not model.stopped.is_set()  # the act wrote its whole reply
    transport = LocalTransport(port=served["port"])
    while time.monotonic() < deadline:  # and ended: its lock released, its reply journaled
        answer = transport.invoke(
            served["session"], {"act": "events", "since": 0, "case": served["case"]}, served["token"]
        )
        replies = [e for e in answer.body.get("events", []) if e["kind"] == "message.posted" and e["data"].get("agent")]
        if replies:
            break
        time.sleep(0.05)
    assert replies and replies[-1]["data"]["text"] == "".join(DELTAS)
    assert time.monotonic() - started < 10
    connection.close()
