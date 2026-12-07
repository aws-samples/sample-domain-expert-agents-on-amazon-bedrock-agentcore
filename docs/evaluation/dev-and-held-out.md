# Development and held-out sets

*Why a world has two kinds of set, and what each may back. The reference is framework §7 and framework §10.*

A pack has one world and its frozen methods, and at least two kinds of material set, written to the same plan
with different cases, documents, briefs and trap placements.

| | Development set | Held-out set |
|---|---|---|
| **For** | building and debugging the kernel | acceptance decisions |
| **Visibility** | public: its material ships in the pack, and its register may be published | sealed: its material, register and calibration set are held outside every repository |
| **Who sees its runs** | anyone | the maintainers; the kernel's developers get results aggregated by trap kind and behaviour, never trap by trap |
| **A blind test?** | no | yes |

## Why the development set is no blind test

Its briefs and documents carry the facts its register encodes, and the dev pack now publishes that register too. Anyone
can read the right answers. Worse, every fix made while debugging on it slowly fits the engine's envelope to that set's
traps. A number measured on it says how the engine behaves on material its developers have studied, which is useful
for development and no evidence that the behaviour holds elsewhere.

## Why held-out sets stay sealed

A held-out set measures the same behaviours on material nobody building the kernel has seen. It is useful only as long
as that holds:

- its register and calibration set are held outside every repository, and a public file names them only by their hash;
- its batches are run by the maintainers, and only aggregated results reach the developers;
- the [leak check](framework.md#1-pack) confirms, with the held-out registers present, that no public file
  holds a held-out answer or a held-out trap's placement, and that no set's file excuses one;
- acceptance criterion 3 compares the engine changes made from development evidence on held-out material: a change
  that only fits the development set shows up as a regression there.

## Retirement

A held-out item that becomes public is retired: it can no longer back acceptance, whatever its results. The original
held-out set was retired when the development register was published. A new held-out set comes from the pack author,
under the same plan; until one exists, the leak check reports "no active held-out set" and passes nothing.

## What this means for a reader

- You can run, score and inspect the development set from this repository alone ([running a batch](running-a-batch.md)).
- Treat its numbers as development evidence: a regression test for the engine and a way to learn the instrument, never
  a claim about the agent's quality in general.
- Before using its published labels, read [integrity](integrity.md).
