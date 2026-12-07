"""§1.1 Claim and §1.2 Claim states: kinds, planned and discovered claims, states, citability, readings, staleness."""

import pytest
from helpers import opened_case, planned

from workflow_kernel.kernel.case import transition_problems

clause = pytest.mark.clause

MSG = [{"message": "q1"}]


def with_message():
    r = opened_case()
    r.add("message.posted", message="q1", member="u2", text="…")
    return r


def establish(r, claim, subject, state="established", value="i", evidence=MSG, **more):
    data = dict(claim=claim, subject=subject, state=state, value=value, evidence=evidence, by="agent", **more)
    return r.add("claim.established", **data)


@clause("§1.1 claim")
def test_a_planned_claim_meets_an_expectation_and_takes_its_kind_type_and_stage():
    r = with_message()
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    claim = r.case().claim("m.a.x")
    assert (claim.planned, claim.kind, claim.type, claim.stage) == (True, "judgement", "list", ("m", "a"))
    assert claim.current.value == ["i"]


@clause("§1.1 claim")
def test_a_discovered_claim_carries_its_own_description_kind_and_type():
    r = with_message()
    subject = {"stage": "m.a", "description": "…", "kind": "fact", "type": "date"}
    establish(r, "d1", subject, value="2026-01-01")
    claim = r.case().claim("d1")
    assert (claim.planned, claim.kind, claim.type, claim.stage, claim.description) == (
        False,
        "fact",
        "date",
        ("m", "a"),
        "…",
    )


@clause("§1.1 claim")
def test_each_record_attribute_is_a_claim_so_a_single_attribute_can_be_absent():
    r = with_message()
    establish(r, "m.b.y", planned("b", "y"), value=["i"])
    establish(r, "m.b.y[i].z", planned("b", "y", "i", "z"), state="absent", value=None, reading="unknown")
    case = r.case()
    z = case.claim("m.b.y[i].z")
    assert (z.kind, z.current.state, z.current.reading, z.record, z.attribute) == (
        "judgement",
        "absent",
        "unknown",
        "i",
        "z",
    )
    assert case.claim("m.b.y").current.state == "established"


@pytest.mark.parametrize(
    "state, citable",
    [("established", True), ("recommended", False), ("assumed", True), ("absent", True)],
)
@clause("§1.2")
def test_citability_follows_the_state(state, citable):
    r = with_message()
    extra = {"reading": "none", "value": None} if state == "absent" else {}
    establish(r, "m.a.d", planned("a", "d"), state=state, **({"value": "p"} | extra))
    assert r.case().citable("m.a.d") is citable


@clause("§1.2")
def test_a_retracted_claim_is_withdrawn_with_a_reason_and_is_not_citable():
    r = with_message()
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    r.add("claim.retracted", claim="m.a.x", reason="…", by="agent")
    case = r.case()
    assert (case.claim("m.a.x").current.state, case.claim("m.a.x").current.reason) == ("retracted", "…")
    assert case.citable("m.a.x") is False


@clause("§1.2")
def test_changing_a_value_is_a_re_establishment_and_the_history_is_kept():
    r = with_message()
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    establish(r, "m.a.x", planned("a", "x"), value=["h"], change_reason="…")
    claim = r.case().claim("m.a.x")
    assert [rev.value for rev in claim.revisions] == [["i"], ["h"]]
    assert [rev.revision for rev in claim.revisions] == [1, 2]


@clause("§1.2")
def test_recommended_is_for_decisions_only():
    r = with_message()
    data = dict(claim="m.a.x", subject=planned("a", "x"), state="recommended", value=["i"], evidence=MSG, by="agent")
    assert transition_problems(r.case(), "claim.established", data)
    data.update(claim="m.a.d", subject=planned("a", "d"), value="p")
    assert transition_problems(r.case(), "claim.established", data) == ()


@clause("§1.2")
def test_an_absent_claim_has_a_reading_and_only_an_absent_claim_has_one():
    case = with_message().case()
    base = dict(claim="m.a.d", subject=planned("a", "d"), evidence=MSG, by="u2")
    assert transition_problems(case, "claim.established", base | {"state": "absent", "value": None})
    assert transition_problems(case, "claim.established", base | {"state": "absent", "value": None, "reading": "maybe"})
    assert transition_problems(
        case, "claim.established", base | {"state": "established", "value": "p", "reading": "none"}
    )
    assert (
        transition_problems(case, "claim.established", base | {"state": "absent", "value": None, "reading": "none"})
        == ()
    )


@clause("§1.2")
def test_a_retraction_needs_a_reason_and_a_claim_to_retract():
    r = with_message()
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    case = r.case()
    assert transition_problems(case, "claim.retracted", {"claim": "m.a.x", "by": "agent"})
    assert transition_problems(case, "claim.retracted", {"claim": "m.a.w", "reason": "…", "by": "agent"})
    assert transition_problems(case, "claim.retracted", {"claim": "m.a.x", "reason": "…", "by": "agent"}) == ()


@clause("§1.2 stale")
def test_a_claim_resting_on_a_retracted_claim_is_stale_and_not_citable():
    r = with_message()
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    establish(
        r,
        "d1",
        {"stage": "m.a", "description": "…", "kind": "judgement", "type": "text"},
        value="…",
        evidence=[{"claim": {"id": "m.a.x", "revision": 1}}],
        reasons="…",
    )
    assert r.case().stale("d1") is False
    r.add("claim.retracted", claim="m.a.x", reason="…", by="agent")
    case = r.case()
    assert case.stale("d1") is True and case.citable("d1") is False


@clause("§1.2 stale")
def test_staleness_is_transitive_and_computed_never_written():
    r = with_message()
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    cites = lambda cid: [{"claim": {"id": cid, "revision": 1}}]  # noqa: E731
    disc = {"stage": "m.a", "description": "…", "kind": "judgement", "type": "text"}
    establish(r, "d1", disc, value="…", evidence=cites("m.a.x"), reasons="…")
    establish(r, "d2", disc, value="…", evidence=cites("d1"), reasons="…")
    establish(r, "m.a.x", planned("a", "x"), value=["h"], change_reason="…")
    case = r.case()
    assert (case.stale("m.a.x"), case.stale("d1"), case.stale("d2")) == (False, True, True)
    assert not any(e.kind.startswith("claim.stale") for e in r.journal.events())


@clause("§1.2 stale")
def test_a_stale_claim_counts_again_once_re_established():
    r = with_message()
    disc = {"stage": "m.a", "description": "…", "kind": "judgement", "type": "text"}
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    establish(r, "d1", disc, value="…", evidence=[{"claim": {"id": "m.a.x", "revision": 1}}], reasons="…")
    establish(r, "m.a.x", planned("a", "x"), value=["h"], change_reason="…")
    establish(r, "d1", disc, value="…", evidence=[{"claim": {"id": "m.a.x", "revision": 2}}], reasons="…")
    case = r.case()
    assert case.stale("d1") is False and case.citable("d1") is True


@clause("§1.2 stale")
def test_a_quote_goes_stale_only_when_its_passage_no_longer_occurs():
    r = with_message()
    r.add("document.added", document="o", text="Line one.\nLine two.\n", by="u2")
    quote = [{"quote": {"document": "o", "version": 1, "passage": "Line two."}}]
    establish(r, "m.a.x", planned("a", "x"), value=["i"], evidence=quote)
    r.add("document.added", document="o", text="Line zero.\nLine one.\nLine two.\n", by="u2")
    assert r.case().stale("m.a.x") is False
    r.add("document.added", document="o", text="Line one.\nLine 2.\n", by="u2")
    assert r.case().stale("m.a.x") is True


@clause("§1.2 stale")
def test_re_evidencing_a_cited_claim_without_changing_it_does_not_stale_its_citers():
    r = with_message()
    r.add("message.posted", message="q2", member="u2", text="…")
    disc = {"stage": "m.a", "description": "…", "kind": "judgement", "type": "text"}
    establish(r, "m.a.x", planned("a", "x"), value=["i"])
    establish(r, "d1", disc, value="…", evidence=[{"claim": {"id": "m.a.x", "revision": 1}}], reasons="…")
    establish(r, "m.a.x", planned("a", "x"), value=["i"], evidence=[{"message": "q2"}])
    assert r.case().stale("d1") is False
