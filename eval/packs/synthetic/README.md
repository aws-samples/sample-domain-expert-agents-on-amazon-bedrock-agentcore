# The dev pack

The synthetic world's input to the evaluation framework, as the
[framework's packs section](../../../docs/evaluation/framework.md#10-packs) places it: its public parts live here, and the framework
reads them only when a command is given this pack.

| Path | Holds |
|---|---|
| `index.yaml` | the pack's index: each part's pin, the lexicon, the derived texts, the released files and the registers' frozen-input names |
| `methods/` | the frozen methods, settling and tending, with the Roll packaged inside settling ([methods/README.md](methods/README.md)) |
| `systems/tally-fixture.md`, `systems/tally.py` | the Tally fixture's specification, and its code, which the framework loads by its pinned path |
| `judge/guidance.yaml` | the pack's judge guidance, one text per task ([judge/README.md](judge/README.md)) |
| `judge/class-gates.yaml` | each judge class's minimum, filled from this pack's calibration labels by framework §4's rule |
| `reference/` | criterion 3's reference rates: [dev batch 5](reference/dev-batch-5.md) |
| `prices.yaml` | the price table a batch of the development set takes with `--prices`: the two models' Amazon Bedrock on-demand prices in eu-central-1, with their source and date |
| `scoring/` | the development set's published scoring material: its register, and its calibration set's source runs; and `held-out.yaml`, this pack's held-out sets ([scoring/README.md](scoring/README.md)) |
| `docs/` | the world's design ([synthetic-method.md](docs/synthetic-method.md)) and the pack author's register schema ([register-schema.md](docs/register-schema.md)) |
| `sets/development/` | the development set, shipped publicly: its `pack.yaml`, schedule, briefs, documents and Tally data, unchanged from the pack author's; `sets/tally-contract.json` is the Tally's contract file it pins |
| `tests/` | the tests of this pack's parts |

**The judge guidance overlaps the framework's core, by intent**: each guidance text is the core text as the maintainers amended it from this pack's evidence ([judge/README.md](judge/README.md)).

## Conventions

The development set's files (`sets/development/`, its `pack.md` among them) write the case alike:

- a member is named in full (Ilse Varrow), and a role as the methods name it, in code (`keeper`); `user` is the
  specification's default role, which the case admin holds;
- a document is named by its id (D1 to D5), its file `documents/<id>-<name>.md`;
- a line of a member's brief is named by its id in parentheses, the member's initials and a number (`(sl3)`); a brief's
  "## From session N" section holds what the member knows from session N on;
- a session is numbered from 1 and has its world date, `yyyy-mm-dd`; a schedule point is `{session, item}`, the item
  counted from 1 among that session's items in `schedule.yaml` (`pack.md` restates the schedule in prose, and nothing
  reads it);
- a ref is written as the methods write it: plain inside its own method (`request.orrins`), and prefixed with the
  method's name from the other (`settling.request.orrins`).

**The development set is not a blind test.** It ships here (`sets/development/`) with its register
(`scoring/development/`): its briefs and documents carry the facts its register encodes, and the register states
them. It is a public development world. Acceptance evidence comes only from sealed held-out sets. The
original held-out set was retired when the development register was published.
