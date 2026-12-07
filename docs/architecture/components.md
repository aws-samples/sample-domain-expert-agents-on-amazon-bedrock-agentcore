# Components

The repository is one Python package, `workflow_kernel`, in a few sub-packages with strict import rules, plus the
infrastructure app and the operators' tools. [The kernel's modules](#the-kernels-modules) maps the kernel module by
module.

```mermaid no-run
flowchart TB
  subgraph package[workflow_kernel]
    kernel[kernel<br/>the engine: syntax, statics, case, guards,<br/>envelope, turns on LangChain, journal, audit]
    adapters[adapters<br/>model, clock, stores, targets]
    packs[packs<br/>a pack's index and sets; fixture binding]
    host[host<br/>the AgentCore entrypoint, identity, acts, stream]
    evaluation[evaluation<br/>runner, simulators, judge, gates, scoring]
    client[client<br/>the terminal client: sign-in, transport, view]
  end
  adapters --> kernel
  packs --> kernel
  packs --> adapters
  host --> kernel
  host --> adapters
  host --> packs
  evaluation --> kernel
  evaluation --> adapters
  evaluation --> packs
  evaluation --> host
  client -. HTTPS, one act per call .-> host
  infra[infra/<br/>AWS CDK app] -. deploys .-> host
  tools[tools/<br/>checks, local host, preflight, provisioning] -. operate .-> host
```

| Part | What it does | Where it is explained |
|---|---|---|
| `kernel` | the engine: loads and checks methods, folds the journal into a case, gives the agent its envelope, applies or refuses each action, runs a turn, audits a stored case | [Concepts](../concepts/overview.md), [the kernel's modules](#the-kernels-modules) |
| `adapters` | the outside world behind the kernel's ports: Amazon Bedrock (the agent's model through LangChain, the judge's and the simulators' through Converse directly), DynamoDB and S3 stores, files, packaged material, a clock | [ports](#ports) |
| `packs` | loads a pack's index and a set, checks every pin, binds a set's systems to their targets: one binding path for the evaluation and the host | [Integrations](../concepts/integrations.md#kinds-of-target) |
| `host` | the service host: verifies each caller's token, maps them to a member, applies one act and runs the agent's turn, streams the agent's text | [Request flow](request-flow.md), [host design](host.md) |
| `client` | the terminal client: signs in to Cognito, sends one act per command, shows the stream and the record's changes | [Try the demo](../guides/try-the-demo.md) |
| `evaluation` | runs scheduled cases with simulated members against a pack, judges and scores them | [Evaluation framework](../evaluation/framework.md) |
| `infra/` | the two AWS CDK stacks, synthesized with cdk-nag | [Deployment architecture](deployment.md) |
| `tools/` | the checks, the local host and its platform model, the Bedrock preflight, the provisioning tool, the replay and lockstep tools for the agent's turn | [Testing](../testing.md), [deployment](../guides/deploy.md) |

[State and memory](state-and-memory.md) says why the case and its journal are the kernel's own, not an agent framework's
state and checkpointer.

## The import rules

The import contract (`tools/check_imports.py`, run on every change) holds:

- the kernel imports none of the others: it knows nothing of models, AWS, packs, hosts or evaluation;
- the adapters do not import the host, the packs or the evaluation;
- the packs import only the kernel and the adapters;
- the host does not import the evaluation (the evaluation calls the host's act loop, never the other way round);
- the client imports none of the kernel, the adapters, the host or the evaluation, and nothing imports it: it reaches
  a host only over HTTPS; its screen library is in the `client` extra and imported by the client alone;
- LangChain's agent stack (`langchain`, `langchain_core`, `langgraph`, `langsmith`) is imported by the kernel's agent
  package (`kernel/agent`) and the Bedrock chat adapter (`adapters/bedrock_chat.py`) alone, and its AWS integration
  (`langchain_aws`) by that adapter alone;
- a dynamic import by string is refused in the kernel, the adapters, the packs and the host, since it cannot be checked;
- nothing in the package imports a script of `tools/`.

Because of these rules, the kernel can be read and tested on its own, the client can be shipped without the server,
and the image holds the host and nothing of the tools or the evaluation.

## The commands

The package installs four:

- `workflow-kernel`: `validate`, which checks method folders against the static semantics and prints each one's
  freeze hash ([Author a method](../guides/author-a-method.md#3-validate-it)), and `audit CASE`, which re-checks G1–G9
  on a case folder from its journal alone. A deployed host audits each case itself, before any act on it.
- `workflow-kernel-eval`: the evaluation ([Run a batch](../evaluation/framework.md#run-a-batch)).
- `workflow-kernel-host`: the service host's entry point, which the container image runs. `tools/local_host.py` runs
  the same app on the developer's machine, on `127.0.0.1` only, behind a model of the platform
  ([Local runs](../guides/deploy.md#local-runs)).
- `workflow-kernel-client`: the terminal client ([Try the demo](../guides/try-the-demo.md)).

## The kernel's modules

*The modules are the conformance obligations of §6, mapped to the sections they implement. The specification governs.
A bare §n names a section of the [specification](../language/specification.md); "framework §n" names one of the
[evaluation framework](../evaluation/framework.md).*

**Shape.** The core is deterministic and event-sourced. A case's state is a pure fold of its journal (§1.1).

- Every change is a host command or an agent action.
- The engine checks it against the guards and appends events, or refuses it with every reason (E4).
- Anything non-deterministic sits behind a port: the model, the clock, the integration targets and storage.
  Members' messages and documents arrive as host commands and are journaled.
- The core never reads the clock and never draws a random number. Time arrives as journaled input, and identifiers
  are derived from the journal.
- On replay, the recorded outside inputs, with the recorded model outputs, reproduce the journal hash (framework §2);
  a mismatch is reported as an engine bug.
- One writer per case.

| Module | Spec | Responsibility |
|---|---|---|
| `syntax` | §2 | Load a method folder into a method tree, resolving `{file:}` text. Scalars are kept as written, so typing is never the YAML loader's.¹ |
| `statics` | §3 | Rules 1–9, with every violation at once and its path. A method that fails does not run. |
| `journal` | §1.1, G8 | An append-only chain of canonical events, each hashed with its predecessor, behind a storage port. |
| `case` | §1.1–§1.3 | The fold: members and bindings over time; documents, versioned; claims, with their states, readings and the computed stale flag; questions. |
| `stages` | §1.4 | Stage states, the focus rules, method joins, and progress, all computed and never written. |
| `envelope` | §1.5 | E1–E3 rendered from state, stable parts first so the provider's prefix cache holds. E4 as a tool surface, E5 scope, and the E6 extra step. |
| `engine` | §4 | Commands to guard checks to events. Agent actions (E4) and host acts: join, bind, message, document, confirm, decline, approve, refuse. |
| `turns` | §1.5 | A turn: its opener (a message, a brought document or an answer) and its speaker, E6's check and its text, the turn's result, and the reply journaled as the agent's message. Its steps run on `agent`. |
| `agent` | §1.5, E4, E6 | The turn's steps on LangChain's `create_agent`, built once per kind of model and cap, with no checkpointer: the case and the journal are the record. Each model call gets the envelope rendered for it and the kernel's tool specs, unchanged. One executor gives the engine each call's arguments as sent, one at a time in reply order; after an engine fault no later call runs. A reply's calls are read strictly into one list in reply order, each value as sent, and an input that is no object, or no JSON, goes to the engine, which refuses it. The cut step, E6 once, the cap of 20 steps, and the act's cap on each model call are its rules. Refusals go back to the agent as tool results. |
| `guards` | §1.6 | G1–G10 as pure predicates over a state and its proposed events, each returning every reason. |
| `deliver` | G8, G9 | Revisions, and the stamp computed from the record. |
| `integrations` | §1.1, §2.2, §3 rule 9, E5, G10 | A target port, bound by system name, with each call held until approved and recorded with its target and version; a call the target fails is recorded as failed. Every source is a system, packaged material included. |
| `audit` | §6 | Rebuild the case from the journal alone and re-run G1–G9 at every transition, without the engine's command path. |

## Ports

The core defines five ports and contains no adapter:

- `model`: in live runs, the agent's model is LangChain's `ChatBedrockConverse` on ConverseStream
  (`adapters/bedrock_chat.py`), and the judge's and the simulators' are Bedrock Converse through `adapters/bedrock.py`;
  a scripted agent for clause tests runs as a LangChain chat model over the same port;
- `clock`;
- `store`: journal lines on disk. Documents are stored inline in the journal, normalised and content-hashed, so a
  stored case is its journal alone;
- `targets`: in-process fixtures now, MCP or a gateway later (§3, rule 9);
- `observer`: a stream of model calls, tokens and refusals, which the evaluation turns into the sidecar: a run's
  record of every model call, kept beside its journal (framework §2).

## The evaluation, the host and the client

**Evaluation.** The evaluation is a sibling package in this repository, not a kernel module. It holds the runner,
simulators, judge, gates, scorers and report (framework §2–§7).

- Of the kernel, it uses the host interface, the journal reader and the observer, as an external consumer would. It
  also imports the adapters, the packs and the host, as [the import rules](#the-import-rules) allow: each scheduled
  member act goes through the service host's act loop (`host.acts.act`), the simulated member acting, so runs take
  the host's path; only transport, identity and storage differ ([the host's design, 10](host.md#part-10)).
- Its audit gate re-checks G10 from the journal reader: every recorded call lies within its stage's integrations, and
  every act follows its approval. The kernel's audit covers G1–G9, as §6 requires.
- The kernel never imports it.
- This keeps the kernel's surface equal to §6: no kernel module imports anything that scores.

**The service host.** A third package, `host`, puts the kernel behind one entrypoint on Amazon Bedrock AgentCore
Runtime ([the host's design](host.md)). Its act loop applies one member act to one case and runs the agent's turn
it opens; its entrypoint verifies the caller's token, maps it to a member through a read-only directory and hands the
act to the loop. It imports the kernel and the adapters, never the evaluation. A case's journal lives in DynamoDB,
with S3 for lines too large for an item (`adapters/dynamodb.py`).

**The client.** A fourth package, `client`, holds the terminal client's parts ([the host's design, 7](host.md#part-7)):
Cognito sign-in through the AWS SDK alone, the transports to a host (an AgentCore runtime over HTTPS with a bearer
token, or the local host at 127.0.0.1), the event cursor, and the terminal loop over them (`workflow-kernel-client`). It
reaches a host only through a transport, over the payload contract, so it imports no other package of the project, and
none imports it.

## Layout

```text no-run
src/workflow_kernel/kernel/      the modules above, and the ports' interfaces
src/workflow_kernel/adapters/    models (Bedrock: the agent's through LangChain, the judge's and the simulators'
                                 direct), stores (files; DynamoDB with S3, the case lock and the directory),
                                 the wall clock, targets (fixtures; the generic read-only target for packaged material)
src/workflow_kernel/host/        the service host: the act loop, the entrypoint, token verification
src/workflow_kernel/client/      the terminal client: sign-in, transports, the event cursor, the terminal loop
src/workflow_kernel/evaluation/  the framework
src/workflow_kernel/packs/       a pack's loader, its fixtures' code loaded by its pin, the targets a set binds
src/workflow_kernel/cli.py       the kernel's command line (workflow-kernel), which wires the file store to the audit
eval/judge/definitions.yaml      the judge's core definitions: world-neutral, the framework's own
eval/packs/<pack>/               each pack's public parts (the pack contract); the dev pack's frozen methods in
                                 eval/packs/synthetic/methods/
demo/                            the demo's pack, which the image serves by default: its method, its two fixtures,
                                 its set, and the renderer of its documents
tests/clauses/                   one test per specification clause, named by it; scripted agent, placeholder register
tests/evaluation/                the framework's own tests: scripted agents, placeholder fixtures
tests/host/                      the host's tests: a local key standing in for a pool, in-memory AWS clients
tests/client/                    the client's tests: the SDK's stubbed Cognito client, recorded requests, the local host
tools/local_host.py              the deployed host's app on this machine: same environment, loopback only
tools/provision.py               the operator's tool: a pool user and their directory item
tools/replay.py                  a stored batch replayed through the agent's turn, beside the previous loop
tools/request_parity.py          the previous turn loop, for the lockstep, and the diff of each Converse request
Dockerfile                       the host's ARM64 image
infra/                           the AWS CDK app (its own lock), synthesized with cdk-nag
```

A mechanical fence test fails if anything under `tests/` refers to `eval/packs/`.

## Decisions

1. **Python 3.12.** The core has one dependency, a YAML loader; its agent package adds LangChain's agent stack. The
   adapters add the AWS SDK and LangChain's AWS integration.
   *Alternative:* TypeScript. *Why Python:* the model SDK, YAML handling and test tooling, in one language.
2. **A deterministic, event-sourced core with five ports**, as above. Replay and the journal-only audit both require
   it. *Alternative:* stateful objects with a log on the side, which would make replay an add-on and fragile.
3. **Shared guard predicates.** The engine and the audit use the same `guards` library. The audit shares
   nothing else, folding the journal itself, so it catches command-path bugs and tampering. Clause tests guard the
   predicates themselves. *Alternative:* an independent second implementation for the audit, which doubles the
   audit's cost.
4. **Evaluation as a sibling package**, with the sidecar fed through the `observer` port.
5. **The layout above.** The methods folder, formerly eval/methods, was confirmed where it was; the pack contract
   ([framework §10](../evaluation/framework.md#10-packs)) moved it, unchanged, into the dev pack.
6. **The agent on LangChain.** The turn's steps run on LangChain's documented constructs: `create_agent` with a
   runtime context for the turn's handles and its own state for the turn's record; middleware that sets the envelope
   for each model call and holds the kernel's rules (the strict reading of a reply's calls, the cut step, E6, the act's
   cap); `ModelCallLimitMiddleware` for the cap of 20; `ModelRetryMiddleware` configured to the adapter's retries; and
   the Bedrock prompt-caching middleware beside the kernel's two cache points. The case and the journal stay the
   kernel's own, with no checkpointer, so replay and the journal-only audit hold as before
   ([State and memory](state-and-memory.md) says why). *Alternative:* the kernel's
   own loop over the model port, as before.

¹ YAML 1.1 loaders type unquoted scalars (`yes`, `no`, `on` and dates) implicitly (engineering notes). The method
language types values itself (§2.4), so the loader must not.
