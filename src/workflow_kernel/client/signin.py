"""Signing in to the user pool (docs/architecture/host.md, 3 and 7): Cognito's password flow through the AWS SDK alone.

`InitiateAuth` with USER_PASSWORD_AUTH; `RespondToAuthChallenge` for NEW_PASSWORD_REQUIRED (a first sign-in) and for
SOFTWARE_TOKEN_MFA (a user who enrolled TOTP; the pool allows it); any other challenge is refused by name. The access
token is refreshed with REFRESH_TOKEN_AUTH before it expires, and the user signs in again once the refresh token
lapses. Signing out revokes the refresh token at the pool (`RevokeToken`) and forgets every token.

What is secret stays out of everything written:
- the password, a first sign-in's new password and a TOTP code are read with getpass, passed to the one call that
  needs each, and kept nowhere: never in argv, the environment, a file, a log or an error message;
- the tokens live in this process's memory only, and no repr shows them;
- the Cognito client is the SDK's own, with no endpoint override, so the call goes over the SDK's TLS;
- the AWS SDK's loggers (botocore, boto3, urllib3) are pinned at WARNING whatever the root level, before any call:
  botocore logs request bodies, a password among them, at DEBUG.
"""

from __future__ import annotations

import getpass
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

#: The SDK's loggers, pinned so that no DEBUG record of a request body is ever made.
AWS_LOGGERS = ("botocore", "boto3", "urllib3", "s3transfer")
#: Refresh this many seconds before the access token expires.
SKEW = 60
#: At most this many challenges in one sign-in (a new password, then a TOTP code).
CHALLENGES = 3


class SignInError(Exception):
    """Signing in did not succeed. Its message names the pool's error code or challenge, never a secret."""

    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


def pin_aws_loggers() -> None:
    """Hold every AWS SDK logger, and each child logger already made, at WARNING or above."""
    for name in list(logging.Logger.manager.loggerDict):
        if any(name == root or name.startswith(root + ".") for root in AWS_LOGGERS):
            logger = logging.getLogger(name)
            if logger.level < logging.WARNING:
                logger.setLevel(logging.WARNING)
    for root in AWS_LOGGERS:
        logging.getLogger(root).setLevel(max(logging.getLogger(root).level, logging.WARNING))


def cognito_client(region: str) -> Any:
    """The SDK's Cognito client for `region`: its own endpoint and TLS, the SDK's loggers pinned first."""
    pin_aws_loggers()
    import boto3

    return boto3.client("cognito-idp", region_name=region)


@dataclass
class Tokens:
    """The pool's tokens, in memory only; repr shows the expiry alone."""

    access: str = field(repr=False)
    id: str = field(repr=False)
    refresh: str = field(repr=False)
    expires_at: float = 0.0


def _code(error: Exception) -> str:
    response = getattr(error, "response", None) or {}
    return str(response.get("Error", {}).get("Code") or type(error).__name__)


class Session:
    """One user's sign-in to the pool through its one app client, and the tokens it holds."""

    def __init__(
        self,
        cognito: Any,
        client_id: str,
        username: str,
        *,
        prompt: Callable[[str], str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        skew: float = SKEW,
    ):
        if not client_id or not username:
            raise ValueError("a sign-in names the app client and the user")
        self.cognito, self.client_id, self.username = cognito, client_id, username
        self.prompt = prompt if prompt is not None else getpass.getpass  # looked up now, not at import
        self.clock, self.skew = clock, skew
        self.tokens: Tokens | None = None
        #: How many times the user has signed in (not refreshed): each sign-in gets runtime sessions of its own.
        self.generation = 0

    def __repr__(self) -> str:
        return f"Session({self.username!r}, signed in: {self.tokens is not None})"

    # ------------------------------------------------------------------ the calls

    def _call(self, operation: str, **request: Any) -> dict:
        pin_aws_loggers()  # again before each call: something may have lowered them since
        try:
            return getattr(self.cognito, operation)(ClientId=self.client_id, **request)
        except Exception as error:  # the SDK's error carries the pool's code; the request is dropped with it
            code = _code(error)
            raise SignInError(f"{operation} refused: {code}", code) from None

    def sign_in(self) -> None:
        """Sign in with the user's password, answering a first sign-in's new password and a TOTP code if asked."""
        answer = self._call(
            "initiate_auth",
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": self.username, "PASSWORD": self.prompt(f"password for {self.username}: ")},
        )
        answered = 0
        while challenge := answer.get("ChallengeName"):  # each one answered, or refused by name in _response
            if answered == CHALLENGES:
                raise SignInError("the pool kept asking for more")
            answer = self._call(
                "respond_to_auth_challenge",
                ChallengeName=challenge,
                Session=answer.get("Session", ""),
                ChallengeResponses={"USERNAME": self.username, **self._response(challenge)},
            )
            answered += 1
        self._hold(answer)
        self.generation += 1

    def _response(self, challenge: str) -> dict:
        if challenge == "NEW_PASSWORD_REQUIRED":
            new = self.prompt("a new password, for this first sign-in: ")
            if new != self.prompt("the new password again: "):
                raise SignInError("the new passwords differ")
            return {"NEW_PASSWORD": new}
        if challenge == "SOFTWARE_TOKEN_MFA":
            return {"SOFTWARE_TOKEN_MFA_CODE": self.prompt("the code from your authenticator app: ")}
        raise SignInError(f"the pool asks {challenge}, which this client does not answer")

    def _hold(self, answer: dict, refresh: str | None = None) -> None:
        result = answer.get("AuthenticationResult") or {}
        access, id_token = result.get("AccessToken"), result.get("IdToken")
        refresh = result.get("RefreshToken") or refresh
        if not (access and id_token and refresh):
            raise SignInError("the pool returned no tokens")
        self.tokens = Tokens(access, id_token, refresh, self.clock() + float(result.get("ExpiresIn", 0)))

    def refresh(self) -> None:
        """A new access token from the refresh token; once that lapses, the user signs in again."""
        if self.tokens is None:
            return self.sign_in()
        try:
            answer = self._call(
                "initiate_auth", AuthFlow="REFRESH_TOKEN_AUTH", AuthParameters={"REFRESH_TOKEN": self.tokens.refresh}
            )
        except SignInError as error:
            if error.code != "NotAuthorizedException":  # the refresh token lapsed or was revoked
                raise
            self.tokens = None
            return self.sign_in()
        self._hold(answer, refresh=self.tokens.refresh)

    def access_token(self) -> str:
        """The current access token, refreshed first if it expires within the skew."""
        if self.tokens is None:
            self.sign_in()
        elif self.clock() >= self.tokens.expires_at - self.skew:
            self.refresh()
        assert self.tokens is not None
        return self.tokens.access

    def sign_out(self) -> str | None:
        """Revoke the refresh token at the pool (RevokeToken, which also ends the access and ID tokens issued from
        it), then hold no token. None once revoked; the pool's error code if the revoke failed, the tokens forgotten
        all the same."""
        if self.tokens is None:
            return None
        refresh, self.tokens = self.tokens.refresh, None  # forgotten first, whatever the pool answers
        try:
            self._call("revoke_token", Token=refresh)
        except SignInError as error:
            return error.code
        return None
