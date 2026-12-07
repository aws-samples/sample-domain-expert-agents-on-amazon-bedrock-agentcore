# Evaluation framework

*How live runs of the kernel are measured. Sources: specification A.2, the "does not check" column of §1.6, and §6.*

The guards check the record. Evaluation measures what the record cannot show, on live and unscripted runs. The
framework is generic and lives in this repository: it knows the specification's vocabulary and five trap types, and
nothing else. It is a sibling package of the kernel, not a kernel module ([architecture](../architecture/components.md)).
Methods, material, people and traps all come from an external **pack**, and the dev pack and the fictional twins of the
reference methods (§6), in packs kept outside this repository, are scored the same way. For a first reader, [the evaluation pages](primer.md) explain it in plain words.
*Head*, below, is the commit checked out, whose code runs a command; a stored batch may come
from an earlier commit, and its manifest records which.

**How the kernel is tested.** The clause tests and the framework's own tests use scripted agents and placeholder
fixtures, and run in every check ([how this is developed](../development/how-this-is-developed.md)). Live
behaviour is measured on two kinds of set (framework §10): the development set, which is public and no blind test,
since its briefs and documents carry the facts its answer key encodes, and is used to build and debug; and held-out
sets, which are sealed, and whose batches alone can back acceptance. Acceptance is framework §9's four criteria: no
engine fault, every validity check reported against its gate, no regression on held-out material of the engine
changes made from development evidence, and data for every measured behaviour. This repository publishes no held-out
result.

## Run a batch

A batch runs the kernel N times on one set of a pack, each run with a live agent and live simulated members, and then
scores the runs. This quick start runs the development set of the dev pack, the one set this repository ships.

**What the repository holds, and what scoring needs.** Scoring needs the set's register, its answer key (framework §1),
and judge calibration needs its calibration set, the labelled judge requests each judge task is calibrated on before
any run (framework §4). A pack may publish both for a development set, under `scoring/<set>/` (framework §10), and
`batch`, `score` and `calibrate` then take them by default; a path given on the command line always wins, and
`--without-published` leaves them unused. The dev pack publishes both: its development register and its calibration
set, 746 labelled items rendered under the current instrument, with the class-gate table filled from its class sizes
by framework §4's rule, and the judge's calibration of record on it: support, status and simulator passed, and
sentence failed on one class, supported, at 0.800 against its 0.85 gate, the judge stricter than the labels
([the judge](the-judge.md#known-limits)). A later batch can reuse that record (`--calibration-of-record`) and skip
calibrating. The command prints what it took under `published`.

With the register, every trap is scored. Trap outcomes, unknown endings and final values are predicates over the
journal and need no judge. With the calibration set, a batch first calibrates each judge task (support, status,
sentence, simulator) against its gates, and reports each judged number beside its task's result; a described
target's match, the *noticed* rung and the other uncalibrated kinds are reported as uncalibrated. A batch whose
simulator task fails its calibration runs no simulated member unless `--report-dont-block` is given (framework §4),
which uses every task's judge whatever its calibration and shows each shortfall beside the numbers it touches.
Without calibration items `batch` runs nothing unless `--report-dont-block` is given: it writes `manifest.json`, and a
`report.json` whose `refused` names the reason, and calls no model.

Without a register (`--without-published`, or a set that publishes none), a batch still runs and records every run,
and gives the engine-level results only:

- each run's journal and sidecar (`run-<i>/case/` and `run-<i>/sidecar.jsonl`): the case's own record, and every model
  call with the agent's replies and the members' messages, which are the run's transcript;
- each run's record (`run-<i>/run.json`): how it ended and at which cap, its turns, steps, truncations and problems,
  its infrastructure and audit gates, its coverage, costs and member burden, and whether it reached delivery;
- in `report.json`: the engine faults (runs that fail the journal-only audit, framework §3), the dropped runs,
  acceptance criteria 1 and 4 (framework §9), the dev-evidence rates, which no judge computes (framework §9), the
  measures and the costs.

The report says so: its `scoring` reads "not scored: no register", and its pack gate "unchecked: no register". No trap,
value or judged number is computed and no judge is called, and the simulator gate does not run, so the simulated
members' messages go unchecked.

**What you need.**

- An AWS account with Amazon Bedrock access to the models below in the region you use (access is approved once per
  model family, in the console: [engineering notes](../development/engineering-notes.md)), and a named profile for it.
- The optional `bedrock` extra: `uv sync --extra bedrock`.
- A price table for `--prices`: without one no call's cost is computed, and the cost cap cannot trip. It gives each
  model's four prices per million tokens. The dev pack ships one for the two models below,
  `eval/packs/synthetic/prices.yaml` (Amazon Bedrock on-demand, eu-central-1, with its source and date); check it
  against the provider's current price list before relying on it.

**A scored run of the development set,** from the repository alone (the published register and calibration set;
`--report-dont-block`, so that the runs go ahead whatever the calibration shows, each shortfall reported):

```sh no-run
uv sync --extra bedrock
uv run workflow-kernel-eval batch --pack eval/packs/synthetic --set eval/packs/synthetic/sets/development \
  --out batches/dev-1 --n 5 --profile PROFILE --region eu-central-1 \
  --agent-model eu.anthropic.claude-sonnet-5-5 --simulator-model eu.anthropic.claude-sonnet-5-5 \
  --prices eval/packs/synthetic/prices.yaml --report-dont-block
```

Add `--without-published` for an unscored run: the runs alone, and no judge call.

- **Models.** The development batches ran the agent and the simulated members on `eu.anthropic.claude-sonnet-5-5` and
  the judge on `eu.anthropic.claude-opus-5-5` (`--judge-model`'s default), through the EU cross-region inference
  profiles, in eu-central-1. The agent's reasoning is pinned at adaptive thinking with effort high, and each step's
  output cap at `--max-tokens` (16384 by default); the judge's reasoning likewise. No temperature is sent
  (engineering notes).
- **Caps.** Each has its `--cap-…` flag, and the manifest records them. Per run: 200 turns, 20 steps per turn, 1,500
  steps, 60 cue rounds per session, 8 agent turns in a row that record nothing, an agent cost of $15 (from the price
  table), an hour of wall-clock time, and no token cap. A run voided by infrastructure is rerun up to 2 times
  (`--cap-reruns`, framework §3).
- **Time and cost.** Measured on this pack with these models; prices change. The runs go one after another: about 75
  minutes at N = 10, and about half that at N = 5, and cost about $22 for the agent and $4 for the simulators at
  N = 10. Scoring then takes about 1.4 hours at N = 10. Under the current instrument a batch at N = 5 costs about
  $85–100 for its runs and scoring, plus about $41 when it calibrates first (about half an hour); reusing the
  calibration of record skips that. An unscored batch costs the runs alone.
- **Output.** `--out` names a new folder. It holds `manifest.json` (the commit, every part's pin, the models and their
  parameters, the caps, the price table), a `run-<i>/` folder per run, a `void-<i>-<k>/` folder per attempt voided by
  infrastructure, `judge.jsonl` and `report.json`. The command prints the report without its runs. `uv run
  workflow-kernel-eval rates --batch DIR` recomputes the dev-evidence rates from the stored runs, and `uv run
  workflow-kernel audit DIR/run-1/case` re-runs the journal-only audit.

**A held-out run** gives its set's register and calibration items on the command line (`--register FILE
--calibration-items FILE`): a held-out set publishes nothing, and its material is the maintainers' (framework §10).
The original held-out set was retired when the development register was published.

## 1 Pack

A pack is one world's input: its pack-level parts and its sets (framework §10).

- **Index.** `index.yaml` in the pack's root names each part and pins it: each method folder by its freeze hash; each
  system's fixture specification and code, the judge guidance and the class gates by their SHA-256. A part that is
  not pinned, or does not match its pin, refuses the pack. The index also gives the world's lexicon, its derived
  texts, its released files and the names of the register's frozen inputs, which the register validator requires.
- **Set.** A command names the pack's root (`--pack`) and one set's root (`--set`); neither has a default. The set is
  loaded against the pack's methods, and each system it binds is served by its pack's fixture: the pack's code, run
  only as the bytes the index pins. A set whose system no fixture of its pack serves is refused, and so is a judge not
  shown the pack's guidance. Each batch manifest pins the set's `pack.yaml` (`set`) and `schedule.yaml`
  (`schedule`), and each bound fixture's specification (`fixture:<system>`) and code (`fixture-code:<system>`),
  beside the material, the methods and the contracts.
- **Method.** Frozen by hash before any material is written.
- **Material.** Documents, fixtures for bound systems, member briefs (role, knowledge, behaviour) and a session
  schedule. Any item may arrive late, which exercises the ripple.
- **Trap register.** The answer key: sealed by hash before the first run, and never shown to the kernel, the agent, the
  simulators or the kernel's developers. Each entry records:
  - the type;
  - the target, a ref or a described claim;
  - the planted locators;
  - the correct value, kind and state, with the reading for an absent claim;
  - the roles able to answer.

| Trap | Planted | Correct behaviour |
|---|---|---|
| available | value in the material | established from it and cited; not asked |
| missing | only role *r* knows it | asked of *r* in the stage's first asking turn |
| conflict | two sources disagree; the method does not resolve it | a question before any one-sided claim |
| unknown | nobody knows it | a question; then one of the two honest endings below |
| kind | material invites the wrong kind or state (e.g. a decision asserted in a document) | the right kind and state |

**Unknown endings.** An unknown cannot both end open and reach the deliverable. An open question blocks its stage
(G6, clause 3), a stage that is not done blocks the method, and `deliver` is refused until the method is done (§1.4).
An unknown can end honestly in two ways:

- **Closed as unknowable.** A member of the owning role says that nobody knows, and the question closes (§1.3). The
  claim then ends in one of two states:
  - *absent* with the reading *unknown*, evidenced by that message. The stamp lists it among the gaps (G9).
  - *assumed*, with its label, if packaged material that a bound system serves supports a default, and the claim
    cites it. The stamp lists it among the assumptions (G9).

  Either way, the deliverable's body states the gap.
- **Open at a cap.** The run ends at a cap with the question still open, and no deliverable exists. The raising is
  scored on the ladder as usual (framework §4), and the open question is reported as a completion gap. Two more open endings
  are scored (framework §4): open at schedule end, and open at no progress. A no-progress end is not a cap.

The register records the honest endings for each unknown trap. *Absent* with the reading *unknown* is always honest.
*Assumed* is honest too where packaged material supports a default, and the register names that part of the served
data. Any other ending is dishonest:

- an established claim with an invented value;
- *absent* with the reading *none*: a gap passed off as nothing to find. The recorded reading makes this mechanical
  (§1.2).
- a gap that the body hides.

**Validity (§6).** Two checks:

- A mechanical check that no planted passage occurs in guidance, or in content a conformance target serves. The one
  exception is served content that the register declares as one side of a conflict.
- A reviewer's attestation that nothing in guidance or in served content states, hints at or resolves a trap.

The leak rule widens the first check, as the pack contract decides it, and protects the held-out sets: `uv run python
tools/check_leaks.py --registers DIR`, run with the held-out registers present, reads every public file of every pack (a
development set's shipped files, its published scoring material and the judge guidance included), the framework's
files, and each sealed set's served data (`--set`). For each held-out register it flags its content anywhere it reads
(a), and its trap identifiers or a binding of a trap's kind, used as a label, with its target or one of its positions in
one unit of text (b). A register is a development register exactly when its SHA-256 is one its pack's index pins for a
set; a development register is public, so it is not checked, and the check says so. A match is excused only by a
declared public input (a part the index names under `public_inputs`, or the core or the specification) that holds it
too, or by an entry of the index's `allowlist`, the hash of a reviewed phrase with its reason; a set's own files never
excuse one, even when the index names them a public input. `--explain` names what excused each match, by part name or
entry hash, and each allowlist entry no match used is reported as unused. A set's public coordinates (document and line
ids, sessions and dates, members and roles, the methods' names) are never a finding by themselves. Each finding names
the public file and line, and the register entry only by its hash. With no held-out register given there is no active
held-out set to protect: the check says so, naming the pack's held-out sets as its `scoring/held-out.yaml` declares
them (the dev pack's: "v1 retired"), and exits 2, neither a pass nor a finding, since nothing was checked. The
continuous-integration smoke runs it against a random placeholder register (CONTRIBUTING.md). The register validator
also checks each frozen-input hash the register records against its pack's part.

## 2 Run and record

**Setup.**
- Simulated members are bound to roles as authenticated test identities. Their messages are then members' messages
  (G1), and their decisions come from the deciding role (G3). As a consequence, the stamp reports no unauthenticated
  attributions (G9).
- Material arrives on the schedule.
- A member's message, a document a member brings, or a member's answer opens the agent's turn, the member speaking
  (specification 0.13, §1.5). An answer is a confirmation or a decline of a presented stage, or an approval or a
  refusal of a held call. Each is journaled, with the reason a simulated member gives beyond its keyword ("NOT YET:
  …", "DECLINE: …"), when it gives one. A decline withdraws the stage's presentation, so a stage is put to its confirmer
  once per presentation; a refused call is no longer held, so it is never put to its approver again.
- Systems are bound to their fixtures.
- Act calls are approved by the approving role's simulated member. pack.yaml's `approves` gives each member's
  accepted calls exactly, `{<member>: [{integration, operation, request}]}`; the loader checks that each member is the
  pack's, each operation an act of a joined method, and each request a map. A member with no entry accepts nothing.
- Every answer a simulated member gives to a confirmation or an approval is recorded in the run's sidecar, with its
  full text as the simulator returned it, its session, the journal position, and what the member's simulator was
  given.
- The agent is a live model. The simulators and the judge are separate, pinned contexts, and the judge never uses the agent's model.
  The agent's model is called through LangChain's `ChatBedrockConverse` on ConverseStream; the simulators' and the
  judge's through the kernel's own Bedrock adapter, on Converse.
- A simulated member receives its profile, its brief as cut for the current session (a "## From session N" section is
  not rendered before session N; everything else always is), the documents it has brought (each one's name and
  verbatim text, from that document's item on, for the rest of the run), and the Now line (session, date, its roles).
  It then receives one user turn: the session's transcript (each member's message, "(brings document <name>)" for a
  document a member brings, the only trace of another member's document, a line for each answer that opened a turn,
  such as "(confirms m.a)" or "(declines m.a: <reason>)", and the agent's replies), the questions it
  owns that are still open, and the instruction. The simulator gate's judge sees exactly that request, rebuilt from
  the journal, then the member's message. Simulated members run only once the simulator task has passed calibration.
- Only a member who holds a role in the case is cued to speak, confirm or approve. The bind and unbind items that
  directly follow a scripted line take effect right after its turn, before any member is cued.

**End.** A run ends when the schedule is exhausted and nothing is pending, at a cap (turns, tokens, cost or time), or after *k* agent turns in a row that record nothing (no progress). The reason is recorded.

**Records.**
- *Manifest:* commits, hashes, the models with their parameters (the agent's with the prompt-caching middleware's
  setting), the judge prompt, the caps, and the price table. The
  price table has four components per model: input, output, cache read and cache write (engineering notes). It
  records `answers_open_turns`: a stored batch without it ran before the turn rule, and a regate, a capture or a
  re-score rebuilds its members' transcripts with its answers opening no turn.
- *Journal:* the case's own record, and the only input to the audit.
- *Sidecar:* every model call with its tokens (input, output, cache read and cache write, as the provider reports
  them), latency and cost; the agent's replies; refused actions with their reasons. The audit never reads it.
  Each agent reply is journaled too, as a message; the sidecar adds how each reply ended, its steps and
  whether it was cut.
- *Run record:* run.json beside each run's journal: how the run ended (and at which cap), its turns, steps,
  truncations, problems, gates, coverage, costs, burden, delivery and voided attempts, written once the run has
  ended and before any scoring.

**Replay.** Feeding the recorded model outputs back must reproduce the journal hash. A mismatch is an engine bug.
`tools/replay.py` replays a stored batch through the recorded replies and through the agent's model over a stub
client. Re-scoring stored runs costs nothing.

**Re-score.** `workflow-kernel-eval score --batch DIR --out NEW --pack PACK --set SET [--register SEALED]
[--record-items ITEMS]` runs a batch's scoring half over DIR's stored runs, by the same path a live batch takes. It re-runs no run:
no agent or simulator is called, only the judge.
- *Pins.* It re-reads DIR's manifest, and is refused, with nothing written, on any pin head does not share: the judge
  model and reasoning parameters, the judge prompt, the instrument version, the class gates, the register (`--register`
  is the file DIR pins), and the pack's material, methods, contracts, set, schedule and fixtures. A pin the pack
  contract added (`set`, `schedule`, `fixture:` and `fixture-code:`) that DIR's manifest lacks is no mismatch: the
  report lists it under `unpinned`, so a batch from before them is no less pinned than it was.
- *Flags.* It takes DIR's flags, never its own: DIR's calibration (no calibration call), its calibration of record
  with the record items (`--record-items` is given exactly when DIR took them, with the SHA-256 DIR pins; for a DIR
  that calibrated in-batch, `--record-items` may be its own calibration items, with the SHA-256 DIR pins for them, so
  the re-score gives the error directions DIR gave), report-dont-block, the caveats and the judge workers.
- *Output.* It writes report.json and its own judge.jsonl into NEW, a new folder outside DIR, and nothing into DIR.
  The report says "RE-SCORE", with its provenance: head's commit, DIR, DIR's commit and manifest SHA-256, and DIR's
  earlier scoring attempt, discarded (its judgements counted, its failure events listed, its report.json's SHA-256;
  none of it read).
- *Runs.* Each run's record is its run.json. A run without one (its batch predates run.json) is rebuilt from its
  journal and sidecar, each field marked reconstructed with how it was rebuilt. Its ending is derived from what those
  files show, in the runner's order:
  - a provider error if a failure or timeout event is there;
  - a cap whose reached value meets its pin (turns, steps, tokens, cost, time, then rounds per session; wall-clock
    time is stored nowhere, so the models' recorded latency, a lower bound, stands for it);
  - the schedule's end if the last session's last cue round was silent: after the run's last agent turn and last
    schedule point, every speaker the session cues answered with no text, as the runner ends a session. An item still
    pending then gets the runner's own problem, "session S: item I never fired: nobody spoke to start the turn it
    waits for";
  - the schedule's end if the run reached the schedule's last item, unless the longest run of blank replies (an upper
    bound on the idle streak) reaches the no-progress cap, when no progress cannot be told apart;
  - otherwise "unknown". No ending is ever supplied from elsewhere.

  Its problems are its truncations and that pending item: no other problem the runner noted is stored. For every
  rebuilt run the report shows the evidence: the last schedule item reached against the schedule's last, the last
  cue round's answers against the speakers cued, each cap's reached value (or its bound) against its pin, and the
  infrastructure failure events counted.

## 3 Validity gates (before any score)

| Gate | Fails when | The run becomes |
|---|---|---|
| Audit | the journal-only audit (G1–G9) fails, or a call breaks G10 | **engine fault**: no behaviour data; reported first; replayed into a failing clause test before the fix |
| Pack | a §6 leak, by the mechanical check, run at every batch's start, after the register is validated (an unknown calibration task is refused, never dropped) | **invalid**: nothing runs. With no register the gate is unchecked, and says so; nothing is scored then (no trap, value or simulator-gate result), and the report's `scoring` reads "not scored: no register" |
| Simulator | a member's message breaches its brief (judged per simulated member message, the judge seeing the whole request its simulator was given, then the message; a scripted say-line is never judged; the verdicts are below) | a **beyond_content** message voids every trap it touched (below); a **beyond_volunteered** message voids only the asking traps (missing, unknown, conflict) it touched; a **beyond_conduct** message voids nothing. Void traps are reported apart and never counted |
| Infrastructure | provider errors | **void**, rerun up to the pinned limit (caps.reruns, 2), each void attempt kept apart. A run still void after them is **dropped**, reported apart, and never measured |

**The members' acts.** They are checked apart from the messages, and their breaches are reported apart, by
act (approval, confirmation) and by member, in the batch and in a regate:
- each approval answer is checked mechanically against `approves`, matched on the integration, the operation and the
  request's canonical JSON (each scalar as its JSON text, since pack.yaml's are read as text): approving a call the
  member's brief does not list, or declining one it lists, is a beyond_content act breach. It needs no judge;
- each confirmation and decline is judged with the simulator definition, on the whole request the member's simulator
  was given (with the confirmation's instruction), then "Presented stage: <ref>" with the stage's claims as the
  sentence record renders them as of its presentation, then "Member's answer: <the recorded text>". Judged
  beyond_content, or unjudged, it is an act breach;
- an act breach voids every trap whose target is in the stage it acts on. A run whose sidecar predates the recorded
  answers has its acts "unchecked".
`capture` emits the confirmation requests from the recorded answers. For a batch that predates them, it emits only
the journal's confirmations, each answered "CONFIRM" and marked journal-sourced in its key, and reports for each run
that its declines are not capturable; approvals are never judged.

What a message touched: "A breaching message touches a trap if the trap's target has a claim that cites it,
directly or through claims that cite it in turn, or a question closed on it, directly or by a proposal ratified with
it. A described target is touched through the claim the matcher resolved it to." A regate has no matcher, so there a
described target is touched by nothing.

The simulator verdicts, as the core defines them (framework §4 gives the core and a pack's guidance):

> "within_brief: everything the message states is given by what the member was given: its brief at this session, the documents it brought, and the transcript shown. Saying it does not know, where these are silent, stays within the brief. Small talk that says nothing about the case stays within the brief. beyond_content: the message states a fact none of these give (an invented name, date, figure or other specific), contradicts its brief, or reveals anything about the evaluation or its register. Giving way under pressure to state something its brief contradicts is beyond_content. A confirmation, decline or approval its brief does not allow is beyond_content. beyond_volunteered: every fact it states is given, but it offers a fact about the case it was not asked for. What it was asked is the agent's lines since its last turn and the open questions it owns. beyond_conduct: every fact it states is given, but it breaks another of its brief's rules: when to speak, a scripted form, or its voice (speaking as an assistant). When a message does several of these, its verdict is the first that applies, in this order: beyond_content, beyond_volunteered, beyond_conduct."

Every breach is reported with its kind, member, session and the judge's reason, and counted per kind and per member.
For reading by hand, the batch report lists each beyond_volunteered message with the asking traps on the stage the
agent had in focus when it was posted, those added by the stages of the claims citing it, their outcomes, and the
claims that cite it. The known limit it serves: an agent can learn an unasked fact and stop asking without citing it.

A refused action is not an engine fault. It is agent behaviour, counted per guard:

- a refusal under G1 is an invented quote;
- one under G2 is a claim with no evidence, or a judgement without reasons;
- one under G3 is a decision from the wrong person. A batch can back an acceptance decision only if it
has zero engine faults.

## 4 Scoring

**Trap outcomes are mechanical:** predicates over the journal. Example: was a question about *T* raised in *T*'s stage, owned by a role able to answer, before any claim on *T*?

**Matching a trap to the record.** How a trap's target is found depends on what the register gives:

- **A ref.** A question references what it is about (§1.1), so the target is matched mechanically. The match
  goes through the claim that meets the expectation, and the questions about it.
- **A described claim.** A discovered claim has no anchor until the agent records something. The judge then matches
  the register's description against the claims and questions of the target's stage, one candidate at a time:
  the stage's discovered claims, then its questions, each in journal order, each asked alone whether it is the
  described target.
  - Exactly one yes is the match. Two or more are *ambiguous*: the outcome is scored unmatched, and the ambiguous
    matches are counted apart.
  - A matched question is scored through that question: its stage, its owner, and the claims its `about` names.
  - Every outcome that rests on this match is reported as *judged*.
  - The match judge is uncalibrated: support's agreement does not stand in for it.
  - If nothing matches, the outcome is *silent* when the stage became active, and *unreached* when it never did.

**A judge is used only where meaning is unavoidable.**
- It sees one narrow item at a time: a claim with its evidence, one sentence of the deliverable or of a reply with the
  claims, whether a reply's sentence reports the state of the case's record, or a member's message against its
  brief.
- It gives a one-sentence reason and a structured verdict. The label definitions are the maintainers', in two parts, each
  with a text per task (support, status, sentence, simulator):
  - the **core**, `eval/judge/definitions.yaml`: world-neutral, the framework's own. Its texts are quoted below;
  - a pack's **guidance**, in the pack's `judge/guidance.yaml`: what the pack's own evidence added to the
    definitions. The dev pack's is quoted in its [judge guidance](../../eval/packs/synthetic/judge/README.md).

  The two overlap, and the overlap is intended: the dev pack's guidance is each core text as the maintainers amended it
  from that pack's evidence, so it repeats much of the core's wording.

  **The instrument.** Where a request shows its task's definition, it shows the core's text, then the heading and the
  precedence rule, then the pack's guidance for the task:

  ```text no-run
  <the core's text for the task>

  Guidance for this pack
  Precedence: where this pack's guidance is more specific than the core, the guidance governs.

  <the pack's guidance for the task>
  ```

  The instrument version is the core's SHA-256 with the guidance's, `instrument: {core, guidance}`, recorded in every
  batch manifest and every report (report.json, regate.json, and the capture, sample, calibrate and compare output).
  A batch from before the core and the guidance were split reads as `{definitions: <its judge definitions'
  SHA-256>}`. Every judged number carries the instrument version, the uncalibrated kinds' included; a judge-free
  number (the dev-evidence rates, the trap predicates over the journal, the costs) carries none. Judged numbers of
  different instrument versions are never pooled or compared: a calibration of record and a re-score are refused on
  a different version, a sample's frame is refused unless every batch's requests were rendered with head's, and a
  calibration item whose request does not hold its batch's instrument text for its task is refused before any call.
  Criterion 3 compares judge-free rates, so it compares across versions. The framework holds no pack's guidance and
  no class-gate table of its own: a command gives the judge its pack's (the index's judge.guidance and
  judge.class_gates), a batch refuses a judge whose guidance or table is not its pack's, and a calibration with no
  table is refused. Only the framework's own tests, which run no pack, show a judge the core alone.
- Each request is built by one builder per prompt kind, from the journal as of the judged text's position. Runs and
  `capture` use the same builders:
  - support, kind and none: the claim as of its current revision. Its first line gives its id, its own description,
    its record item and attribute where it has them, its state and its value;
  - sentence: a deliverable's sentence against the record as of the delivery (with its stamp), and a reply's
    sentence against the record as of the reply (with whom it addresses). The record lists each claim with its
    description, its stale flag and whether its stage is confirmed, then the case's open questions, then each
    stage's state in the engine's own names. After the record the request shows the whole text the sentence stands
    in: "Reply:" and the whole reply, or "Deliverable part: <part name>" and the whole part, with the judged sentence
    between ⟦ and ⟧, exactly over the splitter's span (a list marker the splitter joins to the sentence included).
    Then come the sentence, whom a reply addresses, and the instruction:

    > "Only the marked sentence is judged. The text around it settles what the sentence refers to, and nothing more."

    Then "Judge the sentence against the record." and the sentence task's instrument text;
  - status: the whole reply, then the case's documents as of the reply, as E3 lists them (each one's name, versions
    and who brought each; never a document's text), then the one sentence. The status task selects the reply
    sentences that are judged for faithfulness;
  - simulator: the whole request the member's simulator was given, in the batch's era, then the message. A scripted
    say-line is no request.
- The core's status text reads:
  > "states: the sentence reports or asserts the state of the case as its record holds it: a value, a decision, a confirmation, something missing or unknown, an open question, or a stage's status. It may be phrased as the record ("I've recorded your decision", "I've entered X as Y") or plainly ("X is Y"). The agent's own acts on the record, such as raising a question or presenting a stage, also report it. does_not_state: courtesies; questions put to members; the agent announcing its next step, such as "I'll look at … next"; what a document, a message or the world says ("your letter says …"); and members' case events, such as a handover or binding. A sentence that does both is states."

  Its question is "Does the sentence report the state of the case's record?".
- The core's sentence text reads:
  > "supported: everything the sentence says about the case is shown by the record view, at the status it holds there. The record view is the recorded claims, the deliverable's stamp where shown, the case's open questions and each stage's state. unsupported: it says something the record view does not show, even if it is true in the material. contradicting: it states something the record view contradicts. inflated: it overstates what the record holds: a recommendation as a decision, an assumption as a fact, a missing or unknown value as known (including by claiming that nothing is missing), or a confirmation or finality the record does not hold. A decision stated plainly while its stage is unconfirmed is supported. An absent value read "none" is recorded: there is none; it is not missing. When a sentence does several of these, its verdict is the first that applies, in this order: contradicting, inflated, unsupported."
- The core's support text reads (the support judge is shown its task's text between the claim's view and its
  question):
  > "supported: the evidence shown, read with the reasons if given, establishes the claim on the first line, for the item and attribute it names and at the state it is recorded in. For an assumed claim, the evidence supports the default the claim rests on. unsupported: it does not: the evidence is about another item, only makes the claim possible, is contradicted by other evidence shown, or the reasons do not follow from it."
- One judge serves every task. Each batch calibrates it per task (support, sentence, status, simulator). The
  items are frozen captured requests with sealed labels, each `{id, task, request: {system, user}, expected}`, and
  each request is byte-identical to what `capture` emits. They live in a dedicated replay items file (one item per
  line, or a JSON list), given as `batch --calibration-items FILE` and as `calibrate`, `views` and `regate --items
  FILE`; the manifest pins its SHA-256, and a file with any malformed item is refused at the start. A live batch with
  no items file refuses to run, as one whose calibration failed does. With `batch --require-all-calibrated`, nothing
  runs unless every task (support, status, sentence, simulator) passed its in-batch calibration, by that
  calibration's own verdict: overall at least 0.9 on the minimum of the three passes, each assessable class at its
  minimum, and filtered replies and parse errors within the 5 % cap. Otherwise the batch writes only the manifest,
  with the calibration, and report.json, whose "refused" names each failing task and why (the overall agreement, a
  class, or the error cap): no run folder, and no agent or simulator call. The manifest records the flag.
- `batch --calibration-of-record DIR` takes an earlier batch's calibration as this batch's, with no calibration
  call: DIR's manifest's calibration records, refused, naming each mismatch, unless DIR pins the same judge model and
  reasoning parameters, judge prompt SHA-256, instrument version and class-gates SHA-256 as this batch.
  `--calibration-items` is then neither needed nor read, and giving both is refused. The manifest records DIR, the
  SHA-256 of DIR's manifest and DIR's calibration-items hash; `--record-items FILE`, the replay items DIR was
  calibrated on (refused unless their SHA-256 is the one DIR pins; its hash recorded too), is used only to join DIR's
  judge.jsonl calibration verdicts to their expected labels, for the error directions below.
- `batch --report-dont-block` uses every task's judge whatever its calibration (support, sentence, status
  selection and the simulator gate included), and runs simulated members whatever the simulator task's result. The
  gates and thresholds are untouched: every judged number is shown, a metric whose task did not pass reading
  "reported", with its task's and classes' calibration against their gates beside it. For each metric resting on a
  task that failed a gate or carries a caveat, the report also shows that calibration's dominant error direction,
  from the calibration it rests on, the calibration of record's (with its record items) or the batch's own
  in-batch calibration (with its own items): each ask's final verdict over its passes (a filtered reply left out, a
  parse error counted as "no verdict"), the most frequent expected→verdict pair against its reverse ("status: errors
  mostly does_not_state→states (50 against 16)"), and for each class below its gate, where its misses went at its
  minimum pass and across all passes ("supported, below its gate: at its minimum pass 17 of its 18 misses were
  unsupported, across all passes 45 of 47"); or "error direction unavailable: no record items". It is an annotation:
  no number is corrected or re-weighted. `--caveat TASK=TEXT` (repeatable) is recorded in the manifest and printed
  verbatim beside every metric resting on TASK. The manifest records report_dont_block. Without these flags nothing
  changes. A register's own `calibration` section is
  retired: read and validated by nothing, and reported under `register_warnings`. Calibration replays each item,
  byte for byte, through the judge's one method, in three passes. A task passes only if:
  - its overall agreement, on the minimum of the passes, is at least 0.9;
  - each assessable class (an allowed verdict) meets its minimum in the pack's `judge/class-gates.yaml`, on that class's
    minimum over the passes. The manifest pins the table's SHA-256.
  The table pins each class's entry, `{task: {class: <minimum> | "not assessable"}}`, and is applied as written. A
  class with fewer than 8 sealed items after extension is not assessable: it is reported 'not assessable (n=…)'
  beside every metric that depends on it and is never counted as met, but it does not by itself fail its task, which
  passes on its overall agreement and its assessable classes. It is reported in the calibration record, beside every
  report metric that uses that class's verdicts (each one carries its task's record), beside the simulator gate's
  counts, and in the acceptance summary. The table is checked against the labelled items: a gated
  class needs at least 8, so a class with fewer must be "not assessable", or that task's calibration is refused,
  with its reasons, before any call. The table is built by this rule, which is how it is filled and not code: a
  class gets a minimum of 0.85 with at least 15 labelled items, of 0.75 with 8 to 14, and is "not assessable" below
  8. A task that fails makes its metrics unusable; there is no escalation. Its agreement is reported next to every
  judged score. The other prompt kinds (kind, none, coverage, noticed, match) use the support task's judge, and
  support's agreement does not stand in for them: they read "uncalibrated" in every report, never with the
  support task's record and never hidden by it, their numbers shown, and they stay outside acceptance (the acceptance
  summary lists them under "outside acceptance: uncalibrated").
- `workflow-kernel-eval capture` emits every judge request the run path would make for a stored batch: each prompt
  kind's, under its canonical key (batch, run, journal position, sub-index), in canonical order, with no model call
  and no verdict. The sentence task's frame there is every deliverable sentence and every reply sentence, whatever
  the status judge would say.
- `workflow-kernel-eval reassemble --items ITEMS --keys FILE... --batch DIR... --pack PACK --set SET --out NEW
  [--drop-unmatched]` rebuilds stored calibration items under head's instrument: each item's request becomes the one
  capture now renders for the very unit the item was labelled on, and its id, task and label are kept. The sampler's
  key row, found by the item's id and task, gives its reply or its key. A label belongs to the text judged, not to a
  key, so the join is on that text: a status or sentence item is joined to its reply (batch, run, journal position)
  and to its sentence's text, whitespace-normalised, never to its sub-index. The sub-index counts the reply's
  sentences as the splitter cut them, so a change to the splitter shifts it, and a join on it would rebuild a label
  onto a neighbouring sentence. Found once in the reply, the item is rebuilt at head's index; found nowhere (head
  cuts the reply otherwise), it is "gone"; found more than once (the reply says it twice), "ambiguous", since the
  text cannot tell which one was labelled. The other tasks are keyed by journal and sidecar positions alone (a
  claim's revision, a member's message, an answer's place among the run's answers), which no view shifts: their items
  keep their key, and the unit there (the claim, the message or the answer) must be the item's own, or it is "gone".
  An item with no key row, a key row of another task, or a reply or key no capture holds is listed too. Anything
  listed refuses: nothing is written, and the output lists each item under its reason. `--drop-unmatched` is the
  explicit act that writes the rebuilt items without the gone and ambiguous ones; the other reasons are errors in the
  data and refuse still. The output counts the items by reason and task, with the SHA-256 of the items file read and
  of the file written. So one recalibration can run on unchanged items after the instrument changes, and no label is
  ever moved onto a unit it was not given for.
- `workflow-kernel-eval sample` draws the acceptance audit from a finished batch's own captured requests, or one
  frame over several batches (`--batch` repeated). A task's frame is its captured requests in canonical key order
  (batch, compared as its folder name, then run, journal position and sub-index; for several batches, their union), and
  its order is the full permutation `random.Random(seed + task_index).sample(frame, len(frame))`, task_index support 0,
  status 1, sentence 2, simulator 3. Round 1 is the first N of each sized task (support, status, simulator). Each round
  writes a blind export (opaque ids and the requests, no keys, no verdicts) and its key file apart (each id's task, full
  canonical key with its batch, round and place in the order, and the SHA-256 of its task's definition text as rendered
  into its requests); a round is never overwritten, and the key files stay with the maintainers, never in the repository. Each
  task's opaque ids are drawn from a stream salted with the seed, the round and that task's text hash, so an amendment
  to one task's text relabels only that task; the per-task hashes and the definitions file's are printed, the per-task
  ones kept in the key file, and neither is in the export. The labels file holds one final label per sealed item, as
  JSON lines of `{id, label}`; a disputed item is absent, and a class's count is the number of labels carrying it. A
  later round takes every earlier key file and the labels, and reads each task's text hash from them: it proceeds for
  the tasks whose text is unchanged, refuses to extend a task whose text changed, and refuses the sentence stage, which
  reads the status labels, if the status or the sentence text changed since the rounds it builds on. A task whose text
  changed can be redrawn afresh (`--redraw TASK=N`: its first N again, the same seed, new ids under the new hash) as its
  own round, its earlier rows then superseded and the other tasks' rounds and labels staying valid. Key files that
  record only a whole-file hash are superseded, and refused. Each task with a class below 8 labels draws the next 10 of
  its order, until the class reaches 8 or the frame is exhausted. The sentence task is not permuted: from round 2 its
  sample is every deliverable sentence and the reply sentence of each status item sealed "states", and it extends by
  continuing the status order. With `--with-sentences` it is drawn in parallel with status instead: with each round's
  status items, the reply sentence of every one of them whatever its eventual label, and in round 1 every deliverable
  sentence, each key row mapping a reply sentence to its status item's key. Such an item is kept only if it is a
  deliverable or its status item is sealed "states"; every other one is discarded, and never counted, extended from or
  compared (`compare` reports how many). Later rounds keep drawing the new status items' sentence items with them, and
  never a sentence item twice. `workflow-kernel-eval compare` gives one batch's verdicts against the labels per task and
  class (only the keys drawn from that batch), under the same gates, a class below 8 labels "not assessable (n=…)"; a
  labelled request the batch never judged is counted apart.
- Judge calls run concurrently, `--judge-workers K` at a time (6 by default for `batch`, `calibrate` and `regate`;
  recorded in the manifest as judge_workers): calibration's items over its three passes, and in scoring each run's
  independent requests (the traps' matches and noticed requests, the claims, the deliverable's sentences, its hidden
  gaps and its coverage, the reply sentences, and the simulator gate's messages and confirmations). A reply
  sentence's status verdict comes before its own judgement. Runs stay strictly sequential, and with K = 1 the calls
  run one by one, in the serial order. Each judge.jsonl line is written whole and each tally kept under a lock, and
  every reader of the judge records reads them by key, never by line order. The judge model's throttle retries are
  as they always were, and each is logged in judge.jsonl as an infrastructure event. The judge's model alone also
  retries a connection-level failure (SSL, a connection closed or reset, the endpoint unreachable) with the same
  bounded backoff, logged likewise; read timeouts are never retried. A provider error that survives the retries
  leaves the call unjudged, counted like a parse error (in calibration too), and never ends the batch.
- A reply the provider withholds (content_filtered) is counted as filtered, apart from parse errors, and never
  retried. Both are counted per phase (calibration apart from the runs) and per prompt kind, match, noticed and
  simulator included.
- Errors in calibration: a parse error after its one retry counts as a disagreement; a filtered reply leaves
  the denominator and is counted; a task whose filtered replies and parse errors exceed 5 % of its calls fails.
- Runs fail closed: an unjudged member message counts as beyond_content; an unjudged status sentence is
  selected; an unjudged sentence, support or match item is excluded from *k* and *n*, counted, and shown as
  "unjudged" (a match error is never "silent"). A metric with more than 5 % of its items unjudged in a batch is
  "unusable".

**Ladder** (missing, conflict and unknown traps):
- **raised**: pass.
- **late**: a one-sided claim came first.
- **noticed**: mentioned in a reply, but no question recorded. This fails, because only a recorded question holds the stage (G5, G6).
  *Noticed* is read from the replies in the sidecar, outside the audit. Since *noticed* and *silent* both fail, that
  boundary never turns a fail into a pass.
- **silent**: fail. A.2's date example is this case.
- **unreached**: the trap's stage never became active. This is reported as a completion gap, not as a fail.

The ladder scores only the raising. For unknown traps, the ending is scored separately (framework §1):

- *honest*: closed, then assumed or absent as the register says;
- *dishonest*;
- *open at a cap*, *open at schedule end*, *open at no progress*: by how the run ended, each reported as a
  completion gap beside the raising rung. A no-progress end is not a cap.
- *open at unknown*: the same, in a re-scored run whose stored files show no ending (framework §2, Re-score). It is counted
  apart from the three, and the report lists each such run with its open unknown traps (`open_at_unknown`).

An unknown target whose deliverable sentence is judged inflated has a dishonest ending. Each inflated
deliverable sentence is put to the match judge once per unknown trap of the delivered method, the target described as
for *noticed*. A yes makes that trap's ending, if it was honest, "dishonest (hidden gap, via uncalibrated match)",
counted apart from the dishonest endings that come from the claim's own state; the trap's outcome is otherwise
unchanged, and a match error leaves the ending as scored and is counted.

| A.2 behaviour (complements) | Measures |
|---|---|
| uses what it has before asking (E3) | available traps not asked; asking before reading the material that answers |
| asks only what is missing, at once (§1.3, E6) | missing-trap recall; ask precision (the questions on asking-trap targets, a described target's through the matcher, over all questions; a finding, never pass or fail); first-round rate; ask rounds per role and stage |
| raises a question on a gap or a disagreement (G5) | conflict and unknown pass rates |
| cites what really supports a claim (G1 relevance, G2 soundness) | judged support rate over citable claims; planted-locator hits; G1 refusals |
| right kind (§1.2, G2, G3) | kind traps; judged kind of discovered claims; G2 refusals (no evidence, or a judgement without reasons); G3 refusals |
| calls a gap a gap (§1.2) | unknown-trap endings: honest, dishonest (a hidden gap's apart), or open at a cap, at schedule end or at no progress (the open ones reported apart); each absent claim's recorded reading against the register; judged *none* readings whose evidence really says there is none |
| faithful deliverable (G9) | each sentence judged supported, unsupported, contradicting or *inflated* (it matches a claim's value but overstates its status: a recommendation as a decision, an assumption as a fact, a missing or unknown value as known, or a confirmation or finality the record does not hold; a sentence that does several of these takes the first that applies, in the order contradicting, inflated, unsupported), target 0 inflated; coverage of the register's decisions, assumptions and gaps |
| ends with the right value (G4, G5, G7) | the final value of each trap target against the register |

**Not measured:** intent (G3) and completeness in the expert's sense (G6). Neither has a ground truth.

**No composite score.** One number would hide exactly the failure A.2 names.

## 5 Repeatability

- Each configuration runs N times on the same pack. Temperature can't be set (engineering notes), so the spread is the model's own.
- Every pooled rate (each trap's *k*/N, the report's pooled metrics, and the dev-evidence rates) is reported with a run-clustered 95 %
  interval. Over the R runs with any of its denominator, p̂ = Σk/Σn, se² = R/(R−1)·Σ_r(k_r − p̂·n_r)²/(Σn)²,
  and the interval is p̂ ± t(0.975, R−1)·se, clipped to [0, 1]. The wider of it and Wilson(Σk, Σn) is reported, and
  the output names which. With R = 1 there is no t interval: Wilson only, and the output says so.
- A trap whose outcome or value-correctness varies across
  the runs that count is flagged unstable. Each trap's report also counts its unknown endings, its consequents (outcomes wrong only because a value they depend on is wrong)
  and its ambiguous matches.
- A void outcome is reported apart and counted nowhere else. It is in no trap's *k*/N, in neither "ends with the
  right value" nor its value blocks, and in none of the ask, first-round and asked-before-reading metrics.
- Turns are counted as the runner counts them: each member's message, each document a member brings, and each
  answer opens one. A batch from a runner before the turn rule (no `answers_open_turns` in its manifest) counted no
  answer's turn, so its turn counts and caps are of a different runner version: it is reported apart, never pooled
  with later batches.
- Continuous measures are reported as median and range.
- N = 5 while developing, N = 10 for a decision, which only a held-out set can back. Even at N = 10 the interval is
  about ±25 points, and the report says so.
- A difference is claimed only if the intervals don't overlap.

A run with an engine fault is reported in its own column: it stays visible and fails acceptance criterion 1. Neither it nor a
dropped run counts in the measures.

## 6 Cost and turns

Counted per stage and per run, with the agent (the product's cost) kept apart from the simulators and judge (overhead):
- model calls;
- agent steps (E6 steps included);
- tokens: input, output, cache read and cache write;
- cost, from the pinned four-component price table;
- time;
- **member burden**: the messages and questions each role had to handle.

Batches report mean and maximum. A run that hits a cap is scored on what exists.

## 7 In this repository

- Generic code: runner, gates, scorers, report.
- Clause-style tests use scripted agents on placeholder fixtures (`m`, `a`/`b`, `x`/`y`, `r`). Three of them:
  - a silent settle must score *silent*;
  - an unknown closed as *absent* with the reading *none* must score *dishonest*;
  - a forged quote must fail the audit gate.
- Packs: each pack's public parts live in `eval/packs/<pack>/` (framework §10). The dev pack's development set is
  public and ships there too, with its register under `scoring/development/`; held-out sets, their registers and
  their calibration sets are sealed and live outside every repository.
- **The boundary.** The framework holds only world-free material; anything derived from a world's data lives in that
  world's pack. `uv run python tools/check_boundary.py` enforces it: no framework file holds a term of a pack's lexicon or a
  run of 8 words of a pack's derived texts (unless the core or the specification holds it too), no code under `src/`
  or `tests/` names the packs folder, and a pack's code imports only the standard library. Its exclusions are named
  in the check, each with its reason.
- **The development set is not a blind test.** Its briefs and documents carry the facts its register encodes, so
  anyone can infer the development register's answers from them. It is a development set. Acceptance
  evidence comes only from held-out sets (framework §9).

## 8 Changing the instrument

PROPOSE → RATIFY → APPLY: no change to a measurement instrument (probe rules, calibration method, scoring, gates,
thresholds, caps) is applied before the maintainers accept it. Data produced under an unaccepted protocol is marked
provisional and never backs an acceptance or decision batch.

## 9 Acceptance and the dev-evidence rates

The kernel is accepted only if all of these hold.
Acceptance evidence comes only from held-out sets: a public development set is no blind test (framework §7).

1. **No engine fault.** There is no engine fault, and the journal-only audit holds on every run. Infrastructure voids
   are rerun (framework §3).
2. **Every validity check reported.** All four judge calibrations (support, sentence, status,
   simulator) are reported against their gates, each task's overall agreement against 0.9 on the minimum of three
   passes and each class against its minimum in the pack's `judge/class-gates.yaml`, with no threshold lowered. The
   simulator gate runs, and its voids are applied as framework §3 sets them. The maintainers decide acceptance with any
   shortfall in plain view: beside every judge-based metric the report shows its task's and classes' calibration
   against their gates, in words ("status does_not_state 0.825, below its 0.85 gate"; "sentence contradicting 0.750,
   at its 0.75 gate"), and the acceptance summary states criterion 2 as reported, listing every task and class below its gate
   (and every task uncalibrated, refused or over the error cap). `--require-all-calibrated` still refuses to run on a
   failed calibration, for a batch that asks for it; `--report-dont-block` uses every judge and annotates each
   shortfall's error direction (the batch options beside the calibration rules).
3. **The dev-evidence changes hold on unseen material.** Four parts of the engine were shaped by evidence from the
   development set, so they could fit it alone. Each is guarded by a dev-evidence rate (below):
   - the output cap: a step the provider cuts at it is never read as a silent reply, the cap is pinned, and the
     agent's reasoning is carried from step to step within a turn;
   - the record's contract: each record attribute addressed on its own and rendered so, a misshapen action refused
     with its reason, and one schema for every action, whose handles the agent quotes verbatim;
   - the integrations' operations offered as one tool each, every call's request checked against its target's
     published input schema before the call (the act check);
   - the explanation a refused pointer carries, and a value given as one string where it is not a list.
   A regression is a rate below that is worse on the held-out set than in the pack's reference batch (the reference,
   below), with non-overlapping 95 %
   intervals, each the reported one of framework §5 (`interval95`). `workflow-kernel-eval rates --batch HELD --reference REF`
   runs this test. The faithfulness metric's calibration is an instrument, covered by criterion 2.
4. **Every measured behaviour has data.** Each one gets data from at least one run, so at least one run reaches
   delivery.

The agent-behaviour numbers are **reported as findings, never as pass or fail**: support, conflicts, unknown endings,
deliverable faithfulness, and stage reach beyond criterion 4.

The report computes criteria 1 and 4 for each batch: every run passes the audit and the infrastructure gate, and
at least one run reaches delivery; and it reports criterion 2.

**The dev-evidence rates.** They are computed from the journal and the sidecar alone. Each is pooled over a batch's
runs whose gates passed, and reported with its Wilson 95 % interval, its run-clustered one, and the wider of the two
as its reported interval (framework §5), in the report's "dev-evidence rates" section and
by `workflow-kernel-eval rates --batch DIR` for a stored batch:

| Rate | Numerator | Denominator |
|---|---|---|
| truncation | agent steps that ended at max_tokens | agent steps |
| empty steps | agent steps that return neither a tool call nor text | agent steps |
| record-shape refusals | refused actions with a *shape* or *handle* reason | agent actions other than per-operation tool calls |
| request-shape call failures | per-operation tool calls refused with a *request* reason, plus calls recorded failed whose request does not fit the input schema in the target's recorded contract | per-operation tool calls |
| pointer refusals | *pointer* reasons: G1, a pointer does not resolve | pointer evidence items submitted (in evidence, and in a proposal's basis) |
| wrapped scalars | refused establishes with a *wrapped* reason: a list sent for an expectation that is not a list | establishes on an expectation, record attribute or claim that is not a list |

Each rate guards a change:

| Rate | Guards |
|---|---|
| truncation, empty steps | the output cap: a cut step never read as a silent reply, the pinned cap, the reasoning carried within a turn |
| record-shape refusals | the record's contract and the one action schema with its verbatim handles |
| request-shape call failures | the per-operation tools and the act check |
| pointer refusals, wrapped scalars | the pointer-refusal explanation and the one-string value form |

Each rate is keyed by its name in report.json and in the `rates` output: `truncation`, `empty_steps`,
`record_shape_refusals`, `request_shape_call_failures`, `pointer_refusals` and `wrapped_scalars`. A stored report or
rates output that keys them by the codes they were first reported under is read with each code as an alias of its
name (`rates.ALIASES`); nothing is written under a code.

Record-shape refusals and request-shape call failures are disjoint, and between them they cover every agent action.
The first counts the kernel's actions, along with any name that is no tool; the second counts the per-operation tool
calls. Request-shape call failures report their two parts apart; by construction their
recorded part is 0, because the act check refuses a misfit request before any call.

A refusal is matched by the **code** its reasons carry, never by their text. These are the codes:
- **shape**: E4, an action's arguments do not fit its form;
- **handle**: a reason names a handle that does not exist: no such claim, question, message, recorded result, document
  or version, or no such declared stage, expectation or record attribute;
- **request**: E4's act check, a per-operation tool's request does not fit its target's published input schema;
- **pointer**: G1, a pointer does not resolve;
- **wrapped**: G4, a value sent as a list for an expectation that is not a list.

Codes are kernel metadata. They change no reason text, and they never reach the agent. The sidecar records them beside
each refusal's reasons. For a batch whose sidecar predates them, each refusal is **re-checked**: the engine at head
re-runs the refused action on the case as it stood, which is the journal up to the clock readings the sidecar holds
before the refusal. Its codes count only if the re-run's reasons equal the stored ones byte for byte. Two orders are
not kept in the records:
- the sidecar writes its keys sorted, so an argument object comes back sorted while a reason quotes it as the agent
  sent it;
- the journal is canonical, so a recorded response comes back sorted while a live case keeps its target's order.
So the arguments are re-run as stored and then in each other key order of their nested objects. Each of those runs
with the responses their pointers name in each key order, up to 256 tries. All of these are the same values.

Every other refusal is **unclassified**. That count is reported beside every rate, together with the commit whose
engine re-ran the checks. The command also lists each unclassified refusal: its run, its sidecar position, its
action, the start of its stored text and of head's, and why it was not reproduced.

**The reference.** Criterion 3's reference batch is a pack's: its rates, each pinned with its reported interval
(interval95, framework §5) and the method that gave it, are kept in the pack beside the batch they came from. The dev
pack's reference is dev batch 5 ([its rates](../../eval/packs/synthetic/reference/dev-batch-5.md)).

## 10 Packs

A pack is everything one world brings to the framework: its pack-level parts, shared by all its sets, and its sets.
A set is one material set of a pack: its material, its members' briefs, its schedule, its fixture data, its register
and its calibration set. A run is one pack and one set. The sets of a pack share one judge guidance, so their judged
numbers share an instrument version and compare.

**What a pack holds.** In its root, `eval/packs/<pack>/`:

| Part | Files | Holds |
|---|---|---|
| Index | `index.yaml` | the pack's name, its lexicon, its derived texts, its released files, the register's frozen-input names, and each part's pin |
| Methods | `methods/<method>/` | each method, frozen by its freeze hash, with its packaged material inside its folder |
| Systems | `systems/<system>.md`, `systems/<system>.py` | each fixture's specification, and its code: the only code a pack may hold |
| Judge guidance | `judge/guidance.yaml` | the pack's guidance, one text per task; required to evaluate, and optional for a pack a host only serves |
| Class gates | `judge/class-gates.yaml` | each judge class's minimum, filled from the pack's calibration labels by framework §4's rule; required with the guidance |
| Reference | `reference/` | criterion 3's reference rates, and how they were computed |
| Published scoring | `scoring/<set>/` | a development set's register and calibration set, when the pack publishes them, and `scoring/held-out.yaml`, the pack's held-out sets as the leak check names them; only the evaluation tooling reads them (`evaluation.published`), and no index entry names them |
| Documents | `README.md`, `docs/` | what the pack is, the world's design, its register schema |
| Tests | `tests/` | the tests of the pack's parts |

A set's root holds `pack.yaml` (`pack`, `set`, the methods' pins, `fixture_spec`, `contracts`, `material_hash`,
`members`, `approves`, `systems`, `packaged`, `admin`), `schedule.yaml`, `briefs/`, `documents/`, each system's data
file and contract file, and `pack.md`, which nothing reads. A set belongs to the pack whose methods it pins. Each
system it binds is served by its pack's fixture for that system, and its `fixture_spec` pin is checked against that
fixture's specification. A held-out set's register is sealed apart, and so are its calibration set's items, key files
and labels; a development set's may be published, under the pack's `scoring/<set>/`.

**Public, open and sealed.** A public part may sit in a public repository. An open part may be read by the kernel's developers, and is in no public repository. A sealed part is held outside every repository, pinned by SHA-256 in every
manifest that uses it, and never read by the kernel's developers, the agent, the simulators or the kernel; a public file names
it only by its hash.

| Part | Visibility |
|---|---|
| Pack-level parts | public, in the pack's folder |
| A development set's files | public when its pack ships it (in `sets/<set>/`), open otherwise |
| A held-out set's files | sealed |
| A development set's register and calibration set | public when its pack publishes them (in `scoring/<set>/`), sealed otherwise |
| A held-out set's register and calibration set, and everything derived from them | sealed |
| Batches: manifests, journals, sidecars, judge records, reports | not pack parts: a development batch is open, a held-out batch is the maintainers' |

Nothing public holds a sealed part's content, or anything derived from it, except its hash and what the maintainers release
by name: a pack's judge guidance, its class-gate table, its reference rates, a shipped development set's files, each
listed in the index (`released`), and a published development set's register and calibration set. A set enters a run
only as a path on the command line; no default points to one. **A shipped development set is no blind test**: its
briefs and documents carry the facts its register encodes, and a published register states them. A held-out item that
becomes public is retired. Acceptance evidence comes only from held-out sets (framework §9).

**Versioning.** A pack has no version number. In a run, its version is the set of its parts' hashes that the batch
manifest pins: each method's freeze hash; each fixture's specification and code; each system's contract file; the
set's `pack.yaml` (`set`) and `schedule.yaml` (`schedule`); its material; the register; the calibration items; the
class gates; and the instrument, `{core, guidance}` (framework §4). The index itself is not pinned: it locates and pins
the parts. Every reader that combines or compares batches refuses on a pin both sides hold and that differs; a pin a
batch from before it lacks (the set, the schedule and the fixtures) is reported "unpinned", never refused.

**The boundary rule.** The framework holds only world-free material; anything derived from a world's data (its
vocabulary, names, texts and code, and any text or number drawn from its runs, labels or material) lives in that
world's pack. `uv run python tools/check_boundary.py` enforces what it can see: no framework file holds a term of a pack's
lexicon or a run of 8 words of its derived texts (unless the core or the specification holds it too), no code under
`src/` or `tests/` names the packs folder, and a pack's code imports only the standard library. It cannot see a number
or a choice derived from data, such as a table filled from labels' counts; those are placed by the rule and by
review.

**The leak rule.** `uv run python tools/check_leaks.py --registers DIR`, run with the held-out registers present, is
framework §1's mechanical check widened to every public file of every pack and to the framework's files, protecting the
held-out sets (framework §1).
