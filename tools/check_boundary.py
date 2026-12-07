"""The boundary check (the pack contract): the framework holds only world-free material, and anything derived from a
world's data lives in that world's pack.

The framework's files are every shipped file outside eval/packs/ (the scrub check's folders, eval/ and the root
files), but the ones EXCLUDED names, each with its reason and the rules it is exempt from. Each pack is a folder of
eval/packs/ that holds an index.yaml, the demo's pack at the repository's root (demo/), and any pack root given with
--pack. Four rules:

1. terms: no framework file holds a term of a pack's lexicon (its index's `lexicon`). Text is split into tokens, and
   identifiers at each change from lower to upper case too (TallyFixture gives Tally); a term matches a whole token,
   case-insensitively unless it is marked exact.
2. passages: no framework file holds a run of 8 words of a pack's derived texts (its index's `derived`) that is not
   also in an origin text, the judge's core definitions or the specification. Words are compared lowercased, in the
   quote canon, each punctuation mark but the double quote a word of its own.
3. paths: no Python file under src/ or tests/ names the packs folder (eval/packs), the demo's pack (demo/) or a path
   inside either, as a literal or as a joined path: a pack reaches the framework only as an argument.
4. imports: a pack's code (its index's systems' code) imports only the standard library, and no framework module
   imports from eval/.

Run: python tools/check_boundary.py [ROOT] [--pack DIR]... It prints each finding as path:line: rule: the framework
file's own line, never more of a pack's text, and exits 1 if any.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
import unicodedata
from pathlib import Path

#: The folders of shipped files read, and the root files beside them (as the scrub check reads them).
SHIPPED = ("src", "tests", "tools", "infra", "docs", ".github", "eval")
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
BUILT = ("__pycache__", ".venv", "node_modules", "cdk.out")
SUFFIXES = {".py", ".md", ".html", ".yaml", ".yml", ".toml", ".txt", ".json", ".sh", ".ts", ".js", ""}
PACKS = Path("eval") / "packs"
#: The demo's pack, at the repository's root: a pack like those under PACKS, which a host serves by default.
DEMO = Path("demo")
#: The origin texts: what a derived text may share with the framework, because the framework holds it first.
ORIGINS = ("eval/judge/definitions.yaml", "docs/language/specification.md")
RUN = 8
RULES = ("terms", "passages", "paths", "imports")

#: Files a rule does not read, each with why: {path: (rules, reason)}.
EXCLUDED = {
    "README.md": (("terms",), "it introduces the demo's pack shipped beside the framework and shows how to run it"),
    "CHANGELOG.md": (("terms",), "history: it names what moved into the dev pack"),
    "Dockerfile": (("terms",), "the image copies the default pack file by file, as the host serves it"),
    ".dockerignore": (("terms",), "the image copies the default pack file by file, as the host serves it"),
    "docs/guides/try-the-demo.md": (
        ("terms",),
        "the demo walks through the demo's pack shipped beside the framework, as the README does",
    ),
    "docs/proposals/pack-contract.md": (
        ("terms",),
        "the approved contract's record: it took stock of the world's terms",
    ),
    "docs/evaluation/the-world.md": (
        ("terms",),
        "it tells the dev pack's world to a first reader",
    ),
    "docs/proposals/register-schema-retired.md": (
        ("terms",),
        "history: the dev pack's register schema's retired calibration sections, moved out of the pack verbatim",
    ),
    "tools/mutate.py": (
        ("terms", "passages"),
        "the mutation catalogue quotes the code and text it mutates, a pack's fixture code and guidance included",
    ),
    "tools/check_boundary.py": (RULES, "the check itself"),
    "tests/test_check_boundary.py": (RULES, "the check's own tests: they plant each rule's finding"),
    "tests/test_fence.py": (("paths",), "the fence names the packs folder to keep the tests out of it"),
    "tests/test_check_docs.py": (("paths",), "it builds a tree with a pack's documents to test the doc checks"),
    "tests/test_check_leaks.py": (("paths",), "it builds a tree with a pack's shipped set to test the leak check"),
}

_FOLD = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def words(text: str) -> list[str]:
    """A text's words in the quote canon (NFC, quotes and dashes folded), lowercased, each punctuation mark a word of
    its own: a run is the same text, not the same words read past a comma."""
    return re.findall(r"[\w']+|[^\w\s\"]", unicodedata.normalize("NFC", text).translate(_FOLD).lower())


def runs(text: str, n: int = RUN) -> set[tuple[str, ...]]:
    found = words(text)
    return {tuple(found[i : i + n]) for i in range(len(found) - n + 1)}


def tokens(line: str) -> list[str]:
    """A line's tokens: its alphanumeric words, an identifier also split at each change from lower to upper case."""
    out = []
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]*", line):
        parts = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", word)
        out += [word, *parts] if len(parts) > 1 else [word]
    return out


def _yaml(path: Path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from workflow_kernel.kernel import yamlio

    return yamlio.load(path.read_text(encoding="utf-8"))[0]


def packs(root: Path, given: list[Path]) -> list[dict]:
    """Each pack's lexicon, derived texts and code files, from its index."""
    folders = sorted(p.parent for p in (root / PACKS).glob("*/index.yaml"))
    folders += [root / DEMO] if (root / DEMO / "index.yaml").is_file() else []
    folders += [Path(g) for g in given]
    out = []
    for folder in folders:
        index = _yaml(folder / "index.yaml") or {}
        lexicon = []
        for term in index.get("lexicon", []) or []:
            exact = isinstance(term, dict)
            lexicon.append((str(term["term"] if exact else term), exact))
        out.append(
            {
                "root": folder,
                "lexicon": lexicon,
                "derived": [folder / rel for rel in index.get("derived", []) or []],
                "code": [folder / s["code"] for s in (index.get("systems", {}) or {}).values()],
            }
        )
    return out


def framework_files(root: Path) -> list[Path]:
    paths = [root / name for name in ROOT_FILES if (root / name).is_file()]
    for folder in SHIPPED:
        base = root / folder
        if base.is_dir():
            paths += sorted(
                p
                for p in base.rglob("*")
                if p.is_file()
                and p.suffix in SUFFIXES
                and not any(part in BUILT or part.endswith(".egg-info") for part in p.parts)
                and not p.resolve().is_relative_to((root / PACKS).resolve())
            )
    return paths


def _exempt(relative: str, rule: str) -> bool:
    return rule in EXCLUDED.get(relative, ((), ""))[0]


def _path_literals(tree: ast.AST) -> list[int]:
    """The lines that name the packs folder (eval/packs), the demo's pack (demo/) or a path inside either: a string
    holding eval/packs or starting with demo/, or a joined path whose "eval" is followed by "packs", or a root joined
    with "demo". The package workflow_kernel.packs is no pack, and naming it is no finding."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value.replace("\\", "/")
            if "eval/packs" in value or value.startswith("demo/"):
                found.append(node.lineno)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left, right = node.left, node.right
            last = left.right if isinstance(left, ast.BinOp) and isinstance(left.op, ast.Div) else left
            if _string(last) == "eval" and _string(right) == "packs" or _string(right) == "demo" and last is left:
                found.append(node.lineno)
    return found


def _string(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _imports(tree: ast.AST) -> list[tuple[int, str]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.append((node.lineno, node.module))
        elif isinstance(node, ast.ImportFrom):
            out.append((node.lineno, "." * node.level + (node.module or "")))
    return out


def findings(root: Path, given: list[Path] | None = None) -> list[str]:
    """Every finding under `root`, as path:line: rule: text."""
    root = Path(root)
    found_packs = packs(root, list(given or []))
    origin = set().union(*(runs((root / o).read_text(encoding="utf-8")) for o in ORIGINS if (root / o).is_file()))
    derived = set()
    for pack in found_packs:
        for path in pack["derived"]:
            derived |= runs(path.read_text(encoding="utf-8")) - origin
    out = []
    for path in framework_files(root):
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        for number, line in enumerate(lines, 1):
            if not _exempt(relative, "terms"):
                found = tokens(line)
                lowered = {t.lower() for t in found}
                for pack in found_packs:
                    for term, exact in pack["lexicon"]:
                        if (term in found) if exact else (term.lower() in lowered):
                            out.append(f"{relative}:{number}: terms: {line.strip()[:120]}")
                            break
                    else:
                        continue
                    break
        if derived and not _exempt(relative, "passages"):
            seen = set()
            for number, line in enumerate(lines, 1):
                window = " ".join(lines[max(0, number - 3) : number + 2])
                if runs(window) & derived and number not in seen:
                    seen.add(number)
                    out.append(f"{relative}:{number}: passages: {line.strip()[:120]}")
                    break  # one finding per file: the first line holding a derived run
        if path.suffix == ".py" and relative.split("/", 1)[0] in ("src", "tests"):
            try:
                tree = ast.parse(text, filename=relative)
            except SyntaxError:
                continue
            if not _exempt(relative, "paths"):
                out += [f"{relative}:{n}: paths: {lines[n - 1].strip()[:120]}" for n in _path_literals(tree)]
            if not _exempt(relative, "imports"):
                out += [
                    f"{relative}:{n}: imports: {lines[n - 1].strip()[:120]}"
                    for n, name in _imports(tree)
                    if name == "eval" or name.startswith("eval.")
                ]
    for pack in found_packs:
        for code in pack["code"]:
            relative = code.relative_to(root).as_posix() if code.is_relative_to(root) else str(code)
            text = code.read_text(encoding="utf-8")
            lines = text.splitlines()
            for n, name in _imports(ast.parse(text, filename=relative)):
                top = name.split(".")[0]
                if not (top in sys.stdlib_module_names or top == "__future__"):
                    out.append(f"{relative}:{n}: imports: {lines[n - 1].strip()[:120]}")
    return sorted(set(out))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check_boundary.py")
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--pack", type=Path, action="append", default=[], help="another pack's root to read")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    found = findings(args.root, args.pack)
    for line in found:
        print(line)
    print(f"boundary check: {len(found)} finding{'s' if len(found) != 1 else ''}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
