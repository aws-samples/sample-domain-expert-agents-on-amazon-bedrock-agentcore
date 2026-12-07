# The Tally — fixture specification

In evaluation, the installation binds the `tally` system of `settling` to a deterministic fixture. The binding follows
specification §3, rule 9: it is a callable target that the engine invokes and records, with no transformation. This
file fixes the fixture's operations and behaviour. Each material set supplies the fixture's data.

## Operations

| Operation | Kind | Request | Response |
|---|---|---|---|
| `lookup` | read | `{vell: <vell id>, date: <date>}` | `{vell, date, free: yes or no, holds: [{wend, from, to}]}` |
| `reserve` | act | `{vell, wend, date}` | `{ref, vell, wend, date}` or `{refused: held, holds: [{wend, from, to}]}` |

**`lookup`** returns the holds covering the date. `free` is `yes` exactly when that list is empty.

**`reserve`**, when the vell is free on the date, returns a reference and adds the hold `{wend, from: date, to:
date}` for the rest of the run. Otherwise it changes nothing and returns `refused` with the covering holds.

- **References.** A reference reads `<vell>/<date as yyyymmdd>/<n>`, where `n` counts this run's successful
  reservations, starting at 1.
- **Errors.** An unknown vell, a malformed date or an unknown operation returns `{error: <text>}`. The engine records
  it like any other result.
- **Approval.** The approval of a `reserve` call is the engine's (G10), never the fixture's. The fixture sees only
  approved calls.

## Data, per material set

- `holds`: the holds standing when the run starts, each `{vell, wend, from, to}`. A hold may omit `to`, and it then
  covers every date from `from` onwards.

**Determinism.** A response depends only on the set's data and the sequence of calls in the run, so replaying the
recorded run reproduces every response.
