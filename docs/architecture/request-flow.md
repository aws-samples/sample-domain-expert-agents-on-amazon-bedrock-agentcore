# Request flow

One member act, from the terminal client to the journal and back. The [host design](host.md) is the full
account; the [concepts](../concepts/case-and-journal.md) explain the terms.

```mermaid no-run
sequenceDiagram
  participant C as Terminal client
  participant R as AgentCore Runtime
  participant H as Service host
  participant D as DynamoDB and S3
  participant B as Amazon Bedrock
  C->>R: POST /invocations, Bearer access token, one act {"act": "post", "case": …}
  R->>R: JWT authorizer: the pool's issuer, its client, an access token
  R->>H: the request, in the session's microVM
  H->>H: verify the token again (signature, issuer, client, expiry)
  H->>D: map the token's sub to a member id (directory table)
  H->>D: take the case's lock, then load and audit its journal
  H->>H: replay the case's recorded calls into its fixtures
  H->>D: append the act (one conditional write per event)
  loop each agent step, within the act's cap
    H->>B: ConverseStream: the envelope (map, active stage, state, actions)
    B-->>H: text deltas and tool calls
    H-->>C: text events, as written
    H->>H: check each action against the guards
    H->>D: append each accepted event
  end
  H-->>C: done: the answer, the new events, each stage's state, the turn's usage
  H->>D: release the case's lock
```

## What each step holds

- **Two checks of the token.** AgentCore Runtime's authorizer admits only an access token of the pool's one client;
  the host verifies the same token again itself, before it touches any case. A pool user with no directory item is
  refused. A member not bound in the case is refused by the case.
- **The case comes from the act, never the session.** Each act names its case; the runtime pins a session to the
  user who first used it, so each member reaches a case through a session of their own.
- **One writer per case.** The case's lock serialises every writer, deployed or local; a lease frees it if a host
  dies mid-act.
- **The journal first.** Every accepted event is appended, as its own conditional write, before the next step; an
  act cut off (its cap, a disconnect) leaves every committed event whole.
- **Streaming.** An act that opens the agent's turn answers as server-sent events: the agent's text as the model
  writes it, each step's end, keep-alives, and exactly one `done` or `error`. Every other act answers JSON.
- **The turn.** The agent's steps run on LangChain's `create_agent`. Each model call is sent the envelope rendered
  for it; each tool call goes to the engine with its arguments as sent, one at a time, in reply order. A throttle is
  retried up to four times, waiting 1, 2, 4 and 8 s, and never once text has gone out.
- **Caps.** At most 20 model steps a turn, 16,384 output tokens a step, and 12 minutes an act.
