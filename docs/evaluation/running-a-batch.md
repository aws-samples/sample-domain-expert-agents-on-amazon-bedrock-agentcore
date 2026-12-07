# Running a batch

*Step by step, for a first batch of the development set. The reference, with every option, is the framework's
[Run a batch](framework.md#run-a-batch).*

A batch calls real models on Amazon Bedrock, in an AWS account of your own, and is billed for every call. Read the
cost below before you start.

## 1. What you need

- Python 3.12 and [uv](https://docs.astral.sh/uv/), and this repository: `uv sync --extra bedrock`.
- An AWS account with Amazon Bedrock access, in the region you use, to both models below: Claude Sonnet 5.5 for the
  agent and the simulated members, and Claude Opus 5.5 for the judge. Access is approved once per model family, in the
  console; a call to an unapproved model fails with an error that looks like a permissions problem
  ([engineering notes](../development/engineering-notes.md)). A named profile for the account.
- The model ids below are the EU cross-region inference profiles (the `eu.` prefix), which the development batches
  ran in eu-central-1. In another region, give that region's inference profile ids for the same models, if it offers
  them; its prices may differ, and a calibration of record pins its judge's model id, so a different judge id
  calibrates afresh.
- An environment that neither breaks LangChain nor traces the agent: the batch command does not start with
  `LANGCHAIN_TRACING` or `LANGCHAIN_HANDLER` set, or with `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2` or
  `LANGCHAIN_TRACING_V2` set to true; nor with an agent model id that is an application inference profile ARN.
- A price table, so that each call's cost is computed and the cost cap can trip: each model's four prices per million
  tokens. The dev pack ships one for the two models below, `eval/packs/synthetic/prices.yaml`: Amazon Bedrock's
  on-demand prices in eu-central-1, with their source and the date they were queried. Prices change: check it against
  the provider's current price list before you rely on it, and give your own file in its shape for another region.

## 2. Run it

```sh no-run
uv run workflow-kernel-eval batch --pack eval/packs/synthetic --set eval/packs/synthetic/sets/development \
  --out batches/dev-1 --n 5 --profile PROFILE --region eu-central-1 \
  --agent-model eu.anthropic.claude-sonnet-5-5 --simulator-model eu.anthropic.claude-sonnet-5-5 \
  --prices eval/packs/synthetic/prices.yaml --report-dont-block
```

| Flag | Meaning |
|---|---|
| `--pack`, `--set` | the dev pack and its development set; neither has a default |
| `--out` | a new folder for the batch |
| `--n` | the number of runs: 5 while developing; 10 to compare two versions of the kernel, which on the development set is still development evidence |
| `--agent-model`, `--simulator-model` | the models the development batches used for the agent and the simulated members |
| `--judge-model` | the judge; by default `eu.anthropic.claude-opus-5-5` |
| `--report-dont-block` | go ahead whatever the judge's calibration shows, and report each shortfall beside the numbers it touches; without it, a batch whose simulator task fails calibration runs no simulated member |
| `--without-published` | run without the published register: the runs alone, unscored, and no judge call |

The command prints what it took from the pack under `published`: the development register, pinned by the pack's
index, and the development calibration set. The batch calibrates every judge task on that set before its first run;
the published calibration of record shows what to expect: three tasks pass, and the sentence task falls short on one
class, reported beside its numbers ([the judge](the-judge.md#known-limits)).

**To skip calibrating**, reuse the calibration of record: add `--calibration-of-record
eval/packs/synthetic/scoring/development/calibration/record --record-items
eval/packs/synthetic/scoring/development/calibration/items.jsonl`. The batch then makes no calibration call, and is
refused, naming each mismatch, unless its judge, judge prompt, instrument and class-gate table are the ones the record
pins ([the record](../../eval/packs/synthetic/scoring/development/calibration/record/README.md)).

## 3. How long, and what it costs

Measured on this pack with these models; prices change.

| | N = 5 | N = 10 |
|---|---|---|
| the runs, one after another | about 40 minutes | about 75 minutes |
| calibration, before the runs | about half an hour | about half an hour |
| scoring | about 40 minutes | about 1.4 hours |
| cost, runs and scoring together | about $85–100, under the current instrument | about $127, measured under the earlier instrument: agent about $22, simulated members about $4, judge about $102 |
| cost of calibration, on top | about $41; none when the calibration of record is reused | about $41 |

An unscored batch (`--without-published`) costs the runs alone. Each run stops at its caps: 200 turns, 1,500 steps,
an agent cost of $15 and an hour of wall-clock time, among others; a run voided by a provider error is rerun up to
twice.

## 4. What comes out

```text no-run
batches/dev-1/
  manifest.json      every pin: the commit, the pack's parts, the models and their parameters, the caps, the prices
  run-1/
    case/            the case's journal: its own record, the only input to the audit
    sidecar.jsonl    every model call, the agent's replies, the refused actions
    run.json         how the run ended, its turns, steps, gates, coverage and costs
  run-2/ …
  judge.jsonl        every judge call, with its reason and verdict
  report.json        the batch's report
```

Read `report.json` in this order:

1. `engine_faults` and `acceptance` criteria 1 and 4: every run passed the audit, and at least one reached delivery.
2. `traps` and `values`: each trap's outcome per run, and each final value against the register
   ([traps and scoring](traps-and-scoring.md)).
3. `calibration`, then each judged number with its task's calibration beside it, against its gates
   ([the judge](the-judge.md)).
4. `dev_evidence_rates`, `measures` and `cost`.

Two commands read a stored batch again, with no model: `uv run workflow-kernel-eval rates --batch batches/dev-1`
recomputes the dev-evidence rates, and `uv run workflow-kernel audit batches/dev-1/run-1/case` re-runs the
journal-only audit. `uv run workflow-kernel-eval score` re-scores a stored batch at the current commit, calling the
judge alone.

## 5. From GitHub Actions

The repository's `evaluation` workflow (`.github/workflows/evaluation.yml`) runs the same scored batch of the
development set, by hand only: it never runs on a push, so a fork that sets nothing up never runs it.

- **To set it up:** an IAM role in your account that trusts GitHub's OIDC provider for your repository's main branch
  and its `evaluation` environment, allowed `bedrock:InvokeModel` on the three models' inference profiles and nothing
  else; its ARN as the repository variable `EVALUATION_ROLE_ARN`; and the model ids as `EVALUATION_AGENT_MODEL`,
  `EVALUATION_SIMULATOR_MODEL` and `EVALUATION_JUDGE_MODEL`.
- **To run it:** Actions, then *evaluation*, then *Run workflow*, with the region, the number of runs, and `record`
  (reuse the published calibration of record, no calibration call) or `in-batch` (calibrate afresh).
- It takes the published register and calibration set from the pack, runs with `--report-dont-block`, and keeps the
  batch's folder on the runner: nothing is uploaded. It passes the pack's price table, so each call's cost is computed
  and a run stops at its $15 cost cap, as at its other caps (an hour of wall-clock time, 1,500 steps, 200 turns).

## 6. What not to conclude

The development set is public and no blind test: its numbers are development evidence, never a claim about the
agent's quality in general ([development and held-out sets](dev-and-held-out.md)). Five or ten runs give wide
intervals, about ±25 points at N = 10; claim a difference only when the intervals do not overlap.
