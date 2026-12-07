# Try the demo: the new beans have arrived

This walks the demo's one case through the service host with the terminal client. A café's new coffee has arrived:
the head barista gets it tasting right, and the café owner sets its price and orders more. Two people sign in, open the
case, bring its documents and work the method with the agent, stage by stage, to its deliverable. One person can play
both, from two terminals: the guards' point is that each sign-in speaks only for itself.

It uses real AWS resources and calls the pinned model on Amazon Bedrock, billed per call
([Cost](deploy.md#cost)). Read the [README's disclaimer](../../README.md) first: this is sample code, for an account
and data that are not production.

The README's [three clips](../../README.md#see-it-run-the-new-beans-have-arrived) show this case run live. The café,
the roaster, the lot and the people are invented. The demo's pack is [`demo/`](../../demo/README.md): its
method (`new_beans`), its two simulated systems, and its set (`demo/sets/new-beans/`).

## What it needs

- **A host**: a deployment ([Deploy](deploy.md), its first deploy and its checks), or a local run of the same app
  against a deployment ([Local runs](deploy.md#local-runs) gives the whole block to copy). The image serves the demo's
  pack and its set under `/app/pack`; a local run names them in the repository (`demo`, `demo/methods` and
  `demo/sets/new-beans`). The host binds the method's two systems, the roaster's trade desk and the café's back
  office, to the pack's fixtures over the set's data: fictional, in-process systems.
- **Two people in the pool**, provisioned by the operator:

  | Pool user and member id | Role | Brief |
  |---|---|---|
  | `sam`, who may open cases | `head_barista`, and the case admin | `demo/sets/new-beans/briefs/head-barista.md` |
  | `alex` | `cafe_owner` | `demo/sets/new-beans/briefs/cafe-owner.md` |

  ```sh no-run
  uv run python tools/provision.py add --opener --profile <operator> --region <region> --pool-id <PoolId> \
    --directory-table <DirectoryTable> sam sam
  uv run python tools/provision.py add --profile <operator> --region <region> --pool-id <PoolId> \
    --directory-table <DirectoryTable> alex alex
  ```

  The two positional arguments are the pool user's name, which the person types at `--user`, and the member id,
  which cases name them by. Each person sets their own password at their first sign-in
  ([First sign-in](deploy.md#first-sign-in)), and reads their brief before the case: it says what they know and what
  is theirs to decide.
- **The documents, rendered for today.** The case's dates are in two documents, the bag label (the day the lot was
  roasted) and the delivery note (the day it was dispatched), written relative to the day they are rendered for, so
  the case runs on any day:

  ```sh no-run
  uv run python demo/render.py --out <folder>
  ```

  It writes `bag-label.md`, `delivery-note.md`, `spec-sheet.md` and `house-standard.md`. The set's own copies, in
  `demo/sets/new-beans/documents/`, are rendered for 2026-03-02.
- **The client**: `uv sync --locked --extra client`, from the repository's root.

## How long, and what it costs

Plan on about half an hour to walk the case to its deliverable, at the agent's pace: most turns take seconds to a
minute. Each turn's usage line shows its time and tokens. We estimate the whole case at about 15 to 25 agent turns,
a few dollars of model calls at Sonnet 5.5's prices, with the runtime's seconds besides ([Cost](deploy.md#cost)).

## The case

1. **Sam opens the case**, joins `new_beans`, and binds both members. With a deployed host, `--runtime-arn` names it;
   with a local one, `--local 8080`. The header names the case and the user, and the last line, however the client
   stops, is the command that resumes it.

   ```sh no-run
   uv run workflow-kernel-client --runtime-arn <RuntimeArn> --region <region> --client-id <ClientId> --user sam --new
   ```

   ```text no-run
   > /open new_beans
   > /bind sam head_barista
   > /bind alex cafe_owner
   > /read
   ```

   A plain line is a message; an action starts with a slash, and `/help` lists them. `/read` shows the method's map: its stages (`assess`, `dial_in`, `menu_and_order`), the role that confirms each,
   and the deliverable.
2. **Sam brings the four documents, then speaks first**, in their own words:

   ```text no-run
   > /bring bag-label <folder>/bag-label.md
   > /bring delivery-note <folder>/delivery-note.md
   > /bring spec-sheet <folder>/spec-sheet.md
   > /bring house-standard <folder>/house-standard.md
   > The new beans have arrived: two bags of a Kenyan from Kettleridge. Let's get them on the bar.
   ```

   The agent's turn after each act streams: its text as it writes it, each note it writes before a tool call left
   dimmed, then its reply. The record's changes follow, condensed: one line per stage the turn touched, counting what
   it recorded by kind (values with their names, calls, closed questions), then whatever needs someone's answer in
   full: a question with the role it is for, a held call with its request, a stage put up for confirmation with a
   table of its values and what each cites. `/show changes` shows the last turn's events one by one, `/show <result>` a
   call's result, and `--verbose` shows every event as its own line all the time.
3. **Alex signs in** from a terminal of their own, as `alex`, with the resume line's `--case` and their own `--user`.
   `/status` shows, at any time, each stage's state as the record computes it, the open questions by role, the held
   calls and the deliverable.
4. **The stages, one by one: who types what.** The agent works on the stage in focus and asks for what it needs; each
   person answers in their own words, as a plain line, when a question is theirs, and answers a presented stage or a
   held call only with its command, never by free text.

   | Stage | Confirmed by | Who types what |
   |---|---|---|
   | `assess` | `head_barista`: `sam` | the agent reads the roaster's batch record and the café's dial-in log, and works out from the documents when the lot is ready; `sam` types `/confirm new_beans.assess` |
   | `dial_in` | `head_barista`: `sam` | `sam` pulls the shots the agent asks for and gives each one's numbers in a message, as the brief has them; `sam` signs off the recipe and the day it goes on, in a message, then types `/confirm new_beans.dial_in` |
   | `menu_and_order` | `cafe_owner`: `alex` | the agent reads the till, the stock, the roaster's prices and schedule; `alex` sets the menu price, in a message; the agent asks the roaster for an order, a call held for the café owner; `alex` types `/approve <call>` (the call's id, from its panel or `/status`), then `/confirm new_beans.menu_and_order` |

   A member who disagrees declines with a reason, and the agent works on: `/decline new_beans.dial_in the second shot
   was not on recipe`, or `/refuse <call> that is two weeks of coffee`. An approval shows the exact request it lets
   through as it goes out; a changed request is a new call, held again.
5. **The deliverable.** Once `menu_and_order` is confirmed, the agent writes a card for the bar and the order for the
   café owner: a line names the revision and its stamp's counts (decisions, assumptions, gaps), with the stamp in full. Nobody types anything for it.

`/quit` ends the client and signs its user out; Ctrl-C does as well. The case lives on the host: the resume line brings
either member back to it.

## What to watch for

- **The roast date.** Telling two dates apart is part of the agent's expertise: the delivery note says when the bags
  were dispatched, but the beans' resting time counts from the roast date on the bag label. The engine checks that a
  cited date is there, not that it is the right one.
- **Who decides.** The recipe and the day it goes on are Sam's; the price and the order are Alex's. If Alex states a
  recipe, the engine refuses to record it as decided (G3); the README's table lists the rest of what it refuses.

## The systems

`assess` reads the roaster's batch record (`roaster`: `batch`) and the café's dial-in log (`cafe`: `dial_ins`).
`menu_and_order` reads the café's sales and stock and the roaster's prices and schedule; its `order` is an act, held
for the café owner's approval (`/approve <call>`) and made only once approved. Both systems are the pack's fixtures, in
the host's process. They serve no calendar date, and their state is the case's own, replayed from the case's record
before every act, so both members, in every session, see the same order.
