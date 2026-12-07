"""The boundary check (tools/check_boundary.py): no term, passage, path or import of a pack's returns to the framework."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_boundary import EXCLUDED, findings, main, tokens  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
#: The packs folder, spelled so that the fence (tests/test_fence.py) does not take a planted path for a reference.
PACKS = "eval" + "/" + "packs"
DERIVED = "zorp: a claim the record shows at the status it holds there and nowhere else at all.\n"
CORE = "core: every word of this origin text is the framework's own and may be shared by a pack.\n"


def test_the_tree_holds_none(capsys):
    assert findings(ROOT) == []
    assert main([str(ROOT)]) == 0 and "0 findings" in capsys.readouterr().out


def tree(tmp_path: Path) -> Path:
    """A repository with one pack: its lexicon, a derived text, and its fixture code."""
    root = tmp_path / "repo"
    pack = root / "eval" / "packs" / "p"
    (pack / "systems").mkdir(parents=True)
    (pack / "judge").mkdir()
    (root / "eval" / "judge").mkdir(parents=True)
    (root / "eval" / "judge" / "definitions.yaml").write_text(CORE)
    (pack / "judge" / "guidance.yaml").write_text(DERIVED + CORE)
    (pack / "systems" / "s.py").write_text("import json\n\n\ndef fixture(data, contracts=None):\n    return json\n")
    (pack / "index.yaml").write_text(
        "name: p\nlexicon: [zorp, {term: Quill, case: exact}]\nderived: [judge/guidance.yaml]\n"
        "systems:\n  s: {spec: systems/s.md, code: systems/s.py}\n"
    )
    (root / "src").mkdir()
    return root


def plant(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def kinds(found: list[str]) -> list[tuple[str, str]]:
    return sorted((f.split(":")[0], f.split(": ")[1]) for f in found)


def test_a_term_of_a_packs_lexicon_is_found_case_and_identifier_wise(tmp_path):
    root = tree(tmp_path)
    plant(root, "src/a.py", "x = 'a Zorp'\n")  # case-insensitive by default
    plant(root, "src/b.py", "class QuillFixture:\n    pass\n")  # an identifier split at its case change
    plant(root, "src/c.py", "quill = 1  # the exact-case term's plain word passes\n")
    plant(root, "docs/d.md", "zorps and zorping are other words\n")
    assert kinds(findings(root)) == [("src/a.py", "terms"), ("src/b.py", "terms")]
    assert tokens("TallyFixture tally_fixture") == ["TallyFixture", "Tally", "Fixture", "tally", "fixture"]


def test_a_run_of_a_derived_text_is_found_unless_an_origin_text_holds_it_too(tmp_path):
    root = tree(tmp_path)
    plant(root, "docs/x.md", "We quote: a claim the record shows at the status it holds there and nowhere else.\n")
    plant(root, "docs/y.md", "As the core says, every word of this origin text is the framework's own and may.\n")
    plant(root, "docs/z.md", "a claim the record shows, at the status it holds there\n")  # the comma breaks the run
    assert kinds(findings(root)) == [("docs/x.md", "passages")]


def test_framework_code_naming_the_packs_folder_is_found_and_a_pack_reaches_it_only_as_an_argument(tmp_path):
    root = tree(tmp_path)
    plant(root, "src/a.py", 'ROOT = Path("x") / "eval" / "packs"\n')
    plant(root, "tests/b.py", f'P = "{PACKS}/p/index.yaml"\n')
    plant(root, "tools/c.py", f'P = "{PACKS}/p"\n')  # a tool that works on the repository may name it
    plant(root, "docs/d.md", f"The packs live in `{PACKS}/`.\n")  # and so may a document
    plant(root, "src/e.py", 'from . import packs\nP = "packs/pack.py"\n')  # the packs package is no pack
    assert kinds(findings(root)) == [("src/a.py", "paths"), ("tests/b.py", "paths")]


def test_a_packs_code_imports_only_the_standard_library_and_the_framework_imports_nothing_of_eval(tmp_path):
    root = tree(tmp_path)
    plant(root, f"{PACKS}/p/systems/s.py", "import json\nimport yaml\nfrom workflow_kernel.kernel import yamlio\n")
    plant(root, "src/a.py", "import eval.packs.p.systems.s\n")
    assert kinds(findings(root)) == [
        (f"{PACKS}/p/systems/s.py", "imports"),
        (f"{PACKS}/p/systems/s.py", "imports"),
        ("src/a.py", "imports"),
    ]


def test_a_packs_own_files_are_never_read_as_the_frameworks(tmp_path):
    root = tree(tmp_path)
    plant(root, f"{PACKS}/p/docs/world.md", "Zorp and Quill, at the status it holds there and nowhere else at all.\n")
    assert findings(root) == []


def test_a_pack_given_by_its_root_is_read_too(tmp_path):
    root = tree(tmp_path)
    other = tmp_path / "sealed-pack"
    other.mkdir()
    (other / "index.yaml").write_text("name: q\nlexicon: [blivet]\n")
    plant(root, "docs/x.md", "the blivet\n")
    assert findings(root) == [] and kinds(findings(root, [other])) == [("docs/x.md", "terms")]


def test_the_demos_pack_at_the_root_is_held_as_any_pack(tmp_path):
    """The demo's pack sits at the repository's root, beside the framework, and is read as a pack: its lexicon holds in
    every framework file, its fixture code imports only the standard library, framework code reaches it only as an
    argument, and its own files are never read as the framework's."""
    root = tree(tmp_path)
    demo = Path("demo")
    plant(
        root,
        (demo / "index.yaml").as_posix(),
        "name: d\nlexicon: [crema]\nsystems:\n  x: {spec: systems/x.md, code: systems/x.py}\n",
    )
    plant(root, (demo / "systems" / "x.py").as_posix(), "import yaml\n")
    plant(root, (demo / "README.md").as_posix(), "The crema is the demo's own word.\n")
    plant(root, "docs/a.md", "A crema in the framework.\n")
    plant(root, "tests/t.py", 'P = "' + (demo / "index.yaml").as_posix() + '"\n')
    plant(root, "src/x.py", 'from pathlib import Path\nP = Path(".") / "' + demo.as_posix() + '"\n')
    assert kinds(findings(root)) == [
        ((demo / "systems" / "x.py").as_posix(), "imports"),
        ("docs/a.md", "terms"),
        ("src/x.py", "paths"),
        ("tests/t.py", "paths"),
    ]


def test_the_image_files_may_name_a_packs_files(tmp_path):
    """The image copies the default pack file by file, so the Dockerfile and .dockerignore name its files, and those
    names carry the pack's terms. The two are exempt from the terms rule alone: a pack's passage in them is found."""
    root = tree(tmp_path)
    plant(root, "Dockerfile", "COPY p/systems/zorp.py p/systems/zorp-fixture.md /app/pack/systems/\n")
    plant(root, ".dockerignore", "*\n!p/systems/zorp.py\n!p/systems/zorp-fixture.md\n")
    assert findings(root) == []
    passage = "# a claim the record shows at the status it holds there and nowhere else\n"
    for name in ("Dockerfile", ".dockerignore"):
        plant(root, name, (root / name).read_text() + passage)
    assert kinds(findings(root)) == [(".dockerignore", "passages"), ("Dockerfile", "passages")]
    reason = "the image copies the default pack file by file, as the host serves it"
    assert EXCLUDED["Dockerfile"] == EXCLUDED[".dockerignore"] == (("terms",), reason)


def test_the_exclusions_are_named_with_their_reasons_and_rules(tmp_path):
    root = tree(tmp_path)
    plant(root, "README.md", "Run the zorp pack.\n")
    plant(root, "CHANGELOG.md", "The zorp fixture moved.\n")
    assert findings(root) == []
    assert all(rules and reason for rules, reason in EXCLUDED.values())
    assert set(EXCLUDED["README.md"][0]) == {"terms"}  # a passage or a path in the README is still found
