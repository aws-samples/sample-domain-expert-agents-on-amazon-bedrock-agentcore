# The dev pack's reference: dev batch 5

Criterion 3's reference rates for this pack ([framework §9](../../../../docs/evaluation/framework.md#9-acceptance-and-the-dev-evidence-rates)).
The figures come from this pack's runs, so they live in the pack, not in the framework. Each rate is named as the framework names it; the codes it was first reported under are read only
as aliases in stored reports.

**The reference: dev batch 5**, the fifth batch of the development set run while the kernel was developed; its runs
are not shipped. Its rates were computed afterwards, by `rates` at a later commit, which re-checked the refusals
(framework §9), since that batch's sidecar predates the refusal codes. Each rate is pinned with its reported interval
(interval95, framework §5: the wider of the run-clustered interval and Wilson's) and the method that gave it; criterion 3's test
compares the held-out batch's interval95 against these:

| Rate | k/n | Rate | interval95 | Method |
|---|---|---|---|---|
| truncation | 0/495 | 0.000 | [0.000, 0.008] | Wilson |
| empty steps | 0/495 | 0.000 | [0.000, 0.008] | Wilson |
| record-shape refusals | 12/727 | 0.017 | [0.009, 0.029] | Wilson |
| request-shape call failures | 0/101 | 0.000 | [0.000, 0.037] (refused 0, recorded 0) | Wilson |
| pointer refusals | 25/285 | 0.088 | [0.000, 0.192] | run-clustered |
| wrapped scalars | 1/229 | 0.004 | [0.001, 0.024] | Wilson |

The re-check reproduced 91 refusals and left 7 unclassified. All 7 are G1 value mismatches ("pointer {…} holds
[{…}], not the fact's value"). Their texts quote a nested list from a response whose inner key order the journal
does not keep, the one case the re-check's order search does not cover. Read by hand, none of them belongs to the
numerator of the record-shape refusals, the pointer refusals or the wrapped scalars. They stay listed in the command's output, as a disclosure.

The unrounded figures, as the command computes them:

| Rate | Rate | wilson95 | clustered95 | interval95 |
|---|---|---|---|---|
| truncation | 0.0 | [0.0, 0.007700761059256928] | [0.0, 0.0] | [0.0, 0.007700761059256928] |
| empty steps | 0.0 | [0.0, 0.007700761059256928] | [0.0, 0.0] | [0.0, 0.007700761059256928] |
| record-shape refusals | 0.016506189821182942 | [0.00946701332366972, 0.028628059886754202] | [0.007703685347839346, 0.025308694294526538] | [0.00946701332366972, 0.028628059886754202] |
| request-shape call failures | 0.0 | [0.0, 0.03664064695671004] | [0.0, 0.0] | [0.0, 0.03664064695671004] |
| pointer refusals | 0.08771929824561403 | [0.06012139588882125, 0.126283488956408] | [0.0, 0.19249469634106642] | [0.0, 0.19249469634106642] |
| wrapped scalars | 0.004366812227074236 | [0.0007712659330049096, 0.024316443572689313] | [0.0, 0.015462689697521547] | [0.0007712659330049096, 0.024316443572689313] |
