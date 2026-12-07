"""The client's transports to a host (docs/architecture/host.md, 1 and 7): one act per call, as a JSON payload that names its
case, through a runtime session of the client's own.

AgentCoreTransport invokes a runtime that takes JWT inbound auth, as the public AgentCore documentation gives it
("Authenticate and authorize with Inbound Auth and Outbound Auth", step 5, "Use bearer token to invoke your agent",
https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-oauth.html): an HTTPS POST to
https://bedrock-agentcore.<region>.amazonaws.com/runtimes/<runtime ARN, URL-encoded>/invocations?qualifier=<endpoint>,
with the access token as a bearer token in Authorization and the session id in
X-Amzn-Bedrock-AgentCore-Runtime-Session-Id. No SigV4: such a runtime takes no IAM-signed call.

The session id is the client's own (new_session_id): random, 33–256 characters, never derived from the case or the
user, and fresh for each sign-in and case. The platform pins a session to the user who first used it, so the session
never names the case: every act's payload does ("case": "case-<uuid>").

LocalTransport reaches the local host tool (in tools/, never in this package) on this machine, at the literal 127.0.0.1
only, and never through a proxy, whatever the environment sets (http_proxy, all_proxy, in either case).
AgentCoreTransport keeps the environment's proxy: an https call through it is a CONNECT tunnel, so TLS stays end to
end between the client and AgentCore.

An act that opens the agent's turn may be answered as a stream (text/event-stream): its typed events are read as
they arrive (Reply.events), each `data:` field a JSON value, decoded as UTF-8 (the one charset of server-sent events,
whatever the header says or leaves out) with an incremental decoder, so a character split across reads is whole. A
read that fails, or a stream that closes, ends the events: the caller sees no done and knows the stream was cut. An
act is sent once: no transport and no caller ever sends it again, since a second request would run the turn again.

Neither follows a redirect. A 3xx is the host's answer and a TransportError naming its status; no second request is
ever made, so the token is never sent to another location. TLS verification is never disabled. A token goes into the
Authorization header and nowhere else: never into a URL, a log line or an error message.
"""

from __future__ import annotations

import codecs
import http.client
import json
import re
import secrets
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Protocol

SESSION_HEADER = "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"
#: A case is named "case-" and a UUID (host design 1), in every act's payload.
CASE = re.compile(r"^case-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
#: A runtime session id, as the platform takes it: 33–256 characters.
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{32,255}$")
#: How much of a refusal's non-JSON body is shown.
SHOWN = 200
REGION = re.compile(r"^[a-z]{2}(-[a-z]+)+-[0-9]$")
RUNTIME_ARN = re.compile(r"^arn:aws[a-z-]*:bedrock-agentcore:(?P<region>[a-z0-9-]+):[0-9]{12}:runtime/[A-Za-z0-9_-]+$")
QUALIFIER = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LOOPBACK = "127.0.0.1"
#: How long one act may take, in seconds: an agent's turn can run for minutes.
TIMEOUT = 900


def new_session_id() -> str:
    """A fresh runtime session id from the system's secure source: "s-" and 64 hex digits, 66 characters."""
    return "s-" + secrets.token_hex(32)


class TransportError(Exception):
    """The host could not be reached, or did not answer with JSON. Its message never holds a token."""


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict
    #: A streamed act's typed events, read as they arrive; None for a JSON answer.
    events: Iterator[dict] | None = None


class Transport(Protocol):
    def invoke(self, session_id: str, payload: dict, token: str | None) -> Reply: ...


#: Sends one request and returns its status and body, or, for a stream, its status, content type and chunks as they
#: arrive (`sender` makes the default ones).
Send = Callable[[urllib.request.Request, float], tuple[Any, ...]]
STREAM = "text/event-stream"
#: Line ends in server-sent events: CRLF, LF or CR.
LINE_END = re.compile(r"\r\n|\r|\n")


def verified_context() -> ssl.SSLContext:
    """The system's trust store, the hostname checked: the standard library's default, never loosened."""
    context = ssl.create_default_context()
    if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
        raise TransportError("this Python's default TLS context does not verify certificates")
    return context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx is never followed: the standard library then answers it as itself, an HTTPError with its status."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def sender(*, proxies: bool) -> Send:
    """One request, through an opener that follows no redirect and verifies TLS; through the environment's proxy only
    if `proxies` (the https transport's CONNECT tunnel), else through none at all."""
    handlers: list = [_NoRedirect(), urllib.request.HTTPSHandler(context=verified_context())]
    if not proxies:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)

    def send(request: urllib.request.Request, timeout: float) -> tuple[Any, ...]:
        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:  # a refusal, or a redirect, is an answer: its status and body
            return error.code, error.read()
        kind = response.headers.get("Content-Type", "")
        if kind.split(";")[0].strip().lower() == STREAM:
            return response.status, kind, _chunks(response)
        with response:
            return response.status, response.read()

    return send


def _chunks(response: Any) -> Iterator[bytes]:
    """A response's body as it arrives, the connection closed at its end or when the reader stops."""
    try:
        while chunk := response.read1(65536):
            yield chunk
    finally:
        response.close()


def events(chunks: Iterable[bytes]) -> Iterator[dict]:
    """Server-sent events as JSON values, each event's data lines joined. UTF-8, decoded incrementally (a character
    split across chunks is whole, a malformed byte replaced); CRLF, LF and CR all end a line, a CR held back while it
    may be half a CRLF; comments and other fields skipped. A read that fails ends the events, as a cut stream does; a
    value that is not a JSON object is a typed error. Once the events end or the reader closes them, the chunks'
    source (the connection) is closed."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    pending, data = "", list[str]()

    def lines_of(text: str, final: bool) -> list[str]:
        nonlocal pending
        text = pending + text
        held = "\r" if text.endswith("\r") and not final else ""  # perhaps half a CRLF: kept for the next read
        *lines, rest = LINE_END.split(text[:-1] if held else text)
        pending = rest + held
        return lines

    def dispatch(lines: list[str]) -> Iterator[dict]:
        nonlocal data
        for line in lines:
            if line == "":
                if data:
                    yield _value("\n".join(data))
                    data = []
                continue
            name, _, value = line.partition(":")
            if name == "data":
                data.append(value[1:] if value.startswith(" ") else value)

    try:
        for chunk in chunks:
            yield from dispatch(lines_of(decoder.decode(chunk), final=False))
        yield from dispatch(lines_of(decoder.decode(b"", final=True), final=True))  # a CR held back ends its line
    except (OSError, http.client.HTTPException, urllib.error.URLError):
        return  # cut: the caller sees no end
    finally:  # the reader done or gone (a close, Ctrl-C): the connection is closed now, so the host sees it at once
        close = getattr(chunks, "close", None)
        if callable(close):
            close()


def _value(data: str) -> dict:
    try:
        value = json.loads(data)
    except ValueError:
        value = None
    if not isinstance(value, dict) or not isinstance(value.get("type"), str):
        return {"type": "error", "reason": "the host sent an event that is not a typed JSON object"}
    return value


def _post(send: Send, url: str, session_id: str, payload: dict, token: str | None, timeout: float) -> Reply:
    if not SESSION_ID.match(session_id):
        raise ValueError("a session id is 33–256 letters, digits, - and _")
    if not isinstance(payload.get("case"), str) or not CASE.match(payload["case"]):
        raise ValueError('every act names its case: "case": "case-<uuid>"')
    headers = {
        "Content-Type": "application/json",
        "Accept": f"application/json, {STREAM}",
        SESSION_HEADER: session_id,
        "Authorization": f"Bearer {token}",
    }
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        answer = send(request, timeout)
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", None) or type(error).__name__
        raise TransportError(f"the host at {url} could not be reached: {reason}") from None
    if len(answer) == 3:  # a stream: read as it arrives when it is the host's answer, else whole
        status, _, chunks = answer
        if 200 <= status < 300:
            return Reply(status, {}, events(chunks))
        raw = b"".join(chunks)
    else:
        status, raw = answer
    if 300 <= status < 400:
        raise TransportError(f"the host at {url} answered {status}, a redirect, which the client never follows")
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        if status >= 400:  # a refusal from before the host (the platform's, a proxy's): shown as one, capped
            text = raw.decode("utf-8", errors="replace").strip()[:SHOWN]
            return Reply(status, {"ok": False, "reasons": [f"answered {status}: {text}"]})
        raise TransportError(f"the host at {url} answered {status} without JSON") from None
    return Reply(status, body if isinstance(body, dict) else {"body": body})


class AgentCoreTransport:
    """A deployed host: an AgentCore runtime with JWT inbound auth, over HTTPS."""

    def __init__(
        self,
        region: str,
        runtime_arn: str,
        *,
        qualifier: str = "DEFAULT",
        send: Send | None = None,
        timeout: float = TIMEOUT,
    ):
        found = RUNTIME_ARN.match(runtime_arn)
        if not REGION.match(region) or found is None or found["region"] != region:
            raise ValueError("an AgentCore runtime is named by its region and its runtime ARN in that region")
        if not QUALIFIER.match(qualifier):
            raise ValueError("an endpoint qualifier is a name")
        escaped = urllib.parse.quote(runtime_arn, safe="")
        self.url = (
            f"https://bedrock-agentcore.{region}.amazonaws.com/runtimes/{escaped}/invocations?qualifier={qualifier}"
        )
        self.send, self.timeout = send or sender(proxies=True), timeout

    def invoke(self, session_id: str, payload: dict, token: str | None) -> Reply:
        if not token:
            raise ValueError("a deployed host takes an access token")
        return _post(self.send, self.url, session_id, payload, token, self.timeout)


class LocalTransport:
    """The local host tool on this machine: plain HTTP to the literal loopback address, nothing else."""

    def __init__(self, host: str = LOOPBACK, port: int = 8080, *, send: Send | None = None, timeout: float = TIMEOUT):
        if host != LOOPBACK:
            raise ValueError(f"the local transport reaches {LOOPBACK} only, not {host!r}")
        if not 0 < int(port) < 65536:
            raise ValueError("a port is 1–65535")
        self.url = f"http://{LOOPBACK}:{int(port)}/invocations"
        self.send, self.timeout = send or sender(proxies=False), timeout

    def invoke(self, session_id: str, payload: dict, token: str | None) -> Reply:
        if not token:
            raise ValueError("the local host takes an access token, as a deployed one does")
        return _post(self.send, self.url, session_id, payload, token, self.timeout)


__all__ = ["AgentCoreTransport", "LocalTransport", "Reply", "Transport", "TransportError", "SESSION_HEADER"]
