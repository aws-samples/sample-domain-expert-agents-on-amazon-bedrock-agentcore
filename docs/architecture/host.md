# Host design: the kernel as a service on Amazon Bedrock AgentCore Runtime

The design of the service host: the kernel behind one AgentCore Runtime entrypoint, its identity, its store, its
client and its deployment. Inputs: the specification ([specification.md](../language/specification.md)) and the public AgentCore
Runtime and Amazon Cognito documentation.

<a id="part-1"></a>**1 The host app.** A `BedrockAgentCoreApp` with one `@app.entrypoint` handler; the SDK handles `/ping`. The payload is
one act on one case: `{"act": "open" | "join" | "bind" | "unbind" | "post" | "bring" | "confirm" | "decline" |
"approve" | "refuse" | "read" | "events", ...}` with the act's fields (text, document, stage, call id, an optional
reason on `decline` and `refuse`, `since` for events). It names no member: the acting member is always the verified
token's (3). The payload names its case, `"case": "case-<uuid>"`; an act whose payload names no case by that pattern is
refused before any store is touched. The session never names the case: AgentCore Runtime pins a runtimeSessionId to the
user who first used it and refuses any other user on it (HTTP 403, `{"message":"Access denied."}`), so the members of
one case each reach it through sessions of their own. The host uses the session id in its logs only and keeps no state
by it. A fresh session resumes a case by loading its journal from the store and re-checking it with the audit (G1–G9,
§6) before any act; a failed audit refuses the act and names the findings.

*Streaming.* An act that opens the agent's turn (`post`, `bring`, `confirm`, `decline`,
`approve`, `refuse`) is answered as server-sent events, as the runtime's HTTP contract allows: the handler returns an
async generator, which the SDK hands to Starlette as it is. The act runs in a worker thread; the agent's model
(LangChain's `ChatBedrockConverse`) is called with ConverseStream, and each text delta reaches the stream through a
LangChain callback as it arrives. Every event is a typed JSON value: `text` (a step's text, as
written), `step` (a step's end and its tool calls: with calls, its text was a working note), `keepalive` (after 15 s
with nothing to send, so that no intermediary cuts a silent stream), and exactly one `done` or `error` at the end. The
`done` carries the JSON act's answer exactly, with each stage's state as the record computes it, the reply's step and
the turn's token usage. The journal, the events and the act's semantics are those of the JSON act: the deltas of the
reply's step, joined, are the reply, which is the agent's message the journal holds. The act's cap (11) still holds;
the platform's limit on a stream is 60 minutes, and 10 MB a chunk. A caller that goes away is a cancel inside the
generator: the act stops at its next text delta, before its next step or as a step ends, its committed events stand,
and the case lock is released. A model call already under way runs until its next delta or its end. A reader that
stops but keeps the connection open never holds the act back. Every other act answers JSON. The SDK is pinned, and the
disconnect is tested through its own server.

<a id="part-2"></a>**2 Local run.** `app.run(port=8080, host=HOST)` with HOST read from `WORKFLOW_KERNEL_HOST`, defaulting to `127.0.0.1`
when unset; the code never passes `host=None`. The container image alone sets `WORKFLOW_KERNEL_HOST=0.0.0.0`, as the
runtime contract requires; that bind is inside the container, and a local container publishes the port to loopback only
(`-p 127.0.0.1:8080:8080`). Another machine reaches it through an SSH tunnel, never a wider publish. A local run takes
the deployed path and no other: `tools/local_host.py` reads the same environment
(`Settings.from_environment`), builds the same app (`app_for`), runs the Bedrock preflight on the settings' model and
region with the operator's credentials and serves only if its outcome is ok, listens on `127.0.0.1` only, and puts the
platform model in front (its session pinning, and its 424 for a container's non-2xx answer), and adds nothing else. The
user signs in to the real pool with real tokens, verified as deployed (3). A local run uses the operator's own AWS
credentials (the standard chain), not the runtime's role; reads and writes the deployed stores (the case and directory
tables, the bucket, the key) and calls the pinned model; and is serialised with every other writer of a case, deployed
or local, by the case's lock.

<a id="part-3"></a>**3 Identity and inbound auth.** People are users of one Amazon Cognito user pool; they have no IAM invoke path.
- *Runtime authorizer:* CUSTOM_JWT, `discoveryUrl` the pool's
  `https://cognito-idp.<region>.amazonaws.com/<pool-id>/.well-known/openid-configuration`, `allowedClients` the one
  app client's id (checked against the access token's `client_id`; Cognito access tokens carry no `aud`); the
  `Authorization` header allowlisted in requestHeaderConfiguration, so the handler reads it from
  `context.request_headers`.
- *The host verifies the token itself*, deployed and locally, before it maps any identity, never decoding it unverified:
  an RS256 signature against the pool's JWKS (fetched from the discovery document's `jwks_uri`, cached, refetched once
  on an unknown key id), `iss` the pool's issuer, `token_use` = `access`, `client_id` the app client's, `exp` and `nbf`
  with a small fixed leeway. Any failure refuses the act; nothing is logged of the token. A refusal, here or anywhere in
  the host, is a returned result, `{"ok": false, "reasons": [...]}`, which the SDK answers as its success response: the
  host sets no HTTP status of its own, since the platform replaces any non-2xx answer from the container with its own
  424 and a generic message. A fault is an uncaught exception, the SDK's to log and answer. In a streamed act (1), a
  refusal before the act (the token, the mapping) is that same JSON result; a refusal by the case is a `done` with
  `ok` false; and a fault is a typed `error` event with a fixed reason, its cause in the log alone, since the SDK would
  send an escaping exception's message to the caller.
- *Mapping:* a directory of pool users, `{sub → member id}`, in its own DynamoDB table, apart from the case table.
  Only the provisioning command writes it, under its own IAM principal, run by an operator when they create a user;
  the execution role may only read it (`dynamodb:GetItem` on that table, no write action): writing it needs the
  operator's provisioning role. The host maps the verified `sub` to its member id; a `sub` with
  no directory item is refused. An act by a member not bound in the case (§1.1) is refused, and no act can name another member:
  only `bind` and `unbind` name members, and only the case admin may send them (§1.1).
- *Admin and `open`:* a user may open a case only if the token's `cognito:groups` holds `case-openers`; the opener's
  member id becomes the case admin (§1.1), who joins methods and binds the others by member id. `open` on an existing
  case id is refused; any other act on an unknown id is refused.
- *User pool posture:* self sign-up disabled (admin-created users only); a password policy of at least 14 characters
  with every character class; one public app client with no secret, whose only auth flows are password sign-in (`ALLOW_USER_PASSWORD_AUTH`) and refresh (`ALLOW_REFRESH_TOKEN_AUTH`); access and
  ID tokens valid 15 minutes, refresh tokens 12 hours, token revocation on; user-existence errors suppressed; no hosted
  UI or domain; MFA optional with TOTP only; deletion protection on.

<a id="part-4"></a>**4 Deployment.** One AWS CDK app (Python) defines the pool and its client, the runtime with its authorizer, the case
and directory tables, the bucket, the KMS key, an ECR repository the runtime does not use, and the roles; cdk-nag's AWS
Solutions checks run in synthesis, and each finding is resolved or acknowledged with its written reason. The runtime is
aws-cdk-lib's AgentCore `Runtime` construct, and its image is built for ARM64, the runtime's architecture, from the
repository's Dockerfile and published by `cdk deploy` as a CDK asset into the CDK bootstrap's container repository, the
platform's out-of-the-box path: scan on push, immutable tags, AES256 encryption; the stack's own image repository is not
used. The execution role allows only: pulling its own image, `bedrock:InvokeModel` and
`bedrock:InvokeModelWithResponseStream` on the pinned model and inference-profile ARNs, read and conditional write on
the case table, `dynamodb:GetItem` alone on the directory table, read and write on the bucket's case prefix, use of the
store's key, and what the construct grants by default, accepted as the platform's out-of-the-box path (its image's pull,
its logs, X-Ray, metrics and workload-identity tokens; [What the app defines](deployment.md#what-the-app-defines) lists them). The runtime's authorizer takes the
pool's access tokens only (`token_use` = `access`, a custom claim), and the host checks it again. Tracing is off in
0.0.1. No resource policy or bucket policy carries an unconditioned `"Principal": "*"`. Verification order, before
anything else is claimed: (a) an invoke with no token is denied by the runtime; (b) a token from another pool, or from
another client of this pool, is denied; (c) a valid user of the pool not bound in the case is refused by the host; only
then (d) a bound member's act succeeds; and the execution role's policy and every resource policy are checked against
this list. The deployment is not done until (a)–(c) are observed.

<a id="part-5"></a>**5 Case store.** The journal is the source of truth (§1.1): a DynamoDB table, one item per event (partition key the
case id, sort key the sequence number), each item holding the event's line with its hash and the previous hash
unchanged, so the chain (G8) carries across sessions. An append is a conditional put on `attribute_not_exists` of
the next sequence number. An event line too large for an item (a long document) is stored whole in an S3 bucket with
all four Block Public Access settings on, SSE-KMS with a customer-managed key, a policy denying non-TLS access and no
public grants; the item holds its key and hash, so the journal's bytes are unchanged. The table is encrypted with the
same key; point-in-time recovery is on. Concurrent invocations of one case are serialised by the case lock (8).
The host rolls nothing back: the journal is append-only, each line a conditional write.

<a id="part-6"></a>**6 Configuration.** Environment variables or runtime parameters (model ids and reasoning settings, region, pool and
client ids, table, bucket and key names, caps per turn), validated at start: a missing or invalid value stops the host
before it serves. No secrets in files or variables: models and storage are reached with the execution role. The
bindings of integrations to targets are host configuration, per method; the evaluation CLI never configures the host.

*Bindings.* The host binds a method's systems the one way the evaluation does: through the pack
(`WORKFLOW_KERNEL_PACK`, its root) and the set whose data the systems serve (`WORKFLOW_KERNEL_SET`). The pack's index
pins every part and the set loader checks the set against it; a missing part or a mismatched pin stops the host before
it serves, and so do methods (`WORKFLOW_KERNEL_METHODS`) other than the pack's. Packaged material is served from the
method's own pinned file, and each fixture system by its pack's code, loaded only by its pinned hash. A demo
deployment therefore ships fictional in-process systems, the demo pack's two fixtures, with its set's data and nothing
sealed. A real deployment binds real targets instead, later, for example through AgentCore Gateway.

Targets are bound fresh for every act. A fixture's responses depend only on its data and the sequence of calls made to
it, so before each act the host replays the case's recorded calls to its fixture systems into them, in journal order,
and checks each response against the record: the journal, not a process's memory, holds a fixture's state across acts,
sessions and microVMs. A response that differs, or a recorded call to a fixture the host does not bind, refuses the
act. Replay applies to in-process fixtures alone: packaged material is read only, and a real target holds its own
state and is never replayed.
*The agent's environment.* The host does not start when the environment would break LangChain or trace the agent:
`LANGCHAIN_TRACING` or `LANGCHAIN_HANDLER` set (each makes every LangChain call fail), or `LANGSMITH_TRACING`,
`LANGSMITH_TRACING_V2` or `LANGCHAIN_TRACING_V2` set to true; nor when the agent's model id is an application inference
profile ARN, which only Bedrock's control plane resolves, a plane the agent never calls. The local host refuses the
same. Every turn runs with LangChain's tracing off, whatever the environment says.

Logs carry event metadata only (act and event kinds, sequence numbers, case and member ids, durations), never case
content, model text or tokens. `langchain_aws`'s logger is pinned to WARNING when it is imported, and the handler its
debug variable adds is removed.

<a id="part-7"></a>**7 Client and event stream.** The terminal client signs in with Cognito's password flow through the AWS SDK alone:
`InitiateAuth` with `USER_PASSWORD_AUTH`, and `RespondToAuthChallenge` for `NEW_PASSWORD_REQUIRED` at a first sign-in.
It reads the password, and a first sign-in's new password, with a no-echo prompt, holds each only for its one call, and
never writes either to a file, an environment variable, a log, a transcript or the journal. It never enables the SDK's
debug logging, which would log request bodies, and never overrides the Cognito endpoint, so the call goes over the SDK's
TLS. It holds the access, ID and refresh tokens in memory only, refreshes the access token with `REFRESH_TOKEN_AUTH`
before it expires, and signs in again once the refresh token lapses. However it stops (quit, Ctrl-C, the end of input),
it signs out: `RevokeToken` revokes the refresh token, and every token is forgotten. Every act it sends names the case
in its payload, through a runtime session id of the client's own: random from the system's secure source, 33–256
characters, never derived from the case or the user, minted fresh for each sign-in and each case, and held in memory
only. Events derived from the journal (claim transitions, questions, stage states and focus, held calls and their
answers, confirmations and declines, deliveries) carry their sequence numbers; the client polls `{"act": "events",
"since": N}` and receives every event after N in journal order, without gaps, the same on a repeated poll. A streamed
act (1) is shown live: the reply as Markdown, re-rendered at most every 100 ms, and each working note left dimmed. The
client reads the stream as it arrives, decoding UTF-8 incrementally, and handles the `done` as a JSON answer. A stream
that ends with neither `done` nor `error` was cut: the client says so and shows the case's events instead. No act is
ever sent twice, by the client or its transport, since a second request would run the turn again.

<a id="part-8"></a>**8 Read view, case lock and sessions.** `read` returns a human view of the case (the map, each stage's state, the
claims with evidence and states, open questions, documents, held calls, deliverable revisions), as the audit sees them;
it never appends. The runtime is set to platform version V2. Each member's session runs in a microVM of its own, so an
in-process lock serialises acts within one session only; across members, only the case's lock item in DynamoDB does. The
case lock admits one writer per case for a whole act (the member's act and the agent's turn it opens): the in-process
lock, and the lock item per case, taken with a conditional write, whose lease (900 s) outlasts any act (11). The
conditional append (5) is the backstop: if it ever fails, the act stops and the events already committed stand, each one
valid. Reads take no lock and see the last committed event. V2 builds a snapshot of the process once, at create or
update, and restores every session from it, so nothing made before the app runs may carry state across sessions: no AWS
client, credential, random seed or clock value is made at import or before `app.run()`. Each act makes its own clients
from a session of its own, inside the entrypoint. The agent's model is built for each act with no client at all (its
build-time clients refuse any call); each model call, each retry included, gets its own client, bounded by what is
left of the act's cap. Only the verifier's key set outlives an act: public keys are no
credential, and an unknown key id refetches once.

<a id="part-9"></a>**9 Answers open turns.** A member's answer to a confirmation (confirm or decline) or to a held call (approve or
refuse) is an act on the case, journaled with its optional reason (shown to the agent when given, never required).
It opens the agent's next turn, as a document a member brings does; the member who answered is the speaker (E3), and
E6 stays a message's check (§1.1, §1.5). The evaluation counts turns per opening act (framework §5), and its runner
asks after each turn for pending confirmations and approvals, each answer opening a turn of its own, whose
transcript the simulator gate rebuilds (framework §3).

<a id="part-10"></a>**10 One turn loop.** The act handler (verify the act's member, apply the act, run the agent's turn, return the new
events) is a library function; the entrypoint is a thin wrapper that verifies the token and calls it. The evaluation
runner calls the same function in process for each scheduled act, with its simulated members as the acting members
and no network auth, so runs exercise the host's path; only transport, identity and storage differ.

<a id="part-11"></a>**11 Scope, decisions and risks.** In 0.0.1: the host, local and deployable, the terminal client and the demo.
Out: multi-region, any interface beyond the terminal client. Streaming is in: the acts that open a turn stream, as
in 1. Decided:
- *Provisioning:* a separate operator script creates users, groups and directory items, never a step of the
  infrastructure code, so no user setup or credential lives in it. It prompts for, or generates, each initial
  password and never writes one to a file or a log.
- *Tokens:* access and ID tokens valid 15 minutes, refresh tokens 12 hours. MFA (TOTP) is optional for the demo and
  recommended for any real deployment.
- *Sign-in:* Cognito's password flow through the AWS SDK, as in 7: no third-party dependency and
  no SRP code of the project's own. The trade-off: with this flow the password travels to Cognito, inside TLS, where
  SRP never sends it. For any real deployment, MFA, the Plus plan's threat protection, and SRP or a passwordless flow
  where a dependency is acceptable are recommended ([Hardening](../guides/deploy.md#hardening-for-a-real-deployment)).
- *Store:* DynamoDB, with S3 for event lines too large for an item.
- *Case id:* the payload's `case`, as in 1, never the session id: the runtime pins a session to its first user.
- *Reasons:* a decline's or a refusal's reason is optional; when given it is journaled and shown to the agent.
- *A streamed act's cap:* the same as any act's, 12 minutes by default, though the platform allows a stream 60. The
  cap bounds an act's model cost; raising it is the maintainers' decision.

Risks: a deleted and recreated user gets a new `sub` and no directory item until provisioned again, so access never
carries over silently; a JWKS key rotation is absorbed by the one refetch; an act is cut by the platform's 15-minute
limit on a synchronous request (not by the session's 8-hour lifetime or its 15-minute idle limit), a limit that cannot
be raised, so the host caps each act at 12 minutes by default (WORKFLOW_KERNEL_ACT_SECONDS, refused at 13 minutes or
more), starts no agent step with less than 60 s left and bounds each model call's timeout, each retry's too, by what
remains; a cut act
keeps the events it committed, each valid, its answer names the cap, and the next act carries on; model cost per act is
bounded only by the per-turn caps (6); a policy edited after deployment could open access, so the checks of 4 run again
on every change.
