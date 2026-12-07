# The dev pack's published scoring material

The development set is a public development world, not a blind test: its answer key and the runs its calibration
set was drawn from are published here, so its batches can be scored from this repository alone
([framework §10](../../../../docs/evaluation/framework.md#10-packs)). Only the evaluation tooling reads this folder
(`workflow_kernel.evaluation.published`): no entry of the pack's index names it, the pack's loader never needs it, and
the host never reads it.

| Path | Holds |
|---|---|
| `development/register.yaml` | the development set's register: its traps, their placements and the correct end state. The index pins it (`sets.development.register_sha256`), and the tooling uses it only as that pin's bytes |
| `development/calibration/runs/` | the source runs of the development calibration set: two development batches, each with its `manifest.json` and each run's `sidecar.jsonl` and `case/journal.jsonl` |
| `development/calibration/` | `items.jsonl`, the development calibration set: 746 labelled judge requests, rendered under the current instrument; and `keys.jsonl`, each item's key row, from which `workflow-kernel-eval reassemble` re-renders the items from the source runs. Its labels and caveats: [integrity](../../../../docs/evaluation/integrity.md#the-published-calibration-set) |
| `development/calibration/record/` | the judge's calibration of record on that set: one development batch's manifest, its calibration verdicts and the sentence task's error direction ([its README](development/calibration/record/README.md)); a later batch can reuse it with `--calibration-of-record` |
| `held-out.yaml` | this pack's held-out sets, as the leak check names them when no held-out register is given: none is active |

**Kept byte for byte.** Each file is the one the pack author or the batch wrote, unchanged, so its pins hold:

- The register's header still calls it sealed. It was written while it was, and it is kept as it was written; the
  index's pin is its identity.
- Each run manifest's `commit` names the kernel commit the batch ran on, in the development history before this
  repository's first public commit. That history is not part of this repository, so the id does not resolve here; the
  manifest's hashes still pin every input the batch read.

**Using them safely.** The published register and labels describe this world only. Tuning a judge's guidance, its
examples or the agent on them and then reporting calibration on the same items is no evidence of validity, and one
world proves nothing general. Acceptance evidence comes only from sealed held-out sets. The original held-out set was
retired when the development register was published; a held-out item that becomes public is retired.
