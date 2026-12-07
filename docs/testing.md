# Testing

How this repository is tested: each layer, what it catches, when to run it and what it costs. The commands are in
[CONTRIBUTING.md](../CONTRIBUTING.md#the-checks); why the tests are written as they are is in
[How this is developed](development/how-this-is-developed.md).

## The layers

| Layer | What it catches | When | Cost |
|---|---|---|---|
| **Clause tests** (`tests/clauses/`) | the kernel breaking a clause of the specification: a static rule, a claim or question state, focus, an envelope effect, a guard, the audit. Each test names its clause, and uses only placeholder methods (`m`, stages `a`/`b`) | every change | seconds; offline |
| **Component tests** (`tests/host/`, `tests/client/`, `tests/evaluation/`, `tests/packs/`) | the host's token checks, acts, streaming, caps and replay; the client's sign-in, transport and view; the evaluation's runner, judge, gates and scoring; the pack loader and fixture binding. Every AWS service and model is a local stand-in | every change | seconds; offline |
| **Pack tests** (`eval/packs/<pack>/tests/`, `demo/tests/`) | a pack's own parts drifting from their pins or specification: its index, its guidance, its fixture; for the demo, its case walked to its delivery and the README's refusal table, each row played | every change | seconds; offline |
| **Repository tests** (`tests/test_*.py`) | the image holding more or less than it must, the workflows' pins and permissions, the README's disclaimer, the tests reaching into a pack (the fence), a test reading the terminal | every change | seconds; offline |
| **Static checks** | lint, format, types, the import contract, the scrub (no internal codes or account details), the docs (every block runs or is marked, every link and path resolves), the boundary (no pack term in the framework), the leak check's smoke form (against a random placeholder held-out register; with no held-out register the check exits 2, since nothing was checked) | every change | seconds; offline |
| **Infrastructure tests** (`infra/tests/`) | the CDK app no longer synthesizing, an unacknowledged cdk-nag finding, a template holding other than the design says: the execution role's exact permissions, no public principal, encryption, retention | every change to `infra/` or the host's settings | a few minutes, with Node.js; offline |
| **Mutation check** (`tools/mutate.py`) | a test that passes whatever the code does: each catalogued mutation of the source must make a test fail | before a release, or after a change to the catalogue | runner hours: about 12 for the whole catalogue; offline |
| **Replay and lockstep** (`tools/replay.py`, `tools/request_parity.py`) | a change to the agent's turn or its model's wiring that moves a journal, a sidecar or a request: a stored batch replayed through its recorded replies and through the agent's model over a stub client, each beside the previous turn loop; every step's request compared with that loop's, and every Converse request diffed with what it sent | before a LangChain upgrade, and after a change to `kernel/agent` or `adapters/bedrock_chat.py` | minutes; offline |
| **Deployment checks** | a deployment that admits a caller it should not: no token, a foreign token, an unbound pool user; then a bound member's act | after every deploy and every change to a policy | a fraction of a cent; your AWS account |
| **Evaluation batches** | what the record cannot show: whether the agent's work is relevant, sound and faithful, on live, unscripted runs with simulated members. A development batch is scored against the published register, each judge task calibrated first against the published calibration set and each judged number reported beside its task's result ([Run a batch](evaluation/framework.md#run-a-batch)) | when a change could move the agent's behaviour | Bedrock calls, bounded by the batch's caps: dollars, not cents; your AWS account |

The first five layers are what `uv run pytest` and the checks run: no model, no AWS account and no network.

## What the tests do not do

- No test calls a model or an AWS service: each is a recorded or scripted stand-in, so a test passing says nothing
  about a model's behaviour. That is the evaluation's job.
- No test of the framework uses a real-world scenario, and none reads a pack's files: the fence keeps realistic
  material in the packs, where only their own tests and the evaluation read it.
- The deployment's checks are not in the suite: they need a deployment, and a member's checks need a member's sign-in.

## CI

```mermaid no-run
flowchart LR
  pr([Pull request or push to main]) --> ci[ci.yml<br/>checks, tests, infrastructure synth]
  hand([By hand]) --> mutation[mutation.yml<br/>four shards of the catalogue]
  hand --> deploycheck[deploy-check.yml<br/>denials and the Bedrock preflight]
  hand --> evaluation[evaluation.yml<br/>one development batch]
  deploycheck -. GitHub OIDC .-> aws[(Your AWS account)]
  evaluation -. GitHub OIDC .-> aws
```

Each workflow's trigger, steps, permissions and cost are in [CONTRIBUTING.md](../CONTRIBUTING.md#in-ci), the one
table of them.
