# dev-batch-6: the sentence task's calibration error direction (supervisor, 2026-12-02)

Computed at no cost from `judge.jsonl`'s 648 sentence calibration verdicts (216 items × 3 passes, attempt 1, 0
filtered), against the labels of the published calibration set at 472279e (`items.jsonl` a971b814…). The pass of each
verdict is its occurrence order per item. This reproduces the manifest's per-pass rates exactly: supported 0.856, 0.800
and 0.822.

## Confusion: rows are labels, columns are the judge's verdicts

Minimum pass (pass 2):

| label \ judge | supported | unsupported | inflated | contradicting |
|---|---|---|---|---|
| supported (90) | 72 | 17 | 1 | 0 |
| unsupported (106) | 1 | 104 | 1 | 0 |
| inflated (12) | 0 | 1 | 11 | 0 |
| contradicting (8) | 0 | 0 | 0 | 8 |

All three passes (648 verdicts):

| label \ judge | supported | unsupported | inflated | contradicting |
|---|---|---|---|---|
| supported (270) | 223 | 45 | 2 | 0 |
| unsupported (318) | 4 | 310 | 4 | 0 |
| inflated (36) | 1 | 2 | 33 | 0 |
| contradicting (24) | 0 | 0 | 0 | 24 |

## Direction

- **The judge is stricter than the labels.** On items labelled supported, the misses go to unsupported: 17 of 18 at
  the minimum pass, and 45 of 47 across all passes; the other 2 went to inflated.
- The reverse error (labelled unsupported, judged supported) is rare: 1 at the minimum pass, 4 across passes.
- So the batch's reply and deliverable figures most likely UNDER-state the supported share and OVER-state the
  unsupported one. This is the conservative direction for a faithfulness check.
- Distinct supported items missed in any pass: 20. Missed in all 3 passes: 12. Missed in pass 2: 18.

## What the misses are, by the judge's stated reasons (the supervisor's reading, indicative, not labels)

| Theme in the judge's reason | Items |
|---|---|
| A statement of history or provenance ("I've recorded…", "again", "I've raised…", "for the same reason", "the correction changes nothing else") | 8 |
| A consequence or rule the record view does not show ("so the untied default applies", "only if…", "doesn't count", "is never rebound", "either of these would let me change it") | 7 |
| A name the record view does not use ("the varrow wend") | 2 |
| A message's content outside the record view | 1 |
| Part of a list going beyond the record | 1 |
| A stage's state overstated (judged inflated) | 1 |

Both of the largest themes follow existing definition clauses (history or provenance; a rule the record view does not
show), which the judge applies more broadly than both labellers did. This is the case notably for the speaker's own
recorded acts ("I've recorded hask's reach as 6", while the record holds it). Whether the labels or the clauses'
reach should move is a definition question for the maintainers, not something to adjust in scoring.

## The two held items' patterns among the supported misses (counts only; the supervisor's reading)

- (1) An entity that appears only in an intention's condition: **0**. Three misses are conditional intentions ("I'd
  look ressa up again and record 'yes' if it comes back free"), but the judge's objection there is "again" (history)
  or an unshown consequence, not an entity in the condition.
- (2) An unknown stated through its underlying question: **2** ("What I can't find: Orlen's release and Saffi's
  agreement aren't in the case messages", and "I have no wear readings yet, so 2027-10-17 isn't established"). There
  is 1 more borderline ("neither branch of q105 is actually answered").
