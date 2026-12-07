"""The client's transports (client/transport.py, docs/architecture/host.md 1 and 7): the AgentCore invocation URL from the
public documentation, a bearer token in Authorization only, the case's session id, HTTPS with TLS verified, and a
local transport to the literal 127.0.0.1 only. One test runs the local transport against the real host on loopback."""

import json
import logging
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import pytest

from workflow_kernel.client import transport as t
from workflow_kernel.client.transport import AgentCoreTransport, LocalTransport, Reply, TransportError

REGION = "eu-central-1"
ACCOUNT = "0" * 12  # a placeholder account, built so that no account-shaped literal is in the tree
ARN = f"arn:aws:bedrock-agentcore:eu-central-1:{ACCOUNT}:runtime/workflow_kernel_host-Ab12Cd34Ef"
CASE = f"case-{uuid.uuid4()}"
SID = t.new_session_id()
TOKEN = "eyJ.access-token-SECRET.sig"


class Recorder:
    def __init__(self, status=200, body=b'{"ok": true}', error=None):
        self.requests, self.status, self.body, self.error = [], status, body, error

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return self.status, self.body


def test_the_invocation_url_is_the_documented_one_with_the_arn_encoded():
    sent = Recorder()
    transport = AgentCoreTransport(REGION, ARN, send=sent)
    assert transport.url == (
        f"https://bedrock-agentcore.{REGION}.amazonaws.com/runtimes/"
        f"{urllib.parse.quote(ARN, safe='')}/invocations?qualifier=DEFAULT"
    )
    assert transport.invoke(SID, {"case": CASE, "act": "read"}, TOKEN) == Reply(200, {"ok": True})
    ((request, timeout),) = sent.requests
    assert request.get_method() == "POST" and request.full_url == transport.url and timeout == t.TIMEOUT
    assert request.get_header("Authorization") == f"Bearer {TOKEN}"
    assert request.get_header(t.SESSION_HEADER.capitalize()) == SID  # the client's own session, never the case
    assert json.loads(request.data) == {"case": CASE, "act": "read"}
    assert TOKEN not in request.full_url
    assert not any(h.lower() in ("x-amz-date", "x-amz-security-token") for h in request.headers)  # no SigV4


def test_only_a_runtime_arn_in_its_own_region_and_a_named_endpoint():
    for region, arn in (
        ("eu-central-1", ARN.replace("eu-central-1", "us-east-1")),
        ("eu-central-1/x", ARN),
        ("evil.example.com#", ARN),
        (REGION, f"arn:aws:iam::{ACCOUNT}:role/x"),
        (REGION, ARN + "/../x"),
    ):
        with pytest.raises(ValueError):
            AgentCoreTransport(region, arn)
    with pytest.raises(ValueError):
        AgentCoreTransport(REGION, ARN, qualifier="DEFAULT&x=1")


def test_a_deployed_host_is_reached_with_a_token_a_session_id_and_a_case_only():
    transport = AgentCoreTransport(REGION, ARN, send=Recorder())
    with pytest.raises(ValueError):
        transport.invoke(SID, {"case": CASE, "act": "read"}, None)
    for session in ("s-short", "", "s-" + "x" * 255, f"{SID}/x", "-" + SID[1:]):  # 33–256, letters, digits, - and _
        with pytest.raises(ValueError):
            transport.invoke(session, {"case": CASE, "act": "read"}, TOKEN)
    for payload in ({"act": "read"}, {"act": "read", "case": "case-1"}, {"act": "read", "case": f"{CASE}/x"}):
        with pytest.raises(ValueError):
            transport.invoke(SID, payload, TOKEN)


def test_tls_is_verified():
    context = t.verified_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    source = open(t.__file__, encoding="utf-8").read()
    assert (
        "CERT_NONE" not in source
        and "_create_unverified_context" not in source
        and "check_hostname = False" not in source
    )


def test_a_refusal_is_the_hosts_answer_and_an_unreachable_host_names_no_token(caplog):
    caplog.set_level(logging.DEBUG)
    refused = AgentCoreTransport(REGION, ARN, send=Recorder(401, b'{"ok": false, "reasons": ["no"]}'))
    assert refused.invoke(SID, {"case": CASE, "act": "read"}, TOKEN) == Reply(401, {"ok": False, "reasons": ["no"]})
    down = AgentCoreTransport(REGION, ARN, send=Recorder(error=urllib.error.URLError("connection refused")))
    with pytest.raises(TransportError) as error:
        down.invoke(SID, {"case": CASE, "act": "read"}, TOKEN)
    assert TOKEN not in str(error.value) and error.value.__cause__ is None and error.value.__suppress_context__
    garbled = AgentCoreTransport(REGION, ARN, send=Recorder(200, b"<html>not json</html>"))
    with pytest.raises(TransportError, match="without JSON"):
        garbled.invoke(SID, {"case": CASE, "act": "read"}, TOKEN)
    assert TOKEN not in caplog.text


def test_the_local_transport_reaches_the_literal_loopback_only():
    for host in ("localhost", "0.0.0.0", "::1", "127.0.0.2", "192.168.0.2", ""):
        with pytest.raises(ValueError):
            LocalTransport(host, 8080)
    assert LocalTransport(port=18080).url == "http://127.0.0.1:18080/invocations"
    with pytest.raises(ValueError):
        LocalTransport(port=0)


def test_the_local_transport_carries_acts_to_the_real_host_on_loopback(tmp_path):
    """The payload contract end to end: open, post and events through the client's transport to the host's app."""
    import sys
    from pathlib import Path

    import uvicorn

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))
    from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged

    from workflow_kernel.adapters.scripted import say
    from workflow_kernel.host.acts import OPENERS, Host
    from workflow_kernel.host.app import make_app
    from workflow_kernel.host.identity import Identity
    from workflow_kernel.kernel.folders import MemoryFolder

    class Agent:
        def step(self, request):
            return say("noted")

    stores: dict = {}
    host = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=Agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    member = Identity("local", "u1", frozenset({OPENERS}))
    server = uvicorn.Server(
        uvicorn.Config(make_app(host, lambda a: member), host="127.0.0.1", port=0, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    try:
        local = LocalTransport(port=server.servers[0].sockets[0].getsockname()[1])
        assert local.invoke(SID, {"case": CASE, "act": "open", "methods": ["m"]}, TOKEN).body["ok"]
        assert local.invoke(SID, {"case": CASE, "act": "bind", "member": "u1", "role": "user"}, TOKEN).body["ok"]
        posted = local.invoke(SID, {"case": CASE, "act": "post", "text": "hello"}, TOKEN)
        streamed = list(posted.events or [])
        assert posted.status == 200 and [e["type"] for e in streamed] == ["text", "step", "done"]
        assert streamed[0]["delta"] == "noted" and streamed[-1]["reply"] == "noted"
        events = local.invoke(SID, {"case": CASE, "act": "events", "since": 0}, TOKEN).body["events"]
        assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    finally:
        server.should_exit = True
        thread.join(timeout=10)


# --------------------------------------------------------------------------- real loopback servers: redirects, proxies


class Server:
    """An HTTP server on 127.0.0.1 that records every request it receives and answers each with `answer(path)`."""

    def __init__(self, answer):
        import http.server

        received = self.received = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def handle_one(self):
                length = int(self.headers.get("Content-Length") or 0)
                received.append((self.command, self.path, dict(self.headers), self.rfile.read(length)))
                status, headers, body = answer(self.path)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_HEAD = do_PUT = handle_one

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def ok(path):
    return 200, {"Content-Type": "application/json"}, b'{"ok": true}'


@pytest.fixture
def no_proxy_env(monkeypatch):
    for name in (
        "http_proxy",
        "HTTP_PROXY",
        "https_proxy",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
        "no_proxy",
        "NO_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_neither_transport_follows_a_redirect_and_no_second_request_is_made(code, no_proxy_env):
    second = Server(ok)
    redirector = Server(lambda path: (code, {"Location": f"http://127.0.0.1:{second.port}/stolen"}, b""))
    try:
        local = LocalTransport(port=redirector.port)
        with pytest.raises(TransportError, match=f"answered {code}, a redirect"):
            local.invoke(SID, {"case": CASE, "act": "read"}, TOKEN)
        deployed = AgentCoreTransport(REGION, ARN)  # its own sender, aimed at the loopback redirector
        request = urllib.request.Request(
            f"http://127.0.0.1:{redirector.port}/invocations",
            data=b"{}",
            headers={"Authorization": f"Bearer {TOKEN}"},
            method="POST",
        )
        status, _ = deployed.send(request, 10)
        assert status == code
        assert len(redirector.received) == 2 and second.received == []  # one request each; the token went nowhere else
    finally:
        redirector.close()
        second.close()


@pytest.mark.parametrize("variable", ["http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"])
def test_the_local_transport_never_goes_through_a_proxy(variable, no_proxy_env):
    target, proxy = Server(ok), Server(ok)
    try:
        no_proxy_env.setenv(variable, f"http://127.0.0.1:{proxy.port}")
        urllib.request.install_opener(None)  # the standard library's own opener, if any is used, is built afresh now
        reply = LocalTransport(port=target.port).invoke(SID, {"case": CASE, "act": "read"}, TOKEN)
        assert reply == Reply(200, {"ok": True})
        assert proxy.received == [] and len(target.received) == 1
        method, path, headers, body = target.received[0]
        assert (method, path, headers["Authorization"], json.loads(body)) == (
            "POST",
            "/invocations",
            f"Bearer {TOKEN}",
            {"case": CASE, "act": "read"},
        )
    finally:
        target.close()
        proxy.close()


def test_a_refusal_from_before_the_host_is_shown_as_one():
    platform = AgentCoreTransport(REGION, ARN, send=Recorder(403, b'{"message":"Access denied."}'))
    assert platform.invoke(SID, {"case": CASE, "act": "read"}, TOKEN) == Reply(403, {"message": "Access denied."})
    gateway = AgentCoreTransport(REGION, ARN, send=Recorder(502, b"<html>bad gateway</html>" + b"x" * 500))
    reply = gateway.invoke(SID, {"case": CASE, "act": "read"}, TOKEN)
    assert reply.status == 502 and reply.body["ok"] is False
    assert reply.body["reasons"][0].startswith("answered 502: <html>bad gateway</html>")
    assert len(reply.body["reasons"][0]) <= len("answered 502: ") + t.SHOWN


def test_each_session_id_is_fresh_random_and_within_the_platforms_bounds():
    made = {t.new_session_id() for _ in range(200)}
    assert len(made) == 200
    assert all(t.SESSION_ID.match(s) and 33 <= len(s) <= 256 for s in made)


def test_the_local_host_takes_a_token_as_a_deployed_one_does():
    local = LocalTransport(port=18080, send=Recorder())
    for token in (None, ""):
        with pytest.raises(ValueError, match="access token"):
            local.invoke(SID, {"case": CASE, "act": "read"}, token)
