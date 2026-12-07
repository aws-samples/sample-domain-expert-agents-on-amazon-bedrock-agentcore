"""The envelope's recorded material: listed by identity and read through read, targets' contracts, approved results,
the act check, result pointers, and the engine's call surface."""

import json

import pytest
from helpers import CONTRACTS, FixtureTarget, engine_with_case, op

from workflow_kernel.kernel import envelope
from workflow_kernel.kernel.guards import g10_journal_problems

clause = pytest.mark.clause


def at_b(target=None):
    engine = engine_with_case(target=target or FixtureTarget({"find": {"found": ["i"]}, "change": {"done": "yes"}}))
    engine.act("focus", {"stage": "m.a"})
    q1, q2 = engine.post("u1", "…").value, engine.post("u2", "p").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    )
    engine.act("complete", {})
    assert engine.confirm("u1", "m.a").ok and engine.case.focus == ("m", "b")
    return engine


def state(engine, message=None, speaker="u1"):
    msg = engine.case.message(message) if message else None
    return (
        envelope.request(engine.case, speaker=msg.member if msg else speaker, message=msg, now="2026-11-24T10:00:00Z")
        .messages[0]
        .text
    )


# --------------------------------------------------------------------------- A: results and held calls in E3


@clause("E3 results")
def test_the_state_lists_recorded_results_by_id_integration_operation_and_request():
    engine = at_b()
    result = engine.act(op("find"), {"q": "i"}).value["result"]
    text = state(engine)
    assert f'{result}: s.find {{"q": "i"}}' in text.split("recorded integration results:")[1]
    assert '"found"' not in text.split("recorded integration results:")[1].split("held calls")[0]


@clause("E3 results")
def test_the_state_lists_held_calls_by_id_integration_operation_request_and_approving_role():
    engine = at_b()
    held = engine.act(op("change"), {"to": "h"}).value["held"]
    text = state(engine)
    assert f'{held}: s.change {{"to": "h"}}, approved by r' in text.split("calls held for approval:")[1]
    engine.approve("u2", held)
    assert held not in state(engine).split("calls held for approval:")[1]


# --------------------------------------------------------------------------- B: messages, replies journaled


@clause("E3 messages")
def test_the_state_lists_the_messages_with_the_speakers_and_the_agents_last_reply_in_full():
    engine = at_b()
    engine.reply("I have recorded x and d.")
    q = engine.post("u2", "anything else?").value
    text = state(engine, q)
    listing = text.split("messages:")[1].split("recorded integration results:")[0]
    assert "by u1 at" in listing and "by agent at" in listing
    assert "anything else?" in text and "your last reply" in text and "I have recorded x and d." in text


@clause("§1.1 journal")
def test_the_agents_replies_are_journaled_as_messages_but_are_no_members_evidence():
    engine = at_b()
    reply = engine.reply("noted").value
    assert engine.case.message(reply).agent and engine.journal.events()[-1].kind == "message.posted"
    outcome = engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"message": reply}],
        },
    )
    assert not outcome.ok and any(r.startswith("G1") and "agent's own reply" in r for r in outcome.reasons)


def record_binding_the_agents_name():
    """A record (not one this engine writes) that binds a member under the agent's name, then holds a reply."""
    from helpers import opened_case

    r = opened_case()
    r.add("member.bound", member="agent", role="r", by="u1")
    r.add("message.posted", message="q1", agent="yes", text="p")
    return r


@clause("§1.1 journal")
def test_a_reply_is_no_members_evidence_even_where_a_record_binds_the_agents_name():
    from workflow_kernel.kernel.guards import g1_evidence

    case = record_binding_the_agents_name().case()
    assert any("agent's own reply" in p for p in g1_evidence(case, [{"message": "q1"}]))


# --------------------------------------------------------------------------- C: read messages and results


@clause("E4 read")
def test_messages_and_recorded_results_are_read_as_case_material_outside_e5():
    engine = at_b()
    result = engine.act(op("find"), {"q": "i"}).value["result"]
    q = engine.post("u2", "the text").value
    engine.act("focus", {"stage": "m.a"})  # stage a has no system integration
    assert engine.act("read", {"message": q}).value["text"] == "the text"
    assert engine.act("read", {"result": result}).value["response"] == {"found": ["i"]}
    assert not engine.act("read", {"message": q, "result": result}).ok


# --------------------------------------------------------------------------- D: targets' contracts


@clause("E2 contracts")
def test_each_declared_operation_is_shown_with_its_targets_contract_unchanged_and_marked():
    engine = at_b()
    active = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    for name in ("find", "change"):
        contract = CONTRACTS[name]
        assert f"operation m.s.{name}" in active and "(the target's own contract" in active
        assert contract["description"] in active and json.dumps(contract["input"], ensure_ascii=False) in active


@clause("E2 contracts")
def test_an_operation_the_method_does_not_declare_is_not_shown():
    target = FixtureTarget(contracts={**CONTRACTS, "erase": {"description": "Erases.", "input": {"type": "object"}}})
    engine = at_b(target)
    active = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    assert "Erases." not in active and "erase" not in [t.name.split("__")[-1] for t in envelope.tools(engine.case)]


@clause("G8 contracts")
def test_a_targets_contracts_are_recorded_with_its_version():
    engine = engine_with_case()
    recorded = [e for e in engine.journal.events() if e.kind == "contract.recorded" and e.data["system"] == "s"]
    assert len(recorded) == 1
    assert (recorded[0].data["system"], recorded[0].data["target"], recorded[0].data["version"]) == (
        "s",
        "fixture",
        "1",
    )
    assert json.loads(recorded[0].data["contracts"]) == CONTRACTS  # JSON text: canon 1 has no booleans


# --------------------------------------------------------------------------- E, F, G


@clause("G10")
def test_an_approved_calls_result_names_the_held_call():
    engine = at_b()
    held = engine.act(op("change"), {"to": "h"}).value["held"]
    result = engine.approve("u2", held).value["result"]
    assert engine.case.result(result).held == held


@clause("G10 act check")
def test_an_act_whose_request_misfits_the_published_input_schema_is_refused_before_it_is_held():
    target = FixtureTarget()
    engine = at_b(target)
    for request in ({"to": 5}, {"to": "5", "x": "y"}):
        outcome = engine.act(op("change"), request)
        assert not outcome.ok and outcome.reasons and not any(e.kind == "call.held" for e in engine.journal.events())
    assert target.calls == []


@clause("G10 act check")
def test_with_no_published_schema_nothing_is_checked():
    engine = at_b(FixtureTarget(contracts={}))
    assert "held" in engine.act(op("change"), {"anything": ["at", "all"]}).value


@clause("G10 act check")
def test_the_record_check_finds_a_held_call_that_misfits_the_recorded_contract():
    from helpers import opened_case

    r = opened_case()
    r.add("contract.recorded", system="s", target="fixture", version="1", contracts=json.dumps(CONTRACTS))
    r.add("focus.changed", stage="m.b", by="agent")
    r.add("call.held", call="h7", stage="m.b", integration="s", operation="change", request={"to": 5}, by="agent")
    assert any("seq 7" in p and "input schema" in p for p in g10_journal_problems(r.journal.events()))
    r = opened_case()
    unchecked = {"change": {"input": {"type": "object", "$ref": "#/defs/t"}}}
    r.add("contract.recorded", system="s", target="fixture", version="1", contracts=json.dumps(unchecked))
    r.add("focus.changed", stage="m.b", by="agent")
    r.add("call.held", call="h7", stage="m.b", integration="s", operation="change", request={"to": "h"}, by="agent")
    assert any("seq 7" in p and "$ref" in p for p in g10_journal_problems(r.journal.events()))


@clause("G1 pointer")
def test_a_facts_pointer_into_a_recorded_result_holds_the_facts_value():
    from helpers import example

    doc = example()
    doc["stages"]["a"]["establish"]["f"] = {"fact": "…", "type": "list"}
    doc["stages"]["a"]["integrations"] = ["k", "s"]
    engine = engine_with_case(doc=doc)
    engine.act("focus", {"stage": "m.a"})
    result = engine.act(op("find"), {"q": "i"}).value["result"]
    pointer = {"pointer": {"result": result, "path": ["found"]}}
    assert engine.act(
        "establish", {"expectation": "m.a.f", "state": "established", "value": ["i"], "evidence": [pointer]}
    ).ok
    assert not engine.act(
        "establish",
        {"expectation": "m.a.f", "state": "established", "value": ["h"], "evidence": [pointer], "change_reason": "…"},
    ).ok


# --------------------------------------------------------------------------- the engine's call surface


@clause("E4 operations")
def test_each_declared_operation_is_a_native_tool_with_the_targets_input_fields_top_level():
    engine = at_b()
    tools = {t.name: t for t in envelope.tools(engine.case)}
    assert "call" not in tools and {op("find"), op("change")} <= set(tools)
    assert tools[op("change")].schema["properties"] == CONTRACTS["change"]["input"]["properties"]
    assert "the target's own description" in tools[op("find")].description


@clause("E4 operations")
def test_the_tool_list_is_constant_per_case_and_e5_refuses_an_operation_outside_the_active_stage():
    engine = engine_with_case()
    before = envelope.tools(engine.case)
    engine.act("focus", {"stage": "m.a"})
    assert envelope.tools(engine.case) == before
    outcome = engine.act(op("find"), {"q": "i"})
    assert not outcome.ok and any(r.startswith("E5") for r in outcome.reasons)


SAMPLES = ["s", "6", 6, 6.5, True, None, [], ["s"], [6], {}, {"x": "y"}]


@clause("E4 parity")
def test_every_request_an_operations_published_input_excludes_is_refused_locally_and_nothing_accepted_is_excluded():
    from workflow_kernel.kernel import actions

    checked = 0
    for contracts in (CONTRACTS, {}):
        for name in ("find", "change"):
            fields = list((contracts.get(name) or {}).get("input", {}).get("properties", {})) + ["w"]
            requests = [*SAMPLES, *({field: sample} for field in fields for sample in SAMPLES)]
            for request in requests:
                target = FixtureTarget({"find": {"found": []}, "change": {}}, contracts=contracts)
                engine = at_b(target)
                admitted = not actions.check(request, actions.schemas(engine.case)[op(name)], "request")
                outcome = engine.act(op(name), request)
                if not admitted:
                    assert not outcome.ok and outcome.reasons[0].startswith("E4:"), (name, request)
                    assert target.calls == [] and not engine.case.held_calls, (name, request)
                if outcome.ok:
                    assert admitted, (name, request)
                checked += 1
    assert checked > 80


@clause("G10 act check")
def test_a_published_input_using_a_keyword_the_engine_cannot_check_passes_no_request_unchecked():
    contracts = {
        **CONTRACTS,
        "change": {**CONTRACTS["change"], "input": {**CONTRACTS["change"]["input"], "$ref": "#/defs/t"}},
    }
    target = FixtureTarget(contracts=contracts)
    engine = at_b(target)
    outcome = engine.act(op("change"), {"to": "h"})
    assert not outcome.ok and any("$ref" in r and "cannot check" in r for r in outcome.reasons)
    assert not engine.case.held_calls and target.calls == []


@clause("G10 act check")
def test_the_published_inputs_constraints_are_checked_as_written():
    schema = {
        "type": "object",
        "required": ["to", "n"],
        "additionalProperties": {"type": "string"},
        "properties": {
            "to": {"type": "string", "minLength": 2, "maxLength": 3, "pattern": "^h"},
            "n": {"type": "integer", "minimum": 1, "maximum": 2},
            "l": {"type": "array", "items": {"enum": ["a", "b"]}, "minItems": 1, "maxItems": 1},
            "c": {"const": "k"},
            "e": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "a": {"allOf": [{"type": "string"}, {"minLength": 2}]},
        },
    }
    contracts = {**CONTRACTS, "change": {"description": "…", "input": schema}}
    engine = at_b(FixtureTarget(contracts=contracts))
    good = {"to": "hh", "n": 1, "l": ["a"], "c": "k", "e": None, "a": "aa", "w": "free"}
    assert "held" in engine.act(op("change"), good).value
    for bad in (
        {"to": "h"},
        {"to": "hhhh"},
        {"to": "xx"},
        {"n": 0},
        {"n": 3},
        {"l": []},
        {"l": ["a", "b"]},
        {"l": ["z"]},
        {"c": "j"},
        {"e": 6},
        {"a": "x"},
        {"w": 6},
    ):
        outcome = engine.act(op("change"), {**good, **bad})
        assert not outcome.ok and outcome.reasons[0].startswith("E4:"), bad
    missing = engine.act(op("change"), {"to": "hh"})
    assert not missing.ok and any("needs n" in r for r in missing.reasons)


@clause("G8 contracts")
def test_a_targets_contracts_are_recorded_once_per_system_and_version():
    from helpers import example

    doc = example()
    doc["integrations"]["s2"] = {"system": "s", "read": ["find"]}
    engine = engine_with_case(doc=doc)
    assert len([e for e in engine.journal.events() if e.kind == "contract.recorded" and e.data["system"] == "s"]) == 1
    from helpers import method_files

    from workflow_kernel.kernel.syntax import MemoryFolder

    other = example()
    other["method"] = "m2"
    assert engine.join("u1", MemoryFolder(method_files(other))).ok  # a second method on the same system
    assert len([e for e in engine.journal.events() if e.kind == "contract.recorded" and e.data["system"] == "s"]) == 1


@clause("G8 contracts")
def test_a_contract_record_that_is_not_the_json_text_of_its_contracts_is_a_g8_finding():
    from helpers import opened_case

    from workflow_kernel.kernel.audit import audit

    for contracts in ("not json", json.dumps(["find"]), json.dumps({"find": "x"})):
        r = opened_case()
        r.add("contract.recorded", system="s", target="fixture", version="1", contracts=contracts)
        report = audit(r.store.lines())
        assert any(f.guard == "G8" and f.seq == 5 for f in report.findings), contracts


@clause("G5")
def test_the_agents_reply_closes_no_question():
    engine = at_b()
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.b.y"}], "text": "?"}).value
    reply = engine.reply("p").value
    engine.act("propose", {"question": question, "answer": "p", "basis": [{"message": reply}]})
    assert engine.case.question(question).state != "closed"


@clause("G5")
def test_the_record_check_finds_a_question_closed_on_the_agents_reply():
    from helpers import opened_case

    from workflow_kernel.kernel import guards
    from workflow_kernel.kernel.audit import audit

    r = opened_case()
    r.add("member.bound", member="agent", role="r", by="u1")
    r.add(
        "question.raised", question="t1", stage="m.a", owner="r", about=[{"expectation": "m.a.x"}], text="…", by="agent"
    )
    r.add("message.posted", message="q1", agent="yes", text="p")
    r.add("question.closed", question="t1", basis={"message": "q1"}, by="agent")
    assert any("t1" in p for p in guards.g5_problems(r.case()))
    assert any(f.guard == "G5" and f.seq == 8 for f in audit(r.store.lines()).findings)


@clause("G3")
def test_the_agents_reply_makes_no_one_a_decider_even_when_a_member_shares_its_name():
    from workflow_kernel.kernel.guards import deciders

    case = record_binding_the_agents_name().case()
    assert case.is_bound("agent", "r") and deciders(case, "r", [{"message": "q1"}]) == []


@clause("§3 rule 9")
def test_a_join_whose_bound_target_publishes_malformed_contracts_is_refused_and_records_nothing():
    from helpers import MemoryStore, TickingClock, method_files

    from workflow_kernel.kernel.engine import Engine
    from workflow_kernel.kernel.syntax import MemoryFolder

    for published in (["find"], {"find": "Finds."}, {"find": {"input": float("nan")}}):
        engine = Engine(MemoryStore(), TickingClock(), targets={"s": FixtureTarget(contracts=published)})
        engine.open_case("u1")
        head = engine.journal.head
        outcome = engine.join("u1", MemoryFolder(method_files()))
        assert not outcome.ok and any(r.startswith("§3 rule 9") for r in outcome.reasons), published
        assert engine.journal.head == head


# --------------------------------------------------------------------------- the agent's name is reserved (Q3)


@clause("§1.1 journal")
def test_no_one_opens_holds_is_bound_to_or_speaks_in_a_case_under_the_agents_name():
    from helpers import MemoryStore, TickingClock

    from workflow_kernel.kernel.engine import Engine

    fresh = Engine(MemoryStore(), TickingClock())
    assert not fresh.open_case("agent").ok and fresh.journal.head == 0
    engine = engine_with_case()
    head = engine.journal.head
    for outcome in (engine.bind("u1", "agent", "r"), engine.post("agent", "p"), engine.hand_over("u1", "agent")):
        assert not outcome.ok and any("the agent's name" in r for r in outcome.reasons)
    assert engine.journal.head == head


@clause("G8")
def test_the_audit_finds_a_record_that_gives_a_member_the_agents_name():
    from helpers import opened_case

    from workflow_kernel.kernel.audit import audit

    for kind, data in (
        ("member.bound", {"member": "agent", "role": "r", "by": "u1"}),
        ("message.posted", {"message": "q1", "member": "agent", "text": "p"}),
        ("case.handed_over", {"to": "agent", "by": "u1"}),
    ):
        r = opened_case()
        r.add(kind, **data)
        assert any(f.guard == "G8" and f.seq == 5 and "agent" in f.problem for f in audit(r.store.lines()).findings)


# --------------------------------------------------------------------------- the guidance governs (D)


@clause("E2 contracts")
def test_every_operation_tool_and_every_contract_shown_says_the_methods_guidance_governs():
    governs = "where it and the method's guidance differ, the guidance governs"
    for target in (FixtureTarget(), FixtureTarget(contracts={})):
        engine = at_b(target)
        operations = [t for t in envelope.tools(engine.case) if "__" in t.name]
        assert operations and all(governs in t.description for t in operations)
    active = envelope.request(at_b().case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    shown = active.split("\n")
    marks = [shown[i + 1] for i, line in enumerate(shown) if line.startswith("  operation ")]
    assert len(marks) == 4 and all(f"(the target's own contract, unchanged; {governs})" in m for m in marks)


# --------------------------------------------------------------------------- provider-valid tool names (Q4)

TOOL_NAME = r"[a-zA-Z0-9_-]{1,64}"


def tool_names_of(doc):
    engine = engine_with_case(doc=doc)
    return {t.name: t.description for t in envelope.tools(engine.case)}


@clause("E4 operations")
def test_colliding_operation_names_yield_valid_unique_names_deterministically():
    import re

    from helpers import example

    doc = example()  # m.s.x__y and m.s__x.y both read m__s__x__y in full
    doc["integrations"]["s"]["read"] = ["find", "x__y"]
    doc["integrations"]["s__x"] = {"system": "s", "read": ["y"]}
    doc["stages"]["b"]["integrations"] = ["k", "s", "s__x"]
    names = tool_names_of(doc)
    assert names == tool_names_of(doc)  # deterministic
    assert all(re.fullmatch(TOOL_NAME, n) for n in names) and len(names) == len(set(names)) == 14
    assert op("find") in names and "m__s__x__y" not in names  # unique names kept whole; the colliding pair is not
    for dotted in ("m.s.x__y", "m.s__x.y"):
        (described,) = [n for n, d in names.items() if d.startswith(f"Call {dotted},")]
        assert described.startswith("m__s__x__y_")


@clause("E4 operations")
def test_an_operation_name_past_the_providers_limit_yields_a_valid_name_and_the_join_stands():
    import re

    from helpers import example

    long = "o" * 70
    doc = example()
    doc["integrations"]["s"]["read"] = ["find", long]
    names = tool_names_of(doc)
    (shortened,) = [n for n, d in names.items() if d.startswith(f"Call m.s.{long},")]
    assert re.fullmatch(TOOL_NAME, shortened) and shortened.startswith("m__s__ooo")
    assert shortened in tool_names_of(doc) and len(names) == 13  # deterministic, and the join stood


@clause("E4 operations")
def test_a_shortened_name_never_takes_a_name_already_in_use_and_ignores_declaration_order():
    import hashlib
    import re

    from workflow_kernel.kernel.actions import tool_names

    digest = hashlib.sha256(b"m.s.x__y").hexdigest()[:8]
    declared = [("m", "s", "x__y"), ("m", "s__x", "y"), ("m", "s", f"x__y_{digest}")]  # the third takes the
    names = tool_names(declared)  # first's short name
    assert names[declared[2]] == f"m__s__x__y_{digest}" and len(set(names.values())) == 3
    assert all(re.fullmatch(TOOL_NAME, n) for n in names.values())
    assert tool_names(reversed(declared)) == names
