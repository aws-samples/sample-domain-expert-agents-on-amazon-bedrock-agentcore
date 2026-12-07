"""The CI workflows (.github/workflows): each action pinned by its commit's SHA, the least permissions, no secret, the
costly ones run by hand alone, and no input or variable spliced into a script's text."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
#: The workflows that cost money or hours: run by hand alone (workflow_dispatch), never on a push or a pull request.
COSTLY = {"mutation.yml", "deploy-check.yml", "evaluation.yml"}
#: Those that reach AWS, through GitHub OIDC: the one permission they add to reading the repository.
AWS = {"deploy-check.yml", "evaluation.yml"}


def load(name):
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    return text, yaml.safe_load(text)


def triggers(document):
    return document.get("on", document.get(True))  # YAML 1.1 reads the key `on` as True


def steps(document):
    return [step for job in document["jobs"].values() for step in job.get("steps", [])]


def test_the_workflows_are_the_four_and_each_is_valid():
    assert {p.name for p in WORKFLOWS.glob("*.yml")} == {"ci.yml", *COSTLY}
    for path in WORKFLOWS.glob("*.yml"):
        _, document = load(path.name)
        assert document["name"] == path.stem and document["jobs"] and triggers(document)


@pytest.mark.parametrize("name", sorted(["ci.yml", *COSTLY]))
def test_every_action_is_pinned_by_its_commits_sha_with_its_version_named(name):
    text, document = load(name)
    for step in steps(document):
        if "uses" in step:
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", step["uses"]), step["uses"]
    for line in text.splitlines():
        if "uses:" in line:
            assert re.search(r"@[0-9a-f]{40} # v\d+\.\d+\.\d+$", line), line


@pytest.mark.parametrize("name", sorted(["ci.yml", *COSTLY]))
def test_each_has_the_least_permissions_no_secret_and_a_time_limit(name):
    text, document = load(name)
    expected = {"contents": "read", "id-token": "write"} if name in AWS else {"contents": "read"}
    assert document["permissions"] == expected
    assert all("permissions" not in job for job in document["jobs"].values())  # none widened per job
    assert "secrets." not in text and "pull_request_target" not in text
    assert all(isinstance(job.get("timeout-minutes"), int) for job in document["jobs"].values())
    for step in steps(document):
        if step.get("uses", "").startswith("actions/checkout@"):
            assert step["with"]["persist-credentials"] is False


@pytest.mark.parametrize("name", sorted(COSTLY))
def test_a_costly_workflow_runs_by_hand_alone(name):
    _, document = load(name)
    assert set(triggers(document)) == {"workflow_dispatch"}


def test_the_free_checks_run_on_every_pull_request_and_push_to_main():
    _, document = load("ci.yml")
    on = triggers(document)
    assert "pull_request" in on and on["push"] == {"branches": ["main"]}
    run = "\n".join(step.get("run", "") for step in steps(document))
    checks = ("ruff check", "ruff format --check", "mypy", "check_imports.py", "check_scrub.py", "check_docs.py")
    for check in (*checks, "check_boundary.py", "check_leaks.placeholder()", "check_leaks.py --registers"):
        assert check in run, check
    assert "pytest -rf" in run and "./synth.sh" in run


@pytest.mark.parametrize("name", sorted(["ci.yml", *COSTLY]))
def test_no_input_or_variable_is_spliced_into_a_scripts_text(name):
    """A workflow's inputs and variables reach a script through its environment alone, so none can inject a command."""
    _, document = load(name)
    for step in steps(document):
        assert "${{" not in step.get("run", ""), step.get("name")


def test_the_aws_workflows_take_their_role_from_a_variable_and_use_no_stored_key():
    for name in AWS:
        text, _ = load(name)
        assert "vars." in text and "ROLE_ARN" in text
        assert "AWS_ACCESS_KEY_ID" not in text and "aws-secret-access-key" not in text


def test_the_evaluation_runs_the_development_set_alone_and_uploads_nothing():
    text, document = load("evaluation.yml")
    (job,) = document["jobs"].values()
    pack, chosen = job["env"]["PACK"], job["env"]["SET"]
    assert pack.endswith("/synthetic") and chosen == f"{pack}/sets/development"  # the dev pack's development set
    assert "set" not in triggers(document)["workflow_dispatch"]["inputs"]  # no input names a set
    assert "upload-artifact" not in text and "held-out" in text
    assert "EVALUATION_CALIBRATION_ITEMS" not in text and "s3" not in text  # the published calibration set, no bucket
    assert "$PACK/scoring/development/calibration" in text and "--report-dont-block" in text
    assert '--prices "$PACK/prices.yaml"' in text  # the pack's price table: each call costed, the cost cap live
