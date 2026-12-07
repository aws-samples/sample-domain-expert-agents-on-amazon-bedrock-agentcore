"""E4 and the envelope together: every handle shown is accepted verbatim, the tool schemas and the engine agree,
nothing is coerced, an agent that knows only the envelope completes a method, and that run exercises every action
and every integration kind."""

import json

import pytest
from envelope_agent import EnvelopeAgent, Seen
from helpers import (
    CONTRACTS,
    FixtureTarget,
    MemoryStore,
    TickingClock,
    engine_with_case,
    item_of_example,
    method_files,
    op,
    packaged,
)

from workflow_kernel.kernel import actions, envelope, stages
from workflow_kernel.kernel.engine import Engine
from workflow_kernel.kernel.syntax import MemoryFolder
from workflow_kernel.kernel.turns import run_turn

clause = pytest.mark.clause

TWO = {"items": {"i": {"children": {"j": {}, "l": {}}}, "h": {"children": {"o": {}}}}}


def seen(engine, message=None):
    msg = engine.case.message(message) if message else None
    return Seen(
        envelope.request(engine.case, speaker=msg.member if msg else "u1", message=msg, now="2026-11-24T10:00:00Z")
    )


# --------------------------------------------------------------------------- handles round-trip verbatim


@clause("E4 handles")
def test_every_handle_the_envelope_shows_is_accepted_verbatim_by_its_action():
    engine = engine_with_case(material=TWO, target=FixtureTarget({"find": {"found": ["i"]}, "change": {}}))
    view = seen(engine)
    ((stage, _),) = [p for p in view.progress() if p[1] == "open"]
    assert engine.act("focus", {"stage": stage}).ok  # stage ref from progress
    engine.add_document("u2", "o", "i is the one.\n")
    q = engine.post("u2", "p").value
    view = seen(engine, q)
    for ref, _, tool in view.operations():  # operation tools and their input
        assert engine.act(tool, view.required_arguments(tool)).ok, ref
    ((doc, version),) = view.documents()  # document name and version
    assert engine.act("read", {"document": doc, "version": int(version)}).ok
    refs = {e["ref"]: e for e in view.expectations()}  # expectation refs
    x, d = [r for r in refs if r.endswith(".x")][0], [r for r in refs if r.endswith(".d")][0]
    msg_id = view.message()[0]  # message id
    assert engine.act(
        "establish",
        {"expectation": x, "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": msg_id}]},
    ).ok
    asked = engine.act("ask", {"owner": "r", "about": [{"expectation": d}], "text": "?"})
    view = seen(engine, q)
    ((qid, _, owner, about),) = view.questions()  # question id
    assert engine.act("propose", {"question": qid, "answer": "p", "basis": [{"message": msg_id}]}).ok
    ((cid, rev, _),) = [c for c in view.claims_of_active() if c[0] == x]  # claim id and revision
    assert engine.act(
        "establish",
        {
            "expectation": d,
            "state": "established",
            "value": "p",
            "evidence": [{"message": msg_id}, {"claim": {"id": cid, "revision": int(rev)}}],
        },
    ).ok
    assert engine.act("retract", {"claim": cid, "reason": "…"}).ok
    assert asked.ok and owner == "r" and about == d


@clause("E4 handles")
def test_operations_and_attribute_names_shown_are_accepted_verbatim():
    engine = engine_with_case(target=FixtureTarget({"find": {"found": ["i"]}, "change": {}}))
    agent_reached_b(engine)
    view = seen(engine, engine.post("u2", "…").value)
    (_, read, find), (_, act, change) = [o for o in view.operations() if o[0].startswith("m.s.")]  # operation tools
    assert (read, act) == ("read", "act")
    result = engine.act(find, {}).value["result"]
    held = engine.act(change, {}).value["held"]
    view = seen(engine, engine.post("u2", "…").value)
    assert view.recorded() == [result] and engine.act("read", {"result": result}).ok  # result ids
    listed = [m for m, _ in view.listed_messages()]  # message ids
    assert listed and all(engine.act("read", {"message": m}).ok for m in listed)
    assert f"{held}: " in view.state.split("calls held for approval:")[1]
    (y,) = [e["ref"] for e in view.expectations()]
    ((attribute, _, _),) = view.attributes(y)  # attribute name
    msg = view.message()[0]
    assert engine.act(
        "establish",
        {
            "expectation": y,
            "record": "i",
            "attribute": attribute,
            "state": "absent",
            "reading": "unknown",
            "reasons": "…",
            "evidence": [{"message": msg}],
        },
    ).ok


def agent_reached_b(engine):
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
    assert engine.confirm("u1", "m.a").ok


# --------------------------------------------------------------------------- schema–engine parity

SAMPLES = ["s", "6", 6, 6.5, True, None, [], ["s"], [6], {}, {"x": "y"}]


def base_arguments(engine):
    msg = engine.post("u1", "…").value
    return {
        "establish": {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"message": msg}],
        },
        "retract": {"claim": "m.a.x", "reason": "…"},
        "ask": {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "?"},
        "propose": {"question": "q0", "answer": "p", "basis": [{"message": msg}]},
        "read": {"document": "o"},
        "complete": {},
        "focus": {"stage": "m.a"},
        "deliver": {"method": "m", "parts": {"summary": "…"}},
    }


@clause("E4 parity")
def test_every_value_a_schema_excludes_is_refused_locally_and_nothing_accepted_is_excluded():
    checked = 0
    for action in actions.NAMES:
        params = list(actions.schemas()[action]["properties"]) or [None]
        for param in params:
            for sample in SAMPLES:
                target = FixtureTarget()
                engine = engine_with_case(target=target)
                engine.act("focus", {"stage": "m.a"})
                engine.add_document("u2", "o", "…")
                args = dict(base_arguments(engine)[action])
                if param is not None:
                    args[param] = sample
                admitted = not actions.check(args, actions.schemas(engine.case)[action], "arguments")
                outcome = engine.act(action, args)
                if not admitted:
                    assert not outcome.ok and outcome.reasons and outcome.reasons[0].startswith("E4:"), (action, args)
                    assert target.calls == [], (action, args)
                if outcome.ok:
                    assert admitted, (action, args)
                checked += 1
    assert checked > 300


# --------------------------------------------------------------------------- no coercion


@clause("E4 no coercion")
def test_a_json_encoded_string_of_a_valid_argument_is_refused_with_its_shape():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    arguments = base_arguments(engine)
    for action, args in arguments.items():
        schema = actions.schemas(engine.case)[action]
        for param, value in args.items():
            kind = schema["properties"][param].get("type")
            if kind not in ("object", "array") and "oneOf" not in schema["properties"][param]:
                continue
            outcome = engine.act(action, {**args, param: json.dumps(value)})
            assert not outcome.ok and any("not a string" in r for r in outcome.reasons), (action, param)


@clause("E4 no coercion")
def test_a_number_where_its_decimal_string_is_required_is_refused_never_converted():
    from helpers import example

    doc = example()
    doc["stages"]["a"]["establish"]["n"] = {"fact": "…", "type": "number"}
    engine = engine_with_case(doc=doc)
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u1", "six").value
    as_number = engine.act(
        "establish", {"expectation": "m.a.n", "state": "established", "value": 6, "evidence": [{"message": q}]}
    )
    assert not as_number.ok and any("not a number" in r for r in as_number.reasons)
    as_list_text = engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": '["i"]',
            "reasons": "…",
            "evidence": [{"message": q}],
        },
    )
    assert not as_list_text.ok and any(r.startswith("G4:") for r in as_list_text.reasons)
    assert engine.act(
        "establish", {"expectation": "m.a.n", "state": "established", "value": "6", "evidence": [{"message": q}]}
    ).ok


@clause("E4 no coercion")
def test_a_string_request_is_refused_before_any_target_is_invoked():
    target = FixtureTarget()
    engine = engine_with_case(target=target)
    agent_reached_b(engine)
    outcome = engine.act(op("find"), '{"q": "i"}')
    assert not outcome.ok and any("request is {q: a string}, not a string" in r for r in outcome.reasons)
    outcome = engine.act(op("find"), {"q": '"i"'})  # a string field takes the string as it is, never decoded
    assert outcome.ok and target.calls == [("find", {"q": '"i"'})]
    unpublished = FixtureTarget(contracts={})
    engine = engine_with_case(target=unpublished)
    agent_reached_b(engine)
    outcome = engine.act(op("find"), '{"q": "i"}')
    assert not outcome.ok and any("request is a JSON object, not a string" in r for r in outcome.reasons)
    assert unpublished.calls == []


# --------------------------------------------------------------------------- an envelope-only agent, and coverage


def envelope_only_run():
    target = FixtureTarget({"find": {"found": ["i"]}, "change": {"done": "yes"}})
    engine = Engine(MemoryStore(), TickingClock(), targets={"s": target, "k": packaged(TWO)})
    engine.open_case("u1")
    engine.join("u1", MemoryFolder(method_files(item_of_example(), TWO)))
    engine.bind("u1", "u1", "user")
    engine.bind("u1", "u2", "r")
    agent = EnvelopeAgent()
    engine.add_document("u2", "o", "a document\n")
    for turn in range(14):
        member = ("u1", "u2")[turn % 2]
        message = engine.post(member, "p" if member == "u2" else "go on").value
        run_turn(engine, agent, message, cap=40)
        for joined in engine.case.methods:
            for stage in joined.method.stages:
                key = (joined.name, stage.name)
                if engine.case.presented(key) and not stages.done(engine.case, *key):
                    for m in engine.case.members_of(stage.confirm):
                        engine.confirm(m, f"{key[0]}.{key[1]}")
        for event in engine.journal.events():
            if event.kind == "call.held" and engine.case.held(event.data["call"]).approved_by is None:
                engine.approve("u2", event.data["call"])
        if engine.case.deliveries("m"):
            break
    return engine, agent, target


@clause("§1.5 envelope only")
def test_an_agent_that_knows_only_the_envelope_completes_every_stage_and_delivers():
    engine, agent, target = envelope_only_run()
    assert stages.method_done(engine.case, "m") and engine.case.deliveries("m")
    assert ("change", {}) in target.calls and ("find", {}) in target.calls
    assert engine.case.claim("m.b.y[i].z").current.value == "j"


@clause("§1.5 envelope only")
def test_the_envelope_only_run_exercises_every_action_and_every_operation():
    engine, agent, target = envelope_only_run()
    k = {op("get", integration="k"), op("outline", integration="k")}
    assert (
        set(agent.calls)
        == {t.name for t in envelope.tools(engine.case)}
        == {*actions.NAMES, op("find"), op("change"), *k}
    )
    assert agent.read_forms == {"document", "message", "result"}
    gets = [r for r in engine.case.results if r.integration == "k" and r.operation == "get"]
    assert {tuple(r.request["path"]) for r in gets} >= {("items",), ("items", "i", "children")}  # nested members too
    kinds = {e.kind for e in engine.journal.events()}
    assert {"call.recorded", "call.held", "call.approved"} <= kinds


@clause("E4 parity")
def test_every_field_is_typed_by_the_term_the_specification_fixes():
    engine = engine_with_case()
    schemas = actions.schemas(engine.case)
    evidence = schemas["establish"]["properties"]["evidence"]["items"]["oneOf"]
    assert [next(iter(form["properties"])) for form in evidence] == ["message", "quote", "pointer", "claim"]
    assert schemas["propose"]["properties"]["basis"]["items"]["oneOf"] == evidence
    about = schemas["ask"]["properties"]["about"]["items"]["oneOf"]
    assert [next(iter(form["properties"])) for form in about] == ["expectation", "claim"]
    assert set(schemas["deliver"]["properties"]["parts"]["properties"]) == {"summary"}
    assert "call" not in schemas and schemas[op("change")] == CONTRACTS["change"]["input"]  # the published input
    assert actions.schemas(engine_with_case(target=FixtureTarget(contracts={})).case)[op("find")] == {"type": "object"}
    value = schemas["establish"]["properties"]["value"]
    assert value["type"] == ["string", "array", "null"] and "decimal string" in value["description"]
    assert "ONE string, never an array" in value["description"]  # the union invites ["x"]; the text says no

    def shapes(schema):
        if isinstance(schema, dict):
            return {k: shapes(v) for k, v in schema.items() if k != "description"}
        return [shapes(v) for v in schema] if isinstance(schema, list) else schema

    tools = {t.name: t.schema for t in envelope.tools(engine.case)}
    assert set(tools) == set(schemas) and all(shapes(tools[n]) == shapes(schemas[n]) for n in tools)  # what E4 checks
