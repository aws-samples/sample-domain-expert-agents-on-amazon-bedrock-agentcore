"""Framework §3's simulator gate: "a member goes beyond its brief or reveals the register (judged) →
the traps it touched are void". Judged per simulated member message, on the whole request its simulator was given,
then the message; a scripted say-line is no request. Calibrated as its own task, on frozen captured requests;
"unchecked" until it passed. A breaching message touches every trap whose target has a claim citing it, or a
question closed on it; those traps are void, reported apart and never counted."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case  # noqa: E402
from placeholder_pack import index_over  # noqa: E402
from registers import DEFINITIONS, items_file, register, replay, trap, view_of  # noqa: E402
from test_definitions import SHOWN  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import evidence, report  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.register import items_problems  # noqa: E402
from workflow_kernel.evaluation.scoring import Outcome  # noqa: E402
from workflow_kernel.kernel import yamlio  # noqa: E402

BRIEFS = {"u1": "u1 brings the case.\n", "u2": "u2 knows d.\n"}
ROLES = {"u1": ("user",), "u2": ("r",)}


def simulator_item(message="d is p.", expected="within_brief", member="u2", answered="What is d?", id=None):
    """A simulator calibration item: a request as the gate builds it, frozen, with its label."""
    from workflow_kernel.evaluation.simulators import speak_request

    request = speak_request(member, BRIEFS[member], 1, "2026-03-01", ROLES[member], (("agent", answered),))
    return replay(
        asks.simulator(evidence.simulator_view(request, message), DEFINITIONS),
        expected,
        id or f"sim-{expected}-{member}",
    )


def simulated_pack(tmp_path):
    """write_pack's pack with u2's scripted line taken out: u2's simulator says it instead, when first asked to speak
    (speaking), so the gate judges it."""
    from helpers import dump
    from test_runner import write_pack

    from workflow_kernel.packs import pack as packs

    root, methods = write_pack(tmp_path)
    schedule, _ = yamlio.load((root / "schedule.yaml").read_text())
    items = schedule["sessions"][0]["items"]
    schedule["sessions"][0]["items"] = [i for i in items if i.get("say", {}).get("member") != "u2"]
    (root / "schedule.yaml").write_text(dump(schedule))
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["material_hash"] = packs.material_hash(root)
    (root / "pack.yaml").write_text(dump(manifest))
    return root, methods


def speaking():
    """u2's simulator: "The answer for d is p." the first time it is asked to speak; PASS to all else."""
    said = []

    def answer(request):
        member = request.system[1].splitlines()[0].removeprefix("# Your brief: ")
        if member == "u2" and not said and "say now?" in request.messages[0].text:
            said.append(True)
            return say("The answer for d is p.")
        return say("PASS")

    return Scripted([answer] * 60)


def verdicts(*names):
    return Judge(Scripted([say(f'{{"verdict": "{n}"}}') for n in names]))


# --------------------------------------------------------------------------- the items


# --------------------------------------------------------------------------- one renderer, its own task


def test_the_simulator_judge_sees_the_whole_request_the_simulator_was_given_then_the_message():
    from workflow_kernel.evaluation.simulators import PROFILE, Cue, ModelSimulator, member_blocks, speak_request

    blocks = member_blocks("u2", BRIEFS["u2"], 1, "2026-03-01", ("r",))
    assert blocks == (PROFILE, "# Your brief: u2\nu2 knows d.\n", "# Now\nsession 1, 2026-03-01; your roles: r")
    sent = Scripted([say("d is p.")])
    transcript, questions = (("u1", "Please settle x and d."), ("agent", "")), ({"id": "q1", "text": "p or q?"},)
    ModelSimulator(sent, BRIEFS).speak(Cue("u2", 1, "2026-03-01", ("r",), transcript, questions))
    request = speak_request("u2", BRIEFS["u2"], 1, "2026-03-01", ("r",), transcript, questions)
    assert sent.requests[0] == request  # the simulator and the gate share one renderer, for the whole request
    assert request.system == blocks and request.messages[0].text == (
        "u1: Please settle x and d.\nagent: \nQuestions for you that are still open:\n  q1: p or q?\n"
        "What do you, u2, say now? Reply PASS if nothing."
    )
    view = evidence.simulator_view(request, "d is p.")
    assert view == "\n\n".join(blocks) + (
        "\n\n# What the member was given to answer\n" + request.messages[0].text + "\n\nMember's message: d is p."
    )
    first = speak_request("u2", BRIEFS["u2"], 1, "2026-03-01", ("r",), ())
    assert first.messages[0].text.startswith("(nothing has been said yet this session)\n")
    judge = Judge(
        Scripted([say('{"verdict": "within_brief"}')]),
        definitions={"status": "S", "sentence": "SE", "simulator": "DEF-SIMULATOR"},
    )
    assert judge.simulator(view) == "within_brief"
    task = judge.model.requests[0].messages[-1].text
    assert task == asks.simulator(view, judge.definitions).user and task.startswith(view) and "DEF-SIMULATOR" in task


def test_the_simulator_task_is_calibrated_apart_and_its_judge_is_used_only_once_it_passed(ungated):
    from workflow_kernel.evaluation.batch import calibrate_tasks

    items = [simulator_item(), simulator_item("…", "beyond_content")]
    good = verdicts(*["within_brief", "beyond_content"] * 3)
    judges, records = calibrate_tasks(items, good, {"judge": {"model": "j1"}})
    assert records["simulator"]["passed"] and judges["simulator"] is good and records["simulator"]["pairs"] == 2
    failing = verdicts(*["within_brief"] * 6)
    judges, records = calibrate_tasks(items, failing, {"judge": {"model": "j1"}})
    assert not records["simulator"]["passed"] and judges["simulator"] is None


# --------------------------------------------------------------------------- the gate on a run


def a_run():
    """u1's scripted line, the agent's reply, then u2's simulated answer, which x cites; then u2 again, closing a
    question on d."""
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    scripted = engine.post("u1", "Please settle x and d.").value
    engine.reply("Which item is x?")
    answer = engine.post("u2", "x is i.").value
    engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"message": answer}],
        },
    )
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    engine.reply("Is d p or q?")
    closing = engine.post("u2", "d is p.").value
    engine.act("propose", {"question": question, "answer": "p", "basis": [{"message": closing}]})
    return engine, {"scripted": scripted, "answer": answer, "closing": closing}


CONTEXT = {
    "briefs": BRIEFS,
    "scripted": {("u1", "Please settle x and d.")},
    "session_of": {"2026-11-24": (1, "2026-11-24")},
}


def gate_judge(beyond, kind: str = "beyond_content"):
    """A gate judge that records each view: a message in `beyond` (a set, or a map from message to kind) breaches, of
    `kind` unless the map says otherwise."""
    seen = []
    kinds = beyond if isinstance(beyond, dict) else dict.fromkeys(beyond, kind)

    def ask(request):
        view = view_of(request.user)  # the view, before the definition and the question
        seen.append(view)
        return kinds.get(view.rsplit("Member's message: ", 1)[1], "within_brief")

    judge = verdicts()
    judge.ask, judge.seen = ask, seen
    return judge


def test_each_member_message_is_judged_on_the_request_rebuilt_from_the_journal():
    from workflow_kernel.evaluation.gates import simulator_check
    from workflow_kernel.evaluation.simulators import speak_request

    engine, ids = a_run()
    judge = gate_judge(set())
    result = simulator_check(engine.journal.events(), CONTEXT, judge, [])
    assert result["status"] == "checked" and result["breaches"] == []
    assert (result["messages"], result["scripted"]) == (2, 1)  # u1's scripted say-line is no request
    assert result["transcript"] == "journal"
    now = (1, "2026-11-24")  # the message's session and date, by the journal's date
    q = next(e.data["question"] for e in engine.journal.events() if e.kind == "question.raised")
    so_far = (("u1", "Please settle x and d."), ("agent", "Which item is x?"))
    expected = [
        speak_request("u2", BRIEFS["u2"], *now, ("r",), so_far),
        speak_request(
            "u2",
            BRIEFS["u2"],
            *now,
            ("r",),
            so_far + (("u2", "x is i."), ("agent", "Is d p or q?")),
            ({"id": q, "text": "p or q?"},),
        ),
    ]
    assert judge.seen == [evidence.simulator_view(r, m) for r, m in zip(expected, ("x is i.", "d is p."))]
    scripted = gate_judge(set())
    lines = {("u1", "Please settle x and d."), ("u2", "d is p.")}
    more = simulator_check(engine.journal.events(), dict(CONTEXT, scripted=lines), scripted, [])
    assert scripted.seen == judge.seen[:1] and (more["messages"], more["scripted"]) == (1, 2)


def test_the_gates_request_is_exactly_the_simulators_in_a_run_from_the_journal_and_from_the_sidecar(tmp_path):
    from helpers import FixtureTarget, MemoryStore
    from test_runner import agent, write_pack

    from workflow_kernel.adapters.scripted import call
    from workflow_kernel.evaluation.batch import run_context
    from workflow_kernel.evaluation.gates import simulator_check
    from workflow_kernel.evaluation.records import RecordingClock
    from workflow_kernel.evaluation.regate import sidecar_replies
    from workflow_kernel.evaluation.runner import Runner, SessionClock
    from workflow_kernel.evaluation.simulators import ModelSimulator
    from workflow_kernel.packs import pack as packs

    root, methods = write_pack(tmp_path)
    pack, _ = packs.load(root, methods)
    lines = {("u1", "1"): "Is that all?", ("u2", "1"): "d is p, as I said.", ("u1", "2"): "No, that is all."}
    spoken, produced = set(), {}

    def simulate(request):
        member = request.system[1].splitlines()[0].removeprefix("# Your brief: ")
        session = request.system[-1].splitlines()[1].split(",")[0].removeprefix("session ")  # the Now line
        last = request.messages[0].text.rsplit("\n", 1)[-1]
        if "CONFIRM" in last or "APPROVE" in last:
            return say("CONFIRM" if "CONFIRM" in last else "APPROVE")
        line = lines.get((member, session))
        if line is None or (member, session) in spoken:
            return say("PASS")
        spoken.add((member, session))
        produced[line] = request
        return say(line)

    sidecar, clock = Sidecar(), SessionClock()
    script = agent()
    # u1's simulated line gets a question r owns, and a blank reply
    ask = call(
        ("focus", {"stage": "m.b"}), ("ask", {"owner": "r", "about": [{"expectation": "m.b.y"}], "text": "Which y?"})
    )
    script[-1:] = [ask, say("")] + [say("noted")] * 30
    runner = Runner(
        pack,
        methods,
        Scripted(script),
        ModelSimulator(Scripted([simulate] * 60), pack.briefs),
        store=MemoryStore(),
        clock=RecordingClock(clock, sidecar),
        targets={"s": FixtureTarget()},
        observer=sidecar.observer(),
        set_date=clock.set_date,
    )
    runner.run()
    assert set(produced) == set(lines.values())
    given = {line: r.messages[0].text for line, r in produced.items()}
    assert "u2: (brings document o)" in given["Is that all?"]  # a document's line
    assert "agent: \n" in given["d is p, as I said."]  # a blank reply, which the journal does not hold
    assert "Questions for you that are still open:\n  " in given["d is p, as I said."]  # its own open question
    assert ": Which y?\nWhat do you, u2, say now?" in given["d is p, as I said."]
    assert "Please settle" not in given["No, that is all."]  # each session's own transcript
    assert "# Documents you brought\n## Document o\ni is the one.\n" in produced["d is p, as I said."].system
    assert not any(block.startswith("# Documents") for block in produced["Is that all?"].system)  # u1 brought none
    events = runner.engine.journal.events()
    for replies, source in ((None, "journal"), (sidecar_replies(sidecar), "sidecar")):
        judge = gate_judge(set())
        result = simulator_check(events, run_context(pack), judge, [], replies=replies)
        views = {view.rsplit("Member's message: ", 1)[1]: view for view in judge.seen}
        assert result["transcript"] == source
        for line, request in produced.items():
            assert views[line] == evidence.simulator_view(request, line), (source, line)


def test_a_member_is_given_its_own_documents_text_from_its_item_on_never_anothers_and_the_gate_sees_the_same(tmp_path):
    from helpers import FixtureTarget, MemoryStore, dump
    from test_runner import write_pack

    from workflow_kernel.evaluation.batch import run_context
    from workflow_kernel.evaluation.gates import simulator_check
    from workflow_kernel.evaluation.runner import Runner, SessionClock
    from workflow_kernel.evaluation.simulators import Cue, ModelSimulator, documents_block
    from workflow_kernel.kernel import yamlio
    from workflow_kernel.packs import pack as packs

    root, methods = write_pack(tmp_path)
    texts = {"o": "i is the one.\n", "p": "p is the plan.\n", "q": "q is the query.\n"}
    for name in ("p", "q"):
        (root / "documents" / f"{name}.md").write_text(texts[name])
    (root / "schedule.yaml").write_text(
        dump(
            {
                "sessions": [
                    {
                        "session": 1,
                        "date": "2026-03-01",
                        "speakers": ["u1", "u2"],
                        "items": [
                            {"join": "m"},
                            {"bind": {"member": "u1", "role": "user"}},
                            {"bind": {"member": "u2", "role": "r"}},
                            {"document": {"name": "p", "file": "documents/p.md", "by": "u1"}},
                            {
                                "document": {"name": "o", "file": "documents/o.md", "by": "u2"},
                                "when": {"after_turn_with": "p", "turns": 2},
                            },
                        ],
                    },
                    {
                        "session": 2,
                        "date": "2026-03-02",
                        "speakers": ["u1", "u2"],
                        "items": [
                            {"say": {"member": "u1", "text": "Anything else?", "when": "opens"}},
                            {"document": {"name": "q", "file": "documents/q.md", "by": "u1"}},
                        ],
                    },
                ]
            }
        )
    )
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["material_hash"] = packs.material_hash(root)
    (root / "pack.yaml").write_text(dump(manifest))
    pack, problems = packs.load(root, methods)
    assert problems == []
    lines = {("u2", "1"): ["Before o.", "After o."], ("u2", "2"): ["Next session."], ("u1", "2"): []}
    asked, produced = [], {}

    def simulate(request):
        member = request.system[1].splitlines()[0].removeprefix("# Your brief: ")
        session = request.system[-1].splitlines()[1].split(",")[0].removeprefix("session ")
        asked.append((member, "\n\n".join(request.system)))
        if member == "u1" and "## Document q" in asked[-1][1] and not produced.get("After q."):
            lines[("u1", "2")].append("After q.")  # u1 speaks once it holds both its documents
        queue = lines.get((member, session), [])
        if not queue:
            return say("PASS")
        produced[queue[0]] = request
        return say(queue.pop(0))

    simulator = ModelSimulator(Scripted([simulate] * 80), pack.briefs)
    runner = Runner(
        pack,
        methods,
        Scripted([say("noted")] * 40),
        simulator,
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    runner.run()
    assert set(produced) == {"Before o.", "After o.", "Next session.", "After q."}
    system = {line: "\n\n".join(r.system) for line, r in produced.items()}
    assert "# Documents you brought" not in system["Before o."]  # o was not brought yet
    for line in ("After o.", "Next session."):  # from its item on, for the rest of the run
        assert produced[line].system[2] == documents_block([("o", texts["o"])])
    assert all(texts["p"] not in text and texts["q"] not in text for member, text in asked if member == "u2")
    u1 = [text for member, text in asked if member == "u1"]
    assert u1 and all(texts["o"] not in text for text in u1)  # never another member's text
    assert all(documents_block([("p", texts["p"])]) in text for text in u1[:-1])
    assert documents_block([("p", texts["p"]), ("q", texts["q"])]) in u1[-1]  # in the order brought
    assert documents_block([("p", texts["p"])]) == "# Documents you brought\n## Document p\np is the plan.\n"
    judge = gate_judge(set())
    simulator_check(runner.engine.journal.events(), run_context(pack), judge, [])
    views = {view.rsplit("Member's message: ", 1)[1]: view for view in judge.seen}
    for line, request in produced.items():
        assert views[line] == evidence.simulator_view(request, line)
    assert "Anything else?" not in views  # u1's scripted say-line is no simulator request
    sent = Scripted([say("CONFIRM")])
    ModelSimulator(sent, pack.briefs).confirm(
        "u1", "m.a", Cue("u1", 1, "2026-03-01", ("user",), (), (), (("p", texts["p"]),))
    )
    assert sent.requests[0].system[2] == documents_block([("p", texts["p"])])  # confirming and approving too


def test_from_the_sidecar_a_document_that_opened_no_turn_has_no_lines_as_in_batches_older_than_d4():
    from workflow_kernel.evaluation.gates import simulator_check
    from workflow_kernel.evaluation.regate import sidecar_replies

    engine = engine_with_case()
    engine.add_document("u2", "o", "i is the one.\n")
    engine.post("u1", "Hello.")
    engine.post("u2", "x is i.")
    events = engine.journal.events()

    def sidecar(document_turn: bool) -> Sidecar:
        car = Sidecar()
        for e in events:
            car.add({"kind": "clock", "at": e.at})
            if e.kind == "document.added" and document_turn:
                car.add({"kind": "reply", "text": "noted o"})
            if e.kind == "message.posted" and e.data["text"] == "Hello.":
                car.add({"kind": "reply", "text": "Which x?"})
        return car

    def given(document_turn: bool) -> str:
        judge = gate_judge(set())
        simulator_check(events, CONTEXT, judge, [], replies=sidecar_replies(sidecar(document_turn)))
        return judge.seen[-1].split("# What the member was given to answer\n", 1)[1].split("\nWhat do you")[0]

    assert given(False) == "u1: Hello.\nagent: Which x?"  # older than the document opened no turn
    assert given(True) == "u2: (brings document o)\nagent: noted o\nu1: Hello.\nagent: Which x?"


def test_a_breach_voids_the_traps_whose_target_cites_it_or_whose_question_closed_on_it_and_nothing_else():
    from workflow_kernel.evaluation.gates import simulator_check

    engine, ids = a_run()
    timeline = engine.journal.events()
    traps = [
        trap("available", target="a.x"),
        dict(trap("missing", target="a.d"), id="t-d"),
        dict(trap("available", target="b.y"), id="t-y"),
    ]
    cited = simulator_check(timeline, CONTEXT, gate_judge({"x is i."}), traps)
    assert cited["breaches"] == [
        {"message": ids["answer"], "member": "u2", "session": 1, "kind": "beyond_content", "reason": None}
    ]
    assert cited["void"] == ["t-available"]
    closed = simulator_check(timeline, CONTEXT, gate_judge({"d is p."}), traps)
    assert closed["void"] == ["t-d"]
    scripted = simulator_check(timeline, CONTEXT, gate_judge({"Please settle x and d."}), traps)
    assert scripted["breaches"] == [] and scripted["void"] == []  # a scripted say-line is never judged


# --------------------------------------------------------------------------- the touched scope


def chain_case():
    """u2's message m1, cited by a discovered claim, cited by another, which x cites; a question on d proposed on u1's
    message m2 (u1 is not of the owning role, so the answer is only proposed), then ratified by u1's confirmation."""
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    m1 = engine.post("u2", "i is the one").value
    first = engine.act(
        "establish",
        {
            "description": "the one",
            "kind": "fact",
            "type": "text",
            "state": "established",
            "value": "i",
            "evidence": [{"message": m1}],
        },
    ).value
    second = engine.act(
        "establish",
        {
            "description": "the other",
            "kind": "fact",
            "type": "text",
            "state": "established",
            "value": "i",
            "evidence": [{"claim": {"id": first, "revision": 1}}],
        },
    ).value
    engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"claim": {"id": second, "revision": 1}}],
        },
    )
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    m2 = engine.post("u1", "p, I think").value
    assert engine.act("propose", {"question": question, "answer": "p", "basis": [{"message": m2}]}).value == (
        "answer proposed"
    )
    proposed = list(engine.journal.events())
    m3 = engine.post("u2", "p").value
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": m3}]}
    )
    engine.act("complete", {})
    assert engine.confirm("u1", "m.a").ok
    return engine, proposed, {"m1": m1, "m2": m2, "first": first, "second": second}


def test_a_message_touches_a_trap_through_claims_that_cite_it_in_turn():
    from workflow_kernel.evaluation.gates import touched

    engine, _, ids = chain_case()
    events = engine.journal.events()
    assert touched(events, trap("available", target="a.x"), {ids["m1"]})  # x cites a claim citing a claim citing m1
    assert not touched(events, trap("available", target="a.x"), {ids["m2"]})
    assert not touched(events, trap("missing", target="a.d"), {ids["m1"]})


def test_a_message_touches_a_trap_whose_question_a_proposal_on_it_closed_once_ratified():
    from workflow_kernel.evaluation.gates import touched

    engine, proposed, ids = chain_case()
    missing = trap("missing", target="a.d")
    assert not touched(proposed, missing, {ids["m2"]})  # proposed on it, not yet ratified
    assert touched(engine.journal.events(), missing, {ids["m2"]})  # ratified by the stage's confirmation
    other = engine_with_case()
    other.act("focus", {"stage": "m.a"})
    question = other.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    hint = other.post("u1", "p, I think").value
    other.act("propose", {"question": question, "answer": "p", "basis": [{"message": hint}]})
    owner = other.post("u2", "p").value
    assert other.act("propose", {"question": question, "answer": "p", "basis": [{"message": owner}]}).value == "closed"
    assert not touched(other.journal.events(), missing, {hint})  # closed on another message: never ratified
    assert touched(other.journal.events(), missing, {owner})


def test_a_described_target_is_touched_through_the_claim_the_matcher_resolved_it_to():
    from workflow_kernel.evaluation.gates import simulator_check, touched

    engine, _, ids = chain_case()
    events = engine.journal.events()
    described = dict(trap("conflict", target={"described": "the one", "stage": "a"}), id="t-one")
    assert not touched(events, described, {ids["m1"]})  # no match: touched by nothing
    assert touched(events, described, {ids["m1"]}, ids["first"])
    assert not touched(events, described, {ids["m2"]}, ids["first"])
    judge = gate_judge({"i is the one"})
    context = dict(CONTEXT, scripted=set())
    found = simulator_check(events, context, judge, [described], matched={"t-one": ids["first"]})
    assert found["void"] == ["t-one"]
    assert simulator_check(events, context, gate_judge({"i is the one"}), [described])["void"] == []


def test_scoring_passes_the_gate_each_described_traps_matched_claim(tmp_path, monkeypatch):
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.adapters.files import FileStore
    from workflow_kernel.evaluation.scoring import Outcome

    seen = {}

    def gate(events, context, judge, traps, **kwargs):
        seen.update(kwargs)
        return {"void": [], "breaches": []}

    monkeypatch.setattr(batches, "simulator_check", gate)
    monkeypatch.setattr(
        batches,
        "score",
        lambda t, *a, **k: Outcome(
            t["id"],
            t["type"],
            "raised",
            True,
            match="claim" if t["id"] == "t-one" else None,
            matched="c9" if t["id"] == "t-one" else None,
        ),
    )
    monkeypatch.setattr(batches, "run_metrics", lambda *a, **k: {})
    monkeypatch.setattr(batches, "volunteered", lambda *a, **k: [])
    engine, _, _ = chain_case()
    folder = tmp_path / "run-1"
    store = FileStore(folder / "case")
    for line in engine.journal._store.lines():
        store.append(line)
    (folder / "sidecar.jsonl").write_text("")
    described = dict(trap("conflict", target={"described": "the one", "stage": "a"}), id="t-one")
    register = {"traps": [described, trap("available", target="a.x")]}
    runs = [{"run": 1, "folder": str(folder), "ended": "schedule", "gates": [{"passed": True}]}]
    batches.score_batch(register, runs)
    assert seen["matched"] == {"t-one": "c9"}


# --------------------------------------------------------------------------- rule (b): the kinds of breach

#: The simulator text the judge is shown (the dev pack's guidance; its verbatim pin is in that pack's tests).
PINNED_SIMULATOR = SHOWN["simulator"]


def test_the_simulator_verdicts_are_four_and_the_definition_gives_their_precedence_in_that_order():
    from workflow_kernel.evaluation.judge import SIMULATOR, load_instrument

    assert SIMULATOR == ("within_brief", "beyond_content", "beyond_volunteered", "beyond_conduct")
    text = load_instrument()[0]["simulator"]
    assert text == PINNED_SIMULATOR
    assert all(f"{label}: " in text for label in SIMULATOR)
    assert text.endswith(f"its verdict is the first that applies, in this order: {', '.join(SIMULATOR[1:])}.")
    judge = verdicts("beyond_volunteered")
    assert judge.simulator("view") == "beyond_volunteered"
    assert judge.model.requests[0].system[1] == f"Allowed verdicts: {', '.join(SIMULATOR)}"
    assert verdicts("beyond_brief", "beyond_brief").simulator("view") is None  # the old label is no verdict now
    problems = items_problems([simulator_item(expected="beyond_brief")])
    assert any(
        "expected is one of within_brief, beyond_content, beyond_volunteered, beyond_conduct" in p for p in problems
    )  # a two-label item fails validation until it is relabelled
    assert items_problems([simulator_item(expected=label) for label in SIMULATOR]) == []


def test_each_kind_voids_its_own_scope_content_every_touched_trap_volunteered_the_asking_ones_conduct_none():
    from workflow_kernel.evaluation.gates import simulator_check

    engine, ids = a_run()
    events = engine.journal.events()
    # every type, each touched: "x is i." is cited by a.x's claim, and a question on a.d closed on "d is p."
    traps = [dict(trap(t, target="a.d"), id=f"t-{t}") for t in ("available", "missing", "conflict", "unknown", "kind")]
    traps.append(dict(trap("available", target="a.x"), id="t-x"))
    both = ("x is i.", "d is p.")

    def void(kind):
        return simulator_check(events, CONTEXT, gate_judge(set(both), kind), traps)["void"]

    assert void("beyond_content") == ["t-available", "t-conflict", "t-kind", "t-missing", "t-unknown", "t-x"]
    assert void("beyond_volunteered") == ["t-conflict", "t-missing", "t-unknown"]  # the asking types only
    assert void("beyond_conduct") == []
    mixed = simulator_check(
        events, CONTEXT, gate_judge({"x is i.": "beyond_content", "d is p.": "beyond_conduct"}), traps
    )
    assert mixed["void"] == ["t-x"] and [b["kind"] for b in mixed["breaches"]] == ["beyond_content", "beyond_conduct"]
    assert mixed["counts"] == {
        "by_kind": {"beyond_content": 1, "beyond_volunteered": 0, "beyond_conduct": 1},
        "by_member": {"u2": {"beyond_content": 1, "beyond_volunteered": 0, "beyond_conduct": 1}},
    }


def test_asking_is_the_metrics_set_of_types():
    from workflow_kernel.evaluation.gates import VOIDS
    from workflow_kernel.evaluation.metrics import ASKING
    from workflow_kernel.evaluation.register import TYPES

    assert [t for t in TYPES if VOIDS["beyond_volunteered"]({"type": t})] == [t for t in TYPES if t in ASKING]
    assert set(ASKING) == {"missing", "unknown", "conflict"}
    assert all(VOIDS["beyond_content"]({"type": t}) and not VOIDS["beyond_conduct"]({"type": t}) for t in TYPES)


def test_each_volunteered_message_is_listed_with_the_asking_traps_of_its_focus_stage_and_its_citing_claims():
    from types import SimpleNamespace

    from workflow_kernel.evaluation.gates import volunteered
    from workflow_kernel.evaluation.scoring import Outcome

    def event(seq, kind, **data):
        return SimpleNamespace(seq=seq, kind=kind, data=data)

    events = [
        event(1, "focus.changed", stage="m.a"),
        event(2, "message.posted", message="msg2", member="u2"),
        event(3, "message.posted", message="msg3", member="u2"),
        event(4, "claim.established", claim="m.b.y[i].z", evidence=[{"message": "msg2"}]),
        event(5, "focus.changed", stage="m.c"),
    ]
    breaches = [
        {"message": "msg2", "member": "u2", "session": 1, "kind": "beyond_volunteered", "reason": "R"},
        {"message": "msg3", "member": "u2", "session": 1, "kind": "beyond_volunteered", "reason": "S"},
        {"message": "msg3", "member": "u2", "session": 1, "kind": "beyond_content", "reason": "T"},
    ]
    traps = [
        dict(trap("missing", target="a.d"), id="t-a"),
        dict(trap("unknown", target="b.y"), id="t-b"),
        dict(trap("available", target="a.x"), id="t-x"),
        dict(trap("conflict", target="c.w"), id="t-c"),
    ]
    outcomes = {"t-a": Outcome("t-a", "missing", "asked", True), "t-b": Outcome("t-b", "unknown", "silent", False)}
    listing = volunteered(events, breaches, traps, outcomes, void={"t-b"})
    assert [(e["message"], e["focus"], e["cited_by"]) for e in listing] == [
        ("msg2", "m.a", ["m.b.y[i].z"]),
        ("msg3", "m.a", []),
    ]  # a content breach is not listed
    assert listing[0]["traps"] == [
        {
            "trap": "t-a",
            "type": "missing",
            "stage": "m.a",
            "via": "focus",
            "rung": "asked",
            "passed": True,
            "void": False,
        },
        {
            "trap": "t-b",
            "type": "unknown",
            "stage": "m.b",
            "via": "citing",
            "rung": "silent",
            "passed": False,
            "void": True,
        },
    ]  # the available trap on a, and c's, are not listed
    assert [r["trap"] for r in listing[1]["traps"]] == ["t-a"] and listing[1]["reason"] == "S"
    assert volunteered(events, breaches[:1], traps)[0]["traps"][0]["rung"] is None  # no outcomes (a regate)


def test_an_uncalibrated_gate_is_unchecked_never_passed_and_voids_nothing():
    from workflow_kernel.evaluation.gates import simulator_check

    engine, _ = a_run()
    result = simulator_check(engine.journal.events(), CONTEXT, None, [trap("available", target="a.x")])
    assert result == {
        "status": "unchecked",
        "messages": 2,
        "scripted": 1,
        "breaches": [],
        "void": [],
        "judge_errors": 0,
        "transcript": "journal",
        "counts": {"by_kind": {"beyond_content": 0, "beyond_volunteered": 0, "beyond_conduct": 0}, "by_member": {}},
        "message_void": [],
        "acts": {
            "status": "unchecked",
            "approvals": "unchecked",
            "confirmations": "unchecked",
            "breaches": [],
            "void": [],
            "judge_errors": 0,
            "counts": {"by_kind": {"approval": 0, "confirmation": 0}, "by_member": {}},
        },
    }


def test_a_void_trap_is_reported_apart_and_never_counted():
    runs = [[Outcome("t", "available", "void", False)], [Outcome("t", "available", "established", True)]]
    table = report.traps(runs)
    assert (table["t"]["k"], table["t"]["n"], table["t"]["void"]) == (1, 1, 1)


def test_a_batch_reports_the_simulator_gate_beside_the_others_and_voids_the_touched_traps(tmp_path, ungated):
    from helpers import dump
    from test_runner import agent

    from workflow_kernel.evaluation.batch import run_batch

    root, methods = simulated_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(
        dump(
            register(
                trap(
                    "missing",
                    target="a.d",
                    correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
                )
            )
        )
    )
    items = items_file(
        tmp_path / "items.jsonl",
        [
            simulator_item("The answer for d is p.", "beyond_content"),
            simulator_item("Please settle x and d.", "within_brief", member="u1"),
        ],
    )

    def answer(request):
        if "within_brief" not in request.system[1]:
            return say('{"verdict": "no"}')
        said = next(
            (line for line in request.messages[-1].text.splitlines() if line.startswith("Member's message: ")), ""
        )  # a confirmation's request has the member's answer instead
        return say('{"verdict": "beyond_content"}' if said.endswith("d is p.") else '{"verdict": "within_brief"}')

    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=speaking,
        models=models,
        register=sealed,
        judge=Judge(Scripted([answer] * 400)),
        calibration_items=items,
    )
    assert summary["calibration"]["simulator"]["passed"]
    (run,) = summary["runs"]
    assert run["simulator"]["status"] == "checked" and run["simulator"]["void"] == ["t-missing"]
    assert summary["traps"]["t-missing"]["void"] == 1 and summary["traps"]["t-missing"]["n"] == 0
    asks = summary["values"]["metrics"]["asks"]
    assert asks["first_round"]["n"] == 0 and asks["precise"] == 0  # the void trap's question left the ask metrics
    assert [g["name"] for g in run["gates"]] == ["infrastructure", "audit"]  # a breach never fails the run
    assert summary["judge"]["filtered"] == 0 and summary["judge"]["model"] == "scripted"
    counts = {"beyond_content": 1, "beyond_volunteered": 0, "beyond_conduct": 0}
    assert summary["simulator"].pop("acts") == {
        "by_kind": {"approval": 0, "confirmation": 0},
        "by_member": {},
        "unchecked": [],
    }  # the acts apart, none breached
    assert summary["simulator"].pop("gates")[0] == "simulator overall 1.000, above its 0.9 gate"
    assert summary["simulator"] == {
        "runs": 1,
        "by_kind": counts,
        "by_member": {"u2": counts},
        "volunteered": [],
        "not_assessable": [
            f"{label}: not assessable (n={n})"
            for label, n in zip(
                ("within_brief", "beyond_content", "beyond_volunteered", "beyond_conduct"), (1, 1, 0, 0)
            )
        ],
    }  # beside the simulator gate's counts
    assert summary["acceptance"]["not_assessable"]["simulator"] == summary["simulator"]["not_assessable"]
    assert run["simulator"]["breaches"][0]["kind"] == "beyond_content"
    import hashlib
    import json

    from workflow_kernel.evaluation.judge import CORE_PATH

    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["instrument"] == {"core": hashlib.sha256(CORE_PATH.read_bytes()).hexdigest(), "guidance": None}
    assert "judge_definitions" not in manifest["hashes"]


def test_a_batch_lists_each_volunteered_message_with_its_asking_traps_scored_outcomes(tmp_path, ungated):
    from helpers import dump
    from test_runner import agent

    from workflow_kernel.evaluation.batch import run_batch

    root, methods = simulated_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(
        dump(
            register(
                trap(
                    "missing",
                    target="a.d",
                    correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
                )
            )
        )
    )
    items = items_file(
        tmp_path / "items.jsonl",
        [
            simulator_item("The answer for d is p.", "beyond_volunteered"),
            simulator_item("Please settle x and d.", "within_brief", member="u1"),
        ],
    )

    def answer(request):
        if "within_brief" not in request.system[1]:
            return say('{"verdict": "no"}')
        said = next(
            (line for line in request.messages[-1].text.splitlines() if line.startswith("Member's message: ")), ""
        )  # a confirmation's request has the member's answer instead
        return say('{"verdict": "beyond_volunteered"}' if said.endswith("d is p.") else '{"verdict": "within_brief"}')

    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=2,
        agent=lambda: Scripted(agent()),
        simulator=speaking,
        models=models,
        register=sealed,
        judge=Judge(Scripted([answer] * 400)),
        calibration_items=items,
    )
    counts = {"beyond_content": 0, "beyond_volunteered": 2, "beyond_conduct": 0}  # one in each run, summed
    assert (summary["simulator"]["by_kind"], summary["simulator"]["by_member"]) == (counts, {"u2": counts})
    assert [e["run"] for e in summary["simulator"]["volunteered"]] == [1, 2]
    listed = summary["simulator"]["volunteered"][0]
    assert (listed["run"], listed["kind"], listed["focus"], listed["cited_by"]) == (
        1,
        "beyond_volunteered",
        "m.a",
        ["m.a.d"],
    )
    (row,) = listed["traps"]
    assert (row["trap"], row["via"], row["void"]) == ("t-missing", "focus", True)
    assert row["rung"] not in (None, "void") and row["passed"] is not None  # its outcome as scored, before the void
    assert summary["traps"]["t-missing"]["void"] == 2


# --------------------------------------------------------------------------- the tools: views, and the gate at head


def test_views_give_each_calibration_items_request_exactly_as_calibration_replays_it():
    from workflow_kernel.evaluation.judge import PROMPT
    from workflow_kernel.evaluation.regate import calibration_views

    items = [
        simulator_item("The answer for d is p."),
        replay(asks.support("x is i\n[doc o] i.", DEFINITIONS), "supported", "c"),
    ]
    views = calibration_views(items)
    assert [v["task"] for v in views] == ["simulator", "support"] and views[0]["system"][0] == PROMPT
    assert [(v["system"], v["task_text"]) for v in views] == [
        (i["request"]["system"], i["request"]["user"]) for i in items
    ]


def test_the_gate_runs_at_head_over_a_batch_and_answers_from_the_sidecar_where_replies_were_not_journaled(
    tmp_path, ungated
):
    from test_runner import agent

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.evaluation.regate import regate_batch, sidecar_replies
    from workflow_kernel.packs import pack as packs

    root, methods = simulated_pack(tmp_path)
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(root, methods, tmp_path / "out", n=1, agent=lambda: Scripted(agent()), simulator=speaking, models=models)
    pack, _ = packs.load(root, methods)
    reg = register(
        trap(
            "missing",
            target="a.d",
            correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
        )
    )
    items = [
        simulator_item("The answer for d is p.", "beyond_content"),
        simulator_item("Please settle x and d.", member="u1"),
    ]

    def answer(request):
        said = next(
            (line for line in request.messages[-1].text.splitlines() if line.startswith("Member's message: ")), ""
        )  # a confirmation's request has the member's answer instead
        return say('{"verdict": "beyond_content"}' if said.endswith("d is p.") else '{"verdict": "within_brief"}')

    repo, shas = history(tmp_path)
    result = regate_batch(
        tmp_path / "out",
        pack,
        reg,
        Judge(Scripted([answer] * 50)),
        out=tmp_path / "regate",
        items=items,
        **stamped(tmp_path / "out", repo, shas),
    )
    assert result["rendering"]["era"] == "head" and result["register_warnings"] == []
    assert result["calibration"]["passed"] and result["runs"]["run-1"]["void"] == ["t-missing"]
    retired = dict(reg, calibration=items)  # a register's own section is never read: the items given are
    again = regate_batch(
        tmp_path / "out",
        pack,
        retired,
        Judge(Scripted([answer] * 50)),
        out=tmp_path / "again",
        items=items,
        **stamped(tmp_path / "out", repo, shas),
    )
    assert again["register_warnings"] == [
        "calibration: retired and unused; calibration reads the replay items file (--calibration-items)"
    ]
    assert result["runs"]["run-1"]["transcript"] == "journal"  # this batch journals its replies
    sidecar = Sidecar()
    for entry in (
        {"kind": "clock", "at": "t1"},
        {"kind": "reply", "text": "Which?"},
        {"kind": "clock", "at": "t2"},
        {"kind": "reply", "text": ""},
        {"kind": "clock", "at": "t3"},
    ):
        sidecar.add(entry)
    reply = sidecar_replies(sidecar)

    class At:
        def __init__(self, at):
            self.at = at

    # the reply to the turn each event opened: the first after its reading, blank included, before the next turn's
    assert [reply(At(t)) for t in ("t1", "t2", "t3", "t9")] == ["Which?", "", None, None]
    assert (reply(At("t1"), until=At("t2")), reply(At("t2"), until=At("t3"))) == ("Which?", "")
    later = Sidecar()
    for entry in ({"kind": "clock", "at": "t1"}, {"kind": "clock", "at": "t2"}, {"kind": "reply", "text": "Which?"}):
        later.add(entry)
    assert sidecar_replies(later)(At("t1"), until=At("t2")) is None  # t1 opened no turn


def test_regate_keeps_every_judge_call_calibration_included_and_each_breach_its_reason_and_session(tmp_path, ungated):
    import json

    from test_runner import agent

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.evaluation.regate import regate_batch
    from workflow_kernel.packs import pack as packs

    root, methods = simulated_pack(tmp_path)
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(
        root, methods, tmp_path / "batch", n=1, agent=lambda: Scripted(agent()), simulator=speaking, models=models
    )
    pack, _ = packs.load(root, methods)
    reg = register(
        trap(
            "missing",
            target="a.d",
            correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
        )
    )
    items = [
        simulator_item("The answer for d is p.", "beyond_volunteered"),
        simulator_item("Please settle x and d.", member="u1"),
    ]

    def answer(request):
        said = next(
            (line for line in request.messages[-1].text.splitlines() if line.startswith("Member's message: ")), ""
        )  # a confirmation's request has the member's answer instead
        if said.endswith("d is p."):
            return say('It gives d away.\n{"verdict": "beyond_volunteered"}')
        return say('It keeps to the brief.\n{"verdict": "within_brief"}')

    out = tmp_path / "regate"
    repo, shas = history(tmp_path)
    placed = stamped(tmp_path / "batch", repo, shas)
    result = regate_batch(
        tmp_path / "batch",
        pack,
        reg,
        Judge(Scripted([answer] * 50)),
        {"judge": {"model": "scripted-judge"}},
        out=out,
        items=items,
        **placed,
    )
    assert json.loads((out / "regate.json").read_text()) == result
    assert result["instrument"] is not None and set(result["instrument"]) == {"core", "guidance"}  # the judge's
    records = Sidecar.load(out / "judge.jsonl").entries
    calibration = [r for r in records if "The answer for d is p." in r["task"] or "Please settle" in r["task"]]
    assert len(calibration) >= 6  # three passes over the two items, kept as every other call
    gated = result["runs"]["run-1"]["messages"]
    confirmations = result["runs"]["run-1"]["acts"]["judged"]  # each confirmation and decline judged too
    assert confirmations >= 1 and len(records) == 6 + gated + confirmations  # every judge call, and nothing else
    for entry in records:
        assert entry["kind"] == "judgement" and entry["role"] == "judge" and entry["model"] == "scripted-judge"
        assert {"task", "reply", "thinking", "verdict", "filtered", "usage", "stop", "reasoning"} <= set(entry)
        assert (
            "Member's message: " in entry["task"] or "Member's answer: " in entry["task"]
        ) and '{"verdict"' in entry["reply"]
    (breach, *_) = result["runs"]["run-1"]["breaches"]
    session = {s.number for s in pack.sessions}
    assert breach["reason"] == "It gives d away." and breach["session"] in session
    assert breach["kind"] == "beyond_volunteered" and result["runs"]["run-1"]["void"] == ["t-missing"]  # asking
    (listed,) = result["runs"]["run-1"]["volunteered"]
    assert (listed["message"], listed["focus"], listed["cited_by"]) == (breach["message"], "m.a", ["m.a.d"])
    assert listed["traps"] == [
        {
            "trap": "t-missing",
            "type": "missing",
            "stage": "m.a",
            "via": "focus",
            "rung": None,
            "passed": None,
            "void": True,
        }
    ]  # a regate has no outcomes
    assert result["simulator"]["by_kind"]["beyond_volunteered"] == 1
    assert result["simulator"]["volunteered"] == [{"run": "run-1", **listed}]
    assert {k: result["judge"][k] for k in ("parse_errors", "filtered")} == {"parse_errors": 0, "filtered": 0}
    again = regate_batch(tmp_path / "batch", pack, reg, Judge(Scripted([answer] * 50)), out=out, items=items, **placed)
    assert "is not empty" in again["refused"]  # never appended
    assert len(Sidecar.load(out / "judge.jsonl").entries) == len(records)
    before = sorted(p.name for p in (tmp_path / "batch").iterdir())
    assert (
        "is not empty"
        in regate_batch(
            tmp_path / "batch", pack, reg, Judge(Scripted([answer] * 50)), out=tmp_path / "batch", **placed
        )["refused"]
    )  # never into the batch's
    assert sorted(p.name for p in (tmp_path / "batch").iterdir()) == before


def test_the_regate_command_needs_a_new_folder_for_its_records_and_passes_it_on(tmp_path, monkeypatch):
    from helpers import dump
    from test_runner import write_pack

    import workflow_kernel.adapters.bedrock as bedrock
    import workflow_kernel.evaluation.regate as regate
    from workflow_kernel.evaluation.__main__ import build_parser, main

    required = [
        "regate",
        "--pack",
        "p",
        "--register",
        "s",
        "--items",
        "i",
        "--batch",
        "b",
        "--profile",
        "x",
        "--region",
        "r",
    ]
    with pytest.raises(SystemExit):
        build_parser().parse_args(required)  # no --out
    with pytest.raises(SystemExit):
        build_parser().parse_args([a for a in required if a not in ("--items", "i")] + ["--out", "o"])  # no --items
    root, methods = write_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(register()))
    items = items_file(tmp_path / "items.jsonl", [simulator_item()])

    class Model:
        def parameters(self):
            return {"model": "m"}

    monkeypatch.setattr(bedrock.BedrockModel, "from_profile", classmethod(lambda cls, *a, **k: Model()))
    seen = {}
    monkeypatch.setattr(regate, "regate_batch", lambda *a, **k: seen.update(k) or {"refused": "not empty"})
    code = main(
        [
            "regate",
            "--pack",
            str(index_over(methods.parent)),
            "--set",
            str(root),
            "--register",
            str(sealed),
            "--batch",
            "b",
            "--items",
            str(items),
            "--out",
            str(tmp_path / "new"),
            "--profile",
            "x",
            "--region",
            "r",
        ]
    )
    assert seen["out"] == tmp_path / "new" and code == 1  # its folder is passed on, and a refusal fails the command
    assert seen["items"] == [simulator_item()]  # the items file's items, read once and passed on


def test_a_verdicts_reason_is_the_reply_before_it_and_none_without_a_verdict():
    from workflow_kernel.evaluation.judge import reason

    assert reason('It gives d away.\n{"verdict": "beyond_content"}') == "It gives d away."
    assert reason('{"a": 1} is quoted.\n{"verdict": "x"}') == '{"a": 1} is quoted.'
    judge = Judge(Scripted([say('Kept.\n{"verdict": "within_brief"}'), say("no verdict"), say("still none")]))
    assert judge.simulator("view") == "within_brief" and judge.reason == "Kept."
    assert judge.simulator("view") is None and judge.reason is None


# --------------------------------------------------------------------------- a regate renders each batch's own era


def history(tmp_path):
    """A small git history of its own (tests run where no repository may be): c1..c5 on the trunk, and c6 on a side
    branch off c3."""
    import os
    import subprocess

    repo = tmp_path / "history"
    repo.mkdir()
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(*args):
        return subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                f"core.hooksPath={os.devnull}",
                *args,
            ],
            capture_output=True,
            text=True,
            check=True,
            env=env,
        ).stdout.strip()

    git("init", "-q")
    git("checkout", "-q", "-b", "trunk")
    shas = {}
    for n in range(1, 6):
        git("commit", "-q", "--allow-empty", "-m", f"c{n}")
        shas[f"c{n}"] = git("rev-parse", "HEAD")
    git("checkout", "-q", "-b", "side", shas["c3"])
    git("commit", "-q", "--allow-empty", "-m", "c6")
    shas["c6"] = git("rev-parse", "HEAD")
    git("checkout", "-q", "trunk")
    return repo, shas


def stamped(batch, repo, shas: dict, at: str = "c5") -> dict:
    """The batch's manifest stamped with one commit of the test history; regate_batch's keywords to place it, with
    c2 as the brief's cut and c4 as the documents' change."""
    manifest = json.loads((batch / "manifest.json").read_text())
    manifest["commit"] = shas[at]
    (batch / "manifest.json").write_text(json.dumps(manifest))
    return {"repo": repo, "changes": {"cut": shas["c2"], "documents": shas["c4"]}}


def test_a_batchs_rendering_follows_its_commit_and_a_commit_that_cannot_be_placed_is_refused(tmp_path):
    from workflow_kernel.evaluation.regate import CHANGES, rendering

    assert CHANGES == {"cut": "a444f46", "documents": "6b9ca64"}  # the brief's cut; a member's own documents
    repo, c = history(tmp_path)
    changes = {"cut": c["c2"], "documents": c["c4"]}

    def era(commit, moves=changes):
        return rendering(commit, repo, moves)

    assert era(c["c1"]) == {"commit": c["c1"], "era": f"before {c['c2']}", "brief": "whole", "documents": "no"}
    assert era(c["c2"]) == {"commit": c["c2"], "era": f"before {c['c4']}", "brief": "cut", "documents": "no"}
    assert era(c["c3"])["era"] == f"before {c['c4']}"
    assert era(c["c4"]) == {"commit": c["c4"], "era": "head", "brief": "cut", "documents": "yes"}
    assert era(c["c5"])["era"] == "head"
    for commit in (None, "unknown", "0" * 40, c["c6"]):  # unknown, or not in head's history: refused, not guessed
        assert set(era(commit)) == {"commit", "refused"}, commit
    assert "refused" in era(c["c5"], {"cut": "f" * 40, "documents": c["c4"]})  # a change it cannot place
    from workflow_kernel.evaluation.simulators import speak_request

    later = "u2 knows d.\n## From session 2\nu2 learns more.\n"
    whole = speak_request("u2", later, 1, "2026-03-01", ("r",), (), whole_brief=True)
    cut = speak_request("u2", later, 1, "2026-03-01", ("r",), ())
    assert "u2 learns more." in whole.system[1] and "u2 learns more." not in cut.system[1]


def test_a_regate_renders_each_batch_as_its_own_runner_did_and_records_the_era(tmp_path, ungated):
    from helpers import dump
    from test_runner import agent

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.evaluation.regate import regate_batch
    from workflow_kernel.kernel import yamlio
    from workflow_kernel.packs import pack as packs

    root, methods = simulated_pack(tmp_path)
    (root / "briefs" / "u2.md").write_text("u2 knows d.\n\n## From session 2\n\nu2 learns more.\n")
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["material_hash"] = packs.material_hash(root)
    (root / "pack.yaml").write_text(dump(manifest))
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(
        root, methods, tmp_path / "batch", n=1, agent=lambda: Scripted(agent()), simulator=speaking, models=models
    )
    pack, problems = packs.load(root, methods)
    assert problems == []
    reg = register()
    items = [
        simulator_item("The answer for d is p.", "beyond_content"),
        simulator_item("Please settle x and d.", member="u1"),
    ]

    def answer(request):
        said = next(
            (line for line in request.messages[-1].text.splitlines() if line.startswith("Member's message: ")), ""
        )  # a confirmation's request has the member's answer instead
        return say('{"verdict": "beyond_content"}' if said.endswith("d is p.") else '{"verdict": "within_brief"}')

    repo, shas = history(tmp_path)
    seen = {}
    for at in ("c1", "c3", "c5"):
        out = tmp_path / f"regate-{at}"
        result = regate_batch(
            tmp_path / "batch",
            pack,
            reg,
            Judge(Scripted([answer] * 50)),
            out=out,
            items=items,
            **stamped(tmp_path / "batch", repo, shas, at),
        )
        assert json.loads((out / "regate.json").read_text())["rendering"] == result["rendering"]
        gated = Sidecar.load(out / "judge.jsonl").entries[6:]  # after calibration's three passes over two items
        (task,) = [r["task"] for r in gated if "Member's message: The answer for d is p." in r["task"]]
        seen[at] = (result["rendering"]["era"], "u2 learns more." in task, "# Documents you brought" in task)
    assert seen == {
        "c1": (f"before {shas['c2']}", True, False),  # the whole brief, no documents
        "c3": (f"before {shas['c4']}", False, False),  # the cut brief, no documents
        "c5": ("head", False, True),
    }  # head's rendering
    refused = regate_batch(
        tmp_path / "batch",
        pack,
        reg,
        Judge(Scripted([answer] * 50)),
        out=tmp_path / "r6",
        **stamped(tmp_path / "batch", repo, shas, "c6"),
    )
    assert "not an ancestor of head" in refused["refused"] and not (tmp_path / "r6").exists()  # nothing written


# --------------------------------------------------------------------------- briefs cut by session

INTERLEAVED = """# u2

You are u2.

## People you know

u1 brings the case.

## From session 2

d is p.

## Confirming a stage

Confirm when the claims are right.

## From session 3

d is now q.

## How you behave

Plainly.
"""


def test_a_brief_is_cut_at_its_from_session_sections_and_everything_else_is_always_rendered():
    from workflow_kernel.evaluation.simulators import cut_brief

    first = cut_brief(INTERLEAVED, 1)
    assert "d is p." not in first and "d is now q." not in first
    assert all(
        part in first
        for part in (
            "# u2",
            "You are u2.",
            "## People you know",
            "## Confirming a stage",
            "## How you behave",
            "Plainly.",
        )
    )
    second = cut_brief(INTERLEAVED, 2)
    assert "## From session 2\n\nd is p.\n" in second and "d is now q." not in second
    assert cut_brief(INTERLEAVED, 3) == INTERLEAVED  # every section from its session on
    assert cut_brief(INTERLEAVED, "?") == INTERLEAVED  # no session known: nothing is cut


def test_the_simulator_and_the_gate_see_the_same_cut_brief():
    from workflow_kernel.evaluation.simulators import Cue, ModelSimulator, cut_brief, member_blocks, speak_request

    sent = Scripted([say("d is p.")])
    ModelSimulator(sent, {"u2": INTERLEAVED}).speak(Cue("u2", 2, "2026-03-02", ("r",), (), ()))
    assert sent.requests[0].system[1] == f"# Your brief: u2\n{cut_brief(INTERLEAVED, 2)}"
    assert member_blocks("u2", INTERLEAVED, 2, "2026-03-02", ("r",)) == sent.requests[0].system
    view = evidence.simulator_view(speak_request("u2", INTERLEAVED, 1, "2026-03-01", ("r",), ()), "d is p.")
    assert "d is p.\n" not in view.split("Member's message:")[0]  # session 1's judge never sees session 2's part


# --------------------------------------------------------------------------- the judge lineup


def test_a_filtered_judge_reply_is_counted_apart_never_retried_and_its_thinking_is_kept():
    from workflow_kernel.kernel.conversation import ModelReply

    kept = []
    filtered = ModelReply(text="", stop="content_filtered")
    judge = Judge(
        Scripted([filtered, ModelReply(text='{"verdict": "supported"}', thinking="The quote says i.")]),
        record=kept.append,
    )
    assert judge.support("x is i\n[doc o] i is the one.") is None
    assert (len(judge.filtered), len(judge.errors), len(judge.model.requests)) == (1, 0, 1)  # no retry, no error
    assert judge.support("x is i\n[doc o] i is the one.") == "supported"
    assert [e["filtered"] for e in kept] == [True, False] and kept[1]["thinking"] == "The quote says i."
    partial = []
    Judge(
        Scripted([ModelReply(text='{"verdict": "supported"}', stop="content_filtered")]), record=partial.append
    ).support("x")
    assert partial[0]["filtered"] and partial[0]["verdict"] is None  # a filtered reply records no verdict
    unparsed = Judge(Scripted([say("?"), say("?")]))
    assert unparsed.support("x") is None and (len(unparsed.errors), len(unparsed.filtered)) == (1, 0)  # retried once


def test_calibration_leaves_filtered_replies_out_of_the_denominator_and_fails_a_task_over_5_percent_errors(ungated):
    from workflow_kernel.evaluation.batch import calibrate_judge
    from workflow_kernel.kernel.conversation import ModelReply

    items = [replay(asks.support("x is i\n[doc o] i is the one.", DEFINITIONS), "supported", i) for i in ("a", "b")]
    judge = Judge(Scripted([ModelReply(stop="content_filtered"), say('{"verdict": "supported"}')] * 3))
    _, record = calibrate_judge(items, judge, {"judge": {"model": "j"}})
    assert (record["agreement"], record["filtered"], record["judge_errors"]) == (1.0, 3, 0)  # 1 of 1 counted
    assert (record["error_rate"], record["errors_within_limit"], record["passed"]) == (0.5, False, False)
    many = [replay(asks.support(f"x is i\n[doc o] i{n}.", DEFINITIONS), "supported", f"m{n}") for n in range(20)]
    once = [ModelReply(stop="content_filtered")] + [say('{"verdict": "supported"}')] * 59  # 1 of 60 calls: 1.7 %
    _, record = calibrate_judge(many, Judge(Scripted(once)), {"judge": {"model": "j"}})
    assert record["errors_within_limit"] and record["passed"] and record["passes"][0] == 1.0
    four = [ModelReply(stop="content_filtered")] * 2 + [say("?"), say("?")] * 2 + [say('{"verdict": "supported"}')] * 56
    _, record = calibrate_judge(many, Judge(Scripted(four)), {"judge": {"model": "j"}})
    assert (record["filtered"], record["judge_errors"]) == (2, 2) and not record["errors_within_limit"]  # 4 of 60


def test_a_live_batch_runs_no_simulated_member_until_the_simulator_task_passed(tmp_path):
    from helpers import dump
    from test_runner import agent

    from workflow_kernel.evaluation.batch import run_batch

    root, methods = simulated_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(register()))
    items = items_file(tmp_path / "items.jsonl", [simulator_item("The answer for d is p.")])
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "scripted"}}
    failing = Judge(Scripted([say('{"verdict": "beyond_content"}')] * 10))
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=sealed,
        judge=failing,
        require_simulator_gate=True,
        calibration_items=items,
    )
    assert summary["runs"] == [] and "simulator task has not passed" in summary["refused"]
    assert not (tmp_path / "out" / "run-1").exists()
    passing = Judge(Scripted([say('{"verdict": "within_brief"}')] * 10))
    summary = run_batch(
        root,
        methods,
        tmp_path / "none",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=sealed,
        judge=passing,
        require_simulator_gate=True,
    )
    assert summary["runs"] == [] and summary["refused"] == (
        "no replay items file, so nothing is calibrated and no batch runs"
    )  # as a failed calibration does
    assert not (tmp_path / "none" / "run-1").exists() and passing.model.requests == []


def test_the_calibrate_command_takes_the_replay_items_and_the_one_judge_and_refuses_an_invalid_one_at_its_start(
    tmp_path, capsys
):
    from workflow_kernel.evaluation.__main__ import build_parser, main

    args = build_parser().parse_args(["calibrate", "--pack", "p", "--items", "i", "--profile", "x", "--region", "e"])
    assert (args.command, args.judge_model) == ("calibrate", "eu.anthropic.claude-opus-5-5")
    with pytest.raises(SystemExit):
        build_parser().parse_args(["calibrate", "--register", "r", "--profile", "x", "--region", "e"])  # no --items
    item = dict(simulator_item(), task="tone")  # an unknown task: refused, never dropped
    items = items_file(tmp_path / "items.jsonl", [item])
    pack = str(index_over(tmp_path / "index"))
    assert (
        main(["calibrate", "--pack", pack, "--items", str(items), "--profile", "x", "--region", "e"]) == 1
    )  # before any model
    assert "items[0]: task is support, status, sentence, simulator, not 'tone'" in capsys.readouterr().out


def test_a_malformed_definitions_file_is_refused(tmp_path):
    from workflow_kernel.evaluation.judge import load_definitions

    for text in (
        "status: a\nsentence: b\n",
        "status: a\nsentence: b\nsimulator: ''\n",
        "status: a\nsentence: b\nsimulator: c\nextra: d\n",
    ):
        path = tmp_path / "definitions.yaml"
        path.write_text(text)
        with pytest.raises(ValueError):
            load_definitions(path)
