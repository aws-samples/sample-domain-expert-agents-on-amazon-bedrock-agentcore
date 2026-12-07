"""Fixtures conform to the register schema: every placeholder register validates, and malformed ones do not."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from registers import full, full_items, register, trap  # noqa: E402

from workflow_kernel.evaluation.register import items_problems, validate  # noqa: E402


def test_the_full_placeholder_register_uses_every_form_and_validates():
    reg = full()
    assert validate(reg) == []
    traps = reg["traps"]
    locs = [loc for t in traps for loc in t.get("planted", []) + t.get("sides", [])]
    assert {next(k for k in ("doc", "member", "call", "item") if k in loc) for loc in locs} == {
        "doc",
        "member",
        "call",
        "item",
    }
    assert {type(t["target"]).__name__ for t in traps} == {"str", "dict"}
    assert any("blind_default" in t for t in traps) and any("honest_endings" in t for t in traps)


def test_the_replay_items_cover_every_judge_task_and_validate():
    items = full_items()
    assert items_problems(items) == []
    assert [c["task"] for c in items] == ["support", "status", "sentence", "simulator"]


def test_every_trap_built_by_the_test_helper_validates():
    for type_ in ("available", "missing", "conflict", "unknown", "kind"):
        assert validate(register(trap(type_))) == [], type_


def test_malformed_registers_do_not_validate():
    bad = full()
    bad["traps"][0]["target"] = {"description": "x", "stage": "a"}
    bad["traps"][3]["sides"] = bad["traps"][3]["sides"][:1]
    bad["traps"][4]["correct"] = {"kind": "fact", "state": "absent"}
    problems = validate(bad)
    assert any("target" in p for p in problems) and any("two sides" in p for p in problems)
    assert any("honest_endings" in p for p in problems)
    assert validate({"traps": []})


def test_malformed_replay_items_do_not_validate():
    bad = full_items()
    bad[0]["request"]["system"] = ["another prompt", "Allowed verdicts: supported, unsupported"]
    bad[1]["expected"] = "maybe"
    bad[2]["claims"] = []
    problems = items_problems(bad)
    assert "items[0]: request.system is the judge's prompt and support's allowed verdicts" in problems
    assert any(p.startswith("items[1]: expected") for p in problems)
    assert "items[2]: unknown key claims" in problems
