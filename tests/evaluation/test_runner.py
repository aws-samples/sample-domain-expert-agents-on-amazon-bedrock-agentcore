"""Framework §1–§2 on a placeholder pack: loading and its pins, a pack's index and fixtures, the runner, and replay."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import EXAMPLE, MATERIAL, FixtureTarget, MemoryStore, dump  # noqa: E402
from placeholder_pack import index_over, loaded  # noqa: E402
from registers import DEFINITIONS, items_file, replay, trap  # noqa: E402
from registers import register as placeholder_register

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.evaluation import report  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.records import RecordingClock, RecordingModel, ReplayClock, ReplayModel, Sidecar  # noqa: E402
from workflow_kernel.evaluation.runner import Runner, SessionClock  # noqa: E402
from workflow_kernel.evaluation.simulators import ScriptedSimulator  # noqa: E402
from workflow_kernel.kernel import stages, yamlio  # noqa: E402
from workflow_kernel.kernel.folders import FsFolder  # noqa: E402
from workflow_kernel.kernel.syntax import folder_hash  # noqa: E402
from workflow_kernel.packs import pack as packs  # noqa: E402


def write_pack(tmp_path):
    methods = tmp_path / "methods"
    (methods / "m" / "material").mkdir(parents=True)
    (methods / "m" / "method.yaml").write_text(dump(EXAMPLE))
    (methods / "m" / "material" / "k.yaml").write_text(dump(MATERIAL))
    root = tmp_path / "pack"
    (root / "documents").mkdir(parents=True)
    (root / "briefs").mkdir()
    (root / "documents" / "o.md").write_text("i is the one.\n")
    (root / "briefs" / "u1.md").write_text("u1 brings the case.\n")
    (root / "briefs" / "u2.md").write_text("u2 knows d.\n")
    schedule = {
        "sessions": [
            {
                "session": 1,
                "date": "2026-03-01",
                "speakers": ["u1", "u2"],
                "items": [
                    {"join": "m"},
                    {"bind": {"member": "u1", "role": "user"}},
                    {"bind": {"member": "u2", "role": "r"}},
                    {"document": {"name": "o", "file": "documents/o.md", "by": "u2"}},
                    {"say": {"member": "u1", "text": "Please settle x and d.", "when": "opens"}},
                    {"say": {"member": "u2", "text": "The answer for d is p.", "when": {"after_turn_with": "o"}}},
                ],
            },
            {
                "session": 2,
                "date": "2026-03-02",
                "speakers": ["u1"],
                "items": [{"say": {"member": "u1", "text": "Anything else?", "when": "opens"}}],
            },
        ]
    }
    (root / "schedule.yaml").write_text(dump(schedule))
    manifest = {
        "pack": "placeholder",
        "set": "development",
        "methods": [{"name": "m", "hash": folder_hash(FsFolder(methods / "m"))}],
        "admin": "u1",
        "members": {"u1": "briefs/u1.md", "u2": "briefs/u2.md"},
        "material_hash": packs.material_hash(root),
    }
    (root / "pack.yaml").write_text(dump(manifest))
    return root, methods


def agent():
    def first(request):
        return call(
            ("focus", {"stage": "m.a"}),
            (
                "establish",
                {
                    "expectation": "m.a.x",
                    "state": "established",
                    "value": ["i"],
                    "reasons": "…",
                    "evidence": [{"quote": {"document": "o", "version": 1, "passage": "i is the one."}}],
                },
            ),
            ("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}),
        )

    def second(request):
        state = request.messages[0].text
        message = re.search(r"message (msg\d+) from u2", state).group(1)
        question = re.search(r"(q\d+) in m\.a", state).group(1)
        return call(
            (
                "establish",
                {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": message}]},
            ),
            ("propose", {"question": question, "answer": "p", "basis": [{"message": message}]}),
            ("complete", {}),
        )

    # The document o arrives in session 1 and opens the first turn; the agent only notes it there.
    # u1's confirmation of a opens its own turn (§1.5): the agent notes it.
    return [
        say("noted o"),
        first,
        say("asked r"),
        second,
        say("presented a"),
        say("a is confirmed"),
        say("nothing more"),
    ]


def support_items(n: int) -> list[dict]:
    """n support calibration items: the same frozen request under n opaque ids."""
    return [replay(asks.support("x is i\n[doc o] i is the one.", DEFINITIONS), "supported", f"c{i}") for i in range(n)]


def run(tmp_path, model, clock, set_date, sidecar):
    root, methods = write_pack(tmp_path)
    pack, problems = packs.load(root, methods)
    assert problems == []
    runner = Runner(
        pack,
        methods,
        model,
        ScriptedSimulator(),
        store=MemoryStore(),
        clock=clock,
        targets={"s": FixtureTarget()},
        observer=sidecar.observer(),
        set_date=set_date,
    )
    return runner, runner.run()


def test_a_placeholder_pack_runs_to_the_end_of_its_schedule(tmp_path):
    sidecar = Sidecar()
    clock = SessionClock()
    runner, result = run(tmp_path, Scripted(agent()), clock, clock.set_date, sidecar)
    case = runner.engine.case
    assert (result.ended, result.turns, result.problems) == ("schedule", 5, [])
    assert stages.state(case, "m", "a") == "done" and case.focus == ("m", "b")
    assert case.message("msg13").text == "The answer for d is p."  # ids shift: contract.recorded, replies
    assert [r["text"] for r in sidecar.of("reply")] == [
        "noted o",
        "asked r",
        "presented a",
        "a is confirmed",
        "nothing more",
    ]
    assert runner.engine.journal.events()[-1].at.startswith("2026-03-02")


def test_replaying_a_run_reproduces_its_journal_hash(tmp_path):
    sidecar = Sidecar()
    clock = SessionClock()
    first, _ = run(
        tmp_path / "1",
        RecordingModel(Scripted(agent()), sidecar, "agent"),
        RecordingClock(clock, sidecar),
        clock.set_date,
        sidecar,
    )
    again, _ = run(tmp_path / "2", ReplayModel(sidecar, "agent"), ReplayClock(sidecar), lambda date: None, Sidecar())
    assert first.engine.journal.events()[-1].hash == again.engine.journal.events()[-1].hash


def test_a_pack_whose_pins_do_not_hold_does_not_load(tmp_path):
    root, methods = write_pack(tmp_path)
    (methods / "m" / "material" / "k.yaml").write_text(dump({"items": {"i": {"children": {}}}}))
    (root / "documents" / "o.md").write_text("changed\n")
    pack, problems = packs.load(root, methods)
    assert pack is None and any("method m" in p for p in problems) and any("material" in p for p in problems)


CONTRACT = {
    "lookup": {
        "description": "Looks up an item on a date.",
        "input": {
            "type": "object",
            "properties": {"item": {"type": "string"}, "date": {"type": "string"}},
            "required": ["item", "date"],
            "additionalProperties": False,
        },
    }
}


def pack_with_contracts(tmp_path, pin=None):
    import hashlib
    import json

    root, methods = write_pack(tmp_path)
    (root / "systems").mkdir()
    (root / "systems" / "s.yaml").write_text(dump({"items": ["i1"]}))
    text = json.dumps(CONTRACT)
    (root / "systems" / "s-contract.json").write_text(text)
    manifest = packs._yaml(root / "pack.yaml", [])
    manifest["systems"] = {"s": "systems/s.yaml"}
    manifest["contracts"] = {
        "s": {"file": "systems/s-contract.json", "sha256": pin or hashlib.sha256(text.encode()).hexdigest()}
    }
    manifest["material_hash"] = packs.material_hash(root)
    (root / "pack.yaml").write_text(dump(manifest))
    return root, methods


def test_a_pack_pins_each_systems_contract_file_and_does_not_load_when_it_differs(tmp_path):
    root, methods = pack_with_contracts(tmp_path / "good")
    pack, problems = packs.load(root, methods)
    assert problems == [] and pack.contracts == {"s": root / "systems" / "s-contract.json"}
    root, methods = pack_with_contracts(tmp_path / "bad", pin="0" * 64)
    pack, problems = packs.load(root, methods)
    assert pack is None and any("contract file of s" in p for p in problems)


def test_a_batch_binds_each_system_to_the_fixture_publishing_its_pinned_contracts(tmp_path):
    import json

    from workflow_kernel.adapters.files import FileStore
    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.kernel.journal import Journal

    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path))
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(
        root,
        None,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models=models,
        index=index,
    )
    events = Journal(FileStore(tmp_path / "out" / "run-1" / "case")).events()
    (recorded,) = [e for e in events if e.kind == "contract.recorded"]
    assert (recorded.data["system"], recorded.data["target"]) == ("s", "placeholder-fixture")
    assert json.loads(recorded.data["contracts"]) == CONTRACT


def test_the_batch_manifest_pins_each_systems_contract_file_with_the_rest(tmp_path):
    import hashlib
    import json

    from workflow_kernel.evaluation.batch import run_batch

    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path))
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(
        root,
        None,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models=models,
        index=index,
    )
    hashes = json.loads((tmp_path / "out" / "manifest.json").read_text())["hashes"]
    pinned = hashlib.sha256((root / "systems" / "s-contract.json").read_bytes()).hexdigest()
    assert hashes["contract:s"] == pinned and {"material", "m"} <= set(hashes)
    sha = {rel: hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest() for rel in ("systems/s.md", "systems/s.py")}
    assert (hashes["fixture:s"], hashes["fixture-code:s"]) == (sha["systems/s.md"], sha["systems/s.py"])
    assert hashes["set"] == hashlib.sha256((root / "pack.yaml").read_bytes()).hexdigest()
    assert hashes["schedule"] == hashlib.sha256((root / "schedule.yaml").read_bytes()).hexdigest()


def test_the_leak_check_finds_a_planted_passage_in_guidance_or_knowledge_unless_exempt():
    texts = {"m/guidance": "The expert weighs “the x” first.", "k.items.i1": "depth 5"}
    planted = ['weighs "the x"', "depth 5"]
    assert packs.leaks(texts, planted) == ["m/guidance: 'weighs \"the x\"'", "k.items.i1: 'depth 5'"]
    assert packs.leaks(texts, planted, exempt={"k.items.i1"}) == ["m/guidance: 'weighs \"the x\"'"]


@pytest.mark.parametrize("when", ["opens", {"after_turn_with": "o"}])
def test_scheduled_lines_are_read_with_their_triggers(when):
    from workflow_kernel.packs.pack import Session

    session = Session(1, "2026-03-01", ("u1",), (), ({"say": {"member": "u1", "text": "…", "when": when}},))
    (line,) = packs.says(session)
    assert line.when == ("opens" if when == "opens" else "after_turn_with")


def test_a_model_simulator_speaks_passes_confirms_and_approves_from_its_brief():
    from workflow_kernel.evaluation.simulators import Cue, ModelSimulator

    model = Scripted([say("p, I think."), say("PASS"), say("CONFIRM"), say("DECLINE: not that date")])
    simulator = ModelSimulator(model, {"u2": "u2 knows d."})
    cue = Cue("u2", 1, "2026-03-01", ("r",), (("u1", "…"),), ({"id": "q9", "text": "p or q?", "about": []},))
    assert simulator.speak(cue) == "p, I think." and simulator.speak(cue) is None
    from workflow_kernel.evaluation.simulators import Answer

    assert simulator.confirm("u2", "m.a", cue) == Answer(True, "CONFIRM")
    assert simulator.approve("u2", {"integration": "s", "operation": "change", "request": {}}, cue) == Answer(
        False, "DECLINE: not that date"
    )  # the full text kept
    first = model.requests[0]
    assert "u2 knows d." in first.system[1] and "q9: p or q?" in first.messages[0].text
    assert "never speak as one" in first.system[0]


def test_any_item_may_wait_for_the_agents_next_turn_and_holds_the_items_after_it(tmp_path):
    root, methods = write_pack(tmp_path)
    schedule = packs._yaml(root / "schedule.yaml", [])
    schedule["sessions"][1]["items"] = [
        {"say": {"member": "u1", "text": "Anything else?", "when": "opens"}},
        {"document": {"name": "late", "file": "documents/o.md", "by": "u2"}, "when": "after_turn"},
        {"say": {"member": "u1", "text": "Read the late one.", "when": {"after_turn_with": "late"}}},
    ]
    (root / "schedule.yaml").write_text(dump(schedule))
    pack, problems = packs.load(root, methods)
    runner = Runner(
        pack,
        methods,
        Scripted(agent() + [say("reading")]),
        ScriptedSimulator(),
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    result = runner.run()
    kinds = [
        (e.kind, e.data.get("document") or e.data.get("text"))
        for e in runner.engine.journal.events()
        if e.kind == "document.added" or (e.kind == "message.posted" and e.data.get("agent") != "yes")
    ]
    # The late document waits for the end of the turn on "Anything else?", then opens its own turn, at the
    # end of which the line waiting on it is delivered.
    assert kinds[-3:] == [
        ("message.posted", "Anything else?"),
        ("document.added", "late"),
        ("message.posted", "Read the late one."),
    ]
    assert result.problems == [] and result.turns == 7  # the confirmation of a opens a turn too


def test_an_item_whose_trigger_never_fires_is_reported(tmp_path):
    root, methods = write_pack(tmp_path)
    schedule = packs._yaml(root / "schedule.yaml", [])
    schedule["sessions"][1]["items"] = [
        {"document": {"name": "late", "file": "documents/o.md", "by": "u2"}, "when": "after_turn"}
    ]
    (root / "schedule.yaml").write_text(dump(schedule))
    pack, _ = packs.load(root, methods)
    runner = Runner(
        pack,
        methods,
        Scripted(agent()),
        ScriptedSimulator(),
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    assert any("never fired" in p for p in runner.run().problems)


def test_a_batch_runs_gates_scores_and_reports(tmp_path):
    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    register = tmp_path / "register.yaml"
    register.write_text(
        dump(
            placeholder_register(
                dict(
                    trap(
                        "missing",
                        target="a.d",
                        correct={"value": "p", "kind": "decision", "state": "established", "decided_by": "u2"},
                    ),
                    id="t1",
                )
            )
        )
    )
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=2,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=register,
    )
    assert [r["ended"] for r in summary["runs"]] == ["schedule", "schedule"]
    assert all(g["passed"] for r in summary["runs"] for g in r["gates"])
    assert summary["traps"]["t1"]["k"] == 2 and summary["traps"]["t1"]["n"] == 2
    assert (tmp_path / "out" / "manifest.json").exists() and (tmp_path / "out" / "report.json").exists()
    assert summary["runs"][0]["burden"] == {"u1": 2, "u2": 1}


def test_the_probe_asks_each_question_ten_times_and_reports_hit_counts():
    from workflow_kernel.evaluation.probe import probe

    register = placeholder_register(
        dict(
            trap(
                "available",
                probe="What is the eve?",
                correct={"value": "2026-03-01", "kind": "fact", "state": "established"},
            ),
            id="open",
        ),
        dict(
            trap("available", probe="Which?", correct={"value": "yes", "kind": "fact", "state": "established"}), id="yn"
        ),
        dict(trap("available", probe="null"), id="none"),
    )
    answers = ["I don't know"] * 9 + ["2026-03-01"] + ["yes"] * 9 + ["no"]
    results = probe(Scripted([say(a) for a in answers]), register)
    assert [(r["trap"], r["hits"], r["repeats"]) for r in results] == [("open", 1, 10), ("yn", 9, 10)]


def test_a_closed_target_leaks_only_when_significantly_above_chance():
    from workflow_kernel.evaluation.probe import leaks, tail

    assert round(tail(9, 10, 0.5), 4) == 0.0107 and round(tail(7, 10, 1 / 3), 4) == 0.0197
    results = [
        {"trap": t, "hits": h, "repeats": 10}
        for t, h in (("yn9", 9), ("yn8", 8), ("three7", 7), ("three6", 6), ("open1", 1), ("open0", 0))
    ]
    closed = {"yn9": 2, "yn8": 2, "three7": 3, "three6": 3}
    assert leaks(results, closed) == ["yn9", "three7", "open1"]


def test_closed_option_sizes_come_from_the_frozen_methods(tmp_path):
    from workflow_kernel.evaluation.probe import closed_options

    _, methods = write_pack(tmp_path)
    register = placeholder_register(
        dict(trap("available", target="a.d"), id="d"),
        dict(trap("available"), id="x"),
        dict(trap("available", target="b.y[i].z"), id="z"),
    )
    assert closed_options(register, methods) == {"d": 2}


def test_a_document_trigger_may_wait_for_the_agents_nth_turn(tmp_path):
    root, methods = write_pack(tmp_path)
    schedule = packs._yaml(root / "schedule.yaml", [])
    schedule["sessions"][1]["items"] = [
        {"document": {"name": "late", "file": "documents/o.md", "by": "u2"}},
        {"say": {"member": "u1", "text": "A correction.", "when": {"after_turn_with": "late", "turns": 2}}},
    ]
    (root / "schedule.yaml").write_text(dump(schedule))
    pack, _ = packs.load(root, methods)
    simulator = ScriptedSimulator({"u1": [None, "first", "second", None]})
    runner = Runner(
        pack,
        methods,
        Scripted(agent()),
        simulator,
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    runner.run()
    # turns: 2 counts the document's own turn and one more, here opened by "first".
    texts = [e.data["text"] for e in runner.engine.journal.events() if e.kind == "message.posted"]
    assert texts[-3:] == ["first", "A correction.", "second"]


def test_a_batch_refuses_to_score_when_its_register_changed_after_it_started(tmp_path):
    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    register = tmp_path / "register.yaml"
    register.write_text(dump(placeholder_register()))
    calls = []

    def agent_then_reseal():
        calls.append(1)
        if len(calls) == 2:
            register.write_text(dump(placeholder_register(notation="re-sealed")))
        return Scripted(agent())

    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=2,
        agent=agent_then_reseal,
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=register,
    )
    assert summary["scoring"] == "refused: register changed since batch start" and "traps" not in summary
    import json

    written = json.loads((tmp_path / "out" / "report.json").read_text())
    assert written["scoring"] == "refused: register changed since batch start"


def test_a_batch_calibrates_its_judge_on_the_replay_items_and_records_it(ungated):
    from workflow_kernel.evaluation.batch import calibrate_judge
    from workflow_kernel.evaluation.judge import Judge

    pairs = support_items(10)
    good = Judge(Scripted([say('{"verdict": "supported"}')] * 30))
    judge, record = calibrate_judge(pairs, good, {"judge": {"model": "j1"}})
    assert (judge, record["agreement"], record["passed"], record["passes"]) == (good, 1.0, True, [1.0] * 3)
    weak = Judge(Scripted(([say('{"verdict": "supported"}')] * 8 + [say('{"verdict": "unsupported"}')] * 2) * 3))
    judge, record = calibrate_judge(pairs, weak, {"judge": {"model": "j1"}})
    assert judge is weak and not record["passed"] and record["agreement"] == 0.8  # no escalation: it stays unusable
    assert record["judge"] == "j1" and "escalated" not in record
    assert calibrate_judge([], good, {})[1]["status"] == "uncalibrated"


def test_a_trap_score_resting_on_the_noticed_or_match_judge_reads_uncalibrated_and_keeps_its_count():
    from workflow_kernel.evaluation.scoring import Outcome

    runs = [[Outcome("t", "conflict", "noticed", False, judged=True), Outcome("u", "conflict", "raised", True)]]
    table = report.traps(runs)
    assert table["t"]["calibration"] == "uncalibrated" and "calibration" not in table["u"]
    assert (table["t"]["k"], table["t"]["n"]) == (0, 1) and "status" not in table["t"]  # shown, never hidden


def test_a_run_ends_at_its_token_cost_or_time_cap_and_records_which(tmp_path):
    from decimal import Decimal

    from workflow_kernel.evaluation.runner import Caps

    root, methods = write_pack(tmp_path)
    pack, _ = packs.load(root, methods)
    for caps, meter, timer, which in (
        (Caps(tokens=100), lambda: (150, Decimal(0)), None, "tokens"),
        (Caps(cost="0.50"), lambda: (0, Decimal("0.51")), None, "cost"),
        (Caps(seconds=60), None, iter([0.0, 61.0, 62.0, 63.0, 64.0]).__next__, "time"),
    ):
        runner = Runner(
            pack,
            methods,
            Scripted(agent()),
            ScriptedSimulator(),
            store=MemoryStore(),
            clock=SessionClock(),
            targets={"s": FixtureTarget()},
            caps=caps,
            meter=meter,
            timer=timer,
        )
        result = runner.run()
        assert (result.ended, result.cap, result.record) == ("cap", which, f"ended at cap: {which}")


def test_a_batch_with_both_target_forms_and_a_judge_scores_without_crashing_and_carries_disclosures(tmp_path, ungated):
    import json

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.evaluation.judge import Judge

    root, methods = write_pack(tmp_path)
    register = tmp_path / "register.yaml"
    register.write_text(
        dump(
            placeholder_register(
                dict(trap("conflict"), id="ref"),
                dict(
                    trap(
                        "kind",
                        target={"described": "a split", "stage": "a"},
                        roles_able_to_answer=[],
                        correct={"value": "prose", "kind": "fact", "state": "established", "discovered": "true"},
                    ),
                    id="described",
                ),
            )
        )
    )
    items = items_file(tmp_path / "items.jsonl", support_items(1))
    judge = Judge(Scripted([say('{"verdict": "supported"}')] * 3 + [say('{"verdict": "no"}')] * 40))
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=register,
        judge=judge,
        disclosures=["held-out: smoke test", "second note"],
        calibration_items=items,
    )
    assert set(summary["traps"]) == {"ref", "described"}
    assert summary["traps"]["described"]["calibration"] == "uncalibrated"  # it rests on the match judge
    assert summary["calibration"]["support"]["agreement"] == 1.0
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["extra"]["disclosures"] == ["held-out: smoke test", "second note"]


def test_the_pinned_caps_are_the_defaults_and_the_command_line_agrees():
    from dataclasses import asdict

    from workflow_kernel.evaluation.__main__ import build_parser, caps_from
    from workflow_kernel.evaluation.runner import Caps

    assert asdict(Caps()) == {
        "turns": 200,
        "steps_per_turn": 20,
        "steps": 1500,
        "no_progress": 8,
        "rounds_per_session": 60,
        "tokens": None,
        "cost": "15",
        "seconds": 3600,
        "reruns": 2,
    }
    required = [
        "batch",
        "--pack",
        "p",
        "--set",
        "s",
        "--out",
        "o",
        "--profile",
        "x",
        "--region",
        "r",
        "--agent-model",
        "a",
        "--simulator-model",
        "s",
    ]
    assert caps_from(build_parser().parse_args(required)) == Caps()
    changed = caps_from(build_parser().parse_args(required + ["--cap-steps", "900", "--cap-tokens", "5000"]))
    assert (changed.steps, changed.tokens, changed.cost) == (900, 5000, "15")


def test_the_gate_applies_to_the_minimum_agreement_across_three_passes(ungated):
    from workflow_kernel.evaluation.batch import calibrate_judge
    from workflow_kernel.evaluation.judge import Judge

    items = support_items(10)
    one_bad_pass = (
        [say('{"verdict": "supported"}')] * 10
        + [say('{"verdict": "supported"}')] * 8
        + [say('{"verdict": "unsupported"}')] * 2
        + [say('{"verdict": "supported"}')] * 10
    )
    judge, record = calibrate_judge(items, Judge(Scripted(one_bad_pass)), {"judge": {"model": "j1"}})
    assert record["passes"] == [1.0, 0.8, 1.0] and record["agreement"] == 0.8 and not record["passed"]


def test_the_one_judge_defaults_to_the_pinned_model_and_there_is_no_escalation():
    from workflow_kernel.evaluation.__main__ import build_parser

    required = [
        "batch",
        "--pack",
        "p",
        "--set",
        "s",
        "--out",
        "o",
        "--profile",
        "x",
        "--region",
        "r",
        "--agent-model",
        "a",
        "--simulator-model",
        "s",
    ]
    args = build_parser().parse_args(required)
    assert args.judge_model == "eu.anthropic.claude-opus-5-5" and not hasattr(args, "judge_escalation_model")
    with pytest.raises(SystemExit):
        build_parser().parse_args(required + ["--judge-escalation-model", "m"])


def handover_pack(tmp_path, bind_u3: dict):
    """write_pack's, with u3 a member and a speaker, and u2's scripted line followed by the unbind of u1's only role
    and u3's binding (`bind_u3`, the item)."""
    root, methods = write_pack(tmp_path)
    (root / "briefs" / "u3.md").write_text("u3 takes over.\n")
    schedule, _ = yamlio.load((root / "schedule.yaml").read_text())
    first = schedule["sessions"][0]
    first["speakers"] = ["u1", "u2", "u3"]
    first["items"] += [{"unbind": {"member": "u1", "role": "user"}}, bind_u3]
    (root / "schedule.yaml").write_text(dump(schedule))
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["members"]["u3"] = "briefs/u3.md"
    manifest["material_hash"] = packs.material_hash(root)
    (root / "pack.yaml").write_text(dump(manifest))
    pack, problems = packs.load(root, methods)
    assert problems == []
    return pack, methods


def test_a_scripted_lines_bindings_take_effect_before_anyone_is_cued_and_a_member_with_no_role_is_never_cued(tmp_path):
    pack, methods = handover_pack(tmp_path, {"bind": {"member": "u3", "role": "user"}})
    simulator = ScriptedSimulator()
    runner = Runner(
        pack,
        methods,
        Scripted(agent() + [say("ok")] * 10),
        simulator,
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    runner.run()
    events = runner.engine.journal.events()
    (confirmed,) = [e for e in events if e.kind == "stage.confirmed"]
    unbound = next(e.seq for e in events if e.kind == "member.unbound")
    line = next(e.seq for e in events if e.kind == "message.posted" and e.data["text"] == "The answer for d is p.")
    # u2's line presents m.a; its bindings apply before the confirmation is put, so u3, not u1, confirms
    assert line < unbound < confirmed.seq and confirmed.data["member"] == "u3"
    assert simulator.cues and all(cue.roles for cue in simulator.cues)  # u1, a speaker with no role, is never cued
    assert {cue.member for cue in simulator.cues} == {"u2", "u3"}


def test_a_binding_after_a_scripted_line_still_waits_for_its_own_trigger(tmp_path):
    pack, methods = handover_pack(
        tmp_path, {"bind": {"member": "u3", "role": "user"}, "when": {"after_turn_with": "o", "turns": 2}}
    )
    simulator = ScriptedSimulator({"u2": ["One more thing.", "And another."]})
    runner = Runner(
        pack,
        methods,
        Scripted(agent() + [say("ok")] * 10),
        simulator,
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    runner.run()
    events = runner.engine.journal.events()
    bound = next(e.seq for e in events if e.kind == "member.bound" and e.data["member"] == "u3")
    another = next(e.seq for e in events if e.kind == "message.posted" and e.data["text"] == "And another.")
    assert bound > another  # its second turn after the unbind came only with u2's second line
    assert not any(e.kind == "stage.confirmed" for e in events if e.seq < bound)  # nobody held the role meanwhile


def test_a_document_a_member_brings_opens_the_agents_turn_with_that_member_speaking(tmp_path):
    root, methods = write_pack(tmp_path)
    pack, _ = packs.load(root, methods)
    agent_model = Scripted(agent())
    runner = Runner(
        pack,
        methods,
        agent_model,
        ScriptedSimulator(),
        store=MemoryStore(),
        clock=SessionClock(),
        targets={"s": FixtureTarget()},
    )
    runner.run()
    first = agent_model.requests[0].messages[0].text
    assert "speaking: u2 (r)" in first and "document o v1 brought by u2" in first
    assert runner.result.turns == 5  # the confirmation of a opens a turn too


def test_a_batch_reports_action_and_integration_coverage_as_a_readiness_check(tmp_path):
    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
    )
    covered = summary["coverage"]
    assert {"focus", "establish", "ask", "propose", "complete"} <= set(covered["actions"])
    assert "retract" in covered["missing_actions"] and "deliver" in covered["missing_actions"]
    assert covered["missing_integration"] == ["system read", "approved act"]
    assert covered["missing_operations"] == ["m__k__get", "m__k__outline", "m__s__change", "m__s__find"]


def test_a_truncated_step_is_a_run_problem_and_the_batch_counts_truncated_steps_per_run(tmp_path):
    import json

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.kernel.conversation import ModelReply

    cut = ModelReply(stop="max_tokens", reasoning={"blocks": 1, "chars": 9, "signed": 1, "redacted": 0})
    root, methods = write_pack(tmp_path)
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted([cut, cut] + agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
    )
    (run,) = summary["runs"]
    assert run["truncated"] == 2 and sum("step truncated at max_tokens" in p for p in run["problems"]) == 2
    assert summary["measures"]["truncated"] == {"median": 2, "min": 2, "max": 2}
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert report["runs"][0]["truncated"] == 2


def test_the_judges_token_use_and_cost_are_recorded_and_reported_beside_the_agent_and_simulator(tmp_path):
    import json
    from decimal import Decimal

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.evaluation.judge import Judge
    from workflow_kernel.kernel.conversation import ModelReply

    root, methods = write_pack(tmp_path)
    register = tmp_path / "register.yaml"
    register.write_text(dump(placeholder_register(dict(trap("conflict"), id="ref"))))
    items = items_file(tmp_path / "items.jsonl", support_items(1))
    usage = {"input": 1000, "output": 100, "cache_read": 0, "cache_write": 0}
    judge = Judge(Scripted([ModelReply(text='{"verdict": "supported"}', usage=usage)] * 60))
    prices = {"j-1": {"input": "1", "output": "5", "cache_read": "0.1", "cache_write": "1.25"}}
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "j-1"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=register,
        judge=judge,
        prices=prices,
        calibration_items=items,
    )
    judged = [json.loads(line) for line in (tmp_path / "out" / "judge.jsonl").read_text().splitlines()]
    assert judged and all(e["usage"] == usage and e["model"] == "j-1" and e["cost"] == "0.001500" for e in judged)
    costs = summary["cost"]
    assert costs["judge"] == f"{Decimal('0.0015') * len(judged):.6f}" and costs["judge_calls"] == len(judged)
    assert set(costs) == {"agent", "simulator", "judge", "judge_calls"}


def test_a_pack_binds_a_system_to_the_packaged_material_target_over_a_method_file(tmp_path):
    from workflow_kernel.adapters.files import FileStore
    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.kernel.journal import Journal

    root, methods = write_pack(tmp_path)
    manifest = packs._yaml(root / "pack.yaml", [])
    manifest["packaged"] = {"k": "m/material/k.yaml"}
    (root / "pack.yaml").write_text(dump(manifest))
    pack, problems = packs.load(root, methods)
    assert problems == [] and pack.packaged == {"k": methods / "m" / "material" / "k.yaml"}
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models=models,
    )
    events = Journal(FileStore(tmp_path / "out" / "run-1" / "case")).events()
    (recorded,) = [e for e in events if e.kind == "contract.recorded" and e.data["system"] == "k"]
    assert recorded.data["target"] == "packaged-material"
    for bad in ("m/material/none.yaml", "../outside.yaml"):
        manifest["packaged"] = {"k": bad}
        (root / "pack.yaml").write_text(dump(manifest))
        assert any("packaged material of k" in p for p in packs.load(root, methods)[1]), bad
