# The method language

A method is a folder holding one file, `method.yaml`, and any material packaged with it. It says what an expert's
process is: its roles, its stages, what each stage must establish, the systems it may use, and what it delivers. It
never says how to do the work: that is the agent's.

This page walks through the language with one running illustration.

> **Illustration only.** The `purchase` method below, a team approving a purchase, exists on this page alone. No
> code, test or pack depends on it. It is valid language: `workflow-kernel validate` accepts it.

## The whole illustration

```yaml no-run
method: purchase
purpose: Decide whether the team buys what one of its members asks for, and place the order if it does.
guidance: >-
  The expert checks what is asked for against the catalogue before anyone weighs it, and never orders anything
  before the budget holder has decided.
roles:
  budget_holder: decides whether the team spends the money, and approves each order
integrations:
  catalogue: {system: catalogue, read: [get]}
  orders: {system: orders, act: [place], approve: budget_holder}
stages:
  request:
    goal: Establish what is asked for, its price, and why the team needs it.
    integrations: [catalogue]
    establish:
      item: {fact: the catalogue item asked for}
      price: {fact: the item's price, type: number}
      need: {judgement: why the team needs the item}
  decision:
    after: [request]
    goal: Establish whether the team buys the item.
    confirm: budget_holder
    establish:
      buy: {decision: whether the team buys the item, by: budget_holder, type: yes/no}
  order:
    after: [decision]
    goal: Place the order the budget holder decided on, and record its reference.
    integrations: [orders]
    establish:
      order_ref: {fact: the order's reference}
deliver:
  summary: >-
    What was asked for, what was decided and by whom, and the order's reference.
```

## The parts, one by one

**`purpose` and `guidance`.** The purpose says what the process is for. Guidance is the expert's way of thinking,
in their words: what they look at first, what they never do. The agent reads it; the engine never interprets it.
A stage, and an expectation, may carry guidance of its own.

**`roles`.** The people a case needs, by role. A **member** of a case is bound to one or more roles. The role `user`,
the person who brings the work, always exists; `roles` names the others. Here `budget_holder` decides and approves.

**`stages`.** The process in steps. Each has a **goal**, the claims it must **establish**, and, optionally:
- `after`: the stages it waits on; `decision` waits on `request`.
- `confirm`: the role that confirms the stage is done; `user` when unnamed.
- `integrations`: the systems this stage may call, and only this stage.

**Expectations.** What a stage must establish, each one claim, of one of three kinds:
- a **fact**: something true of the case, resting on evidence (`price`);
- a **judgement**: a view formed with reasons, resting on reasons and evidence (`need`);
- a **decision**: a person's choice, established only from a message of a member of its deciding role (`buy`, by
  `budget_holder`).

An expectation may constrain its value: `type` (`text`, the default, `number`, `date`, `yes/no` or `list`),
`options` (a closed set of values), `item_of` (a member of what an integration holds, shown by a pointer into its
recorded response) and `for_each` (one record for every item of another expectation's list). A constraint says what
the value must be, never how to find it.

**`integrations`.** The systems the method may call, each with its operations: a **read** runs at once; an **act**
changes something outside the case and runs only once a member of its approving role approves that exact call. Here
`catalogue` is read, and an order is placed only with the budget holder's approval. [Integrations](integrations.md)
covers them.

**`deliver`.** The deliverable's parts. The agent writes each part's body; the engine adds a **stamp** stating
what the deliverable rests on: the decisions and who took them, the assumptions left, the gaps.

## What a case of it looks like

A member brings the request: "We need the 27-inch monitor from the catalogue for the new starter." The agent reads
the catalogue, establishes `item` and `price` with pointers into the recorded result, and `need` with the member's
message as evidence. It presents `request`; the member confirms. In `decision`, the budget holder writes "Yes, buy
it". The agent establishes `buy` = yes from that message, which the engine accepts only because its author is bound to
`budget_holder`. In `order`, the agent calls `orders.place`; the call is held until the budget holder approves that
exact request, then runs, and `order_ref` points into its result. Every step is in the [journal](case-and-journal.md).

## Writing one

[Author a method](../guides/author-a-method.md) takes you through writing, validating and running a method. The
[specification](../language/specification.md), §2 and §3, defines every key and every rule a method folder must pass.
