"""Each act's wall-clock cap (host/acts.py; docs/architecture/host.md 11): the platform cuts a synchronous request at 15
minutes, a limit that cannot be raised, so the host caps each act inside it. No agent step starts below the floor,
each model call's timeout is bounded by what remains, a cut act keeps the events it committed, each valid, and the
next act carries on."""

import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402

from workflow_kernel.adapters.bedrock import BedrockModel  # noqa: E402
from workflow_kernel.adapters.dynamodb import LEASE  # noqa: E402
from workflow_kernel.adapters.scripted import call, say  # noqa: E402
from workflow_kernel.host import app as host_app  # noqa: E402
from workflow_kernel.host.acts import ACT_CAP, ACT_CAP_LIMIT, OPENERS, STEP_FLOOR, ActCap, Host  # noqa: E402
from workflow_kernel.host.identity import Identity  # noqa: E402
from workflow_kernel.kernel.audit import audit  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

ADMIN = Identity("sub-1", "u1", frozenset({OPENERS}))
CASE = f"case-{uuid.uuid4()}"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class SlowAgent:
    """Each step takes `seconds` of the clock; its replies come from a script."""

    def __init__(self, clock, seconds, script):
        self.clock, self.seconds, self.script, self.steps = clock, seconds, list(script), 0

    def step(self, request):
        self.clock.now += self.seconds
        self.steps += 1
        entry = self.script.pop(0)
        return entry(request) if callable(entry) else entry


def host(clock, agent, stores, act_seconds=ACT_CAP):
    return Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=lambda: agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
        act_seconds=act_seconds,
        monotonic=clock,
    )


def test_a_turn_that_reaches_the_cap_mid_turn_stops_between_steps_and_the_next_act_carries_on():
    clock, stores = Clock(), {}
    # each step takes 340 s: after two, 40 s of the 720 are left, under the 60-s floor, so a third never starts
    agent = SlowAgent(
        clock,
        340,
        [call(("focus", {"stage": "m.a"})), call(("focus", {"stage": "m.a"})), say("never reached"), say("noted")],
    )
    h = host(clock, agent, stores)
    assert h.handle(ADMIN, {"act": "open", "methods": ["m"], "case": CASE})["ok"]
    assert h.handle(ADMIN, {"act": "bind", "member": "u1", "role": "user", "case": CASE})["ok"]
    cut = h.handle(ADMIN, {"act": "post", "text": "please settle x", "case": CASE})
    assert agent.steps == 2 and cut.get("cut") is True and "reply" not in cut
    assert any("720-second cap" in r and "the events it committed stand" in r for r in cut["reasons"])
    kinds = [e["kind"] for e in cut["events"]]
    assert kinds[0] == "message.posted" and "focus.changed" in kinds  # the member's act and the step's action stand
    lines = list(stores[CASE].lines())
    assert audit(lines).findings == ()  # each committed event a valid one
    agent.script = [say("noted")]
    after = h.handle(ADMIN, {"act": "post", "text": "and now?", "case": CASE})
    assert after["ok"] and after["reply"] == "noted" and not after.get("cut")  # a fresh cap for each act


def test_no_step_starts_below_the_floor_and_each_call_is_bounded_by_what_remains():
    from types import SimpleNamespace

    from workflow_kernel.host.acts import ActCapReached
    from workflow_kernel.kernel.agent.context import Attempts, Cap

    clock, bounds = Clock(), []

    def bound(model, seconds):  # the binder: each call's model, its client bounded by `seconds`
        bounds.append(seconds)
        return model

    def step(request):
        clock.now += 100
        return say("ok")

    cap = Cap(clock.now + 300, clock, STEP_FLOOR, ActCapReached)
    turn = SimpleNamespace(check=None, cap=cap, bound=bound, attempts=Attempts())
    request = SimpleNamespace(runtime=SimpleNamespace(context=turn), model=None, override=lambda model: request)
    model = ActCap()
    model.wrap_model_call(request, step)
    model.wrap_model_call(request, step)
    assert bounds == [300, 200]  # each call's timeout: what is left of the cap

    model.wrap_model_call(request, step)  # 100 s left: above the floor, so it starts
    with pytest.raises(ActCapReached):
        model.wrap_model_call(request, step)  # 0 s left: below the floor
    assert bounds == [300, 200, 100] and STEP_FLOOR == 60
    clock.now, turn.attempts.n = cap.deadline - 30, 1  # a step's retry with 30 s left: the floor is its first attempt's
    model.wrap_model_call(request, step)
    assert bounds[-1] == 30  # it starts, bounded by what is left


def test_a_call_that_runs_into_the_cap_is_the_cap_not_a_failure():
    from types import SimpleNamespace

    from workflow_kernel.kernel.agent.context import Attempts, Cap

    clock = Clock()

    def hangs(request):
        clock.now += 400
        raise TimeoutError("read timed out")

    from workflow_kernel.host.acts import ActCapReached

    def request(deadline):
        turn = SimpleNamespace(check=None, cap=Cap(deadline, clock, STEP_FLOOR, ActCapReached), bound=None)
        turn.attempts = Attempts()
        return SimpleNamespace(runtime=SimpleNamespace(context=turn), model=None, override=lambda model: None)

    with pytest.raises(ActCapReached):
        ActCap().wrap_model_call(request(clock.now + 300), hangs)
    with pytest.raises(TimeoutError):  # a failure well inside the cap stays a failure
        ActCap().wrap_model_call(request(clock.now + 10_000), hangs)


def test_the_bedrock_adapter_makes_each_calls_client_with_the_bound():
    made = []
    model = BedrockModel.bounded(lambda seconds: made.append(seconds) or object(), "provider.model-v1")
    assert model.client is None and made == []  # no client until a call is bounded
    bounded = model.with_timeout(123.0)
    assert made == [123.0] and bounded.client is not None and bounded.client_for is model.client_for


def test_a_cap_at_or_above_thirteen_minutes_is_refused_and_the_host_does_not_start():
    for seconds in (ACT_CAP_LIMIT, 900, 0, -5):
        with pytest.raises(ValueError):
            Host(lambda case: MemoryStore(), clock=TickingClock(), agent=lambda: None, act_seconds=seconds)
    for given in ("780", "900", "0", "soon"):
        with pytest.raises(SystemExit):
            host_app.act_seconds({"WORKFLOW_KERNEL_ACT_SECONDS": given})
    assert (
        host_app.act_seconds({}) == ACT_CAP == 720
        and host_app.act_seconds({"WORKFLOW_KERNEL_ACT_SECONDS": "600"}) == 600
    )


def test_the_case_lock_outlasts_any_act():
    assert LEASE > ACT_CAP_LIMIT > ACT_CAP and LEASE >= 900  # a lease never lapses while its act may still run
