# Learning path

Where to start, by what you came for. The times are rough reading times, for a reader new to the project; doing what
a page describes (a deploy, a demo case, a batch) takes longer, and each page says how long. Each path assumes the
ones before it only where it says so.

## A visitor: what is this? (5 minutes)

1. The [README](../README.md): what it is for, how it works, and the demo's example with what the engine refuses.
2. [Overview](concepts/overview.md): the parts and the one rule that divides the work between the agent and the
   engine.

## An evaluator or architect: should we use it? (1 hour)

1. [Overview](concepts/overview.md), then [The method language](concepts/method-language.md): what an expert writes.
2. [Guards](concepts/guards.md): what the engine checks on every action, and what it cannot check.
3. [Components](architecture/components.md) and [Request flow](architecture/request-flow.md): how the parts fit and
   what one act does.
4. [Deployment architecture](architecture/deployment.md) and [Security](architecture/security.md): the AWS resources,
   the identity model and the threat model.
5. The README's [Before production](../README.md#before-production) and the
   [Known limitations](limitations.md).

## A method author: writing a method (half a day)

1. [The method language](concepts/method-language.md) and [Cases and the journal](concepts/case-and-journal.md).
2. [Author a method](guides/author-a-method.md): from the process to a valid method folder.
3. [Integrations](concepts/integrations.md), for any method that reads or acts on a system.
4. The [specification](language/specification.md), §2 (syntax) and §3 (static semantics), as the reference while writing.
5. [Try the demo](guides/try-the-demo.md), to see a method worked with people, if a deployment exists.

## An operator: deploying it (2 hours to read; the first deploy itself, about an hour more)

1. [Deploy](guides/deploy.md), from its first deploy to its verification: the steps in order, each command, and the
   answer each check expects.
2. [Deployment architecture](architecture/deployment.md) and [Security](architecture/security.md): what the stacks
   create, the identity model, and what each check holds.
3. [Try the demo](guides/try-the-demo.md): the demo's case, with two people, to see the deployment work end to
   end.
4. Deploy's [Users](guides/deploy.md#users), [Cost](guides/deploy.md#cost) and
   [Cleaning up](guides/deploy.md#cleaning-up), and the README's [Before production](../README.md#before-production).
5. [Bind a system](guides/bind-a-system.md), for what a deployment's systems are and what binding a real one needs.

## A contributor: changing it (1 day)

1. [CONTRIBUTING.md](../CONTRIBUTING.md): the short path, how to propose a change, and every check with its
   command.
2. [How this is developed](development/how-this-is-developed.md), its first sections: specification first, clause
   tests, the checks.
3. [Testing](testing.md): each test layer and the CI workflows.
4. [Components](architecture/components.md): the import rules, the kernel's modules, its ports and the layout.
5. The [specification](language/specification.md) in full, and the [review gate](language/review-gate.md) for any
   change to the language.
6. [The host](architecture/host.md) and the [engineering notes](development/engineering-notes.md), before changing
   the host.

## A maintainer: building this way with a team (2 hours)

1. [How this is developed](development/how-this-is-developed.md): each practice and why it exists, the checks every
   change passes, the roles, and how to set up the multi-session work that carries them.
2. [Testing](testing.md) and [CONTRIBUTING.md](../CONTRIBUTING.md): the test layers, the CI workflows, and every
   check with its command.
3. [Development and held-out sets](evaluation/dev-and-held-out.md) and [Integrity](evaluation/integrity.md): what
   stays sealed, and how labels are kept honest.

## Someone running the evaluation: measuring the agent (half a day)

1. [The evaluation primer](evaluation/primer.md): why evaluate, what is measured, the loop and the idea of acceptance.
2. [The world](evaluation/the-world.md): the fictional world the development set is written in.
3. [Packs](evaluation/packs.md), then [Development and held-out sets](evaluation/dev-and-held-out.md): what a world
   brings, and what each kind of set may back.
4. [Traps and scoring](evaluation/traps-and-scoring.md), then [The judge](evaluation/the-judge.md): how a run is
   scored against its answer key, and where a judge decides.
5. [Running a batch](evaluation/running-a-batch.md): the command, the models, the time and the cost, for a first
   batch of the development set.
6. [Integrity](evaluation/integrity.md): how the labels were made and validated, and how to use them safely.

The [evaluation framework](evaluation/framework.md) is the reference behind every page.

## A researcher: how it is measured (half a day)

1. [Overview](concepts/overview.md) and [Guards](concepts/guards.md): what is checked, and what is left to
   measurement.
2. The [evaluation primer](evaluation/primer.md) and the pages beside it, then the
   [evaluation framework](evaluation/framework.md) itself: packs and sets, the validity gates, scoring,
   repeatability and acceptance.
3. [How it is tested and accepted](development/how-this-is-developed.md#how-it-is-tested-and-accepted): the
   development set, which anyone can run, and the held-out sets, which stay private.
4. The specification's rationale ([§A](language/specification.md#a-rationale-not-normative)).
