# Contributing

The specification ([docs/language/specification.md](docs/language/specification.md)) is the contract, and a change
to the language passes the review gate ([docs/language/review-gate.md](docs/language/review-gate.md)) before it
enters the specification. Code follows the specification, and every test names the clause it verifies.
Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## In short

1. **Fork the repository**, and make a branch for the change.
2. **Set up once**, from the repository's root: `uv sync --locked --extra dev --extra host --extra client`.
3. **Write the test first**, naming the clause it verifies, then the change ([Changes](#changes)).
4. **Run the checks locally** ([The checks](#the-checks)).
5. **Open a pull request.** CI runs the checks again; the maintainers review it, and merge it once it is accepted
   and the checks pass. A change to the language goes through the review gate first, as an issue labelled
   `language` ([Proposing a change](#proposing-a-change)).

[How this is developed](docs/development/how-this-is-developed.md) describes the maintainers' own practice, for a team
that wants to copy it; a contributor needs none of it.

## Proposing a change

- **A bug, or a change to the code or the docs**: open a GitHub issue that says what you saw and what you expected,
  or a pull request. A pull request passes every check below, in CI, before a maintainer reviews it; its tests come
  first (see [Changes](#changes)).
- **A change to the language** (a key, an entity, an evidence kind, a value type, a guard clause or an envelope
  effect): open a GitHub issue labelled `language`, holding the proposal the review gate asks for. The maintainers
  take it through the gate, construct by construct, and record each verdict on the issue. Only an accepted proposal
  enters the specification, as a new version.
- **Evaluation**: anyone can run a batch on the dev pack's development set from this repository
  ([Run a batch](docs/evaluation/framework.md#run-a-batch)), and score it against its register (its answer key),
  published with it, as its calibration set is; [Running a batch](docs/evaluation/running-a-batch.md) says what a scored
  batch gives today. It is a public development world, not a blind test. The held-out sets, with their registers and
  calibration sets, stay private to the maintainers: acceptance evidence comes only from them, no contributor sees them,
  and the maintainers run the checks that need them.

## The repository

| Path | Holds |
|---|---|
| `src/workflow_kernel/kernel/` | the engine: the language's checks, cases, guards, envelope, turns, journal and audit; the agent's turn runs on LangChain (`kernel/agent`) |
| `src/workflow_kernel/adapters/` | Amazon Bedrock (the agent's model through LangChain's `ChatBedrockConverse`, the judge's and the simulated members' directly), DynamoDB and S3, files, packaged material, the clock |
| `src/workflow_kernel/packs/` | a pack's loader and its systems' binding, for the host and the evaluation alike |
| `src/workflow_kernel/host/`, `src/workflow_kernel/client/` | the service host on AgentCore Runtime, and the terminal client |
| `src/workflow_kernel/evaluation/` | the evaluation: runner, simulated members, judge, gates and scoring |
| `demo/` | the demo's pack, which the image serves by default: its method, its two fixtures, its set and its tests |
| `eval/` | the judge's core definitions, and the dev pack (`eval/packs/synthetic`), a fictional world, for the evaluation |
| `infra/` | the AWS CDK app: the data stack and the runtime stack, checked with cdk-nag |
| `tools/` | the checks, the local host, the Bedrock preflight, the provisioning tool, and the replay and lockstep tools for the agent's turn |
| `tests/` | the clause tests and every component's tests |
| `docs/` | every page, listed in the [docs index](docs/README.md): concepts, architecture, guides, the language, evaluation and development |

## The checks

Set up once with `uv sync --locked --extra dev --extra host --extra client`. Every check below runs in CI on each pull
request and each push to main, except the mutation check, which takes hours. Run each one with `uv run`; none needs an
AWS account:

| Check | Command | What it checks |
|---|---|---|
| Lint | `uv run ruff check .` | the ruff rules in pyproject.toml (pycodestyle, pyflakes, import order, pyupgrade, bugbear) |
| Format | `uv run ruff format --check .` | every Python file is as `ruff format` writes it (line length 120) |
| Types | `uv run mypy` | the package type-checks (pyproject.toml's mypy section) |
| Import contract | `uv run python tools/check_imports.py` | the kernel imports neither the evaluation, the adapters, the host nor the packs; the adapters import neither the evaluation, the host nor the packs; the packs import only the kernel and the adapters; the host does not import the evaluation; the client imports none of the package, and nothing imports the client; rich, the client's screen library, is imported by the client alone; LangChain's agent stack (langchain, langchain_core, langgraph, langsmith) is imported by the kernel's agent package and the Bedrock chat adapter alone, and langchain_aws by that adapter alone; nothing imports a script of `tools/` |
| Scrub | `uv run python tools/check_scrub.py` | no internal process codes or phrasing in code, and no AWS account details anywhere shipped |
| Docs | `uv run python tools/check_docs.py` | each fenced block in the docs runs or is marked `no-run`; each relative link and anchor resolves; each clause marker names a section that exists |
| Boundary | `uv run python tools/check_boundary.py` | no term, passage, path or import of a pack's returns to the framework |
| Leak (smoke) | [the three commands below](#the-leak-smoke) | the leak check runs end to end over the tree against a placeholder register of random phrases, a held-out one (rules (a) and (b)); with no held-out register (none, or the development one only) it names the pack's held-out sets, none active today, and exits 2: nothing was checked, so it fails closed. The full form's held-out input stays private, so the maintainers run it before each release; the development register is public, told by its pin, and not checked |
| Tests | `uv run pytest` | the clause tests, the evaluation framework's tests and the host's (its listener on loopback, its checks of tokens against a local key); no model or AWS service is called, and no test reads the terminal: `input()` and getpass fail at once unless a test scripts them (tests/conftest.py) |
| Infrastructure | `cd infra && uv sync --locked && npm ci --ignore-scripts && ./synth.sh && uv run pytest tests` | both stacks synthesize with cdk-nag's AWS Solutions checks and no unacknowledged finding, and the templates hold what the design says (the app client's two auth flows among them); no AWS account is reached |
| Mutation | `uv run python tools/mutate.py` | each catalogued mutation of the source makes at least one test fail; a mutant whose suite runs past 4 times the untouched suite's time (at least 60 s) is caught by timeout, reported as such, and its pytest's process group killed; the temporary copy is removed however the check ends |

### The leak smoke

The leak check needs a held-out register to check against, and the sealed ones never leave the maintainers. Its
smoke form writes a placeholder register of random phrases, then runs the check over the tree against it, as CI does:

```sh no-run
mkdir -p /tmp/registers
uv run python -c 'import sys; sys.path.insert(0, "tools"); import check_leaks; print(check_leaks.placeholder())' \
  > /tmp/registers/placeholder.yaml
uv run python tools/check_leaks.py --registers /tmp/registers
```

Expected: `leak check: 0 findings`.

## In CI

The workflows in `.github/workflows`: each action pinned by its commit's SHA, the least permissions (reading the
repository; GitHub OIDC besides for the two that reach AWS), no secret anywhere, and no input spliced into a script
(tests/test_workflows.py holds all of it). The costly ones run by hand alone.

| Workflow | When | How | Cost |
|---|---|---|---|
| `ci.yml` | every pull request, and every push to main | lint, format, types, the import contract, the scrub, the docs, the boundary check, the leak check's smoke form, the tests, and the infrastructure app synthesized with cdk-nag and its template tests | runner minutes only (about 5); no AWS, no model |
| `mutation.yml` | by hand: before a release, or after a change to the catalogue | `tools/mutate.py`, every entry, or those whose name holds `only` (a scoped pass); a mutant past 4 times the suite's time is caught by timeout | runner hours, about 1 per 100 entries: some 12 for the whole catalogue, as four parallel shards; no AWS, no model |
| `deploy-check.yml` | by hand, after a deploy or a change to any policy | the checks that need no member's sign-in: an invoke with no token, or one that does not verify, denied by the runtime; then the Bedrock preflight with the maintainers' role, through GitHub OIDC, its ARN the repository variable `DEPLOY_CHECK_ROLE_ARN`. The role may call `bedrock:GetInferenceProfile`, `bedrock:GetFoundationModel` and `bedrock:InvokeModelWithResponseStream` on the pinned model, and nothing else. The member's checks are the operator's, with the client ([docs/guides/deploy.md](docs/guides/deploy.md)) | one ConverseStream call of 16 tokens: a fraction of a cent |
| `evaluation.yml` | by hand | one batch on the dev pack's development set, never a held-out one. It takes the published register and calibration set, reuses the published calibration of record by default (`calibration: in-batch` calibrates afresh), runs with `--report-dont-block`, and passes the dev pack's price table (`eval/packs/synthetic/prices.yaml`), so a run stops at its $15 cost cap; the batch's folder stays on the runner. It needs an IAM role reached through GitHub OIDC (the variable `EVALUATION_ROLE_ARN`), which may call `bedrock:InvokeModel` on the three models and nothing else, and the model ids as variables; nothing in the repository creates them, and a fork that sets none of it never runs it ([From GitHub Actions](docs/evaluation/running-a-batch.md#5-from-github-actions)) | Bedrock calls for every run, bounded by the batch's caps; dollars, not cents |

## The local host, for developers

`tools/local_host.py` runs the host on this machine: the same app as deployed (`app_for`), from the same settings,
on `127.0.0.1` only, behind a model of what AgentCore Runtime does before a request reaches the container
(`tools/session_pins.py`: its session pinning, and its 424 for a container's error). It needs a deployment, uses the
operator's own AWS credentials, and serves only after the Bedrock preflight reports `ok`. The deploy guide's
[Local runs](docs/guides/deploy.md#local-runs) gives the whole route to copy, with every setting.

## Changes

- Tests come first: a change's clause tests fail before it and pass after.
- A change to the mutation catalogue (tools/mutate.py) names its entries, and each entry's snippet matches its file
  exactly once.
- Record user-visible changes in [CHANGELOG.md](CHANGELOG.md).

## Security

Report a security issue as [SECURITY.md](SECURITY.md) says, never in a public issue.

## Licensing

See the [LICENSE](LICENSE) file for our project's licensing. We will ask you to confirm the licensing of your contribution.
