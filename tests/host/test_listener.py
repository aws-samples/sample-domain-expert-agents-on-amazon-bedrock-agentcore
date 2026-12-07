"""The host on a real socket (host design §2, §3, §4): the SDK's app with the one entrypoint, served on loopback, and
the order of checks a deployment is verified by, run locally against a local signing key standing in for a pool:
no token, then another pool's or another client's token, then a pool user not bound in the case, and only then a
bound member's act."""

import json
import shutil
import socket
import subprocess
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

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402

from workflow_kernel.adapters.scripted import say  # noqa: E402
from workflow_kernel.host import app as host_app  # noqa: E402
from workflow_kernel.host.acts import Host  # noqa: E402
from workflow_kernel.host.identity import Verifier, identify  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

SESSION = "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"
CASE_ID = f"case-{uuid.uuid4()}"


class Reply:
    def step(self, request):
        return say("noted")


@pytest.fixture(scope="module")
def served():
    pool = Pool()
    directory = MappingDirectory({"sub-u1": "u1", "sub-u2": "u2", "sub-u3": "u3"})
    verifier = Verifier(ISSUER, CLIENT, fetch=pool.fetch)
    stores: dict = {}
    host = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=Reply,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    app = host_app.make_app(host, lambda authorization: identify(verifier, directory, authorization))
    server = uvicorn.Server(uvicorn.Config(app, host=host_app.LOOPBACK, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started
    port = server.servers[0].sockets[0].getsockname()[1]
    yield pool, port, stores
    server.should_exit = True
    thread.join(timeout=10)


def invoke(port, payload, token=None, case=CASE_ID, session=None):
    """One act on `case` (in its payload), through `session` (a fresh one if none: each caller has its own)."""
    headers = {"Content-Type": "application/json", SESSION: session or f"s-{uuid.uuid4().hex}{uuid.uuid4().hex}"}
    payload = {**payload, "case": case} if case is not None else payload
    if token:
        headers["Authorization"] = token
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/invocations", data=json.dumps(payload).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.headers.get("Content-Type", "").startswith("text/event-stream"):  # a streamed act: its done
                from workflow_kernel.client.transport import events

                (done,) = [e for e in events([response.read()]) if e["type"] in ("done", "error")]
                return response.status, {k: v for k, v in done.items() if k != "type"}
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_the_order_of_checks_holds_on_a_real_listener(served):
    pool, port, stores = served
    # the host's own refusals: returned results, the SDK's success response; the platform's denials come before it
    unauthenticated = (200, {"ok": False, "reasons": ["the request is not authenticated"]})
    # (a) no token
    assert invoke(port, {"act": "open"}) == unauthenticated
    # (b) another pool's token, and another client's of this pool
    other = Pool(issuer="https://cognito-idp.eu-central-1.amazonaws.com/eu-central-1_OTHERPOOL")
    assert invoke(port, {"act": "open"}, other.token()) == unauthenticated
    forged = Pool()  # this pool's issuer, another key: a token it never signed
    assert invoke(port, {"act": "open"}, forged.token()) == unauthenticated
    assert invoke(port, {"act": "open"}, pool.token(client_id="another-client")) == unauthenticated
    assert invoke(port, {"act": "open"}, pool.token(token_use="id")) == unauthenticated
    assert CASE_ID not in stores  # nothing refused so far reached the case
    # the admin opens the case and binds u2; u3 is a pool user and a member id, bound to nothing here
    assert invoke(port, {"act": "open", "methods": ["m"]}, pool.token(sub="sub-u1"))[1]["ok"]
    assert invoke(port, {"act": "bind", "member": "u2", "role": "r"}, pool.token(sub="sub-u1"))[1]["ok"]
    lines = len(list(stores[CASE_ID].lines()))
    # (c) a valid user of the pool not bound in the case, and one with no member id
    status, body = invoke(port, {"act": "post", "text": "hello"}, pool.token(sub="sub-u3", **{"cognito:groups": None}))
    assert (status, body["ok"], body["reasons"], body["events"]) == (
        200,
        False,
        ["the member is not bound in the case"],
        [],
    )
    assert invoke(port, {"act": "post", "text": "hello"}, pool.token(sub="sub-u9")) == (
        200,
        {"ok": False, "reasons": ["the pool user is not a member"]},
    )
    assert len(list(stores[CASE_ID].lines())) == lines
    # (d) only then: a bound member's act
    status, body = invoke(port, {"act": "post", "text": "d is p"}, pool.token(sub="sub-u2", **{"cognito:groups": None}))
    assert status == 200 and body["ok"] and body["reply"] == "noted"
    assert body["events"][0]["data"]["member"] == "u2"


def test_an_act_that_names_no_case_is_refused_before_any_store(served):
    pool, port, stores = served
    before = dict(stores)
    for case in (None, "", "case-1", "../case", f"case-{uuid.uuid4()}/x", 7):
        status, body = invoke(port, {"act": "open", "methods": ["m"]}, pool.token(), case=case)
        assert (status, body) == (200, {"ok": False, "reasons": ['the act names no case: "case": "case-<uuid>"']}), case
    assert stores == before  # no store was even made for them


def test_the_case_is_the_payloads_whatever_the_session_says(served):
    pool, port, stores = served
    named, other = f"case-{uuid.uuid4()}", f"case-{uuid.uuid4()}"
    status, body = invoke(port, {"act": "open", "methods": ["m"]}, pool.token(sub="sub-u1"), case=named, session=other)
    assert status == 200 and body["ok"]
    assert named in stores and other not in stores  # the session id, a case-shaped one here, is never the case


def test_the_listener_is_on_loopback_only(served):
    _, port, _ = served
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # no packet is sent: this only picks the outward interface
        outward = probe.getsockname()[0]
    except OSError:
        outward = None
    finally:
        probe.close()
    if outward and not outward.startswith("127."):
        with pytest.raises(OSError):
            socket.create_connection((outward, port), timeout=2).close()
    lsof = shutil.which("lsof")
    if lsof:
        import os

        listening = subprocess.run(
            [lsof, "-nP", "-a", "-p", str(os.getpid()), "-iTCP", "-sTCP:LISTEN"], capture_output=True, text=True
        ).stdout
        ours = [line for line in listening.splitlines() if f":{port} " in line + " "]
        assert ours and all(f"127.0.0.1:{port}" in line for line in ours), listening


def test_the_address_defaults_to_loopback_and_is_always_passed(monkeypatch):
    assert host_app.bind_address({}) == "127.0.0.1"
    assert host_app.bind_address({"WORKFLOW_KERNEL_HOST": ""}) == "127.0.0.1"
    assert host_app.bind_address({"WORKFLOW_KERNEL_HOST": "0.0.0.0"}) == "0.0.0.0"
    monkeypatch.setenv("DOCKER_CONTAINER", "1")  # the SDK alone would pick every interface here
    ran = []

    class App:
        def run(self, port, host):
            ran.append((port, host))

    host_app.serve(App(), host_app.bind_address({}), 8080)
    assert ran == [(8080, "127.0.0.1")]
    with pytest.raises(ValueError):
        host_app.serve(App(), "", 8080)


def test_no_debug_actions_answer_before_the_handler(served):
    _, port, _ = served
    status, body = invoke(port, {"_agent_core_app_action": "ping_status"})
    assert (status, body["ok"]) == (200, False)  # a debug action would answer here; the handler's refusal does
    assert body["reasons"] == ["the request is not authenticated"]


def test_a_fault_inside_the_host_is_left_to_the_sdk_and_no_status_is_the_hosts(caplog):
    """The handler sets no status and catches no fault: a refusal is a returned result, a fault is the SDK's to
    answer (and the platform's 424 reaches the caller; tests/host/test_session_pins.py shows it end to end)."""
    from types import SimpleNamespace

    import pytest

    from workflow_kernel.host.identity import Identity

    class Broken:
        def handle(self, identity, payload):
            raise RuntimeError("the case table x is unreachable")

    def host_app_refuse():
        from workflow_kernel.host.identity import Refused

        raise Refused("no bearer token")

    invoke = host_app.handler(Broken(), lambda authorization: Identity("s", "u1", frozenset()))
    context = SimpleNamespace(session_id=CASE_ID, request_headers={"Authorization": "Bearer x"})
    with pytest.raises(RuntimeError, match="unreachable"):
        invoke({"act": "read", "case": CASE_ID}, context)
    unauthenticated = host_app.handler(Broken(), lambda authorization: host_app_refuse())
    assert unauthenticated({"act": "read"}, context) == {"ok": False, "reasons": ["the request is not authenticated"]}
    source = Path(host_app.__file__).read_text()
    assert "status_code" not in source and "JSONResponse" not in source
