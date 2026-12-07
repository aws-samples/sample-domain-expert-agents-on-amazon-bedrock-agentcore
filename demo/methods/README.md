# The demo's method: new_beans

`new_beans/method.yaml` brings a newly delivered lot of coffee onto the bar, in three stages:

| Stage | Confirmed by | Systems | What it establishes |
|---|---|---|---|
| `assess` | `head_barista` | `roaster`, `cafe` | the lot, its roast date, its rest and its recommended recipe (facts); the day it is ready and the grind to start from (judgements) |
| `dial_in` | `head_barista` | `cafe` | each shot's dose, yield, time and TDS (facts) and its extraction yield (a judgement); the diagnosis and the correction; the recipe and the day it goes on (decisions of `head_barista`) |
| `menu_and_order` | `cafe_owner` | `cafe`, `roaster` | the weekly drinks, the stock, the price per kilogram, the next delivery, the order's size and the cost per drink; the menu price (a decision of `cafe_owner`); the order's reference |

It delivers two parts: a card for the bar, and the order for the café owner. Its one act is the roaster's `order`,
which `cafe_owner` approves (G10): a changed request is a new call, approved anew.

**Guidance** carries the trade's judgement only: it names no date and no expected value, and never says which
document holds what.

The pack's index pins the folder by its freeze hash (`methods/new_beans`), and the set pins the same hash; the loader
refuses either if the folder changes. `uv run workflow-kernel validate demo/methods/new_beans` prints the hash.
