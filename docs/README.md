# The docs

One page per topic. The [learning path](learning-path.md) gives a reading order for each kind of reader.

| Folder | Page | What it holds |
|---|---|---|
| `concepts/` | [Overview](concepts/overview.md) | the parts, the one rule that divides the work, the principles |
| | [The method language](concepts/method-language.md) | what an expert writes, on one running illustration |
| | [Cases and the journal](concepts/case-and-journal.md) | what a case holds, claim states, stages and focus, turns, the journal, the stamp |
| | [Guards](concepts/guards.md) | G1–G10 in plain words, and what the engine cannot check |
| | [Integrations](concepts/integrations.md) | reads and acts, contracts, recorded results, kinds of target |
| | [Glossary](concepts/glossary.md) | every term in one line |
| `language/` | [Specification](language/specification.md) | the method language: the contract everything conforms to |
| | [Review gate](language/review-gate.md) | the five criteria every change to the language passes |
| `architecture/` | [Components](architecture/components.md) | the packages, the import rules, the commands, the kernel's modules and ports, the layout, the decisions |
| | [Request flow](architecture/request-flow.md) | one member act, from the client to the journal and back |
| | [Deployment architecture](architecture/deployment.md) | the AWS resources, the identity model, what the app defines, the data kept |
| | [Security](architecture/security.md) | the threat model, and the checks a deployment must pass |
| | [Threat model](architecture/threat-model.md) | for a security review: assets, actors, trust boundaries, each threat with what checks it and what remains |
| | [The host](architecture/host.md) | the service host's design, section by section |
| | [State and memory](architecture/state-and-memory.md) | why the kernel keeps its own case and journal, not a framework's checkpointer or memory |
| `guides/` | [Try the demo](guides/try-the-demo.md) | the demo's case, with two people, on a deployment |
| | [Deploy](guides/deploy.md) | the operator's guide: first deploy, verification, users, settings, cost, hardening, clean-up |
| | [Author a method](guides/author-a-method.md) | from an expert's process to a valid method folder |
| | [Bind a system](guides/bind-a-system.md) | packaged material, a pack's fixture, a real target |
| `evaluation/` | [Primer](evaluation/primer.md) | why evaluate, what is measured, the loop, acceptance |
| | [The world](evaluation/the-world.md), [Packs](evaluation/packs.md), [Development and held-out sets](evaluation/dev-and-held-out.md) | the fictional world, what a world brings, the two kinds of set |
| | [Traps and scoring](evaluation/traps-and-scoring.md), [The judge](evaluation/the-judge.md) | how a run is scored, and where a judge decides |
| | [Running a batch](evaluation/running-a-batch.md), [Integrity](evaluation/integrity.md) | a first batch step by step; how the labels were made |
| | [Results](evaluation/results.md) | the latest results: the engine, the agent on the held-out batch, the judge's calibration |
| | [Framework](evaluation/framework.md) | the evaluation framework itself: the reference behind every page above |
| `development/` | [How this is developed](development/how-this-is-developed.md) | the practice, the checks, how it is tested and accepted, the roles, and how to set it up |
| | [Engineering notes](development/engineering-notes.md) | facts about external systems that hold whatever the design |
| `testing.md` | [Testing](testing.md) | each test layer, what it catches and costs, and the CI workflows |
| `limitations.md` | [Known limitations](limitations.md) | what the sample does not do yet, the base image's open findings among them |

Two design decisions have pages of their own: the pack contract is the framework's
[packs section](evaluation/framework.md#10-packs), and the register's rules are the dev pack's
[register schema](../eval/packs/synthetic/docs/register-schema.md).
