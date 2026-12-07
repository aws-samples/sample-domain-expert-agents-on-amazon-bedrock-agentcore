"""§1.5 The agent envelope (E1–E6), rendered from state, and the turn loop over the model port."""

import pytest
from helpers import engine_with_case

from workflow_kernel.adapters.scripted import Scripted, call, say
from workflow_kernel.kernel import envelope
from workflow_kernel.kernel.turns import run_turn

clause = pytest.mark.clause


def started(doc=None):
    engine = engine_with_case(doc=doc)
    engine.act("focus", {"stage": "m.a"})
    return engine


# --------------------------------------------------------------------------- E1–E4


@clause("E1")
def test_the_map_gives_purpose_guidance_roles_and_every_stages_goal_and_state():
    engine = started()
    request = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    text = "\n".join(request.system) + request.messages[0].text
    for fragment in ("method m", "purpose: …", "role r: …", "role user", "stage m.a", "stage m.b", "goal: …"):
        assert fragment in text
    assert "a: active" in request.messages[0].text and "b: waiting" in request.messages[0].text


@clause("E2")
def test_the_active_stage_is_given_in_full():
    from helpers import item_of_example

    engine = started(item_of_example())
    active = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    for fragment in (
        "active stage m.a",
        "m.a.x: judgement …",
        "type list",
        "item_of k: each element held by a pointer",
        "m.a.d: decision …",
        "options p, q",
        "by r",
        "integrations: k (system: read get, outline)",
        "operation m.k.get (read; tool m__k__get)",
        "operation m.k.outline",
    ):
        assert fragment in active
    engine_none = engine_with_case()
    assert (
        "no stage is active"
        in envelope.request(engine_none.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    )


@clause("E3")
def test_the_state_gives_claims_citable_claims_open_questions_documents_progress_time_and_speaker():
    engine = started()
    q1 = engine.post("u1", "x is i").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    engine.add_document("u2", "o", "…")
    state = (
        envelope.request(engine.case, speaker="u2", message=engine.case.message(q1), now="2026-11-24T10:07:00Z")
        .messages[0]
        .text
    )
    for fragment in (
        "claims of the active stage",
        "m.a.x",
        "citable claims",
        "open questions",
        "p or q?",
        "owner r",
        "documents",
        "o version 1",
        "progress",
        "waits on r",
        "time: 2026-11-24T10:07Z",
        "speaking: u2 (r)",
        "x is i",
    ):
        assert fragment in state


@clause("E4")
def test_the_actions_are_e4s_with_call_as_one_tool_per_declared_operation_constant_per_case():
    base = ["establish", "retract", "ask", "propose", "read", "complete", "focus", "deliver"]
    assert [t.name for t in envelope.tools()] == base
    from helpers import engine_with_case, op

    engine = engine_with_case()
    assert [t.name for t in envelope.tools(engine.case)] == [
        *base,
        op("get", integration="k"),
        op("outline", integration="k"),
        op("find"),
        op("change"),
    ]
    assert envelope.tools(engine.case) == envelope.tools(engine.case)


@clause("E1")
def test_stable_parts_come_first_and_only_the_tail_changes_with_state_and_time():
    engine = started()
    before = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    q1 = engine.post("u1", "…").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    after = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T11:59:59Z")
    assert before.tools == after.tools and before.system == after.system
    assert before.messages[0].text != after.messages[0].text
    assert not any("2026-11-24T" in block for block in after.system)


# --------------------------------------------------------------------------- the turn loop and E6


@clause("E4")
def test_several_calls_in_one_reply_are_applied_in_order_and_a_refusal_does_not_end_the_turn():
    engine = started()
    q1 = engine.post("u1", "x is i").value
    agent = Scripted(
        [
            call(
                ("focus", {"stage": 3}),
                (
                    "establish",
                    {
                        "expectation": "m.a.x",
                        "state": "established",
                        "value": ["i"],
                        "reasons": "…",
                        "evidence": [{"message": q1}],
                    },
                ),
            ),
            say("done"),
        ]
    )
    result = run_turn(engine, agent, q1)
    assert result.reply == "done" and result.steps == 2
    assert engine.case.claim("m.a.x").current.value == ["i"]
    assert [r.ok for r in result.outcomes] == [False, True]
    assert "arguments.stage is a string, not a number" in agent.requests[1].messages[-1].results[0].content


@clause("E6")
def test_the_speaker_who_owns_an_open_question_gets_one_more_step():
    engine = started()
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    answer = engine.post("u2", "p").value
    agent = Scripted(
        [
            say("thanks"),
            call(("propose", {"question": question, "answer": "p", "basis": [{"message": answer}]})),
        ]
    )
    result = run_turn(engine, agent, answer)
    assert result.e6 and result.steps == 2
    assert engine.case.question(question).state == "closed"
    assert question in agent.requests[1].messages[-1].text


@clause("E6")
def test_the_extra_step_comes_at_most_once_per_turn():
    engine = started()
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    answer = engine.post("u2", "p").value
    agent = Scripted([say("thanks"), say("still thinking"), say("never asked")])
    result = run_turn(engine, agent, answer)
    assert result.steps == 2 and result.reply == "still thinking"


@clause("E6")
def test_no_extra_step_for_a_speaker_who_owns_no_open_question():
    engine = started()
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    message = engine.post("u1", "hello").value
    result = run_turn(engine, Scripted([say("hi")]), message)
    assert not result.e6 and result.steps == 1


@clause("E6")
def test_an_answer_proposed_still_counts_as_open():
    engine = started()
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    engine.add_document("u2", "o", "p it is.\n")
    engine.act(
        "propose",
        {
            "question": question,
            "answer": "p",
            "basis": [{"quote": {"document": "o", "version": 1, "passage": "p it is."}}],
        },
    )
    message = engine.post("u2", "yes").value
    result = run_turn(engine, Scripted([say("noted"), say("…")]), message)
    assert result.e6


@clause("E6")
def test_a_question_raised_after_the_message_does_not_trigger():
    engine = started()
    message = engine.post("u2", "p").value
    agent = Scripted(
        [call(("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})), say("asked")]
    )
    result = run_turn(engine, agent, message)
    assert not result.e6 and result.reply == "asked"


@clause("E4")
def test_a_turn_ends_at_its_step_cap_and_its_reply_is_journaled_as_the_agents_message():
    engine = started()
    message = engine.post("u1", "…").value
    agent = Scripted([call(("focus", {"stage": "m.a"}))] * 10)
    seen = []
    result = run_turn(engine, agent, message, cap=3, observer=seen.append)
    assert result.ended == "cap" and result.steps == 3
    head = engine.journal.head
    run_turn(engine, Scripted([say("a reply")]), message, observer=seen.append)
    last = engine.journal.events()[-1]
    assert engine.journal.head == head + 1 and last.kind == "message.posted"
    assert (last.data["agent"], last.data["text"]) == ("yes", "a reply") and "member" not in last.data
    assert any(e["kind"] == "reply" and e["text"] == "a reply" for e in seen)
    run_turn(engine, Scripted([say("  ")]), message)
    assert engine.journal.head == head + 1  # a blank reply is no message


@clause("E1")
def test_the_map_block_does_not_change_as_stages_change_state():
    from helpers import engine_with_case as fresh

    engine = fresh()
    before = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    engine.act("focus", {"stage": "m.a"})
    q1 = engine.post("u1", "…").value
    q2 = engine.post("u2", "p").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    )
    engine.act("complete", {})
    assert engine.confirm("u1", "m.a").ok
    after = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    assert before.system[:2] == after.system[:2]
    assert "m.a: done" in after.messages[0].text and "m.b: active" in after.messages[0].text


@clause("E3")
def test_only_citable_claims_are_listed_as_citable():
    engine = started()
    q1 = engine.post("u1", "p").value
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "recommended", "value": "p", "evidence": [{"message": q1}]}
    )
    state = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").messages[0].text
    citable = state.split("citable claims of the case:")[1].split("open questions:")[0]
    assert "m.a.d" in state.split("citable claims of the case:")[0] and "m.a.d" not in citable


@clause("§1.5")
def test_a_scripted_agent_works_a_stage_to_done_across_turns():
    """Turn 1 (u1 opens): focus a, record x from u1's message, ask r for d. Turn 2 (u2 answers): the agent only
    thanks; E6 gives it one more step, in which it establishes d. Then it completes a, and u1 confirms."""
    engine = engine_with_case()
    first = engine.post("u1", "the item is i").value

    def first_turn(request):
        return call(
            ("focus", {"stage": "m.a"}),
            (
                "establish",
                {
                    "expectation": "m.a.x",
                    "state": "established",
                    "value": ["i"],
                    "reasons": "…",
                    "evidence": [{"message": first}],
                },
            ),
            ("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}),
        )

    seen = []
    run_turn(engine, Scripted([first_turn, say("asked r")]), first, observer=seen.append)
    (question,) = [q.id for q in engine.case.questions]
    answer = engine.post("u2", "p").value

    def record_d(request):
        return call(
            (
                "establish",
                {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": answer}]},
            ),
            ("propose", {"question": question, "answer": "p", "basis": [{"message": answer}]}),
            ("complete", {}),
        )

    second = run_turn(engine, Scripted([say("thanks"), record_d]), answer, observer=seen.append)
    assert second.e6 and all(o.ok for o in second.outcomes), [o.reasons for o in second.outcomes]
    assert engine.confirm("u1", "m.a").ok
    from workflow_kernel.kernel import stages

    assert stages.state(engine.case, "m", "a") == "done" and engine.case.focus == ("m", "b")
    assert [e["kind"] for e in seen].count("reply") == 2


@clause("E2")
def test_an_agent_confined_to_the_envelope_reaches_all_of_its_material_through_the_operations_shown():
    from helpers import MATERIAL, op

    engine = started()
    active = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    assert "operation m.k.get (read; tool m__k__get)" in active and '"path"' in active
    everything = engine.act(op("get", integration="k"), {"path": []}).value["response"]
    assert everything["data"] == MATERIAL and everything["keys"] == ["items"]  # all of it, in one call


@clause("E4")
def test_read_takes_a_document_a_message_or_a_recorded_result_only():
    (read,) = [t for t in envelope.tools() if t.name == "read"]
    assert set(read.schema["properties"]) == {"document", "version", "message", "result"}
    assert "knowledge" not in read.description and "knowledge" not in envelope.PREAMBLE


# --------------------------------------------------------------------------- the record contract, explained


def at_b():
    """Stage a worked and confirmed, so b (with its record expectation y) is the active stage."""
    engine = engine_with_case()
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


@clause("E4")
def test_the_establish_action_states_how_a_record_and_its_attributes_are_claims():
    (establish,) = [t for t in envelope.tools() if t.name == "establish"]
    assert "each attribute of a record is its own claim" in establish.description
    assert "list of its record keys" in establish.description
    properties = establish.schema["properties"]
    assert "item" in properties["record"]["description"] and "attribute" in properties["attribute"]["description"]


@clause("E2")
def test_a_record_expectation_is_rendered_with_how_its_attributes_are_claimed():
    engine = at_b()
    active = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    assert (
        "one record per item of a.x: each attribute is its own claim {record: <item id>, attribute: <name>}; "
        "the value is the list of record keys"
    ) in active


@clause("E4")
def test_a_misaddressed_record_claim_is_refused_with_its_shape_and_options():
    engine = at_b()
    q = engine.post("u1", "…").value
    whole = engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [{"message": q}],
        },
    )
    assert any("{expectation: m.b.y, record: <item id>, attribute: one of z}" in r for r in whole.reasons)
    orphan = engine.act(
        "establish",
        {
            "record": "i",
            "attribute": "z",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [{"message": q}],
        },
    )
    assert any("a record attribute names its expectation" in r and "m.b.y" in r for r in orphan.reasons)
    unknown = engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "w",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [{"message": q}],
        },
    )
    assert any("attribute one of z" in r or "one of z" in r for r in unknown.reasons)


@clause("E2")
def test_e2_shows_the_packaged_material_targets_own_contract_for_get_and_outline():
    import json

    from workflow_kernel.adapters.packaged import CONTRACTS

    engine = started()
    active = envelope.request(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z").system[2]
    for name in ("get", "outline"):
        assert CONTRACTS[name]["description"] in active
        assert json.dumps(CONTRACTS[name]["input"], ensure_ascii=False) in active
    assert "collections" not in active.split("establish:")[0]  # no listing of the material
