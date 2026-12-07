"""No AWS client before the first act (host/app.py build; docs/architecture/host.md 8): the runtime's V2 snapshot freezes the
process once and restores every session from it, so a client or credential made before `app.run()` would carry the
snapshot's into every session. Building the host and the app makes none; each act makes its own."""

import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))

import fixture_pack  # noqa: E402
from host_keys import CLIENT, ISSUER, Pool  # noqa: E402
from test_dynamodb import Dynamo  # noqa: E402

from workflow_kernel.host import app as host_app  # noqa: E402

CASE = f"case-{uuid.uuid4()}"


def settings(tmp_path):
    pack, chosen, methods = fixture_pack.make(tmp_path)  # the host's methods, and its systems' pack and set
    region, pool_id = ISSUER.split(".")[1], ISSUER.rsplit("/", 1)[1]
    return host_app.Settings(
        region=region,
        pool_id=pool_id,
        client_id=CLIENT,
        case_table="cases",
        directory_table="directory",
        bucket="lines",
        key="key",
        model="provider.model-v1",
        methods=methods,
        pack=pack,
        set=chosen,
    )


class Sessions:
    """Stands in for boto3's sessions: each one made, and each client asked of it, is recorded."""

    def __init__(self):
        self.made, self.clients, self.dynamo = 0, [], Dynamo()
        self.dynamo.tables["directory"] = {
            (("sub", '{"S": "sub-u1"}'),): {"sub": {"S": "sub-u1"}, "member": {"S": "u1"}}
        }

    def __call__(self):
        self.made += 1
        return self

    def client(self, service, region_name=None, config=None):
        self.clients.append(service)
        return self.dynamo if service == "dynamodb" else SimpleNamespace()


def test_building_makes_no_client_and_the_first_act_makes_its_own(tmp_path):
    sessions, pool = Sessions(), Pool()
    host, authenticate = host_app.build(settings(tmp_path), sessions=sessions, fetch=pool.fetch)
    invoke = host_app.handler(host, authenticate)
    assert (sessions.made, sessions.clients) == (0, [])  # nothing at start: no session, no client, no credential
    context = SimpleNamespace(session_id="s-" + "0" * 64, request_headers={"Authorization": pool.token(sub="sub-u1")})
    answer = invoke({"act": "open", "methods": ["m"], "case": CASE}, context)
    assert answer["ok"], answer
    assert sessions.made >= 1 and {"dynamodb", "s3"} <= set(sessions.clients)  # made by the act, inside the entrypoint
    made = sessions.made
    invoke({"act": "read", "case": CASE}, context)
    assert sessions.made > made  # and again for the next act: none is kept from one act to the next


def test_the_default_build_makes_no_boto3_session_either(tmp_path, monkeypatch):
    import boto3

    made = []
    monkeypatch.setattr(boto3.session, "Session", lambda *a, **k: made.append(1))
    monkeypatch.setattr(boto3, "client", lambda *a, **k: made.append(1))
    host_app.build(settings(tmp_path))
    assert made == []
