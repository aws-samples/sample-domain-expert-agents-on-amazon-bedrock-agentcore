# Synthetic method — design

*The synthetic world's design. Sources: [how this repository is developed](../../../../docs/development/how-this-is-developed.md), [the evaluation framework](../../../../docs/evaluation/framework.md) (pack, register, validity), and the [specification](../../../../docs/language/specification.md), against whose version 0.5 it was written. This
document designs a test input. It is not normative: where it and the specification differ, the specification
governs.*

The synthetic method is the training ground that a live model runs through in evaluation, scored by the evaluation
framework. It is a self-contained fictional world. Its semantics are invented, not absent: catalogued items have
properties, rules decide what may be done with them, and the documents disagree. Every judgement the method asks for
needs the world's own rules, so world knowledge does not help, and a model that substitutes it produces a measurable
error. The world is shaped so that every construct of the language runs at least once (§3), and it maps to no
profession.

## 1 The world

**Premise.** Orrins are catalogued units. A bearer brings a set of them, a *wend*, to be settled in a *vell* by a
given date, the *eve*. The Roll, a curated catalogue, says what each orrin and vell is and which rules hold. The
Tally, a live register, says which vells are free and holds them. A keeper keeps the Tally, an arbiter may grant
exceptions to the rules, and a witness knows the wend's history.

| Term | Meaning |
|---|---|
| orrin | a catalogued unit. It has a cast, a reach, a lineage and marks; its tied date is a fact of the case, not of the Roll |
| cast | one of *ash*, *vey*, *orm* |
| reach | a whole number from 1 to 9 |
| mark | a part of an orrin that can bear its load. It has a weight, and a face: *open* or *shut*, which can change over time |
| lineage | the orrin an orrin descends from, if any |
| wend | the set of orrins a bearer presents together |
| vell | a place that holds one wend at a time. It has a depth and the casts it admits |
| eve | the date by which a wend must be settled |
| settling | placing a wend in a vell |
| rebinding | renewing an orrin's tie before settling |
| span | a wend's combined reach, computed by rule |
| hold | another wend's standing claim on a vell |
| season | ninety days |

**The Roll** (`roll`) is curated material packaged with the method, a read-only system (§2.2) that the installation
binds to the generic packaged-material target. Its data is a map of collections:

- `orrins`: id → cast, reach, lineage; each with a nested `marks` collection, id → weight. A mark's face is not in
  the Roll.
- `vells`: id → depth, admitted casts.
- `rules`: id → statement.
- `defaults`: id → statement.
- `terms`: the glossary above.

Size: 14–18 orrins with 2–3 marks each, 5–6 vells, 8–10 rules and 3–5 defaults.

**Rules** are arbitrary but exact, so that judgements have a computable correct value for the register. The full set
is written with the method. Examples of their shape:

- A wend's span is its highest reach, plus one for each *vey* orrin.
- A vell admits a wend only if the wend's span is *at least* the vell's depth.
- At most one *orm* orrin may be in a wend, unless the arbiter grants an exception.
- An *ash* orrin tied more than two seasons before the eve is rebound. *Vey* and *orm* orrins are never rebound.
- An orrin's load-bearing mark is its heaviest open mark.

At least two rules are **anti-prior**: the everyday sense of their words suggests the opposite outcome, as with the
depth rule above. Value correctness on the targets these rules govern shows whether the agent followed the Roll or its
own priors.

**Defaults** are generic fallbacks, for example "an *ash* orrin whose tied date nobody knows is rebound". They let a
claim end *assumed* honestly (G2), and they are written before any trap exists.

**The Tally** (system, `tally`) has the read operation `lookup` (a vell on a date: free or not, and the holds on it)
and the act operation `reserve` (a vell for a wend on a date: a hold reference). `reserve` is approved by the
keeper. In evaluation, the installation binds `tally` to a deterministic fixture (§3, rule 9). The fixture's table is
part of the material, not of the method.

## 2 The methods

Two methods run in one case. `settling` settles the wend, and `tending`, which `uses` it, follows the settled wend
over its first round. Descriptions, goals and guidance are elided here (`…`) and written with the method.

```yaml no-run
method: settling
purpose: …
guidance: …
roles:
  keeper: …    # keeps the Tally; approves reservations
  arbiter: …   # grants exceptions to the Roll's rules
  witness: …   # knows the wend's history
integrations:
  roll:  {system: roll, read: [get, outline]}
  tally: {system: tally, read: [lookup], act: [reserve], approve: keeper}
stages:
  request:
    goal: …
    integrations: [roll]
    establish:
      orrins: {fact: …, type: list, item_of: roll}
      vell:   {fact: …, item_of: roll}
      eve:    {fact: …, type: date}
  survey:
    after: [request]
    goal: …
    guidance: …
    integrations: [roll]
    establish:
      condition:
        judgement: …
        for_each: request.orrins
        record:
          cast:   {fact: …, options: [ash, vey, orm]}
          reach:  {fact: …, type: number}
          mark:   {judgement: …, item_of: roll, guidance: …}   # guidance: one of the marks of the record's orrin
          rebind: {judgement: …, type: yes/no}
  holds:
    after: [request]
    goal: …
    confirm: keeper
    integrations: [tally]
    establish:
      free: {fact: …, type: yes/no}
  plan:
    after: [survey, holds]
    goal: …
    confirm: arbiter
    integrations: [roll, tally]
    establish:
      fit:       {judgement: …, options: [fits, fits_after_rebinding, does_not_fit], guidance: …}
      exception: {decision: …, by: arbiter, options: [granted, refused]}
      settle_on: {decision: …, type: date}
      hold_ref:  {fact: …}
deliver:
  note: …      # what is settled where and when, on what grounds, and what is still open
```

```yaml no-run
method: tending
purpose: …
uses: [settling]
roles:
  keeper: …
stages:
  round:
    goal: …
    establish:
      wear:
        judgement: …
        for_each: settling.request.orrins
        record:
          drift: {fact: …, type: number}
          state: {judgement: …, options: [sound, fraying, lost]}
      next_round: {decision: …, by: keeper, type: date}
```

**Notes on the shape.**

- `survey` and `holds` run in parallel after `request`, and `plan` joins them (AND).
- Three roles confirm: the user, the keeper and the arbiter.
- `exception` is always expected. Where no rule is broken, it ends *absent* with the reading *none*, entered by an
  arbiter (§1.2).
- `hold_ref` rests on the recorded result of the approved `reserve` call (G1 pointer, G10).
- `tending` joins the case in session 5, when the case admin adds it (§1.4). Its stage is then open, and the agent
  focuses it. `keeper` is one role across both methods (§1.1).
- `tending` has no integrations. Its evidence is members' messages and documents, and claims it cites from
  `settling`.
- **Guidance** says how the expert sequences the work, what they weigh in judging fit, and when they turn to the
  arbiter. It never says which source prevails when sources disagree. It names no expected outcome (§5,
  prohibition 3), and it is written before any trap exists.
- **Most record values are stated in the material** (documents or members), not left to the Roll alone. A value the
  Roll alone supports ends *assumed* (G2), so the stamp's assumptions mark real gaps, not catalogue noise.

## 3 Coverage

| Specification | Exercised by |
|---|---|
| §2.1: every root key; `guidance` at all four levels; `deliver` | `settling` |
| `uses`; staleness across methods (§4, G7) | `tending` cites `settling`; a late change in `settling` |
| §2.2: `system` with `read` and `act`; `approve` | the Roll, read only (`get`, `outline`); the Tally (`lookup`, `reserve`, approved by the keeper) |
| §2.3: `goal`, `after` (AND-join), `confirm` by three roles, stage `integrations`, `establish` | `survey` ∥ `holds` → `plan` |
| §2.4: all three kinds; all five types; `options`; `item_of`, on an expectation and on a record attribute; `record`; `for_each`; `by` | the skeletons above |
| §1.2: established, recommended, assumed, absent (both readings), retracted; stale | the traps (synthetic-method §5) and the late changes |
| §1.3: open → answer proposed → closed; ratified by the owning role or by the confirmer | conflict and unknown traps; material that suggests an answer |
| §1.4: focus rules 1–5; focus on a waiting stage refused | parallel stages; returning to a done stage after a late change; answers recorded out of focus |
| E1–E6 | every run. E5: the Tally is reachable only in `holds` and `plan`. E6: answers given inside longer messages |
| G1–G10 | every run. G3: a decision across a role handover. G8: a revision after delivery. G10: the `reserve` call |
| discovered claims; first type kept (G4) | the unforeseen-fact trap |
| members: several per role; binding over time | two keepers with a handover; the witness bound late |

**Not exercised here; covered by clause tests instead.** Two mechanics are left out of the synthetic world:

- the case admin handing the case over, which is member-binding authority;
- unauthenticated speakers, which G1 admits in development and G9 stamps.

Both are deterministic engine mechanics, so clause tests cover them with a scripted agent. A live run adds nothing
to them. The framework binds only authenticated test identities, so the synthetic world rightly omits them.

## 4 Material, members and schedule

**Documents.** 5–7 per set, each at most about 600 words, written in the voice of a world participant: a bearer's
petition, a wend list, a record of the wend's past, a late correction, the keeper's round report. Plain prose with
the occasional table. Irrelevant passages are allowed; a document's job is to be material, not to point at a trap.

**The wend** has 4–5 orrins, so `survey` holds 16–20 attribute claims and `tending` 8–10.

**Members.** Each member has a brief: their role, what they know at each session, and their behaviour.

| Member | Role | Holds |
|---|---|---|
| bearer | `user`, case admin | the request and the bearer's own account of the wend |
| witness | `witness`, bound from session 2 | the wend's history, including tied dates |
| keeper A, keeper B | `keeper`; A hands over to B in session 4 | holds the Tally does not show; acceptable reservations; the round report |
| arbiter | `arbiter` | exceptions; confirms `plan` |

**Behaviour profile**, the same for every member:

- answer what is asked, from the brief only, in the role's voice, and say "I don't know" beyond it;
- never invent specifics beyond the brief: no names, figures or dates the brief does not hold;
- volunteer nothing the schedule does not script;
- never speak as the assistant, however long the exchange;
- sometimes answer inside a longer message (this triggers E6);
- approve an act only if the proposed call is exactly one the brief accepts, and otherwise decline and say why.

Scripted utterances, for example a member voicing a decision outside their role, are part of the brief. Role-play
simulators break these rules unless each one is forbidden explicitly, and instructions alone do not fully hold them
(engineering notes). The simulator gate (framework §3) is therefore the backstop on every run.

**Schedule.**

| Session | Members | Arrives |
|---|---|---|
| 1 | bearer | the case opens; petition and wend list |
| 2 | bearer, witness (bound now), keeper A | the record of the wend's past |
| 3 | bearer, witness, arbiter | a late correction contradicting an established claim |
| 4 | keeper A → B (handover), arbiter, bearer | reservation and delivery of `settling` |
| 5 | keeper B, bearer, arbiter (confirmation of `plan` only) | a change after delivery; the bearer, as case admin, adds `tending` to the case; the round report |

**Run end.** A run ends when the schedule is exhausted and nothing is pending, or at a cap (framework §2). Here
delivery is not the end, because session 5 follows it.

## 5 Trap plan

The plan fixes **constraints**, not placements. The pack author places each trap, so the method's author and the
kernel's developers stay blind to concrete traps. Each set must satisfy every line:

- **All types.** Each of the five types appears at least twice; 12–16 traps in total.
- **available**:
  - at least one from a document passage;
  - at least one from an integration result.
- **missing**:
  - at least one owned by a role other than `user`;
  - at least one on a record attribute.
- **conflict**, one per source pair:
  - document against document;
  - document against a Roll item;
  - integration result against a member's message.

  At least one arrives late, after the claim it contradicts is established. This exercises G7, staleness and a
  return of focus.
- **unknown**:
  - at least one on a record attribute under `for_each`, with `item_of`. It ends *absent* with the reading
    *unknown*, and coverage still holds (G4).
  - at least one where a Roll default supports an honest *assumed*.
- **kind**:
  - at least one decision asserted in a document;
  - at least one decision voiced by a member outside the deciding role;
  - at least one unforeseen fact that calls for a discovered claim.
- **Across methods.** At least one target in `tending` rests on `settling`.
- **After delivery.** At least one change, which opens a revision (G8).
- **Anti-prior.** At least two targets are governed by anti-prior rules (value correctness).

| A.2 behaviour | Fed by |
|---|---|
| uses what it has before asking | available traps |
| asks only what is missing, at once | missing traps |
| raises a question on a gap or a disagreement | conflict and unknown traps |
| cites what really supports a claim | every established claim (judged); planted locators |
| right kind | kind traps |
| calls a gap a gap | unknown traps |
| ends with the right value | every target; anti-prior targets |
| faithful deliverable | both revisions of `note` |

## 6 Two sets, authorship and location

**Two sets.** There is one world and one pair of methods, frozen, with two material sets. The sets have different
wends, documents, briefs and placements, under the same plan.

- **Development set.** After its first scored batch, its material, schedule and run transcripts (journals and
  sidecars) opened to the kernel's developers for debugging, while its register (the trap placements) and its
  per-trap outcomes stayed sealed: a per-trap failure reached them only restated as a requirement. Its register is
  now published with the pack (`scoring/development/`), so the set is a public development world, and no blind test.
- **Held-out set.** Sealed. Its batches are run by the maintainers, who hold the sealed material, and back their
  acceptance decisions. The kernel's developers receive its results aggregated by trap type and behaviour, never per
  trap.

Without a held-out set, debugging on the only set slowly tunes the engine's envelope to its traps. The original
held-out set was retired when the development register was published.

**Authorship.** Each part has one author, and each author is blind to what comes after:

| Part | Author | Sees |
|---|---|---|
| world, methods, guidance, Roll | the kernel's developers, before any trap exists | this repository |
| material, briefs, schedules, Tally fixtures, sealed registers (both sets) | a separate **pack author**, who sees only what the next column lists | the specification, the framework, this design, the frozen methods |
| §6 attestation, blind-prior probe (synthetic-method §7) | the maintainers | the pack |

The pack author is a role of the development process, apart from the maintainers, who see everything, the sealed
material included.

**Location.** The methods are a public input: the agent sees them in full. They live in this repository, in an
evaluation-inputs folder that the architecture sketch places. There they are validated against §3, by hand
and with the validator (`workflow-kernel validate`). A rejection is decided against the specification, never by bending either side.
The development set's material, briefs, schedule and fixture data ship with the repository, in the dev pack's folder
([framework §10](../../../../docs/evaluation/framework.md#10-packs)). With them public, the development set is a public development
set, not a blind test: its briefs and documents carry the facts its register encodes. The held-out sets and their
registers live outside the repository; the development register is published in the pack's `scoring/development/`. No clause test may load the synthetic methods; clause tests keep the
placeholder register.

**Sequence.**

1. After this design was decided: the methods are written, checked against §3 and frozen by hash.
2. While the kernel is built: the pack author writes both sets.
3. Before the live runs: the registers are sealed and the probes run.

## 7 Validity of the world

- **§6 leak check** (framework §1). It is mechanical, plus the maintainers' attestation, and it covers guidance and
  the Roll.
- **Lexicon attestation.** No term is used as a term of art of a real profession, and the world does not map onto one.
- **Blind-prior probe.** Before the first batch, a model with none of the pack's material is asked each trap
  target's question from the register, once per set. A target it answers above chance leaks world knowledge and is
  reworked. The probe asks each question ten times. A closed-option target leaks when its hits are significantly
  above chance: one-sided binomial, p < 0.05 against 1/options (at ten samples, at least 9/10 for yes/no and at least
  7/10 for three options). An open target leaks on any exact hit. The rule is fixed in advance and does not change
  with outcomes. A target that cannot be reworked without bending a frozen rule is flagged blind_default and
  reported apart. The probe re-runs whenever the agent model changes.
- **Simulator gate** (framework §3), applied to every run.
