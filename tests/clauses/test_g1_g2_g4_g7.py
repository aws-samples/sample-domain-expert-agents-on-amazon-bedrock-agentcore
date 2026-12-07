"""G1 Cited evidence exists, G2 Each claim rests on what its kind requires, G4 A value meets its declared constraints,
G7 A change is traced."""

import pytest
from helpers import FixtureTarget, engine_with_case, example, get, item_of_example, op, pointer

clause = pytest.mark.clause


def at_a(doc=None, material=None, target=None):
    engine = engine_with_case(doc=doc, material=material, target=target)
    engine.act("focus", {"stage": "m.a"})
    return engine


def x(engine, evidence, value=None, **more):
    args = {
        "expectation": "m.a.x",
        "state": "established",
        "value": value or ["i"],
        "reasons": "…",
        "evidence": evidence,
        **more,
    }
    return engine.act("establish", args)


TWO_ITEMS = {"items": {"i": {"children": {"j": {}}}, "h": {"children": {}}}}


def reasons_of(outcome, prefix):
    return [r for r in outcome.reasons if r.startswith(prefix)]


# --------------------------------------------------------------------------- G1


@clause("G1")
def test_a_cited_message_exists_and_is_a_members():
    engine = at_a()
    assert reasons_of(x(engine, [{"message": "msg999"}]), "G1")
    stranger = engine.post("u9", "…").value
    assert reasons_of(x(engine, [{"message": stranger}]), "G1")
    member = engine.post("u1", "…").value
    assert x(engine, [{"message": member}]).ok


@clause("G1")
def test_an_unauthenticated_speaker_may_stand_in():
    engine = at_a()
    stand_in = engine.post("u9", "…", authenticated=False).value
    assert x(engine, [{"message": stand_in}]).ok


@clause("G1")
def test_a_quote_occurs_in_the_cited_version_of_its_document():
    engine = at_a()
    engine.add_document("u2", "o", "i is the one.\n")
    engine.add_document("u2", "o", "h is the one.\n")
    assert reasons_of(x(engine, [{"quote": {"document": "o", "version": 2, "passage": "i is the one."}}]), "G1")
    assert reasons_of(x(engine, [{"quote": {"document": "p", "version": 1, "passage": "i is the one."}}]), "G1")
    assert reasons_of(x(engine, [{"quote": {"document": "o", "version": 3, "passage": "i is the one."}}]), "G1")
    assert x(engine, [{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}]).ok


@clause("G1")
def test_a_pointer_resolves_and_a_facts_pointer_equals_its_value():
    doc = example()
    doc["stages"]["a"]["establish"]["f"] = {"fact": "…", "type": "list"}
    doc["stages"]["a"]["integrations"] = ["k", "s"]
    engine = at_a(doc=doc, target=FixtureTarget({"find": {"found": ["i"], "other": ["h"]}}))
    result = engine.act(op("find"), {}).value["result"]

    def f(path):
        return engine.act(
            "establish",
            {
                "expectation": "m.a.f",
                "state": "established",
                "value": ["i"],
                "evidence": [{"pointer": {"result": result, "path": path}}],
            },
        )

    assert reasons_of(f(["missing"]), "G1")
    assert reasons_of(f(["other"]), "G1")
    assert f(["found"]).ok
    judged = x(engine, [{"pointer": {"result": result, "path": ["missing"]}}])
    assert reasons_of(judged, "G1")


@clause("G1")
def test_a_pointer_into_a_failed_call_never_resolves():
    engine = at_a()
    failed = engine.act(op("get", integration="k"), {"path": ["items", "q"]}).value
    assert failed["failed"] == "yes" and engine.case.result(failed["result"]).failed  # recorded as failed (§1.1)
    q1 = engine.post("u1", "…").value
    outcome = x(engine, [pointer(failed["result"]), {"message": q1}])
    assert any(r.startswith("G1") and "failed call" in r for r in outcome.reasons)
    knowledge = {"knowledge": {"method": "m", "integration": "k", "collections": ["items"], "parents": [], "item": "i"}}
    assert reasons_of(x(engine, [knowledge, {"message": q1}]), "E4")  # no knowledge evidence kind


@clause("G1")
def test_a_cited_claim_is_citable_at_its_current_revision():
    engine = at_a()
    q1 = engine.post("u2", "p").value
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "recommended", "value": "p", "evidence": [{"message": q1}]}
    )
    assert reasons_of(x(engine, [{"claim": {"id": "m.a.d", "revision": 1}}]), "G1")
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q1}]}
    )
    assert reasons_of(x(engine, [{"claim": {"id": "m.a.d", "revision": 1}}]), "G1")
    assert x(engine, [{"claim": {"id": "m.a.d", "revision": 2}}]).ok


# --------------------------------------------------------------------------- G2


@clause("G2")
def test_a_fact_has_evidence_and_a_judgement_has_reasons_and_evidence():
    doc = example()
    doc["stages"]["a"]["establish"]["f"] = {"fact": "…"}
    engine = at_a(doc=doc)
    assert reasons_of(
        engine.act("establish", {"expectation": "m.a.f", "state": "established", "value": "…", "evidence": []}), "G2"
    )
    q1 = engine.post("u1", "…").value
    no_reasons = engine.act(
        "establish", {"expectation": "m.a.x", "state": "established", "value": ["i"], "evidence": [{"message": q1}]}
    )
    assert reasons_of(no_reasons, "G2")


@clause("G2")
def test_no_state_is_tied_to_a_source_kind():
    engine = at_a()
    served = get(engine, "items")
    q1 = engine.post("u1", "…").value
    assert x(engine, [pointer(served, "keys", "[0]")], state="established").ok
    assert x(engine, [pointer(served, "keys", "[0]"), {"message": q1}], state="assumed", change_reason="…").ok
    assert x(engine, [{"message": q1}], state="assumed", change_reason="…").ok


@clause("G2")
def test_an_absent_claim_is_an_evidenced_gap():
    engine = at_a()
    assert reasons_of(
        engine.act(
            "establish",
            {"expectation": "m.a.x", "state": "absent", "reading": "unknown", "reasons": "…", "evidence": []},
        ),
        "G2",
    )


# --------------------------------------------------------------------------- G4


@clause("G4")
def test_values_take_their_types_domain():
    doc = example()
    doc["stages"]["a"]["establish"].update(
        {
            "n": {"fact": "…", "type": "number"},
            "t": {"fact": "…", "type": "date"},
            "b": {"fact": "…", "type": "yes/no"},
            "l": {"fact": "…", "type": "list"},
            "w": {"fact": "…"},
        }
    )
    engine = at_a(doc=doc)
    q1 = engine.post("u1", "…").value

    def ok(name, value):
        return engine.act(
            "establish",
            {
                "expectation": f"m.a.{name}",
                "state": "established",
                "value": value,
                "evidence": [{"message": q1}],
                "change_reason": "…",
            },
        ).ok

    assert ok("n", "-3.5") and not ok("n", "three") and not ok("n", "1e3")
    assert ok("t", "2026-02-28") and not ok("t", "2026-02-30") and not ok("t", "28.02.2026")
    assert ok("b", "yes") and not ok("b", "true")
    assert ok("l", ["a", "b"]) and not ok("l", "a")
    assert ok("w", "…") and not ok("w", ["…"])


@clause("G4")
def test_options_and_item_of_hold_for_every_element_of_a_list():
    engine = at_a(doc=item_of_example())
    served = get(engine, "items")
    q1 = engine.post("u1", "…").value
    assert reasons_of(x(engine, [pointer(served, "keys", "[0]"), {"message": q1}], value=["i", "q"]), "G4")
    assert x(engine, [pointer(served, "keys", "[0]"), {"message": q1}], value=["i"]).ok
    q2 = engine.post("u2", "z").value
    assert reasons_of(
        engine.act(
            "establish", {"expectation": "m.a.d", "state": "established", "value": "z", "evidence": [{"message": q2}]}
        ),
        "G4",
    )


@clause("G4")
def test_item_of_is_held_only_by_a_pointer_into_its_own_integration_or_by_the_whole_list():
    doc = item_of_example()
    doc["stages"]["a"]["integrations"] = ["k", "s"]
    doc["stages"]["a"]["establish"]["f"] = {"fact": "…", "type": "list", "item_of": "s"}
    engine = at_a(doc=doc, target=FixtureTarget({"find": {"found": ["i", "h"]}}))
    found = engine.act(op("find"), {}).value["result"]
    q1 = engine.post("u1", "…").value
    assert reasons_of(x(engine, [pointer(found, "found", "[0]"), {"message": q1}]), "G4")  # s is not k
    whole = engine.act(
        "establish",
        {"expectation": "m.a.f", "state": "established", "value": ["i", "h"], "evidence": [pointer(found, "found")]},
    )
    assert whole.ok, whole.reasons  # the pointer holds the whole list, so each element


@clause("G4")
def test_a_record_attributes_item_of_is_held_by_a_pointer_of_its_own():
    engine = worked_to_b(doc=item_of_example())
    children = get(engine, "items", "i", "children")
    q = engine.post("u1", "…").value
    unheld = engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [{"message": q}],
        },
    )
    assert reasons_of(unheld, "G4")  # the parent is guidance now; the member needs its own pointer
    held = engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [pointer(children, "keys", "[0]")],
        },
    )
    assert held.ok, held.reasons


@clause("G4")
def test_every_item_of_a_for_each_target_has_a_record():
    engine = worked_to_b()
    q = engine.post("u1", "…").value
    engine.act(
        "establish",
        {"expectation": "m.b.y", "state": "established", "value": [], "reasons": "…", "evidence": [{"message": q}]},
    )
    outcome = engine.act("complete", {})
    assert any("has no record" in r for r in outcome.reasons)


@clause("G4")
def test_every_item_of_a_for_each_target_needs_a_complete_record_before_completion():
    engine = worked_to_b()
    q = engine.post("u1", "…").value
    engine.act(
        "establish",
        {"expectation": "m.b.y", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    outcome = engine.act("complete", {})
    assert any("G4" in r for r in outcome.reasons)
    engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "absent",
            "reading": "unknown",
            "reasons": "…",
            "evidence": [{"message": q}],
        },
    )
    assert engine.act("complete", {}).ok


# --------------------------------------------------------------------------- G7


@clause("G7")
def test_a_new_value_needs_a_closed_question_on_it_or_a_stated_reason():
    engine = at_a(material=TWO_ITEMS)
    q1 = engine.post("u1", "…").value
    assert x(engine, [{"message": q1}]).ok
    assert reasons_of(x(engine, [{"message": q1}], value=["i", "h"]), "G7")
    assert x(engine, [{"message": q1}], value=["i", "h"], change_reason="u1 corrected it").ok


@clause("G7")
def test_a_closed_question_on_the_claim_justifies_its_change():
    engine = at_a(material=TWO_ITEMS)
    q1 = engine.post("u1", "…").value
    x(engine, [{"message": q1}])
    question = engine.act("ask", {"owner": "user", "about": [{"claim": "m.a.x"}], "text": "still i?"}).value
    answer = engine.post("u1", "h as well").value
    engine.act("propose", {"question": question, "answer": "i and h", "basis": [{"message": answer}]})
    assert x(engine, [{"message": answer}], value=["i", "h"]).ok


@clause("G7")
def test_a_question_closed_before_the_previous_revision_does_not_justify_a_change():
    engine = at_a(material=TWO_ITEMS)
    question = engine.act("ask", {"owner": "user", "about": [{"expectation": "m.a.x"}], "text": "which?"}).value
    answer = engine.post("u1", "i").value
    engine.act("propose", {"question": question, "answer": "i", "basis": [{"message": answer}]})
    assert x(engine, [{"message": answer}]).ok
    assert reasons_of(x(engine, [{"message": answer}], value=["i", "h"]), "G7")


@clause("G7")
def test_an_unchanged_value_is_no_change():
    engine = at_a(material=TWO_ITEMS)
    q1 = engine.post("u1", "…").value
    x(engine, [{"message": q1}])
    q2 = engine.post("u1", "…").value
    assert x(engine, [{"message": q2}]).ok


# --------------------------------------------------------------------------- helpers


def worked_to_b(doc=None):
    engine = at_a(doc=doc)
    q1 = engine.post("u1", "…").value
    q2 = engine.post("u2", "p").value
    assert x(engine, [{"message": q1}, pointer(get(engine, "items"), "keys", "[0]")]).ok
    assert engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    ).ok
    assert engine.act("complete", {}).ok
    assert engine.confirm("u1", "m.a").ok
    assert engine.case.focus == ("m", "b")
    return engine


# --------------------------------------------------------------------------- G1: the quote canon (P1) and Q-H


def quoted(engine, passage, version=1):
    return x(engine, [{"quote": {"document": "o", "version": version, "passage": passage}}])


@clause("G1 passage")
def test_a_quote_matches_across_quote_dash_space_and_line_break_variants():
    engine = at_a()
    engine.add_document("u2", "o", "The bearer said “i is the one” – twice,\nand meant it.\n")
    assert quoted(engine, 'The bearer said "i is the one" - twice, and meant it.').ok
    assert quoted(engine, "The bearer said “i is the one” — twice, and meant it.").ok


@clause("G1 passage")
def test_letters_case_and_other_punctuation_must_match():
    engine = at_a()
    engine.add_document("u2", "o", "The bearer said that i is the one, twice.\n")
    assert reasons_of(quoted(engine, "the bearer said that i is the one, twice."), "G1")
    assert reasons_of(quoted(engine, "The bearer sayd that i is the one, twice."), "G1")
    assert quoted(engine, "The bearer said that i is the one, twice.").ok


@clause("G1 passage")
def test_a_non_breaking_space_is_a_space():
    engine = at_a()
    engine.add_document("u2", "o", "i\u00a0is the\u202fone.\n")
    assert quoted(engine, "i is the one.").ok


@clause("G1 passage")
def test_a_soft_hyphen_vanishes():
    engine = at_a()
    engine.add_document("u2", "o", "The record is long­standing and sound.\n")
    assert quoted(engine, "The record is longstanding and sound.").ok


@clause("G1 passage")
def test_a_quote_starts_and_ends_on_word_boundaries():
    engine = at_a()
    engine.add_document("u2", "o", "Then the other one said it was i all along.\n")
    assert reasons_of(quoted(engine, "hen the other one said"), "G1")
    assert reasons_of(quoted(engine, "the other one said it was i all alo"), "G1")
    assert quoted(engine, "the other one said it was i").ok


@clause("G1 passage")
def test_a_quote_of_fewer_than_five_words_must_be_whole_lines():
    engine = at_a()
    engine.add_document("u2", "o", "Line one.\ni is the one.\nA much longer line about other things.\n")
    assert reasons_of(quoted(engine, "the one."), "G1")
    assert quoted(engine, "i is the one.").ok
    assert quoted(engine, "Line one. i is the one.").ok


@clause("§1.2 stale")
def test_staleness_uses_the_same_quote_canon():
    engine = at_a()
    engine.add_document("u2", "o", "i is the “one”.\n")
    assert quoted(engine, 'i is the "one".').ok
    engine.add_document("u2", "o", 'i is the "one".\n')
    assert engine.case.stale("m.a.x") is False
    engine.add_document("u2", "o", "i is the two.\n")
    assert engine.case.stale("m.a.x") is True


@clause("G1 pointer")
def test_a_judgements_pointer_into_packaged_material_need_only_resolve():
    engine = at_a(material=TWO_ITEMS)
    ground = pointer(get(engine, "items", "h"), "data")
    q1 = engine.post("u1", "…").value
    assert x(engine, [ground, {"message": q1}]).ok


@clause("G1 pointer")
def test_a_facts_pointer_into_packaged_material_holds_its_value_a_field_or_an_id():
    doc = example()
    doc["stages"]["a"]["establish"]["f"] = {"fact": "…"}
    engine = at_a(doc=doc, material={"items": {"i": {"note": "seven", "children": {"j": {}}}}})
    item, items = get(engine, "items", "i"), get(engine, "items")

    def f(value, evidence):
        return engine.act(
            "establish",
            {"expectation": "m.a.f", "state": "assumed", "value": value, "evidence": [evidence], "change_reason": "…"},
        )

    assert reasons_of(f("eight", pointer(item, "data", "note")), "G1")
    assert f("seven", pointer(item, "data", "note")).ok
    assert f("i", pointer(items, "keys", "[0]")).ok  # an id is a value of the response's keys
    assert reasons_of(f("i", pointer(items, "data", "i")), "G1")  # the item's content is not its id


@clause("G1 pointer")
def test_a_pointer_that_does_not_resolve_is_refused_with_why_from_the_responses_own_shape():
    engine = at_a(material=TWO_ITEMS)
    served = get(engine, "items", "h")
    q1 = engine.post("u1", "…").value
    outcome = x(engine, [pointer(served, "items", "h", "children"), {"message": q1}])
    (reason,) = [r for r in outcome.reasons if r.startswith("G1")]
    assert "holds path, data, keys at its top level" in reason
    assert "starts inside the response" in reason and "not at the material's root" in reason
    deeper = x(engine, [pointer(served, "data", "children", "q"), {"message": q1}])
    (reason,) = [r for r in deeper.reasons if r.startswith("G1")]
    assert "resolves as far as ['data', 'children']" in reason and "no 'q'" in reason
    assert engine.case.result(served).resolve(["items", "h"]) is None  # explained, never resolved differently


@clause("G4")
def test_a_scalar_sent_as_a_list_is_refused_naming_the_one_string_form():
    doc = example()
    doc["stages"]["a"]["establish"]["n"] = {"fact": "…", "type": "number"}
    doc["stages"]["a"]["establish"]["t"] = {"fact": "…"}
    engine = at_a(doc=doc)
    q1 = engine.post("u1", "…").value
    for ref, value, form in (
        ("m.a.n", ["3"], 'one string, its decimal string such as "6"'),
        ("m.a.t", ["i"], "one string"),
        ("m.a.d", ["p"], "one string"),
    ):
        outcome = engine.act(
            "establish", {"expectation": ref, "state": "established", "value": value, "evidence": [{"message": q1}]}
        )
        assert any(r.startswith("G4") and "not a list" in r and form in r for r in outcome.reasons), (ref, outcome)
    listed = x(engine, [{"message": q1}], value="i")
    assert any(r.startswith("G4") and "a list value is an array of strings" in r for r in listed.reasons)
