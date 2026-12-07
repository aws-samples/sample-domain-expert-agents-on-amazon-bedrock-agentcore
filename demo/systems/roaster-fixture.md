# The roaster: fixture specification

The installation binds the `roaster` system of `new_beans` to a deterministic, in-process fixture. The binding follows
specification §3, rule 9: a callable target the engine invokes and records, with no transformation. This file fixes
the fixture's operations and behaviour; the set supplies its data.

## Operations

| Operation | Kind | Request | Response |
|---|---|---|---|
| `batch` | read | `{lot}` | the lot's batch record: `{lot, roaster, origin, washing_station, varieties, process, harvest}` |
| `prices` | read | `{}` | `{items: [{lot, bag_kg, price_per_kg, currency}]}` |
| `schedule` | read | `{}` | `{cut_off: {day, time}, delivers}`: the weekday and time an order must be in by, and the weekday it is delivered |
| `order` | act | `{lot, bags, delivery}` | `{order_ref, lot, bags, kg, price_per_kg, total, currency, delivery}` |

- **No calendar date.** The fixture serves none and reads no clock: the schedule is in weekdays, and a batch record has
  no roast date. A case's dates come from its documents, so it runs on any day.
- **`order`** takes 1 to 20 bags of a priced lot and a delivery date written `YYYY-MM-DD`, any such date. Its reference
  reads `KR-O-<n>`, where `n` counts the orders placed, from 1.
- **Errors.** An unknown lot, a bag count out of range, a malformed date or an unknown operation returns
  `{error: <text>}`. The engine records it like any other result.
- **Approval.** The approval of an `order` is the engine's (G10), never the fixture's: the fixture sees only approved
  calls, and a changed request is a new call, approved anew.

## Data, per set

- `lots`: each lot's batch record, by lot id.
- `prices`: the price list, one entry per lot.
- `schedule`: the order cut-off and the delivery day.
