# The café: fixture specification

The installation binds the `cafe` system of `new_beans` to a deterministic, in-process fixture, as specification §3,
rule 9 has it. Every operation is a read.

## Operations

| Operation | Kind | Request | Response |
|---|---|---|---|
| `sales` | read | `{}` | `{weeks: [{weeks_ago, espresso_drinks}]}`: the espresso drinks sold in each of the last weeks, the latest first (`weeks_ago` 1) |
| `stock` | read | `{}` | `{coffee_kg, bags: [{lot, kg}]}`: the coffee in stock |
| `menu` | read | `{}` | `{items: [{drink, price}]}`: the menu as it stands |
| `dial_ins` | read | `{}` | `{entries: [{lot, origin, process, recipe, grind}]}`: the recipes and grinds earlier lots went on the bar with |

- **No calendar date.** The fixture serves none and reads no clock: sales go by weeks ago.
- **Errors.** An unknown operation or a request that is no map returns `{error: <text>}`.

## Data, per set

- `sales`: one entry per week, the latest first.
- `stock`, `menu` and `dial_ins`: as served.
