"""The scrub check (tools/check_scrub.py): no process language or account details return to the shipped tree."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_scrub import findings, main  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_the_tree_holds_none(capsys):
    assert findings(ROOT) == []
    assert main([str(ROOT)]) == 0 and "0 findings" in capsys.readouterr().out


def plant(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_each_process_pattern_in_code_is_found_and_the_domain_words_pass(tmp_path):
    caught = {
        "a finding code": "# the error policy (P2-5)",
        "a decision code": '"""Replay items (C3), per class (C12)."""',
        "a ruling's code": "# the output cap, pinned (R1)",
        "a lettered code": "# nothing is coerced (R-C)",
        "a revision tag": "# targets' contracts (v0.11 D)",
        "a milestone": '"""The M5 acceptance criteria."""',
        "a milestone variant": "# unchanged since M5b",
        "who decided": "# the owner's choice",
        "a person's ratification": "#: The ratified caps.",
        "a role": "# run by the supervisor",
        "a numbered batch": "# fixed after batch 4",
    }
    for i, text in enumerate(caught.values()):
        plant(tmp_path, f"src/planted_{i}.py", text + "\n")
    found = findings(tmp_path)
    assert sorted(f.split(":", 1)[0] for f in found) == sorted(f"src/planted_{i}.py" for i in range(len(caught)))
    passing = [
        "owner = case.roles_of(member)  # a question's owner, the owning role",
        '"""The confirmer ratifies the proposed answers; a proposal ratified with it closes it."""',
        "# round 1 draws the first N; a later round extends it",
        "rates = {'M5': 1}  # the metric M1–M6",
        "seen = 'G1 E6 §1.4'",
    ]
    plant(tmp_path, "tests/domain.py", "\n".join(passing) + "\n")
    assert [f for f in findings(tmp_path) if f.startswith("tests/")] == []


def test_account_details_are_found_in_docs_and_root_files_too(tmp_path):
    plant(tmp_path, "docs/a.md", "Runs use AWS profile `someone+admin` in 123456789012.\n")
    plant(tmp_path, "README.md", "Access is granted in this account.\n")
    plant(tmp_path, "docs/b.md", "Pass `--profile P --region R`; the owner decides (docs may name roles).\n")
    found = findings(tmp_path)
    kinds = sorted(f.split(": ", 2)[1] for f in found)
    assert kinds == ["AWS account id", "named AWS profile", "this account"]
    assert not any(f.startswith("docs/b.md") for f in found)


def test_a_code_in_a_shipped_path_is_found_and_a_section_marker_passes(tmp_path):
    for relative in (
        "tests/test_v0_11_envelope.py",
        "tools/p2_4_check.py",
        "tests/test_m5_criteria.py",
        "docs/v0.12-notes.md",
        "tests/clauses/test_s1_1_case.py",
        "tests/test_e4_handles.py",
    ):
        plant(tmp_path, relative, "x = 1\n")
    found = findings(tmp_path)
    assert sorted(f.split(":", 1)[0] for f in found) == [
        "docs/v0.12-notes.md",
        "tests/test_m5_criteria.py",
        "tests/test_v0_11_envelope.py",
        "tools/p2_4_check.py",
    ]


def test_the_excluded_files_and_the_internal_folder_are_skipped_and_the_same_text_in_docs_is_found(tmp_path):
    """internal/ is not shipped, so the internal process doc there is not read; the same text under docs/ is found."""
    plant(tmp_path, "internal/development-process.md", "M5 acceptance, run by the supervisor, in this account.\n")
    plant(tmp_path, "tools/check_scrub.py", "# P2-5\n")
    assert findings(tmp_path) == []
    plant(tmp_path, "docs/development-process.md", "M5 acceptance, run by the supervisor, in this account.\n")
    assert {f.split(":", 1)[0] for f in findings(tmp_path)} == {"docs/development-process.md"}


def test_the_demos_pack_is_shipped_and_read(tmp_path):
    """The demo's pack, at the repository's root, ships with the framework, so its files are read like docs/."""
    demo = Path("demo")
    plant(tmp_path, (demo / "sets" / "s" / "pack.md").as_posix(), "The supplier is paid in this account.\n")
    assert {f.split(":", 1)[0] for f in findings(tmp_path)} == {(demo / "sets" / "s" / "pack.md").as_posix()}


def test_the_infrastructure_app_and_the_image_files_are_read_and_build_output_is_not(tmp_path):
    plant(tmp_path, "infra/stacks.py", "# the error policy (P2-5)\n")
    plant(tmp_path, "Dockerfile", "# built in 123456789012\n")
    plant(tmp_path, ".dockerignore", "# AWS profile someone+admin\n")
    for built in ("infra/.venv/lib/x.py", "infra/node_modules/aws-cdk/x.json", "infra/cdk.out/x.json"):
        plant(tmp_path, built, "# the error policy (P2-5), in 123456789012\n")
    found = sorted({f.split(":", 1)[0] for f in findings(tmp_path)})
    assert found == [".dockerignore", "Dockerfile", "infra/stacks.py"]


def test_a_promise_word_the_project_writes_is_found_and_an_identifier_is_not(tmp_path):
    """The project checks; it promises nothing. A promise word is found in any text the project writes, a pack's
    included; the word alone counts, so a json argument such as ensure_ascii is no finding."""
    plant(tmp_path, "docs/a.md", "The engine guarantees it.\n")
    plant(tmp_path, "src/workflow_kernel/x.py", "# this ensures the order\n")
    plant(tmp_path, "tests/test_x.py", "text = json.dumps(value, ensure_ascii=False)\n")
    plant(tmp_path, "eval/a-pack/docs/world.md", "The keeper will Ensure it is free.\n")
    plant(tmp_path, "README.md", "A guaranteed outcome.\n")
    found = findings(tmp_path)
    assert sorted(f.split(":", 1)[0] for f in found) == [
        "README.md",
        "docs/a.md",
        "eval/a-pack/docs/world.md",
        "src/workflow_kernel/x.py",
    ]
    assert all(": promise word: " in f for f in found)


def test_legal_texts_and_recorded_model_output_are_exempt_from_the_promise_rule_alone(tmp_path):
    """The legal texts are standard wording the project does not edit, and a recorded run, a calibration item or key,
    or a published register holds what a model or a pack's author wrote, which is never rewritten: the promise rule
    reads none of them. The account rule still reads the legal texts."""
    for name in ("LICENSE", "THIRD-PARTY-LICENSES", "NOTICE", "CODE_OF_CONDUCT.md", "SECURITY.md"):
        plant(tmp_path, name, "To ensure this, the authors give no guarantee.\n")
    recorded = "eval/a-pack/scoring/development"
    plant(tmp_path, f"{recorded}/calibration/runs/b/run-1/sidecar.jsonl", '{"text": "I will ensure the date"}\n')
    plant(tmp_path, f"{recorded}/calibration/items.jsonl", '{"reply": "guaranteed"}\n')
    plant(tmp_path, f"{recorded}/register.yaml", "note: ensure the cast is read\n")
    plant(tmp_path, "eval/a-pack/batches/dev-1/run-1/case/journal.jsonl", '{"text": "ensure"}\n')
    assert findings(tmp_path) == []
    plant(tmp_path, "SECURITY.md", "Report it in this account.\n")
    assert [f.split(": ")[1] for f in findings(tmp_path)] == ["this account"]
