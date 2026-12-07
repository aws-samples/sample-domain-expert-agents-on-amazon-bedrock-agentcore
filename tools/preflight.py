"""The Bedrock preflight: can these credentials call the pinned model, in this region, now?

tools/local_host.py runs it before it serves, and serves only on ok; an operator runs it on its own before a deploy.
It is never part of the package: the client's users have no IAM path to Bedrock.

1. It resolves the model id: as an inference profile (GetInferenceProfile), or else as a foundation model
   (GetFoundationModel).
2. It makes one minimal ConverseStream call to it, the call the host makes for a streamed act (it needs
   bedrock:InvokeModelWithResponseStream), and reads the stream to its end: a trivial one-line user message and a
   small output cap (16 tokens; 64, then 256, only if the model refuses the smaller one). It sends no system prompt, no tools, no thinking field and
   no sampling parameter (temperature, top_p, top_k), so the model's defaults hold: Claude 5 models think adaptively
   by default, and some refuse a non-default sampling parameter (docs/development/engineering-notes.md). Any stop reason, max
   tokens included, is ok: the call succeeding is the proof of access, not its text.

It reports exactly one outcome:
- ok;
- not enabled: the account has no access to the model in this region;
- denied: the credentials may not call it (IAM), or there are none;
- unknown model or profile;
- throttled: the service did not serve the call now (throttling, a quota, or the service unavailable); try again.

The line names the model id and region, and the AWS error code that decided the outcome. It never names a credential,
key, token or account: an error's message is never shown, since an IAM refusal's message names the caller's ARN.

Credentials come from the standard AWS chain (environment, shared config, SSO, instance role); --profile picks a named
profile in it. The call is billed, a fraction of a cent.

Run: python tools/preflight.py --model <model or inference profile id> --region <region> [--profile P]
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import Any

OK, NOT_ENABLED, DENIED, UNKNOWN, THROTTLED = "ok", "not enabled", "denied", "unknown model or profile", "throttled"
OUTCOMES = (OK, NOT_ENABLED, DENIED, UNKNOWN, THROTTLED)
#: The output caps tried, smallest first: a model that refuses one is tried with the next.
CAPS = (16, 64, 256)
PROMPT = "Reply with one word: ready."

THROTTLING = {
    "ThrottlingException",
    "TooManyRequestsException",
    "ServiceQuotaExceededException",
    "ServiceUnavailableException",
    "ModelNotReadyException",
    "InternalServerException",
    "ModelTimeoutException",
}
NOT_FOUND = {"ResourceNotFoundException"}
NO_CREDENTIALS = {"NoCredentialsError", "PartialCredentialsError", "UnauthorizedSSOTokenError", "TokenRetrievalError"}
CONNECTION = {"EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError"}


@dataclass(frozen=True)
class Outcome:
    status: str
    model: str
    region: str
    code: str = ""

    def line(self) -> str:
        return f"preflight: {self.status}: {self.model} in {self.region}" + (f" ({self.code})" if self.code else "")


def _code(error: Exception) -> str:
    response = getattr(error, "response", None) or {}
    found = response.get("Error", {}).get("Code")
    if found:
        return str(found)
    return (
        next((c.__name__ for c in type(error).__mro__ if c.__name__ in NO_CREDENTIALS | CONNECTION), "")
        or type(error).__name__
    )


def _message(error: Exception) -> str:
    """The error's message, read only to classify it; never shown."""
    response = getattr(error, "response", None) or {}
    return str(response.get("Error", {}).get("Message") or "").lower()


def classify(error: Exception) -> str:
    """One of the outcomes but ok, for an error from the control plane or from Converse."""
    code, message = _code(error), _message(error)
    if code in THROTTLING or code in CONNECTION:
        return THROTTLED
    if code in NO_CREDENTIALS or code in ("UnrecognizedClientException", "ExpiredTokenException"):
        return DENIED
    if code == "AccessDeniedException":
        # Bedrock refuses a model the account has no access to with AccessDenied too; its message says so, where an
        # IAM refusal says the caller "is not authorized to perform" the action.
        if "not authorized to perform" in message:
            return DENIED
        return NOT_ENABLED
    if code in NOT_FOUND or (code == "ValidationException" and ("identifier" in message or "model id" in message)):
        return UNKNOWN
    if code == "ValidationException" and ("access" in message and "model" in message):
        return NOT_ENABLED
    return DENIED


def _resolve(bedrock: Any, model: str) -> str | None:
    """None if the id names an inference profile, or else a foundation model, the region knows; otherwise the outcome
    (unknown, or what stopped the lookup: denied, throttled)."""
    for operation, key in (
        ("get_inference_profile", "inferenceProfileIdentifier"),
        ("get_foundation_model", "modelIdentifier"),
    ):
        try:
            getattr(bedrock, operation)(**{key: model})
            return None
        except Exception as error:  # the SDK's error, classified by its code
            if _code(error) not in NOT_FOUND | {"ValidationException"}:
                return classify(error)  # the lookup itself was stopped: that is the outcome
    return UNKNOWN


def _cap_refused(error: Exception) -> bool:
    message = _message(error)
    return _code(error) == "ValidationException" and ("maxtokens" in message or "max_tokens" in message)


def preflight(bedrock: Any, runtime: Any, model: str, region: str) -> Outcome:
    """Resolve the model id, then one minimal ConverseStream call to it, read to its end (an error inside the stream
    is classified as one before it). Never raises for an AWS error: it is an outcome."""
    resolved = _resolve(bedrock, model)
    if resolved is not None:
        return Outcome(resolved, model, region)
    for cap in CAPS:
        try:
            answer = runtime.converse_stream(
                modelId=model,
                messages=[{"role": "user", "content": [{"text": PROMPT}]}],
                inferenceConfig={"maxTokens": cap},
            )
            for _ in answer["stream"]:  # read to its end: a refusal may come inside the stream
                pass
            return Outcome(OK, model, region)
        except Exception as error:
            if _cap_refused(error) and cap != CAPS[-1]:
                continue
            return Outcome(classify(error), model, region, _code(error))
    return Outcome(UNKNOWN, model, region)  # not reached: the last cap returns


def run(model: str, region: str, profile: str | None = None, session: Any = None) -> Outcome:
    """The check with the standard credential chain (or `profile` in it): its outcome, printed as one line."""
    if session is None:
        import boto3

        session = boto3.Session(profile_name=profile, region_name=region)
    try:
        bedrock, runtime = (
            session.client("bedrock", region_name=region),
            session.client("bedrock-runtime", region_name=region),
        )
    except Exception as error:  # a profile that does not exist, a region the SDK does not know
        return Outcome(classify(error), model, region, _code(error))
    return preflight(bedrock, runtime, model, region)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="preflight", description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", required=True, help="the model or inference profile id")
    parser.add_argument("--region", required=True)
    parser.add_argument("--profile", help="a named profile of the standard credential chain")
    args = parser.parse_args(argv)
    outcome = run(args.model, args.region, args.profile)
    print(outcome.line())
    return 0 if outcome.status == OK else 1


if __name__ == "__main__":
    sys.exit(main())
