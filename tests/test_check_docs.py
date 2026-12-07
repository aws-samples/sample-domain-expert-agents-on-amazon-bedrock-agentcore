"""The doc checks (tools/check_docs.py): each fenced block runs or is marked no-run, each relative link and anchor
resolves, and each clause marker names a section that exists, in the specification or the framework."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_docs import findings, main, slug  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

SPEC = """# Specification

## 1 Semantic domain

### 1.4 Stages and focus

G1 holds; E6 is the turn-end check; A.2 lists the behaviours.

## A Rationale
"""
FRAMEWORK = "# Framework\n\n## 1 Pack\n\n## 2 Run and record\n"
SYNTHETIC = "# Synthetic\n\n## 5 Trap plan\n"


def tree(tmp_path: Path, **docs: str) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "docs" / "language").mkdir()
    (tmp_path / "docs" / "language" / "specification.md").write_text(SPEC)
    (tmp_path / "docs" / "evaluation").mkdir()
    (tmp_path / "docs" / "evaluation" / "framework.md").write_text(FRAMEWORK)
    (tmp_path / "eval" / "packs" / "synthetic" / "docs").mkdir(parents=True)
    (tmp_path / "eval" / "packs" / "synthetic" / "docs" / "synthetic-method.md").write_text(SYNTHETIC)
    for name, text in docs.items():
        (tmp_path / "docs" / f"{name}.md").write_text(text)
    return tmp_path


def kinds(found):
    return sorted((f.split(":")[0].rsplit("/", 1)[-1], f.split(": ")[1]) for f in found)


def test_the_repository_docs_hold(capsys):
    assert findings(ROOT) == []
    assert main([str(ROOT)]) == 0 and "0 findings" in capsys.readouterr().out


def test_a_fence_runs_or_is_marked_no_run(tmp_path):
    root = tree(
        tmp_path,
        good="```sh\ntest -d src && echo ok\n```\n\n```python\nimport sys\nassert sys.version_info >= (3, 12)\n```\n",
        marked="```yaml no-run\nkey: value\n```\n\n```sh no-run\nexit 1\n```\n",
        unmarked="```yaml\nkey: value\n```\n\n```\nplain\n```\n",
        failing="```sh\nfalse\n```\n\n```python\nraise SystemExit(3)\n```\n",
    )
    found = findings(root)
    assert kinds(found) == [
        ("failing.md", "fence"),
        ("failing.md", "fence"),
        ("unmarked.md", "fence"),
        ("unmarked.md", "fence"),
    ]
    assert findings(root, run=False) == [f for f in found if "unmarked" in f]  # marking checked without running


def test_a_fence_runs_without_aws_variables_and_with_its_own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "someone")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "not-a-key")
    real_home = str(Path.home())
    root = tree(
        tmp_path,
        isolated=f'```sh\ntest -z "${{AWS_PROFILE:-}}${{AWS_SECRET_ACCESS_KEY:-}}"\ntest "$HOME" != "{real_home}"\n```\n',
    )
    assert findings(root) == []


def test_each_relative_link_and_anchor_resolves(tmp_path):
    root = tree(
        tmp_path,
        a="# Top\n\n## 2 Run and record\n\n[ok](evaluation/framework.md#2-run-and-record) [self](#top)\n"
        "[spec](language/specification.md#1-semantic-domain) [out](https://example.com/x) [mail](mailto:a@example.com)\n"
        "[gone](missing.md) [no anchor](evaluation/framework.md#9-nothing) [no id](language/specification.md#9-none)\n"
        '<a href="language/specification.md#a-rationale">rationale</a>\n',
    )
    found = findings(root)
    assert sorted(f.split(": link: ")[1].split(" ")[0] for f in found) == [
        "evaluation/framework.md#9-nothing",
        "language/specification.md#9-none",
        "missing.md",
    ]


def test_each_clause_marker_names_a_section_that_exists(tmp_path):
    root = tree(
        tmp_path,
        good="§1, §1.4, §A, A.2, G1, E6, framework §1, framework §1–§2, synthetic-method §5, `§9 in code`\n",
        bad="§7 and §1.9; framework §9; synthetic-method §2; G11 and E7; A.9\n",
    )
    found = findings(root)
    assert all(f.startswith("docs/bad.md") for f in found)
    assert [f.split(": marker: ")[1].split(" is")[0] for f in found] == [
        "§7",
        "§1.9",
        "framework §9",
        "synthetic-method §2",
        "G11",
        "E7",
        "A.9",
    ]


def test_the_internal_folder_is_not_read_and_the_same_text_in_docs_is(tmp_path):
    """internal/ holds the maintainers' internal notes, a private path: no doc check reads it.
    The same text under docs/ is found, so the folder alone is what keeps it unread."""
    text = "§9, [gone](missing.md), and\n```yaml\nkey: value\n```\n"
    root = tree(tmp_path)
    (root / "internal").mkdir()
    (root / "internal" / "development-process.md").write_text(text)
    assert findings(root) == []
    (root / "docs" / "development-process.md").write_text(text)
    assert kinds(findings(root)) == [
        ("development-process.md", "fence"),
        ("development-process.md", "link"),
        ("development-process.md", "marker"),
    ]


def test_a_public_doc_may_not_link_into_the_proposals_or_internal_and_a_proposal_may(tmp_path):
    """docs/proposals/ and internal/ are private paths, which a public doc never links to or names. A decision record
    may link to another and to a public doc."""
    root = tree(tmp_path, a="# A\n\n[p](proposals/x.md) [i](../internal/y.md) and `docs/proposals/x.md`\n")
    (root / "docs" / "proposals").mkdir()
    (root / "docs" / "proposals" / "x.md").write_text("# X\n\n[other](y.md) [public](../a.md)\n")
    (root / "docs" / "proposals" / "y.md").write_text("# Y\n")
    (root / "internal").mkdir()
    (root / "internal" / "y.md").write_text("# Y\n")
    found = findings(root)
    assert kinds(found) == [("a.md", "link"), ("a.md", "link"), ("a.md", "path")]
    assert all("a private path" in f for f in found)


def test_shipped_code_may_not_name_a_private_path_and_the_checks_own_definitions_may(tmp_path):
    """The shipped code (src/, tools/, tests/, infra/, eval/, the workflows, the Dockerfile and pyproject.toml) names no
    private path either: a docstring or comment that points at docs/proposals/ or internal/ is a finding. The checks'
    own definitions and their tests' fixtures are exempt by name, and so is recorded data (a .jsonl, a pack's
    scoring/), which holds what a model or a pack's author wrote."""
    root = tree(tmp_path)

    def plant(relative: str, text: str) -> None:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text)

    plant("src/workflow_kernel/x.py", '"""The turn (docs/proposals/design.md, section 3)."""\n')
    plant("tools/y.py", "# see internal/notes.md\n")
    plant(".github/workflows/ci.yml", "# internal/ is not read\n")
    plant("pyproject.toml", "# pinned (docs/proposals/design.md)\n")
    plant("src/workflow_kernel/ok.py", "# nothing private: src/internal/x.py and https://example.com/internal/x\n")
    plant("tools/check_docs.py", 'PRIVATE = ("docs/proposals/", "internal/")\n')
    plant("tests/test_check_docs.py", '"[p](proposals/x.md) `docs/proposals/x.md`"\n')
    plant("eval/a-pack/scoring/development/register.yaml", "note: internal/ x\n")
    plant("eval/a-pack/runs/r/case/journal.jsonl", '{"text": "docs/proposals/x.md"}\n')
    found = [f for f in findings(root, run=False) if ": private path: " in f]
    assert sorted(f.split(":", 1)[0] for f in found) == [
        ".github/workflows/ci.yml",
        "pyproject.toml",
        "src/workflow_kernel/x.py",
        "tools/y.py",
    ], found


def test_the_demos_pack_is_read_as_a_pack_is_its_documents_as_docs_and_its_code_as_shipped_code(tmp_path):
    """The demo's pack, at the repository's root, is read as every pack is: its own documents as docs,
    but never a set's material nor a template a document is rendered from; its code for a private path; and a code
    span may name a path inside it, which the tree must hold."""
    root = tree(tmp_path)
    demo = Path("demo")
    readme, code = demo / "README.md", demo / "render.py"

    def plant(relative: Path, text: str) -> None:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text)

    plant(readme, f"# Demo\n\n[gone](missing.md); `{code.as_posix()}` and `{(demo / 'gone.py').as_posix()}`.\n")
    plant(code, "# see internal/notes.md\n")
    plant(demo / "sets" / "s" / "pack.md", "[gone](missing.md)\n")
    plant(demo / "templates" / "t.md", "[gone](missing.md)\n")
    found = sorted((f.split(":", 1)[0], f.split(": ")[1]) for f in findings(root, run=False))
    assert found == [(readme.as_posix(), "link"), (readme.as_posix(), "path"), (code.as_posix(), "private path")]


def test_slugs_are_githubs():
    assert slug("9 Acceptance and the dev-evidence rates") == "9-acceptance-and-the-dev-evidence-rates"
    assert slug("Inference substrate (recorded 2026-11-24)") == "inference-substrate-recorded-2026-11-24"
    assert slug("`code` and §2.1: a key") == "code-and-21-a-key"


def test_a_path_a_code_span_names_is_one_the_tree_holds(tmp_path):
    """A code span that names a repository path names one the tree holds: a tree without some files fails on every
    doc that still names it. Placeholders, node ids, line numbers and anchors are read as they mean."""
    root = tree(
        tmp_path,
        a="# A\n\nSee `docs/evaluation/framework.md`, `docs/a.md:3`, `src/` and `README.md`.\n"
        "Run `python tools/check_docs.py docs/missing.md`; and `tests/test_x.py::test_y` is gone, as is `uv.lock`.\n"
        "Fine: `infra/<stack>/`, `docs/*.md`, `src/{a,b}.py`, `$ROOT/x`, `--methods`, `methods/m`.\n"
        "Gone: `docs/proposals/pack-contract.md#decision-2`.\n",
    )
    (root / "README.md").write_text("# Readme\n")
    found = [f for f in findings(root) if ": path: " in f]
    assert sorted(f.split(": path: ")[1].split("`")[1] for f in found) == [
        "docs/missing.md",
        "docs/proposals/pack-contract.md",
        "tests/test_x.py",
        "tools/check_docs.py",
        "uv.lock",
    ]
    assert all(f.startswith("docs/a.md:") for f in found)


def test_an_approved_proposal_may_name_the_tree_as_it_was(tmp_path):
    root = tree(tmp_path)
    (root / "docs" / "proposals").mkdir()
    (root / "docs" / "proposals" / "p.md").write_text("# P\n\n`eval/methods/` moves into the pack.\n")
    assert [f for f in findings(root) if ": path: " in f] == []


def test_a_root_reached_through_a_symlink_checks_the_same(tmp_path):
    """A tree checked through a symlinked path (macOS's /tmp, or a copy of the tree) finds what its real path finds: a
    link to an anchor of its own file resolves."""
    real = tree(tmp_path / "real", a="# Top\n\n[self](#top) [there](evaluation/framework.md#2-run-and-record)\n")
    (tmp_path / "linked").symlink_to(real, target_is_directory=True)
    assert findings(tmp_path / "linked", run=False) == findings(real, run=False) == []
