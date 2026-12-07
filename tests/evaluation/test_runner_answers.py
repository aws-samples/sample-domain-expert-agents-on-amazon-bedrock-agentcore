"""The runner under specification 0.13's turn rule (§1.5): each answer a simulated member gives, to a presented stage
or to a held call, is journaled and opens the agent's next turn, the answerer speaking; a declined stage is not put to
its confirmer again until the agent presents it again."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import FixtureTarget, MemoryStore  # noqa: E402
from test_runner import agent, write_pack  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.runner import Runner, SessionClock  # noqa: E402
from workflow_kernel.evaluation.simulators import Answer, ScriptedSimulator  # noqa: E402
from workflow_kernel.packs import pack as packs  # noqa: E402


def run(tmp_path, script, simulator, target=None):
    root, methods = write_pack(tmp_path)
    pack, problems = packs.load(root, methods)
    assert problems == []
    sidecar, clock, model = Sidecar(), SessionClock(), Scripted(script)
    runner = Runner(
        pack,
        methods,
        model,
        simulator,
        store=MemoryStore(),
        clock=clock,
        targets={"s": target or FixtureTarget()},
        observer=sidecar.observer(),
        set_date=clock.set_date,
    )
    return runner, runner.run(), sidecar, model


def states(model) -> list[str]:
    """The state each turn's first step was given (one request per step; a step's state is its first message)."""
    return [request.messages[0].text for request in model.requests]


def test_a_confirmation_opens_a_turn_with_the_confirmer_speaking(tmp_path):
    runner, result, sidecar, model = run(tmp_path, agent(), ScriptedSimulator())
    assert result.turns == 5  # the confirmation's turn among them
    assert [r["text"] for r in sidecar.of("reply")] == [
        "noted o",
        "asked r",
        "presented a",
        "a is confirmed",
        "nothing more",
    ]
    answered = [s for s in states(model) if "answer by u1: confirmed m.a" in s]
    assert len(answered) == 1 and "speaking: u1 (user)" in answered[0]
    kinds = [e.kind for e in runner.engine.journal.events()]
    confirmed = kinds.index("stage.confirmed")
    assert "message.posted" in kinds[confirmed:]  # the agent's reply to it, journaled after it


def test_an_unchanged_declined_stage_is_never_put_to_its_confirmer_again(tmp_path):
    declining = ScriptedSimulator(confirms={("u1", "m.a"): Answer(False, "NOT YET: is x really i?")})
    script = [*agent()[:-2], say("I will look at x again"), say("nothing more")]
    runner, result, sidecar, model = run(tmp_path, script, declining)
    asked = [e for e in sidecar.of("confirmation") if e["stage"] == "m.a"]
    assert len(asked) == 1  # one ask, one answer: the declined stage waits for the agent, not the confirmer
    declined = [e for e in runner.engine.journal.events() if e.kind == "stage.declined"]
    assert [(e.data["member"], e.data.get("reason")) for e in declined] == [("u1", "is x really i?")]
    assert runner.engine.case.presented(("m", "a")) is None
    assert any('answer by u1: declined m.a, with the reason "is x really i?"' in s for s in states(model))
    assert result.turns == 5


def test_a_plain_not_yet_declines_with_no_reason(tmp_path):
    declining = ScriptedSimulator(confirms={("u1", "m.a"): False})
    runner, _, _, _ = run(tmp_path, [*agent()[:-2], say("noted"), say("nothing more")], declining)
    declined = [e for e in runner.engine.journal.events() if e.kind == "stage.declined"]
    assert [e.data for e in declined] == [{"stage": "m.a", "member": "u1"}]


def acting():
    """The agent asks for an act in b on the confirmation's turn, and replies once more to the answer's turn."""
    script = agent()
    change = call(("m__s__change", {"to": "h"}))
    return [*script[:5], change, say("asked to change"), say("answered"), script[-1]]


def test_an_approval_opens_a_turn_with_the_approver_speaking(tmp_path):
    target = FixtureTarget({"change": {"done": "yes"}})
    runner, result, sidecar, model = run(tmp_path, acting(), ScriptedSimulator(), target)
    assert target.calls == [("change", {"to": "h"})]
    answered = [s for s in states(model) if "answer by u2: approved h" in s]
    assert len(answered) == 1 and "speaking: u2 (r)" in answered[0]
    assert "answered" in [r["text"] for r in sidecar.of("reply")]


def test_a_refusal_is_journaled_never_runs_and_opens_a_turn(tmp_path):
    target = FixtureTarget({"change": {"done": "yes"}})
    refusing = ScriptedSimulator(approves=lambda member, held: Answer(False, "DECLINE: not before Friday"))
    runner, result, sidecar, model = run(tmp_path, acting(), refusing, target)
    assert target.calls == []
    refused = [e for e in runner.engine.journal.events() if e.kind == "call.refused"]
    assert [(e.data["member"], e.data.get("reason")) for e in refused] == [("u2", "not before Friday")]
    assert runner.engine.case.held_calls == ()
    assert any("answer by u2: refused h" in s and "not before Friday" in s for s in states(model))
    asked = [e for e in sidecar.of("approval")]
    assert len(asked) == 1  # a refused call is no longer held: never put to the approver again


def test_an_older_runners_answers_open_no_turn_in_the_rebuilt_transcript(tmp_path):
    from workflow_kernel.evaluation.gates import _turns

    runner, _, _, _ = run(tmp_path, agent(), ScriptedSimulator())
    events = list(runner.engine.journal.events())
    head = _turns(events)[1]["2026-03-01"]
    older = _turns(events, answers=False)[1]["2026-03-01"]
    assert ("u1", "(confirms m.a)") in head and ("agent", "a is confirmed") in head
    assert ("u1", "(confirms m.a)") not in older and len(older) == len(head) - 2


def test_the_manifest_records_the_turn_rule_and_the_era_reads_it(tmp_path):
    import json

    from test_simulator_gate import history

    from workflow_kernel.evaluation.batch import run_batch
    from workflow_kernel.evaluation.regate import era_of

    root, methods = write_pack(tmp_path / "pack")
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}
    run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
    )
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["extra"]["answers_open_turns"] is True
    repo, shas = history(tmp_path)
    changes = {"cut": shas["c2"], "documents": shas["c4"]}
    for flag, answers in ((True, "yes"), (None, "no")):
        batch = tmp_path / f"batch-{answers}"
        batch.mkdir()
        extra = {"answers_open_turns": True} if flag else {}
        (batch / "manifest.json").write_text(json.dumps({"commit": shas["c5"], "extra": extra}))
        assert era_of(batch, repo, changes)["answers"] == answers


def test_no_answer_is_asked_and_no_answer_turn_opens_past_a_cap(tmp_path):
    from workflow_kernel.evaluation.runner import Caps

    root, methods = write_pack(tmp_path)
    pack, problems = packs.load(root, methods)
    assert problems == []
    sidecar, clock = Sidecar(), SessionClock()
    runner = Runner(
        pack,
        methods,
        Scripted(agent()),
        ScriptedSimulator(),
        store=MemoryStore(),
        clock=clock,
        targets={"s": FixtureTarget()},
        observer=sidecar.observer(),
        set_date=clock.set_date,
        caps=Caps(turns=3),  # the third turn presents a: the cap is reached as the stage awaits its confirmer
    )
    result = runner.run()
    assert (result.ended, result.cap, result.turns) == ("cap", "turns", 3)
    assert runner.engine.case.presented(("m", "a")) is not None
    assert sidecar.of("confirmation") == []  # never asked, so never answered
    assert not any(e.kind in ("stage.confirmed", "stage.declined") for e in runner.engine.journal.events())


def test_an_approvals_turn_is_counted_with_every_other_turn(tmp_path):
    target = FixtureTarget({"change": {"done": "yes"}})
    runner, result, sidecar, _ = run(tmp_path, acting(), ScriptedSimulator(), target)
    replies = [r["text"] for r in sidecar.of("reply")]
    assert "answered" in replies  # the agent's reply on the approval's turn
    assert result.turns == len(replies) == 6  # each turn the agent took is counted, the approval's included
