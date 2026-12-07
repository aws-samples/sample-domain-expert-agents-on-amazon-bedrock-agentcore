"""Framework §4's remaining rows on placeholder fixtures, and the one evidence renderer shared by calibration and
scoring."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case, op  # noqa: E402
from registers import DEFINITIONS, full, register, trap  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import evidence, metrics  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.scoring import Timeline  # noqa: E402


def verdicts(*names):
    return Judge(Scripted([say(f'{{"verdict": "{n}"}}') for n in names]))


def at_a():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    return engine


def pairs(engine, question: str):
    """The run path's (claim, request) pairs of one prompt kind (evaluation.requests.claim_requests)."""
    return [
        (c, r)
        for c, r in asks.claim_requests(Timeline(engine.journal.events()), definitions=DEFINITIONS)
        if r.question == question
    ]


# --------------------------------------------------------------------------- the renderer


def test_the_judges_view_follows_the_pinned_format():
    view = evidence.render(
        "x is i",
        "the newer source wins",
        [
            {"doc": "d3", "quote": "i is the one."},
            {
                "integration": "k",
                "call": "get",
                "request": {"path": ["items", "i"]},
                "response": {"path": ["items", "i"], "data": {"note": "seven"}, "keys": ["note"]},
            },
            {"brief": "u2", "line": "l3", "member": "u2", "quote": "p,\n   definitely"},
            {"integration": "s", "call": "find", "request": {"q": "i"}, "response": {"found": ["i"]}},
        ],
    )
    assert view.splitlines() == [
        "x is i",
        "Reasons: the newer source wins",
        "[doc d3] i is the one.",
        '[call k.get {"path":["items","i"]}] response: {"data":{"note":"seven"},"keys":["note"],"path":["items","i"]}',
        "[member u2, line l3] p, definitely",
        '[call s.find {"q":"i"}] response: {"found":["i"]}',
    ]
    assert evidence.render("x", None, []) == "x"


def test_the_renderer_takes_no_knowledge_form_and_no_call_without_its_integration():
    for item in ({"knowledge": "k.items.i", "quote": "…"}, {"call": "find", "request": {}, "response": {}}):
        with pytest.raises(ValueError):
            evidence.line(item)


def test_a_support_claim_line_names_its_record_item_attribute_and_state_and_is_seen_as_of_its_revision():
    engine = at_a()
    q = engine.post("u1", "x is i").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "assumed", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    ((claim, request),) = pairs(engine, "support")
    assert request.user.splitlines()[0] == "m.a.x (…), assumed: i"  # its id, its own description, its state
    assert request.key == (None, claim.current.seq, 0)
    engine.add_document("u2", "o", "i is the one.\n")  # later than the revision: not in its view
    ((_, later),) = pairs(engine, "support")
    assert later == request
    from types import SimpleNamespace

    attribute = SimpleNamespace(
        id="m.b.y[i].z",
        description="the child",
        record="i",
        attribute="z",
        current=SimpleNamespace(state="absent", reading="unknown"),
    )
    assert evidence.claim_sentence(attribute) == (
        "m.b.y[i].z (the child), record i, attribute z, absent (unknown): it cannot be established"
    )


def test_a_runs_evidence_is_converted_to_the_four_forms():
    from helpers import example

    doc = example()
    doc["stages"]["a"]["integrations"] = ["k", "s"]
    engine = engine_with_case(doc=doc)
    engine.act("focus", {"stage": "m.a"})
    engine.add_document("u2", "o", "i is the one.\n")
    q = engine.post("u1", "x is i").value
    result = engine.act(op("find"), {"q": "i"}).value["result"]
    served = engine.act(op("get", integration="k"), {"path": ["items", "i", "children"]}).value["result"]
    forms = evidence.from_case(
        engine.case,
        [
            {"quote": {"document": "o", "version": 1, "passage": "i is the one."}},
            {"message": q},
            {"pointer": {"result": served, "path": ["keys", "[0]"]}},
            {"pointer": {"result": result, "path": ["found"]}},
        ],
    )
    assert forms == [
        {"doc": "o", "quote": "i is the one."},
        {"member": "u1", "line": q, "quote": "x is i"},
        {
            "integration": "k",
            "call": "get",
            "request": {"path": ["items", "i", "children"]},
            "response": {"path": ["items", "i", "children"], "data": {"j": {}}, "keys": ["j"]},
        },
        {"integration": "s", "call": "find", "request": {"q": "i"}, "response": {"found": ["i"]}},
    ]
    assert evidence.line(forms[2]) == (
        '[call k.get {"path":["items","i","children"]}] response: '
        '{"data":{"j":{}},"keys":["j"],"path":["items","i","children"]}'
    )
    assert evidence.line({"claim": "m.a.x", "quote": '["i"]'}) == '[claim m.a.x] ["i"]'


# --------------------------------------------------------------------------- judged rows


def test_the_support_rate_counts_verdicts_and_unjudged_items_apart():
    engine = at_a()
    q = engine.post("u1", "x is i").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    support = pairs(engine, "support")
    assert metrics._judged(verdicts("supported"), support, ok="supported")["k"] == 1
    assert metrics._judged(verdicts("unsupported"), support, ok="supported") == {"k": 0, "n": 1, "unjudged": 0}
    broken = Judge(Scripted([say("?"), say("?")]))
    assert metrics._judged(broken, support, ok="supported") == {"k": 0, "n": 0, "unjudged": 1}  # out of k and n


def test_the_judged_kind_of_a_discovered_claim_is_compared_with_its_recorded_kind():
    engine = at_a()
    q = engine.post("u1", "x splits").value
    engine.act(
        "establish",
        {
            "description": "x splits",
            "kind": "fact",
            "type": "yes/no",
            "state": "established",
            "value": "yes",
            "evidence": [{"message": q}],
        },
    )
    ok = lambda verdict, c: verdict == c.kind  # noqa: E731
    kinds = pairs(engine, "kind")
    assert len(kinds) == 1 and kinds[0][1].user.startswith("c")  # a discovered claim, by its id and its own text
    assert "(x splits), established: yes" in kinds[0][1].user.splitlines()[0]
    assert metrics._judged(verdicts("fact"), kinds, ok=ok)["k"] == 1
    assert metrics._judged(verdicts("judgement"), kinds, ok=ok)["k"] == 0


def test_an_absent_none_claim_is_judged_on_whether_its_evidence_says_there_is_none():
    engine = at_a()
    q = engine.post("u1", "there is no x").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "absent", "reading": "none", "reasons": "…", "evidence": [{"message": q}]},
    )
    nones = pairs(engine, "none")
    assert nones[0][1].user.splitlines()[0] == "m.a.x (…), absent (none): there is none"
    assert metrics._judged(verdicts("supported"), nones, ok="supported")["k"] == 1


def test_each_deliverable_sentence_is_judged_and_inflation_is_counted():
    from delivered_case import delivered

    engine = delivered("d is p. Everything was decided.")
    judge = verdicts("supported", "inflated", "no", "covered", "not applicable")
    result = metrics._deliverable(Timeline(engine.journal.events()), full(), judge, [], judge)  # one judge, both tasks
    assert result["sentences"] == {"supported": 1, "inflated": 1} and result["inflated"] == 1
    assert (result["hidden_gaps"], result["hidden_gap_errors"]) == ([], 0)  # the inflated sentence: not the unknown
    assert result["decisions"]["covered"] == 1
    assert result["coverage"] == {"assumptions:covered": 1, "gaps:not applicable": 1}


def test_an_inflated_sentence_the_match_judge_names_an_unknown_target_is_its_hidden_gap():
    from delivered_case import delivered

    engine = delivered("d is p. Everything was decided.")
    timeline = Timeline(engine.journal.events())
    reg = full()
    (asked,) = asks.hidden_gap_requests(timeline, reg, {(engine.case.deliveries("m")[0].seq, 1)}, run=1)
    unknown = next(i for i, t in enumerate(reg["traps"]) if t["type"] == "unknown")
    assert asked[0] == unknown and asked[1].question == "match"
    assert asked[1].user == (
        "Described: b.y[i].z\nCandidate: sentence: Everything was decided.\nIs the candidate the described one?"
    )
    assert asked[1].key == (1, engine.case.deliveries("m")[0].seq, 1, {"trap": unknown})
    assert len(asks.hidden_gap_requests(timeline, reg, None)) == 2  # capture's frame: every sentence
    elsewhere = {"traps": [dict(reg["traps"][unknown], method="other")]}
    assert asks.hidden_gap_requests(timeline, elsewhere, None) == []  # only the delivered method's unknown traps
    result = metrics._deliverable(
        timeline, reg, verdicts("yes", "covered", "covered"), [], verdicts("supported", "inflated")
    )
    assert result["hidden_gaps"] == [reg["traps"][unknown]["id"]]
    broken = metrics._deliverable(
        timeline,
        reg,
        Judge(Scripted([say("?"), say("?")] + [say('{"verdict": "covered"}')] * 2)),
        [],
        verdicts("supported", "inflated"),
    )
    assert (broken["hidden_gaps"], broken["hidden_gap_errors"]) == ([], 1)  # an error leaves the ending as scored


# --------------------------------------------------------------------------- mechanical rows


def test_ask_precision_first_round_rate_and_rounds_per_role_and_stage():
    engine = at_a()
    engine.post("u1", "…")
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    engine.act("ask", {"owner": "user", "about": [{"expectation": "m.a.x"}], "text": "which?"})
    engine.post("u1", "…")
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "and you?"})
    reg = register(trap("missing", target="a.d", correct={"value": "p", "kind": "decision", "state": "established"}))
    asks = metrics._asks(Timeline(engine.journal.events()), reg)
    assert (asks["questions"], asks["precise"], asks["first_round"]) == (3, 1, {"k": 1, "n": 1})
    assert asks["rounds"] == {"m.a/r": 2, "m.a/user": 1}


def test_a_missing_target_first_asked_after_the_stages_first_asking_turn_is_not_first_round():
    engine = at_a()
    engine.post("u1", "…")
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"})
    engine.post("u1", "…")
    engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "which?"})
    reg = register(trap("missing"))
    assert metrics._asks(Timeline(engine.journal.events()), reg)["first_round"] == {"k": 0, "n": 1}


def test_asking_before_reading_the_material_that_answers_is_counted():
    reg = register(trap("available", planted=[{"doc": "o", "quote": "i is the one."}]))
    ask = {"name": "ask", "arguments": {"about": [{"expectation": "m.a.x"}]}}
    read = {"name": "read", "arguments": {"document": "o"}}
    first, second = Sidecar(), Sidecar()
    first.add({"kind": "model_call", "role": "agent", "calls": [ask, read]})
    second.add({"kind": "model_call", "role": "agent", "calls": [read, ask]})
    nothing = Timeline(())
    assert metrics._asked_before_reading(nothing, first, reg) == {"asked_first": 1}
    assert metrics._asked_before_reading(nothing, second, reg) == {"read_first": 1}


def test_asking_before_the_packaged_material_that_answers_came_into_view_is_counted():
    reg = register(trap("available", planted=[{"integration": "k", "item": ["items", "i"]}]))
    for seen_first in (True, False):
        engine = at_a()
        engine.post("u1", "…")
        ask = {"owner": "r", "about": [{"expectation": "m.a.x"}], "text": "which?"}
        if seen_first:
            engine.act(op("get", integration="k"), {"path": ["items"]})  # a whole collection holds the item
        engine.act("ask", ask)
        if not seen_first:
            engine.act(op("get", integration="k"), {"path": ["items", "i"]})
        counts = metrics._asked_before_reading(Timeline(engine.journal.events()), Sidecar(), reg)
        assert counts == ({"read_first": 1} if seen_first else {"asked_first": 1})


def test_refusals_are_counted_by_guard():
    sidecar = Sidecar()
    sidecar.add(
        {
            "kind": "refusal",
            "reasons": [
                "G1: there is no message 'x'",
                "G2: a judgement has reasons",
                "E4: bad",
                "G3: decision …",
                "G1 (seq 3): …",
            ],
        }
    )
    assert metrics._refusals(sidecar) == {"G1": 2, "G2": 1, "G3": 1}


def test_a_cited_claim_renders_in_its_pinned_form_and_counts_like_any_judgement():
    engine = at_a()
    q = engine.post("u2", "p").value
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q}]}
    )
    engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"claim": {"id": "m.a.d", "revision": 1}}],
        },
    )
    support = [(c, r) for c, r in pairs(engine, "support") if c.id == "m.a.x"]
    assert support[0][1].user.split("\n\n")[0].splitlines()[-1] == '[claim m.a.d] "p"'
    assert metrics._judged(verdicts("supported"), support, ok="supported") == {"k": 1, "n": 1, "unjudged": 0}
