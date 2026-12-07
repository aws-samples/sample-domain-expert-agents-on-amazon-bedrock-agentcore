# The development calibration of record

The judge's calibration on the published development calibration set (`../items.jsonl`), as one development batch
ran it before its runs. A later batch of the development set can take it as its own calibration, with no calibration
call (`--calibration-of-record`), and the dev pack's results here say how well the judge reads this world.

| File | Holds |
|---|---|
| `manifest.json` | the batch's manifest, byte for byte as it was written: its calibration records, per task and per class, and every pin it ran under |
| `judge.calibration.jsonl` | the batch's calibration verdicts alone, each line byte for byte as its `judge.jsonl` wrote it and keyed by one item id of the published set: 2,238 verdicts (support 360, status 813, sentence 648, simulator 417), three passes of every item |
| `sentence-error-direction.md` | where the sentence task's misses went, computed from those verdicts at no cost |

The batch's scoring verdicts are not published: they judge its runs, which are not published either.

## Its pins

- `calibration_items`: `a971b814…`, the published `../items.jsonl`.
- `class_gates`: `7847f3f9…`, the pack's `judge/class-gates.yaml`.
- `register`: `d86e5cae…`, the published development register.
- `instrument`: the core `a194c3b3…` and the pack's guidance `04e8c79c…`; the judge prompt `a5560b1c…`.
- The judge: `eu.anthropic.claude-opus-5-5`, adaptive thinking (summarized), effort high, an output cap of 16384.
- `commit` names the commit the batch ran on, in the development history before this repository's public history.
  That history is not part of this repository, so the id does not resolve here; the hashes above pin everything the
  calibration read.

The pack's tests check that these pins are the published set's, the pack's table's and the pack's instrument.

## The results

| Task | Overall, on the worst of three passes | Classes | Verdict |
|---|---|---|---|
| support | 0.941 | supported 0.918 (n=74), unsupported 0.978 (n=46) | passed |
| status | 0.934 | states 0.962 (n=183), does_not_state 0.875 (n=88) | passed |
| sentence | 0.903 | supported **0.800 (n=90), below its 0.85 gate**; unsupported 0.962 (n=106), inflated 0.917 (n=12), contradicting 1.000 (n=8) | **failed**, on one class |
| simulator | 0.950 | within_brief 0.946 (n=112), beyond_content 1.000 (n=19); beyond_volunteered (n=5) and beyond_conduct (n=3) not assessable | passed |

**The shortfall, and its direction.** The sentence task fails on its supported class alone. The judge is stricter
than the labels: at its minimum pass, 17 of the 18 supported items it missed it judged unsupported, and across all
passes 45 of 47 (`sentence-error-direction.md`). So a batch's faithfulness figures on this world most likely
understate the supported share of the agent's sentences, the conservative direction for a faithfulness check.

**The maintainers' decisions.** The shortfall is reported as it is, beside every number that rests on the sentence
task (a batch runs with `--report-dont-block`, and nothing is re-weighted); no gate is moved. The two sentence items
held out of the set stay held out: deciding them needs a new definition clause, which goes to the maintainers as a
proposal.

## Reusing it

```sh no-run
uv run workflow-kernel-eval batch --pack eval/packs/synthetic --set eval/packs/synthetic/sets/development \
  --calibration-of-record eval/packs/synthetic/scoring/development/calibration/record \
  --record-items eval/packs/synthetic/scoring/development/calibration/items.jsonl \
  --out batches/dev-2 --n 5 --profile PROFILE --region eu-central-1 \
  --agent-model eu.anthropic.claude-sonnet-5-5 --simulator-model eu.anthropic.claude-sonnet-5-5 \
  --prices eval/packs/synthetic/prices.yaml --report-dont-block
```

It is refused, naming each mismatch, unless the batch's judge model and its parameters, the judge prompt, the
instrument and the class-gate table are the ones the record pins. `--record-items` joins the record's verdicts to the
items' labels, so each shortfall's error direction is shown beside the numbers it touches.
