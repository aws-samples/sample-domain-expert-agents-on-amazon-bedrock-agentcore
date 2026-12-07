# Method language — specification

Version 0.13.1 · 2026-12-01, an editorial revision of 0.13: G1–G10 are named "guards", and each one's title says what it checks; no rule changes. This is the contract: what a method may say, where, and what each word causes. A kernel implements it. Nothing outside it may be built into the language.

> **Scope.** A *method* is an expert's process, written in this language. A *case* is one piece of work carried out under one or more methods. An LLM *agent* does all interpretation; the *engine* briefs it, keeps the case, and holds the guards of §1.6.
> **Conventions.** MUST, MUST NOT and MAY are normative. Paragraphs in italics are not normative. Names in examples (`a`, `x`, `r`) are placeholders.

[1 Semantic domain](#1-semantic-domain) [2 Syntax](#2-syntax) [3 Static semantics](#3-static-semantics) [4 Dynamic semantics](#4-dynamic-semantics) [5 Extension contract](#5-extension-contract) [6 Conformance](#6-conformance) [A Rationale](#a-rationale-not-normative)

## 1 Semantic domain

What a method's words mean. Everything in §2–§4 is defined in these terms.

### 1.1 Entities

| Entity | Definition |
|---|---|
| Case | One piece of work. It holds: <br>• the methods it runs;<br>• one **active stage** at a time, or none;<br>• its members, documents, claims and questions;<br>• its deliverables;<br>• its journal.<br> |
| Member | A person, authenticated by the host, who is bound to one or more roles of the case. Roles are the case's, by name: a role that several of its methods declare is one role, bound once. The **case admin** binds members; the case admin is whoever opened the case, until they hand the case over. A role MAY have several members. |
| Claim | A recorded statement about the work. It has: <br>• a kind: fact, judgement or decision;<br>• a value, with its type;<br>• its evidence;<br>• its stage;<br>• a state (§1.2), and, when absent, its reading.<br> A claim is **planned** when it meets an expectation, and **discovered** otherwise. A discovered claim carries its own description, kind and type. Each attribute of a record is itself a claim, with its own evidence and state, so a single attribute can be absent. |
| Evidence | A reference from a claim to one of: <br>• a member's message;<br>• a passage of a document (a quote);<br>• a value in a recorded integration result (a pointer);<br>• another claim.<br> |
| Question | Something the agent cannot yet establish, raised in a stage, owned by a role, and about that stage's claims or expectations, which it references rather than describes. |
| Document | Material a member brings to the case. It is stored, versioned and quotable. |
| Integration result | The recorded request and response of a call to an integration, with the resolved target and its version at the time of the call. Evidence points into the record, never into the live system, so a later re-binding changes nothing already cited. A failed call is recorded as failed; no pointer resolves into it. |
| Deliverable | A revision of each `deliver` part: the agent writes the body, and the engine adds the stamp (G9). |
| Journal | The append-only, hash-chained log of every event: method joins, bindings, messages (the agent's replies among them), documents, calls, claim transitions, question transitions, confirmations and declines, approvals and refusals of held calls, focus changes and deliveries. The case's state is a function of its journal. |

### 1.2 Claim states

| State | Meaning | Entered by | Citable |
|---|---|---|---|
| established | It rests on evidence of its kind (G2). | the agent; a decision only from a member's message (G3) | yes |
| recommended | A decision the agent proposes, not yet taken. | the agent; decisions only | no |
| assumed | The agent declares that it rests on no evidence about this case, for example a default from packaged material. | the agent | yes; its assumption label propagates to the stamp |
| absent | An evidenced gap, with one of two readings: **none**, there is none or it does not apply; or **unknown**, it cannot be established. | the agent; for a decision, from a member of the deciding role | yes |
| retracted | Withdrawn, with a reason. | the confirmer, the agent, or the engine when a guard no longer holds | no |

**Stale** is a computed flag, not a state. A claim is stale when anything it rests on has changed or is no longer citable, transitively. Staleness tracks the cited surface, not its container:

- A quote has changed when its passage no longer occurs in the document's latest version, as G1 compares it.
- A cited claim has changed when its value, state or reading differs from the revision cited.

A stale claim MUST NOT be cited, and counts for nothing until it is re-established. Changing a claim's value, or an absent claim's reading, is a re-establishment (G7).

The reading is recorded with the claim. The engine never infers it from the evidence.

### 1.3 Question states

**open → answer proposed → closed.**

- A message from a member of the owning role closes the question.
- New material only lets the agent propose an answer. The owner, or the stage's confirmer when confirming, ratifies it.

The agent records both with `propose`. Which transition follows depends on the proposal's basis:

- A message from a member of the owning role closes the question at once.
- Any other basis leaves the answer proposed.

A proposed answer is ratified, and the question closed, by a later proposal whose basis is such a message, or by the stage's confirmer confirming.

### 1.4 Stages and focus

A stage of a running method is in exactly one of these states:

- **waiting:** a stage it comes after is not done;
- **open:** it can be worked, including a stage that was worked and left;
- **active;**
- **done:** confirmed, as G6 defines;
- **stale:** it was done, but one of its claims is now stale.

When more than one of these holds, the stage is in the first that holds, in this order: active, done, stale, waiting, open.

A done stage leaves done only when its own claims go stale. A stage it comes after that is no longer done does not make it waiting.

Focus rules:

1. At most one stage of a case is active.
2. Completing the active stage makes the next open stage of the same method active, in method order.
3. The agent MAY focus an open stage, or one that is done or stale. It MUST NOT focus a waiting stage.
4. New claims and new questions MAY be created only in the active stage, and the agent MAY re-establish or retract an existing claim only there. The engine's retractions (§1.2) and rule 5 are the only exceptions.
5. An answer to an open question MAY be recorded whatever the focus. It doesn't move the focus.

No order exists between a case's methods. A method joins a case by an act of the case admin, which the journal records.

A **method is done** when all its stages are done; `deliver` is refused before that.

**Progress** is the per-stage state, plus the roles each stage waits on. The engine computes it; it is never written.

### 1.5 The agent envelope

The engine gives the agent exactly this. These are the effects a key may cite (§4). Material the case has recorded is listed by identity and read through `read`; the engine adds nothing else.

A **turn** is the agent's response to one act of a member: a message; a document the member brings; or an answer, to a presented stage (a confirmation or a decline) or to a held call (an approval or a refusal). The member who acted is the **speaker**. An answer is an act on the case, journaled; a decline or a refusal MAY carry a reason, journaled with it and shown to the agent, and never required. A decline withdraws the stage's presentation: the stage is unconfirmed and no longer presented, and the agent presents it again (`complete`) when it is ready. A refused call never runs.

| # | Effect |
|---|---|
| E1 | **Map:** the method's purpose, guidance and roles, and every stage's goal and state. |
| E2 | **Active stage:** its goal, guidance, expectations (with their constraints) and integrations, in full. For an integration, in full means each declared operation with the contract its target publishes (description, input and output schema), unchanged and marked as the target's; where it and the method's guidance differ, the guidance governs. |
| E3 | **State:** the claims of the active stage; the citable claims of the case; the open questions; the documents; the messages, by id, author and time, with the speaker's message or answer and the agent's last reply in full; the recorded integration results, by id, integration, operation and request; the calls held for approval, by id, integration, operation, request and approving role; the progress; the time; who is speaking. |
| E4 | **Actions:** <br>• `establish` a claim as established, recommended or assumed, or as absent with its reading;<br>• `retract` a claim, with a reason;<br>• `ask`, and `propose` an answer;<br>• `read` a document, message or recorded integration result;<br>• `call` an integration;<br>• `complete` the active stage;<br>• `focus` another stage;<br>• `deliver`.<br> Each is refused, with every reason, if it would break a guard. |
| E5 | **Scope:** only the active stage's integrations can be called. The list is a boundary the engine verifies, never a direction to look there. Documents, messages, recorded results and citable claims are case material (E3), outside this scope. |
| E6 | **Turn-end check:** if the speaker's message came after questions they own, and those are still open, the agent gets one more step to record the answer or say what is missing. A turn opened by a document or an answer has no speaker's message, and no turn-end check. <br>• A question is the speaker's when its owning role is one they are bound to when they write.<br>• It is still open until it is closed, so an answer proposed counts.<br>• The extra step comes at most once per turn.<br> |

### 1.6 Guards

The engine MUST hold these for every claim, whatever the agent or the prompt does. It MUST NOT claim more than the "checks" column.

| # | Guard | Checks | Does not check |
|---|---|---|---|
| G1 | Cited evidence exists. | <br>• A message exists, and is a member's. In development, an unauthenticated speaker may stand in; G9 stamps it.<br>• A quote occurs in its document, and is a passage, not a fragment: <br>• it is compared in a canonical form: NFC, typographic quotes, dashes and Unicode spaces folded to their plain forms, soft hyphens removed, and whitespace runs collapsed. Letters, digits, case and other punctuation are compared as they are;<br>• it starts and ends on word boundaries, and is at least five words long or one or more whole lines.<br><br>• A pointer resolves.<br>• A fact's pointer also holds the fact's value: a value of the recorded response. For a list, it holds the whole list or one of its elements.<br>• A judgement's or a decision's pointer is a ground. It need only resolve.<br>• A cited claim is citable.<br> | that the evidence is relevant |
| G2 | Each claim rests on what its kind requires. | <br>• A fact has evidence.<br>• A judgement has reasons and evidence.<br>• Nothing is established without evidence.<br> | that the reasons are sound |
| G3 | A decision is established only from its decider's message. | <br>• It is established only from a message of a member bound to the deciding role at that moment.<br>• The decision records that person.<br> | intent |
| G4 | A value meets its declared constraints. | <br>• `type`, `options` and `item_of`.<br>• Each record attribute is established, assumed or absent.<br>• `for_each` completeness: assumed and absent records count; stale ones don't.<br>• A discovered claim keeps its first type.<br> | that the position pointed to denotes a member, or the right one |
| G5 | A question moves only through its states. | The question's transitions, as in §1.3. | that the answer answers it |
| G6 | A stage is done only when its confirmer has confirmed it. | A stage is done when all of these hold: <br>• Every expectation has an established, assumed or absent claim.<br>• No claim of the stage is stale.<br>• No question of the stage is open.<br>• Every decision satisfies G3.<br>• The confirmer has confirmed the stage's claim set after its last change. A confirmation or a decline is by a member bound to the confirming role; a decline confirms nothing and withdraws the presentation.<br> | completeness in the expert's sense |
| G7 | A change is traced, and staleness propagates. | <br>• A new value needs a closed question on it, or a stated reason.<br>• Staleness propagates along the evidence.<br> | that the change is right |
| G8 | Every event is journaled, hash-chained. | <br>• The journal is a hash chain.<br>• A joined method's files are pinned by hash.<br>• A target's contracts are recorded with its version.<br>• Any change after a delivery opens a new revision.<br> | — |
| G9 | The engine writes the deliverable's stamp. | The stamp states: <br>• the revision;<br>• the decisions it contains, verbatim, with who decided;<br>• the recommendations still awaiting a decision;<br>• the assumptions left;<br>• the gaps: the absent claims whose reading is *unknown*;<br>• the changes made without a question;<br>• any unauthenticated attributions.<br> A deliverable with no decisions and no recommendations is stamped as containing none. | that the body is faithful |
| G10 | An act runs only in scope, once approved. | <br>• A call is limited to the active stage's integrations (E5).<br>• An *act* runs only after a member of its approving role approves that exact call. <br>• The call is held as recorded, with its integration, operation and request.<br>• Before it is held, its request is checked against the input schema its target publishes, and a misfit is refused with the reason. With no published schema, nothing is checked. A request is never repaired or coerced.<br>• The approval names it, and the engine runs that same request.<br>• A refusal, too, is by a member of the approving role, and names the held call; a refused call never runs and is no longer held, and asking again is a new call.<br>• A changed request is a new call.<br>• An approved call's result names the held call.<br><br> | — |

*What the agent must do well but the engine can't check (relevance, soundness, faithfulness, noticing a conflict) is measured by evaluation, not checked by the engine. See A.2.*

## 2 Syntax

A method is a folder holding `method.yaml`, and the files it refers to. The **text** value domain is either a string or `{file: <relative path>}`. A **name** is lowercase letters, digits and `_`. A **ref** is `<stage>.<expectation>`; to refer to a used method, it is prefixed with `<method>.`.

### 2.1 Method

| Key | Appears in | Takes | Card. | Means |
|---|---|---|---|---|
| method | root | name | 1 | the method's identity |
| purpose | root | text | 1 | what the method is for |
| uses | root | list of method names | 0..1 | earlier methods of the same case whose claims this one cites |
| roles | root | map name → text | 0..1 | the roles besides `user`, which always exists |
| guidance | root, stage, expectation, attribute | text | 0..1 | how the expert thinks, at that level |
| integrations | root | map name → integration | 0..1 | what the method's stages may read or act on |
| stages | root | map name → stage (ordered) | 1 | the stages, in method order |
| deliver | root | map name → text | 0..1 | the deliverable's parts, and what each is for |

### 2.2 Integration

| Key | Appears in | Takes | Card. | Means |
|---|---|---|---|---|
| system | integration | name | 1 | an abstract system; the installation binds it to a callable target (§3, rule 9). Any source of information is one, including curated material packaged with a method, which is a read-only system |
| read | integration | list of operation names | 0..1 | operations that observe |
| act | integration | list of operation names | 0..1 | operations that change something outside |
| approve | integration with `act` | role | 1 if `act` | who approves each act call |

### 2.3 Stage

| Key | Appears in | Takes | Card. | Means |
|---|---|---|---|---|
| goal | stage | text | 1 | what the stage is for |
| after | stage | list of stage names | 0..1 | the stages that must be done first (AND) |
| confirm | stage | role | 0..1, default `user` | who confirms the stage |
| integrations | stage | list of integration names | 0..1 | the integrations reachable while it is active |
| establish | stage | map name → expectation | 0..1 | the minimum the stage must establish |

### 2.4 Expectation and attribute

| Key | Appears in | Takes | Card. | Means |
|---|---|---|---|---|
| fact · judgement · decision | expectation, attribute | text (the description) | exactly one | its kind |
| type | expectation, attribute | `text` \| `number` \| `date` \| `yes/no` \| `list` | 0..1, default `text` | the value's type |
| options | expectation, attribute (text or list) | list of strings | 0..1 | a closed set of values |
| item_of | expectation, attribute | integration name | 0..1 | the value is a member of what that integration holds: each element is held, as G1 checks a fact's pointer, by a pointer among the claim's evidence into a recorded response of it |
| record | expectation | map name → attribute | 0..1 | the value is a list of records with at least these attributes |
| for_each | expectation with `record` | ref | 0..1 | a completeness obligation: every item of that expectation's value has a record |
| by | decision | role | 0..1, default `user` | the deciding role |

**An expectation declares an outcome the method's consumers rely on.** It is never a procedure, a question to ask, or a source to consult. The agent chooses how to establish it. `item_of`, `options`, `type` and `for_each` state constraints the engine verifies; none of them prescribes how a value is found; `item_of` names what a value is a member of.

**Lists.** A value constraint on a `list`-typed claim constrains each element. A `for_each` target is a `list`, and its elements are the items to cover.

*25 keys, counting `integrations` and `guidance` once each, and each kind as a key.*

```yaml no-run
# minimal, domain-free
method: m
purpose: …
roles: {r: …}
integrations:
  k: {system: k, read: [get]}
  s: {system: s, read: [find], act: [change], approve: r}
stages:
  a:
    goal: …
    integrations: [k]
    establish:
      x: {judgement: …, type: list, item_of: k}
      d: {decision: …, by: r, options: [p, q]}
  b:
    goal: …
    after: [a]
    confirm: r
    integrations: [k, s]
    establish:
      y:
        judgement: …
        for_each: a.x
        record:
          z: {judgement: …, item_of: k}
deliver:
  summary: …
```

## 3 Static semantics

Validation MUST report every violation at once, each with its path. A method that violates any rule MUST NOT run.

1. **Well-formed:** unknown keys, wrong value domains and wrong cardinalities are errors.
2. **Names resolve:** every role, stage, integration, ref and file referred to exists. `user` is never declared.
3. **Sound order:** `after` is acyclic, and at least one stage has no `after`.
4. **Kinds:** `by` only on a decision.
5. **Integrations:**
  - `system` is required, and an integration needs at least one of `read` and `act`;
  - `approve` is required with `act`, and is an existing role.
6. **Members:** `item_of` names a system integration of its method with at least one read operation.
7. **Contract tier:** `for_each`, `item_of`, `uses` and `deliver` MAY refer only to declared expectations and integrations, never to discovered claims. A `for_each` target MUST be of type `list`, and its stage MUST be in the stage's transitive `after`, or belong to a method named in `uses`.
8. **Records:** an attribute has no `record` or `for_each` (one level).
9. **Resolution:** an installation binds each `system` name to exactly one callable target, which the engine can invoke and record, and does nothing else. It adds no transformation, no schema mapping and no per-operation configuration. Every operation named in `read` or `act` MUST exist at the target. The binding passes the target's contracts unchanged and authors none. The prohibitions of §5 apply to this binding too. *Which kinds of target exist is the installation's concern, not the language's: for example, an in-process tool, an MCP server, or an AgentCore Gateway target.*

## 4 Dynamic semantics

What each key causes at run time: what the agent receives or may do, and what the engine checks or computes. **Rule:** a key MUST cite at least one envelope effect (E) or guard (G), or it can't exist.

| Key | Agent | Engine | Cites |
|---|---|---|---|
| method, purpose | sees the purpose in the map | names the method in the case and in the stamp | E1, G9 |
| uses | may cite the used method's citable claims | propagates staleness across methods; resolves the refs | E3, G1, G7 |
| roles | sees who answers and decides | binds members; checks the authority of decisions, questions, confirmations and acts | E1, G3, G5, G6, G10 |
| guidance | reads it at its level: in the map, or in the active stage | — | E1, E2 |
| integrations (root) | — | records every call and its target's contracts; resolves pointers | G1, G8 |
| system | calls its operations with `call` | calls the resolved system | E4, G1 |
| read · act · approve | may call these operations; an answer to a held act opens its next turn | refuses other operations; holds an act until it is approved; never runs a refused one | E3, E4, G10 |
| stages | sees each stage in the map | computes the stage states and the progress | E1, G6 |
| goal | sees it in the map and in the active stage | — | E1, E2 |
| after | sees what each stage waits for | refuses focus on a waiting stage | E1, G6 |
| confirm | presents the stage to the confirmer; the confirmer's answer opens its next turn | completes the stage only after the confirmer's confirmation; journals a decline, which withdraws the presentation; the confirmer may ratify proposed answers | E3, G5, G6 |
| integrations (stage) | can reach exactly these | refuses any other call | E2, E5, G10 |
| establish | sees the minimum to establish | counts it toward done | E2, G6 |
| fact · judgement · decision | knows what each claim must rest on | checks the evidence by kind; decisions only from the deciding role | G2, G3 |
| type · options · item_of | sees the constraint | refuses a value outside it; for `item_of`, an element that no pointer among the evidence holds | E2, G1, G4 |
| record · for_each | sees the attributes and the items to cover; may add attributes | checks each record and the coverage | E2, G4, G6 |
| by | knows whom to ask | accepts the decision only from that role | G3 |
| deliver | writes each part when the method is done | stamps it; revises it on change | E4, G8, G9 |

## 5 Extension contract

**Extension points.** The language grows only in these places, each by a new version of this specification:

- a new value `type`;
- a new integration binding;
- a new `deliver` part format;
- a new evidence kind;
- a new envelope effect (E). The E-list is part of the contract, like the keys.

**Prohibitions.** No extension MAY:

1. map integration output onto claims;
2. weaken or bypass a guard;
3. script the agent's reasoning, or name an expected outcome;
4. exist for one method only;
5. add a key that cites no E or G.

**Review gate.** Every change to the language, including an extension, first passes the method-language review gate ([review-gate.md](review-gate.md), criteria C1–C5), and the outcome is merged into this specification.

**Process.** An extension needs:

- a written proposal that names the conformance methods needing it;
- the maintainers' review;
- a new specification version.

No extension machinery is built until a second real method requires it.

## 6 Conformance

**A conforming kernel MUST implement:**

- §3, the static semantics;
- §1.2–§1.5, the claim and question states, stages and focus, and the agent envelope;
- G1–G10;
- an audit that re-checks G1–G9 on a stored case from its journal alone.

**The language is accepted when** two structurally different reference methods are expressible **without extension and without bending**. The only exceptions are the deferrals listed below:

- a migration method pair (discovery → target architecture): hub and parallel stages, records, curated catalogues, `uses`;
- a quality nonconformity investigation: a linear investigation, evidence from several people, decisions with approvals.

The conformance cases are fictional twins of them, alike in structure. Each is evaluated on a development set, which may be public, and on a held-out set, kept private so that it remains a blind test: acceptance is decided on the held-out set, against the evaluation framework's acceptance criteria. No guidance, and no content a conformance target serves, MAY state, hint at or resolve a planted conflict, gap or unknown; a run is invalid if one does. A recorded response MAY be one side of a planted conflict: its ordinary content is material, like a document's. Only content about the trap is forbidden.

**Type cull.** At conformance, any value type that neither reference method exercises is cut from the enumeration.

**Deferred** (named misfits, not failures):

- artefacts as `deliver` formats;
- conditional stages;
- promoting recurring discovered claims into expectations.

## A Rationale *(not normative)*

***A.1 Why this shape.** An expert's know-how has three parts. Structure is the stages and what each must establish. Judgement is the guidance. Knowledge is what the integrations serve: curated material packaged with a method is served, like any source, by a read-only system that the installation binds. The agent does every act of interpretation; the language never encodes one. One active stage keeps a long method followable. Since focus rule 2 stays within a method, focus reaches another method's stage only when the agent focuses it. The contract tier lets the agent capture more than the expert foresaw, without that turning into a hidden schema.*

***Why `item_of` and `for_each` exist.** Both duplicate judgement the agent could derive from guidance. They exist as static anchors, because only declared constraints can be verified: the engine refuses an element that no recorded response of the named integration holds, and checks that every item is covered. A construct that duplicates derivable judgement without anchoring a guard does not enter the language. This is the review gate's anchor exception. A member that depends on a parent (an item within an item) is constrained by guidance, not by a key: the agent cites the parent claim.*

***Why one integration kind.** Curated material packaged with a method is a read-only system, like any other source: the engine records what a target serves and resolves pointers into the record, so one mechanism carries every source, and the language fixes nothing about how material is organised (no listing, read form, evidence kind or event of its own). An assumed claim is the agent's declaration that it rests on no evidence about this case. The engine cannot tell such a default from evidence, so only the agent's label keeps the stamp's assumptions (G9) honest.*

***Why roles unify by name.** Roles are the case's, so a role that two methods declare is bound once. This can collide when independently authored methods join one case and use one name for different roles. The fix, if it is ever needed, is mapping roles at the join, through the extension contract (§5), not a change to the core.*

***Why an answer opens a turn.** A confirmation, a decline, an approval and a refusal are acts of a member on the case, like a message or a document. Each changes what the agent should do next: a confirmed stage is done and the focus moves on; a declined stage, or a refused call, means the work was not accepted. The agent responds to each act at once, as to any other, so no answer waits unseen for the next message. Its reason, when the member gives one, is the member's, recorded and attributed like any message.*

***A.2 Measured behaviours.** Evaluation, on realistic material that no method was written around, measures whether the agent:*

- uses what it has before asking;
- asks only what is missing, at once;
- raises a question where no evidence fills a gap, or where evidence disagrees, instead of choosing;
- cites what really supports a claim;
- gives each claim the right kind;
- calls a gap a gap;
- ends with the right value, where the material settles it;
- writes a faithful deliverable.

*In an early run, every guard held while the memo said "the later date was used" over the earlier one. The guards check the record; only evaluation catches that.*

***A.3 Foundations.***

- CMMN and GSM: the case file, discretionary items, milestone invalidation;
- workflow patterns: AND-join, interleaved parallel routing, soundness;
- blackboard and BDI agents: focus of attention, commitment;
- SHACL: open for capture, closed for completion;
- W3C PROV: derivation and attribution;
- truth maintenance (JTMS, ATMS): staleness, assumption labels;
- event sourcing: the journal;
- open records and refinement types;
- capabilities and MCP: scope, read versus act, approval of the exact call.
