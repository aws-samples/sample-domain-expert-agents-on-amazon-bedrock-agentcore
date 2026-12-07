"""The host's entrypoint on Amazon Bedrock AgentCore Runtime (host design §1–§3).

One handler: it verifies the caller's token and maps it to a member, reads the case from the act's payload (never from
the session, which the platform pins to the user who first used it), then hands the act to the act loop (host.acts). The
handler sets no HTTP status of its own, as the SDK has it: a refusal (a token that does not verify, a pool user with no
member id, an act naming no case, an act the case refuses) is a returned result, {"ok": false, "reasons": [...]}, which
the SDK answers as its JSON success response. A fault is an uncaught exception: the SDK logs it and answers on its own
error path, and the platform replaces that answer with its own 424, so the cause reaches the log only. Nothing of a
token is ever logged.

An act that opens the agent's turn (post, bring, confirm, decline, approve, refuse) streams (host/stream.py): the
handler returns a generator, which the SDK sends as server-sent events, and the act ends in a typed done, or an error
whose cause reaches the log only. A refusal before the act (a token that does not verify, a pool user with no member
id) is the same JSON result as for any act. Every other act answers JSON.

The listener binds `WORKFLOW_KERNEL_HOST`, which defaults to 127.0.0.1; the address is always passed to the SDK,
whose own default would be every interface inside any container. Only the container image sets 0.0.0.0.

Configuration, all required unless marked, read once at start (`Settings.from_environment`):
  WORKFLOW_KERNEL_REGION          the region of the pool, the tables, the bucket and the model
  WORKFLOW_KERNEL_POOL_ID         the Amazon Cognito user pool's id
  WORKFLOW_KERNEL_CLIENT_ID       the pool's one app client's id
  WORKFLOW_KERNEL_CASE_TABLE      the case table
  WORKFLOW_KERNEL_DIRECTORY_TABLE the directory table (read only)
  WORKFLOW_KERNEL_BUCKET          the bucket for lines too large for an item
  WORKFLOW_KERNEL_KEY             the store's KMS key (its ARN or id)
  WORKFLOW_KERNEL_MODEL           the agent's model or inference profile id
  WORKFLOW_KERNEL_METHODS         a folder whose sub-folders are the methods a case may join: the pack's methods
  WORKFLOW_KERNEL_PACK            the pack's root: its index pins its methods and its systems' fixtures
  WORKFLOW_KERNEL_SET             the set's root, whose data the pack's systems serve
  WORKFLOW_KERNEL_HOST            optional, the listener's address (127.0.0.1)
  WORKFLOW_KERNEL_PORT            optional, the listener's port (8080)
  WORKFLOW_KERNEL_ACT_SECONDS     optional, each act's wall-clock cap (720; refused at 780 or more, since the platform
                                  cuts a synchronous request at 15 minutes)

No AWS client or credential is made at import or before the app runs. The runtime's V2 snapshot freezes the process
once, at create or update, and restores every session from it, so a client made before `app.run()` would carry the
snapshot's credentials into every session. Each act makes its own, through the factories `build` returns.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from ..kernel.folders import Folder, FsFolder
from .acts import ACT_CAP, ACT_CAP_LIMIT, TURNING, Host
from .identity import Identity, Refused, Unmapped
from .stream import stream

log = logging.getLogger("workflow_kernel.host")

HOST_VARIABLE = "WORKFLOW_KERNEL_HOST"
LOOPBACK = "127.0.0.1"
PORT = 8080
REQUIRED = (
    "WORKFLOW_KERNEL_REGION",
    "WORKFLOW_KERNEL_POOL_ID",
    "WORKFLOW_KERNEL_CLIENT_ID",
    "WORKFLOW_KERNEL_CASE_TABLE",
    "WORKFLOW_KERNEL_DIRECTORY_TABLE",
    "WORKFLOW_KERNEL_BUCKET",
    "WORKFLOW_KERNEL_KEY",
    "WORKFLOW_KERNEL_MODEL",
    "WORKFLOW_KERNEL_METHODS",
    "WORKFLOW_KERNEL_PACK",
    "WORKFLOW_KERNEL_SET",
)


def bind_address(env: Mapping[str, str]) -> str:
    """The listener's address: WORKFLOW_KERNEL_HOST, or loopback when it is unset or empty. Never None."""
    return env.get(HOST_VARIABLE) or LOOPBACK


def library(folder: Path) -> dict[str, Folder]:
    """The methods a case may join: each sub-folder of `folder` that holds a method.yaml, by its name."""
    return {p.name: FsFolder(p) for p in sorted(Path(folder).iterdir()) if (p / "method.yaml").is_file()}


def refusal(*reasons: str) -> dict:
    """A handled refusal: a returned result, which the SDK answers as its standard success response."""
    return {"ok": False, "reasons": list(reasons)}


def handler(host: Host, authenticate: Callable[[str | None], Identity]) -> Callable[[Any, Any], Any]:
    """The entrypoint: `(payload, context)`, as the SDK calls a handler that takes its request context.

    It sets no HTTP status of its own. A refusal is a returned result, `{"ok": false, "reasons": [...]}`, which the SDK
    serialises as its JSON success response; a fault is an uncaught exception, which the SDK logs and answers on its own
    error path (and the platform answers the caller with its 424, the cause in the log only)."""

    def invoke(payload: Any, context: Any) -> Any:
        # The session id is the client's own, for this sign-in and case; it is logged, never trusted, and never names
        # the case (the platform pins a session to its first user). The case comes from the payload alone.
        session = str(getattr(context, "session_id", None) or "-")[:256]
        headers = getattr(context, "request_headers", None) or {}
        try:
            identity = authenticate(headers.get("Authorization"))
        except Unmapped:
            log.warning("refused an act in session %s: a verified pool user with no member id", session)
            return refusal("the pool user is not a member")
        except Refused as why:
            log.warning("refused an act in session %s: %s", session, why)  # the reason only, never the token
            return refusal("the request is not authenticated")
        if isinstance(payload, dict) and payload.get("act") in TURNING:
            return stream(host, identity, payload)  # the agent's text as it is written, then the act's typed end
        return host.handle(identity, payload)  # it refuses an act naming no case before any store is touched

    return invoke


@dataclass(frozen=True)
class Settings:
    region: str
    pool_id: str
    client_id: str
    case_table: str
    directory_table: str
    bucket: str
    key: str
    model: str
    methods: Path
    pack: Path
    set: Path
    host: str = LOOPBACK
    port: int = PORT
    act_seconds: float = ACT_CAP

    @classmethod
    def from_environment(cls, env: Mapping[str, str]) -> Settings:
        missing = [name for name in REQUIRED if not env.get(name)]
        if missing:
            raise SystemExit(f"the host needs {', '.join(missing)}")
        return cls(
            region=env["WORKFLOW_KERNEL_REGION"],
            pool_id=env["WORKFLOW_KERNEL_POOL_ID"],
            client_id=env["WORKFLOW_KERNEL_CLIENT_ID"],
            case_table=env["WORKFLOW_KERNEL_CASE_TABLE"],
            directory_table=env["WORKFLOW_KERNEL_DIRECTORY_TABLE"],
            bucket=env["WORKFLOW_KERNEL_BUCKET"],
            key=env["WORKFLOW_KERNEL_KEY"],
            model=env["WORKFLOW_KERNEL_MODEL"],
            methods=Path(env["WORKFLOW_KERNEL_METHODS"]),
            pack=Path(env["WORKFLOW_KERNEL_PACK"]),
            set=Path(env["WORKFLOW_KERNEL_SET"]),
            host=bind_address(env),
            port=int(env.get("WORKFLOW_KERNEL_PORT") or PORT),
            act_seconds=act_seconds(env),
        )


def act_seconds(env: Mapping[str, str]) -> float:
    """Each act's cap from WORKFLOW_KERNEL_ACT_SECONDS, or ACT_CAP; SystemExit at ACT_CAP_LIMIT or more, or if not a
    positive number: the host does not start."""
    given = env.get("WORKFLOW_KERNEL_ACT_SECONDS")
    try:
        seconds = float(given) if given else ACT_CAP
    except ValueError:
        raise SystemExit("WORKFLOW_KERNEL_ACT_SECONDS is a number of seconds") from None
    if not 0 < seconds < ACT_CAP_LIMIT:
        raise SystemExit(
            f"WORKFLOW_KERNEL_ACT_SECONDS is {seconds:g}: an act's cap is under {ACT_CAP_LIMIT:.0f} s, since the "
            "platform cuts a synchronous request at 900 s"
        )
    return seconds


def bound(settings: Settings) -> Any:
    """The set the host's systems are bound to, loaded through the pack's index as the evaluation loads it: every part
    the index pins must match its pin, and the set's methods must be the host's own. Anything else stops the host
    before it serves (SystemExit, each problem named)."""
    from ..packs.pack import load, load_index

    index, problems = load_index(settings.pack)
    loaded, more = load(settings.set, index=index) if index is not None else (None, [])
    problems += more
    if index is not None and Path(index.methods_root).resolve() != Path(settings.methods).resolve():
        problems.append(f"WORKFLOW_KERNEL_METHODS is {settings.methods}, not the pack's methods {index.methods_root}")
    if loaded is None or problems:
        raise SystemExit("the host's pack and set do not load: " + "; ".join(problems))
    return loaded


def build(
    settings: Settings, *, sessions: Callable[[], Any] | None = None, fetch: Callable[[str], dict] | None = None
) -> tuple[Host, Callable[[str | None], Identity]]:
    """The host over AWS: the case table and bucket, the directory, the pool's verifier and the model.

    Nothing here makes an AWS client: each act makes its own, from a session of its own (`sessions`, boto3's by
    default), inside the entrypoint. Only the verifier's key set outlives an act: public keys are no credential, and an
    unknown key id refetches once."""
    from botocore.config import Config

    from ..adapters.bedrock import CLIENT_CONFIG
    from ..adapters.bedrock_chat import agent_bounded  # langchain_aws too, its logger pinned: before the app runs
    from ..adapters.clock import UtcClock
    from ..adapters.dynamodb import DynamoDirectory, DynamoLock, DynamoStore
    from ..packs import targets
    from .identity import Verifier, identify, issuer_of

    loaded = bound(settings)  # before anything else: a pack or set that does not load stops the host here

    if sessions is None:
        import boto3

        def sessions() -> Any:
            return boto3.session.Session(region_name=settings.region)

    region = settings.region

    def store(case: str) -> DynamoStore:
        aws = sessions()
        return DynamoStore(
            aws.client("dynamodb", region_name=region),
            settings.case_table,
            case,
            s3=aws.client("s3", region_name=region),
            bucket=settings.bucket,
            kms_key=settings.key,
        )

    def lock(case: str) -> Any:
        return DynamoLock(sessions().client("dynamodb", region_name=region), settings.case_table)(case)

    def agent() -> Any:
        aws = sessions()  # one session for the act's turn; each model call's client bounded by what is left of the cap

        def client_for(seconds: float) -> Any:
            read, connect = cast(float, CLIENT_CONFIG["read_timeout"]), cast(float, CLIENT_CONFIG["connect_timeout"])
            bound = {**CLIENT_CONFIG, "read_timeout": max(1.0, min(seconds, read))}
            bound["connect_timeout"] = max(1.0, min(seconds, connect))
            return aws.client("bedrock-runtime", region_name=region, config=Config(**bound))

        return agent_bounded(client_for, settings.model, region=region)  # no client until a call is bounded

    issuer = issuer_of(region, settings.pool_id)
    # The verifier's key set may persist across acts: public keys are no credential, and an unknown key id refetches.
    verifier = Verifier(issuer, settings.client_id, fetch=fetch) if fetch else Verifier(issuer, settings.client_id)
    host = Host(
        store,
        clock=UtcClock(),
        agent=agent,
        library=library(settings.methods),
        targets=lambda: targets(loaded),  # fresh for every act; Host replays the case's calls into the fixtures
        replayed=frozenset(loaded.fixtures),  # the pack's fixture systems: in-process, deterministic, replayed
        lock=lock,
        act_seconds=settings.act_seconds,
    )

    def authenticate(authorization: str | None) -> Identity:
        directory = DynamoDirectory(sessions().client("dynamodb", region_name=region), settings.directory_table)
        return identify(verifier, directory, authorization)

    return host, authenticate


def make_app(host: Host, authenticate: Callable[[str | None], Identity]) -> Any:
    """The SDK's app with the one entrypoint; it serves /invocations and /ping."""
    from bedrock_agentcore.runtime import BedrockAgentCoreApp

    app = BedrockAgentCoreApp(debug=False)  # no debug actions: they would answer before the handler's checks
    app.entrypoint(handler(host, authenticate))
    return app


def serve(app: Any, address: str, port: int) -> None:
    """Listen on `address`, which is always given: the SDK's own default is every interface inside a container."""
    if not address:
        raise ValueError("the listener's address is always given")
    log.info("the host listens on %s:%d", address, port)
    app.run(port=port, host=address)


def app_for(settings: Settings) -> Any:
    """The host's app from its settings: the one way a host is built, deployed or on this machine (the local launcher
    puts the platform model in front of the same app)."""
    return make_app(*build(settings))


def refusals(settings: Settings, env: Mapping[str, str]) -> list[str]:
    """What stops the host at start: the environment that breaks or traces LangChain (kernel.agent.environment), and
    a model id the agent can't use (adapters.bedrock_chat.refusal)."""
    from ..adapters.bedrock_chat import refusal as model_refusal
    from ..kernel.agent.environment import refused

    problems = refused(env)
    reason = model_refusal(settings.model)
    return problems + ([reason] if reason else [])


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_environment(os.environ)
    problems = refusals(settings, os.environ)  # what would break the agent, or trace it, stops the host here
    if problems:
        raise SystemExit("the host does not start: " + "; ".join(problems))
    serve(app_for(settings), settings.host, settings.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
