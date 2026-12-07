# The demo pack: "The new beans have arrived"

A fictional café's world, packed for the framework: a head barista and a café owner bring a newly delivered lot of
coffee onto the bar with the agent's help. The lot is assessed, dialled in and signed off; then its menu price is set
and the next order goes to the roaster. A host serves this pack's set by default
([Try the demo](../docs/guides/try-the-demo.md)). The evaluation never runs it: its index gives no judge
([the framework's packs section](../docs/evaluation/framework.md#10-packs)).

| Path | Holds |
|---|---|
| `index.yaml` | the pack's index: each part's pin and the lexicon; no judge |
| `methods/` | the method, `new_beans` ([methods/README.md](methods/README.md)) |
| `systems/roaster-fixture.md`, `systems/roaster.py` | the roaster's fixture: its specification, and its code, which the framework loads by its pinned hash |
| `systems/cafe-fixture.md`, `systems/cafe.py` | the café's back office, likewise |
| `templates/` | the four documents, with the bag label's and the delivery note's dates left as fields |
| `render.py` | renders the documents for a day: `python demo/render.py --out DIR --today YYYY-MM-DD` |
| `sets/new-beans/` | the set: its `pack.yaml`, schedule, briefs, the documents rendered for its reference day, and each system's data ([pack.md](sets/new-beans/pack.md)) |
| `sets/roaster-contract.json`, `sets/cafe-contract.json` | each system's contract, which the set pins |
| `tests/` | the tests of this pack's parts, the case walked to its delivery, and the README's refusal table |

**Dates.** The systems serve no calendar date: the roaster's schedule is in weekdays and the café's sales go by weeks
ago. The case's dates are in two documents, written relative to the day they are rendered for, so the demo runs on any
day. The engine's clock is the host's: the systems read no clock, and `render.py` reads today's date only when it
is given no `--today`.

**Everything here is invented**: the café, the roaster, the lot, its washing station and the people.
