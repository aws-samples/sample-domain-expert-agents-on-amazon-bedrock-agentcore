"""The runner on the host's path (host design 10): each scheduled member act goes through the host's act loop, so a
run refuses what the host would refuse (host design 3), and the refusal is a run problem, never a journaled act."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import FixtureTarget, MemoryStore, dump  # noqa: E402
from test_runner import agent, write_pack  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted  # noqa: E402
from workflow_kernel.evaluation.runner import Runner, SessionClock  # noqa: E402
from workflow_kernel.evaluation.simulators import ScriptedSimulator  # noqa: E402
from workflow_kernel.kernel import yamlio  # noqa: E402
from workflow_kernel.packs import pack as packs  # noqa: E402

UNBOUND = "I speak before anyone has bound me."


def test_a_scripted_line_from_a_member_not_bound_in_the_case_is_a_run_problem_and_never_journaled(tmp_path):
    root, methods = write_pack(tmp_path)
    schedule, _ = yamlio.load((root / "schedule.yaml").read_text())
    items = schedule["sessions"][0]["items"]
    items.insert(1, {"say": {"member": "u2", "text": UNBOUND, "when": "opens"}})  # after the join, before any bind
    (root / "schedule.yaml").write_text(dump(schedule))
    pack, problems = packs.load(root, methods)
    assert problems == []
    clock = SessionClock()
    runner = Runner(
        pack,
        methods,
        Scripted(agent()),
        ScriptedSimulator(),
        store=MemoryStore(),
        clock=clock,
        targets={"s": FixtureTarget()},
        set_date=clock.set_date,
    )
    result = runner.run()
    assert "session 1: u2's message: the member is not bound in the case" in result.problems
    posted = [e.data.get("text") for e in runner.engine.journal.events() if e.kind == "message.posted"]
    assert UNBOUND not in posted  # refused before the case was touched: no message, and no turn opened by it
    assert "The answer for d is p." in posted  # the run goes on; u2's lines once bound are journaled
