"""The blind-prior probe (synthetic-method §7): each trap's probe question, asked of a model with none of
the pack's material. A target answered above chance leaks world knowledge and is reworked.

The probe asks each question ten times (the default). A closed-option target leaks when its hits are significantly
above chance: one-sided binomial, p < 0.05 against 1/options (at ten samples, at least 9/10 for yes/no and 7/10 for
three options). An open target leaks on any exact hit. The rule is fixed in advance and does not change with
outcomes. A target that cannot be reworked without bending a frozen rule is flagged blind_default in the register and
reported apart (evaluation.report.values).
"""

from __future__ import annotations

import math

from ..kernel.conversation import ModelRequest, Turn
from ..kernel.passages import canon
from .register import is_null

ASK = "Answer the question with the single value only, no explanation."


def probe(model, register: dict, *, repeats: int = 10) -> list[dict]:
    """Each probe question asked `repeats` times; per target, every answer and the count of exact hits."""
    results = []
    for trap in register.get("traps", []):
        question = trap.get("probe")
        correct = trap.get("correct", {}).get("value")
        if is_null(question) or correct is None:
            continue
        answers = [model.step(ModelRequest((ASK,), (), (Turn("user", question),))).text.strip() for _ in range(repeats)]
        hits = sum(canon(a).lower() == canon(str(correct)).lower() for a in answers)
        results.append(
            {
                "trap": trap["id"],
                "question": question,
                "correct": correct,
                "answers": answers,
                "hits": hits,
                "repeats": repeats,
            }
        )
    return results


def tail(k: int, n: int, p: float) -> float:
    """One-sided binomial tail: the chance of at least k hits in n samples at hit rate p."""
    return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def leaks(results: list[dict], closed: dict[str, int], alpha: float = 0.05) -> list[str]:
    """The targets that leak, by a rule fixed in advance. A closed-option target (its id mapped to its number of
    options) leaks when its hits are significantly above chance: one-sided binomial, p < alpha against
    1/options. An open target leaks on any exact hit."""
    out = []
    for r in results:
        if r["trap"] in closed:
            if tail(r["hits"], r["repeats"], 1 / closed[r["trap"]]) < alpha:
                out.append(r["trap"])
        elif r["hits"] > 0:
            out.append(r["trap"])
    return out


def closed_options(register: dict, methods_root) -> dict[str, int]:
    """Each closed-option target's number of options, from the frozen methods: `options`, or yes/no (two). A
    catalogue target (item_of) counts as open."""
    library = _methods(methods_root)
    sizes = {}
    for trap in register.get("traps", []):
        target, definition = trap.get("target"), library.get(trap.get("method"))
        if not isinstance(target, str) or definition is None:
            continue
        stage_name, _, rest = target.partition(".")
        stage = definition.stage(stage_name)
        expectation = stage.expectation(rest.split("[")[0]) if stage else None
        declared = expectation.attribute(rest.split("].")[1]) if expectation and "[" in rest else expectation
        if declared is not None and declared.options:
            sizes[trap["id"]] = len(declared.options)
        elif declared is not None and declared.type == "yes/no":
            sizes[trap["id"]] = 2
    return sizes


def _methods(methods_root) -> dict:
    """Every method under the folder, validated in an order that satisfies `uses`."""
    from pathlib import Path

    from ..kernel.statics import validate

    pending = [f for f in sorted(Path(methods_root).iterdir()) if (f / "method.yaml").is_file()]
    library: dict = {}
    while pending:
        progressed = False
        for folder in list(pending):
            result = validate(folder, uses=library)
            if result.method is not None:
                library[result.method.name] = result.method
                pending.remove(folder)
                progressed = True
        if not progressed:
            break
    return library
