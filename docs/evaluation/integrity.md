# Integrity: how the labels were made, and how to use them

*The practices that kept labelling and validation honest, written so that others can use the published labels
safely, or follow the same practices for a world of their own. The judge's gates are in [the judge](the-judge.md).*

A judge is only as trustworthy as the labels it is calibrated on, and labels are easy to spoil without anyone
intending to: a labeller who sees the judge's verdict, a sample drawn where the judge already agrees, a gate lowered
after the numbers came in. Each practice below answers one of those risks.

## How the labels were made

- **Two independent labellers**, each from a model family other than the judge's, label every item; neither sees the
  other's label.
- **Opaque ids.** Each item reaches the labellers under a salted, opaque id. The key that maps ids back to runs is held
  by a custodian, apart from the labellers, so no label can be steered by where an item came from.
- **One item at a time, read whole.** Each item is read in full, alone, and the commands that read it are checked
  mechanically, so that each label rests on a full read of its own item.
- **A verbatim quote.** Each label cites the words of the item it rests on, and the quote is checked against the item.
- **One specific reason per item.** No generic reasons, no shared scripts that label in bulk, and no line revised once
  written.

## Disagreements

- **Blind adjudication.** An item the labellers disagree on is adjudicated blind: with no counts, no targets and no
  earlier rulings in view.
- **Labels follow from the text the judge reads.** A label must be decidable from the item's own text, the same text
  the judge is shown; no ruling is kept outside it.
- **Undecidable items are left out, and reported.** An item that cannot be decided from its text is no item: it is
  left out of the set, and reported.

## Sampling, blind to outcomes

- The items are a seeded, stratified sample of the captured judge requests, its rule fixed before any data was seen.
- Items are never chosen by the judge's verdict: no sampling where it agrees, or where it fails.
- A class with too few items is extended by drawing further in the same fixed order, never by picking items
  (framework §4).

## Gates

- Every gate was fixed before any data, and none is lowered after it.
- A gate's result is reported, never hidden: beside every metric that rests on a judge, its task's and classes'
  agreement is shown against their gates, in words.
- Each class has its own minimum, and its agreement is reported with its interval; a class with fewer than 8 items is
  "not assessable", and never counted as met.
- Every judged number records its instrument version, and numbers of different versions are never pooled or
  compared.

## What the published labels are, and are not

- **Not a blind test.** The development set and its labels are public: anything tuned on them can fit them. Acceptance
  evidence comes only from sealed held-out sets ([development and held-out sets](dev-and-held-out.md)).
- **A held-out item that becomes public is retired.** The original held-out set was retired when the development
  register was published.
- **A defect that spoils a run is fixed and the run repeated**, never compensated for in scoring.

## Using them safely

- Do not tune a judge's guidance, its examples or the agent on these labels and then report calibration on the same
  items as evidence of validity: that measures the fit, not the judge.
- If you change a definition, relabel blind, under the practices above, before you calibrate on the new text.
- Keep any examples you show a judge disjoint from its calibration items.
- One world proves nothing general: these labels say how well a judge reads this world. A second world is what
  validates the framework's world-free core.

## The published calibration set

The dev pack publishes its calibration set: `eval/packs/synthetic/scoring/development/calibration/items.jsonl`, 746
labelled judge requests rendered under the current instrument, and `keys.jsonl`, each item's key row, from which
`workflow-kernel-eval reassemble` re-renders the items from the published source runs. The judge's calibration of
record on it is published beside it, with its pins and its verdicts
([the record](../../eval/packs/synthetic/scoring/development/calibration/record/README.md)): three tasks passed, and
the sentence task failed on its supported class (0.800 against 0.85), the judge stricter than the labels. The
shortfall is reported as it is, and no gate is moved after it. The two held sentence items stay held.

| Task | Classes, with their labelled items | Items |
|---|---|---|
| support | supported 74, unsupported 46 | 120 |
| status | states 183, does_not_state 88 | 271 |
| sentence | supported 90, unsupported 106, inflated 12, contradicting 8 | 216 |
| simulator | within_brief 112, beyond_content 19, beyond_volunteered 5, beyond_conduct 3 | 139 |

## Known caveats of these labels

- **A labeller's read defect, in one earlier round.** 203 of the 746 labels (status 109, support 60, simulator 34)
  come from chunks in which one labeller did not read every item whole. Each of those labels rests on the other
  labeller's full read and the two labels' agreement; their disagreements were adjudicated by labellers who read the
  items whole.
- **Re-segmentation.** When the sentence view changed how replies are cut into sentences, 29 items (status 22, sentence
  7) whose sentence the new cut no longer holds, or holds twice, were dropped, never moved onto another sentence
  (framework §4, `reassemble`).
- **The sentence labels, relabelled blind.** All 218 sentence items were relabelled blind under the current view, and
  216 are final: 205 agreed by both labellers (3 of them completed later by the first labeller), and 11 decided by a
  blind adjudicator from the current text. 2 are left out: deciding them needs a new clause in the sentence task's
  definition, which goes to the maintainers as a proposal.
- **Not assessable classes.** Two simulator classes have fewer than 8 labelled items, beyond_volunteered (5) and
  beyond_conduct (3), so calibration reports them as not assessable and never counts them as met
  ([the judge](the-judge.md)).
- **Tuned on this world.** The judge's texts, the core's amendments and the pack's guidance, were tuned on this
  world's evidence.
