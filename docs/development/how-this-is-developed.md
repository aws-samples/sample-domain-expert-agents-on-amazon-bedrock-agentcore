# How this is developed

*The practice this repository is built by, and how to set it up for a team of your own.* The kernel is built from its
specification and tested clause by clause, and its behaviour is evaluated on live runs of a real model. This page says
what each practice is and why it exists, the checks every change passes, how evaluation keeps its held-out material
private, the roles that carry the work, and how to set them up. [Testing](../testing.md) describes the test
layers, and [CONTRIBUTING.md](../../CONTRIBUTING.md) gives every command.

## Specification first

The [specification](../language/specification.md) is the contract. It says what a method may say and what each word causes, and
the code implements it and nothing more: a feature the specification does not hold is not built, and a change of
behaviour starts as a change of the specification. Code is written from the specification alone: it reuses no other
system's code, module structure, names or concepts.

**Why.** A system rebuilt with the help of a model tends to re-absorb whatever the model, or its builders, already
know: a remembered design, a familiar module structure, a habit. Writing the contract first, and building from it
alone, makes every such import visible: anything in the code that the specification does not ask for is a question,
not a convenience. What may cross from outside is limited to facts that hold whatever the design (a provider's API
behaviour, a protocol's quirk), recorded in the [engineering notes](engineering-notes.md), and past failures
restated as requirements or tests, never as solutions.

## The review gate

Every change to the language passes the [language review gate](../language/review-gate.md) before it enters the
specification: each construct on its own, against five criteria (it transfers judgement rather than solving the
problem; it states a constraint of the world, not an instruction to the agent; it is required, not merely useful; it
keeps the abstraction stable; its provenance is clean), each with one verdict.

**Why.** A language grows by accretion: each addition is reasonable on its own, and together they pre-solve the
problems the agent was meant to judge. A gate that weighs each construct alone, before it is written, keeps the
language small enough to read.

## Clause-first tests

Each specification clause gets its test before its code. The tests are deterministic: a scripted agent stands in for
the model, and the specification's placeholder names (method `m`, stages `a` and `b`, expectations `x` and `y`, role
`r`) stand in for any real world, and the mechanical checks below keep the tests from reaching any evaluation input. A
mutation catalogue breaks one rule of the code at a time and confirms that some
test fails, so every guard is known to be tested.

**Why.** A test written after the code tends to test the code; a test written from the clause tests the contract.
Placeholder names keep the tests off every evaluation world: the fence check fails any test that names a pack, so
no test is written against a world's answers.

## The checks every change passes

| Check | What it holds |
|---|---|
| lint, format, types | the code's style and its types |
| the import contract | which package may import which: the kernel imports none of the others |
| the scrub check | no internal process language or account detail in the shipped tree |
| the doc checks | every runnable block runs, every link and anchor resolves, every clause marker names a real section |
| the boundary check | the framework holds only world-free material: no term, passage or path of an evaluation world |
| the leak check | no public file carries a held-out answer or any trap's placement; its full form's held-out input stays private, so the maintainers run it before each release, and CI runs its smoke form |
| the tests | the clause tests, the evaluation framework's tests, each pack's own tests |

## How it is tested and accepted

The [evaluation framework](../evaluation/framework.md) measures what the record cannot show, on live, unscripted runs
of a real model. A world's material comes in a pack (framework §10), in two kinds of set:

- **The development set** is for building and debugging. The dev pack publishes it with its register (its
  answer key) and its calibration set, so a run of it can be scored from the repository
  ([Running a batch](../evaluation/running-a-batch.md) says what a scored batch gives today). It is a public
  development world, never a blind test.
- **The held-out set** is sealed. Its runs back acceptance decisions, and the implementer sees its results only
  aggregated, never trap by trap.
- **Every held-out set's register** is private, and so is its calibration set's labelling. A public file names a
  private part only by its hash.

The judge that scores the runs is calibrated on labelled items, and its instrument (its definitions, and the pack's
guidance) is versioned: numbers from different versions are never pooled. A change to any measurement instrument is
proposed, accepted, and only then applied (framework §8). The leak check, run with the held-out registers present,
confirms that no public file carries a held-out answer or any held-out trap's placement.

Acceptance is decided on held-out runs, against the framework's acceptance criteria (framework §9). This repository
ships the dev pack's development set, which anyone can run with their own AWS account; it publishes no held-out
result, since a reader could not check one.

## The multi-session setup

The work is carried by separate agent sessions, each with one role, and by people who decide. A role is defined by
what it may see as much as by what it does.

```mermaid no-run
flowchart LR
  maintainer[Maintainers<br/>decide] -->|decisions| liaison[Liaison<br/>carries and words them]
  liaison -->|requirements| implementer[Clean-room implementers<br/>one worktree each]
  implementer -->|questions| liaison
  implementer -->|each commit| verifier[Verifier<br/>checks, holds the sealed material]
  verifier -->|verified, fast-forward| main[(main)]
  verifier -->|aggregated results| implementer
  author[Pack author<br/>writes the sets] -->|sealed material| verifier
```

- **Maintainers** decide at the decision points: the evaluation design, the architecture, each release's acceptance,
  any language change, and every text of a measurement instrument. They read decision briefs, one at a time.
- **The liaison** carries the decisions to the implementers and their questions back, and reviews each rule's wording
  before it is built.
- **Clean-room implementers** build from the specification, test first. Each sees this repository and nothing sealed:
  never a held-out set, its register, its labels, or a judge's verdict on held-out material.
- **The verifier** sees everything. It verifies each deliverable (the checks, that no test vanished without its
  replacement, the mutation catalogue, the files' hashes), runs the sealed checks and the held-out batches, keeps the
  sealed material in custody, and lands verified work on `main`.
- **The pack author** writes each set's material and register, seeing only the specification, the evaluation framework
  and the frozen methods. No role both writes a set's material and implements the kernel.
- **Outside contributors** see this repository and nothing sealed. They propose changes through GitHub issues and
  pull requests, a language change as an issue labelled `language` ([CONTRIBUTING.md](../../CONTRIBUTING.md#proposing-a-change)),
  and run and score the development set with their own account.

**Why.** An evaluation is worth only what its blindness is worth. If the people, or the sessions, that build the
kernel could see the held-out answers, every fix would quietly fit them, and the measured behaviour would say nothing
about material nobody has seen. Splitting the roles puts the blindness in the setup: each session reaches only
what its role may see.

## Setting it up

1. **Sealed material outside every repository.** Held-out sets, their registers and calibration labels sit in the
   verifier's custody, in a folder no implementer's session can reach. The repository names each only by its hash, and
   a leak check, run by the verifier with the sealed registers present, confirms that no public file holds any of it.
2. **One worktree per implementer.** Each implementer works in its own `git worktree` on its own branch, so no two
   sessions share a working tree, and commits only there.
3. **One brief per session.** Each session starts with its role: what it may see, what it does, its scope of files, its
   gate before every commit, and what it must never do (for an implementer: never read sealed material, never push,
   ask before touching files outside its scope). The brief is the session's operating contract, and changes to it are
   the maintainers'.
4. **Messages, not shared state.** Sessions talk through messages: decisions flow from the maintainers through the
   liaison, deliverables from an implementer to the verifier, each reply naming the commit it concerns. Each session
   keeps its own permissions; a message from another session never grants one, and a step one session was refused is
   never done by another on its behalf. A person approves each such step in the session that needs it.
5. **The gate on the commit's own tree.** Before every commit, the implementer runs the fast checks (lint, format,
   types, the import contract, the scrub, the docs, the boundary check, the leak check's smoke form, the tests) on an
   extract of exactly what is committed, not on the working tree: [CONTRIBUTING.md](../../CONTRIBUTING.md) lists the
   commands. Each commit names every test it removes or renames, with its replacement.
6. **Verify, then land.** The verifier re-runs the gate, checks the tests' identity and the hashes, and fast-forwards
   `main` to the verified commit; an implementer rebases onto the current `main` before its next landing. Nothing
   lands that a fast-forward cannot carry.
7. **Instruments change by proposal.** A change to anything that measures (a judge's definition, a gate, a threshold,
   a cap) is proposed, accepted by the maintainers, and only then applied; data produced under an unaccepted protocol
   is marked provisional and backs no decision (framework §8).

The setup is heavier than one developer at one keyboard, and it pays for itself the first time a number has to be
believed by someone who did not produce it.
