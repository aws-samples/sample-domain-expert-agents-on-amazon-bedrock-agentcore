"""Clause tests: every test names the specification clause it verifies.

Fixtures use the specification's placeholder register only: method m (and n, when a second method is needed for
`uses`), stages a/b/c, expectations x/y/d, attribute z, role r, integrations k (knowledge) and s (system).
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pytest

# --------------------------------------------------------------------------- reason codes never reach the agent


@pytest.fixture(autouse=True)
def _refusals_read_as_their_plain_texts(monkeypatch):
    """Over every clause test: each reason the engine gives an action is its plain text exactly, with at most a known
    code beside it (kernel.reasons), and a refusal's tool result, what the agent reads, is those plain texts joined,
    and nothing else."""
    from workflow_kernel.kernel import engine as engine_module
    from workflow_kernel.kernel.reasons import CODES, code_of
    from workflow_kernel.kernel.turns import _content

    act = engine_module.Engine.act

    def checked(self, action, args):
        outcome = act(self, action, args)
        plain = [str(reason) for reason in outcome.reasons]
        assert all(type(text) is str for text in plain) and list(outcome.reasons) == plain
        assert all(code_of(reason) in (None, *CODES) for reason in outcome.reasons)
        for reason in outcome.reasons:  # each reason carries the code its kind of reason has
            assert code_of(reason) == _code_for(action, str(reason)), (action, str(reason), code_of(reason))
        if not outcome.ok:
            assert _content(outcome) == "refused: " + "; ".join(plain)
        return outcome

    monkeypatch.setattr(engine_module.Engine, "act", checked)


def _code_for(action: str, text: str) -> str | None:
    """The code a reason of this text must carry (kernel.reasons.CODES), stated here independently of the kernel."""
    if text.startswith("G1: pointer ") and " does not resolve" in text:
        return "pointer"
    if text.startswith("G4: ") and "which is one string, not a list" in text:
        return "wrapped"
    if text.startswith(("there is no such ", "a planned claim meets a declared expectation or attribute")):
        return "handle"
    if text.startswith("E4: "):
        if "its target's published input schema uses" in text:
            return None
        if (
            text.startswith(
                (
                    "E4: there is no claim ",
                    "E4: there is no message ",
                    "E4: there is no recorded result ",
                    "E4: there is no document ",
                )
            )
            or " has no version " in text
        ):
            return "handle"
        if "__" in action and text.startswith(f"E4: {action}: ") and "in the canonical form" not in text:
            return "request"  # the act check; the canonical form's refusal (a float, say) is no schema misfit
        return "shape"
    return None


# --------------------------------------------------------------------------- clause marker enforcement and summary

_outcomes: dict[str, list[str]] = defaultdict(list)


def pytest_collection_modifyitems(config, items):
    missing = []
    for item in items:
        if "clauses" not in Path(str(item.fspath)).parts:
            continue
        marks = list(item.iter_markers(name="clause"))
        if len(marks) != 1 or len(marks[0].args) != 1:
            missing.append(item.nodeid)
    if missing:
        raise pytest.UsageError("clause tests must name exactly one clause:\n  " + "\n  ".join(missing))


def pytest_runtest_logreport(report):
    if report.when != "call" and not (report.when == "setup" and report.outcome != "passed"):
        return
    _outcomes[report.nodeid].append(report.outcome)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    by_clause: dict[str, list[str]] = defaultdict(list)
    for item in getattr(config, "_clause_items", []):
        by_clause[item[0]].append(item[1])
    if not by_clause:
        return
    terminalreporter.section("clauses verified")
    for clause in sorted(by_clause, key=_clause_key):
        nodeids = by_clause[clause]
        outcomes = [o for n in nodeids for o in _outcomes.get(n, [])]
        passed = outcomes.count("passed")
        terminalreporter.write_line(f"{clause:<16} {passed}/{len(nodeids)} passed")


def pytest_collection_finish(session):
    session.config._clause_items = [
        (list(i.iter_markers(name="clause"))[0].args[0], i.nodeid)
        for i in session.items
        if list(i.iter_markers(name="clause"))
    ]


def _clause_key(clause: str):
    parts = []
    for token in clause.replace("§", "").replace("rule", "").split():
        for piece in token.split("."):
            parts.append(int(piece) if piece.isdigit() else piece)
    return [(0, p) if isinstance(p, int) else (1, p) for p in parts]


# --------------------------------------------------------------------------- fixtures

from helpers import MATERIAL, dump  # noqa: E402


@pytest.fixture
def write(tmp_path):
    """Write a method folder and return its path. `files` maps relative paths to text (or YAML-able data)."""

    def _write(doc, *, name: str = "m", material=MATERIAL, files: dict | None = None, raw: str | None = None) -> Path:
        folder = tmp_path / name
        folder.mkdir()
        (folder / "method.yaml").write_text(raw if raw is not None else dump(doc), encoding="utf-8")
        if material is not None:  # packaged with the method, served by the system k binds to (§2.2)
            (folder / "material").mkdir()
            content = material if isinstance(material, str) else dump(material)
            (folder / "material" / "k.yaml").write_text(content, encoding="utf-8")
        for rel, content in (files or {}).items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content if isinstance(content, str) else dump(content), encoding="utf-8")
        return folder

    return _write
