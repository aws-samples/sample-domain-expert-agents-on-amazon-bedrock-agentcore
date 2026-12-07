"""§1.4 Stages and focus: the stage states, the focus rules, method done and progress. All computed, never written.

A stage's state is decided in this order (the reading raised as Q-D): active if focused; done if G6 holds; stale if
it was confirmed and a claim of it is now stale; waiting if a stage it comes after is not done; open otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass

from .case import CITABLE, Case
from .guards import confirmed_after_last_change, g6_problems


def focus(case: Case) -> tuple[str, str] | None:
    return case.focus


def done(case: Case, method: str, stage: str) -> bool:
    return not g6_problems(case, method, stage)


def state(case: Case, method: str, stage: str) -> str:
    joined = case.method(method)
    definition = joined.method.stage(stage) if joined else None
    if definition is None:
        raise KeyError(f"{method}.{stage}")
    if case.focus == (method, stage):
        return "active"
    if done(case, method, stage):
        return "done"
    if confirmed_after_last_change(case, method, stage) and any(
        c.current.state != "retracted" and case.stale(c.id) for c in case.claims_of((method, stage))
    ):
        return "stale"
    if any(not done(case, method, a) for a in definition.after):
        return "waiting"
    return "open"


def _stages(case: Case, method: str) -> tuple:
    """A joined method's stages, in method order; the method is the case's (a caller names a joined one)."""
    joined = case.method(method)
    assert joined is not None
    return joined.method.stages


def next_open(case: Case, method: str) -> str | None:
    """Rule 2: the first open stage of the method, in method order."""
    return next((s.name for s in _stages(case, method) if state(case, method, s.name) == "open"), None)


def focus_problems(case: Case, method: str, stage: str) -> tuple[str, ...]:
    """Rule 3: the agent MAY focus an open, done or stale stage, and MUST NOT focus a waiting one."""
    joined = case.method(method)
    if joined is None or joined.method.stage(stage) is None:
        return (f"§1.4: there is no stage {method}.{stage}",)
    if state(case, method, stage) == "waiting":
        return (f"§1.4 rule 3: stage {method}.{stage} is waiting on a stage it comes after",)
    return ()


def method_done(case: Case, method: str) -> bool:
    return all(done(case, method, s.name) for s in _stages(case, method))


def deliver_problems(case: Case, method: str) -> tuple[str, ...]:
    if method_done(case, method):
        return ()
    pending = [s.name for s in _stages(case, method) if not done(case, method, s.name)]
    return (f"§1.4: deliver is refused before method {method} is done; not done: {', '.join(pending)}",)


@dataclass(frozen=True)
class StageProgress:
    stage: tuple[str, str]
    state: str
    waits_on: tuple[str, ...]


def progress(case: Case) -> tuple[StageProgress, ...]:
    """Each stage's state, and the roles it waits on: owners of its unclosed questions, deciding roles of its
    decisions not yet taken, and its confirm role once it is presented."""
    out = []
    for joined in case.methods:
        for definition in joined.method.stages:
            key = (joined.name, definition.name)
            current = state(case, *key)
            roles = {q.owner for q in case.questions_of(key) if q.state != "closed"}
            for e in definition.establish:
                claim = case.claim(f"{joined.name}.{definition.name}.{e.name}")
                if (
                    e.kind == "decision"
                    and e.by
                    and (claim is None or claim.current.state not in ("established", "absent"))
                ):
                    roles.add(e.by)
            presented = case.presented(key)
            if presented is not None and current != "done" and not confirmed_after_last_change(case, *key):
                roles.add(definition.confirm)
            out.append(StageProgress(key, current, tuple(sorted(roles))))
    return tuple(out)


__all__ = [
    "CITABLE",
    "StageProgress",
    "deliver_problems",
    "done",
    "focus",
    "focus_problems",
    "method_done",
    "next_open",
    "progress",
    "state",
]
