"""A local signing key standing in for a pool's, and its discovery document and JWKS, for the host's tests."""

import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://cognito-idp.eu-central-1.amazonaws.com/eu-central-1_TESTPOOL"
CLIENT = "test-client-id"


class Pool:
    """A pool's keys and documents, served by `fetch` without any network; it counts its fetches."""

    def __init__(self, issuer=ISSUER, kid="k1"):
        self.issuer, self.keys, self.fetches = issuer, {}, []
        self.add_key(kid)

    def add_key(self, kid):
        self.keys[kid] = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def fetch(self, url):
        self.fetches.append(url)
        if url == f"{self.issuer}/.well-known/openid-configuration":
            return {"issuer": self.issuer, "jwks_uri": f"{self.issuer}/.well-known/jwks.json"}
        if url == f"{self.issuer}/.well-known/jwks.json":
            keys = []
            for kid, key in self.keys.items():
                public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
                keys.append({**public, "kid": kid, "alg": "RS256", "use": "sig"})
            return {"keys": keys}
        raise AssertionError(f"unexpected fetch {url}")

    def token(self, kid="k1", **claims):
        now = int(time.time())
        body = {
            "sub": "sub-u1",
            "iss": self.issuer,
            "client_id": CLIENT,
            "token_use": "access",
            "iat": now,
            "exp": now + 900,
            "cognito:groups": ["case-openers"],
            **claims,
        }
        body = {k: v for k, v in body.items() if v is not None}
        return "Bearer " + jwt.encode(body, self.keys[kid], algorithm="RS256", headers={"kid": kid})


class MappingDirectory:
    """A directory of pool users as a mapping, `sub` → member id: test data standing in for the directory table."""

    def __init__(self, members):
        self.members = dict(members)

    def member_of(self, sub):
        return self.members.get(sub)
