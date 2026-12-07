"""Framework §2: the sidecar, cost from the pinned price table, and replay reproducing the journal hash."""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.evaluation.records import RecordingClock, RecordingModel, ReplayClock, ReplayModel, Sidecar, cost  # noqa: E402
from workflow_kernel.kernel.engine import Engine  # noqa: E402
from workflow_kernel.kernel.syntax import MemoryFolder  # noqa: E402
from workflow_kernel.kernel.turns import run_turn  # noqa: E402


def a_run(model, clock, sidecar):
    engine = Engine(MemoryStore(), clock, targets={"s": FixtureTarget()})
    engine.open_case("u1")
    engine.join("u1", MemoryFolder(method_files()))
    engine.bind("u1", "u1", "user")
    engine.bind("u1", "u2", "r")
    message = engine.post("u1", "x is i").value
    run_turn(engine, model, message, observer=sidecar.observer())
    return engine


def script():
    return Scripted(
        [
            call(
                ("focus", {"stage": "m.a"}),
                (
                    "establish",
                    {
                        "expectation": "m.a.x",
                        "state": "established",
                        "value": ["i"],
                        "reasons": "…",
                        "evidence": [{"message": "msg6"}],
                    },
                ),
            ),
            call(("focus", {"stage": 3})),
            say("done"),
        ]
    )


def test_feeding_back_the_recorded_replies_and_clock_reproduces_the_journal_hash():
    sidecar = Sidecar()
    first = a_run(RecordingModel(script(), sidecar, "agent"), RecordingClock(TickingClock(), sidecar), sidecar)
    again = a_run(ReplayModel(sidecar, "agent"), ReplayClock(sidecar), Sidecar())
    assert len(first.journal.events()) == 9  # with contract.recorded and the reply
    assert first.journal.events()[-1].hash == again.journal.events()[-1].hash
    assert len(sidecar.of("model_call", "agent")) == 3
    assert sidecar.of("refusal")[0]["action"] == "focus"
    assert sidecar.of("reply")[0]["text"] == "done"


def test_a_diverging_replay_is_detected():
    sidecar = Sidecar()
    a_run(RecordingModel(script(), sidecar, "agent"), RecordingClock(TickingClock(), sidecar), sidecar)
    altered = Sidecar()
    altered.entries = copy.deepcopy(sidecar.entries)
    for entry in altered.entries:
        if entry["kind"] == "model_call" and entry["calls"]:
            entry["calls"] = [
                dict(c, arguments={"stage": "m.b"}) if c["name"] == "focus" else c for c in entry["calls"]
            ]
            break
    replayed = a_run(ReplayModel(altered, "agent"), ReplayClock(altered), Sidecar())
    first = a_run(ReplayModel(sidecar, "agent"), ReplayClock(sidecar), Sidecar())
    assert len(first.journal.events()) == 9  # with contract.recorded and the reply
    assert replayed.journal.events()[-1].hash != first.journal.events()[-1].hash


def test_cost_comes_from_the_four_component_price_table():
    prices = {"input": "3", "output": "15", "cache_read": "0.3", "cache_write": "3.75"}
    usage = {"input": 1_000_000, "output": 100_000, "cache_read": 2_000_000, "cache_write": 0}
    assert cost(usage, prices) == "5.100000"
    assert cost(usage, None) is None


def test_the_sidecar_mirrors_to_a_file_and_loads_back(tmp_path):
    sidecar = Sidecar(tmp_path / "sidecar.jsonl")
    a_run(RecordingModel(script(), sidecar, "agent"), RecordingClock(TickingClock(), sidecar), sidecar)
    assert Sidecar.load(tmp_path / "sidecar.jsonl").entries == sidecar.entries


def test_the_sidecar_records_each_calls_stop_reason_and_reasoning_and_replay_reproduces_a_truncation():
    from workflow_kernel.kernel.conversation import ModelReply

    cut = ModelReply(stop="max_tokens", reasoning={"blocks": 1, "chars": 7, "signed": 1, "redacted": 0})
    sidecar = Sidecar()
    first = a_run(RecordingModel(Scripted([cut]), sidecar, "agent"), RecordingClock(TickingClock(), sidecar), sidecar)
    (entry,) = sidecar.of("model_call", "agent")
    assert entry["stop"] == "max_tokens" and entry["reasoning"] == {"blocks": 1, "chars": 7, "signed": 1, "redacted": 0}
    (reply,) = sidecar.of("reply")
    assert (reply["ended"], reply["truncated"], reply["message"]) == ("truncated", False, None)
    assert sidecar.of("truncated")[0]["step"] == 1
    again = a_run(ReplayModel(sidecar, "agent"), ReplayClock(sidecar), Sidecar())
    assert again.journal.events()[-1].hash == first.journal.events()[-1].hash
    assert ReplayModel(sidecar, "agent").step(None).stop == "max_tokens"  # replay keeps why each step stopped


def test_a_cut_reply_is_recorded_as_cut_in_the_sidecar():
    from workflow_kernel.kernel.conversation import ModelReply

    sidecar = Sidecar()
    cut = ModelReply(text="x is i. d is", stop="max_tokens")
    a_run(RecordingModel(Scripted([cut]), sidecar, "agent"), RecordingClock(TickingClock(), sidecar), sidecar)
    (reply,) = sidecar.of("reply")
    assert reply["truncated"] is True and reply["text"] == "x is i. d is" and reply["message"]
