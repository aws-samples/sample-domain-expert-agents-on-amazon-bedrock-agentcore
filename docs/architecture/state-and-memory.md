# State and memory

Why the kernel keeps its own case and journal, instead of an agent framework's short-term memory and state: LangGraph's
checkpointer and state, or Amazon Bedrock AgentCore Memory.

## The answer

- **They overlap on one need: picking up later.** A case is worked over weeks, by several people, from any host. The
  journal already meets that need: any host folds a case's journal into the case and goes on
  ([Cases and the journal](../concepts/case-and-journal.md)).
- **Everything else the case and journal do is either a property of the record or the method's own logic.**
  - The record's properties are these: append-only, hash-chained, one writer per case, a conditional append, kept
    for as long as the deployment keeps it, audited from the journal alone, and replayed to the same hash. No
    checkpointer provides them.
  - The method's own logic is roles bound over time, evidence and staleness, questions, stages, held calls and the
    stamp. No framework provides it.
- **The agent's short-term memory is one turn.** Each step of a turn gives the agent an envelope rendered from the
  case as it then stands (§1.5). No conversation history is carried from one turn to the next: what the agent needs
  of earlier turns is in the case.

Checked on 2026-12-02 against langgraph 1.2.25 (with langgraph-checkpoint 4.3.2), langchain 1.5.2 and
langgraph-checkpoint-aws 1.3.0, and their public documentation. The behaviours below marked *observed* come from short
offline runs of `create_agent` with a scripted model, on those versions.

## The requirements

Abbreviations: [Checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers) (CK),
[Short-term memory](https://docs.langchain.com/oss/python/langchain/short-term-memory) (STM). A source path such as
`unified_repository.py:367` is in langgraph-checkpoint-aws 1.3.0, under `langgraph_checkpoint_aws/checkpoint/dynamodb/`.

| Requirement (clause) | What a checkpointer and state provide | Verdict |
|---|---|---|
| **Append-only**: the journal is the append-only log of every event (§1.1) | A saver must implement `delete_thread` ("All are required", CK). `update_state` "creates a new checkpoint that branches" ([time travel](https://docs.langchain.com/oss/python/langgraph/use-time-travel)). *Observed*: `update_state` replaced a member's message on the head, and `delete_thread` emptied the thread | not met |
| **A hash chain** (G8) | Checkpoints link by a parent id. A checkpoint's id is a time-based uuid6 and its `ts` the wall clock (`langgraph/checkpoint/base/__init__.py:868`, `:883`). *Observed*: the same scripted turn stored different bytes on each run | not met, and a hash added by a custom saver would not reproduce |
| **One writer per case**: the case's lock, with the conditional append behind it ([the host's design, 8](host.md#part-8)) | CK says nothing of concurrent writers on one thread; queuing or rejecting a second run is "not available in the LangGraph open source framework" ([double texting](https://docs.langchain.com/langsmith/double-texting)). *Observed*: two simultaneous runs on one thread both committed, the thread forked, and one member's act was left off the head, with no error | not met |
| **A conditional, gap-free append**: a put on `attribute_not_exists` of the next sequence number ([the host's design, 5](host.md#part-5)) | DynamoDBSaver writes a checkpoint with `put_item` and no condition (`unified_repository.py:367`), so the last writer wins; a failed condition on a write is silently ignored (`:747-750`). AgentCore Memory's [CreateEvent](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_CreateEvent.html) has a `clientToken` for idempotency and no condition | not met |
| **Kept**: append-only, with point-in-time recovery and a KMS key; the host rolls nothing back ([the host's design, 5](host.md#part-5)) | DynamoDBSaver: no expiry unless `ttl_seconds` is set. AgentCore Memory: an event expiry is required, and "expired events cannot be recovered" ([create a memory](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/memory-create-a-memory-store.html)); AWS's pages state its limit differently: up to 365 days ([quotas](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/bedrock-agentcore-limits.html)), 3 to 365 ([create a memory](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/memory-create-a-memory-store.html)), 7 to 3650 ([CreateMemory](https://docs.aws.amazon.com/bedrock-agentcore-control/latest/APIReference/API_CreateMemory.html)); expiry cannot be switched off, and no point-in-time recovery is documented | DynamoDBSaver: met by configuration. AgentCore Memory: not met, since the chain's first events expire |
| **One case, several members, over weeks** (§1.1); the session never names the case ([the host's design, 1](host.md#part-1)) | `thread_id` is "the primary key" (CK), so it could hold a case id; short-term memory is "within a single thread or conversation" (STM). Members, and roles bound over time (G3), are not a framework concept | the key: met. Members and roles: the kernel's |
| **An audit of a stored case from its journal alone** (§6) | History is kept per super-step, and `create_agent` sends each tool call of a reply as its own task in one super-step (`langchain/agents/factory.py:2032`), so one reply's effects share a step. The content is serialized framework objects | not met: the audit is the kernel's either way |
| **Replay reproduces the journal hash** (framework §2) | "Replay re-executes nodes… LLM calls, API requests, and interrupts fire again and may return different results" ([time travel](https://docs.langchain.com/oss/python/langgraph/use-time-travel)) | not met: a different idea of replay |
| **Documents with the record, versioned**: a stored case is its journal alone, with large lines in S3 under their hash | Documents would sit in checkpoint blobs; DynamoDBSaver moves a blob over 350 KB to S3 when configured. A [store](https://docs.langchain.com/oss/python/langgraph/stores) put is "Store or overwrite", with no versions | met only with versioning of the kernel's own |
| **Staleness, computed along the evidence** (§1.2) | Reducers merge writes; nothing derives a claim's state from what it cites | the kernel's |
| **Pick up later**: a case resumes on any host; an act cut off leaves every committed event whole | "the thread can be resumed at any time" (STM). Resuming within a turn runs the node again: "Side effects before the pause run again", at least once ([durable execution](https://docs.langchain.com/oss/python/langgraph/functional-api#determinism)), where the client never sends an act twice ([the host's design, 7](host.md#part-7)) and an integration act runs only after its approval (G10) | met by both; a resume within a turn is not wanted |
| **Size per case** | A checkpoint is "a snapshot of the graph state saved at each super-step" (CK), so a case kept as state is written again at every step, unless a durability mode or a delta channel (in beta) reduces it. The journal adds each event once: the dev pack's ten published runs hold 95–141 KB per case, 102–182 events in 15–28 turns (each member's message and each document brought), in their journals under `eval/packs/synthetic/scoring/development/calibration/runs/` | possible with tuning; the journal writes each event once |
| **Approvals**: an act runs only after a member of its approving role approves that exact request; a changed request is a new call; the answer opens the next turn (G10) | Human-in-the-loop needs a checkpointer, and its decisions are approve, edit, reject and respond, resumed with `Command(resume=…)` ([human in the loop](https://docs.langchain.com/oss/python/langchain/human-in-the-loop)). *Observed*: the resume names no approver; `edit` ran a changed request; a new message while the approval was pending dropped it, and a later approval then ran nothing, with no error | not met: an approval by a bound role, across turns, is the kernel's |

## What overlaps, and how the kernel uses each construct

The kernel's turn has the three parts an agent framework offers, each used for what it is for:

- **State for the turn.** The turn's own messages and tool results, held for the turn only. What matters of them is
  journaled as events of the case; the rest ends with the turn. This is what LangChain calls the agent's state,
  short-term memory scoped to one run, and it needs no checkpointer.
- **A handle to the case.** The tools act on the case through the engine that the turn is given. In LangChain's terms
  this is runtime context: "static information like user id, db connections… for an agent invocation"
  ([runtime](https://docs.langchain.com/oss/python/langchain/runtime)), read by a tool and by middleware.
- **A view for each model call.** Before each model call, the envelope is rendered from the case as it then stands:
  the map, the active stage, the state and the actions (§1.5). In LangChain's terms this is middleware that changes
  what the model sees for one call without changing what is saved
  ([context engineering](https://docs.langchain.com/oss/python/langchain/context-engineering)).

Picking up later is the journal's: a host folds the case from it before every act, on whichever host and in whichever
session the act arrives. A turn built on a framework's agent loop keeps the same division, with no checkpointer: the
case stays in the journal, and the framework holds the turn.

## Options considered

- **The case as the framework's state, with a checkpointer, and the journal beside it.**
  - Two records with no write across both, so a crash between them leaves them disagreeing. The checkpoint becomes a
    cache that the audit folds from the journal anyway.
  - The checkpoint grows with every step, and the model never reads it whole (§1.5).
  - *Observed*: the second tool call of a reply did not see the first call's update to state, even with one call at a
    time. The kernel applies a reply's calls in order, each on the case as the one before left it.
  - It would win if the specification dropped the case as a function of its journal, the journal-only audit and the
    replay hash; if a saver offered conditional, single-writer puts; and if the order of effects within a reply
    stopped mattering.
- **The journal as a custom checkpoint saver.**
  - A saver receives the framework's checkpoints and channel writes, not the case's events, and it needs the case held
    as state, so it shares the option above's ordering behaviour.
  - It must store time-based ids and wall-clock timestamps, where the kernel's core reads no clock and its replay
    reproduces the hash.
  - It must implement `delete_thread`, part of the saver contract (CK), against an append-only record.
  - Its gains, resuming within a turn and branching history, are not requirements, and branching contradicts an
    append-only record.
  - It would win if ids and timestamps could be supplied, a saver could make a conditional append, a delta format left
    beta with a stable layout, and resuming within a turn became a written requirement, with every integration call
    wrapped as an idempotent task.
- **The framework's human-in-the-loop for approvals.** It would fit if an approval came from the same person, within
  the same turn, with edits to the request allowed: the opposite of G10.
