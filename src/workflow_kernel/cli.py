"""The kernel's command line, `workflow-kernel` (or `python -m workflow_kernel`). It lives outside the kernel package:
the audit reads a stored case through the file adapter, and the kernel imports no adapter.

- `workflow-kernel validate FOLDER [FOLDER ...]`: each folder is validated against §3 in the order given; a later
  folder may use a method validated before it. A valid method prints its name and folder hash; an invalid one prints
  every violation.
- `workflow-kernel audit CASE [--g10]`: the journal-only audit of a stored case (G1–G9, §6), and with --g10 the
  evaluation gate's G10 re-check as well.

Each exits 1 when anything fails.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from .kernel.statics import validate
from .kernel.syntax import folder_hash


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="workflow-kernel")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="validate method folders against §3")
    check.add_argument("folders", nargs="+", type=Path)
    audit_command = commands.add_parser("audit", help="audit a stored case from its journal alone")
    audit_command.add_argument("case", type=Path)
    audit_command.add_argument("--g10", action="store_true", help="also re-check G10 (the evaluation's gate)")
    args = parser.parse_args(argv)
    if args.command == "audit":
        return _audit(args.case, args.g10)

    library: dict[str, Any]
    library = {}
    failed = False
    for folder in args.folders:
        result = validate(folder, uses=library)
        if result.method is None:
            failed = True
            print(f"invalid {folder}")
            for violation in result.violations:
                print(f"  {violation}")
            continue
        assert result.method.name is not None  # a valid method has its name (rule 1)
        library[result.method.name] = result.method
        print(f"valid {result.method.name} {folder} sha256:{folder_hash(folder)}")
    return 1 if failed else 0


def _audit(folder: Path, g10: bool) -> int:
    from .adapters.files import FileStore
    from .kernel.audit import audit
    from .kernel.guards import g10_journal_problems
    from .kernel.journal import Journal

    store = FileStore(folder)
    report = audit(store.lines())
    for finding in report.findings:
        print(f"  {finding}")
    failed = bool(report.findings)
    print(f"{'audit FAILED' if failed else 'audit clean'}: {report.events} events, G1–G9 re-checked from the journal")
    if g10:
        problems = g10_journal_problems(Journal(store).events()) if not report.findings else ()
        for problem in problems:
            print(f"  {problem}")
        print(f"G10 {'FAILED' if problems else 'clean'}: every call scoped, every act approved as held")
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
