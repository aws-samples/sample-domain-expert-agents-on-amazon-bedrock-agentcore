"""§6 The audit: re-checks G1–G9 on a stored case from its journal alone."""

import pytest
from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, opened_case, planned

from workflow_kernel.adapters.files import FileStore
from workflow_kernel.kernel.audit import audit
from workflow_kernel.kernel.engine import Engine
from workflow_kernel.kernel.syntax import MemoryFolder

clause = pytest.mark.clause


def worked_case(store):
    """A whole case worked through the engine: both stages done and delivered."""
    engine = Engine(store, TickingClock(), targets={"s": FixtureTarget()})
    engine.open_case("u1")
    engine.join("u1", MemoryFolder(method_files()))
    engine.bind("u1", "u1", "user")
    engine.bind("u1", "u2", "r")
    engine.act("focus", {"stage": "m.a"})
    q1, q2 = engine.post("u1", "x is i").value, engine.post("u2", "p").value
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    engine.act("propose", {"question": question, "answer": "p", "basis": [{"message": q2}]})
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q1}]},
    )
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    )
    engine.act("complete", {})
    engine.confirm("u1", "m.a")
    q3 = engine.post("u2", "j").value
    engine.act(
        "establish",
        {
            "expectation": "m.b.y",
            "record": "i",
            "attribute": "z",
            "state": "established",
            "value": "j",
            "reasons": "…",
            "evidence": [{"message": q3}],
        },
    )
    engine.act(
        "establish",
        {"expectation": "m.b.y", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q3}]},
    )
    engine.act("complete", {})
    engine.confirm("u2", "m.b")
    assert engine.act("deliver", {"method": "m", "parts": {"summary": "…"}}).ok
    return engine


def guards_found(report):
    return {f.guard for f in report.findings}


@clause("§6 audit")
def test_a_case_worked_through_the_engine_audits_clean_from_its_stored_journal_alone(tmp_path):
    worked_case(FileStore(tmp_path / "case"))
    report = audit(FileStore(tmp_path / "case").lines())
    assert report.findings == () and report.events > 20


@clause("§6 audit")
def test_a_broken_chain_is_found(tmp_path):
    worked_case(FileStore(tmp_path / "case"))
    lines = list(FileStore(tmp_path / "case").lines())
    assert "G8" in guards_found(audit(lines[:5] + lines[6:]))


@clause("§6 audit")
def test_a_join_whose_files_do_not_match_their_pinned_hash_is_found():
    r = opened_case()
    r.add(
        "method.joined",
        method="n",
        hash="0" * 64,
        files={**method_files(), "method.yaml": method_files()["method.yaml"].replace("method: m", "method: n")},
        by="u1",
    )
    assert any(f.guard == "G8" and f.seq == 5 for f in audit(r.store.lines()).findings)


@pytest.mark.parametrize(
    "guard, data",
    [
        (
            "G1",
            dict(
                claim="m.a.x",
                subject=planned("a", "x"),
                state="established",
                value=["i"],
                reasons="…",
                evidence=[{"message": "nowhere"}],
                by="agent",
            ),
        ),
        (
            "G1",
            dict(
                claim="m.a.x",
                subject=planned("a", "x"),
                state="established",
                value=["i"],
                reasons="…",
                evidence=[
                    {
                        "knowledge": {
                            "method": "m",
                            "integration": "k",
                            "collections": ["items"],
                            "parents": [],
                            "item": "i",
                        }
                    }
                ],
                by="agent",
            ),
        ),  # no evidence kind
        (
            "G2",
            dict(
                claim="m.a.x",
                subject=planned("a", "x"),
                state="established",
                value=["i"],
                evidence=[{"message": "q1"}],
                by="agent",
            ),
        ),  # a judgement without its reasons
        (
            "G3",
            dict(
                claim="m.a.d",
                subject=planned("a", "d"),
                state="established",
                value="p",
                evidence=[{"message": "q1"}],
                by="agent",
                decided_by="u1",
            ),
        ),
        (
            "G4",
            dict(
                claim="m.a.d",
                subject=planned("a", "d"),
                state="recommended",
                value="z",
                evidence=[{"message": "q1"}],
                by="agent",
            ),
        ),
    ],
)
@clause("§6 audit")
def test_a_forged_claim_transition_is_found(guard, data):
    r = opened_case()
    r.add("message.posted", message="q1", member="u1", text="…")
    r.add("focus.changed", stage="m.a", by="agent")
    r.add("claim.established", **data)
    found = [f for f in audit(r.store.lines()).findings if f.guard == guard]
    assert found and found[0].seq == 7


@clause("§6 audit")
def test_a_forged_change_without_a_question_or_reason_is_found():
    r = opened_case()
    r.add("message.posted", message="q1", member="u1", text="…")
    for value in (["i"], ["i", "i"]):
        r.add(
            "claim.established",
            claim="m.a.x",
            subject=planned("a", "x"),
            state="established",
            value=value,
            reasons="…",
            evidence=[{"message": "q1"}],
            by="agent",
        )
    assert any(f.guard == "G7" and f.seq == 7 for f in audit(r.store.lines()).findings)


@clause("§6 audit")
def test_a_forged_closure_from_outside_the_owning_role_is_found():
    r = opened_case()
    r.add(
        "question.raised", question="t1", stage="m.a", owner="r", about=[{"expectation": "m.a.x"}], text="…", by="agent"
    )
    r.add("message.posted", message="q1", member="u1", text="…")
    r.add("question.closed", question="t1", basis={"message": "q1"}, by="agent")
    assert any(f.guard == "G5" and f.seq == 7 for f in audit(r.store.lines()).findings)


@clause("§6 audit")
def test_a_forged_confirmation_is_found():
    r = opened_case()
    r.add("stage.presented", stage="m.a", by="agent")
    r.add("stage.confirmed", stage="m.a", member="u1", claims={})
    assert any(f.guard == "G6" and f.seq == 6 for f in audit(r.store.lines()).findings)


@clause("§6 audit")
def test_a_forged_stamp_is_found():
    engine = worked_case(MemoryStore())
    events = engine.journal.events()
    r = opened_case()
    for event in events[4:-1]:
        r.add(event.kind, **event.data)
    delivery = dict(events[-1].data)
    delivery["stamp"] = {**delivery["stamp"], "decisions": []}
    r.add("delivery", **delivery)
    findings = audit(r.store.lines()).findings
    assert [f.guard for f in findings] == ["G9"]
