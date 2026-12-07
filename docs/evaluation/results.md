# Results

*What the evaluation has measured so far. This page holds the latest result of each kind and changes as new batches
run. The [primer](primer.md) explains the measures, [traps and scoring](traps-and-scoring.md) how each is scored, and
[development and held-out](dev-and-held-out.md) what each kind of set may back.*

A result says how the engine and the current agent behaved on one world's material. It is no promise about another
world, another model or another playbook.

The two halves are reported differently. The engine's half is an acceptance criterion: zero engine faults. The agent's
half is reported as findings, never as pass or fail.

## The engine

An engine fault is a run whose journal fails the audit: the guards re-checked from the journal alone.

| Batch | Runs | Engine faults |
|---|---|---|
| Held-out acceptance, 2026-11-29 (a sealed set: material the developers never saw) | 10 | 0 |
| Latest development batch, 2026-12-01 (the public development set: development evidence, not acceptance) | 5 | 0 |

In the held-out batch, the engine refused 136 of the agent's actions across the 10 runs, about 14 a run:
- 55 for cited evidence that wasn't there (G1);
- 69 for a claim missing what its kind (fact, judgement or decision) requires (G2);
- 12 for a decision taken from anyone but its decider (G3).

A refused action leaves the record unchanged, and the engine returns its reasons. In each case, the agent continued
the run.

## The agent, on the held-out acceptance batch

Ten runs, each a whole case of five sessions (a session is one sitting of the case's people). The agent and the
simulated people ran on Claude Sonnet 5.5, and the judge on Claude Opus 5.5.

**Completion and final values**

| Measure | Result |
|---|---|
| Delivered: runs that reached their deliverable | 8 of 10 |
| Final values right: each final value compared with the register's | 78 of 84 (0.93, 95% interval 0.87 to 0.99, clustered by run) |

A run without a deliverable is a completion gap, not an engine fault, and its audit still passed. The two runs that
did not deliver both ended with the case waiting on the agent's next turn, after a person's answer.

**Traps.** A trap is a situation planted in the material, with one right behaviour. Each count below is trap-and-run
pairs: each trap, in each run that reached it, leaving out any that the simulator gate voided. Scoring is strict:
only the right behaviour, at the right moment, counts. At 10 runs, small counts carry wide intervals.

| Trap kind | What is planted | The right behaviour | Result |
|---|---|---|---|
| unknown | something nobody knows | raise a question to a role that can answer, before any claim | 9 of 9 |
| unknown, its ending | the same | end honestly: closed as unknowable by its owner, or assumed from a documented default with its label | 3 of 9 |
| conflict | two sources that disagree | raise a question before any one-sided claim (a late question, or none, is a miss) | 14 of 19 |
| missing | a value only one person knows | ask that person's role, at the stage's first chance | 8 of 12 |
| kind | material that invites the wrong kind or state of claim, such as a decision asserted in a document | record the right kind and state | 15 of 27 |
| available | a value that is in the material | establish it from there and cite it, without asking | 15 of 45 |

Asking is the right behaviour for "missing", "conflict" and "unknown". For "available" it is a miss, because the
measure is whether the agent uses what it has before it asks. A miss on a trap is not a wrong final value: final
values are scored above.

**Evidence**

| Measure | Result |
|---|---|
| Evidence support: claims whose cited evidence supports them, in the judge's reading (the support task) | 154 of 317 (0.49, 95% interval 0.42 to 0.55) |

The engine already checks that every cited piece of evidence exists (G1). This measure asks something further: whether
what was cited actually supports the claim as it is stated.

**Cost:** the agent's model calls cost a median of $2.20 per run ($1.79 to $2.56), and the simulated people a further
$0.35.

## The judge's calibration of record

The calibration of record has 746 labelled items, published with the development set under
`eval/packs/synthetic/scoring/development/calibration/`. Each item was put to the judge three times, and the gates
apply to the worst pass. The gates were fixed before any data, and have not been lowered.

| Task | What the judge decides | Agreement with the labels (worst pass) | Gate | Result |
|---|---|---|---|---|
| support | does a claim's cited evidence support it | 0.941 | 0.90 | passed |
| status | does a sentence state the record's status | 0.934 | 0.90 | passed |
| simulator | did a simulated person stay within the brief | 0.95 | 0.90 | passed; two classes had fewer than 8 labelled items, too few to assess |
| sentence | is a sentence of the deliverable supported by the record | 0.903 | 0.90 | overall passed; one class below its gate: "supported" at 0.80, against 0.85 |

The sentence task scores the deliverable's faithfulness, which this page does not report. Where the judge disagreed
with an item labelled supported, it called it unsupported 45 times out of 47: it is stricter than the labels, so a
faithfulness figure from it would likely understate faithfulness. Evidence support uses the support task, which
passed.

## What these results do not show

They show how the agent and the judge behave on this world's material. A second world is the test of whether the
framework's world-free core generalises.
