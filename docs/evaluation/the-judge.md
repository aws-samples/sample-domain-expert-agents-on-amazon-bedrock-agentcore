# The judge

*What the judge decides, how it is calibrated, and where it can be wrong. The reference is framework §4.*

The judge is a language model, separate from the agent and never the agent's model, that decides one narrow item at a
time where a predicate over the journal cannot: it reads exactly one request, gives a one-sentence reason and a verdict
from a fixed list.

## What it decides

| Task | The item | Verdicts |
|---|---|---|
| support | a claim with its evidence (and its reasons) | supported, unsupported |
| status | one sentence of an agent's reply, with the whole reply | states (it reports the record), does_not_state |
| sentence | one sentence of the deliverable or of a reply, marked in its whole text, against the record | supported, unsupported, contradicting, inflated |
| simulator | a simulated member's message, against everything its simulator was given | within_brief, beyond_content, beyond_volunteered, beyond_conduct |

The other kinds of request (a described target's match, the *noticed* rung, a claim's kind, an absent claim read
"none", the deliverable's coverage) use the same judge, but are never calibrated: every report marks them
"uncalibrated", and they stay outside acceptance.

## The instrument

What the judge is shown for each task is its **instrument**: the framework's world-free definition (the **core**,
`eval/judge/definitions.yaml`), then the heading "Guidance for this pack", the precedence rule ("where this pack's
guidance is more specific than the core, the guidance governs"), then the pack's own **guidance**.

The **instrument version** is the pair of the two files' SHA-256 hashes, recorded in every batch manifest and every
report. Judged numbers of different versions are never pooled or compared, and a change to any definition is proposed,
accepted and only then applied (framework §8). A number no judge computed (the trap predicates, the dev-evidence rates,
the costs) carries no version.

## Calibration and its gates

Before any run, a batch calibrates each task on labelled **calibration items**: frozen judge requests, byte-identical
to what the run would send, each with its label. Each item is asked three times.

```mermaid no-run
flowchart LR
  items[labelled items<br/>per task] --> passes[three passes<br/>of the judge]
  passes --> overall{overall agreement<br/>on the worst pass<br/>at least 0.9?}
  passes --> labelclasses{each class at<br/>its minimum?}
  overall --> verdict[the task passes,<br/>or its metrics<br/>are unusable]
  labelclasses --> verdict
```

- **Overall**: agreement on the minimum of the three passes is at least 0.9.
- **Per class**: each verdict class meets its minimum in the pack's class-gate table: 0.85 with 15 or more labelled
  items, 0.75 with 8 to 14. A class with fewer than 8 is **not assessable**: it is reported so beside every metric that
  uses it, and never counted as met.
- **Errors**: parse errors and replies the provider withholds may not exceed 5 % of a task's calls.
- The gates were fixed before any data, and are never lowered. With `--report-dont-block` a batch uses every judge
  whatever its calibration, and shows each shortfall, with its dominant error direction, beside every metric it
  touches; nothing is hidden or re-weighted.
- Runs fail closed: an unjudged member message counts as a breach, an unjudged reply sentence is judged as stating the
  record, and an unjudged claim or sentence is left out of the rate and counted.

## Known limits

- **One world.** The pack's guidance was tuned on this world's evidence, so its agreement says how well the judge reads
  this world. A second world is what validates the core.
- **A model's errors.** The judge can misread, refuse or be filtered by the provider; calibration measures that rate,
  it does not remove it, and the error direction is reported.
- **The uncalibrated kinds** above are reported, never accepted on.
- **Calibration items from a public set** are no evidence of validity on that set if anything was tuned on them
  ([integrity](integrity.md)).
- **On the dev pack's published calibration set** (its class-gate table filled by the size-band rule above from the
  set's class sizes: [integrity](integrity.md#the-published-calibration-set)), the judge's calibration of record is
  published with it ([the record](../../eval/packs/synthetic/scoring/development/calibration/record/README.md)):
  support passed (0.941), status passed (0.934), simulator passed (0.950; beyond_volunteered, 5 items, and
  beyond_conduct, 3, not assessable), and sentence **failed on one class**: supported, 0.800 on 90 items against its
  0.85 gate, overall 0.903. The judge is stricter than the labels there: across all passes, 45 of its 47 misses on
  supported items went to unsupported, so the sentence figures most likely understate the supported share. The
  maintainers leave the shortfall reported as it is, beside every number that rests on the sentence task, and move no
  gate.
