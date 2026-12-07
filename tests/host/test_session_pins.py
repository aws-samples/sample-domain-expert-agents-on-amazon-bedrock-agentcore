"""AgentCore Runtime's session pinning, modelled (tools/session_pins.py), in front of the real host on loopback: a
session id belongs to the first verified user who uses it, so each member reaches a case through a session of their
own, and the case is named by each act's payload (docs/architecture/host.md 1 and 7)."""

import json
import select
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest
import uvicorn
from host_keys import CLIENT, ISSUER, MappingDirectory, Pool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402
from session_pins import DENIED_BODY, error_body  # noqa: E402
from session_pins import platform as in_front  # noqa: E402

from workflow_kernel.adapters.scripted import say  # noqa: E402
from workflow_kernel.client.terminal import Terminal  # noqa: E402
from workflow_kernel.client.transport import LocalTransport, new_session_id  # noqa: E402
from workflow_kernel.host.acts import Host  # noqa: E402
from workflow_kernel.host.app import make_app  # noqa: E402
from workflow_kernel.host.identity import Verifier, identify  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

SESSION = "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"


class Agent:
    def step(self, request):
        return say("noted")


@pytest.fixture
def platform():
    """The host behind the modelled platform: pins on the verified token's sub, as the runtime's authorizer does."""
    pool = Pool()
    verifier = Verifier(ISSUER, CLIENT, fetch=pool.fetch)
    directory = MappingDirectory({"sub-u1": "u1", "sub-u2": "u2"})  # sub-u9 is a pool user with no member id
    stores: dict = {}
    host = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=Agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    app = in_front(make_app(host, lambda a: identify(verifier, directory, a)), lambda a: verifier.verify(a)["sub"])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    yield pool, server.servers[0].sockets[0].getsockname()[1], stores
    server.should_exit = True
    thread.join(timeout=10)


def raw(port, session, payload, token):
    """One request as bytes: its status, content type and body exactly."""
    headers = {"Content-Type": "application/json", SESSION: session}
    if token:
        headers["Authorization"] = token
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/invocations", data=json.dumps(payload).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.headers.get("Content-Type"), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type"), error.read()


def member(pool, sub):
    return lambda: pool.token(sub=sub).removeprefix("Bearer ")


def screen():
    """The client's view on a console that records its lines as plain text."""
    import io

    from rich.console import Console

    from workflow_kernel.client.view import View

    file = io.StringIO()
    view = View(Console(file=file, width=200, color_system=None, highlight=False, emoji=False))
    return view, lambda: [line.rstrip() for line in file.getvalue().splitlines() if line.strip()]


def test_two_members_act_on_one_case_each_through_a_session_of_their_own(platform):
    pool, port, stores = platform
    case = f"case-{uuid.uuid4()}"
    transport = LocalTransport(port=port)
    (v1, u1), (v2, u2) = screen(), screen()
    admin = Terminal(transport, case, member(pool, "sub-u1"), view=v1)
    other = Terminal(transport, case, member(pool, "sub-u2"), view=v2)
    assert admin.run(["/open m", "/bind u1 user", "/bind u2 r", "/quit"]) == 0
    assert other.run(["d is p", "/quit"]) == 0
    assert "noted" in u2() and not any(line.startswith("refused") for line in u1() + u2())
    assert admin.session_id() != other.session_id()
    assert any(b'"member":"u2"' in line and b"d is p" in line for line in stores[case].lines())


def test_a_session_another_user_pinned_is_refused_with_the_platforms_403(platform):
    pool, port, stores = platform
    case, shared = f"case-{uuid.uuid4()}", new_session_id()
    status, _, _ = raw(port, shared, {"act": "open", "methods": ["m"], "case": case}, pool.token(sub="sub-u1"))
    assert status == 200
    raw(port, shared, {"act": "bind", "member": "u2", "role": "r", "case": case}, pool.token(sub="sub-u1"))
    lines = len(list(stores[case].lines()))
    refused = raw(port, shared, {"act": "post", "text": "hi", "case": case}, pool.token(sub="sub-u2"))
    assert refused == (403, "application/json", DENIED_BODY) and DENIED_BODY == b'{"message":"Access denied."}'
    assert len(list(stores[case].lines())) == lines  # refused before the host: nothing appended
    again = raw(port, shared, {"act": "read", "case": case}, pool.token(sub="sub-u1"))
    assert again[0] == 200  # its own user, with a fresh token: still theirs


def test_a_pool_user_with_no_member_id_meets_the_platform_first_then_the_host(platform):
    pool, port, _ = platform
    case, pinned = f"case-{uuid.uuid4()}", new_session_id()
    raw(port, pinned, {"act": "open", "methods": ["m"], "case": case}, pool.token(sub="sub-u1"))
    assert raw(port, pinned, {"act": "read", "case": case}, pool.token(sub="sub-u9")) == (
        403,
        "application/json",
        DENIED_BODY,
    )
    status, _, body = raw(port, new_session_id(), {"act": "read", "case": case}, pool.token(sub="sub-u9"))
    assert (status, json.loads(body)) == (200, {"ok": False, "reasons": ["the pool user is not a member"]})


def test_a_token_that_does_not_verify_passes_to_the_hosts_refusal(platform):
    pool, port, _ = platform
    pinned = new_session_id()
    raw(port, pinned, {"act": "read", "case": f"case-{uuid.uuid4()}"}, pool.token(sub="sub-u1"))
    forged = Pool().token(sub="sub-u2")  # signed by a key the pool never published
    status, _, body = raw(port, pinned, {"act": "read", "case": f"case-{uuid.uuid4()}"}, forged)
    assert (status, json.loads(body)) == (200, {"ok": False, "reasons": ["the request is not authenticated"]})
    status, _, body = raw(port, pinned, {"act": "read", "case": f"case-{uuid.uuid4()}"}, None)
    assert (status, json.loads(body)["ok"]) == (200, False)


def test_the_client_shows_the_platforms_refusal(platform):
    pool, port, _ = platform
    case = f"case-{uuid.uuid4()}"
    view, out = screen()
    first = Terminal(LocalTransport(port=port), case, member(pool, "sub-u1"), view=view)
    first.run(["/open m", "/quit"])
    second = Terminal(LocalTransport(port=port), case, member(pool, "sub-u2"), view=view)
    second._sessions[(case, 0)] = first.session_id()  # forced onto the first member's session, as a shared id would be
    second.run(["/read", "/quit"])
    assert "refused: Access denied." in out()


class Faulty:
    def step(self, request):
        raise RuntimeError("the model client broke: SECRET-detail")


#: A case whose store fails: a fault inside the host on an act that answers JSON.
BROKEN = f"case-{uuid.uuid4()}"


def test_the_platforms_refusal_waits_for_the_whole_request_so_the_caller_reads_it(platform):
    """The 403 is sent only once the request's body is read. A refusal sent while the body is still arriving closes
    the connection on unread bytes, which resets it, and the caller loses the 403 to a ConnectionResetError."""
    pool, port, _ = platform
    shared = new_session_id()
    raw(port, shared, {"act": "read", "case": f"case-{uuid.uuid4()}"}, pool.token(sub="sub-u1"))
    body = json.dumps({"act": "read", "case": f"case-{uuid.uuid4()}"}).encode()
    head = (
        f"POST /invocations HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
        f"{SESSION}: {shared}\r\nAuthorization: {pool.token(sub='sub-u2')}\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    ).encode()
    with socket.create_connection(("127.0.0.1", port), timeout=10) as conn:
        conn.sendall(head)  # the headers alone: the body is still on its way
        early, _, _ = select.select([conn], [], [], 0.5)
        assert early == []  # nothing is answered before the body is read
        conn.sendall(body)
        answer = b""
        while chunk := conn.recv(65536):
            answer += chunk
    assert answer.startswith(b"HTTP/1.1 403 ") and answer.endswith(DENIED_BODY)


@pytest.fixture
def faulty():
    """The host behind the modelled platform, its agent failing (a fault in a streamed act) and one case's store
    failing (a fault in a JSON act)."""
    pool = Pool()
    verifier = Verifier(ISSUER, CLIENT, fetch=pool.fetch)
    directory = MappingDirectory({"sub-u1": "u1"})
    stores: dict = {}

    def store_for(case):
        if case == BROKEN:
            raise RuntimeError("the store broke: SECRET-detail")
        return stores.setdefault(case, MemoryStore())

    host = Host(
        store_for,
        clock=TickingClock(),
        agent=Faulty,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    app = in_front(make_app(host, lambda a: identify(verifier, directory, a)), lambda a: verifier.verify(a)["sub"])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    yield pool, server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(timeout=10)


def test_a_fault_inside_the_host_reaches_the_caller_as_the_platforms_424_its_cause_in_the_log_only(faulty, caplog):
    """A JSON act's fault is the platform's 424; a streamed act's is its typed error event, the stream's end. Either
    way the cause reaches the log alone."""
    from workflow_kernel.host.stream import FAULT

    pool, port = faulty
    case, session, token = f"case-{uuid.uuid4()}", new_session_id(), pool.token(sub="sub-u1")
    for act in ({"act": "open", "methods": ["m"]}, {"act": "bind", "member": "u1", "role": "user"}):
        assert raw(port, session, {**act, "case": case}, token)[0] == 200
    status, kind, body = raw(port, session, {"act": "post", "text": "hello", "case": case}, token)
    assert status == 200 and kind.startswith("text/event-stream") and b"SECRET" not in body
    assert body.endswith(
        ("data: " + json.dumps({"type": "error", "reason": FAULT}, ensure_ascii=False) + "\n\n").encode()
    )
    status, kind, body = raw(port, session, {"act": "read", "case": BROKEN}, token)
    assert (status, kind, body) == (424, "application/json", error_body(500))
    assert body == (
        b'{"message":"Received error (500) from runtime. Please check your CloudWatch logs for more information."}'
    )
    assert b"SECRET" not in body and any(
        "SECRET" in str(r.exc_info) or "SECRET" in r.getMessage() for r in caplog.records
    )


def test_the_client_shows_the_platforms_424_by_its_message(faulty):
    pool, port = faulty
    case, (view, out) = f"case-{uuid.uuid4()}", screen()
    t = Terminal(LocalTransport(port=port), case, member(pool, "sub-u1"), view=view)
    t.run(["/open m", "/bind u1 user", "hello", "/quit"])
    assert any(line.startswith("refused: the host failed during the act;") for line in out())  # the stream's error
    Terminal(LocalTransport(port=port), BROKEN, member(pool, "sub-u1"), view=view).run(["/read", "/quit"])
    assert any(line.startswith("refused: Received error (500) from runtime.") for line in out())
    assert not any("SECRET" in line for line in out())


def test_the_containers_own_error_body_is_never_sent_on():
    """At the ASGI level, where nothing caps what is sent: after the platform's 424, not one byte of the container's own
    answer follows."""
    import asyncio

    from session_pins import RuntimeErrors

    async def container(scope, receive, send):
        await send({"type": "http.response.start", "status": 500, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"error": "SECRET cause"}', "more_body": True})
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    sent = []

    async def record(message):
        sent.append(message)

    asyncio.run(RuntimeErrors(container)({"type": "http", "path": "/invocations"}, None, record))
    assert [m["type"] for m in sent] == ["http.response.start", "http.response.body"]
    assert sent[0]["status"] == 424 and sent[1]["body"] == error_body(500)
    assert not any(b"SECRET" in m.get("body", b"") for m in sent)


def test_a_success_passes_through_the_platform_untouched():
    import asyncio

    from session_pins import RuntimeErrors

    async def container(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"ok": false, "reasons": ["no"]}'})

    sent = []

    async def record(message):
        sent.append(message)

    asyncio.run(RuntimeErrors(container)({"type": "http", "path": "/invocations"}, None, record))
    assert sent[0]["status"] == 200 and sent[1]["body"] == b'{"ok": false, "reasons": ["no"]}'
