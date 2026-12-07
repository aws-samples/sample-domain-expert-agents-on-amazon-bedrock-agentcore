# Guards

The engine checks ten guards, G1 to G10, on every action the agent or a member takes, from the case's record. Each
one checks something precise, and each one states what it does *not* check. The
[specification](../language/specification.md), §1.6, gives each in full.

| # | In plain words | Checks | Does not check |
|---|---|---|---|
| G1 | Cited evidence exists. | A cited message exists and is a member's; a quote occurs in its document as a whole passage (at least five words, or whole lines); a pointer resolves in a recorded result, and a fact's pointer holds the fact's value; a cited claim is citable. | that the evidence is relevant |
| G2 | Each claim rests on what its kind requires. | A fact has evidence; a judgement has reasons and evidence; nothing is established without evidence. | that the reasons are sound |
| G3 | A decision is established only from its decider's message. | A decision is established only from a message of a member bound to its deciding role at that moment, and records who. | the person's intent |
| G4 | A value meets its declared constraints. | `type`, `options` and `item_of`; every attribute of a record is established, assumed or absent; `for_each` covers every item. | that a pointed position means what it should |
| G5 | A question moves only through its states. | A question moves only open → answer proposed → closed, as its owning role or the confirmer allows. | that the answer answers it |
| G6 | A stage is done only when its confirmer has confirmed it. | A stage is done only when every expectation has a claim, none is stale, no question is open, every decision is a person's, and the confirming role has confirmed the stage since its last change. | completeness in the expert's sense |
| G7 | A change is traced, and staleness propagates. | A new value needs a closed question on it or a stated reason; staleness propagates along the evidence. | that the change is right |
| G8 | Every event is journaled, hash-chained. | The journal is a hash chain; a joined method's files are pinned by hash; a system's contracts are recorded with its version; any change after a delivery opens a new revision. | — |
| G9 | The engine writes the deliverable's stamp. | The stamp states the revision, the decisions verbatim with who took them, the recommendations awaiting a decision, the assumptions, the gaps, the changes made without a question. | that the body is faithful |
| G10 | An act runs only in scope, once approved. | A call reaches only the active stage's systems; an act runs only after a member of its approving role approves that exact request, checked against the system's published input schema before it is held; a refusal means it never runs; a changed request is a new call. | — |

## What the engine cannot check

Relevance, soundness, faithfulness, and whether the agent notices that two pieces of evidence disagree: these are
the agent's to do well, and no record can prove them. They are measured, on live runs, by the
[evaluation framework](../evaluation/framework.md), and never presented as checked.

## How the guards are checked

- **On every action**: the engine refuses, with every reason, any action that would break one. A refused action
  changes nothing; the agent sees the reasons and tries again or explains.
- **From the journal alone**: the audit re-checks G1–G9 over a stored case, so a record that was tampered with, or
  written by anything but the engine, is found.
- **In the tests**: every clause of every guard has a test that names it ([Testing](../testing.md)).
