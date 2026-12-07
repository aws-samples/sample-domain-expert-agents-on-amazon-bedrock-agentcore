# Integrations

An **integration** is a system a method may call: a catalogue to look things up in, an order system to place orders
with. A method names each one, with its operations, and each stage lists the integrations it may use. The
[specification](../language/specification.md), §2.2 and G10, defines them.

## Reads and acts

```yaml no-run
integrations:
  catalogue: {system: catalogue, read: [get]}
  orders: {system: orders, act: [place], approve: budget_holder}
```

- A **read** runs at once. Its request and response are recorded as an **integration result**, which evidence can
  point into.
- An **act** changes something outside the case, so it never runs on the agent's word alone. The call is **held**,
  exactly as the agent made it, until a member of its approving role answers. An **approval** runs that same request;
  a **refusal** means it never runs. Asking again, or changing the request, makes a new call. A member answers with
  `/approve <call>` or `/refuse <call> [reason]` in the client: never by saying "yes".

## Scope and contracts

- A stage can call only the integrations it lists (E5). The list is a boundary the engine checks, never a hint
  where to look.
- Each system publishes a **contract** per operation: its description and its input and output schemas. The agent
  sees it unchanged in its envelope, and the engine checks each request against the input schema before running or
  holding it. A request that does not fit is refused with the reason, never repaired.

## Recorded results and pointers

Every call is recorded with its request, its response and the system's name and version. A claim's **pointer**
names a recorded result and a path into it. Evidence points into the record, not into the live system, so a
later change of system, or of its data, leaves what is already cited as it was recorded.

## Kinds of target

- **Packaged material**: data shipped inside a method folder (a list, a table), served read only by a generic target.
  Its version is the hash of its file.
- **A pack's fixture**: a deterministic, in-process system that a pack's own code provides, loaded only by its pinned
  hash, over a set's data. The evaluation and a demo deployment use these. A fixture's state follows from its data
  and the calls made to it, so the service host rebuilds it before every act by replaying the case's recorded calls.
- **A real target**: a live system, bound later, for example through AgentCore Gateway. It holds its own state and is
  never replayed.

[Bind a system](../guides/bind-a-system.md) shows how a host binds each kind;
[the host's design, 6](../architecture/host.md#part-6) describes the host's one binding path.
