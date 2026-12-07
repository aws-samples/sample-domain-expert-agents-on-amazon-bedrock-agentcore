"""The infrastructure app's runtime, read from its source (infra/stacks.py), so the root suite holds it too: the
platform version is set to V2, never left to the platform's default (docs/architecture/host.md 1 and 8). The synthesized
template is checked as well, by infra/tests in the infra project."""

import ast
from pathlib import Path

STACKS = Path(__file__).resolve().parents[1] / "infra" / "stacks.py"


def test_the_runtime_names_platform_version_v2():
    calls = [
        node
        for node in ast.walk(ast.parse(STACKS.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "Runtime"
    ]
    assert len(calls) == 1  # aws-cdk-lib's L2 Runtime construct
    version = {k.arg: k.value for k in calls[0].keywords}.get("platform_version")
    assert isinstance(version, ast.Attribute) and version.attr == "V2"
    assert isinstance(version.value, ast.Attribute) and version.value.attr == "PlatformVersion"


def runtime_call():
    tree = ast.parse(STACKS.read_text(encoding="utf-8"))
    (call,) = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "Runtime"
    ]
    return tree, {k.arg: k.value for k in call.keywords}


def test_the_image_is_the_repositorys_dockerfile_built_for_arm64_by_cdk_deploy():
    _, keywords = runtime_call()
    artifact = keywords["agent_runtime_artifact"]
    assert isinstance(artifact, ast.Call) and artifact.func.attr == "from_asset"
    assert ast.unparse(artifact.args[0]) == "str(REPOSITORY)"
    platform = {k.arg: k.value for k in artifact.keywords}["platform"]
    assert ast.unparse(platform) == "ecr_assets.Platform.LINUX_ARM64"


def test_the_runtime_takes_the_pools_tokens_through_the_constructs_cognito_authorizer_and_keeps_its_logical_id():
    tree, keywords = runtime_call()
    authorizer = keywords["authorizer_configuration"]
    assert ast.unparse(authorizer) == (
        "agentcore.RuntimeAuthorizerConfiguration.using_cognito(data.pool, [data.client], "
        "custom_claims=[agentcore.RuntimeCustomClaim.with_string_value('token_use', 'access')])"
    )  # the pool's one client, and its access tokens only
    assert ast.unparse(keywords["execution_role"]) == "role"
    overrides = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "override_logical_id"
    ]
    assert [ast.unparse(n.args[0]) for n in overrides] == ["'Runtime'"]  # updated in place, never replaced
