# Security

The threat model in short, and the checks that hold it. This is sample code: [Before production](../../README.md#before-production)
lists what a real deployment adds. To report a security issue, see [SECURITY.md](../../SECURITY.md).
The full model, for a security review, is the [Threat model](threat-model.md).

## What is at stake

- **The cases**: members' messages, documents, the agent's replies, every claim and decision.
- **The record's integrity**: that a decision comes only from its decider's message, that cited evidence exists, that every event is journaled.
- **The account**: the model it pays for, its stores, its key.

## Threats, and what checks or refuses each

| Threat | What checks or refuses it |
|---|---|
| A caller with no token, or a token of another pool or client | the runtime's JWT authorizer denies it; the host verifies every token again itself and refuses before touching a case |
| A valid pool user acting on a case they are not part of | the case refuses: only its admin and members bound to a role may act |
| A member acting as another | no act names its member: the acting member is always the verified token's |
| A compromised host remapping people | the directory is read only to the host; only the provisioning tool writes it |
| The agent deciding for a person, or approving its own act | G3: a decision only from the person's message; G10: an act runs only after a member of its approving role approves that exact request |
| A tampered or partial record | the journal is a hash chain; a case's journal is audited before any act on it; every event is its own conditional write |
| Text from a model or a member driving a terminal | the client shows every relayed string as inert text: control characters escaped, never read as markup |
| A container's error revealing its cause | the platform answers a container's error with its own 424; a streamed fault is a typed error with a fixed reason; the cause stays in the log |
| Content leaking into logs | the host logs event metadata only: kinds, sequence numbers, ids and durations, never content, model text or tokens |
| Secrets in the repository or the image | the host reaches models and stores with the execution role, and the workflows reach AWS through GitHub OIDC, so no credential is configured in a file; the scrub check scans the tree for account details |
| A wide listener | the host binds `127.0.0.1` unless the container image sets `0.0.0.0` inside the container |

## The checks a deployment must pass

Before anything else is claimed, in this order ([Verification](../guides/deploy.md#verification-before-anything-else-is-claimed)):

1. An invoke with no token is denied by the runtime.
2. A token from another pool, or another client of this pool, is denied.
3. A valid pool user who is not bound in the case is refused by the host.
4. Only then, a bound member's act succeeds.

Then the execution role's policy and every resource policy are checked against what the app defines, and every
check runs again after any change to a policy.
