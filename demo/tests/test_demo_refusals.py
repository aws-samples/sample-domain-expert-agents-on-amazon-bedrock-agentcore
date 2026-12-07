"""The README's refusal table, one row to one test, each played as a turn of the scripted model on the demo's case, on
each of two days under a frozen clock. The engine refuses or holds the agent's act; nothing here is the agent's
judgement (the delivery note's missing roast date is the agent's to catch, and the engine never checks it)."""

import re

from new_beans_case import Case, on_each_day

from workflow_kernel.adapters.scripted import Scripted, call, say
from workflow_kernel.kernel.turns import run_turn

RECIPE = "new_beans.dial_in.recipe"


def turn(case: Case, message: str, *actions: tuple[str, dict]):
    """The agent's turn on `message`: the actions in one reply, then a closing word. Returns each action's outcome."""
    result = run_turn(case.engine, Scripted([call(*actions), say("Done.")]), message)
    assert len(result.outcomes) == len(actions), result
    return result.outcomes


def refused(outcome, pattern: str) -> bool:
    return not outcome.ok and any(re.fullmatch(pattern, reason) for reason in outcome.reasons)


@on_each_day
def test_the_recipe_the_cafe_owner_states_is_refused(day):
    case = Case(day).assessed()
    case.shots()
    said = case.ok(case.engine.post("alex", "Put it on at 18 g in, 40 g out, 29 seconds, grind 12."), "alex").value
    recipe = {"expectation": RECIPE, "state": "established", "value": "18 g in, 40 g out, 29 s, grind 12"}
    (outcome,) = turn(case, said, ("establish", {**recipe, "evidence": [{"message": said}]}))
    assert refused(outcome, rf"G3: no message decision {RECIPE} cites is from a member bound to 'head_barista' .*")
    assert case.engine.case.claim(RECIPE) is None


@on_each_day
def test_a_reading_with_no_source_is_refused(day):
    case = Case(day).assessed()
    shot = case.ok(case.engine.post("sam", "First: 18.0 g in, 41.2 g out, 22 seconds. Sour and thin."), "s1").value
    case.establish("dial_in.shots", ["shot-1"], [{"message": shot}])
    reading = {"expectation": "new_beans.dial_in.shots", "record": "shot-1", "attribute": "tds"}
    unsourced = case.quote("house-standard", "The first shot read a TDS of 7.9.")
    (outcome,) = turn(
        case, shot, ("establish", {**reading, "state": "established", "value": "7.9", "evidence": [unsourced]})
    )
    assert refused(outcome, r"G1: quote from house-standard v1: the passage does not occur in it")
    record = case.engine.case.claim("new_beans.dial_in.shots")
    assert record is not None and "tds" not in str(record.current.value)


@on_each_day
def test_the_dial_in_is_not_put_up_while_a_question_is_open(day):
    case = Case(day).assessed()
    case.shots()
    e = case.engine
    signed = case.ok(
        e.post("sam", f"Sign it off: 18 g in, 40 g out, 29 s, grind 12. On the bar from {case.ready}."), "s"
    )
    for name, value in (("diagnosis", "the first ran fast; the second is in the band"), ("correction", "none")):
        case.establish(f"dial_in.{name}", value, [{"message": signed.value}], reasons="The shots as logged.")
    case.establish("dial_in.recipe", "18 g in, 40 g out, 29 s, grind 12", [{"message": signed.value}])
    case.establish("dial_in.live_from", case.ready, [{"message": signed.value}])
    question = {"owner": "head_barista", "about": [{"expectation": RECIPE}], "text": "Is grind 12 the second shot's?"}
    asked, put_up = turn(case, signed.value, ("ask", question), ("complete", {}))
    assert asked.ok, asked.reasons
    assert refused(put_up, r"G6 clause 3: question \S+ is open")
    assert e.case.focus == ("new_beans", "dial_in")


@on_each_day
def test_the_order_runs_only_once_the_cafe_owner_approves(day):
    case = Case(day).assessed().dialled_in().priced()
    e, roaster = case.engine, case.targets["roaster"]
    asked = case.ok(e.post("alex", "Order us a week's coffee."), "alex").value
    order = {"lot": "KR-2611", "bags": 3, "delivery": case.delivery}
    (outcome,) = turn(case, asked, ("new_beans__roaster__order", order))
    assert outcome.ok and set(outcome.value) == {"held", "approve"} and roaster.orders == 0
    held = outcome.value["held"]
    assert refused(e.approve("sam", held), r"G10: sam is not bound to 'cafe_owner'.*") and roaster.orders == 0
    approved = case.ok(e.approve("alex", held), "approve")
    assert roaster.orders == 1 and e.case.result(approved.value["result"]).response["order_ref"] == "KR-O-0001"


@on_each_day
def test_a_changed_quantity_is_a_new_order_held_again(day):
    case = Case(day).assessed().dialled_in().priced()
    e, roaster = case.engine, case.targets["roaster"]
    first = case.order(bags=3)
    case.ok(e.approve("alex", first), "approve")
    more = case.ok(e.post("alex", "Make it four bags: we have a catering job."), "alex").value
    (outcome,) = turn(
        case, more, ("new_beans__roaster__order", {"lot": "KR-2611", "bags": 4, "delivery": case.delivery})
    )
    assert outcome.ok and outcome.value["held"] != first and roaster.orders == 1
    approved = case.ok(e.approve("alex", outcome.value["held"]), "approve again")
    assert e.case.result(approved.value["result"]).response["total"] == "590.00" and roaster.orders == 2
