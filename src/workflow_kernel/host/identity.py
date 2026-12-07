"""Who is acting (host design §3): an Amazon Cognito access token, verified here before any identity is mapped, then
mapped to a case member through the directory.

The runtime's authorizer checks the token too; the host checks it again itself, deployed and locally alike, and never
reads a claim it has not verified: the signature (RS256, against the pool's JWKS, fetched from the discovery document
and cached, refetched once for an unknown key id), the issuer, `token_use` = access, `client_id`, `exp` and `nbf`.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import jwt

#: The leeway, in seconds, on exp and nbf: clocks differ a little, never more.
LEEWAY = 30
#: Each fetch of the discovery document or the key set gives up after this many seconds.
TIMEOUT = 5


class Refused(Exception):
    """The act is refused before the case is touched: no verified token, or no member for it."""


class Unmapped(Refused):
    """The token verifies, but its pool user has no member id in the directory."""


@dataclass(frozen=True)
class Identity:
    """A verified caller: the pool user's `sub`, its case member id, and its groups."""

    sub: str
    member: str
    groups: frozenset[str]


class Directory(Protocol):
    """The pool's users mapped to member ids, written by the provisioning script, read-only to the host."""

    def member_of(self, sub: str) -> str | None: ...


def issuer_of(region: str, pool_id: str) -> str:
    """An Amazon Cognito user pool's issuer; its discovery document is beneath it."""
    return f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"


def fetch_json(url: str) -> dict:
    """GET a JSON document over HTTPS only."""
    if not url.startswith("https://"):
        raise Refused(f"the identity provider's documents are fetched over HTTPS only, not {url!r}")
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response:  # noqa: S310 - https checked above
        return json.loads(response.read())


class Verifier:
    """Verifies one pool's access tokens for one app client."""

    def __init__(
        self,
        issuer: str,
        client_id: str,
        *,
        fetch: Callable[[str], dict] = fetch_json,
        leeway: int = LEEWAY,
    ):
        self.issuer, self.client_id, self.fetch, self.leeway = issuer, client_id, fetch, leeway
        self._keys: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        discovery = self.fetch(f"{self.issuer}/.well-known/openid-configuration")
        if discovery.get("issuer") != self.issuer:
            raise Refused("the discovery document names another issuer")
        keys = self.fetch(discovery["jwks_uri"]).get("keys", [])
        return {k["kid"]: jwt.PyJWK(k, algorithm="RS256").key for k in keys if k.get("kid") and k.get("kty") == "RSA"}

    def _key(self, kid: str):
        if self._keys is None:
            self._keys = self._load()
        if kid not in self._keys:  # a rotated key: refetch once
            self._keys = self._load()
        if kid not in self._keys:
            raise Refused("the token's key is not the pool's")
        return self._keys[kid]

    def verify(self, authorization: str | None) -> dict:
        """The verified claims of a `Bearer <access token>` header, or Refused."""
        if not authorization or not authorization.startswith("Bearer "):
            raise Refused("no bearer token")
        token = authorization.removeprefix("Bearer ").strip()
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as error:
            raise Refused("the token is malformed") from error
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise Refused("the token is not signed RS256 with a key id")
        try:
            claims = jwt.decode(
                token,
                self._key(header["kid"]),
                algorithms=["RS256"],
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "iat", "iss", "sub", "token_use", "client_id"], "verify_aud": False},
            )
        except jwt.PyJWTError as error:
            raise Refused(f"the token does not verify: {type(error).__name__}") from error
        if claims["token_use"] != "access":
            raise Refused("the token is not an access token")
        if claims["client_id"] != self.client_id:
            raise Refused("the token is another client's")
        return claims


def identify(verifier: Verifier, directory: Directory, authorization: str | None) -> Identity:
    """The verified caller, mapped to its member id; Refused for any failure, a sub with no member included."""
    claims = verifier.verify(authorization)
    member = directory.member_of(claims["sub"])
    if member is None:
        raise Unmapped("the pool user has no member id")
    groups = claims.get("cognito:groups") or []
    return Identity(claims["sub"], member, frozenset(g for g in groups if isinstance(g, str)))
