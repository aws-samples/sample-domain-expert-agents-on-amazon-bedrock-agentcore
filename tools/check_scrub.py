"""The scrub check: no internal process language or account details in the shipped tree.

- In code (src/, tests/, tools/): no finding or decision codes, no milestone names, and no process phrasing (who
  decided, a ruling, a ratification by a person). The domain's own words pass: a question's owner, a confirmer who
  ratifies proposed answers, a sampling round.
- Everywhere shipped (code, docs, the root files): no AWS account id, no named AWS profile, and no "this account"
  wording; and no code (a revision tag, a finding code, a milestone) in a file's path.
- In every text the project writes (the shipped tree and the packs under eval/): no promise word. The project checks;
  it does not promise, so "guarantee" and "ensure" in any form are findings, the word alone, never an identifier
  such as ensure_ascii. The legal texts (LEGAL) are standard wording the project does not edit, and recorded data
  (a pack's published scoring material, any .jsonl: a run's journal or sidecar, a calibration item or key) holds what
  a model or a pack's author wrote, which is never rewritten: the rule reads neither.

The internal folder (internal/), the maintainers' internal notes, is a private path and not among the shipped
folders, so it is not read, and it may name the project's roles and milestones.

Run: python tools/check_scrub.py [ROOT]. It prints each finding as path:line: pattern: text, and exits 1 if any.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

#: Folders of code, and the files read for account details beside them.
CODE = ("src", "tests", "tools", "infra")
SHIPPED = (*CODE, "docs", ".github", "demo")
ROOT_FILES = (
    "README.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "CODE_OF_CONDUCT.md",
    "NOTICE",
    "THIRD-PARTY-LICENSES",
    "pyproject.toml",
    "Dockerfile",
    ".dockerignore",
)
#: Folders never read: what an install or a build puts beside the code.
BUILT = ("__pycache__", ".venv", "node_modules", "cdk.out")
SUFFIXES = {".py", ".md", ".html", ".yaml", ".yml", ".toml", ".txt", ".json", ""}

#: Files the check does not read, each with why.
EXCLUDED = {
    "tools/check_scrub.py": "the check itself: its patterns name what they look for",
    "tests/test_check_scrub.py": "the check's own tests: they plant each pattern",
}

#: In code: (name, pattern).
CODE_PATTERNS = [
    ("finding code", r"\bP\d-\d+\b"),
    ("decision code", r"(?<![\w.-])(?:C(?:1[0-3]|[1-9])|R[1-9]|R-[A-Z]|F[1-8]|D[1-4]|H1)(?![\w-])"),
    ("specification revision tag", r"\bv0\.\d+(?: [A-G])?\b"),
    ("milestone", r"\bM\d+b\b|\bM\d (?:acceptance|criteri\w*|summary|pre-flight)|\boutside M\d|\bat M\d\b"),
    ("who decided", r"\b(?:the owner|owner's|owner (?:ratification|ruling|decision)s?|owner-ratified)\b"),
    (
        "ratification by a person",
        r"\b(?:ratified by the owner|(?:the|a) ratified\b|ratified (?:caps|model|text|form|"
        r"format|definitions?|table|gates?|instrument))",
    ),
    ("process role or ruling", r"\b(?:supervisor|liaison|ruling|milestone|decision batch|dev batch \d+|batch \d+)\b"),
]

#: In every text the project writes: (name, pattern). The word alone: `\b` on both sides keeps ensure_ascii out.
PROMISE_PATTERNS = [("promise word", r"(?i)\b(?:guarantee[sd]?|guaranteeing|ensur(?:e|es|ed|ing))\b")]
#: The promise rule's further folder: the packs, whose docs, methods and guidance the project writes too.
PACKS = "eval"
#: Texts the promise rule does not read, each with why.
LEGAL = {
    "LICENSE": "the licence's standard text",
    "THIRD-PARTY-LICENSES": "the third parties' licence texts, verbatim",
    "NOTICE": "the standard notice",
    "CODE_OF_CONDUCT.md": "the standard code of conduct",
    "SECURITY.md": "the standard security policy",
}


def recorded(relative: str) -> bool:
    """Recorded data, never rewritten: a pack's published scoring material (its register, its calibration items and
    keys, their source runs) and any .jsonl (a run's journal or sidecar, a batch's records)."""
    return relative.endswith(".jsonl") or "/scoring/" in f"/{relative}"


#: In every shipped file's path: (name, pattern). A section marker such as test_s1_1_case.py is no code.
PATH_PATTERNS = [
    ("specification revision tag in a path", r"(?i)(?:^|[/_.-])v0[_.]\d+(?=[/_.-]|$)"),
    ("finding code in a path", r"(?i)(?:^|[/_.-])p\d[_-]\d+(?=[/_.-]|$)"),
    ("milestone in a path", r"(?i)(?:^|[/_.-])m\d+b?(?=[/_.-]|$)"),
]

#: Everywhere shipped: (name, pattern).
ACCOUNT_PATTERNS = [
    ("AWS account id", r"(?<![\w.-])\d{12}(?!\w)"),
    (
        "named AWS profile",
        r"\b(?:AWS profile|--profile) [`'\"]?[A-Za-z0-9][\w+.@-]*[`'\"]?(?=[\s,.;)]|$)(?<!--profile P)",
    ),
    ("this account", r"\b[Ii]n this account\b|\bthis AWS account\b"),
]


def _compiled(patterns):
    return [(name, re.compile(pattern)) for name, pattern in patterns]


def findings(root: Path) -> list[str]:
    """Every finding under `root`, as path:line: name: text."""
    root = Path(root)
    code, account, named = _compiled(CODE_PATTERNS), _compiled(ACCOUNT_PATTERNS), _compiled(PATH_PATTERNS)
    promise = _compiled(PROMISE_PATTERNS)
    paths = [root / name for name in ROOT_FILES if (root / name).is_file()]
    for folder in (*SHIPPED, PACKS):
        if (root / folder).is_dir():
            paths += sorted(
                p
                for p in (root / folder).rglob("*")
                if p.is_file()
                and p.suffix in SUFFIXES | {".jsonl"}
                and not any(part in BUILT or part.endswith(".egg-info") for part in p.parts)
            )
    out = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if relative in EXCLUDED:
            continue
        promises = [] if relative in LEGAL or recorded(relative) else promise
        if relative.split("/", 1)[0] == PACKS:  # the packs are read for promise words alone
            checks = promises
        else:
            for name, pattern in named:
                if pattern.search(relative):
                    out.append(f"{relative}: {name}")
            in_code = relative.split("/", 1)[0] in CODE
            checks = account + (code if in_code else []) + promises
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for name, pattern in checks:
                if pattern.search(line):
                    out.append(f"{relative}:{number}: {name}: {line.strip()[:120]}")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    found = findings(Path(args[0]) if args else Path(__file__).resolve().parents[1])
    for line in found:
        print(line)
    print(f"scrub check: {len(found)} finding{'s' if len(found) != 1 else ''}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
