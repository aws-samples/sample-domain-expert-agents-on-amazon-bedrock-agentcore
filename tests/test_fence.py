"""The fence: no test refers to the frozen evaluation inputs (see the README of the evaluation-inputs folder)."""

from pathlib import Path

FENCED = "eval" + "/" + "packs"


def test_no_test_refers_to_the_evaluation_inputs():
    tests = Path(__file__).parent
    offenders = [
        str(path.relative_to(tests))
        for path in tests.rglob("*")
        if path.is_file()
        and path.suffix in {".py", ".yaml", ".yml", ".md", ".txt", ".json"}
        and FENCED in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert offenders == []


DEMO = "demo" + "/"


def test_no_test_refers_to_the_demo_pack():
    """The demo's pack, at the repository's root, is fenced as the evaluation's packs are: the framework's tests derive
    from the specification, never from a pack's world, so none of them names it."""
    tests = Path(__file__).parent
    offenders = [
        str(path.relative_to(tests))
        for path in tests.rglob("*")
        if path.is_file()
        and path.suffix in {".py", ".yaml", ".yml", ".md", ".txt", ".json"}
        and DEMO in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert offenders == []
