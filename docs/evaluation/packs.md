# Packs

*What a world brings to the evaluation. The reference is framework §10.*

The evaluation framework is generic: it knows the specification's vocabulary and five kinds of trap, and nothing about
any world. Everything a world brings comes as a **pack**, in `eval/packs/<pack>/`. A pack has parts shared by all its
**sets**, and the sets themselves: a set is one case's material, with its own answer key. A run is one pack and one
set.

```mermaid no-run
flowchart TB
  subgraph pack[A pack]
    index[index.yaml<br/>every part pinned]
    methods[methods<br/>frozen by hash]
    systems[systems<br/>fixture specification<br/>and code]
    judge[judge guidance<br/>and class gates]
    reference[reference rates]
    subgraph set[A set]
      manifest[pack.yaml]
      schedule[schedule.yaml]
      briefs[members' briefs]
      documents[documents]
      data[systems' data<br/>and contracts]
    end
    register[the set's register<br/>published for a development set,<br/>sealed for a held-out set]
  end
```

## The parts

| Part | What it is |
|---|---|
| **Index** (`index.yaml`) | the pack's table of contents. It pins every part by its hash, so a part that changed refuses the pack, and lists the world's coined words (so no world-free text uses them) and the files the pack releases |
| **Methods** (`methods/`) | the work, written in the [method language](../concepts/method-language.md) and frozen by hash before any material is written. The agent sees them in full |
| **Systems** (`systems/`) | each system a method reads or acts on, as a deterministic **fixture**: its specification, and its code, run only as the bytes the index pins ([integrations](../concepts/integrations.md#kinds-of-target)) |
| **Judge guidance** (`judge/guidance.yaml`) | what this world's evidence added to the judge's world-free definitions ([the judge](the-judge.md)). A pack needs it to be evaluated; a pack a host only serves may leave it out |
| **Class gates** (`judge/class-gates.yaml`) | each judge class's minimum agreement, fixed by a rule from the labels' counts; needed with the guidance |
| **Reference** (`reference/`) | the rates a later version is compared against, for acceptance criterion 3 |
| **Published scoring** (`scoring/<set>/`) | a development set's register and calibration set, when the pack publishes them; only the evaluation tooling reads them |

A **set** (`sets/<set>/`) holds:

- `pack.yaml`: the set's members and their briefs, the methods' pins, the systems it binds and their data, which
  calls each member may approve, and the case admin;
- `schedule.yaml`: the sessions, each with its world date, its speakers and its items in order: bindings, documents
  arriving, scripted lines;
- `briefs/`: one per simulated member: who they are, what they know from which session, and how they behave;
- `documents/`: the case's material, each brought by a member on the schedule;
- each system's data file and contract file.

The **register** is the set's answer key: for each trap, its kind, its target, where it is planted, and the correct end
state. A development set's register may be published with the pack; a held-out set's is sealed outside every
repository ([development and held-out sets](dev-and-held-out.md)).

## What keeps a pack honest

- **Pins.** Every batch's manifest pins each part it used: the methods' freeze hashes, the fixtures' specification and
  code, the contracts, the set's files, the register, the calibration items, the class gates and the judge's
  instrument. Two batches compare only if every pin they share matches.
- **Order of writing.** The methods are frozen before any material exists, and the material and the registers are
  written by a separate author who sees only the specification, the framework and the frozen methods.
- **The boundary check.** It finds any term, passage or path of a pack in the framework's files, so the instrument
  every world is measured with holds none of one world's, as far as the check can see
  (`uv run python tools/check_boundary.py`).
- **The leak check.** With the held-out registers present, it looks for a held-out answer or a held-out trap's
  placement in every public file (framework §1).

The dev pack, `eval/packs/synthetic/`, is the one pack this repository ships: [the world](the-world.md) tells it, and
its [README](../../eval/packs/synthetic/README.md) lists its files.
