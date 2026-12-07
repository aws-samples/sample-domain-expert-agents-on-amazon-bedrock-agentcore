"""The host's own token check (host design §3): it verifies a Cognito access token itself before it maps any
identity, deployed and locally alike, and refuses anything else."""

import time

import jwt
import pytest
from host_keys import CLIENT, ISSUER, MappingDirectory, Pool

from workflow_kernel.host.identity import Refused, Verifier, fetch_json, identify, issuer_of


def verifier(pool, **more):
    return Verifier(ISSUER, CLIENT, fetch=pool.fetch, **more)


def test_a_valid_access_token_verifies_and_maps_to_its_member(pool):
    found = identify(verifier(pool), MappingDirectory({"sub-u1": "u1"}), pool.token())
    assert (found.sub, found.member, found.groups) == ("sub-u1", "u1", frozenset({"case-openers"}))


@pytest.mark.parametrize("authorization", [None, "", "Basic abc", "Bearer", "Bearer not-a-token"])
def test_no_bearer_token_or_a_malformed_one_is_refused(pool, authorization):
    with pytest.raises(Refused):
        verifier(pool).verify(authorization)


def test_a_token_from_another_pool_is_refused():
    ours, theirs = Pool(), Pool(issuer=ISSUER.replace("TESTPOOL", "OTHERPOOL"), kid="k-other")
    with pytest.raises(Refused, match="key is not the pool's"):  # another pool's key id: never ours
        verifier(ours).verify(theirs.token(kid="k-other", iss=ISSUER))
    imposter = Pool()  # the same key id and issuer claimed, signed with a key the pool never published
    with pytest.raises(Refused, match="does not verify"):
        verifier(ours).verify(imposter.token())
    with pytest.raises(Refused, match="does not verify"):  # our key, another issuer
        verifier(ours).verify(ours.token(iss=theirs.issuer))


def test_a_token_for_another_client_or_of_another_use_is_refused(pool):
    with pytest.raises(Refused, match="another client"):
        verifier(pool).verify(pool.token(client_id="other-client"))
    with pytest.raises(Refused, match="not an access token"):
        verifier(pool).verify(pool.token(token_use="id"))
    with pytest.raises(Refused, match="does not verify"):  # a claim the pool always sets is missing
        verifier(pool).verify(pool.token(client_id=None))


def test_exp_and_nbf_are_checked_with_a_small_leeway(pool):
    now = int(time.time())
    with pytest.raises(Refused, match="does not verify"):
        verifier(pool).verify(pool.token(exp=now - 120))
    with pytest.raises(Refused, match="does not verify"):
        verifier(pool).verify(pool.token(nbf=now + 120))
    assert verifier(pool).verify(pool.token(exp=now - 10))["sub"] == "sub-u1"  # within the leeway


def test_only_rs256_with_a_key_id_is_accepted(pool):
    hs = jwt.encode({"sub": "sub-u1", "iss": ISSUER}, "s" * 32, algorithm="HS256", headers={"kid": "k1"})
    with pytest.raises(Refused, match="RS256"):
        verifier(pool).verify("Bearer " + hs)
    unsigned = jwt.encode({"sub": "sub-u1"}, None, algorithm="none")
    with pytest.raises(Refused, match="RS256"):
        verifier(pool).verify("Bearer " + unsigned)


def test_an_unknown_key_id_refetches_the_key_set_once(pool):
    check = verifier(pool)
    check.verify(pool.token())
    assert len(pool.fetches) == 2  # the discovery document and the key set, once
    check.verify(pool.token())
    assert len(pool.fetches) == 2  # cached
    pool.add_key("k2")  # a rotation
    assert check.verify(pool.token(kid="k2"))["sub"] == "sub-u1"
    assert len(pool.fetches) == 4  # refetched once
    stranger = Pool()
    stranger.keys = {"k3": stranger.keys["k1"]}
    with pytest.raises(Refused, match="key is not the pool's"):
        check.verify(stranger.token(kid="k3"))
    assert len(pool.fetches) == 6  # once more for the unknown key, never in a loop


def test_a_discovery_document_naming_another_issuer_is_refused(pool):
    real = pool.fetch
    pool.fetch = lambda url: {**real(url), "issuer": "https://elsewhere.example"} if "openid" in url else real(url)
    with pytest.raises(Refused, match="another issuer"):
        verifier(pool).verify(pool.token())


def test_the_documents_are_fetched_over_https_only():
    with pytest.raises(Refused, match="HTTPS only"):
        fetch_json("http://cognito-idp.eu-central-1.amazonaws.com/x/.well-known/openid-configuration")
    assert (
        issuer_of("eu-central-1", "eu-central-1_X") == "https://cognito-idp.eu-central-1.amazonaws.com/eu-central-1_X"
    )


def test_a_pool_user_with_no_member_id_is_refused(pool):
    with pytest.raises(Refused, match="no member id"):
        identify(verifier(pool), MappingDirectory({}), pool.token())
