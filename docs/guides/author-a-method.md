# Author a method

How an expert writes down a process as a method, checks it, and gets it run. The language itself is introduced in
[The method language](../concepts/method-language.md); its exact rules are the [specification](../language/specification.md).
This guide uses that page's purchase illustration, which is an illustration only: this repository ships no such method.

## 1. Start from the process, not the language

Before writing any YAML, write down, in your own words:

- **the stages** the work goes through, in order, and which ones wait for which;
- **what each stage must establish** before it is done: the facts to find, the judgements to form, the decisions a
  person must take, and who takes each;
- **who confirms** each stage, and who approves anything that changes the outside world;
- **which systems** the work reads from or acts on, and in which stages;
- **what the work delivers** at the end;
- **the guidance** you would give a capable newcomer: what to check first, what never to do, where people go wrong.

The language holds exactly these. Anything the agent can work out for itself (how to read a document, what to ask,
how to phrase a summary) stays out: the agent does the interpretation, and the method only says what must be true.

## 2. Write the method folder

A method is a folder holding `method.yaml` and, if it needs one, its packaged material:

```text no-run
purchase/
  method.yaml          the method
  knowledge/
    catalogue.yaml     packaged material, served read only (optional)
```

The dev pack's methods are complete examples of such a folder
([the dev pack's methods](../../eval/packs/synthetic/methods/README.md)).

`method.yaml` holds the method's name, purpose and guidance, its roles, its integrations, its stages and what each
must establish, and its deliverable. [The method language](../concepts/method-language.md#the-parts-one-by-one)
explains each part, and the purchase illustration there is a complete, valid method to copy from.

A few rules worth knowing first:

- `user` is always a role: the person who opens the work. Name other roles for their job in the case.
- An expectation is a `fact`, a `judgement` or a `decision`, with a `type` when it is not text (`number`, `date`,
  `yes/no`, `list`), `options` where the value comes from a closed set, and `item_of` where it must be something a
  system holds.
- A `decision` names the role that takes it (`by`, `user` unless given); only a message of a member of that role can
  establish it.
- An act on an integration names its approving role (`approve`); nothing the agent says replaces that approval.

## 3. Validate it

```sh no-run
uv run workflow-kernel validate path/to/purchase
```

A valid folder prints `valid`, its name, its path and its **freeze hash**, the SHA-256 of the whole folder: any change
to any file changes it. An invalid one prints each problem with the rule it breaks (specification §3), and the command
exits 1. Validation runs offline, with Python alone.

A method that cites the claims of an earlier method of the same case names it in `uses`; give the folders to
`validate` in that order, the used one first.

## 4. Packaged material

Curated knowledge the method relies on (a list, a table, the rules of the trade) can ship inside its folder, as YAML.
The method declares it as a read-only integration:

```yaml no-run
integrations:
  catalogue: {system: catalogue, read: [get, outline]}
```

The installation binds the system to the file, and a generic read-only target serves it: `outline` gives its
structure, `get` any part of it. Its version is the file's hash, and evidence points into the recorded results, as for
any system. A claim that rests on a default from packaged material, and on no evidence about the case, is declared
*assumed*, and the deliverable's stamp says so.

## 5. Run it

This release runs a method only through a **pack**, and has no one-step path for a method of your own yet.

- **What runs today**: the demo pack's method, on a deployment or a local run ([Try the demo](try-the-demo.md)),
  and the dev pack's methods, in an evaluation batch ([Running a batch](../evaluation/running-a-batch.md)). They are
  complete examples of the language: read yours against them ([the demo's method](../../demo/methods/README.md),
  [the dev pack's methods](../../eval/packs/synthetic/methods/README.md)).
- **Your own method, today**: write a pack around it. Its index pins the method by its freeze hash, and a set gives
  it a case to work: a manifest, a schedule, the members' briefs and the documents ([Packs](../evaluation/packs.md),
  [framework §10](../evaluation/framework.md#10-packs)). A host then serves it with its pack and set named in its
  settings ([Bind a system](bind-a-system.md)), and an evaluation batch runs it with simulated members.
- **Not supported yet**: running a method folder on its own, with no pack. Until then, validate it (step 3), and
  read it against the dev pack's methods.

## 6. If the language cannot say it

If your process needs something the language has no construct for, do not bend a method around it: open a GitHub
issue labelled `language` with the proposal the [review gate](../language/review-gate.md) asks for
([Proposing a change](../../CONTRIBUTING.md#proposing-a-change)).
