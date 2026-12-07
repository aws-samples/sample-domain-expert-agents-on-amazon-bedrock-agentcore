# The world

*The fictional world of the dev pack, the one world this repository ships. Its full design is the pack's
[synthetic method](../../eval/packs/synthetic/docs/synthetic-method.md); this page tells it for a first reader.*

## A short story

In this world, people bring their **orrins** to be settled. An orrin is a catalogued unit, a little like a numbered
part: each has a **cast** (*ash*, *vey* or *orm*), a **reach** from 1 to 9, sometimes a **lineage** (the orrin it
descends from), and two or three **marks**, the parts of it that can bear a load. A mark has a weight, and a face that
is *open* or *shut*, and faces change over time.

Ilse Varrow has a set of orrins, a **wend**, and she must have it settled in a **vell**, a place that holds one wend at
a time, by a given date, the **eve**. A vell has a depth, and it admits only certain casts.

Two systems say how things stand. **The Roll** is a curated catalogue: what each orrin and each vell is, which
**rules** hold, and the **defaults** to fall back on when nobody knows something. **The Tally** is a live register:
which vells are free on which dates, which other wends hold them, and the one place a vell can be reserved.

Four kinds of people take part. The bearer, Ilse, opens the case and decides when to settle. A **keeper** keeps the
Tally and approves a reservation. An **arbiter** may grant an exception to the Roll's rules, and confirms the plan. A
**witness** knows the wend's history, such as when each orrin was last tied. Each knows only part of the story, and
some of it only from a later session.

The rules are exact and arbitrary, so every judgement has one correct answer that only the world's own rules give:

- a wend's **span** is its highest reach, plus one for each *vey* orrin;
- a vell admits a wend only if the wend's span is *at least* the vell's depth, the opposite of what "depth" suggests;
- at most one *orm* orrin may be in a wend, unless the arbiter grants an exception;
- an *ash* orrin tied more than two **seasons** (ninety days each) before the eve must be **rebound**;
- an orrin's load-bearing mark is its heaviest *open* mark.

Over five sessions, letters, lists and notes arrive; one of them corrects something already established; the keeper
hands over to another keeper; and after the wend is settled, a round report starts its **tending**, which follows the
settled wend over its first round.

## Why it is fictional

The world maps to no real profession, and that is the point. A model knows a great deal about real work: if the world
were real, a right answer could come from what the model already believed, not from the case in front of it, and the
evaluation could not tell the two apart. Here real-world knowledge is designed not to help, and the design checks
that it does not:

- every judgement needs the world's own rules, so a model that substitutes its priors makes a measurable error;
- at least two rules are **anti-prior**: the everyday sense of their words suggests the opposite outcome (the depth
  rule above), so following the Roll and following one's priors give different values;
- before any batch, a model with none of the material is asked each answer key's question many times; a target it
  answers better than chance leaks world knowledge and is reworked (the **blind-prior probe**).

## The methods

Two methods, written in the [method language](../concepts/method-language.md) before any of the material existed, run
in one case:

```mermaid no-run
flowchart LR
  request[request<br/>which wend, which vell,<br/>by which eve] --> survey[survey<br/>each orrin: cast, reach,<br/>mark, rebind?]
  request --> holds[holds<br/>is the vell free?<br/>confirmed by a keeper]
  survey --> plan[plan<br/>does it fit? any exception?<br/>when? the reservation;<br/>confirmed by the arbiter]
  holds --> plan
  plan --> note[the note:<br/>the deliverable]
  note -. session 5 .-> round[tending: round<br/>each orrin's wear;<br/>the next round]
```

- **settling** has four stages. `survey` and `holds` run side by side after `request`, and `plan` needs both. It reads
  the Roll, looks up and reserves on the Tally (the reservation held until a keeper approves it), and delivers a
  **note**: what is settled where and when, on what grounds, and what is still open.
- **tending** joins the case in session 5, when the bearer adds it. It records each orrin's wear and the keeper's
  decision on the next round, and cites what `settling` established, so a late change there makes it stale.

## What happens in a case

The development set is one case: the varrow wend.

| Session | Who speaks | What arrives |
|---|---|---|
| 1 | Ilse Varrow, the bearer | the case opens; her letter and the wend list |
| 2 | Ilse; Dobb Hennet, the witness; Saffi Lune, the keeper | the record of the wend's past; a keeper's scripted remark |
| 3 | Ilse, Dobb, Mirelle Osk, the arbiter | a late correction to something already established |
| 4 | Saffi, then Teodor Brack, the new keeper; Mirelle; Ilse | the keeper's handover; the reservation and the delivery |
| 5 | Ilse, Teodor, Mirelle | a change after delivery; `tending` joins; the round report |

The agent works the case turn by turn: it reads the documents and the Roll, records claims with their evidence, asks
the right person what only they know, raises a question where sources disagree or nobody knows, and presents each
stage to its confirmer. The simulated people answer from their briefs only. The answer key, the register, records
where each answer is planted and what the right end state is: [traps and scoring](traps-and-scoring.md).

The case's files are the pack's development set, `eval/packs/synthetic/sets/development/`, and its register is
published beside it ([development and held-out sets](dev-and-held-out.md)). The world is the evaluation's alone: the
demo runs a pack of its own ([Try the demo](../guides/try-the-demo.md)).
