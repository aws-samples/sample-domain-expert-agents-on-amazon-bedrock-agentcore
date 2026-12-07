# Method-language review gate

Every change to the method language — a new key, entity, evidence kind, value type, guard clause,
envelope effect, or a change to any of these — passes this gate before it enters the specification.
The gate is permanent: it guards the design principles against drift, one change at a time. It
complements the specification's extension contract (§5): the contract says what an extension may never
do; the gate is the review every change runs through.

A change is reviewed construct by construct. Each construct receives one verdict:
**keep · keep-narrowed · move to extension contract · redefine · cut.**
A verdict lands in the specification itself, and reasoning with lasting value is merged into the
specification's rationale or into this gate. No draft or superseded copy is kept beside the living
documents: git keeps their history, and the CHANGELOG names each release's changes.

## C1 — Transfer, not solve

The language is a medium for an expert's know-how. It may record: the structure of the process, what
"done" means, constraints of the domain, who holds which authority, and how the expert thinks
(guidance). It must not pre-do the agent's work on an instance: where to look, what to
extract, which questions to ask, how to map one thing onto another. Pre-solving replaces the agent's
judgement at execution time and produces a method that works only on the instances its author foresaw.

Tests, per construct:

- **Unforeseen-instance test.** On an instance the expert did not anticipate, does the construct still
  state something true about the method — or does it misdirect the agent?
- **Judgement-displacement test.** Could the agent have derived this itself at run time from the goal,
  the guidance and what its integrations serve? If yes, the construct is pre-computed judgement and may exist
  statically only under the anchor exception below.

**The anchor exception.** A construct that duplicates derivable judgement is legitimate only when a
guard needs it as a static anchor — something the engine *verifies*, not a hint the agent follows.
(Example: a declared completeness relation lets the engine verify that nothing was forgotten; the agent
could have inferred the same obligation from guidance, but then nothing would be checkable.)

## C2 — Constraint of the world, not instruction to the agent

The sharp form of C1 for value-shaping keys. A key must state a fact about the domain that the engine
**verifies** ("only items of this catalogue exist", "every item must be dispositioned", "the value is
one of these classes"). It must not tell the agent **how to work** ("take the value from this source",
"fill this field from that output"). Verifiers may stay; instructions go. The language never contains a
key that names the source a value comes from — evidence is cited by the agent and checked by the
engine, never prescribed by the method.

## C3 — Required, not useful

A construct exists only if at least one reference method of the conformance bar **requires** it — not
"would find it useful". Its **shape** must be justifiable in domain-free terms and must survive both
reference methods, which are structurally different by design. A construct required by only one
reference method gets heightened C2 scrutiny: single-method constructs are where overfitting enters.
Useful-but-not-required constructs move to the extension contract or are cut; re-adding later through
the extension process is cheap and principled, shipping speculation is neither. The same standard
applies to the mandatory authoring surface: nothing an expert is forced to write may exist for methods
other than theirs.

## C4 — Abstraction stability

For each abstraction (integration, evidence, deliverable): foreseeable growth must happen
entirely at a declared extension point, with **zero change** to the language core, the guards, or
the kernel interface. Probe each abstraction with its likely growth path — for integrations, an
in-process tool today, an MCP server or gateway target tomorrow, and material packaged with a method served
the same way; for deliverables, prose today,
generated artefacts tomorrow. If the growth would touch a guard or a core key, the abstraction is
mis-cut and must be redefined before the change lands. Transports, formats and providers are bindings
resolved outside the language; the language fixes only their semantics (read or act, approval,
recording, citability).

## C5 — Provenance

Every construct names its origin:

1. **the premise** — the value proposition itself (evidence-checked record, attribution, scoped acts);
2. **the reference methods** — required by the conformance bar;
3. **one past use case or sample application** — not an origin: the construct is removed, or
   re-justified from 1 or 2 as if it had never existed.

Evaluation tooling — the synthetic method, packs, the evaluation framework itself — is never an origin. A language
change surfaced while building evaluation material must re-derive its justification from the premise or the
reference methods, as if the evaluation need did not exist.

A construct that cannot name its origin does not enter the language. Narrow capabilities that served a
single application in the past (document-review mechanics, conflict detection, result assembly,
interaction modes) are the canonical failure: built into an engine's core, they make it serve one
application and fit no other.
Behaviours that cannot be verified from the record (noticing conflicts, reading evidence correctly,
faithful writing) are measured by evaluation; they are never engine capabilities and never language
constructs.

## Process

A proposal is a GitHub issue labelled `language` ([CONTRIBUTING.md](../../CONTRIBUTING.md)). The
maintainers take it through the gate and record each verdict on the issue.

1. The proposer lists every construct the change adds or alters.
2. Each construct is taken through C1–C5 in order; the first criterion it fails decides the verdict.
3. The outcome is merged into the current specification (and, for lasting reasoning, its rationale or
   this gate), as a new version; no draft or superseded version is kept beside it.
4. A failed construct is not negotiated past the gate by narrowing its wording alone — it is
   redefined to pass, moved to the extension contract, or cut.
