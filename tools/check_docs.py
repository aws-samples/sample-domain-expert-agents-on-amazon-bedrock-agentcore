"""The doc checks: the docs cannot drift from the code, from each other, or from the specification.

1. Fenced code blocks. Each ```sh (or bash, shell) and ```python block runs, in a sandbox: a fresh copy of the
   repository's code and inputs, an empty HOME, no AWS variables, the package importable from src/, and a time limit.
   A block that needs anything else (the network, credentials, a model) is marked `no-run` in its info string
   ("```sh no-run"); every block in another language must be marked so too.
2. Links. Each relative link resolves to a file of the repository, and each anchor to a heading of a Markdown file
   (its GitHub slug) or an id of an HTML file. A public doc neither links to nor names a private path (PRIVATE: the
   maintainers' internal notes and decision records, internal/ and docs/proposals/). Nor does the shipped code: a
   docstring or comment in src/, tools/, tests/, infra/, eval/, demo/, the workflows, the Dockerfile or pyproject.toml
   that names one is a finding, but for the checks' own definitions and their tests (CODE_EXEMPT) and recorded data.
3. Clause markers. A bare §n or §n.n names a section of the specification (docs/language/specification.md);
   "framework §n" names a section of the evaluation framework (docs/evaluation/framework.md). G1–G10, E1–E6 and
   A.1–A.3 are the specification's own markers, and each one used names one it defines.
4. Paths. A code span that names a repository path (one under docs/, src/, eval/, demo/, tools/, tests/, infra/ or
   .github/, or a root file) names one the tree under check holds, so a tree without the private paths holds every
   path its docs name. A placeholder (<…>, *, {…}, $…) is no path; a test's node id and a line number are read off.
   A past location is written in prose, never in a code span: a code span says the tree holds it. Only the approved
   proposals (PAST_RECORDS) record the tree as it was; the path check alone skips them.

The docs read are the Markdown files at the root and under docs/, and each pack's own documents, the demo's included.
The internal folder (internal/) is never read: it is a private path, so its notes may name what the public docs cannot.

Run: python tools/check_docs.py [ROOT]. It prints each finding as path:line: check: text, and exits 1 if any.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

#: The docs read: the Markdown files at the root and in docs/, and the specification.
ROOT_DOCS = ("README.md", "CONTRIBUTING.md", "CHANGELOG.md", "SECURITY.md", "CODE_OF_CONDUCT.md")
SPEC = "docs/language/specification.md"
FRAMEWORK = "docs/evaluation/framework.md"
#: Where a path a code span names begins: the repository's folders, and its root files.
PATH_FOLDERS = ("docs/", "src/", "eval/", "demo/", "tools/", "tests/", "infra/", ".github/")
ROOT_FILES = frozenset(
    {
        *ROOT_DOCS,
        "LICENSE",
        "NOTICE",
        "THIRD-PARTY-LICENSES",
        "Dockerfile",
        ".dockerignore",
        "pyproject.toml",
        "uv.lock",
    }
)
#: Docs whose code spans record the tree as it was when they were written: the path check alone skips them.
PAST_RECORDS = {"docs/proposals/": "an approved proposal records the tree it was written against"}
#: The private paths: the maintainers' internal notes and decision records, which public pages never link to or name.
#: A decision record may still link to another, and to a public doc.
PRIVATE = (*PAST_RECORDS, "internal/")
UNNAMED = "which a public page must not name"
#: The shipped code read for a private path: these folders, and these files at the root.
CODE_FOLDERS = ("src", "tools", "tests", "infra", "eval", "demo", ".github")
CODE_FILES = ("Dockerfile", ".dockerignore", "pyproject.toml")
CODE_SUFFIXES = {".py", ".yml", ".yaml", ".toml", ".json", ".sh", ".txt", ".md", ".ts", ".js", ".cfg", ".ini", ""}
#: What an install or a build puts beside the code: never read.
BUILT = ("__pycache__", ".venv", "node_modules", "cdk.out", ".pytest_cache", ".mypy_cache", ".ruff_cache")
#: Code that names a private path by design, each with why.
CODE_EXEMPT = {
    "tools/check_docs.py": "the check itself: its definitions name the private paths",
    "tests/test_check_docs.py": "the check's own tests: their fixtures name the private paths",
    "tools/check_scrub.py": "the scrub check's scope: it says why internal/ is not read",
    "tests/test_check_scrub.py": "the scrub check's own tests: their fixtures plant a file in internal/",
    "tools/check_boundary.py": "the boundary check's exclusions name the decision records it skips",
}
#: A private path named in code: the folder as a path of its own, never a part of another path or a URL.
NAMED_PRIVATE = re.compile(r"(?<![\w./-])(?:docs/proposals/|internal/)")
SPAN = re.compile(r"`([^`\n]+)`")
#: What separates the words of a code span (a command's arguments, a list), and what a path is not.
SPAN_WORDS = re.compile(r"[\s,=()'\"\[\]]+")
PLACEHOLDER = re.compile(r"[<>*{}$…]|\.\.\.")
#: What a sandbox holds: the code and the inputs a block may use.
SANDBOX = ("src", "eval", "docs", "tools", "pyproject.toml", "README.md")
#: The only variables a block sees from its caller: nothing that holds a credential or names an account.
KEPT = ("PATH", "LANG", "LC_ALL", "TMPDIR")
RUN = {"sh": "shell", "bash": "shell", "shell": "shell", "python": "python", "py": "python"}
TIMEOUT = 120

FENCE = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})(?P<info>[^`\n]*)$")
LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|\bhref=\"([^\"]+)\"")
MARKER = re.compile(
    r"(?P<qualifier>framework |synthetic-method )?§\s?(?P<section>[0-9]+(?:\.[0-9]+)*|A(?:\.[0-9]+)?)"
    r"(?:\s?–\s?§\s?(?P<to>[0-9]+(?:\.[0-9]+)*))?"
)
#: The documents a qualified marker names: "framework §n", "synthetic-method §n".
QUALIFIED = {"framework ": FRAMEWORK, "synthetic-method ": "eval/packs/synthetic/docs/synthetic-method.md"}
SPEC_MARK = re.compile(r"(?<![\w.-])(?P<mark>G[0-9]{1,2}|E[0-9]{1,2}|A\.[0-9]+)(?![\w-])")


def docs(root: Path) -> list[Path]:
    """The Markdown files at the root, under docs/, and each pack's own documents, under eval/packs/ and in the demo's
    pack (demo/): never a set's material, since a set's briefs and documents are the pack author's, not documentation,
    nor the templates the demo's documents are rendered from."""
    found = [root / name for name in ROOT_DOCS if (root / name).is_file()]
    found += sorted((root / "docs").rglob("*.md"))
    packs = root / "eval" / "packs"
    if packs.is_dir():
        found += sorted(p for p in packs.rglob("*.md") if "sets" not in p.relative_to(packs).parts[1:])
    demo = root / "demo"  # the demo's pack: its own documents, never a set's material or a document's template
    if demo.is_dir():
        found += sorted(p for p in demo.rglob("*.md") if not {"sets", "templates"} & set(p.relative_to(demo).parts))
    return found


def slug(heading: str) -> str:
    """A heading's anchor as GitHub renders it."""
    text = re.sub(r"<[^>]+>", "", heading).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        return set(re.findall(r"\b(?:id|name)=\"([^\"]+)\"", text))
    found: set[str] = set()
    seen: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        heading = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if heading and not in_fence:
            base = slug(heading.group(1))
            count = seen.get(base, 0)
            seen[base] = count + 1
            found.add(base if count == 0 else f"{base}-{count}")
    found |= set(re.findall(r"<a\s+(?:id|name)=\"([^\"]+)\"", text))
    return found


def spec_sections(root: Path) -> tuple[set[str], set[str]]:
    """The specification's sections (1, 1.1, …, A), read off its numbered headings ("## 1 Semantic domain",
    "### 1.4 Stages and focus", "## A Rationale"), and its own markers (G1…, E1…, A.1…)."""
    text = (root / SPEC).read_text(encoding="utf-8")
    sections = set(re.findall(r"^#{2,3}\s+([0-9]+(?:\.[0-9]+)?|A)\s", text, re.M))
    marks = set(re.findall(r"(?<![\w.-])(G[0-9]{1,2}|E[0-9]{1,2}|A\.[0-9]+)(?![\w-])", text))
    return sections, marks


def numbered_sections(path: Path) -> set[str]:
    """A Markdown document's numbered top sections ("## 2 Run and record" is 2)."""
    return set(re.findall(r"^##\s+([0-9]+)\s", path.read_text(encoding="utf-8"), re.M))


def blocks(path: Path) -> list[tuple[int, str, str]]:
    """Each fenced block: its first line's number, its info string and its text."""
    out, lines, i = [], path.read_text(encoding="utf-8").splitlines(), 0
    while i < len(lines):
        opening = FENCE.match(lines[i])
        if not opening:
            i += 1
            continue
        fence, info, start, body = opening["fence"], opening["info"].strip(), i + 1, []
        i += 1
        while i < len(lines) and not lines[i].strip().startswith(fence[0] * len(fence)):
            body.append(lines[i])
            i += 1
        out.append((start, info, "\n".join(body) + "\n"))
        i += 1
    return out


def _sandbox(root: Path) -> Path:
    where = Path(tempfile.mkdtemp(prefix="doc-check-"))
    for name in SANDBOX:
        source = root / name
        if source.is_dir():
            shutil.copytree(source, where / name, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        elif source.is_file():
            shutil.copy2(source, where / name)
    (where / "home").mkdir()
    return where


def run_block(root: Path, kind: str, text: str) -> str | None:
    """Run one block in a fresh sandbox: None if it succeeds, else why not."""
    where = _sandbox(root)
    env = {k: v for k, v in os.environ.items() if k in KEPT}  # no AWS variable, no credential
    bin_dir = str(Path(sys.executable).parent)
    env.update(
        HOME=str(where / "home"),
        PYTHONPATH=str(where / "src"),
        PATH=bin_dir + os.pathsep + env.get("PATH", ""),
        PYTHONDONTWRITEBYTECODE="1",
    )
    command = ["bash", "-euo", "pipefail", "-c", text] if kind == "shell" else [sys.executable, "-c", text]
    try:
        done = subprocess.run(command, cwd=where, env=env, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"timed out after {TIMEOUT} s"
    finally:
        shutil.rmtree(where, ignore_errors=True)
    if done.returncode != 0:
        return f"exit {done.returncode}: {(done.stderr or done.stdout).strip()[-200:]}"
    return None


def named_paths(line: str) -> list[str]:
    """The repository paths a line's code spans name: each word of a span that begins with a repository folder or is a
    root file, its trailing punctuation, a test's node id (::…), a line number (:n) and an anchor (#…) read off."""
    found = []
    for span in SPAN.findall(line):
        for word in SPAN_WORDS.split(span):
            word = word.strip(".,;:")
            word = re.sub(r":[0-9]+$", "", word.split("::")[0].split("#")[0])
            if word and not PLACEHOLDER.search(word) and (word.startswith(PATH_FOLDERS) or word in ROOT_FILES):
                found.append(word)
    return found


def code_files(root: Path) -> list[Path]:
    """The shipped code read for a private path: CODE_FOLDERS and CODE_FILES, but recorded data (any .jsonl, a pack's
    scoring/), which holds what a model or a pack's author wrote, and what an install or a build put beside it. A
    pack's Markdown documents are read as docs instead."""
    found = [root / name for name in CODE_FILES if (root / name).is_file()]
    for folder in CODE_FOLDERS:
        if (root / folder).is_dir():
            found += sorted(p for p in (root / folder).rglob("*") if p.is_file())
    out = []
    for path in found:
        relative = path.relative_to(root).as_posix()
        parts = path.relative_to(root).parts
        if relative in CODE_EXEMPT or any(part in BUILT or part.endswith(".egg-info") for part in parts):
            continue
        if path.suffix not in CODE_SUFFIXES or relative.endswith(".jsonl") or "scoring" in parts:
            continue
        if parts[0] in ("eval", "demo") and path.suffix == ".md":
            continue
        out.append(path)
    return out


def findings(root: Path, run: bool = True) -> list[str]:
    """Every finding under `root`. `run=False` checks the blocks' marking and skips running them."""
    root = Path(root)
    sections, marks = spec_sections(root)
    qualified = {q: numbered_sections(root / doc) for q, doc in QUALIFIED.items()}
    out = []
    for path in docs(root):
        relative = path.relative_to(root).as_posix()
        for start, info, text in blocks(path):
            words = info.split()
            kind = RUN.get(words[0]) if words else None
            if "no-run" in words:
                continue
            if kind is None:
                out.append(
                    f"{relative}:{start}: fence: a {words[0] if words else 'plain'} block is neither run nor marked no-run"
                )
            elif run:
                why = run_block(root, kind, text)
                if why:
                    out.append(f"{relative}:{start}: fence: the {words[0]} block fails: {why}")
        in_fence = False
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if FENCE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            prose = re.sub(r"`[^`]*`", "", line)
            public = not relative.startswith(tuple(PAST_RECORDS))
            if public:
                for named in named_paths(line):
                    if not (root / named).exists():
                        out.append(f"{relative}:{number}: path: `{named}` names nothing the tree holds")
                    elif named.startswith(PRIVATE):
                        out.append(
                            f"{relative}:{number}: path: `{named}` names a private path (docs/proposals/ or internal/), {UNNAMED}"
                        )
            for m in LINK.finditer(line):
                target = m.group(1) or m.group(2)
                if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("//"):
                    continue  # an external link or a mail address: not this check's
                file_part, _, anchor = target.partition("#")
                resolved = (path.parent / file_part).resolve() if file_part else path.resolve()
                if not resolved.exists() or root.resolve() not in (resolved, *resolved.parents):
                    out.append(f"{relative}:{number}: link: {target} names no file of the repository")
                elif public and resolved.relative_to(root.resolve()).as_posix().startswith(PRIVATE):
                    out.append(
                        f"{relative}:{number}: link: {target} links to a private path (docs/proposals/ or internal/), {UNNAMED}"
                    )
                elif (
                    anchor
                    and resolved.is_file()
                    and resolved.suffix in (".md", ".html")
                    and anchor not in anchors(resolved)
                ):
                    out.append(f"{relative}:{number}: link: {target} names no anchor of {resolved.name}")
            for m in MARKER.finditer(prose):
                for section in filter(None, (m["section"], m["to"])):
                    if m["qualifier"]:
                        if section not in qualified[m["qualifier"]]:
                            out.append(
                                f"{relative}:{number}: marker: {m['qualifier']}§{section} is no section of "
                                f"{QUALIFIED[m['qualifier']]}"
                            )
                    elif section not in sections and not (section.startswith("A.") and section in marks):
                        out.append(f"{relative}:{number}: marker: §{section} is no section of the specification")
            for m in SPEC_MARK.finditer(prose):
                if m["mark"] not in marks:
                    out.append(f"{relative}:{number}: marker: {m['mark']} is not one the specification defines")
    for path in code_files(root):
        relative = path.relative_to(root).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for m in NAMED_PRIVATE.finditer(line):
                out.append(f"{relative}:{number}: private path: names {m.group(0)}, {UNNAMED}")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    found = findings(Path(args[0]) if args else Path(__file__).resolve().parents[1])
    for line in found:
        print(line)
    print(f"doc checks: {len(found)} finding{'s' if len(found) != 1 else ''}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
