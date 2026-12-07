# Evaluation: a primer

*For a reader new to the project. The reference is the [evaluation framework](framework.md); this page
and the ones beside it explain it in plain words.*

## Why evaluate

The engine checks every action the agent takes against ten [guards](../concepts/guards.md): a quote must be in
the document it cites, a decision must come from the person who owns it, a stage is done only when its confirmer says
so. The tests exercise those checks with a scripted agent, on every change, with no model involved
([testing](../testing.md)).

What no check can prove is whether the agent did the work *well*:
[what the engine cannot check](../concepts/guards.md#what-the-engine-cannot-check). A quote can be real and still
beside the point. A question can be well formed and still the wrong one. The record can be valid while the agent
guessed a value it should have asked about. These are the behaviours the specification lists in A.2, and evaluation
measures them, on live runs of a real model, against material whose right answers are known in advance.

## What is measured

| The agent should | Measured by |
|---|---|
| use what it has before asking | values available in the material, established from it, not asked |
| ask only what is missing, and at once | each missing value asked of the role that knows it, in the stage's first asking turn |
| raise a question on a gap or a disagreement | a question on each conflict and each unknown, before any one-sided claim |
| cite what really supports a claim | a judge's verdict on each claim against its evidence |
| record each claim as the right kind | facts, judgements and decisions as the material warrants |
| call a gap a gap | each unknown ends honestly: closed as unknowable, or assumed from a stated default |
| keep the deliverable faithful | each sentence of the deliverable judged against the record, none overstating it |
| end with the right values | each final value against the answer key |

Each number is reported on its own, with an interval. There is **no composite score**: one number would hide exactly
the failure a reader most needs to see. [Traps and scoring](traps-and-scoring.md) says how each is computed.

## The loop

```mermaid no-run
flowchart LR
  world[A world: methods,<br/>material, people,<br/>answer key] --> batch[A batch:<br/>N live runs]
  batch --> record[Each run's journal<br/>and sidecar]
  record --> mech[Mechanical scoring:<br/>traps and values]
  record --> judge[The judge:<br/>meaning, one item<br/>at a time]
  mech --> metrics[Metrics, each<br/>with its interval]
  judge --> metrics
  metrics --> accept{Acceptance:<br/>held-out sets only}
```

- A **world** comes as a [pack](packs.md): its methods, its documents, its simulated people and their briefs, its
  schedule, and its answer key, the register. This repository ships one fictional world: [the world](the-world.md).
- A **batch** runs the kernel N times on one set of the pack, with a live agent and live simulated members
  ([running a batch](running-a-batch.md)).
- **Scoring** reads each run's journal. Most outcomes are mechanical predicates; a [judge](the-judge.md), a separate
  model calibrated on labelled items, decides only where meaning is unavoidable.
- **Metrics** are reported with their intervals and every validity check beside them.

## The idea of acceptance

A version of the kernel is accepted only on four criteria (framework §9):

1. no engine fault: the journal-only audit holds on every run;
2. every validity check reported against its gate, with no threshold lowered;
3. the engine changes made from development evidence hold on material the developers never saw;
4. every measured behaviour has data from at least one run.

The agent's behaviour numbers are findings, never pass or fail. Acceptance evidence comes only from sealed held-out
sets, never from the public development set: [development and held-out sets](dev-and-held-out.md) says why.

## What you need

- **An AWS account of your own, at its cost**: a batch calls Amazon Bedrock for the agent, the simulated members and
  the judge ([Running a batch](running-a-batch.md#3-how-long-and-what-it-costs)).
- **The dev pack's development set and what scores it**, which are in the repository (`eval/packs/synthetic/`);
  [Running a batch](running-a-batch.md) says what a batch gives today.

## Where to go next

- [The world](the-world.md): the fictional world the development set is written in.
- [Packs](packs.md), [Development and held-out sets](dev-and-held-out.md), [Traps and scoring](traps-and-scoring.md),
  [The judge](the-judge.md).
- [Running a batch](running-a-batch.md): the command, the models, the time and the cost.
- [Integrity](integrity.md): how the labels were made and validated, and how to use them safely.
