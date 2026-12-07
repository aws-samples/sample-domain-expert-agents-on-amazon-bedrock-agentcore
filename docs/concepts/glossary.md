# Glossary

Each term in one line, with where it is explained. The [specification](../language/specification.md) holds every exact
definition; the dev pack's own world has [its glossary](../../eval/packs/synthetic/docs/synthetic-method.md#1-the-world).

| Term | Meaning | More |
|---|---|---|
| act (integration) | an operation that changes something outside the case; it runs only once approved | [Integrations](integrations.md#reads-and-acts) |
| act (member) | one person's action on a case: a message, a document brought, an answer, a binding | [Cases](case-and-journal.md#turns) |
| agent | the language model that does the work's interpretation, one turn at a time | [Overview](overview.md) |
| AgentCore Runtime | the Amazon Bedrock service that hosts the service host's container | [Deployment architecture](../architecture/deployment.md) |
| approval, refusal | a member's answer to a held call: it runs, or it never does | [Integrations](integrations.md#reads-and-acts) |
| assumed | a claim's state: it rests on no evidence about this case, and the stamp says so | [Cases](case-and-journal.md#evidence-and-claim-states) |
| audit | the re-check of G1–G9 over a stored case, from its journal alone | [Cases](case-and-journal.md#the-journal) |
| calibration set | the labelled judge requests each judge task is calibrated on before a batch's runs | [The judge](../evaluation/the-judge.md) |
| case | one piece of work under one or more methods | [Cases](case-and-journal.md) |
| case admin | the member who opened the case; they join methods and bind members | [Cases](case-and-journal.md#what-a-case-holds) |
| claim | a recorded statement about the work: a fact, a judgement or a decision | [Cases](case-and-journal.md#what-a-case-holds) |
| confirm, decline | a member's answer to a presented stage: done, or not yet | [Cases](case-and-journal.md#stages-and-focus) |
| contract | a system's published description and input and output schemas, per operation | [Integrations](integrations.md#scope-and-contracts) |
| decision | a claim that is a person's choice, established only from that person's message | [Method language](method-language.md#the-parts-one-by-one) |
| deliverable | what a method delivers; the agent writes it, the engine stamps it | [Cases](case-and-journal.md#the-deliverable-and-its-stamp) |
| demo pack | the demo's pack, at the repository's root: the one a host serves by default, and the evaluation never runs | [Try the demo](../guides/try-the-demo.md) |
| dev pack | the fictional pack this repository ships for development and the evaluation | [Packs](../evaluation/packs.md) |
| development set | a pack's public set of one case's material, with its register; never a blind test | [How it is tested](../development/how-this-is-developed.md#how-it-is-tested-and-accepted) |
| envelope | exactly what the engine gives the agent in a turn (E1–E6) | [Cases](case-and-journal.md#turns) |
| evidence | what a claim rests on: a message, a quote, a pointer or another claim | [Cases](case-and-journal.md#evidence-and-claim-states) |
| expectation | a claim a stage must establish, as its method declares it | [Method language](method-language.md#the-parts-one-by-one) |
| fact | a claim about what is true of the case, resting on evidence | [Method language](method-language.md#the-parts-one-by-one) |
| fixture | a pack's deterministic, in-process system, loaded by its pinned hash | [Integrations](integrations.md#kinds-of-target) |
| focus | which stage is active; at most one at a time | [Cases](case-and-journal.md#stages-and-focus) |
| guard | one of G1–G10: what the engine checks on every action | [Guards](guards.md) |
| held call | an act waiting for its approving role's answer | [Integrations](integrations.md#reads-and-acts) |
| held-out set | a pack's private set, kept unseen so that it stays a blind test; acceptance rests on it | [How it is tested](../development/how-this-is-developed.md#how-it-is-tested-and-accepted) |
| integration | a system a method may call, with its read and act operations | [Integrations](integrations.md) |
| journal | the append-only, hash-chained log of every event of a case | [Cases](case-and-journal.md#the-journal) |
| judgement | a claim that is a view formed with reasons, resting on reasons and evidence | [Method language](method-language.md#the-parts-one-by-one) |
| member | who a case knows a person as, by a member id, bound to one or more of its roles | [Cases](case-and-journal.md#what-a-case-holds) |
| method | an expert's process, written in the method language | [Method language](method-language.md) |
| pack | a world's input to the evaluation: methods, systems, sets, the judge's guidance | [Packs](../evaluation/framework.md#10-packs) |
| packaged material | data shipped inside a method folder, served read only | [Integrations](integrations.md#kinds-of-target) |
| person | a human taking part in a case; signs in as a pool user and is known to cases as a member | [Deployment architecture](../architecture/deployment.md#the-identity-model) |
| pointer | evidence naming a value in a recorded integration result | [Integrations](integrations.md#recorded-results-and-pointers) |
| pool user | a person's sign-in, in the deployment's Amazon Cognito user pool | [Deploy](../guides/deploy.md#users) |
| question | something the agent cannot yet establish, owned by a role | [Cases](case-and-journal.md#evidence-and-claim-states) |
| quote | evidence naming a passage of a document | [Cases](case-and-journal.md#evidence-and-claim-states) |
| register | a set's answer key: its planted traps and their correct handling | [Evaluation framework](../evaluation/framework.md) |
| review gate | the five criteria every change to the language passes | [Language review gate](../language/review-gate.md) |
| role | a part people play in a case; `user` always exists | [Method language](method-language.md#the-parts-one-by-one) |
| service host | the kernel as a service on AgentCore Runtime, one member act per call | [Request flow](../architecture/request-flow.md) |
| stage | a step of a method, with a goal and the claims it must establish | [Method language](method-language.md#the-parts-one-by-one) |
| stale | a claim, or a done stage, whose ground has changed; it counts for nothing until re-established | [Cases](case-and-journal.md#evidence-and-claim-states) |
| stamp | the engine's statement of what a deliverable rests on (G9) | [Cases](case-and-journal.md#the-deliverable-and-its-stamp) |
| turn | the agent's response to one member act | [Cases](case-and-journal.md#turns) |
