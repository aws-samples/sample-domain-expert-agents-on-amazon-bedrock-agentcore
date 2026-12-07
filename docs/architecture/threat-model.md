# Threat model

The sample's threat model, for a security review: what is at stake, who acts, where the trust boundaries are, and
each threat with what checks or refuses it and what remains. [Security](security.md) is the short form.

## Scope and summary

The sample runs an expert's method as a case: the members of a case talk with an agent on LangChain, which calls
Claude on Amazon Bedrock and acts only through the engine's actions; the engine checks every action against its guards
(G1–G10) and journals it. This model covers the deployed service on Amazon Bedrock AgentCore Runtime (its JWT
authorizer, the host container, the engine and its guards, the agent), the terminal client and its Amazon Cognito
sign-in, the stores (two DynamoDB tables, an S3 bucket with its access-log bucket, a KMS key), the CI workflows, and
the operator tools: provisioning, the local host and the evaluation. It does not cover the AWS account's own baseline,
the real systems a real deployment would bind, or any interface beyond the terminal client.

## Assets

| Asset | Where it lives |
|---|---|
| Case content: messages, brought documents, the agent's replies, claims, calls to systems with their requests and responses | the case table; the bucket for lines too large for an item ([Data kept](deployment.md#data-kept)) |
| The record's integrity: a decision only from its decider's message, cited evidence that exists, every event journaled | the journal, a hash chain (G8) |
| Who is who: each pool user's member id, the `case-openers` group, each case's admin and role bindings | the directory table, the user pool, the journal |
| Credentials: members' passwords and tokens, the execution role, the operators' credentials, the CI roles | the client's memory, the runtime, the operator's machine, GitHub OIDC |
| The account's spend | Amazon Bedrock calls, billed per token |
| What runs: the image, the locked dependencies, a pack's fixture code | the CDK bootstrap's container repository, `uv.lock`, the pack's index |

## Actors

- **Legitimate**: a *member* (a pool user, bound to roles in a case); a case's *admin* (its opener, from
  `case-openers`, who binds the others); the *operator* (deploys, provisions, runs a local host or an evaluation with
  their own credentials; trusted); the *maintainers* (the repository and the CI roles; trusted). *The agent* acts only
  through the engine, and its output is untrusted.
- **Adversarial**: an anonymous caller; a valid pool user outside a case; a member acting beyond their roles or as
  another; the author of hostile text that reaches the model (a document, a message, a system's response); a
  compromised host process; a supply-chain attacker (a dependency, the base image, an action, a pack's code); a pull
  request's author.

## Trust boundaries and data flow

```mermaid no-run
flowchart LR
  subgraph member["Member's machine"]
    client[Terminal client]
  end
  subgraph account["AWS account"]
    cognito[Amazon Cognito<br/>user pool]
    subgraph runtime["AgentCore Runtime"]
      authz[JWT authorizer]
      subgraph vm["Session microVM"]
        host[Host container<br/>identity, engine, guards, agent]
        fixture[Pack fixtures<br/>pinned code]
      end
    end
    bedrock[Amazon Bedrock<br/>the pinned model]
    cases[(Case table)]
    directory[(Directory table)]
    bucket[(S3 bucket)]
    kms[KMS key]
  end
  subgraph operator["Operator's machine"]
    tools[provisioning, local host,<br/>evaluation]
  end
  subgraph github["GitHub Actions"]
    ci[manual workflows]
  end
  client -->|B1 password, TLS| cognito
  client -->|B1 act and access token, TLS| authz
  authz -->|B2 admitted request| host
  host -->|B5 pinned code| fixture
  host -->|B3 envelope out, text and tool calls back| bedrock
  host -->|B4 conditional writes| cases
  host -->|B4 GetItem only| directory
  host -->|B4 large lines| bucket
  cases -.-> kms
  bucket -.-> kms
  tools -->|B6 own credentials| cognito
  tools -->|B6 own credentials| directory
  tools -->|B6 own credentials| bedrock
  ci -->|B7 OIDC role| bedrock
  ci -.->|B7 no token, denial checks| authz
```

- **B1** member to AWS, over TLS: the password (and a TOTP code, if enrolled) to Cognito, tokens back; each act with
  its access token to the runtime, JSON answers and streamed events back.
- **B2** authorizer to host: an admitted request, its `Authorization` header (the one header allowlisted), the client's
  session id, the payload naming its case.
- **B3** host to Bedrock: the envelope, which renders case content; back, the model's text and tool calls, untrusted.
- **B4** host to stores, under the execution role: journal lines, large lines, directory reads; the key only through
  DynamoDB and S3.
- **B5** a pack's code into the host process: a fixture's bytes, compiled and run there.
- **B6** operator to account, under the operator's own credentials: users and directory items; a local host's acts on
  the deployed stores; an evaluation's model calls.
- **B7** GitHub to account: a short-lived OIDC role for the two manual workflows that reach AWS; deploy-check's
  invokes with no token, or a forged one.

## Threats and mitigations

| ID | STRIDE | Threat | What checks or refuses it (with where) | Residual |
|---|---|---|---|---|
| T1 | S | No token, a forged one, or a token of another pool or client | The runtime's JWT authorizer admits only an access token of the pool's one client (`infra/stacks.py`); the host verifies it again before touching any case: RS256 against the pool's key set, issuer, `token_use` = `access`, `client_id`, `exp`, `nbf` (`src/workflow_kernel/host/identity.py`). Checks 1–3 of [Verification](../guides/deploy.md#verification-before-anything-else-is-claimed) | A policy edited later could open access: the checks run again, by hand, after any change to a policy |
| T2 | E, I | A valid pool user acting on, or reading, a case they are not in | A `sub` with no directory item is refused; every act but `open` (`read` and `events` included) is refused unless its member is the case's admin or bound in it; `open` only for `case-openers`, never on an existing case (`src/workflow_kernel/host/acts.py`) | The refusal tells whether a case id exists. Case isolation is the host's code, not IAM: the role reaches every case in the table |
| T3 | S | A member acting as another | No act names its member: it is always the verified token's. Only the admin's `bind` and `unbind` name members (`src/workflow_kernel/kernel/engine.py`). Provisioning never remaps a `sub` and never maps the id `agent` (`tools/provision.py`); the audit finds a member under the agent's name | Provisioning maps a new `sub` to any member id it is given, an existing one included: the operator is trusted |
| T4 | S | Session hijack across members, or a stolen token | The runtime pins a session to its first user and refuses any other; the host keeps no state by session and takes the case from the payload (`src/workflow_kernel/host/app.py`); each session has its own microVM. Session ids come from the system's secure source, fresh per sign-in and case; tokens stay in memory, and quitting revokes the refresh token (`src/workflow_kernel/client/transport.py`, `src/workflow_kernel/client/signin.py`) | Tokens are verified offline: a stolen access token works until it expires (15 minutes), revoked or not; a refresh token until revoked or 12 hours |
| T5 | T, I | A compromised host, or its operator, remapping people | The execution role may only `GetItem` the directory; only provisioning writes it, under the operator's principal (`infra/stacks.py`) | A compromised host holds the role: it can read and write every case and call the model. Account administrators can change every store |
| T6 | T, R | Tampering with, or truncating, the record | A SHA-256 hash chain over consecutive sequence numbers (G8, `src/workflow_kernel/kernel/journal.py`); each line its own conditional put, never overwritten by the host, and the role has no `DeleteItem`; a large line checked on every read against the hash its item holds, in a versioned bucket (`src/workflow_kernel/adapters/dynamodb.py`). A resumed case is audited (G1–G9) from its journal alone; a failed audit refuses the act (`src/workflow_kernel/kernel/audit.py`). Decisions record who took them (G3); point-in-time recovery is on | The chain is neither keyed nor anchored outside the table: it finds an edited or missing line, not a removed tail or a tail rewritten with fresh hashes, by anyone who can write the table (the role's writes carry no IAM condition). In one session, only a journal whose length changed is audited again. G10 is re-checked by the evaluation's audit gate, not the host's |
| T7 | I | Case content read at rest or in transit | Tables and bucket encrypted with a customer-managed KMS key, rotation on, used only through DynamoDB and S3; Block Public Access and a TLS-only policy on both buckets; no unconditioned `"Principal": "*"`; cdk-nag in synthesis (`infra/stacks.py`, `infra/tests/test_template.py`). The client refuses a TLS context that does not verify certificates | Whoever administers the account and its key can read every case. Case content is the model's input (B3) |
| T8 | E, T | Prompt injection through a document, a message or a system's response | The agent has no tool of its own: each call is one of the engine's actions on its one case (`establish`, `retract`, `ask`, `propose`, `read`, `complete`, `focus`, `deliver`, the joined methods' system operations), checked before it changes anything (`src/workflow_kernel/kernel/agent/rules.py`). A decision only from a message of a member bound to its deciding role (G3); cited evidence must exist (G1); no stage put up while a question on it is open, and done only once its confirmer confirms (G6); a call only to the active stage's systems, and an act held until a member of its approving role approves that exact request, a changed request a new hold (G10). [Guards](../concepts/guards.md) | The engine checks that cited evidence exists, not that a judgement is right; people confirm stages; the [evaluation](../evaluation/framework.md) measures soundness. Injected text can still steer what the agent proposes and writes, and which of the active stage's read operations it calls: reads are not held |
| T9 | E, R | The agent deciding for a person, or approving its own act | G3; the agent's reply is never a member's message (G1). Confirm, decline, approve and refuse are member acts, checked against the role; an approved act runs its recorded request unchanged (`src/workflow_kernel/kernel/engine.py`). The client approves only by command and shows the exact request (`src/workflow_kernel/client/terminal.py`) | The engine checks who approved which request, not whether it was wise; the stamp (G9) states decisions and who took them, not that the body is faithful |
| T10 | T | Relayed text driving a terminal | Control characters (but newline and tab) and bidirectional overrides escaped; rich Text, never markup; Markdown with hyperlinks off (`src/workflow_kernel/client/render.py`, `src/workflow_kernel/client/view.py`) | Markdown can still format text to mislead a reader |
| T11 | I | Secrets or content in logs | The host logs event metadata only: kinds, sequence numbers, case and member ids, durations, a refusal's reason, never a token (`src/workflow_kernel/host/app.py`); `langchain_aws`'s logger pinned to WARNING. The client reads passwords with no echo and pins the AWS SDK's loggers (`src/workflow_kernel/client/signin.py`). No credential in a file, the image or a workflow; the scrub check scans for account details (`tools/check_scrub.py`) | A fault's traceback is logged as raised, with whatever its message holds. Logs are kept until a retention period is set |
| T12 | I | LangChain or LangSmith tracing sending case text out | Every turn runs with LangChain's tracing off in code (`src/workflow_kernel/kernel/agent/agent.py`); the host, the local host and the evaluation refuse to start with a LangSmith or LangChain tracing variable switched on (`src/workflow_kernel/kernel/agent/environment.py`); the runtime's tracing is off | Turning the runtime's tracing on needs redaction first ([Switching tracing on](../guides/deploy.md#switching-tracing-on)). Egress is not restricted (PUBLIC mode) |
| T13 | D | Runaway model cost | Per act: at most 20 model steps, 16,384 output tokens a step, four retries on a throttle, and a 12-minute cap (13 minutes or more refused at start); no step starts with under 60 s left (`src/workflow_kernel/host/acts.py`, `src/workflow_kernel/adapters/bedrock.py`). The role invokes the pinned model alone | No bound of the host's own on the number of acts or the size of a message or document. Set a budget alert ([Cost](../guides/deploy.md#cost)) |
| T14 | D | Two writers on one case, or a host dying mid-act | One writer per act through the case's lock, a conditional write with a 900 s lease; the conditional append is the backstop; a cut act keeps its committed events (`src/workflow_kernel/adapters/dynamodb.py`) | A lock outlives a dead host by up to its lease. A mapped pool user outside a case holds its lock while their act is refused, so a member's act at that moment is told the case is busy; no rate limit of the sample's own |
| T15 | I | Errors revealing internals | A refusal is a returned result; an unauthenticated caller learns only that; a JSON fault is the platform's generic 424; a streamed fault is a typed `error` with a fixed reason, its cause in the log alone; the SDK's debug actions off (`src/workflow_kernel/host/stream.py`, `tests/host/test_listener.py`) | A case's refusals name the guard and the reason to its members, by design |
| T16 | T, E | A malicious or modified pack fixture | Its code runs only as the bytes whose SHA-256 the pack's index pins: no pin, or a mismatch, is refused before any of it is compiled, and the bytes compiled are the bytes checked (`src/workflow_kernel/packs/fixtures.py`); every part of the pack is pinned, and a mismatch stops the host before it serves; pack code imports only the standard library (`tools/check_boundary.py`) | The pin checks the bytes, not that they are benign: whoever changes the pack can change its pin. A fixture runs in the host's process, with its role. Review a pack's code before serving it |
| T17 | T | Dependency and supply chain | `uv.lock` pins every version and hash, installed with `--locked` in the image and every workflow; the LangChain stack and the AgentCore SDK pinned exactly in `pyproject.toml`; base images from Amazon ECR Public pinned by digest; uv by version and wheel hash; a non-root user (`Dockerfile`, `tests/test_image.py`); the CDK CLI by `npm ci --ignore-scripts` | A pin fixes the bytes, not their safety. The base image has open OS findings ([Known limitations](../limitations.md)) |
| T18 | T, E | CI reaching the account or a secret | Actions pinned by commit SHA; `contents: read`, and an OIDC token only for the two workflows that reach AWS; no stored secret; no input spliced into a script; the costly workflows by hand alone; pull requests get the free one, with no AWS (`.github/workflows/`, `tests/test_workflows.py`) | The OIDC roles are the maintainers' to create, scoped as [In CI](../../CONTRIBUTING.md#in-ci) lists |
| T19 | I, E | A wide listener | The host binds `WORKFLOW_KERNEL_HOST`, loopback when unset, always passed to the SDK; only the image sets `0.0.0.0`, inside the container; the local host refuses any other address (`tools/local_host.py`, `tests/host/test_listener.py`) | Another machine reaches a local host only through a tunnel its operator opens |
| T20 | S, I | The operator tools' credentials and passwords | Provisioning uses the operator's own credentials, sends no invitation, and shows a generated initial password once, on a terminal only, writing it nowhere; it is replaced at first sign-in (`tools/provision.py`). An evaluation runs under the operator's credentials, each run stopped at its caps, an agent cost of $15 among them when a price table is given (`src/workflow_kernel/evaluation/runner.py`) | The password reaches its person by the operator's channel. The cost cap counts the agent alone: a batch's simulated members and judge cost more ([Running a batch](../evaluation/running-a-batch.md#3-how-long-and-what-it-costs)) |

## Assumptions and out of scope

- **The AWS account's baseline** (administrators, audit trail, guardrails, budgets) is the account's; its
  administrators are trusted.
- **The managed services behave as documented**: the runtime's authorizer, session pinning and microVMs; Cognito's
  tokens; the stores' encryption. What Amazon Bedrock does with its input is the service's.
- **No real system is bound**: a demo deployment ships the demo pack's fictional in-process systems. A real target's
  credentials, authorization and data are not covered ([Bind a system](../guides/bind-a-system.md)).
- **The demo's sign-in**: Cognito's password flow, the password sent to Cognito inside TLS; MFA (TOTP) optional; no
  threat protection plan ([Before production](../../README.md#before-production)).
- **Network mode PUBLIC**: outbound only; requests reach the host only through the AgentCore endpoint, behind its
  authorizer. The VPC mode is the hardening path ([Network](deployment.md#network)).
- **The base image's open findings**, in operating-system packages, as [Known limitations](../limitations.md) lists
  them; the host runs Python and invokes no util-linux tool.
- **The members' machines** are theirs; **the evaluation's own integrity** is [Integrity](../evaluation/integrity.md)'s.
- **One region, one pool, one interface**: the terminal client.

The short form, and the checks a deployment must pass, are in [Security](security.md); what the sample does not do
yet is in [Known limitations](../limitations.md).
