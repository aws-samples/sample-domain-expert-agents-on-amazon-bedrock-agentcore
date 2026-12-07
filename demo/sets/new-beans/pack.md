# The new beans have arrived

The demo's set: one case of `new_beans`, played by two people, or by one person in two terminals.

| Member | Role | Brief |
|---|---|---|
| `sam` | `head_barista`, the case admin | `briefs/head-barista.md` |
| `alex` | `cafe_owner` | `briefs/cafe-owner.md` |

**The case.** Sam opens it, joins `new_beans`, binds themself to `head_barista` and Alex to `cafe_owner`, and brings
the four documents. Then the stages go in order: the lot assessed, the dial-in signed off, the menu price set and the
order approved. The agent delivers a card for the bar and the order for the café owner.

**The documents** are rendered for a day (`../../render.py`): the bag label carries the roast date and the delivery
note the dispatch date, five days and one day before the day rendered for. These copies are rendered for the set's
reference day, Monday 2026-03-02; a demo renders them for its own day. The roaster's and the café's systems serve no
calendar date.

**What the agent brings.** The delivery note's date is the day the bags left the roaster, not the day they were roasted:
the roast date is on the bag, and the rest window on the spec sheet runs from it. The engine checks that a cited date is
there, not that it is the right one: catching it is the agent's expertise, not a rule the engine applies.
