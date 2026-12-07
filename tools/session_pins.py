"""What AgentCore Runtime does in front of the container, modelled for local runs and tests: its session pinning, and
its replacement of a container's error answers. Never part of the package or its image.

The platform pins a runtimeSessionId to the user who first used it. A later request on that session by another user
is refused before the host is reached: HTTP 403, `Content-Type: application/json`, body `{"message":"Access denied."}`
(the public AgentCore troubleshooting entry "AccessDeniedException when I reuse a session ID on V2"; the exact response
as observed on the deployed runtime). The SDK's local server does not pin, so without this model no local path shows
the behaviour.

PinnedSessions is a Starlette middleware. For each POST to /invocations, it reads the session id and verifies the
bearer token, as the platform's JWT authorizer does: the signature, iss, client_id, token_use, exp and nbf. It does
not look the token up in the host's directory, since the platform pins before the host. It then pins the session to
the token's `sub`, or refuses the request if the session is pinned to another `sub`.

A request whose token does not verify passes through to the host, which answers its own refusal.

RuntimeErrors replaces any answer from the container whose status is not 2xx, as the deployed runtime does: the caller
gets HTTP 424, `Content-Type: application/json`, body `{"message":"Received error (<status>) from runtime. Please check
your CloudWatch logs for more information."}`, and nothing of the container's own body. `platform` puts both in front
of an app, the pinning outermost, since the platform pins before the container is reached.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

SESSION_HEADER = b"x-amzn-bedrock-agentcore-runtime-session-id"
#: The platform's refusal, byte for byte.
DENIED_STATUS = 403
DENIED_BODY = b'{"message":"Access denied."}'
#: The platform's answer to a container's non-2xx answer, byte for byte.
ERROR_STATUS = 424


def error_body(status: int) -> bytes:
    return (
        b'{"message":"Received error (%d) from runtime. Please check your CloudWatch logs for more information."}'
        % status
    )


class PinnedSessions:
    """ASGI middleware: `sub_of(authorization)` gives a verified token's `sub`, or raises if the token does not
    verify."""

    def __init__(self, app: Any, sub_of: Callable[[str | None], str]):
        self.app, self.sub_of = app, sub_of
        self.pins: dict[str, str] = {}
        self.guard = threading.Lock()

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != "/invocations" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        session = headers.get(SESSION_HEADER, b"").decode("latin-1")
        authorization = headers.get(b"authorization")
        try:
            sub = self.sub_of(authorization.decode("latin-1") if authorization is not None else None)
        except Exception:  # no verified token: the platform's authorizer, and here the host, answer it
            return await self.app(scope, receive, send)
        with self.guard:
            owner = self.pins.setdefault(session, sub)
        if owner != sub:
            # The whole request is read before the refusal, as the platform reads it: a connection closed on bytes
            # still unread is reset, and the caller would lose the 403 to the reset.
            while (await receive()).get("more_body"):
                pass
            await send(
                {
                    "type": "http.response.start",
                    "status": DENIED_STATUS,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(DENIED_BODY)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": DENIED_BODY})
            return
        return await self.app(scope, receive, send)


class RuntimeErrors:
    """ASGI middleware: a non-2xx answer from the app reaches the caller as the platform's 424, its body replaced."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        replaced = False

        async def guarded(message):
            nonlocal replaced
            if message["type"] == "http.response.start" and not 200 <= message["status"] < 300:
                replaced = True
                body = error_body(message["status"])
                await send(
                    {
                        "type": "http.response.start",
                        "status": ERROR_STATUS,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode()),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
            if replaced:  # the container's own body never reaches the caller
                return
            await send(message)

        return await self.app(scope, receive, guarded)


def platform(app: Any, sub_of: Callable[[str | None], str]) -> Any:
    """Put the platform's behaviours in front of a BedrockAgentCoreApp: its 424 on the container's errors, and, before
    the container is reached, its session pinning."""
    app.add_middleware(RuntimeErrors)
    app.add_middleware(PinnedSessions, sub_of=sub_of)  # added last, so it runs first
    return app
