# Cases and the journal

A **case** is one piece of work under one or more [methods](method-language.md). This page says what a case holds,
how it moves, and how its record keeps it honest. The [specification](../language/specification.md), §1.1 to §1.5, defines
each part exactly.

## What a case holds

- **Members**: the people of the case, each bound to one or more of its roles. Whoever opens a case is its **case
  admin**, who joins methods and binds the others, until they hand the case over.
- **Documents**: material a member brings, stored, versioned and quotable.
- **Messages**: what members say, and the agent's replies.
- **Claims**: recorded statements about the work, each a fact, a judgement or a decision, with its value, its
  evidence, its stage and its state.
- **Questions**: what the agent cannot yet establish, raised in a stage and owned by a role.
- **Integration results**: each call to a system, its request and response recorded with the system's version.
- **Deliverables**: the revisions of what the method delivers, each with the engine's stamp.

## Evidence and claim states

A claim's evidence points to one of: a member's message, a passage of a document (a **quote**), a value in a
recorded integration result (a **pointer**), or another claim. Evidence points into the case's record, not into a
live system, so a later change in a system leaves what is already cited as it was recorded.

A claim is in one state at a time:

| State | Means |
|---|---|
| established | it rests on evidence of its kind |
| recommended | a decision the agent proposes, not yet taken |
| assumed | it rests on no evidence about this case, by the agent's declaration, and the stamp says so |
| absent | an evidenced gap: there is none (`none`), or it cannot be established (`unknown`) |
| retracted | withdrawn, with a reason |

A claim is **stale** when anything it rests on has changed: a quoted passage gone from the document's latest
version, a cited claim re-established. A stale claim counts for nothing and cannot be cited until it is re-established.

A **question** moves from open, through an answer proposed, to closed. A message from a member of its owning role
closes it; other material only lets the agent propose an answer, which that role, or the stage's confirmer, ratifies.

## Stages and focus

One stage of a case is **active** at a time. A stage is waiting (a stage it comes after is not done), open, active,
done (its confirmer has confirmed its claims) or stale (it was done, and one of its claims went stale). New claims
and questions are made only in the active stage. When the agent completes a stage, it **presents** it to its
confirming role; a member of that role confirms or declines.

## Turns

A **turn** is the agent's response to one act of a member: a message, a document brought, or an answer (a
confirmation or a decline of a presented stage, an approval or a refusal of a held call). The member who acted is
the **speaker**. In the turn the agent receives the **envelope**, exactly what the engine gives it (E1–E6 of the
specification): the method's map, the active stage in full, the case's state, the actions it may take, the scope of
its calls, and a turn-end check. Each action is refused, with every reason, if it would break a
[guard](guards.md). Refused actions change nothing.

## The journal

Every event of a case is appended to its **journal**: methods joined, members bound, messages, documents, calls,
claim and question transitions, confirmations and declines, approvals and refusals, focus changes, deliveries. Each
line is hashed with the one before it, so the journal is a hash chain: a changed or removed event breaks the chain,
and the audit finds the break.

The case's state is a function of its journal alone. So:

- a case resumes anywhere: a fresh process loads the journal and folds it into the same state;
- an **audit** re-checks the guards G1–G9 from the journal alone (`workflow-kernel audit`, and the service host
  before every act on a case it loads);
- a run replays: the recorded outside inputs and model outputs reproduce the journal's hash.

[State and memory](../architecture/state-and-memory.md) says why this is the kernel's own record, not a framework's
checkpointer.

## The deliverable and its stamp

When a method is done, the agent writes its deliverable. The engine stamps each revision with what it rests on: the
decisions it contains, verbatim, with who decided; the recommendations still awaiting a decision; the assumptions
left; the gaps; the changes made without a question. The stamp is computed from the record, never from the body.
