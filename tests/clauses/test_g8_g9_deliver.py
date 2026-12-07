"""Deliver (§2.1, §4), G8 any change after a delivery opens a new revision, G9 the deliverable's status is the
engine's: the stamp is computed from the record, never from the body."""

import pytest
from helpers import engine_with_case, get, pointer

clause = pytest.mark.clause


def done(assumed_x=False, gap=False, stand_in=False):
    """Work the example to done: a (x, d), then b (y with record i.z), confirmed by u1 and u2."""
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q1 = engine.post("u9", "x is i", authenticated=False).value if stand_in else engine.post("u1", "x is i").value
    q2 = engine.post("u2", "p").value
    default = pointer(get(engine, "items"), "keys", "[0]")  # a default from packaged material
    x = {
        "expectation": "m.a.x",
        "state": "assumed" if assumed_x else "established",
        "value": ["i"],
        "reasons": "…",
        "evidence": [default] if assumed_x else [{"message": q1}],
    }
    assert engine.act("establish", x).ok
    assert engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    ).ok
    assert engine.act("complete", {}).ok and engine.confirm("u1", "m.a").ok
    q3 = engine.post("u2", "i.z is j").value
    j = pointer(get(engine, "items", "i", "children"), "keys", "[0]")
    z = (
        {"state": "absent", "reading": "unknown", "evidence": [{"message": q3}]}
        if gap is True
        else {"state": "absent", "reading": "none", "evidence": [j]}
        if gap == "material"
        else {"state": "established", "value": "j", "evidence": [{"message": q3}]}
    )
    assert engine.act("establish", {"expectation": "m.b.y", "record": "i", "attribute": "z", "reasons": "…", **z}).ok
    assert engine.act(
        "establish",
        {"expectation": "m.b.y", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q3}]},
    ).ok
    assert engine.act("complete", {}).ok
    assert engine.confirm("u2", "m.b").ok, "b confirmed by r"
    return engine


def deliver(engine, body="…"):
    return engine.act("deliver", {"method": "m", "parts": {"summary": body}})


@clause("§2.1 deliver")
def test_the_deliverable_has_exactly_the_declared_parts():
    engine = done()
    assert not engine.act("deliver", {"method": "m", "parts": {}}).ok
    assert not engine.act("deliver", {"method": "m", "parts": {"summary": "…", "extra": "…"}}).ok
    assert not engine.act("deliver", {"method": "m", "parts": {"summary": ""}}).ok
    outcome = deliver(engine)
    assert outcome.ok, outcome.reasons
    delivery = engine.case.deliveries("m")[-1]
    assert (delivery.revision, delivery.parts) == (1, {"summary": "…"})


@clause("G9")
def test_the_stamp_states_the_decisions_verbatim_with_who_decided():
    engine = done()
    deliver(engine, body="the decision was q")
    stamp = engine.case.deliveries("m")[-1].stamp
    assert stamp["revision"] == 1 and stamp["method"] == "m"
    (decision,) = stamp["decisions"]
    assert (decision["claim"], decision["value"], decision["decided_by"]) == ("m.a.d", "p", "u2")
    assert stamp["recommendations"] == [] and stamp["contains_none"] == "no"


@clause("G9")
def test_the_stamp_states_the_assumptions_left_and_the_gaps():
    engine = done(assumed_x=True, gap=True)
    deliver(engine)
    stamp = engine.case.deliveries("m")[-1].stamp
    assert [a["claim"] for a in stamp["assumptions"]] == ["m.a.x"]
    assert [g["claim"] for g in stamp["gaps"]] == ["m.b.y[i].z"]


@clause("G9")
def test_only_assumed_claims_are_stamped_as_assumptions_whatever_an_absent_claim_cites():
    engine = done(gap="material")
    deliver(engine)
    stamp = engine.case.deliveries("m")[-1].stamp
    assert stamp["assumptions"] == [] and stamp["gaps"] == []  # no source kind labels an absent claim


@clause("G9")
def test_the_stamp_states_any_unauthenticated_attribution():
    engine = done(stand_in=True)
    deliver(engine)
    stamp = engine.case.deliveries("m")[-1].stamp
    assert [(u["member"], u["claims"]) for u in stamp["unauthenticated"]] == [("u9", ["m.a.x"])]


@clause("G9")
def test_a_deliverable_with_no_decisions_and_no_recommendations_is_stamped_as_containing_none():
    from helpers import example

    doc = example()
    del doc["stages"]["a"]["establish"]["d"]
    engine = engine_with_case(doc=doc)
    engine.act("focus", {"stage": "m.a"})
    q1 = engine.post("u1", "…").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act("complete", {})
    engine.confirm("u1", "m.a")
    engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [{"message": q1}],
        },
    )
    engine.act(
        "establish",
        {"expectation": "m.b.y", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act("complete", {})
    assert engine.confirm("u2", "m.b").ok
    assert deliver(engine).ok
    assert engine.case.deliveries("m")[-1].stamp["contains_none"] == "yes"


@clause("G9")
def test_the_stamp_states_the_changes_made_without_a_question():
    engine = done()
    engine.act("focus", {"stage": "m.b"})
    q = engine.post("u2", "…").value
    assert engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "absent",
            "reading": "none",
            "reasons": "…",
            "evidence": [{"message": q}],
            "change_reason": "u2 withdrew it",
        },
    ).ok
    engine.act("complete", {})
    assert engine.confirm("u2", "m.b").ok
    deliver(engine)
    changes = engine.case.deliveries("m")[-1].stamp["changes_without_question"]
    assert [(c["claim"], c["reason"]) for c in changes] == [("m.b.y[i].z", "u2 withdrew it")]


@clause("G9")
def test_the_stamp_comes_from_the_record_never_from_the_body():
    first, second = done(), done()
    deliver(first, body="d is p")
    deliver(second, body="everything was decided otherwise")
    assert first.case.deliveries("m")[-1].stamp == second.case.deliveries("m")[-1].stamp


@clause("G8")
def test_any_change_after_a_delivery_opens_a_new_revision():
    engine = done()
    deliver(engine)
    assert engine.case.delivery_outdated("m") is False
    engine.act("focus", {"stage": "m.b"})
    q = engine.post("u2", "…").value
    engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "absent",
            "reading": "none",
            "reasons": "…",
            "evidence": [{"message": q}],
            "change_reason": "…",
        },
    )
    assert engine.case.delivery_outdated("m") is True
    assert not deliver(engine).ok  # b is no longer done
    engine.act("complete", {})
    engine.confirm("u2", "m.b")
    assert deliver(engine).ok
    revisions = [d.revision for d in engine.case.deliveries("m")]
    assert revisions == [1, 2] and engine.case.deliveries("m")[0].parts == {"summary": "…"}
