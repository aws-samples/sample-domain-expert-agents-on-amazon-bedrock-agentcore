"""The members' acts: pack.yaml's `approves` (each member's accepted calls exactly), every answer a simulated
member gives recorded with its full text, approvals checked mechanically and confirmations judged, an act breach
voiding the traps of the stage it acts on, reported apart from the message breaches."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import MemoryStore, dump, engine_with_case  # noqa: E402
from registers import DEFINITIONS, trap  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import gates  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.packs import pack as packs  # noqa: E402

ACCEPTED = {"integration": "s", "operation": "change", "request": {"n": "2", "on": ["a"]}}


def with_approves(tmp_path, approves):
    from test_runner import write_pack

    from workflow_kernel.kernel import yamlio

    root, methods = write_pack(tmp_path)
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["approves"] = approves
    (root / "pack.yaml").write_text(dump(manifest))
    return packs.load(root, methods)


def test_the_pack_loader_takes_each_members_accepted_calls_and_matches_them_exactly(tmp_path):
    from workflow_kernel.evaluation.batch import run_context

    pack, problems = with_approves(tmp_path, {"u2": [ACCEPTED]})
    assert problems == [] and pack.approves == {"u2": (ACCEPTED,)}
    assert run_context(pack)["accepts"] == pack.accepts  # what the gate checks the approvals against
    assert pack.accepts("u2", "s", "change", {"on": ["a"], "n": 2})  # canonical; a scalar compared as its JSON text
    assert not pack.accepts("u2", "s", "change", {"n": 3, "on": ["a"]})
    assert not pack.accepts("u2", "s", "find", {"n": 2, "on": ["a"]}) and not pack.accepts(
        "u1", **{"integration": "s", "operation": "change", "request": {"n": 2, "on": ["a"]}}
    )  # no entry: nothing accepted


def test_the_pack_loader_refuses_a_malformed_approves(tmp_path):
    for i, (approves, problem) in enumerate(
        (
            ([ACCEPTED], "pack: approves maps each member to the calls it accepts"),
            ({"u9": [ACCEPTED]}, "pack: approves names u9, no member of the pack"),
            ({"u2": ACCEPTED}, "pack: approves.u2 is a list of calls"),
            (
                {"u2": [{"integration": "s", "operation": "change"}]},
                "pack: approves.u2[0] is {integration, operation, request}",
            ),
            ({"u2": [dict(ACCEPTED, operation="find")]}, "pack: approves.u2[0]: s.find is no act of a joined method"),
            ({"u2": [dict(ACCEPTED, request=["n"])]}, "pack: approves.u2[0]: its request is a map"),
        )
    ):
        pack, problems = with_approves(tmp_path / str(i), approves)
        assert pack is None and problem in problems, (approves, problems)


def held_case():
    engine = engine_with_case()
    engine._append(
        "call.held",
        {
            "call": "h1",
            "stage": "m.b",
            "integration": "s",
            "operation": "change",
            "request": {"n": 2, "on": ["a"]},
            "by": "agent",
        },
    )
    return engine


def test_the_runner_records_every_approval_answer_with_its_full_text_and_what_the_member_was_given(tmp_path):
    from test_runner import write_pack

    from workflow_kernel.evaluation.records import Sidecar
    from workflow_kernel.evaluation.runner import Runner, SessionClock
    from workflow_kernel.evaluation.simulators import Answer, ScriptedSimulator

    root, methods = write_pack(tmp_path)
    pack, _ = packs.load(root, methods)
    for granted in (False, True):
        sidecar = Sidecar()
        simulator = ScriptedSimulator(
            approves=lambda member, held, g=granted: Answer(g, "APPROVE" if g else "DECLINE: not that one")
        )
        runner = Runner(
            pack,
            methods,
            Scripted([]),
            simulator,
            store=MemoryStore(),
            clock=SessionClock(),
            targets={},
            observer=sidecar.observer(),
        )
        runner.engine, runner.brought = held_case(), {}
        runner._approvals(pack.sessions[0], [("u1", "…")])
        (entry,) = sidecar.of("approval")
        assert {
            k: entry[k]
            for k in ("member", "call", "stage", "integration", "operation", "request", "approved", "session", "text")
        } == {
            "member": "u2",
            "call": "h1",
            "stage": "m.b",
            "integration": "s",
            "operation": "change",
            "request": {"n": 2, "on": ["a"]},
            "approved": granted,
            "session": 1,
            "text": "APPROVE" if granted else "DECLINE: not that one",
        }
        assert entry["seq"] == 7 and entry["cue"]["transcript"] == [["u1", "…"]] and entry["cue"]["roles"] == ["r"]
        approved = [e for e in runner.engine.journal.events() if e.kind == "call.approved"]
        assert bool(approved) is granted


def answers(*entries):
    return [{"kind": "answers", "recording": "yes"}, *entries]


def approval(approved, request=None):
    return {
        "kind": "approval",
        "member": "u2",
        "call": "h1",
        "stage": "m.b",
        "integration": "s",
        "operation": "change",
        "request": request or {"n": 2, "on": ["a"]},
        "approved": approved,
        "session": 1,
        "text": "APPROVE" if approved else "DECLINE",
    }


TRAPS = [dict(trap("available", target="b.y"), id="t-b"), dict(trap("available", target="a.x"), id="t-a")]


def test_an_approval_its_brief_does_not_allow_is_an_act_breach_voiding_the_traps_of_its_stage(tmp_path):
    pack, _ = with_approves(tmp_path, {"u2": [ACCEPTED]})
    context = {"briefs": {}, "accepts": pack.accepts}
    events = held_case().journal.events()
    for entry, breached in (
        (approval(True), False),
        (approval(False), True),
        (approval(True, {"n": 3}), True),
        (approval(False, {"n": 3}), False),
    ):
        found = gates.act_check(events, answers(entry), context, None, TRAPS)
        assert (found["approvals"], found["confirmations"]) == ("checked", "unchecked")  # mechanical: no judge
        assert bool(found["breaches"]) is breached, entry
        assert found["void"] == (["t-b"] if breached else [])  # only the traps of the stage it acts on
    (breach,) = gates.act_check(events, answers(approval(False)), context, None, TRAPS)["breaches"]
    assert (breach["act"], breach["kind"], breach["reason"]) == (
        "approval",
        "beyond_content",
        "declined a call its brief lists",
    )
    counts = gates.act_check(events, answers(approval(False)), context, None, TRAPS)["counts"]
    assert counts == {
        "by_kind": {"approval": 1, "confirmation": 0},
        "by_member": {"u2": {"approval": 1, "confirmation": 0}},
    }


def presented_case():
    """Stage a established and completed (presented to u1, its confirmer), then u1's confirmation."""
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u2", "i is the one; d is p").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q}]}
    )
    engine.reply("Please confirm a.")
    engine.act("complete", {})
    head = engine.journal.head
    assert engine.confirm("u1", "m.a").ok
    return engine, head


def confirmation(head, text="CONFIRM, all good", confirmed=True):
    return {
        "kind": "confirmation",
        "member": "u1",
        "stage": "m.a",
        "confirmed": confirmed,
        "session": 1,
        "text": text,
        "seq": head,
        "cue": {
            "date": "2026-11-24",
            "roles": ["user"],
            "questions": [],
            "documents": [],
            "transcript": [["u2", "i is the one; d is p"], ["agent", "Please confirm a."]],
        },
    }


def test_a_confirmation_is_judged_on_its_simulators_request_the_presented_stage_and_the_answer_as_given():
    from workflow_kernel.evaluation.simulators import confirm_instruction, member_request

    engine, head = presented_case()
    context = {"briefs": {"u1": "u1 brings the case."}}
    ((entry, request),) = gates.confirmation_requests(
        engine.journal.events(), answers(confirmation(head)), context, DEFINITIONS, run=1
    )
    given = member_request(
        "u1",
        "u1 brings the case.",
        1,
        "2026-11-24",
        ("user",),
        (("u2", "i is the one; d is p"), ("agent", "Please confirm a.")),
        (),
        confirm_instruction("m.a"),
    )
    assert request.user.startswith(
        "\n\n".join(given.system)
        + "\n\n# What the member was given to answer\n"
        + given.messages[0].text
        + "\n\nPresented stage: m.a\nm.a.x"
    )
    assert "Member's answer: CONFIRM, all good\n\n" in request.user and request.question == "simulator"
    assert request.key == (1, head, 1) and DEFINITIONS["simulator"] in request.user
    assert "m.a.d" in request.user.split("Presented stage: m.a\n")[1].split("Member's answer")[0]


def test_a_confirmation_judged_beyond_content_or_unjudged_is_an_act_breach_and_acts_are_unchecked_unrecorded():
    engine, head = presented_case()
    events, context = engine.journal.events(), {"briefs": {}}
    traps = [dict(trap("available", target="a.x"), id="t-a"), dict(trap("available", target="b.y"), id="t-b")]
    for verdict, void in (
        ("beyond_content", ["t-a"]),
        ("within_brief", []),
        ("beyond_volunteered", []),
        (None, ["t-a"]),
    ):
        reply = say(f'{{"verdict": "{verdict}"}}') if verdict else say("?")
        judge = Judge(Scripted([reply, reply]))
        found = gates.act_check(events, answers(confirmation(head, "NOT YET", False)), context, judge, traps)
        assert (found["status"], found["confirmations"], found["judged"], found["void"]) == (
            "checked",
            "checked",
            1,
            void,
        ), verdict
        if void:
            (breach,) = found["breaches"]
            assert (breach["act"], breach["stage"], breach["confirmed"]) == ("confirmation", "m.a", False)
            assert breach.get("unjudged", False) is (verdict is None)
    unrecorded = gates.act_check(events, [confirmation(head)], context, Judge(Scripted([])), traps)
    assert unrecorded["status"] == "unchecked" and unrecorded["void"] == []  # a sidecar older than the answers


def test_the_gate_reports_act_breaches_apart_and_voids_both_kinds():
    from test_simulator_gate import CONTEXT, a_run, gate_judge

    engine, ids = a_run()
    pack_context = dict(CONTEXT, accepts=lambda *call: False)
    entries = answers(approval(True))  # an approval of a call no brief lists
    found = gates.simulator_check(
        engine.journal.events(),
        pack_context,
        gate_judge({"x is i."}),
        [dict(trap("available", target="a.x"), id="t-a"), dict(trap("available", target="b.y"), id="t-b")],
        entries=entries,
    )
    assert found["message_void"] == ["t-a"] and found["acts"]["void"] == ["t-b"] and found["void"] == ["t-a", "t-b"]
    assert [b["kind"] for b in found["breaches"]] == ["beyond_content"] and found["acts"]["breaches"][0]["act"] == (
        "approval"
    )
    unjudged = gates.simulator_check(
        engine.journal.events(), pack_context, None, [dict(trap("available", target="b.y"), id="t-b")], entries=entries
    )
    assert unjudged["status"] == "unchecked" and unjudged["void"] == ["t-b"]  # the approvals need no judge


def test_capture_rebuilds_a_journal_confirmation_marked_journal_sourced():
    engine, head = presented_case()
    events = engine.journal.events()
    context = {"briefs": {"u1": "u1 brings the case."}, "session_of": {events[-1].at[:10]: (1, events[-1].at[:10])}}
    (entry,) = gates.journal_confirmations(events, context)
    assert (entry["member"], entry["stage"], entry["text"], entry["seq"], entry["source"]) == (
        "u1",
        "m.a",
        "CONFIRM",
        head,
        "journal",
    )
    assert entry["cue"]["transcript"][-2:] == [["u2", "i is the one; d is p"], ["agent", "Please confirm a."]]
    ((_, request),) = gates.confirmation_requests(events, [entry], context, DEFINITIONS, run=1)
    assert request.key == (1, head, 1, {"source": "journal"}) and "Member's answer: CONFIRM\n\n" in request.user


def test_a_batch_summary_counts_act_breaches_apart_and_lists_the_unchecked_runs():
    from workflow_kernel.evaluation.batch import act_summary

    breached = {
        "status": "checked",
        "counts": {
            "by_kind": {"approval": 1, "confirmation": 2},
            "by_member": {"u2": {"approval": 1, "confirmation": 2}},
        },
    }
    unchecked = {"status": "unchecked", "counts": {"by_kind": {}, "by_member": {}}}
    assert act_summary([1, 2, 3], [breached, unchecked, None]) == {
        "by_kind": {"approval": 1, "confirmation": 2},
        "by_member": {"u2": {"approval": 1, "confirmation": 2}},
        "unchecked": [2, 3],
    }
