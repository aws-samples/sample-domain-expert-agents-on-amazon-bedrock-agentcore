"""The kernel's command line, `workflow-kernel` (workflow_kernel.cli): validate method folders in order, and audit a
stored case from its journal alone. It sits outside the kernel package, which imports no adapter."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "clauses"))

from helpers import example, method_files  # noqa: E402
from test_s6_audit import worked_case  # noqa: E402

from workflow_kernel.adapters.files import FileStore  # noqa: E402
from workflow_kernel.cli import main  # noqa: E402
from workflow_kernel.kernel.syntax import folder_hash  # noqa: E402


def method_folder(root: Path, doc=None) -> Path:
    for name, text in method_files(doc).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def test_validate_prints_each_valid_method_with_its_hash_and_each_violation_otherwise(tmp_path, capsys):
    good = method_folder(tmp_path / "good")
    assert main(["validate", str(good)]) == 0
    assert capsys.readouterr().out == f"valid m {good} sha256:{folder_hash(good)}\n"
    broken = example()
    del broken["stages"]["a"]["goal"]
    bad = method_folder(tmp_path / "bad", broken)
    assert main(["validate", str(good), str(bad)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("valid m ") and out[1] == f"invalid {bad}" and out[2].startswith("  ")


def test_audit_reports_a_clean_case_and_a_broken_one_and_g10_on_request(tmp_path, capsys):
    worked_case(FileStore(tmp_path / "case"))
    assert main(["audit", str(tmp_path / "case"), "--g10"]) == 0
    out = capsys.readouterr().out
    assert "audit clean:" in out and "G10 clean" in out
    journal = next((tmp_path / "case").iterdir())
    lines = journal.read_bytes().splitlines(keepends=True)
    journal.write_bytes(b"".join(lines[:5] + lines[6:]))  # a broken chain
    assert main(["audit", str(tmp_path / "case")]) == 1
    assert "audit FAILED" in capsys.readouterr().out


def test_python_dash_m_workflow_kernel_runs_the_same_command_line(tmp_path):
    good = method_folder(tmp_path / "good")
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    done = subprocess.run(
        [sys.executable, "-m", "workflow_kernel", "validate", str(good)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0 and done.stdout.startswith("valid m ")
