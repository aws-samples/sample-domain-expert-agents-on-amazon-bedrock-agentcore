# Bind a system

A method names abstract systems; an installation binds each one to a callable target. This guide shows the three
kinds of target and how the host and the evaluation bind them. [Integrations](../concepts/integrations.md) introduces
reads, acts, contracts and pointers; [the host's design, 6](../architecture/host.md#part-6) is the host's account.

## One binding path

The evaluation and the service host bind systems the same way, through a **pack** and one of its **sets**
(`workflow_kernel.packs`):

- the pack's index (`index.yaml`) pins every part: each method by its freeze hash, each fixture's specification and
  code by SHA-256;
- the set's manifest (`pack.yaml`) names the data each system serves, the packaged material of each method, and each
  system's contract file with its SHA-256;
- the loader refuses a pack or a set when any part is missing or does not match its pin, and the host then stops before
  it serves.

The host reads the pack's root from `WORKFLOW_KERNEL_PACK`, the set's root from `WORKFLOW_KERNEL_SET`, and refuses
methods (`WORKFLOW_KERNEL_METHODS`) other than the pack's ([Settings](deploy.md#settings)).

## Packaged material

Read-only data shipped in a method's folder. The set's manifest maps the system's name to the file:

```yaml no-run
packaged: {catalogue: purchase/knowledge/catalogue.yaml}
```

A generic target serves it with `get` and `outline`, its contract written once with the tool. Its version is the
file's hash. Nothing is replayed: it never changes.

## A pack's fixture

A deterministic, in-process system that the pack's own code provides, for the evaluation and for a demo deployment.

- **Its specification and code** sit in the pack's `systems/` folder, and the index pins both:

  ```yaml no-run
  systems:
    orders: {spec: systems/orders-fixture.md, code: systems/orders.py}
  ```

- **Its code** provides `fixture(data, contracts)`, which returns a target with `name`, `version`, `operations()`,
  `contracts()` and `call(operation, request)`. It may import only the standard library (the boundary check), and it
  is loaded only as the exact bytes the index pins: a missing or mismatched pin refuses it before any of its code
  runs.
- **Its data and contract** come from the set: `systems: {orders: orders-data.yaml}` and
  `contracts: {orders: {file: ../orders-contract.json, sha256: …}}` in the set's `pack.yaml`. The contract gives each
  operation's description and input and output schemas, which the agent sees unchanged.
- **Its responses depend only on its data and the calls made to it.** An act it serves sees only approved calls: the
  approval is the engine's (G10), never the fixture's.

Because a fixture holds its state in memory, the host rebuilds it before every act: it replays the case's recorded
calls into it, in journal order, and checks each response against the record. A response that differs, or a recorded
call to a fixture the host does not bind, refuses the act. The journal, not a process, holds the state across acts,
sessions and microVMs.

A demo deployment therefore runs fictional in-process systems: the demo pack's two fixtures, over its set's data.

## A real target

A live system, holding its own state. The language and the engine need nothing different: a real target is called,
recorded and cited like any other, and it is never replayed. The host does not bind real targets yet; a real
deployment binds them later, for example through Amazon Bedrock AgentCore Gateway
([Known limitations](../limitations.md)). The method that calls it does not change.
