"""A delivered placeholder case for the deliverable metrics (built through the engine)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))

from helpers import engine_with_case  # noqa: E402


def delivered(body: str):
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q1, q2 = engine.post("u1", "x is i").value, engine.post("u2", "p").value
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
    assert engine.act("deliver", {"method": "m", "parts": {"summary": body}}).ok
    return engine
