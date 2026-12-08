# Building domain-expert agents on Amazon Bedrock AgentCore

An expert writes the playbook. An AI agent does the work with your team. An engine checks every step and keeps the record.

*Read the [article on AWS Builder Center](https://builder.aws.com/content/3IlLMryIytRIXq70I0OJdgXgiL6/building-domain-expert-agents-on-amazon-bedrock-agentcore)
for the design behind this sample and how it was verified.*

In every organisation a few people know how a complex piece of work should run: what has to be found out, what counts as
evidence, who must be asked and who gets to decide. An AI agent can now do much of that work. It can read the documents,
look things up, reason about what it finds, ask the right person and draft the result. The hard part is trusting it
afterwards. When the work ran for days, with several people and real systems, can you show that the evidence the agent
cited exists? That each decision came from the person who owns it, that nothing was signed off while a question was
still open, and that nothing happened in another system without someone's approval? A better prompt can't show you that.
A record can.

**workflow-kernel** splits the job in two. An expert writes the playbook once, as a short YAML file (the docs call it a
*method*). It sets out the stages of the work, the roles of the people in it, what each stage must establish, who
decides what, and which systems each stage may use. An AI agent then does the work with the people involved, and the
reading, judging, asking and writing are all the agent's. Behind every action the agent takes sits a small engine. It
checks the action against ten rules, its *guards*, refuses one that breaks a rule and tells the agent why, and writes
every event into an append-only, hash-chained record that can be audited later. The agent decides *what*; the engine
checks *that*.

It's easiest to see in a small case.

## See it run: the new beans have arrived

The Corner Cup is a café. This morning two bags of a new coffee arrived from its roaster, a washed Kenyan. Before it
goes on the bar, someone has to work out when the beans have rested enough, find the grind that makes them taste right,
put a price on the drink and order more. Two people own that work:

- **Sam, the head barista**, tastes the shots and decides the recipe and the day it goes on.
- **Alex, the café owner**, sets the prices and approves every order to the roaster.

The agent does the legwork in between. It reads what Sam brings, looks things up in the roaster's trade desk and the
café's back office (both simulated in this demo), does the arithmetic, and asks the right person when it needs
something. The playbook has three stages: assess the lot, dial it in, then set the price and order. Nothing moves on
until the person who owns a stage signs it off.

The recordings below are one live run, with the waits for the model cut short and our captions underneath. On screen:

- A line after `>` is what a person typed: plain text is a message, and a `/command` is an action.
- The agent's reply comes first. Under it, a line for each stage counts what the turn recorded.
- A `?` marks a question for a particular role.
- Whenever a stage is put up for sign-off, a table lists each of its values and what it cites.

### Stage 1: Assess the lot

<table><tr><td width="40%" valign="top">

Sam opens the case and brings four documents: the roaster's spec sheet, the café's house standard, the delivery note and
the label from the bag. The agent records the resting window and the roaster's recipe from the spec sheet, each with the
passage it came from, and asks for the one thing it is missing: the roast date.

Watch what happens when the delivery note arrives. It carries a date, but that is the day the coffee was dispatched, and
the agent says plainly that it won't pass it off as the roast date. The bag label settles it. The agent works out the
day the beans are ready from the roast date and the resting window, and puts the stage up for Sam's sign-off, with every
value showing where it came from.

</td><td width="60%">

[![The head barista brings four documents. The agent records the resting window and the recipe from the spec sheet, declines to take the delivery note's dispatch date as the roast date, takes the roast date from the bag label, works out the ready date, and puts the stage up for sign-off with a table of each value and its source.](docs/media/new-beans-1-assess.gif)](docs/media/new-beans-1-assess.gif)

</td></tr></table>

### Stage 2: Dial it in

<table><tr><td width="40%" valign="top">

This is the barista's craft. Sam pulls a shot at the grind the agent suggested and reads out the numbers. The agent
works out the extraction against the house band. The shot is just inside the band, but it ran fast and tastes sour, so
the agent diagnoses under-extraction and changes one thing: one step finer. It also marks the readings as provisional,
because the beans haven't finished resting.

The second shot lands in the band and tastes right. Now notice what the agent doesn't do. The recipe and the day it goes
on the bar are Sam's decisions, so the agent asks rather than decides. The record shows both as decided by Sam, citing
Sam's own message.

</td><td width="60%">

[![The head barista reports two shots. The agent works out each extraction against the house band, diagnoses the first as under-extracted and suggests one step finer, then asks the head barista to sign off the recipe and the go-live day, which the record shows as the head barista's decisions.](docs/media/new-beans-2-dial-in.gif)](docs/media/new-beans-2-dial-in.gif)

</td></tr></table>

### Stage 3: Set the price and order

<table><tr><td width="40%" valign="top">

With the recipe signed off, the agent turns to the business side. It sizes the order from the till's weekly sales and
the house rule of a week's coffee, finds the roaster's next delivery, works out what the coffee costs per drink, and
asks Alex for the price. The order itself waits: the engine holds it until the café owner approves that exact request.

Alex signs in from a terminal of their own and sets the price. Alex also mentions that this morning's two bags aren't in
the stock count yet. The agent updates the figure, and the record keeps the change and its reason. Alex then approves
the order, and it runs once. When Alex signs the stage off, the case is delivered. Its record lists every decision, who
took it and the message it came from.

</td><td width="60%">

[![The agent sizes an order from sales and the house standard, for the roaster's next delivery, and holds it. The café owner sets the price and approves the exact order, which runs once. The delivered record lists each decision with who took it.](docs/media/new-beans-3-price-and-order.gif)](docs/media/new-beans-3-price-and-order.gif)

</td></tr></table>

The agent writes its own replies, and the dates follow the day of the run, so your run will read differently. [Try the
demo](docs/guides/try-the-demo.md) walks the same case step by step.

## The playbook behind it

Everything the agent did above followed one file, the expert's playbook. Here it is in full. Look at what it holds and
what it doesn't. It names the stages, the roles, what each stage must establish and who decides. It holds no extraction
band, no resting window and no formula. Those live in the documents the agent reads, so the judgement stays the agent's
to make, and the record shows where each value came from.

```yaml no-run
method: new_beans
purpose: >-
  Bring a newly delivered lot of coffee onto the bar: establish when it is ready and how to start on it, dial it in to
  a recipe the head barista signs off, and set its menu price and the next order.
guidance: >-
  The expert treats a new lot as a set of facts to establish before any taste is trusted: what the lot is, when it was
  roasted, how long it must rest, and what its roaster recommends. A shot is judged by its numbers against the house
  standard, then corrected one variable at a time. Only the head barista can say a recipe tastes right, because only a
  person can taste it; the café owner alone sets a price and commits the café's money.
roles:
  head_barista: runs the bar, pulls and tastes the shots, decides the recipe and when it goes on, and confirms the lot's assessment and the recipe
  cafe_owner: decides the menu price, approves every order to the roaster, and confirms the menu and the order
integrations:
  roaster: {system: roaster, read: [batch, prices, schedule], act: [order], approve: cafe_owner}
  cafe: {system: cafe, read: [sales, stock, menu, dial_ins]}
stages:
  assess:
    goal: Establish what the lot is, when it is ready to use, and how to start dialling it in.
    confirm: head_barista
    integrations: [roaster, cafe]
    establish:
      lot: {fact: the lot that was delivered, item_of: roaster}
      roasted: {fact: the date the lot was roasted, type: date}
      rest: {fact: how long the lot must rest after roasting before it is used}
      recommended: {fact: the recipe the roaster recommends for the lot}
      ready_from: {judgement: the first day the lot can go on the bar, type: date}
      start_grind: {judgement: the grind setting to start dialling in from}
  dial_in:
    after: [assess]
    goal: Establish, shot by shot, how the lot extracts, and the recipe the head barista signs off.
    confirm: head_barista
    integrations: [cafe]
    establish:
      shots:
        fact: the shots pulled while dialling in
        record:
          dose: {fact: the shot's dose in grams, type: number}
          yield: {fact: the shot's yield in grams, type: number}
          time: {fact: the shot's time in seconds, type: number}
          tds: {fact: the shot's measured TDS in percent, type: number}
          extraction: {judgement: "the shot's extraction yield in percent, against the house band", type: number}
      diagnosis: {judgement: what the shots say about the extraction}
      correction: {judgement: "the change to make for the next shot, or none"}
      recipe: {decision: the recipe the lot goes on the bar with, by: head_barista}
      live_from: {decision: the day the recipe goes on the bar, by: head_barista, type: date}
  menu_and_order:
    after: [dial_in]
    goal: Establish the lot's price on the menu and the order that keeps the bar supplied.
    confirm: cafe_owner
    integrations: [cafe, roaster]
    establish:
      weekly_drinks: {judgement: the espresso drinks the bar sells in a week, type: number}
      stock: {fact: the coffee in stock in kilograms, type: number}
      price_per_kg: {fact: the roaster's price per kilogram for the lot, type: number}
      delivery: {judgement: "the date of the next delivery the roaster can make, by its order cut-off", type: date}
      order_size: {judgement: the quantity to order in kilograms, type: number}
      cost_per_drink: {judgement: the coffee cost of one drink on the recipe, type: number}
      menu_price: {decision: the lot's price per drink on the menu, by: cafe_owner, type: number}
      order_ref: {fact: the roaster's reference for the order placed}
deliver:
  card: >-
    For the bar: the lot, its recipe and the day it goes on, and its price on the menu.
  order: >-
    For the café owner: what was ordered from the roaster, at what price, for which delivery, and why that quantity.
```

A good agent rarely tries to cut a corner. If it did, this is what the engine would do:

| The agent tries to… | The engine… |
|---|---|
| record the recipe as decided because the café owner said so | refuses it: only the head barista decides the recipe (G3) |
| record a TDS reading that no message or document gives | refuses it: cited evidence must exist (G1) |
| put the dial-in up for sign-off while its question to the head barista is still open | refuses it, saying the question is open (G6) |
| place the roaster order | holds it: it runs only once the café owner approves that exact order (G10) |
| change the quantity after the approval | holds it again, as a new order (G10) |

A test plays every row ([the demo's tests](demo/tests/test_demo_refusals.py)), and [Guards](docs/concepts/guards.md)
describes all ten. The engine checks what the record can show. It checks that a cited date is there, not that it is the
right one. Whether the work is sound is what the [evaluation](docs/evaluation/primer.md) measures.

## Run it yourself

You need:

- an AWS account of your own, not a production one (this is sample code; see the [Disclaimer](#disclaimer));
- a region where Amazon Bedrock AgentCore Runtime and the model are available (the commands below use `eu-central-1`);
- Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 22, Docker or Finch, and the AWS CLI.

The first deploy takes about an hour, most of it waiting for the image and the stacks. The demo case costs a few dollars
of model calls.

Deploy it:

```sh no-run
git clone <repository> && cd <repository>
export AWS_REGION=eu-central-1
uv sync --locked --extra bedrock --extra client
uv run python tools/preflight.py --model eu.anthropic.claude-sonnet-5-5 --region eu-central-1

cd infra && uv sync --locked && npm ci --ignore-scripts
ctx=(-c inference_profile=eu.anthropic.claude-sonnet-5-5 -c foundation_model=anthropic.claude-sonnet-5-5
     -c model_regions=eu-north-1,eu-west-3,eu-south-1,eu-south-2,eu-west-1,eu-central-1)
npx cdk bootstrap "${ctx[@]}"
npx cdk deploy WorkflowKernelData WorkflowKernelRuntime "${ctx[@]}"
cd ..
```

The deploy prints its outputs at the end: `PoolId`, `DirectoryTable` and `ClientId` from the data stack, and
`RuntimeArn` from the runtime stack. Add the two people, render the case's documents for today, and sign in as Sam:

```sh no-run
uv run python tools/provision.py add --opener --profile <profile> --region eu-central-1 --pool-id <PoolId> \
  --directory-table <DirectoryTable> sam sam
uv run python tools/provision.py add --profile <profile> --region eu-central-1 --pool-id <PoolId> \
  --directory-table <DirectoryTable> alex alex
uv run python demo/render.py --out today
uv run workflow-kernel-client --runtime-arn <RuntimeArn> --region eu-central-1 --client-id <ClientId> --user sam --new
```

Each person sets their own password at their first sign-in. From there, [Try the demo](docs/guides/try-the-demo.md)
walks the case. [Deploy](docs/guides/deploy.md) covers the rest:

- other regions and models;
- checking the deployment;
- costs;
- cleaning up.

## How it's built

The engine and its method language are plain Python, with a written [specification](docs/language/specification.md). The
agent runs on LangChain's `create_agent`, with Claude on Amazon Bedrock, and the engine sits behind its tool calls. The
service runs on Amazon Bedrock AgentCore Runtime. Each person signs in with Amazon Cognito, and each case's record is
kept in Amazon DynamoDB and Amazon S3, encrypted with AWS KMS, all deployed by one AWS CDK app. A terminal client gives
each person their own view of a case. An evaluation framework measures what the engine can't check: whether the agent's
evidence is relevant, its reasoning sound and its result faithful.

## Go deeper

- [The big picture](docs/concepts/overview.md), then the [learning path](docs/learning-path.md) for your role.
- [Write your own playbook](docs/guides/author-a-method.md), in the [method language](docs/concepts/method-language.md).
- [How it is deployed](docs/architecture/deployment.md), and [how the agent's work is
  measured](docs/evaluation/primer.md).
- [Every page](docs/README.md), and [how to contribute](CONTRIBUTING.md).

## Before production

What a real deployment adds ([Hardening](docs/guides/deploy.md#hardening-for-a-real-deployment) has the detail):

- **Tracing with redaction**: members' text redacted at capture, and a data protection policy on the log groups.
- **Required MFA** for every user of the pool.
- **The Cognito Plus feature plan with threat protection.**
- **The VPC network mode**, with VPC endpoints for the services the host calls.
- **SRP or a passwordless sign-in**, so that no password leaves the person's machine.
- **The deployment's checks on every change**, and on every change to a policy.
- **Cost bounds of its own**, beyond the sample's caps on each act.

## Status

Release 0.0.1, a pre-release sample. The demo's systems are simulated, in-process
([Bind a system](docs/guides/bind-a-system.md) says what a real one takes). [Known limitations](docs/limitations.md)
lists what the sample does not do yet, and [Before production](#before-production) what a real deployment adds;
[CHANGELOG.md](CHANGELOG.md) records each change.

## Disclaimer

> [!IMPORTANT]
> **This is sample code, not a production-ready artifact.** It is provided for demonstration and learning purposes
> only. You should not use it in your production accounts, or on production or other critical data. You are
> responsible for testing, securing and optimizing it as appropriate for production-grade use, based on your own
> quality-control practices and standards, before you deploy it for real users. See
> [Before production](#before-production).

## Security, contributing and licence

To report a security issue, see [SECURITY.md](SECURITY.md). To propose a change, see [CONTRIBUTING.md](CONTRIBUTING.md);
everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md). The licence is MIT-0: see [LICENSE](LICENSE),
[NOTICE](NOTICE) and [THIRD-PARTY-LICENSES](THIRD-PARTY-LICENSES).
