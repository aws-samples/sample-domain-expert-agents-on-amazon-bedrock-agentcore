"""The mutation check's runner (tools/mutate.py): a mutant whose suite runs past its limit is caught by timeout, with its
pytest's whole process group killed; every run has standard input closed; and the temporary copy is removed however
the check ends (an early exit, SIGINT, SIGTERM)."""

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import mutate  # noqa: E402


def gone(pid: int, within: float = 10.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_a_run_past_its_limit_is_a_timeout_and_its_whole_process_group_is_killed(tmp_path):
    pidfile = tmp_path / "grandchild"
    script = (
        "import pathlib, subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        f"pathlib.Path({str(pidfile)!r}).write_text(str(child.pid))\n"
        "time.sleep(120)\n"
    )
    started = time.monotonic()
    assert mutate.run([sys.executable, "-c", script], cwd=tmp_path, env=dict(os.environ), timeout=3) == mutate.TIMEOUT
    assert time.monotonic() - started < 15
    assert gone(int(pidfile.read_text()))  # the grandchild too: nothing left holding the pipes
    assert mutate._running is None
    environment = dict(os.environ)
    assert mutate.run([sys.executable, "-c", "pass"], cwd=tmp_path, env=environment, timeout=30) == mutate.PASSED
    assert mutate.run([sys.executable, "-c", "raise SystemExit(1)"], cwd=tmp_path, env=environment) == mutate.FAILED


def test_every_run_has_standard_input_closed(tmp_path):
    """Even when the checker's own standard input is a terminal or a pipe that never ends, a run reads its end."""
    reader, writer = os.pipe()  # an input that never ends: the writer stays open
    saved = os.dup(0)
    os.dup2(reader, 0)
    try:
        reads = "import sys; sys.exit(0 if sys.stdin.read() == '' else 1)"
        outcome = mutate.run([sys.executable, "-c", reads], cwd=tmp_path, env=dict(os.environ), timeout=10)
    finally:
        os.dup2(saved, 0)
        for fd in (saved, reader, writer):
            os.close(fd)
    assert outcome == mutate.PASSED


def fake_repository(tmp_path: Path, test: str) -> Path:
    """A repository with the real checker and one test of its own."""
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "src" / "workflow_kernel" / "kernel").mkdir(parents=True)
    (repo / "tests").mkdir()
    shutil.copy2(ROOT / "tools" / "mutate.py", repo / "tools" / "mutate.py")
    (repo / "tests" / "test_it.py").write_text(test)
    return repo


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_an_interrupted_run_leaves_no_copy_and_no_pytest_behind(tmp_path, signum):
    mark, scratch = tmp_path / "pytest-pid", tmp_path / "tmp"
    scratch.mkdir()
    repo = fake_repository(
        tmp_path,
        "import os, pathlib, time\n\ndef test_slow():\n"
        "    pathlib.Path(os.environ['MARK']).write_text(str(os.getpid()))\n    time.sleep(120)\n",
    )
    env = {**os.environ, "TMPDIR": str(scratch), "MARK": str(mark)}
    checker = subprocess.Popen([sys.executable, str(repo / "tools" / "mutate.py")], env=env, stdout=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        while not mark.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert mark.exists() and len(list(scratch.glob("mutate-*"))) == 1  # the copy made, its suite running
        checker.send_signal(signum)
        assert checker.wait(timeout=30) == -signum  # the signal raised again once cleaned up
    finally:
        if checker.poll() is None:
            checker.kill()
    assert list(scratch.glob("mutate-*")) == []
    assert gone(int(mark.read_text()))


def test_an_early_exit_leaves_no_copy_behind(tmp_path):
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    repo = fake_repository(tmp_path, "def test_fails():\n    assert False\n")
    done = subprocess.run(
        [sys.executable, str(repo / "tools" / "mutate.py")],
        env={**os.environ, "TMPDIR": str(scratch)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 2 and "the untouched suite fails" in done.stdout
    assert list(scratch.glob("mutate-*")) == []


def test_only_keeps_the_entries_whose_name_holds_its_text(tmp_path):
    """A scoped pass: --only names the entries to run, by a part of their name; the untouched suite runs first all the
    same."""
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    repo = fake_repository(tmp_path, "def test_passes():\n    assert True\n")
    done = subprocess.run(
        [sys.executable, str(repo / "tools" / "mutate.py"), "--only", "no entry is named this"],
        env={**os.environ, "TMPDIR": str(scratch)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0 and f"0 of {len(mutate.MUTATIONS)} entries: those holding" in done.stdout
    assert "0/0 mutations caught" in done.stdout
    assert list(scratch.glob("mutate-*")) == []


def test_the_shards_cover_the_catalogue_once():
    """N shards side by side run every entry, each in exactly one of them."""
    names = [m[0] for m in mutate.MUTATIONS]
    shares = [[m[0] for m in mutate.share(mutate.MUTATIONS, "", k, 4)] for k in range(4)]
    assert sorted(sum(shares, [])) == sorted(names) and max(map(len, shares)) - min(map(len, shares)) <= 1
    assert all(len(part) < len(names) for part in shares)  # each a share, not the whole
    scoped = mutate.share(mutate.MUTATIONS, "client view:")
    assert scoped and all("client view:" in m[0] for m in scoped)
    for bad in (["--shard", "4/4"], ["--shard", "-1/4"]):
        with pytest.raises(SystemExit):
            mutate.main(bad)
