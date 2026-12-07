"""§4 Dynamic semantics through the engine: E4 actions and host acts, each refused with every reason (E4).

Covers the focus rules (§1.4), question transitions (§1.3, G5), decisions (G3), completion and confirmation (G6),
and scope (E5, G10's scope half).
"""

import pytest
from helpers import FixtureTarget, engine_with_case, op

clause = pytest.mark.clause


def worked(engine):
    """Focus a; establish x from u1's message and decision d from u2's (role r)."""
    q1 = engine.post("u1", "x is i").value
    q2 = engine.post("u2", "p").value
    assert engine.act("focus", {"stage": "m.a"}).ok
    x = engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    d = engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    )
    assert x.ok and d.ok, (x.reasons, d.reasons)
    return q1, q2


# --------------------------------------------------------------------------- E4: refusals


@clause("E4")
def test_an_action_is_refused_with_every_reason():
    engine = engine_with_case()
    outcome = engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "recommended",
            "value": ["i"],
            "evidence": [{"message": "nowhere"}],
            "reading": "none",
        },
    )
    assert not outcome.ok and len(outcome.reasons) >= 3
    assert engine.case.claim("m.a.x") is None


@clause("E4")
def test_arguments_that_fail_the_action_schema_are_refused_not_fatal():
    engine = engine_with_case()
    assert not engine.act("focus", {"stage": 3}).ok
    assert not engine.act("establish", "not a map").ok
    assert not engine.act("fly", {}).ok
    assert not engine.act("focus", {"stage": "m.a", "colour": "…"}).ok
    assert engine.act("focus", {"stage": "m.a"}).ok
    q1 = engine.post("u1", "…").value
    unknown = engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"message": q1}],
            "colour": "…",
        },
    )
    assert not unknown.ok and engine.case.claim("m.a.x") is None


# --------------------------------------------------------------------------- §1.4 focus rules


@clause("§1.4 focus")
def test_new_claims_and_questions_only_in_the_active_stage():
    engine = engine_with_case()
    q1 = engine.post("u1", "…").value
    assert not engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    ).ok
    assert not engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).ok
    engine.act("focus", {"stage": "m.a"})
    assert engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).ok


@clause("§1.4 focus")
def test_an_existing_claim_changes_only_in_the_active_stage():
    engine = engine_with_case()
    q1, _ = worked(engine)
    engine.act("complete", {})
    assert engine.confirm("u1", "m.a").ok
    assert engine.case.focus == ("m", "b")
    assert not engine.act("retract", {"claim": "m.a.x", "reason": "…"}).ok
    engine.act("focus", {"stage": "m.a"})
    assert engine.act("retract", {"claim": "m.a.x", "reason": "…"}).ok


@clause("§1.4 focus")
def test_an_answer_is_recorded_whatever_the_focus_and_does_not_move_it():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).value
    worked(engine)
    engine.act("complete", {})
    assert not engine.confirm("u1", "m.a").ok  # the question is open (G6 clause 3)
    answer = engine.post("u2", "i").value
    engine.act("focus", {"stage": "m.a"})
    assert engine.act("propose", {"question": question, "answer": "i", "basis": [{"message": answer}]}).ok
    assert engine.case.question(question).state == "closed" and engine.case.focus == ("m", "a")


@clause("§1.4 focus")
def test_completing_the_active_stage_makes_the_next_open_stage_of_its_method_active():
    engine = engine_with_case()
    worked(engine)
    assert engine.act("complete", {}).ok
    assert engine.case.focus == ("m", "a")
    assert engine.confirm("u1", "m.a").ok
    assert engine.case.focus == ("m", "b")


@clause("§1.4 focus")
def test_a_waiting_stage_cannot_be_focused():
    engine = engine_with_case()
    outcome = engine.act("focus", {"stage": "m.b"})
    assert not outcome.ok and any("waiting" in r for r in outcome.reasons)


@clause("§1.4 method done")
def test_deliver_is_refused_before_the_method_is_done():
    engine = engine_with_case()
    outcome = engine.act("deliver", {"parts": {"summary": "…"}})
    assert not outcome.ok and any("deliver is refused" in r for r in outcome.reasons)


# --------------------------------------------------------------------------- §1.3 and G5


@clause("G5")
def test_a_proposal_on_a_message_of_the_owning_role_closes_the_question():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).value
    answer = engine.post("u2", "i").value
    assert engine.act("propose", {"question": question, "answer": "i", "basis": [{"message": answer}]}).ok
    assert engine.case.question(question).state == "closed"


@clause("G5")
def test_other_material_only_proposes_an_answer():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).value
    engine.add_document("u2", "o", "i is the one.\n")
    from_user = engine.post("u1", "i").value
    quote = {"quote": {"document": "o", "version": 1, "passage": "i is the one."}}
    assert engine.act("propose", {"question": question, "answer": "i", "basis": [quote]}).ok
    assert engine.case.question(question).state == "answer proposed"
    assert engine.act("propose", {"question": question, "answer": "i", "basis": [{"message": from_user}]}).ok
    assert engine.case.question(question).state == "answer proposed"


@clause("G5")
def test_the_stage_confirmer_ratifies_proposed_answers_when_confirming():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).value
    engine.add_document("u2", "o", "i is the one.\n")
    quote = {"quote": {"document": "o", "version": 1, "passage": "i is the one."}}
    engine.act("propose", {"question": question, "answer": "i", "basis": [quote]})
    worked(engine)
    assert engine.act("complete", {}).ok
    assert engine.confirm("u1", "m.a").ok
    assert engine.case.question(question).state == "closed"
    assert engine.case.question(question).closure["basis"].keys() == {"confirmation"}


@clause("G5")
def test_a_closed_question_takes_no_further_proposal():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "…"}).value
    answer = engine.post("u2", "i").value
    engine.act("propose", {"question": question, "answer": "i", "basis": [{"message": answer}]})
    assert not engine.act("propose", {"question": question, "answer": "h", "basis": [{"message": answer}]}).ok


# --------------------------------------------------------------------------- G3 and G6 through the engine


@clause("G3")
def test_a_decision_from_outside_the_deciding_role_is_refused_and_a_taken_one_records_its_decider():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    from_user = engine.post("u1", "p").value
    outcome = engine.act(
        "establish",
        {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": from_user}]},
    )
    assert not outcome.ok and any("G3" in r for r in outcome.reasons)
    from_r = engine.post("u2", "p").value
    assert engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": from_r}]}
    ).ok
    assert engine.case.claim("m.a.d").current.decided_by == "u2"


@clause("G6")
def test_complete_is_refused_until_clauses_1_to_4_hold_and_then_presents_the_stage():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    outcome = engine.act("complete", {})
    assert not outcome.ok and any("clause 1" in r for r in outcome.reasons)
    worked(engine)
    assert engine.act("complete", {}).ok
    assert engine.case.presented(("m", "a")) is not None


@clause("G6")
def test_only_a_member_of_the_confirm_role_confirms_what_was_presented():
    engine = engine_with_case()
    assert not engine.confirm("u1", "m.a").ok  # not presented
    q1, _ = worked(engine)
    engine.act("complete", {})
    assert not engine.confirm("u2", "m.a").ok  # u2 is not bound to user
    engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"message": q1}],
            "change_reason": "…",
        },
    )
    assert not engine.confirm("u1", "m.a").ok  # changed since it was presented
    engine.act("complete", {})
    assert engine.confirm("u1", "m.a").ok


# --------------------------------------------------------------------------- E5 and G10 (scope)


@clause("E5")
def test_only_the_active_stages_integrations_can_be_called():
    target = FixtureTarget()
    engine = engine_with_case(target=target)
    assert not engine.act(op("find"), {}).ok
    engine.act("focus", {"stage": "m.a"})
    outcome = engine.act(op("find"), {})
    assert not outcome.ok and any("E5" in r for r in outcome.reasons)
    assert target.calls == []


@clause("E5")
def test_a_call_in_scope_is_recorded_with_its_target_and_version():
    target = FixtureTarget()
    engine = engine_with_case(target=target)
    worked(engine)
    engine.act("complete", {})
    engine.confirm("u1", "m.a")
    outcome = engine.act(op("find"), {"q": "i"})
    assert outcome.ok, outcome.reasons
    result = engine.case.result(outcome.value["result"])
    assert (result.target, result.target_version, result.response) == ("fixture", "1", {"found": ["i"]})
    assert result.stage == "m.b" and target.calls == [("find", {"q": "i"})]


@clause("E5")
def test_an_operation_not_named_by_the_integration_is_refused():
    engine = engine_with_case()
    worked(engine)
    engine.act("complete", {})
    engine.confirm("u1", "m.a")
    outcome = engine.act(op("erase"), {})  # an undeclared operation has no tool
    assert not outcome.ok and any(r.startswith("E4: there is no action") for r in outcome.reasons)


@clause("E5")
def test_packaged_material_outside_the_active_stages_integrations_cannot_be_called():
    from helpers import example

    doc = example()
    doc["stages"]["a"]["integrations"] = []
    engine = engine_with_case(doc=doc)
    engine.act("focus", {"stage": "m.a"})
    outcome = engine.act(op("get", integration="k"), {"path": ["items", "i"]})
    assert not outcome.ok and any("E5" in r for r in outcome.reasons)
    assert engine.case.results == ()


@clause("E5")
def test_packaged_material_is_a_call_recorded_like_any_other_and_documents_are_case_material():
    engine = engine_with_case()
    engine.add_document("u2", "o", "…")
    assert engine.act("read", {"document": "o"}).ok
    assert not engine.act(op("get", integration="k"), {"path": ["items", "i"]}).ok  # no stage is active
    engine.act("focus", {"stage": "m.a"})
    outcome = engine.act(op("get", integration="k"), {"path": ["items", "i"]})
    assert outcome.ok and outcome.value["response"] == {
        "path": ["items", "i"],
        "data": {"children": {"j": {}}},
        "keys": ["children"],
    }
    recorded = engine.case.result(outcome.value["result"])
    assert (recorded.integration, recorded.operation, recorded.target) == ("k", "get", "packaged-material")
    item = {"method": "m", "integration": "k", "collections": ["items"], "parents": [], "item": "i"}
    assert not engine.act("read", {"knowledge": item}).ok  # read has no knowledge form


# --------------------------------------------------------------------------- host acts


@clause("§1.1 member")
def test_only_the_case_admin_joins_methods_and_binds_members():
    engine = engine_with_case()
    assert not engine.bind("u2", "u3", "r").ok
    assert not engine.bind("u1", "u3", "nobody").ok
    assert engine.bind("u1", "u3", "r").ok
    assert engine.hand_over("u1", "u3").ok
    assert not engine.bind("u1", "u4", "r").ok


@clause("§1.4 joins")
def test_a_method_joins_by_an_act_of_the_case_admin_and_must_validate():
    from helpers import example, method_files

    from workflow_kernel.kernel.syntax import MemoryFolder

    engine = engine_with_case()
    doc = example()
    doc["method"] = "n"
    assert not engine.join("u2", MemoryFolder(method_files(doc))).ok
    doc["stages"]["b"]["confirm"] = "q"
    outcome = engine.join("u1", MemoryFolder(method_files(doc)))
    assert not outcome.ok and any("rule 2" in r for r in outcome.reasons)
    assert engine.case.focus is None and engine.case.method("n") is None


@clause("§1.1 document")
def test_a_document_is_material_a_member_brings():
    engine = engine_with_case()
    assert not engine.add_document("u9", "o", "…").ok
    assert engine.add_document("u2", "o", "…").ok


@clause("§1.1")
def test_a_failed_call_is_recorded_listed_and_read_as_failed():
    from workflow_kernel.kernel import envelope

    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    failed = engine.act(op("get", integration="k"), {"path": ["nothing"]}).value
    (event,) = [e for e in engine.journal.events() if e.kind == "call.recorded"]
    assert event.data["failed"] == "yes" and "response" not in event.data and "nothing" in event.data["error"]
    state = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").messages[0].text
    assert f'{failed["result"]}: k.get {{"path": ["nothing"]}} (failed: ' in state
    read = engine.act("read", {"result": failed["result"]}).value
    assert read["failed"] == "yes" and "response" not in read
