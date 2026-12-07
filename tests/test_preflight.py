"""The Bedrock preflight (tools/preflight.py), an operator's stand-alone check, against the SDK's own bedrock and
bedrock-runtime clients with their Stubbers: no network, no credentials, no AWS call.

The Stubber cannot answer ConverseStream with an event stream, so `Streamed` answers it through the stubbed client's
Converse: the request is the same shape, so the stubs check exactly what the preflight sends, and their errors are
the ones ConverseStream raises before its stream."""

import os
import sys
from pathlib import Path

import boto3
import pytest
from botocore.stub import Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import preflight  # noqa: E402
from preflight import DENIED, NOT_ENABLED, OK, OUTCOMES, THROTTLED, UNKNOWN, Outcome  # noqa: E402

REGION = "eu-central-1"
PROFILE = "eu.provider.model-v1"
MODEL = "provider.model-v1"
#: What an IAM refusal's message holds: the caller's ARN, with its account. It must never be shown.
CALLER = f"arn:aws:sts::{'1' * 12}:assumed-role/operator/session-SECRET"
CONVERSE = {
    "output": {"message": {"role": "assistant", "content": [{"text": "ready"}]}},
    "stopReason": "max_tokens",
    "usage": {"inputTokens": 9, "outputTokens": 1, "totalTokens": 10},
    "metrics": {"latencyMs": 120},
}


class Streamed:
    """The stubbed runtime client with ConverseStream: its request checked and answered by the Converse stub, its
    answer given as the events a stream would carry, and `fail` raised inside the stream if set."""

    def __init__(self, runtime, fail=None):
        self.runtime, self.fail, self.sent = runtime, fail, []

    def converse_stream(self, **request):
        self.sent.append(request)
        answer = self.runtime.converse(**request)

        def stream():
            for block in answer["output"]["message"]["content"]:
                yield {"contentBlockDelta": {"contentBlockIndex": 0, "delta": block}}
            if self.fail is not None:
                raise self.fail
            yield {"messageStop": {"stopReason": answer["stopReason"]}}

        return {"stream": stream()}


@pytest.fixture
def clients(monkeypatch):
    for name in list(os.environ):
        if name.startswith("AWS_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_CONFIG_FILE", os.devnull)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", os.devnull)
    bedrock, runtime = boto3.client("bedrock", region_name=REGION), boto3.client("bedrock-runtime", region_name=REGION)
    with Stubber(bedrock) as control, Stubber(runtime) as calls:
        yield bedrock, Streamed(runtime), control, calls
        control.assert_no_pending_responses()
        calls.assert_no_pending_responses()


def profile_found(control, model=PROFILE):
    control.add_response(
        "get_inference_profile",
        {
            "inferenceProfileName": "p",
            "inferenceProfileArn": f"arn:aws:bedrock:{REGION}:{'0' * 12}:inference-profile/{model}",
            "models": [{"modelArn": f"arn:aws:bedrock:{REGION}::foundation-model/{MODEL}"}],
            "inferenceProfileId": model,
            "status": "ACTIVE",
            "type": "SYSTEM_DEFINED",
        },
        {"inferenceProfileIdentifier": model},
    )


def minimal(cap=16, model=PROFILE):
    return {
        "modelId": model,
        "messages": [{"role": "user", "content": [{"text": preflight.PROMPT}]}],
        "inferenceConfig": {"maxTokens": cap},
    }


def test_ok_resolves_the_profile_then_makes_one_minimal_call(clients):
    bedrock, runtime, control, calls = clients
    profile_found(control)
    calls.add_response("converse", CONVERSE, minimal())  # no system, no tools, no thinking, no temperature
    outcome = preflight.preflight(bedrock, runtime, PROFILE, REGION)
    assert outcome == Outcome(OK, PROFILE, REGION) and outcome.line() == f"preflight: ok: {PROFILE} in {REGION}"


def test_a_foundation_model_id_resolves_as_a_model(clients):
    bedrock, runtime, control, calls = clients
    control.add_client_error("get_inference_profile", "ResourceNotFoundException", "no such profile")
    control.add_response(
        "get_foundation_model",
        {"modelDetails": {"modelArn": f"arn:aws:bedrock:{REGION}::foundation-model/{MODEL}", "modelId": MODEL}},
        {"modelIdentifier": MODEL},
    )
    calls.add_response("converse", CONVERSE, minimal(model=MODEL))
    assert preflight.preflight(bedrock, runtime, MODEL, REGION).status == OK


def test_an_unknown_id_is_unknown_and_makes_no_call(clients):
    bedrock, runtime, control, _ = clients
    control.add_client_error("get_inference_profile", "ValidationException", "The provided identifier is invalid")
    control.add_client_error("get_foundation_model", "ResourceNotFoundException", "no such model")
    assert preflight.preflight(bedrock, runtime, "nope", REGION) == Outcome(UNKNOWN, "nope", REGION)


@pytest.mark.parametrize(
    "code, message, status",
    [
        ("AccessDeniedException", "You don't have access to the model with the specified model ID.", NOT_ENABLED),
        ("AccessDeniedException", f"User: {CALLER} is not authorized to perform: bedrock:InvokeModel", DENIED),
        ("ThrottlingException", "Too many requests, please wait before trying again.", THROTTLED),
        ("ServiceQuotaExceededException", f"quota for {CALLER}", THROTTLED),
        ("ServiceUnavailableException", "unavailable", THROTTLED),
        ("ValidationException", "The provided model identifier is invalid.", UNKNOWN),
        ("UnrecognizedClientException", "The security token included in the request is invalid.", DENIED),
    ],
)
def test_each_converse_refusal_is_one_outcome_and_names_no_credential(clients, code, message, status):
    bedrock, runtime, control, calls = clients
    profile_found(control)
    calls.add_client_error("converse", code, message)
    outcome = preflight.preflight(bedrock, runtime, PROFILE, REGION)
    assert outcome.status == status and outcome.status in OUTCOMES
    line = outcome.line()
    assert line == f"preflight: {status}: {PROFILE} in {REGION} ({code})"
    assert "SECRET" not in line and "1" * 12 not in line and message not in line  # never the error's message


def test_a_stopped_lookup_is_its_own_outcome(clients):
    bedrock, runtime, control, _ = clients
    control.add_client_error(
        "get_inference_profile", "AccessDeniedException", f"User: {CALLER} is not authorized to perform"
    )
    assert preflight.preflight(bedrock, runtime, PROFILE, REGION).status == DENIED


def test_a_model_that_refuses_the_smallest_cap_is_tried_with_the_next(clients):
    bedrock, runtime, control, calls = clients
    profile_found(control)
    calls.add_client_error("converse", "ValidationException", "maxTokens must be greater than the thinking budget")
    calls.add_response("converse", CONVERSE, minimal(cap=64))
    assert preflight.preflight(bedrock, runtime, PROFILE, REGION).status == OK


def test_no_credentials_are_denied(monkeypatch):
    for name in list(os.environ):
        if name.startswith("AWS_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_CONFIG_FILE", os.devnull)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", os.devnull)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    from botocore.exceptions import NoCredentialsError

    class Session:
        def client(self, service, region_name):
            class Client:
                def __getattr__(self, name):
                    def call(**kwargs):
                        raise NoCredentialsError()

                    return call

            return Client()

    outcome = preflight.run(PROFILE, REGION, session=Session())
    assert outcome == Outcome(DENIED, PROFILE, REGION)


def test_the_command_line_prints_one_line_and_exits_by_outcome(monkeypatch, capsys):
    monkeypatch.setattr(preflight, "run", lambda model, region, profile=None: Outcome(THROTTLED, model, region, "X"))
    assert preflight.main(["--model", PROFILE, "--region", REGION]) == 1
    assert capsys.readouterr().out == f"preflight: throttled: {PROFILE} in {REGION} (X)\n"
    monkeypatch.setattr(preflight, "run", lambda model, region, profile=None: Outcome(OK, model, region))
    assert preflight.main(["--model", PROFILE, "--region", REGION]) == 0


def test_the_call_leaves_the_models_defaults_and_any_stop_reason_is_ok(clients):
    bedrock, runtime, control, calls = clients
    profile_found(control)
    calls.add_response("converse", CONVERSE | {"stopReason": "max_tokens"}, minimal())
    assert preflight.preflight(bedrock, runtime, PROFILE, REGION).status == OK
    (request,) = runtime.sent  # what the preflight sent to ConverseStream, exactly
    assert set(request) == {"modelId", "messages", "inferenceConfig"}  # no system, tools or additional fields
    assert request["inferenceConfig"] == {"maxTokens": 16}  # no temperature, topP or stop sequences
    assert "additionalModelRequestFields" not in request and "thinking" not in str(request)
    assert all(k not in str(request).lower() for k in ("temperature", "top_p", "topp", "top_k"))


def test_the_call_is_the_hosts_streamed_one_and_a_refusal_inside_the_stream_is_an_outcome(clients):
    """ConverseStream is the host's call: the preflight makes it, reads its stream to the end, and an error that comes
    inside the stream (a throttle, a refusal) is classified as one before it would be, its message never shown."""
    from botocore.exceptions import EventStreamError

    bedrock, runtime, control, calls = clients
    for code, status in (("ThrottlingException", THROTTLED), ("AccessDeniedException", DENIED)):
        profile_found(control)
        calls.add_response("converse", CONVERSE, minimal())
        message = f"User: {CALLER} is not authorized to perform: bedrock:InvokeModelWithResponseStream"
        runtime.fail = EventStreamError({"Error": {"Code": code, "Message": message}}, "ConverseStream")
        outcome = preflight.preflight(bedrock, runtime, PROFILE, REGION)
        assert outcome == Outcome(status, PROFILE, REGION, code) and CALLER not in outcome.line()
