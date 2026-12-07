"""Sign-in (client/signin.py, docs/architecture/host.md 3 and 7): Cognito's password flow through the AWS SDK, against the
SDK's own client with its Stubber (no network, no credentials). The password, a first sign-in's new password, a TOTP
code and every token go to the calls that need them and appear in nothing written: no log record at any level, no
output, no file under the home or the run folder, no repr and no error message."""

import getpass
import logging
import os
import sys
from pathlib import Path

import pytest
from botocore.stub import Stubber

from workflow_kernel.client import signin
from workflow_kernel.client.signin import AWS_LOGGERS, Session, SignInError, cognito_client, pin_aws_loggers

REGION = "eu-central-1"
CLIENT = "client-id-1"
USER = "ada"
PASSWORD = "Pw-first-0123456789-SECRET"
NEW_PASSWORD = "Pw-new-9876543210-SECRET"
CODE = "424242"
ACCESS = ["access-token-ONE-0000", "access-token-TWO-1111", "access-token-THREE-2222"]
ID = ["id-token-ONE-0000", "id-token-TWO-1111", "id-token-THREE-2222"]
REFRESH = ["refresh-token-ONE-0000", "refresh-token-TWO-1111"]
SECRETS = [PASSWORD, NEW_PASSWORD, CODE, *ACCESS, *ID, *REFRESH]
S1, S2 = "challenge-session-one-0000", "challenge-session-two-1111"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """No credentials and no AWS config in reach, a fresh home, a run folder as the working directory, and every log
    record at every level written to a file in it as well as captured."""
    for name in list(os.environ):
        if name.startswith("AWS_"):
            monkeypatch.delenv(name)
    home, run = tmp_path / "home", tmp_path / "run"
    home.mkdir()
    run.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(home / "none"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(home / "none"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.chdir(run)
    root = logging.getLogger()
    handler = logging.FileHandler(run / "everything.log")
    handler.setLevel(logging.DEBUG)
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield tmp_path
    root.removeHandler(handler)
    handler.close()
    root.setLevel(level)


def written(tmp_path, caplog, capsys) -> str:
    out = capsys.readouterr()
    files = [p.read_text(errors="replace") for p in tmp_path.rglob("*") if p.is_file()]
    return "\n".join([caplog.text, out.out, out.err, *files])


def result(i, refresh=True):
    out = {"AccessToken": ACCESS[i], "IdToken": ID[i], "ExpiresIn": 900, "TokenType": "Bearer"}
    if refresh:
        out["RefreshToken"] = REFRESH[i]
    return {"AuthenticationResult": out}


def prompts(*answers):
    asked, given = [], list(answers)

    def prompt(text):
        asked.append(text)
        return given.pop(0)

    return prompt, asked


def test_a_first_sign_in_with_a_new_password_and_a_totp_code_then_refresh_then_sign_in_again(isolated, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    cognito = cognito_client(REGION)
    clock = [1000.0]
    prompt, asked = prompts(PASSWORD, NEW_PASSWORD, NEW_PASSWORD, CODE, PASSWORD)
    session = Session(cognito, CLIENT, USER, prompt=prompt, clock=lambda: clock[0])
    with Stubber(cognito) as stub:
        stub.add_response(
            "initiate_auth",
            {"ChallengeName": "NEW_PASSWORD_REQUIRED", "Session": S1, "ChallengeParameters": {}},
            {
                "ClientId": CLIENT,
                "AuthFlow": "USER_PASSWORD_AUTH",
                "AuthParameters": {"USERNAME": USER, "PASSWORD": PASSWORD},
            },
        )
        stub.add_response(
            "respond_to_auth_challenge",
            {"ChallengeName": "SOFTWARE_TOKEN_MFA", "Session": S2},
            {
                "ClientId": CLIENT,
                "ChallengeName": "NEW_PASSWORD_REQUIRED",
                "Session": S1,
                "ChallengeResponses": {"USERNAME": USER, "NEW_PASSWORD": NEW_PASSWORD},
            },
        )
        stub.add_response(
            "respond_to_auth_challenge",
            result(0),
            {
                "ClientId": CLIENT,
                "ChallengeName": "SOFTWARE_TOKEN_MFA",
                "Session": S2,
                "ChallengeResponses": {"USERNAME": USER, "SOFTWARE_TOKEN_MFA_CODE": CODE},
            },
        )
        assert session.access_token() == ACCESS[0]
        clock[0] += 900 - 30  # within the skew of the expiry: refreshed before use
        stub.add_response(
            "initiate_auth",
            result(1, refresh=False),
            {"ClientId": CLIENT, "AuthFlow": "REFRESH_TOKEN_AUTH", "AuthParameters": {"REFRESH_TOKEN": REFRESH[0]}},
        )
        assert session.access_token() == ACCESS[1]
        assert session.tokens.refresh == REFRESH[0]  # a refresh keeps the refresh token
        clock[0] += 900
        stub.add_client_error("initiate_auth", "NotAuthorizedException", "Refresh Token has expired")
        stub.add_response(
            "initiate_auth",
            {"AuthenticationResult": {**result(2, refresh=False)["AuthenticationResult"], "RefreshToken": REFRESH[1]}},
            {
                "ClientId": CLIENT,
                "AuthFlow": "USER_PASSWORD_AUTH",
                "AuthParameters": {"USERNAME": USER, "PASSWORD": PASSWORD},
            },
        )
        assert session.access_token() == ACCESS[2]  # the refresh token lapsed: the user signed in again
        stub.assert_no_pending_responses()
    assert len(asked) == 5 and not any(s in text for text in asked for s in SECRETS)
    logging.getLogger("workflow_kernel").debug("a record after sign-in: %r %r", session, session.tokens)
    everything = written(isolated, caplog, capsys)
    assert "a record after sign-in" in everything  # the scan reads what was logged, at DEBUG, to the file too
    for secret in SECRETS:
        assert secret not in everything, secret
        assert secret not in repr(session) and secret not in repr(session.tokens)
        assert secret not in " ".join(sys.argv) and all(secret not in v for v in os.environ.values())


def test_the_sdk_loggers_are_pinned_at_warning_whatever_the_root_level(isolated):
    for name in ("botocore", "botocore.endpoint", "boto3", "urllib3.connectionpool"):
        logging.getLogger(name).setLevel(logging.DEBUG)
    cognito_client(REGION)
    for name in AWS_LOGGERS:
        assert logging.getLogger(name).level >= logging.WARNING
    for name in ("botocore.endpoint", "botocore.parsers", "botocore.hooks", "urllib3.connectionpool"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING, name
    assert logging.getLogger().level == logging.DEBUG  # the root is left as the caller set it


def test_each_call_pins_them_again(isolated):
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD)[0])
    with Stubber(cognito) as stub:
        logging.getLogger("botocore").setLevel(logging.DEBUG)  # lowered after the client was made
        stub.add_response("initiate_auth", result(0))
        session.sign_in()
    assert logging.getLogger("botocore").level >= logging.WARNING


def test_the_client_is_the_sdks_own_over_tls_with_no_endpoint_override(isolated):
    cognito = cognito_client(REGION)
    assert cognito.meta.endpoint_url == f"https://cognito-idp.{REGION}.amazonaws.com"
    assert cognito.meta.region_name == REGION
    source = open(signin.__file__, encoding="utf-8").read()
    assert "endpoint_url" not in source and "verify=" not in source  # no override, no TLS loosening


def test_the_password_is_read_with_getpass_by_default(isolated):
    assert Session(cognito_client(REGION), CLIENT, USER).prompt is getpass.getpass


def test_any_other_challenge_is_refused_by_name(isolated):
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD)[0])
    with Stubber(cognito) as stub:
        stub.add_response("initiate_auth", {"ChallengeName": "MFA_SETUP", "Session": S1})
        with pytest.raises(SignInError, match="MFA_SETUP"):
            session.sign_in()
    assert session.tokens is None


def test_a_refusal_names_the_pools_code_and_no_secret(isolated, caplog):
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD)[0])
    with Stubber(cognito) as stub:
        stub.add_client_error("initiate_auth", "NotAuthorizedException", "Incorrect username or password.")
        with pytest.raises(SignInError) as refused:
            session.sign_in()
    assert refused.value.code == "NotAuthorizedException" and PASSWORD not in str(refused.value)
    assert refused.value.__cause__ is None and refused.value.__suppress_context__  # the SDK's request is dropped


def test_mismatched_new_passwords_are_refused_before_any_answer_is_sent(isolated):
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD, NEW_PASSWORD, "other")[0])
    with Stubber(cognito) as stub:
        stub.add_response("initiate_auth", {"ChallengeName": "NEW_PASSWORD_REQUIRED", "Session": S1})
        with pytest.raises(SignInError, match="differ"):
            session.sign_in()
        stub.assert_no_pending_responses()


def test_pinning_holds_every_sdk_logger_already_made(isolated):
    logging.getLogger("botocore.credentials").setLevel(logging.INFO)
    pin_aws_loggers()
    assert logging.getLogger("botocore.credentials").level == logging.WARNING


def test_the_scan_finds_a_secret_wherever_it_is_written(isolated, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    for where in ("log", "stdout", "stderr", "home", "run"):
        secret = f"planted-{where}-SECRET"
        if where == "log":
            logging.getLogger("workflow_kernel.client").debug("token %s", secret)
        elif where == "stdout":
            print(secret)
        elif where == "stderr":
            print(secret, file=sys.stderr)
        else:
            (isolated / where / "note.txt").write_text(secret)
        assert secret in written(isolated, caplog, capsys), where


def test_pinning_before_the_sdk_is_imported_holds_the_loggers_it_makes_later():
    """In a fresh interpreter: the roots are pinned before botocore exists, so each logger it makes on import inherits
    WARNING even with the root logger at DEBUG."""
    import subprocess

    program = (
        "import logging, sys\n"
        "logging.basicConfig(level=logging.DEBUG)\n"
        "from workflow_kernel.client.signin import pin_aws_loggers\n"
        "assert 'botocore' not in sys.modules\n"
        "pin_aws_loggers()\n"
        "import boto3, botocore.endpoint\n"
        "for name in ('botocore', 'botocore.endpoint', 'botocore.parsers', 'boto3', 'urllib3.connectionpool'):\n"
        "    assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING, name\n"
    )
    src = str(Path(__file__).resolve().parents[2] / "src")  # this tree's package, as pytest's pythonpath gives it
    env = {**os.environ, "PYTHONPATH": src + os.pathsep + os.environ.get("PYTHONPATH", "")}
    done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60, env=env)
    assert done.returncode == 0, done.stderr[-400:]


def test_a_pool_that_keeps_asking_is_refused_after_three_answers(isolated):
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD, CODE, CODE, CODE)[0])
    mfa = {"ChallengeName": "SOFTWARE_TOKEN_MFA", "Session": S1}
    with Stubber(cognito) as stub:
        stub.add_response("initiate_auth", mfa)
        for _ in range(3):
            stub.add_response("respond_to_auth_challenge", mfa)
        with pytest.raises(SignInError, match="kept asking"):
            session.sign_in()
        stub.assert_no_pending_responses()
    assert session.tokens is None


def signed_in(stub, session):
    stub.add_response("initiate_auth", result(0))
    session.sign_in()


def test_sign_out_revokes_the_refresh_token_and_holds_no_token(isolated, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD)[0])
    with Stubber(cognito) as stub:
        signed_in(stub, session)
        stub.add_response("revoke_token", {}, {"Token": REFRESH[0], "ClientId": CLIENT})
        assert session.sign_out() is None
        stub.assert_no_pending_responses()
    assert session.tokens is None and session.sign_out() is None  # nothing left to revoke: no call
    everything = written(isolated, caplog, capsys)
    assert all(secret not in everything for secret in SECRETS)


def test_a_failed_revoke_is_reported_by_its_code_and_still_leaves_no_token(isolated):
    cognito = cognito_client(REGION)
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD)[0])
    with Stubber(cognito) as stub:
        signed_in(stub, session)
        stub.add_client_error("revoke_token", "UnsupportedTokenTypeException", f"cannot revoke {REFRESH[0]}")
        assert session.sign_out() == "UnsupportedTokenTypeException"
    assert session.tokens is None


def test_each_sign_in_is_a_new_generation_and_a_refresh_is_not(isolated):
    cognito = cognito_client(REGION)
    clock = [0.0]
    session = Session(cognito, CLIENT, USER, prompt=prompts(PASSWORD, PASSWORD)[0], clock=lambda: clock[0])
    with Stubber(cognito) as stub:
        stub.add_response("initiate_auth", result(0))
        session.access_token()
        assert session.generation == 1
        clock[0] += 900
        stub.add_response("initiate_auth", result(1, refresh=False))
        session.access_token()
        assert session.generation == 1  # refreshed: the same sign-in
        clock[0] += 900
        stub.add_client_error("initiate_auth", "NotAuthorizedException", "expired")
        stub.add_response(
            "initiate_auth",
            {"AuthenticationResult": {**result(1, refresh=False)["AuthenticationResult"], "RefreshToken": REFRESH[1]}},
        )
        session.access_token()
        assert session.generation == 2  # signed in again
