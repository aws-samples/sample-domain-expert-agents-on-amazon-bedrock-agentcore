"""One path for every host run (host design 2): the host package has no branch on a mode, a flag or a place. A host is
built in one function, `build`, from one configuration, the environment, read in one place, `main`'s
Settings.from_environment; the local launcher calls the same app builder. Read from the package's source."""

import ast
from pathlib import Path

HOST = Path(__file__).resolve().parents[2] / "src" / "workflow_kernel" / "host"


def functions_calling(name):
    """Each function (by its name) in the host package that calls `name`."""
    found = set()
    for path in HOST.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for node in ast.walk(function):
                    if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == name:
                        found.add((path.name, function.name))
    return found


def test_a_host_is_constructed_in_build_alone():
    assert functions_calling("Host") == {("app.py", "build")}
    assert functions_calling("build") == {("app.py", "app_for")}
    assert functions_calling("app_for") == {("app.py", "main")}


def test_the_environment_is_read_in_main_alone():
    readers = set()
    for path in HOST.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for node in ast.walk(function):
                    text = ast.unparse(node) if isinstance(node, ast.Attribute | ast.Call) else ""
                    if text in ("os.environ", "os.getenv") or text.startswith("os.getenv("):
                        readers.add((path.name, function.name))
        module_level = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        assert not any("os.environ" in ast.unparse(n) or "getenv" in ast.unparse(n) for n in module_level), path
    assert readers == {("app.py", "main")}


def test_no_mode_or_place_is_named_in_the_host_package():
    for path in HOST.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for word in ("DEV_IDENTITY", "dev_identity", "LOCAL_", "local_mode", "offline", "FixedReply", "FileStore"):
            assert word not in text, (path.name, word)
