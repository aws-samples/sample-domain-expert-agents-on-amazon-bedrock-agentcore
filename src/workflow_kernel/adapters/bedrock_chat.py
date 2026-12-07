"""The agent's model on Amazon Bedrock through LangChain: `ChatBedrockConverse` (langchain_aws) on ConverseStream, with
the middleware that keeps today's provider behaviour (docs/architecture/components.md, decision 6).

- **The model**: `init_chat_model(..., model_provider="bedrock_converse")` with `streaming=True`,
  `output_version="v1"`, `cache=False`, the per-step output cap, and the evaluation's pinned reasoning. Clients are
  injected: the evaluation's from one session with today's `CLIENT_CONFIG`; the host's per call, bounded by what is
  left of the act's cap. The control plane is never called: a model id names its model, and an application inference
  profile ARN, which would need the control plane, is refused at start with its reason (`refusal`).
- **The middleware**, outermost first, inside the turn's rules (kernel.agent.rules.TurnRules):
  - `ProviderEvents` turns a provider's failure into the kernel's `ProviderError` (adapters.bedrock), classified by
    exception type: botocore's `ClientError` and its transport errors (botocore's own and urllib3's, its transport),
    the `ConnectionError` of a stream that ends without `messageStop`, and a response langchain_aws can't read: any
    error raised inside its own two readers of a response (`PARSERS`), whatever its type (a stream event or block of
    an unknown type, a missing key, a value of the wrong type); no kernel code runs in them. The context's pass-through
    types, and what the turn's text sink raised, are raised again unchanged. Anything else propagates unchanged, an
    engine fault, as today: an error of the kernel, of a middleware, or of the conversion of the kernel's request.
  - `ModelRetryMiddleware`, configured to today's retries: five attempts, waiting 1, 2, 4 and 8 s, a throttle alone
    retried (matched without regard to case: errors inside the event stream carry lowercase codes).
  - `AttemptEvents`, inside the retry, so it sees every attempt: today's `retry` (attempt and wait), `timeout` and
    `failure` (attempt) events, to the context's observer. Once an attempt has sent text, its failure is raised as
    `TextSent`, which the retry never retries: no text is ever sent twice.
  - `BedrockPromptCachingMiddleware(unsupported_model_behavior="raise")`: a model it can't cache fails loudly, never
    silently uncached. The kernel's own two cache points stay in the system message (kernel.agent.messages).
- **The import** of `langchain_aws` pins its logger to WARNING and removes the handler `LANGCHAIN_AWS_DEBUG` adds: no
  request or reply ever goes to the log.
- **The manifest**: `parameters(model_id, options)`, a pure function: nothing is built to record it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Literal

import langchain_aws  # noqa: F401  (imported first, so its logger is pinned before any model is built)
from langchain.agents.middleware import AgentMiddleware, ModelRetryMiddleware
from langchain.chat_models import init_chat_model
from langchain_aws.middleware import BedrockPromptCachingMiddleware

from ..kernel.agent.agent import ChatAgent
from .bedrock import ATTEMPTS, CACHE_POINT, CLIENT_CONFIG, MAX_TOKENS, THROTTLING, TIMEOUTS, _provider_error


def _pin_logger() -> None:
    logger = logging.getLogger("langchain_aws")
    logger.setLevel(logging.WARNING)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)


_pin_logger()

#: What the caching middleware is given; the manifest records it.
CACHE_TTL: Literal["5m", "1h"] = "5m"
#: Today's backoff: the n-th retry waits INITIAL_DELAY * BACKOFF ** (n - 1) seconds, 1, 2, 4 and 8.
INITIAL_DELAY, BACKOFF = 1.0, 2.0
_THROTTLING = {code.lower() for code in THROTTLING}


class TextSent(Exception):
    """An attempt failed after it had sent text: never retried. `ProviderEvents` raises the failure it carries."""

    def __init__(self, error: Exception):
        super().__init__(type(error).__name__)
        self.error = error


class Unbound:
    """A client that is no client: a model built with it makes no client (host.md 8), and any call through it fails
    closed. Each call's model is given its own client (the host's binder)."""

    def __init__(self, region: str | None = None):
        events = type("Events", (), {"register": staticmethod(lambda *args, **kwargs: None)})()
        self.meta = type("Meta", (), {"region_name": region, "events": events})()

    def __getattr__(self, name: str) -> Any:
        raise RuntimeError(f"no client is bound for this call ({name})")


def refusal(model_id: str) -> str | None:
    """Why this model id can't be used, for the start check; None when it can."""
    if "application-inference-profile" in model_id:
        return (
            f"{model_id}: an application inference profile ARN can't be used for the agent (resolving it needs "
            "Bedrock's control plane, which the agent never calls); give the model or inference profile id"
        )
    return None


#: Where langchain_aws reads a provider's response, the Converse reply and each ConverseStream event (its helpers run
#: below these): an error raised in them is the response's, never the kernel's request's. A contract test pins them.
PARSING_MODULE = "langchain_aws.chat_models.bedrock_converse"
PARSERS = ("_parse_response", "_parse_stream_event")


def provider(error: BaseException) -> bool:
    """Whether this is a provider's failure, by its type: botocore's errors and its transport's, a stream cut, and a
    response langchain_aws can't read."""
    import botocore.exceptions
    import urllib3.exceptions

    kinds = (botocore.exceptions.ClientError, botocore.exceptions.BotoCoreError, urllib3.exceptions.HTTPError)
    return isinstance(error, (*kinds, ConnectionError)) or unreadable(error)


def unreadable(error: BaseException) -> bool:
    """An error raised while langchain_aws read the provider's response (a frame in `PARSERS`): the frame is the
    boundary, not the type."""
    if not isinstance(error, Exception):
        return False
    trace = error.__traceback__
    while trace is not None:
        frame = trace.tb_frame
        if frame.f_globals.get("__name__") == PARSING_MODULE and frame.f_code.co_name in PARSERS:
            return True
        trace = trace.tb_next
    return False


def retried(error: Exception) -> bool:
    """The retry's rule: a provider's throttle, and only before any text has gone out."""
    if isinstance(error, TextSent) or not provider(error):
        return False
    return _provider_error(error).code.lower() in _THROTTLING


def _own(turn: Any, error: BaseException) -> bool:
    """Raised again unchanged by every layer: the context's pass-through types, and what the text sink raised."""
    return isinstance(error, tuple(turn.passthrough)) or error is turn.deltas.raised


class ProviderEvents(AgentMiddleware):
    """A provider's failure as the kernel's `ProviderError`; anything else unchanged."""

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        turn = request.runtime.context
        try:
            return handler(request)
        except TextSent as sent:
            raise _provider_error(sent.error) from sent.error
        except Exception as error:
            if _own(turn, error) or not provider(error):
                raise
            raise _provider_error(error) from error


class AttemptEvents(AgentMiddleware):
    """Each attempt counted, and its failure reported as today's adapter reports it."""

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        turn = request.runtime.context
        turn.attempts.n += 1
        attempt = turn.attempts.n
        try:
            return handler(request)
        except Exception as error:
            if _own(turn, error) or not provider(error):
                raise
            failure = _provider_error(error)
            model = getattr(request.model, "model_id", None)
            if failure.code in TIMEOUTS:  # never retried: a retried long call is billed again
                _event(turn, "timeout", failure, attempt, model)
                raise
            if turn.deltas.text_sent:
                _event(turn, "failure", failure, attempt, model)
                raise TextSent(error) from error
            if retried(error) and attempt < ATTEMPTS:
                _event(turn, "retry", failure, attempt, model, wait=2 ** (attempt - 1))  # as today, 1, 2, 4, 8
                raise
            _event(turn, "failure", failure, attempt, model)
            raise


def _event(turn: Any, event: str, failure: Exception, attempt: int, model: Any, **more: Any) -> None:
    if turn.events is not None:
        code = getattr(failure, "code", type(failure).__name__)
        turn.events({"event": event, "code": code, "message": str(failure), "attempt": attempt, "model": model, **more})


def middleware() -> tuple[tuple[AgentMiddleware, ...], tuple[AgentMiddleware, ...]]:
    """The Bedrock model's middleware: around its retry, and inside it (kernel.agent.agent.ChatAgent)."""
    retry = ModelRetryMiddleware(
        max_retries=ATTEMPTS - 1,
        retry_on=retried,
        on_failure="error",
        backoff_factor=BACKOFF,
        initial_delay=INITIAL_DELAY,
        jitter=False,
    )
    caching = BedrockPromptCachingMiddleware(ttl=CACHE_TTL, unsupported_model_behavior="raise")
    return (ProviderEvents(), retry), (AttemptEvents(), caching)


def chat_model(
    client: Any,
    model_id: str,
    *,
    control: Any = None,
    region: str | None = None,
    max_tokens: int = MAX_TOKENS,
    additional: dict | None = None,
) -> Any:
    """`ChatBedrockConverse` on the given runtime client; the control plane's client is `Unbound` unless given."""
    reason = refusal(model_id)
    if reason is not None:
        raise ValueError(reason)
    options: dict[str, Any] = {}
    if additional:
        options["additional_model_request_fields"] = additional
    return init_chat_model(
        model_id,
        model_provider="bedrock_converse",
        client=client,
        bedrock_client=control if control is not None else Unbound(region),
        region_name=region,
        max_tokens=max_tokens,
        streaming=True,
        output_version="v1",
        cache=False,
        **options,
    )


def chat_agent(
    client: Any,
    model_id: str,
    *,
    region: str | None = None,
    max_tokens: int = MAX_TOKENS,
    additional: dict | None = None,
    bound: Callable[[Any, float], Any] | None = None,
    **extra: Any,
) -> ChatAgent:
    """The agent's chat model on this client, with its middleware and the kernel's cache point."""
    outer, inner = middleware()
    model = chat_model(client, model_id, region=region, max_tokens=max_tokens, additional=additional)
    return ChatAgent(model, "bedrock", outer, inner, dict(CACHE_POINT), bound, extra)


def agent_from_profile(profile: str, region: str, model_id: str, **options: Any) -> ChatAgent:
    """The evaluation's: one session, today's client configuration, the pinned reasoning (`additional`)."""
    import boto3
    from botocore.config import Config

    session = boto3.Session(profile_name=profile, region_name=region)
    client = session.client("bedrock-runtime", config=Config(**CLIENT_CONFIG))
    return chat_agent(client, model_id, region=region, **options)


def agent_bounded(
    client_for: Callable[[float], Any], model_id: str, *, region: str | None = None, max_tokens: int = MAX_TOKENS
) -> ChatAgent:
    """The host's, with no reasoning fields: built with no client at all; each call's model on its own client,
    `client_for(<what is left of the act's cap>)`."""

    def bound(model: Any, seconds: float) -> Any:
        return chat_model(client_for(seconds), model_id, region=region, max_tokens=max_tokens)

    return chat_agent(Unbound(region), model_id, region=region, max_tokens=max_tokens, bound=bound)


def parameters(model_id: str, options: dict) -> dict:
    """The agent's model as the manifest records it: today's entry, and the caching middleware's setting."""
    out = {
        "model": model_id,
        "max_tokens": options.get("max_tokens", MAX_TOKENS),
        "cache_points": 2,
        "cache_middleware": {"ttl": CACHE_TTL},
    }
    if options.get("additional"):
        out["additional"] = options["additional"]
    return out
