# The big picture

workflow-kernel runs an expert's process with a language model and a small engine. The expert writes the process
down once, as a **method**. Each piece of work done under it is a **case**. An **agent**, a language model, does the
work with the people of the case, one stage at a time. The **engine** keeps the case's record and refuses anything
that would break one of its **guards**.

## The design in one sentence

**The agent decides *what*; the engine checks *that*.**

- The agent does all the interpretation: it reads documents, judges, asks the right person, writes the deliverable.
  Nothing in the method or the engine does that thinking for it.
- The engine holds what can be checked from the record alone: that cited evidence exists, that a decision came from the
  person entitled to make it, that a stage is done only when it is done, that a change ripples to what rests on it,
  and that every event is journaled. Each guard states what it checks and what it does not.
- What the engine cannot check (whether the evidence is relevant, the reasoning sound, the deliverable faithful) is
  measured by evaluation, on live runs: the engine does not check it.

## The parts

```mermaid no-run
flowchart LR
  M[Method<br/>the expert's process] --> C[Case<br/>one piece of work]
  C --> T[Agent turn<br/>a member acts, the agent responds]
  T --> G[Engine guards<br/>each action checked]
  G --> J[(Journal<br/>append-only, hash-chained)]
  J --> C
```

| Concept | In one line | More |
|---|---|---|
| Method | an expert's process: its roles, its stages, what each stage must establish, the systems it may call | [The method language](method-language.md) |
| Case | one piece of work under one or more methods, with its members, documents, claims and questions | [Cases and the journal](case-and-journal.md) |
| Agent turn | a member acts (a message, a document, an answer) and the agent responds with actions the engine checks | [Cases and the journal](case-and-journal.md#turns) |
| Guards | G1–G10: what the engine checks on every action, and what it does not | [Guards](guards.md) |
| Journal | the append-only, hash-chained log of every event; the case's state is a function of it | [Cases and the journal](case-and-journal.md#the-journal) |
| Integrations | the systems a stage may call: reads run at once, acts wait for a person's approval | [Integrations](integrations.md) |

Around that core, this repository ships a service host on Amazon Bedrock AgentCore Runtime, a terminal client, an
evaluation framework, and two fictional packs: the demo's, which a host serves by default
([Try the demo](../guides/try-the-demo.md)), and the dev pack, which the evaluation runs
([The world](../evaluation/the-world.md)). [Components](../architecture/components.md) shows how they fit:

```mermaid no-run
flowchart LR
  method[Method<br/>stages, roles, integrations] --> case[Case<br/>claims, questions, members]
  case --> turn[Agent turn<br/>the envelope, the actions]
  turn --> guards[Engine guards<br/>G1-G10 on every action]
  guards --> journal[(Journal<br/>append-only, hash-chained)]
  journal --> case
  client[Terminal client] -. one act per call .-> host[Service host<br/>on AgentCore Runtime]
  host --> turn
  evaluation[Evaluation<br/>simulated members, judge] --> turn
```

## Principles

- **No wiring of the agent's reasoning.** No key or mechanism may map an integration's output onto a claim, or name
  where a value comes from: the agent finds it, and the engine checks what it cites.
- **Minimum.** A construct exists only if a reference method of the conformance bar requires it (gate C3). Useful is
  not required; adding it later through the extension contract is cheap.
- **Abstractions over transports.** The language fixes what a call means (a read or an act, its approval, its record,
  what can cite it); whether a system is an in-process tool, an MCP server or a gateway target is the installation's
  concern.
- **Deferred, by decision**: deliverable artefacts, conditional stages, and promotion of discovered claims
  (specification §6). They re-enter only through the gate and a new specification version.

## Where the rules live

- The [specification](../language/specification.md) is the contract: every term on these pages has its exact definition
  there. These concept pages explain it in plain words and never override it.
- The [language review gate](../language/review-gate.md) guards the language: no new construct enters it unless it
  passes five criteria, the first being that the language transfers an expert's know-how and never pre-solves the
  agent's work.
- The [glossary](glossary.md) has every term in one line.
